# Installation

Memory Palace is designed for Python 3.11 and uses a repository-local `.venv`. The launcher refuses to run from global Python and automatically re-executes inside the project virtual environment.

## Requirements

- Python 3.11
- Node.js 20+ and npm
- A modern browser
- Internet access for Gemini, edge-tts, YouTube, and initial model downloads
- Tesseract OCR for scanned PDFs
- ffmpeg for YouTube audio conversion and MP3 stitching
- Optional NVIDIA GPU for faster Whisper transcription

## Install system tools

### Ubuntu/Debian

```bash
sudo apt-get update
sudo apt-get install -y tesseract-ocr ffmpeg
```

### macOS

```bash
brew install tesseract ffmpeg
```

### Windows

Install Tesseract OCR and ffmpeg, then add their executable directories to `PATH`. Confirm from a new terminal:

```bat
tesseract --version
ffmpeg -version
py -3.11 --version
```

## Create the virtual environment

### Linux/macOS

```bash
cd memory-palace
python3.11 setup_venv.py
```

On a CPU-only machine, avoid CUDA packages with:

```bash
python3.11 setup_venv.py --cpu
```

Convenience wrapper:

```bash
./setup.sh --cpu
```

### Windows

```bat
cd memory-palace
py -3.11 setup_venv.py
```

Or run the self-contained Windows setup:

```bat
setup.bat
```

`setup.bat` explicitly checks for Python 3.11 and runs `py -3.11 -m venv .venv` before dependency installation. It is safe to run again: an existing `.venv` is reused. Use `setup.bat --recreate` to rebuild it.

`start.bat` is also self-bootstrapping. If `.venv` or Next.js dependencies are missing, it calls `setup.bat`. It starts Next.js on port 3000 and FastAPI on port 8000.

The setup command:

1. Creates `.venv` with Python 3.11.
2. Upgrades pip, setuptools, and wheel inside `.venv`.
3. Installs PyTorch and `backend/requirements-dev.txt`.
4. Runs `npm install` for the Next.js frontend.
5. Copies `.env.example` to `.env` if `.env` does not exist.
6. Leaves any existing `.env` unchanged.
7. Timestamps setup commands and output in `logs/memory_palace.log`.

Use `--runtime-only` to omit pytest and Ruff, or `--recreate` to replace a damaged environment:

```bash
python3.11 setup_venv.py --cpu --runtime-only
python3.11 setup_venv.py --recreate --cpu
```

## Configure Gemini

Open `.env` and set:

```dotenv
GEMINI_API_KEY=your_key_here
```

Do not put the key in Python or JavaScript files. The frontend never needs direct access to it.

## Start the application

Windows:

```bat
start.bat
```

Linux/macOS:

```bash
./start.sh
```

The launcher starts Next.js on port 3000 and FastAPI on port 8000, waits for both health checks, and opens <http://localhost:3000>. `run.py` remains the backend-only launcher for diagnostics.

## Verify the installation

```bash
python verify.py
```

On Windows, you can run `verify.bat` instead.

This runs Ruff, pytest, Next.js TypeScript checking, ESLint, and a production frontend build.

Verify system tools separately:

```bash
tesseract --version
ffmpeg -version
```

## First-start downloads

- `all-MiniLM-L6-v2` downloads when the embedding singleton first loads.
- Whisper downloads on the first YouTube ingestion unless `PRELOAD_WHISPER_MODEL=true`.
- A model download can take several minutes depending on the connection.

For quick API-shell work, set `PRELOAD_EMBEDDING_MODEL=false`; ingestion and retrieval will load the model later when needed.
