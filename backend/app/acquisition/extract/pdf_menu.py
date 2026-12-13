"""PDF and image menu extraction.

PDF text is extracted with pypdf (pure Python, free). Image menus and
image-only PDFs need OCR; OCR runs only when pytesseract and the tesseract
binary are installed locally. Otherwise the source is marked as requiring OCR
and left for manual import. No paid services are called.
"""

from __future__ import annotations

import io
import re
import shutil

from acquisition.extract.base import ExtractionOutcome
from acquisition.extract.text_menu import parse_lines


def _pdf_text_lines(data: bytes, max_pages: int = 20) -> list[str]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    lines: list[str] = []
    for page in reader.pages[:max_pages]:
        try:
            text = page.extract_text(extraction_mode="layout") or ""
        except TypeError:  # older pypdf without layout mode
            text = page.extract_text() or ""
        except Exception:  # noqa: BLE001 - damaged page
            continue
        for line in text.splitlines():
            # Layout mode keeps columns separated by long runs of spaces; split them
            # so "Item A   9.50      Item B   11.00" becomes two lines.
            parts = [p for p in re.split(r"\s{6,}", line) if p.strip()]
            lines.extend(_rejoin_columns(parts))
    return lines


def _rejoin_columns(parts: list[str]) -> list[str]:
    """Join a column that is only a price back onto the preceding fragment."""
    out: list[str] = []
    for part in parts:
        part = part.strip()
        if out and re.fullmatch(r"\$?\s?\d{1,3}(?:\.\d{2})?", part) and not re.search(r"\d\s*$", out[-1]):
            out[-1] = f"{out[-1]} {part}"
        else:
            out.append(part)
    return out


def ocr_available() -> bool:
    try:
        import pytesseract  # noqa: F401
    except ImportError:
        return False
    return shutil.which("tesseract") is not None


def extract_pdf(data: bytes) -> ExtractionOutcome:
    try:
        lines = _pdf_text_lines(data)
    except Exception as exc:  # noqa: BLE001 - malformed PDF
        return ExtractionOutcome([], "pdf_text", [f"pdf parse error: {type(exc).__name__}"])
    if len(" ".join(lines)) < 80:
        note = "image-only PDF; OCR required" + ("" if ocr_available() else " (tesseract not installed)")
        return ExtractionOutcome([], "pdf_text", [note], js_required=False)
    items = parse_lines(lines, method="pdf_text")
    return ExtractionOutcome(items, "pdf_text", [] if items else ["pdf text had no parsable prices"])


def extract_image(data: bytes) -> ExtractionOutcome:
    if not ocr_available():
        return ExtractionOutcome([], "ocr", ["OCR unavailable: install tesseract + pytesseract to enable"])
    import pytesseract
    from PIL import Image

    try:
        text = pytesseract.image_to_string(Image.open(io.BytesIO(data)))
    except Exception as exc:  # noqa: BLE001
        return ExtractionOutcome([], "ocr", [f"ocr failed: {type(exc).__name__}"])
    items = parse_lines(text.splitlines(), method="ocr")
    for item in items:
        item.confidence = min(item.confidence, 0.6)  # OCR output needs review
    return ExtractionOutcome(items, "ocr", [] if items else ["ocr produced no parsable prices"])
