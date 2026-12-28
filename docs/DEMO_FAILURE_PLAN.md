# Demo Failure and Recovery Plan

## AI provider quota or network failure

Set the following before starting FastAPI:

```bash
export DEMO_CACHE_ENABLED=true
```

In a Windows Command Prompt use `set DEMO_CACHE_ENABLED=true`, then run `start.bat` from the same window.

The exact demo questions in `demo/mock_responses.json` will return deterministic cited responses. Keep the cache disabled during normal development.

## edge-tts unavailable

- Generate the demo audio one day before the presentation.
- Keep the resulting MP3 under `backend/static/audio/`.
- Confirm the corresponding SQLite audio job still points to that file.
- Keep a second copy outside the repository.

## YouTube download or Whisper delay

- Use a short, previously tested video.
- Keep a ready YouTube source in the Research Demo vault.
- Explain the pipeline while showing the persisted transcript.

## OCR delay

Use a small digital PDF for the live upload. Keep a scanned-PDF result pre-ingested and explain that Tesseract is the fallback when page text is under 50 characters.

## Chroma or SQLite corruption

1. Stop FastAPI.
2. Restore the zipped demo copy of `backend/data/`, `backend/chroma_data/`, `backend/uploads/`, and `backend/static/audio/`.
3. Restart and check `/health`.

## Complete application failure

Keep an offline screen recording showing:

1. Vault creation and ingestion.
2. Cited chat and citation drawer.
3. Exact off-topic refusal.
4. Artifact generation.
5. Audio playback.

A screen recording must be produced manually on the final demo machine because this repository cannot record that machine's browser or audio devices.
