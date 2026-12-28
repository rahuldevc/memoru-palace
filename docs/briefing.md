# Memory Palace Project Briefing

## What the project is

Memory Palace is a local-first retrieval-augmented learning application. A user creates a palace, adds documents or a YouTube video, asks questions, generates study material, and creates an audio overview. Source-grounded mode restricts claims to retrieved source chunks and resolves page-level citations. General AI mode is available when outside knowledge is needed.

## How it functions

```text
Source upload or YouTube URL
  → parse or transcribe
  → split into metadata-preserving chunks
  → create local MiniLM embeddings
  → store in a per-palace ChromaDB collection
  → retrieve with BM25 + vector similarity
  → selected AI provider generates an answer or artifact
  → backend validates citations
  → frontend displays chat, source evidence, artifacts, or audio
```

SQLite stores palace metadata, document status, persistent chat sessions, artifact history, and audio jobs. ChromaDB stores vectors and indexed source chunks. FastAPI provides the API on port 8000; the Next.js App Router interface runs on port 3000 and proxies API calls.

## Main user areas

### Palaces

A palace isolates one knowledge collection. Its documents and vectors are separate from other palaces.

### Sources

Supported source types are PDF, DOCX, Markdown, text, and YouTube. Selecting a source opens its indexed chunks and page/timestamp metadata. Uploaded originals can be downloaded when available.

### 3D Memory Palace

The 3D view uses cosine-distance agglomerative clustering to discover a dynamic number of semantically coherent topics instead of forcing every palace into five rooms. Oversized clusters are subdivided and the user can rebuild with 3, 5, 8, 12, or 16 rooms when a different level of detail is preferred. Local room names come from discriminative TF-IDF bigrams/trigrams rather than raw frequency words, summaries come from the centroid-nearest source chunk, and every room stores a filename/page index, per-page chunk IDs, previews, timestamps, and a semantic-coherence score. Each cluster becomes a furnished interior chamber connected to a long rectilinear grand gallery with marble floors, coffered ceilings, segmented walls, classical columns, chandeliers, corridors, room lighting, source plinths, and a rotating memory object. A room receives a short topic label, a visual mnemonic image (local by default), source-page previews, and clickable Three.js geometry. Topic-room definitions are cached in SQLite and invalidated when sources change. Browser speech can narrate a room, optional Web Audio ambience supports focus, and Full browser view expands the palace within the browser viewport rather than invoking operating-system fullscreen.

### Chat

- **Sources only** retrieves palace evidence and validates citations.
- **General AI** uses the selected provider's general model knowledge without palace citations.
- Chat sessions are persisted and can be reopened from History after starting a new chat.

### Artifacts

The application generates Study Guides, FAQs, and Briefing Documents. Outputs are stored in SQLite, rendered as Markdown, and downloadable as PDF, Word, PowerPoint, text, or Markdown.

### Audio

An audio job retrieves source material, builds an Alex/Jordan script, synthesizes voices, stitches an MP3, stores job state, and exposes playback plus transcript controls. The job runs on the backend, so changing frontend pages does not stop it. Returning to Audio reloads the persisted job and resumes polling.

### Settings

The local Settings page configures:

- Gemini, OpenRouter, OpenAI, Anthropic Claude, xAI Grok, or local Codex
- Provider-specific key and a model name that you type (none is built in)
- Source-grounded/general AI behavior
- Upload and Whisper options
- YouTube browser cookies, cookies.txt, user-agent, and proxy
- edge-tts or local Kokoro-82M voices
- Logging, storage, CORS, and demo fallback

Secrets are written only to the local `.env`, are masked in the UI, and are redacted from logs.

## Repository file map

### Root files

| File | Purpose |
|---|---|
| `README.md` | Short public-facing project introduction and quick start. |
| `setup_venv.py` | Creates `.venv` and installs runtime/development dependencies. |
| `setup.bat` / `setup.sh` | Platform setup shortcuts. |
| `setup_kokoro.bat` | Installs optional Kokoro local TTS. |
| `start.bat` / `start.sh` | Starts Next.js and FastAPI, running setup first if dependencies are missing. |
| `run.py` | Enforces `.venv` and launches Uvicorn. |
| `verify.py` | Checks tools and configuration, then runs Ruff, pytest, and the frontend checks. |
| `verify.bat` | Windows shortcut for `verify.py`. |
| `log_event.py` | Writes one sanitized timestamped event to the combined log. |
| `.env` | Local secrets and configuration; never commit it. |
| `.env.example` | Safe configuration template. |

### Backend entry and data

| Path | Purpose |
|---|---|
| `backend/main.py` | FastAPI app, middleware, routers, static frontend, and logging. |
| `backend/db/database.py` | SQLite schema, migrations, and data-access functions. |
| `backend/models/schemas.py` | Pydantic API contracts. |
| `backend/data/` | SQLite runtime database. |
| `backend/chroma_data/` | Persistent vector database. |
| `backend/uploads/` | Uploaded source originals. |
| `backend/static/audio/` | Generated audio files. |

### Backend routers

| File | Purpose |
|---|---|
| `routers/ingestion.py` | Vaults, uploads, source content/downloads, YouTube, deletion. |
| `routers/chat.py` | Grounded/general chat, SSE, citations, and chat history. |
| `routers/artifacts.py` | Artifact generation and history. |
| `routers/audio.py` | Audio job creation, history, and polling. |
| `routers/settings.py` | Local settings and provider connection tests. |
| `routers/palace3d.py` | Cached topic-room layout generation. |

### Backend services

| File | Purpose |
|---|---|
| `parser.py` / `ocr.py` | Document extraction and Tesseract fallback. |
| `chunker.py` | Sentence-based metadata-preserving chunks. |
| `embedder.py` | Singleton MiniLM embeddings. |
| `vector_store.py` | Per-palace ChromaDB operations. |
| `retriever.py` | BM25/vector score fusion. |
| `llm.py` | Gemini and external provider clients plus grounding prompts. |
| `extractive.py` | Deterministic local summaries and fallbacks. |
| `topic_clusters.py` | Topic rooms (agglomerative in automatic mode, K-Means for a chosen count), labels, and source references. |
| `image_gen.py` | Local deterministic SVG mnemonics, with opt-in Pollinations URLs. |
| `youtube.py` | yt-dlp download and Whisper transcription. |
| `artifacts.py` | Study artifact prompts, validation, repair, and fallback. |
| `audio_gen.py` | Dialogue generation, edge/Kokoro TTS, stitching, cleanup. |
| `settings.py` | Safe `.env` reading and updates. |
| `logging_config.py` | Rotating timestamped logs and secret redaction. |
| `evaluation.py` | RAGAS-compatible evaluation data collection. |

### Frontend

| File | Purpose |
|---|---|
| `frontend/app/` | Next.js App Router pages, layouts, and global styling. |
| `frontend/components/layout/` | Shared palace sidebar, sources, uploads, and source inspector. |
| `frontend/components/palace3d/` | React Three Fiber canvas, interior hall, topic rooms, and first-person movement. |
| `frontend/components/ui/` | Modal, loading, and toast primitives. |
| `frontend/lib/api.ts` | Typed REST, SSE, download, and generated-asset transport. |
| `frontend/store/useAppStore.ts` | Zustand state for vaults, sources, chat, and 3D selection. |
| `frontend/next.config.ts` | FastAPI and generated-audio proxy rewrites. |

### Tests and documentation

- `tests/` contains parser, retrieval, grounding, UI, provider, audio, deployment, and evaluation tests.
- `docs/installation.md` covers setup.
- `docs/troubleshooting.md` covers common failures.
- `docs/api_reference.md` documents endpoints.
- `docs/architecture.md` explains component boundaries.
- `docs/security_and_privacy.md` explains trust and data handling.
- `docs/DEMO_SCRIPT.md` and related demo documents prepare the final presentation.

## Long-running jobs and navigation

Document ingestion, YouTube transcription, and audio generation execute on the backend. Navigating to another frontend page does not cancel them. YouTube jobs use a one-at-a-time in-process queue because the shared Whisper model is memory-heavy and not safe for concurrent decoding; later videos remain `Queued`, and a failed job releases the slot for the next item. Returning to the palace fetches the latest persisted status. Audio jobs survive frontend navigation and appear in Audio history; a full backend process restart can still interrupt an actively running job because v1 uses in-process background tasks.

Artifact generation is a request rather than a durable background job. Normal frontend navigation does not intentionally cancel it, but closing the browser or restarting the backend can interrupt the request.

## Known MVP boundaries

- Single user and no authentication
- Local SQLite and ChromaDB
- In-process background jobs rather than a durable worker queue
- External AI providers require their own keys and quotas
- YouTube access can require browser cookies because of anti-bot restrictions
- Kokoro is TTS only; general chat and generated writing still require an LLM provider
