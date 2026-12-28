"""FastAPI application entry point for Memory Palace."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import dotenv_values, load_dotenv
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse, Response

# Load repository-root configuration before importing modules that define paths.
load_dotenv(Path(__file__).resolve().parents[1] / ".env")
# Settings saved to a separate file (Docker) win over the container environment,
# except for the data locations, which must stay on the mounted volumes.
if settings_file := os.getenv("SETTINGS_ENV_FILE"):
    data_paths = {
        "DATABASE_PATH",
        "CHROMA_PERSIST_DIR",
        "UPLOAD_DIR",
        "AUDIO_OUTPUT_DIR",
        "LOG_FILE",
    }
    os.environ.update(
        {
            name: value
            for name, value in dotenv_values(settings_file).items()
            if value is not None and name not in data_paths
        }
    )

from db.database import fail_interrupted_jobs, init_db  # noqa: E402
from models.schemas import ClientEventCreate, HealthResponse  # noqa: E402
from routers.artifacts import router as artifacts_router  # noqa: E402
from routers.audio import router as audio_router  # noqa: E402
from routers.chat import router as chat_router  # noqa: E402
from routers.ingestion import router as ingestion_router  # noqa: E402
from routers.palace3d import router as palace3d_router  # noqa: E402
from routers.settings import router as settings_router  # noqa: E402
from services.embedder import get_embedder  # noqa: E402
from services.logging_config import configure_logging  # noqa: E402
from services.paths import configured_path  # noqa: E402
from services.showcase import ensure_showcase_vault  # noqa: E402
from services.static_files import RangeStaticFiles  # noqa: E402
from services.vector_store import get_vector_store  # noqa: E402
from services.youtube import get_youtube_transcriber  # noqa: E402

LOG_FILE_PATH = configure_logging()
APP_VERSION = "1.0.0"
FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend"
BACKEND_STATIC_DIR = Path(__file__).resolve().parent / "static"

logger = logging.getLogger(__name__)


def _env_flag(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).lower() in {"1", "true", "yes", "on"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("application_start version=%s log_file=%s", APP_VERSION, LOG_FILE_PATH)
    init_db()
    logger.info("database_initialized")
    fail_interrupted_jobs()
    if _env_flag("SHOWCASE_PALACE_ENABLED", default=True):
        showcase = ensure_showcase_vault()
        if showcase is not None:
            logger.info("showcase_palace_ready vault_id=%s", showcase["id"])
    app.state.vector_store = get_vector_store()

    # The model is process-wide and loaded once. Tests and lightweight frontend
    # work can set PRELOAD_EMBEDDING_MODEL=false to avoid downloading it.
    if _env_flag("PRELOAD_EMBEDDING_MODEL", default=True):
        logger.info("Loading local embedding model once at startup")
        app.state.embedder = await asyncio.to_thread(get_embedder)
        logger.info("Embedding model ready")

    # Whisper is a singleton. Keep eager loading optional so document-only use
    # does not consume GPU memory before the first YouTube ingestion request.
    if _env_flag("PRELOAD_WHISPER_MODEL", default=False):
        logger.info("Loading local Whisper model once at startup")
        app.state.youtube_transcriber = await asyncio.to_thread(get_youtube_transcriber)
        logger.info("Whisper model ready")

    try:
        yield
    finally:
        logger.info("application_stop version=%s", APP_VERSION)


app = FastAPI(
    title="Memory Palace API",
    description="Local-first document ingestion and grounded RAG backend",
    version=APP_VERSION,
    lifespan=lifespan,
)


@app.middleware("http")
async def log_http_request(request: Request, call_next):
    """Log request metadata and duration without logging bodies or secrets."""

    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        duration_ms = (time.perf_counter() - started) * 1000
        logger.exception(
            "http_request_failed method=%s path=%s duration_ms=%.2f",
            request.method,
            request.url.path,
            duration_ms,
        )
        raise

    if request.url.path == "/" or request.url.path.startswith("/assets/"):
        response.headers["Cache-Control"] = "no-store, max-age=0"
    elif request.url.path.startswith("/static/showcase/"):
        # Bundled showcase art/video is immutable and can be reused while visitors
        # move between rooms instead of being fetched/decoded again.
        response.headers["Cache-Control"] = "public, max-age=604800, immutable"
    if request.url.path == "/":
        user_agent = " ".join(request.headers.get("user-agent", "unknown").split())[:300]
        logger.info("browser_session user_agent=%s", user_agent)

    duration_ms = (time.perf_counter() - started) * 1000
    logger.info(
        "http_request method=%s path=%s status=%s duration_ms=%.2f",
        request.method,
        request.url.path,
        response.status_code,
        duration_ms,
    )
    return response


default_cors_origins = ",".join(
    [
        "http://localhost:3000",
        "http://localhost:5500",
        "http://127.0.0.1:5500",
        "http://localhost:8080",
        "http://127.0.0.1:8080",
    ]
)
allowed_origins = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", default_cors_origins).split(",")
    if origin.strip()
]

# "null" is the origin of every sandboxed iframe and file:// page, so allowing it
# alongside credentials hands any such page credentialed access to this API. A
# wildcard is equally unsafe with credentials. Both are dropped, and credentials
# are only offered when the allowlist is a concrete set of origins.
rejected_origins = [origin for origin in allowed_origins if origin in {"null", "*"}]
if rejected_origins:
    logger.warning(
        "cors_origin_rejected origins=%s reason=unsafe_with_credentials",
        rejected_origins,
    )
allowed_origins = [origin for origin in allowed_origins if origin not in {"null", "*"}]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=bool(allowed_origins),
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(ingestion_router)
app.include_router(chat_router)
app.include_router(artifacts_router)
app.include_router(audio_router)
app.include_router(palace3d_router)
app.include_router(settings_router)
# Mounted before /static so the configured audio directory wins even when it points
# outside backend/static; audio job URLs are built as /static/audio/<file>.
AUDIO_DIR = configured_path("AUDIO_OUTPUT_DIR", "backend/static/audio")
AUDIO_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static/audio", RangeStaticFiles(directory=AUDIO_DIR), name="generated-audio")
# Room videos work the same way: their URLs are always /static/video/<file>.
VIDEO_DIR = configured_path("VIDEO_OUTPUT_DIR", "backend/static/video")
VIDEO_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static/video", RangeStaticFiles(directory=VIDEO_DIR), name="generated-video")
app.mount("/static", RangeStaticFiles(directory=BACKEND_STATIC_DIR), name="generated-static")
legacy_assets = FRONTEND_DIR / "assets"
if legacy_assets.is_dir():
    app.mount(
        "/assets",
        RangeStaticFiles(directory=legacy_assets),
        name="frontend-assets",
    )


@app.post("/client-events", status_code=204, include_in_schema=False)
def collect_client_event(payload: ClientEventCreate) -> Response:
    """Collect sanitized browser lifecycle/errors in the combined project log."""

    level = getattr(logging, payload.level, logging.INFO)
    logger.log(
        level,
        "frontend_event event=%s route=%s detail=%s",
        payload.event,
        payload.route or "-",
        payload.detail or "-",
    )
    return Response(status_code=204)


@app.get("/", include_in_schema=False, response_model=None)
def root() -> Response:
    """Serve a legacy build when present, otherwise redirect to the Next.js app."""

    legacy_index = FRONTEND_DIR / "index.html"
    if legacy_index.is_file():
        return FileResponse(legacy_index)
    return RedirectResponse(os.getenv("FRONTEND_URL", "http://localhost:3000"))


@app.get("/health", response_model=HealthResponse, tags=["system"])
def health() -> HealthResponse:
    return HealthResponse(version=APP_VERSION)
