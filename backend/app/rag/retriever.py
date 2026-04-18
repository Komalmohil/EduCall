"""Knowledge retrieval for RAG."""

import asyncio
import json
import logging
import time
from typing import List, Optional, Dict, Any, Tuple
import numpy as np

# Query embedding cache for chat: avoid re-embedding same/similar query within TTL (saves ~200-400ms per hit).
_QUERY_EMBEDDING_CACHE: Dict[str, Tuple[List[float], float]] = {}
_QUERY_EMBEDDING_CACHE_TTL_S = 60
_QUERY_EMBEDDING_CACHE_MAX = 100

logger = logging.getLogger(__name__)

from sqlalchemy import select, or_, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.knowledge import KnowledgeSource, KnowledgeChunk, SourceStatus
from app.rag.embedder import Embedder
from app.rag.reranker import is_reranker_available, rerank as rerank_results
from app.config import settings
from app.cache.redis_cache import get_rag_cached, set_rag_cached, get_kb_preload_cached, set_kb_preload_cached


def cosine_similarity(a: List[float], b: List[float]) -> float:
    """Calculate cosine similarity between two vectors. Returns 0 if dimension mismatch (e.g. KB embedded with different model)."""
    if not a or not b or len(a) != len(b):
        if a and b and len(a) != len(b):
            logger.debug("cosine_similarity dimension mismatch: query %d vs chunk %d", len(a), len(b))
        return 0.0
    a_arr = np.array(a, dtype=float)
    b_arr = np.array(b, dtype=float)
    norm_a = np.linalg.norm(a_arr)
    norm_b = np.linalg.norm(b_arr)
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return float(np.dot(a_arr, b_arr) / (norm_a * norm_b))


async def _get_query_embedding_cached(query: str) -> List[float]:
    """Return query embedding from cache (if valid TTL) or compute and cache. Saves ~200-400ms on cache hit."""
    key = (query or "").strip().lower()
    if not key:
        return []
    now = time.time()
    if key in _QUERY_EMBEDDING_CACHE:
        emb, expiry = _QUERY_EMBEDDING_CACHE[key]
        if expiry > now:
            return emb
        del _QUERY_EMBEDDING_CACHE[key]
    embedder = Embedder()
    emb = await embedder.embed_single(query)
    if not emb:
        return []
    while len(_QUERY_EMBEDDING_CACHE) >= _QUERY_EMBEDDING_CACHE_MAX:
        oldest_key = next(iter(_QUERY_EMBEDDING_CACHE), None)
        if oldest_key is None:
            break
        del _QUERY_EMBEDDING_CACHE[oldest_key]
    _QUERY_EMBEDDING_CACHE[key] = (emb, now + _QUERY_EMBEDDING_CACHE_TTL_S)
    return emb


async def semantic_search(
    query: str,
    top_k: int = None,
    tags: Optional[List[str]] = None,
    db: AsyncSession = None,
    knowledge_base_ids: Optional[List[str]] = None,
    max_chunks_to_score: Optional[int] = None,
    query_embedding: Optional[List[float]] = None,
) -> List[Dict[str, Any]]:
    """
    Perform semantic (vector) search on the knowledge base.

    For SQLite: Uses in-memory cosine similarity calculation.
    For PostgreSQL: Would use pgvector's efficient similarity search.

    Args:
        query: The search query
        top_k: Number of results to return
        tags: Optional list of tags to filter by
        db: Database session
        knowledge_base_ids: Optional list of knowledge base IDs to restrict search to
        max_chunks_to_score: If set, only load and score this many chunks (for low-latency voice)
        query_embedding: If provided, skip embedding API call (used with cache for lower latency).
    """
    top_k = top_k or settings.retrieval_top_k

    if query_embedding is None:
        embedder = Embedder()
        query_embedding = await embedder.embed_single(query)

    if not query_embedding:
        return []

    # Build query
    search_query = (
        select(KnowledgeChunk, KnowledgeSource)
        .join(KnowledgeSource, KnowledgeChunk.source_id == KnowledgeSource.id)
        .where(KnowledgeSource.status == SourceStatus.COMPLETED)
        .where(KnowledgeChunk.embedding.isnot(None))
    )

    # Filter by knowledge base IDs if provided
    if knowledge_base_ids:
        search_query = search_query.where(
            KnowledgeSource.knowledge_base_id.in_(knowledge_base_ids)
        )
    if max_chunks_to_score is not None:
        search_query = search_query.limit(max_chunks_to_score)

    result = await db.execute(search_query)
    rows = result.all()
    
    # Calculate similarities in Python (for SQLite compatibility)
    scored_results = []
    for chunk, source in rows:
        try:
            # Parse embedding from JSON string
            if isinstance(chunk.embedding, str):
                chunk_embedding = json.loads(chunk.embedding)
            else:
                chunk_embedding = chunk.embedding
            
            if chunk_embedding:
                similarity = cosine_similarity(query_embedding, chunk_embedding)
                scored_results.append({
                    "chunk_id": str(chunk.id),
                    "source_id": str(chunk.source_id),
                    "source_name": source.name,
                    "source_type": source.type.value if source.type else None,
                    "content": chunk.content,
                    "metadata": chunk.extra_data or {},
                    "score": similarity,
                    "knowledge_base_id": str(source.knowledge_base_id) if source.knowledge_base_id else None,
                })
        except (json.JSONDecodeError, TypeError):
            continue
    
    # Sort by similarity and return top_k
    scored_results.sort(key=lambda x: x["score"], reverse=True)
    return scored_results[:top_k]


# Common words to skip in voice keyword search so we match meaningful terms (e.g. "Java", "preferred")
_VOICE_STOPWORDS = frozenset(
    "what are the of a an is it to for and or but in on at with that this".split()
)

# Spelling/variant expansions for voice keyword search (KB may use different spelling)
_VOICE_KEYWORD_EXPANSIONS: Dict[str, List[str]] = {
    "normalization": ["normalisation"],
    "normalised": ["normalized"],
    "normalize": ["normalise"],
}


def _escape_like(s: str) -> str:
    """Escape LIKE wildcards so they are literal in SQL."""
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def load_kb_chunks_for_voice(
    db: AsyncSession,
    knowledge_base_ids: Optional[List[str]] = None,
    max_chunks: int = 500,
) -> List[Dict[str, Any]]:
    """
    Load all KB chunks (content + embedding) for the given knowledge bases into memory.
    Used when a voice call starts so subsequent RAG queries can run in-memory (no DB round-trip).
    If Redis KB preload is enabled, tries cache first (same bot's KB loaded recently); then DB, then caches for next call.
    Returns list of dicts with keys: content, embedding (list of float or None). Chunks with no embedding are included for keyword search only.
    """
    if not knowledge_base_ids:
        return []
    cached = await get_kb_preload_cached(knowledge_base_ids)
    if cached is not None:
        out = cached[:max_chunks] if len(cached) > max_chunks else cached
        logger.info("Voice KB preload: from Redis %d chunks for %d KB(s)", len(out), len(knowledge_base_ids))
        return out
    search_query = (
        select(KnowledgeChunk, KnowledgeSource)
        .join(KnowledgeSource, KnowledgeChunk.source_id == KnowledgeSource.id)
        .where(KnowledgeSource.status == SourceStatus.COMPLETED)
        .where(KnowledgeSource.knowledge_base_id.in_(knowledge_base_ids))
        .limit(max_chunks)
    )
    result = await db.execute(search_query)
    rows = result.all()
    out: List[Dict[str, Any]] = []
    for chunk, _ in rows:
        emb = None
        if chunk.embedding:
            try:
                emb = json.loads(chunk.embedding) if isinstance(chunk.embedding, str) else chunk.embedding
            except (json.JSONDecodeError, TypeError):
                pass
        out.append({"content": chunk.content or "", "embedding": emb})
    logger.info("Voice KB preload: loaded %d chunks for %d KB(s)", len(out), len(knowledge_base_ids))
    await set_kb_preload_cached(knowledge_base_ids, out)
    return out


def _keyword_search_voice_in_memory(
    chunks: List[Dict[str, Any]],
    query: str,
    top_k: int = 6,
) -> List[Dict[str, Any]]:
    """Keyword search over preloaded chunks (no DB). Same scoring as keyword_search_voice."""
    raw = [w.strip().rstrip("?.!,") for w in query.split() if len(w.strip()) > 1]
    keywords = [w for w in raw if w.lower() not in _VOICE_STOPWORDS]
    if not keywords:
        keywords = raw
    if not keywords:
        return []
    search_terms = set(keywords)
    for kw in list(search_terms):
        for expansion in _VOICE_KEYWORD_EXPANSIONS.get(kw.lower(), []):
            search_terms.add(expansion)
    scored_results = []
    for c in chunks:
        content = c.get("content") or ""
        if not content:
            continue
        content_lower = content.lower()
        matches = sum(1 for t in search_terms if t.lower() in content_lower)
        if matches > 0:
            scored_results.append({"content": content, "score": matches / len(search_terms)})
    scored_results.sort(key=lambda x: x["score"], reverse=True)
    return scored_results[:top_k]


def _semantic_search_in_memory(
    chunks: List[Dict[str, Any]],
    query_embedding: List[float],
    top_k: int = 12,
) -> List[Dict[str, Any]]:
    """Semantic search over preloaded chunks (no DB). Scores only chunks that have embeddings."""
    if not query_embedding:
        return []
    scored = []
    for c in chunks:
        emb = c.get("embedding")
        if not emb:
            continue
        content = c.get("content") or ""
        sim = cosine_similarity(query_embedding, emb)
        scored.append({"content": content, "score": sim})
    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:top_k]


async def keyword_search_voice(
    query: str,
    top_k: int = 3,
    db: AsyncSession = None,
    max_chunks: int = 30,
    knowledge_base_ids: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """
    Fast keyword search for voice: filter in DB with ILIKE, no embedding.
    Returns in ~50-200ms so voice replies feel immediate.
    Skips common stopwords so "What makes Java preferred" matches on Java, preferred, makes.
    If knowledge_base_ids is provided, only chunks from those KBs are searched (e.g. bot's linked KBs).
    """
    raw = [w.strip().rstrip("?.!,") for w in query.split() if len(w.strip()) > 1]
    keywords = [w for w in raw if w.lower() not in _VOICE_STOPWORDS]
    if not keywords:
        keywords = raw
    if not keywords:
        return []
    # Expand with spelling/variant terms so we match KB content (e.g. normalisation vs normalization)
    search_terms = set(keywords)
    for kw in list(search_terms):
        for expansion in _VOICE_KEYWORD_EXPANSIONS.get(kw.lower(), []):
            search_terms.add(expansion)
    # Filter in DB: chunks whose content contains any keyword or expansion; limit rows
    conditions = or_(
        *[KnowledgeChunk.content.ilike(f"%{_escape_like(t)}%", escape="\\") for t in search_terms]
    )
    search_query = (
        select(KnowledgeChunk, KnowledgeSource)
        .join(KnowledgeSource, KnowledgeChunk.source_id == KnowledgeSource.id)
        .where(KnowledgeSource.status == SourceStatus.COMPLETED)
        .where(conditions)
    )
    if knowledge_base_ids:
        search_query = search_query.where(
            KnowledgeSource.knowledge_base_id.in_(knowledge_base_ids)
        )
    search_query = search_query.limit(max_chunks)
    result = await db.execute(search_query)
    rows = result.all()
    scored_results = []
    for chunk, source in rows:
        content_lower = chunk.content.lower()
        matches = sum(1 for t in search_terms if t.lower() in content_lower)
        if matches > 0:
            scored_results.append({
                "content": chunk.content,
                "score": matches / len(search_terms),
            })
    scored_results.sort(key=lambda x: x["score"], reverse=True)
    return scored_results[:top_k]


async def get_rag_context_for_voice(
    query: str,
    db: AsyncSession,
    keyword_timeout: float = 0.5,
    semantic_timeout: float = 0.7,
    top_k: int = 5,
    max_chunks: int = 60,
    knowledge_base_ids: Optional[List[str]] = None,
    keyword_first: bool = False,
    semantic_max_chunks_to_score: int = 25,
    preloaded_chunks: Optional[List[Dict[str, Any]]] = None,
) -> Optional[str]:
    """
    Get KB context for voice: run keyword and semantic search (parallel or keyword-first for speed).
    Returns top_k chunks by best score. Full KB is searched (keyword + optional semantic).
    If keyword_first=True: run keyword with short timeout; if we get any chunk, return immediately
    (saves ~0.5–1.5s). Otherwise run semantic. Use for 2–3s total reply target.
    If preloaded_chunks is set (KB loaded at call start), keyword and semantic run in-memory for faster replies.
    """
    import asyncio

    if knowledge_base_ids is not None and len(knowledge_base_ids) == 0:
        logger.warning("Voice RAG: no context — bot has no knowledge bases linked (knowledge_base_ids=[]).")
        return None

    query_stripped = (query or "").strip()
    if not query_stripped:
        return None

    # Redis RAG cache: return cached context on hit (saves ~1.5–2s on calls)
    cached = await get_rag_cached(knowledge_base_ids, query_stripped, None)
    if cached is not None:
        logger.info("Voice RAG cache hit query=%r", query_stripped[:60])
        return cached

    t_rag_start = time.perf_counter()

    if preloaded_chunks:
        # In-memory path: no DB round-trip; keyword + semantic over preloaded chunks (faster).
        kw_results = _keyword_search_voice_in_memory(preloaded_chunks, query, top_k=top_k * 2)
        # keyword_first: return immediately on keyword hit — skip embedding API call entirely (saves 0.3–1s)
        if keyword_first and kw_results:
            context = "\n\n".join(r.get("content") or "" for r in kw_results[:top_k] if r.get("content"))
            if context.strip():
                logger.info("Voice RAG preloaded keyword-first return in %.2fs (%d chunks)", time.perf_counter() - t_rag_start, len(kw_results))
                await set_rag_cached(knowledge_base_ids, query_stripped, None, context)
                return context
        query_embedding = await _get_query_embedding_cached(query)
        sem_results = _semantic_search_in_memory(preloaded_chunks, query_embedding, top_k=top_k * 2) if query_embedding else []
        by_content: Dict[str, float] = {}
        for r in sem_results:
            c = r.get("content") or ""
            if c:
                score = float(r.get("score") or 0)
                if score < 0:
                    score = 0
                by_content[c] = max(by_content.get(c, 0), score)
        for r in kw_results:
            c = r.get("content") or ""
            if c:
                by_content[c] = max(by_content.get(c, 0), float(r.get("score") or 0))
        sorted_chunks = sorted(by_content.items(), key=lambda x: x[1], reverse=True)[:top_k]
        if not sorted_chunks:
            logger.warning("Voice RAG (preloaded): no context for query=%r", query[:200])
            return None
        context = "\n\n".join(c for c, _ in sorted_chunks)
        await set_rag_cached(knowledge_base_ids, query_stripped, None, context)
        return context

    async def run_keyword(limit_chunks: int = None):
        t0 = time.perf_counter()
        try:
            out = await asyncio.wait_for(
                keyword_search_voice(
                    query,
                    top_k=top_k * 2,
                    db=db,
                    max_chunks=limit_chunks or max_chunks,
                    knowledge_base_ids=knowledge_base_ids,
                ),
                timeout=keyword_timeout,
            )
            logger.info("Voice RAG keyword took %.2fs", time.perf_counter() - t0)
            return out
        except asyncio.TimeoutError:
            logger.info("Voice RAG keyword timeout after %.2fs", time.perf_counter() - t0)
            return []

    async def run_semantic():
        t0 = time.perf_counter()
        try:
            out = await asyncio.wait_for(
                semantic_search(
                    query,
                    top_k=top_k * 2,
                    db=db,
                    max_chunks_to_score=semantic_max_chunks_to_score,
                    knowledge_base_ids=knowledge_base_ids,
                ),
                timeout=semantic_timeout,
            )
            logger.info("Voice RAG semantic took %.2fs", time.perf_counter() - t0)
            return out
        except (asyncio.TimeoutError, Exception) as e:
            logger.info(
                "Voice RAG semantic done after %.2fs: %s - %s",
                time.perf_counter() - t0,
                type(e).__name__,
                getattr(e, "message", str(e))[:200],
            )
            return []

    if keyword_first:
        # Fast path: keyword only with short timeout; if we have results, return immediately.
        kw_results = await run_keyword(limit_chunks=40)
        if kw_results:
            context = "\n\n".join(r.get("content") or "" for r in kw_results[:top_k] if r.get("content"))
            if context.strip():
                logger.info("Voice RAG keyword-first return in %.2fs (%d chunks)", time.perf_counter() - t_rag_start, len(kw_results))
                await set_rag_cached(knowledge_base_ids, query_stripped, None, context)
                # Optional: fill Redis with semantic in background for next time (fire-and-forget)
                async def _bg_semantic():
                    try:
                        from app.db.database import AsyncSessionLocal
                        async with AsyncSessionLocal() as bg_db:
                            sem = await asyncio.wait_for(
                                semantic_search(
                                    query,
                                    top_k=top_k * 2,
                                    db=bg_db,
                                    max_chunks_to_score=semantic_max_chunks_to_score,
                                    knowledge_base_ids=knowledge_base_ids,
                                ),
                                timeout=semantic_timeout,
                            )
                            if sem:
                                by_c: Dict[str, float] = {r.get("content", ""): float(r.get("score") or 0) for r in sem if r.get("content")}
                                for r in kw_results:
                                    c = r.get("content") or ""
                                    if c:
                                        by_c[c] = max(by_c.get(c, 0), float(r.get("score") or 0))
                                merged = sorted(by_c.items(), key=lambda x: x[1], reverse=True)[:top_k]
                                ctx = "\n\n".join(c for c, _ in merged)
                                if ctx.strip():
                                    await set_rag_cached(knowledge_base_ids, query_stripped, None, ctx)
                    except Exception:
                        pass
                asyncio.create_task(_bg_semantic())
                return context
        # Keyword had nothing; run semantic with remaining budget
        sem_results = await run_semantic()
        kw_results = []
    else:
        kw_results, sem_results = await asyncio.gather(run_keyword(), run_semantic())

    # Merge: same chunk can appear in both; keep best score
    by_content = {}
    for r in sem_results:
        c = r.get("content") or ""
        if c:
            score = float(r.get("score") or 0)
            if score < 0:
                score = 0
            by_content[c] = max(by_content.get(c, 0), score)
    for r in kw_results:
        c = r.get("content") or ""
        if c:
            by_content[c] = max(by_content.get(c, 0), float(r.get("score") or 0))
    sorted_chunks = sorted(by_content.items(), key=lambda x: x[1], reverse=True)[:top_k]
    if not sorted_chunks:
        logger.warning(
            "Voice RAG: no context for query=%r (keyword_results=%d, semantic_results=%d). "
            "Possible causes: STT mishearing (check normalized query), RAG timeout, or no matching chunks in linked KB.",
            query[:200],
            len(kw_results),
            len(sem_results),
        )
        return None
    context = "\n\n".join(c for c, _ in sorted_chunks)
    await set_rag_cached(knowledge_base_ids, query_stripped, None, context)
    return context


# Max chunks to fetch in keyword_search so we filter in DB and avoid loading entire KB
_KEYWORD_SEARCH_DB_LIMIT = 500


async def keyword_search(
    query: str,
    top_k: int = None,
    db: AsyncSession = None,
    knowledge_base_ids: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """
    Perform keyword search on the knowledge base.
    Filters in DB with ILIKE (at least one keyword match) so large KBs don't load all chunks.
    If knowledge_base_ids is set, only chunks from those KBs are searched.
    """
    top_k = top_k or settings.retrieval_top_k

    if knowledge_base_ids is not None and len(knowledge_base_ids) == 0:
        return []

    query_stripped = (query or "").strip()
    if not query_stripped:
        return []

    # Extract keywords (min length 2 to skip single chars); keep all for chat so we don't over-filter
    raw = [w.strip().rstrip("?.!,") for w in query_stripped.split() if len(w.strip()) > 1]
    keywords = [w for w in raw if w.lower() not in _VOICE_STOPWORDS]
    if not keywords:
        keywords = raw
    if not keywords:
        return []

    # Filter in DB: chunks whose content contains any keyword; limit rows for performance
    conditions = or_(
        *[KnowledgeChunk.content.ilike(f"%{_escape_like(kw)}%", escape="\\") for kw in keywords]
    )
    search_query = (
        select(KnowledgeChunk, KnowledgeSource)
        .join(KnowledgeSource, KnowledgeChunk.source_id == KnowledgeSource.id)
        .where(KnowledgeSource.status == SourceStatus.COMPLETED)
        .where(conditions)
    )
    if knowledge_base_ids:
        search_query = search_query.where(
            KnowledgeSource.knowledge_base_id.in_(knowledge_base_ids)
        )
    search_query = search_query.limit(_KEYWORD_SEARCH_DB_LIMIT)
    result = await db.execute(search_query)
    rows = result.all()

    # Score by keyword matches
    scored_results = []
    keywords_lower = [kw.lower() for kw in keywords]
    for chunk, source in rows:
        content_lower = chunk.content.lower()
        matches = sum(1 for kw in keywords_lower if kw in content_lower)
        if matches > 0:
            score = matches / len(keywords_lower)
            scored_results.append({
                "chunk_id": str(chunk.id),
                "source_id": str(chunk.source_id),
                "source_name": source.name,
                "source_type": source.type.value if source.type else None,
                "content": chunk.content,
                "metadata": getattr(chunk, "extra_data", None) or getattr(chunk, "metadata", None) or {},
                "score": score,
            })

    scored_results.sort(key=lambda x: x["score"], reverse=True)
    return scored_results[:top_k]


async def hybrid_search(
    query: str,
    top_k: int = None,
    tags: Optional[List[str]] = None,
    semantic_weight: float = 0.7,
    db: AsyncSession = None,
    knowledge_base_ids: Optional[List[str]] = None,
    max_chunks_to_score: Optional[int] = None,
    query_embedding: Optional[List[float]] = None,
) -> List[Dict[str, Any]]:
    """
    Perform hybrid search combining semantic and keyword search.
    If knowledge_base_ids is set (e.g. bot's linked KBs), only those KBs are searched.
    max_chunks_to_score: If set (e.g. for chat), limit chunks loaded for semantic scoring to reduce latency.
    """
    top_k = top_k or settings.retrieval_top_k
    keyword_weight = 1 - semantic_weight

    # Bot with no KBs linked: return no results
    if knowledge_base_ids is not None and len(knowledge_base_ids) == 0:
        return []

    # Resolve max_chunks from config when not passed (chat path can pass a lower value)
    _max_score = max_chunks_to_score if max_chunks_to_score is not None else getattr(settings, "retrieval_max_chunks_to_score", None)

    # Run semantic and keyword search in parallel to reduce latency (was sequential).
    async def run_semantic():
        try:
            return await semantic_search(
                query, top_k * 2, tags, db, knowledge_base_ids=knowledge_base_ids, max_chunks_to_score=_max_score,
                query_embedding=query_embedding,
            )
        except Exception:
            return []

    async def run_keyword():
        return await keyword_search(
            query, top_k * 2, db, knowledge_base_ids=knowledge_base_ids
        )

    semantic_results, keyword_results = await asyncio.gather(run_semantic(), run_keyword())
    
    # Combine and deduplicate
    combined = {}
    
    for result in semantic_results:
        chunk_id = result["chunk_id"]
        combined[chunk_id] = {
            **result,
            "semantic_score": result["score"],
            "keyword_score": 0.0,
        }
    
    for result in keyword_results:
        chunk_id = result["chunk_id"]
        if chunk_id in combined:
            combined[chunk_id]["keyword_score"] = result["score"]
        else:
            combined[chunk_id] = {
                **result,
                "semantic_score": 0.0,
                "keyword_score": result["score"],
            }
    
    # Calculate combined scores
    for chunk_id in combined:
        semantic_score = combined[chunk_id]["semantic_score"]
        keyword_score = combined[chunk_id]["keyword_score"]
        combined[chunk_id]["score"] = (
            semantic_weight * semantic_score +
            keyword_weight * keyword_score
        )
    
    # Sort by combined score and limit
    sorted_results = sorted(
        combined.values(),
        key=lambda x: x["score"],
        reverse=True,
    )[:top_k]
    
    return sorted_results


def _expansion_queries_for_retrieval(query: str) -> List[str]:
    """
    Return additional search queries to improve recall for FAQ-style content.
    E.g. "What is their approach to AI development?" may not semantically match
    chunks phrased as "What is your approach for building an AI solution?" — adding
    expansion queries helps surface those chunks.
    """
    q_lower = (query or "").strip().lower()
    if not q_lower:
        return []
    expansions = []
    # Approach / process: generic phrases that appear in FAQ answers (no company-specific wording)
    if any(phrase in q_lower for phrase in ("approach", "process", "how do you", "how does", "method", "workflow")):
        expansions.append("approach for building an AI solution")
        expansions.append("process requirement analysis design development testing deployment")
    # When to come / visit / office: need address and possibly business hours (same intent as "where" / "can I visit")
    if any(phrase in q_lower for phrase in ("when should i come", "when can i come", "when can i visit", "when to visit", "when to come", "come to your office", "visit your office")):
        expansions.append("office address location headquarters contact")
        expansions.append("business hours when open")
    return expansions


# LLM expansion: same intent only — do not mix address/location with "what does company do" type questions.
_QUERY_EXPANSION_SYSTEM = """You output 2 or 3 short search queries that would find documents that ANSWER the user's question. Match the SAME intent only:
- If the user asks WHAT the company does, whether it is a type of provider, or what services it offers: use queries like company description, services, cloud, hosting, solutions — do NOT add address, location, office, or contact.
- If the user asks WHERE, address, visit, location, or WHEN to come/visit (e.g. "when should I come", "when can I visit"): use queries like office, address, location, headquarters, contact, business hours.
- If the user asks HOW (process, approach, method): use process, approach, steps.
Same intent only; do not mix topics. Output only the queries, one per line, no numbering. Each line under 12 words."""


async def _llm_expansion_queries(query: str) -> List[str]:
    """
    Use the LLM to generate 1-2 alternative phrasings of the user query so retrieval
    finds chunks that use different wording (e.g. address vs location vs where is the office).
    Uses a faster model when openai_expansion_model is set to keep latency low.
    """
    if not (query or "").strip():
        return []
    try:
        from app.llm.factory import get_llm_provider
        from app.llm.base import Message
        llm = get_llm_provider()
        messages = [
            Message(role="system", content=_QUERY_EXPANSION_SYSTEM),
            Message(role="user", content=f'User question: "{query.strip()}"\nAlternative search queries (same meaning):'),
        ]
        expansion_model = getattr(settings, "openai_expansion_model", None) or None
        if isinstance(expansion_model, str):
            expansion_model = expansion_model.strip() or None
        response = await llm.generate(
            messages,
            temperature=0.3,
            max_tokens=150,
            model=expansion_model,
        )
        text = (response.content or "").strip()
        if not text:
            return []
        # Parse: one query per line, strip, skip empty and duplicates
        seen = set()
        out = []
        for line in text.splitlines():
            q = line.strip().lstrip("-•*0123456789.) ").strip()
            if q and q not in seen and len(q) > 2:
                seen.add(q)
                out.append(q)
                if len(out) >= 3:
                    break
        return out
    except Exception as e:
        logger.debug("LLM query expansion failed (using rule-based only): %s", e)
        return []


def normalize_query_speech_synonyms(query: str) -> str:
    """
    Fix common speech-to-text misrecognitions so RAG finds the right content.
    E.g. 'Cignity' -> Signity; 'effective severity' -> defect severity; 'BlueChart' -> black box.
    """
    if not query or not query.strip():
        return query
    import re
    q = query
    # Company name
    for wrong, right in (
        ("cignity", "Signity"),
        ("cigna", "Signity"),
        ("signity", "Signity"),
        ("signiti", "Signity"),
    ):
        q = re.sub(rf"\b{re.escape(wrong)}\b", right, q, flags=re.IGNORECASE)
    # Testing KB: STT often mishears "defect severity" as "effective severity"
    q = re.sub(r"\beffective\s+severity\b", "defect severity", q, flags=re.IGNORECASE)
    # "Black box" often misheard as "BlueChart", "blue chart", "Blue Jacket"
    for wrong in ("bluechart", "blue chart", "blue jacket", "blue jacket with"):
        if re.search(re.escape(wrong), q, re.IGNORECASE) and re.search(r"\btesting\b", q, re.IGNORECASE):
            q = re.sub(rf"\b{re.escape(wrong)}\b", "black box", q, flags=re.IGNORECASE)
            q = re.sub(r"\bwith\s+testing\b", "testing", q, flags=re.IGNORECASE)
            break
    return q


# Phrases that indicate the last assistant reply was a fallback (no useful KB context).
# Do not append these to the RAG query or retrieval will match the wrong chunks.
_FOLLOWUP_FALLBACK_PHRASES = (
    "don't have information",
    "do not have information",
    "don't have info",
    "i don't have information",
    "i'm sorry, but i don't",
    "sorry, i don't have",
    "how can i help you further",
    "how else can i assist",
    "how can i assist you",
    "would you like me to connect",
    "human support",
)

# Only append last assistant when the user message looks like a real follow-up (e.g. "what about X?",
# "and the other?"), not for every short question. Otherwise "What is virus?" gets "The Top Down Approach..."
# appended and RAG retrieves wrong chunks.
_FOLLOWUP_STARTS = (
    "what about", "and the", "and that", "that one", "from that", "tell me more",
    "and also", "how about", "does that", "can you", "do you have", "yes ", "no ",
)
_FOLLOWUP_CONTAINS = ("nextgen", "cigna", "that platform", "the other", "the same")


def expand_query_for_followup(
    query: str,
    last_assistant_content: Optional[str] = None,
    max_context_chars: int = 280,
) -> str:
    """
    Only for real follow-up user messages (e.g. "What about Cigna?"), append the last assistant
    turn so RAG can match context. Do NOT append for new short questions like "What is virus?"
    or "What is quality?"—those must be sent alone so RAG finds the right KB chunk.
    """
    q = (query or "").strip()
    if not q:
        return q
    last = (last_assistant_content or "").strip()[:max_context_chars]
    last_lower = last.lower()
    if last and any(p in last_lower for p in _FOLLOWUP_FALLBACK_PHRASES):
        last = ""
    if not last:
        return q
    q_lower = q.lower()
    is_followup = any(q_lower.startswith(p) for p in _FOLLOWUP_STARTS) or any(
        p in q_lower for p in _FOLLOWUP_CONTAINS
    )
    if is_followup:
        return f"{q} {last}"
    return q


async def get_context_for_query(
    query: str,
    top_k: int = None,
    db: AsyncSession = None,
    knowledge_base_ids: Optional[List[str]] = None,
    last_assistant_content: Optional[str] = None,
    max_chunks_to_score: Optional[int] = None,
    max_llm_expansions: Optional[int] = None,
    use_rule_based_expansions: bool = True,
    cap_per_query_k: bool = False,
    semantic_only: bool = False,
    use_reranker: bool = False,
    rerank_candidates: Optional[int] = None,
    rerank_top_n: Optional[int] = None,
    rerank_model: Optional[str] = None,
) -> str:
    """
    Get formatted context for a query to be used in LLM prompts.
    If knowledge_base_ids is set (e.g. from conversation.bot_id), only those KBs are searched.
    If last_assistant_content is set, short/follow-up queries are expanded with it so retrieval
    finds relevant chunks for "What about X?" style questions.
    max_chunks_to_score: Cap chunks loaded for semantic scoring (reduces latency).
    max_llm_expansions: Max LLM-generated expansion queries (lower = faster).
    use_rule_based_expansions: If False, skip rule-based expansion queries (faster, less recall for "process"/"approach" phrases).
    cap_per_query_k: If True, request only top_k chunks per search (faster chat; default False uses max(top_k, 6)).
    semantic_only: If True, use only semantic search (no keyword). Faster RAG; set RAG_CHAT_SEMANTIC_ONLY in .env.
    use_reranker: If True, take top rerank_candidates, rerank with cross-encoder, keep top rerank_top_n (better quality + smaller context).
    rerank_candidates, rerank_top_n, rerank_model: Only used when use_reranker is True. Requires sentence-transformers.
    Runs original search and LLM expansion in parallel to minimize delay, then runs all
    expansion searches in parallel. Merges results by chunk_id (max score) for best recall.
    """
    top_k = top_k or settings.retrieval_top_k
    query_stripped = (query or "").strip()
    if not query_stripped:
        return ""
    # Fix STT mishearings (e.g. "Cignity" / "Signiti" → "Signity") so RAG finds company content
    query_stripped = normalize_query_speech_synonyms(query_stripped)
    last_normalized = normalize_query_speech_synonyms((last_assistant_content or "").strip())[:280] if last_assistant_content else None
    query_stripped = expand_query_for_followup(query_stripped, last_normalized if last_normalized else None)

    # Redis RAG cache: return cached context on hit (saves ~1.5–2s)
    cached = await get_rag_cached(knowledge_base_ids, query_stripped, last_normalized)
    if cached is not None:
        return cached

    # Log query at start of retrieval so logs show "question" right after kb_resolve (not only after RAG completes)
    if logger.isEnabledFor(logging.INFO):
        logger.info("RAG retrieving query=%r", query_stripped[:80])

    combined: Dict[str, Dict[str, Any]] = {}
    per_query_k = top_k if cap_per_query_k else max(top_k, 6)
    _max_score = max_chunks_to_score if max_chunks_to_score is not None else getattr(settings, "retrieval_max_chunks_to_score", None)
    _max_llm = max_llm_expansions if max_llm_expansions is not None else getattr(settings, "rag_max_llm_expansions", 0)
    _min_len = getattr(settings, "rag_min_query_length_for_llm_expansion", 50)
    _semantic_only = semantic_only

    def merge_results(results: List[Dict[str, Any]]) -> None:
        for r in results:
            cid = r.get("chunk_id")
            if not cid:
                continue
            score = float(r.get("score") or 0)
            if cid not in combined or combined[cid]["score"] < score:
                combined[cid] = {**r, "score": score}

    async def search_and_merge(q: str, query_emb: Optional[List[float]] = None) -> None:
        try:
            if _semantic_only:
                results = await semantic_search(
                    q, top_k=per_query_k, db=db, knowledge_base_ids=knowledge_base_ids,
                    max_chunks_to_score=_max_score, query_embedding=query_emb,
                )
                merge_results(results)
            else:
                results = await hybrid_search(
                    q, top_k=per_query_k, db=db, knowledge_base_ids=knowledge_base_ids, max_chunks_to_score=_max_score,
                    query_embedding=query_emb,
                )
                merge_results(results)
        except Exception as e:
            logger.debug("Search failed for %r: %s", q[:50], e)

    # Skip LLM expansion for short queries to save latency (configurable min length)
    run_llm_expansion = _max_llm > 0 and len((query or "").strip()) >= _min_len

    async def get_llm_expansions() -> List[str]:
        if not run_llm_expansion:
            return []
        raw = await _llm_expansion_queries(query)
        return (raw or [])[:_max_llm]

    # Get main query embedding (cached when possible to save ~200-400ms), then run original search + LLM expansion in parallel
    main_embedding = await _get_query_embedding_cached(query_stripped)
    search_original_task = search_and_merge(query_stripped, main_embedding if main_embedding else None)
    llm_expansions_task = get_llm_expansions()
    _, llm_queries = await asyncio.gather(search_original_task, llm_expansions_task)

    # Build expansion list: optional rule-based + LLM (no duplicates). Skip rule-based for chat when rag_use_rule_based_expansions_chat is False.
    seen = {query_stripped}
    expansion_queries: List[str] = []
    if use_rule_based_expansions:
        for eq in _expansion_queries_for_retrieval(query):
            if eq and eq not in seen:
                seen.add(eq)
                expansion_queries.append(eq)
    for eq in llm_queries or []:
        if eq and eq not in seen:
            seen.add(eq)
            expansion_queries.append(eq)

    # Run all expansion searches in parallel
    if expansion_queries:
        await asyncio.gather(*[search_and_merge(q) for q in expansion_queries])

    # Log retrieval for debugging intent (set logging to INFO for app.rag to see)
    _log_rag = logger.isEnabledFor(logging.INFO)
    if _log_rag:
        all_used = [query_stripped] + expansion_queries
        context_len = sum(len((r.get("content") or "")) for r in combined.values())
        logger.info(
            "RAG query=%r expansions=%s context_chars=%s chunks=%s",
            query_stripped[:80],
            all_used[1:] if len(all_used) > 1 else [],
            context_len,
            len(combined),
        )

    # Sort by score; take more candidates if reranker will pick top_n
    take = max(top_k, (rerank_candidates or 0)) if use_reranker and (rerank_candidates and rerank_top_n) else top_k
    sorted_results = sorted(
        combined.values(),
        key=lambda x: x["score"],
        reverse=True,
    )[:take]

    if use_reranker and rerank_candidates and rerank_top_n and len(sorted_results) > rerank_top_n:
        model_name = (rerank_model or "").strip() or getattr(settings, "rag_reranker_model", "cross-encoder/ms-marco-MiniLM-L-6-v2")
        if is_reranker_available(model_name):
            candidates = sorted_results[:rerank_candidates]
            sorted_results = await asyncio.to_thread(
                rerank_results,
                query_stripped,
                candidates,
                rerank_top_n,
                model_name,
            )
        else:
            sorted_results = sorted_results[:rerank_top_n]

    if not sorted_results:
        return ""

    context_parts = []
    for i, result in enumerate(sorted_results, 1):
        source = result.get("source_name", "")
        content = result.get("content", "")
        context_parts.append(f"[Source {i}: {source}]\n{content}")

    context = "\n\n---\n\n".join(context_parts)
    await set_rag_cached(knowledge_base_ids, query_stripped, last_normalized, context)
    return context


# Default cap for Bolna user_data size (chars). Override via settings.bolna_user_data_max_chars (BOLNA_USER_DATA_MAX_CHARS in .env).
BOLNA_USER_DATA_MAX_CHARS_DEFAULT = 50000


def _get_bolna_user_data_max_chars() -> int:
    """Return configured max chars for Bolna user_data (from settings or default)."""
    return getattr(settings, "bolna_user_data_max_chars", BOLNA_USER_DATA_MAX_CHARS_DEFAULT)


async def get_kb_content_for_bolna(
    knowledge_base_ids: List[str],
    db: AsyncSession,
    max_chars: int = 49000,
) -> Optional[str]:
    """
    Fetch concatenated chunk content from the given KBs for passing to Bolna as context.
    Capped at settings.bolna_user_data_max_chars (default 50 KB) so calls do not fail. Paid plans may allow more—set BOLNA_USER_DATA_MAX_CHARS in .env.
    Only includes chunks from sources with status COMPLETED.
    """
    user_data_cap = _get_bolna_user_data_max_chars()
    if max_chars > user_data_cap:
        logger.warning(
            "get_kb_content_for_bolna: max_chars=%s capped to %s (Bolna user_data limit). Set BOLNA_KB_MAX_CHARS <= %s or BOLNA_USER_DATA_MAX_CHARS to raise cap if your plan allows.",
            max_chars,
            user_data_cap,
            user_data_cap,
        )
        max_chars = user_data_cap
    if not knowledge_base_ids:
        logger.warning("get_kb_content_for_bolna: no knowledge_base_ids provided")
        return None
    t0 = time.perf_counter()
    # Count total chunks in this KB (COMPLETED sources only) so we can log "sending X of Y chunks"
    count_q = (
        select(func.count(KnowledgeChunk.id))
        .join(KnowledgeSource, KnowledgeChunk.source_id == KnowledgeSource.id)
        .where(KnowledgeSource.knowledge_base_id.in_(knowledge_base_ids))
        .where(KnowledgeSource.status == SourceStatus.COMPLETED)
    )
    total_count_result = await db.execute(count_q)
    total_chunks_in_kb = total_count_result.scalar() or 0

    q = (
        select(KnowledgeChunk.content)
        .join(KnowledgeSource, KnowledgeChunk.source_id == KnowledgeSource.id)
        .where(KnowledgeSource.knowledge_base_id.in_(knowledge_base_ids))
        .where(KnowledgeSource.status == SourceStatus.COMPLETED)
        .order_by(KnowledgeChunk.id)
        .limit(500)
    )
    result = await db.execute(q)
    rows = result.all()
    parts = []
    total = 0
    for (content,) in rows:
        if not content or not str(content).strip():
            continue
        part = str(content).strip()[:2000]
        if total + len(part) > max_chars:
            part = part[: max_chars - total]
        parts.append(part)
        total += len(part)
        if total >= max_chars:
            break
    if not parts:
        logger.warning(
            "get_kb_content_for_bolna: 0 chunks for kb_ids=%s. Check that sources are COMPLETED and ingestion has run.",
            knowledge_base_ids,
        )
        return None
    out = "\n\n".join(parts)
    sent_count = len(parts)
    elapsed_s = time.perf_counter() - t0
    logger.info(
        "get_kb_content_for_bolna: kb_ids=%s -> KB has %d chunks total; sending first %d chunks, %d chars (max %d) in %.2f s.",
        knowledge_base_ids,
        total_chunks_in_kb,
        sent_count,
        len(out),
        max_chars,
        elapsed_s,
    )
    if total_chunks_in_kb > sent_count:
        logger.warning(
            "get_kb_content_for_bolna: only %d of %d chunks sent (requested max %d chars from BOLNA_KB_MAX_CHARS). To send more buffer: set BOLNA_KB_MAX_CHARS higher in .env (e.g. up to %d). To use full KB on every question, set up the custom function (docs/BOLNA_CUSTOM_FUNCTION_CHECKLIST.md).",
            sent_count,
            total_chunks_in_kb,
            max_chars,
            user_data_cap,
        )
    return out


async def check_knowledge_exists(db: AsyncSession) -> bool:
    """Check if there are any indexed knowledge chunks."""
    result = await db.execute(
        select(KnowledgeChunk.id).limit(1)
    )
    return result.scalar_one_or_none() is not None
