"""Grounded RAG chat endpoint and citation extraction."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import unicodedata

from db.database import (
    add_message,
    create_chat_session,
    get_chat_session,
    get_vault,
    list_chat_sessions,
    list_messages,
)
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from models.schemas import ChatRequest, ChatResponse, ChatSessionDetail, ChatSessionRead
from services.artifacts import CITATION_PATTERN, expand_grouped_citations
from services.demo_cache import get_demo_response
from services.extractive import extractive_points
from services.llm import (
    NOT_FOUND_RESPONSE,
    GeminiRateLimitError,
    LLMConfigurationError,
    LLMGenerationError,
    get_llm_service,
    safe_error_text,
)
from services.retriever import get_retriever
from services.showcase import showcase_answer

logger = logging.getLogger(__name__)
router = APIRouter(tags=["chat"])
# Broad on purpose: it only earns a failed answer a second model call.
SYNTHESIS_QUERY_PATTERN = re.compile(
    r"\b(key concepts?|main (?:ideas?|themes?|points?)|summari[sz]e|summary|overview|"
    r"what (?:is|was|are|were) (?:covered|discussed)|takeaways?|"
    r"what (?:is|was) (?:this|the) (?:source|document|video) about|"
    r"what (?:does|is) (?:this|the) (?:source|document|video|topic) focus(?:ed)? on|"
    r"topic focus(?:ed)? on)\b",
    re.IGNORECASE,
)
# The local excerpt fallback ignores what was asked, so it is limited to questions that
# are wholly about the sources. "Summarize the French Revolution" must stay a refusal.
_SOURCE_REF = (
    r"(?:(?:(?:the|this|these|that|those|my|our|all|of|a|an|whole|entire|uploaded|indexed|"
    r"added|source)\s+)*(?:sources?|documents?|videos?|files?|uploads?|material|notes|text|"
    r"content|lectures?|pdfs?|transcripts?)|this|these|it|them|everything)"
)
_KEY_POINTS = (
    r"(?:(?:the|some)\s+)?(?:key\s+(?:concepts?|ideas?|points?|takeaways?|findings?)|"
    r"main\s+(?:ideas?|themes?|points?|concepts?|topics?|arguments?|takeaways?)|takeaways?)"
)
_OF_SOURCE = rf"(?:\s+(?:(?:covered|discussed)\s+)?(?:of|in|from|for)\s+{_SOURCE_REF})?"
SOURCE_OVERVIEW_PATTERN = re.compile(
    r"^\W*(?:(?:please|can you|could you)\s+)*(?:"
    rf"(?:summari[sz]e|recap)(?:\s+(?:{_SOURCE_REF}|{_KEY_POINTS}{_OF_SOURCE}))?"
    r"|(?:(?:give|show|write|provide)\s+(?:me\s+)?)?(?:(?:a|an|the)\s+)?"
    rf"(?:(?:brief|short|quick|high[- ]level)\s+)?(?:summary|overview){_OF_SOURCE}"
    rf"|(?:(?:what\s+(?:is|are|were)|list|give me|show me|tell me)\s+)?{_KEY_POINTS}{_OF_SOURCE}"
    rf"|what\s+(?:is|are|was|were)\s+{_SOURCE_REF}\s+about"
    rf"|what\s+(?:is|are|was|were)\s+(?:covered|discussed){_OF_SOURCE}"
    rf"|what\s+(?:topics?\s+)?(?:do|does|is|are)\s+{_SOURCE_REF}\s+"
    r"(?:cover|discuss|focus(?:ed|es)?(?:\s+on)?)"
    rf"|what\s+(?:is|was)\s+(?:the\s+)?(?:main\s+)?topic(?:\s+focus(?:ed)?)?{_OF_SOURCE}"
    r")(?:\s+please)?[\s.?!]*$",
    re.IGNORECASE,
)
# Workspace navigation help, not a content question. Kept deliberately narrow: an
# earlier broad form matched any question containing "where" plus "document", so
# "Where does the document define consensus?" was answered with UI instructions
# instead of the cited answer the source could actually support.
_SOURCE_NOUNS = r"(?:sources?|documents?|videos?|files?|uploads?|originals?)"
# Only determiners and source-describing adjectives may sit between the verb and the
# noun. Allowing arbitrary words made "How do I find the optimal learning rate
# described in the document?" look like a UI question rather than a content one.
_FILLER = r"(?:\s+(?:to|my|the|a|an|all|its|their|original|uploaded|indexed|added|saved|imported))*"
_ACCESS_VERB = r"(?:find|view|open|access|read|locate|download|see)"
# "Where can I find and open the source?" pairs two verbs; treat that as one act.
_ACCESS_VERBS = rf"{_ACCESS_VERB}(?:\s+(?:and|or)\s+{_ACCESS_VERB})?"
SOURCE_ACCESS_PATTERN = re.compile(
    r"^\W*(?:please\s+)?(?:"
    # "Where can I find my documents?" / "How do I open the original file?"
    r"(?:where\s+(?:can|do)\s+i|how\s+(?:can|do)\s+i|can\s+i|show\s+me\s+(?:how\s+to|where))"
    rf"{_FILLER}\s+{_ACCESS_VERBS}{_FILLER}\s+{_SOURCE_NOUNS}"
    r"|"
    # "Where are my source files?" - a locator question with no verb at all.
    rf"where\s+(?:is|are){_FILLER}\s+{_SOURCE_NOUNS}"
    r")\b[^?]{0,20}\??\s*$",
    re.IGNORECASE,
)
SOURCE_ACCESS_RESPONSE = (
    "Open the source from the Sources section in the left sidebar. Select its title to "
    "inspect the indexed page or transcript chunks. For a YouTube source, use Open video; "
    "for an uploaded document, use Download original when available."
)


@router.post("/vaults/{vault_id}/chat", response_model=ChatResponse)
async def chat_with_vault(vault_id: int, payload: ChatRequest) -> dict:
    if get_vault(vault_id) is None:
        raise HTTPException(status_code=404, detail="Vault not found")

    # Reject a foreign session now, but record nothing until the request can be served:
    # a configuration error must not leave an unanswered conversation in history.
    if payload.session_id is not None:
        _resolve_session(vault_id, payload.session_id)

    if SOURCE_ACCESS_PATTERN.search(payload.query):
        session_id = _open_session(vault_id, payload)
        add_message(
            session_id,
            "assistant",
            SOURCE_ACCESS_RESPONSE,
            citations=[],
            grounded=False,
        )
        logger.info("workspace_help_response vault_id=%s type=source_access", vault_id)
        return {
            "answer": SOURCE_ACCESS_RESPONSE,
            "citations": [],
            "session_id": session_id,
            "grounded": False,
        }

    showcase = showcase_answer(vault_id, payload.query) if payload.grounded else None
    if showcase:
        session_id = _open_session(vault_id, payload)
        add_message(session_id, "assistant", showcase["answer"], citations=showcase["citations"])
        return {**showcase, "session_id": session_id, "grounded": True}

    cached = get_demo_response(payload.query) if payload.grounded else None
    if cached:
        session_id = _open_session(vault_id, payload)
        add_message(session_id, "assistant", cached["answer"], citations=cached["citations"])
        return {**cached, "session_id": session_id}

    try:
        if not payload.grounded:
            llm = get_llm_service()
            session_id = _open_session(vault_id, payload)
            history = [item.model_dump() for item in payload.chat_history]
            answer = await llm.answer_general(payload.query, history)
            add_message(
                session_id,
                "assistant",
                answer,
                citations=[],
                grounded=False,
            )
            logger.info("general_ai_answer vault_id=%s session_id=%s", vault_id, session_id)
            return {
                "answer": answer,
                "citations": [],
                "session_id": session_id,
                "grounded": False,
            }

        retriever = await asyncio.to_thread(get_retriever)
        chunks = await asyncio.to_thread(
            retriever.retrieve,
            vault_id,
            payload.query,
            top_k=12,
        )
        llm = get_llm_service() if chunks else None
        session_id = _open_session(vault_id, payload)

        if not chunks:
            answer, citations = NOT_FOUND_RESPONSE, []
        else:
            raw_answer = await llm.answer(payload.query, chunks)
            answer, citations = finalize_grounded_answer(raw_answer, chunks)
            if _should_retry_grounding(payload.query, raw_answer, answer):
                logger.info("grounding_retry vault_id=%s mode=chat", vault_id)
                retried = await llm.answer(_grounding_retry_query(payload.query), chunks)
                answer, citations = finalize_grounded_answer(retried, chunks)
            if answer == NOT_FOUND_RESPONSE and SOURCE_OVERVIEW_PATTERN.search(payload.query):
                logger.info("grounding_local_synthesis vault_id=%s mode=chat", vault_id)
                answer, citations = _local_synthesis_answer(chunks)
    except LLMConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except GeminiRateLimitError as exc:
        raise HTTPException(
            status_code=429,
            detail="Gemini rate limit hit. Retry after the indicated delay.",
            headers={"Retry-After": str(exc.retry_after_seconds)},
        ) from exc
    except LLMGenerationError as exc:
        logger.exception("Gemini generation failed for vault_id=%s", vault_id)
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if answer == NOT_FOUND_RESPONSE and chunks:
        logger.info("grounded_refusal vault_id=%s chunks=%s", vault_id, len(chunks))

    add_message(session_id, "assistant", answer, citations=citations)
    return {
        "answer": answer,
        "citations": citations,
        "session_id": session_id,
        "grounded": True,
    }


@router.get(
    "/vaults/{vault_id}/chat/sessions",
    response_model=list[ChatSessionRead],
)
def get_chat_sessions(vault_id: int) -> list[dict]:
    if get_vault(vault_id) is None:
        raise HTTPException(status_code=404, detail="Vault not found")
    return list_chat_sessions(vault_id)


@router.get(
    "/vaults/{vault_id}/chat/sessions/{session_id}",
    response_model=ChatSessionDetail,
)
def get_chat_session_detail(vault_id: int, session_id: int) -> dict:
    session = get_chat_session(session_id)
    if session is None or int(session["vault_id"]) != vault_id:
        raise HTTPException(status_code=404, detail="Chat session not found in this vault")
    summaries = {item["id"]: item for item in list_chat_sessions(vault_id)}
    return {
        "session": summaries[session_id],
        "messages": list_messages(session_id),
    }


@router.post("/vaults/{vault_id}/chat/stream")
async def stream_chat_with_vault(vault_id: int, payload: ChatRequest) -> StreamingResponse:
    """Stream a validated answer over SSE without exposing ungrounded partial text."""

    if get_vault(vault_id) is None:
        raise HTTPException(status_code=404, detail="Vault not found")
    if payload.session_id is not None:
        _resolve_session(vault_id, payload.session_id)

    if SOURCE_ACCESS_PATTERN.search(payload.query):
        session_id = _open_session(vault_id, payload)
        add_message(
            session_id,
            "assistant",
            SOURCE_ACCESS_RESPONSE,
            citations=[],
            grounded=False,
        )
        logger.info("workspace_help_response vault_id=%s type=source_access", vault_id)

        async def help_events():
            for display_chunk in _display_chunks(SOURCE_ACCESS_RESPONSE):
                yield _sse("token", {"text": display_chunk})
            yield _sse(
                "done",
                {
                    "answer": SOURCE_ACCESS_RESPONSE,
                    "citations": [],
                    "session_id": session_id,
                    "grounded": False,
                },
            )

        return StreamingResponse(help_events(), media_type="text/event-stream")

    if not payload.grounded:
        try:
            general_llm = get_llm_service()
        except LLMConfigurationError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        session_id = _open_session(vault_id, payload)
        history = [item.model_dump() for item in payload.chat_history]

        async def general_events():
            try:
                answer = await general_llm.answer_general(payload.query, history)
                add_message(
                    session_id,
                    "assistant",
                    answer,
                    citations=[],
                    grounded=False,
                )
                logger.info(
                    "general_ai_answer vault_id=%s session_id=%s",
                    vault_id,
                    session_id,
                )
                for display_chunk in _display_chunks(answer):
                    yield _sse("token", {"text": display_chunk})
                yield _sse(
                    "done",
                    {
                        "answer": answer,
                        "citations": [],
                        "session_id": session_id,
                        "grounded": False,
                    },
                )
            except GeminiRateLimitError as exc:
                yield _sse(
                    "error",
                    {
                        "message": "Gemini rate limit reached.",
                        "retry_after": exc.retry_after_seconds,
                        "session_id": session_id,
                    },
                )
            except Exception as exc:
                logger.exception("General AI chat failed for vault_id=%s", vault_id)
                yield _sse("error", {"message": safe_error_text(exc), "session_id": session_id})

        return StreamingResponse(general_events(), media_type="text/event-stream")

    showcase = showcase_answer(vault_id, payload.query)
    if showcase:
        session_id = _open_session(vault_id, payload)
        add_message(session_id, "assistant", showcase["answer"], citations=showcase["citations"])

        async def showcase_events():
            for display_chunk in _display_chunks(showcase["answer"]):
                yield _sse("token", {"text": display_chunk})
            yield _sse(
                "done",
                {**showcase, "session_id": session_id, "grounded": True},
            )

        return StreamingResponse(showcase_events(), media_type="text/event-stream")

    cached = get_demo_response(payload.query)
    if cached:
        session_id = _open_session(vault_id, payload)
        add_message(session_id, "assistant", cached["answer"], citations=cached["citations"])

        async def cached_events():
            for display_chunk in _display_chunks(cached["answer"]):
                yield _sse("token", {"text": display_chunk})
            yield _sse(
                "done",
                {**cached, "session_id": session_id, "grounded": True},
            )

        return StreamingResponse(cached_events(), media_type="text/event-stream")

    retriever = await asyncio.to_thread(get_retriever)
    chunks = await asyncio.to_thread(
        retriever.retrieve,
        vault_id,
        payload.query,
        top_k=12,
    )
    try:
        llm = get_llm_service() if chunks else None
    except LLMConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    session_id = _open_session(vault_id, payload)

    async def events():
        try:
            if chunks and llm:
                parts = [part async for part in llm.stream_answer(payload.query, chunks)]
                raw_answer = "".join(parts)
            else:
                raw_answer = NOT_FOUND_RESPONSE
            answer, citations = finalize_grounded_answer(raw_answer, chunks)
            if chunks and llm and _should_retry_grounding(payload.query, raw_answer, answer):
                logger.info("grounding_retry vault_id=%s mode=stream", vault_id)
                retried = await llm.answer(_grounding_retry_query(payload.query), chunks)
                answer, citations = finalize_grounded_answer(retried, chunks)
            if (
                answer == NOT_FOUND_RESPONSE
                and chunks
                and SOURCE_OVERVIEW_PATTERN.search(payload.query)
            ):
                logger.info("grounding_local_synthesis vault_id=%s mode=stream", vault_id)
                answer, citations = _local_synthesis_answer(chunks)
            if answer == NOT_FOUND_RESPONSE and chunks:
                logger.info(
                    "grounded_refusal vault_id=%s chunks=%s raw_refusal=%s marker_count=%s",
                    vault_id,
                    len(chunks),
                    raw_answer.strip() == NOT_FOUND_RESPONSE,
                    len(list(CITATION_PATTERN.finditer(raw_answer))),
                )
            add_message(session_id, "assistant", answer, citations=citations)
            for display_chunk in _display_chunks(answer):
                yield _sse("token", {"text": display_chunk})
            yield _sse(
                "done",
                {
                    "answer": answer,
                    "citations": citations,
                    "session_id": session_id,
                    "grounded": True,
                },
            )
        except GeminiRateLimitError as exc:
            yield _sse(
                "error",
                {
                    "message": "Gemini rate limit reached.",
                    "retry_after": exc.retry_after_seconds,
                    "session_id": session_id,
                },
            )
        except Exception as exc:
            logger.exception("Streaming chat failed for vault_id=%s", vault_id)
            yield _sse("error", {"message": safe_error_text(exc), "session_id": session_id})

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _sse(event: str, payload: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _display_chunks(answer: str, size: int = 32) -> list[str]:
    return [answer[index : index + size] for index in range(0, len(answer), size)]


def _should_retry_grounding(query: str, raw_answer: str, final_answer: str) -> bool:
    if final_answer != NOT_FOUND_RESPONSE:
        return False
    return raw_answer.strip() != NOT_FOUND_RESPONSE or bool(
        SYNTHESIS_QUERY_PATTERN.search(query)
    )


def _grounding_retry_query(query: str) -> str:
    return (
        f"{query}\n\nThis is a source-synthesis question. Identify information explicitly present "
        "in the retrieved chunks, organize it clearly, and cite every point using the exact "
        "source filename and page in [filename, p.N] format. Refuse only if none of the "
        "retrieved chunks contain information relevant to the question."
    )


def _local_synthesis_answer(chunks: list[dict]) -> tuple[str, list[dict]]:
    """Provide a guaranteed source-only answer for broad overview questions."""

    points = extractive_points(chunks, max_points=5)
    if not points:
        return NOT_FOUND_RESPONSE, []
    lines = ["Key concepts found in the source documents:"]
    for point in points:
        metadata = point["metadata"]
        filename = str(metadata.get("filename") or "source")
        page_num = int(metadata.get("page_num") or 1)
        lines.append(f"- {point['text']} [{filename}, p.{page_num}]")
    return finalize_grounded_answer("\n".join(lines), chunks)


def _normalize_filename(filename: str) -> str:
    normalized = unicodedata.normalize("NFKC", filename)
    return " ".join(normalized.split()).strip().casefold()


def _citation_key(filename: str, page_num: int | str) -> tuple[str, int]:
    return _normalize_filename(filename), int(page_num)


def extract_citations(answer: str, chunks: list[dict]) -> list[dict]:
    """Resolve tolerant citation markers against retrieved source metadata."""

    emitted_keys = {
        _citation_key(match.group("filename"), match.group("page"))
        for match in CITATION_PATTERN.finditer(answer)
    }
    citations: list[dict] = []
    seen: set[tuple[str, int]] = set()

    for chunk in chunks:
        metadata = chunk.get("metadata") or {}
        filename = metadata.get("filename")
        page_num = metadata.get("page_num")
        if filename is None or page_num is None:
            continue
        key = _citation_key(str(filename), page_num)
        if key not in emitted_keys or key in seen:
            continue
        citations.append(
            {
                "filename": str(filename),
                "page_num": int(page_num),
                "chunk_text": str(chunk.get("text", "")),
            }
        )
        seen.add(key)
    return citations


def finalize_grounded_answer(answer: str, chunks: list[dict]) -> tuple[str, list[dict]]:
    """Canonicalize resolved citations and refuse any unresolved marker."""

    if answer.strip() == NOT_FOUND_RESPONSE:
        return NOT_FOUND_RESPONSE, []
    answer = expand_grouped_citations(answer)

    available: dict[tuple[str, int], tuple[str, int]] = {}
    for chunk in chunks:
        metadata = chunk.get("metadata") or {}
        if metadata.get("filename") is None or metadata.get("page_num") is None:
            continue
        filename = str(metadata["filename"])
        page_num = int(metadata["page_num"])
        available[_citation_key(filename, page_num)] = (filename, page_num)

    matches = list(CITATION_PATTERN.finditer(answer))
    emitted_keys = {
        _citation_key(match.group("filename"), match.group("page")) for match in matches
    }
    if not emitted_keys or not emitted_keys.issubset(available):
        return NOT_FOUND_RESPONSE, []

    citations = extract_citations(answer, chunks)
    if not citations:
        return NOT_FOUND_RESPONSE, []

    def canonical_marker(match: re.Match) -> str:
        key = _citation_key(match.group("filename"), match.group("page"))
        filename, page_num = available[key]
        return f"[{filename}, p.{page_num}]"

    return CITATION_PATTERN.sub(canonical_marker, answer), citations


def _open_session(vault_id: int, payload: ChatRequest) -> int:
    """Create or reuse the conversation and record the incoming question in it."""

    session_id, is_new_session = _resolve_session(vault_id, payload.session_id)
    if is_new_session:
        for history_item in payload.chat_history:
            add_message(session_id, history_item.role, history_item.content)
    add_message(session_id, "user", payload.query)
    return session_id


def _resolve_session(vault_id: int, requested_session_id: int | None) -> tuple[int, bool]:
    if requested_session_id is None:
        return int(create_chat_session(vault_id)["id"]), True

    session = get_chat_session(requested_session_id)
    if session is None or int(session["vault_id"]) != vault_id:
        raise HTTPException(status_code=404, detail="Chat session not found in this vault")
    return requested_session_id, False
