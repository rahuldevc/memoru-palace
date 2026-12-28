# User Guide

## Start Memory Palace

```bash
python run.py
```

Open <http://localhost:3000>. FastAPI API documentation remains at <http://localhost:8000/docs>.

## Create a palace

1. Select **New palace**.
2. Enter a descriptive name.
3. Open the created palace.

A palace is an isolated source and vector collection. Chat, artifacts, and audio use only sources from the current palace.

## Add documents

1. Expand **Add more documents** in the sidebar.
2. Drag files into the drop zone or select **browse**.
3. Wait for status to move through `Queued`, `Processing`, and `Ready`.

Supported files:

- PDF
- DOCX
- Markdown
- Plain text

A red `Error` status means ingestion failed. Check the server log, delete the failed item, correct the underlying issue, and retry.

## Add a YouTube source

1. Paste one or more YouTube URLs in the sidebar, one URL per line.
2. Select **Queue**.
3. Keep FastAPI running while the jobs move through `Queued → Processing → Ready`.
4. Memory Palace processes one YouTube/Whisper job at a time so the shared model is not invoked concurrently; later videos remain queued and start automatically.

YouTube pages represent approximately 300 transcript words and may include timestamps internally.

## Manage and inspect sources

- Select a source name in the sidebar to open the source inspector.
- The inspector displays indexed chunks, page numbers, and YouTube timestamps.
- Use **Download original** when the uploaded file is available.
- Use **Open video** for YouTube sources.
- Use the pencil control to rename the palace.
- Hover over a source and select `×` to delete it.
- Active ingestion jobs cannot be deleted.
- Deleting a ready source removes its metadata, indexed chunks, and local upload.

## Configure the application

Select the gear icon beside **Connected** on the home page. The Settings page includes a scrollable AI-provider selector for Gemini, OpenRouter, OpenAI, Anthropic Claude, and xAI Grok, plus provider-specific keys/models, upload size, YouTube cookies, Whisper, audio voices, logging, storage paths, CORS, and demo cache.

The current Gemini key is never sent back to the browser. Enter a value only to add or replace it. Settings that affect startup or storage show a restart-required notice after saving.

## Explore the 3D memory palace

1. Add at least one ready source.
2. Open **3D Palace** in the sidebar.
3. Keep **Auto topics** for semantic room discovery, or choose 3, 5, 8, 12, or 16 rooms and select **Rebuild rooms**.
4. Wait while embeddings are clustered into topic rooms. Automatic mode keeps unrelated chunks separate and subdivides oversized themes.
5. Move through the long interior gallery and furnished topic chambers with `W`, `A`, `S`, and `D`; use the mouse to look around.
6. Select **Full browser view** to fill the browser viewport while keeping browser tabs and address bar visible. Press `Esc` to exit.
7. Click a room interior or use the room list to inspect its topic summary, discriminative keywords, coherence score, filename/page ranges, per-page chunk counts, and representative source previews.
8. Use **Listen to room** for local browser narration or **Ask about this room** for a prefilled grounded chat question.

Room layouts are cached and automatically invalidated when sources are added or removed. Room mnemonic images are generated locally by default and work offline; set `PALACE_IMAGE_PROVIDER=pollinations` to use the external generator instead, which requires internet access and sends topic prompts to a third party.

## Ask questions

1. Open **Chat**.
2. Enter a source-answerable question.
3. Wait for the streamed response.
4. Select a citation chip to inspect the raw chunk and page number.

A safe refusal appears when the source does not contain the answer:

```text
Not found in source documents.
```

A refusal can also occur if the model emits missing or invalid citations.

## Grounded and general AI modes

The composer includes a mode toggle:

- **Sources only** retrieves from the current palace, validates citations, and refuses unsupported questions.
- **General AI** allows Gemini to answer from general model knowledge without source citations.

General AI responses are clearly labelled as not source-grounded. Switch back to Sources only whenever claims must be traceable to uploaded material.

## Continue or restore a conversation

Follow-up messages append to the active SQLite chat session. Select **History** to reopen any previous conversation in the palace. Selecting **New chat** clears only the current view; earlier sessions remain available in History.

## Generate study artifacts

Open **Artifacts** and choose:

- **Study Guide** — concepts, themes, definitions, and summary
- **FAQ** — ten questions and detailed answers
- **Briefing Document** — executive summary, findings, implications, and open questions

Generated Markdown is saved in artifact history. You can copy it or download a `.md` file.

Artifacts use the twenty most relevant chunks and are rejected if citations cannot be resolved.

## Generate an audio overview

1. Ensure at least one source is ready.
2. Open **Audio**.
3. Select **Generate overview**.
4. Keep the server running while it creates the script, voices, and MP3.
5. Polling stops automatically at `Ready` or `Error`.

The player supports:

- Play and pause
- Seeking
- Elapsed and total duration
- `0.75×`, `1×`, `1.25×`, and `1.5×` speed
- Alex/Jordan transcript display

By default, audio uses Gemini for the dialogue and edge-tts for speech. The optional `setup_kokoro.bat` installs Kokoro-82M for local speech. Selecting **Local extractive** as the script provider also allows audio generation without a Gemini key. ffmpeg remains required for MP3 stitching.

## Demo mode

Normal users should keep `DEMO_CACHE_ENABLED=false`. The cache exists only to protect a scheduled examiner demo from Gemini quota or connectivity failure. Cached responses match a small exact-question list.

## Data location

By default:

```text
backend/data/             SQLite
backend/chroma_data/      vectors
backend/uploads/          uploads
backend/static/audio/     MP3 files
```

See [data_and_backups.md](data_and_backups.md) before moving or restoring these directories.
