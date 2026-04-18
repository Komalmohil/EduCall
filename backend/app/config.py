"""Application configuration management."""

import logging
import os
from functools import lru_cache
from typing import Optional

from pydantic import field_validator
from pydantic_settings import BaseSettings

logger = logging.getLogger(__name__)

# Default TZ when detection fails
_DEFAULT_TIMEZONE = "UTC"
# Cache for one-time timezone detection
_detected_timezone: Optional[str] = None


def _is_valid_iana_timezone(tz: str) -> bool:
    """Return True if tz is a valid IANA timezone name (e.g. Asia/Kolkata)."""
    if not tz or not tz.strip():
        return False
    try:
        from zoneinfo import ZoneInfo
        ZoneInfo(tz.strip())
        return True
    except Exception:
        return False


def _detect_timezone_from_ip() -> str:
    """
    Resolve business timezone: system TZ env, then IP geolocation APIs, then UTC.
    Set BUSINESS_HOURS_TIMEZONE in .env to override and skip detection.
    """
    global _detected_timezone
    if _detected_timezone is not None:
        return _detected_timezone

    # 0) System TZ (e.g. set in container or server: TZ=Asia/Kolkata)
    env_tz = os.environ.get("TZ") or ""
    if env_tz and _is_valid_iana_timezone(env_tz):
        _detected_timezone = env_tz.strip()
        logger.info("Using timezone from TZ env: %s", _detected_timezone)
        return _detected_timezone

    # Many APIs return 403 without a browser-like User-Agent
    headers = {
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 (compatible; TimezoneDetect/1.0)",
    }

    # 1) ip-api.com
    try:
        import requests
        r = requests.get(
            "https://ip-api.com/json/?fields=timezone",
            timeout=5,
            headers=headers,
        )
        r.raise_for_status()
        data = r.json()
        tz = (data.get("timezone") or "").strip()
        if tz and _is_valid_iana_timezone(tz):
            _detected_timezone = tz
            logger.info("Detected business timezone from IP (ip-api): %s", tz)
            return tz
    except Exception as e:
        logger.debug("ip-api.com timezone lookup failed: %s", e)

    # 2) ipapi.co
    try:
        import requests
        r = requests.get(
            "https://ipapi.co/json/",
            timeout=5,
            headers=headers,
        )
        r.raise_for_status()
        data = r.json()
        tz = (data.get("timezone") or "").strip()
        if tz and _is_valid_iana_timezone(tz):
            _detected_timezone = tz
            logger.info("Detected business timezone from IP (ipapi.co): %s", tz)
            return tz
    except Exception as e:
        logger.debug("ipapi.co timezone lookup failed: %s", e)

    # 3) ipinfo.io (no key for basic)
    try:
        import requests
        r = requests.get(
            "https://ipinfo.io/json",
            timeout=5,
            headers=headers,
        )
        r.raise_for_status()
        data = r.json()
        tz = (data.get("timezone") or "").strip()
        if tz and _is_valid_iana_timezone(tz):
            _detected_timezone = tz
            logger.info("Detected business timezone from IP (ipinfo.io): %s", tz)
            return tz
    except Exception as e:
        logger.debug("ipinfo.io timezone lookup failed: %s", e)

    logger.warning(
        "Could not detect timezone. Using %s. Set BUSINESS_HOURS_TIMEZONE in .env (e.g. Asia/Kolkata) to override.",
        _DEFAULT_TIMEZONE,
    )
    _detected_timezone = _DEFAULT_TIMEZONE
    return _DEFAULT_TIMEZONE


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # Application
    app_name: str = "AI Voice Agent"
    app_env: str = "development"
    debug: bool = True
    secret_key: str = "change-me-in-production"
    app_url: str = "http://localhost:8000"  # Public URL for webhooks (use ngrok URL in dev)
    # Strip whitespace so APP_URL= https://... in .env still works
    @field_validator("app_url", mode="before")
    @classmethod
    def strip_app_url(cls, v: object) -> str:
        return (v or "").strip() if isinstance(v, str) else (v or "http://localhost:8000")

    # Comma-separated extra CORS origins (e.g. ngrok frontend: https://xxx.ngrok-free.app)
    cors_origins: Optional[str] = None

    # Database (SQLite for local dev, PostgreSQL for production)
    database_url: str = "sqlite:///./aivoice.db"

    # Redis (connection pooling; used for RAG and optional response cache to improve speed)
    redis_url: str = "redis://localhost:6379"
    # If True, cache RAG context in Redis (query → context). Saves ~1.5–2s on voice calls. Set REDIS_RAG_CACHE_ENABLED in .env.
    redis_rag_cache_enabled: bool = True
    # TTL in seconds for RAG cache entries. Set REDIS_RAG_CACHE_TTL_SECONDS in .env.
    redis_rag_cache_ttl_seconds: int = 300
    # If True, cache full responses in Redis (query → reply). Makes voice calls much faster on repeated/similar questions. Set REDIS_RESPONSE_CACHE_ENABLED in .env.
    redis_response_cache_enabled: bool = True
    # TTL in seconds for response cache entries. Set REDIS_RESPONSE_CACHE_TTL_SECONDS in .env.
    redis_response_cache_ttl_seconds: int = 180
    # If True, cache TTS audio (mulaw) in Redis for repeated questions so playback is instant. Set REDIS_AUDIO_CACHE_ENABLED in .env.
    redis_audio_cache_enabled: bool = True
    redis_audio_cache_ttl_seconds: int = 600
    # If True, cache full KB preload in Redis (keyed by knowledge_base_ids). Second call for same bot loads KB from Redis instead of DB (faster). Set REDIS_KB_PRELOAD_ENABLED in .env.
    redis_kb_preload_enabled: bool = False
    redis_kb_preload_ttl_seconds: int = 600

    # TTS for voice: "openai" (default) or "smallest" (Smallest.ai Lightning ~200ms latency). Set TTS_PROVIDER in .env.
    tts_provider: str = "openai"
    # Smallest.ai (when TTS_PROVIDER=smallest): API key and voice. Get key at smallest.ai; voice_id from their docs (e.g. magnus, sophia).
    smallest_ai_api_key: Optional[str] = None
    smallest_ai_voice_id: str = "sophia"  # Smallest voice ID; use "magnus", "sophia" or see smallest.ai voice list (numeric "1" is invalid)

    # MinIO / S3
    minio_endpoint: str = "localhost:9000"
    minio_access_key: str = "minioadmin"
    minio_secret_key: str = "minioadmin123"
    minio_bucket: str = "ai-voice-documents"
    minio_secure: bool = False

    # LiveKit
    livekit_url: str = "ws://localhost:7880"
    livekit_api_key: str = "devkey"
    livekit_api_secret: str = "secret123456789012345678901234567890"

    # OpenAI – all model IDs are configurable via .env; no hardcoding in app code.
    openai_api_key: Optional[str] = None
    # Main chat/completion model: voice and chat assistant replies, tool use. Use a capable model (e.g. gpt-4o, gpt-4-turbo).
    openai_model: str = "gpt-4-turbo-preview"
    # Faster model for chat only (e.g. gpt-4o-mini). Lower latency; set empty to use openai_model. CHAT_OPENAI_MODEL in .env.
    chat_openai_model: Optional[str] = "gpt-4o-mini"
    # Lighter model for: RAG query expansion (synonym/paraphrase), logs summarization, date/time parsing, warm-up calls. Set empty to use openai_model.
    openai_expansion_model: Optional[str] = "gpt-4o-mini"
    # Admin lead validation (Validate / qualification summary JSON). Default gpt-4o-mini; set empty to use openai_model. LEAD_QUALIFICATION_OPENAI_MODEL in .env.
    lead_qualification_openai_model: Optional[str] = "gpt-4o-mini"
    # Embedding model for RAG: semantic search and chunk indexing. Must match dimension (e.g. text-embedding-3-small).
    openai_embedding_model: str = "text-embedding-3-small"
    # RAG embedding provider: "openai" (use LLM provider's embed) or "ollama" (local Ollama). Set EMBEDDING_PROVIDER in .env.
    embedding_provider: str = "openai"
    # Ollama (when EMBEDDING_PROVIDER=ollama): base URL, model name, and vector dimension. Use /api/embed (not /api/embeddings).
    ollama_base_url: str = "http://localhost:11434"
    ollama_embedding_model: str = "bge-m3:latest"  # or nomic-embed-text; you have bge-m3 in Ollama
    ollama_embedding_dim: int = 1024  # bge-m3 default; nomic-embed-text is 768
    # TTS model when using OpenAI for text-to-speech. tts-1 = faster, tts-1-hd = higher quality. For lowest latency use TTS_PROVIDER=smallest.
    openai_tts_model: str = "tts-1"
    # STT model when using OpenAI Whisper for speech-to-text.
    openai_stt_model: str = "whisper-1"
    # Rate limiting to avoid 429: max concurrent chat requests (0 = no limit)
    openai_max_concurrent_requests: int = 5
    # Max requests per minute for chat (0 = no limit). Set to your tier limit minus buffer (e.g. 50 for 60 RPM).
    openai_requests_per_minute: int = 0

    # Deepgram (STT)
    deepgram_api_key: Optional[str] = None

    # ElevenLabs (TTS)
    elevenlabs_api_key: Optional[str] = None
    elevenlabs_voice_id: str = "21m00Tcm4TlvDq8ikWAM"  # Rachel voice

    # Twilio
    twilio_account_sid: Optional[str] = None
    twilio_auth_token: Optional[str] = None
    twilio_phone_number: Optional[str] = None
    # Twilio Conversation Relay — lower-latency path (Twilio handles STT+TTS on their edge)
    # When true, /voice webhooks return ConversationRelay TwiML instead of Media Streams.
    twilio_conversation_relay_enabled: bool = False
    conversation_relay_language: str = "en-US"
    conversation_relay_tts_provider: str = "Google"        # Google | Amazon | ElevenLabs
    conversation_relay_voice: str = "en-US-Journey-O"      # Google voice name
    conversation_relay_transcription_provider: str = "Google"

    # Calendly
    calendly_api_key: Optional[str] = None
    calendly_event_type_uri: Optional[str] = None

    # Google Calendar – direct event creation for voice/chat bookings
    # Credentials: path to your colleague's (or your) service account JSON file.
    # To have events show on a specific person's calendar (e.g. abc@gmail.com):
    # 1) That person must share their Google Calendar with the service account email
    #    (from the JSON "client_email") with "Make changes to events" permission.
    # 2) Set google_calendar_id to that person's email (e.g.abc@gmail.com) for their primary calendar.
    # If google_calendar_id is "primary", events are created on the service account's own calendar (not visible to users).
    google_calendar_credentials_file: Optional[str] = None  # Path to service account JSON
    google_calendar_id: Optional[str] = "primary"  # Calendar ID: use email (e.g. abc@gmail.com) or "primary"
    google_calendar_timezone: str = "Asia/Kolkata"  # Timezone for calendar events (e.g. Indian time)

    # Legacy: schedule webhook (n8n) – only used if Google Calendar is not configured
    schedule_webhook_url: Optional[str] = None
    # Fallback: public booking page URL to set on lead when no calendar link is returned
    booking_page_url: Optional[str] = None

    # Email
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: Optional[str] = None
    smtp_password: Optional[str] = None
    from_email: str = "noreply@example.com"

    # Manager for escalation
    manager_phone_number: Optional[str] = None
    manager_email: Optional[str] = None

    # RAG Configuration
    chunk_size: int = 1000
    chunk_overlap: int = 200
    retrieval_top_k: int = 5
    # Chat: fewer chunks for lower latency (default 3). Set RETRIEVAL_TOP_K_CHAT in .env.
    retrieval_top_k_chat: int = 3
    # SQLite: cap chunks loaded for scoring to reduce latency. Set RETRIEVAL_MAX_CHUNKS_TO_SCORE in .env (e.g. 300–500).
    retrieval_max_chunks_to_score: Optional[int] = 500
    # Chat path: cap chunks scored for RAG (default 50 for lower latency). Lower = faster, higher = better recall. Set RETRIEVAL_MAX_CHUNKS_TO_SCORE_CHAT in .env.
    retrieval_max_chunks_to_score_chat: Optional[int] = 50
    # Max LLM-generated expansion queries for RAG (0 = fastest, 1 = faster, 3 = better recall). Set RAG_MAX_LLM_EXPANSIONS in .env.
    rag_max_llm_expansions: int = 0
    # Min query length (chars) to run LLM expansion; shorter queries skip expansion for lower latency. Set RAG_MIN_QUERY_LENGTH_FOR_LLM_EXPANSION in .env.
    rag_min_query_length_for_llm_expansion: int = 50
    # If False, chat skips rule-based RAG expansions (e.g. "process"/"approach" phrases) for lower latency. Set RAG_USE_RULE_BASED_EXPANSIONS_CHAT in .env.
    rag_use_rule_based_expansions_chat: bool = False
    # If True, chat uses semantic-only RAG (no keyword). False = hybrid (semantic+keyword) for better recall, fewer "I don't know". RAG_CHAT_SEMANTIC_ONLY in .env.
    rag_chat_semantic_only: bool = False
    # Reranker for chat: retrieve more candidates, rerank with cross-encoder (adds ~0.5–1.5s). False = faster chat; True = better relevance. Requires sentence-transformers. RAG_RERANKER_ENABLED_CHAT in .env.
    rag_reranker_enabled_chat: bool = False
    # How many candidates to pass to reranker (e.g. 5–6). Lower = slightly faster. RAG_RERANKER_CANDIDATES_CHAT in .env.
    rag_reranker_candidates_chat: int = 5
    # How many chunks to keep after reranking (e.g. 2). RAG_RERANKER_TOP_N_CHAT in .env.
    rag_reranker_top_n_chat: int = 2
    # Cross-encoder model name (e.g. cross-encoder/ms-marco-MiniLM-L-6-v2). RAG_RERANKER_MODEL in .env.
    rag_reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"

    # Groq: ultra-fast LLM inference (TTFT ~50-150ms vs OpenAI ~800-1500ms from Asia). GROQ_API_KEY in .env.
    groq_api_key: Optional[str] = None
    # Voice LLM provider: "groq" for Groq (fastest), "openai" for OpenAI. VOICE_LLM_PROVIDER in .env.
    voice_llm_provider: str = "openai"
    # Groq model for voice. llama-3.3-70b-versatile = best quality. llama-3.1-8b-instant = fastest. VOICE_GROQ_MODEL in .env.
    voice_groq_model: str = "llama-3.3-70b-versatile"

    # Voice delay: question complete -> first audio. Target under 2.5s; use Redis audio cache + Smallest TTS for repeats.
    # gpt-4o-mini: best balance of speed and quality for voice. Set VOICE_OPENAI_MODEL in .env to override.
    voice_openai_model: str = "gpt-4o-mini"
    # Max tokens per voice reply (smaller = faster completion). VOICE_LLM_MAX_TOKENS in .env.
    voice_llm_max_tokens: int = 180
    # Voice LLM temperature (0.0–1.0). Lower = less repetition and hallucination. VOICE_LLM_TEMPERATURE in .env.
    voice_llm_temperature: float = 0.2
    voice_max_delay_seconds: float = 2.5
    voice_max_response_seconds: float = 4.0  # Legacy alias
    voice_rag_timeout_seconds: float = 1.5  # Max seconds to wait for RAG (keyword + semantic). Lower = faster; 1.2–1.5 for 2–3s replies.
    voice_rag_keyword_first: bool = True  # If True, return as soon as keyword search has chunks (skips waiting for semantic). Huge KB = faster.
    voice_rag_semantic_max_chunks: int = 25  # Max chunks loaded for semantic scoring in voice (fewer = faster DB + scoring).
    # Preload whole KB into memory when a voice call starts so RAG runs in-memory (no DB per query). Faster replies.
    voice_preload_kb_on_call: bool = True
    voice_preload_kb_max_chunks: int = 800  # Cap chunks to load (memory + warm-up time).
    # Browser/LiveKit voice: max seconds to wait for AI response before saying "taking longer than usual". Lower = faster feedback; higher = fewer timeouts on slow LLM/RAG.
    voice_ai_response_timeout_seconds: float = 15.0
    # Short phrase spoken right after user speaks while RAG/LLM run (e.g. "Okay"). Empty = no filler. VOICE_FILLER_PHRASE in .env.
    voice_filler_phrase: str = "Okay"
    # Max seconds of silence before speaking "One moment please." (no pause longer than this). VOICE_SILENCE_MAX_SECONDS in .env.
    voice_silence_max_seconds: float = 3.0
    # Seconds of PCM to collect before sending to STT when not using flush_speech (batch STT fallback only).
    # With Deepgram streaming STT this setting has no effect. Smaller = faster trigger; 2.0 = ~5–6 words.
    voice_pcm_buffer_seconds: float = 2.0
    # Deepgram streaming STT: ms of silence before end-of-speech endpointing (browser voice). Lower = faster reply; higher = fewer split utterances. 300 = fast natural speech.
    deepgram_endpointing_ms: int = 300
    # Deepgram: ms of silence before end-of-utterance (final transcript). Min 1000 (Deepgram API); 1500–3500 = wait longer for slow speakers.
    twilio_utterance_end_ms: int = 1000
    twilio_final_merge_delay_seconds: float = 0.2  # After a final transcript, wait this long for more finals then process. 0.2s lets speculative RAG (~180ms) finish so it hits cache. Lower = faster but RAG cache misses.
    # Speculative RAG: run RAG on final transcript fragments before merge timer fires so context is ready when user stops (reduces latency). VOICE_SPECULATIVE_RAG_ENABLED in .env.
    voice_speculative_rag_enabled: bool = True
    # Barge-in: when user speaks while the bot is talking, clear playback and process the new speech. VOICE_BARGE_IN_ENABLED in .env.
    voice_barge_in_enabled: bool = True
    # Generic queries (e.g. "hello", "hi"): skip RAG + LLM and reply with this phrase. Empty = disabled. VOICE_GENERIC_REPLY in .env.
    voice_generic_reply: str = "Hi! How can I help you today?"
    # Voice: max recent messages sent to LLM (smaller = faster first token). Default 6. VOICE_HISTORY_MESSAGES in .env.
    voice_history_messages: int = 4
    # When True, log step-by-step voice timing in milliseconds (RAG, LLM, TTS, etc.) for debugging. Set VOICE_TIMING_LOGGING_ENABLED in .env.
    voice_timing_logging_enabled: bool = False

    # Chat: stream LLM response so first tokens appear in ~0.5s (lower perceived latency). Set CHAT_STREAM_RESPONSE in .env.
    chat_stream_response: bool = True
    # Chat: send LLM tokens to UI every N chars (1 = every token for fastest display; 6 = small batches).
    chat_stream_buffer_chars: int = 1
    # Chat: max recent messages sent to LLM (smaller = less context = slightly faster). Default 10. Set CHAT_HISTORY_MESSAGES in .env.
    chat_history_messages: int = 10
    # Chat: max tokens for short answers in ANSWERING state (smaller = model stops sooner = slightly faster). Default 200. Set CHAT_SHORT_ANSWER_MAX_TOKENS in .env.
    chat_short_answer_max_tokens: int = 200
    # Chat: max seconds for one AI response (LLM + RAG + tools). Prevents "no answer" when under load.
    chat_response_timeout_seconds: float = 90.0
    # Chat: if no user message for this many hours, next connect is treated as new session (state reset, no history).
    chat_stale_hours: float = 2.0

    # Outbound calling
    outbound_call_delay_seconds: int = 60
    outbound_max_retries: int = 3
    outbound_retry_interval_minutes: int = 3
    default_outbound_bot_id: Optional[str] = None  # Bot used for outbound/scheduled calls when not passed. Set DEFAULT_OUTBOUND_BOT_ID in .env.
    default_outbound_bot_name: Optional[str] = None  # Or set DEFAULT_OUTBOUND_BOT_NAME in .env (e.g. "Signity Bot") to use that bot for Twilio outbound after lead submission.
    # Delay (seconds) between lead qualified and scheduling the first outbound call (e.g. 120 = 2 min). Set in .env.
    outbound_qualified_delay_seconds: int = 180
    # If True, do not schedule outbound call for qualified leads that already have at least one call attempt.
    outbound_skip_if_already_called: bool = True
    # How often to process pending scheduled calls (seconds). Set OUTBOUND_PROCESS_PENDING_INTERVAL_SECONDS in .env. Use 0 to disable in-app scheduler (use cron instead).
    outbound_process_pending_interval_seconds: int = 60

    # Bolna AI: same behaviour (lead gets call from default bot, answers from KB) but Bolna does STT/LLM/TTS – no RAG/LLM/TTS in our backend, so delay is reduced.
    # When True, outbound lead calls use Bolna API; our backend does not run Deepgram/OpenAI/TTS for that call. Set USE_BOLNA_FOR_OUTBOUND=true + BOLNA_API_KEY + DEFAULT_BOLNA_AGENT_ID in .env.
    use_bolna_for_outbound: bool = False
    bolna_api_key: Optional[str] = None
    bolna_base_url: str = "https://api.bolna.ai"
    # Default Bolna agent UUID (create in Bolna dashboard and attach KB there). Set DEFAULT_BOLNA_AGENT_ID in .env.
    default_bolna_agent_id: Optional[str] = None
    # Optional: map our bot_id to Bolna agent_id (JSON). E.g. {"our-bot-uuid":"bolna-agent-uuid"}. Set BOLNA_BOT_AGENT_IDS in .env.
    bolna_bot_agent_ids: Optional[str] = None
    # Max characters of KB sent to Bolna at call start (knowledge_context in user_data). Default 49000 leaves room for other keys. Set BOLNA_KB_MAX_CHARS higher (e.g. 989000) for a huge one-time payload when your plan allows.
    bolna_kb_max_chars: int = 49000
    # Hard cap for total user_data size (chars). Bolna's documented/observed limit is 50 KB for the call payload; paid plans may allow more—ask Bolna support. Set BOLNA_USER_DATA_MAX_CHARS in .env to raise (e.g. 990000) if your plan allows.
    bolna_user_data_max_chars: int = 200000
    # When True, request (bolna_user_data_max_chars - 10k) for the buffer so the one-time payload is as large as your plan allows. Set BOLNA_KB_USE_FULL_CAP=true with BOLNA_USER_DATA_MAX_CHARS for a huge payload without setting BOLNA_KB_MAX_CHARS.
    bolna_kb_use_full_cap: bool = False

    # Business hours (24h format). Set BUSINESS_HOURS_START, BUSINESS_HOURS_END, BUSINESS_HOURS_TIMEZONE in .env.
    business_hours_start: int = 0
    business_hours_end: int = 23  # 5 PM (9–5 when start=9)
    # If not set, timezone is auto-detected from server's public IP (via ip-api.com)
    business_hours_timezone: Optional[str] = None

    # Langfuse (tracing / observability). Set LANGFUSE_ENABLED=false to disable (avoids latency when Langfuse API errors).
    langfuse_enabled: bool = False
    langfuse_secret_key: Optional[str] = None
    langfuse_public_key: Optional[str] = None
    langfuse_base_url: Optional[str] = None

    # Lead webhook (external platforms: HubSpot, Zoho). If set, incoming webhook must send matching secret (header or query).
    lead_webhook_secret_hubspot: Optional[str] = None
    lead_webhook_secret_zoho: Optional[str] = None

    class Config:
        # Load .env from project root (one level above backend/) — unified single .env
        env_file = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), ".env")
        case_sensitive = False
        extra = "ignore"  # Ignore env vars not on the model (e.g. POSTGRES_USER for Docker)


def _effective_business_timezone(settings_instance: Settings) -> str:
    """Resolve business timezone: env value if set, else IP-based detection."""
    tz = settings_instance.business_hours_timezone
    if tz and str(tz).strip():
        return str(tz).strip()
    return _detect_timezone_from_ip()


@lru_cache()
def get_settings() -> Settings:
    """Get cached settings instance. Business timezone is auto-detected from IP when not set in env."""
    s = Settings()
    # Resolve timezone so consumers can use settings.business_hours_timezone without None
    s.business_hours_timezone = _effective_business_timezone(s)
    return s


settings = get_settings()


def _read_bolna_from_env_file() -> tuple[bool, Optional[str], Optional[str]]:
    """Read Bolna vars from backend .env file; return (use_flag, api_key, agent_id)."""
    _backend_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    _project_root = os.path.dirname(_backend_root)
    _paths_to_try = [
        os.path.join(_project_root, ".env"),  # project root (unified .env)
        os.path.join(_backend_root, ".env"),  # legacy backend/.env fallback
    ]
    for _path in _paths_to_try:
        if not _path or not os.path.isfile(_path):
            continue
        try:
            with open(_path, encoding="utf-8-sig") as _f:
                _flag, _key, _agent = False, None, None
                for _line in _f:
                    _line = _line.replace("\r", "").strip()
                    if not _line or _line.startswith("#") or "=" not in _line:
                        continue
                    _k, _, _v = _line.partition("=")
                    _k = _k.strip().replace("\r", "").replace("\ufeff", "").strip()
                    _v = _v.strip().strip("'\"").replace("\r", "").replace("\ufeff", "")
                    _ku = _k.upper()
                    if _ku == "USE_BOLNA_FOR_OUTBOUND":
                        _flag = _v.lower() in ("true", "1", "yes")
                    elif _ku == "BOLNA_API_KEY":
                        _key = _v or None
                    elif _ku == "DEFAULT_BOLNA_AGENT_ID":
                        _agent = _v or None
                if _flag and _key and _agent:
                    logger.info("Bolna .env: loaded from %s", _path)
                    return (_flag, _key, _agent)
                logger.info(
                    "Bolna .env: parsed flag=%s key_set=%s agent_set=%s from %s",
                    _flag, bool(_key), bool(_agent), _path,
                )
        except Exception as e:
            logger.warning("Bolna .env read failed path=%s: %s", _path, e)
    return (False, None, None)


def get_bolna_outbound_config() -> tuple[bool, Optional[str], Optional[str], bool]:
    """
    Bolna outbound config: prefer process env, then settings, then read from .env file.
    Returns (use_bolna_ok, api_key, agent_id, flag_set) where use_bolna_ok = flag and key and agent_id all set.
    """
    use_flag = os.environ.get("USE_BOLNA_FOR_OUTBOUND", "").strip().lower() in ("true", "1", "yes")
    key = (os.environ.get("BOLNA_API_KEY") or "").strip() or None
    agent_id = (os.environ.get("DEFAULT_BOLNA_AGENT_ID") or "").strip() or None
    if not use_flag or not key or not agent_id:
        use_flag = use_flag or getattr(settings, "use_bolna_for_outbound", False)
        key = key or getattr(settings, "bolna_api_key", None)
        agent_id = agent_id or getattr(settings, "default_bolna_agent_id", None)
    if not use_flag or not key or not agent_id:
        _flag, _key, _agent = _read_bolna_from_env_file()
        if _flag and _key and _agent:
            use_flag, key, agent_id = _flag, _key, _agent
    ok = bool(use_flag and key and agent_id)
    return (ok, key, agent_id, use_flag)


def get_webhook_base_url() -> str:
    """
    Return a full absolute base URL for Twilio webhooks (must be http:// or https://).
    If APP_URL is empty or not absolute, returns http://localhost:8000 and logs a warning.
    """
    base = (getattr(settings, "app_url", None) or "").strip()
    if not base or not (base.startswith("http://") or base.startswith("https://")):
        logger.warning(
            "APP_URL is not set or not an absolute URL. "
            "Twilio requires a full URL. Set APP_URL in .env to your public backend URL (e.g. ngrok in dev)."
        )
        base = "http://localhost:8000"
    return base.rstrip("/")


def get_webhook_base_url_for_twilio() -> str:
    """
    Return base URL for Twilio webhooks. Raises ValueError if the URL is localhost/127.0.0.1,
    because Twilio cannot reach those. Use this when initiating Twilio calls.
    """
    base = get_webhook_base_url()
    lower = base.lower()
    if "localhost" in lower or "127.0.0.1" in base:
        raise ValueError(
            "APP_URL must be a public URL that Twilio can reach (e.g. https://your-app.ngrok-free.app). "
            "Twilio cannot reach localhost or 127.0.0.1. Set APP_URL in .env and expose your backend with ngrok or similar."
        )
    return base
