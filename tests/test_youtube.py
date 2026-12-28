"""Week 4 tests for YouTube validation and transcript pagination."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from services.youtube import (
    YouTubeIngestionError,
    YouTubeTranscriber,
    segments_to_source_units,
    validate_youtube_url,
)


def test_youtube_url_validation_accepts_supported_hosts():
    assert validate_youtube_url("https://youtu.be/abc123") == "https://youtu.be/abc123"
    assert validate_youtube_url("https://www.youtube.com/watch?v=abc123").startswith("https://")


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/video",
        "file:///etc/passwd",
        "javascript:alert(1)",
    ],
)
def test_youtube_url_validation_rejects_other_schemes_and_hosts(url):
    with pytest.raises(ValueError):
        validate_youtube_url(url)


def test_youtube_403_returns_actionable_cookie_guidance(monkeypatch):
    def blocked_download(_url, _directory):
        raise RuntimeError("HTTP Error 403: Forbidden")

    monkeypatch.setattr("services.youtube._download_audio", blocked_download)
    transcriber = YouTubeTranscriber(model=object())

    with pytest.raises(YouTubeIngestionError, match="YouTube cookies browser"):
        transcriber.transcribe("https://youtu.be/abc123")


def test_shared_whisper_model_is_serialized_across_video_jobs():
    class ConcurrentModel:
        def __init__(self):
            self.active = 0
            self.max_active = 0

        def transcribe(self, *_args, **_kwargs):
            self.active += 1
            self.max_active = max(self.max_active, self.active)
            time.sleep(0.04)
            self.active -= 1
            return {"text": "done", "segments": []}

    model = ConcurrentModel()
    transcriber = YouTubeTranscriber(model=model)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(transcriber._run_whisper, Path(f"audio-{i}.mp3")) for i in range(2)
        ]
        assert all(future.result()["text"] == "done" for future in futures)

    assert model.max_active == 1


def test_transient_whisper_hook_key_error_retries_once():
    class RetryModel:
        def __init__(self):
            self.calls = 0

        def transcribe(self, *_args, **_kwargs):
            self.calls += 1
            if self.calls == 1:
                raise KeyError("Linear(in_features=512, out_features=512, bias=True)")
            return {"text": "recovered", "segments": []}

    model = RetryModel()
    result = YouTubeTranscriber(model=model)._run_whisper(Path("audio.mp3"))

    assert result["text"] == "recovered"
    assert model.calls == 2


def test_youtube_pipeline_uses_bounded_queue():
    router_source = (
        Path(__file__).resolve().parents[1] / "backend" / "routers" / "ingestion.py"
    ).read_text(encoding="utf-8")

    assert 'os.getenv("YOUTUBE_MAX_CONCURRENT", "1")' in router_source
    assert "async with YOUTUBE_INGESTION_SEMAPHORE" in router_source
    assert router_source.index("async with YOUTUBE_INGESTION_SEMAPHORE") < router_source.index(
        'update_document_status(document_id, "processing")',
        router_source.index("async def process_youtube_ingestion"),
    )


def test_whisper_segments_become_page_equivalent_source_units():
    first = " ".join(f"alpha{i}" for i in range(180))
    second = " ".join(f"beta{i}" for i in range(160))
    units = segments_to_source_units(
        [
            {"start": 0.0, "end": 80.0, "text": first},
            {"start": 80.0, "end": 150.0, "text": second},
        ],
        title="Lecture on Search",
        source_url="https://youtu.be/abc123",
        words_per_page=300,
    )

    assert len(units) == 2
    assert units[0]["source_file"] == "Lecture on Search"
    assert units[0]["page_num"] == 1
    assert units[0]["doc_type"] == "youtube"
    assert units[0]["start_time"] == 0.0
    assert units[0]["end_time"] == 80.0
    assert units[1]["page_num"] == 2
    assert units[1]["source_url"] == "https://youtu.be/abc123"


def test_youtube_download_reextracts_after_transient_403(monkeypatch, tmp_path):
    import yt_dlp
    from services.youtube import _download_audio

    attempts = []

    class FlakyYoutubeDL:
        def __init__(self, _options):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def extract_info(self, _url, download):
            attempts.append(download)
            if len(attempts) == 1:
                raise yt_dlp.utils.DownloadError("unable to download video data: HTTP Error 403")
            (tmp_path / "audio.mp3").write_bytes(b"mp3")
            return {"title": "Lecture"}

    monkeypatch.setattr("services.youtube.yt_dlp.YoutubeDL", FlakyYoutubeDL)

    title, path = _download_audio("https://youtu.be/abc123", tmp_path)

    assert (title, path.name, len(attempts)) == ("Lecture", "audio.mp3", 2)
