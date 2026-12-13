"""Deterministic detection of advertised offers in page text.

An offer is emitted only when the text explicitly advertises one (keywords such
as "happy hour", "student discount", "lunch special", "BOGO", "% off"). Regular
menu items are never promoted to offers. Validity: an offer is ACTIVE only
when an explicit date window containing the observation date is present;
EXPIRED when the window has passed; otherwise UNVERIFIED with a
re-verification interval.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from acquisition.contract import OfferRecord, OfferStatus, OfferType
from acquisition.extract.base import stable_id
from acquisition.extract.prices import find_prices

PATTERNS: list[tuple[OfferType, re.Pattern]] = [
    (OfferType.STUDENT_DISCOUNT, re.compile(r"\bstudent (discount|special|deal|pricing|meal)s?\b|\b(with|show)( a| your)? (valid )?(student|cal|uc ?berkeley|school) id\b|\bstudents? (get|receive|save)\b|\b\d{1,2}\s?% off for students\b|\bclipper\b.{0,20}\bstudent", re.I)),
    (OfferType.HAPPY_HOUR, re.compile(r"\bhappy[\s-]?hour\b", re.I)),
    (OfferType.LUNCH_SPECIAL, re.compile(r"\blunch (special|combo|deal|menu special)s?\b", re.I)),
    (OfferType.LATE_NIGHT, re.compile(r"\blate[\s-]?night (special|deal|happy hour)s?\b", re.I)),
    (OfferType.BOGO, re.compile(r"\bbogo\b|\bbuy (one|1),? get (one|1)\b|\b2 for 1\b|\btwo for one\b", re.I)),
    (OfferType.DAILY_SPECIAL, re.compile(r"\b(daily|weekly) specials?\b|\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)s? special\b|\btaco tuesday\b|\bwing wednesday\b", re.I)),
    (OfferType.COMBO, re.compile(r"\b(combo|meal) (deal|special)s?\b|\bmeal deal\b", re.I)),
    (OfferType.LOYALTY, re.compile(r"\b(loyalty|rewards) (program|card|club)\b|\bpunch card\b|\bstamp card\b", re.I)),
    (OfferType.COUPON, re.compile(r"\bcoupon\b|\bpromo code\b|\bdiscount code\b", re.I)),
    (OfferType.PERCENT_OFF, re.compile(r"\b\d{1,2}\s?% off\b", re.I)),
]

DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
DAY_RE = re.compile(r"\b(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)(day|s|nesday|rsday|urday)?\b\.?", re.I)
DAY_RANGE_RE = re.compile(
    r"\b(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)[a-z]*\.?\s*(?:-|–|—|to|thru|through)\s*(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)[a-z]*\b", re.I)
TIME_RANGE_RE = re.compile(
    r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?\s*(?:-|–|—|to|until|til)\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.|close)\b", re.I)
PERCENT_RE = re.compile(r"\b(\d{1,2})\s?% off\b", re.I)
AMOUNT_OFF_RE = re.compile(r"\$(\d{1,2}(?:\.\d{2})?) off\b", re.I)
DATE_RE = re.compile(
    r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(20\d{2}))?", re.I)
FOOD_WORDS = re.compile(r"\b(food|bites?|appetizers?|apps|snacks?|wings?|fries|tacos?|sliders?|pizza|burgers?|"
                        r"oysters?|plates?|menu items?|small plates|nachos|dumplings?|sandwich|bowl|meal)\b", re.I)
DRINK_ONLY_WORDS = re.compile(r"\b(beer|beers|wine|wines|cocktails?|drinks?|pints?|well drinks|draft|sake|soju|margaritas?)\b", re.I)
JUNK_RE = re.compile(
    r"^\s*[\"“”']|\b(enter promo code|promo code$|coupon code:?$|coupon code \(optional\)|sign in to|log in to|"
    r"discount code, and more|serum|\d+\s?ml\b|gallon|fuel|shipping|subscriptions?|merch|newsletter sign|"
    r"visited here|we went|i ordered|i had|ordered beer|review)\b",
    re.I,
)
NON_STUDENT_ELIGIBILITY_RE = re.compile(r"(\b55\+|\bseniors?\b|\bage \d{2}\+|\bmilitary\b|\bveterans?\b|\bteachers?\b|"
                                        r"\bfirst responders?\b|\bhealthcare workers?\b)", re.I)
REQUIRED_PURCHASE_RE = re.compile(r"\b(?:orders?|purchases?)\s+(?:of\s+)?(?:over\s+)?\$\d+(?:\.\d{2})?\+?|"
                                  r"\$\d+(?:\.\d{2})?\+?\s+(?:or more|orders?|purchases?|minimum)|"
                                  r"\bwith (?:every|each|any|the purchase of) [a-z -]{3,30}", re.I)
DOLLAR_PRICE_RE = re.compile(r"\$\s?(\d{1,3}(?:\.\d{2})?)")
NEGATIVE_RE = re.compile(r"\b(no longer|discontinued|ended|cancel+ed|not (available|offered)|suspended)\b", re.I)

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def _norm_day(token: str) -> str:
    return {"mon": "Mon", "tue": "Tue", "wed": "Wed", "thu": "Thu", "fri": "Fri", "sat": "Sat", "sun": "Sun"}[token.lower()[:3]]


def parse_days(text: str) -> list[str]:
    days: list[str] = []
    for match in DAY_RANGE_RE.finditer(text):
        start, end = DAY_NAMES.index(_norm_day(match.group(1))), DAY_NAMES.index(_norm_day(match.group(2)))
        span = range(start, end + 1) if start <= end else list(range(start, 7)) + list(range(0, end + 1))
        days.extend(DAY_NAMES[i] for i in span)
    if re.search(r"\bweekends?\b", text, re.I) and not days:
        days = ["Sat", "Sun"]
    if re.search(r"\b(daily|every ?day|7 days)\b", text, re.I) and not days:
        days = list(DAY_NAMES)
    if not days:
        if re.search(r"\bweekdays\b", text, re.I):
            days = DAY_NAMES[:5]
        for match in DAY_RE.finditer(text):
            day = _norm_day(match.group(1))
            if day not in days:
                days.append(day)
    return sorted(set(days), key=DAY_NAMES.index)


def _to_24h(hour: str, minute: Optional[str], meridiem: Optional[str], default_pm: bool) -> Optional[str]:
    h = int(hour)
    if h > 24:
        return None
    m = int(minute or 0)
    mer = (meridiem or "").lower().replace(".", "")
    if mer == "pm" and h < 12:
        h += 12
    elif mer == "am" and h == 12:
        h = 0
    elif not mer and default_pm and h < 12:
        h += 12
    return f"{h:02d}:{m:02d}"


TO_CLOSE_RE = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\s*(?:-|–|—|to|until|til)\s*close\b", re.I)


def parse_time_range(text: str) -> tuple[Optional[str], Optional[str]]:
    match = TIME_RANGE_RE.search(text)
    if not match:
        close = TO_CLOSE_RE.search(text)
        if close:
            return _to_24h(close.group(1), close.group(2), close.group(3), default_pm=False), "close"
        return None, None
    h1, m1, mer1, h2, m2, mer2 = match.groups()
    end_mer = mer2 if mer2 and mer2.lower() != "close" else None
    start_mer = mer1 or end_mer
    start = _to_24h(h1, m1, start_mer, default_pm=False)
    end = "close" if mer2 and mer2.lower() == "close" else _to_24h(h2, m2, end_mer, default_pm=False)
    return start, end


def parse_dates(text: str, today: date) -> list[date]:
    dates = []
    for match in DATE_RE.finditer(text):
        month = MONTHS.get(match.group(1).lower()[:3])
        day = int(match.group(2))
        year = int(match.group(3)) if match.group(3) else today.year
        try:
            dates.append(date(year, month, day))
        except (TypeError, ValueError):
            continue
    return dates


def _context(lines: list[str], index: int, after: int = 3) -> str:
    """The offer line plus following detail lines, stopping at the next offer line."""
    parts = [lines[index]]
    for nxt in lines[index + 1: index + 1 + after]:
        if any(p.search(nxt) for _, p in PATTERNS) or len(nxt) > 300:
            break
        parts.append(nxt)
    return " ".join(parts)


def detect_offers(lines: list[str], *, restaurant_id: str, source_url: str, source_id: Optional[str],
                  observed_at: datetime, method: str = "offer_text") -> list[OfferRecord]:
    offers: dict[str, OfferRecord] = {}
    today = observed_at.date()
    for i, line in enumerate(lines):
        for offer_type, pattern in PATTERNS:
            if not pattern.search(line):
                continue
            if len(line) > 600:
                continue
            context = _context(lines, i)
            if NEGATIVE_RE.search(context) or JUNK_RE.search(line) or NON_STUDENT_ELIGIBILITY_RE.search(context):
                continue
            if offer_type in (OfferType.COUPON, OfferType.PERCENT_OFF) and not re.search(
                    r"\d\s?%|\$\s?\d|\bfree\b|\bbogo\b", context, re.I):
                continue
            evidence = context[:600]
            title = line.strip()[:120]
            # Details come from the offer line and at most one following line; wider context is evidence only.
            detail = _context(lines, i, after=1)
            # "Wed. Dec. 2 - Thurs. Dec. 31" is a date range, not recurring weekdays.
            days = parse_days(re.sub(r"\b(mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?\s+(?=(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d)",
                                     " ", detail, flags=re.I))
            start_time, end_time = parse_time_range(detail)
            percent = PERCENT_RE.search(detail)
            amount = AMOUNT_OFF_RE.search(detail)
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            dollar = DOLLAR_PRICE_RE.search(line) or (DOLLAR_PRICE_RE.fullmatch(nxt.strip()) if nxt else None)
            prices = [(Decimal(dollar.group(1)).quantize(Decimal("0.01")), 0, 0)] if dollar else []
            percent = PERCENT_RE.search(line) or percent
            required = REQUIRED_PURCHASE_RE.search(detail)
            dates = parse_dates(detail, today)
            status = OfferStatus.UNVERIFIED
            start_date = end_date = None
            if dates:
                end_date = max(dates)
                start_date = min(dates) if len(dates) > 1 else None
                if end_date < today:
                    status = OfferStatus.EXPIRED
                elif start_date and start_date > today:
                    status = OfferStatus.UPCOMING
                elif start_date and start_date <= today <= end_date:
                    status = OfferStatus.ACTIVE
            applies_to_food: Optional[bool] = None
            if offer_type == OfferType.HAPPY_HOUR:
                applies_to_food = bool(FOOD_WORDS.search(context)) or (False if DRINK_ONLY_WORDS.search(context) else None)
            key = stable_id(restaurant_id, offer_type.value, title.lower())
            if key in offers:
                continue
            offers[key] = OfferRecord(
                id=key,
                restaurant_id=restaurant_id,
                offer_type=offer_type,
                title=title,
                description=context[:400] if context != title else None,
                promo_price=prices[0][0] if prices and offer_type not in (OfferType.PERCENT_OFF,) and not required else None,
                discount_percent=Decimal(percent.group(1)) if percent else None,
                discount_amount=Decimal(amount.group(1)) if amount else None,
                required_purchase=required.group(0) if required else None,
                days=days,
                start_time=start_time,
                end_time=end_time,
                start_date=start_date,
                end_date=end_date,
                requires_student_id=True if re.search(r"\bstudent id|cal id|\bid\b", context, re.I) and offer_type == OfferType.STUDENT_DISCOUNT else None,
                requires_coupon=True if offer_type == OfferType.COUPON else None,
                dine_in_only=True if re.search(r"dine[\s-]in only|in[\s-]house only|bar only", context, re.I) else None,
                eligibility="students" if offer_type == OfferType.STUDENT_DISCOUNT else None,
                applies_to_food=applies_to_food,
                source_id=source_id,
                source_url=source_url,
                evidence=evidence,
                observed_at=observed_at,
                status=status,
                reverify_after_days=7 if status == OfferStatus.UNVERIFIED else 14,
                extraction_method=method,
            )
            break  # one offer type per line (first, most specific match wins)
    return list(offers.values())


def _informativeness(offer: OfferRecord) -> int:
    return (3 * bool(offer.start_time) + 2 * bool(offer.days) + 2 * bool(offer.promo_price or offer.discount_percent
            or offer.discount_amount) + 3 * bool(offer.end_date) + (1 if len(offer.title) < 60 else 0))


def consolidate(offers: list[OfferRecord]) -> list[OfferRecord]:
    """One best record per (restaurant, offer type), plus distinct priced specials (e.g. named lunch specials)."""
    groups: dict[tuple[str, str], list[OfferRecord]] = {}
    for offer in offers:
        groups.setdefault((offer.restaurant_id, offer.offer_type.value), []).append(offer)
    out: list[OfferRecord] = []
    for group in groups.values():
        group.sort(key=_informativeness, reverse=True)
        best = group[0]
        out.append(best)
        seen_prices = {best.promo_price}
        for other in group[1:]:
            if other.promo_price and other.promo_price not in seen_prices and len(other.title) < 80:
                out.append(other)
                seen_prices.add(other.promo_price)
    return out
