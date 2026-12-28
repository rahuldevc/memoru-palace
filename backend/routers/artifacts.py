"""Grounded study artifact endpoints."""

from __future__ import annotations

import logging
import re

from db.database import create_artifact, get_artifact, get_vault, list_artifacts
from fastapi import APIRouter, HTTPException, Query, Response, status
from models.schemas import ArtifactCreate, ArtifactRead
from services.artifact_export import (
    ArtifactExportError,
    ArtifactExportFormat,
    artifact_title,
    render_artifact,
)
from services.artifacts import ArtifactGenerationError, get_artifact_generator
from services.llm import (
    GeminiRateLimitError,
    LLMConfigurationError,
    LLMGenerationError,
)
from services.showcase import showcase_artifact

logger = logging.getLogger(__name__)
router = APIRouter(tags=["artifacts"])


@router.post(
    "/vaults/{vault_id}/artifacts",
    response_model=ArtifactRead,
    status_code=status.HTTP_201_CREATED,
)
async def generate_artifact(vault_id: int, payload: ArtifactCreate) -> dict:
    if get_vault(vault_id) is None:
        raise HTTPException(status_code=404, detail="Vault not found")

    ready_showcase_artifact = showcase_artifact(vault_id, payload.type)
    if ready_showcase_artifact is not None:
        return ready_showcase_artifact

    try:
        generator = await get_artifact_generator()
        content = await generator.generate(vault_id, payload.type)
    except LLMConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except GeminiRateLimitError as exc:
        raise HTTPException(
            status_code=429,
            detail="Gemini rate limit hit. Retry after the indicated delay.",
            headers={"Retry-After": str(exc.retry_after_seconds)},
        ) from exc
    except ArtifactGenerationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LLMGenerationError as exc:
        logger.exception("Artifact generation failed for vault_id=%s", vault_id)
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return create_artifact(vault_id, payload.type, content)


@router.get("/vaults/{vault_id}/artifacts/{artifact_id}/download")
def download_artifact(
    vault_id: int,
    artifact_id: int,
    export_format: ArtifactExportFormat = Query(default="pdf", alias="format"),
) -> Response:
    """Download an existing study artifact without regenerating its source-grounded content."""

    if get_vault(vault_id) is None:
        raise HTTPException(status_code=404, detail="Vault not found")
    artifact = get_artifact(artifact_id)
    if artifact is None or int(artifact["vault_id"]) != vault_id:
        raise HTTPException(status_code=404, detail="Artifact not found in this vault")

    try:
        exported = render_artifact(artifact["content_md"], artifact["type"], export_format)
    except ArtifactExportError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    stem = re.sub(r"[^a-z0-9]+", "-", artifact_title(artifact["type"]).casefold()).strip("-")
    filename = f"memory-palace-{stem}.{exported.extension}"
    return Response(
        content=exported.payload,
        media_type=exported.media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/vaults/{vault_id}/artifacts", response_model=list[ArtifactRead])
def list_artifacts_endpoint(vault_id: int) -> list[dict]:
    if get_vault(vault_id) is None:
        raise HTTPException(status_code=404, detail="Vault not found")
    return list_artifacts(vault_id)
