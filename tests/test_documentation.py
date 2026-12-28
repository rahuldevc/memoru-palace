"""Documentation completeness and local-link checks."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
REQUIRED_DOCS = {
    "briefing.md",
    "installation.md",
    "configuration.md",
    "user_guide.md",
    "troubleshooting.md",
    "error_handling.md",
    "logging.md",
    "architecture.md",
    "api_reference.md",
    "development.md",
    "testing_and_evaluation.md",
    "deployment.md",
    "data_and_backups.md",
    "security_and_privacy.md",
    "DEMO_SCRIPT.md",
    "EXAMINER_CHECKLIST.md",
    "DEMO_FAILURE_PLAN.md",
}
LINK_PATTERN = re.compile(r"(?<!!)\[[^\]]+\]\(([^)]+)\)")


def test_supporting_documentation_suite_exists():
    assert REQUIRED_DOCS.issubset({path.name for path in DOCS.glob("*.md")})


def test_local_markdown_links_resolve():
    markdown_files = [ROOT / "README.md", *DOCS.glob("*.md")]
    missing: list[str] = []

    for markdown_file in markdown_files:
        content = markdown_file.read_text(encoding="utf-8")
        for target in LINK_PATTERN.findall(content):
            clean_target = target.split("#", 1)[0].strip()
            if not clean_target or "://" in clean_target or clean_target.startswith("mailto:"):
                continue
            resolved = (markdown_file.parent / clean_target).resolve()
            if not resolved.exists():
                missing.append(f"{markdown_file.relative_to(ROOT)} -> {target}")

    assert not missing, "Broken documentation links:\n" + "\n".join(missing)
