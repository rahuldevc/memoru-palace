"""Regression tests for user-typed models and provider error handling."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import httpx
import pytest
from dotenv import dotenv_values
from google.api_core.exceptions import NotFound, ServiceUnavailable
from models.schemas import AppSettingsUpdate
from services import llm
from services import settings as settings_service

CHUNKS = [{"text": "A fact.", "metadata": {"filename": "My Notes.pdf", "page_num": 1}}]
MODEL_VARIABLES = {
    "gemini": ("GEMINI_MODEL", "Google Gemini"),
    "openrouter": ("OPENROUTER_MODEL", "OpenRouter"),
    "openai": ("OPENAI_MODEL", "OpenAI"),
    "anthropic": ("ANTHROPIC_MODEL", "Anthropic Claude"),
    "xai": ("XAI_MODEL", "xAI Grok"),
}


def chunk(*texts, finish_reason=0):
    parts = [SimpleNamespace(text=text) for text in texts]
    candidate = SimpleNamespace(
        content=SimpleNamespace(parts=parts), finish_reason=finish_reason
    )
    return SimpleNamespace(candidates=[candidate])


class Model:
    """Replays one outcome per call: an exception, or a list of stream chunks."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)

    async def generate_content_async(self, _prompt, *, stream=False):
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        if not stream:
            return outcome

        async def chunks():
            for item in outcome:
                yield item

        return chunks()


def stream(service):
    async def collect():
        return [part async for part in service.stream_answer("Why?", CHUNKS)]

    return asyncio.run(collect())


@pytest.mark.parametrize("provider", MODEL_VARIABLES)
@pytest.mark.parametrize("value", [None, "", "  "])
def test_blank_model_is_a_clear_configuration_error(monkeypatch, provider, value):
    variable, name = MODEL_VARIABLES[provider]
    monkeypatch.delenv(variable, raising=False)
    if value is not None:
        monkeypatch.setenv(variable, value)

    with pytest.raises(llm.LLMConfigurationError) as error:
        llm.GeminiService(provider=provider, api_key="test-key")

    assert str(error.value) == f"Enter a model name for {name} in Settings."


def test_blank_models_can_be_saved_and_no_default_is_returned(monkeypatch, tmp_path):
    env_path = tmp_path / ".env"
    monkeypatch.setattr(settings_service, "ENV_PATH", env_path)
    monkeypatch.setenv("LOG_FILE", str(tmp_path / "settings.log"))
    for variable, _name in MODEL_VARIABLES.values():
        monkeypatch.delenv(variable, raising=False)

    before = settings_service.get_app_settings()
    saved = settings_service.update_app_settings(
        AppSettingsUpdate(openrouter_model="vendor/typed", gemini_model="")
    )

    assert [getattr(before, f"{name}_model") for name in MODEL_VARIABLES] == [""] * 5
    assert saved.openrouter_model == "vendor/typed"
    assert saved.gemini_model == ""
    assert dotenv_values(env_path)["GEMINI_MODEL"] == ""


def test_non_ascii_path_with_space_survives_dotenv(monkeypatch, tmp_path):
    env_path = tmp_path / ".env"
    monkeypatch.setattr(settings_service, "ENV_PATH", env_path)
    value = "C:\\Users\\Jos\u00e9\\My Docs\\palace.db"

    settings_service._write_env({"DATABASE_PATH": value})

    assert dotenv_values(env_path)["DATABASE_PATH"] == value


def test_stream_keeps_inner_whitespace_and_skips_partless_chunks():
    model = Model(
        [chunk("  Uses a pivot. [My "), chunk("Notes.pdf,", " p.1]\n"), chunk(finish_reason=1)]
    )

    parts = stream(llm.GeminiService(model=model, model_name="typed"))

    assert "".join(parts) == "Uses a pivot. [My Notes.pdf, p.1]"


@pytest.mark.parametrize(
    "chunks", [[chunk(finish_reason=1)], [chunk("Half "), chunk(finish_reason=3)]]
)
def test_stream_without_text_or_cut_off_is_an_error(chunks):
    service = llm.GeminiService(model=Model(chunks), model_name="typed")

    with pytest.raises(llm.LLMGenerationError, match="no usable text"):
        stream(service)


def test_stream_retries_service_unavailable():
    model = Model(ServiceUnavailable("overloaded"), [chunk("Done")])
    service = llm.GeminiService(model=model, model_name="typed", base_backoff_seconds=0)

    assert stream(service) == ["Done"]


@pytest.mark.parametrize(
    "call",
    [
        lambda service: service.answer("Why?", CHUNKS),
        lambda service: service.answer_general("Why?"),
        lambda service: service.test_connection(),
    ],
)
def test_missing_gemini_model_is_reported_not_replaced(call):
    service = llm.GeminiService(model=Model(NotFound("no such model")), model_name="typed")

    with pytest.raises(llm.LLMGenerationError, match="'typed' was not found"):
        asyncio.run(call(service))
    assert service.model_name == "typed"


def test_missing_gemini_model_is_reported_while_streaming():
    service = llm.GeminiService(model=Model(NotFound("no such model")), model_name="typed")

    with pytest.raises(llm.LLMGenerationError, match="'typed' was not found"):
        stream(service)


@pytest.mark.parametrize(
    ("provider", "status", "body"),
    [
        ("openai", 400, {"error": {"message": "prompt too long for secret-key-123 " + "x" * 900}}),
        ("openrouter", 402, {"error": {"message": "prompt too long"}}),
        ("xai", 422, {"error": "prompt too long"}),
        ("anthropic", 400, {"error": {"message": "prompt too long"}}),
    ],
)
def test_rejected_request_is_sent_once_with_the_provider_reason(
    monkeypatch, provider, status, body
):
    sent = []

    def handler(request):
        sent.append(request)
        return httpx.Response(status, json=body)

    client = httpx.AsyncClient
    monkeypatch.setattr(
        llm.httpx,
        "AsyncClient",
        lambda **_kwargs: client(transport=httpx.MockTransport(handler)),
    )
    service = llm.GeminiService(provider=provider, api_key="secret-key-123", model_name="typed")

    with pytest.raises(llm.LLMGenerationError) as error:
        asyncio.run(service.answer("Why?", CHUNKS))

    message = str(error.value)
    assert len(sent) == 1
    assert "prompt too long" in message
    assert "secret-key-123" not in message
    assert len(message) < 500
    if provider == "anthropic":
        assert b"temperature" not in sent[0].content
