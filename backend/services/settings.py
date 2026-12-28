"""Local settings persistence for the single-user MVP."""

from __future__ import annotations

import json
import logging
import os

from models.schemas import AppSettingsRead, AppSettingsUpdate

from services.audio_gen import reset_audio_models
from services.demo_cache import reset_demo_cache
from services.llm import reset_llm_service
from services.logging_config import configure_logging
from services.paths import configured_path

# Docker points this at the data volume so saved settings outlive the container.
ENV_PATH = configured_path("SETTINGS_ENV_FILE", ".env")
logger = logging.getLogger(__name__)

DEFAULTS: dict[str, str] = {
    "AI_PROVIDER": "gemini",
    "GEMINI_API_KEY": "",
    "GEMINI_MODEL": "",
    "OPENROUTER_API_KEY": "",
    "OPENROUTER_MODEL": "",
    "OPENAI_API_KEY": "",
    "OPENAI_MODEL": "",
    "ANTHROPIC_API_KEY": "",
    "ANTHROPIC_MODEL": "",
    "XAI_API_KEY": "",
    "XAI_MODEL": "",
    "DATABASE_PATH": "./backend/data/memory_palace.db",
    "CHROMA_PERSIST_DIR": "./backend/chroma_data",
    "UPLOAD_DIR": "./backend/uploads",
    "MAX_UPLOAD_BYTES": "52428800",
    "WHISPER_MODEL": "base",
    "YTDLP_COOKIES_BROWSER": "",
    "YTDLP_COOKIE_FILE": "",
    "YTDLP_USER_AGENT": "",
    "YTDLP_PROXY": "",
    "PRELOAD_EMBEDDING_MODEL": "true",
    "PRELOAD_WHISPER_MODEL": "false",
    "TTS_PROVIDER": "edge",
    "AUDIO_SCRIPT_PROVIDER": "auto",
    "AUDIO_VOICE_A": "en-US-GuyNeural",
    "AUDIO_VOICE_B": "en-US-JennyNeural",
    "KOKORO_VOICE_A": "am_adam",
    "KOKORO_VOICE_B": "af_heart",
    "KOKORO_LANG_CODE": "a",
    "AUDIO_OUTPUT_DIR": "./backend/static/audio",
    "ROOM_VIDEO_PROVIDER": "none",
    "DEMO_CACHE_ENABLED": "false",
    "DEMO_CACHE_PATH": "./demo/mock_responses.json",
    "CORS_ORIGINS": "http://localhost:3000,http://localhost:5500,http://127.0.0.1:5500",
    "LOG_LEVEL": "INFO",
    "LOG_TIMEZONE": "Asia/Kolkata",
    "LOG_FILE": "./logs/memory_palace.log",
    "LOG_MAX_BYTES": "10485760",
    "LOG_BACKUP_COUNT": "5",
}

FIELD_TO_ENV = {
    "ai_provider": "AI_PROVIDER",
    "gemini_model": "GEMINI_MODEL",
    "openrouter_model": "OPENROUTER_MODEL",
    "openai_model": "OPENAI_MODEL",
    "anthropic_model": "ANTHROPIC_MODEL",
    "xai_model": "XAI_MODEL",
    "max_upload_bytes": "MAX_UPLOAD_BYTES",
    "whisper_model": "WHISPER_MODEL",
    "youtube_cookies_browser": "YTDLP_COOKIES_BROWSER",
    "youtube_cookie_file": "YTDLP_COOKIE_FILE",
    "youtube_user_agent": "YTDLP_USER_AGENT",
    "youtube_proxy": "YTDLP_PROXY",
    "preload_embedding_model": "PRELOAD_EMBEDDING_MODEL",
    "preload_whisper_model": "PRELOAD_WHISPER_MODEL",
    "tts_provider": "TTS_PROVIDER",
    "audio_script_provider": "AUDIO_SCRIPT_PROVIDER",
    "audio_voice_a": "AUDIO_VOICE_A",
    "audio_voice_b": "AUDIO_VOICE_B",
    "kokoro_voice_a": "KOKORO_VOICE_A",
    "kokoro_voice_b": "KOKORO_VOICE_B",
    "kokoro_lang_code": "KOKORO_LANG_CODE",
    "demo_cache_enabled": "DEMO_CACHE_ENABLED",
    "log_level": "LOG_LEVEL",
    "log_timezone": "LOG_TIMEZONE",
    "log_file": "LOG_FILE",
    "log_max_bytes": "LOG_MAX_BYTES",
    "log_backup_count": "LOG_BACKUP_COUNT",
    "database_path": "DATABASE_PATH",
    "chroma_persist_dir": "CHROMA_PERSIST_DIR",
    "upload_dir": "UPLOAD_DIR",
    "audio_output_dir": "AUDIO_OUTPUT_DIR",
    "room_video_provider": "ROOM_VIDEO_PROVIDER",
    "demo_cache_path": "DEMO_CACHE_PATH",
    "cors_origins": "CORS_ORIGINS",
}

PROVIDER_KEY_FIELDS = {
    "gemini_api_key": "GEMINI_API_KEY",
    "openrouter_api_key": "OPENROUTER_API_KEY",
    "openai_api_key": "OPENAI_API_KEY",
    "anthropic_api_key": "ANTHROPIC_API_KEY",
    "xai_api_key": "XAI_API_KEY",
}

RESTART_FIELDS = {
    "max_upload_bytes",
    "whisper_model",
    "preload_embedding_model",
    "preload_whisper_model",
    "database_path",
    "chroma_persist_dir",
    "upload_dir",
    "audio_output_dir",
    "cors_origins",
}


def _value(name: str) -> str:
    return os.getenv(name, DEFAULTS[name])


def _boolean(name: str) -> bool:
    return _value(name).lower() in {"1", "true", "yes", "on"}


def _key_hint(key: str) -> str | None:
    if not key:
        return None
    if len(key) <= 8:
        return "••••••••"
    return f"{key[:4]}••••{key[-4:]}"


def get_app_settings(restart_required: list[str] | None = None) -> AppSettingsRead:
    gemini_key = _value("GEMINI_API_KEY")
    openrouter_key = _value("OPENROUTER_API_KEY")
    openai_key = _value("OPENAI_API_KEY")
    anthropic_key = _value("ANTHROPIC_API_KEY")
    xai_key = _value("XAI_API_KEY")
    return AppSettingsRead(
        ai_provider=_value("AI_PROVIDER"),
        gemini_key_configured=bool(gemini_key),
        gemini_key_hint=_key_hint(gemini_key),
        gemini_model=_value("GEMINI_MODEL"),
        openrouter_key_configured=bool(openrouter_key),
        openrouter_key_hint=_key_hint(openrouter_key),
        openrouter_model=_value("OPENROUTER_MODEL"),
        openai_key_configured=bool(openai_key),
        openai_key_hint=_key_hint(openai_key),
        openai_model=_value("OPENAI_MODEL"),
        anthropic_key_configured=bool(anthropic_key),
        anthropic_key_hint=_key_hint(anthropic_key),
        anthropic_model=_value("ANTHROPIC_MODEL"),
        xai_key_configured=bool(xai_key),
        xai_key_hint=_key_hint(xai_key),
        xai_model=_value("XAI_MODEL"),
        max_upload_bytes=int(_value("MAX_UPLOAD_BYTES")),
        whisper_model=_value("WHISPER_MODEL"),
        youtube_cookies_browser=_value("YTDLP_COOKIES_BROWSER"),
        youtube_cookie_file=_value("YTDLP_COOKIE_FILE"),
        youtube_user_agent=_value("YTDLP_USER_AGENT"),
        youtube_proxy=_value("YTDLP_PROXY"),
        preload_embedding_model=_boolean("PRELOAD_EMBEDDING_MODEL"),
        preload_whisper_model=_boolean("PRELOAD_WHISPER_MODEL"),
        tts_provider=_value("TTS_PROVIDER"),
        audio_script_provider=_value("AUDIO_SCRIPT_PROVIDER"),
        audio_voice_a=_value("AUDIO_VOICE_A"),
        audio_voice_b=_value("AUDIO_VOICE_B"),
        kokoro_voice_a=_value("KOKORO_VOICE_A"),
        kokoro_voice_b=_value("KOKORO_VOICE_B"),
        kokoro_lang_code=_value("KOKORO_LANG_CODE"),
        demo_cache_enabled=_boolean("DEMO_CACHE_ENABLED"),
        log_level=_value("LOG_LEVEL"),
        log_timezone=_value("LOG_TIMEZONE"),
        log_file=_value("LOG_FILE"),
        log_max_bytes=int(_value("LOG_MAX_BYTES")),
        log_backup_count=int(_value("LOG_BACKUP_COUNT")),
        database_path=_value("DATABASE_PATH"),
        chroma_persist_dir=_value("CHROMA_PERSIST_DIR"),
        upload_dir=_value("UPLOAD_DIR"),
        audio_output_dir=_value("AUDIO_OUTPUT_DIR"),
        demo_cache_path=_value("DEMO_CACHE_PATH"),
        cors_origins=_value("CORS_ORIGINS"),
        room_video_provider=_value("ROOM_VIDEO_PROVIDER"),
        restart_required=restart_required or [],
    )


def update_app_settings(payload: AppSettingsUpdate) -> AppSettingsRead:
    updates = payload.model_dump(exclude_none=True)
    current = get_app_settings().model_dump()
    for field in RESTART_FIELDS.intersection(updates):
        if updates[field] == current[field]:
            del updates[field]
    env_updates: dict[str, str] = {}
    changed_key_fields: set[str] = set()

    for field, env_name in PROVIDER_KEY_FIELDS.items():
        clear = bool(updates.pop(f"clear_{field}", False))
        value = updates.pop(field, None)
        if clear:
            env_updates[env_name] = ""
            changed_key_fields.add(field)
        elif value and value.strip():
            env_updates[env_name] = value.strip()
            changed_key_fields.add(field)

    for field, value in updates.items():
        env_name = FIELD_TO_ENV[field]
        if isinstance(value, bool):
            env_updates[env_name] = "true" if value else "false"
        else:
            env_updates[env_name] = str(value)

    if env_updates:
        _write_env(env_updates)
        os.environ.update(env_updates)

    changed_fields = set(updates).union(changed_key_fields)
    if {
        "ai_provider",
        "gemini_api_key",
        "gemini_model",
        "openrouter_api_key",
        "openrouter_model",
        "openai_api_key",
        "openai_model",
        "anthropic_api_key",
        "anthropic_model",
        "xai_api_key",
        "xai_model",
    }.intersection(changed_fields):
        reset_llm_service()
    if {"demo_cache_enabled", "demo_cache_path"}.intersection(changed_fields):
        reset_demo_cache()
    if {
        "tts_provider",
        "kokoro_voice_a",
        "kokoro_voice_b",
        "kokoro_lang_code",
    }.intersection(changed_fields):
        reset_audio_models()
    if any(field.startswith("log_") for field in changed_fields):
        configure_logging(force=True)

    safe_fields = sorted(field for field in changed_fields if field not in PROVIDER_KEY_FIELDS)
    safe_fields.extend(
        f"{field}_configured" for field in sorted(changed_key_fields)
    )
    logger.info("settings_updated fields=%s", safe_fields)
    return get_app_settings(sorted(RESTART_FIELDS.intersection(changed_fields)))


def _write_env(updates: dict[str, str]) -> None:
    lines = ENV_PATH.read_text(encoding="utf-8").splitlines() if ENV_PATH.exists() else []
    remaining = dict(updates)
    output: list[str] = []

    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in line:
            output.append(line)
            continue
        key = line.split("=", 1)[0].strip()
        if key in remaining:
            output.append(f"{key}={_serialize_env_value(remaining.pop(key))}")
        else:
            output.append(line)

    if remaining:
        if output and output[-1].strip():
            output.append("")
        output.append("# Updated from the local Settings page")
        for key, value in remaining.items():
            output.append(f"{key}={_serialize_env_value(value)}")

    temporary = ENV_PATH.with_suffix(".tmp")
    temporary.write_text("\n".join(output).rstrip() + "\n", encoding="utf-8")
    temporary.replace(ENV_PATH)


def _serialize_env_value(value: str) -> str:
    if not value:
        return ""
    if any(character.isspace() for character in value) or "#" in value:
        # python-dotenv does not decode \uXXXX, so non-ASCII must stay literal.
        return json.dumps(value, ensure_ascii=False)
    return value
