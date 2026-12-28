"""Launch Memory Palace using the repository's .venv interpreter.

The launcher may be called from any Python installation. It re-executes itself
inside .venv before importing Uvicorn, ensuring the application never runs from
the global Python environment.
"""

from __future__ import annotations

import argparse
import logging
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV_DIR = ROOT / ".venv"
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from services.logging_config import configure_logging  # noqa: E402

configure_logging()
logger = logging.getLogger("launcher")


def venv_python() -> Path:
    if os.name == "nt":
        return VENV_DIR / "Scripts" / "python.exe"
    return VENV_DIR / "bin" / "python"


def running_in_project_venv() -> bool:
    expected = VENV_DIR.resolve()
    active_prefix = Path(sys.prefix).resolve()
    return active_prefix == expected


def relaunch_in_venv() -> None:
    python = venv_python()
    if not python.is_file():
        logger.error("venv_missing path=%s", python)
        raise SystemExit(
            "The Memory Palace virtual environment does not exist.\n\n"
            "Create it first:\n"
            "  Linux/macOS: python3.11 setup_venv.py\n"
            "  Windows:     py -3.11 setup_venv.py"
        )
    logger.info("relaunching_in_venv interpreter=%s", python)
    command = [str(python), str(Path(__file__).resolve()), *sys.argv[1:]]
    if os.name != "nt":
        os.execv(str(python), command)
    # Windows os.execv splits paths at spaces and returns to the shell at once.
    process = subprocess.Popen(command)
    while True:
        try:
            raise SystemExit(process.wait())
        except KeyboardInterrupt:
            pass  # The server received the same Ctrl+C; wait for it to shut down.


def main() -> None:
    if not running_in_project_venv():
        relaunch_in_venv()

    parser = argparse.ArgumentParser(description="Run Memory Palace from .venv")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true", help="Reload after source changes")
    args = parser.parse_args()

    os.chdir(ROOT)
    try:
        import uvicorn
    except ImportError as exc:
        raise SystemExit(
            ".venv exists but dependencies are missing. Run: python3.11 setup_venv.py"
        ) from exc

    print(f"Using virtual environment: {VENV_DIR}")
    print(f"FastAPI: http://{args.host}:{args.port}")
    print("Next.js frontend: http://localhost:3000 (started by start.bat/start.sh)")
    logger.info(
        "server_launch interpreter=%s host=%s port=%s reload=%s",
        sys.executable,
        args.host,
        args.port,
        args.reload,
    )
    try:
        uvicorn.run(
            "main:app",
            app_dir=str(ROOT / "backend"),
            host=args.host,
            port=args.port,
            reload=args.reload,
            log_config=None,
            access_log=False,
        )
    finally:
        logger.info("server_process_stopped")


if __name__ == "__main__":
    main()
