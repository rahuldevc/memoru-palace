"""Week 8 tests for concurrent synthesis ordering and audio job persistence."""

from __future__ import annotations

import asyncio
from pathlib import Path

from db.database import create_audio_job, create_vault, get_audio_job, init_db, update_audio_job
from services.audio_gen import VOICE_A, VOICE_B, _cleanup_temp_audio, synthesize_dialogue


def test_audio_job_lifecycle_persists_script_and_public_url(tmp_path):
    database = tmp_path / "audio.db"
    init_db(database)
    vault = create_vault("Audio", database)
    create_audio_job("job-one", vault["id"], database)
    update_audio_job(
        "job-one",
        "ready",
        file_path="/tmp/output.mp3",
        script=[{"speaker": "A", "text": "Hello"}, {"speaker": "B", "text": "Hi"}],
        database_path=database,
    )

    job = get_audio_job("job-one", database)

    assert job["status"] == "ready"
    assert job["url"] == "/static/audio/output.mp3"
    assert [line["speaker"] for line in job["script"]] == ["A", "B"]


def test_dialogue_synthesis_preserves_line_order_and_voice_mapping(tmp_path, monkeypatch):
    observed: list[tuple[str, str, str]] = []

    async def fake_synthesize(text: str, voice: str, output_path: str | Path) -> None:
        observed.append((Path(output_path).name, text, voice))
        Path(output_path).write_bytes(b"fake mp3")

    def fake_stitch(chunk_paths, output_path, pause_ms):
        assert [Path(path).name for path in chunk_paths] == ["000.mp3", "001.mp3"]
        assert pause_ms == 400
        Path(output_path).write_bytes(b"stitched")

    monkeypatch.setattr("services.audio_gen.stitch_audio", fake_stitch)
    output = tmp_path / "overview.mp3"
    dialogue = [{"speaker": "A", "text": "Opening"}, {"speaker": "B", "text": "Detail"}]

    result = asyncio.run(
        synthesize_dialogue(dialogue, output, synthesize_func=fake_synthesize)
    )

    assert result == output
    assert output.read_bytes() == b"stitched"
    by_text = {text: voice for _name, text, voice in observed}
    assert by_text == {"Opening": VOICE_A, "Detail": VOICE_B}


def test_windows_style_temporary_file_lock_is_retried(tmp_path, monkeypatch):
    directory = tmp_path / "chunks"
    directory.mkdir()
    (directory / "000.mp3").write_bytes(b"audio")
    real_rmtree = __import__("shutil").rmtree
    attempts = 0

    def flaky_rmtree(path):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise PermissionError("file temporarily locked")
        real_rmtree(path)

    monkeypatch.setattr("services.audio_gen.shutil.rmtree", flaky_rmtree)

    asyncio.run(_cleanup_temp_audio(directory))

    assert attempts == 2
    assert not directory.exists()
