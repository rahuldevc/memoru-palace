"""Create a deterministic demo vault from the bundled evaluation sources."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPOSITORY_DIR = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(REPOSITORY_DIR / ".env")

from db.database import (  # noqa: E402
    create_document,
    create_vault,
    delete_document,
    init_db,
    list_documents,
    list_vaults,
    update_document_status,
)
from services.chunker import chunk_documents  # noqa: E402
from services.embedder import get_embedder  # noqa: E402
from services.logging_config import configure_logging  # noqa: E402
from services.parser import parse_document  # noqa: E402
from services.vector_store import get_vector_store  # noqa: E402

configure_logging()
logger = logging.getLogger("demo.seed")
DEMO_VAULT_NAME = "Research Demo"


def main() -> None:
    logger.info("demo_seed_started")
    init_db()
    vault = next((item for item in list_vaults() if item["name"] == DEMO_VAULT_NAME), None)
    if vault is None:
        vault = create_vault(DEMO_VAULT_NAME)
        logger.info("demo_vault_created vault_id=%s", vault["id"])
    else:
        logger.info("demo_vault_reused vault_id=%s", vault["id"])
    embedder = get_embedder()
    store = get_vector_store()
    existing = set()
    unfinished = []
    for document in list_documents(vault["id"]):
        if document["status"] == "ready":
            existing.add(document["filename"])
        else:
            unfinished.append(document)
    source_dir = REPOSITORY_DIR / "tests" / "fixtures" / "eval_sources"
    for source_path in sorted(source_dir.glob("*.md")):
        if source_path.name in existing:
            print(f"skip {source_path.name}: already present")
            logger.info("demo_source_skipped filename=%s reason=already_present", source_path.name)
            continue
        # Replace what an interrupted or failed run left behind.
        for stale in unfinished:
            if stale["filename"] == source_path.name:
                store.delete_by_document_id(vault["id"], stale["id"])
                delete_document(stale["id"])
        document = create_document(
            vault["id"],
            source_path.name,
            status="processing",
            source_type="markdown",
        )
        try:
            units = parse_document(source_path)
            chunks = chunk_documents(units, vault_id=vault["id"], document_id=document["id"])
            store.upsert(vault["id"], embedder.embed_chunks(chunks))
            update_document_status(document["id"], "ready", page_count=len(units))
        except BaseException:
            update_document_status(document["id"], "error")
            raise
        print(f"added {source_path.name}: {len(chunks)} chunks")
        logger.info(
            "demo_source_added vault_id=%s filename=%s pages=%s chunks=%s",
            vault["id"],
            source_path.name,
            len(units),
            len(chunks),
        )

    logger.info(
        "demo_seed_complete vault_id=%s source_count=%s",
        vault["id"],
        len(list_documents(vault["id"])),
    )
    print(f"Demo vault ready: id={vault['id']} name={vault['name']!r}")
    print("Set DEMO_CACHE_ENABLED=true for API-failure-safe canned questions.")


if __name__ == "__main__":
    main()
