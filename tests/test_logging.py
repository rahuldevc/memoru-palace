"""Timestamped combined logging checks."""

from __future__ import annotations

import logging
import re
from pathlib import Path

from services.logging_config import configure_logging

TIMESTAMP_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}\+00:00 \| INFO \| test\.runtime \| event=value$"
)


def test_combined_log_uses_timezone_aware_timestamp(monkeypatch, tmp_path):
    log_path = tmp_path / "memory_palace.log"
    monkeypatch.setenv("LOG_FILE", str(log_path))
    monkeypatch.setenv("LOG_TIMEZONE", "UTC")
    configure_logging()

    logging.getLogger("test.runtime").info("event=value")
    logging.getLogger("test.runtime").info(
        "api_key=secret-value Authorization: Bearer private-token "
        "index=https://user:password@example.test/simple"
    )
    for handler in logging.getLogger().handlers:
        handler.flush()

    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert any(TIMESTAMP_PATTERN.match(line) for line in lines)
    combined = "\n".join(lines)
    assert "secret-value" not in combined
    assert "private-token" not in combined
    assert "password" not in combined
    assert "[REDACTED]" in combined


def test_launchers_and_runtime_are_connected_to_combined_log():
    root = Path(__file__).resolve().parents[1]
    setup_batch = (root / "setup.bat").read_text(encoding="utf-8")
    start_batch = (root / "start.bat").read_text(encoding="utf-8")
    main = (root / "backend" / "main.py").read_text(encoding="utf-8")

    assert "log_event.py" in setup_batch
    assert "log_event.py" in start_batch
    assert "configure_logging()" in main
    assert 'request.url.path' in main
    assert "request.body" not in main
