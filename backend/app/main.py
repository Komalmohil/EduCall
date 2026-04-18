"""Main FastAPI application entry point."""

import asyncio
import logging
import sys
from contextlib import asynccontextmanager
import os

# Load .env into os.environ before any config is read (so USE_BOLNA_FOR_OUTBOUND etc. are set in Docker)
def _load_env_into_os(path: str, bolna_loaded: list) -> bool:
    if not path or not os.path.isfile(path):
        return False
    _bolna_keys = ("USE_BOLNA_FOR_OUTBOUND", "BOLNA_API_KEY", "DEFAULT_BOLNA_AGENT_ID")
    for enc in ("utf-8-sig", "utf-8"):  # utf-8-sig strips BOM
        try:
            with open(path, encoding=enc) as _f:
                for _line in _f:
                    _line = _line.replace("\r", "").strip()
                    if _line and not _line.startswith("#") and "=" in _line:
                        _key, _, _val = _line.partition("=")
                        _key = _key.strip()
                        _val = _val.strip().strip("'\"").replace("\r", "")
                        if _key and os.environ.get(_key) in (None, ""):
                            os.environ[_key] = _val
                        if _key in _bolna_keys and _val and _key not in bolna_loaded:
                            bolna_loaded.append(_key)
            return True
        except Exception:
            continue
    return False

_backend_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_bolna_loaded = []
_env_path = os.path.join(_backend_root, ".env")
_load_env_into_os(_env_path, _bolna_loaded)
if not _bolna_loaded:
    _project_env = os.path.normpath(os.path.join(_backend_root, "..", ".env"))
    _load_env_into_os(_project_env, _bolna_loaded)
if not _bolna_loaded and os.path.isfile("/app/.env"):
    _load_env_into_os("/app/.env", _bolna_loaded)
# Docker Compose injects env_file into process env; we only populate _bolna_loaded from file. If all three are already in os.environ, don't warn.
_bolna_from_env = (
    not _bolna_loaded
    and all(
        (os.environ.get(_k) or "").strip()
        for _k in ("USE_BOLNA_FOR_OUTBOUND", "BOLNA_API_KEY", "DEFAULT_BOLNA_AGENT_ID")
    )
)

# Ensure app logs (e.g. voice: Deepgram interpreted, Assistant said) are visible in console
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    stream=sys.stdout,
    force=True,
)

from app.config import settings

# Log .env load result so Bolna can be verified (no secrets)
if _bolna_loaded:
    logging.getLogger(__name__).info(
        "Bolna env loaded from file: %s",
        ", ".join(_bolna_loaded),
    )
elif _bolna_from_env:
    logging.getLogger(__name__).info("Bolna env present in process (from env_file or environment).")
else:
    logging.getLogger(__name__).warning(
        "Bolna env not in .env (checked %s and parent .env and /app/.env). Set USE_BOLNA_FOR_OUTBOUND=true, BOLNA_API_KEY, DEFAULT_BOLNA_AGENT_ID in backend/.env. In Docker, ensure docker-compose env_file includes ./backend/.env.",
        os.path.join(_backend_root, ".env"),
    )

# Reduce SQLAlchemy engine/pool logging (no INFO-level query dumps)
logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
logging.getLogger("sqlalchemy.engine.Engine").setLevel(logging.WARNING)
logging.getLogger("sqlalchemy.pool").setLevel(logging.WARNING)
# Reduce httpx logging: one log per embedding/sync is enough, not per HTTP request
logging.getLogger("httpx").setLevel(logging.WARNING)

# Conversation logs: user/assistant chat and agent-user messages (set to WARNING to disable)
logging.getLogger("conversation").setLevel(logging.INFO)
# Chat timing logs: after "connection open", per-turn kb_resolve, rag_total, llm_total, TURN_DONE (set to WARNING to disable)
logging.getLogger("chat_timing").setLevel(logging.INFO)
# RAG logs: query, expansion queries, and context size (set to WARNING to disable)
logging.getLogger("app.rag").setLevel(logging.INFO)

# Set Langfuse env vars before any import that loads langfuse (e.g. openai_provider).
# Docker injects from env_file; SDK reads os.environ. Copy from settings if env not set (only when enabled).
_langfuse_set_from_settings = 0
if getattr(settings, "langfuse_enabled", True):
    for _env_name, _attr in (
        ("LANGFUSE_PUBLIC_KEY", "langfuse_public_key"),
        ("LANGFUSE_SECRET_KEY", "langfuse_secret_key"),
        ("LANGFUSE_BASE_URL", "langfuse_base_url"),
    ):
        if not (os.environ.get(_env_name) or "").strip():
            _val = getattr(settings, _attr, None)
            if _val and str(_val).strip():
                os.environ[_env_name] = str(_val).strip()
                _langfuse_set_from_settings += 1

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import HTTPException as FastAPIHTTPException, RequestValidationError

logger = logging.getLogger(__name__)
# Log Bolna outbound config at startup (so Docker env_file can be verified)
try:
    from app.config import get_bolna_outbound_config
    _use_bolna, _bk, _ba, _bf = get_bolna_outbound_config()
    logger.info("Bolna outbound: %s", "enabled" if _use_bolna else "disabled (set USE_BOLNA_FOR_OUTBOUND=true, BOLNA_API_KEY, DEFAULT_BOLNA_AGENT_ID in .env or backend/.env)")
except Exception as _e:
    logger.debug("Bolna outbound config check: %s", _e)
if _langfuse_set_from_settings:
    logger.info("Langfuse: set %d env var(s) from settings (env was missing them)", _langfuse_set_from_settings)
elif (os.environ.get("LANGFUSE_PUBLIC_KEY") or "").strip() and (os.environ.get("LANGFUSE_SECRET_KEY") or "").strip():
    logger.info("Langfuse: env vars already present in process")
if not getattr(settings, "langfuse_enabled", True):
    logger.info("Langfuse: disabled by LANGFUSE_ENABLED=false")
elif not ((os.environ.get("LANGFUSE_PUBLIC_KEY") or "").strip() and (os.environ.get("LANGFUSE_SECRET_KEY") or "").strip()):
    logger.warning("Langfuse: LANGFUSE_PUBLIC_KEY or LANGFUSE_SECRET_KEY not in env or settings - tracing disabled")
from app.db.database import init_db
from app.api.routes import leads, calls, bolna, knowledge, schedule, admin, twilio_webhooks, knowledge_bases, bots, logs, fine_tuning, agents, agent_dashboard, agent_features, supervisor, lead_qualifying_criteria, lead_integrations
from app.api.routes.webhook_integrations import admin_router as integrations_admin_router, public_router as integrations_public_router
from app.api.websocket import router as ws_router


async def _warmup_openai_voice():
    """Warm up OpenAI chat + TTS + embeddings at process start for immediate first voice reply with KB."""
    if not getattr(settings, "openai_api_key", None):
        return
    try:
        from openai import AsyncOpenAI
        client = AsyncOpenAI(api_key=settings.openai_api_key)
        await client.chat.completions.create(
            model=settings.openai_model,
            messages=[{"role": "user", "content": "Hi"}],
            max_tokens=5,
        )
        await client.audio.speech.create(
            model=settings.openai_tts_model,
            voice="nova",
            input=" ",
            response_format="mp3",
        )
        from app.rag.embedder import Embedder
        embedder = Embedder()
        await embedder.embed_single("warmup")
    except Exception:
        pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan events."""
    # Startup
    await init_db()
    # Load admin-saved settings from DB (overrides env vars, no restart needed)
    from app.core.settings_service import load_db_settings_into_config
    await load_db_settings_into_config(settings)
    # Initialize Langfuse from settings or process env (Docker injects env_file into process env)
    _enabled = getattr(settings, "langfuse_enabled", True)
    _pk = (getattr(settings, "langfuse_public_key", None) or "").strip() or os.environ.get("LANGFUSE_PUBLIC_KEY", "").strip()
    _sk = (getattr(settings, "langfuse_secret_key", None) or "").strip() or os.environ.get("LANGFUSE_SECRET_KEY", "").strip()
    _url = (getattr(settings, "langfuse_base_url", None) or "").strip() or os.environ.get("LANGFUSE_BASE_URL", "").strip() or "https://cloud.langfuse.com"
    _url = _url.rstrip("/")  # SDK expects base URL without trailing slash
    if _enabled and _pk and _sk:
        try:
            from langfuse import Langfuse
            from app.langfuse_ref import set_langfuse_client
            try:
                client = Langfuse(
                    public_key=_pk,
                    secret_key=_sk,
                    base_url=_url,
                )
            except TypeError:
                client = Langfuse(
                    public_key=_pk,
                    secret_key=_sk,
                    host=_url,
                )
            set_langfuse_client(client)
            if client.auth_check():
                logger.info("Langfuse tracing initialized successfully")
                print("[Langfuse] ENABLED – tracing initialized successfully", flush=True)
                # Send a startup test trace so we can verify ingestion in the Langfuse UI
                try:
                    obs = getattr(client, "start_as_current_observation", None) or getattr(client, "trace", None)
                    if obs:
                        ctx = obs(as_type="span", name="startup-test-trace")
                        if hasattr(ctx, "__enter__") and hasattr(ctx, "__exit__"):
                            with ctx as span:
                                if hasattr(span, "update"):
                                    span.update(input={"source": "ai-voice-assistant-startup"}, output={"ok": True})
                except Exception as e:
                    logger.debug("Langfuse startup test trace failed: %s", e)
            else:
                logger.warning("Langfuse auth check failed; tracing may not work")
                print("[Langfuse] ENABLED but auth_check failed – check keys and base URL", flush=True)
        except Exception as e:
            logger.warning("Langfuse initialization failed: %s", e)
            print("[Langfuse] INIT FAILED:", e, flush=True)
    else:
        if not _enabled:
            logger.info("Langfuse disabled by LANGFUSE_ENABLED=false")
            print("[Langfuse] DISABLED – LANGFUSE_ENABLED=false", flush=True)
        else:
            logger.warning("Langfuse skipped: LANGFUSE_PUBLIC_KEY or LANGFUSE_SECRET_KEY not set in settings or env")
            print("[Langfuse] DISABLED – LANGFUSE_PUBLIC_KEY or LANGFUSE_SECRET_KEY not set", flush=True)
    try:
        await asyncio.wait_for(_warmup_openai_voice(), timeout=10.0)
    except (asyncio.TimeoutError, Exception):
        pass
    # Preload RAG reranker model so first chat request doesn't pay 2–5s load time
    if getattr(settings, "rag_reranker_enabled_chat", False):
        try:
            from app.rag.reranker import load_reranker_model
            _model = getattr(settings, "rag_reranker_model", "cross-encoder/ms-marco-MiniLM-L-6-v2") or "cross-encoder/ms-marco-MiniLM-L-6-v2"
            await asyncio.wait_for(
                asyncio.to_thread(load_reranker_model, _model),
                timeout=60.0,
            )
            logger.info("RAG reranker model preloaded: %s", _model)
        except (asyncio.TimeoutError, Exception) as e:
            logger.warning("RAG reranker preload skipped or failed: %s", e)
    # Flush Langfuse so warmup + test trace are sent (give background worker time to POST)
    try:
        from app.langfuse_ref import get_langfuse_client
        c = get_langfuse_client()
        if c is not None:
            c.flush()
            await asyncio.sleep(0.5)  # allow ingestion thread to finish POST
    except Exception:
        pass

    # Start in-process scheduler for pending outbound calls (every N seconds; 0 = disabled)
    _process_pending_task = None
    interval = getattr(settings, "outbound_process_pending_interval_seconds", 60)
    if interval and interval > 0:

        async def _run_process_pending_loop():
            from app.db.database import AsyncSessionLocal
            from app.telephony.outbound import process_pending_calls
            while True:
                try:
                    await asyncio.sleep(interval)
                    async with AsyncSessionLocal() as db:
                        await process_pending_calls(db)
                except asyncio.CancelledError:
                    break
                except Exception as e:
                    logger.exception("Process-pending outbound calls failed: %s", e)

        _process_pending_task = asyncio.create_task(_run_process_pending_loop())
        logger.info("Outbound process-pending scheduler started (interval=%ds)", interval)

    yield

    # Shutdown: stop process-pending scheduler
    if _process_pending_task is not None:
        _process_pending_task.cancel()
        try:
            await _process_pending_task
        except asyncio.CancelledError:
            pass
    # Shutdown: flush pending traces to Langfuse
    try:
        from app.langfuse_ref import get_langfuse_client
        c = get_langfuse_client()
        if c is not None:
            c.flush()
    except Exception:
        pass


app = FastAPI(
    title=settings.app_name,
    description="AI Voice + Chat Lead Handling Platform",
    version="1.0.0",
    lifespan=lifespan,
)

# CORS middleware for frontend access (local + optional CORS_ORIGINS from env, e.g. ngrok)
_cors_origins = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:3001",
    "http://127.0.0.1:3001",
    "https://ava.signitydemo.in",
]
if getattr(settings, "cors_origins", None):
    for origin in settings.cors_origins.split(","):
        origin = origin.strip()
        if origin and origin not in _cors_origins:
            _cors_origins.append(origin)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _cors_headers_for_request(request: Request) -> dict:
    """Return CORS headers to add to a response, based on request Origin and allowed origins."""
    origin = request.headers.get("origin")
    if origin and origin in _cors_origins:
        return {
            "Access-Control-Allow-Origin": origin,
            "Access-Control-Allow-Credentials": "true",
            "Access-Control-Allow-Methods": "*",
            "Access-Control-Allow-Headers": "*",
        }
    return {}



@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    safe_errors = []
    for e in exc.errors():
        err = {k: str(v) if k != 'input' else '[raw input omitted]' for k, v in e.items()}
        safe_errors.append(err)
    headers = _cors_headers_for_request(request)
    return JSONResponse(status_code=422, content={"detail": safe_errors}, headers=headers)


@app.exception_handler(FastAPIHTTPException)
async def http_exception_handler(request: Request, exc: FastAPIHTTPException):
    """Add CORS headers to HTTPException responses (4xx) so the browser does not report 'blocked by CORS'."""
    headers = _cors_headers_for_request(request)
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
        headers=headers,
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Ensure CORS headers are on 500 responses so the browser does not report 'blocked by CORS'."""
    logger.exception("Unhandled exception: %s", exc)
    headers = _cors_headers_for_request(request)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error"},
        headers=headers,
    )


# Include API routes
app.include_router(leads.router, prefix="/api/leads", tags=["leads"])
app.include_router(calls.router, prefix="/api/calls", tags=["calls"])
app.include_router(bolna.router, prefix="/api/bolna", tags=["bolna"])
app.include_router(knowledge.router, prefix="/api/kb", tags=["knowledge"])
app.include_router(knowledge_bases.router, prefix="/api/knowledge", tags=["knowledge-bases"])
app.include_router(bots.router, prefix="/api/bots", tags=["bots"])
app.include_router(schedule.router, prefix="/api/schedule", tags=["schedule"])
app.include_router(admin.router, prefix="/api/admin", tags=["admin"])
app.include_router(lead_integrations.router, prefix="/api/admin", tags=["lead-integrations"])
app.include_router(lead_qualifying_criteria.router, prefix="/api/admin/lead-qualifying-criteria", tags=["lead-qualifying-criteria"])
app.include_router(twilio_webhooks.router, prefix="/api/twilio", tags=["twilio"])
app.include_router(logs.router, prefix="/api/logs", tags=["logs"])
app.include_router(fine_tuning.router, prefix="/api/fine-tuning", tags=["fine-tuning"])
app.include_router(agents.router, prefix="/api/agents", tags=["agents"])
app.include_router(agent_dashboard.router, prefix="/api/agent", tags=["agent-dashboard"])
app.include_router(agent_features.router, prefix="/api/agent-features", tags=["agent-features"])
app.include_router(supervisor.router, prefix="/api/supervisor", tags=["supervisor"])
app.include_router(integrations_admin_router, prefix="/api/admin/integrations", tags=["integrations"])
app.include_router(integrations_public_router, prefix="/api/webhooks", tags=["webhooks"])

# Include WebSocket routes
app.include_router(ws_router, prefix="/ws", tags=["websocket"])


@app.get("/")
async def root():
    print("🔥 ACTUAL DATABASE_URL:", os.getenv("DATABASE_URL"))
    """Root endpoint."""
    return {
        "name": settings.app_name,
        "version": "1.0.0",
        "status": "running",
    }


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy"}


@app.get("/api/debug/langfuse")
async def debug_langfuse(test_trace: bool = False):
    """
    Debug Langfuse: report if configured and trigger flush so traces are sent.
    Call after chat/embed, or use ?test_trace=true to create one trace and flush (then check Langfuse UI).
    """
    enabled = getattr(settings, "langfuse_enabled", True)
    has_keys = bool(
        getattr(settings, "langfuse_secret_key", None)
        and getattr(settings, "langfuse_public_key", None)
    )
    configured = enabled and has_keys
    base_url = (getattr(settings, "langfuse_base_url", None) or "").strip() or None
    if base_url:
        base_url = base_url.rstrip("/")
    flush_ok = False
    error = None
    test_trace_ok = False
    if configured:
        try:
            from app.langfuse_ref import get_langfuse_client
            c = get_langfuse_client()
            if c is not None:
                if test_trace:
                    try:
                        obs = getattr(c, "start_as_current_observation", None) or getattr(c, "trace", None)
                        if obs:
                            ctx = obs(as_type="span", name="debug-test-trace")
                            if hasattr(ctx, "__enter__") and hasattr(ctx, "__exit__"):
                                with ctx as span:
                                    if hasattr(span, "update"):
                                        span.update(input={"source": "api/debug/langfuse"}, output={"ok": True})
                                test_trace_ok = True
                    except Exception as e:
                        error = f"test_trace failed: {e}"
                c.flush()
                flush_ok = True
        except Exception as e:
            error = str(e)
    return {
        "langfuse_enabled": enabled,
        "langfuse_configured": configured,
        "langfuse_base_url": base_url,
        "flush_called": flush_ok,
        "test_trace_sent": test_trace_ok if test_trace else None,
        "error": error,
        "hint": "Use ?test_trace=true to send one trace, then check Langfuse Observability > Tracing. Or use the app (chat) to generate LLM traces.",
    }
