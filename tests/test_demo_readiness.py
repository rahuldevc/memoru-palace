"""Week 12 demo-cache and documentation checks."""

from __future__ import annotations

from pathlib import Path

from services.demo_cache import get_demo_response

ROOT = Path(__file__).resolve().parents[1]


def test_demo_cache_is_opt_in_and_returns_cited_answers(monkeypatch):
    monkeypatch.delenv("DEMO_CACHE_ENABLED", raising=False)
    assert get_demo_response("What does ACID stand for?") is None

    monkeypatch.setenv("DEMO_CACHE_ENABLED", "true")
    response = get_demo_response("What does ACID stand for?")

    assert response["answer"].endswith("[databases.md, p.1]")
    assert response["citations"][0]["filename"] == "databases.md"


def test_final_demo_documents_exist_and_cover_failure_modes():
    demo_script = (ROOT / "docs" / "DEMO_SCRIPT.md").read_text(encoding="utf-8")
    failure_plan = (ROOT / "docs" / "DEMO_FAILURE_PLAN.md").read_text(encoding="utf-8")
    checklist = (ROOT / "docs" / "EXAMINER_CHECKLIST.md").read_text(encoding="utf-8")

    assert "Not found in source documents." in demo_script
    assert "DEMO_CACHE_ENABLED" in failure_plan
    assert "screen recording" in failure_plan.lower()
    assert "30-question evaluation dataset" in checklist
    assert (ROOT / "backend" / "scripts" / "seed_demo.py").is_file()
