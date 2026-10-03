"""
CareerCompass local OCR fallback module.

Uses PyMuPDF to render scanned/image PDF pages into images and pytesseract
to extract text locally without consuming external cloud API quotas.
Degrades gracefully when Tesseract is not installed or raises an error.
"""

from __future__ import annotations

import io
import os
import shutil
import logging
from typing import Any

import fitz

logger = logging.getLogger("careercompass.ocr")

try:
    import pytesseract
    from PIL import Image
    PYTESSERACT_AVAILABLE = True
except ImportError:
    PYTESSERACT_AVAILABLE = False
    pytesseract = None
    Image = None


_COMMON_TESSERACT_PATHS = [
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    r"C:\Users\Public\Tesseract-OCR\tesseract.exe",
    "/usr/bin/tesseract",
    "/usr/local/bin/tesseract",
    "/opt/homebrew/bin/tesseract",
]


def _resolve_tesseract_binary() -> bool:
    """Attempt to locate the tesseract executable if not directly in PATH."""
    if not PYTESSERACT_AVAILABLE:
        return False

    # 1. Check if already configured or working
    try:
        pytesseract.get_tesseract_version()
        return True
    except Exception:
        pass

    # 2. Check system PATH
    in_path = shutil.which("tesseract")
    if in_path:
        pytesseract.pytesseract.tesseract_cmd = in_path
        try:
            pytesseract.get_tesseract_version()
            return True
        except Exception:
            pass

    # 3. Check common installation directories
    for path in _COMMON_TESSERACT_PATHS:
        if os.path.isfile(path):
            pytesseract.pytesseract.tesseract_cmd = path
            try:
                pytesseract.get_tesseract_version()
                return True
            except Exception:
                pass

    return False


def is_ocr_available() -> bool:
    """Return whether Tesseract OCR is available on this system."""
    if not PYTESSERACT_AVAILABLE:
        return False
    try:
        return _resolve_tesseract_binary()
    except Exception:
        return False


def extract_text_with_ocr(
    pdf_bytes: bytes,
    max_pages: int = 5,
    dpi: int = 150
) -> tuple[str, dict[str, Any]]:
    """
    Extract text from image/scanned PDF bytes using local OCR.

    Returns:
        (extracted_text: str, metadata: dict)
    """
    base_meta = {
        "method": "ocr",
        "pages_processed": 0,
        "characters_extracted": 0,
        "ocr_available": False,
        "success": False,
        "error": None,
    }

    if not is_ocr_available():
        base_meta["error"] = "Tesseract OCR engine is not installed or available on this system."
        return "", base_meta

    base_meta["ocr_available"] = True

    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        base_meta["error"] = f"Could not read PDF for OCR: {exc}"
        return "", base_meta

    pages_processed = 0
    extracted_page_texts: list[str] = []

    try:
        pages_to_process = min(doc.page_count, max_pages)
        for page_idx in range(pages_to_process):
            page = doc.load_page(page_idx)
            pix = page.get_pixmap(dpi=dpi)
            img_bytes = pix.tobytes("png")
            pix = None  # release memory

            img = Image.open(io.BytesIO(img_bytes))
            text = pytesseract.image_to_string(img) or ""
            img.close()
            img = None

            stripped = text.strip()
            if stripped:
                extracted_page_texts.append(stripped)
            pages_processed += 1
    except Exception as exc:
        logger.warning("OCR processing interrupted on page %d: %s", pages_processed, exc)
        base_meta["error"] = f"OCR processing failed: {exc}"
    finally:
        try:
            doc.close()
        except Exception:
            pass

    full_text = "\n\n".join(extracted_page_texts).strip()
    base_meta["pages_processed"] = pages_processed
    base_meta["characters_extracted"] = len(full_text)

    if full_text:
        base_meta["success"] = True
        base_meta["error"] = None
    else:
        base_meta["success"] = False
        if not base_meta["error"]:
            base_meta["error"] = "No extractable text found by OCR."

    return full_text, base_meta
