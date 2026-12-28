"""Dual-voice audio overview job endpoints."""

from __future__ import annotations

import asyncio
import logging
import os
import time
import uuid

from db.database import (
    create_audio_job,
    get_audio_job,
    get_vault,
    list_audio_jobs,
    list_documents,
    update_audio_job,
)
from fastapi import APIRouter, BackgroundTasks, HTTPException, status
from models.schemas import AudioJobRead
from services.audio_gen import (
    AUDIO_OUTPUT_DIR,
    ensure_audio_encoder_available,
    get_dialogue_generator,
    synthesize_dialogue,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["audio"])

# Each job runs an LLM script pass plus many TTS calls, and Kokoro loads a model
# into memory. Ingestion is already queued this way; audio was not, so repeated
# clicks fanned out unbounded parallel jobs across the same CPU/GPU.
AUDIO_MAX_CONCURRENT = max(1, int(os.getenv("AUDIO_MAX_CONCURRENT", "1")))
AUDIO_JOB_SEMAPHORE = asyncio.Semaphore(AUDIO_MAX_CONCURRENT)


@router.post(
    "/vaults/{vault_id}/audio",
    response_model=AudioJobRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def create_audio_overview(vault_id: int, background_tasks: BackgroundTasks) -> dict:
    if get_vault(vault_id) is None:
        raise HTTPException(status_code=404, detail="Vault not found")
    if not any(document["status"] == "ready" for document in list_documents(vault_id)):
        raise HTTPException(status_code=409, detail="Add at least one ready source first")

    # Returning the running job keeps a double-click from queuing a second identical
    # overview that would bill another script generation and overwrite nothing useful.
    in_flight = next(
        (job for job in list_audio_jobs(vault_id) if job["status"] == "generating"),
        None,
    )
    if in_flight is not None:
        logger.info(
            "audio_job_already_running vault_id=%s job_id=%s",
            vault_id,
            in_flight["id"],
        )
        return _serialize_job(in_flight)

    job_id = uuid.uuid4().hex
    job = create_audio_job(job_id, vault_id)
    background_tasks.add_task(process_audio_job, job_id=job_id, vault_id=vault_id)
    return _serialize_job(job)


@router.get("/vaults/{vault_id}/audio", response_model=list[AudioJobRead])
def list_audio_overviews(vault_id: int) -> list[dict]:
    if get_vault(vault_id) is None:
        raise HTTPException(status_code=404, detail="Vault not found")
    return [_serialize_job(job) for job in list_audio_jobs(vault_id)]


@router.get("/vaults/{vault_id}/audio/{job_id}", response_model=AudioJobRead)
def get_audio_overview(vault_id: int, job_id: str) -> dict:
    job = get_audio_job(job_id)
    if job is None or int(job["vault_id"]) != vault_id:
        raise HTTPException(status_code=404, detail="Audio job not found in this vault")
    return _serialize_job(job)


async def process_audio_job(*, job_id: str, vault_id: int) -> None:
    logger.info(
        "audio_job_queued job_id=%s vault_id=%s concurrency=%s",
        job_id,
        vault_id,
        AUDIO_MAX_CONCURRENT,
    )
    async with AUDIO_JOB_SEMAPHORE:
        try:
            ensure_audio_encoder_available()
            generator = await get_dialogue_generator()
            script = await generator.generate(vault_id)
            filename = f"{vault_id}_{int(time.time())}_{job_id[:8]}.mp3"
            output_path = AUDIO_OUTPUT_DIR / filename
            await synthesize_dialogue(script, output_path)
            update_audio_job(
                job_id,
                "ready",
                file_path=str(output_path),
                script=script,
            )
            logger.info("Audio overview ready job_id=%s file=%s", job_id, filename)
        except Exception as exc:
            logger.exception("Audio overview failed job_id=%s", job_id)
            update_audio_job(job_id, "error", error_message=str(exc)[:500])


def _serialize_job(job: dict) -> dict:
    return {
        "job_id": job["id"],
        "vault_id": job["vault_id"],
        "status": job["status"],
        "url": job.get("url"),
        "script": job.get("script") or [],
        "error_message": job.get("error_message"),
        "created_at": job["created_at"],
    }
