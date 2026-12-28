"""Week 7 tests for grounded dual-host dialogue generation."""

from __future__ import annotations

import asyncio

import pytest
from services.audio_gen import (
    DialogueScriptGenerator,
    ScriptFormatError,
    build_local_dialogue,
    parse_dialogue_script,
)

CHUNKS = [
    {
        "id": "one",
        "text": "Binary search halves a sorted interval.",
        "metadata": {
            "filename": "algorithms.pdf",
            "page_num": 8,
            "chunk_id": "one",
            "vault_id": 1,
        },
    }
]


class FakeRetriever:
    def retrieve(self, vault_id, query, *, top_k):
        assert vault_id == 1 and query and top_k == 20
        return CHUNKS


class RetryLLM:
    def __init__(self):
        self.calls = 0

    async def generate_from_context(self, prompt, chunks):
        assert "HOST_A" in prompt and chunks == CHUNKS
        self.calls += 1
        if self.calls == 1:
            return "HOST_A: Start\nHOST_A: malformed repeat"
        return (
            "HOST_A: Binary search needs sorted input. [algorithms.pdf, p.8]\n"
            "HOST_B: It discards half of the interval each step. [algorithms.pdf, p.8]\n"
            "HOST_A: That makes the search efficient. [algorithms.pdf, p.8]\n"
            "HOST_B: The source describes logarithmic behavior. [algorithms.pdf, p.8]"
        )


def test_script_parser_strips_citations_and_preserves_alternation():
    parsed = parse_dialogue_script(
        "HOST_A: Welcome to the topic. [notes.pdf, p.1]\n"
        "HOST_B: Let us explain it. [notes.pdf, p.1]\n"
        "HOST_A: Here is the key idea.\n"
        "HOST_B: And here is the takeaway."
    )

    assert [line["speaker"] for line in parsed] == ["A", "B", "A", "B"]
    assert parsed[0]["text"] == "Welcome to the topic."


def test_malformed_or_non_alternating_script_is_rejected():
    with pytest.raises(ScriptFormatError):
        parse_dialogue_script("HOST_B: Wrong opener\nHOST_A: Reply\nHOST_B: More\nHOST_A: End")
    with pytest.raises(ScriptFormatError):
        parse_dialogue_script("HOST_A: One\nHOST_A: Two\nHOST_B: Three\nHOST_A: Four")


def test_generator_retries_once_after_malformed_script():
    llm = RetryLLM()
    generator = DialogueScriptGenerator(retriever=FakeRetriever(), llm=llm)

    dialogue = asyncio.run(generator.generate(1))

    assert llm.calls == 2
    assert len(dialogue) == 4


def test_local_dialogue_needs_no_llm_and_remains_alternating():
    chunks = [
        CHUNKS[0],
        {
            **CHUNKS[0],
            "id": "chunk-2",
            "text": "A second source point explains logarithmic search behavior.",
            "metadata": {**CHUNKS[0]["metadata"], "chunk_id": "chunk-2"},
        },
    ]

    dialogue = build_local_dialogue(chunks, target_words=200)

    assert len(dialogue) >= 4
    assert [line["speaker"] for line in dialogue[:4]] == ["A", "B", "A", "B"]
    assert "Binary search" in dialogue[1]["text"]
