"""Focused tests for parser format handling and PDF OCR fallback."""

from __future__ import annotations

import services.parser as parser_service
from docx import Document


class FakePage:
    number = 0

    def __init__(self, text: str) -> None:
        self.text = text

    def get_text(self, _format: str) -> str:
        return self.text


class FakePDF:
    def __init__(self, pages: list[FakePage]) -> None:
        self.pages = pages
        self.closed = False

    def __iter__(self):
        return iter(self.pages)

    def close(self) -> None:
        self.closed = True


def test_pdf_uses_ocr_when_page_has_fewer_than_50_characters(tmp_path, monkeypatch):
    pdf_path = tmp_path / "scan.pdf"
    pdf_path.write_bytes(b"fake pdf for mocked fitz")
    fake_pdf = FakePDF([FakePage("short")])

    monkeypatch.setattr(parser_service.fitz, "open", lambda _path: fake_pdf)
    monkeypatch.setattr(
        parser_service,
        "ocr_pdf_page",
        lambda _page: "Text recovered from the scanned PDF page.",
    )

    units = parser_service.parse_document(pdf_path)

    assert units == [
        {
            "source_file": "scan.pdf",
            "page_num": 1,
            "raw_text": "Text recovered from the scanned PDF page.",
            "doc_type": "pdf",
        }
    ]
    assert fake_pdf.closed is True


def test_docx_preserves_heading_structure(tmp_path):
    path = tmp_path / "lecture.docx"
    document = Document()
    document.add_heading("Dynamic Programming", level=1)
    document.add_paragraph("Dynamic programming reuses overlapping subproblems.")
    document.save(path)

    units = parser_service.parse_document(path)

    assert units[0]["doc_type"] == "docx"
    assert "# Dynamic Programming" in units[0]["raw_text"]
    assert "overlapping subproblems" in units[0]["raw_text"]
