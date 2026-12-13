"""Manual imports: user-provided menu files and promotion posts/screenshots.

This is the permitted path for sources that cannot be automated (Instagram,
Facebook, TikTok, Toast/Square storefronts, bot-protected sites, flyers):
a person registers the public URL and supplies the caption text, a screenshot,
or a menu file. Records are stored with origin=manual and keep the original
URL, publication date and the extracted evidence.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from acquisition.contract import (
    AutomationPolicy,
    DataOrigin,
    ExtractionStatus,
    MenuItemRecord,
    OfferRecord,
    Reliability,
    SourceRecord,
    SourceType,
)
from acquisition.extract.base import ExtractionOutcome, stable_id
from acquisition.extract.html_menu import extract_html, html_lines, soupify
from acquisition.extract.offers import consolidate, detect_offers
from acquisition.extract.pdf_menu import extract_image, extract_pdf, ocr_available
from acquisition.extract.text_menu import parse_lines


def _source(restaurant_id: str, url: str, source_type: SourceType, provider: Optional[str]) -> SourceRecord:
    return SourceRecord(
        id=stable_id(restaurant_id, url), restaurant_id=restaurant_id, url=url, source_type=source_type,
        provider=provider, extraction_method="manual_import", reliability=Reliability.OFFICIAL,
        automation=AutomationPolicy.MANUAL_ONLY, status=ExtractionStatus.SUCCESS,
        restrictions="Manually imported; re-verify by hand.", discovered_from="manual",
    )


def _text_from_file(path: Path) -> tuple[list[str], str]:
    data = path.read_bytes()
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return [], "pdf"
    if suffix in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
        return [], "image"
    text = data.decode("utf-8", errors="replace")
    if suffix in (".html", ".htm"):
        lines, _ = html_lines(soupify(text))
        return lines, "html"
    return text.splitlines(), "text"


def import_menu(restaurant_id: str, path: Path, source_url: str, observed: Optional[datetime] = None
                ) -> tuple[SourceRecord, list[MenuItemRecord], list[str]]:
    from acquisition.pipeline import _to_records

    observed = observed or datetime.now(timezone.utc)
    lines, kind = _text_from_file(path)
    if kind == "pdf":
        outcome = extract_pdf(path.read_bytes())
    elif kind == "image":
        outcome = extract_image(path.read_bytes())
    elif kind == "html":
        outcome = extract_html(path.read_text(encoding="utf-8", errors="replace"))
    else:
        outcome = ExtractionOutcome(parse_lines(lines, method="manual_text"), "manual_text")
    stype = {"pdf": SourceType.PDF_MENU, "image": SourceType.IMAGE_MENU}.get(kind, SourceType.HTML_MENU)
    source = _source(restaurant_id, source_url, stype, None)
    records = _to_records(restaurant_id, source, outcome, observed)
    for record in records:
        record.origin = DataOrigin.MANUAL
        record.extraction_method = f"manual:{record.extraction_method}"
    source.item_count = len(records)
    source.last_success_at = observed if records else None
    if not records:
        source.status = ExtractionStatus.NO_PRICES
    return source, records, outcome.notes


def import_promotion(restaurant_id: str, url: str, *, text: Optional[str] = None, image: Optional[Path] = None,
                     published: Optional[datetime] = None, platform: Optional[str] = None
                     ) -> tuple[SourceRecord, list[OfferRecord], list[str]]:
    notes: list[str] = []
    lines: list[str] = []
    if text:
        lines += [l for l in text.splitlines() if l.strip()]
    if image is not None:
        if ocr_available():
            import pytesseract
            from PIL import Image

            lines += [l for l in pytesseract.image_to_string(Image.open(image)).splitlines() if l.strip()]
        else:
            notes.append("OCR unavailable; paste the flyer text with --text")
    observed = published or datetime.now(timezone.utc)
    source = _source(restaurant_id, url, SourceType.SOCIAL_MEDIA if platform else SourceType.PROMOTION_PAGE, platform)
    offers = consolidate(detect_offers(lines, restaurant_id=restaurant_id, source_url=url, source_id=source.id,
                                       observed_at=observed, method="manual_import"))
    for offer in offers:
        offer.origin = DataOrigin.MANUAL
    if not offers:
        source.status = ExtractionStatus.NO_PRICES
        notes.append("no advertised offer detected in the supplied text")
    return source, offers, notes
