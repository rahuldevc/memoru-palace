"""Byte-range support for seeking generated audio and video."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from services.static_files import RangeStaticFiles


@pytest.fixture
def client(tmp_path):
    (tmp_path / "clip.mp3").write_bytes(bytes(range(100)))
    app = FastAPI()
    app.mount("/static", RangeStaticFiles(directory=tmp_path))
    return TestClient(app)


@pytest.mark.parametrize(
    ("header", "start", "end"),
    [("bytes=10-19", 10, 19), ("bytes=90-", 90, 99), ("bytes=-5", 95, 99), ("bytes=0-999", 0, 99)],
)
def test_single_ranges_return_partial_content(client, header, start, end):
    response = client.get("/static/clip.mp3", headers={"Range": header})
    assert response.status_code == 206
    assert response.content == bytes(range(start, end + 1))
    assert response.headers["content-range"] == f"bytes {start}-{end}/100"
    assert response.headers["content-length"] == str(end - start + 1)


@pytest.mark.parametrize("headers", [{}, {"Range": "bytes=5-1"}, {"Range": "items=1-2"}])
def test_missing_or_invalid_range_returns_whole_file(client, headers):
    response = client.get("/static/clip.mp3", headers=headers)
    assert response.status_code == 200
    assert len(response.content) == 100
    assert response.headers["accept-ranges"] == "bytes"


def test_changed_file_and_out_of_bounds_ranges(client):
    stale = client.get("/static/clip.mp3", headers={"Range": "bytes=0-1", "If-Range": '"old"'})
    assert stale.status_code == 200
    beyond = client.get("/static/clip.mp3", headers={"Range": "bytes=500-"})
    assert beyond.status_code == 416
    assert beyond.headers["content-range"] == "bytes */100"


def test_room_videos_are_served_from_the_configured_directory():
    import main

    # tests/conftest.py points VIDEO_OUTPUT_DIR outside backend/static.
    assert main.BACKEND_STATIC_DIR not in main.VIDEO_DIR.parents
    clip = main.VIDEO_DIR / "served-clip.mp4"
    clip.write_bytes(b"video")
    try:
        assert TestClient(main.app).get("/static/video/served-clip.mp4").content == b"video"
    finally:
        clip.unlink()
