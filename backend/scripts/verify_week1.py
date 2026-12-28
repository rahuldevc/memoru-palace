"""Run the Week 1 parse -> chunk -> embed -> Chroma smoke test.

Usage (from backend/):
    python scripts/verify_week1.py ../sample.pdf --vault-id 1 --query "What is ...?"
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from services.chunker import chunk_documents  # noqa: E402
from services.embedder import get_embedder  # noqa: E402
from services.logging_config import configure_logging  # noqa: E402
from services.parser import parse_document  # noqa: E402
from services.vector_store import get_vector_store  # noqa: E402

configure_logging()
logger = logging.getLogger("verification.week1")


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify the Memory Palace Week 1 pipeline")
    parser.add_argument("file", type=Path, help="PDF, DOCX, MD, or TXT document")
    parser.add_argument("--vault-id", default="1", help="Chroma vault ID (default: 1)")
    parser.add_argument("--query", help="Optional semantic query")
    parser.add_argument(
        "--document-id",
        type=int,
        default=1,
        help="Durable source id stamped onto every chunk (default: 1)",
    )
    args = parser.parse_args()
    logger.info("week1_verification_started filename=%s vault_id=%s", args.file.name, args.vault_id)

    print(f"1/4 Parsing {args.file} ...")
    units = parse_document(args.file)
    print(f"    Parsed {len(units)} source unit(s)")

    print("2/4 Chunking with SentenceSplitter(512, overlap=50) ...")
    chunks = chunk_documents(units, vault_id=args.vault_id, document_id=args.document_id)
    if not chunks:
        raise SystemExit("No non-empty chunks were produced")
    print(f"    Produced {len(chunks)} chunk(s)")

    print("3/4 Embedding with all-MiniLM-L6-v2 and upserting to Chroma ...")
    embedder = get_embedder()
    embedded = embedder.embed_chunks(chunks)
    store = get_vector_store()
    inserted = store.upsert(args.vault_id, embedded)
    print(f"    Upserted {inserted} chunk(s); collection count={store.count(args.vault_id)}")

    query = args.query or chunks[0]["text"][:300]
    print(f"4/4 Querying: {query!r}")
    matches = store.query(args.vault_id, embedder.embed_query(query), n_results=5)
    if not matches:
        raise SystemExit("No query matches returned")

    required = {"filename", "page_num", "chunk_id", "vault_id", "document_id"}
    for match in matches:
        missing = required.difference(match["metadata"])
        if missing:
            raise AssertionError(f"Metadata died in the pipeline: missing {sorted(missing)}")

    logger.info(
        "week1_verification_complete filename=%s units=%s chunks=%s matches=%s",
        args.file.name,
        len(units),
        len(chunks),
        len(matches),
    )
    print(json.dumps(matches, indent=2, ensure_ascii=False))
    print("\nWEEK 1 PIPELINE VERIFIED: citation metadata survived end-to-end.")


if __name__ == "__main__":
    main()
