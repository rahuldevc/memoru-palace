"""Week 2 tests for the fixed grounding prompt, retries, and citations."""

from __future__ import annotations

import asyncio

from routers.chat import (
    SOURCE_ACCESS_PATTERN,
    SYNTHESIS_QUERY_PATTERN,
    _local_synthesis_answer,
    extract_citations,
    finalize_grounded_answer,
)
from services.llm import NOT_FOUND_RESPONSE, SYSTEM_PROMPT, GeminiService, build_user_prompt

CHUNKS = [
    {
        "id": "chunk-1",
        "text": "Quicksort partitions an array around a selected pivot.",
        "metadata": {
            "filename": "algorithms.pdf",
            "page_num": 8,
            "chunk_id": "chunk-1",
            "vault_id": 1,
        },
    }
]


class FakeResponse:
    text = "Quicksort uses a pivot. [algorithms.pdf, p.8]"


class RetryOnceModel:
    def __init__(self) -> None:
        self.calls = 0

    async def generate_content_async(self, prompt: str, **_kwargs):
        assert "[SOURCE: algorithms.pdf, PAGE: 8]" in prompt
        self.calls += 1
        if self.calls == 1:
            raise RuntimeError("429 quota exceeded")
        return FakeResponse()


class FakeStream:
    def __init__(self):
        self.parts = iter(["Quicksort uses ", "a pivot. [algorithms.pdf, p.8]"])

    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            text = next(self.parts)
        except StopIteration as exc:
            raise StopAsyncIteration from exc
        return type("Chunk", (), {"text": text})()


class StreamingModel:
    async def generate_content_async(self, prompt: str, *, stream: bool = False):
        assert prompt and stream is True
        return FakeStream()


class GeneralModel:
    async def generate_content_async(self, prompt: str, **_kwargs):
        assert "Earlier context" in prompt
        return FakeResponse()


class ExternalResponse:
    status_code = 200

    def json(self):
        return {
            "choices": [
                {"message": {"content": "Grounded fact. [algorithms.pdf, p.8]"}}
            ]
        }

    def raise_for_status(self):
        return None


class ExternalClient:
    def __init__(self, **_kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def post(self, _url, **kwargs):
        assert kwargs["headers"]["Authorization"].startswith("Bearer ")
        return ExternalResponse()


def test_deprecated_gemini_model_is_replaced_before_generation(monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", "gemini-1.5-flash")

    service = GeminiService(model=RetryOnceModel(), model_name="gemini-1.5-flash")

    assert service.model_name == "gemini-2.5-flash"


def test_system_prompt_is_the_locked_anti_hallucination_prompt():
    assert SYSTEM_PROMPT == (
        "You are a knowledge assistant. Answer ONLY using the retrieved context chunks "
        "provided.\n"
        "Each chunk is labeled with [SOURCE: filename, PAGE: N].\n"
        "For every factual claim, include the citation in format [filename, p.N].\n"
        'If the answer is not present in any chunk, respond exactly: "Not found in source '
        'documents."\n'
        "Do NOT use any prior knowledge or training data."
    )


def test_user_prompt_contains_source_label_and_question():
    prompt = build_user_prompt("How does quicksort partition data?", CHUNKS)

    assert prompt.startswith("Context Chunks:")
    assert "[SOURCE: algorithms.pdf, PAGE: 8]" in prompt
    assert prompt.endswith("Question: How does quicksort partition data?")


def test_rate_limit_is_retried_with_exponential_backoff(monkeypatch):
    model = RetryOnceModel()
    observed_delays: list[float] = []

    async def fake_sleep(delay: float) -> None:
        observed_delays.append(delay)

    monkeypatch.setattr("services.llm.asyncio.sleep", fake_sleep)
    service = GeminiService(model=model, max_retries=3, base_backoff_seconds=1)

    answer = asyncio.run(service.answer("What does quicksort use?", CHUNKS))

    assert answer == "Quicksort uses a pivot. [algorithms.pdf, p.8]"
    assert model.calls == 2
    assert observed_delays == [1]


def test_general_ai_answer_does_not_require_source_chunks():
    service = GeminiService(model=GeneralModel(), max_retries=2, base_backoff_seconds=0)

    answer = asyncio.run(
        service.answer_general(
            "Explain a general topic",
            [{"role": "user", "content": "Earlier context"}],
        )
    )

    assert "pivot" in answer


def test_openai_compatible_provider_uses_external_chat_api(monkeypatch):
    monkeypatch.setattr("services.llm.httpx.AsyncClient", ExternalClient)
    service = GeminiService(
        provider="openai",
        api_key="test-key",
        model_name="test-model",
    )

    answer = asyncio.run(service.answer("What is grounded?", CHUNKS))

    assert answer == "Grounded fact. [algorithms.pdf, p.8]"


def test_gemini_stream_yields_model_chunks():
    service = GeminiService(model=StreamingModel())

    async def collect():
        return [part async for part in service.stream_answer("What does it use?", CHUNKS)]

    parts = asyncio.run(collect())

    assert "".join(parts).endswith("[algorithms.pdf, p.8]")


def test_only_resolvable_retrieved_citations_are_returned():
    answer = (
        "Quicksort uses a pivot. [algorithms.pdf, p.8] "
        "It was invented in 1959. [unretrieved.pdf, p.3]"
    )

    citations = extract_citations(answer, CHUNKS)

    assert citations == [
        {
            "filename": "algorithms.pdf",
            "page_num": 8,
            "chunk_text": "Quicksort partitions an array around a selected pivot.",
        }
    ]


def test_uncited_or_partially_unresolved_answers_become_refusals():
    uncited_answer, uncited_sources = finalize_grounded_answer(
        "Quicksort uses a pivot.", CHUNKS
    )
    mixed_answer, mixed_sources = finalize_grounded_answer(
        "A pivot is used. [algorithms.pdf, p.8] It was invented here. [fake.pdf, p.2]",
        CHUNKS,
    )

    assert uncited_answer == NOT_FOUND_RESPONSE
    assert uncited_sources == []
    assert mixed_answer == NOT_FOUND_RESPONSE
    assert mixed_sources == []


def test_fully_resolved_answer_is_preserved():
    answer = "Quicksort uses a pivot. [algorithms.pdf, p.8]"

    grounded_answer, citations = finalize_grounded_answer(answer, CHUNKS)

    assert grounded_answer == answer
    assert citations[0]["filename"] == "algorithms.pdf"


def test_citation_spacing_and_page_word_are_canonicalized():
    answer = "Quicksort uses a pivot. [  ALGORITHMS.pdf  , page 8]"

    grounded_answer, citations = finalize_grounded_answer(answer, CHUNKS)

    assert grounded_answer == "Quicksort uses a pivot. [algorithms.pdf, p.8]"
    assert citations[0]["page_num"] == 8


def test_source_overview_intent_has_cited_local_fallback():
    assert SYNTHESIS_QUERY_PATTERN.search("What is the source about?")

    answer, citations = _local_synthesis_answer(CHUNKS)

    assert answer.startswith("Key concepts found")
    assert "[algorithms.pdf, p.8]" in answer
    assert citations


def test_source_location_question_is_workspace_help_intent():
    assert SOURCE_ACCESS_PATTERN.search("Where can I find and open the source?")
