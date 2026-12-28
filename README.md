# Memory Palace

For an optional text provider using ChatGPT sign-in, see [Local Codex setup and isolation requirements](CODEX_SETUP.md).

Memory Palace is a local-first, source-aware learning workspace. It turns PDFs, DOCX, Markdown, text files, and YouTube videos into searchable knowledge palaces with cited chat, downloadable study artifacts, and dual-voice audio overviews.

The project is a single-user MVP built with FastAPI, Next.js App Router, React 19, React Three Fiber, @react-three/drei, Zustand, SQLite, ChromaDB, local MiniLM embeddings, and local Whisper transcription.

## What it does

- Creates isolated knowledge palaces.
- Parses digital documents and applies Tesseract OCR to scanned PDF pages.
- Downloads and transcribes YouTube audio with yt-dlp, ffmpeg, and Whisper.
- Preserves filename, page, chunk, vault, URL, and timestamp metadata.
- Combines BM25 keyword retrieval with MiniLM vector similarity.
- Supports source-grounded chat with page-level citations and strict refusal.
- Offers optional General AI mode for questions outside palace sources.
- Persists conversations and restores them through palace Chat History.
- Generates Study Guides, FAQs, and Briefing Documents as Markdown.
- Clusters source embeddings into interactive Three.js topic rooms with visual mnemonic images.
- Produces Alex/Jordan audio overviews with edge-tts or optional local Kokoro-82M.
- Supports Gemini, OpenRouter, OpenAI, Anthropic Claude, and xAI Grok providers.
- Stores operational events in a rotating, timestamped, credential-redacted log.

## Architecture

```text
Next.js App Router + Zustand
        ↓
React Three Fiber / React UI
        ↓ /api proxy
      FastAPI
   ↙    ↓     ↘
SQLite ChromaDB Background jobs
         ↑        ↓
  BM25 + MiniLM  OCR / Whisper / TTS
         ↓
Selected AI provider
```

SQLite stores application records and history. ChromaDB stores indexed chunks and vectors. Uploaded documents and generated MP3 files remain local by default.

## Quick start

### Windows

```bat
setup.bat
start.bat
```

### Linux/macOS

```bash
python3.11 setup_venv.py --cpu
./start.sh
```

Open <http://localhost:3000>. FastAPI remains available at <http://localhost:8000/docs>.

The setup creates `.venv`, installs project dependencies, and creates `.env` from `.env.example`. Configure an AI provider from the gear icon in the application or edit `.env` directly. Enter both an API key and a model name: no model is built in.

Optional local Kokoro voice setup on Windows:

```bat
setup_kokoro.bat
```

## Verify

```bash
python verify.py
```

On Windows, you can run `verify.bat` instead.

The verification command uses the repository virtual environment and runs backend tests, static checks, and available JavaScript checks.

## Main directories

```text
backend/     FastAPI routers, services, models, scripts, and local runtime data
frontend/    Next.js App Router, React UI, Zustand store, and R3F palace scene
tests/       Unit, integration, UI, grounding, provider, and evaluation tests
docs/        Installation, architecture, API, operations, security, and demo guides
demo/        Optional exact-question fallback responses for examiner demonstrations
logs/        Timestamped rotating application log
```

## Documentation

- [Project briefing and file map](docs/briefing.md)
- [Installation](docs/installation.md)
- [User guide](docs/user_guide.md)
- [Configuration](docs/configuration.md)
- [Architecture](docs/architecture.md)
- [API reference](docs/api_reference.md)
- [Troubleshooting](docs/troubleshooting.md)
- [Error handling](docs/error_handling.md)
- [Logging](docs/logging.md)
- [Testing and evaluation](docs/testing_and_evaluation.md)
- [Deployment](docs/deployment.md)
- [Data and backups](docs/data_and_backups.md)
- [Security and privacy](docs/security_and_privacy.md)

## MVP limitations

- No authentication or multi-user authorization
- In-process background jobs rather than a durable worker queue
- Local SQLite and ChromaDB persistence
- External AI providers require their own keys, model access, and quotas
- YouTube downloads may require browser cookies
- ffmpeg and Tesseract are system dependencies
