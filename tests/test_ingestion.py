"""Week 1 tests for parse -> chunk -> embed -> store metadata integrity."""

from __future__ import annotations

from db.database import (
    add_message,
    create_artifact,
    create_chat_session,
    create_document,
    create_vault,
    delete_document,
    init_db,
    list_artifacts,
    list_chat_sessions,
    list_documents,
    list_messages,
    list_vaults,
    rename_vault,
)
from services.chunker import DocumentChunker
from services.embedder import Embedder
from services.parser import parse_document
from services.vector_store import VectorStore


class FakeSplitter:
    def split_text(self, text: str) -> list[str]:
        return [part.strip() for part in text.split("|") if part.strip()]


class FakeEmbeddingModel:
    def encode(self, texts, **_kwargs):
        # Deterministic, dependency-free vectors. Their dimension is irrelevant to
        # this metadata integrity test as long as one collection uses one size.
        return [[1.0, float(len(text) % 5), 0.5] for text in texts]


def test_sqlite_initializes_week_one_tables(tmp_path):
    database_path = tmp_path / "memory_palace.db"
    init_db(database_path)
    created = create_vault("Algorithms", database_path)

    assert created["name"] == "Algorithms"
    assert list_vaults(database_path)[0]["id"] == created["id"]
    renamed = rename_vault(created["id"], "Advanced Algorithms", database_path)
    assert renamed["name"] == "Advanced Algorithms"

    document = create_document(
        created["id"],
        "lecture",
        source_type="youtube",
        source_url="https://youtu.be/example",
        database_path=database_path,
    )
    listed_document = list_documents(created["id"], database_path)[0]
    assert listed_document["source_type"] == "youtube"
    assert listed_document["created_at"] is not None
    assert delete_document(document["id"], database_path) is True

    artifact = create_artifact(
        created["id"],
        "study_guide",
        "# Guide\n\nA cited fact. [notes.pdf, p.1]",
        database_path,
    )
    assert list_artifacts(created["id"], database_path)[0]["id"] == artifact["id"]

    session = create_chat_session(created["id"], database_path)
    add_message(session["id"], "user", "What is binary search?", database_path=database_path)
    add_message(
        session["id"],
        "assistant",
        "It halves the interval. [notes.pdf, p.2]",
        citations=[{"filename": "notes.pdf", "page_num": 2, "chunk_text": "evidence"}],
        database_path=database_path,
    )
    messages = list_messages(session["id"], database_path)
    assert [message["role"] for message in messages] == ["user", "assistant"]
    assert messages[1]["citations"][0]["page_num"] == 2
    assert messages[1]["grounded"] is True
    sessions = list_chat_sessions(created["id"], database_path)
    assert sessions[0]["title"] == "What is binary search?"
    assert sessions[0]["message_count"] == 2


def test_metadata_survives_complete_ingestion_pipeline(tmp_path):
    source = tmp_path / "notes.txt"
    source.write_text(
        "A binary search repeatedly halves the search interval. | "
        "Its logarithmic time complexity is O(log n).",
        encoding="utf-8",
    )

    parsed = parse_document(source)
    assert parsed[0]["source_file"] == "notes.txt"
    assert parsed[0]["page_num"] == 1

    chunks = DocumentChunker(splitter=FakeSplitter()).chunk(parsed, vault_id=7, document_id=3)
    assert len(chunks) == 2

    required = {"filename", "page_num", "chunk_id", "vault_id", "document_id"}
    assert required.issubset(chunks[0]["metadata"])

    embedder = Embedder(model=FakeEmbeddingModel())
    embedded = embedder.embed_chunks(chunks)
    assert embedded[0]["metadata"] == chunks[0]["metadata"]

    store = VectorStore(tmp_path / "chroma")
    assert store.upsert(7, embedded) == 2
    assert store.count(7) == 2

    source_chunks = store.get_chunks_by_document_id(7, 3)
    assert len(source_chunks) == 2
    assert all(chunk["metadata"]["filename"] == "notes.txt" for chunk in source_chunks)

    matches = store.query(7, [1.0, 1.0, 0.5], n_results=2)
    assert len(matches) == 2
    for match in matches:
        assert required.issubset(match["metadata"])
        assert match["metadata"]["filename"] == "notes.txt"
        assert match["metadata"]["page_num"] == 1
        assert match["metadata"]["vault_id"] == 7
        assert match["metadata"]["document_id"] == 3

    # A same-named document in the same vault must survive its neighbour's delete.
    other = DocumentChunker(splitter=FakeSplitter()).chunk(parsed, vault_id=7, document_id=4)
    store.upsert(7, embedder.embed_chunks(other))
    assert store.count(7) == 4

    assert store.delete_by_document_id(7, 3) == 2
    assert store.count(7) == 2
    assert all(chunk["metadata"]["document_id"] == 4 for chunk in store.get_all_chunks(7))

    assert store.delete_by_document_id(7, 4) == 2
    assert store.count(7) == 0
