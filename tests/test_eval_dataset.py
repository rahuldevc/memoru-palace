"""Week 6 structural checks for the hand-written RAG evaluation dataset."""

from __future__ import annotations

import json
from pathlib import Path

DATASET_PATH = Path(__file__).with_name("eval_dataset.json")
SOURCE_DIR = Path(__file__).parent / "fixtures" / "eval_sources"
REQUIRED_FIELDS = {"question", "ground_truth_answer", "source_doc", "source_page"}


def test_eval_dataset_has_thirty_complete_unique_pairs():
    dataset = json.loads(DATASET_PATH.read_text(encoding="utf-8"))

    assert len(dataset) == 30
    assert len({item["question"] for item in dataset}) == 30
    for item in dataset:
        assert set(item) == REQUIRED_FIELDS
        assert item["question"].strip()
        assert item["ground_truth_answer"].strip()
        assert isinstance(item["source_page"], int) and item["source_page"] >= 1
        assert (SOURCE_DIR / item["source_doc"]).is_file()


def test_eval_dataset_covers_three_subject_documents_evenly():
    dataset = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    source_counts: dict[str, int] = {}
    for item in dataset:
        source_counts[item["source_doc"]] = source_counts.get(item["source_doc"], 0) + 1

    assert source_counts == {
        "algorithms.md": 10,
        "databases.md": 10,
        "rag_systems.md": 10,
    }
