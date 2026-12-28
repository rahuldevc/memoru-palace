"""Week 11 deployment and performance deliverable checks."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_backend_dockerfile_contains_required_system_tools_and_cpu_torch():
    dockerfile = (ROOT / "docker" / "Dockerfile.backend").read_text(encoding="utf-8")

    assert "FROM python:3.11-slim" in dockerfile
    assert "tesseract-ocr" in dockerfile
    assert "ffmpeg" in dockerfile
    assert "download.pytorch.org/whl/cpu" in dockerfile
    assert 'CMD ["uvicorn"' in dockerfile


def test_nextjs_frontend_dockerfile_and_compose_exist():
    frontend = (ROOT / "docker" / "Dockerfile.frontend").read_text(encoding="utf-8")
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")

    assert "FROM node:20-alpine" in frontend
    assert "npm run build" in frontend
    assert "frontend:" in compose
    assert "backend:" in compose
    assert '"3000:3000"' in compose
    assert '"8000:8000"' in compose


def test_benchmark_and_streaming_deliverables_exist():
    benchmark = ROOT / "backend" / "scripts" / "benchmark_pipeline.py"
    chat = (ROOT / "backend" / "routers" / "chat.py").read_text(encoding="utf-8")

    assert benchmark.is_file()
    assert "retrieval_under_500ms" in benchmark.read_text(encoding="utf-8")
    assert "text/event-stream" in chat
    assert "X-Accel-Buffering" in chat
