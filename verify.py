"""Run every project check using .venv and report one line per check."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV_DIR = ROOT / ".venv"
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from services.logging_config import configure_logging  # noqa: E402

configure_logging()
# Keep the console to one line per check; the log file still records everything.
for handler in list(logging.getLogger().handlers):
    if not isinstance(handler, logging.FileHandler):
        logging.getLogger().removeHandler(handler)
logger = logging.getLogger("verification")

CORE_MODULES = (
    "fastapi",
    "uvicorn",
    "chromadb",
    "sentence_transformers",
    "whisper",
    "fitz",
    "docx",
    "pptx",
    "reportlab",
)
PROVIDER_KEYS = {
    "gemini": "GEMINI_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "xai": "XAI_API_KEY",
}
results: list[str] = []


def venv_python() -> Path:
    return (
        VENV_DIR / "Scripts" / "python.exe"
        if os.name == "nt"
        else VENV_DIR / "bin" / "python"
    )


def report(status: str, message: str, output: str = "") -> None:
    results.append(status)
    print(f"[{status}] {message}")
    for line in output.strip().splitlines()[-30:]:
        print(f"    {line}")
    print(end="", flush=True)
    logger.info("verification_check status=%s check=%s", status, message)


def run(command: list[str] | str) -> tuple[bool, str]:
    display = command if isinstance(command, str) else " ".join(command)
    logger.info("verification_command_start command=%s", display)
    try:
        result = subprocess.run(
            command,
            cwd=ROOT,
            check=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
            errors="replace",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
    except OSError as exc:
        return False, str(exc)
    return result.returncode == 0, result.stdout


def npm_command(args: list[str]) -> list[str] | str:
    npm = shutil.which("npm")
    node = shutil.which("node")
    if not npm or not node:
        raise RuntimeError("Node.js/npm is unavailable")
    npm_cli = Path(npm).parent / "node_modules" / "npm" / "bin" / "npm-cli.js"
    if npm_cli.is_file():
        return [node, str(npm_cli), *args]
    if os.name == "nt":
        command_line = subprocess.list2cmdline([npm, *args])
        # One string: as a list item, subprocess would escape the quotes for cmd.exe.
        return f'"{os.environ.get("COMSPEC", "cmd.exe")}" /d /s /c "{command_line}"'
    return [npm, *args]


def read_env(path: Path) -> dict[str, str]:
    values = {}
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        name, separator, value = line.strip().removeprefix("export ").partition("=")
        if not separator or name.startswith("#"):
            continue
        value = value.strip()
        if value[:1] in ("'", '"'):
            value = value[1:].partition(value[0])[0]
        elif value.startswith("#"):
            value = ""
        else:
            value = value.split(" #")[0].strip()
        values[name.strip()] = value
    return values


def check_python() -> None:
    python = str(venv_python())
    ok, output = run([python, "-c", "import sys; print('%d.%d' % sys.version_info[:2])"])
    if ok and output.strip() == "3.11":
        report("PASS", "Python 3.11 virtual environment")
    else:
        report("FAIL", "Python 3.11 virtual environment (run setup.bat / setup.sh)", output)

    probe = (
        "from importlib.util import find_spec; "
        f"print(' '.join(m for m in {CORE_MODULES!r} if find_spec(m) is None))"
    )
    ok, output = run([python, "-c", probe])
    if ok and not output.strip():
        report("PASS", "Core Python modules")
    else:
        report("FAIL", "Core Python modules are missing (run setup.bat / setup.sh)", output)


def check_node() -> None:
    node = shutil.which("node")
    ok, output = run([node, "--version"]) if node else (False, "node was not found on PATH")
    major = output.strip().lstrip("v").split(".")[0]
    if ok and major.isdigit() and int(major) >= 20:
        report("PASS", f"Node.js {output.strip()}")
    else:
        report("FAIL", "Node.js 20 or newer", output)

    try:
        ok, output = run(npm_command(["--version"]))
    except RuntimeError as exc:
        ok, output = False, str(exc)
    if ok:
        report("PASS", "npm")
    else:
        report("FAIL", "npm", output)

    if (ROOT / "frontend" / "node_modules" / "next").is_dir():
        report("PASS", "Frontend dependencies")
    else:
        report("FAIL", "Frontend dependencies are missing (run setup.bat / setup.sh)")


def check_tools_and_config() -> None:
    for tool, purpose in (("ffmpeg", "YouTube and audio"), ("tesseract", "scanned PDFs")):
        if shutil.which(tool):
            report("PASS", tool)
        else:
            report("WARN", f"{tool} is not on PATH; {purpose} need it")

    env_path = ROOT / ".env"
    values = {}
    if env_path.is_file():
        values = read_env(env_path)
        report("PASS", ".env exists")
    else:
        report("WARN", ".env is missing; copy .env.example to .env")

    settings = {**values, **os.environ}
    provider = settings.get("AI_PROVIDER", "gemini").lower()
    key_name = PROVIDER_KEYS.get(provider)
    if provider == "codex":
        report("PASS", "AI provider codex needs no API key")
    elif not key_name:
        report("WARN", "AI_PROVIDER is not a supported provider")
    elif settings.get(key_name):
        report("PASS", f"{key_name} is set")
    else:
        report("WARN", f"{key_name} is not set; AI answers will not work")


def check_code() -> None:
    python = str(venv_python())

    def npm_run(script: str) -> tuple[bool, str]:
        try:
            return run(npm_command(["--prefix", "frontend", "run", script]))
        except RuntimeError as exc:
            return False, str(exc)

    # Independent checks run side by side. The build waits for the typecheck because
    # it rewrites the generated types that the typecheck reads.
    with ThreadPoolExecutor() as pool:
        typecheck = pool.submit(npm_run, "typecheck")
        checks = {
            "Ruff": pool.submit(run, [python, "-m", "ruff", "check", "backend", "tests"]),
            "Pytest": pool.submit(run, [python, "-m", "pytest", "-q"]),
            "Frontend typecheck": typecheck,
            "Frontend lint": pool.submit(npm_run, "lint"),
            "Frontend build": pool.submit(lambda: (typecheck.result(), npm_run("build"))[1]),
        }
        for name, check in checks.items():
            ok, output = check.result()
            report("PASS" if ok else "FAIL", name, "" if ok else output)


def main() -> None:
    # Tool output may contain characters the Windows console cannot encode.
    sys.stdout.reconfigure(errors="replace")
    logger.info("verification_started interpreter=%s", sys.executable)
    check_python()
    check_node()
    check_tools_and_config()
    check_code()
    failed = results.count("FAIL")
    print(
        f"\n{results.count('PASS')} passed, {results.count('WARN')} warnings, {failed} failed."
    )
    logger.info("verification_complete failed=%s", failed)
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
