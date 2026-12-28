"""Week 2 tests for BM25/vector fusion."""

from __future__ import annotations

import pytest
from services.retriever import HybridRetriever


class FakeEmbedder:
    def embed_query(self, query: str) -> list[float]:
        assert query
        return [0.1, 0.2, 0.3]


class FakeVectorStore:
    chunks = [
        {
            "id": "quick",
            "text": "Quicksort selects a pivot and partitions the array.",
            "metadata": {
                "filename": "algorithms.pdf",
                "page_num": 8,
                "chunk_id": "quick",
                "vault_id": 3,
            },
        },
        {
            "id": "plant",
            "text": "Photosynthesis converts light energy into chemical energy.",
            "metadata": {
                "filename": "biology.pdf",
                "page_num": 2,
                "chunk_id": "plant",
                "vault_id": 3,
            },
        },
        {
            "id": "sql",
            "text": "A database index can improve query lookup performance.",
            "metadata": {
                "filename": "databases.pdf",
                "page_num": 12,
                "chunk_id": "sql",
                "vault_id": 3,
            },
        },
    ]

    def get_all_chunks(self, vault_id):
        assert vault_id == 3
        return self.chunks

    def count(self, vault_id):
        assert vault_id == 3
        return len(self.chunks)

    def generation(self, vault_id):
        assert vault_id == 3
        return 1

    def query(self, vault_id, query_embedding, *, n_results):
        assert vault_id == 3
        assert query_embedding == [0.1, 0.2, 0.3]
        assert n_results == 3
        return [
            {"id": "plant", "vector_similarity": 0.90},
            {"id": "quick", "vector_similarity": 0.80},
            {"id": "sql", "vector_similarity": 0.20},
        ]


def test_hybrid_retrieval_fuses_keyword_and_vector_scores():
    retriever = HybridRetriever(embedder=FakeEmbedder(), vector_store=FakeVectorStore())

    results = retriever.retrieve(3, "quicksort pivot", top_k=2)

    assert [result["id"] for result in results] == ["quick", "plant"]
    assert results[0]["bm25_norm"] == pytest.approx(1.0)
    assert results[0]["final_score"] == pytest.approx(0.4 * 1.0 + 0.6 * 0.8)
    assert results[0]["metadata"]["filename"] == "algorithms.pdf"
    assert results[0]["metadata"]["page_num"] == 8


def test_empty_vault_returns_no_results():
    store = FakeVectorStore()
    store.chunks = []
    retriever = HybridRetriever(embedder=FakeEmbedder(), vector_store=store)

    assert retriever.retrieve(3, "anything") == []
