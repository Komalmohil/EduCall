"""URL-based knowledge base stored in MongoDB (no embeddings required).

This module exists to support a "no OpenAI / no vector DB" mode where we:
- crawl a website (HTML pages)
- chunk + store text in MongoDB
- retrieve via simple keyword scoring
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup


def _normalize_query(query: str) -> List[str]:
    q = (query or "").strip().lower()
    if not q:
        return []
    raw = [w.strip().rstrip("?.!,;:()[]{}\"'") for w in q.split() if len(w.strip()) > 1]
    stop = {
        "what", "is", "are", "the", "of", "a", "an", "to", "for", "and", "or", "in", "on", "at",
        "from", "about", "tell", "me", "please", "can", "you", "i", "we", "our", "your",
    }
    kws = [w for w in raw if w and w not in stop]
    return kws or raw


def _score_text(text: str, terms: List[str]) -> float:
    if not text or not terms:
        return 0.0
    tl = text.lower()
    hits = 0
    for t in terms:
        if t and t in tl:
            hits += 1
    return hits / max(1, len(terms))


async def upsert_crawled_chunks(
    db: Any,
    *,
    source: str,
    pages: List[Dict[str, str]],
    chunker,
    max_chunks_per_page: int = 20,
) -> Dict[str, Any]:
    """
    Store crawled pages into MongoDB collections:
    - url_kb_pages: one per page
    - url_kb_chunks: chunked content for retrieval
    """
    now = datetime.utcnow()
    pages_coll = db["url_kb_pages"]
    chunks_coll = db["url_kb_chunks"]

    pages_upserted = 0
    chunks_upserted = 0

    for p in pages:
        url = (p.get("url") or "").strip()
        title = (p.get("title") or "").strip()
        text = (p.get("text") or "").strip()
        if not url or not text:
            continue

        # Store page (replace by URL)
        await pages_coll.update_one(
            {"url": url},
            {
                "$set": {
                    "url": url,
                    "title": title,
                    "text": text,
                    "source": source,
                    "updated_at": now,
                },
                "$setOnInsert": {"created_at": now},
            },
            upsert=True,
        )
        pages_upserted += 1

        # Re-chunk: delete old chunks for this url+source then insert fresh
        await chunks_coll.delete_many({"url": url, "source": source})

        chunks = chunker.chunk_text(
            text,
            metadata={"url": url, "title": title, "source": source},
        )
        if not chunks:
            continue

        docs = []
        for i, c in enumerate(chunks[:max_chunks_per_page]):
            content = (c.content or "").strip()
            if not content:
                continue
            docs.append(
                {
                    "source": source,
                    "url": url,
                    "title": title,
                    "chunk_index": int(getattr(c, "index", i)),
                    "content": content,
                    "created_at": now,
                }
            )
        if docs:
            await chunks_coll.insert_many(docs)
            chunks_upserted += len(docs)

    return {"pages_upserted": pages_upserted, "chunks_upserted": chunks_upserted}


async def search_url_kb(
    db: Any,
    *,
    query: str,
    source: Optional[str] = None,
    top_k: int = 5,
    max_scan: int = 200,
) -> List[Dict[str, Any]]:
    """Keyword search over Mongo `url_kb_chunks`."""
    terms = _normalize_query(query)
    if not terms:
        return []

    q: Dict[str, Any] = {}
    if source:
        q["source"] = source

    # Cheap prefilter: OR regex for any term (case-insensitive)
    or_clauses = []
    for t in terms[:8]:
        try:
            or_clauses.append({"content": {"$regex": re.escape(t), "$options": "i"}})
        except Exception:
            continue
    if or_clauses:
        q["$or"] = or_clauses

    coll = db["url_kb_chunks"]
    cursor = coll.find(q, projection={"_id": 0}).limit(int(max_scan))
    rows = await cursor.to_list(length=int(max_scan))

    scored: List[Tuple[float, Dict[str, Any]]] = []
    for r in rows:
        score = _score_text(r.get("content") or "", terms)
        if score <= 0:
            continue
        scored.append((score, r))

    scored.sort(key=lambda x: x[0], reverse=True)
    out = []
    for score, r in scored[: int(top_k)]:
        out.append(
            {
                "source": r.get("source"),
                "url": r.get("url"),
                "title": r.get("title"),
                "content": r.get("content"),
                "score": float(score),
            }
        )
    return out


def _normalize_url(url: str) -> str:
    p = urlparse(url)
    norm = f"{p.scheme}://{p.netloc}{p.path}"
    if norm.endswith("/") and len(p.path) > 1:
        norm = norm[:-1]
    return norm


def _same_domain(a: str, b: str) -> bool:
    return urlparse(a).netloc == urlparse(b).netloc


def _is_page_url(url: str) -> bool:
    path = (urlparse(url).path or "").lower()
    skip_ext = (
        ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
        ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".ico",
        ".zip", ".rar", ".tar", ".gz", ".mp3", ".mp4", ".avi", ".mov",
        ".css", ".js", ".json", ".xml",
    )
    return not any(path.endswith(x) for x in skip_ext)


async def _fetch_page(url: str, client: httpx.AsyncClient) -> Optional[Dict[str, Any]]:
    try:
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/123.0.0.0 Safari/537.36"
            )
        }
        r = await client.get(url, headers=headers, follow_redirects=True, timeout=30.0)
        r.raise_for_status()
        if "text/html" not in (r.headers.get("content-type") or "").lower():
            return None
        soup = BeautifulSoup(r.text, "lxml")
        title = (soup.title.string or "").strip() if soup.title else str(r.url)

        links: List[str] = []
        for a in soup.find_all("a", href=True):
            href = a.get("href") or ""
            links.append(urljoin(str(r.url), href))

        for bad in soup(["script", "style", "nav", "footer", "header", "aside", "noscript", "form"]):
            bad.decompose()
        main = soup.find("main") or soup.find("article") or soup.body or soup
        text = main.get_text(separator="\n", strip=True)
        lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
        cleaned = "\n".join(lines)
        if not cleaned:
            return None
        return {"url": str(r.url), "title": title, "text": cleaned, "links": links}
    except Exception:
        return None


async def crawl_site_urlkb(start_url: str, max_depth: int = 1, max_pages: int = 50) -> List[Dict[str, str]]:
    """Lightweight crawler used by URL-KB endpoints (independent of SQL models)."""
    start = _normalize_url(start_url)
    queue: List[Tuple[str, int]] = [(start, 0)]
    seen = set()
    out: List[Dict[str, str]] = []

    async with httpx.AsyncClient() as client:
        while queue and len(out) < max_pages:
            url, depth = queue.pop(0)
            if url in seen:
                continue
            seen.add(url)
            if not _is_page_url(url):
                continue
            if not _same_domain(url, start):
                continue
            page = await _fetch_page(url, client)
            if not page:
                continue
            out.append({"url": page["url"], "title": page["title"], "text": page["text"]})
            if depth < max_depth:
                for link in page.get("links", []):
                    n = _normalize_url(link)
                    if n not in seen and _same_domain(n, start) and _is_page_url(n):
                        queue.append((n, depth + 1))
    return out

