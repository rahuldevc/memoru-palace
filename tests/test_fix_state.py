"""Regression tests for restart recovery, showcase state, stale layouts and logging."""

from __future__ import annotations

import asyncio
import json
import logging

import pytest
from db import database
from services import logging_config


@pytest.fixture
def db(tmp_path, monkeypatch):
    path = tmp_path / "state.db"
    monkeypatch.setattr(database, "DEFAULT_DATABASE_PATH", path)
    database.init_db()
    return path


def test_interrupted_jobs_are_failed_without_touching_finished_ones(db):
    vault_id = database.create_vault("v")["id"]
    ids = {
        status: database.create_document(vault_id, f"{status}.md", status=status)["id"]
        for status in ("queued", "processing", "ready")
    }
    database.create_audio_job("running", vault_id)
    database.create_audio_job("done", vault_id)
    database.update_audio_job("done", "ready")

    database.fail_interrupted_jobs()

    assert database.get_document(ids["queued"])["status"] == "error"
    assert database.get_document(ids["processing"])["status"] == "error"
    assert database.get_document(ids["ready"])["status"] == "ready"
    assert database.get_audio_job("running")["status"] == "error"
    assert "restart" in database.get_audio_job("running")["error_message"]
    assert database.get_audio_job("done")["status"] == "ready"


def test_showcase_keeps_renames_and_deletions_across_restarts(db):
    from services.showcase import ensure_showcase_vault

    vault_id = ensure_showcase_vault()["id"]
    database.update_palace_room(vault_id, 0, name="My Room")
    ensure_showcase_vault()
    assert database.list_palace_rooms(vault_id)[0]["name"] == "My Room"

    for document in database.list_documents(vault_id):
        database.delete_document(document["id"])
    ensure_showcase_vault()
    assert database.list_documents(vault_id) == []

    database.delete_vault(vault_id)
    assert ensure_showcase_vault() is None
    assert database.list_vaults() == []


def test_showcase_layout_is_restored_after_its_cache_is_cleared(db):
    from routers.palace3d import get_palace_layout
    from services.showcase import ensure_showcase_vault, showcase_rooms

    vault_id = ensure_showcase_vault()["id"]
    database.delete_document(database.list_documents(vault_id)[0]["id"])
    database.clear_palace_rooms(vault_id)

    layout = asyncio.run(get_palace_layout(vault_id, refresh=False, clusters=0))

    assert len(layout["rooms"]) == len(showcase_rooms())


class _Store:
    def __init__(self):
        self.version = 0

    def generation(self, vault_id):
        return self.version


def _room(name):
    return {
        "cluster_id": 0,
        "name": name,
        "image_prompt": "p",
        "image_url": "u",
        "chunk_count": 1,
        "position": {"x": 0, "y": 0, "z": 0, "rotation_y": 0, "layout_version": 3},
        "chunk_ids": ["a"],
        "sources": [],
    }


@pytest.mark.parametrize("changes, cached", [(1, ["build 2"]), (2, [])])
def test_layout_built_over_changing_sources_is_not_cached_stale(db, monkeypatch, changes, cached):
    from routers import palace3d

    vault_id = database.create_vault("v")["id"]
    store = _Store()
    builds = []

    async def build(*_args):
        builds.append(1)
        if len(builds) <= changes:
            store.version += 1
        return [_room(f"build {len(builds)}")]

    monkeypatch.setattr(palace3d, "get_vector_store", lambda: store)
    monkeypatch.setattr(palace3d, "build_palace_rooms", build)

    layout = asyncio.run(palace3d.get_palace_layout(vault_id, refresh=False, clusters=0))

    assert [room["name"] for room in layout["rooms"]] == ["build 2"]
    assert [room["name"] for room in database.list_palace_rooms(vault_id)] == cached


@pytest.mark.parametrize("name", ["स्मृति महल", "记忆宫殿", "Дворец памяти"])
def test_non_latin_room_names_from_the_model_are_kept(name):
    from services.topic_clusters import label_cluster_with_llm

    class Llm:
        async def answer_general(self, prompt):
            return json.dumps({"room_name": name, "summary": "s", "image_prompt": "scene"})

    label = asyncio.run(label_cluster_with_llm([{"text": "x"}], Llm(), {"summary": "f"}))

    assert label["room_name"] == name


def test_local_room_keywords_keep_non_latin_words_whole():
    from services.topic_clusters import describe_clusters_locally

    chunk = {"text": "स्मृति महल स्मृति महल", "embedding": [1.0, 0.0], "metadata": {}}

    assert "स्मृति" in describe_clusters_locally([[chunk]])[0]["keywords"]


def _format(exc_text, message="failed"):
    try:
        raise RuntimeError(exc_text)
    except RuntimeError:
        import sys

        record = logging.LogRecord("t", logging.ERROR, __file__, 1, message, (), sys.exc_info())
    return logging_config.LocalIsoFormatter("%(message)s").format(record)


def test_tracebacks_and_prefixed_or_quoted_keys_are_redacted():
    output = _format(
        "proxy http://user:SECRET1@h:1 url?key=SECRET2",
        "OPENAI_API_KEY=SECRET3 {\"api_key\": \"SECRET4\"} {'key': 'SECRET5'}",
    )

    assert "Traceback" in output
    assert "SECRET" not in output


def test_blocked_rollover_keeps_backups_and_the_record(tmp_path, monkeypatch):
    log = tmp_path / "r.log"
    backup = tmp_path / "r.log.1"
    log.write_text("current\n", encoding="utf-8")
    backup.write_text("older\n", encoding="utf-8")

    def locked(source, target):
        raise PermissionError(32, "in use")

    monkeypatch.setattr(logging_config.os, "replace", locked)
    monkeypatch.setattr(logging_config.os, "rename", locked)
    handler = logging_config._SharedLogFileHandler(
        log, maxBytes=5, backupCount=3, encoding="utf-8"
    )
    try:
        handler.emit(logging.makeLogRecord({"msg": "next"}))
    finally:
        handler.close()

    assert log.read_text(encoding="utf-8") == "current\nnext\n"
    assert backup.read_text(encoding="utf-8") == "older\n"
