"""Test configuration.

Tests run on fixed settings and throwaway storage: the developer's .env, provider
keys, database, uploads, vectors and log are never used.
"""

from __future__ import annotations

import atexit
import logging
import os
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import dotenv

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

TEST_DATA = Path(tempfile.mkdtemp(prefix="memory-palace-tests-"))


def _remove_test_data() -> None:
    logging.shutdown()
    shutil.rmtree(TEST_DATA, ignore_errors=True)


atexit.register(_remove_test_data)

# Drop every setting inherited from the shell, then pin the ones tests rely on.
for _line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
    if "=" in _line and not _line.startswith("#"):
        os.environ.pop(_line.split("=", 1)[0].strip(), None)
for _name in (
    "BACKEND_STATIC_DIR",
    "FFMPEG_TIMEOUT_SECONDS",
    "PALACE_MAX_CHUNKS_PER_ROOM",
    "PALACE_MAX_ROOMS",
    "PALACE_TOPIC_DISTANCE",
    "ROOM_VIDEO_PROVIDER",
    "TORCH_DEVICE",
):
    os.environ.pop(_name, None)

os.environ.update(
    {
        "AI_PROVIDER": "gemini",
        **{
            f"{provider}_{suffix}": ""
            for provider in ("GEMINI", "OPENROUTER", "OPENAI", "ANTHROPIC", "XAI")
            for suffix in ("API_KEY", "MODEL")
        },
        "TTS_PROVIDER": "edge",
        "AUDIO_SCRIPT_PROVIDER": "auto",
        "DEMO_CACHE_ENABLED": "false",
        "PRELOAD_EMBEDDING_MODEL": "false",
        "PRELOAD_WHISPER_MODEL": "false",
        "LOG_LEVEL": "INFO",
        "LOG_TIMEZONE": "Asia/Kolkata",
        "LOG_FILE": str(TEST_DATA / "memory_palace.log"),
        "DATABASE_PATH": str(TEST_DATA / "memory_palace.db"),
        "CHROMA_PERSIST_DIR": str(TEST_DATA / "chroma"),
        "UPLOAD_DIR": str(TEST_DATA / "uploads"),
        "AUDIO_OUTPUT_DIR": str(TEST_DATA / "audio"),
        "VIDEO_OUTPUT_DIR": str(TEST_DATA / "video"),
        "SETTINGS_ENV_FILE": str(TEST_DATA / "settings.env"),
    }
)

# Backend modules load the repository .env when imported; make them skip it.
# Chroma's settings read it as well, through dotenv_values.
_dotenv_values = dotenv.dotenv_values


def _values_outside_repository_env(dotenv_path=None, *args, **kwargs):
    if dotenv_path is None or Path(dotenv_path).resolve() == ROOT / ".env":
        return {}
    return _dotenv_values(dotenv_path, *args, **kwargs)


dotenv.dotenv_values = _values_outside_repository_env
dotenv.load_dotenv = lambda *args, **kwargs: False
_is_file = Path.is_file
with patch.object(Path, "is_file", lambda path: path != ROOT / ".env" and _is_file(path)):
    import services.logging_config  # noqa: E402,F401
