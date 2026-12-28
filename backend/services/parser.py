"""Document parsers for PDF, DOCX, Markdown, and plain text files."""

from __future__ import annotations

import logging
import re
from pathlib import Path

import fitz
from docx import Document
from docx.table import Table

from services.ocr import OCRError, ocr_pdf_page

logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".md", ".markdown", ".txt"}
OCR_TEXT_THRESHOLD = 50
# Roughly one printed page of prose. Page-less formats are split on this budget so
# their citations point at a findable span instead of collapsing onto page 1.
PAGE_CHAR_TARGET = 2_800
# Where an oversized paragraph may be cut, most preferred first.
BREAK_PATTERNS = (re.compile(r"\n"), re.compile(r"[.!?](?=\s)|[。！？।]"), re.compile(r"\s"))


class UnsupportedDocumentError(ValueError):
    pass


def parse_document(file_path: str | Path, *, source_name: str | None = None) -> list[dict]:
    """Parse a supported document into source units.

    The returned shape is stable across formats:
    ``{source_file, page_num, raw_text, doc_type}``.
    PDF page numbers are one-based. Formats without intrinsic pages are split into
    equivalent citable pages on paragraph boundaries, so every chunk keeps a page
    number that resolves to a real span of the source.
    ``source_name`` keeps the user-facing filename when the upload is stored
    under an internal path.
    """

    path = Path(file_path)
    display_name = source_name or path.name
    if not path.is_file():
        raise FileNotFoundError(f"Document does not exist: {path}")

    extension = path.suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise UnsupportedDocumentError(
            f"Unsupported document type '{extension}'. "
            f"Supported types: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )

    if extension == ".pdf":
        return _parse_pdf(path, source_name=display_name)
    if extension == ".docx":
        return _parse_docx(path, source_name=display_name)
    return _parse_text(
        path,
        source_name=display_name,
        doc_type="markdown" if extension in {".md", ".markdown"} else "text",
    )


def _parse_pdf(path: Path, *, source_name: str | None = None) -> list[dict]:
    units: list[dict] = []
    document = fitz.open(path)
    ocr_failures = 0
    first_ocr_error: OCRError | None = None
    try:
        for page_index, page in enumerate(document):
            extracted_text = page.get_text("text") or ""
            if len(extracted_text.strip()) < OCR_TEXT_THRESHOLD:
                # OCR is a best-effort enrichment for scanned or blank pages, and
                # Tesseract is an optional external dependency. One unreadable page
                # must not discard the text already extracted from every other page.
                try:
                    extracted_text = ocr_pdf_page(page) or extracted_text
                except OCRError as exc:
                    ocr_failures += 1
                    first_ocr_error = first_ocr_error or exc
                    if ocr_failures == 1:
                        logger.warning(
                            "pdf_ocr_page_skipped filename=%s page=%s reason=%s",
                            source_name or path.name,
                            page_index + 1,
                            exc,
                        )

            units.append(
                {
                    "source_file": source_name or path.name,
                    "page_num": page_index + 1,
                    "raw_text": extracted_text.strip(),
                    "doc_type": "pdf",
                }
            )
    finally:
        document.close()
    # With nothing readable at all, the OCR failure is the cause the user needs to see.
    if first_ocr_error and not any(unit["raw_text"] for unit in units):
        raise first_ocr_error
    if ocr_failures:
        logger.warning(
            "pdf_ocr_incomplete filename=%s failed_pages=%s total_pages=%s",
            source_name or path.name,
            ocr_failures,
            len(units),
        )
    return units


def _parse_docx(path: Path, *, source_name: str | None = None) -> list[dict]:
    document = Document(path)
    blocks: list[str] = []

    # Document order keeps each table beside the heading and prose that explain it.
    for item in document.iter_inner_content():
        if isinstance(item, Table):
            # Tables carry a large share of the substance in reports and specifications.
            # Reading only paragraphs drops them silently, so the answer looks grounded
            # while the cited page never contained the number the user asked about.
            rows = [
                " | ".join(cell.text.strip() for cell in row.cells)
                for row in item.rows
                if any(cell.text.strip() for cell in row.cells)
            ]
            if rows:
                blocks.append("\n".join(rows))
            continue

        text = item.text.strip()
        if not text:
            continue

        style_name = item.style.name if item.style is not None else ""
        if style_name.lower().startswith("heading"):
            # Preserve document structure for the sentence splitter and retriever.
            try:
                level = max(1, min(6, int(style_name.split()[-1])))
            except (ValueError, IndexError):
                level = 2
            blocks.append(f"{'#' * level} {text}")
        else:
            blocks.append(text)

    return _paginate(
        "\n\n".join(blocks),
        source_file=source_name or path.name,
        doc_type="docx",
    )


def _parse_text(path: Path, *, source_name: str | None = None, doc_type: str) -> list[dict]:
    return _paginate(
        _decode_text(path.read_bytes()),
        source_file=source_name or path.name,
        doc_type=doc_type,
    )


def _decode_text(data: bytes) -> str:
    """Decode UTF-16 (by BOM), UTF-8, or Windows-1252, with universal newlines."""

    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16", errors="replace")
    else:
        text = data.decode("utf-8-sig", errors="replace")
        # Valid non-ASCII characters mean UTF-8 with a few bad bytes, not Windows-1252.
        if "\ufffd" in text and all(char.isascii() or char == "\ufffd" for char in text):
            text = data.decode("cp1252", errors="replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _split_long(paragraph: str, limit: int) -> list[str]:
    """Cut an oversized paragraph into pieces of at most ``limit`` characters."""

    pieces: list[str] = []
    while len(paragraph) > limit:
        window = paragraph[: limit + 1]
        cut = limit
        for pattern in BREAK_PATTERNS:
            ends = [match.end() for match in pattern.finditer(window) if match.end() <= limit]
            # A break in the first half would leave a needlessly small page.
            if ends and ends[-1] > limit // 2:
                cut = ends[-1]
                break
        pieces.append(paragraph[:cut].rstrip())
        paragraph = paragraph[cut:].lstrip()
    if paragraph:
        pieces.append(paragraph)
    return pieces


def _paginate(
    text: str,
    *,
    source_file: str,
    doc_type: str,
    page_chars: int = PAGE_CHAR_TARGET,
) -> list[dict]:
    """Split a page-less format into stable, citable pages.

    DOCX, Markdown, and plain text have no intrinsic pagination, but a citation
    of "p.1" for a sixty-page document is not provenance. Splitting on paragraph
    boundaries at a fixed character budget gives every chunk a page number that
    points at a locatable span, and is deterministic so the same upload always
    produces the same citations.
    """

    paragraphs = [
        piece
        for block in re.split(r"\n\s*\n", text)
        if block.strip()
        for piece in _split_long(block, page_chars)
    ]
    if not paragraphs:
        return [
            {
                "source_file": source_file,
                "page_num": 1,
                "raw_text": text.strip(),
                "doc_type": doc_type,
            }
        ]

    pages: list[list[str]] = [[]]
    length = 0
    for paragraph in paragraphs:
        if length and length + len(paragraph) > page_chars:
            pages.append([])
            length = 0
        pages[-1].append(paragraph)
        length += len(paragraph)

    return [
        {
            "source_file": source_file,
            "page_num": page_num,
            "raw_text": "\n\n".join(blocks).strip(),
            "doc_type": doc_type,
        }
        for page_num, blocks in enumerate(pages, start=1)
        if any(block.strip() for block in blocks)
    ]
