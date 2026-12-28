"""SQLite schema and data-access helpers for the single-user MVP."""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from services.paths import configured_path

DEFAULT_DATABASE_PATH = configured_path("DATABASE_PATH", "backend/data/memory_palace.db")
logger = logging.getLogger(__name__)

DOCUMENT_COLUMNS = (
    "id, vault_id, filename, page_count, status, source_type, source_url, "
    "error_message, created_at"
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS vaults (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vault_id INTEGER NOT NULL,
    filename TEXT NOT NULL,
    page_count INTEGER,
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'processing', 'ready', 'error')),
    source_type TEXT NOT NULL DEFAULT 'document',
    source_url TEXT,
    content_hash TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (vault_id) REFERENCES vaults(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS chat_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vault_id INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (vault_id) REFERENCES vaults(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    citations_json TEXT,
    grounded INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (session_id) REFERENCES chat_sessions(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS artifacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vault_id INTEGER NOT NULL,
    type TEXT NOT NULL CHECK (type IN ('study_guide', 'faq', 'briefing')),
    content_md TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (vault_id) REFERENCES vaults(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS audio_jobs (
    id TEXT PRIMARY KEY,
    vault_id INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('generating', 'ready', 'error')),
    file_path TEXT,
    script_json TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (vault_id) REFERENCES vaults(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS palace_rooms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vault_id INTEGER NOT NULL,
    cluster_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    keywords_json TEXT NOT NULL DEFAULT '[]',
    coherence REAL NOT NULL DEFAULT 1.0,
    image_prompt TEXT NOT NULL,
    image_url TEXT NOT NULL,
    video_url TEXT,
    chunk_count INTEGER NOT NULL,
    position_json TEXT NOT NULL,
    chunk_ids_json TEXT NOT NULL,
    sources_json TEXT NOT NULL,
    page_index_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(vault_id, cluster_id),
    FOREIGN KEY (vault_id) REFERENCES vaults(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS app_flags (
    name TEXT PRIMARY KEY
);

CREATE INDEX IF NOT EXISTS idx_documents_vault_id ON documents(vault_id);
CREATE INDEX IF NOT EXISTS idx_chat_sessions_vault_id ON chat_sessions(vault_id);
CREATE INDEX IF NOT EXISTS idx_messages_session_id ON messages(session_id);
CREATE INDEX IF NOT EXISTS idx_artifacts_vault_id ON artifacts(vault_id);
CREATE INDEX IF NOT EXISTS idx_audio_jobs_vault_id ON audio_jobs(vault_id);
CREATE INDEX IF NOT EXISTS idx_palace_rooms_vault_id ON palace_rooms(vault_id);
"""


def _resolve_path(database_path: str | Path | None = None) -> Path:
    path = Path(database_path) if database_path is not None else DEFAULT_DATABASE_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


@contextmanager
def connection(database_path: str | Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(_resolve_path(database_path), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        logger.exception("database_operation_failed path=%s", _resolve_path(database_path))
        raise
    finally:
        conn.close()


def init_db(database_path: str | Path | None = None) -> None:
    """Create tables and apply additive migrations from earlier MVP weeks."""

    with connection(database_path) as conn:
        conn.executescript(SCHEMA_SQL)
        _migrate_documents_table(conn)
        _migrate_messages_table(conn)
        _migrate_palace_rooms_table(conn)


def fail_interrupted_jobs(database_path: str | Path | None = None) -> None:
    """Mark jobs left unfinished by a previous process as failed.

    Ingestion and audio jobs run only inside the server process, so call this at
    server startup only: nothing that is still pending then has a worker.
    """

    message = "Interrupted by a server restart"
    with connection(database_path) as conn:
        documents = conn.execute(
            "UPDATE documents SET status = 'error', error_message = ? "
            "WHERE status IN ('queued', 'processing')",
            (message,),
        ).rowcount
        audio_jobs = conn.execute(
            "UPDATE audio_jobs SET status = 'error', error_message = ? "
            "WHERE status = 'generating'",
            (message,),
        ).rowcount
    if documents or audio_jobs:
        logger.warning(
            "interrupted_jobs_failed documents=%s audio_jobs=%s", documents, audio_jobs
        )


def has_app_flag(name: str, database_path: str | Path | None = None) -> bool:
    with connection(database_path) as conn:
        row = conn.execute("SELECT 1 FROM app_flags WHERE name = ?", (name,)).fetchone()
    return row is not None


def set_app_flag(name: str, database_path: str | Path | None = None) -> None:
    with connection(database_path) as conn:
        conn.execute("INSERT OR IGNORE INTO app_flags(name) VALUES (?)", (name,))


def _migrate_messages_table(conn: sqlite3.Connection) -> None:
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(messages)")}
    if "grounded" not in columns:
        conn.execute("ALTER TABLE messages ADD COLUMN grounded INTEGER NOT NULL DEFAULT 1")


def _migrate_palace_rooms_table(conn: sqlite3.Connection) -> None:
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(palace_rooms)")}
    additions = {
        "summary": "TEXT NOT NULL DEFAULT ''",
        "keywords_json": "TEXT NOT NULL DEFAULT '[]'",
        "coherence": "REAL NOT NULL DEFAULT 1.0",
        "page_index_json": "TEXT NOT NULL DEFAULT '[]'",
        "video_url": "TEXT",
    }
    for column, definition in additions.items():
        if column not in columns:
            conn.execute(f"ALTER TABLE palace_rooms ADD COLUMN {column} {definition}")


def _migrate_documents_table(conn: sqlite3.Connection) -> None:
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(documents)")}
    if "source_type" not in columns:
        conn.execute(
            "ALTER TABLE documents ADD COLUMN source_type TEXT NOT NULL DEFAULT 'document'"
        )
    if "source_url" not in columns:
        conn.execute("ALTER TABLE documents ADD COLUMN source_url TEXT")
    if "content_hash" not in columns:
        conn.execute("ALTER TABLE documents ADD COLUMN content_hash TEXT")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_documents_vault_hash ON documents(vault_id, content_hash)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_documents_vault_url ON documents(vault_id, source_url)"
    )
    if "error_message" not in columns:
        conn.execute("ALTER TABLE documents ADD COLUMN error_message TEXT")
    if "created_at" not in columns:
        # SQLite does not allow datetime('now') as an ALTER TABLE default.
        conn.execute("ALTER TABLE documents ADD COLUMN created_at TEXT")
        conn.execute("UPDATE documents SET created_at = datetime('now') WHERE created_at IS NULL")


# Vaults ---------------------------------------------------------------------

def create_vault(name: str, database_path: str | Path | None = None) -> dict:
    cleaned_name = name.strip()
    if not cleaned_name:
        raise ValueError("Vault name cannot be empty")

    with connection(database_path) as conn:
        cursor = conn.execute("INSERT INTO vaults(name) VALUES (?)", (cleaned_name,))
        row = conn.execute(
            "SELECT id, name, created_at FROM vaults WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
    result = dict(row)
    logger.info("vault_created vault_id=%s", result["id"])
    return result


def get_vault(vault_id: int, database_path: str | Path | None = None) -> dict | None:
    with connection(database_path) as conn:
        row = conn.execute(
            "SELECT id, name, created_at FROM vaults WHERE id = ?", (vault_id,)
        ).fetchone()
    return dict(row) if row else None


def list_vaults(database_path: str | Path | None = None) -> list[dict]:
    with connection(database_path) as conn:
        rows = conn.execute(
            "SELECT id, name, created_at FROM vaults ORDER BY created_at DESC, id DESC"
        ).fetchall()
    return [dict(row) for row in rows]


def delete_vault(vault_id: int, database_path: str | Path | None = None) -> bool:
    """Delete a vault and everything the schema cascades from it."""

    with connection(database_path) as conn:
        cursor = conn.execute("DELETE FROM vaults WHERE id = ?", (vault_id,))
    deleted = cursor.rowcount > 0
    logger.info("vault_deleted vault_id=%s deleted=%s", vault_id, deleted)
    return deleted


def list_audio_job_files(vault_id: int, database_path: str | Path | None = None) -> list[str]:
    """Return the on-disk audio files a vault owns, before its rows cascade away."""

    with connection(database_path) as conn:
        rows = conn.execute(
            "SELECT file_path FROM audio_jobs WHERE vault_id = ? AND file_path IS NOT NULL",
            (vault_id,),
        ).fetchall()
    return [str(row["file_path"]) for row in rows]


def rename_vault(
    vault_id: int,
    name: str,
    database_path: str | Path | None = None,
) -> dict | None:
    cleaned_name = name.strip()
    if not cleaned_name:
        raise ValueError("Vault name cannot be empty")

    with connection(database_path) as conn:
        cursor = conn.execute("UPDATE vaults SET name = ? WHERE id = ?", (cleaned_name, vault_id))
        if cursor.rowcount == 0:
            return None
        row = conn.execute(
            "SELECT id, name, created_at FROM vaults WHERE id = ?", (vault_id,)
        ).fetchone()
    result = dict(row)
    logger.info("vault_renamed vault_id=%s", vault_id)
    return result


# Documents ------------------------------------------------------------------

def create_document(
    vault_id: int,
    filename: str,
    *,
    status: str = "queued",
    source_type: str = "document",
    source_url: str | None = None,
    database_path: str | Path | None = None,
) -> dict:
    with connection(database_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO documents(
                vault_id, filename, status, source_type, source_url, created_at
            )
            VALUES (?, ?, ?, ?, ?, datetime('now'))
            """,
            (vault_id, filename, status, source_type, source_url),
        )
        row = conn.execute(
            f"SELECT {DOCUMENT_COLUMNS} FROM documents WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    result = dict(row)
    logger.info(
        "document_created document_id=%s vault_id=%s source_type=%s status=%s",
        result["id"],
        vault_id,
        source_type,
        status,
    )
    return result


def get_document(document_id: int, database_path: str | Path | None = None) -> dict | None:
    with connection(database_path) as conn:
        row = conn.execute(
            f"SELECT {DOCUMENT_COLUMNS} FROM documents WHERE id = ?",
            (document_id,),
        ).fetchone()
    return dict(row) if row else None


def list_documents(vault_id: int, database_path: str | Path | None = None) -> list[dict]:
    with connection(database_path) as conn:
        rows = conn.execute(
            f"""
            SELECT {DOCUMENT_COLUMNS}
            FROM documents
            WHERE vault_id = ?
            ORDER BY COALESCE(created_at, '') DESC, id DESC
            """,
            (vault_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def update_document_content_hash(
    document_id: int,
    content_hash: str,
    database_path: str | Path | None = None,
) -> None:
    with connection(database_path) as conn:
        conn.execute(
            "UPDATE documents SET content_hash = ? WHERE id = ?",
            (content_hash, document_id),
        )


def find_duplicate_document_by_content_hash(
    vault_id: int,
    content_hash: str,
    *,
    exclude_document_id: int | None = None,
    database_path: str | Path | None = None,
) -> dict | None:
    query = (
        f"SELECT {DOCUMENT_COLUMNS} FROM documents "
        "WHERE vault_id = ? AND content_hash = ? AND status != 'error'"
    )
    params: list[int | str] = [vault_id, content_hash]
    if exclude_document_id is not None:
        query += " AND id != ?"
        params.append(exclude_document_id)
    query += " ORDER BY id ASC LIMIT 1"
    with connection(database_path) as conn:
        row = conn.execute(query, params).fetchone()
    return dict(row) if row else None


def find_duplicate_document_by_source_url(
    vault_id: int,
    source_url: str,
    *,
    source_type: str = "youtube",
    database_path: str | Path | None = None,
) -> dict | None:
    with connection(database_path) as conn:
        row = conn.execute(
            f"""
            SELECT {DOCUMENT_COLUMNS} FROM documents
            WHERE vault_id = ? AND source_url = ? AND source_type = ? AND status != 'error'
            ORDER BY id ASC LIMIT 1
            """,
            (vault_id, source_url, source_type),
        ).fetchone()
    return dict(row) if row else None


def update_document_status(
    document_id: int,
    status: str,
    *,
    page_count: int | None = None,
    error_message: str | None = None,
    database_path: str | Path | None = None,
) -> None:
    if status not in {"queued", "processing", "ready", "error"}:
        raise ValueError(f"Unsupported document status: {status}")

    with connection(database_path) as conn:
        conn.execute(
            """
            UPDATE documents
            SET status = ?,
                page_count = COALESCE(?, page_count),
                error_message = ?
            WHERE id = ?
            """,
            (status, page_count, error_message if status == "error" else None, document_id),
        )
    logger.info(
        "document_status_changed document_id=%s status=%s page_count=%s",
        document_id,
        status,
        page_count,
    )


def update_document_details(
    document_id: int,
    *,
    filename: str | None = None,
    source_url: str | None = None,
    database_path: str | Path | None = None,
) -> None:
    with connection(database_path) as conn:
        conn.execute(
            """
            UPDATE documents
            SET filename = COALESCE(?, filename), source_url = COALESCE(?, source_url)
            WHERE id = ?
            """,
            (filename, source_url, document_id),
        )


def delete_document(document_id: int, database_path: str | Path | None = None) -> bool:
    with connection(database_path) as conn:
        cursor = conn.execute("DELETE FROM documents WHERE id = ?", (document_id,))
    deleted = cursor.rowcount > 0
    logger.info("document_deleted document_id=%s deleted=%s", document_id, deleted)
    return deleted


# Artifacts ------------------------------------------------------------------

def create_artifact(
    vault_id: int,
    artifact_type: str,
    content_md: str,
    database_path: str | Path | None = None,
) -> dict:
    if artifact_type not in {"study_guide", "faq", "briefing"}:
        raise ValueError(f"Unsupported artifact type: {artifact_type}")
    if not content_md.strip():
        raise ValueError("Artifact content cannot be empty")

    with connection(database_path) as conn:
        cursor = conn.execute(
            "INSERT INTO artifacts(vault_id, type, content_md) VALUES (?, ?, ?)",
            (vault_id, artifact_type, content_md.strip()),
        )
        row = conn.execute(
            """
            SELECT id, vault_id, type, content_md, created_at
            FROM artifacts WHERE id = ?
            """,
            (cursor.lastrowid,),
        ).fetchone()
    result = dict(row)
    logger.info(
        "artifact_created artifact_id=%s vault_id=%s type=%s content_length=%s",
        result["id"],
        vault_id,
        artifact_type,
        len(content_md),
    )
    return result


def list_artifacts(vault_id: int, database_path: str | Path | None = None) -> list[dict]:
    with connection(database_path) as conn:
        rows = conn.execute(
            """
            SELECT id, vault_id, type, content_md, created_at
            FROM artifacts
            WHERE vault_id = ?
            ORDER BY created_at DESC, id DESC
            """,
            (vault_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_artifact(artifact_id: int, database_path: str | Path | None = None) -> dict | None:
    with connection(database_path) as conn:
        row = conn.execute(
            """
            SELECT id, vault_id, type, content_md, created_at
            FROM artifacts WHERE id = ?
            """,
            (artifact_id,),
        ).fetchone()
    return dict(row) if row else None


# Audio jobs -----------------------------------------------------------------

def create_audio_job(
    job_id: str,
    vault_id: int,
    database_path: str | Path | None = None,
) -> dict:
    with connection(database_path) as conn:
        conn.execute(
            "INSERT INTO audio_jobs(id, vault_id, status) VALUES (?, ?, 'generating')",
            (job_id, vault_id),
        )
        row = conn.execute(
            """
            SELECT id, vault_id, status, file_path, script_json, error_message, created_at
            FROM audio_jobs WHERE id = ?
            """,
            (job_id,),
        ).fetchone()
    logger.info("audio_job_created job_id=%s vault_id=%s", job_id, vault_id)
    return _decode_audio_job(row)


def update_audio_job(
    job_id: str,
    status: str,
    *,
    file_path: str | None = None,
    script: list[dict] | None = None,
    error_message: str | None = None,
    database_path: str | Path | None = None,
) -> None:
    if status not in {"generating", "ready", "error"}:
        raise ValueError(f"Unsupported audio status: {status}")
    script_json = json.dumps(script, ensure_ascii=False) if script is not None else None
    with connection(database_path) as conn:
        conn.execute(
            """
            UPDATE audio_jobs
            SET status = ?,
                file_path = COALESCE(?, file_path),
                script_json = COALESCE(?, script_json),
                error_message = ?
            WHERE id = ?
            """,
            (status, file_path, script_json, error_message, job_id),
        )
    logger.info(
        "audio_job_status_changed job_id=%s status=%s script_lines=%s has_file=%s",
        job_id,
        status,
        len(script or []),
        file_path is not None,
    )


def get_audio_job(job_id: str, database_path: str | Path | None = None) -> dict | None:
    with connection(database_path) as conn:
        row = conn.execute(
            """
            SELECT id, vault_id, status, file_path, script_json, error_message, created_at
            FROM audio_jobs WHERE id = ?
            """,
            (job_id,),
        ).fetchone()
    return _decode_audio_job(row) if row else None


def list_audio_jobs(vault_id: int, database_path: str | Path | None = None) -> list[dict]:
    with connection(database_path) as conn:
        rows = conn.execute(
            """
            SELECT id, vault_id, status, file_path, script_json, error_message, created_at
            FROM audio_jobs WHERE vault_id = ? ORDER BY created_at DESC, rowid DESC
            """,
            (vault_id,),
        ).fetchall()
    return [_decode_audio_job(row) for row in rows]


def delete_audio_job(job_id: str, database_path: str | Path | None = None) -> bool:
    with connection(database_path) as conn:
        cursor = conn.execute("DELETE FROM audio_jobs WHERE id = ?", (job_id,))
    return cursor.rowcount > 0


def _decode_audio_job(row: sqlite3.Row) -> dict:
    result = dict(row)
    result["script"] = json.loads(result.pop("script_json") or "[]")
    # Safe regardless of where AUDIO_OUTPUT_DIR points: main.py mounts that exact
    # directory at /static/audio, so the served path always tracks the setting.
    result["url"] = (
        f"/static/audio/{Path(result['file_path']).name}" if result["file_path"] else None
    )
    return result


# 3D palace rooms ------------------------------------------------------------

def replace_palace_rooms(
    vault_id: int,
    rooms: list[dict],
    database_path: str | Path | None = None,
) -> list[dict]:
    with connection(database_path) as conn:
        conn.execute("DELETE FROM palace_rooms WHERE vault_id = ?", (vault_id,))
        for room in rooms:
            conn.execute(
                """
                INSERT INTO palace_rooms(
                    vault_id, cluster_id, name, summary, keywords_json, coherence,
                    image_prompt, image_url, video_url, chunk_count, position_json,
                    chunk_ids_json, sources_json, page_index_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    vault_id,
                    room["cluster_id"],
                    room["name"],
                    room.get("summary", ""),
                    json.dumps(room.get("keywords", []), ensure_ascii=False),
                    room.get("coherence", 1.0),
                    room["image_prompt"],
                    room["image_url"],
                    room.get("video_url"),
                    room["chunk_count"],
                    json.dumps(room["position"]),
                    json.dumps(room["chunk_ids"]),
                    json.dumps(room["sources"], ensure_ascii=False),
                    json.dumps(room.get("page_index", []), ensure_ascii=False),
                ),
            )
    logger.info("palace_rooms_replaced vault_id=%s rooms=%s", vault_id, len(rooms))
    return list_palace_rooms(vault_id, database_path)


def list_palace_rooms(
    vault_id: int,
    database_path: str | Path | None = None,
) -> list[dict]:
    with connection(database_path) as conn:
        rows = conn.execute(
            """
            SELECT id, vault_id, cluster_id, name, summary, keywords_json, coherence,
                   image_prompt, image_url, video_url, chunk_count, position_json,
                   chunk_ids_json, sources_json, page_index_json, created_at
            FROM palace_rooms WHERE vault_id = ? ORDER BY cluster_id ASC
            """,
            (vault_id,),
        ).fetchall()
    return [_decode_palace_room(row) for row in rows]


def update_palace_room_video(
    vault_id: int,
    cluster_id: int,
    video_url: str | None,
    database_path: str | Path | None = None,
) -> bool:
    """Persist a room briefing URL so video whiteboards survive a page reload."""

    with connection(database_path) as conn:
        cursor = conn.execute(
            "UPDATE palace_rooms SET video_url = ? WHERE vault_id = ? AND cluster_id = ?",
            (video_url, vault_id, cluster_id),
        )
    updated = cursor.rowcount > 0
    logger.info(
        "palace_room_video_updated vault_id=%s cluster_id=%s updated=%s",
        vault_id,
        cluster_id,
        updated,
    )
    return updated


def update_palace_room(
    vault_id: int,
    cluster_id: int,
    *,
    name: str | None = None,
    summary: str | None = None,
    keywords: list[str] | None = None,
    database_path: str | Path | None = None,
) -> dict | None:
    """Update mutable fields on a single palace room."""

    sets: list[str] = []
    params: list[object] = []
    if name is not None:
        sets.append("name = ?")
        params.append(name)
    if summary is not None:
        sets.append("summary = ?")
        params.append(summary)
    if keywords is not None:
        sets.append("keywords_json = ?")
        params.append(json.dumps(keywords))
    if not sets:
        return None
    params.extend([vault_id, cluster_id])
    with connection(database_path) as conn:
        conn.execute(
            f"UPDATE palace_rooms SET {', '.join(sets)} WHERE vault_id = ? AND cluster_id = ?",
            params,
        )
        row = conn.execute(
            """
            SELECT id, vault_id, cluster_id, name, summary, keywords_json,
                   coherence, image_prompt, image_url, video_url, chunk_count,
                   position_json, chunk_ids_json, sources_json, page_index_json,
                   created_at
            FROM palace_rooms WHERE vault_id = ? AND cluster_id = ?
            """,
            (vault_id, cluster_id),
        ).fetchone()
    if row is None:
        return None
    room = _decode_palace_room(row)
    logger.info("palace_room_updated vault_id=%s cluster_id=%s", vault_id, cluster_id)
    return room


def clear_palace_rooms(
    vault_id: int,
    database_path: str | Path | None = None,
) -> None:
    with connection(database_path) as conn:
        conn.execute("DELETE FROM palace_rooms WHERE vault_id = ?", (vault_id,))
    logger.info("palace_rooms_cleared vault_id=%s", vault_id)


def _decode_palace_room(row: sqlite3.Row) -> dict:
    room = dict(row)
    room["position"] = json.loads(room.pop("position_json"))
    room["chunk_ids"] = json.loads(room.pop("chunk_ids_json"))
    room["sources"] = json.loads(room.pop("sources_json"))
    room["keywords"] = json.loads(room.pop("keywords_json") or "[]")
    room["page_index"] = json.loads(room.pop("page_index_json") or "[]")
    room.setdefault("video_url", None)
    return room


# Chat history ---------------------------------------------------------------

def create_chat_session(vault_id: int, database_path: str | Path | None = None) -> dict:
    with connection(database_path) as conn:
        cursor = conn.execute("INSERT INTO chat_sessions(vault_id) VALUES (?)", (vault_id,))
        row = conn.execute(
            "SELECT id, vault_id, created_at FROM chat_sessions WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    result = dict(row)
    logger.info("chat_session_created session_id=%s vault_id=%s", result["id"], vault_id)
    return result


def get_chat_session(session_id: int, database_path: str | Path | None = None) -> dict | None:
    with connection(database_path) as conn:
        row = conn.execute(
            "SELECT id, vault_id, created_at FROM chat_sessions WHERE id = ?", (session_id,)
        ).fetchone()
    return dict(row) if row else None


def list_chat_sessions(vault_id: int, database_path: str | Path | None = None) -> list[dict]:
    with connection(database_path) as conn:
        rows = conn.execute(
            """
            SELECT
                cs.id,
                cs.vault_id,
                cs.created_at,
                COALESCE(MAX(m.created_at), cs.created_at) AS updated_at,
                COUNT(m.id) AS message_count,
                COALESCE(
                    (
                        SELECT substr(content, 1, 80)
                        FROM messages first_message
                        WHERE first_message.session_id = cs.id
                          AND first_message.role = 'user'
                        ORDER BY first_message.id ASC
                        LIMIT 1
                    ),
                    'New conversation'
                ) AS title
            FROM chat_sessions cs
            LEFT JOIN messages m ON m.session_id = cs.id
            WHERE cs.vault_id = ?
            GROUP BY cs.id
            ORDER BY updated_at DESC, cs.id DESC
            """,
            (vault_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def add_message(
    session_id: int,
    role: str,
    content: str,
    *,
    citations: list[dict] | None = None,
    grounded: bool = True,
    database_path: str | Path | None = None,
) -> dict:
    if role not in {"user", "assistant"}:
        raise ValueError(f"Unsupported message role: {role}")

    citations_json = json.dumps(citations, ensure_ascii=False) if citations is not None else None
    with connection(database_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO messages(session_id, role, content, citations_json, grounded)
            VALUES (?, ?, ?, ?, ?)
            """,
            (session_id, role, content, citations_json, int(grounded)),
        )
        row = conn.execute(
            """
            SELECT id, session_id, role, content, citations_json, grounded, created_at
            FROM messages WHERE id = ?
            """,
            (cursor.lastrowid,),
        ).fetchone()
    result = dict(row)
    result["citations"] = json.loads(result.pop("citations_json") or "[]")
    result["grounded"] = bool(result["grounded"])
    logger.info(
        "chat_message_created message_id=%s session_id=%s role=%s "
        "content_length=%s citation_count=%s",
        result["id"],
        session_id,
        role,
        len(content),
        len(result["citations"]),
    )
    return result


def list_messages(session_id: int, database_path: str | Path | None = None) -> list[dict]:
    with connection(database_path) as conn:
        rows = conn.execute(
            """
            SELECT id, session_id, role, content, citations_json, grounded, created_at
            FROM messages WHERE session_id = ? ORDER BY id ASC
            """,
            (session_id,),
        ).fetchall()

    messages: list[dict] = []
    for row in rows:
        message = dict(row)
        message["citations"] = json.loads(message.pop("citations_json") or "[]")
        message["grounded"] = bool(message["grounded"])
        messages.append(message)
    return messages
