"""Render source-grounded Markdown artifacts into common downloadable formats."""

from __future__ import annotations

import html
import io
import os
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

ArtifactExportFormat = Literal["md", "txt", "pdf", "docx", "pptx"]

_FORMAT_DETAILS: dict[str, tuple[str, str]] = {
    "md": ("md", "text/markdown; charset=utf-8"),
    "txt": ("txt", "text/plain; charset=utf-8"),
    "pdf": ("pdf", "application/pdf"),
    "docx": (
        "docx",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ),
    "pptx": (
        "pptx",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ),
}

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_BULLET = re.compile(r"^(?:[-*+]\s+|\d+[.)]\s+)(.+?)\s*$")
_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_IMAGE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
# Characters XML (and so DOCX) rejects. Whitespace controls are left for split().
_UNPRINTABLE = re.compile("[\x00-\x08\x0e-\x1b\x7f\ud800-\udfff\ufffe\uffff]")
_CODE_SPAN = re.compile(r"(`+)(.+?)\1")
_CITATION = re.compile(r"\[[^\[\]]*\bpp?\.\s*\d+[^\[\]]*\]")
# Emphasis is only stripped when both delimiters pair up and hug the text, so that
# "2 * r * h", "2**8" and "my__notes" survive.
_EMPHASIS = tuple(
    re.compile(rf"(?<![\w{char}]){mark}(?=[^\s{char}])(.+?)(?<=[^\s{char}]){mark}(?![\w{char}])")
    for mark, char in ((r"\*\*\*", "*"), (r"\*\*", "*"), ("__", "_"), (r"\*", "*"), ("_", "_"))
)

# Installed fonts probed, in order, for characters the built-in PDF fonts lack.
_UNICODE_FONT_FILES = (
    "arial.ttf",
    "Nirmala.ttf",
    "Nirmala.ttc",
    "msyh.ttc",
    "msgothic.ttc",
    "malgun.ttf",
    "simsun.ttc",
    "LeelawUI.ttf",
    "seguisym.ttf",
    "Arial Unicode.ttf",
    "DejaVuSans.ttf",
    "NotoSans-Regular.ttf",
    "NotoSansDevanagari-Regular.ttf",
    "NotoSansArabic-Regular.ttf",
    "NotoSansHebrew-Regular.ttf",
    "NotoSansThai-Regular.ttf",
    "DroidSansFallbackFull.ttf",
    "wqy-microhei.ttc",
)


class ArtifactExportError(RuntimeError):
    """Raised when an optional office/PDF renderer is unavailable."""


@dataclass(frozen=True)
class MarkdownBlock:
    kind: Literal["heading", "paragraph", "bullet"]
    text: str
    level: int = 0


@dataclass(frozen=True)
class ArtifactExport:
    payload: bytes
    extension: str
    media_type: str


def artifact_title(artifact_type: str) -> str:
    return {
        "study_guide": "Study Guide",
        "faq": "Frequently Asked Questions",
        "briefing": "Briefing Document",
    }.get(artifact_type, "Memory Palace Artifact")


def clean_inline_markdown(value: str) -> str:
    """Keep readable source citations while removing lightweight Markdown syntax."""

    value = _UNPRINTABLE.sub("", value)
    literals: list[str] = []

    def protect(text: str) -> str:
        literals.append(text)
        return f"\x00{len(literals) - 1}\x00"

    value = _CODE_SPAN.sub(lambda match: protect(match.group(2)), value)
    value = _IMAGE.sub(r"\1", value)
    value = _LINK.sub(r"\1", value)
    value = _CITATION.sub(lambda match: protect(match.group(0)), value)
    for pattern in _EMPHASIS:
        value = pattern.sub(r"\1", value)
    value = value.replace("`", "")
    # Newest first: a citation can itself contain an earlier code-span placeholder.
    for index in reversed(range(len(literals))):
        value = value.replace(f"\x00{index}\x00", literals[index])
    return " ".join(value.split())


def parse_markdown(markdown: str) -> list[MarkdownBlock]:
    """Parse the subset of Markdown emitted by the artifact generator."""

    blocks: list[MarkdownBlock] = []
    paragraph: list[str] = []

    def flush_paragraph() -> None:
        if paragraph:
            text = clean_inline_markdown(" ".join(paragraph))
            if text:
                blocks.append(MarkdownBlock("paragraph", text))
            paragraph.clear()

    for raw_line in markdown.splitlines():
        line = raw_line.strip()
        if not line:
            flush_paragraph()
            continue
        heading = _HEADING.match(line)
        if heading:
            flush_paragraph()
            blocks.append(
                MarkdownBlock(
                    "heading", clean_inline_markdown(heading.group(2)), len(heading.group(1))
                )
            )
            continue
        bullet = _BULLET.match(line)
        if bullet:
            flush_paragraph()
            blocks.append(MarkdownBlock("bullet", clean_inline_markdown(bullet.group(1))))
            continue
        paragraph.append(line)
    flush_paragraph()
    return blocks


def render_plain_text(markdown: str) -> str:
    lines: list[str] = []
    for block in parse_markdown(markdown):
        if block.kind == "heading":
            lines.extend([block.text.upper(), "=" * min(len(block.text), 72), ""])
        elif block.kind == "bullet":
            lines.append(f"• {block.text}")
        else:
            lines.extend([block.text, ""])
    return "\n".join(lines).rstrip() + "\n"


def render_docx(markdown: str, title: str) -> bytes:
    try:
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Inches, Pt, RGBColor
    except ImportError as exc:  # pragma: no cover - covered by installation requirements
        raise ArtifactExportError(
            "Word export support is unavailable. Run setup.bat to install python-docx."
        ) from exc

    document = Document()
    section = document.sections[0]
    section.top_margin = Inches(0.72)
    section.bottom_margin = Inches(0.72)
    section.left_margin = Inches(0.78)
    section.right_margin = Inches(0.78)

    normal = document.styles["Normal"]
    normal.font.name = "Aptos"
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = RGBColor(67, 47, 36)

    doc_title = document.add_heading(title, level=0)
    doc_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    document.add_paragraph(
        "Memory Palace · source-grounded study artifact"
    ).alignment = WD_ALIGN_PARAGRAPH.CENTER

    first_heading = True
    for block in parse_markdown(markdown):
        if block.kind == "heading":
            level = min(max(block.level, 1), 3)
            document.add_heading(block.text, level=0 if first_heading and level == 1 else level)
            first_heading = False
        elif block.kind == "bullet":
            document.add_paragraph(block.text, style="List Bullet")
        else:
            document.add_paragraph(block.text)

    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _font_directories() -> list[Path]:
    home = Path.home()
    directories = [
        Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts",
        home / "AppData/Local/Microsoft/Windows/Fonts",
        Path("/System/Library/Fonts/Supplemental"),
        Path("/Library/Fonts"),
    ]
    for root in (Path("/usr/share/fonts"), home / ".fonts"):
        if root.is_dir():
            directories.extend([root, *(path for path in root.rglob("*") if path.is_dir())])
    return directories


@lru_cache(maxsize=1)
def _unicode_fonts() -> tuple[tuple[str, str, frozenset[int]], ...]:
    """Register installed fallback fonts as (name, path, covered code points)."""

    try:
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
    except ImportError:
        return ()
    directories = _font_directories()
    fonts = []
    for filename in _UNICODE_FONT_FILES:
        path = next((d / filename for d in directories if (d / filename).is_file()), None)
        if path is None:
            continue
        name = f"MemoryPalace-{path.stem.replace(' ', '')}"
        try:
            font = TTFont(name, str(path))
            pdfmetrics.registerFont(font)
        except Exception:  # an unreadable or CFF-outline font is simply skipped
            continue
        fonts.append((name, str(path), frozenset(font.face.charToGlyph)))
    return tuple(fonts)


def font_runs(text: str) -> list[tuple[tuple[str, str] | None, str]]:
    """Split text into runs of (fallback font name and path, or None for Latin)."""

    runs: list[tuple[tuple[str, str] | None, str]] = []
    for char in text:
        font = None
        try:
            char.encode("cp1252")
        except UnicodeEncodeError:
            font = next(
                (
                    (name, path)
                    for name, path, covered in _unicode_fonts()
                    if ord(char) in covered
                ),
                None,
            )
        if runs and runs[-1][0] == font:
            runs[-1] = (font, runs[-1][1] + char)
        else:
            runs.append((font, char))
    return runs


def _pdf_markup(text: str) -> str:
    return "".join(
        html.escape(run) if font is None else f'<font name="{font[0]}">{html.escape(run)}</font>'
        for font, run in font_runs(text)
    )


def render_pdf(markdown: str, title: str) -> bytes:
    try:
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_CENTER
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import inch
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
    except ImportError as exc:  # pragma: no cover - covered by installation requirements
        raise ArtifactExportError(
            "PDF export support is unavailable. Run setup.bat to install reportlab."
        ) from exc

    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=0.72 * inch,
        leftMargin=0.72 * inch,
        topMargin=0.7 * inch,
        bottomMargin=0.7 * inch,
        title=title,
        author="Memory Palace",
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "MemoryPalaceTitle",
        parent=styles["Title"],
        alignment=TA_CENTER,
        textColor=colors.HexColor("#5b3828"),
        spaceAfter=8,
    )
    subtitle_style = ParagraphStyle(
        "MemoryPalaceSubtitle",
        parent=styles["BodyText"],
        alignment=TA_CENTER,
        textColor=colors.HexColor("#806e5e"),
        fontSize=8.5,
        spaceAfter=18,
    )
    body_style = ParagraphStyle(
        "MemoryPalaceBody",
        parent=styles["BodyText"],
        fontSize=10.1,
        leading=14.2,
        textColor=colors.HexColor("#3f2f24"),
        spaceAfter=7,
    )
    bullet_style = ParagraphStyle(
        "MemoryPalaceBullet",
        parent=body_style,
        leftIndent=14,
        firstLineIndent=-8,
    )
    story = [
        Paragraph(_pdf_markup(title), title_style),
        Paragraph("Memory Palace · source-grounded study artifact", subtitle_style),
    ]
    for block in parse_markdown(markdown):
        safe = _pdf_markup(block.text)
        if block.kind == "heading":
            level = min(max(block.level, 1), 3)
            style = styles[f"Heading{level}"]
            story.extend([Spacer(1, 5), Paragraph(safe, style)])
        elif block.kind == "bullet":
            story.append(Paragraph(f"•&nbsp;&nbsp;{safe}", bullet_style))
        else:
            story.append(Paragraph(safe, body_style))
    document.build(story)
    return buffer.getvalue()


def _add_presentation_slide(prs, title: str, items: list[MarkdownBlock], subtitle: str) -> None:
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_AUTO_SHAPE_TYPE
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches, Pt

    slide = prs.slides.add_slide(prs.slide_layouts[6])
    background = slide.background.fill
    background.solid()
    background.fore_color.rgb = RGBColor(248, 241, 232)

    accent = slide.shapes.add_shape(
        MSO_AUTO_SHAPE_TYPE.RECTANGLE, 0, 0, Inches(13.333), Inches(0.16)
    )
    accent.fill.solid()
    accent.fill.fore_color.rgb = RGBColor(143, 100, 72)
    accent.line.fill.background()

    title_box = slide.shapes.add_textbox(Inches(0.7), Inches(0.52), Inches(11.9), Inches(0.7))
    title_frame = title_box.text_frame
    title_frame.clear()
    title_paragraph = title_frame.paragraphs[0]
    title_paragraph.text = title
    title_paragraph.font.name = "Georgia"
    title_paragraph.font.size = Pt(27)
    title_paragraph.font.bold = True
    title_paragraph.font.color.rgb = RGBColor(76, 49, 35)

    label = slide.shapes.add_textbox(Inches(0.72), Inches(1.22), Inches(11.8), Inches(0.3))
    label_frame = label.text_frame
    label_frame.clear()
    label_paragraph = label_frame.paragraphs[0]
    label_paragraph.text = subtitle.upper()
    label_paragraph.font.name = "Aptos"
    label_paragraph.font.size = Pt(9)
    label_paragraph.font.bold = True
    label_paragraph.font.color.rgb = RGBColor(143, 100, 72)

    body = slide.shapes.add_textbox(Inches(0.85), Inches(1.72), Inches(11.55), Inches(4.85))
    body_frame = body.text_frame
    body_frame.clear()
    body_frame.word_wrap = True
    body_frame.margin_left = Inches(0.08)
    body_frame.margin_right = Inches(0.08)
    body_frame.margin_top = Inches(0.04)
    for index, block in enumerate(items):
        paragraph = body_frame.paragraphs[0] if index == 0 else body_frame.add_paragraph()
        paragraph.text = block.text
        paragraph.font.name = "Aptos"
        paragraph.font.size = Pt(18 if block.kind == "bullet" else 16)
        paragraph.font.color.rgb = RGBColor(77, 59, 48)
        paragraph.space_after = Pt(12)
        if block.kind == "bullet":
            paragraph.level = 0
            paragraph.text = f"•  {block.text}"
        paragraph.alignment = PP_ALIGN.LEFT

    footer = slide.shapes.add_textbox(Inches(0.72), Inches(7.04), Inches(11.8), Inches(0.22))
    footer_frame = footer.text_frame
    footer_frame.clear()
    footer_paragraph = footer_frame.paragraphs[0]
    footer_paragraph.text = "Memory Palace · traceable learning artifact"
    footer_paragraph.font.name = "Aptos"
    footer_paragraph.font.size = Pt(8)
    footer_paragraph.font.color.rgb = RGBColor(128, 110, 94)


def render_pptx(markdown: str, title: str) -> bytes:
    try:
        from pptx import Presentation
        from pptx.dml.color import RGBColor
        from pptx.util import Inches, Pt
    except ImportError as exc:  # pragma: no cover - covered by installation requirements
        raise ArtifactExportError(
            "PowerPoint export support is unavailable. Run setup.bat to install python-pptx."
        ) from exc

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    blocks = parse_markdown(markdown)
    cover_text = title
    if len(blocks) > 1 and blocks[0].kind == "heading":
        # The document's own heading, such as the room name, belongs on the cover.
        cover_text = blocks[0].text
        if blocks[1].kind == "heading":
            blocks = blocks[1:]

    cover = prs.slides.add_slide(prs.slide_layouts[6])
    fill = cover.background.fill
    fill.solid()
    fill.fore_color.rgb = RGBColor(91, 56, 40)
    cover_title = cover.shapes.add_textbox(Inches(0.9), Inches(2.2), Inches(11.5), Inches(1.3))
    cover_frame = cover_title.text_frame
    cover_frame.clear()
    cover_frame.word_wrap = True
    paragraph = cover_frame.paragraphs[0]
    paragraph.text = cover_text
    paragraph.font.name = "Georgia"
    paragraph.font.size = Pt(38)
    paragraph.font.bold = True
    paragraph.font.color.rgb = RGBColor(255, 247, 236)
    sub = cover.shapes.add_textbox(Inches(0.95), Inches(3.65), Inches(9.2), Inches(0.5))
    sub_frame = sub.text_frame
    sub_frame.clear()
    sub_paragraph = sub_frame.paragraphs[0]
    sub_paragraph.text = "Memory Palace · source-grounded study artifact"
    sub_paragraph.font.name = "Aptos"
    sub_paragraph.font.size = Pt(16)
    sub_paragraph.font.color.rgb = RGBColor(220, 190, 158)

    current_title = title
    current_items: list[MarkdownBlock] = []
    for block in blocks:
        if block.kind == "heading" and current_items:
            _add_presentation_slide(prs, current_title, current_items, title)
            current_title = block.text
            current_items = []
        elif block.kind == "heading":
            current_title = block.text
        else:
            # Keep text comfortably readable on a slide.
            if (
                len(current_items) >= 5
                or sum(len(item.text) for item in current_items) + len(block.text) > 750
            ):
                _add_presentation_slide(prs, current_title, current_items, title)
                current_items = []
            current_items.append(block)
    if current_items:
        _add_presentation_slide(prs, current_title, current_items, title)
    elif len(prs.slides) == 1:
        _add_presentation_slide(
            prs, title, [MarkdownBlock("paragraph", "No content was available.")], title
        )

    buffer = io.BytesIO()
    prs.save(buffer)
    return buffer.getvalue()


def render_artifact(
    markdown: str, artifact_type: str, export_format: ArtifactExportFormat
) -> ArtifactExport:
    if export_format not in _FORMAT_DETAILS:
        raise ArtifactExportError(f"Unsupported artifact export format: {export_format}")
    title = artifact_title(artifact_type)
    extension, media_type = _FORMAT_DETAILS[export_format]
    if export_format == "md":
        payload = markdown.strip().encode("utf-8") + b"\n"
    elif export_format == "txt":
        payload = render_plain_text(markdown).encode("utf-8")
    elif export_format == "pdf":
        payload = render_pdf(markdown, title)
    elif export_format == "docx":
        payload = render_docx(markdown, title)
    else:
        payload = render_pptx(markdown, title)
    return ArtifactExport(payload=payload, extension=extension, media_type=media_type)
