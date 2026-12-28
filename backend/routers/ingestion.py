"""Vault management and background source-ingestion endpoints."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import re
import shutil
from pathlib import Path

import aiofiles
from db.database import (
    clear_palace_rooms,
    create_document,
    create_vault,
    find_duplicate_document_by_content_hash,
    find_duplicate_document_by_source_url,
    get_document,
    get_vault,
    list_audio_job_files,
    list_audio_jobs,
    list_documents,
    list_vaults,
    rename_vault,
    update_document_content_hash,
    update_document_details,
    update_document_status,
)
from db.database import (
    delete_document as db_delete_document,
)
from db.database import (
    delete_vault as db_delete_vault,
)
from fastapi import APIRouter, BackgroundTasks, File, HTTPException, Response, UploadFile, status
from fastapi.responses import FileResponse
from models.schemas import (
    DocumentContentRead,
    DocumentRead,
    VaultCreate,
    VaultRead,
    VaultUpdate,
    YouTubeIngestRequest,
)
from services.chunker import chunk_documents
from services.embedder import get_embedder
from services.parser import SUPPORTED_EXTENSIONS, parse_document
from services.paths import configured_path
from services.showcase import showcase_document_chunks
from services.vector_store import get_vector_store
from services.youtube import get_youtube_transcriber, validate_youtube_url

logger = logging.getLogger(__name__)
router = APIRouter(tags=["ingestion"])

UPLOAD_DIR = configured_path("UPLOAD_DIR", "backend/uploads")
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(50 * 1024 * 1024)))
UPLOAD_READ_SIZE = 1024 * 1024
YOUTUBE_MAX_CONCURRENT = max(1, int(os.getenv("YOUTUBE_MAX_CONCURRENT", "1")))
# OCR, transcription, and embedding can all compete for the same CPU/GPU. Keep
# the heavy stage serialized by default; queued work stays alive in background.
INGESTION_MAX_CONCURRENT = max(1, int(os.getenv("INGESTION_MAX_CONCURRENT", "1")))
YOUTUBE_INGESTION_SEMAPHORE = asyncio.Semaphore(YOUTUBE_MAX_CONCURRENT)
HEAVY_INGESTION_SEMAPHORE = asyncio.Semaphore(INGESTION_MAX_CONCURRENT)


@router.post("/vaults", response_model=VaultRead, status_code=status.HTTP_201_CREATED)
def create_vault_endpoint(payload: VaultCreate) -> dict:
    return create_vault(payload.name)


@router.get("/vaults", response_model=list[VaultRead])
def list_vaults_endpoint() -> list[dict]:
    return list_vaults()


@router.patch("/vaults/{vault_id}", response_model=VaultRead)
def rename_vault_endpoint(vault_id: int, payload: VaultUpdate) -> dict:
    updated = rename_vault(vault_id, payload.name)
    if updated is None:
        raise HTTPException(status_code=404, detail="Vault not found")
    return updated


@router.delete("/vaults/{vault_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_vault_endpoint(vault_id: int) -> Response:
    """Delete a vault with its documents, vectors, uploads, and generated audio.

    Without this, a vault could only ever be created: its Chroma collection, upload
    tree, and MP3s stayed on disk permanently with no way to reclaim them.
    """

    if get_vault(vault_id) is None:
        raise HTTPException(status_code=404, detail="Vault not found")
    if any(document["status"] in {"queued", "processing"} for document in list_documents(vault_id)):
        raise HTTPException(
            status_code=409,
            detail="Wait for ingestion to finish before deleting this palace",
        )
    # A running audio job would write its MP3 after the row that lists it is gone.
    if any(job["status"] == "generating" for job in list_audio_jobs(vault_id)):
        raise HTTPException(
            status_code=409,
            detail="Wait for audio generation to finish before deleting this palace",
        )

    audio_files = await asyncio.to_thread(list_audio_job_files, vault_id)

    vector_store = get_vector_store()
    await asyncio.to_thread(vector_store.delete_collection, vault_id)
    # SQLite cascades documents, sessions, messages, artifacts, audio jobs, and rooms.
    await asyncio.to_thread(db_delete_vault, vault_id)
    await asyncio.to_thread(shutil.rmtree, UPLOAD_DIR / str(vault_id), True)
    for audio_file in audio_files:
        try:
            Path(audio_file).unlink(missing_ok=True)
        except OSError:
            # Windows refuses to delete a file that is still being streamed.
            logger.warning("vault_audio_file_not_removed path=%s", audio_file, exc_info=True)

    logger.info(
        "vault_deleted vault_id=%s audio_files_removed=%s",
        vault_id,
        len(audio_files),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/vaults/{vault_id}/documents",
    response_model=DocumentRead,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_document(
    vault_id: int,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
) -> dict:
    if get_vault(vault_id) is None:
        raise HTTPException(status_code=404, detail="Vault not found")

    filename = _safe_filename(file.filename)
    extension = Path(filename).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported document type. Allowed: {', '.join(sorted(SUPPORTED_EXTENSIONS))}",
        )

    document = create_document(
        vault_id,
        filename,
        status="queued",
        source_type=_source_type_for_extension(extension),
    )
    document_dir = UPLOAD_DIR / str(vault_id) / str(document["id"])
    document_dir.mkdir(parents=True, exist_ok=True)
    stored_path = document_dir / filename

    try:
        content_hash = await _save_upload(file, stored_path)
        update_document_content_hash(document["id"], content_hash)
        duplicate = find_duplicate_document_by_content_hash(
            vault_id,
            content_hash,
            exclude_document_id=document["id"],
        )
        if duplicate is not None:
            shutil.rmtree(document_dir, ignore_errors=True)
            db_delete_document(document["id"])
            logger.info(
                "document_ingestion_cache_hit vault_id=%s document_id=%s cached_document_id=%s",
                vault_id,
                document["id"],
                duplicate["id"],
            )
            return duplicate
    except HTTPException as exc:
        update_document_status(document["id"], "error", error_message=str(exc.detail))
        stored_path.unlink(missing_ok=True)
        raise
    except Exception as exc:
        update_document_status(
            document["id"], "error", error_message="Could not save uploaded file"
        )
        stored_path.unlink(missing_ok=True)
        logger.exception("Could not save upload %s", filename)
        raise HTTPException(status_code=500, detail="Could not save uploaded file") from exc
    finally:
        await file.close()

    background_tasks.add_task(
        process_document_ingestion,
        document_id=document["id"],
        vault_id=vault_id,
        stored_path=stored_path,
        source_filename=filename,
    )
    return document


@router.post(
    "/vaults/{vault_id}/youtube",
    response_model=DocumentRead,
    status_code=status.HTTP_202_ACCEPTED,
)
async def ingest_youtube(
    vault_id: int,
    payload: YouTubeIngestRequest,
    background_tasks: BackgroundTasks,
) -> dict:
    if get_vault(vault_id) is None:
        raise HTTPException(status_code=404, detail="Vault not found")
    try:
        url = validate_youtube_url(payload.url)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    # No await between this lookup and create_document, so concurrent submissions of
    # one URL cannot both miss each other.
    duplicate = find_duplicate_document_by_source_url(vault_id, url)
    if duplicate is not None:
        logger.info(
            "youtube_ingestion_cache_hit vault_id=%s cached_document_id=%s",
            vault_id,
            duplicate["id"],
        )
        return duplicate

    document = create_document(
        vault_id,
        "YouTube video",
        status="queued",
        source_type="youtube",
        source_url=url,
    )
    background_tasks.add_task(
        process_youtube_ingestion,
        document_id=document["id"],
        vault_id=vault_id,
        source_url=url,
    )
    return document


@router.get("/vaults/{vault_id}/documents", response_model=list[DocumentRead])
def list_documents_endpoint(vault_id: int) -> list[dict]:
    if get_vault(vault_id) is None:
        raise HTTPException(status_code=404, detail="Vault not found")
    return list_documents(vault_id)


def _legacy_filename(document: dict) -> str | None:
    """Name for matching chunks indexed before they stored a document id.

    Only safe when this document must own every chunk with that name.
    """

    if document["status"] != "ready":
        return None
    same_name = [
        item
        for item in list_documents(int(document["vault_id"]))
        if item["filename"] == document["filename"]
    ]
    return document["filename"] if len(same_name) == 1 else None


@router.get(
    "/vaults/{vault_id}/documents/{document_id}/content",
    response_model=DocumentContentRead,
)
async def get_document_content(vault_id: int, document_id: int) -> dict:
    document = get_document(document_id)
    if document is None or int(document["vault_id"]) != vault_id:
        raise HTTPException(status_code=404, detail="Document not found in this vault")

    chunks = showcase_document_chunks(vault_id, document["filename"])
    if chunks is None:
        vector_store = get_vector_store()
        indexed_chunks = await asyncio.to_thread(
            vector_store.get_chunks_by_document_id,
            vault_id,
            document_id,
            legacy_filename=_legacy_filename(document),
        )
        chunks = [
            {
                "page_num": int(chunk["metadata"].get("page_num", 1)),
                "text": chunk["text"],
                "chunk_id": str(chunk["id"]),
                "start_time": chunk["metadata"].get("start_time"),
                "end_time": chunk["metadata"].get("end_time"),
            }
            for chunk in indexed_chunks
        ]
    stored_path = UPLOAD_DIR / str(vault_id) / str(document_id) / document["filename"]
    return {
        "document_id": document_id,
        "filename": document["filename"],
        "source_type": document["source_type"],
        "source_url": document["source_url"],
        # A YouTube filename is the video title, which can be too long to stat.
        "download_available": document["source_type"] != "youtube" and stored_path.is_file(),
        "chunks": chunks,
    }


@router.get("/vaults/{vault_id}/documents/{document_id}/download")
def download_document(vault_id: int, document_id: int) -> FileResponse:
    document = get_document(document_id)
    if document is None or int(document["vault_id"]) != vault_id:
        raise HTTPException(status_code=404, detail="Document not found in this vault")
    stored_path = UPLOAD_DIR / str(vault_id) / str(document_id) / document["filename"]
    if document["source_type"] == "youtube" or not stored_path.is_file():
        raise HTTPException(status_code=404, detail="Original uploaded file is not available")
    return FileResponse(stored_path, filename=document["filename"])


@router.delete(
    "/vaults/{vault_id}/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_document_endpoint(vault_id: int, document_id: int) -> Response:
    document = get_document(document_id)
    if document is None or int(document["vault_id"]) != vault_id:
        raise HTTPException(status_code=404, detail="Document not found in this vault")
    if document["status"] in {"queued", "processing"}:
        raise HTTPException(status_code=409, detail="Wait for ingestion to finish before deleting")

    vector_store = get_vector_store()
    removed = await asyncio.to_thread(
        vector_store.delete_by_document_id,
        vault_id,
        document_id,
        legacy_filename=_legacy_filename(document),
    )
    logger.info(
        "document_chunks_deleted document_id=%s vault_id=%s chunks=%s",
        document_id,
        vault_id,
        removed,
    )
    db_delete_document(document_id)
    await asyncio.to_thread(clear_palace_rooms, vault_id)
    await asyncio.to_thread(
        shutil.rmtree,
        UPLOAD_DIR / str(vault_id) / str(document_id),
        True,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


async def process_document_ingestion(
    *,
    document_id: int,
    vault_id: int,
    stored_path: Path,
    source_filename: str,
) -> None:
    logger.info(
        "document_ingestion_queued document_id=%s vault_id=%s concurrency=%s",
        document_id,
        vault_id,
        INGESTION_MAX_CONCURRENT,
    )
    async with HEAVY_INGESTION_SEMAPHORE:
        update_document_status(document_id, "processing")
        logger.info(
            "document_ingestion_started document_id=%s filename=%s", document_id, source_filename
        )
        try:
            parsed_units = await asyncio.to_thread(
                parse_document,
                stored_path,
                source_name=source_filename,
            )
            await _embed_and_store(vault_id, document_id, parsed_units)
            update_document_status(document_id, "ready", page_count=len(parsed_units))
            logger.info(
                "document_ingestion_ready document_id=%s pages=%s",
                document_id,
                len(parsed_units),
            )
        except Exception as exc:
            update_document_status(
                document_id,
                "error",
                error_message=str(exc)[:500],
            )
            logger.exception(
                "document_ingestion_failed document_id=%s filename=%s",
                document_id,
                source_filename,
            )


async def process_youtube_ingestion(
    *,
    document_id: int,
    vault_id: int,
    source_url: str,
) -> None:
    """Process YouTube jobs through a bounded queue to protect shared ML models."""

    logger.info(
        "youtube_job_queued document_id=%s vault_id=%s concurrency=%s",
        document_id,
        vault_id,
        YOUTUBE_MAX_CONCURRENT,
    )
    async with YOUTUBE_INGESTION_SEMAPHORE:
        async with HEAVY_INGESTION_SEMAPHORE:
            update_document_status(document_id, "processing")
            logger.info(
                "youtube_job_started document_id=%s vault_id=%s heavy_concurrency=%s",
                document_id,
                vault_id,
                INGESTION_MAX_CONCURRENT,
            )
            try:
                transcriber = await asyncio.to_thread(get_youtube_transcriber)
                title, parsed_units = await asyncio.to_thread(transcriber.transcribe, source_url)
                update_document_details(document_id, filename=title, source_url=source_url)
                await _embed_and_store(vault_id, document_id, parsed_units)
                update_document_status(document_id, "ready", page_count=len(parsed_units))
                logger.info(
                    "youtube_job_ready document_id=%s transcript_pages=%s",
                    document_id,
                    len(parsed_units),
                )
            except asyncio.CancelledError:
                update_document_status(
                    document_id,
                    "error",
                    error_message="YouTube ingestion was interrupted by server shutdown.",
                )
                logger.warning("youtube_job_cancelled document_id=%s", document_id)
                raise
            except Exception as exc:
                update_document_status(
                    document_id,
                    "error",
                    error_message=str(exc)[:500],
                )
                logger.exception("youtube_job_failed document_id=%s", document_id)
            finally:
                logger.info("youtube_job_slot_released document_id=%s", document_id)


async def _embed_and_store(vault_id: int, document_id: int, parsed_units: list[dict]) -> None:
    chunks = await asyncio.to_thread(
        chunk_documents,
        parsed_units,
        vault_id=vault_id,
        document_id=document_id,
    )
    if not chunks:
        raise ValueError("No readable text was found in the source")

    # A retried or re-run ingestion must replace this document's chunks rather than
    # layer a second copy beside them: chunk ids include the text, so edited pages
    # would otherwise leave the superseded version indexed and citable.
    vector_store = get_vector_store()
    await asyncio.to_thread(vector_store.delete_by_document_id, vault_id, document_id)

    embedder = await asyncio.to_thread(get_embedder)
    embedded_chunks = await asyncio.to_thread(embedder.embed_chunks, chunks)
    await asyncio.to_thread(vector_store.upsert, vault_id, embedded_chunks)
    await asyncio.to_thread(clear_palace_rooms, vault_id)


async def _save_upload(file: UploadFile, destination: Path) -> str:
    """Persist an upload while calculating a content hash without a second disk pass."""

    total_bytes = 0
    digest = hashlib.sha256()
    async with aiofiles.open(destination, "wb") as output:
        while chunk := await file.read(UPLOAD_READ_SIZE):
            total_bytes += len(chunk)
            if total_bytes > MAX_UPLOAD_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail=f"File exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)} MB upload limit",
                )
            digest.update(chunk)
            await output.write(chunk)
    return digest.hexdigest()


def _safe_filename(filename: str | None) -> str:
    basename = (filename or "").replace("\\", "/").split("/")[-1].strip()
    basename = re.sub(r"[^\w.()\- ]", "_", basename, flags=re.UNICODE)
    basename = basename.lstrip(".")
    if not basename:
        raise HTTPException(status_code=400, detail="Upload must have a filename")
    # Shorten only the stem so the extension survives. The byte cap keeps non-Latin names
    # within Linux's 255-byte limit, the character cap helps Windows' path limit.
    stem, suffix = os.path.splitext(basename)
    stem = stem[:120].encode("utf-8")[:200].decode("utf-8", "ignore")
    return stem + suffix[:20]


def _source_type_for_extension(extension: str) -> str:
    return {
        ".pdf": "pdf",
        ".docx": "docx",
        ".md": "markdown",
        ".markdown": "markdown",
        ".txt": "text",
    }.get(extension, "document")
