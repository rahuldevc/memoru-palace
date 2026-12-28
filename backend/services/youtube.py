"""YouTube audio download and local Whisper transcription."""

from __future__ import annotations

import gc
import logging
import os
import tempfile
import threading
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import whisper
import yt_dlp

from services.paths import anchor
from services.torch_device import clear_torch_cache, resolve_torch_device

DEFAULT_WHISPER_MODEL = os.getenv("WHISPER_MODEL", "base")
WORDS_PER_PAGE = 300
DOWNLOAD_403_ATTEMPTS = 3
YOUTUBE_HOSTS = {"youtube.com", "youtu.be", "youtube-nocookie.com"}
logger = logging.getLogger(__name__)


class YtDlpLogger:
    def debug(self, message: str) -> None:
        if message.startswith("[debug]"):
            logger.debug("yt_dlp %s", message)

    def warning(self, message: str) -> None:
        logger.warning("yt_dlp %s", message)

    def error(self, message: str) -> None:
        logger.error("yt_dlp %s", message)


class YouTubeIngestionError(RuntimeError):
    pass


def validate_youtube_url(url: str) -> str:
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    hostname = (parsed.hostname or "").lower()
    supported_host = any(
        hostname == host or hostname.endswith(f".{host}") for host in YOUTUBE_HOSTS
    )
    if parsed.scheme not in {"http", "https"} or not supported_host:
        raise ValueError("Enter a valid youtube.com or youtu.be URL")
    # yt-dlp would download every entry of a playlist or channel URL.
    segments = [segment for segment in parsed.path.split("/") if segment]
    if hostname.removeprefix("www.") == "youtu.be":
        single_video = len(segments) == 1
    elif segments == ["watch"]:
        single_video = "v" in parse_qs(parsed.query)
    else:
        single_video = (
            len(segments) == 2
            and segments[0] in {"shorts", "live", "embed", "v"}
            and segments[1] not in {"videoseries", "live_stream"}
        )
    if not single_video:
        raise ValueError("Enter the URL of a single video, not a playlist or channel")
    return cleaned


class YouTubeTranscriber:
    def __init__(
        self,
        *,
        model_name: str = DEFAULT_WHISPER_MODEL,
        model: Any | None = None,
    ) -> None:
        self.model_name = model_name
        device = resolve_torch_device()
        # Whisper's sparse alignment_heads buffer cannot be moved to MPS.
        self.device = "cpu" if device == "mps" else device
        self.model = model or whisper.load_model(model_name, device=self.device)
        # Whisper installs/removes forward hooks during decoding and is not safe
        # to invoke concurrently from multiple background threads.
        self._transcribe_lock = threading.Lock()

    def transcribe(self, url: str) -> tuple[str, list[dict]]:
        """Download one video's audio and return title plus page-like source units."""

        validated_url = validate_youtube_url(url)
        try:
            with tempfile.TemporaryDirectory(prefix="memory-palace-youtube-") as temp_dir:
                title, audio_path = _download_audio(validated_url, Path(temp_dir))
                result = self._run_whisper(audio_path)
        except ValueError:
            raise
        except Exception as exc:
            message = str(exc)
            if "403" in message or "Forbidden" in message:
                raise YouTubeIngestionError(
                    "YouTube blocked the download with HTTP 403. Open the video in your "
                    "browser, then configure Settings → Ingestion → YouTube cookies browser "
                    "(for example firefox) or a cookies.txt file and retry."
                ) from exc
            raise YouTubeIngestionError(f"YouTube transcription failed: {message}") from exc

        units = segments_to_source_units(
            result.get("segments") or [],
            title=title,
            source_url=validated_url,
            fallback_text=str(result.get("text") or ""),
        )
        if not units:
            raise YouTubeIngestionError("Whisper returned no readable transcript")
        return title, units

    def _run_whisper(self, audio_path: Path) -> dict:
        """Serialize shared-model decoding and retry a transient hook-state failure once."""

        with self._transcribe_lock:
            for attempt in range(2):
                try:
                    logger.info(
                        "whisper_transcription_started model=%s device=%s attempt=%s",
                        self.model_name,
                        self.device,
                        attempt + 1,
                    )
                    result = self.model.transcribe(
                        str(audio_path),
                        fp16=self.device == "cuda",
                        verbose=False,
                    )
                    logger.info("whisper_transcription_complete model=%s", self.model_name)
                    clear_torch_cache()
                    return result
                except KeyError as exc:
                    # Concurrent Whisper decoders can surface a torch Linear
                    # module as a missing hook key. The queue prevents new
                    # collisions; retry once to recover an already affected job.
                    if attempt == 1:
                        raise YouTubeIngestionError(
                            "Whisper decoder state failed after a serialized retry."
                        ) from exc
                    logger.warning(
                        "whisper_transient_decoder_state retrying error_type=%s",
                        type(exc).__name__,
                    )
                    gc.collect()
                    clear_torch_cache()
        raise YouTubeIngestionError("Whisper transcription ended unexpectedly")


def _download_audio(url: str, output_dir: Path) -> tuple[str, Path]:
    output_template = str(output_dir / "audio.%(ext)s")
    options: dict[str, Any] = {
        "format": "bestaudio[ext=m4a]/bestaudio/best",
        "outtmpl": output_template,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "retries": 3,
        "fragment_retries": 3,
        "socket_timeout": 30,
        # YouTube stream URLs need a JS challenge solver (yt-dlp-ejs); Node ships with the
        # frontend toolchain, deno is yt-dlp's default when installed.
        "js_runtimes": {"deno": {}, "node": {}},
        "logger": YtDlpLogger(),
        "http_headers": {
            "User-Agent": os.getenv("YTDLP_USER_AGENT", "").strip()
            or (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
            )
        },
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }
        ],
    }
    browser = os.getenv("YTDLP_COOKIES_BROWSER", "").strip().lower()
    if browser and browser != "none":
        options["cookiesfrombrowser"] = (browser,)
    cookie_file = os.getenv("YTDLP_COOKIE_FILE", "").strip()
    if cookie_file:
        options["cookiefile"] = str(anchor(cookie_file))
    proxy = os.getenv("YTDLP_PROXY", "").strip()
    if proxy:
        options["proxy"] = proxy

    logger.info(
        "youtube_download_started browser_cookies=%s cookie_file=%s proxy=%s",
        browser or "none",
        bool(cookie_file),
        bool(proxy),
    )
    # YouTube intermittently 403s a single stream URL. yt-dlp's own `retries` reuse that
    # URL, so a fresh extraction (new URLs) is what actually recovers.
    for attempt in range(1, DOWNLOAD_403_ATTEMPTS + 1):
        try:
            with yt_dlp.YoutubeDL(options) as downloader:
                info = downloader.extract_info(url, download=True)
            break
        except yt_dlp.utils.DownloadError as exc:
            if "403" not in str(exc) or attempt == DOWNLOAD_403_ATTEMPTS:
                raise
            logger.warning("youtube_download_403_retry attempt=%s", attempt)

    title = _clean_title(str(info.get("title") or info.get("id") or "YouTube video"))
    audio_path = output_dir / "audio.mp3"
    if not audio_path.exists():
        candidates = [path for path in output_dir.glob("audio.*") if path.is_file()]
        if not candidates:
            raise YouTubeIngestionError("yt-dlp completed without producing an audio file")
        audio_path = candidates[0]
    return title, audio_path


def segments_to_source_units(
    segments: list[dict],
    *,
    title: str,
    source_url: str,
    fallback_text: str = "",
    words_per_page: int = WORDS_PER_PAGE,
) -> list[dict]:
    """Group timestamped Whisper segments into roughly 300-word pages."""

    if words_per_page < 1:
        raise ValueError("words_per_page must be positive")

    normalized_segments = [
        {
            "start": float(segment.get("start") or 0.0),
            "end": float(segment.get("end") or 0.0),
            "text": str(segment.get("text") or "").strip(),
        }
        for segment in segments
        if str(segment.get("text") or "").strip()
    ]

    if not normalized_segments and fallback_text.strip():
        normalized_segments = [{"start": 0.0, "end": 0.0, "text": fallback_text.strip()}]

    pages: list[dict] = []
    page_parts: list[str] = []
    word_count = 0
    page_start = 0.0
    page_end = 0.0

    def flush_page() -> None:
        nonlocal page_parts, word_count, page_start, page_end
        if not page_parts:
            return
        pages.append(
            {
                "source_file": title,
                "page_num": len(pages) + 1,
                "raw_text": " ".join(page_parts).strip(),
                "doc_type": "youtube",
                "source_url": source_url,
                "start_time": page_start,
                "end_time": page_end,
            }
        )
        page_parts = []
        word_count = 0
        page_start = 0.0
        page_end = 0.0

    for segment in normalized_segments:
        segment_words = segment["text"].split()
        if page_parts and word_count + len(segment_words) > words_per_page:
            flush_page()
        if not page_parts:
            page_start = segment["start"]
        page_parts.append(segment["text"])
        word_count += len(segment_words)
        page_end = segment["end"]

    flush_page()
    return pages


def _clean_title(title: str) -> str:
    # The title becomes the citation filename, and "[...]" delimits a citation.
    cleaned = " ".join(title.replace("\x00", " ").split()).strip()
    cleaned = cleaned.translate(str.maketrans("[]", "()"))
    return cleaned[:240] or "YouTube video"


_transcriber: YouTubeTranscriber | None = None
_transcriber_lock = threading.Lock()


def get_youtube_transcriber() -> YouTubeTranscriber:
    global _transcriber
    if _transcriber is None:
        with _transcriber_lock:
            if _transcriber is None:
                _transcriber = YouTubeTranscriber()
    return _transcriber
