"""
Twilio Media Stream WebSocket handler.

This module handles real-time audio streams from Twilio calls,
processes them through STT -> LLM -> TTS pipeline, and sends audio back.
"""

import asyncio
import base64
import json
import logging
import re
import time
import httpx
from datetime import datetime, date, timedelta
from typing import Optional, Dict, Any, List, Tuple

from fastapi import WebSocket, WebSocketDisconnect

# Persistent HTTP client for Smallest.ai TTS — reuses TCP connection, saves ~150ms per call
_smallest_http_client: Optional[httpx.AsyncClient] = None

def _get_smallest_http_client() -> httpx.AsyncClient:
    global _smallest_http_client
    if _smallest_http_client is None or _smallest_http_client.is_closed:
        _smallest_http_client = httpx.AsyncClient(timeout=15.0)
    return _smallest_http_client

# Speculative RAG cache TTL seconds (avoid using stale context)
_SPECULATIVE_RAG_CACHE_TTL_S = 30
# Min words in buffer to run speculative RAG (avoid noise)
_SPECULATIVE_RAG_MIN_WORDS = 3
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.db.database import AsyncSessionLocal
from app.utils.twilio_credentials import resolve_twilio_credentials
from app.models.conversation import Conversation, Message, ConversationState
from app.models.bot import Bot
from app.models.lead import Lead
from app.api.routes.schedule import create_booking_via_calendar_checked, update_lead_booking_from_voice, is_weekend, create_booking_record, _slot_start_utc
from app.utils.admin_scope import resolve_admin_id_from_conversation
from app.core.bot_prompts import get_bot_prompt_content, DEFAULT_FALLBACK, DEFAULT_GREETING
from app.models.bot import PromptType

logger = logging.getLogger(__name__)


def _voice_timing_log(step_name: str, elapsed_seconds: float, note: str = "") -> None:
    """Log one voice pipeline step in milliseconds. Only logs when VOICE_TIMING_LOGGING_ENABLED is true (for non-technical debugging)."""
    if not getattr(settings, "voice_timing_logging_enabled", False):
        return
    ms = round(elapsed_seconds * 1000)
    extra = f" — {note}" if note else ""
    logger.info("Voice timing | %s — %d ms%s", step_name, ms, extra)


def _normalize_query_for_speculative(query: str) -> str:
    """Normalize query for speculative RAG cache key (strip, lower, collapse spaces)."""
    if not query or not isinstance(query, str):
        return ""
    return " ".join(query.strip().lower().split())


# Phrases that get a fixed short reply (no RAG, no LLM). Normalized: lower, strip, no trailing punctuation.
_VOICE_GENERIC_PHRASES = frozenset({
    "hello", "hi", "hey", "howdy", "yo", "hiya", "heya",
    "good morning", "good afternoon", "good evening", "good day",
    "how are you", "how are you doing", "what's up", "whats up", "how's it going", "hows it going",
    "hey there", "hi there", "hello there",
    "good to hear you", "nice to hear you",
    "yes", "yeah", "yep", "ok", "okay", "alright",
})


def _is_generic_voice_query(text: str) -> bool:
    """True if the user message is a generic greeting/short phrase that should get a fixed reply (no RAG/LLM)."""
    if not text or not text.strip():
        return False
    normalized = re.sub(r"[?!.,]+$", "", text.strip().lower())
    normalized = " ".join(normalized.split())
    return normalized in _VOICE_GENERIC_PHRASES


def _topic_for_no_info(user_text: str) -> str:
    """Extract a short topic phrase from the user message for the 'no information' reply."""
    if not user_text or not user_text.strip():
        return "that"
    t = user_text.strip()
    # "What is X?" / "Tell me about X" -> "X"
    for prefix in ("what is ", "what's ", "who is ", "who's ", "tell me about ", "explain ", "define "):
        if t.lower().startswith(prefix):
            rest = t[len(prefix):].strip()
            if rest:
                return rest.split(".")[0].split("?")[0].strip() or "that"
    # First few words as fallback (max 4 words)
    words = t.split()[:4]
    return " ".join(words) if words else "that"


class TwilioStreamHandler:
    """
    Handles Twilio Media Stream WebSocket connections.
    
    Flow:
    1. Receive audio from Twilio (mulaw 8kHz)
    2. Send to Deepgram for STT
    3. Process transcript with LLM
    4. Generate response with TTS
    5. Send audio back to Twilio
    """
    
    def __init__(self, websocket: WebSocket, conversation_id: str):
        self.websocket = websocket
        self.conversation_id = conversation_id
        self.stream_sid: Optional[str] = None
        self.call_sid: Optional[str] = None
        self.is_connected = False
        self.audio_buffer = bytearray()
        self.transcript_buffer = ""
        self.last_transcript_time = 0
        self.is_speaking = False  # Track if AI is currently speaking
        self._responding = False  # True from start of RAG/LLM until we finish speaking; blocks new transcripts so answers don't lag
        self._pending_transcript: Optional[str] = None  # queue one transcript while responding; process after we finish speaking
        self.deepgram_ws = None
        self.message_history = []
        self._openai_client = None  # Reused after warm-up to avoid first-request delay
        self._groq_client = None  # Reused after warm-up to avoid per-turn TCP/TLS cost
        self._warmup_done = False
        self._warmup_started = False
        self._warmup_task: Optional[asyncio.Task] = None
        self._knowledge_base_ids: Optional[List[str]] = None  # Bot's linked KBs; fetched on first RAG use
        self._bot_id: Optional[str] = None  # Resolved from conversation for prompt/fallback
        self._bot_voice_name: Optional[str] = None  # Name/nickname for this call so the user hears a consistent identity (e.g. "Alex")
        # Voice-call booking: use lead name/email, collect date & time only, then POST to schedule webhook
        self._booking_step: Optional[str] = None  # "name" | "email" | "date" | "time" | None
        self._booking_data: Dict[str, str] = {}
        # Merge consecutive final transcripts so long questions aren't split (e.g. "How can I hire developer" + "from India through your team?")
        self._final_merge_buffer = ""
        self._final_merge_task: Optional[asyncio.Task] = None
        # Speculative RAG: run RAG on current merge buffer while waiting for more finals; cache result for when flush runs
        self._speculative_rag_cache: Dict[str, Tuple[Optional[str], float]] = {}  # normalized_query -> (rag_context, timestamp)
        self._speculative_rag_task: Optional[asyncio.Task] = None
        # Preloaded KB: whole KB loaded at call start so RAG runs in-memory (faster queries, no DB per question)
        self._kb_chunks_cache: Optional[List[Dict[str, Any]]] = None
        # Barge-in: user spoke while we're speaking; clear playback and stop sending TTS
        self._barge_in_requested = False
        # Delay metric: question complete -> first audio (set at start of _process_user_input; logged in _send_audio_to_twilio)
        self._t_question_complete: Optional[float] = None
        self._answer_start_logged = False
        # Gap (ms) from user stopped speaking to first AI audio; set when first audio is sent (for timing summary)
        self._gap_user_stopped_to_first_audio_s: Optional[float] = None
        # System prompt cache: avoid DB call on every turn (prompt changes rarely during a call)
        self._cached_system_prompt_no_kb: Optional[str] = None
        self._cached_system_prompt_with_kb: Optional[str] = None
        self._admin_id: Optional[str] = None  # for Twilio API (per-admin credentials)

    async def _get_knowledge_base_ids(self) -> Optional[List[str]]:
        """Resolve conversation -> bot -> linked knowledge base IDs so voice RAG searches all attached KBs. Also caches bot name for the caller experience."""
        if self._knowledge_base_ids is not None:
            return self._knowledge_base_ids
        try:
            async with AsyncSessionLocal() as db:
                conv_result = await db.execute(
                    select(Conversation).where(Conversation.id == self.conversation_id)
                )
                conv = conv_result.scalar_one_or_none()
                if conv:
                    aid = await resolve_admin_id_from_conversation(db, conv)
                    if aid:
                        self._admin_id = aid
                if not conv or not conv.bot_id:
                    self._knowledge_base_ids = []
                    return self._knowledge_base_ids
                self._bot_id = conv.bot_id
                bot_result = await db.execute(
                    select(Bot).options(selectinload(Bot.knowledge_bases)).where(Bot.id == conv.bot_id)
                )
                bot = bot_result.scalar_one_or_none()
                if not bot:
                    self._knowledge_base_ids = []
                    return self._knowledge_base_ids
                self._bot_voice_name = (bot.nickname or bot.name or "").strip() or None
                if not bot.knowledge_bases:
                    self._knowledge_base_ids = []
                    return self._knowledge_base_ids
                self._knowledge_base_ids = [str(kb.id) for kb in bot.knowledge_bases]
                logger.info("Voice RAG using %d knowledge base(s): %s", len(self._knowledge_base_ids), self._knowledge_base_ids[:3])
                return self._knowledge_base_ids
        except Exception as e:
            logger.warning("Could not resolve bot KBs for voice RAG: %s", e)
            self._knowledge_base_ids = []
            return self._knowledge_base_ids

    async def _get_fallback_text(self) -> str:
        """Return bot's fallback prompt or default (used when no KB context)."""
        if self._bot_id is None:
            await self._get_knowledge_base_ids()
        try:
            async with AsyncSessionLocal() as db:
                return await get_bot_prompt_content(db, self._bot_id, PromptType.FALLBACK)
        except Exception:
            return DEFAULT_FALLBACK

    async def _get_greeting_text(self) -> str:
        """Return bot's greeting prompt or default (used when call connects)."""
        if self._bot_id is None:
            await self._get_knowledge_base_ids()
        try:
            async with AsyncSessionLocal() as db:
                return await get_bot_prompt_content(db, self._bot_id, PromptType.GREETING)
        except Exception:
            return DEFAULT_GREETING

    async def _get_escalation_text(self) -> str:
        """Return bot's escalation prompt or default (used when transferring to human)."""
        if self._bot_id is None:
            await self._get_knowledge_base_ids()
        try:
            async with AsyncSessionLocal() as db:
                return await get_bot_prompt_content(db, self._bot_id, PromptType.ESCALATION)
        except Exception:
            return "I'm connecting you with a team member who can help further."

    async def _send_greeting(self) -> None:
        """Speak the bot's greeting when the call stream starts (personalized or default)."""
        try:
            greeting = await self._get_greeting_text()
            if greeting and greeting.strip():
                await self._speak_response(greeting.strip())
        except Exception as e:
            logger.warning("Twilio stream: could not send greeting: %s", e)

    async def handle_connection(self):
        """Main handler for the WebSocket connection."""
        await self.websocket.accept()
        self.is_connected = True
        
        logger.info(f"Twilio stream connected: conversation={self.conversation_id}")
        
        try:
            # Start Deepgram connection in background
            deepgram_task = asyncio.create_task(self._connect_deepgram())
            
            # Main message loop
            while self.is_connected:
                try:
                    message = await asyncio.wait_for(
                        self.websocket.receive_text(),
                        timeout=30.0
                    )
                    await self._handle_message(json.loads(message))
                except asyncio.TimeoutError:
                    # Send keep-alive
                    continue
                except WebSocketDisconnect as e:
                    code = getattr(e, "code", None)
                    reason = getattr(e, "reason", "") or ""
                    logger.info(
                        "Twilio stream disconnected: conversation=%s code=%s reason=%s (client or Twilio closed the call)",
                        self.conversation_id,
                        code,
                        reason or "(none)",
                    )
                    break
                    
        except Exception as e:
            logger.error(f"Stream error: {e}")
        finally:
            self.is_connected = False
            if self._final_merge_task and not self._final_merge_task.done():
                self._final_merge_task.cancel()
            if self.deepgram_ws:
                await self.deepgram_ws.close()
            
            # Save conversation summary
            await self._save_conversation_summary()
    
    async def _handle_message(self, message: Dict[str, Any]):
        """Handle incoming Twilio stream messages."""
        event = message.get("event")
        
        if event == "connected":
            logger.info(f"Stream connected: {message}")
            # Start warm-up immediately so it has maximum time before first user question
            if not self._warmup_done and not self._warmup_started:
                self._warmup_started = True
                self._warmup_task = asyncio.create_task(self._warmup_services())
            
        elif event == "start":
            # Stream started - get stream metadata and send personalized greeting
            start_data = message.get("start", {})
            self.stream_sid = start_data.get("streamSid")
            self.call_sid = start_data.get("callSid")
            logger.info(f"Stream started: stream_sid={self.stream_sid}, call_sid={self.call_sid}")
            asyncio.create_task(self._send_greeting())
            
        elif event == "media":
            # Received audio: only send inbound (caller's mic) to Deepgram; skip outbound (our playback echo)
            media_data = message.get("media", {})
            track = media_data.get("track", "inbound")
            if track == "outbound":
                return
            payload = media_data.get("payload", "")
            if payload:
                audio_bytes = base64.b64decode(payload)
                if self.deepgram_ws:
                    await self._send_to_deepgram(audio_bytes)
                    
        elif event == "stop":
            logger.info(f"Stream stopped: {self.conversation_id}")
            self.is_connected = False
            
        elif event == "mark":
            # Audio playback completed
            mark_name = message.get("mark", {}).get("name")
            logger.info(f"Mark received: {mark_name}")
            self.is_speaking = False
    
    async def _connect_deepgram(self):
        """Connect to Deepgram for real-time STT."""
        if not settings.deepgram_api_key:
            logger.warning("Deepgram API key not configured")
            return
            
        import websockets
        
        # Deepgram streaming URL (Deepgram requires utterance_end_ms >= 1000; lower values cause HTTP 400)
        url = "wss://api.deepgram.com/v1/listen"
        utterance_end_ms = max(settings.twilio_utterance_end_ms, 1000)
        if settings.twilio_utterance_end_ms < 1000:
            logger.warning(
                "TWILIO_UTTERANCE_END_MS=%s is below Deepgram minimum 1000; using 1000",
                settings.twilio_utterance_end_ms,
            )
        endpointing_ms = int(getattr(settings, "deepgram_endpointing_ms", 300))
        params = f"?encoding=mulaw&sample_rate=8000&channels=1&model=nova-2&punctuate=true&interim_results=true&utterance_end_ms={utterance_end_ms}&endpointing={endpointing_ms}"
        
        headers = {
            "Authorization": f"Token {settings.deepgram_api_key}",
        }
        
        try:
            async with websockets.connect(url + params, extra_headers=headers) as ws:
                self.deepgram_ws = ws
                logger.info("Connected to Deepgram")
                
                # Listen for transcripts
                async for message in ws:
                    if not self.is_connected:
                        break
                        
                    data = json.loads(message)
                    await self._handle_deepgram_transcript(data)
                    
        except Exception as e:
            logger.error(
                "Deepgram connection error: %s. Voice STT will not work. Check DEEPGRAM_API_KEY in .env and that the backend can reach api.deepgram.com.",
                e,
            )
            self.deepgram_ws = None
    
    async def _send_to_deepgram(self, audio_bytes: bytes):
        """Send audio to Deepgram. Clears deepgram_ws on first failure to avoid log spam."""
        if not self.deepgram_ws:
            return
        try:
            await self.deepgram_ws.send(audio_bytes)
        except Exception as e:
            self.deepgram_ws = None
            logger.warning("Deepgram stream closed, stopping send: %s", e)
    
    async def _flush_final_merge(self):
        """Process merged final transcript(s) after the merge delay. Called by timer."""
        self._final_merge_task = None
        merged = self._final_merge_buffer.strip()
        self._final_merge_buffer = ""
        if not merged:
            return
        logger.info("Deepgram interpreted (merged): %s", merged)
        if self._responding:
            # Barge-in: stop current playback and signal pipeline to exit so we process this soon
            if getattr(settings, "voice_barge_in_enabled", True):
                self._barge_in_requested = True
                await self._clear_twilio_audio_buffer()
            self._pending_transcript = merged
            logger.info("Voice: queued transcript (barge-in; will process after current response stops)")
            return
        self.transcript_buffer = merged
        await self._process_user_input(merged)

    async def _handle_deepgram_transcript(self, data: Dict[str, Any]):
        """Handle transcript from Deepgram. Tolerates different response shapes (dict vs list)."""
        try:
            if isinstance(data, list):
                data = data[0] if data else {}
            if not isinstance(data, dict):
                return
            channel = data.get("channel")
            if channel is None:
                return
            if isinstance(channel, list):
                channel = channel[0] if channel else {}
            if not isinstance(channel, dict):
                return
            alternatives = channel.get("alternatives") or []
            if not alternatives:
                return
            first = alternatives[0]
            transcript = first.get("transcript", "") if isinstance(first, dict) else ""
            is_final = data.get("is_final", False)
            if not transcript:
                return
            logger.info(f"Transcript: {transcript} (final={is_final})")
            # Barge-in: as soon as user says anything while bot is talking, stop playback and process their input
            transcript_stripped = transcript.strip()
            if getattr(settings, "voice_barge_in_enabled", True) and (self.is_speaking or self._responding) and transcript_stripped:
                # Any non-empty speech (final or interim): interrupt immediately so AI stops talking
                self._barge_in_requested = True
                await self._clear_twilio_audio_buffer()
                # Queue this so we process it as soon as current response exits (interim may be all we get)
                self._pending_transcript = transcript_stripped
                logger.info("Voice: barge-in triggered by user: %r", transcript_stripped[:80])
            if is_final and transcript_stripped:
                # Merge consecutive finals so long questions aren't split (wait for more fragments)
                delay = getattr(settings, "twilio_final_merge_delay_seconds", 0.5)
                if self._final_merge_buffer:
                    self._final_merge_buffer += " " + transcript.strip()
                else:
                    self._final_merge_buffer = transcript.strip()
                if self._final_merge_task and not self._final_merge_task.done():
                    self._final_merge_task.cancel()
                # When user interrupted: queue transcript immediately so we process it as soon as response exits (no delay)
                if self._barge_in_requested and self._responding and self._final_merge_buffer.strip():
                    self._pending_transcript = self._final_merge_buffer.strip()
                    self._final_merge_buffer = ""
                    logger.info("Voice: barge-in queued transcript immediately: %r", self._pending_transcript[:60])
                else:
                    self._final_merge_task = asyncio.create_task(self._run_final_merge_after_delay(delay))
                # Speculative RAG: run RAG on current buffer so context is ready when merge timer fires
                if self._speculative_rag_task and not self._speculative_rag_task.done():
                    self._speculative_rag_task.cancel()
                if self._final_merge_buffer.strip():
                    self._speculative_rag_task = asyncio.create_task(self._run_speculative_rag(self._final_merge_buffer))
        except Exception as e:
            logger.error("Error handling transcript: %s", e, exc_info=True)

    async def _run_final_merge_after_delay(self, delay: float):
        """Wait for delay then flush merged final transcript. Catches CancelledError when a new final arrives."""
        try:
            await asyncio.sleep(delay)
            await self._flush_final_merge()
        except asyncio.CancelledError:
            pass
    
    async def _warmup_services(self):
        """
        Warm up OpenAI (chat + TTS) and RAG in parallel so the first user
        question gets a fast response. Runs as soon as WebSocket connects.
        """
        if not settings.openai_api_key:
            self._warmup_started = False
            return
        try:
            from openai import AsyncOpenAI
            self._openai_client = AsyncOpenAI(api_key=settings.openai_api_key)
            # Run chat, TTS, and RAG warm-up in parallel to cut total time by ~half or more
            async def _chat_warmup():
                await self._openai_client.chat.completions.create(
                    model=getattr(settings, "voice_openai_model", "gpt-3.5-turbo"),
                    messages=[{"role": "user", "content": "Say OK"}],
                    max_tokens=5,
                )
            async def _tts_warmup():
                await self._openai_client.audio.speech.create(
                    model=getattr(settings, "openai_tts_model", "tts-1"),
                    voice="nova",
                    input=" ",
                    response_format="mp3",
                )
            async def _rag_warmup():
                try:
                    # Resolve KBs first; optionally preload whole KB into memory for faster RAG during the call
                    kb_ids = await self._get_knowledge_base_ids()
                    if kb_ids and getattr(settings, "voice_preload_kb_on_call", True):
                        try:
                            from app.rag.retriever import load_kb_chunks_for_voice
                            from app.db.database import AsyncSessionLocal
                            async with AsyncSessionLocal() as db:
                                self._kb_chunks_cache = await load_kb_chunks_for_voice(
                                    db,
                                    knowledge_base_ids=kb_ids,
                                    max_chunks=getattr(settings, "voice_preload_kb_max_chunks", 800),
                                )
                        except Exception as preload_err:
                            logger.debug("Voice KB preload failed (will use DB per query): %s", preload_err)
                    await self._get_rag_context("hello")
                except Exception:
                    pass
            async def _groq_warmup():
                groq_key = getattr(settings, "groq_api_key", None)
                if (getattr(settings, "voice_llm_provider", "openai") or "").lower() == "groq" and groq_key:
                    try:
                        from groq import AsyncGroq
                        gc = AsyncGroq(api_key=groq_key)
                        await gc.chat.completions.create(
                            model=getattr(settings, "voice_groq_model", "llama-3.3-70b-versatile"),
                            messages=[{"role": "user", "content": "Say OK"}],
                            max_tokens=5,
                        )
                        self._groq_client = gc  # Reuse warmed-up connection for all turns
                    except Exception as groq_warmup_err:
                        logger.debug("Groq warm-up skipped: %s", groq_warmup_err)
            await asyncio.gather(_chat_warmup(), _tts_warmup(), _rag_warmup(), _groq_warmup())
            self._warmup_done = True
            logger.info("Twilio stream warm-up completed")
        except Exception as e:
            logger.warning("Twilio stream warm-up failed (first reply may be slower): %s", e)
            self._openai_client = None
    
    def _get_effective_query(self, user_text: str) -> str:
        """
        When the user sends a short follow-up (e.g. after a clarification or a fragment from utterance split),
        merge with the previous user message so RAG and the model see the full question. Reduces "answer one behind".
        """
        text = user_text.strip()
        if not text or len(self.message_history) < 2:
            return text
        last = self.message_history[-1]
        if last.get("role") != "assistant":
            return text
        last_assistant = (last.get("content") or "").lower()
        prev_user = None
        for m in reversed(self.message_history[:-1]):
            if m.get("role") == "user":
                prev_user = (m.get("content") or "").strip()
                break
        if not prev_user:
            return text
        # Bot asked for clarification -> merge so we answer the combined question
        clarification_phrases = (
            "clarify", "specify", "what do you mean", "which ", "what you're referring to",
            "what you mean", "what rules", "what topic", "specific topic", "something else",
            "don't have information", "does not specify", "would you like to know more"
        )
        if any(p in last_assistant for p in clarification_phrases) and len(text) <= 120:
            merged = f"{prev_user.rstrip(' .?')} {text.lstrip()}"
            logger.info(f"Voice: merged question (after clarification): {merged[:80]}...")
            return merged
        # Continuation fragment: e.g. "in one time password creation application?" after "What do you test" -> merge
        continuation_starts = ("in ", "and ", "for ", "by ", "with ", "to ", "or ", "like ", "such as ")
        text_lower = text.lower()
        if any(text_lower.startswith(p) for p in continuation_starts) and len(text) <= 100:
            merged = f"{prev_user.rstrip(' .?')} {text.lstrip()}"
            logger.info(f"Voice: merged question (continuation fragment): {merged[:80]}...")
            return merged
        # Very short follow-up (e.g. "X developers?" after "What are the skills of") -> merge so RAG gets full intent
        if len(text) <= 50 and text.endswith("?") and len(prev_user) > 10:
            merged = f"{prev_user.rstrip(' .?')} {text.lstrip()}"
            logger.info(f"Voice: merged question (short follow-up): {merged[:80]}...")
            return merged
        return text

    async def _get_lead_for_booking(self) -> Optional[Dict[str, str]]:
        """Get name and email from the conversation's lead (for outbound calls). Returns None if no lead or missing data."""
        try:
            async with AsyncSessionLocal() as db:
                conv_result = await db.execute(
                    select(Conversation).where(Conversation.id == self.conversation_id)
                )
                conv = conv_result.scalar_one_or_none()
                if not conv or not conv.lead_id:
                    return None
                lead_result = await db.execute(select(Lead).where(Lead.id == conv.lead_id))
                lead = lead_result.scalar_one_or_none()
                if not lead or not (lead.name and lead.email):
                    return None
                return {"name": (lead.name or "").strip(), "email": (lead.email or "").strip()}
        except Exception as e:
            logger.warning("Could not get lead for booking: %s", e)
            return None

    def _is_booking_intent(self, text: str) -> bool:
        """True if the user is asking to book or schedule (start booking flow)."""
        t = text.lower().strip()
        if not t or len(t) > 200:
            return False
        keywords = (
            "book", "schedule", "scheduling", "make an appointment", "set up a meeting",
            "want to book", "want to schedule", "like to schedule", "like to book",
            "schedule a call", "book a call", "schedule a meeting", "book a meeting",
        )
        return any(k in t for k in keywords)

    def _is_escalation_intent(self, text: str) -> bool:
        """True if the user is asking to speak to a human or be transferred to an agent."""
        t = text.lower().strip()
        if not t or len(t) > 200:
            return False
        # Remove common punctuation so "connect me to a human." still matches
        t_clean = t.rstrip(".,!?")
        phrases = (
            "connect me to a human", "connect me to human", "speak to a human",
            "speak to human", "talk to a human", "talk to human", "want a human",
            "need a human", "transfer to a human", "transfer to human",
            "connect me to an agent", "speak to an agent", "talk to an agent",
            "real person", "live agent", "human agent", "human representative",
            "human help", "agent please", "operator", "representative",
            "can't help me", "cannot help me", "someone else", "somebody else",
        )
        if any(p in t_clean for p in phrases):
            return True
        # Fallback: any clear request with connect/transfer/speak + human/agent
        request_words = ("connect", "transfer", "speak", "talk", "want", "need", "get me", "put me")
        target_words = ("human", "agent", "person", "representative", "operator")
        return any(r in t_clean for r in request_words) and any(w in t_clean for w in target_words)

    async def _redirect_call_to_escalation(self) -> bool:
        """Redirect the live Twilio call to the escalate endpoint (conference + agent). Returns True if redirect was sent."""
        if not self.call_sid:
            return False
        try:
            async with AsyncSessionLocal() as db:
                admin_id = self._admin_id
                if admin_id is None and self.conversation_id:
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
            logger.info("Voice: redirected call to escalation %s", self.conversation_id)
            return True
        except Exception as e:
            logger.error("Voice: failed to redirect call to escalation: %s", e)
            return False

    # Default year when user does not provide one (e.g. "25-03" or "03-25")
    _BOOKING_DEFAULT_YEAR = 2026

    def _parse_booking_date(self, text: str) -> Optional[str]:
        """Parse natural date to YYYY-MM-DD. Year defaults to 2026 if missing.
        Supports: YYYY-MM-DD, dd-mm-yyyy, dd-mm, mm-dd, tomorrow, next Monday, etc."""
        t = text.strip().lower()
        today = date.today()

        # YYYY-MM-DD
        m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})\b", t)
        if m:
            try:
                y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
                return date(y, mo, d).strftime("%Y-%m-%d")
            except ValueError:
                pass

        # dd-mm-yyyy or dd/mm/yyyy (day-month-year)
        m = re.match(r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})\b", t)
        if m:
            try:
                d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
                return date(y, mo, d).strftime("%Y-%m-%d")
            except ValueError:
                pass

        # dd-mm-yy or dd/mm/yy (2-digit year -> 20yy)
        m = re.match(r"(\d{1,2})[-/](\d{1,2})[-/](\d{2})\b", t)
        if m:
            try:
                d, mo, yy = int(m.group(1)), int(m.group(2)), int(m.group(3))
                y = 2000 + yy if yy < 100 else yy
                return date(y, mo, d).strftime("%Y-%m-%d")
            except ValueError:
                pass

        # dd-mm or mm-dd (no year -> use default 2026); try dd-mm first, then mm-dd
        m = re.match(r"(\d{1,2})[-/](\d{1,2})\b", t)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            for (d, mo) in [(a, b), (b, a)]:
                try:
                    if 1 <= d <= 31 and 1 <= mo <= 12:
                        return date(self._BOOKING_DEFAULT_YEAR, mo, d).strftime("%Y-%m-%d")
                except ValueError:
                    continue

        if "tomorrow" in t:
            return (today + timedelta(days=1)).strftime("%Y-%m-%d")
        if "today" in t:
            return today.strftime("%Y-%m-%d")
        weekdays = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
        for i, day in enumerate(weekdays):
            if day in t and ("next " in t or "this " in t or t.startswith(day)):
                current = today.weekday()
                target = i
                delta = (target - current) % 7
                if "next " in t and delta == 0:
                    delta = 7
                elif "next " not in t and delta == 0:
                    pass
                d = today + timedelta(days=delta)
                return d.strftime("%Y-%m-%d")
        return None

    def _normalize_openai_date(self, raw: str) -> Optional[str]:
        """Parse various date formats from OpenAI (YYYY-MM-DD, YYYY/MM/DD, DD-MM-YYYY, etc.) to YYYY-MM-DD."""
        raw = (raw or "").strip()
        if not raw or raw.upper() == "NONE":
            return None
        # YYYY-MM-DD
        m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})\b", raw)
        if m:
            try:
                y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
                return date(y, mo, d).strftime("%Y-%m-%d")
            except ValueError:
                pass
        # YYYY/MM/DD
        m = re.match(r"(\d{4})/(\d{1,2})/(\d{1,2})\b", raw)
        if m:
            try:
                y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
                return date(y, mo, d).strftime("%Y-%m-%d")
            except ValueError:
                pass
        # DD-MM-YYYY or DD/MM/YYYY (try day-month and month-day)
        m = re.match(r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})\b", raw)
        if m:
            a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            for (d, mo) in [(a, b), (b, a)]:
                if 1 <= d <= 31 and 1 <= mo <= 12:
                    try:
                        return date(y, mo, d).strftime("%Y-%m-%d")
                    except ValueError:
                        continue
        return None

    async def _parse_booking_date_with_openai(self, text: str) -> Optional[str]:
        """Use OpenAI to parse natural date phrases (e.g. 'five March', 'March 3rd') into YYYY-MM-DD."""
        if not settings.openai_api_key or not text.strip():
            return None
        today = date.today()
        ref = today.strftime("%Y-%m-%d")
        prompt = (
            f"Today's date is {ref}. The user said: \"{text.strip()}\"\n\n"
            "If this refers to a single calendar date, reply with ONLY that date in YYYY-MM-DD format. "
            "Examples: 'five March' or '5 March' -> 2026-03-05; 'three March' -> 2026-03-03; 'tomorrow' -> use today+1. "
            "Use the current year when not specified. Reply with exactly: NONE if not a clear date."
        )
        try:
            client = self._get_openai_client()
            response = await client.chat.completions.create(
                model=getattr(settings, "voice_openai_model", "gpt-3.5-turbo"),
                messages=[{"role": "user", "content": prompt}],
                max_tokens=25,
                temperature=0,
            )
            raw = (response.choices[0].message.content or "").strip()
            return self._normalize_openai_date(raw)
        except Exception as e:
            logger.warning("OpenAI date parse failed: %s", e)
            return None

    def _parse_booking_time(self, text: str) -> Optional[str]:
        """Parse natural time to HH:MM (24h). Accepts 12h (9 AM–7 PM), spoken words, e.g. 'five pm', 'fourteen', 'at 2 pm'."""
        # Normalize: strip "at", punctuation, lowercase
        t = text.strip().lower().replace(".", "")
        t = re.sub(r"^\s*at\s+", "", t)
        t = t.strip()
        if not t:
            return None
        # Do not interpret date phrases (e.g. "five March") as time
        if re.search(r"\b(january|february|march|april|may|june|july|august|september|october|november|december)\b", t):
            return None

        # Spoken number words -> digit (for hour); replace longer first so "fourteen" isn't "4teen"
        WORD_TO_NUM = {
            "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
            "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
            "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
            "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
        }
        for word in sorted(WORD_TO_NUM.keys(), key=len, reverse=True):
            t = re.sub(rf"\b{re.escape(word)}\b", str(WORD_TO_NUM[word]), t)

        has_pm = "pm" in t or "p.m" in t or "p m" in t
        has_am = "am" in t or "a.m" in t or "a m" in t

        def _apply_am_pm(h: int) -> int:
            """Convert 12h to 24h using has_am/has_pm. Only add 12 for 1–11 when PM."""
            if has_pm and 1 <= h <= 11:
                return h + 12
            if has_pm and h == 12:
                return 12  # noon
            if has_am and h == 12:
                return 0  # midnight
            if has_am and 1 <= h <= 11:
                return h
            return h

        # HH:MM or H:MM
        m = re.search(r"(\d{1,2}):(\d{2})\s*(am|pm)?", t, re.I)
        if m:
            h, mi = int(m.group(1)), int(m.group(2))
            if m.group(3):
                if m.group(3).lower() == "pm" and 1 <= h <= 11:
                    h += 12
                elif m.group(3).lower() == "am" and h == 12:
                    h = 0
            else:
                h = _apply_am_pm(h)
            if 0 <= h <= 23 and 0 <= mi <= 59:
                return f"{h:02d}:{mi:02d}"

        # "noon" / "midday"
        if "noon" in t or "midday" in t:
            return "12:00"

        # Single hour: digit or word (already replaced)
        m = re.search(r"(\d{1,2})\s*(?:o'clock|oclock)?\s*(am|pm)?", t, re.I)
        if m:
            h = int(m.group(1))
            if m.group(2):
                if m.group(2).lower() == "pm" and 1 <= h <= 11:
                    h += 12
                elif m.group(2).lower() == "am" and h == 12:
                    h = 0
            elif has_am or has_pm:
                h = _apply_am_pm(h)
            else:
                # Bare number (no am/pm): 1–7 = PM (13–19), 9–12 = AM (9–12), 8 = 08, 13–19 = as-is
                if 1 <= h <= 7:
                    h += 12
                elif h == 8:
                    h = 8
                elif h == 12:
                    h = 12
            if 0 <= h <= 23:
                return f"{h:02d}:00"

        # Just a number (e.g. "14", "fourteen" already -> "14")
        m = re.search(r"\b(\d{1,2})\b", t)
        if m and not (has_am or has_pm):
            h = int(m.group(1))
            if 13 <= h <= 23:
                return f"{h:02d}:00"
            if 1 <= h <= 7:
                return f"{h + 12:02d}:00"
            if 8 <= h <= 12:
                return f"{h:02d}:00"

        return None

    async def _parse_booking_time_with_openai(self, text: str) -> Optional[str]:
        """Use OpenAI to parse natural time phrases (e.g. 'half past three', 'quarter to five') into HH:MM (24h)."""
        if not settings.openai_api_key or not text.strip():
            return None
        # If text looks like a date (e.g. "five March"), don't treat as time
        month_names = r"\b(january|february|march|april|may|june|july|august|september|october|november|december)\b"
        if re.search(month_names, text.strip().lower()):
            return None
        prompt = (
            f"The user said: \"{text.strip()}\"\n\n"
            "We need a time of day (e.g. 2 PM, 10 AM). If the user gave a time, reply with ONLY 24h HH:MM (e.g. 14:30, 09:00). "
            "If they said a date (e.g. a month name) or no clear time, reply exactly: NONE"
        )
        try:
            client = self._get_openai_client()
            response = await client.chat.completions.create(
                model=getattr(settings, "voice_openai_model", "gpt-3.5-turbo"),
                messages=[{"role": "user", "content": prompt}],
                max_tokens=10,
                temperature=0,
            )
            raw = (response.choices[0].message.content or "").strip().upper()
            if raw == "NONE" or not raw:
                return None
            m = re.match(r"(\d{1,2}):(\d{2})\b", raw)
            if m:
                h, mi = int(m.group(1)), int(m.group(2))
                if 0 <= h <= 23 and 0 <= mi <= 59:
                    return f"{h:02d}:{mi:02d}"
            # Allow bare hour e.g. "14"
            m = re.match(r"(\d{1,2})\b", raw)
            if m:
                h = int(m.group(1))
                if 0 <= h <= 23:
                    return f"{h:02d}:00"
            return None
        except Exception as e:
            logger.warning("OpenAI time parse failed: %s", e)
            return None

    async def _handle_booking_step(self, user_text: str) -> Optional[str]:
        """Process one step of voice booking; return next prompt or confirmation. Advances _booking_step and _booking_data."""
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
            return "What date would you like? You can say tomorrow, or date."

        if step == "date":
            parsed = self._parse_booking_date(text)
            if not parsed and settings.openai_api_key:
                parsed = await self._parse_booking_date_with_openai(text)
            if not parsed:
                return "Please say a date."
            if is_weekend(parsed):
                return "We're closed on Saturdays and Sundays. Please choose a weekday, for example Monday to Friday."
            self._booking_data["date"] = parsed
            self._booking_step = "time"
            return "What time? We're available 9 AM to 7 PM, for example 2 PM or 5 PM."

        if step == "time":
            parsed = self._parse_booking_time(text)
            if not parsed and settings.openai_api_key:
                parsed = await self._parse_booking_time_with_openai(text)
            if not parsed:
                return "Please say a time between 9 AM and 7 PM, for example 2 PM or 5 PM."
            self._booking_data["time"] = parsed
            payload = {
                "name": self._booking_data["name"],
                "email": self._booking_data["email"],
                "date": self._booking_data["date"],
                "time": self._booking_data["time"],
            }
            admin_id = None
            if self.conversation_id:
                from sqlalchemy import select
                async with AsyncSessionLocal() as db:
                    conv_result = await db.execute(select(Conversation).where(Conversation.id == self.conversation_id))
                    conv = conv_result.scalar_one_or_none()
                    if conv:
                        admin_id = await resolve_admin_id_from_conversation(db, conv)
                        if (conv.caller_phone or "").strip():
                            payload["phone"] = conv.caller_phone.strip()
                        elif conv.lead_id:
                            lead_result = await db.execute(select(Lead).where(Lead.id == conv.lead_id))
                            lead = lead_result.scalar_one_or_none()
                            if lead and (lead.phone or "").strip():
                                payload["phone"] = lead.phone.strip()
                    success, msg, booking_link = await create_booking_via_calendar_checked(db, payload, admin_id=admin_id)
            else:
                async with AsyncSessionLocal() as db:
                    success, msg, booking_link = await create_booking_via_calendar_checked(db, payload, admin_id=None)
            self._booking_step = None
            self._booking_data = {}
            lead_id = None
            if self.conversation_id and success:
                _, lead_id = await update_lead_booking_from_voice(self.conversation_id, payload, booking_link=booking_link)
            if success:
                calendar_tz = getattr(settings, "google_calendar_timezone", None) or "Asia/Kolkata"
                slot_utc = _slot_start_utc(payload["date"], payload["time"], calendar_tz)
                if slot_utc:
                    async with AsyncSessionLocal() as db:
                        await create_booking_record(
                            db,
                            name=payload["name"],
                            email=payload["email"],
                            booking_slot_start_utc=slot_utc,
                            source="voice_phone",
                            lead_id=lead_id,
                            admin_id=admin_id,
                            phone=payload.get("phone"),
                            booking_link=booking_link,
                        )
                        await db.commit()
            date_str = payload.get("date", "")
            time_str = payload.get("time", "")
            if success:
                logger.info("Voice booking created on calendar: %s", payload)
                return f"Your meeting is scheduled for {date_str} at {time_str}. You'll receive a confirmation shortly. Anything else?"
            logger.error("Voice booking calendar failed: %s", msg)
            return msg or f"Your meeting could not be saved for {date_str} at {time_str}. Please try another time. Anything else?"

        return None

    async def _process_user_input(self, user_text: str):
        """Process user input: handle booking flow or normal LLM response."""
        if not user_text.strip():
            return
        self._barge_in_requested = False
        self._t_question_complete = time.perf_counter()
        self._answer_start_logged = False
        self._responding = True
        reply_start = time.perf_counter()
        # Wait for warm-up so first reply uses pre-warmed OpenAI + TTS + RAG (avoids cold latency)
        if self._warmup_started and self._warmup_task is not None and not self._warmup_done:
            t_warmup_start = time.perf_counter()
            try:
                await asyncio.wait_for(self._warmup_task, timeout=8.0)
                _voice_timing_log("Wait for warm-up (first reply only)", time.perf_counter() - t_warmup_start)
                logger.info("Voice: warm-up completed before first reply")
            except asyncio.TimeoutError:
                logger.warning("Voice: warm-up did not finish in time; first reply may be slower")
            except Exception as e:
                logger.warning("Voice: warm-up wait failed: %s", e)
        logger.info(f"Processing user input: {user_text}")

        # Save user message in all paths (non-blocking: DB write is off critical path)
        asyncio.create_task(self._save_message(user_text, "user"))
        self.message_history.append({"role": "user", "content": user_text})

        # ---- Voice booking flow: collect name, email, date, time then POST to webhook ----
        if self._booking_step is not None:
            ai_response = await self._handle_booking_step(user_text)
            if ai_response:
                await self._save_message(ai_response, "assistant")
                self.message_history.append({"role": "assistant", "content": ai_response})
                await self._speak_response(ai_response)
            _voice_timing_log("Total (question received → response done)", time.perf_counter() - reply_start)
            logger.info("Voice total %.2fs", time.perf_counter() - reply_start)
            self._responding = False
            pending = self._pending_transcript
            self._pending_transcript = None
            if pending and pending.strip():
                logger.info("Voice: processing queued transcript")
                await self._process_user_input(pending)
            return

        # Start booking flow when user asks to book/schedule (use lead name/email, only ask date & time)
        if self._is_booking_intent(user_text):
            lead_info = await self._get_lead_for_booking()
            if lead_info:
                self._booking_data = dict(lead_info)
                self._booking_step = "date"
                ai_response = "I'd be happy to help you schedule. What date would you like? You can say tomorrow, or a date like 25-02-2026 or 25-02."
            else:
                self._booking_step = "name"
                self._booking_data = {}
                ai_response = "I'd be happy to help you schedule. What's your full name?"
            await self._save_message(ai_response, "assistant")
            self.message_history.append({"role": "assistant", "content": ai_response})
            await self._speak_response(ai_response)
            _voice_timing_log("Total (question received → response done)", time.perf_counter() - reply_start)
            logger.info("Voice total %.2fs", time.perf_counter() - reply_start)
            self._responding = False
            pending = self._pending_transcript
            self._pending_transcript = None
            if pending and pending.strip():
                logger.info("Voice: processing queued transcript")
                await self._process_user_input(pending)
            return

        # Escalation: user asked for a human -> save message for transcript, redirect (escalate endpoint says it once)
        if self._is_escalation_intent(user_text):
            logger.info("Voice: escalation intent detected for '%s'", user_text[:80])
            escalation_msg = await self._get_escalation_text()
            await self._save_message(escalation_msg, "assistant")
            self.message_history.append({"role": "assistant", "content": escalation_msg})
            # Do not speak here; redirect so the escalate endpoint says it once (avoids saying it twice)
            if await self._redirect_call_to_escalation():
                # Call is now being redirected; Twilio will play hold and connect to agent
                self._responding = False
                pending = self._pending_transcript
                self._pending_transcript = None
                if pending and pending.strip():
                    logger.info("Voice: processing queued transcript")
                    await self._process_user_input(pending)
                return
            fallback = await self._get_fallback_text()
            await self._save_message(fallback, "assistant")
            self.message_history.append({"role": "assistant", "content": fallback})
            await self._speak_response(fallback)
            _voice_timing_log("Total (question received → response done)", time.perf_counter() - reply_start)
            logger.info("Voice total %.2fs (escalation fallback)", time.perf_counter() - reply_start)
            self._responding = False
            pending = self._pending_transcript
            self._pending_transcript = None
            if pending and pending.strip():
                logger.info("Voice: processing queued transcript")
                await self._process_user_input(pending)
            return

        # Normal flow: RAG + LLM (use merged question when fragment was a continuation so answer matches full question)
        try:
            effective_query = self._get_effective_query(user_text)
            if effective_query and effective_query.strip() and effective_query.strip() != user_text.strip():
                self.message_history[-1]["content"] = effective_query  # store full question for transcript and context
            ai_response = await self._get_ai_response_stream_and_speak(user_text, effective_query=effective_query)
            if ai_response:
                logger.info(f"AI response: {ai_response}")
                await self._save_message(ai_response, "assistant")
                self.message_history.append({"role": "assistant", "content": ai_response})
        finally:
            total_reply_s = time.perf_counter() - reply_start
            _voice_timing_log("Total (question received → response done)", total_reply_s)
            logger.info("Voice total %.2fs", total_reply_s)
            self._responding = False
            # Process next queued transcript so we don't drop it and answers stay in order
            pending = self._pending_transcript
            self._pending_transcript = None
            if pending and pending.strip():
                # Skip only when pending is exactly the same as the last user message (exact duplicate), not when it's a longer/complete version
                last_user = None
                for m in reversed(self.message_history):
                    if m.get("role") == "user":
                        last_user = (m.get("content") or "").strip()
                        break
                if last_user:
                    p_norm = " ".join(pending.strip().lower().split())
                    u_norm = " ".join(last_user.lower().split())
                    if p_norm == u_norm:
                        logger.info("Voice: skipping duplicate pending transcript (exact same as last user message)")
                    else:
                        logger.info("Voice: processing queued transcript")
                        await self._process_user_input(pending)
                else:
                    logger.info("Voice: processing queued transcript")
                    await self._process_user_input(pending)
    
    def _get_openai_client(self):
        """Get OpenAI client, reusing warmed-up client when available."""
        if self._openai_client is not None:
            return self._openai_client
        from openai import AsyncOpenAI
        return AsyncOpenAI(api_key=settings.openai_api_key)
    
    async def _get_ai_response(self, user_text: str) -> str:
        """Get response from OpenAI."""
        if not settings.openai_api_key:
            return "I'm sorry, but I'm having trouble processing your request right now."
        
        client = self._get_openai_client()
        
        # Build system prompt: direct answers, minimal fluff (voice call)
        system_prompt = await self._build_voice_system_prompt(has_kb_context=False)
        messages = [{"role": "system", "content": system_prompt}]
        voice_history = getattr(settings, "voice_history_messages", 6)
        messages.extend(self.message_history[-voice_history:])

        try:
            # RAG with configurable timeout; keyword first, then semantic fallback
            rag_context = None
            t0 = time.perf_counter()
            try:
                rag_context = await asyncio.wait_for(
                    self._get_rag_context(user_text),
                    timeout=getattr(settings, "voice_rag_timeout_seconds", 4.5),
                )
            except asyncio.TimeoutError:
                rag_context = None
            logger.info("Voice RAG took %.2fs", time.perf_counter() - t0)
            if not rag_context or not rag_context.strip():
                return await self._get_fallback_text()
            system_prompt = await self._build_voice_system_prompt(has_kb_context=True)
            messages[0] = {"role": "system", "content": system_prompt}
            messages.append({
                "role": "system",
                "content": f"Knowledge base (use this to answer; use the paragraph or Q&A that matches or relates to the question):\n\n{rag_context}"
            })
            # Fast model; allow fuller answers for voice (with KB when RAG returns in time)
            t0 = time.perf_counter()
            response = await client.chat.completions.create(
                model=getattr(settings, "voice_openai_model", "gpt-3.5-turbo"),
                messages=messages,
                max_tokens=getattr(settings, "voice_llm_max_tokens", 180),
                temperature=0.7,
            )
            logger.info("Voice LLM took %.2fs", time.perf_counter() - t0)
            return response.choices[0].message.content
            
        except Exception as e:
            logger.error(f"OpenAI error: {e}")
            return "I apologize, but I'm having a technical issue. Can you please repeat that?"
    
    def _expand_rag_query(self, query: str) -> str:
        """Normalize query for RAG only (e.g. trim). No topic-specific expansion—works for any KB."""
        return query.strip() if query else query

    async def _build_voice_system_prompt(self, has_kb_context: bool) -> str:
        """System prompt for voice: uses bot's system prompt from prompt panel when available; adds voice-specific rules and KB/fallback.
        Result is cached per call so we avoid DB round-trips on every turn."""
        cached = self._cached_system_prompt_with_kb if has_kb_context else self._cached_system_prompt_no_kb
        if cached is not None:
            return cached

        fallback_text = await self._get_fallback_text()
        # Use bot's personalized system prompt from prompt section when conversation has a bot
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
            identity = "You are the AI voice assistant for Signity Solutions (software consulting)."
            if self._bot_voice_name:
                identity = f"You are {self._bot_voice_name}, the AI voice assistant for Signity Solutions (software consulting). When you greet the caller or introduce yourself, use the name \"{self._bot_voice_name}\" so they know who they're speaking with."
            base = identity
        voice_rules = """

You are on a live phone call. Voice-specific rules:
- Start with one clear sentence so the caller hears quickly; then add 1–3 more sentences if needed to fully answer the question.
- Answer directly. No intros (no "It sounds like...", "Great question..."). Go straight to the answer.
- Say the answer once only. Do not repeat the same sentence or paragraph. Then end with one brief phrase (e.g. \"Anything else?\").
- Use 2–4 short sentences when the question needs a complete answer. Do not cut important details.
- Stay professional and friendly. If they ask to schedule or speak to a human, offer to help.
- This is speech: be clear and complete so the caller gets the full message; avoid unnecessary filler.
- If the last user message looks like a continuation of the one before (e.g. after you asked to clarify), answer the combined question.
- If the user said something that sounds like a speech recognition error, interpret in context (e.g. obvious word mix-ups).
- When the knowledge base refers to the company name, use the exact name from the knowledge base text (e.g. Signity). Do not repeat speech-recognition variants like Cignity or Cigna in your answer."""
        base = (base.strip() + voice_rules).strip()
        if has_kb_context:
            result = (
                base
                + "\n- You have been given knowledge base content below. Your answer must be based ONLY on that text."
                + " Use the paragraph, list, or Q&A that answers or clearly relates to the question—even if the wording is slightly different (e.g. same topic, definition, or explanation)."
                + " Never invent facts, numbers, names, or details that are not written in the text below. If the answer is not clearly in the text, say only that you don't have that information and offer to help with something else."
                + " Prefer answering from the text whenever it discusses the asked topic. Only say you don't have information if the text is clearly about a different subject and does not contain the answer."
                + " Never say you don't have information if the question topic or a close synonym appears anywhere in the text below."
                + " Do not add information from outside the text. Be clear and complete; use 2–3 sentences when needed. Stick to the knowledge base wording. After your answer, end with one short phrase like \"Anything else?\""
            )
            self._cached_system_prompt_with_kb = result
            return result
        result = base + "\n- You have no knowledge base content. Say only: " + fallback_text.replace("\n", " ").strip() + " Do not use general knowledge, guess, or answer from memory. Do not invent information."
        self._cached_system_prompt_no_kb = result
        return result

    async def _get_ai_response_stream_and_speak(self, user_text: str, effective_query: Optional[str] = None) -> Optional[str]:
        """Stream LLM; speak first chunk as soon as ready (keeps delay low), then rest. Repeated questions: try response + audio cache for instant playback."""
        if not settings.openai_api_key:
            return None
        t_start = time.perf_counter()
        await self._get_knowledge_base_ids()  # Resolve bot and set _bot_voice_name so prompt has correct identity for the caller
        user_message_for_cache = (effective_query or user_text or "").strip()
        bot_id = str(self._bot_id) if self._bot_id else None

        # Instant path: repeated question -> play cached audio (skip RAG + LLM + TTS)
        if user_message_for_cache and getattr(settings, "redis_response_cache_enabled", False):
            from app.cache.redis_cache import get_response_cached, get_audio_cached, set_audio_cached
            cached_reply = await get_response_cached(bot_id, user_message_for_cache)
            if cached_reply and cached_reply.strip():
                if getattr(settings, "redis_audio_cache_enabled", False):
                    cached_audio = await get_audio_cached(bot_id, user_message_for_cache)
                    if cached_audio:
                        _voice_timing_log("Response from cache (instant playback)", time.perf_counter() - t_start)
                        logger.info("Voice audio_cache %.2fs (instant playback)", time.perf_counter() - t_start)
                        self.is_speaking = True
                        try:
                            await self._send_audio_to_twilio(cached_audio, send_mark=True)
                        finally:
                            self.is_speaking = False
                        return cached_reply
                # Response cache hit but no audio cache: speak and cache audio for next time
                _voice_timing_log("Response from cache, TTS only", time.perf_counter() - t_start)
                logger.info("Voice response_cache %.2fs (TTS then cache audio)", time.perf_counter() - t_start)
                await self._speak_response(cached_reply, send_mark=True, cache_audio_for_key=(bot_id, user_message_for_cache))
                return cached_reply

        # Generic greetings/short phrases: fixed reply, no RAG or LLM (reduces delay)
        generic_reply = (getattr(settings, "voice_generic_reply", None) or "").strip()
        if generic_reply and user_message_for_cache and _is_generic_voice_query(user_message_for_cache):
            _voice_timing_log("Generic reply (no RAG/LLM)", time.perf_counter() - t_start)
            logger.info("Voice generic %.2fs (no RAG/LLM)", time.perf_counter() - t_start)
            await self._speak_response(generic_reply, send_mark=True)
            return generic_reply

        client = self._get_openai_client()
        rag_timeout = getattr(settings, "voice_rag_timeout_seconds", 2.5)
        query_for_rag = self._expand_rag_query((effective_query or user_text).strip())
        # Fix STT mishearings (e.g. "Cignity" / "Signiti" → "Signity") so RAG finds company content
        from app.rag.retriever import normalize_query_speech_synonyms, expand_query_for_followup
        query_for_rag = normalize_query_speech_synonyms(query_for_rag)
        # Add last assistant turn so follow-up questions retrieve relevant chunks
        last_assistant = None
        for m in reversed(self.message_history):
            if m.get("role") == "assistant" and m.get("content"):
                last_assistant = (m.get("content") or "").strip()
                break
        if last_assistant:
            query_for_rag = expand_query_for_followup(query_for_rag, normalize_query_speech_synonyms(last_assistant))
        # Normalize again so any "Cignity" in the appended context becomes "Signity" for keyword/semantic search
        query_for_rag = normalize_query_speech_synonyms(query_for_rag)

        system_prompt = await self._build_voice_system_prompt(has_kb_context=False)
        messages = [{"role": "system", "content": system_prompt}]
        voice_history = getattr(settings, "voice_history_messages", 6)
        messages.extend(self.message_history[-voice_history:])
        # So the LLM sees the full question when we merged a continuation fragment (avoids "answer one behind")
        if effective_query and effective_query.strip() and messages and messages[-1].get("role") == "user":
            if (messages[-1].get("content") or "").strip() != effective_query.strip():
                messages[-1] = {"role": "user", "content": effective_query}
        try:
            rag_context = None
            # Use speculative RAG cache if we have a hit (ran while user was still speaking)
            normalized = _normalize_query_for_speculative(query_for_rag)
            now_ts = time.time()
            if normalized and normalized in self._speculative_rag_cache:
                cached_ctx, cached_ts = self._speculative_rag_cache.pop(normalized, (None, 0.0))
                if cached_ts and (now_ts - cached_ts) < _SPECULATIVE_RAG_CACHE_TTL_S and cached_ctx is not None:
                    rag_context = cached_ctx
                    _voice_timing_log("1. RAG (search knowledge base)", time.perf_counter() - t_start, "from cache")
                    logger.info("Voice RAG %.2fs (speculative cache)", time.perf_counter() - t_start)
            if rag_context is None:
                try:
                    rag_context = await asyncio.wait_for(
                        self._get_rag_context(query_for_rag),
                        timeout=rag_timeout,
                    )
                except asyncio.TimeoutError:
                    rag_context = None
            t_rag_s = time.perf_counter() - t_start
            _voice_timing_log("1. RAG (search knowledge base)", t_rag_s)
            logger.info("Voice RAG %.2fs", t_rag_s)
            if rag_context and rag_context.strip():
                system_prompt = await self._build_voice_system_prompt(has_kb_context=True)
                messages[0] = {"role": "system", "content": system_prompt}
                messages.append({
                    "role": "system",
                    "content": f"Knowledge base (use this to answer; use the paragraph or Q&A that matches or relates to the question):\n\n{rag_context}"
                })
        except Exception:
            rag_context = None
        if not rag_context or not rag_context.strip():
            out_of_scope = await self._get_fallback_text()
            logger.warning(
                "Voice fallback (no RAG context): user_text=%r query_for_rag=%r — check STT mishearing or KB coverage",
                user_text[:150],
                query_for_rag[:150] if query_for_rag else None,
            )
            _voice_timing_log("Fallback (no relevant knowledge)", time.perf_counter() - t_start)
            await self._speak_response(out_of_scope)
            logger.info("Voice out-of-scope %.2fs", time.perf_counter() - t_start)
            return out_of_scope
        try:
            # Lower temperature reduces repetition and hallucination (0.2–0.3 for voice)
            temperature = getattr(settings, "voice_llm_temperature", 0.2)
            voice_max_tokens = getattr(settings, "voice_llm_max_tokens", 180)
            # Use Groq when configured (TTFT ~50-150ms vs OpenAI ~800-1500ms from Asia)
            llm_provider = (getattr(settings, "voice_llm_provider", "openai") or "openai").lower()
            groq_key = getattr(settings, "groq_api_key", None)
            if llm_provider == "groq" and groq_key:
                try:
                    from groq import AsyncGroq
                    # Reuse warmed-up client (avoids per-turn TCP/TLS handshake ~200-400ms)
                    if self._groq_client is None:
                        self._groq_client = AsyncGroq(api_key=groq_key)
                    groq_client = self._groq_client
                    voice_model = getattr(settings, "voice_groq_model", "llama-3.3-70b-versatile")
                    logger.info("Voice LLM: using Groq (%s)", voice_model)
                    stream = await groq_client.chat.completions.create(
                        model=voice_model,
                        messages=messages,
                        max_tokens=voice_max_tokens,
                        temperature=temperature,
                        stream=True,
                    )
                except ImportError:
                    logger.warning("groq package not installed; falling back to OpenAI. Run: pip install groq")
                    llm_provider = "openai"
                except Exception as groq_err:
                    logger.warning("Groq LLM error (falling back to OpenAI): %s", groq_err)
                    llm_provider = "openai"
            if llm_provider != "groq" or not groq_key:
                voice_model = getattr(settings, "voice_openai_model", "gpt-3.5-turbo")
                stream = await client.chat.completions.create(
                    model=voice_model,
                    messages=messages,
                    max_tokens=voice_max_tokens,
                    temperature=temperature,
                    stream=True,
                )
            buffer = ""
            full_content = ""
            first_chunk_spoken = False
            task_first: Optional[asyncio.Task] = None
            t_llm_first_s: Optional[float] = None  # time to first LLM chunk (for timing summary)
            async for chunk in stream:
                if self._barge_in_requested:
                    break
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta.content or ""
                buffer += delta
                full_content += delta
                # Force first chunk early so first audio is within voice_max_delay_seconds (Smaller tts_budget = force sooner)
                if not first_chunk_spoken and buffer.strip():
                    t_question = getattr(self, "_t_question_complete", None)
                    if t_question is not None:
                        elapsed = time.perf_counter() - t_question
                        max_delay = getattr(settings, "voice_max_delay_seconds", 2.5)
                        # Force sooner: Smallest TTS ~0.5–1s; force at max_delay - 1.2 so first audio by ~1.8s
                        use_smallest = (getattr(settings, "tts_provider", "openai") or "").strip().lower() == "smallest" and getattr(settings, "smallest_ai_api_key", None)
                        tts_budget = 1.2 if use_smallest else 1.8
                        if elapsed >= max(0.25, max_delay - tts_budget) and len(buffer.strip()) >= 3:
                            rest_buf = buffer.strip()
                            take = min(70, len(rest_buf))  # first chunk ~one sentence for clarity; still fast TTS
                            last_space = rest_buf[:take].rfind(" ")
                            cut = (last_space + 1) if last_space >= 3 else take
                            first_chunk = rest_buf[:cut].strip()
                            if first_chunk:
                                buffer = rest_buf[cut:].lstrip()
                                if t_llm_first_s is None:
                                    t_llm_first_s = time.perf_counter() - t_start
                                    _voice_timing_log("2. LLM first sentence", t_llm_first_s, "forced by delay target")
                                    logger.info("Voice LLM 1st %.2fs (forced by delay target)", t_llm_first_s)
                                task_first = asyncio.create_task(self._speak_response(first_chunk, send_mark=False))
                            first_chunk_spoken = True
                # Speak first chunk as soon as we have a sentence, comma, or ~20 chars (lower = faster time-to-first-audio)
                if not first_chunk_spoken:
                    first_end = -1
                    for i, c in enumerate(buffer):
                        if c in ".!?" and (i + 1 >= len(buffer) or buffer[i + 1 : i + 2].strip() in ("", "\n")):
                            first_end = i + 1
                            break
                    if first_end <= 0 and len(buffer) >= 14:
                        for i, c in enumerate(buffer):
                            if c in ",;" and i >= 10:
                                first_end = i + 1
                                break
                    min_chars_no_punct = 8  # speak after 8 chars at word boundary (e.g. "To hire" / "We have") for faster first audio
                    if first_end > 0:
                        first_chunk = buffer[:first_end].strip()
                        buffer = buffer[first_end:].lstrip()
                        if first_chunk:
                            if t_llm_first_s is None:
                                t_llm_first_s = time.perf_counter() - t_start
                                _voice_timing_log("2. LLM first sentence", t_llm_first_s)
                                logger.info("Voice LLM 1st %.2fs", t_llm_first_s)
                            task_first = asyncio.create_task(self._speak_response(first_chunk, send_mark=False))
                        first_chunk_spoken = True
                    elif len(buffer) >= min_chars_no_punct:
                        # Break at word boundary so TTS never says half a word.
                        first_n = buffer[:min_chars_no_punct]
                        last_space = first_n.rfind(" ")
                        cut = (last_space + 1) if last_space >= 4 else min_chars_no_punct
                        # If cut splits a word, extend to end of that word
                        if cut < len(buffer) and cut > 0 and buffer[cut - 1] not in " \n\t.,!?" and buffer[cut : cut + 1] not in " \n\t.,!?":
                            while cut < len(buffer) and buffer[cut] not in " \n\t.,!?":
                                cut += 1
                        first_chunk = buffer[:cut].strip()
                        buffer = buffer[cut:].lstrip()
                        if first_chunk:
                            if t_llm_first_s is None:
                                t_llm_first_s = time.perf_counter() - t_start
                                _voice_timing_log("2. LLM first sentence", t_llm_first_s)
                                logger.info("Voice LLM 1st %.2fs", t_llm_first_s)
                            task_first = asyncio.create_task(self._speak_response(first_chunk, send_mark=False))
                        first_chunk_spoken = True
            t_stream_done = time.perf_counter()
            t_llm_full_s = t_stream_done - t_start
            _voice_timing_log("3. LLM full response", t_llm_full_s)
            logger.info("Voice LLM full %.2fs", t_llm_full_s)
            if self._barge_in_requested:
                # Stop in-flight TTS so we don't keep sending; user's interrupt will be processed when we return
                if task_first is not None and not task_first.done():
                    task_first.cancel()
                    try:
                        await task_first
                    except asyncio.CancelledError:
                        pass
                # Leave _barge_in_requested True so any other in-flight send stops; cleared at start of next _process_user_input
                return full_content.strip() or None
            rest = buffer.strip()
            # Split rest into first segment + remainder so we can send the first part as soon as it's ready,
            # reducing the long pause between first chunk and the rest of the answer.
            rest_first, rest_rem = "", ""
            if rest:
                for i, c in enumerate(rest):
                    if c in ".!?" and (i + 1 >= len(rest) or rest[i + 1 : i + 2].strip() in ("", "\n")):
                        rest_first = rest[: i + 1].strip()
                        rest_rem = rest[i + 1 :].lstrip()
                        break
                if not rest_first and len(rest) > 50:
                    sp = rest[:50].rfind(" ")
                    rest_first = (rest[: sp + 1].strip() if sp >= 15 else rest[:50].strip())
                    rest_rem = rest[len(rest_first) :].lstrip()
                if not rest_first:
                    rest_first, rest_rem = rest, ""
            task_rest_first = asyncio.create_task(self._tts_and_convert_to_mulaw(rest_first)) if rest_first else None
            task_rest_rem = asyncio.create_task(self._tts_and_convert_to_mulaw(rest_rem)) if rest_rem else None
            t_tts_first_s: Optional[float] = None
            if task_first is not None:
                t_before_first_tts = time.perf_counter()
                await task_first
                t_tts_first_s = time.perf_counter() - t_before_first_tts
                _voice_timing_log("4. TTS first chunk (text to speech)", t_tts_first_s)
                logger.info("Voice TTS 1st %.2fs", t_tts_first_s)
            # Send first part of rest as soon as ready (runs in parallel with task_first, so often ready or quick)
            t_tts_rest_s: float = 0.0
            if task_rest_first and not self._barge_in_requested:
                t_before = time.perf_counter()
                mulaw_first = await task_rest_first
                t_tts_rest_s = time.perf_counter() - t_before
                _voice_timing_log("5. TTS rest of response (first segment)", t_tts_rest_s)
                logger.info("Voice TTS rest_seg %.2fs", t_tts_rest_s)
                if mulaw_first:
                    self.is_speaking = True
                    try:
                        await self._send_audio_to_twilio(mulaw_first, send_mark=False)
                    finally:
                        self.is_speaking = False
            if task_rest_rem and not self._barge_in_requested:
                t_before = time.perf_counter()
                mulaw_rem = await task_rest_rem
                seg_s = time.perf_counter() - t_before
                t_tts_rest_s += seg_s
                _voice_timing_log("5. TTS rest of response (remaining)", seg_s)
                logger.info("Voice TTS rest %.2fs", seg_s)
                if mulaw_rem:
                    self.is_speaking = True
                    try:
                        await self._send_audio_to_twilio(mulaw_rem, send_mark=True)
                    finally:
                        self.is_speaking = False
                else:
                    await self._send_audio_to_twilio(b"", send_mark=True)
            elif task_rest_first is not None and not self._barge_in_requested:
                await self._send_audio_to_twilio(b"", send_mark=True)
            elif task_first is not None and not self._barge_in_requested:
                await self._send_audio_to_twilio(b"", send_mark=True)
            t_total_s = time.perf_counter() - t_start
            # Summary: RAG is fast with KB preload; most delay is LLM (first token) + TTS. To reduce delay further, use smaller/faster model or smaller TTS.
            logger.info(
                "Voice timing | RAG=%.2fs LLM_1st=%.2fs LLM_full=%.2fs total=%.2fs",
                t_rag_s,
                t_llm_first_s if t_llm_first_s is not None else 0.0,
                t_llm_full_s,
                t_total_s,
            )
            # Human-readable timing summary (when VOICE_TIMING_LOGGING_ENABLED=true)
            if getattr(settings, "voice_timing_logging_enabled", False):
                gap_s = getattr(self, "_gap_user_stopped_to_first_audio_s", None)
                logger.info("Voice timing | ---------- Summary (order of steps) ----------")
                if gap_s is not None:
                    logger.info("Voice timing | Gap (user stopped speaking → first AI audio) — %d ms", round(gap_s * 1000))
                logger.info("Voice timing | 1. RAG (search knowledge base) — %d ms", round(t_rag_s * 1000))
                logger.info("Voice timing | 2. LLM first sentence — %d ms", round((t_llm_first_s or 0) * 1000))
                logger.info("Voice timing | 3. LLM full response — %d ms", round(t_llm_full_s * 1000))
                logger.info("Voice timing | 4. TTS first chunk — %d ms", round((t_tts_first_s or 0) * 1000))
                logger.info("Voice timing | 5. TTS rest of response — %d ms", round(t_tts_rest_s * 1000))
                logger.info("Voice timing | Total (from question to response done) — %d ms", round(t_total_s * 1000))
                logger.info("Voice timing | ---------- End summary ----------")
            resp = (full_content or "").strip()
            if resp and user_message_for_cache and getattr(settings, "redis_response_cache_enabled", False):
                from app.cache.redis_cache import set_response_cached
                await set_response_cached(bot_id, user_message_for_cache, resp)
            if rag_context and resp and "don't have information" in resp.lower():
                preview = (rag_context[:400] + "...") if len(rag_context) > 400 else rag_context
                logger.warning(
                    "Voice: LLM said fallback despite RAG context — query_for_rag=%r, context_preview=%r",
                    (query_for_rag or "")[:120],
                    preview[:300],
                )
            return resp or None
        except Exception as e:
            logger.error(f"OpenAI stream error: {e}")
            fallback = "I apologize, but I'm having a technical issue. Can you please repeat that?"
            try:
                await self._speak_response(fallback)
            except Exception as speak_err:
                logger.warning("Could not speak fallback after stream error: %s", speak_err)
            return fallback
    
    async def _get_rag_context(self, query: str) -> Optional[str]:
        """KB context for voice from all bot-linked knowledge bases. Uses keyword-first + Redis for 2–3s replies."""
        try:
            from app.rag.retriever import get_rag_context_for_voice
            kb_ids = await self._get_knowledge_base_ids()
            timeout = getattr(settings, "voice_rag_timeout_seconds", 1.5)
            keyword_first = getattr(settings, "voice_rag_keyword_first", True)
            semantic_max = getattr(settings, "voice_rag_semantic_max_chunks", 25)
            # Tight timeouts: keyword 0.4s, semantic gets the rest (or skip if keyword_first returns)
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
                    keyword_first=keyword_first,
                    semantic_max_chunks_to_score=semantic_max,
                    preloaded_chunks=self._kb_chunks_cache,
                )
        except Exception as e:
            logger.error(f"RAG error: {e}")
        return None

    async def _run_speculative_rag(self, buffer_text: str) -> None:
        """Run RAG in the background for the current merge buffer; store result in cache for when flush runs."""
        if not getattr(settings, "voice_speculative_rag_enabled", True):
            return
        normalized = _normalize_query_for_speculative(buffer_text)
        if not normalized or len(buffer_text.split()) < _SPECULATIVE_RAG_MIN_WORDS:
            return
        try:
            from app.rag.retriever import normalize_query_speech_synonyms
            query = normalize_query_speech_synonyms(buffer_text.strip())
            ctx = await self._get_rag_context(query)
            now = time.time()
            # Prune old entries
            self._speculative_rag_cache = {
                k: v for k, v in self._speculative_rag_cache.items()
                if now - v[1] < _SPECULATIVE_RAG_CACHE_TTL_S
            }
            self._speculative_rag_cache[normalized] = (ctx, now)
            logger.debug("Speculative RAG cached for %d chars (key=%s)", len(buffer_text), normalized[:40])
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.debug("Speculative RAG failed (non-fatal): %s", e)
    
    async def _tts_and_convert_to_mulaw(self, text: str) -> Optional[bytes]:
        """TTS + convert to mulaw only (no send). Used to prefetch next segment while current is playing."""
        if not text.strip():
            return None
        try:
            audio_data, is_mulaw = await self._text_to_speech(text)
            if not audio_data:
                return None
            return audio_data if is_mulaw else await self._convert_to_mulaw(audio_data)
        except Exception as e:
            logger.error(f"TTS/convert prefetch error: {e}")
            return None

    async def _speak_response(self, text: str, send_mark: bool = True, cache_audio_for_key: Optional[Tuple[str, str]] = None):
        """Convert text to speech and send to Twilio. cache_audio_for_key=(bot_id, user_message) stores mulaw in Redis for instant replay."""
        self.is_speaking = True
        logger.info("Assistant said: %s", text[:80] + ("..." if len(text) > 80 else ""))
        try:
            t0 = time.perf_counter()
            audio_data, is_mulaw = await self._text_to_speech(text)
            logger.info("Voice TTS took %.2fs", time.perf_counter() - t0)
            if not audio_data:
                logger.warning("TTS returned no audio (check OPENAI_API_KEY or TTS provider)")
                return

            if is_mulaw:
                mulaw_audio = audio_data
            else:
                t0 = time.perf_counter()
                mulaw_audio = await self._convert_to_mulaw(audio_data)
                logger.info("Voice convert-to-mulaw took %.2fs", time.perf_counter() - t0)
            if not mulaw_audio:
                logger.warning("Audio conversion to mulaw returned empty (check backend logs for conversion errors)")
                return

            if cache_audio_for_key and getattr(settings, "redis_audio_cache_enabled", False):
                from app.cache.redis_cache import set_audio_cached
                bot_id, user_message = cache_audio_for_key
                await set_audio_cached(bot_id, user_message, mulaw_audio)

            await self._send_audio_to_twilio(mulaw_audio, send_mark=send_mark)
        except Exception as e:
            logger.error(f"TTS error: {e}", exc_info=True)
        finally:
            self.is_speaking = False
    
    async def _text_to_speech(self, text: str) -> Tuple[Optional[bytes], bool]:
        """Convert text to speech. Returns (audio_bytes, is_mulaw). Use Smallest.ai for ~200ms latency when TTS_PROVIDER=smallest."""
        provider = (getattr(settings, "tts_provider", "openai") or "openai").strip().lower()
        if provider == "smallest" and getattr(settings, "smallest_ai_api_key", None):
            try:
                mulaw_bytes = await self._smallest_tts(text)
                return (mulaw_bytes, True) if mulaw_bytes else (None, False)
            except Exception as e:
                logger.warning("Smallest TTS failed, falling back to OpenAI: %s", e)
        if settings.openai_api_key:
            try:
                data = await self._openai_tts(text)
                return (data, False) if data else (None, False)
            except Exception as e:
                logger.error("OpenAI TTS failed: %s", e)
        return (None, False)
    
    async def _elevenlabs_tts(self, text: str) -> bytes:
        """Use ElevenLabs for TTS."""
        import httpx
        
        voice_id = settings.elevenlabs_voice_id
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                url,
                headers={
                    "xi-api-key": settings.elevenlabs_api_key,
                    "Content-Type": "application/json",
                },
                json={
                    "text": text,
                    "model_id": "eleven_monolingual_v1",
                    "voice_settings": {
                        "stability": 0.5,
                        "similarity_boost": 0.75,
                    },
                },
                timeout=30.0,
            )
            response.raise_for_status()
            return response.content
    
    async def _openai_tts(self, text: str) -> bytes:
        """Use OpenAI for TTS. Uses tts-1 (faster) by default; set OPENAI_TTS_MODEL in .env."""
        client = self._get_openai_client()
        tts_model = getattr(settings, "openai_tts_model", "tts-1")
        response = await client.audio.speech.create(
            model=tts_model,
            voice="nova",
            input=text,
            response_format="mp3",
        )
        return response.content

    async def _smallest_tts(self, text: str) -> Optional[bytes]:
        """Smallest.ai Lightning TTS (~200ms latency). Returns mulaw 8kHz for Twilio.
        Use SMALLEST_AI_VOICE_ID=magnus or sophia (not numeric) if 400 occurs."""
        api_key = (getattr(settings, "smallest_ai_api_key", None) or "").strip()
        voice_id = (getattr(settings, "smallest_ai_voice_id", "magnus") or "magnus").strip()
        # Smallest API rejects numeric "1"; use known-valid ID if unset or invalid
        if not voice_id or voice_id == "1":
            voice_id = "sophia"
        if not api_key or not text.strip():
            return None
        # Try lightning-v3.1 first, then v2 (documented). Request ulaw 8kHz (API uses "ulaw"; same as Twilio mulaw/μ-law).
        raw = None
        last_response = None
        client = _get_smallest_http_client()  # Reuse persistent connection (~150ms saved vs new client per call)
        for path in ("/waves/v1/lightning-v3.1/get_speech", "/waves/v1/lightning-v2/get_speech"):
            url = f"https://api.smallest.ai{path}"
            payload = {
                "text": text.strip(),
                "voice_id": voice_id,
                "sample_rate": 8000,
                "output_format": "ulaw",  # API enum: ulaw (same encoding as Twilio mulaw)
            }
            r = await client.post(
                url,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            last_response = r
            if r.status_code == 400:
                try:
                    body = r.json()
                    logger.warning("Smallest TTS 400 %s: %s", path, body)
                except Exception:
                    logger.warning("Smallest TTS 400 %s: %s", path, (r.text or "")[:500])
                if path.endswith("lightning-v2/get_speech"):
                    r.raise_for_status()
                continue
            r.raise_for_status()
            raw = r.content
            break
        if not raw or len(raw) < 50:
            return None
        # If API returned ulaw/mulaw (output_format=ulaw), use as-is for Twilio
        content_type = (last_response.headers.get("content-type") or "").lower()
        if "ulaw" in content_type or "mulaw" in content_type or payload.get("output_format") == "ulaw":
            return raw
        # Else WAV -> 8kHz mono PCM -> mulaw
        try:
            import io
            from pydub import AudioSegment
            import audioop
            segment = AudioSegment.from_file(io.BytesIO(raw), format="wav")
            segment = segment.set_frame_rate(8000).set_channels(1)
            pcm_16 = segment.raw_data
            if not pcm_16:
                return b""
            return audioop.lin2ulaw(pcm_16, 2)
        except Exception as e:
            logger.warning("Smallest WAV to mulaw conversion failed: %s", e)
            return None

    async def _convert_to_mulaw(self, audio_data: bytes) -> bytes:
        """
        Convert TTS audio (mp3) to mulaw 8kHz mono for Twilio Media Streams.
        Tries ffmpeg first, then pydub + audioop fallback.
        """
        import os
        import tempfile
        
        output_path = None
        # Try 1: ffmpeg
        try:
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
                f.write(audio_data)
                input_path = f.name
            output_path = input_path.replace(".mp3", ".ulaw")
            
            process = await asyncio.create_subprocess_exec(
                "ffmpeg", "-y",
                "-i", input_path,
                "-ar", "8000",
                "-ac", "1",
                "-f", "mulaw",
                output_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await process.communicate()
            try:
                os.unlink(input_path)
            except Exception:
                pass
            if process.returncode == 0 and os.path.exists(output_path):
                with open(output_path, "rb") as f:
                    mulaw_data = f.read()
                try:
                    os.unlink(output_path)
                except Exception:
                    pass
                return mulaw_data
            if process.returncode != 0:
                logger.warning("ffmpeg mulaw conversion failed (returncode=%s): %s", process.returncode, (stderr or b"").decode(errors="replace")[:500])
        except Exception as e:
            logger.warning("ffmpeg conversion error: %s", e)
        try:
            if output_path and os.path.exists(output_path):
                os.unlink(output_path)
        except Exception:
            pass
        
        # Try 2: pydub + audioop fallback
        try:
            import io
            from pydub import AudioSegment
            import audioop
            
            segment = AudioSegment.from_file(io.BytesIO(audio_data), format="mp3")
            segment = segment.set_frame_rate(8000).set_channels(1)
            pcm_16 = segment.raw_data
            if not pcm_16:
                return b""
            mulaw_data = audioop.lin2ulaw(pcm_16, 2)
            return mulaw_data
        except Exception as e:
            logger.error("pydub/audioop conversion error: %s", e, exc_info=True)
            return b""
    
    async def _clear_twilio_audio_buffer(self) -> None:
        """Send Twilio clear message(s) to stop playback and empty the outbound audio buffer (barge-in). Sends twice for reliability."""
        if not self.stream_sid or not self.is_connected:
            return
        clear_message = {"event": "clear", "streamSid": self.stream_sid}
        for attempt in range(2):
            try:
                await self.websocket.send_text(json.dumps(clear_message))
                logger.info("Voice: barge-in clear sent to Twilio (attempt %d)", attempt + 1)
                if attempt == 0:
                    await asyncio.sleep(0.05)
            except Exception as e:
                logger.debug("Could not send clear to Twilio: %s", e)
                break

    async def _send_audio_to_twilio(self, audio_data: bytes, send_mark: bool = True):
        """Send audio back to Twilio via WebSocket. When send_mark is True, sends a response_end mark after the audio so playback is continuous (no break between first chunk and rest)."""
        if not self.stream_sid:
            return
        if not self.is_connected:
            logger.debug("Skip sending audio: stream already closed")
            return
        if self._barge_in_requested:
            logger.debug("Skip sending audio: barge-in requested")
            return

        # Delay metric: log time from question complete to first audio sent (once per response); target ≤ 4s
        if self._t_question_complete is not None and not self._answer_start_logged and audio_data:
            delay_s = time.perf_counter() - self._t_question_complete
            self._gap_user_stopped_to_first_audio_s = delay_s
            _voice_timing_log("First audio sent to caller (from user stopped speaking)", delay_s)
            _voice_timing_log("Gap (user stopped speaking → first AI audio)", delay_s)
            logger.info("Voice delay (question complete -> first audio): %.2fs (target ≤%.1fs)", delay_s, getattr(settings, "voice_max_delay_seconds", 2.5))
            if delay_s > getattr(settings, "voice_max_delay_seconds", 2.5) + 0.05:
                logger.warning("Voice delay exceeded target (%.2fs > %.1fs)", delay_s, getattr(settings, "voice_max_delay_seconds", 2.5))
            self._answer_start_logged = True
            self._t_question_complete = None

        # Twilio: mulaw 8kHz, base64 payload; ~20ms chunks (160 bytes). Shorter sleep = less pause between segments.
        chunk_size = 160
        if audio_data:
            for i in range(0, len(audio_data), chunk_size):
                if not self.is_connected or self._barge_in_requested:
                    logger.debug("Stop sending audio: stream closed or barge-in")
                    return
                chunk = audio_data[i:i + chunk_size]
                payload = base64.b64encode(chunk).decode("utf-8")
                message = {
                    "event": "media",
                    "streamSid": self.stream_sid,
                    "media": {"payload": payload},
                }
                try:
                    await self.websocket.send_text(json.dumps(message))
                    await asyncio.sleep(0.01)  # 10ms between chunks for shorter mid-sentence pause
                except Exception as e:
                    err_msg = str(e).lower()
                    if not self.is_connected or "websocket" in err_msg or "close" in err_msg or "response already completed" in err_msg:
                        logger.debug("Twilio stream closed during playback")
                    else:
                        logger.error("Error sending audio: %s", e)
                    return

        # Send mark only at end of full response so there's no break between first chunk and rest
        if send_mark and self.is_connected:
            mark_message = {
                "event": "mark",
                "streamSid": self.stream_sid,
                "mark": {"name": "response_end"},
            }
            try:
                await self.websocket.send_text(json.dumps(mark_message))
            except Exception:
                pass
    
    async def _save_message(self, content: str, role: str):
        """Save a message to the database."""
        try:
            async with AsyncSessionLocal() as db:
                message = Message(
                    conversation_id=self.conversation_id,
                    role=role,
                    content=content,
                )
                db.add(message)
                await db.commit()
        except Exception as e:
            logger.error(f"Error saving message: {e}")
    
    async def _save_conversation_summary(self):
        """Save conversation summary when call ends. Do not mark ENDED if already escalated (call handed off to agent flow)."""
        if not self.message_history:
            return
            
        try:
            # Generate summary
            transcript = "\n".join([
                f"{m['role'].upper()}: {m['content']}"
                for m in self.message_history
            ])
            
            async with AsyncSessionLocal() as db:
                result = await db.execute(
                    select(Conversation).where(Conversation.id == self.conversation_id)
                )
                conversation = result.scalar_one_or_none()
                
                if conversation:
                    conversation.transcript = transcript
                    # If we already redirected to escalation, the escalate endpoint set state=ESCALATING.
                    # Do not overwrite to ENDED so the call can continue (hold → agent dial → no-answer → try next agent).
                    if conversation.state != ConversationState.ESCALATING and conversation.state != ConversationState.LISTENING:
                        conversation.state = ConversationState.ENDED
                        conversation.ended_at = datetime.utcnow()
                    await db.commit()
                    
        except Exception as e:
            logger.error(f"Error saving summary: {e}")


async def handle_twilio_stream(websocket: WebSocket, conversation_id: str):
    """Entry point for Twilio stream WebSocket."""
    try:
        handler = TwilioStreamHandler(websocket, conversation_id)
        await handler.handle_connection()
    except Exception as e:
        logger.exception("Twilio stream handler error: %s", e)
        try:
            await websocket.close(code=1011, reason="Internal error")
        except Exception:
            pass