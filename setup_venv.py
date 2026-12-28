"""Create the project's Python 3.11 virtual environment and install dependencies.

Usage:
    python3.11 setup_venv.py
    py -3.11 setup_venv.py                 # Windows
    python3.11 setup_venv.py --cpu          # CPU-only PyTorch
    python3.11 setup_venv.py --runtime-only # omit pytest/ruff
    python3.11 setup_venv.py --kokoro      # optional local TTS
"""

from __future__ import annotations

import argparse
import logging
import os
import re
import shutil
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV_DIR = ROOT / ".venv"
REQUIRED_PYTHON = (3, 11)
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from services.logging_config import configure_logging  # noqa: E402

configure_logging()
logger = logging.getLogger("setup")
ANSI_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


def venv_python() -> Path:
    if os.name == "nt":
        return VENV_DIR / "Scripts" / "python.exe"
    return VENV_DIR / "bin" / "python"


def require_python_311() -> None:
    if sys.version_info[:2] == REQUIRED_PYTHON:
        return
    found = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    raise SystemExit(
        "Memory Palace requires Python 3.11. "
        f"This setup command is using Python {found}.\n\n"
        "Run one of these instead:\n"
        "  Linux/macOS: python3.11 setup_venv.py\n"
        "  Windows:     py -3.11 setup_venv.py"
    )


def run(command: list[str] | str) -> None:
    display_command = command if isinstance(command, str) else " ".join(command)
    executable = "npm" if isinstance(command, str) else Path(command[0]).name
    print("+", display_command)
    logger.info("command_start command=%s", display_command)
    process = subprocess.Popen(
        command,
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert process.stdout is not None
    for raw_line in process.stdout:
        line = ANSI_ESCAPE.sub("", raw_line.rstrip())
        print(line)
        if line:
            logger.info("command_output command=%s message=%s", executable, line)
    return_code = process.wait()
    if return_code:
        logger.error("command_failed command=%s exit_code=%s", display_command, return_code)
        raise subprocess.CalledProcessError(return_code, command)
    logger.info("command_complete command=%s", display_command)


def main() -> None:
    parser = argparse.ArgumentParser(description="Set up the Memory Palace virtual environment")
    parser.add_argument("--recreate", action="store_true", help="Delete and recreate .venv")
    parser.add_argument(
        "--runtime-only",
        action="store_true",
        help="Install runtime requirements without pytest and Ruff",
    )
    parser.add_argument(
        "--cpu",
        action="store_true",
        help="Install CPU-only PyTorch (useful on machines without an NVIDIA GPU)",
    )
    parser.add_argument(
        "--kokoro",
        action="store_true",
        help="Install the optional Kokoro-82M local TTS provider",
    )
    args = parser.parse_args()
    logger.info(
        "setup_started interpreter=%s cpu=%s runtime_only=%s recreate=%s",
        sys.executable,
        args.cpu,
        args.runtime_only,
        args.recreate,
    )
    if args.kokoro:
        logger.info("kokoro_optional_install_requested")
    require_python_311()

    if args.recreate and VENV_DIR.exists():
        print(f"Removing {VENV_DIR}")
        logger.info("venv_remove path=%s", VENV_DIR)
        shutil.rmtree(VENV_DIR)

    if not venv_python().exists():
        print(f"Creating Python 3.11 virtual environment at {VENV_DIR}")
        logger.info("venv_create_start path=%s", VENV_DIR)
        venv.EnvBuilder(with_pip=True).create(VENV_DIR)
        logger.info("venv_create_complete path=%s", VENV_DIR)
    else:
        print(f"Using existing virtual environment at {VENV_DIR}")
        logger.info("venv_reuse path=%s", VENV_DIR)

    python = str(venv_python())
    run([python, "-m", "pip", "install", "--upgrade", "pip", "setuptools", "wheel"])

    torch_command = [python, "-m", "pip", "install", "torch==2.3.1"]
    if args.cpu:
        torch_command.extend(
            ["--index-url", "https://download.pytorch.org/whl/cpu"]
        )
    run(torch_command)

    requirements = (
        ROOT / "backend" / "requirements.txt"
        if args.runtime_only
        else ROOT / "backend" / "requirements-dev.txt"
    )
    run([python, "-m", "pip", "install", "-r", str(requirements)])
    if args.kokoro:
        run(
            [
                python,
                "-m",
                "pip",
                "install",
                "-r",
                str(ROOT / "backend" / "requirements-kokoro.txt"),
            ]
        )

    npm = shutil.which("npm")
    node = shutil.which("node")
    if not npm or not node:
        raise SystemExit(
            "Node.js/npm is required for the Next.js frontend. Install Node.js 20+ and retry."
        )
    npm_args = [
        "--prefix",
        str(ROOT / "frontend"),
        "install",
        "--no-audit",
        "--no-fund",
    ]
    npm_cli = Path(npm).parent / "node_modules" / "npm" / "bin" / "npm-cli.js"
    if npm_cli.is_file():
        # Calling node.exe directly avoids cmd.exe quoting failures when Node is
        # installed under a path containing spaces, e.g. C:\Program Files\nodejs.
        npm_command = [node, str(npm_cli), *npm_args]
    elif os.name == "nt":
        # Fallback for nonstandard Windows npm layouts. The whole command line is
        # one string: as a list item, subprocess would escape the quotes for cmd.exe.
        command_line = subprocess.list2cmdline([npm, *npm_args])
        npm_command = f'"{os.environ.get("COMSPEC", "cmd.exe")}" /d /s /c "{command_line}"'
    else:
        npm_command = [npm, *npm_args]
    run(npm_command)

    env_path = ROOT / ".env"
    if not env_path.exists():
        shutil.copyfile(ROOT / ".env.example", env_path)
        print("Created .env from .env.example")
        logger.info("env_created path=%s", env_path)
    else:
        print("Keeping existing .env")
        logger.info("env_reused path=%s", env_path)

    logger.info("setup_complete venv=%s", VENV_DIR)
    print("\nVirtual environment is ready.")
    print("Start the app, then add your AI provider key and model name in Settings:")
    print("  start.bat" if os.name == "nt" else "  ./start.sh")


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        logger.exception("setup_failed")
        raise
