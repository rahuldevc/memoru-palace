"""Hybrid BM25 + semantic retrieval with deterministic score fusion."""

from __future__ import annotations

import logging
import re
import threading
from typing import Any

from rank_bm25 import BM25Okapi

from services.embedder import Embedder, get_embedder
from services.vector_store import VectorStore, get_vector_store

BM25_WEIGHT = 0.4
VECTOR_WEIGHT = 0.6
TOKEN_PATTERN = re.compile(r"\b\w+\b", flags=re.UNICODE)
logger = logging.getLogger(__name__)


class _Bm25Index:
    """A vault's tokenized corpus and BM25 model, valid for one write generation."""

    __slots__ = ("chunks", "bm25", "generation", "count")

    def __init__(self, chunks: list[dict[str, Any]], generation: int, count: int) -> None:
        self.chunks = chunks
        self.bm25 = BM25Okapi([_tokenize(chunk["text"]) or ["__empty__"] for chunk in chunks])
        self.generation = generation
        self.count = count


class HybridRetriever:
    """Fuse a cached BM25 index with Chroma vector scores."""

    def __init__(self, *, embedder: Embedder, vector_store: VectorStore) -> None:
        self.embedder = embedder
        self.vector_store = vector_store
        # Rebuilding the index meant pulling every chunk out of Chroma and
        # re-tokenizing the whole corpus on each message, so chat latency grew
        # linearly with vault size. Cache it and rebuild only after a write.
        self._indexes: dict[str, _Bm25Index] = {}
        self._index_lock = threading.Lock()

    def _index(self, vault_id: int | str) -> _Bm25Index | None:
        key = str(vault_id)
        generation = self.vector_store.generation(vault_id)
        count = self.vector_store.count(vault_id)
        cached = self._indexes.get(key)
        if cached is not None and cached.generation == generation and cached.count == count:
            return cached
        if count == 0:
            self._indexes.pop(key, None)
            return None

        with self._index_lock:
            cached = self._indexes.get(key)
            if cached is not None and cached.generation == generation and cached.count == count:
                return cached
            chunks = self.vector_store.get_all_chunks(vault_id)
            if not chunks:
                self._indexes.pop(key, None)
                return None
            index = _Bm25Index(chunks, generation, count)
            self._indexes[key] = index
            logger.info(
                "bm25_index_built vault_id=%s chunks=%s generation=%s",
                vault_id,
                len(chunks),
                generation,
            )
            return index

    def invalidate(self, vault_id: int | str | None = None) -> None:
        """Drop cached indexes; used by tests and after out-of-band vault changes."""

        with self._index_lock:
            if vault_id is None:
                self._indexes.clear()
            else:
                self._indexes.pop(str(vault_id), None)

    def retrieve(
        self,
        vault_id: int | str,
        query: str,
        *,
        top_k: int = 5,
    ) -> list[dict[str, Any]]:
        cleaned_query = query.strip()
        if not cleaned_query:
            raise ValueError("Query cannot be empty")
        if top_k < 1:
            raise ValueError("top_k must be at least 1")

        index = self._index(vault_id)
        if index is None:
            logger.info("retrieval_empty vault_id=%s top_k=%s", vault_id, top_k)
            return []

        chunks = index.chunks
        raw_bm25_scores = [
            float(score) for score in index.bm25.get_scores(_tokenize(cleaned_query))
        ]
        normalized_bm25 = _normalize_bm25(raw_bm25_scores)

        query_embedding = self.embedder.embed_query(cleaned_query)
        vector_matches = self.vector_store.query(
            vault_id,
            query_embedding,
            n_results=len(chunks),
        )
        vector_by_id = {
            match["id"]: _clip_similarity(float(match["vector_similarity"]))
            for match in vector_matches
        }

        fused: list[dict[str, Any]] = []
        for chunk, bm25_raw, bm25_norm in zip(
            chunks, raw_bm25_scores, normalized_bm25, strict=True
        ):
            vector_similarity = vector_by_id.get(chunk["id"], 0.0)
            final_score = BM25_WEIGHT * bm25_norm + VECTOR_WEIGHT * vector_similarity
            fused.append(
                {
                    "id": chunk["id"],
                    "text": chunk["text"],
                    "metadata": dict(chunk["metadata"]),
                    "bm25_score": bm25_raw,
                    "bm25_norm": bm25_norm,
                    "vector_similarity": vector_similarity,
                    "final_score": final_score,
                }
            )

        fused.sort(key=lambda item: (-item["final_score"], str(item["id"])))
        results = fused[: min(top_k, len(fused))]
        logger.info(
            "retrieval_complete vault_id=%s corpus=%s results=%s top_score=%.4f",
            vault_id,
            len(chunks),
            len(results),
            results[0]["final_score"] if results else 0.0,
        )
        return results


def _tokenize(text: str) -> list[str]:
    return TOKEN_PATTERN.findall(text.lower())


def _normalize_bm25(scores: list[float]) -> list[float]:
    if not scores:
        return []
    lowest = min(scores)
    highest = max(scores)
    if highest == lowest:
        return [1.0 if highest > 0 else 0.0 for _ in scores]
    scale = highest - lowest
    return [(score - lowest) / scale for score in scores]


def _clip_similarity(value: float) -> float:
    # Chroma cosine similarity is 1 - cosine distance. Sentence-transformer
    # similarities are usually positive, but clipping keeps fusion in [0, 1].
    return max(0.0, min(1.0, value))


_retriever: HybridRetriever | None = None
_retriever_lock = threading.Lock()


def get_retriever() -> HybridRetriever:
    global _retriever
    if _retriever is None:
        with _retriever_lock:
            if _retriever is None:
                _retriever = HybridRetriever(
                    embedder=get_embedder(),
                    vector_store=get_vector_store(),
                )
    return _retriever
