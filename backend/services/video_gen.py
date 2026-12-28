"""Room-indexed video briefing generation service."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
from functools import cache
from pathlib import Path
from typing import Any

from services.artifact_export import clean_inline_markdown, font_runs
from services.audio_gen import KOKORO_VOICE_A, resolve_tts_provider, synthesize_line
from services.paths import configured_path

logger = logging.getLogger(__name__)

DEFAULT_VIDEO_DIR = configured_path("VIDEO_OUTPUT_DIR", "backend/static/video")
FFMPEG_TIMEOUT_SECONDS = max(30, int(os.getenv("FFMPEG_TIMEOUT_SECONDS", "300")))
BACKEND_STATIC_DIR = configured_path("BACKEND_STATIC_DIR", "backend/static")


def _local_image_input(image_url: str | None) -> str | None:
    """Resolve a room image to a local file path for FFmpeg.

    Room images are generated as remote URLs, and handing an arbitrary URL to an
    FFmpeg input lets its protocol handlers reach the network or the filesystem on
    behalf of a string that ultimately came from model output. Only paths this
    server already serves are accepted; anything else gets a locally drawn slide.
    """

    if not image_url:
        return None
    candidate = str(image_url)
    for prefix in ("/static/", "/generated/"):
        if candidate.startswith(prefix):
            relative = candidate[len(prefix) :].split("?", 1)[0]
            resolved = (BACKEND_STATIC_DIR / relative).resolve()
            try:
                resolved.relative_to(BACKEND_STATIC_DIR.resolve())
            except ValueError:
                return None
            return str(resolved) if resolved.is_file() else None
    return None


def _render_room_slide(room: dict[str, Any], path: Path) -> None:
    """Draw the room's name, summary and pages as a 1280x720 slide."""

    from PIL import Image, ImageDraw, ImageFont

    width, height, margin = 1280, 720, 80
    image = Image.new("RGB", (width, height), (248, 241, 232))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, width, 16), fill=(143, 100, 72))

    @cache
    def load(font: tuple[str, str] | None, size: int):
        for source in (font[1],) if font else ("arial.ttf", "DejaVuSans.ttf"):
            try:
                return ImageFont.truetype(source, size)
            except OSError:
                continue
        return ImageFont.load_default(size)

    def measure(text: str, size: int) -> float:
        return sum(load(font, size).getlength(run) for font, run in font_runs(text))

    def wrap(text: str, size: int, max_lines: int) -> list[str]:
        lines = [""]
        for word in clean_inline_markdown(text).split():
            candidate = f"{lines[-1]} {word}".strip()
            if measure(candidate, size) <= width - 2 * margin:
                lines[-1] = candidate
                continue
            if lines[-1]:
                lines.append("")
            # Scripts written without spaces arrive as one very long word.
            for char in word:
                if measure(lines[-1] + char, size) > width - 2 * margin:
                    lines.append("")
                lines[-1] += char
                if len(lines) > max_lines:
                    break
            if len(lines) > max_lines:
                break
        if len(lines) > max_lines:
            lines = lines[:max_lines]
            lines[-1] = lines[-1][:-3] + "..."
        return lines

    pages = [
        f"{entry.get('filename') or 'Source'}: "
        + ", ".join(f"p.{page}" for page in (entry.get("pages") or [])[:8])
        for entry in (room.get("page_index") or [])[:4]
    ]
    top = 70
    for text, size, max_lines, color in (
        (str(room.get("name") or "Topic Room"), 56, 2, (76, 49, 35)),
        (str(room.get("summary") or ""), 32, 7, (63, 47, 36)),
        *((page, 24, 1, (128, 110, 94)) for page in pages),
    ):
        for line in wrap(text, size, max_lines):
            x = float(margin)
            for font, run in font_runs(line):
                loaded = load(font, size)
                draw.text((x, top + size), run, font=loaded, fill=color, anchor="ls")
                x += loaded.getlength(run)
            top += int(size * 1.4)
        top += 20
    image.save(path, format="PNG")


def build_room_video_script(room: dict[str, Any]) -> str:
    """Write a concise narration explaining the room's topic and indexed sources."""
    name = room.get("name") or "Topic Room"
    summary = room.get("summary") or "Key ideas discovered from source embeddings."
    lines = [
        f"Welcome to the {name} topic room.",
        f"This room covers: {summary}",
        "Here is the source evidence indexed in this room:",
    ]
    page_index = room.get("page_index") or []
    for entry in page_index:
        filename = entry.get("filename", "Source")
        pages = entry.get("pages") or []
        chunk_count = entry.get("chunk_count") or 1
        pages_text = ", ".join(f"page {p}" for p in pages[:4])
        lines.append(
            f"From {filename}, we have indexed {chunk_count} chunks "
            f"across {pages_text}."
        )
    lines.append("Review the citation stands along the side walls for exact excerpts.")
    return " ".join(lines)


async def generate_room_video(
    vault_id: int,
    cluster_id: int,
    room: dict[str, Any],
    output_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Generate audio narration and stitch an educational video briefing."""
    provider = os.getenv("ROOM_VIDEO_PROVIDER", "none").lower().strip()
    script_text = build_room_video_script(room)

    if provider == "none":
        return {
            "video_url": None,
            "provider": "none",
            "status": "disabled",
            "script": "",
        }

    out_dir = Path(output_dir or DEFAULT_VIDEO_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)

    if provider == "api":
        # A still mnemonic, not a video. Reporting it as video_url/ready made the
        # player try to play a PNG; it is returned as an image with its own status
        # so the caller can show the visual without pretending motion exists.
        return {
            "video_url": None,
            "image_url": room.get("image_url"),
            "provider": "api",
            "status": "image_only",
            "script": script_text,
        }

    # "slidecast": Local narration audio + slide video.
    # The filename is keyed by cluster id, which is reassigned on every palace
    # rebuild. Including the room name keeps a rebuilt cluster 3 from serving the
    # video that was rendered for a completely different topic.
    slug = re.sub(r"[^a-z0-9]+", "-", str(room.get("name") or "room").casefold()).strip("-")
    stem = f"vault_{vault_id}_room_{cluster_id}_{slug or 'room'}"[:120]
    video_filename = f"{stem}.mp4"
    audio_filename = f"{stem}.mp3"
    video_path = out_dir / video_filename
    audio_path = out_dir / audio_filename

    try:
        if resolve_tts_provider() == "kokoro":
            voice = os.getenv("KOKORO_VOICE_A", KOKORO_VOICE_A)
        else:
            voice = os.getenv("AUDIO_VOICE_A", "en-US-GuyNeural")
        await synthesize_line(script_text, voice=voice, output_path=audio_path)
    except Exception as exc:
        logger.warning("video_briefing_audio_failed error=%s", exc)
        return {
            "video_url": None,
            "provider": provider,
            "status": "error",
            "script": script_text,
            "error": str(exc),
        }

    if not shutil.which("ffmpeg"):
        # Without FFmpeg installed on system PATH, return audio URL as fallback
        return {
            "video_url": None,
            "audio_url": f"/static/video/{audio_filename}",
            "provider": provider,
            "status": "audio_only",
            "script": script_text,
        }

    try:
        # Rooms normally carry a data: or remote image, which FFmpeg is never given.
        image_input = _local_image_input(room.get("image_url"))
        if image_input is None:
            slide_path = out_dir / f"{stem}.png"
            await asyncio.to_thread(_render_room_slide, room, slide_path)
            image_input = str(slide_path)
        cmd = [
            "ffmpeg",
            "-y",
            "-nostdin",
            "-loop",
            "1",
            "-i",
            image_input,
            "-i",
            str(audio_path),
            "-c:v",
            "libx264",
            "-tune",
            "stillimage",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-pix_fmt",
            "yuv420p",
            "-shortest",
            str(video_path),
        ]
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            # An unbounded communicate() lets a stuck encoder hold the request open
            # forever; the caller has no way to cancel it.
            _stdout, stderr = await asyncio.wait_for(
                process.communicate(), timeout=FFMPEG_TIMEOUT_SECONDS
            )
        except TimeoutError:
            process.kill()
            await process.wait()
            logger.warning(
                "video_briefing_ffmpeg_timeout vault_id=%s cluster_id=%s timeout=%ss",
                vault_id,
                cluster_id,
                FFMPEG_TIMEOUT_SECONDS,
            )
            video_path.unlink(missing_ok=True)
            raise RuntimeError("FFmpeg timed out") from None

        # A non-zero exit can still leave a truncated file behind, so the exit code
        # is the authority on success rather than the file simply existing.
        if process.returncode != 0:
            logger.warning(
                "video_briefing_ffmpeg_failed returncode=%s stderr=%s",
                process.returncode,
                stderr.decode("utf-8", errors="replace")[-400:],
            )
            video_path.unlink(missing_ok=True)
        elif video_path.exists():
            return {
                "video_url": f"/static/video/{video_filename}",
                "provider": provider,
                "status": "ready",
                "script": script_text,
            }
    except Exception as exc:
        logger.warning("video_briefing_ffmpeg_failed error=%s", exc)

    return {
        "video_url": None,
        "audio_url": f"/static/video/{audio_filename}",
        "provider": provider,
        "status": "audio_only",
        "script": script_text,
    }
