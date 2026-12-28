"""Metadata-preserving document chunking."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable
from typing import Protocol

from llama_index.core.node_parser import SentenceSplitter
from llama_index.core.utils import get_tokenizer

REQUIRED_SOURCE_FIELDS = {"source_file", "page_num", "raw_text", "doc_type"}
REQUIRED_CHUNK_METADATA = {"filename", "page_num", "chunk_id", "vault_id", "document_id"}
# The embedding model (all-MiniLM-L6-v2) silently drops input past 256 word pieces,
# so a chunk has to stay well inside that for all of its text to be searchable.
CHUNK_SIZE = 200
CHUNK_OVERLAP = 30
# Its tokenizer splits off every punctuation mark, which the splitter's default
# tokenizer often merges (JSON, URLs, code).
WORD_OR_PUNCTUATION = re.compile(r"[^\W_]+|[^\w\s]|_")


class TextSplitter(Protocol):
    def split_text(self, text: str) -> list[str]: ...


class DocumentChunker:
    def __init__(
        self,
        *,
        chunk_size: int = CHUNK_SIZE,
        chunk_overlap: int = CHUNK_OVERLAP,
        splitter: TextSplitter | None = None,
    ) -> None:
        if chunk_overlap >= chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size")
        self.splitter = splitter or SentenceSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            tokenizer=_length_tokens,
        )

    def chunk(
        self,
        parsed_units: Iterable[dict],
        *,
        vault_id: int | str,
        document_id: int,
    ) -> list[dict]:
        """Split parser output while preserving every source metadata field.

        ``document_id`` is the durable identity of the source. Filenames are display
        labels only: two uploads can share one, and a re-upload can change the text
        behind it, so every downstream delete/lookup keys off this value instead.
        """

        chunks: list[dict] = []
        normalized_vault_id = _normalize_vault_id(vault_id)
        normalized_document_id = int(document_id)

        for unit in parsed_units:
            missing = REQUIRED_SOURCE_FIELDS.difference(unit)
            if missing:
                raise ValueError(f"Parsed unit is missing required fields: {sorted(missing)}")

            source_text = str(unit["raw_text"])
            if not source_text.strip():
                continue

            # Preserve all source metadata. raw_text is the document payload, not
            # metadata; source_file is retained and also normalized to filename.
            base_metadata = {key: value for key, value in unit.items() if key != "raw_text"}
            base_metadata["filename"] = str(unit["source_file"])
            base_metadata["page_num"] = int(unit["page_num"])
            base_metadata["vault_id"] = normalized_vault_id
            base_metadata["document_id"] = normalized_document_id

            for index, text in enumerate(self.splitter.split_text(source_text)):
                if not text.strip():
                    continue
                chunk_id = _build_chunk_id(
                    vault_id=normalized_vault_id,
                    document_id=normalized_document_id,
                    page_num=base_metadata["page_num"],
                    index=index,
                    text=text,
                )
                # Position within the page; chunk ids are hashes and do not sort.
                metadata = {**base_metadata, "chunk_id": chunk_id, "chunk_index": index}
                _assert_required_metadata(metadata)
                chunks.append({"text": text, "metadata": metadata})

        return chunks


def _length_tokens(text: str) -> list:
    """Return whichever tokenization is longer, so chunk size bounds both."""

    return max(get_tokenizer()(text), WORD_OR_PUNCTUATION.findall(text), key=len)


def _normalize_vault_id(vault_id: int | str) -> int | str:
    if isinstance(vault_id, int):
        return vault_id
    value = str(vault_id).strip()
    if not value:
        raise ValueError("vault_id cannot be empty")
    return value


def _build_chunk_id(
    *, vault_id: int | str, document_id: int, page_num: int, index: int, text: str
) -> str:
    identity = f"{vault_id}|{document_id}|{page_num}|{index}|{text}".encode()
    return hashlib.sha256(identity).hexdigest()[:32]


def _assert_required_metadata(metadata: dict) -> None:
    missing = REQUIRED_CHUNK_METADATA.difference(metadata)
    if missing:
        raise ValueError(f"Chunk metadata is missing fields: {sorted(missing)}")


def chunk_documents(
    parsed_units: Iterable[dict],
    *,
    vault_id: int | str,
    document_id: int,
    chunk_size: int = CHUNK_SIZE,
    chunk_overlap: int = CHUNK_OVERLAP,
) -> list[dict]:
    """Convenience wrapper used by ingestion jobs."""

    return DocumentChunker(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    ).chunk(parsed_units, vault_id=vault_id, document_id=document_id)
