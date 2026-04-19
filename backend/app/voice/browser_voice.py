"""
Browser-based voice call handler.

Handles real-time audio from browser WebSocket:
1. Receives audio chunks from browser (WebM/Opus format)
2. Transcribes using Deepgram
3. Gets AI response from OpenAI
4. Converts to speech using OpenAI TTS
5. Sends audio back to browser
"""

import asyncio
import io
import json
import logging
import os
import re
import tempfile
import time
from datetime import date, timedelta
from typing import Optional, List, Dict
from uuid import UUID

from fastapi import WebSocket, WebSocketDisconnect

# One browser-voice connection per session; new connection closes the previous (prevents double voice/echo).
# Used only by /ws/browser-voice/; does not affect Twilio (/ws/twilio-stream/), chat, bot creation, or KB.
_voice_connections: Dict[str, WebSocket] = {}
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.config import settings
from app.db.database import AsyncSessionLocal
from app.models.conversation import Conversation, Message, ConversationState
from app.models.bot import Bot
from app.core.bot_prompts import get_bot_prompt_content, DEFAULT_GREETING, DEFAULT_FALLBACK
from app.models.bot import PromptType
from app.api.routes.schedule import create_booking_via_calendar_checked, update_lead_booking_from_voice, is_weekend, create_booking_record, _slot_start_utc

logger = logging.getLogger(__name__)

def _pcm_buffer_seconds() -> float:
    """Seconds of PCM to buffer before STT (configurable). Default 8 = ~20–30 words."""
    return max(2.0, min(20.0, float(getattr(settings, "voice_pcm_buffer_seconds", 8.0) or 8.0)))


def _topic_for_no_info(user_text: str) -> str:
    """Short topic phrase for the 'no information' reply (KB-only answers)."""
    if not user_text or not user_text.strip():
        return "that"
    t = user_text.strip()
    for prefix in ("what is ", "what's ", "who is ", "who's ", "tell me about ", "explain ", "define "):
        if t.lower().startswith(prefix):
            rest = t[len(prefix):].strip()
            if rest:
                return rest.split(".")[0].split("?")[0].strip() or "that"
    words = t.split()[:4]
    return " ".join(words) if words else "that"


class BrowserVoiceHandler:
    """Handles browser-based voice calls."""
    
    def __init__(self, websocket: WebSocket, session_id: str, bot_id: Optional[str] = None):
        self.websocket = websocket
        self.session_id = session_id
        self._bot_id = bot_id  # From embed query param; used to create conversation if missing
        self.is_connected = False
        # List of chunks (bytes). We never concatenate – each chunk is one WebM blob; concatenated WebM is invalid.
        self._audio_chunks: List[bytes] = []
        self.message_history: List[dict] = []
        self.is_processing = False
        self.last_transcript = ""
        self.silence_count = 0
        self._stt_unavailable_sent = False
        self._logged_stt_failure = False
        self._knowledge_base_ids: Optional[List[str]] = None  # Bot's linked KBs; resolved from session_id
        self._resolved_bot_id: Optional[str] = None  # bot_id for this session (conv.bot_id or _bot_id)
        self._last_fallback_time: float = 0  # Throttle "I didn't catch that" to avoid TTS flood
        self._consecutive_empty_count: int = 0  # Only say "I didn't catch that" after several empty chunks (let user finish)
        self._last_speak_end_time: float = 0  # After bot speaks, ignore audio for a short time to avoid transcribing echo
        self._last_successful_response_time: float = 0  # After we answer, don't say "I didn't catch that" for a while
        # PCM path (linear16): set when client sends {"type":"audio_format","encoding":"linear16","sampleRate":16000}
        self._audio_encoding: Optional[str] = None
        self._audio_sample_rate: Optional[int] = None
        self._pcm_buffer = bytearray()  # accumulated PCM when using linear16 (concatenation is valid)
        # Voice booking (same flow as Twilio): collect name, email, date, time then create calendar event
        self._booking_step: Optional[str] = None  # "name" | "email" | "date" | "time" | None
        self._booking_data: Dict[str, str] = {}
        # Deepgram streaming STT: persistent WS connection for near-zero STT latency
        self._deepgram_connection = None
        self._transcript_queue: asyncio.Queue = asyncio.Queue()
        self._using_streaming_stt: bool = False

    async def _get_knowledge_base_ids(self) -> List[str]:
        """Resolve session_id -> conversation -> bot -> linked KB IDs so RAG uses only this bot's KBs."""
        if self._knowledge_base_ids is not None:
            return self._knowledge_base_ids
        try:
            async with AsyncSessionLocal() as db:
                conv_result = await db.execute(
                    select(Conversation).where(Conversation.session_id == self.session_id)
                )
                conv = conv_result.scalar_one_or_none()
                # If no conversation and bot_id provided (e.g. voice from embed), create one so KB resolution works
                if not conv and self._bot_id:
                    from app.api.websocket import get_or_create_conversation
                    conv = await get_or_create_conversation(self.session_id, db, bot_id=self._bot_id)
                if not conv or not conv.bot_id:
                    self._knowledge_base_ids = []
                    self._resolved_bot_id = self._bot_id if not conv else None
                    return self._knowledge_base_ids
                self._resolved_bot_id = conv.bot_id
                bot_result = await db.execute(
                    select(Bot).options(selectinload(Bot.knowledge_bases)).where(Bot.id == conv.bot_id)
                )
                bot = bot_result.scalar_one_or_none()
                if not bot or not bot.knowledge_bases:
                    self._knowledge_base_ids = []
                    return self._knowledge_base_ids
                self._knowledge_base_ids = [str(kb.id) for kb in bot.knowledge_bases]
                return self._knowledge_base_ids
        except Exception as e:
            logger.warning("Browser voice: could not resolve bot KBs: %s", e)
            self._knowledge_base_ids = []
            return self._knowledge_base_ids

    async def _get_bot_id(self) -> Optional[str]:
        """Resolve bot_id for this session (from conversation or embed param)."""
        if self._resolved_bot_id is not None:
            return self._resolved_bot_id
        await self._get_knowledge_base_ids()
        return self._resolved_bot_id

    async def _get_conversation_id(self) -> Optional[str]:
        """Resolve conversation id for this session (for voice booking lead update)."""
        try:
            async with AsyncSessionLocal() as db:
                conv_result = await db.execute(
                    select(Conversation).where(Conversation.session_id == self.session_id)
                )
                conv = conv_result.scalar_one_or_none()
                if not conv and self._bot_id:
                    from app.api.websocket import get_or_create_conversation
                    conv = await get_or_create_conversation(self.session_id, db, bot_id=self._bot_id)
                if conv:
                    return str(conv.id)
        except Exception as e:
            logger.warning("Browser voice: could not resolve conversation id: %s", e)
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

    _BOOKING_DEFAULT_YEAR = 2026

    def _parse_booking_date(self, text: str) -> Optional[str]:
        """Parse natural date to YYYY-MM-DD. Year defaults to 2026 if missing."""
        t = text.strip().lower()
        today = date.today()
        m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})\b", t)
        if m:
            try:
                y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
                return date(y, mo, d).strftime("%Y-%m-%d")
            except ValueError:
                pass
        m = re.match(r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})\b", t)
        if m:
            try:
                d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
                return date(y, mo, d).strftime("%Y-%m-%d")
            except ValueError:
                pass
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
                d = today + timedelta(days=delta)
                return d.strftime("%Y-%m-%d")
        return None

    def _normalize_openai_date(self, raw: str) -> Optional[str]:
        """Parse date from OpenAI reply to YYYY-MM-DD."""
        raw = (raw or "").strip()
        if not raw or raw.upper() == "NONE":
            return None
        m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})\b", raw)
        if m:
            try:
                y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
                return date(y, mo, d).strftime("%Y-%m-%d")
            except ValueError:
                pass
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
        """Use OpenAI to parse natural date phrases into YYYY-MM-DD."""
        if not settings.openai_api_key or not text.strip():
            return None
        today = date.today()
        ref = today.strftime("%Y-%m-%d")
        prompt = (
            f"Today's date is {ref}. The user said: \"{text.strip()}\"\n\n"
            "If this refers to a single calendar date, reply with ONLY that date in YYYY-MM-DD format. "
            "Use the current year when not specified. Reply with exactly: NONE if not a clear date."
        )
        try:
            from openai import AsyncOpenAI
            client = AsyncOpenAI(api_key=settings.openai_api_key)
            response = await client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[{"role": "user", "content": prompt}],
                max_tokens=25,
                temperature=0,
            )
            raw = (response.choices[0].message.content or "").strip()
            return self._normalize_openai_date(raw)
        except Exception as e:
            logger.warning("Browser voice OpenAI date parse failed: %s", e)
            return None

    def _parse_booking_time(self, text: str) -> Optional[str]:
        """Parse natural time to HH:MM (24h)."""
        t = text.strip().lower().replace(".", "")
        t = re.sub(r"^\s*at\s+", "", t)
        t = t.strip()
        if not t:
            return None
        if re.search(r"\b(january|february|march|april|may|june|july|august|september|october|november|december)\b", t):
            return None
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
            if has_pm and 1 <= h <= 11:
                return h + 12
            if has_pm and h == 12:
                return 12
            if has_am and h == 12:
                return 0
            if has_am and 1 <= h <= 11:
                return h
            return h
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
        if "noon" in t or "midday" in t:
            return "12:00"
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
                if 1 <= h <= 7:
                    h += 12
                elif h == 8:
                    h = 8
                elif h == 12:
                    h = 12
            if 0 <= h <= 23:
                return f"{h:02d}:00"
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
        """Use OpenAI to parse natural time phrases into HH:MM (24h)."""
        if not settings.openai_api_key or not text.strip():
            return None
        if re.search(r"\b(january|february|march|april|may|june|july|august|september|october|november|december)\b", text.strip().lower()):
            return None
        prompt = (
            f"The user said: \"{text.strip()}\"\n\n"
            "We need a time of day (e.g. 2 PM, 10 AM). If the user gave a time, reply with ONLY 24h HH:MM (e.g. 14:30, 09:00). "
            "If they said a date or no clear time, reply exactly: NONE"
        )
        try:
            from openai import AsyncOpenAI
            client = AsyncOpenAI(api_key=settings.openai_api_key)
            response = await client.chat.completions.create(
                model="gpt-4o-mini",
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
            m = re.match(r"(\d{1,2})\b", raw)
            if m:
                h = int(m.group(1))
                if 0 <= h <= 23:
                    return f"{h:02d}:00"
            return None
        except Exception as e:
            logger.warning("Browser voice OpenAI time parse failed: %s", e)
            return None

    async def _handle_booking_step(self, user_text: str) -> Optional[str]:
        """Process one step of voice booking; return next prompt or confirmation."""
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
            return "What date would you like? You can say tomorrow, or a date like 25 March"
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
            conv_id = await self._get_conversation_id()
            admin_id = None
            if conv_id:
                from sqlalchemy import select
                from app.models.conversation import Conversation
                from app.db.database import AsyncSessionLocal
                async with AsyncSessionLocal() as db:
                    conv_result = await db.execute(select(Conversation).where(Conversation.id == conv_id))
                    conv = conv_result.scalar_one_or_none()
                    if conv:
                        admin_id = conv.admin_id
                    success, msg, booking_link = await create_booking_via_calendar_checked(db, payload, admin_id=admin_id)
            else:
                from app.db.database import AsyncSessionLocal
                async with AsyncSessionLocal() as db:
                    success, msg, booking_link = await create_booking_via_calendar_checked(db, payload, admin_id=None)
            self._booking_step = None
            self._booking_data = {}
            lead_id = None
            if conv_id and success:
                _, lead_id = await update_lead_booking_from_voice(conv_id, payload, booking_link=booking_link)
            if success:
                from app.db.database import AsyncSessionLocal
                calendar_tz = getattr(settings, "google_calendar_timezone", None) or "Asia/Kolkata"
                slot_utc = _slot_start_utc(payload["date"], payload["time"], calendar_tz)
                if slot_utc:
                    async with AsyncSessionLocal() as db:
                        await create_booking_record(
                            db,
                            name=payload["name"],
                            email=payload["email"],
                            booking_slot_start_utc=slot_utc,
                            source="voice_browser",
                            lead_id=lead_id,
                            admin_id=admin_id,
                            phone=payload.get("phone"),
                            booking_link=booking_link,
                        )
                        await db.commit()
            date_str = payload.get("date", "")
            time_str = payload.get("time", "")
            if success:
                logger.info("Browser voice booking created: %s", payload)
                return f"Your meeting is scheduled for {date_str} at {time_str}. You'll receive a confirmation shortly. Anything else?"
            return msg or f"Your meeting could not be saved for {date_str} at {time_str}. Please try another time. Anything else?"
        return None

    async def _get_fallback_text(self) -> str:
        """Return bot's fallback prompt or default."""
        bot_id = await self._get_bot_id()
        try:
            async with AsyncSessionLocal() as db:
                return await get_bot_prompt_content(db, bot_id, PromptType.FALLBACK)
        except Exception:
            return DEFAULT_FALLBACK

    async def _get_greeting_text(self) -> str:
        """Return bot's greeting prompt or default (for short hello/hi replies)."""
        bot_id = await self._get_bot_id()
        try:
            async with AsyncSessionLocal() as db:
                return await get_bot_prompt_content(db, bot_id, PromptType.GREETING)
        except Exception:
            return DEFAULT_GREETING

    # ------------------------------------------------------------------
    # Deepgram streaming STT — low-latency path
    # ------------------------------------------------------------------

    async def _start_deepgram_streaming(self) -> bool:
        """Open a persistent Deepgram streaming WebSocket for real-time STT.
        Returns True if the connection started successfully, False on error/missing key.
        When active, audio chunks are forwarded directly to Deepgram and final
        transcripts are put into self._transcript_queue (no fixed buffer wait).
        """
        if not settings.deepgram_api_key:
            return False
        try:
            from deepgram import DeepgramClient, LiveTranscriptionEvents, LiveOptions
        except ImportError:
            logger.debug("deepgram-sdk not installed; using batch STT fallback")
            return False
        try:
            deepgram = DeepgramClient(settings.deepgram_api_key)
            conn = deepgram.listen.asynclive.v("1")

            async def on_transcript(self_dg, result, **kwargs):
                try:
                    alts = result.channel.alternatives
                    if not alts:
                        return
                    transcript = (alts[0].transcript or "").strip()
                    if transcript and result.is_final:
                        # Echo suppression: ignore audio picked up while bot was speaking
                        if time.monotonic() - self._last_speak_end_time < 1.5:
                            return
                        await self._transcript_queue.put(transcript)
                except Exception as exc:
                    logger.debug("Deepgram on_transcript error: %s", exc)

            async def on_error(self_dg, error, **kwargs):
                logger.warning("Deepgram streaming error: %s", error)

            conn.on(LiveTranscriptionEvents.Transcript, on_transcript)
            conn.on(LiveTranscriptionEvents.Error, on_error)

            endpointing_ms = int(getattr(settings, "deepgram_endpointing_ms", 300))
            utterance_end_ms = int(getattr(settings, "twilio_utterance_end_ms", 1000))
            options = LiveOptions(
                model="nova-2",
                language="en",
                smart_format=True,
                interim_results=True,
                utterance_end_ms=utterance_end_ms,
                vad_events=True,
                endpointing=endpointing_ms,
            )
            started = await conn.start(options)
            if not started:
                logger.warning("Deepgram streaming: start() returned False; falling back to batch STT")
                return False
            self._deepgram_connection = conn
            logger.info("Browser voice: Deepgram streaming STT started (endpointing=%dms)", endpointing_ms)
            return True
        except Exception as e:
            logger.warning("Deepgram streaming failed to start (will use batch STT): %s", e)
            self._deepgram_connection = None
            return False

    async def _audio_receive_loop(self):
        """Forward browser audio chunks directly to Deepgram streaming WS (no buffer wait)."""
        while self.is_connected:
            try:
                message = await asyncio.wait_for(self.websocket.receive(), timeout=30.0)
                if message.get("type") == "websocket.disconnect":
                    logger.info("Browser voice disconnect (streaming): %s", self.session_id)
                    break
                text = message.get("text")
                if text is not None:
                    try:
                        msg = json.loads(text)
                        if msg.get("type") == "audio_format" and msg.get("encoding") == "linear16":
                            self._audio_encoding = "linear16"
                            self._audio_sample_rate = int(msg.get("sampleRate", 16000)) or 16000
                            logger.info("Browser voice streaming: PCM linear16 %s Hz", self._audio_sample_rate)
                    except (json.JSONDecodeError, TypeError):
                        pass
                    continue
                data = message.get("bytes")
                if data is None or len(data) == 0:
                    continue
                # Echo suppression: skip audio immediately after bot spoke
                if time.monotonic() - self._last_speak_end_time < 1.5:
                    continue
                # Forward audio directly to Deepgram (no buffering = minimal STT latency)
                if self._deepgram_connection:
                    try:
                        await self._deepgram_connection.send(data)
                    except Exception as e:
                        logger.warning("Deepgram streaming send error: %s", e)
            except asyncio.TimeoutError:
                continue
            except WebSocketDisconnect:
                logger.info("Browser voice disconnected (streaming): %s", self.session_id)
                break
            except Exception as e:
                logger.error("Audio receive loop error: %s", e)
                break
        self.is_connected = False

    async def _transcript_process_loop(self):
        """Read final transcripts from Deepgram streaming and generate AI responses.
        Each transcript triggers RAG → LLM (streamed) → TTS (per sentence) in sequence.
        """
        while self.is_connected:
            try:
                transcript = await asyncio.wait_for(self._transcript_queue.get(), timeout=1.0)
            except asyncio.TimeoutError:
                continue
            except Exception:
                break

            if not transcript or not self.is_connected:
                continue
            if self.is_processing:
                logger.debug("Skipping transcript (already processing): %s", transcript[:50])
                continue

            logger.info("Browser voice transcript (streaming): %s", transcript.strip())
            self._consecutive_empty_count = 0
            await self.send_json({"type": "transcript", "text": transcript})

            if transcript.lower() == self.last_transcript.lower():
                continue
            self.last_transcript = transcript
            self.is_processing = True
            try:
                if self._booking_step is not None:
                    response = await self._handle_booking_step(transcript)
                    if response:
                        await self.send_json({"type": "ai_response", "text": response})
                        await self.speak(response)
                        self._last_successful_response_time = time.monotonic()
                elif self._is_booking_intent(transcript):
                    self._booking_step = "name"
                    self._booking_data = {}
                    response = "I'd be happy to help you schedule. What's your full name?"
                    await self.send_json({"type": "ai_response", "text": response})
                    await self.speak(response)
                    self._last_successful_response_time = time.monotonic()
                else:
                    await self.send_json({"type": "ai_thinking"})
                    filler = (getattr(settings, "voice_filler_phrase", None) or "").strip()
                    if filler:
                        await self.send_json({"type": "ai_response", "text": filler})
                        await self.speak(filler)
                    timeout_sec = float(getattr(settings, "voice_ai_response_timeout_seconds", 45.0) or 45.0)
                    timeout_msg = "I'm taking a bit longer than usual. Please try again in a moment."
                    setattr(self, "_stream_has_sent_chunk", False)
                    try:
                        response = await asyncio.wait_for(
                            self.get_ai_response_stream(transcript),
                            timeout=timeout_sec,
                        )
                        if response is not None:
                            self._last_successful_response_time = time.monotonic()
                    except asyncio.TimeoutError:
                        if not getattr(self, "_stream_has_sent_chunk", False):
                            await self.send_json({"type": "ai_response", "text": timeout_msg})
                            await self.speak(timeout_msg)
                        self._last_successful_response_time = time.monotonic()
                    except Exception as e:
                        logger.error("AI response error in transcript loop: %s", e)
                        fallback = await self._get_fallback_text()
                        await self.send_json({"type": "ai_response", "text": fallback})
                        await self.speak(fallback)
            finally:
                self.is_processing = False
        self.is_connected = False

    # ------------------------------------------------------------------

    async def handle_connection(self):
        """Main handler for the WebSocket connection."""
        await self.websocket.accept()
        self.is_connected = True
        # Single connection per session: close any existing so user gets one clear voice (no echo)
        existing = _voice_connections.get(self.session_id)
        if existing is not None and existing is not self.websocket:
            try:
                await existing.close(code=1000, reason="Replaced by new connection")
            except Exception:
                pass
            _voice_connections.pop(self.session_id, None)
        _voice_connections[self.session_id] = self.websocket
        self._last_speak_end_time = time.monotonic()

        logger.info(f"Browser voice connected: session={self.session_id}")

        # Send initial greeting (cooldown avoids transcribing greeting playback)
        await self.send_greeting()

        # Try Deepgram streaming STT for near-zero STT latency (no fixed buffer wait)
        self._using_streaming_stt = await self._start_deepgram_streaming()
        if self._using_streaming_stt:
            try:
                audio_task = asyncio.create_task(self._audio_receive_loop())
                transcript_task = asyncio.create_task(self._transcript_process_loop())
                done, pending = await asyncio.wait(
                    [audio_task, transcript_task],
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in pending:
                    task.cancel()
                    try:
                        await task
                    except (asyncio.CancelledError, Exception):
                        pass
            except Exception as e:
                logger.error(f"Browser voice streaming error: {e}")
                await self.send_json({"type": "error", "message": str(e)})
            finally:
                self.is_connected = False
                if self._deepgram_connection:
                    try:
                        await self._deepgram_connection.finish()
                    except Exception:
                        pass
                    self._deepgram_connection = None
                _voice_connections.pop(self.session_id, None)
            return  # Streaming path done; skip batch path below

        try:
            while self.is_connected:
                try:
                    # Receive message (binary audio or text format hint from browser)
                    message = await asyncio.wait_for(self.websocket.receive(), timeout=30.0)
                    if message.get("type") == "websocket.disconnect":
                        logger.info(f"Browser voice disconnect: {self.session_id}")
                        break
                    text = message.get("text")
                    if text is not None:
                        try:
                            msg = json.loads(text)
                            if msg.get("type") == "audio_format" and msg.get("encoding") == "linear16":
                                self._audio_encoding = "linear16"
                                self._audio_sample_rate = int(msg.get("sampleRate", 16000)) or 16000
                                logger.info("Browser voice: client using PCM linear16 %s Hz", self._audio_sample_rate)
                            elif msg.get("type") == "flush_speech" and self._audio_encoding == "linear16" and self._audio_sample_rate:
                                # Client detected end of speech (silence); process whatever we have so far (no fixed delay)
                                min_bytes = self._audio_sample_rate * 2 // 2  # at least ~0.5s
                                if len(self._pcm_buffer) >= min_bytes:
                                    chunk = bytes(self._pcm_buffer)
                                    self._pcm_buffer.clear()
                                    await self.process_audio_buffer(single_chunk=chunk)
                        except (json.JSONDecodeError, TypeError):
                            logger.debug("Browser voice ignoring text frame: %s", (text or "")[:80])
                        continue
                    data = message.get("bytes")
                    if data is None or len(data) == 0:
                        continue
                    # Skip audio for 1.5s after bot finished speaking so we don't transcribe echo / bot's voice
                    if time.monotonic() - self._last_speak_end_time < 1.5:
                        continue
                    # PCM path: accumulate and process when we have enough audio (full question in one chunk = better for long questions)
                    if self._audio_encoding == "linear16" and self._audio_sample_rate:
                        self._pcm_buffer.extend(data)
                        want = int(self._audio_sample_rate * 2 * _pcm_buffer_seconds())  # 16-bit mono
                        if len(self._pcm_buffer) >= want:
                            chunk = bytes(self._pcm_buffer[:want])
                            self._pcm_buffer = self._pcm_buffer[want:]
                            await self.process_audio_buffer(single_chunk=chunk)
                        continue
                    # WebM path
                    if len(data) >= 3500:
                        logger.info("Browser voice: received WebM chunk %s bytes", len(data))
                        await self.process_audio_buffer(single_chunk=data)
                    else:
                        self._audio_chunks.append(bytes(data))
                        total = sum(len(c) for c in self._audio_chunks)
                        if total >= 4500:
                            await self.process_audio_buffer()
                        
                except asyncio.TimeoutError:
                    if time.monotonic() - self._last_speak_end_time < 2.0:
                        continue
                    # PCM: flush buffer if we have at least 1s
                    if self._audio_encoding == "linear16" and self._audio_sample_rate and len(self._pcm_buffer) >= self._audio_sample_rate * 2:
                        chunk = bytes(self._pcm_buffer)
                        self._pcm_buffer.clear()
                        await self.process_audio_buffer(single_chunk=chunk)
                    # WebM: process best single chunk if we have one
                    elif self._audio_chunks:
                        best = max(self._audio_chunks, key=len)
                        if len(best) >= 3500:
                            await self.process_audio_buffer(single_chunk=best)
                            self._audio_chunks.clear()
                    continue
                    
                except WebSocketDisconnect:
                    logger.info(f"Browser voice disconnected: {self.session_id}")
                    break
                    
        except Exception as e:
            logger.error(f"Browser voice error: {e}")
            await self.send_json({"type": "error", "message": str(e)})
        finally:
            self.is_connected = False
            _voice_connections.pop(self.session_id, None)
    
    async def send_greeting(self):
        """Send initial greeting audio (from bot's prompt panel or default)."""
        greeting = DEFAULT_GREETING
        try:
            async with AsyncSessionLocal() as db:
                conv_result = await db.execute(
                    select(Conversation).where(Conversation.session_id == self.session_id)
                )
                conv = conv_result.scalar_one_or_none()
                if not conv and self._bot_id:
                    from app.api.websocket import get_or_create_conversation
                    conv = await get_or_create_conversation(self.session_id, db, bot_id=self._bot_id)
                if conv and conv.bot_id:
                    greeting = await get_bot_prompt_content(db, conv.bot_id, PromptType.GREETING)
        except Exception as e:
            logger.debug("Browser voice: could not load bot greeting, using default: %s", e)
        # Send text first
        await self.send_json({
            "type": "ai_response",
            "text": greeting,
        })
        # Then send audio
        await self.speak(greeting)
    
    async def process_audio_buffer(self, single_chunk: Optional[bytes] = None):
        """Process audio: use one WebM blob only (never concatenated – concatenated WebM is invalid).
        single_chunk = one blob from frontend; else use the largest chunk we have."""
        if self.is_processing:
            return
        if single_chunk is not None:
            audio_data = single_chunk
        elif not self._audio_chunks:
            return
        else:
            # Use the largest chunk (one blob from the browser; never concatenated)
            audio_data = max(self._audio_chunks, key=len)
            if len(audio_data) < 2500:
                return
            self._audio_chunks.clear()

        self.is_processing = True

        try:
            # Transcribe: use PCM path if client sent audio_format linear16 (avoids browser WebM rejections)
            if self._audio_encoding == "linear16" and self._audio_sample_rate:
                transcript = await self._transcribe_pcm(audio_data, self._audio_sample_rate)
            else:
                transcript = await self.transcribe_audio(audio_data)
            if not (transcript and transcript.strip()):
                logger.debug("Browser voice: no transcript for %s bytes (STT failed or silent)", len(audio_data))
            
            if transcript and transcript.strip():
                logger.info("Browser voice transcript (what bot heard): %s", transcript.strip())
                self._consecutive_empty_count = 0  # User was heard; reset so we don't say "didn't catch" too soon
                # Send transcript to client
                await self.send_json({
                    "type": "transcript",
                    "text": transcript,
                })
                # Check if it's a new utterance (not just continuation)
                if transcript.lower() != self.last_transcript.lower():
                    self.last_transcript = transcript
                    self.silence_count = 0

                    # ---- Voice booking flow (same as Twilio): collect name, email, date, time then create calendar event ----
                    if self._booking_step is not None:
                        response = await self._handle_booking_step(transcript)
                        if response:
                            await self.send_json({"type": "ai_response", "text": response})
                            await self.speak(response)
                            self._last_successful_response_time = time.monotonic()
                    elif self._is_booking_intent(transcript):
                        # Web call: no pre-linked lead, so always ask name then email then date then time
                        self._booking_step = "name"
                        self._booking_data = {}
                        response = "I'd be happy to help you schedule. What's your full name?"
                        await self.send_json({"type": "ai_response", "text": response})
                        await self.speak(response)
                        self._last_successful_response_time = time.monotonic()
                    else:
                        # Normal flow: RAG + LLM with streaming (answer shown and spoken as it’s generated)
                        await self.send_json({"type": "ai_thinking"})
                        filler = (getattr(settings, "voice_filler_phrase", None) or "").strip()
                        if filler:
                            await self.send_json({"type": "ai_response", "text": filler})
                            await self.speak(filler)
                        # Use 45s so streaming can complete for long answers; only speak timeout message if no chunk was sent yet
                        timeout_sec = getattr(settings, "voice_ai_response_timeout_seconds", 45.0) or 45.0
                        timeout_msg = "I'm taking a bit longer than usual. Please try again in a moment."
                        setattr(self, "_stream_has_sent_chunk", False)
                        try:
                            response = await asyncio.wait_for(
                                self.get_ai_response_stream(transcript),
                                timeout=float(timeout_sec),
                            )
                            if response is not None:
                                self._last_successful_response_time = time.monotonic()
                        except asyncio.TimeoutError:
                            already_streaming = getattr(self, "_stream_has_sent_chunk", False)
                            logger.warning("get_ai_response_stream timed out (%.0fs) already_streaming=%s", timeout_sec, already_streaming)
                            if not already_streaming:
                                await self.send_json({"type": "ai_response", "text": timeout_msg})
                                await self.speak(timeout_msg)
                            self._last_successful_response_time = time.monotonic()
                        except Exception as e:
                            logger.error(f"Error getting/sending AI response: {e}")
                            fallback = await self._get_fallback_text()
                            await self.send_json({"type": "ai_response", "text": fallback})
                            await self.speak(fallback)
                            self._last_successful_response_time = time.monotonic()
            else:
                self.silence_count += 1
                self._consecutive_empty_count += 1
                # Only say "I didn't catch that" after 4+ consecutive empty chunks (avoids interrupting long answers; lets user finish)
                if not self._stt_unavailable_sent and not settings.deepgram_api_key and not settings.openai_api_key:
                    self._stt_unavailable_sent = True
                    await self.send_json({
                        "type": "error",
                        "message": "Speech recognition not configured. Set DEEPGRAM_API_KEY or OPENAI_API_KEY.",
                    })
                elif settings.deepgram_api_key or settings.openai_api_key:
                    # Don't say "I didn't catch that" if we recently answered (covers long TTS; avoid mid-answer interruption)
                    recently_answered = time.monotonic() - self._last_successful_response_time < 50.0
                    if (
                        self._consecutive_empty_count >= 4
                        and time.monotonic() - self._last_fallback_time > 20.0
                        and not recently_answered
                    ):
                        self._last_fallback_time = time.monotonic()
                        logger.info(f"Browser voice: no transcript for {len(audio_data)} bytes after {self._consecutive_empty_count} chunks; sending fallback")
                        fallback = await self._get_fallback_text()
                        await self.send_json({"type": "ai_response", "text": fallback})
                        await self.speak(fallback)
                
        except Exception as e:
            logger.error(f"Error processing audio: {e}")
        finally:
            self.is_processing = False
    
    async def transcribe_audio(self, audio_data: bytes) -> Optional[str]:
        """Transcribe audio. Use raw WebM only (Deepgram/Whisper). Skip ffmpeg – browser WebM is often invalid for ffmpeg."""
        if not settings.deepgram_api_key and not settings.openai_api_key:
            logger.warning("Browser voice: no STT API keys (set DEEPGRAM_API_KEY or OPENAI_API_KEY)")
            return None
        logger.info("Browser voice: STT for %s bytes (raw WebM)", len(audio_data))
        text = await self._transcribe_raw(audio_data)
        if text:
            return text
        # Optional: try ffmpeg→WAV only when raw failed (browser WebM often fails ffmpeg with EBML errors)
        wav_data = await self.convert_to_wav(audio_data)
        if wav_data:
            text = await self._transcribe_wav(wav_data)
            if text:
                return text
        if not self._logged_stt_failure:
            self._logged_stt_failure = True
            logger.warning(
                "Browser voice: no transcript for %s bytes. Check DEEPGRAM_API_KEY / OPENAI_API_KEY; ensure mic is working.",
                len(audio_data),
            )
        return None

    async def _transcribe_raw(self, audio_data: bytes) -> Optional[str]:
        """Transcribe raw WebM/Opus bytes (no conversion). Deepgram and Whisper accept webm."""
        # Try Deepgram with raw WebM (encoding=webm helps with browser Opus/WebM)
        if settings.deepgram_api_key:
            try:
                import httpx
                async with httpx.AsyncClient() as client:
                    response = await client.post(
                        "https://api.deepgram.com/v1/listen",
                        params={
                            "model": "nova-2",
                            "language": "en",
                            "smart_format": "true",
                        },
                        headers={
                            "Authorization": f"Token {settings.deepgram_api_key}",
                            "Content-Type": "audio/webm",
                        },
                        content=audio_data,
                        timeout=15.0,
                    )
                    if response.status_code == 200:
                        result = response.json()
                        alternatives = result.get("results", {}).get("channels", [{}])[0].get("alternatives", [])
                        if alternatives:
                            text = (alternatives[0].get("transcript") or "").strip()
                            if text:
                                logger.info("Deepgram interpreted: %s", text)
                                return text
                    else:
                        logger.warning(
                            "Deepgram STT failed: status=%s body=%s",
                            response.status_code,
                            (response.text or "")[:300],
                        )
            except Exception as e:
                logger.warning("Deepgram STT error: %s", e)

        # Try Whisper with raw WebM
        if settings.openai_api_key:
            try:
                from openai import AsyncOpenAI
                import io
                client = AsyncOpenAI(api_key=settings.openai_api_key)
                audio_file = io.BytesIO(audio_data)
                audio_file.name = "audio.webm"
                transcript = await client.audio.transcriptions.create(
                    model="whisper-1",
                    file=audio_file,
                )
                text = (transcript.text or "").strip()
                if text:
                    logger.info("Whisper interpreted: %s", text)
                    return text
            except Exception as e:
                logger.warning("Whisper STT error: %s", e)

        return None

    async def _transcribe_pcm(self, audio_data: bytes, sample_rate: int) -> Optional[str]:
        """Transcribe raw PCM (linear16, mono). Same format Twilio uses for STT – reliable for web voice."""
        if not settings.deepgram_api_key:
            return None
        # Require at least ~0.5s of audio (sample_rate * 2 bytes * 0.5)
        min_bytes = sample_rate * 2 // 2
        if len(audio_data) < min_bytes:
            return None
        try:
            import httpx
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    "https://api.deepgram.com/v1/listen",
                    params={
                        "model": "nova-2",
                        "language": "en",
                        "smart_format": "true",
                        "encoding": "linear16",
                        "sample_rate": str(sample_rate),
                        "channels": "1",
                    },
                    headers={
                        "Authorization": f"Token {settings.deepgram_api_key}",
                        "Content-Type": "audio/pcm",
                    },
                    content=audio_data,
                    timeout=15.0,
                )
                if response.status_code == 200:
                    result = response.json()
                    alternatives = result.get("results", {}).get("channels", [{}])[0].get("alternatives", [])
                    if alternatives:
                        text = (alternatives[0].get("transcript") or "").strip()
                        if text:
                            logger.info("Deepgram interpreted: %s", text)
                            return text
                else:
                    logger.warning(
                        "Deepgram PCM STT failed: status=%s body=%s",
                        response.status_code,
                        (response.text or "")[:300],
                    )
        except Exception as e:
            logger.warning("Deepgram PCM STT error: %s", e)
        return None

    async def _transcribe_wav(self, wav_data: bytes) -> Optional[str]:
        """Transcribe WAV bytes (used after ffmpeg conversion)."""
        if settings.deepgram_api_key:
            try:
                import httpx
                async with httpx.AsyncClient() as client:
                    response = await client.post(
                        "https://api.deepgram.com/v1/listen",
                        params={
                            "model": "nova-2",
                            "language": "en",
                            "smart_format": "true",
                        },
                        headers={
                            "Authorization": f"Token {settings.deepgram_api_key}",
                            "Content-Type": "audio/wav",
                        },
                        content=wav_data,
                        timeout=10.0,
                    )
                    if response.status_code == 200:
                        result = response.json()
                        alternatives = result.get("results", {}).get("channels", [{}])[0].get("alternatives", [])
                        if alternatives:
                            text = (alternatives[0].get("transcript") or "").strip()
                            if text:
                                logger.info("Deepgram interpreted: %s", text)
                                return text
            except Exception as e:
                logger.debug("Deepgram (WAV) error: %s", e)

        if settings.openai_api_key:
            try:
                from openai import AsyncOpenAI
                import io
                client = AsyncOpenAI(api_key=settings.openai_api_key)
                audio_file = io.BytesIO(wav_data)
                audio_file.name = "audio.wav"
                transcript = await client.audio.transcriptions.create(
                    model="whisper-1",
                    file=audio_file,
                )
                text = (transcript.text or "").strip()
                if text:
                    logger.info("Whisper interpreted: %s", text)
                    return text
            except Exception as e:
                logger.debug("Whisper (WAV) error: %s", e)

        return None

    def _ffmpeg_path(self) -> Optional[str]:
        """Return path to ffmpeg binary (from PATH, with a common fallback)."""
        import shutil
        return shutil.which("ffmpeg") or ("/usr/bin/ffmpeg" if os.path.exists("/usr/bin/ffmpeg") else None)

    async def _convert_bytes_to_wav(self, audio_data: bytes, input_path: str) -> Optional[bytes]:
        """Run ffmpeg on audio_data written to input_path; return WAV bytes from stdout or None.
        Writing WAV to pipe:1 avoids temp output files and exit code 183 (file-already-exists) in containers.
        """
        ffmpeg_bin = self._ffmpeg_path()
        if not ffmpeg_bin:
            return None
        try:
            with open(input_path, "wb") as f:
                f.write(audio_data)
            process = await asyncio.create_subprocess_exec(
                ffmpeg_bin,
                "-y", "-loglevel", "error",
                "-i", input_path,
                "-ar", "16000", "-ac", "1",
                "-f", "wav", "pipe:1",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await process.communicate()
            if process.returncode != 0 and stderr:
                err_text = stderr.decode(errors="replace")[:500]
                # Browser WebM often invalid for ffmpeg (EBML/concatenated); log at debug to avoid noise
                if "EBML" in err_text or "Invalid data" in err_text:
                    logger.debug("ffmpeg could not decode browser WebM (expected): %s", err_text[:200])
                elif not self._logged_stt_failure:
                    self._logged_stt_failure = True
                    logger.warning("ffmpeg conversion failed (returncode=%s): %s", process.returncode, err_text)
            if process.returncode == 0 and stdout:
                return stdout
        except Exception as e:
            if not self._logged_stt_failure:
                logger.warning("ffmpeg conversion error: %s", e)
        return None

    async def convert_to_wav(self, audio_data: bytes) -> Optional[bytes]:
        """Convert WebM to WAV using ffmpeg (output to pipe to avoid exit 183). Tries full buffer, then first/last chunk."""
        if not self._ffmpeg_path():
            logger.debug("ffmpeg not found; skipping WAV conversion")
            return None

        def temp_input():
            fd, inp = tempfile.mkstemp(suffix=".webm", prefix="voice_")
            os.close(fd)
            return inp

        def cleanup(path: str):
            if os.path.exists(path):
                try:
                    os.unlink(path)
                except OSError:
                    pass

        # Try full buffer first
        inp = temp_input()
        try:
            wav = await self._convert_bytes_to_wav(audio_data, inp)
            if wav:
                return wav
        finally:
            cleanup(inp)

        # Concatenated WebM often invalid; try first chunk only (first blob is often valid)
        if len(audio_data) > 3000:
            first_chunk = audio_data[: min(120000, len(audio_data) // 2)]
            inp = temp_input()
            try:
                wav = await self._convert_bytes_to_wav(first_chunk, inp)
                if wav:
                    return wav
            finally:
                cleanup(inp)

        if len(audio_data) > 8000:
            last_chunk = audio_data[-60000:]
            inp = temp_input()
            try:
                wav = await self._convert_bytes_to_wav(last_chunk, inp)
                if wav:
                    return wav
            finally:
                cleanup(inp)

        return None
    
    async def get_ai_response(self, user_text: str) -> Optional[str]:
        """Get response from OpenAI. Answers only from this bot's KB; no general knowledge when no context."""
        if not settings.openai_api_key:
            return "I'm sorry, but I'm having trouble processing your request."

        self.message_history.append({"role": "user", "content": user_text})
        # Keep only last 3 exchanges (6 messages) so context stays small and responses stay fast
        if len(self.message_history) > 12:
            self.message_history = self.message_history[-12:]

        try:
            rag_context = None
            try:
                rag_context = await asyncio.wait_for(
                    self.get_rag_context(user_text),
                    timeout=3.0,
                )
            except asyncio.TimeoutError:
                logger.debug("RAG context timed out")

            if not rag_context or not rag_context.strip():
                # Allow short greeting for hello/hi so voice feels natural; otherwise use bot's fallback
                u = (user_text or "").strip().lower()
                if u in ("hello", "hi", "hey", "hi there", "hello there"):
                    out = await self._get_greeting_text()
                    self.message_history.append({"role": "assistant", "content": out})
                    return out
                out = await self._get_fallback_text()
                self.message_history.append({"role": "assistant", "content": out})
                return out

        except Exception as e:
            logger.error("RAG error in get_ai_response: %s", e)
            out = await self._get_fallback_text()
            self.message_history.append({"role": "assistant", "content": out})
            return out

        from openai import AsyncOpenAI

        client = AsyncOpenAI(api_key=settings.openai_api_key)

        fallback_instruction = await self._get_fallback_text()
        # Use bot's system prompt from prompt section when this session has a bot
        bot_system = ""
        bot_id = await self._get_bot_id()
        if bot_id:
            try:
                async with AsyncSessionLocal() as db:
                    bot_system = (await get_bot_prompt_content(db, bot_id, PromptType.SYSTEM)).strip()
            except Exception:
                pass
        if not bot_system:
            bot_system = "You are a helpful AI assistant on a voice call."
        # Keep system add-on short to reduce latency and token use
        system_prompt = (bot_system[:800] if len(bot_system) > 800 else bot_system) + """
- Be concise (1-3 sentences). Prefer 1-2 for voice.
- Answer ONLY from the knowledge base text provided below. Do not use general knowledge or add information from outside that text.
- If the text does not actually answer the question, say: """ + fallback_instruction.replace("\n", " ").strip() + """
- End with a short closing like "Anything else?" """

        messages = [{"role": "system", "content": system_prompt}]
        # Use only last 3 exchanges (6 messages) to keep prompt small and avoid slowdown
        messages.extend(self.message_history[-6:])
        messages.append({
            "role": "system",
            "content": f"Knowledge base (use ONLY this to answer):\n\n{rag_context}",
        })

        try:
            _voice_model = getattr(settings, "voice_openai_model", None) or "gpt-4o-mini"
            response = await client.chat.completions.create(
                model=_voice_model,
                messages=messages,
                max_tokens=getattr(settings, "voice_llm_max_tokens", 180),
                temperature=getattr(settings, "voice_llm_temperature", 0.2),
            )
            ai_response = response.choices[0].message.content
            self.message_history.append({"role": "assistant", "content": ai_response})
            return ai_response
        except Exception as e:
            logger.error("OpenAI error: %s", e)
            return "I apologize, but I'm having a technical issue. Could you please repeat that?"

    def _pop_sentences_from_buffer(self, buffer: str, max_chunk_chars: int = 80):
        """Pop complete sentences (or a chunk) from buffer. Returns (list of sentences, remaining buffer)."""
        sentences = []
        while True:
            for end in (". ", "! ", "? ", ".\n", "!\n", "?\n"):
                i = buffer.find(end)
                if i >= 0:
                    sentence = buffer[: i + len(end)].strip()
                    buffer = buffer[i + len(end) :].lstrip()
                    if sentence:
                        sentences.append(sentence)
                    break
            else:
                if len(buffer) >= max_chunk_chars:
                    last_space = buffer.rfind(" ", 0, max_chunk_chars + 1)
                    cut = last_space if last_space > max_chunk_chars // 2 else max_chunk_chars
                    sentence = buffer[:cut].strip()
                    buffer = buffer[cut:].lstrip()
                    if sentence:
                        sentences.append(sentence)
                else:
                    break
        return sentences, buffer

    async def get_ai_response_stream(self, user_text: str):
        """
        Stream LLM response; send each sentence to UI (ai_response_chunk) and speak as it arrives.
        Returns full response text when done, or None on error.
        """
        if not settings.openai_api_key:
            await self.speak("I'm sorry, but I'm having trouble processing your request.")
            return None

        self.message_history.append({"role": "user", "content": user_text})
        if len(self.message_history) > 12:
            self.message_history = self.message_history[-12:]

        try:
            rag_context = None
            try:
                rag_context = await asyncio.wait_for(
                    self.get_rag_context(user_text),
                    timeout=3.0,
                )
            except asyncio.TimeoutError:
                logger.debug("RAG context timed out")

            if not rag_context or not rag_context.strip():
                u = (user_text or "").strip().lower()
                if u in ("hello", "hi", "hey", "hi there", "hello there"):
                    out = await self._get_greeting_text()
                    self.message_history.append({"role": "assistant", "content": out})
                    await self.send_json({"type": "ai_response", "text": out})
                    await self.speak(out)
                    return out
                out = await self._get_fallback_text()
                self.message_history.append({"role": "assistant", "content": out})
                await self.send_json({"type": "ai_response", "text": out})
                await self.speak(out)
                return out
        except Exception as e:
            logger.error("RAG error in get_ai_response_stream: %s", e)
            out = await self._get_fallback_text()
            self.message_history.append({"role": "assistant", "content": out})
            await self.send_json({"type": "ai_response", "text": out})
            await self.speak(out)
            return out

        from openai import AsyncOpenAI

        client = AsyncOpenAI(api_key=settings.openai_api_key)
        fallback_instruction = await self._get_fallback_text()
        bot_system = ""
        bot_id = await self._get_bot_id()
        if bot_id:
            try:
                async with AsyncSessionLocal() as db:
                    bot_system = (await get_bot_prompt_content(db, bot_id, PromptType.SYSTEM)).strip()
            except Exception:
                pass
        if not bot_system:
            bot_system = "You are a helpful AI assistant on a voice call."
        system_prompt = (bot_system[:800] if len(bot_system) > 800 else bot_system) + """
- Be concise (1-3 sentences). Prefer 1-2 for voice.
- Answer ONLY from the knowledge base text provided below. Do not use general knowledge or add information from outside that text.
- If the text does not actually answer the question, say: """ + fallback_instruction.replace("\n", " ").strip() + """
- End with a short closing like "Anything else?" """

        messages = [{"role": "system", "content": system_prompt}]
        messages.extend(self.message_history[-6:])
        messages.append({
            "role": "system",
            "content": f"Knowledge base (use ONLY this to answer):\n\n{rag_context}",
        })

        try:
            _voice_model = getattr(settings, "voice_openai_model", None) or "gpt-4o-mini"
            stream = await client.chat.completions.create(
                model=_voice_model,
                messages=messages,
                max_tokens=getattr(settings, "voice_llm_max_tokens", 180),
                temperature=getattr(settings, "voice_llm_temperature", 0.2),
                stream=True,
            )
            buffer = ""
            full_text_parts = []
            sent_ai_speaking = False
            async for chunk in stream:
                if not self.is_connected:
                    break
                if not chunk.choices or not chunk.choices[0].delta.content:
                    continue
                delta = chunk.choices[0].delta.content
                buffer += delta
                full_text_parts.append(delta)
                sentences, buffer = self._pop_sentences_from_buffer(buffer)
                if sentences and self.is_connected:
                    if not sent_ai_speaking:
                        await self.send_json({"type": "ai_speaking"})
                        sent_ai_speaking = True
                        self._stream_has_sent_chunk = True
                    for sentence in sentences:
                        if not self.is_connected:
                            break
                        logger.info("Assistant said (streamed): %s", sentence)
                        await self.send_json({"type": "ai_response_chunk", "text": sentence})
                        audio_data = await self.text_to_speech(sentence)
                        if audio_data and self.is_connected:
                            await self.websocket.send_bytes(audio_data)
            full_text = "".join(full_text_parts)
            if buffer.strip() and self.is_connected:
                if not sent_ai_speaking:
                    await self.send_json({"type": "ai_speaking"})
                    sent_ai_speaking = True
                    self._stream_has_sent_chunk = True
                logger.info("Assistant said (streamed): %s", buffer.strip())
                await self.send_json({"type": "ai_response_chunk", "text": buffer.strip()})
                audio_data = await self.text_to_speech(buffer.strip())
                if audio_data and self.is_connected:
                    await self.websocket.send_bytes(audio_data)
            if full_text and self.is_connected:
                self.message_history.append({"role": "assistant", "content": full_text})
                await self.send_json({"type": "ai_response", "text": full_text})
            if self.is_connected:
                await self.send_json({"type": "ai_done"})
            return full_text.strip() or None
        except Exception as e:
            logger.error("OpenAI stream error: %s", e)
            fallback = "I apologize, but I'm having a technical issue. Could you please repeat that?"
            await self.send_json({"type": "ai_response", "text": fallback})
            await self.speak(fallback)
            return fallback

    async def get_rag_context(self, query: str) -> Optional[str]:
        """Get relevant context from this bot's knowledge bases only (no other KBs)."""
        try:
            from app.rag.retriever import get_rag_context_for_voice

            kb_ids = await self._get_knowledge_base_ids()
            async with AsyncSessionLocal() as db:
                return await get_rag_context_for_voice(
                    query,
                    db=db,
                    keyword_timeout=0.5,
                    semantic_timeout=1.0,
                    top_k=5,
                    max_chunks=15,
                    knowledge_base_ids=kb_ids,
                )
        except Exception as e:
            logger.error("RAG error: %s", e)
        return None
    
    async def speak(self, text: str):
        """Convert text to speech and send audio."""
        if not self.is_connected:
            return
        logger.info("Assistant said: %s", text)
        await self.send_json({"type": "ai_speaking"})
        if not self.is_connected:
            return
        try:
            audio_data = await self.text_to_speech(text)
            if audio_data and self.is_connected:
                await self.websocket.send_bytes(audio_data)
        except Exception as e:
            if "ClientDisconnected" in type(e).__name__ or "ConnectionClosed" in type(e).__name__:
                logger.debug("Client disconnected during TTS send")
            else:
                logger.exception("TTS or send_bytes failed: %s", e)
            self.is_connected = False
        finally:
            self._last_speak_end_time = time.monotonic()
            if self.is_connected:
                await self.send_json({"type": "ai_done"})
    
    async def text_to_speech(self, text: str) -> Optional[bytes]:
        """Convert text to speech. Uses Smallest.ai (sub-200ms) when TTS_PROVIDER=smallest,
        otherwise OpenAI TTS. Configure TTS_PROVIDER in .env."""
        tts_provider = (getattr(settings, "tts_provider", "openai") or "openai").lower()

        # Smallest.ai Lightning TTS: ~150-200ms TTFA, much faster than OpenAI
        if tts_provider == "smallest":
            smallest_key = getattr(settings, "smallest_ai_api_key", None)
            if smallest_key:
                try:
                    import httpx
                    voice_id = getattr(settings, "smallest_ai_voice_id", "emily") or "emily"
                    async with httpx.AsyncClient() as client:
                        response = await client.post(
                            "https://waves.smallest.ai/api/v1/lightning/get_speech",
                            json={
                                "text": text,
                                "voice_id": voice_id,
                                "sample_rate": 24000,
                                "add_wav_header": True,
                            },
                            headers={"Authorization": f"Bearer {smallest_key}"},
                            timeout=8.0,
                        )
                        if response.status_code == 200:
                            return response.content
                        logger.warning("Smallest.ai TTS status=%s body=%s", response.status_code, response.text[:200])
                except Exception as e:
                    logger.warning("Smallest.ai TTS error (falling back to OpenAI): %s", e)
            else:
                logger.warning("TTS_PROVIDER=smallest but SMALLEST_AI_API_KEY not set; falling back to OpenAI")

        # OpenAI TTS (default): tts-1 is faster, tts-1-hd is higher quality
        if settings.openai_api_key:
            try:
                from openai import AsyncOpenAI
                client = AsyncOpenAI(api_key=settings.openai_api_key)
                response = await client.audio.speech.create(
                    model=settings.openai_tts_model,
                    voice="nova",
                    input=text,
                    response_format="mp3",
                )
                return response.content
            except Exception as e:
                logger.exception("OpenAI TTS error: %s", e)

        return None
    
    async def send_json(self, data: dict):
        """Send JSON message to client. Sets is_connected=False on failure."""
        if not self.is_connected:
            return
        try:
            await self.websocket.send_text(json.dumps(data))
        except Exception as e:
            self.is_connected = False
            # Client already disconnected – log at debug to avoid noisy tracebacks
            if "ClientDisconnected" in type(e).__name__ or "ConnectionClosed" in type(e).__name__:
                logger.debug("Browser voice client disconnected while sending (type=%s)", data.get("type"))
            else:
                logger.exception("Error sending message (type=%s): %s", data.get("type"), e)


async def handle_browser_voice(websocket: WebSocket, session_id: str, bot_id: Optional[str] = None):
    """Entry point for browser voice WebSocket. bot_id from query (embed) ensures conversation/KB exist."""
    handler = BrowserVoiceHandler(websocket, session_id, bot_id=bot_id)
    await handler.handle_connection()
