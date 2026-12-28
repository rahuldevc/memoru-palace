"""Local-only application settings endpoints."""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, HTTPException
from models.schemas import AppSettingsRead, AppSettingsUpdate
from services.llm import (
    LLMConfigurationError,
    LLMGenerationError,
    get_llm_service,
    list_generate_content_models,
)
from services.settings import get_app_settings, update_app_settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("", response_model=AppSettingsRead)
def read_settings() -> AppSettingsRead:
    return get_app_settings()


@router.put("", response_model=AppSettingsRead)
def save_settings(payload: AppSettingsUpdate) -> AppSettingsRead:
    try:
        return update_app_settings(payload)
    except (OSError, ValueError) as exc:
        logger.exception("settings_update_failed")
        raise HTTPException(status_code=500, detail="Could not persist local settings") from exc


@router.get("/gemini-models")
async def list_gemini_models() -> dict[str, list[dict[str, str]]]:
    try:
        models = await asyncio.to_thread(list_generate_content_models)
    except LLMConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        logger.warning("gemini_model_list_failed error_type=%s", type(exc).__name__)
        raise HTTPException(
            status_code=502,
            detail="Could not list Gemini models. Check the API key and internet access.",
        ) from exc
    return {"models": models}


@router.post("/test-provider")
@router.post("/test-gemini", include_in_schema=False)
async def test_ai_connection() -> dict[str, str | bool]:
    try:
        service = get_llm_service()
        reply = await service.test_connection()
    except LLMGenerationError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except LLMConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        logger.warning("ai_connection_test_failed error_type=%s", type(exc).__name__)
        raise HTTPException(
            status_code=502,
            detail=(
                "AI provider connection failed. "
                "Check its key, model, quota, and internet access."
            ),
        ) from exc
    logger.info(
        "ai_connection_test_passed provider=%s model=%s",
        service.provider,
        service.model_name,
    )
    return {
        "ok": True,
        "message": reply,
        "provider": service.provider,
        "model": service.model_name,
    }
