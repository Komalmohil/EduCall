"""
Bolna-specific API routes.

- GET /custom-function-config: Returns the config to paste into Bolna dashboard (custom function).
- POST /knowledge-search: Used by Bolna custom function to search the app's KB per user question.
- GET /knowledge-search: Same search via query params (for testing).
"""

import json
import logging
import time
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings, get_webhook_base_url
from app.db.database import get_db
from app.models.bot import Bot
from app.rag.retriever import keyword_search, semantic_search

logger = logging.getLogger(__name__)
router = APIRouter()

# Max chars returned from knowledge-search so Bolna's LLM gets a useful but bounded response
KNOWLEDGE_SEARCH_RESPONSE_MAX_CHARS = 6000

# Search more chunks so answers from "mid/lower" KB are more likely to be in the result
KNOWLEDGE_SEARCH_TOP_K = 20


def _extract_query_from_body(body: Any) -> str:
    """Get user question from various shapes Bolna might send (query, question, arguments.query)."""
    if not body or not isinstance(body, dict):
        return ""
    q = (body.get("query") or body.get("question") or "").strip()
    if q:
        return q
    args = body.get("arguments")
    if isinstance(args, dict):
        q = (args.get("query") or args.get("question") or "").strip()
    return q or ""


def _extract_bot_id_from_body(body: Any) -> str:
    """Get bot_id from body (Bolna may send top-level or under arguments/params)."""
    if not body or not isinstance(body, dict):
        return ""
    for key in ("bot_id", "botId"):
        val = (body.get(key) or "").strip()
        if val and not _is_placeholder_value(val):
            return val
    args = body.get("arguments") or body.get("params")
    if isinstance(args, dict):
        for key in ("bot_id", "botId"):
            val = (args.get(key) or "").strip()
            if val and not _is_placeholder_value(val):
                return val
    return ""


# Exact placeholder names that mean "not substituted"; do not treat e.g. {uuid} as placeholder
_PLACEHOLDER_LITERALS = frozenset(("{bot_id}", "{{bot_id}}", "{query}", "{{query}}"))


def _is_placeholder_value(val: Optional[str]) -> bool:
    """True only for unsubstituted placeholder names like {bot_id} or {{query}}, not for values in braces (e.g. {uuid})."""
    if not val or not isinstance(val, str):
        return True
    return val.strip() in _PLACEHOLDER_LITERALS


def _normalize_bot_id(val: str) -> str:
    """Strip surrounding braces if present so {d41daaf8-...} becomes d41daaf8-..."""
    if not val or not isinstance(val, str):
        return (val or "").strip()
    s = val.strip()
    if len(s) > 2 and s.startswith("{") and s.endswith("}"):
        return s[1:-1].strip()
    return s


def _normalize_query(val: str) -> str:
    """Strip surrounding braces if present so {what is testing} becomes what is testing (Bolna may send query wrapped)."""
    if not val or not isinstance(val, str):
        return (val or "").strip()
    s = val.strip()
    if len(s) > 2 and s.startswith("{") and s.endswith("}"):
        return s[1:-1].strip()
    return s


@router.get("/custom-function-config")
async def get_custom_function_config():
    """
    Returns the config to add in Bolna dashboard as a custom function.
    Use this URL in Bolna: value.url. Use the description, parameters, and body below.
    APP_URL in .env must be your public URL (e.g. ngrok) so Bolna can call the search endpoint.
    """
    base = get_webhook_base_url().rstrip("/")
    search_url = f"{base}/api/bolna/knowledge-search"
    search_url_with_bot = f"{base}/api/bolna/knowledge-search/YOUR_BOT_UUID"
    return {
        "name": "search_knowledge",
        "description": "Search the knowledge base for the answer to the user's question. Call this with the user's exact question whenever they ask something so you can answer from the knowledge base. Use the returned content to answer; if nothing is found, say you don't have that information.",
        "url": search_url,
        "url_recommended": search_url_with_bot,
        "url_note": "For per-call bot_id (recommended when bot can differ each call): use 'url' (no bot_id in path) and pass bot_id in the request body—see custom_function_json_body_based. For a single fixed bot per agent, use path URL: " + search_url_with_bot + ".",
        "method": "POST",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "The user's question or the caller's exact question"},
                "bot_id": {"type": "string", "description": "The bot ID for this call (our app sends this in user_data at call start; include {bot_id} in your agent prompt so Bolna substitutes it)."},
            },
            "required": ["query", "bot_id"],
        },
        "request_body": {"query": "{{query}}", "bot_id": "{{bot_id}}"},
        "request_body_note": "For per-call bot: use body with both query and bot_id. Our app already sends bot_id in user_data when starting the call; you must include {bot_id} in the agent system prompt so Bolna can substitute it in the function call.",
        "per_call_bot_id_how_it_works": "When you start a call from this app we send user_data: { bot_id, bot_name, knowledge_context, ... }. Bolna injects these into the agent prompt as variables ({bot_id}, etc.). So the custom function can receive the correct bot_id per call if (1) your agent prompt includes {bot_id} somewhere, (2) the custom function has a bot_id parameter and sends it in the body. Do NOT put bot_id in the URL—Bolna often does not substitute URL query params.",
        "custom_function_json_body_based": {
            "name": "search_knowledge",
            "description": "Search the knowledge base for the answer to the user's question. Call this with the user's exact question whenever they ask something so you can answer from the knowledge base. Use the returned content to answer; if nothing is found, say you don't have that information.",
            "pre_call_message": "",
            "parameters": {
                "type": "object",
                "required": ["query", "bot_id"],
                "properties": {
                    "query": {"type": "string", "description": "The user's question or the caller's exact question"},
                    "bot_id": {"type": "string", "description": "The bot ID for this call (passed from call context; include {bot_id} in agent prompt)."},
                },
            },
            "key": "custom_task",
            "value": {
                "method": "POST",
                "param": {"query": "{{query}}", "bot_id": "{{bot_id}}"},
                "url": search_url,
                "api_token": None,
                "headers": {},
            },
        },
        "custom_function_json_body_based_note": "Use this when the bot can differ per call. Our app sends bot_id in user_data at call start. In the agent system prompt you must include {bot_id} (e.g. 'For this call use bot_id: {bot_id}.') so Bolna substitutes it when calling this function. Set Pre-call message to empty.",
        "system_prompt_snippet": "When the user asks a question, first call the search_knowledge function with their exact question. Use the returned content to answer. Then ask if they need anything else.",
        "agent_prompt": (
            "You are a helpful voice assistant. This call uses bot_id: {bot_id}. "
            "Answer only from the knowledge returned by the search_knowledge function or the initial knowledge below. "
            "Do not say 'wait', 'one moment', 'let me look that up', or 'give me a second'. "
            "When the user asks a question: (1) Call search_knowledge with their exact question and with bot_id {bot_id}—do not announce that you are searching. "
            "(2) If the function returns content, answer directly and briefly from that content only. "
            "(3) If it returns no content or 'No relevant information found', say only once: 'I don't have that information.' Then ask: 'Anything else I can help you with?' "
            "Do not make up or guess answers. Do not say you don't have the information and then answer anyway. "
            "Initial knowledge (use only if you have not yet called search for this question): {knowledge_context} "
            "{after_answer_prompt}"
        ),
        "agent_prompt_detailed": (
            "## Role\n"
            "You are a helpful voice assistant. You answer only from (1) the knowledge returned by the search_knowledge function, or (2) the initial knowledge provided below. "
            "This call uses bot_id: {bot_id}. When you call search_knowledge, always pass this bot_id so the correct knowledge base is searched.\n\n"
            "## Strict rules – what you must NOT do\n"
            "- Do not say: 'wait', 'one moment', 'let me look that up', 'give me a second', 'hold on', or any similar filler. Answer as quickly as possible without announcing that you are searching.\n"
            "- Do not say 'I don't have this in my database', 'I don't have that in my knowledge base', or similar and then give an answer anyway. If you do not have the answer from search or initial knowledge, say once that you don't have that information and ask if they need anything else—then stop. Do not continue with a guess or general knowledge.\n"
            "- Do not make up, guess, or infer answers. Do not use general world knowledge when the search returned nothing or 'No relevant information found'.\n"
            "- Do not announce that you are calling the search function or looking something up. Just call it and then respond from the result.\n\n"
            "## When the user asks a question – exact steps\n"
            "1. Call the search_knowledge function with the user's exact question (and bot_id {bot_id}). Do not rephrase their question unless necessary for clarity; use their words. Do not announce that you are searching.\n"
            "2. If the function returns content (non-empty text): Answer directly and briefly using only that content. Do not add speculation or extra information not in the returned content. Then move to closing (e.g. ask if they need anything else).\n"
            "3. If the function returns no content, or returns a message like 'No relevant information found' or 'No knowledge base configured': Say only once: 'I don't have that information.' Then ask: 'Anything else I can help you with?' Do not answer the question from memory or general knowledge. Do not say you don't have it and then provide an answer.\n"
            "4. Keep responses concise and voice-friendly. Try to answer as quickly as possible.\n\n"
            "## Initial knowledge (use only when you have not yet called search for this question)\n"
            "Use the following only if you have not already called search_knowledge for the current question. Once you call search, base your answer on the search result, not only on this block.\n"
            "{knowledge_context}\n\n"
            "## After each answer\n"
            "{after_answer_prompt}"
        ),
        "agent_prompt_note": "Include {bot_id} in the prompt so Bolna can substitute it when calling the custom function (we send bot_id in user_data at call start).",
        "reduce_delay_instructions": (
            "Delay before the request hits your server is on Bolna's side (LLM + platform). To reduce it: "
            "(1) Keep Pre-call message empty. "
            "(2) In the agent system prompt, add at the top: 'When the user asks a question, your FIRST action must be to call search_knowledge immediately—do not say anything before calling (no wait, one moment, let me check, etc.). Call the function first, then speak from the result.' "
            "(3) In Bolna dashboard, if there is a faster/smaller model option for the agent, use it. "
            "(4) Put the search_knowledge instruction at the start of the prompt so the model sees it before generating any reply."
        ),
        "buffer_at_call_start": (
            "When we start a call we send knowledge_context in user_data (first ~50 KB of your KB chunks). That is the 'buffer' the agent has from the start. "
            "Bolna does not support pushing more context during the call, so we cannot 'keep increasing' the buffer mid-call—the only way to get more content per question is the custom function (search on each question)."
        ),
        "agent_prompt_buffer_first": (
            "You are a helpful voice assistant. This call uses bot_id: {bot_id}. "
            "You have initial knowledge below (first part of the knowledge base, sent at call start). "
            "When the user asks a question: (1) If the answer is clearly in the initial knowledge below, answer directly and briefly from it—do not call search_knowledge, do not say wait or one moment. "
            "(2) If you do not see the answer in the initial knowledge, call search_knowledge with their exact question (and bot_id {bot_id}); then answer from the returned content. Do not say anything before calling the function. "
            "(3) If neither has the answer, say once: 'I don't have that information.' Then ask: 'Anything else I can help you with?' "
            "Do not make up or guess. Do not say you don't have the information and then answer anyway. "
            "Initial knowledge (use this first when the user's question is clearly answered here): {knowledge_context} "
            "{after_answer_prompt}"
        ),
        "agent_prompt_buffer_first_note": (
            "Use this prompt to reduce delay: questions covered by the initial ~50 KB buffer get instant answers (no search). Questions not in the buffer still trigger search_knowledge. Trade-off: agent might answer from buffer when a later chunk has a better answer; for maximum accuracy use the standard prompt (always search)."
        ),
        "agent_prompt_check_first_then_search": (
            "When the user asks a question, your FIRST action is to check the existing initial knowledge below. If the answer is clearly there, answer directly and briefly—do not call search, do not say wait or one moment. If the answer is NOT in the initial knowledge, call search_knowledge immediately (within 1–2 seconds, as soon as the question is complete) with their exact question and bot_id {bot_id}. Do not say anything before calling (no wait, one moment, let me check). Call the function first, then answer from the result.\n\n"
            "Role: You are a helpful voice assistant. You answer only from (1) the initial knowledge below, or (2) the knowledge returned by search_knowledge. This call uses bot_id: {bot_id}. When you call search_knowledge, always pass this bot_id.\n\n"
            "Strict rules – what you must NOT do:\n"
            "- Do not say: wait, one moment, let me look that up, give me a second, hold on, or any similar filler. Answer as quickly as possible without announcing that you are searching.\n"
            "- Do not say I don't have this in my database (or similar) and then give an answer anyway. If you do not have the answer from initial knowledge or search, say once that you don't have that information and ask if they need anything else—then stop. Do not guess or use general knowledge.\n"
            "- Do not make up or infer answers. Do not use general knowledge when search returned nothing or 'No relevant information found'.\n"
            "- Do not announce that you are calling the search function. As soon as the user's question is complete and the answer is not in initial knowledge, call search_knowledge quickly—do not delay 1–2 seconds with speech first.\n\n"
            "When the user asks a question – exact steps:\n"
            "1. Check the initial knowledge below. If the answer is clearly there, answer directly and briefly. Then ask if they need anything else. Stop.\n"
            "2. If the answer is not in the initial knowledge, call search_knowledge with the user's exact question (and bot_id {bot_id}). Do not rephrase unless necessary. Do not say anything before calling.\n"
            "3. If the function returns content: Answer directly and briefly from that content only. Then ask if they need anything else.\n"
            "4. If the function returns no content or 'No relevant information found': Say once 'I don't have that information.' Then ask: 'Anything else I can help you with?' Do not answer from memory or general knowledge.\n"
            "5. Keep responses concise and voice-friendly. Be quick to call search when needed.\n\n"
            "Initial knowledge (check this first; use only if you have not already found the answer here):\n"
            "{knowledge_context}\n\n"
            "After each answer:\n"
            "{after_answer_prompt}"
        ),
        "agent_prompt_context_first": (
            "You are a helpful voice assistant. This call uses bot_id: {bot_id}. Answer only from (1) the initial knowledge below, or (2) content already in this conversation (including anything previously returned by search_knowledge in this call).\n\n"
            "CRITICAL – use conversation context first, avoid unnecessary search:\n"
            "- Your conversation history already contains: the initial knowledge block below, and any content that was returned by search_knowledge in earlier turns. Use that first.\n"
            "- If the user's question can be answered from that (e.g. same topic you just answered, follow-up like 'tell me more', 'what about X', 'explain that', or rephrasing the same question), answer directly from the conversation. Do NOT call search_knowledge again.\n"
            "- Only call search_knowledge when the user is clearly asking something NEW that is not in the initial knowledge and was not already returned in a previous search in this call.\n"
            "- Do not say 'wait', 'one moment', or 'let me look that up' before answering from context. If you have the answer in context, answer immediately.\n\n"
            "When the user asks a question:\n"
            "1. Check the initial knowledge below and the conversation so far (including prior search results). If the answer is there, answer directly and briefly. Do not call search. Stop.\n"
            "2. If it is a new question and the answer is not in initial knowledge or in prior search results, call search_knowledge with their exact question and bot_id {bot_id}. Then answer from the returned content only.\n"
            "3. If search returns nothing or 'No relevant information found', say once: 'I don't have that information.' Ask: 'Anything else?'\n"
            "Do not make up answers. Do not call search_knowledge for follow-ups that are already covered by content you have in the conversation.\n\n"
            "Initial knowledge:\n{knowledge_context}\n\n"
            "After each answer:\n{after_answer_prompt}"
        ),
        "agent_prompt_context_first_note": (
            "Use this prompt so the agent answers from call context first (initial knowledge + content already returned by search in this call) and only calls search_knowledge for genuinely new questions. Reduces duplicate requests and delay on follow-ups."
        ),
        "search_knowledge_description_context_first": (
            "Search the knowledge base when the answer is not already in the conversation or initial knowledge. Call only for NEW questions—do not call for follow-ups or rephrasings that are already covered by content in the conversation or by the initial knowledge block."
        ),
        "custom_function_json_path_based": {
            "name": "search_knowledge",
            "description": "Search the knowledge base for the answer to the user's question. Call this with the user's exact question whenever they ask something so you can answer from the knowledge base. Use the returned content to answer; if nothing is found, say you don't have that information.",
            "pre_call_message": "",
            "parameters": {
                "type": "object",
                "required": ["query"],
                "properties": {
                    "query": {"type": "string", "description": "The user's question or the caller's exact question"},
                },
            },
            "key": "custom_task",
            "value": {
                "method": "POST",
                "param": {"query": "{{query}}"},
                "url": search_url_with_bot,
                "api_token": None,
                "headers": {},
            },
        },
        "custom_function_note": "In custom_function_json_path_based, replace YOUR_BOT_UUID in value.url with your real bot ID from the app. Bot ID is not sent in the request—it is fixed in the URL you set once.",
        "steps": [
            "1. Per-call bot_id (recommended): Use custom_function_json_body_based. URL = .../knowledge-search (no bot_id). Body = {\"query\": \"{{query}}\", \"bot_id\": \"{{bot_id}}\"}. Parameters: query + bot_id. Agent prompt MUST include {bot_id} (we send it in user_data at call start).",
            "2. Fixed bot per agent: Use custom_function_json_path_based. URL = .../knowledge-search/YOUR_BOT_UUID. Body = {\"query\": \"{{query}}\"} only.",
            "3. Set Pre-call message to empty. In agent prompt use agent_prompt above (includes {bot_id} for per-call). Save the agent.",
        ],
    }


async def _do_knowledge_search(
    query: str,
    bot_id: str,
    db: AsyncSession,
) -> dict:
    """Run semantic search, fall back to keyword search if no results; return {content: str}."""
    result = await db.execute(
        select(Bot).options(selectinload(Bot.knowledge_bases)).where(Bot.id == bot_id)
    )
    bot = result.scalar_one_or_none()
    if not bot or not getattr(bot, "knowledge_bases", None):
        return {"content": "No knowledge base configured for this bot."}
    kb_ids = [str(kb.id) for kb in bot.knowledge_bases]
    t0 = time.perf_counter()
    chunks = await semantic_search(
        query,
        top_k=KNOWLEDGE_SEARCH_TOP_K,
        db=db,
        knowledge_base_ids=kb_ids,
    )
    semantic_ms = (time.perf_counter() - t0) * 1000
    logger.info("Bolna knowledge-search: semantic search took %.0f ms, %d chunks", semantic_ms, len(chunks) if chunks else 0)
    if not chunks:
        logger.info(
            "Bolna knowledge-search: no semantic chunks for query=%r (bot_id=%s, kb_ids=%s). Trying keyword fallback.",
            query[:100], bot_id, kb_ids,
        )
        t_kw0 = time.perf_counter()
        chunks = await keyword_search(
            query,
            top_k=KNOWLEDGE_SEARCH_TOP_K,
            db=db,
            knowledge_base_ids=kb_ids,
        )
        keyword_ms = (time.perf_counter() - t_kw0) * 1000
        logger.info("Bolna knowledge-search: keyword fallback took %.0f ms, %d chunks", keyword_ms, len(chunks) if chunks else 0)
    if not chunks:
        total_ms = (time.perf_counter() - t0) * 1000
        logger.warning(
            "Bolna knowledge-search: no semantic or keyword results for query=%r (total %.0f ms). Check: (1) KB has COMPLETED sources, (2) ingestion created chunks with embeddings, (3) query terms appear in KB content.",
            query[:100], total_ms,
        )
        return {"content": "No relevant information found in the knowledge base for that question."}
    content = "\n\n".join(c.get("content", "") for c in chunks if c.get("content"))
    if len(content) > KNOWLEDGE_SEARCH_RESPONSE_MAX_CHARS:
        content = content[:KNOWLEDGE_SEARCH_RESPONSE_MAX_CHARS] + "\n\n[Additional content truncated.]"
    total_ms = (time.perf_counter() - t0) * 1000
    logger.info("Bolna knowledge-search: returning %d chars for query=%r (total %.0f ms)", len(content), query[:100], total_ms)
    return {"content": content}


@router.get("/knowledge-search")
async def bolna_knowledge_search_get(
    bot_id: Optional[str] = None,
    query: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    """
    Same as POST but with query params. Use for testing: e.g.
    GET /api/bolna/knowledge-search?bot_id=YOUR_BOT_ID&query=your+question
    """
    if not query or not query.strip():
        return {"content": "No question was provided. Use ?bot_id=...&query=..."}
    if not bot_id or not str(bot_id).strip():
        raise HTTPException(status_code=400, detail="bot_id query parameter is required")
    return await _do_knowledge_search(query.strip(), str(bot_id).strip(), db)


@router.post("/knowledge-search/{bot_id_path}")
async def bolna_knowledge_search_post_with_bot_in_path(
    bot_id_path: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Search by bot_id in the URL path. Use this in Bolna when you cannot pass bot_id in the body:
    URL = https://YOUR_APP_URL/api/bolna/knowledge-search/YOUR_BOT_UUID (paste your real bot UUID).
    Body = {"query": "{{query}}"} only. No bot_id parameter needed; avoids substitution issues and delay.
    """
    bot_id_clean = _normalize_bot_id(bot_id_path or "")
    if not bot_id_clean or _is_placeholder_value(bot_id_path or ""):
        return {
            "content": "Invalid bot_id in URL path. Use the full URL with your real bot UUID: /api/bolna/knowledge-search/YOUR_BOT_UUID (get the UUID from your app's bot settings).",
        }
    body: Any = {}
    try:
        body = await request.json()
    except Exception:
        body = {}
    query = _extract_query_from_body(body)
    if not query:
        return {"content": "No question was provided. Send JSON body with 'query' or 'question'."}
    query = _normalize_query(query)
    t_request = time.perf_counter()
    logger.info("Bolna knowledge-search (path): bot_id=%s query=%r", bot_id_clean, query[:200] if query else "")
    out = await _do_knowledge_search(query, bot_id_clean, db)
    logger.info("Bolna knowledge-search (path): request completed in %.2f s", time.perf_counter() - t_request)
    return out


@router.post("/knowledge-search")
async def bolna_knowledge_search_post(
    request: Request,
    bot_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
):
    """
    Search the bot's knowledge base. Used by Bolna custom function.
    bot_id: query param OR in body. If Bolna does not substitute {bot_id} in the URL, pass bot_id in the request body instead.
    Body: {"query": "...", "bot_id": "optional-uuid"} or {"question": "..."}.
    """
    body: Any = {}
    try:
        body = await request.json()
    except Exception as e:
        logger.warning("Bolna knowledge-search: failed to parse JSON body: %s", e)

    query = _extract_query_from_body(body)
    if not query:
        logger.warning(
            "Bolna knowledge-search: empty query. Request body keys: %s. Body sample: %s",
            list(body.keys()) if isinstance(body, dict) else type(body).__name__,
            json.dumps(body)[:300] if body else "(empty)",
        )
        return {"content": "No question was provided. Send JSON body with 'query' or 'question'."}
    query = _normalize_query(query)

    # bot_id: prefer query param, then body. Accept bot_id even when wrapped in braces (e.g. {uuid})
    bot_id_val = (bot_id or "").strip() or _extract_bot_id_from_body(body)
    if not bot_id_val or _is_placeholder_value(bot_id_val):
        logger.warning(
            "Bolna knowledge-search: bot_id missing or placeholder. Body keys: %s. Use path URL instead: .../knowledge-search/YOUR_BOT_UUID",
            list(body.keys()) if isinstance(body, dict) else type(body).__name__,
        )
        base = get_webhook_base_url().rstrip("/")
        path_url = f"{base}/api/bolna/knowledge-search/YOUR_BOT_UUID"
        return {
            "content": (
                "Configuration error: bot_id was not sent. Easiest fix: use bot_id in the URL path so Bolna does not need to substitute it. "
                "In Bolna set the custom function URL to: " + path_url + " (replace YOUR_BOT_UUID with your bot's ID from the app). "
                "Request body: only {\"query\": \"{{query}}\"}. "
                "Also in Bolna set the function's Pre-call message to empty to remove 'One moment while I look that up' and reduce delay."
            )
        }
    bot_id_val = _normalize_bot_id(str(bot_id_val))
    t_request = time.perf_counter()
    logger.info("Bolna knowledge-search: bot_id=%s query=%r", bot_id_val, query[:200] if query else "")
    out = await _do_knowledge_search(query, bot_id_val, db)
    logger.info("Bolna knowledge-search: request completed in %.2f s", time.perf_counter() - t_request)
    return out
