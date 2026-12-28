# API Reference

Base URL for local development: `http://localhost:8000`.

Interactive OpenAPI documentation is available at `/docs`.

## System

### `GET /health`

```json
{
  "status": "ok",
  "service": "memory-palace-api",
  "version": "1.0.0"
}
```

## Vaults

### `GET /vaults`

Returns vaults newest first.

### `POST /vaults`

```json
{"name":"Research Demo"}
```

Returns `201 Created`.

### `PATCH /vaults/{vault_id}`

```json
{"name":"Renamed Palace"}
```

### `DELETE /vaults/{vault_id}`

Returns `204 No Content` and removes the palace with its sources, vectors, uploads, history, and audio files. Returns `409` while ingestion or audio generation is active.

## Documents

### `GET /vaults/{vault_id}/documents`

Document status is one of `queued`, `processing`, `ready`, or `error`.

```json
[
  {
    "id": 1,
    "vault_id": 1,
    "filename": "notes.pdf",
    "page_count": 12,
    "status": "ready",
    "source_type": "pdf",
    "source_url": null,
    "created_at": "2026-07-29T10:00:00"
  }
]
```

### `POST /vaults/{vault_id}/documents`

Multipart field: `file`.

```bash
curl -X POST http://localhost:8000/vaults/1/documents \
  -F 'file=@notes.pdf'
```

Returns `202 Accepted`. Poll the document list for completion.

### `GET /vaults/{vault_id}/documents/{document_id}/content`

Returns the source's indexed chunks for the frontend source inspector. Each chunk includes page number, text, chunk ID, and optional YouTube timestamps. It never returns embeddings.

### `GET /vaults/{vault_id}/documents/{document_id}/download`

Downloads the original uploaded file when it is still available. YouTube and bundled demo sources may not have a downloadable local original.

### `DELETE /vaults/{vault_id}/documents/{document_id}`

Returns `204 No Content`. Deletion removes the SQLite row, matching Chroma chunks, and local upload directory. Active jobs return `409`.

## YouTube

### `POST /vaults/{vault_id}/youtube`

```json
{"url":"https://www.youtube.com/watch?v=..."}
```

Returns a queued document with `source_type: youtube`. Poll the document list.

## 3D palace

### `GET /vaults/{vault_id}/3d-layout`

Clusters stored chunk embeddings into dynamically discovered topic rooms and returns discriminative room names, source-only summaries, keywords, semantic-coherence scores, room mnemonic image URLs, gallery positions, chunk IDs, per-page references, timestamps, and grouped filename/page indexes. Results are cached in SQLite. Use `?refresh=true&clusters=0` for automatic topic discovery or set `clusters` from 1 to 16 for manual room detail.

### `PATCH /vaults/{vault_id}/rooms/{cluster_id}`

Updates a room's `name`, `summary`, or `keywords`.

### `GET /vaults/{vault_id}/rooms/{cluster_id}/download`

Downloads a room summary. `format` is `pdf` (default), `docx`, `pptx`, `txt`, or `md`.

### `POST /vaults/{vault_id}/rooms/{cluster_id}/video`

Creates a room video briefing according to `ROOM_VIDEO_PROVIDER`. With the default `none`, the response has status `disabled`; bundled showcase rooms return their ready-made video.

## Chat

### `POST /vaults/{vault_id}/chat`

```json
{
  "query": "What does ACID stand for?",
  "chat_history": [],
  "session_id": null,
  "grounded": true
}
```

Response:

```json
{
  "answer": "ACID stands for ... [databases.md, p.1]",
  "citations": [
    {
      "filename": "databases.md",
      "page_num": 1,
      "chunk_text": "Raw supporting chunk..."
    }
  ],
  "session_id": 1,
  "grounded": true
}
```

Set `grounded: false` for the selected model's general knowledge without retrieval or source citations. Pass `session_id` on later requests. `chat_history` is copied into a newly created session only.

### `GET /vaults/{vault_id}/chat/sessions`

Returns persisted palace conversations with title, message count, and last-update time.

### `GET /vaults/{vault_id}/chat/sessions/{session_id}`

Returns one conversation and all stored messages, citations, timestamps, and grounded/general mode metadata.

### `POST /vaults/{vault_id}/chat/stream`

Uses the same request body and returns Server-Sent Events.

Token event:

```text
event: token
data: {"text":"Grounded display text"}
```

Completion event:

```text
event: done
data: {"answer":"...","citations":[...],"session_id":1}
```

Error event:

```text
event: error
data: {"message":"Gemini rate limit reached.","retry_after":2}
```

The backend validates the complete answer before emitting display tokens.

## Artifacts

### `POST /vaults/{vault_id}/artifacts`

```json
{"type":"study_guide"}
```

Allowed types:

- `study_guide`
- `faq`
- `briefing`

Returns `201 Created` with Markdown in `content_md`.

### `GET /vaults/{vault_id}/artifacts`

Returns persisted artifacts newest first.

### `GET /vaults/{vault_id}/artifacts/{artifact_id}/download`

Downloads a saved artifact. `format` is `pdf` (default), `docx`, `pptx`, `txt`, or `md`.

## Audio

### `POST /vaults/{vault_id}/audio`

Creates a background audio job and returns `202 Accepted`.

```json
{
  "job_id": "hex-id",
  "vault_id": 1,
  "status": "generating",
  "url": null,
  "script": [],
  "error_message": null,
  "created_at": "2026-07-29T10:00:00"
}
```

### `GET /vaults/{vault_id}/audio`

Returns audio-job history.

### `GET /vaults/{vault_id}/audio/{job_id}`

Poll until `status` is `ready` or `error`. A ready job contains a `/static/audio/...` URL and alternating script lines.

## Settings

### `GET /settings`

Returns configurable local settings. API keys for Gemini, OpenRouter, OpenAI, Anthropic, and xAI are never returned; only configured flags and masked hints are exposed.

### `PUT /settings`

Persists supplied settings to the repository-root `.env`, or to `SETTINGS_ENV_FILE` when that variable is set. Empty provider-key fields keep existing keys; the corresponding `clear_*_api_key` flag removes one. The response lists fields that require a restart.

### `POST /settings/test-provider`

Runs a small request using the selected provider, saved key, and model. It may consume a small amount of quota. A blank model returns `503` and an unknown model returns `502`; the message asks for a model name.

## Frontend and generated content

| URL | Content |
|---|---|
| `http://localhost:3000` | Next.js App Router frontend |
| `http://localhost:3000/api/*` | Next.js rewrite to FastAPI |
| `http://localhost:8000/docs` | FastAPI OpenAPI documentation |
| `http://localhost:8000/static/audio/*` | Generated MP3 files |

## Error responses

Synchronous failures generally return:

```json
{"detail":"Explanation"}
```

See [error_handling.md](error_handling.md) for status mappings and background-job behavior.
