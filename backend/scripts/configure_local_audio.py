"""Enable Kokoro TTS with automatic Gemini-to-local script fallback."""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(BACKEND_DIR.parent / ".env")

from models.schemas import AppSettingsUpdate  # noqa: E402
from services.settings import update_app_settings  # noqa: E402

if __name__ == "__main__":
    result = update_app_settings(
        AppSettingsUpdate(
            tts_provider="kokoro",
            audio_script_provider="auto",
            kokoro_voice_a="am_adam",
            kokoro_voice_b="af_heart",
            kokoro_lang_code="a",
        )
    )
    print("Local audio enabled:")
    print(f"  TTS provider: {result.tts_provider}")
    print(f"  Script provider: {result.audio_script_provider}")
    print("Restart Memory Palace before generating a new audio overview.")
