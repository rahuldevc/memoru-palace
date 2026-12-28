"""Optional exact-question response cache for failure-resistant demos."""

from __future__ import annotations

import json
import logging
import os
import re
from functools import lru_cache

from services.paths import configured_path

DEFAULT_CACHE_PATH = "demo/mock_responses.json"
logger = logging.getLogger(__name__)


def demo_cache_enabled() -> bool:
    return os.getenv("DEMO_CACHE_ENABLED", "false").lower() in {"1", "true", "yes", "on"}


def normalize_question(question: str) -> str:
    return re.sub(r"\s+", " ", question.strip().lower()).rstrip("?.!")


@lru_cache(maxsize=1)
def _load_cache() -> dict[str, dict]:
    path = configured_path("DEMO_CACHE_PATH", DEFAULT_CACHE_PATH)
    if not path.is_file():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {normalize_question(question): response for question, response in payload.items()}


def get_demo_response(question: str) -> dict | None:
    if not demo_cache_enabled():
        return None
    response = _load_cache().get(normalize_question(question))
    logger.info("demo_cache_lookup hit=%s", response is not None)
    return dict(response) if response else None


def reset_demo_cache() -> None:
    _load_cache.cache_clear()
