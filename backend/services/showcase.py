"""Offline-ready showcase content for demonstrating the complete Memory Palace flow.

The showcase deliberately uses local assets and curated source excerpts. It never downloads
models, calls an AI provider, or changes a user's own vaults. This makes the 3D experience
immediately explorable on a fresh install while preserving page-level provenance.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import Any

from db.database import (
    connection,
    create_artifact,
    create_document,
    create_vault,
    delete_audio_job,
    list_artifacts,
    list_documents,
    list_palace_rooms,
    list_vaults,
    replace_palace_rooms,
    update_document_status,
)

logger = logging.getLogger(__name__)

SHOWCASE_VAULT_NAME = "Royal Gallery Showcase"
SHOWCASE_SOURCE_PREFIX = "memory-palace://showcase/"

# The excerpts are intentionally concise, human-readable, and displayed verbatim in
# citations, source drawers, room plinths, and source-only showcase answers.
SHOWCASE_SOURCES: dict[str, list[dict[str, Any]]] = {
    "Spatial Memory Principles.md": [
        {
            "page_num": 1,
            "text": (
                "The method of loci associates an idea with a stable place in a familiar route. "
                "Recall becomes a guided walk: the location supplies order, while a vivid image "
                "supplies a memorable retrieval cue."
            ),
        },
        {
            "page_num": 2,
            "text": (
                "A useful spatial learning interface keeps each destination distinct, limits visual "
                "clutter, and lets a learner return to a landmark without losing the surrounding path."
            ),
        },
    ],
    "Grounded Retrieval Blueprint.md": [
        {
            "page_num": 1,
            "text": (
                "Hybrid retrieval combines lexical evidence such as BM25 with semantic vector search. "
                "The lexical channel preserves exact terms, while the semantic channel can recover a "
                "paraphrase of the same idea."
            ),
        },
        {
            "page_num": 2,
            "text": (
                "Every retrieved chunk retains its filename, page number, and excerpt. A response is "
                "grounded only when its claims can be traced back to those retrieved source records."
            ),
        },
    ],
    "Multimodal Knowledge Studio.md": [
        {
            "page_num": 1,
            "text": (
                "A multimodal learning workspace can transform documents, transcripts, diagrams, and "
                "audio into complementary study artifacts. Each derived view should preserve a direct "
                "route back to the original evidence."
            ),
        },
        {
            "page_num": 2,
            "text": (
                "A room briefing pairs a mnemonic visual with a short explanation and source index. "
                "The visual acts as an anchor; the citation index keeps the learner connected to exact "
                "pages rather than a free-floating summary."
            ),
        },
    ],
    "Immersive Interaction Notes.md": [
        {
            "page_num": 1,
            "text": (
                "An immersive gallery benefits from clear entrances, a stable horizon, and collision-aware "
                "movement. Those constraints help the visitor navigate naturally instead of clipping through "
                "architecture or losing orientation."
            ),
        },
        {
            "page_num": 2,
            "text": (
                "Interactive relics can make provenance tangible. A book, sphere, or sealed scroll may represent "
                "a cited source, while a hover card reveals the filename, page, and supporting excerpt."
            ),
        },
    ],
}


def _source(filename: str, page_num: int) -> dict[str, Any]:
    entry = next(item for item in SHOWCASE_SOURCES[filename] if item["page_num"] == page_num)
    return {
        "filename": filename,
        "page_num": page_num,
        "preview": entry["text"],
        "chunk_count": 1,
        "chunk_ids": [f"showcase:{filename}:{page_num}"],
        "start_time": None,
        "end_time": None,
    }


def _page_index(*pairs: tuple[str, int]) -> list[dict[str, Any]]:
    grouped: dict[str, list[int]] = {}
    for filename, page_num in pairs:
        grouped.setdefault(filename, []).append(page_num)
    return [
        {
            "filename": filename,
            "pages": pages,
            "page_start": min(pages),
            "page_end": max(pages),
            "chunk_count": len(pages),
        }
        for filename, pages in grouped.items()
    ]


def _room(
    *,
    cluster_id: int,
    name: str,
    summary: str,
    keywords: list[str],
    position: dict[str, float],
    source_pairs: list[tuple[str, int]],
) -> dict[str, Any]:
    sources = [_source(filename, page_num) for filename, page_num in source_pairs]
    return {
        "cluster_id": cluster_id,
        "name": name,
        "summary": summary,
        "keywords": keywords,
        "coherence": 0.96 - cluster_id * 0.01,
        "image_prompt": f"A refined memory-palace mnemonic for {name}",
        "image_url": f"/generated/showcase/images/room-{cluster_id + 1}.png",
        "video_url": f"/generated/showcase/videos/room-{cluster_id + 1}.mp4",
        "chunk_count": len(sources),
        "position": position,
        "chunk_ids": [chunk_id for source in sources for chunk_id in source["chunk_ids"]],
        "sources": sources,
        "page_index": _page_index(*source_pairs),
    }


def showcase_rooms() -> list[dict[str, Any]]:
    """Return a five-room example only for the bundled showcase, never normal clustering."""

    return [
        _room(
            cluster_id=0,
            name="Wayfinding & Method of Loci",
            summary=(
                "Use stable locations and vivid visual anchors to turn a study route into an ordered "
                "retrieval journey."
            ),
            keywords=["method of loci", "landmarks", "recall", "spatial route"],
            position={"x": -17.0, "y": 0.0, "z": 7.0, "rotation_y": 1.57079632679, "layout_version": 3},
            source_pairs=[
                ("Spatial Memory Principles.md", 1),
                ("Spatial Memory Principles.md", 2),
                ("Immersive Interaction Notes.md", 1),
                ("Multimodal Knowledge Studio.md", 2),
            ],
        ),
        _room(
            cluster_id=1,
            name="Hybrid Retrieval Gallery",
            summary=(
                "Compare exact-term and semantic evidence, then fuse both routes so answers can remain "
                "relevant and traceable."
            ),
            keywords=["BM25", "vectors", "hybrid search", "evidence"],
            position={"x": 17.0, "y": 0.0, "z": 7.0, "rotation_y": -1.57079632679, "layout_version": 3},
            source_pairs=[
                ("Grounded Retrieval Blueprint.md", 1),
                ("Grounded Retrieval Blueprint.md", 2),
                ("Spatial Memory Principles.md", 1),
                ("Multimodal Knowledge Studio.md", 1),
            ],
        ),
        _room(
            cluster_id=2,
            name="Citation Reliquary",
            summary=(
                "Treat filename, page, and quoted evidence as first-class objects so every useful answer "
                "can be inspected at its source."
            ),
            keywords=["citations", "grounding", "provenance", "source pages"],
            position={"x": -17.0, "y": 0.0, "z": -5.0, "rotation_y": 1.57079632679, "layout_version": 3},
            source_pairs=[
                ("Grounded Retrieval Blueprint.md", 2),
                ("Immersive Interaction Notes.md", 2),
                ("Multimodal Knowledge Studio.md", 2),
                ("Spatial Memory Principles.md", 2),
            ],
        ),
        _room(
            cluster_id=3,
            name="Multimodal Atelier",
            summary=(
                "Bring document, transcript, visual, and audio study modes together while preserving a path "
                "back to the original material."
            ),
            keywords=["documents", "visual mnemonic", "briefing", "audio"],
            position={"x": 17.0, "y": 0.0, "z": -5.0, "rotation_y": -1.57079632679, "layout_version": 3},
            source_pairs=[
                ("Multimodal Knowledge Studio.md", 1),
                ("Multimodal Knowledge Studio.md", 2),
                ("Grounded Retrieval Blueprint.md", 1),
                ("Immersive Interaction Notes.md", 2),
            ],
        ),
        _room(
            cluster_id=4,
            name="Reflection & Recall",
            summary=(
                "Complete the route by reviewing the visual cue, speaking the central idea, and returning to "
                "the cited source when a detail needs checking."
            ),
            keywords=["review", "retrieval practice", "reflection", "learning loop"],
            position={"x": -17.0, "y": 0.0, "z": -17.0, "rotation_y": 1.57079632679, "layout_version": 3},
            source_pairs=[
                ("Spatial Memory Principles.md", 1),
                ("Grounded Retrieval Blueprint.md", 2),
                ("Multimodal Knowledge Studio.md", 2),
                ("Immersive Interaction Notes.md", 1),
            ],
        ),
        _room(
            cluster_id=5,
            name="Synthesis Observatory",
            summary=(
                "Bring the complete learning route into view: spatial cues, retrieved evidence, and study "
                "artifacts become one deliberate practice loop."
            ),
            keywords=["synthesis", "practice loop", "verification", "knowledge map"],
            position={"x": 17.0, "y": 0.0, "z": -17.0, "rotation_y": -1.57079632679, "layout_version": 3},
            source_pairs=[
                ("Multimodal Knowledge Studio.md", 1),
                ("Grounded Retrieval Blueprint.md", 1),
                ("Spatial Memory Principles.md", 2),
                ("Immersive Interaction Notes.md", 2),
            ],
        ),
    ]


def _artifact_templates() -> dict[str, str]:
    return {
        "study_guide": """# Royal Gallery Showcase — Study Guide

## Core ideas

1. **Spatial recall:** Associate an idea with a stable landmark and a vivid visual cue. [Spatial Memory Principles.md, p.1]
2. **Hybrid retrieval:** Combine exact-term BM25 evidence with semantic vector retrieval. [Grounded Retrieval Blueprint.md, p.1]
3. **Grounding:** Preserve filenames, pages, and excerpts so claims can be checked. [Grounded Retrieval Blueprint.md, p.2]
4. **Multimodal learning:** Pair visual, audio, and document views while retaining source access. [Multimodal Knowledge Studio.md, p.1]

## Quick recall prompts

- What makes a location useful as a memory landmark?
- Why do hybrid systems use both lexical and semantic retrieval?
- Which metadata lets a reader verify a generated answer?

## Learning route

Start in **Wayfinding & Method of Loci**, continue through **Hybrid Retrieval Gallery**, inspect the source relics in **Citation Reliquary**, then finish in **Reflection & Recall**.
""",
        "faq": """# Royal Gallery Showcase — FAQ

## What is the method of loci?
It links an idea to a stable location and vivid retrieval cue so recall can follow a route. [Spatial Memory Principles.md, p.1]

## What does hybrid retrieval combine?
It combines lexical evidence such as BM25 with semantic vector search. [Grounded Retrieval Blueprint.md, p.1]

## Why are citations preserved?
Filename, page number, and excerpt allow a reader to trace a claim back to the retrieved source record. [Grounded Retrieval Blueprint.md, p.2]

## What do the physical relics represent?
They make provenance tangible by exposing a cited source and its supporting excerpt on hover. [Immersive Interaction Notes.md, p.2]
""",
        "briefing": """# Royal Gallery Showcase — Briefing Document

## Executive summary
This ready-made palace demonstrates an evidence-first learning route: information is represented as spatial rooms, visual cues, cited source relics, and optional narrated summaries.

## Key findings

- Stable routes and distinct landmarks support ordered recall. [Spatial Memory Principles.md, p.1]
- Hybrid retrieval covers both exact terminology and semantic paraphrase. [Grounded Retrieval Blueprint.md, p.1]
- Citation metadata keeps derived views accountable to their sources. [Grounded Retrieval Blueprint.md, p.2]
- Clear entrances and collision-aware movement improve orientation in an immersive gallery. [Immersive Interaction Notes.md, p.1]

## Demonstration route
Open the 3D palace, start **Guided tour**, hover a relic for page-level evidence, inspect a room briefing, then use **Ask about this room** for a cited answer.
""",
    }


def _find_showcase_vault() -> dict[str, Any] | None:
    named: dict[str, Any] | None = None
    for vault in list_vaults():
        if any(
            _is_showcase_document(document)
            for document in list_documents(int(vault["id"]))
        ):
            return vault
        # A showcase whose demo documents were all deleted still has to be found by
        # name, otherwise every restart would create another empty copy of it.
        if named is None and vault["name"] == SHOWCASE_VAULT_NAME:
            named = vault
    return named


def _is_showcase_document(document: dict[str, Any]) -> bool:
    return document.get("source_type") == "showcase" or str(
        document.get("source_url") or ""
    ).startswith(SHOWCASE_SOURCE_PREFIX)


def is_showcase_vault(vault_id: int) -> bool:
    return any(_is_showcase_document(document) for document in list_documents(vault_id))


def showcase_is_authoritative(vault_id: int) -> bool:
    """True only while the vault still contains nothing but bundled showcase demo material.

    The showcase short-circuits chat, artifacts, and the 3D layout with curated,
    deterministic content. That is correct for an untouched demo, but the moment a
    visitor adds a real source it becomes a trap: their documents would be indexed
    and then ignored, and every answer would come from the canned script while
    still presenting citations. Once real sources exist the vault behaves like any
    other and runs the genuine retrieval pipeline.
    """

    documents = list_documents(vault_id)
    if not any(_is_showcase_document(document) for document in documents):
        return False
    return not any(not _is_showcase_document(document) for document in documents)


def ensure_showcase_vault() -> dict[str, Any]:
    """Provision the showcase once, keeping all user-created vaults untouched."""

    vault = _find_showcase_vault()
    if vault is None:
        vault = create_vault(SHOWCASE_VAULT_NAME)
        logger.info("showcase_vault_created vault_id=%s", vault["id"])
    vault_id = int(vault["id"])
    existing = list_documents(vault_id)

    # Only stock an untouched showcase. Re-adding demo sources on every restart
    # would resurrect documents the visitor deliberately deleted, and would drop
    # bundled excerpts back into a vault they have since filled with real work.
    if existing:
        logger.info(
            "showcase_sources_left_untouched vault_id=%s documents=%s",
            vault_id,
            len(existing),
        )
    else:
        for filename, pages in SHOWCASE_SOURCES.items():
            document = create_document(
                vault_id,
                filename,
                status="ready",
                source_type="showcase",
            )
            update_document_status(document["id"], "ready", page_count=len(pages))

    # Older previews used an internal marker URL. Keep source drawers clean: these
    # are bundled excerpts, not external videos or downloadable documents.
    with connection() as conn:
        conn.execute(
            "UPDATE documents SET source_url = NULL WHERE vault_id = ? AND source_type = 'showcase'",
            (vault_id,),
        )

    # Curated rooms and artifacts belong to the demo. Once real sources are present
    # the palace must be rebuilt from their embeddings, so leave both alone.
    if showcase_is_authoritative(vault_id):
        rooms = list_palace_rooms(vault_id)
        expected_names = [room["name"] for room in showcase_rooms()]
        expected_videos = [room["video_url"] for room in showcase_rooms()]
        if (
            [room["name"] for room in rooms] != expected_names
            or [room.get("video_url") for room in rooms] != expected_videos
        ):
            replace_palace_rooms(vault_id, showcase_rooms())
            logger.info(
                "showcase_rooms_provisioned vault_id=%s count=%s", vault_id, len(expected_names)
            )

        existing_types = {artifact["type"] for artifact in list_artifacts(vault_id)}
        for artifact_type, content in _artifact_templates().items():
            if artifact_type not in existing_types:
                create_artifact(vault_id, artifact_type, content)

    # The showcase ships source material and 3D rooms only. Remove the earlier
    # canned browser-narration job so Audio remains an on-demand source feature.
    delete_audio_job("showcase-guided-overview")

    return vault


def showcase_document_chunks(vault_id: int, filename: str) -> list[dict[str, Any]] | None:
    # Bundled excerpts have no indexed chunks of their own, so this stays keyed on
    # the showcase filenames even after the visitor adds real sources alongside them.
    if not is_showcase_vault(vault_id) or filename not in SHOWCASE_SOURCES:
        return None
    return [
        {
            "page_num": entry["page_num"],
            "text": entry["text"],
            "chunk_id": f"showcase:{filename}:{entry['page_num']}",
            "start_time": None,
            "end_time": None,
        }
        for entry in SHOWCASE_SOURCES[filename]
    ]


def _citation(filename: str, page_num: int) -> dict[str, Any]:
    entry = next(item for item in SHOWCASE_SOURCES[filename] if item["page_num"] == page_num)
    return {"filename": filename, "page_num": page_num, "chunk_text": entry["text"]}


def showcase_answer(vault_id: int, query: str) -> dict[str, Any] | None:
    """Give deterministic, cited source-only answers for the no-setup showcase."""

    if not showcase_is_authoritative(vault_id):
        return None
    normalized = query.casefold()
    if any(term in normalized for term in ("capital", "weather", "celebrity", "football", "outside the")):
        return {"answer": "Not found in source documents.", "citations": []}
    if any(term in normalized for term in ("loci", "spatial", "landmark", "recall", "memory route")):
        citation = _citation("Spatial Memory Principles.md", 1)
        return {
            "answer": (
                "The method of loci links an idea to a stable place and a vivid retrieval cue. "
                "That lets recall follow an ordered route instead of relying on an isolated fact "
                f"[{citation['filename']}, p.{citation['page_num']}]."
            ),
            "citations": [citation],
        }
    if any(term in normalized for term in ("bm25", "hybrid", "retrieval", "vector", "semantic")):
        citation = _citation("Grounded Retrieval Blueprint.md", 1)
        return {
            "answer": (
                "Hybrid retrieval joins a lexical channel such as BM25 with semantic vector search. "
                "The lexical route retains exact terms, while the semantic route can recover a paraphrase "
                f"of the same idea [{citation['filename']}, p.{citation['page_num']}]."
            ),
            "citations": [citation],
        }
    if any(term in normalized for term in ("cite", "citation", "ground", "source", "provenance", "evidence")):
        citation = _citation("Grounded Retrieval Blueprint.md", 2)
        return {
            "answer": (
                "A grounded answer keeps each chunk's filename, page number, and excerpt so its claims can "
                f"be checked against the original source record [{citation['filename']}, p.{citation['page_num']}]."
            ),
            "citations": [citation],
        }
    if any(term in normalized for term in ("video", "audio", "multimodal", "visual", "briefing", "artifact")):
        citation = _citation("Multimodal Knowledge Studio.md", 2)
        return {
            "answer": (
                "The showcase uses a mnemonic visual with a short briefing and a source index. The visual "
                "helps orient recall, while the citation index preserves a route back to the exact pages "
                f"[{citation['filename']}, p.{citation['page_num']}]."
            ),
            "citations": [citation],
        }
    if any(term in normalized for term in ("walk", "collision", "3d", "room", "gallery", "relic")):
        citation = _citation("Immersive Interaction Notes.md", 1)
        return {
            "answer": (
                "The 3D gallery keeps entrances clear, locks the horizon, and uses collision-aware movement "
                "to support natural orientation. Hoverable relics reveal source evidence without cluttering "
                f"the route [{citation['filename']}, p.{citation['page_num']}]."
            ),
            "citations": [citation],
        }
    citation = _citation("Multimodal Knowledge Studio.md", 1)
    return {
        "answer": (
            "This showcase demonstrates a source-aware learning workspace where documents, visual mnemonics, "
            "audio narration, and study artifacts remain connected to their evidence "
            f"[{citation['filename']}, p.{citation['page_num']}]."
        ),
        "citations": [citation],
    }


def showcase_artifact(vault_id: int, artifact_type: str) -> dict[str, Any] | None:
    if not showcase_is_authoritative(vault_id):
        return None
    for artifact in list_artifacts(vault_id):
        if artifact["type"] == artifact_type:
            return artifact
    content = _artifact_templates().get(artifact_type)
    return create_artifact(vault_id, artifact_type, content) if content else None


def showcase_video(vault_id: int, cluster_id: int) -> dict[str, Any] | None:
    if not showcase_is_authoritative(vault_id):
        return None
    rooms = showcase_rooms()
    room = next((item for item in rooms if item["cluster_id"] == cluster_id), None)
    if room is None:
        return None
    return {
        "video_url": room["video_url"],
        "provider": "showcase",
        "status": "ready",
        "script": f"A ready-made visual briefing for {room['name']}.",
    }


def showcase_filenames() -> Iterable[str]:
    return SHOWCASE_SOURCES.keys()
