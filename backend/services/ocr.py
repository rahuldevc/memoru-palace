"""Tesseract OCR fallback for PDF pages."""

from __future__ import annotations

import io

import fitz
import pytesseract
from PIL import Image


class OCRError(RuntimeError):
    """Raised when a page cannot be OCRed."""


def ocr_pdf_page(page: fitz.Page, *, dpi: int = 200, language: str = "eng") -> str:
    """Render one PyMuPDF page and extract text with Tesseract.

    A 200-DPI render is a practical quality/speed compromise for an MVP. The
    caller decides when OCR is needed.
    """

    scale = dpi / 72
    pixmap = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)

    try:
        with Image.open(io.BytesIO(pixmap.tobytes("png"))) as image:
            return pytesseract.image_to_string(image, lang=language).strip()
    except pytesseract.TesseractNotFoundError as exc:
        raise OCRError(
            "Tesseract is not installed or is not on PATH. Install tesseract-ocr."
        ) from exc
    except Exception as exc:
        raise OCRError(f"OCR failed for PDF page {page.number + 1}: {exc}") from exc
