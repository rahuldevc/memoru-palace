"""Cross-week FastAPI route contract checks."""

from __future__ import annotations

import os

os.environ.setdefault("PRELOAD_EMBEDDING_MODEL", "false")
os.environ.setdefault("PRELOAD_WHISPER_MODEL", "false")

from main import app  # noqa: E402


def test_required_week_one_to_five_routes_are_registered():
    route_methods = {
        (route.path, method)
        for route in app.routes
        for method in getattr(route, "methods", set())
    }

    expected = {
        ("/health", "GET"),
        ("/client-events", "POST"),
        ("/vaults", "POST"),
        ("/vaults", "GET"),
        ("/vaults/{vault_id}", "PATCH"),
        ("/vaults/{vault_id}/documents", "POST"),
        ("/vaults/{vault_id}/documents", "GET"),
        ("/vaults/{vault_id}/documents/{document_id}", "DELETE"),
        ("/vaults/{vault_id}/documents/{document_id}/content", "GET"),
        ("/vaults/{vault_id}/documents/{document_id}/download", "GET"),
        ("/vaults/{vault_id}/youtube", "POST"),
        ("/vaults/{vault_id}/chat", "POST"),
        ("/vaults/{vault_id}/chat/stream", "POST"),
        ("/vaults/{vault_id}/chat/sessions", "GET"),
        ("/vaults/{vault_id}/chat/sessions/{session_id}", "GET"),
        ("/vaults/{vault_id}/artifacts", "POST"),
        ("/vaults/{vault_id}/artifacts", "GET"),
        ("/vaults/{vault_id}/audio", "POST"),
        ("/vaults/{vault_id}/audio", "GET"),
        ("/vaults/{vault_id}/audio/{job_id}", "GET"),
        ("/vaults/{vault_id}/3d-layout", "GET"),
        ("/settings", "GET"),
        ("/settings", "PUT"),
        ("/settings/gemini-models", "GET"),
        ("/settings/test-provider", "POST"),
    }
    assert expected.issubset(route_methods)


def test_backend_redirect_and_generated_static_routes_are_mounted():
    paths = {route.path for route in app.routes}
    assert "/" in paths
    assert "/static" in paths
