"""Low-cost deduplication helpers for OCR/transcription/embedding work."""

from __future__ import annotations

from db.database import (
    create_document,
    create_vault,
    find_duplicate_document_by_content_hash,
    find_duplicate_document_by_source_url,
    init_db,
    update_document_content_hash,
    update_document_status,
)


def test_ready_document_hash_cache_is_scoped_to_a_vault(tmp_path):
    database_path = tmp_path / "cache.db"
    init_db(database_path)
    first_vault = create_vault("First", database_path)
    second_vault = create_vault("Second", database_path)
    document = create_document(first_vault["id"], "notes.pdf", database_path=database_path)
    update_document_content_hash(document["id"], "same-content", database_path)
    update_document_status(document["id"], "ready", database_path=database_path)

    cached = find_duplicate_document_by_content_hash(
        first_vault["id"], "same-content", database_path=database_path
    )
    assert cached and cached["id"] == document["id"]
    assert (
        find_duplicate_document_by_content_hash(
            second_vault["id"], "same-content", database_path=database_path
        )
        is None
    )
    assert (
        find_duplicate_document_by_content_hash(
            first_vault["id"],
            "same-content",
            exclude_document_id=document["id"],
            database_path=database_path,
        )
        is None
    )


def test_ready_youtube_url_cache_avoids_repeat_transcription(tmp_path):
    database_path = tmp_path / "cache.db"
    init_db(database_path)
    vault = create_vault("Video cache", database_path)
    url = "https://www.youtube.com/watch?v=demo123"
    document = create_document(
        vault["id"],
        "A video",
        source_type="youtube",
        source_url=url,
        database_path=database_path,
    )
    update_document_status(document["id"], "ready", database_path=database_path)

    cached = find_duplicate_document_by_source_url(vault["id"], url, database_path=database_path)
    assert cached and cached["id"] == document["id"]
