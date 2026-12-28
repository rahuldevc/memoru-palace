# Configuration

Memory Palace loads the repository-root `.env` file when FastAPI starts. `setup_venv.py` creates it from `.env.example` without overwriting an existing file. Most values can also be edited from the gear icon beside **Connected** on the home page. The Settings page writes changes back to `.env` and marks fields that require a restart. If `SETTINGS_ENV_FILE` is set, as in the Docker Compose setup, changes are written to that file instead and its values override `.env` at startup, except the data and log paths.

## AI providers

Select the active provider from the scrollable menu in Settings. Keys remain server-side and are shown only as masked status hints.

| Provider | Key variable | Model variable |
|---|---|---|
| Google Gemini | `GEMINI_API_KEY` | `GEMINI_MODEL` |
| OpenRouter | `OPENROUTER_API_KEY` | `OPENROUTER_MODEL` |
| OpenAI | `OPENAI_API_KEY` | `OPENAI_MODEL` |
| Anthropic Claude | `ANTHROPIC_API_KEY` | `ANTHROPIC_MODEL` |
| xAI Grok | `XAI_API_KEY` | `XAI_MODEL` |

No model is built in. Type the model ID exactly as your provider lists it, in the Model box in Settings or in the model variable. Only the selected provider needs one; the others can stay blank. A model that is blank or not found produces an error that asks for a model name, and the app never substitutes another model.

`AI_PROVIDER` selects `gemini`, `openrouter`, `openai`, `anthropic`, `xai`, or `codex`. `codex` is the [local Codex provider](../CODEX_SETUP.md), which uses ChatGPT sign-in and needs no API key or model name. Gemini uses its native SDK. OpenAI, OpenRouter, and xAI use OpenAI-compatible chat-completions APIs. Anthropic uses its Messages API.

The selected provider is used for grounded chat, general AI, artifacts, and AI-generated audio dialogue scripts. Kokoro remains a TTS provider, not an LLM. Never expose API keys through `NEXT_PUBLIC_*` variables or client components.

## Persistence paths

Relative paths are resolved against the repository root.

| Variable | Default |
|---|---|
| `DATABASE_PATH` | `./backend/data/memory_palace.db` |
| `CHROMA_PERSIST_DIR` | `./backend/chroma_data` |
| `UPLOAD_DIR` | `./backend/uploads` |
| `AUDIO_OUTPUT_DIR` | `./backend/static/audio` |
| `VIDEO_OUTPUT_DIR` | `./backend/static/video` |

Use absolute paths in Docker, services, or deployments where the working directory may differ.

## Uploads and parsing

| Variable | Default | Description |
|---|---|---|
| `MAX_UPLOAD_BYTES` | `52428800` | 50 MB maximum upload size. |
| `PRELOAD_EMBEDDING_MODEL` | `true` | Load MiniLM during FastAPI startup. |

Supported upload extensions are `.pdf`, `.docx`, `.md`, `.markdown`, and `.txt`. PDF pages with fewer than 50 extracted characters use Tesseract OCR.

## YouTube and Whisper

| Variable | Default | Description |
|---|---|---|
| `WHISPER_MODEL` | `base` | Local Whisper model size. |
| `PRELOAD_WHISPER_MODEL` | `false` | Load Whisper during startup instead of first use. |
| `YTDLP_COOKIES_BROWSER` | empty | Browser to read YouTube cookies from, such as `firefox` or `edge`. |
| `YTDLP_COOKIE_FILE` | empty | Optional path to an exported Netscape-format cookies.txt. |
| `YTDLP_USER_AGENT` | empty | Optional matching browser user-agent. |
| `YTDLP_PROXY` | empty | Optional proxy URL. |

The service selects CUDA when `torch.cuda.is_available()` is true; otherwise it uses CPU. YouTube ingestion also requires `yt-dlp`, internet access, and ffmpeg. HTTP 403 blocks often require opening YouTube in a browser and configuring that browser's cookies in Settings.

## 3D palace and images

`PALACE_LABEL_PROVIDER` defaults to `auto`: it attempts the selected AI provider for concise room labels and falls back to local keyword labels. Set it to `local` to avoid provider calls. `PALACE_LABEL_CONCURRENCY` (default `4`) bounds how many label calls run at once during a rebuild.

`PALACE_IMAGE_PROVIDER` defaults to `local`, which renders each room's mnemonic offline from its own keywords as an inline SVG. Set it to `pollinations` to use the external generator; that URL needs no token, but the prompt is written from your source material and the palace then requires internet access to display room art.

`AUDIO_MAX_CONCURRENT` (default `1`) bounds simultaneous audio overview jobs, each of which runs an LLM script pass plus many TTS calls.

## Audio

| Variable | Default | Description |
|---|---|---|
| `TTS_PROVIDER` | `edge` | `edge`, `kokoro`, or `auto`. |
| `AUDIO_SCRIPT_PROVIDER` | `auto` | `auto` uses the selected AI provider and falls back to local; `gemini` requires the selected AI provider (whichever it is); `local` never calls one. |
| `AUDIO_VOICE_A` | `en-US-GuyNeural` | edge-tts voice for Alex. |
| `AUDIO_VOICE_B` | `en-US-JennyNeural` | edge-tts voice for Jordan. |
| `KOKORO_VOICE_A` | `am_adam` | Local Kokoro voice for Alex. |
| `KOKORO_VOICE_B` | `af_heart` | Local Kokoro voice for Jordan. |
| `KOKORO_LANG_CODE` | `a` | American English Kokoro pipeline. |

edge-tts requires internet access. Kokoro-82M is an optional local TTS model installed with `setup_kokoro.bat` or `setup_venv.py --kokoro`. Kokoro generates speech, not chat or artifact text. The local extractive audio-script provider can remove the AI provider from the audio path. pydub still requires ffmpeg for the final MP3.

## CORS

`CORS_ORIGINS` is a comma-separated allowlist. The default includes `http://localhost:3000` and common local preview ports. `null` and `*` are not allowed: Settings rejects them and startup ignores them.

The normal UI reaches the API through the Next.js `/api` proxy, so it does not depend on CORS. For a production deployment, remove unnecessary preview origins.

## Logging

| Variable | Default | Description |
|---|---|---|
| `LOG_LEVEL` | `INFO` | Minimum recorded severity. |
| `LOG_TIMEZONE` | `Asia/Kolkata` | IANA timezone used in every timestamp. |
| `LOG_FILE` | `./logs/memory_palace.log` | Active combined project log. |
| `LOG_MAX_BYTES` | `10485760` | Rotate at 10 MB. |
| `LOG_BACKUP_COUNT` | `5` | Number of rotated files retained. |

Use `DEBUG` only during local troubleshooting. Background failures are logged with stack traces. Setup, batch launchers, requests, verification, evaluation, benchmarks, and demo seeding use the same timestamped log. See [logging.md](logging.md).

## Demo fallback

| Variable | Default | Description |
|---|---|---|
| `DEMO_CACHE_ENABLED` | `false` | Enables exact-question cached demo answers. |
| `DEMO_CACHE_PATH` | `./demo/mock_responses.json` | Cache file. |

The cache is deliberately opt-in and should stay disabled during normal use and evaluation.

## Example `.env`

```dotenv
GEMINI_API_KEY=replace_me
GEMINI_MODEL=replace_with_a_model_id
DATABASE_PATH=./backend/data/memory_palace.db
CHROMA_PERSIST_DIR=./backend/chroma_data
UPLOAD_DIR=./backend/uploads
AUDIO_OUTPUT_DIR=./backend/static/audio
MAX_UPLOAD_BYTES=52428800
WHISPER_MODEL=base
PRELOAD_EMBEDDING_MODEL=true
PRELOAD_WHISPER_MODEL=false
DEMO_CACHE_ENABLED=false
LOG_LEVEL=INFO
```

Restart FastAPI after changing configuration.
