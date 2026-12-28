"""Grounded Gemini wrapper with citation formatting and rate-limit retries."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import threading
from typing import Any

import google.generativeai as genai
import httpx
from google.api_core.exceptions import (
    GoogleAPICallError,
    NotFound,
    ResourceExhausted,
    ServiceUnavailable,
)

GENERAL_SYSTEM_PROMPT = (
    "You are a helpful general AI assistant. Answer clearly and honestly. You may use "
    "general model knowledge. Do not pretend that an answer came from the user's source "
    "documents, and do not fabricate source citations."
)

SYSTEM_PROMPT = (
    "You are a knowledge assistant. Answer ONLY using the retrieved context chunks "
    "provided.\n"
    "Each chunk is labeled with [SOURCE: filename, PAGE: N].\n"
    "For every factual claim, include the citation in format [filename, p.N].\n"
    'If the answer is not present in any chunk, respond exactly: "Not found in source '
    'documents."\n'
    "Do NOT use any prior knowledge or training data."
)

NOT_FOUND_RESPONSE = "Not found in source documents."
NO_TEXT_MESSAGE = "Gemini returned no usable text (possibly safety-blocked)"
# No provider has a built-in model: the user types one in Settings.
PROVIDER_CONFIG = {
    "openrouter": {
        "name": "OpenRouter",
        "key": "OPENROUTER_API_KEY",
        "model": "OPENROUTER_MODEL",
        "url": "https://openrouter.ai/api/v1/chat/completions",
    },
    "openai": {
        "name": "OpenAI",
        "key": "OPENAI_API_KEY",
        "model": "OPENAI_MODEL",
        "url": "https://api.openai.com/v1/chat/completions",
    },
    "anthropic": {
        "name": "Anthropic Claude",
        "key": "ANTHROPIC_API_KEY",
        "model": "ANTHROPIC_MODEL",
        "url": "https://api.anthropic.com/v1/messages",
    },
    "xai": {
        "name": "xAI Grok",
        "key": "XAI_API_KEY",
        "model": "XAI_MODEL",
        "url": "https://api.x.ai/v1/chat/completions",
    },
}
logger = logging.getLogger(__name__)


_SECRET_PATTERN = re.compile(
    r"(?i)((?:api[_-]?key|key|access_token|token|authorization)\s*[=:]\s*)([^\s&'\"]+)"
)
_BEARER_PATTERN = re.compile(r"(?i)(bearer\s+)([^\s'\"]+)")
_KEYLIKE_PATTERN = re.compile(r"\b(?:AIza|sk-|sk-ant-|xai-|or-)[A-Za-z0-9_\-]{8,}")


def redact_secrets(text: str) -> str:
    """Strip credential material from text before it leaves the process.

    Provider SDKs put the full request URL into their error strings, and for Gemini
    that URL carries ``?key=<api key>``. Those messages are surfaced to the browser
    as an HTTP detail and an SSE error payload, so they are redacted at the source
    rather than relying on the log filter, which only covers log records.
    """

    redacted = _SECRET_PATTERN.sub(r"\1[REDACTED]", text)
    redacted = _BEARER_PATTERN.sub(r"\1[REDACTED]", redacted)
    return _KEYLIKE_PATTERN.sub("[REDACTED]", redacted)


def safe_error_text(exc: BaseException) -> str:
    """Render an exception for user-facing surfaces without leaking credentials."""

    return redact_secrets(str(exc)) or type(exc).__name__


class LLMConfigurationError(RuntimeError):
    pass


class GeminiRateLimitError(RuntimeError):
    def __init__(self, message: str, *, retry_after_seconds: int) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class LLMGenerationError(RuntimeError):
    pass


class GeminiService:
    def __init__(
        self,
        *,
        api_key: str | None = None,
        model_name: str | None = None,
        provider: str | None = None,
        max_retries: int = 3,
        base_backoff_seconds: float = 1.0,
        model: Any | None = None,
    ) -> None:
        self.provider = (provider or os.getenv("AI_PROVIDER", "gemini")).lower()
        if self.provider == "codex":
            self.api_key = None
            self.model_name = "Codex default"
            self.model = self._general_model = None
            return
        if self.provider not in {"gemini", *PROVIDER_CONFIG}:
            raise LLMConfigurationError(f"Unsupported AI provider: {self.provider}")
        self.max_retries = max_retries
        self.base_backoff_seconds = base_backoff_seconds

        config = (
            {"name": "Google Gemini", "key": "GEMINI_API_KEY", "model": "GEMINI_MODEL"}
            if self.provider == "gemini"
            else PROVIDER_CONFIG[self.provider]
        )
        self.api_key = api_key or os.getenv(config["key"])
        self.model_name = (model_name or os.getenv(config["model"], "")).strip()

        if model is not None:
            self.model = model
            self._general_model = model
            return
        if not self.api_key:
            raise LLMConfigurationError(f"{config['key']} is not configured")
        if not self.model_name:
            raise LLMConfigurationError(f"Enter a model name for {config['name']} in Settings.")

        if self.provider == "gemini":
            genai.configure(api_key=self.api_key)
            self.model = self._create_model(self.model_name)
            self._general_model = self._create_general_model(self.model_name)
        else:
            self.model = None
            self._general_model = None

    def _missing_model_message(self) -> str:
        return (
            f"Gemini model '{self.model_name}' was not found. "
            "Enter a model name available to your API key in Settings."
        )

    @staticmethod
    def _create_model(model_name: str):
        return genai.GenerativeModel(
            model_name=model_name,
            system_instruction=SYSTEM_PROMPT,
            generation_config={
                "temperature": 0.0,
                "max_output_tokens": 4096,
            },
        )

    @staticmethod
    def _create_general_model(model_name: str):
        return genai.GenerativeModel(
            model_name=model_name,
            system_instruction=GENERAL_SYSTEM_PROMPT,
            generation_config={"temperature": 0.3, "max_output_tokens": 4096},
        )

    async def answer(self, query: str, chunks: list[dict]) -> str:
        if not query.strip():
            raise ValueError("Query cannot be empty")
        if not chunks:
            return NOT_FOUND_RESPONSE
        return await self._generate(build_user_prompt(query, chunks))

    async def generate_from_context(self, instruction: str, chunks: list[dict]) -> str:
        """Run a longer grounded generation task such as a study artifact."""

        if not instruction.strip():
            raise ValueError("Instruction cannot be empty")
        if not chunks:
            return NOT_FOUND_RESPONSE
        prompt = (
            f"Context Chunks:\n{format_context_chunks(chunks)}\n\n"
            f"Task:\n{instruction.strip()}"
        )
        return await self._generate(prompt)

    async def answer_general(self, query: str, history: list[dict] | None = None) -> str:
        if not query.strip():
            raise ValueError("Query cannot be empty")
        prompt = _build_general_prompt(query, history or [])
        if self.provider != "gemini":
            return await self._generate_external(
                prompt,
                system_prompt=GENERAL_SYSTEM_PROMPT,
                temperature=0.3,
            )
        for attempt in range(self.max_retries + 1):
            try:
                response = await self._general_model.generate_content_async(prompt)
                text = _response_text(response)
                return text or "I could not produce an answer."
            except Exception as exc:
                if isinstance(exc, NotFound):
                    raise LLMGenerationError(self._missing_model_message()) from exc
                if _is_rate_limit_error(exc):
                    delay = max(1, round(self.base_backoff_seconds * (2**attempt)))
                    if attempt >= self.max_retries:
                        raise GeminiRateLimitError(
                            "Gemini rate limit reached after retries",
                            retry_after_seconds=delay,
                        ) from exc
                    await asyncio.sleep(delay)
                    continue
                if isinstance(exc, ServiceUnavailable) and attempt < self.max_retries:
                    await asyncio.sleep(self.base_backoff_seconds * (2**attempt))
                    continue
                if isinstance(exc, GoogleAPICallError):
                    raise LLMGenerationError(
                        f"Gemini API request failed: {safe_error_text(exc)}"
                    ) from exc
                raise LLMGenerationError(
                    f"Gemini generation failed: {safe_error_text(exc)}"
                ) from exc
        raise LLMGenerationError("Gemini generation ended without a response")

    async def test_connection(self) -> str:
        prompt = "Connection test. Reply with exactly OK and no other text."
        if self.provider == "gemini":
            try:
                response = await self._general_model.generate_content_async(prompt)
            except NotFound as exc:
                raise LLMGenerationError(self._missing_model_message()) from exc
            reply = _response_text(response)
        else:
            reply = await self._generate_external(
                prompt, system_prompt="Follow the user's connection test instruction.",
                temperature=0.0, connection_test=True,
            )
        if not reply:
            raise LLMGenerationError("The provider returned an empty reply.")
        return reply

    async def stream_answer(self, query: str, chunks: list[dict]):
        """Yield Gemini chunks; the API buffers them for citation validation."""

        if not chunks:
            yield NOT_FOUND_RESPONSE
            return
        prompt = build_user_prompt(query, chunks)
        if self.provider != "gemini":
            yield await self._generate_external(
                prompt,
                system_prompt=SYSTEM_PROMPT,
                temperature=0.0,
            )
            return
        for attempt in range(self.max_retries + 1):
            emitted = False
            # Whitespace between chunks is part of the answer; only its two ends are trimmed.
            pending = ""
            try:
                stream = await self.model.generate_content_async(prompt, stream=True)
                async for response_chunk in stream:
                    pending += _stream_chunk_text(response_chunk)
                    text = pending.rstrip()
                    if not text:
                        continue
                    pending = pending[len(text) :]
                    if not emitted:
                        text = text.lstrip()
                        emitted = True
                    yield text
            except Exception as exc:
                if emitted:
                    raise LLMGenerationError(
                        f"Gemini stream interrupted: {safe_error_text(exc)}"
                    ) from exc
                if isinstance(exc, NotFound):
                    raise LLMGenerationError(self._missing_model_message()) from exc
                if _is_rate_limit_error(exc) and attempt < self.max_retries:
                    await asyncio.sleep(self.base_backoff_seconds * (2**attempt))
                    continue
                if _is_rate_limit_error(exc):
                    raise GeminiRateLimitError(
                        "Gemini rate limit reached after retries",
                        retry_after_seconds=max(1, round(self.base_backoff_seconds * (2**attempt))),
                    ) from exc
                if isinstance(exc, ServiceUnavailable) and attempt < self.max_retries:
                    await asyncio.sleep(self.base_backoff_seconds * (2**attempt))
                    continue
                raise LLMGenerationError(
                    f"Gemini streaming failed: {safe_error_text(exc)}"
                ) from exc
            else:
                if not emitted:
                    raise LLMGenerationError(NO_TEXT_MESSAGE)
                return

    async def _generate_external(
        self,
        prompt: str,
        *,
        system_prompt: str,
        temperature: float,
        connection_test: bool = False,
    ) -> str:
        if self.provider == "codex":
            from services import codex_local

            try:
                return await codex_local.generate(system_prompt, prompt)
            except codex_local.CodexError as exc:
                raise LLMGenerationError(str(exc)) from None
        config = PROVIDER_CONFIG[self.provider]
        for attempt in range(self.max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=120.0) as client:
                    if self.provider == "anthropic":
                        response = await client.post(
                            config["url"],
                            headers={
                                "x-api-key": self.api_key,
                                "anthropic-version": "2023-06-01",
                                "content-type": "application/json",
                            },
                            json={
                                # No temperature: Claude 4.7 and later reject it.
                                "model": self.model_name,
                                "max_tokens": 4096,
                                "system": system_prompt,
                                "messages": [{"role": "user", "content": prompt}],
                            },
                        )
                    else:
                        headers = {
                            "Authorization": f"Bearer {self.api_key}",
                            "Content-Type": "application/json",
                        }
                        if self.provider == "openrouter":
                            headers.update(
                                {
                                    "HTTP-Referer": "http://localhost:8000",
                                    "X-Title": "Memory Palace",
                                }
                            )
                        response = await client.post(
                            config["url"],
                            headers=headers,
                            json={
                                "model": self.model_name,
                                "temperature": temperature,
                                "max_tokens": 4096,
                                "messages": [
                                    {"role": "system", "content": system_prompt},
                                    {"role": "user", "content": prompt},
                                ],
                            },
                        )

                if response.status_code == 429:
                    delay = max(1, round(self.base_backoff_seconds * (2**attempt)))
                    if attempt >= self.max_retries:
                        raise GeminiRateLimitError(
                            f"{self.provider} rate limit reached after retries",
                            retry_after_seconds=delay,
                        )
                    await asyncio.sleep(delay)
                    continue
                if response.status_code >= 500 and attempt < self.max_retries:
                    await asyncio.sleep(self.base_backoff_seconds * (2**attempt))
                    continue
                status = response.status_code
                if 400 <= status < 500 and status != 408:
                    # A rejected request fails the same way every time.
                    if status in {401, 403}:
                        message = f"{self.provider} authentication failed. Check its API key."
                    elif status == 404:
                        message = (
                            f"{self.provider} model '{self.model_name}' was not found. "
                            "Enter a model available to that provider in Settings."
                        )
                    elif status == 402:
                        message = (
                            f"{self.provider} has no credit for model '{self.model_name}'. "
                            "Add credit or choose a free model."
                        )
                    else:
                        message = f"{self.provider} rejected the request (HTTP {status})."
                    detail = _provider_error_detail(response, self.api_key)
                    if detail:
                        message = f"{message} Provider said: {detail}"
                    raise LLMGenerationError(message)
                response.raise_for_status()
                payload = response.json()
                # Parsing happens outside the retry-eligible block: a response whose
                # shape does not match is a deterministic failure, and re-running
                # generation for it billed the same prompt up to four times.
                try:
                    if self.provider == "anthropic":
                        text = "".join(
                            str(item.get("text", ""))
                            for item in payload.get("content", [])
                            if item.get("type") == "text"
                        )
                    else:
                        content = payload["choices"][0]["message"]["content"]
                        if isinstance(content, list):
                            text = "".join(
                                str(item.get("text", ""))
                                for item in content
                                if isinstance(item, dict)
                            )
                        else:
                            text = str(content or "")
                except (KeyError, IndexError, TypeError, AttributeError) as exc:
                    raise LLMGenerationError(
                        f"{self.provider} returned an unexpected response shape "
                        f"({type(exc).__name__})."
                    ) from exc
                return text.strip() or ("" if connection_test else NOT_FOUND_RESPONSE)
            except GeminiRateLimitError:
                raise
            except LLMGenerationError:
                raise
            except (httpx.HTTPError, ValueError) as exc:
                # Transport failures and undecodable JSON are worth another attempt.
                if attempt < self.max_retries:
                    await asyncio.sleep(self.base_backoff_seconds * (2**attempt))
                    continue
                raise LLMGenerationError(
                    f"{self.provider} API request failed: {type(exc).__name__}"
                ) from exc
        raise LLMGenerationError(f"{self.provider} generation ended without a response")

    async def _generate(self, prompt: str) -> str:
        if self.provider != "gemini":
            return await self._generate_external(
                prompt,
                system_prompt=SYSTEM_PROMPT,
                temperature=0.0,
            )
        for attempt in range(self.max_retries + 1):
            try:
                response = await self.model.generate_content_async(prompt)
                text = _response_text(response)
                return text or NOT_FOUND_RESPONSE
            except Exception as exc:
                if isinstance(exc, NotFound):
                    raise LLMGenerationError(self._missing_model_message()) from exc
                if _is_rate_limit_error(exc):
                    delay = max(1, round(self.base_backoff_seconds * (2**attempt)))
                    if attempt >= self.max_retries:
                        raise GeminiRateLimitError(
                            "Gemini rate limit reached after retries",
                            retry_after_seconds=delay,
                        ) from exc
                    await asyncio.sleep(delay)
                    continue

                if isinstance(exc, ServiceUnavailable) and attempt < self.max_retries:
                    await asyncio.sleep(self.base_backoff_seconds * (2**attempt))
                    continue
                if isinstance(exc, GoogleAPICallError):
                    raise LLMGenerationError(
                        f"Gemini API request failed: {safe_error_text(exc)}"
                    ) from exc
                raise LLMGenerationError(
                    f"Gemini generation failed: {safe_error_text(exc)}"
                ) from exc

        raise LLMGenerationError("Gemini generation ended without a response")


def format_context_chunks(chunks: list[dict]) -> str:
    formatted: list[str] = []
    for chunk in chunks:
        metadata = chunk.get("metadata") or {}
        filename = metadata.get("filename")
        page_num = metadata.get("page_num")
        text = str(chunk.get("text", "")).strip()
        if filename is None or page_num is None:
            raise ValueError("Retrieved chunk lost filename or page_num metadata")
        if not text:
            continue
        formatted.append(f"[SOURCE: {filename}, PAGE: {page_num}]\n{text}")
    return "\n\n".join(formatted)


def build_user_prompt(query: str, chunks: list[dict]) -> str:
    formatted_chunks = format_context_chunks(chunks)
    return f"Context Chunks:\n{formatted_chunks}\n\nQuestion: {query.strip()}"


def _build_general_prompt(query: str, history: list[dict]) -> str:
    recent = history[-10:]
    conversation = "\n".join(
        f"{str(item.get('role', 'user')).upper()}: {str(item.get('content', ''))[:4000]}"
        for item in recent
    )
    if conversation:
        return f"Conversation so far:\n{conversation}\n\nUSER: {query.strip()}"
    return query.strip()


def _provider_error_detail(response: Any, api_key: str | None) -> str:
    """The provider's own explanation of a rejected request, safe to show."""

    try:
        payload = response.json()
        error = payload.get("error") or payload.get("message")
        if isinstance(error, dict):
            error = error.get("message")
    except (AttributeError, ValueError):
        return ""
    if not isinstance(error, str):
        return ""
    if api_key:
        error = error.replace(api_key, "[REDACTED]")
    # Redact before truncating so a cut cannot leave part of a key unrecognisable.
    return " ".join(redact_secrets(error).split())[:300]


def _part_texts(response: Any) -> str | None:
    """Unstripped text of a Gemini response or chunk, or None if it has no parts.

    ``response.text`` raises unless there is exactly one part, which a closing
    stream chunk and a multi-part answer both break.
    """

    candidates = getattr(response, "candidates", None)
    if candidates is None:
        return str(response.text)
    if not candidates:
        return None
    parts = candidates[0].content.parts
    if not parts:
        return None
    return "".join(getattr(part, "text", "") for part in parts)


def _stream_chunk_text(chunk: Any) -> str:
    try:
        text = _part_texts(chunk)
        if text is None:
            candidates = getattr(chunk, "candidates", None)
            # 0 unspecified, 1 stop, 2 max tokens. Anything else cut the answer off.
            if candidates and int(getattr(candidates[0], "finish_reason", 0)) > 2:
                raise LLMGenerationError(NO_TEXT_MESSAGE)
    except (AttributeError, ValueError) as exc:
        raise LLMGenerationError(NO_TEXT_MESSAGE) from exc
    return text or ""


def _response_text(response: Any) -> str:
    try:
        text = _part_texts(response)
    except (AttributeError, ValueError) as exc:
        raise LLMGenerationError(NO_TEXT_MESSAGE) from exc
    if text is None:
        raise LLMGenerationError(NO_TEXT_MESSAGE)
    return text.strip()


def _is_rate_limit_error(exc: Exception) -> bool:
    return isinstance(exc, ResourceExhausted) or "429" in str(exc)


_llm_service: GeminiService | None = None
_llm_lock = threading.Lock()


def get_llm_service() -> GeminiService:
    global _llm_service
    if _llm_service is None:
        with _llm_lock:
            if _llm_service is None:
                _llm_service = GeminiService()
    return _llm_service


def reset_llm_service() -> None:
    """Clear the cached Gemini client after local settings change."""

    global _llm_service
    with _llm_lock:
        _llm_service = None
