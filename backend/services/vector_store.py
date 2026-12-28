"""Persistent ChromaDB interface with one collection per vault."""

from __future__ import annotations

import threading
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import chromadb
from chromadb.config import Settings

from services.paths import configured_path

DEFAULT_CHROMA_DIR = configured_path("CHROMA_PERSIST_DIR", "backend/chroma_data")
REQUIRED_METADATA = {"filename", "page_num", "chunk_id", "vault_id", "document_id"}
CHROMA_SCALAR_TYPES = (str, int, float, bool)


class VectorStore:
    def __init__(self, persist_dir: str | Path = DEFAULT_CHROMA_DIR) -> None:
        self.persist_dir = Path(persist_dir)
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(
            path=str(self.persist_dir),
            settings=Settings(anonymized_telemetry=False),
        )
        self._write_lock = threading.RLock()
        # Bumped on every write so read-side caches (the BM25 index) can tell that a
        # vault changed without re-reading its whole corpus to compare it.
        self._generations: dict[str, int] = {}

    def generation(self, vault_id: int | str) -> int:
        """Return a counter that changes whenever this vault's chunks are written."""

        return self._generations.get(self.collection_name(vault_id), 0)

    def _bump(self, vault_id: int | str) -> None:
        name = self.collection_name(vault_id)
        self._generations[name] = self._generations.get(name, 0) + 1

    @staticmethod
    def collection_name(vault_id: int | str) -> str:
        raw_id = str(vault_id).strip()
        if not raw_id:
            raise ValueError("vault_id cannot be empty")
        # SQLite integer IDs and UUIDs already satisfy Chroma's naming rules.
        # Replace any unexpected character to keep the collection API robust.
        safe_id = "".join(char if char.isalnum() or char in "_-" else "_" for char in raw_id)
        return f"vault_{safe_id}"

    def get_collection(self, vault_id: int | str):
        return self.client.get_or_create_collection(
            name=self.collection_name(vault_id),
            metadata={"hnsw:space": "cosine"},
        )

    def upsert(self, vault_id: int | str, embedded_chunks: Iterable[dict]) -> int:
        records = list(embedded_chunks)
        if not records:
            return 0

        ids: list[str] = []
        embeddings: list[list[float]] = []
        documents: list[str] = []
        metadatas: list[dict] = []

        for record in records:
            metadata = dict(record.get("metadata") or {})
            missing = REQUIRED_METADATA.difference(metadata)
            if missing:
                raise ValueError(f"Chunk metadata is missing fields: {sorted(missing)}")
            if str(metadata["vault_id"]) != str(vault_id):
                raise ValueError(
                    f"Chunk {metadata['chunk_id']} belongs to vault "
                    f"{metadata['vault_id']}, not {vault_id}"
                )
            self._validate_chroma_metadata(metadata)

            text = str(record.get("text", ""))
            embedding = record.get("embedding")
            if not text.strip() or not embedding:
                raise ValueError("Every vector record needs non-empty text and an embedding")

            ids.append(str(metadata["chunk_id"]))
            embeddings.append(list(embedding))
            documents.append(text)
            metadatas.append(metadata)

        with self._write_lock:
            collection = self.get_collection(vault_id)
            # Chroma rejects a single call larger than this.
            batch_size = self.client.max_batch_size
            written = 0
            try:
                for start in range(0, len(ids), batch_size):
                    end = start + batch_size
                    collection.upsert(
                        ids=ids[start:end],
                        embeddings=embeddings[start:end],
                        documents=documents[start:end],
                        metadatas=metadatas[start:end],
                    )
                    written = len(ids[:end])
            except Exception:
                # Leave no partial document searchable.
                if written:
                    self._delete_ids(collection, ids[:written])
                raise
            finally:
                self._bump(vault_id)
        return len(records)

    def query(
        self,
        vault_id: int | str,
        query_embedding: list[float],
        *,
        n_results: int = 5,
    ) -> list[dict[str, Any]]:
        if not query_embedding:
            raise ValueError("query_embedding cannot be empty")
        if n_results < 1:
            raise ValueError("n_results must be at least 1")

        collection = self.get_collection(vault_id)
        if collection.count() == 0:
            return []

        result = collection.query(
            query_embeddings=[query_embedding],
            n_results=min(n_results, collection.count()),
            where={"vault_id": vault_id},
            include=["documents", "metadatas", "distances"],
        )

        ids = (result.get("ids") or [[]])[0]
        documents = (result.get("documents") or [[]])[0]
        metadatas = (result.get("metadatas") or [[]])[0]
        distances = (result.get("distances") or [[]])[0]

        matches: list[dict[str, Any]] = []
        for chunk_id, text, metadata, distance in zip(
            ids, documents, metadatas, distances, strict=True
        ):
            matches.append(
                {
                    "id": chunk_id,
                    "text": text,
                    "metadata": metadata,
                    "distance": float(distance),
                    "vector_similarity": 1.0 - float(distance),
                }
            )
        return matches

    def get_all_chunks(self, vault_id: int | str) -> list[dict[str, Any]]:
        """Return every chunk in a vault for the MVP-sized BM25 index."""

        collection = self.get_collection(vault_id)
        if collection.count() == 0:
            return []

        result = collection.get(
            where={"vault_id": vault_id},
            include=["documents", "metadatas"],
        )
        ids = result.get("ids") or []
        documents = result.get("documents") or []
        metadatas = result.get("metadatas") or []
        return [
            {"id": chunk_id, "text": text, "metadata": metadata}
            for chunk_id, text, metadata in zip(ids, documents, metadatas, strict=True)
        ]

    def get_all_embeddings(self, vault_id: int | str) -> list[dict[str, Any]]:
        """Return chunk text, metadata, and vectors for topic clustering."""

        collection = self.get_collection(vault_id)
        if collection.count() == 0:
            return []
        result = collection.get(include=["documents", "metadatas", "embeddings"])
        ids = result.get("ids") or []
        documents = result.get("documents") or []
        metadatas = result.get("metadatas") or []
        embeddings = result.get("embeddings")
        if embeddings is None:
            return []
        return [
            {
                "id": chunk_id,
                "text": text,
                "metadata": metadata,
                "embedding": list(embedding),
            }
            for chunk_id, text, metadata, embedding in zip(
                ids,
                documents,
                metadatas,
                embeddings,
                strict=True,
            )
        ]

    def get_chunks_by_document_id(
        self,
        vault_id: int | str,
        document_id: int,
        *,
        legacy_filename: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return one document's indexed chunks for frontend source inspection.

        ``legacy_filename`` reads back vaults indexed before chunks carried a
        document_id. It is only consulted when the document_id lookup is empty.
        """

        collection = self.get_collection(vault_id)
        if collection.count() == 0:
            return []
        chunks = self._collect(collection, {"document_id": int(document_id)})
        if not chunks and legacy_filename and legacy_filename.strip():
            chunks = [
                chunk
                for chunk in self._collect(collection, {"filename": legacy_filename})
                if "document_id" not in (chunk["metadata"] or {})
            ]
        chunks.sort(
            key=lambda chunk: (
                int(chunk["metadata"].get("page_num", 0)),
                # Chunks indexed before chunk_index existed fall back to id order.
                int(chunk["metadata"].get("chunk_index", 0)),
                str(chunk["id"]),
            )
        )
        return chunks

    def delete_by_document_id(
        self,
        vault_id: int | str,
        document_id: int,
        *,
        legacy_filename: str | None = None,
    ) -> int:
        """Delete every chunk belonging to exactly one source document.

        Deleting by filename would take neighbouring documents that happen to share
        a display name with it, so the durable document_id is the only key used. A
        legacy filename sweep runs only for chunks that predate document_id and is
        scoped to those chunks alone.
        """

        with self._write_lock:
            collection = self.get_collection(vault_id)
            if collection.count() == 0:
                return 0
            removed = self._collect(collection, {"document_id": int(document_id)})
            if removed:
                self._delete_ids(collection, [chunk["id"] for chunk in removed])
                self._bump(vault_id)
                return len(removed)
            if legacy_filename and legacy_filename.strip():
                legacy = [
                    chunk
                    for chunk in self._collect(collection, {"filename": legacy_filename})
                    if "document_id" not in (chunk["metadata"] or {})
                ]
                if legacy:
                    self._delete_ids(collection, [chunk["id"] for chunk in legacy])
                    self._bump(vault_id)
                    return len(legacy)
            return 0

    def _delete_ids(self, collection, ids: list[str]) -> None:
        batch_size = self.client.max_batch_size
        for start in range(0, len(ids), batch_size):
            collection.delete(ids=ids[start : start + batch_size])

    @staticmethod
    def _collect(collection, where: dict[str, Any]) -> list[dict[str, Any]]:
        result = collection.get(where=where, include=["documents", "metadatas"])
        return [
            {"id": chunk_id, "text": text, "metadata": metadata}
            for chunk_id, text, metadata in zip(
                result.get("ids") or [],
                result.get("documents") or [],
                result.get("metadatas") or [],
                strict=True,
            )
        ]

    def delete_collection(self, vault_id: int | str) -> None:
        """Drop a whole vault's collection when the vault itself is deleted."""

        with self._write_lock:
            try:
                self.client.delete_collection(self.collection_name(vault_id))
            except Exception:  # noqa: BLE001 - a missing collection is already the goal
                pass
            self._bump(vault_id)

    def count(self, vault_id: int | str) -> int:
        return self.get_collection(vault_id).count()

    @staticmethod
    def _validate_chroma_metadata(metadata: dict) -> None:
        invalid = {
            key: type(value).__name__
            for key, value in metadata.items()
            if not isinstance(value, CHROMA_SCALAR_TYPES)
        }
        if invalid:
            raise ValueError(
                "ChromaDB metadata values must be scalar and cannot be dropped; "
                f"invalid values: {invalid}"
            )


_store_instances: dict[str, VectorStore] = {}
_store_lock = threading.Lock()


def get_vector_store(persist_dir: str | Path = DEFAULT_CHROMA_DIR) -> VectorStore:
    """Return one VectorStore per resolved persistence directory."""

    key = str(Path(persist_dir).resolve())
    if key not in _store_instances:
        with _store_lock:
            if key not in _store_instances:
                _store_instances[key] = VectorStore(key)
    return _store_instances[key]
