"""Regression tests for the correctness issues found in the project audit.

Each test pins one behaviour that was previously wrong in a way that silently
produced bad data or bad answers rather than an error.
"""

from __future__ import annotations

import pytest
from db.database import (
    create_document,
    create_vault,
    delete_vault,
    get_vault,
    init_db,
    list_documents,
)
from models.schemas import AppSettingsUpdate
from routers.chat import SOURCE_ACCESS_PATTERN
from services.llm import redact_secrets
from services.parser import parse_document
from services.showcase import showcase_is_authoritative

# Source identity ------------------------------------------------------------

def test_pages_are_split_for_formats_without_intrinsic_pagination(tmp_path):
    """A long DOCX/MD/TXT must not collapse every citation onto page 1."""

    source = tmp_path / "handbook.md"
    paragraphs = [f"Paragraph {index} " + ("filler text " * 60) for index in range(12)]
    source.write_text("\n\n".join(paragraphs), encoding="utf-8")

    units = parse_document(source)

    assert len(units) > 1, "a long page-less document should produce several pages"
    assert [unit["page_num"] for unit in units] == list(range(1, len(units) + 1))
    assert all(unit["source_file"] == "handbook.md" for unit in units)
    assert all(unit["raw_text"].strip() for unit in units)


def test_docx_table_text_is_not_silently_dropped(tmp_path):
    docx = pytest.importorskip("docx")

    path = tmp_path / "report.docx"
    document = docx.Document()
    document.add_paragraph("Intro paragraph.")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Metric"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "Latency budget"
    table.cell(1, 1).text = "250ms"
    document.save(path)

    text = " ".join(unit["raw_text"] for unit in parse_document(path))

    assert "Latency budget" in text
    assert "250ms" in text


def test_ocr_failure_does_not_discard_the_readable_pages(tmp_path, monkeypatch):
    """Tesseract is optional, so one unreadable page must not fail the document."""

    fitz = pytest.importorskip("fitz")
    from services import ocr, parser

    def explode(*_args, **_kwargs):
        raise ocr.OCRError("Tesseract is not installed")

    monkeypatch.setattr(parser, "ocr_pdf_page", explode)

    path = tmp_path / "mixed.pdf"
    document = fitz.open()
    readable = document.new_page()
    readable.insert_text(
        (72, 96),
        "This page holds enough extractable text to skip the OCR fallback entirely.",
    )
    document.new_page()  # Blank: drops under the OCR threshold and raises.
    document.save(path)
    document.close()

    units = parse_document(path)

    assert len(units) == 2
    assert "extractable text" in units[0]["raw_text"]
    assert units[1]["raw_text"] == ""


def test_same_named_documents_stay_independent(tmp_path):
    """Two uploads sharing a filename must not delete or shadow each other."""

    from services.chunker import DocumentChunker
    from services.vector_store import VectorStore

    class OnePerCall:
        def split_text(self, text: str) -> list[str]:
            return [text]

    def units(text: str) -> list[dict]:
        return [
            {
                "source_file": "report.pdf",
                "page_num": 1,
                "raw_text": text,
                "doc_type": "pdf",
            }
        ]

    chunker = DocumentChunker(splitter=OnePerCall())
    first = chunker.chunk(units("Original revenue figures."), vault_id=1, document_id=10)
    second = chunker.chunk(units("A different quarter entirely."), vault_id=1, document_id=11)

    store = VectorStore(tmp_path / "chroma")
    for chunks in (first, second):
        store.upsert(
            1,
            [{**chunk, "embedding": [0.1, 0.2, 0.3]} for chunk in chunks],
        )
    assert store.count(1) == 2

    # Deleting one leaves the other fully intact and still readable.
    assert store.delete_by_document_id(1, 10) == 1
    assert store.count(1) == 1

    survivors = store.get_chunks_by_document_id(1, 11)
    assert len(survivors) == 1
    assert survivors[0]["text"] == "A different quarter entirely."
    assert store.get_chunks_by_document_id(1, 10) == []


def test_write_generation_changes_so_cached_indexes_refresh(tmp_path):
    from services.vector_store import VectorStore

    store = VectorStore(tmp_path / "chroma")
    before = store.generation(1)
    store.upsert(
        1,
        [
            {
                "text": "Indexed text.",
                "metadata": {
                    "filename": "a.md",
                    "page_num": 1,
                    "chunk_id": "c1",
                    "vault_id": 1,
                    "document_id": 5,
                },
                "embedding": [0.1, 0.2, 0.3],
            }
        ],
    )
    assert store.generation(1) != before


# Chat routing ---------------------------------------------------------------

@pytest.mark.parametrize(
    "query",
    [
        "Where does the document define consensus?",
        "How does the source describe the retrieval pipeline?",
        "Where in the document is the budget discussed?",
        "How do I find the optimal learning rate described in the document?",
        "Can I see the tradeoffs the document lists for hybrid retrieval?",
    ],
)
def test_content_questions_are_not_answered_with_workspace_help(query):
    assert not SOURCE_ACCESS_PATTERN.search(query)


@pytest.mark.parametrize(
    "query",
    [
        "Where can I find my documents?",
        "How do I open the original document?",
        "Can I download the source file?",
        "where are my source files?",
        "Where can I find and open the source?",
    ],
)
def test_navigation_questions_still_get_workspace_help(query):
    assert SOURCE_ACCESS_PATTERN.search(query)


# Showcase isolation ---------------------------------------------------------

def test_showcase_stops_short_circuiting_once_real_sources_arrive(tmp_path, monkeypatch):
    """Adding a real source must hand the vault back to the genuine pipeline."""

    database = tmp_path / "showcase.db"
    init_db(database)
    vault = create_vault("Royal Gallery Showcase", database)
    vault_id = int(vault["id"])
    create_document(vault_id, "Bundled.md", status="ready", source_type="showcase",
                    database_path=database)

    monkeypatch.setattr(
        "services.showcase.list_documents",
        lambda target: list_documents(target, database),
    )
    assert showcase_is_authoritative(vault_id) is True

    create_document(vault_id, "My Real Notes.pdf", status="ready", source_type="pdf",
                    database_path=database)
    assert showcase_is_authoritative(vault_id) is False


# Settings hardening ---------------------------------------------------------

@pytest.mark.parametrize("origins", ["*", "http://localhost:3000,null", "null"])
def test_settings_cannot_widen_cors_to_every_origin(origins):
    with pytest.raises(ValueError):
        AppSettingsUpdate(cors_origins=origins)


def test_settings_still_accept_concrete_origins():
    payload = AppSettingsUpdate(cors_origins="http://localhost:3000,http://127.0.0.1:5500")
    assert payload.cors_origins == "http://localhost:3000,http://127.0.0.1:5500"


# Credential hygiene ---------------------------------------------------------

def test_provider_errors_do_not_carry_api_keys_to_the_browser():
    message = (
        "404 GET https://generativelanguage.googleapis.com/v1beta/models/x"
        "?key=AIzaSyD1234567890abcdefghij: model not found"
    )
    redacted = redact_secrets(message)

    assert "AIzaSyD1234567890abcdefghij" not in redacted
    assert "[REDACTED]" in redacted
    assert "model not found" in redacted


# Vault lifecycle ------------------------------------------------------------

def test_vault_delete_cascades_its_documents(tmp_path):
    database = tmp_path / "vaults.db"
    init_db(database)
    vault = create_vault("Disposable", database)
    vault_id = int(vault["id"])
    create_document(vault_id, "notes.md", database_path=database)

    assert delete_vault(vault_id, database) is True
    assert get_vault(vault_id, database) is None
    assert list_documents(vault_id, database) == []
    assert delete_vault(vault_id, database) is False
