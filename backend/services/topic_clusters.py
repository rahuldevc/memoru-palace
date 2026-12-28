"""Embedding clustering and room-label generation for the 3D memory palace."""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import re
from collections import Counter
from typing import Any

import numpy as np
from sklearn.cluster import AgglomerativeClustering, KMeans
from sklearn.feature_extraction.text import TfidfVectorizer

from services.extractive import clean_source_text, select_key_sentences
from services.image_gen import build_topic_image_url, mnemonic_image_prompt
from services.llm import LLMConfigurationError, get_llm_service
from services.vector_store import VectorStore

logger = logging.getLogger(__name__)
PALACE_LABEL_CONCURRENCY = max(1, int(os.getenv("PALACE_LABEL_CONCURRENCY", "4")))
# Python's \w excludes combining marks, which would split Indic and decomposed
# accented words apart, so they are listed explicitly (danda punctuation omitted).
_LETTER = r"[^\W\d_]"
_WORD_CHAR = "(?:" + _LETTER + "|[\u0300-\u036f\u0900-\u0963\u0971-\u0dff'-])"
WORD_PATTERN = re.compile(_LETTER + _WORD_CHAR + "+")
TFIDF_TOKEN_PATTERN = rf"(?u)(?<!\w){_LETTER}{_WORD_CHAR}{{2,}}(?<!['-])(?!\w)"
STOPWORDS = {
    "about",
    "after",
    "again",
    "also",
    "because",
    "before",
    "being",
    "could",
    "every",
    "from",
    "have",
    "into",
    "more",
    "most",
    "other",
    "over",
    "some",
    "such",
    "than",
    "that",
    "their",
    "there",
    "these",
    "they",
    "this",
    "through",
    "under",
    "very",
    "were",
    "what",
    "when",
    "where",
    "which",
    "while",
    "with",
    "would",
    "your",
}


def cluster_palace_topics(
    vault_id: int | str,
    vector_store: VectorStore,
    n_clusters: int = 0,
) -> list[list[dict[str, Any]]]:
    """Build semantically coherent rooms with automatic or user-selected detail."""

    records = vector_store.get_all_embeddings(vault_id)
    if not records:
        return []

    matrix = np.asarray([record["embedding"] for record in records], dtype=np.float32)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    matrix = matrix / np.maximum(norms, 1e-12)
    max_rooms = max(1, min(int(os.getenv("PALACE_MAX_ROOMS", "12")), len(records)))

    if len(records) == 1:
        labels = np.zeros(1, dtype=int)
    elif n_clusters > 0:
        cluster_count = max(1, min(n_clusters, len(records), 16))
        labels = KMeans(
            n_clusters=cluster_count,
            random_state=42,
            n_init=10,
        ).fit_predict(matrix)
    else:
        # Cosine-distance agglomeration avoids forcing unrelated chunks into a
        # fixed five-room layout. A strict threshold favors topic purity.
        distance = float(os.getenv("PALACE_TOPIC_DISTANCE", "0.28"))
        labels = AgglomerativeClustering(
            n_clusters=None,
            distance_threshold=max(0.08, min(distance, 0.8)),
            metric="cosine",
            linkage="average",
            compute_full_tree=True,
        ).fit_predict(matrix)
        if len(set(int(label) for label in labels)) > max_rooms:
            labels = KMeans(
                n_clusters=max_rooms,
                random_state=42,
                n_init=10,
            ).fit_predict(matrix)
        labels = _split_oversized_clusters(matrix, labels)
        # Splitting runs after the cap and can multiply the room count well past it:
        # at five chunks per room, one long PDF produced dozens of rooms, each one an
        # extra LLM label call and an extra chamber to render. Re-cap afterwards.
        if len(set(int(label) for label in labels)) > max_rooms:
            logger.info(
                "palace_rooms_recapped vault_id=%s split_rooms=%s max_rooms=%s",
                vault_id,
                len(set(int(label) for label in labels)),
                max_rooms,
            )
            labels = KMeans(
                n_clusters=max_rooms,
                random_state=42,
                n_init=10,
            ).fit_predict(matrix)

    grouped: dict[int, list[dict[str, Any]]] = {}
    for record, label in zip(records, labels, strict=True):
        grouped.setdefault(int(label), []).append(record)

    clusters = list(grouped.values())
    for chunks in clusters:
        chunks.sort(
            key=lambda chunk: (
                str(chunk["metadata"].get("filename", "")).casefold(),
                int(chunk["metadata"].get("page_num", 0)),
                int(chunk["metadata"].get("chunk_index", 0)),
                str(chunk["id"]),
            )
        )
    clusters.sort(
        key=lambda chunks: (
            str(chunks[0]["metadata"].get("filename", "")).casefold(),
            int(chunks[0]["metadata"].get("page_num", 0)),
        )
    )
    return clusters


def _split_oversized_clusters(matrix: np.ndarray, labels: np.ndarray) -> np.ndarray:
    """Prevent broad rooms from swallowing several distinct subtopics."""

    max_chunks = max(2, int(os.getenv("PALACE_MAX_CHUNKS_PER_ROOM", "12")))
    next_label = 0
    refined = np.empty(len(labels), dtype=int)
    for original in sorted(set(int(label) for label in labels)):
        indexes = np.flatnonzero(labels == original)
        divisions = math.ceil(len(indexes) / max_chunks)
        if divisions == 1:
            refined[indexes] = next_label
            next_label += 1
            continue
        sublabels = KMeans(
            n_clusters=divisions,
            random_state=42,
            n_init=10,
        ).fit_predict(matrix[indexes])
        for sublabel in sorted(set(int(label) for label in sublabels)):
            refined[indexes[sublabels == sublabel]] = next_label
            next_label += 1
    return refined


async def build_palace_rooms(
    vault_id: int,
    vector_store: VectorStore,
    n_clusters: int = 0,
) -> list[dict[str, Any]]:
    clusters = await asyncio.to_thread(
        cluster_palace_topics,
        vault_id,
        vector_store,
        n_clusters,
    )
    if not clusters:
        return []

    descriptors = describe_clusters_locally(clusters)
    use_llm = os.getenv("PALACE_LABEL_PROVIDER", "auto").lower() != "local"
    llm = None
    if use_llm:
        try:
            llm = await asyncio.to_thread(get_llm_service)
        except LLMConfigurationError:
            logger.info("palace_room_labels_using_local reason=no_provider")

    # Labeling is one provider call per room. Firing them all at once turns a large
    # palace into a burst of concurrent requests that trips rate limits, so keep the
    # same bounded-queue discipline the ingestion pipeline already uses.
    label_semaphore = asyncio.Semaphore(PALACE_LABEL_CONCURRENCY)

    async def create_room(index: int, chunks: list[dict[str, Any]]) -> dict[str, Any]:
        local = descriptors[index]
        label = local
        if llm is not None:
            try:
                async with label_semaphore:
                    label = await label_cluster_with_llm(chunks, llm, local)
            except Exception as exc:
                logger.warning(
                    "palace_room_label_fallback cluster=%s error_type=%s",
                    index,
                    type(exc).__name__,
                )
        position = room_position(index, len(clusters))
        sources = _source_references(chunks)
        return {
            "cluster_id": index,
            "name": label["room_name"],
            "summary": label.get("summary") or local["summary"],
            "keywords": local["keywords"],
            "coherence": local["coherence"],
            "image_prompt": label["image_prompt"],
            "image_url": build_topic_image_url(label["image_prompt"]),
            "video_url": None,
            "chunk_count": len(chunks),
            "position": position,
            "chunk_ids": [str(chunk["id"]) for chunk in chunks],
            "sources": sources,
            "page_index": _page_index(chunks),
        }

    rooms = await asyncio.gather(
        *(create_room(index, chunks) for index, chunks in enumerate(clusters))
    )
    logger.info("palace_rooms_built vault_id=%s rooms=%s", vault_id, len(rooms))
    return rooms


def describe_clusters_locally(
    clusters: list[list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Create discriminative names from local TF-IDF phrases and centroid evidence."""

    documents = [
        " ".join(clean_source_text(str(chunk.get("text") or "")) for chunk in chunks)
        for chunks in clusters
    ]
    try:
        vectorizer = TfidfVectorizer(
            stop_words="english",
            ngram_range=(1, 3),
            max_features=5000,
            token_pattern=TFIDF_TOKEN_PATTERN,
            sublinear_tf=True,
        )
        matrix = vectorizer.fit_transform(documents)
        features = vectorizer.get_feature_names_out()
    except ValueError:
        matrix = None
        features = np.asarray([], dtype=str)

    descriptors: list[dict[str, Any]] = []
    used_names: set[str] = set()
    for index, chunks in enumerate(clusters):
        candidates: list[tuple[float, str]] = []
        if matrix is not None:
            row = matrix.getrow(index)
            for feature_index, value in zip(row.indices, row.data, strict=True):
                phrase = str(features[feature_index])
                word_count = len(phrase.split())
                if _valid_topic_phrase(phrase):
                    candidates.append((float(value) * (1 + 0.22 * (word_count - 1)), phrase))
        candidates.sort(reverse=True)
        phrases = _deduplicate_phrases([phrase for _score, phrase in candidates])
        keywords = _keyword_terms(phrases, chunks)
        room_name = _choose_room_name(phrases, keywords, index, used_names)
        used_names.add(room_name.casefold())
        representative = _representative_chunk(chunks)
        summary = select_key_sentences(
            str(representative.get("text") or ""),
            max_sentences=2,
            max_words=70,
        )
        coherence = _cluster_coherence(chunks)
        descriptors.append(
            {
                "room_name": room_name,
                "summary": summary or f"A source topic centered on {room_name.lower()}.",
                "keywords": keywords[:8],
                "coherence": coherence,
                "image_prompt": mnemonic_image_prompt(room_name, keywords),
            }
        )
    return descriptors


def local_cluster_label(chunks: list[dict[str, Any]], index: int) -> dict[str, Any]:
    """Compatibility helper used by tests and one-off local callers."""

    return describe_clusters_locally([chunks])[0] if chunks else {
        "room_name": f"Topic Room {index + 1}",
        "summary": "No indexed source text is available for this room.",
        "keywords": [],
        "coherence": 1.0,
        "image_prompt": mnemonic_image_prompt(f"Topic Room {index + 1}", []),
    }


async def label_cluster_with_llm(chunks, llm, fallback: dict[str, Any]) -> dict[str, Any]:
    excerpts = "\n".join(str(chunk["text"])[:350] for chunk in chunks[:4])
    prompt = (
        "Create a precise memory-palace topic room from these source excerpts. Return JSON "
        'only with exact keys: {"room_name":"specific 2 to 5 word topic, not a list of '
        'random keywords","summary":"one source-only sentence describing the shared topic",'
        '"image_prompt":"a symbolic visual scene, no written text"}. Do not combine '
        "unrelated ideas and do not add facts.\n\nEXCERPTS:\n"
        + excerpts
    )
    response = await llm.answer_general(prompt)
    cleaned = response.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
    data = json.loads(cleaned.strip())
    room_name = " ".join(str(data.get("room_name", "")).split())[:60]
    summary = " ".join(str(data.get("summary", "")).split())[:500]
    image_prompt = " ".join(str(data.get("image_prompt", "")).split())[:1200]
    # Word counting assumes spaced words, so names without any Latin letter (Chinese,
    # Hindi and so on) only need to contain a letter.
    if re.search(r"[A-Za-z]", room_name):
        usable = _valid_topic_phrase(room_name)
    else:
        usable = any(char.isalpha() for char in room_name)
    if not image_prompt or not usable:
        return fallback
    return {
        "room_name": room_name,
        "summary": summary or fallback["summary"],
        "image_prompt": image_prompt,
    }


def room_position(index: int, total: int, radius: float = 18.0) -> dict[str, float]:
    """Arrange chambers along a rectilinear grand gallery, not a circular dome."""

    # Rooms always pair along the gallery sides; the client adds an empty mirror
    # room for an odd count, so there is no separate end-of-hall room any more.
    del radius, total  # Retained for compatibility with earlier callers.
    row = index // 2
    side = -1.0 if index % 2 == 0 else 1.0
    return {
        "x": side * 17.0,
        "y": 0.0,
        "z": 7.0 - row * 12.0,
        "rotation_y": math.pi / 2 if side < 0 else -math.pi / 2,
        "layout_version": 3,
    }


GENERIC_TOPIC_WORDS = {
    "source",
    "document",
    "video",
    "topic",
    "section",
    "chapter",
    "information",
    "important",
    "different",
    "people",
    "things",
    "using",
    "used",
    "called",
    "explains",
}


def _valid_topic_phrase(phrase: str) -> bool:
    words = [word.casefold() for word in WORD_PATTERN.findall(phrase)]
    return bool(words) and len(words) <= 5 and any(
        word not in STOPWORDS and word not in GENERIC_TOPIC_WORDS for word in words
    ) and len(set(words)) == len(words)


def _deduplicate_phrases(phrases: list[str]) -> list[str]:
    selected: list[str] = []
    for phrase in phrases:
        normalized = phrase.casefold()
        if any(
            normalized == existing.casefold()
            or normalized in existing.casefold()
            or existing.casefold() in normalized
            for existing in selected
        ):
            continue
        selected.append(phrase)
        if len(selected) >= 18:
            break
    return selected


def _keyword_terms(phrases: list[str], chunks: list[dict[str, Any]]) -> list[str]:
    words: list[str] = []
    for phrase in phrases:
        words.extend(WORD_PATTERN.findall(phrase.casefold()))
    if not words:
        for chunk in chunks:
            words.extend(
                word.casefold()
                for word in WORD_PATTERN.findall(str(chunk.get("text") or ""))
                if len(word) > 3
            )
    counts = Counter(
        word
        for word in words
        if word not in STOPWORDS and word not in GENERIC_TOPIC_WORDS
    )
    return [word for word, _count in counts.most_common(10)]


def _choose_room_name(
    phrases: list[str],
    keywords: list[str],
    index: int,
    used_names: set[str],
) -> str:
    bigrams = [phrase for phrase in phrases if len(phrase.split()) == 2]
    trigrams = [phrase for phrase in phrases if len(phrase.split()) == 3]
    candidates = [*bigrams, *trigrams, *phrases]
    for phrase in candidates:
        title = " ".join(word.title() for word in phrase.split())[:60]
        if title.casefold() not in used_names and _valid_topic_phrase(title):
            return title
    fallback = " & ".join(word.title() for word in keywords[:2])
    if fallback and fallback.casefold() not in used_names:
        return fallback[:60]
    return f"Topic Room {index + 1}"


def _representative_chunk(chunks: list[dict[str, Any]]) -> dict[str, Any]:
    matrix = np.asarray([chunk["embedding"] for chunk in chunks], dtype=np.float32)
    matrix = matrix / np.maximum(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-12)
    centroid = matrix.mean(axis=0)
    centroid = centroid / max(float(np.linalg.norm(centroid)), 1e-12)
    return chunks[int(np.argmax(matrix @ centroid))]


def _cluster_coherence(chunks: list[dict[str, Any]]) -> float:
    if len(chunks) <= 1:
        return 1.0
    matrix = np.asarray([chunk["embedding"] for chunk in chunks], dtype=np.float32)
    matrix = matrix / np.maximum(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-12)
    centroid = matrix.mean(axis=0)
    centroid = centroid / max(float(np.linalg.norm(centroid)), 1e-12)
    return round(float(np.clip(np.mean(matrix @ centroid), 0.0, 1.0)), 4)


def _document_id(metadata: dict[str, Any]) -> int | None:
    """Read the durable source id, tolerating chunks indexed before it existed."""

    raw = metadata.get("document_id")
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _source_references(chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[int, str, int], list[dict[str, Any]]] = {}
    for chunk in chunks:
        metadata = chunk.get("metadata") or {}
        # Group by document first: two sources may share a filename, and their
        # evidence must stay on separate plinths pointing at their own document.
        key = (
            _document_id(metadata) or 0,
            str(metadata.get("filename") or "Source"),
            int(metadata.get("page_num") or 1),
        )
        grouped.setdefault(key, []).append(chunk)

    sources: list[dict[str, Any]] = []
    for (document_id, filename, page_num), page_chunks in sorted(
        grouped.items(),
        key=lambda item: (item[0][1].casefold(), item[0][2], item[0][0]),
    ):
        representative = _representative_chunk(page_chunks)
        preview = select_key_sentences(
            str(representative.get("text") or ""),
            max_sentences=2,
            max_words=70,
        )
        metadata = representative.get("metadata") or {}
        sources.append(
            {
                "filename": filename,
                "document_id": document_id or None,
                "page_num": page_num,
                "preview": preview
                or clean_source_text(str(representative.get("text") or ""))[:420],
                "chunk_count": len(page_chunks),
                "chunk_ids": [str(chunk["id"]) for chunk in page_chunks],
                "start_time": metadata.get("start_time"),
                "end_time": metadata.get("end_time"),
            }
        )
    return sources[:16]


def _page_index(chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[int, str], dict[str, Any]] = {}
    for chunk in chunks:
        metadata = chunk.get("metadata") or {}
        filename = str(metadata.get("filename") or "Source")
        document_id = _document_id(metadata) or 0
        entry = grouped.setdefault(
            (document_id, filename),
            {
                "filename": filename,
                "document_id": document_id or None,
                "pages": set(),
                "chunk_count": 0,
            },
        )
        entry["pages"].add(int(metadata.get("page_num") or 1))
        entry["chunk_count"] += 1
    return [
        {
            "filename": entry["filename"],
            "document_id": entry["document_id"],
            "pages": sorted(entry["pages"]),
            "page_start": min(entry["pages"]),
            "page_end": max(entry["pages"]),
            "chunk_count": entry["chunk_count"],
        }
        for _key, entry in sorted(
            grouped.items(), key=lambda item: (item[0][1].casefold(), item[0][0])
        )
    ]
