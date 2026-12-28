"""Regression tests for citation parsing, refusal and chat session handling."""

from __future__ import annotations

import asyncio
import json
from functools import partial

import pytest
from db import database
from fastapi import HTTPException
from models.schemas import ChatRequest
from routers import chat
from services.artifacts import validate_artifact_citations
from services.llm import NOT_FOUND_RESPONSE, LLMConfigurationError, LLMGenerationError
from services.youtube import _clean_title


def _chunk(filename: str, page_num: int) -> dict:
    return {
        "text": "Quicksort partitions an array around a selected pivot.",
        "metadata": {"filename": filename, "page_num": page_num},
    }


CHUNKS = [_chunk("a.pdf", 1), _chunk("a.pdf", 2), _chunk("b, part; two.pdf", 3)]


@pytest.mark.parametrize("filename", ["Lecture 1 [HD]", "[Official] Lecture 5 [CS229]"])
def test_bracketed_filenames_can_be_cited(filename):
    chunks = [_chunk(filename, 3)]
    answer = f"A pivot is used. [{filename}, p.3]"

    assert chat.finalize_grounded_answer(answer, chunks)[0] == answer
    assert validate_artifact_citations(answer, chunks) == answer


def test_new_video_titles_drop_square_brackets():
    assert _clean_title("[Official] Lecture [HD]") == "(Official) Lecture (HD)"


@pytest.mark.parametrize(
    ("marker", "expected"),
    [
        ("[a.pdf, p.1, p.2]", "[a.pdf, p.1] [a.pdf, p.2]"),
        ("[a.pdf, p.1; a.pdf, p.2]", "[a.pdf, p.1] [a.pdf, p.2]"),
        ("[a.pdf, p.1; b, part; two.pdf, p.3]", "[a.pdf, p.1] [b, part; two.pdf, p.3]"),
    ],
)
def test_grouped_citations_resolve_page_by_page(marker, expected):
    answer, citations = chat.finalize_grounded_answer(f"A pivot. {marker}", CHUNKS)

    assert answer == f"A pivot. {expected}"
    assert len(citations) == 2
    assert validate_artifact_citations(f"A pivot. {marker}", CHUNKS) == answer


@pytest.mark.parametrize(
    "marker",
    [
        "[a.pdf, p.1, p.9]",
        "[a.pdf, p.1; fake.pdf, p.2]",
        "[fake.pdf [x], p.1]",
    ],
)
def test_any_unretrieved_page_still_refuses(marker):
    answer, citations = chat.finalize_grounded_answer(f"A pivot. {marker}", CHUNKS)

    assert (answer, citations) == (NOT_FOUND_RESPONSE, [])


@pytest.mark.parametrize(
    "query",
    [
        "What is the source about?",
        "What are the key concepts?",
        "Summarize the main argument",
        "Please summarize this document.",
        "summarise",
        "Give me a brief overview of the sources",
        "What are the main takeaways from these notes?",
        "What is covered in the video?",
        "What does the document focus on?",
    ],
)
def test_questions_about_the_sources_allow_the_local_fallback(query):
    assert chat.SOURCE_OVERVIEW_PATTERN.search(query)


@pytest.mark.parametrize(
    "query",
    [
        "Summarize the French Revolution",
        "Give me an overview of quantum computing",
        "What are the key concepts of the French Revolution?",
        "What is covered by travel insurance?",
        "What is not covered?",
    ],
)
def test_topic_questions_do_not_allow_the_local_fallback(query):
    assert not chat.SOURCE_OVERVIEW_PATTERN.search(query)


class _Retriever:
    def retrieve(self, *_args, **_kwargs):
        return [_chunk("a.pdf", 1)]


class _RefusingLLM:
    async def answer(self, *_args):
        return NOT_FOUND_RESPONSE

    async def stream_answer(self, *_args):
        yield NOT_FOUND_RESPONSE


class _FailingLLM:
    async def stream_answer(self, *_args):
        raise LLMGenerationError("provider outage")
        yield

    async def answer_general(self, *_args):
        raise LLMGenerationError("provider outage")


def _unconfigured():
    raise LLMConfigurationError("GEMINI_API_KEY is not configured")


@pytest.fixture
def vault_id(tmp_path, monkeypatch):
    path = tmp_path / "chat.db"
    database.init_db(path)
    for name in (
        "add_message",
        "create_chat_session",
        "get_chat_session",
        "get_vault",
        "list_chat_sessions",
        "list_messages",
    ):
        monkeypatch.setattr(chat, name, partial(getattr(database, name), database_path=path))
    monkeypatch.setattr(chat, "get_retriever", lambda: _Retriever())
    monkeypatch.setattr(chat, "showcase_answer", lambda *_args: None)
    monkeypatch.setattr(chat, "get_demo_response", lambda _query: None)
    return database.create_vault("Chat", database_path=path)["id"]


def _stream_events(vault_id: int, payload: ChatRequest) -> list[tuple[str, dict]]:
    async def run():
        response = await chat.stream_chat_with_vault(vault_id, payload)
        return "".join([part async for part in response.body_iterator])

    events = []
    for block in asyncio.run(run()).strip().split("\n\n"):
        event, data = block.split("\n", 1)
        events.append((event.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return events


@pytest.mark.parametrize("route", [chat.chat_with_vault, chat.stream_chat_with_vault])
@pytest.mark.parametrize("grounded", [True, False])
def test_missing_llm_configuration_creates_no_session(vault_id, monkeypatch, route, grounded):
    monkeypatch.setattr(chat, "get_llm_service", _unconfigured)

    with pytest.raises(HTTPException) as error:
        asyncio.run(route(vault_id, ChatRequest(query="What is a pivot?", grounded=grounded)))

    assert error.value.status_code == 503
    assert chat.list_chat_sessions(vault_id) == []


@pytest.mark.parametrize("grounded", [True, False])
def test_stream_errors_name_the_session_to_reuse(vault_id, monkeypatch, grounded):
    monkeypatch.setattr(chat, "get_llm_service", lambda: _FailingLLM())
    payload = ChatRequest(query="What is a pivot?", grounded=grounded)

    ((event, data),) = _stream_events(vault_id, payload)

    assert event == "error"
    assert [item["id"] for item in chat.list_chat_sessions(vault_id)] == [data["session_id"]]


def test_off_topic_summary_stays_a_refusal(vault_id, monkeypatch):
    monkeypatch.setattr(chat, "get_llm_service", lambda: _RefusingLLM())
    payload = ChatRequest(query="Summarize the French Revolution")

    assert asyncio.run(chat.chat_with_vault(vault_id, payload))["answer"] == NOT_FOUND_RESPONSE
    assert _stream_events(vault_id, payload)[-1][1]["answer"] == NOT_FOUND_RESPONSE


def test_general_mode_ignores_canned_answers(vault_id, monkeypatch):
    canned = {"answer": "Canned.", "citations": []}
    monkeypatch.setattr(chat, "showcase_answer", lambda *_args: canned)
    monkeypatch.setattr(chat, "get_demo_response", lambda _query: canned)

    class General:
        async def answer_general(self, *_args):
            return "General answer."

    monkeypatch.setattr(chat, "get_llm_service", lambda: General())
    payload = ChatRequest(query="What is the capital of France?", grounded=False)

    result = asyncio.run(chat.chat_with_vault(vault_id, payload))

    assert (result["answer"], result["grounded"]) == ("General answer.", False)
