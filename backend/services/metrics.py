"""Lightweight performance timing helpers."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager

logger = logging.getLogger("memory_palace.performance")


@contextmanager
def timed_step(step: str, **fields: object) -> Iterator[None]:
    started = time.perf_counter()
    try:
        yield
    finally:
        duration_ms = (time.perf_counter() - started) * 1000
        details = " ".join(f"{key}={value}" for key, value in fields.items())
        logger.info("step=%s duration_ms=%.2f %s", step, duration_ms, details)
