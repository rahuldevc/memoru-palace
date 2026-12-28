"""Repository-anchored resolution for configured filesystem paths.

Every path setting ships as a repository-relative default (``./backend/uploads``
and friends). Resolving those against the process working directory makes the
data location depend on where the server happened to be launched from, which
silently creates a second empty database, upload tree, or vector store instead
of reusing the existing one. Anchoring them to the repository root keeps one
install pointing at one set of data no matter how it is started.
"""

from __future__ import annotations

import os
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


def anchor(path: str | Path) -> Path:
    """Resolve a possibly relative path against the repository root."""

    candidate = Path(path).expanduser()
    if candidate.is_absolute():
        return candidate
    return (REPOSITORY_ROOT / candidate).resolve()


def configured_path(env_name: str, default: str | Path) -> Path:
    """Read a path setting from the environment, anchored to the repository."""

    value = os.getenv(env_name)
    if value is None or not value.strip():
        return anchor(default)
    return anchor(value.strip())
