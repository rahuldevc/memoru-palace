"""Regression tests for source ingestion, duplicate detection and palace deletion."""

from __future__ import annotations

import asyncio
import io
from pathlib import Path

import pytest
from db import database
from fastapi import BackgroundTasks, HTTPException, UploadFile
from models.schemas import YouTubeIngestRequest
from routers import ingestion
from services import youtube
from services.paths import REPOSITORY_ROOT


@pytest.fixture
def vault_id(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DEFAULT_DATABASE_PATH", tmp_path / "ingest.db")
    monkeypatch.setattr(ingestion, "UPLOAD_DIR", tmp_path / "uploads")
    database.init_db()
    return database.create_vault("v")["id"]


def _upload(vault_id, name, data=b"same words"):
    file = UploadFile(io.BytesIO(data), filename=name)
    return asyncio.run(ingestion.upload_document(vault_id, BackgroundTasks(), file))


@pytest.mark.parametrize(
    "url",
    [
        "https://youtu.be/abc123?t=5",
        "https://www.youtube.com/watch?v=abc123&list=PL1",
        "https://m.youtube.com/shorts/abc123",
        "https://www.youtube.com/live/abc123",
        "https://www.youtube-nocookie.com/embed/abc123",
        "https://youtube.com/v/abc123",
    ],
)
def test_single_video_urls_are_accepted(url):
    assert youtube.validate_youtube_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/playlist?list=PL1",
        "https://www.youtube.com/@somechannel",
        "https://www.youtube.com/@somechannel/videos",
        "https://www.youtube.com/channel/UC1",
        "https://www.youtube.com/watch?list=PL1",
        "https://www.youtube.com/embed/videoseries?list=PL1",
        "https://www.youtube.com/",
        "https://youtu.be/",
    ],
)
def test_playlist_and_channel_urls_are_rejected(url):
    with pytest.raises(ValueError, match="single video"):
        youtube.validate_youtube_url(url)


def test_mps_is_not_used_for_whisper(monkeypatch):
    monkeypatch.setattr(youtube, "resolve_torch_device", lambda: "mps")

    assert youtube.YouTubeTranscriber(model=object()).device == "cpu"


def test_relative_cookie_file_is_anchored_to_the_repository(tmp_path, monkeypatch):
    seen = {}

    class FakeYoutubeDL:
        def __init__(self, options):
            seen.update(options)

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def extract_info(self, _url, download):
            (tmp_path / "audio.mp3").write_bytes(b"mp3")
            return {"title": "t"}

    monkeypatch.setattr(youtube.yt_dlp, "YoutubeDL", FakeYoutubeDL)
    monkeypatch.setenv("YTDLP_COOKIE_FILE", "cookies.txt")
    monkeypatch.chdir(tmp_path)

    youtube._download_audio("https://youtu.be/abc123", tmp_path)

    assert Path(seen["cookiefile"]) == REPOSITORY_ROOT / "cookies.txt"


@pytest.mark.parametrize("state", ["queued", "processing"])
def test_unfinished_upload_is_not_indexed_twice(vault_id, state):
    first = _upload(vault_id, "a.txt")
    database.update_document_status(first["id"], state)

    assert _upload(vault_id, "a.txt")["id"] == first["id"]
    assert len(database.list_documents(vault_id)) == 1


def test_failed_upload_can_be_retried(vault_id):
    first = _upload(vault_id, "a.txt")
    database.update_document_status(first["id"], "error")

    assert _upload(vault_id, "a.txt")["id"] != first["id"]


def test_queued_youtube_url_is_not_queued_twice(vault_id):
    payload = YouTubeIngestRequest(url="https://youtu.be/abc123")

    async def submit_twice():
        return await asyncio.gather(
            ingestion.ingest_youtube(vault_id, payload, BackgroundTasks()),
            ingestion.ingest_youtube(vault_id, payload, BackgroundTasks()),
        )

    first, second = asyncio.run(submit_twice())

    assert first["id"] == second["id"]
    assert len(database.list_documents(vault_id)) == 1


@pytest.mark.parametrize(
    "error, message",
    [(None, "upload limit"), (OSError("disk full"), "Could not save uploaded file")],
)
def test_rejected_upload_records_why(vault_id, monkeypatch, error, message):
    monkeypatch.setattr(ingestion, "MAX_UPLOAD_BYTES", 1)
    if error:

        async def fail(*_args):
            raise error

        monkeypatch.setattr(ingestion, "_save_upload", fail)

    with pytest.raises(HTTPException):
        _upload(vault_id, "a.txt")

    assert message in database.list_documents(vault_id)[0]["error_message"]


@pytest.mark.parametrize("stem", ["a" * 250, "स" * 250, "𠀀" * 250])
def test_long_filenames_keep_their_extension(stem):
    name = ingestion._safe_filename(f"{stem}.pdf")

    assert name.endswith(".pdf")
    assert len(name) <= 124
    assert len(name.encode("utf-8")) <= 255


def test_youtube_source_never_touches_a_title_path(vault_id, monkeypatch):
    document = database.create_document(
        vault_id, "स" * 100, status="ready", source_type="youtube"
    )

    def too_long(_path):
        raise OSError(36, "File name too long")

    monkeypatch.setattr(ingestion, "showcase_document_chunks", lambda *_args: [])
    monkeypatch.setattr(Path, "is_file", too_long)

    content = asyncio.run(ingestion.get_document_content(vault_id, document["id"]))
    assert content["download_available"] is False
    with pytest.raises(HTTPException) as caught:
        ingestion.download_document(vault_id, document["id"])
    assert caught.value.status_code == 404


class _Store:
    def delete_collection(self, _vault_id):
        pass


def test_palace_is_not_deleted_while_audio_is_generating(vault_id):
    database.create_audio_job("job", vault_id)

    with pytest.raises(HTTPException) as caught:
        asyncio.run(ingestion.delete_vault_endpoint(vault_id))

    assert caught.value.status_code == 409
    assert database.get_vault(vault_id) is not None


def test_locked_audio_file_does_not_fail_palace_deletion(vault_id, tmp_path, monkeypatch):
    files = [tmp_path / "locked.mp3", tmp_path / "free.mp3"]
    for index, path in enumerate(files):
        path.write_bytes(b"mp3")
        database.create_audio_job(str(index), vault_id)
        database.update_audio_job(str(index), "ready", file_path=str(path))
    real_unlink = Path.unlink

    def unlink(path, missing_ok=False):
        if path.name == "locked.mp3":
            raise PermissionError(32, "in use")
        real_unlink(path, missing_ok=missing_ok)

    monkeypatch.setattr(ingestion, "get_vector_store", _Store)
    monkeypatch.setattr(Path, "unlink", unlink)

    response = asyncio.run(ingestion.delete_vault_endpoint(vault_id))

    assert response.status_code == 204
    assert not files[1].exists()


def test_legacy_chunk_match_needs_a_ready_document_with_a_unique_name(monkeypatch):
    from routers import ingestion

    ready = {"vault_id": 1, "filename": "notes.pdf", "status": "ready"}
    failed = {**ready, "status": "error"}
    monkeypatch.setattr(ingestion, "list_documents", lambda vault_id: [ready])
    assert ingestion._legacy_filename(ready) == "notes.pdf"
    assert ingestion._legacy_filename(failed) is None
    monkeypatch.setattr(ingestion, "list_documents", lambda vault_id: [ready, failed])
    assert ingestion._legacy_filename(ready) is None
