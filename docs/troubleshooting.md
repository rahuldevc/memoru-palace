# Troubleshooting

Use this guide from top to bottom. Run commands from the `memory-palace` repository root unless stated otherwise.

## Application does not start

### `.venv` does not exist

```bash
python3.11 setup_venv.py --cpu
```

Windows:

```bat
py -3.11 setup_venv.py
```

### Wrong Python version

Memory Palace requires Python 3.11. Check:

```bash
python3.11 --version
```

Do not build the environment with Python 3.13. Recreate it with:

```bash
python3.11 setup_venv.py --recreate --cpu
```

### npm path contains `C:\Program Files`

The setup launcher invokes `node.exe` with npm's `npm-cli.js` directly, so spaces in the standard Windows Node.js path are supported. It passes `--prefix frontend` before the `install` command so npm reads `frontend/package.json`. If an older checkout reports `'C:\Program' is not recognized` or tries to open the repository-root `package.json`, update the project files and rerun `setup.bat`; recreating `.venv` is not necessary.

### Missing module inside `.venv`

```bash
python3.11 setup_venv.py
```

If the environment is damaged:

```bash
python3.11 setup_venv.py --recreate
```

### Port 8000 is already in use

`start.bat` and `start.sh` expect the backend on port 8000. The frontend proxies to the address in `BACKEND_URL` (default `http://127.0.0.1:8000`), so to use another port start the two services yourself. Stop any frontend that is already running first.

Windows, in two Command Prompt windows from the repository root:

```bat
.venv\Scripts\python.exe run.py --port 8001
```

```bat
set BACKEND_URL=http://127.0.0.1:8001
npm --prefix frontend run dev
```

Linux/macOS:

```bash
.venv/bin/python run.py --port 8001
```

```bash
BACKEND_URL=http://127.0.0.1:8001 npm --prefix frontend run dev
```

Then open <http://localhost:3000>.

## Next.js page does not load

1. Run `start.bat` on Windows or `./start.sh` on Linux/macOS.
2. Open exactly <http://localhost:3000>.
3. Confirm the Next.js terminal shows a successful compile.
4. Confirm <http://localhost:8000/health> returns `ok`.
5. Run `npm --prefix frontend run typecheck` if the page reports a compile error.
6. Hard refresh with `Ctrl+Shift+R`.
7. Open browser developer tools and inspect Console and Network.

Do not open frontend source files directly. App Router pages require the Next.js server.

## Health endpoint fails

```bash
curl http://localhost:8000/health
```

Expected:

```json
{"status":"ok","service":"memory-palace-api","version":"1.0.0"}
```

If it fails, inspect the terminal that runs `run.py`. A startup model download may still be in progress. Set `PRELOAD_EMBEDDING_MODEL=false` for a faster diagnostic startup.

## AI provider problems

### `..._API_KEY is not configured` or `Enter a model name for ... in Settings.`

Open **Settings**, select the provider, and enter both its API key and a model name. Settings apply without a restart. If you edit `.env` by hand instead, restart FastAPI.

### HTTP 429 / quota exceeded

- Wait for the displayed retry interval.
- Reduce repeated chat/artifact requests.
- Do not run full RAGAS evaluation during a demonstration.
- Use `DEMO_CACHE_ENABLED=true` only for the documented emergency demo questions.

### Model not found or retired

Open **Settings** and type a model ID that your API key can use, exactly as the provider lists it. No model is built in, and a blank or retired model is never replaced automatically. Use **Test selected provider** before generating artifacts. Provider model availability can change independently of this repository.

### Answers always say `Not found in source documents.`

Check that:

1. At least one document is `ready`.
2. The answer really exists in the source.
3. Retrieval returns the expected filename/page.
4. The model emitted exact `[filename, p.N]` citations.
5. No fabricated citation was mixed with valid citations.

The strict validator intentionally rejects partially unresolved answers.

## Embedding or ChromaDB problems

### MiniLM download fails

Check internet access and available disk space. Retry after removing only the incomplete model cache, not `chroma_data`.

### NumPy `np.float_` error

Confirm the venv uses the pinned version:

```bash
.venv/bin/python -c "import numpy; print(numpy.__version__)"
```

Expected: `1.26.4`.

### Chroma telemetry signature error

Confirm `posthog==3.5.0` is installed. Re-run setup if needed.

### Empty or stale collection

```bash
.venv/bin/python -c "import chromadb; c=chromadb.PersistentClient('./backend/chroma_data'); print(c.list_collections())"
```

If a source was deleted manually from SQLite, its vectors may remain. Use the application delete endpoint for coordinated cleanup.

## PDF and OCR problems

### `TesseractNotFoundError`

Install Tesseract and ensure `tesseract --version` works in the same terminal before starting FastAPI.

### Scanned PDF remains processing

OCR is CPU intensive. Try a smaller document, lower page count, or wait longer. Check logs for the page that failed.

### PDF produces no chunks

The document may contain image text that Tesseract cannot read, encrypted content, or empty pages. Check the source's error message in the sidebar and `logs/memory_palace.log`.

## YouTube and Whisper problems

### yt-dlp extraction fails or returns HTTP 403

- Confirm internet access and verify it is a single public YouTube video.
- Open the video in your normal browser and complete any CAPTCHA/login request.
- Open Memory Palace Settings → Models & uploads.
- Set **YouTube cookies browser** to that browser, for example `firefox` or `edge`, or provide a cookies.txt path.
- If using a browser cookie database, close Chromium browsers if the database is locked.
- Optionally provide the same browser user-agent or a proxy.
- Confirm `yt-dlp --version` inside `.venv`.
- YouTube changes frequently; update only after testing dependency compatibility.

The yt-dlp FAQ recommends browser cookies and a matching current user-agent when a service blocks automated requests with 403 responses.

### ffmpeg not found

```bash
ffmpeg -version
```

Install it at the OS level; the Python package is not a substitute.

### Whisper reports `Linear(in_features=512, ...)`

This is a transient shared-decoder hook-state failure that can occur when the same Whisper singleton is entered from concurrent background threads. Memory Palace now serializes the complete YouTube pipeline, keeps later videos in `Queued`, locks the Whisper decoder, and retries this specific `KeyError` once. Restart the server after updating; old failed document records can be deleted and queued again.

### Multiple YouTube videos

Paste one URL per line and select **Queue**. The default concurrency is intentionally one. A single Whisper model is memory-heavy and not thread-safe; running several decoders concurrently can corrupt hook state or exhaust GPU memory. A failed job records its error and releases the queue slot, so the next queued video still starts.

### Whisper is very slow

CPU transcription can take several minutes. Check CUDA availability:

```bash
.venv/bin/python -c "import torch; print(torch.cuda.is_available())"
```

If setup used `--cpu`, recreate without it on a correctly configured NVIDIA machine.

### GPU out of memory

Use `WHISPER_MODEL=base` or a smaller model, process one video at a time, and avoid preloading both Whisper and other GPU-heavy processes.

## Audio problems

### edge-tts fails

edge-tts needs internet access. Retry later and verify that the configured voices remain available.

### MP3 stitching fails

Confirm ffmpeg is installed and reachable. pydub emits a warning when it cannot locate ffmpeg. Windows file locks on temporary chunks are retried automatically, and a cleanup-only lock no longer invalidates a completed MP3.

### Use local Kokoro-82M voices

Install eSpeak NG for Windows, then run:

```bat
setup_kokoro.bat
```

Restart Memory Palace and open Settings → Audio. Choose `Kokoro-82M (local)`. To generate audio without an AI provider, also select `Local extractive (no API key)` for the dialogue script. Kokoro is a TTS model and cannot replace the LLM used by chat or artifacts.

### Audio job or source interrupted by a restart

Background jobs are not durable. At the next start, unfinished audio overviews and sources are marked as failed with `Interrupted by a server restart`. Generate a new overview, or delete the failed source and add it again.

### Player appears but audio does not play

Open the job's `/static/audio/...` URL directly. Confirm the MP3 exists under `backend/static/audio` and that the browser did not block playback before a user gesture.

## Showcase problems

### The showcase vault or its demo sources are gone

The showcase is created once. Deleting the vault or its demo sources is permanent across restarts. To get the vault back, delete or rename any remaining showcase vault, stop the server, run this from the repository root, then start again:

```bat
.venv\Scripts\python.exe -c "import sqlite3; c=sqlite3.connect('backend/data/memory_palace.db'); c.execute('DELETE FROM app_flags'); c.commit()"
```

## SQLite problems

### `database is locked`

- Stop duplicate FastAPI processes.
- Do not edit the database while ingestion runs.
- Ensure the directory is writable.
- Keep the database on a local filesystem for the MVP.

### Data appears in an unexpected directory

Relative paths in `.env` are resolved against the repository root, wherever the server is started from. Check the path values in `.env` and in Settings; the defaults start with `./backend/`.

## Run diagnostics

```bash
python verify.py
.venv/bin/python backend/scripts/benchmark_pipeline.py
.venv/bin/python backend/scripts/evaluate_rag.py --retrieval-only
```

On Windows, `verify.bat` runs the first command.

If requesting help, include the failing command, HTTP status and response, relevant terminal traceback, OS, Python version, and whether `--cpu` was used. Remove API keys and private source content first.
