"""Regression tests for parsing, chunking and vector-store fixes."""

from __future__ import annotations

import docx
import fitz
import pytest
from services import parser
from services.chunker import chunk_documents
from services.ocr import OCRError
from services.vector_store import VectorStore


def _unit(text: str) -> dict:
    return {"source_file": "a.txt", "page_num": 1, "raw_text": text, "doc_type": "text"}


def _record(number: int, **metadata) -> dict:
    return {
        "text": f"chunk {number}",
        "embedding": [1.0, float(number % 7)],
        "metadata": {
            "filename": "a.txt",
            "page_num": 1,
            "chunk_id": f"id-{number}",
            "vault_id": 1,
            "document_id": 5,
            **metadata,
        },
    }


@pytest.mark.parametrize(
    "text",
    [
        " ".join(f"Sentence {i} explains how recall improves." for i in range(200)),
        '{"id":1,"ok":true,"url":"http://x.io/?q=1&r=2"},' * 100,
    ],
)
def test_default_chunks_stay_under_the_embedding_limit(text):
    chunks = chunk_documents([_unit(text)], vault_id=1, document_id=1)

    assert len(chunks) > 1
    for chunk in chunks:
        # A lower bound on MiniLM word pieces; 200 leaves room below its 256.
        assert len(chunk["text"].split()) <= 200
        assert sum(not c.isalnum() and not c.isspace() for c in chunk["text"]) <= 200
    assert [c["metadata"]["chunk_index"] for c in chunks] == list(range(len(chunks)))


def test_document_chunks_are_returned_in_source_order(tmp_path):
    store = VectorStore(tmp_path)
    store.upsert(
        1,
        [
            _record(1, chunk_id="c", chunk_index=0),
            _record(2, chunk_id="a", chunk_index=1),
            _record(3, chunk_id="b", chunk_index=2),
        ],
    )

    assert [c["id"] for c in store.get_chunks_by_document_id(1, 5)] == ["c", "a", "b"]


def test_more_chunks_than_one_chroma_batch_can_be_stored_and_deleted(tmp_path):
    store = VectorStore(tmp_path)
    total = store.client.max_batch_size + 100

    assert store.upsert(1, [_record(i) for i in range(total)]) == total
    assert store.count(1) == total
    assert store.delete_by_document_id(1, 5) == total
    assert store.count(1) == 0


def test_a_failed_later_batch_leaves_nothing_behind(tmp_path, monkeypatch):
    store = VectorStore(tmp_path)
    collection = store.get_collection(1)
    original = type(collection).upsert
    calls = []

    def flaky(self, **kwargs):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("disk full")
        original(self, **kwargs)

    monkeypatch.setattr(type(collection), "upsert", flaky)

    with pytest.raises(RuntimeError):
        store.upsert(1, [_record(i) for i in range(store.client.max_batch_size + 1)])
    assert store.count(1) == 0


@pytest.mark.parametrize(
    "data",
    [
        "The café’s budget\r\nrose".encode("utf-16"),
        "The café’s budget\r\nrose".encode("cp1252"),
        "The café’s budget\r\nrose".encode("utf-8-sig"),
    ],
)
def test_text_files_in_common_windows_encodings_are_readable(tmp_path, data):
    path = tmp_path / "a.txt"
    path.write_bytes(data)

    assert parser.parse_document(path)[0]["raw_text"] == "The café’s budget\nrose"


def test_a_stray_bad_byte_does_not_garble_a_utf8_file(tmp_path):
    path = tmp_path / "a.txt"
    path.write_bytes("café ".encode() + b"\xff end")

    assert parser.parse_document(path)[0]["raw_text"] == "café \ufffd end"


@pytest.mark.parametrize("separator", ["\n", " ", ""])
def test_text_without_blank_lines_is_still_split_into_pages(tmp_path, separator):
    path = tmp_path / "log.txt"
    lines = [f"entry{i:04d}." for i in range(1000)]
    path.write_text(separator.join(lines), encoding="utf-8")

    units = parser.parse_document(path)

    assert len(units) > 1
    assert all(len(unit["raw_text"]) <= parser.PAGE_CHAR_TARGET for unit in units)
    joined = "".join(unit["raw_text"] for unit in units)
    assert "".join(joined.split()) == "".join(lines)


def test_docx_tables_stay_in_document_order(tmp_path):
    path = tmp_path / "report.docx"
    document = docx.Document()
    document.add_heading("Budget", level=1)
    document.add_table(rows=1, cols=2).cell(0, 0).text = "Travel"
    document.add_paragraph("Closing remarks.")
    document.save(path)

    text = parser.parse_document(path)[0]["raw_text"]

    assert text.index("# Budget") < text.index("Travel") < text.index("Closing remarks.")


def test_fully_scanned_pdf_reports_why_ocr_failed(tmp_path, monkeypatch):
    path = tmp_path / "scan.pdf"
    document = fitz.open()
    document.new_page()
    document.save(path)
    document.close()

    def fail(_page):
        raise OCRError("Tesseract is not installed")

    monkeypatch.setattr(parser, "ocr_pdf_page", fail)

    with pytest.raises(OCRError, match="Tesseract is not installed"):
        parser.parse_document(path)
