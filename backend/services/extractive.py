"""Deterministic source-only extraction for local fallbacks."""

from __future__ import annotations

import math
import re
from collections import Counter

SENTENCE_PATTERN = re.compile(r"(?<=[.!?])\s+")
WORD_PATTERN = re.compile(r"[A-Za-z][A-Za-z'-]+")
STOPWORDS = {
    "about",
    "after",
    "again",
    "also",
    "because",
    "before",
    "being",
    "between",
    "could",
    "every",
    "from",
    "have",
    "into",
    "more",
    "most",
    "other",
    "over",
    "same",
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


def clean_source_text(text: str) -> str:
    text = re.sub(r"[`*_#>]+", " ", text)
    text = re.sub(r"https?://\S+", "", text)
    return " ".join(text.split()).strip()


def ordered_chunks(chunks: list[dict]) -> list[dict]:
    """Restore source order after score-ranked retrieval and remove duplicate text."""

    seen: set[tuple[str, int, str]] = set()
    ordered = sorted(
        chunks,
        key=lambda chunk: (
            str((chunk.get("metadata") or {}).get("filename", "")).casefold(),
            int((chunk.get("metadata") or {}).get("page_num", 0)),
            float((chunk.get("metadata") or {}).get("start_time", 0.0)),
            int((chunk.get("metadata") or {}).get("chunk_index", 0)),
        ),
    )
    unique: list[dict] = []
    for chunk in ordered:
        metadata = chunk.get("metadata") or {}
        text = clean_source_text(str(chunk.get("text") or ""))
        key = (
            str(metadata.get("filename", "")).casefold(),
            int(metadata.get("page_num", 0)),
            text,
        )
        if not text or key in seen:
            continue
        seen.add(key)
        unique.append({**chunk, "text": text})
    return unique


def select_key_sentences(
    text: str,
    *,
    max_sentences: int = 2,
    max_words: int = 90,
) -> str:
    """Select salient complete sentences without generating new factual claims."""

    cleaned = clean_source_text(text)
    raw_sentences = [sentence.strip() for sentence in SENTENCE_PATTERN.split(cleaned)]
    sentences = [sentence for sentence in raw_sentences if len(sentence.split()) >= 6]
    if not sentences:
        sentences = [cleaned]

    words = [
        word.casefold()
        for word in WORD_PATTERN.findall(cleaned)
        if len(word) > 3 and word.casefold() not in STOPWORDS
    ]
    frequencies = Counter(words)
    scored: list[tuple[float, int, str]] = []
    for index, sentence in enumerate(sentences):
        sentence_words = [
            word.casefold()
            for word in WORD_PATTERN.findall(sentence)
            if len(word) > 3 and word.casefold() not in STOPWORDS
        ]
        lexical_score = sum(frequencies[word] for word in set(sentence_words))
        score = lexical_score / math.sqrt(max(1, len(sentence_words)))
        if re.search(r"\d", sentence):
            score += 0.5
        scored.append((score, index, sentence))

    selected = sorted(scored, reverse=True)[:max_sentences]
    selected.sort(key=lambda item: item[1])
    output: list[str] = []
    word_count = 0
    for _score, _index, sentence in selected:
        sentence_words = sentence.split()
        remaining = max_words - word_count
        if remaining <= 0:
            break
        if len(sentence_words) > remaining:
            sentence = " ".join(sentence_words[:remaining]).rstrip(" ,;:") + "."
            sentence_words = sentence.split()
        output.append(sentence)
        word_count += len(sentence_words)
    return " ".join(output).strip()


def extractive_points(chunks: list[dict], max_points: int = 6) -> list[dict]:
    points: list[dict] = []
    for chunk in ordered_chunks(chunks):
        point = select_key_sentences(chunk["text"], max_sentences=1, max_words=55)
        if point:
            points.append({"text": point, "metadata": chunk.get("metadata") or {}})
        if len(points) >= max_points:
            break
    return points
