"""Local settings persistence and secret-masking checks."""

from __future__ import annotations

import json

from models.schemas import AppSettingsUpdate
from services import settings as settings_service


def test_settings_update_masks_key_and_reports_restart_fields(monkeypatch, tmp_path):
    env_path = tmp_path / ".env"
    env_path.write_text("GEMINI_API_KEY=\nGEMINI_MODEL=old-model\n", encoding="utf-8")
    monkeypatch.setattr(settings_service, "ENV_PATH", env_path)
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GEMINI_MODEL", "old-model")
    monkeypatch.setenv("LOG_FILE", str(tmp_path / "settings.log"))

    result = settings_service.update_app_settings(
        AppSettingsUpdate(
            gemini_api_key="super-secret-key-value",
            gemini_model="gemini-test-model",
            max_upload_bytes=100 * 1024 * 1024,
        )
    )

    serialized = json.dumps(result.model_dump())
    assert "super-secret-key-value" not in serialized
    assert result.gemini_key_configured is True
    assert result.gemini_key_hint.startswith("supe")
    assert result.gemini_model == "gemini-test-model"
    assert "max_upload_bytes" in result.restart_required
    persisted = env_path.read_text(encoding="utf-8")
    assert "GEMINI_API_KEY=super-secret-key-value" in persisted
    assert "GEMINI_MODEL=gemini-test-model" in persisted


def test_settings_support_external_provider_without_exposing_key(monkeypatch, tmp_path):
    env_path = tmp_path / ".env"
    env_path.write_text("AI_PROVIDER=gemini\nOPENROUTER_API_KEY=\n", encoding="utf-8")
    monkeypatch.setattr(settings_service, "ENV_PATH", env_path)
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("OPENROUTER_API_KEY", "")

    result = settings_service.update_app_settings(
        AppSettingsUpdate(
            ai_provider="openrouter",
            openrouter_api_key="external-secret",
            openrouter_model="provider/model",
        )
    )

    assert result.ai_provider == "openrouter"
    assert result.openrouter_key_configured is True
    assert "external-secret" not in result.model_dump_json()
    assert "OPENROUTER_API_KEY=external-secret" in env_path.read_text(encoding="utf-8")


def test_settings_can_clear_gemini_key(monkeypatch, tmp_path):
    env_path = tmp_path / ".env"
    env_path.write_text("GEMINI_API_KEY=existing-key\n", encoding="utf-8")
    monkeypatch.setattr(settings_service, "ENV_PATH", env_path)
    monkeypatch.setenv("GEMINI_API_KEY", "existing-key")

    result = settings_service.update_app_settings(
        AppSettingsUpdate(clear_gemini_api_key=True)
    )

    assert result.gemini_key_configured is False
    assert "GEMINI_API_KEY=\n" in env_path.read_text(encoding="utf-8")
