"""Visual mnemonic images for palace topic rooms.

Two modes, selected by ``PALACE_IMAGE_PROVIDER``:

``local`` (default)
    Renders a deterministic symbolic panel from the room's own keywords, with no
    network call. Nothing derived from the user's documents leaves the machine and
    the palace renders identically offline.

``pollinations``
    Builds an image URL for the public Pollinations generator. This is opt-in
    because the prompt is written from the user's source material, so enabling it
    sends document-derived text to a third-party service, and the palace then needs
    internet access to display its rooms.
"""

from __future__ import annotations

import colorsys
import hashlib
import logging
import os
from urllib.parse import quote

logger = logging.getLogger(__name__)

POLLINATIONS_BASE_URL = "https://image.pollinations.ai/prompt"
_WARNED_PROVIDERS: set[str] = set()


def image_provider() -> str:
    provider = os.getenv("PALACE_IMAGE_PROVIDER", "local").strip().lower()
    if provider not in {"local", "pollinations"}:
        return "local"
    if provider == "pollinations" and provider not in _WARNED_PROVIDERS:
        _WARNED_PROVIDERS.add(provider)
        logger.warning(
            "palace_image_provider_external provider=pollinations "
            "note=room_prompts_derived_from_user_documents_are_sent_to_a_third_party"
        )
    return provider


def build_topic_image_url(prompt: str, *, width: int = 768, height: int = 512) -> str:
    """Return an image URL for a room mnemonic.

    The local provider returns a self-contained SVG data URL, so the browser needs
    no external request and the room still has a distinct visual anchor.
    """

    cleaned = " ".join(prompt.split()).strip() or "symbolic memory palace room"
    if image_provider() == "pollinations":
        encoded = quote(cleaned[:1200], safe="")
        return (
            f"{POLLINATIONS_BASE_URL}/{encoded}"
            f"?width={width}&height={height}&nologo=true&enhance=true&model=flux"
        )
    return build_local_topic_image(cleaned, width=width, height=height)


def build_local_topic_image(prompt: str, *, width: int = 768, height: int = 512) -> str:
    """Render a deterministic mnemonic panel as an inline SVG data URL.

    The same prompt always produces the same artwork, so a room keeps its visual
    identity across rebuilds and page loads instead of changing each time a remote
    generator is asked again.
    """

    seed = hashlib.sha256(prompt.encode("utf-8")).digest()
    hue = seed[0] / 255.0
    accent = _hex_color(hue, 0.42, 0.52)
    deep = _hex_color((hue + 0.08) % 1.0, 0.38, 0.32)
    light = _hex_color((hue + 0.94) % 1.0, 0.30, 0.90)

    shapes: list[str] = []
    for index in range(5):
        offset = seed[index + 1]
        cx = 90 + (offset % 7) * ((width - 180) / 6)
        cy = height * 0.36 + ((seed[index + 8] % 5) - 2) * (height * 0.06)
        radius = 26 + (seed[index + 14] % 30)
        opacity = 0.20 + (seed[index + 20] % 40) / 160
        if offset % 3 == 0:
            shapes.append(
                f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{radius}" '
                f'fill="{accent}" opacity="{opacity:.2f}"/>'
            )
        elif offset % 3 == 1:
            shapes.append(
                f'<rect x="{cx - radius:.1f}" y="{cy - radius:.1f}" '
                f'width="{radius * 2}" height="{radius * 2}" rx="{radius / 3:.1f}" '
                f'fill="{deep}" opacity="{opacity:.2f}"/>'
            )
        else:
            shapes.append(
                f'<polygon points="{cx:.1f},{cy - radius:.1f} '
                f'{cx + radius:.1f},{cy + radius:.1f} {cx - radius:.1f},{cy + radius:.1f}" '
                f'fill="{accent}" opacity="{opacity:.2f}"/>'
            )

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}">'
        f'<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0%" stop-color="{light}"/>'
        f'<stop offset="100%" stop-color="#efe3d6"/>'
        f"</linearGradient></defs>"
        f'<rect width="{width}" height="{height}" fill="url(#g)"/>'
        f"{''.join(shapes)}"
        f'<rect x="18" y="18" width="{width - 36}" height="{height - 36}" fill="none" '
        f'stroke="{deep}" stroke-opacity="0.35" stroke-width="3" rx="14"/>'
        f"</svg>"
    )
    return "data:image/svg+xml;utf8," + quote(svg, safe="")


def _hex_color(hue: float, saturation: float, lightness: float) -> str:
    red, green, blue = colorsys.hls_to_rgb(hue, lightness, saturation)
    return f"#{int(red * 255):02x}{int(green * 255):02x}{int(blue * 255):02x}"


def mnemonic_image_prompt(room_name: str, keywords: list[str]) -> str:
    keyword_text = ", ".join(keywords[:6])
    return (
        f"A memorable symbolic scene for the study topic {room_name}. "
        f"Visual metaphors for {keyword_text}. Warm cream, parchment and soft brown palette, "
        "low-poly museum diorama, centered composition, dramatic soft lighting, no text, "
        "no letters, educational memory palace, highly legible objects"
    )
