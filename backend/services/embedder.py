"""Singleton wrapper around the local MiniLM embedding model."""

from __future__ import annotations

import threading
from collections.abc import Iterable
from typing import Any

from sentence_transformers import SentenceTransformer

from services.torch_device import clear_torch_cache, resolve_torch_device

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
EMBEDDING_DIMENSION = 384
DEFAULT_BATCH_SIZE = 32
REQUIRED_METADATA = {"filename", "page_num", "chunk_id", "vault_id"}


class Embedder:
    def __init__(
        self,
        model_name: str = MODEL_NAME,
        *,
        batch_size: int = DEFAULT_BATCH_SIZE,
        model: Any | None = None,
    ) -> None:
        self.device = resolve_torch_device()
        self.model_name = model_name
        self.batch_size = batch_size if self.device == "cpu" else max(batch_size, 64)
        self.model = model or SentenceTransformer(model_name, device=self.device)
        self._encode_lock = threading.RLock()

    def embed_chunks(self, chunks: Iterable[dict]) -> list[dict]:
        """Batch-embed chunks without mutating or dropping their metadata."""

        records = list(chunks)
        if not records:
            return []

        for record in records:
            self._validate_chunk(record)

        texts = [str(record["text"]) for record in records]
        with self._encode_lock:
            vectors = self.model.encode(
                texts,
                batch_size=self.batch_size,
                show_progress_bar=False,
                convert_to_numpy=True,
                normalize_embeddings=True,
            )
        if len(texts) > 64 and self.device in {"cuda", "mps"}:
            clear_torch_cache()

        embedded: list[dict] = []
        for record, vector in zip(records, vectors, strict=True):
            embedding = vector.tolist() if hasattr(vector, "tolist") else list(vector)
            embedded.append(
                {
                    "embedding": embedding,
                    "metadata": dict(record["metadata"]),
                    "text": record["text"],
                }
            )
        return embedded

    def embed_query(self, query: str) -> list[float]:
        cleaned_query = query.strip()
        if not cleaned_query:
            raise ValueError("Query cannot be empty")

        with self._encode_lock:
            vector = self.model.encode(
                [cleaned_query],
                batch_size=1,
                show_progress_bar=False,
                convert_to_numpy=True,
                normalize_embeddings=True,
            )[0]
        return vector.tolist() if hasattr(vector, "tolist") else list(vector)

    @staticmethod
    def _validate_chunk(record: dict) -> None:
        if not str(record.get("text", "")).strip():
            raise ValueError("Cannot embed an empty chunk")
        metadata = record.get("metadata")
        if not isinstance(metadata, dict):
            raise ValueError("Chunk metadata must be a dictionary")
        missing = REQUIRED_METADATA.difference(metadata)
        if missing:
            raise ValueError(f"Chunk metadata is missing fields: {sorted(missing)}")


_embedder: Embedder | None = None
_embedder_lock = threading.Lock()


def get_embedder() -> Embedder:
    """Return the process-wide embedding model, loading it exactly once."""

    global _embedder
    if _embedder is None:
        with _embedder_lock:
            if _embedder is None:
                _embedder = Embedder()
    return _embedder
