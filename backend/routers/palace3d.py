"""Topic-clustered 3D memory-palace layout endpoints."""

from __future__ import annotations

import logging
import re

from db.database import (
    clear_palace_rooms,
    get_vault,
    list_palace_rooms,
    replace_palace_rooms,
    update_palace_room,
    update_palace_room_video,
)
from fastapi import APIRouter, HTTPException, Query, Response
from models.schemas import PalaceLayoutRead, PalaceRoomRead, PalaceRoomUpdate
from services.artifact_export import ArtifactExportError, ArtifactExportFormat, render_artifact
from services.showcase import showcase_is_authoritative, showcase_rooms, showcase_video
from services.topic_clusters import build_palace_rooms, room_position
from services.vector_store import get_vector_store
from services.video_gen import generate_room_video

logger = logging.getLogger(__name__)
router = APIRouter(tags=["3d-palace"])


@router.get("/vaults/{vault_id}/rooms/{cluster_id}/download")
def download_room_summary(
    vault_id: int,
    cluster_id: int,
    export_format: ArtifactExportFormat = Query(default="pdf", alias="format"),
) -> Response:
    """Export a room's summary and page-level evidence without regenerating it."""

    if get_vault(vault_id) is None:
        raise HTTPException(status_code=404, detail="Vault not found")
    room = next(
        (
            item
            for item in list_palace_rooms(vault_id)
            if int(item.get("cluster_id", -1)) == cluster_id
        ),
        None,
    )
    if room is None:
        raise HTTPException(status_code=404, detail="Topic room not found in layout")
    try:
        exported = render_artifact(_room_export_markdown(room), "briefing", export_format)
    except ArtifactExportError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    stem = re.sub(r"[^a-z0-9]+", "-", str(room["name"]).casefold()).strip("-")
    return Response(
        content=exported.payload,
        media_type=exported.media_type,
        headers={
            "Content-Disposition": (
                f'attachment; filename="memory-palace-{stem}.{exported.extension}"'
            )
        },
    )


@router.post("/vaults/{vault_id}/rooms/{cluster_id}/video")
async def create_room_video_endpoint(vault_id: int, cluster_id: int) -> dict:
    if get_vault(vault_id) is None:
        raise HTTPException(status_code=404, detail="Vault not found")

    cached_rooms = list_palace_rooms(vault_id)
    target_room = next(
        (room for room in cached_rooms if int(room.get("cluster_id", -1)) == int(cluster_id)),
        None,
    )
    if target_room is None:
        raise HTTPException(status_code=404, detail="Topic room not found in layout")

    result = showcase_video(vault_id, cluster_id)
    if result is None:
        result = await generate_room_video(vault_id, cluster_id, target_room)
    if result.get("video_url"):
        update_palace_room_video(vault_id, cluster_id, str(result["video_url"]))
    return result


@router.patch("/vaults/{vault_id}/rooms/{cluster_id}", response_model=PalaceRoomRead)
def patch_room(vault_id: int, cluster_id: int, payload: PalaceRoomUpdate) -> dict:
    """Rename a room, update its summary, or change its keywords."""

    if get_vault(vault_id) is None:
        raise HTTPException(status_code=404, detail="Vault not found")
    room = update_palace_room(
        vault_id,
        cluster_id,
        name=payload.name,
        summary=payload.summary,
        keywords=payload.keywords,
    )
    if room is None:
        raise HTTPException(status_code=404, detail="Topic room not found in layout")
    return room


@router.get("/vaults/{vault_id}/3d-layout", response_model=PalaceLayoutRead)
async def get_palace_layout(
    vault_id: int,
    refresh: bool = False,
    clusters: int = Query(default=0, ge=0, le=16),
) -> dict:
    if get_vault(vault_id) is None:
        raise HTTPException(status_code=404, detail="Vault not found")

    cached_rooms = list_palace_rooms(vault_id)
    # The bundled showcase is a carefully authored six-room route. Its Rebuild control
    # deliberately restores the ready-made experience instead of asking for embeddings.
    # Once the visitor adds a real source the vault must cluster their own embeddings
    # instead, or their documents would be indexed and then never shown.
    if showcase_is_authoritative(vault_id):
        # Deleting a demo source clears the cache, and demo excerpts are not indexed,
        # so there is nothing to cluster: restore the curated rooms.
        if not cached_rooms:
            cached_rooms = replace_palace_rooms(vault_id, showcase_rooms())
        return {"vault_id": vault_id, "rooms": cached_rooms, "cached": True}

    cache_is_gallery_layout = cached_rooms and all(
        room.get("position", {}).get("layout_version") == 3 for room in cached_rooms
    )
    if cache_is_gallery_layout and not refresh:
        # Positions derive from order alone, so recomputing them moves rooms cached
        # under the old end-of-hall layout onto the sides without re-clustering.
        rooms = [
            {**room, "position": room_position(index, len(cached_rooms))}
            for index, room in enumerate(cached_rooms)
        ]
        return {"vault_id": vault_id, "rooms": rooms, "cached": True}

    store = get_vector_store()
    # Ingestion or deletion can finish while rooms are being labelled. Its cache
    # clear has then already run, so saving the old rooms would keep them for good.
    for _attempt in range(2):
        generation = store.generation(vault_id)
        rooms = await build_palace_rooms(vault_id, store, clusters)
        unchanged = store.generation(vault_id) == generation
        if unchanged:
            break
    if not rooms:
        raise HTTPException(
            status_code=409,
            detail="Add at least one ready source before building the 3D palace",
        )
    saved_rooms = replace_palace_rooms(vault_id, rooms)
    if not unchanged:
        # Still changing: show this layout, but let the next visit rebuild it.
        clear_palace_rooms(vault_id)
    logger.info("palace_3d_layout_ready vault_id=%s rooms=%s", vault_id, len(saved_rooms))
    return {"vault_id": vault_id, "rooms": saved_rooms, "cached": False}


def _room_export_markdown(room: dict) -> str:
    """Keep all room exports traceable to the same evidence shown in the palace."""

    lines = [
        f"# {room.get('name') or 'Topic Room'}",
        "",
        "## Summary",
        str(room.get("summary") or "No summary is available."),
        "",
        "## Keywords",
        ", ".join(str(keyword) for keyword in room.get("keywords") or [])
        or "No keywords available.",
        "",
        "## Source evidence",
    ]
    for source in room.get("sources") or []:
        filename = source.get("filename") or "Source"
        page_num = source.get("page_num") or 1
        preview = " ".join(str(source.get("preview") or "").split())
        lines.append(f"- {preview} [{filename}, p.{page_num}]")
    lines.extend(["", "## Indexed pages"])
    for entry in room.get("page_index") or []:
        filename = entry.get("filename") or "Source"
        pages = ", ".join(str(page) for page in entry.get("pages") or []) or "indexed pages"
        lines.append(f"- {filename}: {pages}")
    return "\n".join(lines).strip() + "\n"
