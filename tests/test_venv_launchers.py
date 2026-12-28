"""Checks for the repository-managed virtual-environment launch flow."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_cross_platform_venv_setup_and_start_files_exist():
    expected = [
        "setup_venv.py",
        "run.py",
        "verify.py",
        "verify.bat",
        "setup.sh",
        "start.sh",
        "setup.bat",
        "setup_kokoro.bat",
        "start.bat",
    ]
    for relative_path in expected:
        assert (ROOT / relative_path).is_file()


def test_launcher_reexecutes_in_project_venv_and_uses_root_working_directory():
    launcher = (ROOT / "run.py").read_text(encoding="utf-8")

    assert "running_in_project_venv" in launcher
    assert "os.execv" in launcher
    assert "os.chdir(ROOT)" in launcher
    assert 'app_dir=str(ROOT / "backend")' in launcher


def test_windows_setup_creates_venv_before_installing_dependencies():
    setup_batch = (ROOT / "setup.bat").read_text(encoding="utf-8")
    start_batch = (ROOT / "start.bat").read_text(encoding="utf-8")

    assert 'py -3.11 -m venv ".venv"' in setup_batch
    assert 'if not exist ".venv\\Scripts\\python.exe"' in setup_batch
    assert "py -3.11 setup_venv.py %*" in setup_batch
    setup_script = (ROOT / "setup_venv.py").read_text(encoding="utf-8")
    assert "npm_command" in setup_script
    assert "npm-cli.js" in setup_script
    assert 'ROOT / "frontend"' in setup_script
    assert "subprocess.list2cmdline" in setup_script
    assert setup_script.index('"--prefix"') < setup_script.index(
        '"install"', setup_script.index("npm_args")
    )
    assert 'call "%~dp0setup.bat"' in start_batch
    assert "npm run dev" in start_batch
    assert "Start-Process 'http://localhost:3000'" in start_batch
    assert 'set "API_ARGS=%*"' in start_batch
    assert '".venv\\Scripts\\python.exe" run.py %API_ARGS%' in start_batch


def test_env_paths_match_root_launcher_working_directory():
    env_example = (ROOT / ".env.example").read_text(encoding="utf-8")

    assert "DATABASE_PATH=./backend/data/memory_palace.db" in env_example
    assert "CHROMA_PERSIST_DIR=./backend/chroma_data" in env_example
    assert "AUDIO_OUTPUT_DIR=./backend/static/audio" in env_example
