# Deployment

Memory Palace is optimized for a local single-user demo. The backend, frontend, SQLite, ChromaDB, uploads, models, and audio files require more care than a stateless web application.

## Local deployment

```bash
python3.11 setup_venv.py --cpu
./start.sh
```

Next.js runs on port 3000 and FastAPI on port 8000. Use `start.bat` on Windows.

## LAN demonstration

Only port 3000 needs to be reachable: the browser calls the API through the Next.js `/api` proxy, and FastAPI can stay on `127.0.0.1`. Start the backend with `run.py`, then serve a production build of the frontend:

```bash
npm --prefix frontend run build
npm --prefix frontend run start
```

Open `http://IP:3000`. Permit port 3000 only on the trusted network. v1 has no authentication.

## Tunnel demonstration

A tunnel such as ngrok can forward port 3000 (for example `ngrok http 3000`), which serves the UI and proxies the API. v1 has no authentication. Use a temporary tunnel, do not upload sensitive documents, and terminate it immediately after the demo.

## Docker

Compose reads the repository-root `.env` and stops if it is missing. On a fresh clone, create it first:

```bash
cp .env.example .env
```

On Windows use `copy .env.example .env`. Then build and run the separate Next.js and FastAPI services:

```bash
docker compose up --build
```

Compose publishes ports 3000 and 8000 on `127.0.0.1` only. For a LAN demonstration with Docker, change the frontend mapping in `docker-compose.yml` from `127.0.0.1:3000:3000` to `3000:3000`, on a trusted network only.

Settings saved in the UI are written to `/app/data/settings.env` on the data volume. At startup they override values from `.env`, except the data and log paths.

Open <http://localhost:3000>. `Dockerfile.frontend` builds the App Router application, while `Dockerfile.backend` installs CPU PyTorch, Tesseract, and ffmpeg. For GPU Whisper, use an NVIDIA CUDA backend image and test separately.

## Persistence

Do not deploy with ephemeral storage unless data loss is acceptable. Persist:

```text
/app/data
/app/chroma_data
/app/uploads
/app/backend/static/audio
/app/backend/static/video
/app/logs
```

SQLite and Chroma must be backed up together while the application is stopped.

## Environment configuration

Use absolute container paths as provided by the Dockerfile. Inject secrets through environment variables or a secret manager; do not copy a populated `.env` into the image.

Minimum live-chat configuration (type a model ID your key can use; no model is built in):

```dotenv
GEMINI_API_KEY=...
GEMINI_MODEL=...
```

## Reverse proxy

If using Nginx or another proxy:

- Allow long request timeouts for upload and generation.
- Disable buffering for `/chat/stream`.
- Preserve `text/event-stream` responses.
- Set an upload limit at least as large as `MAX_UPLOAD_BYTES`.
- Serve HTTPS when traffic leaves localhost.

Example SSE-oriented Nginx directives:

```nginx
proxy_buffering off;
proxy_cache off;
proxy_read_timeout 300s;
```

## Render/Vercel considerations

The FastAPI backend is not a good fit for serverless functions because it loads local ML models, runs long background work, writes SQLite/Chroma files, and needs ffmpeg/Tesseract. The Next.js frontend can be hosted separately when `BACKEND_URL` points to a durable backend, but the MVP uses local Next.js rewrites.

A CPU-only free host may be too slow for Whisper and may not provide durable disk. Prefer local GPU execution for the examiner demo.

## Health and operations

Use:

```bash
curl http://localhost:8000/health
```

A successful health check confirms FastAPI is responding; it does not call the AI provider, Chroma, Tesseract, edge-tts, or YouTube. Run feature-specific smoke tests before a demo.

## Release checklist

- Run `python verify.py` (Windows: `verify.bat`).
- Confirm `.env` is not included in the image or source control.
- Confirm persistence mounts.
- Upload and query a test document.
- Check SSE through the proxy.
- Test Tesseract and ffmpeg.
- Generate one artifact and one audio file.
- Confirm backups and rollback files.
