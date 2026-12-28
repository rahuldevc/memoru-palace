"""Regression checks for downloadable artifact renderers."""

from __future__ import annotations

from io import BytesIO
from zipfile import ZipFile

from services.artifact_export import render_artifact, render_plain_text

SAMPLE = """# Study Guide

## Core concept

- Hybrid retrieval combines lexical and semantic evidence. [source.md, p.1]
- Citations preserve traceability. [source.md, p.2]
"""


def test_plain_text_export_keeps_readable_citations():
    text = render_plain_text(SAMPLE)

    assert "CORE CONCEPT" in text
    assert "[source.md, p.1]" in text
    assert "• Hybrid retrieval" in text


def test_all_artifact_download_formats_are_valid_containers():
    markdown = render_artifact(SAMPLE, "study_guide", "md")
    text = render_artifact(SAMPLE, "study_guide", "txt")
    pdf = render_artifact(SAMPLE, "study_guide", "pdf")
    word = render_artifact(SAMPLE, "study_guide", "docx")
    slides = render_artifact(SAMPLE, "study_guide", "pptx")

    assert markdown.extension == "md" and markdown.payload.startswith(b"# Study Guide")
    assert text.extension == "txt" and b"Hybrid retrieval" in text.payload
    assert pdf.extension == "pdf" and pdf.payload.startswith(b"%PDF")

    with ZipFile(BytesIO(word.payload)) as archive:
        assert "word/document.xml" in archive.namelist()
    with ZipFile(BytesIO(slides.payload)) as archive:
        assert "ppt/presentation.xml" in archive.namelist()
