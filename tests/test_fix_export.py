"""Regression checks for export, audio-script, TTS and room-video fixes."""

from __future__ import annotations

import asyncio
from io import BytesIO
from pathlib import Path

import pytest
from services import artifact_export, video_gen
from services.artifact_export import clean_inline_markdown, font_runs, render_artifact
from services.audio_gen import (
    AudioGenerationError,
    build_local_dialogue,
    synthesize_dialogue,
)

ROOM = {
    "name": "Indexes",
    "summary": "B-tree indexes keep keys sorted. " * 20 + "\u7d22\u5f15" * 300,
    "image_url": "data:image/svg+xml;utf8,<svg/>",
    "page_index": [{"filename": "db.pdf", "pages": [1, 2], "chunk_count": 2}],
}


@pytest.mark.parametrize("export_format", ["txt", "pdf", "docx", "pptx"])
def test_control_characters_do_not_break_exports(export_format):
    markdown = "# A\x00\n\n- hy\x02phen\x1b [a.pdf, p.1]\n"

    assert render_artifact(markdown, "briefing", export_format).payload


def test_docx_drops_control_characters():
    from docx import Document

    payload = render_artifact("- hy\x02phen", "briefing", "docx").payload

    assert "hyphen" in [p.text for p in Document(BytesIO(payload)).paragraphs]


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (
            "`__init__` runs; area = 2 * r * h; 2**8 = 256 [my__notes.pdf, p.1]",
            "__init__ runs; area = 2 * r * h; 2**8 = 256 [my__notes.pdf, p.1]",
        ),
        ("**Bold**, __also__, *soft* and _quiet_ ***both***", "Bold, also, soft and quiet both"),
        ("**see [a_b_.pdf, p.2]** and [_x_](http://e)", "see [a_b_.pdf, p.2] and x"),
        ("match *.py and *.txt in my_file_name", "match *.py and *.txt in my_file_name"),
    ],
)
def test_only_paired_emphasis_is_stripped(source, expected):
    assert clean_inline_markdown(source) == expected


def test_pdf_switches_font_only_outside_latin():
    assert font_runs("Caf\u00e9 \u2022 ok") == [(None, "Caf\u00e9 \u2022 ok")]
    if not artifact_export._unicode_fonts():
        pytest.skip("no fallback font installed")
    cyrillic = "\u041f\u0440\u0438"

    assert any(font for font, _run in font_runs(cyrillic))
    assert b"MemoryPalace" not in render_artifact("plain", "briefing", "pdf").payload
    payload = render_artifact(f"# {cyrillic}\n\n{cyrillic} <b>", "briefing", "pdf").payload
    assert b"/FontFile2" in payload


def test_local_dialogue_adds_no_claims_and_says_finally_once():
    chunks = [
        {
            "text": f"B-tree page {index} stores sorted database keys for lookup.",
            "metadata": {"filename": "db.pdf", "page_num": index},
        }
        for index in range(1, 8)
    ]

    hosts = [line["text"] for line in build_local_dialogue(chunks) if line["speaker"] == "A"]
    transitions = hosts[1:-1]

    assert len(transitions) == 6
    assert not any("attention" in line or "incentives" in line for line in transitions)
    assert [line.startswith("Finally") for line in transitions] == [False] * 5 + [True]
    assert all(a != b for a, b in zip(transitions, transitions[1:], strict=False))


@pytest.mark.parametrize("concurrency", [1, 8])
def test_failed_line_stops_the_remaining_synthesis(tmp_path, concurrency):
    finished: list[str] = []

    async def synthesize(text: str, voice: str, output_path: str | Path) -> None:
        if text == "0":
            raise RuntimeError("boom")
        await asyncio.sleep(0.05)
        finished.append(text)

    async def scenario() -> None:
        dialogue = [{"speaker": "A", "text": str(index)} for index in range(30)]
        with pytest.raises(AudioGenerationError):
            await synthesize_dialogue(
                dialogue,
                tmp_path / "out.mp3",
                synthesize_func=synthesize,
                concurrency=concurrency,
            )
        await asyncio.sleep(0.2)

    asyncio.run(scenario())

    assert finished == []


@pytest.mark.parametrize(
    ("provider", "voice"), [("kokoro", "am_adam"), ("edge", "en-US-GuyNeural")]
)
def test_room_video_draws_a_slide_and_picks_the_provider_voice(
    tmp_path, monkeypatch, provider, voice
):
    from PIL import Image

    observed: dict[str, object] = {}

    async def fake_synthesize(text, *, voice, output_path):
        observed["voice"] = voice
        Path(output_path).write_bytes(b"audio")

    class FakeProcess:
        returncode = 0

        async def communicate(self):
            return b"", b""

    async def fake_exec(*cmd, **_kwargs):
        observed["image"] = cmd[cmd.index("-i") + 1]
        Path(cmd[-1]).write_bytes(b"video")
        return FakeProcess()

    monkeypatch.setenv("ROOM_VIDEO_PROVIDER", "slidecast")
    monkeypatch.delenv("AUDIO_VOICE_A", raising=False)
    monkeypatch.delenv("KOKORO_VOICE_A", raising=False)
    monkeypatch.setattr(video_gen, "resolve_tts_provider", lambda: provider)
    monkeypatch.setattr(video_gen, "synthesize_line", fake_synthesize)
    monkeypatch.setattr(video_gen.shutil, "which", lambda _name: "ffmpeg")
    monkeypatch.setattr(video_gen.asyncio, "create_subprocess_exec", fake_exec)

    result = asyncio.run(video_gen.generate_room_video(1, 0, ROOM, tmp_path))

    assert result["status"] == "ready"
    assert observed["voice"] == voice
    with Image.open(observed["image"]) as slide:
        assert slide.size == (1280, 720)


def test_presentation_cover_uses_the_document_heading():
    from io import BytesIO

    from pptx import Presentation
    from services.artifact_export import render_artifact

    markdown = "# Wayfinding\n\n## Summary\nUse landmarks.\n"
    deck = Presentation(BytesIO(render_artifact(markdown, "briefing", "pptx").payload))
    slides = [[shape.text_frame.text for shape in slide.shapes] for slide in deck.slides]
    assert slides[0][0] == "Wayfinding"
    assert "Summary" in slides[1]
    assert len(slides) == 2
