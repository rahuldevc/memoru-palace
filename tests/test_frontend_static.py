"""Static architecture checks for the Next.js/R3F frontend."""

from __future__ import annotations

import json
from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"


def test_modern_frontend_stack_is_configured():
    package = json.loads((FRONTEND / "package.json").read_text(encoding="utf-8"))
    dependencies = package["dependencies"]

    assert dependencies["next"]
    assert dependencies["react"]
    assert dependencies["three"]
    assert dependencies["@react-three/fiber"]
    assert dependencies["@react-three/drei"]
    assert dependencies["zustand"]
    assert (FRONTEND / "app" / "layout.tsx").is_file()
    assert (FRONTEND / "store" / "useAppStore.ts").is_file()


def test_app_router_feature_pages_exist():
    base = FRONTEND / "app" / "palace" / "[id]"
    expected = [
        base / "page.tsx",
        base / "chat" / "page.tsx",
        base / "artifacts" / "page.tsx",
        base / "audio" / "page.tsx",
        base / "3d" / "page.tsx",
        FRONTEND / "app" / "settings" / "page.tsx",
    ]
    assert all(path.is_file() for path in expected)


def test_r3f_palace_has_interior_controls_and_browser_view():
    world = (FRONTEND / "components" / "palace3d" / "PalaceWorld.tsx").read_text(
        encoding="utf-8"
    )
    page = (FRONTEND / "app" / "palace" / "[id]" / "3d" / "page.tsx").read_text(
        encoding="utf-8"
    )
    styles = (FRONTEND / "app" / "globals.css").read_text(encoding="utf-8")

    assert "Canvas" in (FRONTEND / "components" / "palace3d" / "PalaceCanvas.tsx").read_text(
        encoding="utf-8"
    )
    assert "PointerLockControls" in world
    assert "PALACE_EYE_HEIGHT" in world
    assert 'rotation.z = 0' in world
    assert 'new Euler(0, 0, 0, "YXZ")' in world
    assert "camera.rotation.y +=" not in world
    assert "function GrandHall" in world
    assert "function TopicRoom" in world
    assert "function MemoryObject" in world
    assert "Full browser view" in page
    assert "requestFullscreen" not in page
    assert "Listen to room" in page
    assert "browser-expanded" in styles


def test_chat_has_general_ai_toggle_and_persistent_history():
    chat = (FRONTEND / "app" / "palace" / "[id]" / "chat" / "page.tsx").read_text(
        encoding="utf-8"
    )

    assert "Sources only" in chat
    assert "General AI" in chat
    assert "listChatSessions" in chat
    assert "getChatSession" in chat
    assert "Previous conversations stay available" in chat
