"""Pydantic schemas shared by the API and service layers."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

DocumentStatus = Literal["queued", "processing", "ready", "error"]
MessageRole = Literal["user", "assistant"]
ArtifactType = Literal["study_guide", "faq", "briefing"]


class VaultCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Vault name cannot be empty")
        return cleaned


class VaultUpdate(VaultCreate):
    pass


class VaultRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    created_at: datetime


class DocumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    vault_id: int
    filename: str
    page_count: int | None = None
    status: DocumentStatus
    source_type: str = "document"
    source_url: str | None = None
    error_message: str | None = None
    created_at: datetime | None = None


class YouTubeIngestRequest(BaseModel):
    url: str = Field(min_length=10, max_length=2_048)

    @field_validator("url")
    @classmethod
    def clean_url(cls, value: str) -> str:
        return value.strip()


class ArtifactCreate(BaseModel):
    type: ArtifactType


class ArtifactRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    vault_id: int
    type: ArtifactType
    content_md: str
    created_at: datetime


class DialogueLine(BaseModel):
    speaker: Literal["A", "B"]
    text: str


class AudioJobRead(BaseModel):
    job_id: str
    vault_id: int
    status: Literal["generating", "ready", "error"]
    url: str | None = None
    script: list[DialogueLine] = Field(default_factory=list)
    error_message: str | None = None
    created_at: datetime


class ChatHistoryItem(BaseModel):
    role: MessageRole
    content: str = Field(min_length=1, max_length=20_000)


class ChatRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4_000)
    chat_history: list[ChatHistoryItem] = Field(default_factory=list, max_length=50)
    session_id: int | None = Field(default=None, ge=1)
    grounded: bool = True

    @field_validator("query")
    @classmethod
    def clean_query(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Query cannot be empty")
        return cleaned


class Citation(BaseModel):
    filename: str
    page_num: int
    chunk_text: str


class ChatResponse(BaseModel):
    answer: str
    citations: list[Citation]
    session_id: int
    grounded: bool = True


class ChatSessionRead(BaseModel):
    id: int
    vault_id: int
    title: str
    message_count: int
    created_at: datetime
    updated_at: datetime


class StoredMessageRead(BaseModel):
    id: int
    session_id: int
    role: MessageRole
    content: str
    citations: list[Citation] = Field(default_factory=list)
    grounded: bool = True
    created_at: datetime


class ChatSessionDetail(BaseModel):
    session: ChatSessionRead
    messages: list[StoredMessageRead]


class ParsedUnit(BaseModel):
    """A source unit emitted by the parser (normally one PDF page)."""

    source_file: str
    page_num: int = Field(ge=1)
    raw_text: str
    doc_type: str
    source_url: str | None = None


class ChunkRecord(BaseModel):
    text: str
    metadata: dict[str, str | int | float | bool]


class EmbeddedChunk(ChunkRecord):
    embedding: list[float]


class ClientEventCreate(BaseModel):
    level: Literal["INFO", "WARNING", "ERROR"] = "INFO"
    event: str = Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_.-]+$")
    route: str | None = Field(default=None, max_length=200)
    detail: str | None = Field(default=None, max_length=500)

    @field_validator("route", "detail")
    @classmethod
    def sanitize_log_field(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return " ".join(value.split())


class AppSettingsRead(BaseModel):
    ai_provider: Literal["gemini", "openrouter", "openai", "anthropic", "xai", "codex"]
    gemini_key_configured: bool
    gemini_key_hint: str | None = None
    gemini_model: str
    openrouter_key_configured: bool
    openrouter_key_hint: str | None = None
    openrouter_model: str
    openai_key_configured: bool
    openai_key_hint: str | None = None
    openai_model: str
    anthropic_key_configured: bool
    anthropic_key_hint: str | None = None
    anthropic_model: str
    xai_key_configured: bool
    xai_key_hint: str | None = None
    xai_model: str
    max_upload_bytes: int
    whisper_model: str
    youtube_cookies_browser: str
    youtube_cookie_file: str
    youtube_user_agent: str
    youtube_proxy: str
    preload_embedding_model: bool
    preload_whisper_model: bool
    tts_provider: str
    audio_script_provider: str
    audio_voice_a: str
    audio_voice_b: str
    kokoro_voice_a: str
    kokoro_voice_b: str
    kokoro_lang_code: str
    demo_cache_enabled: bool
    log_level: str
    log_timezone: str
    log_file: str
    log_max_bytes: int
    log_backup_count: int
    database_path: str
    chroma_persist_dir: str
    upload_dir: str
    audio_output_dir: str
    demo_cache_path: str
    cors_origins: str
    room_video_provider: Literal["none", "slidecast", "api"] = "none"
    restart_required: list[str] = Field(default_factory=list)


class AppSettingsUpdate(BaseModel):
    ai_provider: Literal["gemini", "openrouter", "openai", "anthropic", "xai", "codex"] | None = None
    room_video_provider: Literal["none", "slidecast", "api"] | None = None
    gemini_api_key: str | None = Field(default=None, max_length=500)
    clear_gemini_api_key: bool = False
    gemini_model: str | None = Field(default=None, min_length=1, max_length=160)
    openrouter_api_key: str | None = Field(default=None, max_length=500)
    clear_openrouter_api_key: bool = False
    openrouter_model: str | None = Field(default=None, min_length=1, max_length=200)
    openai_api_key: str | None = Field(default=None, max_length=500)
    clear_openai_api_key: bool = False
    openai_model: str | None = Field(default=None, min_length=1, max_length=160)
    anthropic_api_key: str | None = Field(default=None, max_length=500)
    clear_anthropic_api_key: bool = False
    anthropic_model: str | None = Field(default=None, min_length=1, max_length=160)
    xai_api_key: str | None = Field(default=None, max_length=500)
    clear_xai_api_key: bool = False
    xai_model: str | None = Field(default=None, min_length=1, max_length=160)
    max_upload_bytes: int | None = Field(default=None, ge=1_048_576, le=1_073_741_824)
    whisper_model: str | None = Field(default=None, min_length=1, max_length=50)
    youtube_cookies_browser: str | None = Field(default=None, max_length=50)
    youtube_cookie_file: str | None = Field(default=None, max_length=500)
    youtube_user_agent: str | None = Field(default=None, max_length=500)
    youtube_proxy: str | None = Field(default=None, max_length=500)
    preload_embedding_model: bool | None = None
    preload_whisper_model: bool | None = None
    tts_provider: Literal["edge", "kokoro", "auto"] | None = None
    audio_script_provider: Literal["auto", "gemini", "local"] | None = None
    audio_voice_a: str | None = Field(default=None, min_length=1, max_length=100)
    audio_voice_b: str | None = Field(default=None, min_length=1, max_length=100)
    kokoro_voice_a: str | None = Field(default=None, min_length=1, max_length=100)
    kokoro_voice_b: str | None = Field(default=None, min_length=1, max_length=100)
    kokoro_lang_code: str | None = Field(default=None, min_length=1, max_length=10)
    demo_cache_enabled: bool | None = None
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] | None = None
    log_timezone: str | None = Field(default=None, min_length=1, max_length=100)
    log_file: str | None = Field(default=None, min_length=1, max_length=500)
    log_max_bytes: int | None = Field(default=None, ge=1_048_576, le=1_073_741_824)
    log_backup_count: int | None = Field(default=None, ge=1, le=50)
    database_path: str | None = Field(default=None, min_length=1, max_length=500)
    chroma_persist_dir: str | None = Field(default=None, min_length=1, max_length=500)
    upload_dir: str | None = Field(default=None, min_length=1, max_length=500)
    audio_output_dir: str | None = Field(default=None, min_length=1, max_length=500)
    demo_cache_path: str | None = Field(default=None, min_length=1, max_length=500)
    cors_origins: str | None = Field(default=None, max_length=2_000)

    @field_validator(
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
        "whisper_model",
        "youtube_cookies_browser",
        "youtube_cookie_file",
        "youtube_user_agent",
        "youtube_proxy",
        "audio_voice_a",
        "audio_voice_b",
        "kokoro_voice_a",
        "kokoro_voice_b",
        "kokoro_lang_code",
        "log_timezone",
        "log_file",
        "database_path",
        "chroma_persist_dir",
        "upload_dir",
        "audio_output_dir",
        "demo_cache_path",
        "cors_origins",
    )
    @classmethod
    def sanitize_setting(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        if "\x00" in cleaned:
            raise ValueError("Setting cannot contain null bytes")
        return cleaned

    @field_validator("cors_origins")
    @classmethod
    def reject_unsafe_origins(cls, value: str | None) -> str | None:
        """Keep the API from being asked to trust every origin.

        This endpoint is unauthenticated on a single-user install, so it must not
        be usable to widen the server's own allowlist. "*" and "null" are refused
        because both would grant credentialed access to arbitrary pages.
        """

        if value is None:
            return None
        unsafe = sorted(
            {
                origin.strip()
                for origin in value.split(",")
                if origin.strip() in {"*", "null"}
            }
        )
        if unsafe:
            raise ValueError(
                f"These origins cannot be allowed with credentials: {', '.join(unsafe)}"
            )
        return value


class PalaceRoomUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    summary: str | None = Field(default=None, max_length=2000)
    keywords: list[str] | None = None

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Room name cannot be empty")
        return cleaned


class PalaceRoomPosition(BaseModel):
    x: float
    y: float
    z: float
    rotation_y: float = 0.0
    layout_version: int = 3


class PalaceRoomSource(BaseModel):
    filename: str
    # Durable source identity. Optional only for rooms built before it was recorded.
    document_id: int | None = None
    page_num: int
    preview: str
    chunk_count: int = 1
    chunk_ids: list[str] = Field(default_factory=list)
    start_time: float | None = None
    end_time: float | None = None


class PalaceRoomPageIndex(BaseModel):
    filename: str
    document_id: int | None = None
    pages: list[int]
    page_start: int
    page_end: int
    chunk_count: int


class PalaceRoomRead(BaseModel):
    id: int
    vault_id: int
    cluster_id: int
    name: str
    summary: str = ""
    keywords: list[str] = Field(default_factory=list)
    coherence: float = 1.0
    image_prompt: str
    image_url: str
    video_url: str | None = None
    chunk_count: int
    position: PalaceRoomPosition
    sources: list[PalaceRoomSource]
    page_index: list[PalaceRoomPageIndex] = Field(default_factory=list)
    created_at: datetime


class PalaceLayoutRead(BaseModel):
    vault_id: int
    rooms: list[PalaceRoomRead]
    cached: bool


class SourceChunkRead(BaseModel):
    page_num: int
    text: str
    chunk_id: str
    start_time: float | None = None
    end_time: float | None = None


class DocumentContentRead(BaseModel):
    document_id: int
    filename: str
    source_type: str
    source_url: str | None = None
    download_available: bool = False
    chunks: list[SourceChunkRead]


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: str = "memory-palace-api"
    version: str


# Service functions intentionally return dictionaries at their boundaries so the
# payloads can pass directly into ChromaDB without converting model objects.
ServiceRecord = dict[str, Any]
