"""Unified PyTorch device resolution and memory cache management for GPU offloading."""

from __future__ import annotations

import logging
import os

import torch

logger = logging.getLogger(__name__)


def resolve_torch_device(requested: str | None = None) -> str:
    """Return 'cuda', 'mps', or 'cpu' depending on backend hardware availability.

    - Explicit env override TORCH_DEVICE=... is respected if valid.
    - Otherwise detects CUDA GPU -> MPS Apple Silicon -> CPU fallback.
    """
    if requested:
        target = requested.lower().strip()
        if target == "cuda" and torch.cuda.is_available():
            return "cuda"
        if (
            target == "mps"
            and getattr(torch.backends, "mps", None)
            and torch.backends.mps.is_available()
        ):
            return "mps"
        if target == "cpu":
            return "cpu"

    env_device = os.getenv("TORCH_DEVICE", "").strip().lower()
    if env_device == "cuda" and torch.cuda.is_available():
        return "cuda"
    if (
        env_device == "mps"
        and getattr(torch.backends, "mps", None)
        and torch.backends.mps.is_available()
    ):
        return "mps"
    if env_device == "cpu":
        return "cpu"

    if torch.cuda.is_available():
        logger.info("torch_device_resolved device=cuda gpu_count=%s", torch.cuda.device_count())
        return "cuda"

    if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        logger.info("torch_device_resolved device=mps")
        return "mps"

    logger.info("torch_device_resolved device=cpu")
    return "cpu"


def clear_torch_cache() -> None:
    """Safe, best-effort GPU memory cache clearing after large batches."""
    try:
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        elif getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            torch.mps.empty_cache()
    except Exception as exc:
        logger.debug("torch_cache_clear_failed error=%s", exc)
