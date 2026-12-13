"""Deterministic line-based menu parser.

Input: an ordered list of text lines (from HTML, PDF or plain text) plus an
optional set of lines known to be headings. Output: RawItems. Handles:

- inline items:       "Chicken Burrito ........ $10.95"
- inline + desc:      "Pad Thai 13.50 rice noodles, egg, peanuts"
- price on own line:  "Pad Thai" / "rice noodles, egg" / "$13.50"
- price-first lines:  "Pad Thai" / "$13.50" / "rice noodles, egg"  (desc attached after)
- size pairs:         "Small $8 / Large $11"

The parser never invents a price: an item is only emitted when a price token
is present in its evidence. Items without prices are dropped.
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Iterable, Optional

from acquisition.extract.base import RawItem
from acquisition.extract.prices import NON_ITEM_RE, SIZE_ONLY_RE, find_prices, price_only, size_prices

LEADER_RE = re.compile(r"\s*(?:\.{2,}|…+|_{2,}|-{2,}|·+)\s*")
WORD_RE = re.compile(r"[A-Za-z]")
BAD_NAME_RE = re.compile(
    r"([(+\-–—/&,]|\b(of|for|or|and|with|extra|add|get|the|a|an|to|at|is|are|each|only|from|by|per|over|under|up)\)?)\s*$"
    r"|^\s*(get|max|save|only|just|starting|from|plus|includes?|available|valid|redeem|limit|up to|over|under)\b"
    r"|\b(licen[cs]e|attribution|creative commons|redeemable|copyright|available for|eligible|minimum order|"
    r"subtotal|free (delivery|shipping))\b",
    re.I,
)

# Rows of a nutrition facts panel ("Sugars (g) | 50") are not priced items.
NUTRIENT_NAME_RE = re.compile(
    r"^(calories|total fat|saturated fat|trans fat|cholesterol|sodium|(total )?carbohydrates?|dietary fiber|fiber|"
    r"(total |added )?sugars?|protein|caffeine|potassium|calcium|iron|vitamin [a-e])"
    r"\s*(\((g|mg|mcg|kcal|cal|%\s*dv)\))?\s*:?\s*$"
    r"|\((g|mg|mcg|%\s*dv)\)\s*$",
    re.I,
)
PERCENT_NAME_RE = re.compile(r"^\s*\d{1,3}\s?%")  # "15% Off" is a promo banner, not an item
QUANTITY_ONLY_RE = re.compile(
    r"^((small|medium|large|regular|half|full)\s*[-–/]?\s*)?(dozen|half[- ]dozen|each|tray|pan|platter)$", re.I)
LEADING_PRICE_RE = re.compile(r"^\$\s?\d{1,3}(?:[.,]\d{1,2})?\s*(/\s*\d*\s*[a-z]+\.?)?\s*", re.I)


def junk_name(name: str) -> bool:
    """Names that can never be a menu item, whatever extraction method produced them."""
    return bool(BAD_NAME_RE.search(name) or NUTRIENT_NAME_RE.search(name) or PERCENT_NAME_RE.match(name)
                or QUANTITY_ONLY_RE.match(name.strip()) or name.lstrip().startswith("$"))


def _clean(line: str) -> str:
    line = line.replace("\xa0", " ").replace("​", "")
    return re.sub(r"\s+", " ", line).strip()


def _looks_like_name(line: str) -> bool:
    if not line or len(line) > 70 or not WORD_RE.search(line):
        return False
    words = line.split()
    if len(words) > 10:
        return False
    if line.endswith((".", "!", "?")) and len(words) > 3:
        return False
    if NON_ITEM_RE.search(line):
        return False
    if re.match(r"^\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}", line):
        return False
    if re.search(r"https?://|www\.|@", line):
        return False
    # Descriptions tend to start lowercase or contain many commas.
    if line[0].islower() or line.count(",") >= 3:
        return False
    return True


def _looks_like_heading(line: str) -> bool:
    if not line or len(line) > 40 or not WORD_RE.search(line) or find_prices(line):
        return False
    letters = [c for c in line if c.isalpha()]
    return bool(letters) and sum(c.isupper() for c in letters) / len(letters) > 0.85 and len(line.split()) <= 5


def _looks_like_description(line: str) -> bool:
    return bool(line) and (line[0].islower() or "," in line or len(line.split()) > 8 or line.startswith("("))


def _emit(name: str, desc: list[str], prices: list[Decimal], section: Optional[str], evidence: list[str],
          confidence: float, sizes: Optional[list[dict]] = None) -> Optional[RawItem]:
    name = LEADER_RE.sub(" ", name).strip(" -–—:|•*")
    name = re.sub(r"\s+", " ", name)
    name = LEADING_PRICE_RE.sub("", name).strip(" -–—:|•*")  # "$20 Tekka Don" -> "Tekka Don"
    if not name or not WORD_RE.search(name) or len(name) > 90 or NON_ITEM_RE.search(name):
        return None
    if not prices or junk_name(name):
        return None
    ordered = sorted(prices)
    return RawItem(
        name=name,
        price=ordered[0],
        price_max=ordered[-1] if ordered[-1] != ordered[0] else None,
        description=" ".join(desc).strip() or None,
        section=section,
        sizes=sizes or [],
        evidence=" | ".join(evidence)[:500],
        confidence=confidence,
    )


def _split_inline(line: str) -> Optional[tuple[str, list[Decimal], str]]:
    """Split "Name .... $12.50 optional description" into parts."""
    prices = find_prices(line)
    if not prices:
        return None
    first_start = prices[0][1]
    name = line[:first_start]
    if not WORD_RE.search(name):
        return None
    # Consecutive prices right after the first (e.g. "9.50 / 12.50") belong together.
    group = [prices[0]]
    for price in prices[1:]:
        between = line[group[-1][2]: price[1]]
        if re.fullmatch(r"[\s/|,\-–—+&a-zA-Z.:]{0,12}", between) and len(re.findall(r"[a-zA-Z]", between)) <= 6:
            group.append(price)
        else:
            break
    rest = line[group[-1][2]:].strip(" -–—|•:")
    return name, [p for p, _, _ in group], rest


PORTION_RE = re.compile(
    r"^\(?\s*(serves\s+\d+(\s*-\s*\d+)?|feeds\s+\d+|\d+\s?(pcs?|pieces?|oz|ounces?|ct|count|lbs?|in(ch)?)\.?|"
    r"(half|whole|full)\s+(order|tray|pan|size))\s*\)?$",
    re.I,
)
CALORIE_RE = re.compile(r"\(?\s*(\d{2,4})\s*(?:-|–|to)?\s*(\d{2,4})?\s*(?:k?cal(?:ories)?)\.?\s*\)?", re.I)
CALORIE_ONLY_RE = re.compile(r"^\(?\s*\d{2,4}\s*(?:(?:-|–|to)\s*\d{2,4})?\s*k?cal(?:ories)?\.?\s*\)?$", re.I)
LABEL_LINES = {
    "price", "sale price", "regular price", "add to cart", "add to order", "add", "order now", "order", "quick view",
    "sold out", "new", "popular", "check", "spicy", "vegan", "vegetarian", "gf", "v", "vg", "df", "gluten free",
    "most popular", "best seller", "featured", "unavailable", "select", "customize", "choose options", "view",
    "chef's choice", "chef's special", "hot", "(v)", "(gf)", "(vg)", "*", "-", "|",
}


def _is_label(line: str) -> bool:
    return line.strip().lower().rstrip(":") in LABEL_LINES


def _heading_is_item(lines: list[str], index: int) -> bool:
    """An HTML heading followed (within 3 lines, before another name) by a price is an item name."""
    for nxt in lines[index + 1: index + 4]:
        nxt = _clean(nxt)
        if not nxt or _is_label(nxt) or PORTION_RE.match(nxt) or CALORIE_ONLY_RE.match(nxt):
            continue
        if price_only(nxt) is not None:
            return True
        if _looks_like_description(nxt):
            continue
        return False
    return False


def parse_lines(lines: Iterable[str], headings: Optional[set[str]] = None, method: str = "text_lines") -> list[RawItem]:
    headings = {_clean(h) for h in (headings or set())}
    lines = [_clean(l) for l in lines]
    lines = [l for l in lines if l]
    items: list[RawItem] = []
    section: Optional[str] = None
    pending_name: Optional[str] = None
    pending_desc: list[str] = []
    pending_evidence: list[str] = []
    pending_portion: Optional[str] = None
    pending_cal: tuple[Optional[int], Optional[int]] = (None, None)
    last_item: Optional[RawItem] = None

    def reset() -> None:
        nonlocal pending_name, pending_desc, pending_evidence, pending_portion, pending_cal
        pending_name, pending_desc, pending_evidence, pending_portion, pending_cal = None, [], [], None, (None, None)

    def finish(item: Optional[RawItem]) -> None:
        nonlocal last_item
        if item is None:
            return
        item.portion = item.portion or pending_portion
        if item.calories is None and pending_cal[0] is not None:
            item.calories, item.calories_max = pending_cal
        items.append(item)
        last_item = item

    for i, line in enumerate(lines):
        if _is_label(line):
            continue

        if PORTION_RE.match(line):
            if pending_name:
                pending_portion = line.strip("() ")
                pending_evidence.append(line)
            elif last_item is not None and last_item.portion is None:
                last_item.portion = line.strip("() ")
            continue

        if CALORIE_ONLY_RE.match(line):
            match = CALORIE_RE.search(line)
            cal = (int(match.group(1)), int(match.group(2)) if match.group(2) else None)
            if pending_name:
                pending_cal = cal
                pending_evidence.append(line)
            elif last_item is not None and last_item.calories is None:
                last_item.calories, last_item.calories_max = cal
                last_item.evidence = (last_item.evidence + " | " + line)[:500]
            continue

        only = price_only(line)
        if only is not None:
            if pending_name:
                finish(_emit(pending_name, pending_desc, only, section, pending_evidence + [line], 0.8))
            reset()
            continue

        is_heading = (line in headings or _looks_like_heading(line)) and not find_prices(line)
        if is_heading and not _heading_is_item(lines, i):
            section = line.title() if line.isupper() else line
            reset()
            last_item = None
            continue

        sizes = size_prices(line)
        inline = _split_inline(line)
        if inline and (_looks_like_name(inline[0].strip(" .-–—:")) or sizes):
            name, prices, rest = inline
            if sizes:
                prices = [Decimal(s["price"]) for s in sizes]
                name = line[: line.lower().find(sizes[0]["label"].lower())] or pending_name or name
            if not name.strip(" .-–—:") and pending_name:
                name = pending_name
            if SIZE_ONLY_RE.match(name.strip(" .-–—:")):
                # "REG $10.00" / "Large (10 whole) $135" belongs to the previous item as a size.
                label = name.strip(" .-–—:")
                if pending_name is not None:
                    item = _emit(pending_name, pending_desc, prices, section, pending_evidence + [line], 0.8,
                                 [{"label": label, "price": str(p)} for p in prices])
                    finish(item)
                    reset()
                    continue
                target = last_item
                if target is not None:
                    for price in prices:
                        target.sizes.append({"label": label, "price": str(price)})
                        target.price_max = max(filter(None, [target.price_max, target.price, price]))
                    target.evidence = (target.evidence + " | " + line)[:500]
                reset()
                continue
            desc = pending_desc if name == pending_name else []
            if rest and not find_prices(rest):
                desc = desc + [rest]
            finish(_emit(name, desc, prices, section, pending_evidence + [line], 0.9 if "$" in line else 0.75, sizes))
            reset()
            continue

        if pending_name is None:
            if last_item is not None and last_item.description is None and _looks_like_description(line):
                last_item.description = line[:400]
                last_item.evidence = (last_item.evidence + " | " + line)[:500]
                continue
            if _looks_like_name(line):
                pending_name = line
                pending_evidence = [line]
                last_item = None
            continue

        # We have a pending name and this is a non-price line.
        if _looks_like_name(line) and not pending_desc and not _looks_like_description(line):
            # Previous "name" had no price; it may have been a subheading.
            if len(line.split()) <= 6:
                pending_name, pending_evidence = line, [line]
                pending_portion, pending_cal = None, (None, None)
                continue
        if _looks_like_description(line) or not _looks_like_name(line):
            pending_desc.append(line)
            pending_evidence.append(line)
            if sum(len(d) for d in pending_desc) > 500:
                reset()
            continue
        reset()
        pending_name, pending_evidence = line, [line]

    for item in items:
        item.method = method
        if item.calories is None and item.description:
            match = CALORIE_RE.search(item.description)
            if match and re.search(r"cal", match.group(0), re.I):
                item.calories = int(match.group(1))
                item.calories_max = int(match.group(2)) if match.group(2) else None
    if sum(1 for l in lines if NUTRIENT_NAME_RE.search(l.split("|")[0].strip())) >= 3:
        # A nutrition panel is on the page: bare numbers are nutrient amounts, keep only $-marked prices.
        items = [item for item in items if "$" in item.evidence]
    return dedupe_items(items)


def dedupe_items(items: list[RawItem]) -> list[RawItem]:
    seen: dict[tuple[str, Optional[str], Decimal], RawItem] = {}
    for item in items:
        if junk_name(item.name):
            continue
        key = (item.name.lower(), (item.section or "").lower(), item.price)
        if key not in seen:
            seen[key] = item
    return list(seen.values())
