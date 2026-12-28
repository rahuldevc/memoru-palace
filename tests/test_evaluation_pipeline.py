"""Week 10 tests for RAGAS row collection and retrieval hit-rate reporting."""

from __future__ import annotations

import asyncio

from services.evaluation import collect_ragas_rows, retrieval_hit_rate

ITEMS = [
    {
        "question": "What does ACID stand for?",
        "ground_truth_answer": "Atomicity, consistency, isolation, and durability.",
        "source_doc": "databases.md",
        "source_page": 1,
    }
]


class FakeRetriever:
    def retrieve(self, vault_id, question, *, top_k):
        assert vault_id == "eval" and question and top_k == 12
        return [
            {
                "text": "ACID stands for atomicity, consistency, isolation, and durability.",
                "metadata": {"filename": "databases.md", "page_num": 1},
            }
        ]


class FakeLLM:
    async def answer(self, question, chunks):
        assert question and chunks
        return "ACID names four transaction properties. [databases.md, p.1]"


def test_ragas_rows_use_expected_dataset_columns_and_contexts():
    data, hit_rate = asyncio.run(
        collect_ragas_rows(
            ITEMS,
            vault_id="eval",
            retriever=FakeRetriever(),
            llm=FakeLLM(),
        )
    )

    assert set(data) == {"question", "answer", "contexts", "ground_truth"}
    assert data["contexts"][0][0].startswith("ACID stands")
    assert hit_rate == 1.0


def test_retrieval_hit_rate_detects_expected_source_page():
    assert retrieval_hit_rate(ITEMS, vault_id="eval", retriever=FakeRetriever()) == 1.0
