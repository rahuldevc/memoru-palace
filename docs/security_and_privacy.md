# Security and Privacy

Memory Palace v1 is a single-user final-year-project MVP. It is not a hardened multi-tenant production service.

## Trust boundary

Local components:

- Source parsing
- OCR
- Whisper transcription
- MiniLM embeddings
- ChromaDB
- SQLite
- Uploaded files and generated audio

External services:

- The selected AI provider receives retrieved source chunks and user questions.
- edge-tts receives dialogue lines when selected.
- YouTube/yt-dlp accesses the supplied video URL.
- Room mnemonic images are generated locally by default (`PALACE_IMAGE_PROVIDER=local`); nothing derived from sources leaves the machine.
- Setting `PALACE_IMAGE_PROVIDER=pollinations` opts in to a third-party image generator, which then receives topic-image prompts written from your source material (short room names and keywords, not full chunks).
- The browser downloads font data for the 3D room labels from `cdn.jsdelivr.net`. No source content is sent. Offline, the 3D view works without those labels.
- With the default TTS provider (`edge`), audio overview lines are sent to Microsoft Edge TTS for synthesis. Set `TTS_PROVIDER=kokoro` to synthesize locally.
- Selecting any AI provider sends retrieved source chunks to that provider for grounded answers, artifacts, and audio scripts.

Do not use sensitive sources without understanding these external data flows.

## Authentication

There is no authentication or authorization in v1. Anyone who can reach the server can list vaults, upload/delete documents, read generated history, start model jobs, and modify the local Settings page. Keep the application bound to localhost unless authentication is added.

The backend binds to `127.0.0.1` by default:

```bash
python run.py --host 127.0.0.1
```

The Next.js server started by `start.bat` and `start.sh` listens on all network interfaces and proxies `/api` to the backend. Block port 3000 with a firewall on untrusted networks, or start the frontend yourself with `npm --prefix frontend run dev -- -H 127.0.0.1`.

Do not expose `0.0.0.0`, a public tunnel, or a public cloud endpoint without adding authentication and access control.

## Secrets

- Store provider API keys only in `.env` or a secret manager.
- `.env` is excluded from source control.
- Never place the key in frontend JavaScript.
- Rotate a key immediately if it appears in logs, commits, screenshots, or shared archives.

## Upload security

Current controls:

- Extension allowlist
- 50 MB default size limit
- Filename path-component removal and character sanitization
- Per-vault/per-document storage directories

Not included:

- Malware scanning
- Content-type signature validation
- PDF/DOCX sandboxing
- Per-user quotas

Treat uploaded files as untrusted. Run the service with a non-administrator account and restrict filesystem permissions.

## YouTube URL validation

The API accepts only HTTP(S) URLs whose host is YouTube, youtu.be, or youtube-nocookie.com. This reduces SSRF risk. Keep validation in place when adding more URL-based sources; never pass arbitrary user URLs to download tools.

## HTML and model output

The frontend escapes source- and model-controlled text. Artifact Markdown is rendered with `react-markdown`, which does not render raw HTML. Do not enable raw HTML or inject model output with `innerHTML`.

## Grounded versus general AI

The chat toggle can deliberately disable source grounding. In **General AI** mode, the selected model may use model knowledge and responses do not carry palace citations. This mode is visually labelled but should not be used when traceability is required.

## Citation safety

Citation validation is a grounding and integrity control, not proof that a source is correct. It verifies that emitted markers resolve to retrieved chunks. Users must still assess source quality.

## CORS

The example configuration includes local preview origins for convenience. `null` and `*` are rejected. For anything beyond local development:

- Remove unused localhost ports.
- Allow only the deployed frontend origin.
- Use HTTPS.

CORS is not authentication.

## Demo cache

`DEMO_CACHE_ENABLED=true` bypasses live retrieval/model generation for a small exact-question list. It exists for examiner-demo continuity. Keep it disabled during real use, evaluation, and screenshots claiming live model behavior.

## Logging and errors

Avoid logging:

- API keys
- Entire private documents
- Authorization headers
- Full source chunks unless explicitly debugging locally

Audio job errors are persisted for UI display; avoid including secrets in new upstream exception messages.

## Dependency and system risk

Document parsers, yt-dlp, ffmpeg, Tesseract, ML frameworks, and browser code have independent security lifecycles. Before public deployment:

- Scan dependencies and the container image.
- Update vulnerable packages with regression testing.
- Run as a non-root user.
- Add resource/time limits for parsing and transcription.
- Add authentication, CSRF considerations, audit logs, and rate limits.
- Separate durable job workers from the API process.

## Privacy checklist

Before ingesting a source, ask:

1. Is upload to the selected AI provider permitted for retrieved excerpts?
2. Is sending script text to edge-tts permitted?
3. Does the YouTube content permit local processing?
4. Is the local machine and backup location trusted?
5. Should the vault and generated outputs be deleted after the task?
