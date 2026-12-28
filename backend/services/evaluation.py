"""Reusable data collection helpers for Week 10 RAG evaluation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from services.llm import GeminiService
from services.retriever import HybridRetriever

REQUIRED_EVAL_FIELDS = {"question", "ground_truth_answer", "source_doc", "source_page"}


def load_eval_dataset(path: str | Path) -> list[dict[str, Any]]:
    items = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(items, list) or not items:
        raise ValueError("Evaluation dataset must be a non-empty JSON list")
    for index, item in enumerate(items):
        if set(item) != REQUIRED_EVAL_FIELDS:
            raise ValueError(f"Evaluation item {index} has an invalid schema")
    return items


async def collect_ragas_rows(
    items: list[dict[str, Any]],
    *,
    vault_id: int | str,
    retriever: HybridRetriever,
    llm: GeminiService,
    top_k: int = 12,
) -> tuple[dict[str, list], float]:
    """Retrieve contexts and generate answers in RAGAS Dataset format."""

    data: dict[str, list] = {
        "question": [],
        "answer": [],
        "contexts": [],
        "ground_truth": [],
    }
    source_hits = 0

    for item in items:
        chunks = retriever.retrieve(vault_id, item["question"], top_k=top_k)
        contexts = [chunk["text"] for chunk in chunks]
        if any(
            chunk["metadata"].get("filename") == item["source_doc"]
            and int(chunk["metadata"].get("page_num", 0)) == item["source_page"]
            for chunk in chunks
        ):
            source_hits += 1

        answer = await llm.answer(item["question"], chunks)
        data["question"].append(item["question"])
        data["answer"].append(answer)
        data["contexts"].append(contexts)
        data["ground_truth"].append(item["ground_truth_answer"])

    return data, source_hits / len(items)


def retrieval_hit_rate(
    items: list[dict[str, Any]],
    *,
    vault_id: int | str,
    retriever: HybridRetriever,
    top_k: int = 12,
) -> float:
    hits = 0
    for item in items:
        chunks = retriever.retrieve(vault_id, item["question"], top_k=top_k)
        if any(
            chunk["metadata"].get("filename") == item["source_doc"]
            and int(chunk["metadata"].get("page_num", 0)) == item["source_page"]
            for chunk in chunks
        ):
            hits += 1
    return hits / len(items)
