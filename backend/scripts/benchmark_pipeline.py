"""Benchmark local ingestion and retrieval stages against Week 11 targets."""

from __future__ import annotations

import json
import logging
import statistics
import sys
import tempfile
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPOSITORY_DIR = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from services.chunker import chunk_documents  # noqa: E402
from services.embedder import get_embedder  # noqa: E402
from services.logging_config import configure_logging  # noqa: E402
from services.parser import parse_document  # noqa: E402
from services.retriever import HybridRetriever  # noqa: E402
from services.vector_store import VectorStore  # noqa: E402

configure_logging()
logger = logging.getLogger("benchmark")


def elapsed_ms(function, *args, **kwargs):
    started = time.perf_counter()
    result = function(*args, **kwargs)
    return result, (time.perf_counter() - started) * 1000


def main() -> None:
    logger.info("benchmark_started")
    sources = REPOSITORY_DIR / "tests" / "fixtures" / "eval_sources"
    parsed = []
    parse_times = []
    for path in sorted(sources.glob("*.md")):
        units, duration = elapsed_ms(parse_document, path)
        parsed.extend(units)
        parse_times.append(duration)

    chunks, chunk_ms = elapsed_ms(chunk_documents, parsed, vault_id="benchmark", document_id=1)
    embedder, model_load_ms = elapsed_ms(get_embedder)
    embedded, embedding_ms = elapsed_ms(embedder.embed_chunks, chunks)

    with tempfile.TemporaryDirectory(
        # Chroma keeps its files open, which Windows refuses to delete.
        prefix="memory-palace-benchmark-",
        ignore_cleanup_errors=True,
    ) as directory:
        store = VectorStore(directory)
        _count, upsert_ms = elapsed_ms(store.upsert, "benchmark", embedded)
        retriever = HybridRetriever(embedder=embedder, vector_store=store)
        query_times = []
        for question in [
            "What does ACID stand for?",
            "What queue does breadth-first search use?",
            "How are hybrid retrieval scores weighted?",
        ]:
            _results, duration = elapsed_ms(
                retriever.retrieve,
                "benchmark",
                question,
                top_k=12,
            )
            query_times.append(duration)

    report = {
        "source_units": len(parsed),
        "chunks": len(chunks),
        "model_load_ms": round(model_load_ms, 2),
        "parse_total_ms": round(sum(parse_times), 2),
        "chunk_ms": round(chunk_ms, 2),
        "embedding_ms": round(embedding_ms, 2),
        "upsert_ms": round(upsert_ms, 2),
        "retrieval_mean_ms": round(statistics.mean(query_times), 2),
        "targets": {
            "embedding_under_2000ms_for_100_chunks": embedding_ms < 2000
            if len(chunks) <= 100
            else None,
            "retrieval_under_500ms": statistics.mean(query_times) < 500,
        },
    }
    logger.info("benchmark_complete report=%s", json.dumps(report))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
