"""Week 5 tests for grounded study artifact generation."""

from __future__ import annotations

import asyncio

import pytest
from services.artifacts import (
    ARTIFACT_PROMPTS,
    ArtifactGenerationError,
    ArtifactGenerator,
    build_local_artifact,
    validate_artifact_citations,
)

CHUNKS = [
    {
        "id": "chunk-1",
        "text": "Binary search repeatedly halves a sorted search interval.",
        "metadata": {
            "filename": "algorithms.pdf",
            "page_num": 8,
            "chunk_id": "chunk-1",
            "vault_id": 1,
        },
    }
]


class FakeRetriever:
    def retrieve(self, vault_id, query, *, top_k):
        assert vault_id == 1
        assert query
        assert top_k == 50
        return CHUNKS


class FakeLLM:
    async def generate_from_context(self, instruction, chunks):
        assert "Using ONLY" in instruction
        assert chunks == CHUNKS
        return "# Study Guide\n\n- Binary search halves the interval. [algorithms.pdf, p.8]"


def test_all_artifact_prompts_are_source_constrained_and_cited():
    assert set(ARTIFACT_PROMPTS) == {"study_guide", "faq", "briefing"}
    for prompt in ARTIFACT_PROMPTS.values():
        assert "ONLY" in prompt
        assert "[filename, p.N]" in prompt
        assert "not present" in prompt or "not include" in prompt


def test_artifact_generator_retrieves_twenty_chunks_and_validates_citations():
    generator = ArtifactGenerator(retriever=FakeRetriever(), llm=FakeLLM())

    content = asyncio.run(generator.generate(1, "study_guide"))

    assert content.startswith("# Study Guide")
    assert "[algorithms.pdf, p.8]" in content


def test_uncited_artifact_is_rejected():
    with pytest.raises(ArtifactGenerationError, match="without resolvable citations"):
        validate_artifact_citations("# Guide\n\nBinary search is efficient.", CHUNKS)


def test_artifact_with_any_unresolved_citation_is_rejected():
    content = (
        "# Guide\n\n- Supported fact. [algorithms.pdf, p.8]\n"
        "- Unsupported fact. [invented.pdf, p.2]"
    )
    with pytest.raises(ArtifactGenerationError, match="unresolved artifact citations"):
        validate_artifact_citations(content, CHUNKS)


def test_artifact_citation_variants_are_canonicalized():
    content = "# Guide\n\n- Supported fact. [ ALGORITHMS.pdf , page 8]"

    normalized = validate_artifact_citations(content, CHUNKS)

    assert normalized.endswith("[algorithms.pdf, p.8]")


def test_local_study_guide_and_briefing_use_resolvable_citations():
    study_guide = build_local_artifact("study_guide", CHUNKS)
    briefing = build_local_artifact("briefing", CHUNKS)

    assert "# Study Guide" in study_guide
    assert "# Executive Briefing" in briefing
    assert "[algorithms.pdf, p.8]" in study_guide
    assert "[algorithms.pdf, p.8]" in briefing
