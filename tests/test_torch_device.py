"""Tests for PyTorch GPU offloading device resolution and cache management."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from services.torch_device import clear_torch_cache, resolve_torch_device


def test_resolve_torch_device_defaults_to_available_hardware():
    device = resolve_torch_device()
    assert device in {"cuda", "mps", "cpu"}


def test_resolve_torch_device_respects_env_override(monkeypatch):
    monkeypatch.setenv("TORCH_DEVICE", "cpu")
    assert resolve_torch_device() == "cpu"


def test_clear_torch_cache_runs_safely():
    # Should not raise regardless of CUDA/MPS availability
    clear_torch_cache()


def test_embedder_uses_resolved_device():
    with patch("sentence_transformers.SentenceTransformer", return_value=MagicMock()):
        from services.embedder import Embedder

        embedder = Embedder()
        assert embedder.device in {"cuda", "mps", "cpu"}
        assert hasattr(embedder, "batch_size")


def test_youtube_transcriber_uses_resolved_device():
    with patch("whisper.load_model", return_value=MagicMock()):
        from services.youtube import YouTubeTranscriber

        transcriber = YouTubeTranscriber()
        assert transcriber.device in {"cuda", "mps", "cpu"}
