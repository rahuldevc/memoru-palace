# Examiner Demo Checklist

## Environment

- [ ] Python 3.11 virtual environment activates.
- [ ] The AI provider's API key and model name are configured and quota is available.
- [ ] Tesseract and ffmpeg commands are available.
- [ ] `/health` returns `status: ok`.
- [ ] Research Demo vault is pre-seeded.

## Required demonstrations

- [ ] Upload a source and show ingestion state changes.
- [ ] Show PDF or Markdown plus a YouTube source in one vault.
- [ ] Ask three source-answerable questions.
- [ ] Open a citation and show the raw evidence.
- [ ] Ask an off-topic question and show the exact refusal.
- [ ] Generate a cited Study Guide in under 15 seconds when quota permits.
- [ ] Open artifact history and download Markdown.
- [ ] Play a dual-voice audio overview.
- [ ] Show the 30-question evaluation dataset.

## Technical evidence

- [ ] `pytest` passes.
- [ ] Ruff passes.
- [ ] MiniLM loads once per process.
- [ ] ChromaDB uses persistent per-vault collections.
- [ ] Metadata includes filename, page number, chunk ID, and vault ID.
- [ ] SQLite contains vault, document, chat, artifact, and audio-job records.
- [ ] Secrets are loaded from environment variables.

## Final cleanup

- [ ] Browser cache was hard-refreshed after the latest frontend release.
- [ ] Pre-generated audio opens correctly.
- [ ] Screen recording and presentation slides are available offline.
- [ ] Laptop power, network, and audio output are confirmed.
