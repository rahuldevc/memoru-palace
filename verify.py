"""Run project verification using .venv, never the global Python environment."""

from __future__ import annotations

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
logger = logging.getLogger("verification")


def venv_python() -> Path:
    return (
        VENV_DIR / "Scripts" / "python.exe"
        if os.name == "nt"
        else VENV_DIR / "bin" / "python"
    )


def main() -> None:
    logger.info("verification_started interpreter=%s", sys.executable)
    python = venv_python()
    if not python.is_file():
        logger.error("verification_venv_missing path=%s", python)
        raise SystemExit("Create .venv first with Python 3.11: python3.11 setup_venv.py")

    commands = [
        [str(python), "-m", "ruff", "check", "backend", "tests"],
        [str(python), "-m", "pytest", "-q"],
    ]
    if shutil_which("npm") and shutil_which("node"):
        commands.extend(
            [
                npm_command(["--prefix", "frontend", "run", "typecheck"]),
                npm_command(["--prefix", "frontend", "run", "lint"]),
                npm_command(["--prefix", "frontend", "run", "build"]),
            ]
        )

    for command in commands:
        display_command = " ".join(command)
        print("+", display_command)
        logger.info("verification_command_start command=%s", display_command)
        result = subprocess.run(command, cwd=ROOT, check=False)
        if result.returncode:
            logger.error(
                "verification_command_failed command=%s exit_code=%s",
                display_command,
                result.returncode,
            )
            raise subprocess.CalledProcessError(result.returncode, command)
        logger.info("verification_command_complete command=%s", display_command)
    logger.info("verification_complete")
    print("All available verification checks passed.")


def npm_command(args: list[str]) -> list[str]:
    npm = shutil_which("npm")
    node = shutil_which("node")
    if not npm or not node:
        raise RuntimeError("Node.js/npm is unavailable")
    npm_cli = Path(npm).parent / "node_modules" / "npm" / "bin" / "npm-cli.js"
    if npm_cli.is_file():
        return [node, str(npm_cli), *args]
    if os.name == "nt":
        command_line = subprocess.list2cmdline([npm, *args])
        return [
            os.environ.get("COMSPEC", "cmd.exe"),
            "/d",
            "/s",
            "/c",
            f'"{command_line}"',
        ]
    return [npm, *args]


def shutil_which(command: str) -> str | None:
    # Avoid importing project dependencies before executing inside .venv.
    import shutil

    return shutil.which(command)


if __name__ == "__main__":
    main()
