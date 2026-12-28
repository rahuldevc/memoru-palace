# Error Handling

This document describes how Memory Palace detects, reports, logs, and recovers from failures.

## Error-handling principles

1. Reject invalid input at the HTTP boundary.
2. Return human-readable errors without exposing secrets.
3. Move long-running work to background tasks.
4. Persist background-job failure state so polling terminates.
5. Retry only transient external-service failures.
6. Never show an answer that fails grounding or citation validation.
7. Keep frontend recovery available through retry, reload, or a safe empty state.

## Standard HTTP errors

| Status | Meaning in Memory Palace | Typical examples |
|---:|---|---|
| `400` | Invalid request state | Empty filename, invalid query at service boundary |
| `404` | Resource does not exist in the requested vault | Vault, document, chat session, or audio job not found |
| `409` | Current state conflicts with the operation | Deleting a document or palace while a job is active; audio requested without a ready source |
| `413` | Upload exceeds `MAX_UPLOAD_BYTES` | File larger than 50 MB by default |
| `415` | Unsupported media type | Extension outside PDF, DOCX, MD, Markdown, or TXT |
| `422` | Valid JSON but unusable content | Invalid YouTube URL; insufficient artifact context; unresolved artifact citations |
| `429` | AI provider rate limit | Retries exhausted; `Retry-After` is returned when available |
| `500` | Unexpected server-side failure | Upload persistence failure |
| `502` | Upstream model generation failed | Provider error, unknown model name, or interrupted generation |
| `503` | Required service is not configured | Missing API key or model name for the selected provider |

FastAPI validation can also return `422` for malformed JSON or incorrect field types.

## Structured API error body

Most synchronous errors use FastAPI's standard shape:

```json
{
  "detail": "Human-readable explanation"
}
```

The frontend converts this into `ApiError(message, status, retryAfter)`.

## Ingestion errors

Document and YouTube endpoints return `202 Accepted` after creating a job record. Later failures do not change the original HTTP response. Instead, polling shows:

```json
{
  "status": "error"
}
```

The backend logs the exception and stack trace. Users can delete failed source records and retry. Files that exceed the upload limit are removed immediately.

Common failure points:

- Parser cannot open a damaged document.
- Tesseract is not installed.
- No readable text is produced.
- Model download or embedding fails.
- YouTube blocks extraction.
- ffmpeg is missing.
- Whisper runs out of memory.

## Chat errors and grounding failures

Provider rate-limit errors use exponential backoff for at most three retries. After exhaustion, the API returns `429` and the frontend displays the retry delay.

A response is not accepted merely because the model returned text. The server checks that:

- At least one citation resolves to retrieved context.
- Every emitted citation marker resolves.
- The exact refusal remains uncited.

If validation fails, the answer becomes:

```text
Not found in source documents.
```

This is a safety decision, not an application error.

## SSE chat errors

`POST /vaults/{vault_id}/chat/stream` emits events:

```text
event: token
data: {"text":"..."}

event: done
data: {"answer":"...","citations":[],"session_id":1}
```

Failures use:

```text
event: error
data: {"message":"...","retry_after":2}
```

The full answer is grounded before token events are released. If the connection ends without a `done` event, the browser raises `The chat stream ended unexpectedly.`

## Artifact errors

Artifact generation is rejected when:

- The vault has no retrievable source chunks.
- The model refuses due to insufficient source information.
- No citation is emitted.
- Any citation does not resolve to retrieved context.

Rejected artifacts are not written to SQLite.

## Audio errors

Audio generation returns a job immediately. The job later becomes `ready` or `error`. The stored `error_message` is limited before display. Typical causes are malformed dialogue after retry, edge-tts network failure, missing ffmpeg, or MP3 decode/export errors.

A partial destination MP3 is deleted when synthesis fails. Temporary per-line audio files are created under a temporary directory and cleaned automatically.

## Frontend recovery

The frontend provides:

- Request-level readable error banners
- Retry buttons on vault loading
- Upload and YouTube field errors
- Artifact and audio error states
- Rate-limit (429) messages
- A global `error` and `unhandledrejection` boundary
- Reload and return-home controls

The document poller intentionally keeps the last successful state when one poll fails and retries on the next interval.

## Logging

Set `LOG_LEVEL=INFO` or `DEBUG`. Background failures use `logger.exception`, which includes a stack trace. Never log API keys, full authorization headers, or private source text in new error handlers.

## Adding a new error path

When adding a feature:

1. Define a domain exception in the service layer.
2. Catch it in the router and map it to an appropriate HTTP status.
3. Do not catch `Exception` unless recording a terminal background-job state.
4. Add a failing-path test.
5. Add a frontend message for any new asynchronous status.
6. Confirm secrets and source content are not exposed.
