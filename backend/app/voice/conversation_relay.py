"""
Twilio Conversation Relay WebSocket handler.

Conversation Relay replaces Media Streams: Twilio handles STT (Google) and TTS (Google)
on their edge, sending transcripts to us as JSON. We run RAG + LLM and stream text tokens
back. This eliminates Deepgram endpointing delay and TTS latency, cutting perceived latency
from ~2s to ~700-900ms.

Protocol (Twilio → Server):
  {"type":"setup", "callSid":"CA...", "from":"...", "to":"...", ...}
  {"type":"prompt", "voicePrompt":"user text", "last":true}   ← final transcript
  {"type":"interrupt", ...}                                    ← user barged in
  {"type":"dtmf", "digit":"1"}

Protocol (Server → Twilio):
  {"type":"text", "token":"Hello, how can I help?", "last":false}  ← stream chunk
  {"type":"text", "token":"", "last":true}                         ← final (Twilio plays)
  {"type":"end"}                                                    ← hang up
"""

import asyncio
import json
import logging
import time
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from fastapi import WebSocket, WebSocketDisconnect
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.config import settings
from app.db.database import AsyncSessionLocal
from app.utils.twilio_credentials import resolve_twilio_credentials
from app.models.bot import Bot, PromptType
from app.models.conversation import Conversation, ConversationState, Message
from app.models.lead import Lead
from app.core.bot_prompts import get_bot_prompt_content, DEFAULT_FALLBACK, DEFAULT_GREETING
from app.api.routes.schedule import (
    create_booking_via_calendar_checked,
    update_lead_booking_from_voice,
    is_weekend,
    create_booking_record,
    _slot_start_utc,
)
from app.utils.admin_scope import resolve_admin_id_from_conversation
from app.voice.voice_booking_parse import (
    parse_booking_date,
    parse_booking_date_openai,
    parse_booking_time,
    parse_booking_time_openai,
)

logger = logging.getLogger(__name__)

_CR_SPECULATIVE_CACHE_TTL_S = 30


class ConversationRelayHandler:
    """
    Handles a Twilio Conversation Relay WebSocket session.
    No audio, no STT, no TTS — just RAG + LLM, text in/out.
    """

    def __init__(self, websocket: WebSocket, conversation_id: str):
        self.websocket = websocket
        self.conversation_id = conversation_id
        self.call_sid: Optional[str] = None

        self._knowledge_base_ids: Optional[List[str]] = None
        self._bot_id: Optional[str] = None
        self._bot_voice_name: Optional[str] = None

        self.message_history: List[dict] = []
        self._responding = False
        self._barge_in_requested = False
        self._pending_transcript: Optional[str] = None

        # Groq client reuse (avoids per-turn TCP/TLS handshake)
        self._groq_client = None
        self._warmup_done = False
        self._warmup_started = False
        self._warmup_task: Optional[asyncio.Task] = None

        # KB preload (whole KB in memory for faster RAG)
        self._kb_chunks_cache: Optional[List[Dict[str, Any]]] = None

        # System prompt cache
        self._cached_system_prompt_no_kb: Optional[str] = None
        self._cached_system_prompt_with_kb: Optional[str] = None

        # Speculative RAG (run RAG on interim transcripts so it's ready when final arrives)
        self._speculative_rag_cache: Dict[str, Tuple[Optional[str], float]] = {}
        self._speculative_rag_task: Optional[asyncio.Task] = None

        # Voice booking flow
        self._booking_step: Optional[str] = None
        self._booking_data: Dict[str, str] = {}

        # Timing
        self._t_question_complete: Optional[float] = None

    # ─── Main loop ──────────────────────────────────────────────────────────

    async def handle_connection(self):
        """Accept and process the WebSocket session."""
        await self.websocket.accept()
        logger.info("ConversationRelay connected: %s", self.conversation_id)
        try:
            async for raw in self.websocket.iter_text():
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                await self._handle_message(msg)
        except WebSocketDisconnect:
            logger.info("ConversationRelay disconnected: %s", self.conversation_id)
        except Exception as exc:
            logger.error("ConversationRelay error: %s", exc)
        finally:
            asyncio.create_task(self._save_conversation_summary())

    async def _handle_message(self, msg: dict):
        t = msg.get("type")
        if t == "setup":
            await self._on_setup(msg)
        elif t == "prompt":
            await self._on_prompt(msg)
        elif t == "interrupt":
            await self._on_interrupt(msg)
        elif t == "dtmf":
            pass  # not used
        elif t == "error":
            logger.warning("ConversationRelay error from Twilio: %s", msg.get("description"))

    # ─── Event handlers ─────────────────────────────────────────────────────

    async def _on_setup(self, msg: dict):
        self.call_sid = msg.get("callSid")
        logger.info("ConversationRelay setup: conversation=%s call=%s", self.conversation_id, self.call_sid)

        # Kick off KB preload + Groq warmup so they're ready before user speaks
        if not self._warmup_started:
            self._warmup_started = True
            self._warmup_task = asyncio.create_task(self._warmup_services())

        # Send greeting (Twilio converts to speech via Google TTS)
        greeting = await self._get_greeting_text()
        await self._send_text(greeting.strip())
        logger.info("ConversationRelay greeting sent: %s", greeting[:80])

        # Record assistant greeting in history
        self.message_history.append({"role": "assistant", "content": greeting.strip()})
        asyncio.create_task(self._save_message(greeting.strip(), "assistant"))

    async def _on_prompt(self, msg: dict):
        """Receive user transcript from Twilio's Google STT."""
        user_text = (msg.get("voicePrompt") or "").strip()
        is_final = msg.get("last", True)

        if not user_text:
            return

        # Speculative RAG on interim transcripts (run RAG early so it's cached when final arrives)
        if not is_final:
            words = user_text.split()
            if len(words) >= 4:
                asyncio.create_task(self._run_speculative_rag(user_text))
            return

        # Final transcript
        self._t_question_complete = time.perf_counter()
        logger.info("ConversationRelay transcript (final): %s", user_text)

        if self._responding:
            self._pending_transcript = user_text
            logger.info("ConversationRelay: queued transcript (busy): %s", user_text[:60])
            return

        asyncio.create_task(self._process_user_input(user_text))

    async def _on_interrupt(self, msg: dict):
        """User barged in — Twilio already stopped playing. Stop our LLM stream."""
        logger.info("ConversationRelay: user interrupted")
        self._barge_in_requested = True

    # ─── Warmup ─────────────────────────────────────────────────────────────

    async def _warmup_services(self):
        """Warm up Groq + RAG KB preload in parallel before first user question."""
        try:
            async def _groq_warmup():
                groq_key = getattr(settings, "groq_api_key", None)
                if (getattr(settings, "voice_llm_provider", "openai") or "").lower() == "groq" and groq_key:
                    try:
                        from groq import AsyncGroq
                        gc = AsyncGroq(api_key=groq_key)
                        await gc.chat.completions.create(
                            model=getattr(settings, "voice_groq_model", "llama-3.1-8b-instant"),
                            messages=[{"role": "user", "content": "Say OK"}],
                            max_tokens=5,
                        )
                        self._groq_client = gc  # Reuse warmed-up connection for all turns
                        logger.debug("ConversationRelay: Groq warmed up")
                    except Exception as e:
                        logger.debug("ConversationRelay: Groq warm-up skipped: %s", e)

            async def _rag_warmup():
                try:
                    kb_ids = await self._get_knowledge_base_ids()
                    if kb_ids and getattr(settings, "voice_preload_kb_on_call", True):
                        from app.rag.retriever import load_kb_chunks_for_voice
                        async with AsyncSessionLocal() as db:
                            self._kb_chunks_cache = await load_kb_chunks_for_voice(
                                db,
                                knowledge_base_ids=kb_ids,
                                max_chunks=getattr(settings, "voice_preload_kb_max_chunks", 800),
                            )
                        logger.info("ConversationRelay: KB preloaded (%d chunks)", len(self._kb_chunks_cache or []))
                except Exception as e:
                    logger.debug("ConversationRelay: KB preload failed: %s", e)

            async def _embedding_warmup():
                """Warm up the OpenAI embedding HTTP client — first call takes ~1.5s (TCP+TLS handshake)."""
                try:
                    from app.rag.embedder import Embedder
                    await Embedder().embed_single("warmup")
                    logger.debug("ConversationRelay: embedding client warmed up")
                except Exception as e:
                    logger.debug("ConversationRelay: embedding warmup skipped: %s", e)

            await asyncio.gather(_groq_warmup(), _rag_warmup(), _embedding_warmup())

            # Semantic warmup: run a real Groq call with the actual system prompt so
            # Turn 1 TTFT is near-zero (model has seen the prompt structure before).
            if self._groq_client is not None:
                try:
                    voice_model = getattr(settings, "voice_groq_model", "llama-3.1-8b-instant")
                    system_prompt = await self._build_voice_system_prompt(has_kb_context=bool(self._kb_chunks_cache))
                    await self._groq_client.chat.completions.create(
                        model=voice_model,
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": "Hi"},
                        ],
                        max_tokens=3,
                    )
                    logger.debug("ConversationRelay: semantic warm-up done")
                except Exception as e:
                    logger.debug("ConversationRelay: semantic warm-up skipped: %s", e)

            self._warmup_done = True
            logger.info("ConversationRelay: warm-up completed")
        except Exception as e:
            logger.warning("ConversationRelay: warm-up failed: %s", e)

    # ─── Core processing ─────────────────────────────────────────────────────

    async def _process_user_input(self, user_text: str):
        """RAG → LLM → stream text tokens to Twilio (Twilio does TTS)."""
        self._responding = True
        self._barge_in_requested = False
        t_start = time.perf_counter()

        try:
            # Wait for warmup if still running (first question only)
            if self._warmup_started and self._warmup_task and not self._warmup_done:
                try:
                    await asyncio.wait_for(self._warmup_task, timeout=6.0)
                except asyncio.TimeoutError:
                    logger.warning("ConversationRelay: warm-up timeout on first question")

            logger.info("ConversationRelay processing: %s", user_text)
            asyncio.create_task(self._save_message(user_text, "user"))
            self.message_history.append({"role": "user", "content": user_text})

            # ── Booking flow ──────────────────────────────────────────────
            if self._booking_step is not None:
                reply = await self._handle_booking_step(user_text)
                if reply:
                    await self._send_text(reply)
                    asyncio.create_task(self._save_message(reply, "assistant"))
                    self.message_history.append({"role": "assistant", "content": reply})
                return

            if self._is_booking_intent(user_text):
                lead_info = await self._get_lead_for_booking()
                if lead_info:
                    self._booking_data = dict(lead_info)
                    self._booking_step = "date"
                    reply = "I'd be happy to help you schedule. What date would you like? You can say tomorrow, or a date like 25-02-2026."
                else:
                    self._booking_step = "name"
                    self._booking_data = {}
                    reply = "I'd be happy to help you schedule. What's your full name?"
                await self._send_text(reply)
                asyncio.create_task(self._save_message(reply, "assistant"))
                self.message_history.append({"role": "assistant", "content": reply})
                return

            # ── Escalation ────────────────────────────────────────────────
            if self._is_escalation_intent(user_text):
                redirected = await self._redirect_call_to_escalation()
                if redirected:
                    return
                fallback = await self._get_fallback_text()
                await self._send_text(fallback)
                asyncio.create_task(self._save_message(fallback, "assistant"))
                self.message_history.append({"role": "assistant", "content": fallback})
                return

            # ── Normal: RAG + LLM ─────────────────────────────────────────
            effective_query = self._get_effective_query(user_text)
            if effective_query != user_text and self.message_history and self.message_history[-1]["role"] == "user":
                self.message_history[-1]["content"] = effective_query

            t_rag_start = time.perf_counter()
            rag_context = await self._get_rag_context_with_speculative(effective_query or user_text)
            logger.info("ConversationRelay RAG %.2fs", time.perf_counter() - t_rag_start)

            has_kb = bool(rag_context and rag_context.strip())
            system_prompt = await self._build_voice_system_prompt(has_kb_context=has_kb)
            messages = [{"role": "system", "content": system_prompt}]
            voice_history = getattr(settings, "voice_history_messages", 4)
            messages.extend(self.message_history[-voice_history:])
            if effective_query and messages[-1].get("role") == "user":
                messages[-1] = {"role": "user", "content": effective_query}

            if has_kb:
                messages.append({
                    "role": "system",
                    "content": f"Knowledge base (use this to answer):\n\n{rag_context}",
                })
            else:
                fallback = await self._get_fallback_text()
                logger.warning("ConversationRelay: no RAG context — using fallback")
                await self._send_text(fallback)
                asyncio.create_task(self._save_message(fallback, "assistant"))
                self.message_history.append({"role": "assistant", "content": fallback})
                return

            # Stream LLM response → Twilio text tokens
            t_llm_start = time.perf_counter()
            ai_response = await self._stream_llm_to_twilio(messages)
            logger.info(
                "ConversationRelay done | RAG=%.2fs LLM=%.2fs total=%.2fs",
                t_rag_start and (t_llm_start - t_rag_start),
                time.perf_counter() - t_llm_start,
                time.perf_counter() - t_start,
            )

            if ai_response:
                logger.info("ConversationRelay response: %s", ai_response[:120])
                asyncio.create_task(self._save_message(ai_response, "assistant"))
                self.message_history.append({"role": "assistant", "content": ai_response})

        except Exception as exc:
            logger.error("ConversationRelay _process_user_input error: %s", exc)
            try:
                await self._send_text("I'm having a technical issue. Please try again.")
            except Exception:
                pass
        finally:
            total_s = time.perf_counter() - t_start
            if self._t_question_complete:
                gap_ms = round((time.perf_counter() - self._t_question_complete) * 1000)
                logger.info("ConversationRelay gap (transcript→first audio): %d ms | total: %.2fs", gap_ms, total_s)
                self._t_question_complete = None

            self._responding = False
            self._barge_in_requested = False

            pending = self._pending_transcript
            self._pending_transcript = None
            if pending and pending.strip():
                last_user = next((m["content"] for m in reversed(self.message_history) if m["role"] == "user"), None)
                if last_user and " ".join(pending.lower().split()) == " ".join(last_user.lower().split()):
                    logger.info("ConversationRelay: skipping duplicate pending transcript")
                else:
                    logger.info("ConversationRelay: processing queued transcript")
                    asyncio.create_task(self._process_user_input(pending))

    # ─── LLM streaming ───────────────────────────────────────────────────────

    async def _stream_llm_to_twilio(self, messages: list) -> str:
        """Stream LLM tokens to Twilio as text messages. Returns full response."""
        llm_provider = (getattr(settings, "voice_llm_provider", "openai") or "openai").lower()
        groq_key = getattr(settings, "groq_api_key", None)
        max_tokens = getattr(settings, "voice_llm_max_tokens", 180)
        temperature = getattr(settings, "voice_llm_temperature", 0.2)

        stream = None
        full_content = ""

        # ── Groq ──────────────────────────────────────────────────────────
        if llm_provider == "groq" and groq_key:
            try:
                from groq import AsyncGroq
                if self._groq_client is None:
                    self._groq_client = AsyncGroq(api_key=groq_key)
                voice_model = getattr(settings, "voice_groq_model", "llama-3.1-8b-instant")
                logger.info("ConversationRelay LLM: Groq (%s)", voice_model)
                stream = await self._groq_client.chat.completions.create(
                    model=voice_model,
                    messages=messages,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    stream=True,
                )
            except Exception as e:
                logger.warning("ConversationRelay: Groq failed (%s), falling back to OpenAI", e)
                llm_provider = "openai"

        # ── OpenAI fallback ───────────────────────────────────────────────
        if stream is None:
            from openai import AsyncOpenAI
            client = AsyncOpenAI(api_key=settings.openai_api_key)
            voice_model = getattr(settings, "voice_openai_model", "gpt-4o-mini")
            logger.info("ConversationRelay LLM: OpenAI (%s)", voice_model)
            stream = await client.chat.completions.create(
                model=voice_model,
                messages=messages,
                max_tokens=max_tokens,
                temperature=temperature,
                stream=True,
            )

        # ── Stream tokens → Twilio ────────────────────────────────────────
        buffer = ""
        first_token_logged = False
        t_stream_start = time.perf_counter()

        try:
            async for chunk in stream:
                if self._barge_in_requested:
                    logger.info("ConversationRelay: LLM stream aborted (barge-in)")
                    break
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta.content or ""
                if not delta:
                    continue
                buffer += delta
                full_content += delta

                if not first_token_logged:
                    first_token_logged = True
                    logger.info("ConversationRelay LLM TTFT: %.2fs", time.perf_counter() - t_stream_start)

                # Send on sentence boundaries so Twilio TTS can start immediately
                sent = await self._flush_sentence_buffer(buffer, last=False)
                if sent:
                    buffer = buffer[len(sent):]

        except Exception as e:
            logger.error("ConversationRelay: LLM stream error: %s", e)

        # Send remaining buffer + mark as last
        if buffer.strip() and not self._barge_in_requested:
            await self._send_text(buffer.strip(), last=True)
        elif not self._barge_in_requested:
            # Send empty last to signal completion
            await self._send_text("", last=True)

        return full_content.strip()

    async def _flush_sentence_buffer(self, buffer: str, last: bool) -> str:
        """
        If buffer contains a complete sentence (ends with . ! ?), send it.
        Returns the portion sent (so caller can remove it from buffer).
        """
        for i, ch in enumerate(buffer):
            if ch in ".!?" and (i + 1 >= len(buffer) or buffer[i + 1] in " \n\t"):
                sentence = buffer[: i + 1].strip()
                if len(sentence) >= 3:
                    await self._send_text(sentence, last=last)
                    return buffer[: i + 1]
        return ""

    # ─── Send to Twilio ───────────────────────────────────────────────────────

    async def _send_text(self, token: str, last: bool = True):
        """Send a text token to Twilio. Twilio converts to speech via configured TTS provider."""
        try:
            await self.websocket.send_text(json.dumps({
                "type": "text",
                "token": token,
                "last": last,
            }))
        except Exception as e:
            logger.debug("ConversationRelay: send_text failed: %s", e)

    async def _send_end(self, reason: str = "goodbye"):
        """Hang up the call."""
        try:
            await self.websocket.send_text(json.dumps({"type": "end", "reason": reason}))
        except Exception:
            pass

    # ─── RAG ────────────────────────────────────────────────────────────────

    async def _get_rag_context_with_speculative(self, query: str) -> Optional[str]:
        """RAG with speculative cache: check cache first, fall back to live search."""
        from app.rag.retriever import normalize_query_speech_synonyms, expand_query_for_followup

        # Fix STT mishearings for keyword/semantic search
        q = normalize_query_speech_synonyms(query)

        # Add last assistant turn so follow-up questions recall relevant chunks
        last_assistant = next(
            (m["content"] for m in reversed(self.message_history) if m["role"] == "assistant"),
            None,
        )
        if last_assistant:
            q = expand_query_for_followup(q, normalize_query_speech_synonyms(last_assistant))
        q = normalize_query_speech_synonyms(q)

        # Speculative cache
        norm_key = " ".join(q.strip().lower().split())
        now = time.time()
        if norm_key in self._speculative_rag_cache:
            ctx, ts = self._speculative_rag_cache.pop(norm_key)
            if ctx is not None and (now - ts) < _CR_SPECULATIVE_CACHE_TTL_S:
                logger.info("ConversationRelay: RAG from speculative cache")
                return ctx

        return await self._get_rag_context(q)

    async def _get_rag_context(self, query: str) -> Optional[str]:
        """Fetch KB context for the query."""
        try:
            from app.rag.retriever import get_rag_context_for_voice
            kb_ids = await self._get_knowledge_base_ids()
            timeout = getattr(settings, "voice_rag_timeout_seconds", 1.5)
            keyword_t = min(0.45, timeout * 0.35)
            semantic_t = max(0.5, timeout - keyword_t)
            async with AsyncSessionLocal() as db:
                return await get_rag_context_for_voice(
                    query,
                    db=db,
                    keyword_timeout=keyword_t,
                    semantic_timeout=semantic_t,
                    top_k=3,
                    max_chunks=20,
                    knowledge_base_ids=kb_ids,
                    keyword_first=getattr(settings, "voice_rag_keyword_first", True),
                    semantic_max_chunks_to_score=getattr(settings, "voice_rag_semantic_max_chunks", 25),
                    preloaded_chunks=self._kb_chunks_cache,
                )
        except Exception as e:
            logger.error("ConversationRelay: RAG error: %s", e)
            return None

    async def _run_speculative_rag(self, text: str) -> None:
        """Run RAG in background on interim transcript; cache result for when final arrives."""
        from app.rag.retriever import normalize_query_speech_synonyms, expand_query_for_followup
        # Use the same key expansion as _get_rag_context_with_speculative so cache always hits
        q = normalize_query_speech_synonyms(text)
        last_assistant = next(
            (m["content"] for m in reversed(self.message_history) if m["role"] == "assistant"),
            None,
        )
        if last_assistant:
            q = expand_query_for_followup(q, normalize_query_speech_synonyms(last_assistant))
        q = normalize_query_speech_synonyms(q)
        norm = " ".join(q.strip().lower().split())
        if not norm or norm in self._speculative_rag_cache:
            return
        try:
            ctx = await self._get_rag_context(q)
            self._speculative_rag_cache[norm] = (ctx, time.time())
        except Exception:
            pass

    # ─── Bot / KB resolution ─────────────────────────────────────────────────

    async def _get_knowledge_base_ids(self) -> Optional[List[str]]:
        if self._knowledge_base_ids is not None:
            return self._knowledge_base_ids
        try:
            async with AsyncSessionLocal() as db:
                conv = (await db.execute(
                    select(Conversation).where(Conversation.id == self.conversation_id)
                )).scalar_one_or_none()
                if not conv or not conv.bot_id:
                    self._knowledge_base_ids = []
                    return self._knowledge_base_ids
                self._bot_id = conv.bot_id
                bot = (await db.execute(
                    select(Bot).options(selectinload(Bot.knowledge_bases)).where(Bot.id == conv.bot_id)
                )).scalar_one_or_none()
                if not bot:
                    self._knowledge_base_ids = []
                    return self._knowledge_base_ids
                self._bot_voice_name = (bot.nickname or bot.name or "").strip() or None
                self._knowledge_base_ids = [str(kb.id) for kb in (bot.knowledge_bases or [])]
                logger.info("ConversationRelay: %d KB(s) for bot %s", len(self._knowledge_base_ids), self._bot_id)
                return self._knowledge_base_ids
        except Exception as e:
            logger.warning("ConversationRelay: KB resolution failed: %s", e)
            self._knowledge_base_ids = []
            return self._knowledge_base_ids

    async def _get_greeting_text(self) -> str:
        if self._bot_id is None:
            await self._get_knowledge_base_ids()
        try:
            async with AsyncSessionLocal() as db:
                return await get_bot_prompt_content(db, self._bot_id, PromptType.GREETING)
        except Exception:
            return DEFAULT_GREETING

    async def _get_fallback_text(self) -> str:
        if self._bot_id is None:
            await self._get_knowledge_base_ids()
        try:
            async with AsyncSessionLocal() as db:
                return await get_bot_prompt_content(db, self._bot_id, PromptType.FALLBACK)
        except Exception:
            return DEFAULT_FALLBACK

    # ─── System prompt ────────────────────────────────────────────────────────

    async def _build_voice_system_prompt(self, has_kb_context: bool) -> str:
        """Same prompt logic as twilio_stream — cached per call."""
        cached = self._cached_system_prompt_with_kb if has_kb_context else self._cached_system_prompt_no_kb
        if cached is not None:
            return cached

        fallback_text = await self._get_fallback_text()
        base = None
        if self._bot_id is None:
            await self._get_knowledge_base_ids()
        if self._bot_id:
            try:
                async with AsyncSessionLocal() as db:
                    base = await get_bot_prompt_content(db, self._bot_id, PromptType.SYSTEM)
            except Exception:
                base = None

        if not base or not base.strip():
            if self._bot_voice_name:
                base = (
                    f"You are {self._bot_voice_name}, the AI voice assistant. "
                    f'When you greet the caller or introduce yourself, use the name "{self._bot_voice_name}".'
                )
            else:
                base = "You are an AI voice assistant."

        voice_rules = """

You are on a live phone call. Voice-specific rules:
- Start with one clear sentence; add 1–3 more sentences if needed to fully answer.
- Answer directly. No intros ("Great question...", "It sounds like..."). Go straight to the answer.
- Say the answer once only. End with one brief phrase (e.g. "Anything else?").
- Use 2–4 short sentences when the question needs a complete answer. Do not cut important details.
- Stay professional and friendly. If they ask to schedule or speak to a human, offer to help.
- If the last user message looks like a continuation of the one before, answer the combined question.
- If the user said something that sounds like a speech recognition error, interpret in context."""

        base = (base.strip() + voice_rules).strip()

        if has_kb_context:
            result = (
                base
                + "\n- You have been given knowledge base content below. Answer ONLY from that text."
                + " Never invent facts not in the text. If the answer is not in the text, say you don't have that information."
                + ' After your answer, end with one short phrase like "Anything else?"'
            )
            self._cached_system_prompt_with_kb = result
        else:
            result = (
                base
                + "\n- You have no knowledge base content. Say only: "
                + fallback_text.replace("\n", " ").strip()
                + " Do not use general knowledge or invent information."
            )
            self._cached_system_prompt_no_kb = result

        return result

    # ─── Query helpers ────────────────────────────────────────────────────────

    def _get_effective_query(self, text: str) -> str:
        """Merge short follow-up fragments with previous question for better RAG results."""
        if not self.message_history:
            return text
        prev_user = next(
            (m["content"] for m in reversed(self.message_history) if m["role"] == "user"),
            None,
        )
        if not prev_user:
            return text
        # Very short follow-up ending in ? → merge
        if len(text) <= 50 and text.endswith("?") and len(prev_user) > 10:
            return f"{prev_user.rstrip(' .?')} {text.lstrip()}"
        # Continuation starts (e.g. "and what about...")
        continuation_starts = ("in ", "and ", "for ", "by ", "with ", "to ", "or ", "like ", "such as ")
        if any(text.lower().startswith(p) for p in continuation_starts) and len(text) <= 100:
            return f"{prev_user.rstrip(' .?')} {text.lstrip()}"
        return text

    # ─── Booking flow ─────────────────────────────────────────────────────────

    def _is_booking_intent(self, text: str) -> bool:
        t = text.lower().strip()
        if not t or len(t) > 200:
            return False
        keywords = (
            "book", "schedule", "scheduling", "make an appointment", "set up a meeting",
            "want to book", "want to schedule", "like to schedule", "like to book",
            "schedule a call", "book a call", "schedule a meeting", "book a meeting",
            "book a schedule", "schedule a", "reschedule", "set up a call",
        )
        return any(k in t for k in keywords)

    def _is_escalation_intent(self, text: str) -> bool:
        t = text.lower().strip().rstrip(".,!?")
        if not t or len(t) > 200:
            return False
        phrases = (
            "connect me to a human", "speak to a human", "talk to a human",
            "connect me to an agent", "speak to an agent", "talk to an agent",
            "real person", "live agent", "human agent", "human representative",
            "operator", "representative",
        )
        if any(p in t for p in phrases):
            return True
        return (
            any(r in t for r in ("connect", "transfer", "speak", "talk", "want", "need", "get me"))
            and any(w in t for w in ("human", "agent", "person", "representative", "operator"))
        )

    async def _get_lead_for_booking(self) -> Optional[Dict[str, str]]:
        try:
            async with AsyncSessionLocal() as db:
                conv = (await db.execute(
                    select(Conversation).where(Conversation.id == self.conversation_id)
                )).scalar_one_or_none()
                if not conv or not conv.lead_id:
                    return None
                lead = (await db.execute(select(Lead).where(Lead.id == conv.lead_id))).scalar_one_or_none()
                if not lead or not (lead.name and lead.email):
                    return None
                return {"name": lead.name.strip(), "email": lead.email.strip()}
        except Exception as e:
            logger.warning("ConversationRelay: get_lead_for_booking failed: %s", e)
            return None

    async def _handle_booking_step(self, user_text: str) -> Optional[str]:
        step = self._booking_step
        text = user_text.strip()
        if not text:
            return "I didn't catch that. Please try again."
        if step == "name":
            self._booking_data["name"] = text
            self._booking_step = "email"
            return "What's your email address?"
        if step == "email":
            if "@" not in text or len(text) < 5:
                return "Please say a valid email address."
            self._booking_data["email"] = text
            self._booking_step = "date"
            return "What date would you like? You can say tomorrow or a date like 25-02-2026."
        if step == "date":
            parsed_date = parse_booking_date(text)
            if not parsed_date and getattr(settings, "openai_api_key", None):
                oa_model = getattr(settings, "voice_openai_model", None) or "gpt-4o-mini"
                parsed_date = await parse_booking_date_openai(
                    text, api_key=settings.openai_api_key, model=oa_model
                )
            if not parsed_date:
                logger.info("ConversationRelay: date parse failed for %r", text[:120])
                return (
                    "I didn't catch the date. Please say it again — for example, April seventh twenty twenty six, "
                    "seven April twenty twenty six, or twenty twenty six dash zero four dash zero seven."
                )
            if is_weekend(parsed_date):
                return "That's a weekend. Please choose a weekday (Monday to Friday)."
            self._booking_data["date"] = parsed_date
            self._booking_step = "time"
            return "What time would you prefer? For example, ten A M, two P M, or fourteen thirty."
        if step == "time":
            parsed_t = parse_booking_time(text)
            if not parsed_t and getattr(settings, "openai_api_key", None):
                oa_model = getattr(settings, "voice_openai_model", None) or "gpt-4o-mini"
                parsed_t = await parse_booking_time_openai(
                    text, api_key=settings.openai_api_key, model=oa_model
                )
            if not parsed_t:
                logger.info("ConversationRelay: time parse failed for %r", text[:120])
                return "I didn't catch the time. Please say something like ten A M, two P M, or fourteen hundred."
            self._booking_data["time"] = parsed_t
            # Attempt to create calendar booking (keep _booking_step/_booking_data until success)
            name = self._booking_data.get("name", "")
            email = self._booking_data.get("email", "")
            book_date = self._booking_data.get("date", "")
            book_time = self._booking_data.get("time", "")
            try:
                async with AsyncSessionLocal() as db:
                    conv = (await db.execute(
                        select(Conversation).where(Conversation.id == self.conversation_id)
                    )).scalar_one_or_none()
                    admin_id = await resolve_admin_id_from_conversation(db, conv) if conv else None
                    payload = {
                        "name": name,
                        "email": email,
                        "date": book_date,
                        "time": book_time,
                    }
                    if conv and (conv.caller_phone or "").strip():
                        payload["phone"] = conv.caller_phone.strip()
                    elif conv and conv.lead_id:
                        lead_row = (
                            await db.execute(select(Lead).where(Lead.id == conv.lead_id))
                        ).scalar_one_or_none()
                        if lead_row and (lead_row.phone or "").strip():
                            payload["phone"] = str(lead_row.phone).strip()
                    success, cal_msg, booking_link = await create_booking_via_calendar_checked(
                        db, payload, admin_id=admin_id
                    )
                    if success:
                        await update_lead_booking_from_voice(
                            self.conversation_id, payload, booking_link=booking_link
                        )
                        calendar_tz = getattr(settings, "google_calendar_timezone", None) or "Asia/Kolkata"
                        slot_utc = _slot_start_utc(book_date, book_time, calendar_tz)
                        lead_id_after = None
                        if conv.lead_id:
                            lead_id_after = str(conv.lead_id)
                        if slot_utc:
                            await create_booking_record(
                                db,
                                name=name,
                                email=email,
                                booking_slot_start_utc=slot_utc,
                                source="voice_phone",
                                lead_id=lead_id_after,
                                admin_id=admin_id,
                                phone=payload.get("phone"),
                                booking_link=booking_link,
                            )
                        await db.commit()
                        logger.info(
                            "ConversationRelay: booking OK %s %s for conversation=%s",
                            book_date,
                            book_time,
                            self.conversation_id,
                        )
                        self._booking_step = None
                        self._booking_data = {}
                        return (
                            f"Your meeting has been booked for {book_date} at {book_time}. "
                            "You'll receive a confirmation email shortly. Is there anything else?"
                        )
                    logger.warning(
                        "ConversationRelay: calendar booking failed: %s (conversation=%s)",
                        cal_msg,
                        self.conversation_id,
                    )
                    short = (cal_msg or "Could not complete booking.")[:200]
                    return (
                        f"I couldn't complete the booking: {short} "
                        "Would you like to try another date or time?"
                    )
            except Exception as e:
                logger.exception("ConversationRelay: booking failed: %s", e)
            return (
                "Sorry, something went wrong while saving the booking. "
                "Please try again with a different time, or call us back. Is there anything else?"
            )
        return None

    # ─── Escalation ──────────────────────────────────────────────────────────

    async def _redirect_call_to_escalation(self) -> bool:
        if not self.call_sid:
            return False
        try:
            async with AsyncSessionLocal() as db:
                cr = await db.execute(
                    select(Conversation.admin_id).where(Conversation.id == self.conversation_id)
                )
                row = cr.first()
                admin_id = str(row[0]) if row and row[0] else None
                sid, token, _ = await resolve_twilio_credentials(db, admin_id)
            if not sid or not token:
                return False
            from twilio.rest import Client as TwilioClient
            client = TwilioClient(sid, token)
            escalate_url = f"{settings.app_url}/api/twilio/escalate/{self.conversation_id}"
            client.calls(self.call_sid).update(url=escalate_url, method="POST")
            logger.info("ConversationRelay: redirected to escalation %s", self.conversation_id)
            return True
        except Exception as e:
            logger.error("ConversationRelay: escalation redirect failed: %s", e)
            return False

    # ─── DB helpers ──────────────────────────────────────────────────────────

    async def _save_message(self, content: str, role: str):
        try:
            async with AsyncSessionLocal() as db:
                db.add(Message(conversation_id=self.conversation_id, role=role, content=content))
                await db.commit()
        except Exception as e:
            logger.error("ConversationRelay: save_message failed: %s", e)

    async def _save_conversation_summary(self):
        try:
            async with AsyncSessionLocal() as db:
                conv = (await db.execute(
                    select(Conversation).where(Conversation.id == self.conversation_id)
                )).scalar_one_or_none()
                if conv and conv.state not in (ConversationState.ENDED, ConversationState.ESCALATING):
                    now = datetime.utcnow()
                    conv.state = ConversationState.ENDED
                    if not conv.ended_at:
                        conv.ended_at = now
                    if conv.started_at and not conv.call_duration:
                        conv.call_duration = int((now - conv.started_at).total_seconds())
                    await db.commit()
        except Exception as e:
            logger.error("ConversationRelay: save_conversation_summary failed: %s", e)


async def handle_conversation_relay(websocket: WebSocket, conversation_id: str):
    """Entry point called from the WebSocket route."""
    handler = ConversationRelayHandler(websocket, conversation_id)
    await handler.handle_connection()
