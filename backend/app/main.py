"""Main FastAPI application entry point."""

import asyncio
import logging
import sys
from contextlib import asynccontextmanager
import os

# Load .env into os.environ before any config is read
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
# Some deployments inject env vars directly into the process; we only populate _bolna_loaded from file.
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
        "Bolna env not in .env (checked %s and parent .env and /app/.env). Set USE_BOLNA_FOR_OUTBOUND=true, BOLNA_API_KEY, DEFAULT_BOLNA_AGENT_ID in backend/.env.",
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

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import HTTPException as FastAPIHTTPException, RequestValidationError

logger = logging.getLogger(__name__)
# Log Bolna outbound config at startup
try:
    from app.config import get_bolna_outbound_config
    _use_bolna, _bk, _ba, _bf = get_bolna_outbound_config()
    logger.info("Bolna outbound: %s", "enabled" if _use_bolna else "disabled (set USE_BOLNA_FOR_OUTBOUND=true, BOLNA_API_KEY, DEFAULT_BOLNA_AGENT_ID in .env or backend/.env)")
except Exception as _e:
    logger.debug("Bolna outbound config check: %s", _e)
from app.db.database import init_db
# During MongoDB migration, enable routers incrementally as they are ported.
from app.api.routes import leads
# Mongo-backed URL knowledge base (no OpenAI required)
from app.api.routes import url_kb
from app.api.routes import auth_mongo
from app.api.routes import mongo_demo_api
# from app.api.websocket import router as ws_router  # TODO: migrate websocket layer to MongoDB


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
    # Startup (Mongo driver uses short timeouts in database.py so unreachable Atlas does not block ~30s)
    await init_db()
    # Load admin-saved settings from DB (overrides env vars, no restart needed)
    from app.core.settings_service import load_db_settings_into_config
    await load_db_settings_into_config(settings)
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
    # Start in-process scheduler for pending outbound calls (every N seconds; 0 = disabled)
    _process_pending_task = None
    interval = getattr(settings, "outbound_process_pending_interval_seconds", 60)
    if interval and interval > 0:

        async def _run_process_pending_loop():
            while True:
                try:
                    await asyncio.sleep(interval)
                    # TODO: MongoDB migration - re-enable when outbound scheduler is migrated
                    return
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


app = FastAPI(
    title=settings.app_name,
    description="AI Voice + Chat Admissions Counseling Platform",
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
app.include_router(url_kb.router, prefix="/api/url-kb", tags=["url-kb"])
app.include_router(auth_mongo.admin_router, prefix="/api/admin", tags=["admin-auth"])
app.include_router(auth_mongo.agent_router, prefix="/api/agent", tags=["agent-auth"])
# Mongo-backed admin UI reads (bots, KB, calls, logs, agents) — pairs with scripts/seed_demo_data.py
app.include_router(mongo_demo_api.bots_router, prefix="/api/bots", tags=["bots"])
app.include_router(mongo_demo_api.knowledge_router, prefix="/api/knowledge", tags=["knowledge"])
app.include_router(mongo_demo_api.calls_router, prefix="/api/calls", tags=["calls"])
app.include_router(mongo_demo_api.logs_router, prefix="/api/logs", tags=["logs"])
app.include_router(mongo_demo_api.agents_router, prefix="/api/agents", tags=["agents"])
app.include_router(mongo_demo_api.admin_extras_router, prefix="/api/admin", tags=["admin"])
app.include_router(mongo_demo_api.fine_tuning_router, prefix="/api/fine-tuning", tags=["fine-tuning"])
# Other routers will be re-enabled as they are migrated off SQLAlchemy.

# Include WebSocket routes (disabled until migrated)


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
