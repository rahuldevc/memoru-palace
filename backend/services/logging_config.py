"""Timestamped rotating file and console logging for the whole project."""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LOG_FILE = REPOSITORY_ROOT / "logs" / "memory_palace.log"
_CONFIGURED = False
_ACTIVE_PATH: Path | None = None
KEY_PATTERN = re.compile(
    r"(?i)\b(gemini_api_key|api[_-]?key|key)(\s*[=:]\s*)([^\s&]+)"
)
BEARER_PATTERN = re.compile(
    r"(?i)(authorization\s*[=:]\s*bearer\s+|bearer\s+)([^\s]+)"
)
URL_CREDENTIAL_PATTERN = re.compile(r"(https?://[^:\s/@]+:)([^@\s/]+)(@)", re.IGNORECASE)


class SensitiveDataFilter(logging.Filter):
    """Redact common credential forms before records reach any handler."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = KEY_PATTERN.sub(r"\1\2[REDACTED]", record.getMessage())
        message = BEARER_PATTERN.sub(r"\1[REDACTED]", message)
        record.msg = URL_CREDENTIAL_PATTERN.sub(r"\1[REDACTED]\3", message)
        record.args = ()
        return True


def _load_log_settings_from_dotenv() -> None:
    """Read only LOG_* settings before python-dotenv is installed or imported."""

    env_path = REPOSITORY_ROOT / ".env"
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key.startswith("LOG_"):
            os.environ.setdefault(key, value.strip().strip('"').strip("'"))


_load_log_settings_from_dotenv()


class LocalIsoFormatter(logging.Formatter):
    """Format every record with a timezone-aware local ISO-8601 timestamp."""

    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:
        del datefmt
        timezone_name = os.getenv("LOG_TIMEZONE", "Asia/Kolkata")
        try:
            timezone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError:
            timezone = datetime.now().astimezone().tzinfo
        return datetime.fromtimestamp(record.created, timezone).isoformat(timespec="milliseconds")


def get_log_path() -> Path:
    configured = Path(os.getenv("LOG_FILE", DEFAULT_LOG_FILE))
    if not configured.is_absolute():
        configured = REPOSITORY_ROOT / configured
    return configured.resolve()


def configure_logging(*, force: bool = False) -> Path:
    """Configure root logging once and return the active log path."""

    global _ACTIVE_PATH, _CONFIGURED
    log_path = get_log_path()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if _CONFIGURED and _ACTIVE_PATH == log_path and not force:
        return log_path

    level_name = os.getenv("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    max_bytes = int(os.getenv("LOG_MAX_BYTES", str(10 * 1024 * 1024)))
    backup_count = int(os.getenv("LOG_BACKUP_COUNT", "5"))
    formatter = LocalIsoFormatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
    )

    file_handler = RotatingFileHandler(
        log_path,
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
    )
    sensitive_filter = SensitiveDataFilter()
    file_handler.setFormatter(formatter)
    file_handler.setLevel(level)
    file_handler.addFilter(sensitive_filter)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    console_handler.setLevel(level)
    console_handler.addFilter(sensitive_filter)

    root_logger = logging.getLogger()
    for existing_handler in root_logger.handlers:
        existing_handler.close()
    root_logger.handlers.clear()
    root_logger.setLevel(level)
    root_logger.addHandler(file_handler)
    root_logger.addHandler(console_handler)

    # Route Uvicorn records through the same timestamped handlers.
    for logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uvicorn_logger = logging.getLogger(logger_name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True

    _CONFIGURED = True
    _ACTIVE_PATH = log_path
    logging.getLogger(__name__).info("logging_configured file=%s", log_path)
    return log_path
