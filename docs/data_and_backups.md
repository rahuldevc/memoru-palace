# Data Management and Backups

## Runtime data

Default repository-root paths:

```text
backend/data/memory_palace.db   SQLite metadata and history
backend/chroma_data/            vector collections
backend/uploads/                uploaded source files
backend/static/audio/           generated MP3 files
backend/static/video/           generated room video briefings
logs/memory_palace.log          timestamped operational history
```

Model downloads normally live in user-level caches and are not part of application backup data.

## SQLite contents

SQLite stores:

- Vault metadata
- Document status and source information
- Chat sessions/messages/citation JSON
- Artifact Markdown history
- Audio-job status, script JSON, file path, and error message

The database uses foreign keys and WAL mode. A backup made while writes are active can require the `-wal` and `-shm` files.

## ChromaDB contents

Each vault maps to one collection named `vault_{id}`. Chroma stores vectors, chunk text, IDs, and scalar metadata. SQLite records do not contain embeddings.

A SQLite-only restore can list documents without restoring their retrievable chunks. A Chroma-only restore can leave vectors without matching UI records. Back them up together.

## Safe backup

1. Stop FastAPI.
2. Confirm no ingestion, YouTube, artifact, or audio job is running.
3. Copy SQLite, Chroma, uploads, audio, and video as one versioned set.
4. Restart FastAPI.

Example:

```bash
mkdir -p backups/2026-07-29
cp -a backend/data backups/2026-07-29/
cp -a backend/chroma_data backups/2026-07-29/
cp -a backend/uploads backups/2026-07-29/
cp -a backend/static/audio backups/2026-07-29/audio
cp -a backend/static/video backups/2026-07-29/video   # exists only after a room video was generated
cp -a logs backups/2026-07-29/
```

Keep backups outside the Git repository when they contain private sources.

## Restore

1. Stop FastAPI.
2. Move the current runtime directories aside.
3. Restore all directories from the same backup set.
4. Check filesystem ownership and permissions.
5. Start the application.
6. List vaults, query a known document, open an artifact, and play an audio file.

Do not merge unrelated SQLite and Chroma snapshots.

## Deletion behavior

Deleting a document through the API removes:

- Its Chroma chunks
- Its SQLite row
- Its local upload directory

Artifact and chat history are not rewritten because they are historical generated outputs. Existing text may continue to mention a deleted source.

Deleting a palace removes its sources, indexed chunks, uploads, chat history, artifacts, audio jobs and MP3 files, and 3D rooms. Room video files stay in `backend/static/video`.

Deleting files manually is not supported. It can create mismatched records.

## Demo data

Create or refresh the bundled demonstration vault with:

```bash
.venv/bin/python backend/scripts/seed_demo.py
```

The script skips sources that are already `ready` and re-adds any that an earlier run left unfinished or failed. The emergency response cache is stored separately in `demo/mock_responses.json` and is enabled only through configuration.

## Resetting local development data

Stop FastAPI and archive anything important first. Then remove runtime data:

```bash
rm -f backend/data/memory_palace.db*
rm -rf backend/chroma_data/* backend/uploads/* backend/static/audio/* backend/static/video/*
touch backend/chroma_data/.gitkeep backend/static/audio/.gitkeep
```

On Windows, delete the equivalent files with Explorer or PowerShell. Start the application to recreate the schema.

## Retention

The MVP does not automatically expire:

- Chat messages
- Artifact history
- Audio jobs and MP3 files
- Failed document records

For extended use, add explicit retention policies and coordinated cleanup rather than periodic filesystem deletion.
