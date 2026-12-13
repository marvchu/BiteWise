"""Export acquisition records to the data-infrastructure catalog intake format.

Target: `backend/scripts/catalog.py registration.json snapshot.json` on branch
Marvin/data-infra-verification (docs/CATALOG_CONTRACT.md, adapter contract v1).
One registration + one snapshot per successful source. Registrations are always
exported with permitted=false: enabling polling and choosing trust stay operator
decisions, as that contract requires.

What is NOT exported (by design):
- items without a price, add-ons as meals (they are exported as kind "addon"),
  catering trays, prices above $100 (catalog limit), http:// sources;
- offers without an explicit validity window (the catalog requires absolute
  start/end); recurring happy hours are only expanded to dated occurrences with
  expand_recurring=True and are labelled as schedule-derived;
- events without an end time.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from acquisition.contract import (
    ExtractionStatus,
    FoodCertainty,
    FreeFoodEventRecord,
    MenuItemRecord,
    OfferRecord,
    OfferStatus,
    OfferType,
    RestaurantRecord,
    SourceRecord,
    SourceType,
)
from acquisition.extract.base import stable_id
from acquisition.extract.prices import DRINK_RE, DRINK_SECTION_RE

PACIFIC = ZoneInfo("America/Los_Angeles")
CATALOG_MAX_PRICE = Decimal("100.00")
DAY_INDEX = {d: i for i, d in enumerate(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])}
OFFER_KIND = {
    OfferType.STUDENT_DISCOUNT: "student_discount",
    OfferType.HAPPY_HOUR: "happy_hour",
    OfferType.BOGO: "bogo",
    OfferType.PERCENT_OFF: "percent_off",
    OfferType.LUNCH_SPECIAL: "fixed_price",
    OfferType.DAILY_SPECIAL: "fixed_price",
    OfferType.COMBO: "fixed_price",
    OfferType.LATE_NIGHT: "fixed_price",
    OfferType.FIXED_PRICE: "fixed_price",
}


def _ts(value: datetime) -> int:
    return int(value.timestamp())


def _fact_kind(item: MenuItemRecord) -> str:
    if item.is_addon:
        return "addon"
    if item.is_meal:
        return "meal"
    if DRINK_SECTION_RE.search(item.category or "") or DRINK_RE.search(item.name):
        return "beverage"
    if item.is_meal is False:
        return "side" if (item.price or 0) < Decimal("6") else "snack"
    return "unknown"


def _place(r: RestaurantRecord) -> Optional[dict]:
    if not r.address or r.latitude is None:
        return None
    place = {"name": r.name[:255], "address": r.address[:255], "latitude": float(r.latitude),
             "longitude": float(r.longitude)}
    if r.phone:
        place["phone"] = r.phone[:30]
    if r.website_url:
        place["domain"] = (urlsplit(r.website_url).hostname or "").removeprefix("www.") or None
    if r.neighborhood:
        place["neighborhood"] = r.neighborhood
    if r.cuisine:
        place["cuisine"] = r.cuisine[0][:100]
    return {k: v for k, v in place.items() if v is not None}


def _fact(item: MenuItemRecord, channel: str) -> Optional[dict]:
    if item.price is None or item.is_catering or item.price > CATALOG_MAX_PRICE:
        return None
    fact = {
        "name": item.name[:255],
        "category": (item.category or "Menu")[:100],
        "kind": _fact_kind(item),
        "portion": (item.portion or "")[:255],
        "price": f"{item.price:.2f}",
        "currency": "USD",
        "channel": channel,
        "required_modifiers": [],  # base price as listed; required choices are not priced on source menus
        "complete": True,
    }
    if item.description:
        fact["description"] = item.description[:2000]
    if item.price_max is not None and item.price_max <= CATALOG_MAX_PRICE and item.price_max > item.price:
        fact["price_max"] = f"{item.price_max:.2f}"
    if item.calories is not None and 0 <= item.calories <= 5000:
        fact["calories"] = item.calories
        if item.calories_max is not None and item.calories_max <= 5000:
            fact["calories_max"] = item.calories_max
    return fact


def _restrictions(o: OfferRecord) -> str:
    parts = [p for p in [
        o.eligibility,
        "student ID required" if o.requires_student_id else None,
        f"requires: {o.required_purchase}" if o.required_purchase else None,
        "dine-in only" if o.dine_in_only else None,
        "coupon/promo code required" if o.requires_coupon else None,
        "drinks only (no food)" if o.applies_to_food is False else None,
    ] if p]
    return "; ".join(parts) or "None stated by source"


def _offer_rows(o: OfferRecord, today: date, expand_recurring: bool, horizon_days: int = 7) -> list[dict]:
    kind = OFFER_KIND.get(o.offer_type)
    if kind is None:
        return []
    base = {"title": o.title[:255], "kind": kind, "restrictions": _restrictions(o)[:255]}
    if o.promo_price is not None and o.promo_price <= CATALOG_MAX_PRICE:
        base.update(price=f"{o.promo_price:.2f}", currency="USD")
    rows: list[dict] = []
    if o.status in (OfferStatus.ACTIVE, OfferStatus.UPCOMING) and o.end_date:
        start = datetime.combine(o.start_date or o.observed_at.astimezone(PACIFIC).date(), time(0), PACIFIC)
        end = datetime.combine(o.end_date, time(23, 59), PACIFIC)
        rows.append({**base, "starts": _ts(start), "ends": _ts(end)})
    elif expand_recurring and o.days and o.start_time and o.end_time and o.end_time != "close":
        sh, sm = map(int, o.start_time.split(":"))
        eh, em = map(int, o.end_time.split(":"))
        for offset in range(horizon_days):
            day = today + timedelta(days=offset)
            if day.weekday() not in {DAY_INDEX[d] for d in o.days}:
                continue
            start = datetime.combine(day, time(sh, sm), PACIFIC)
            end = datetime.combine(day, time(eh, em), PACIFIC)
            if end > start:
                rows.append({**base, "restrictions": (base["restrictions"] + "; recurring schedule as posted, "
                                                      "occurrence not individually confirmed")[:255],
                             "starts": _ts(start), "ends": _ts(end)})
    return rows


def export_catalog(data_dir: Path, out_dir: Path, *, expand_recurring: bool = False) -> dict:
    from acquisition.store import read_records

    restaurants = {r.id: r for r in read_records(data_dir / "restaurants.json", RestaurantRecord)}
    sources = read_records(data_dir / "sources.json", SourceRecord)
    items = read_records(data_dir / "menu_items.json", MenuItemRecord)
    offers = read_records(data_dir / "offers.json", OfferRecord)
    events = read_records(data_dir / "free_food_events.json", FreeFoodEventRecord)
    by_source: dict[str, list[MenuItemRecord]] = {}
    for item in items:
        by_source.setdefault(item.source_id, []).append(item)

    out_dir.mkdir(parents=True, exist_ok=True)
    stats = {"menu_sources": 0, "facts": 0, "skipped": {}, "offer_sources": 0, "offer_rows": 0, "event_rows": 0}
    manifest = []

    def skip(reason: str) -> None:
        stats["skipped"][reason] = stats["skipped"].get(reason, 0) + 1

    def write(name: str, registration: dict, snapshot: dict) -> None:
        folder = out_dir / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "registration.json").write_text(json.dumps(registration, indent=1), encoding="utf-8")
        (folder / "snapshot.json").write_text(json.dumps(snapshot, indent=1, ensure_ascii=False), encoding="utf-8")
        manifest.append({"folder": name, "topic": registration["topic"], "url": registration["url"],
                         "rows": len(snapshot.get("menu_items") or snapshot.get("offers") or [])})

    for source in sources:
        if source.status != ExtractionStatus.SUCCESS or source.restaurant_id not in restaurants:
            continue
        restaurant = restaurants[source.restaurant_id]
        place = _place(restaurant)
        if place is None:
            skip("restaurant without street address")
            continue
        if not source.url.startswith("https://"):
            skip("source not https (catalog requires https)")
            continue
        channel = "pickup" if source.source_type == SourceType.ORDERING_PAGE else "unknown"
        facts, evidence = [], []
        for item in sorted(by_source.get(source.id, []), key=lambda i: (i.category or "", i.name)):
            fact = _fact(item, channel)
            if fact is None:
                skip("item over $100, catering, or unpriced")
                continue
            facts.append(fact)
            evidence.append(item.evidence)
        if not facts:
            continue
        observed = max(i.extracted_at for i in by_source[source.id])
        for part in range(0, len(facts), 1000):
            name = f"menu-{source.id}" + (f"-{part // 1000}" if part else "")
            registration = {
                "place": place, "provider": source.provider or "website", "external_id": f"bitewise-acq:{source.id}",
                "url": source.url[:2048],
                "kind": "official_ordering" if source.source_type == SourceType.ORDERING_PAGE else "official_menu",
                "reliability": "official", "topic": "menu", "channel": channel, "permitted": False,
                "interval": max(3600, source.refresh_interval_days * 86400), "adapter": "json",
            }
            snapshot = {"observed": _ts(observed), "restaurant": place["name"], "address": place["address"],
                        "evidence": "\n".join(evidence[part: part + 1000])[:1_500_000],
                        "menu_items": facts[part: part + 1000]}
            write(name, registration, snapshot)
            stats["menu_sources"] += 1
            stats["facts"] += len(facts[part: part + 1000])

    today = datetime.now(PACIFIC).date()
    by_offer_source: dict[str, list[OfferRecord]] = {}
    for offer in offers:
        by_offer_source.setdefault(offer.source_id or offer.source_url, []).append(offer)
    for key, group in by_offer_source.items():
        restaurant = restaurants.get(group[0].restaurant_id)
        place = _place(restaurant) if restaurant else None
        url = group[0].source_url
        if place is None or not url.startswith("https://"):
            continue
        for topic in ("happy_hour", "promotion"):
            rows, evidence = [], []
            for offer in group:
                if (offer.offer_type == OfferType.HAPPY_HOUR) != (topic == "happy_hour"):
                    continue
                new = _offer_rows(offer, today, expand_recurring)
                rows += new
                if new:
                    evidence.append(offer.evidence)
            if not rows:
                continue
            registration = {"place": place, "provider": "website", "external_id": f"bitewise-acq:offer:{topic}:{key}",
                            "url": url[:2048], "kind": "announcement", "reliability": "official", "topic": topic,
                            "channel": "unknown", "permitted": False, "adapter": "json"}
            snapshot = {"observed": _ts(max(o.observed_at for o in group)), "restaurant": place["name"],
                        "address": place["address"], "evidence": "\n".join(evidence), "offers": rows}
            write(f"offers-{topic}-{stable_id(key)}", registration, snapshot)
            stats["offer_sources"] += 1
            stats["offer_rows"] += len(rows)

    event_rows, event_evidence = [], []
    for event in events:
        if event.ends_at is None or event.food_certainty == FoodCertainty.NONE or event.recurring:
            continue
        event_rows.append({
            "title": event.title[:255], "kind": "event", "host": (event.host_name or "Unknown host")[:255],
            "venue": (event.location_name or "See source")[:255],
            "restrictions": "; ".join(filter(None, [
                f"food: {event.food_certainty.value}", event.eligibility, "RSVP required" if event.rsvp_required else None,
                event.source_url])) [:255],
            "starts": _ts(event.starts_at), "ends": _ts(event.ends_at)})
        event_evidence.append(event.evidence)
    if event_rows:
        registration = {"provider": "events.berkeley.edu", "external_id": "bitewise-acq:events.berkeley.edu:free-food",
                        "url": "https://events.berkeley.edu/", "kind": "campus", "reliability": "official",
                        "topic": "event", "channel": "unknown", "permitted": False, "adapter": "json"}
        snapshot = {"observed": _ts(max(e.verified_at for e in events)), "evidence": "\n".join(event_evidence),
                    "offers": event_rows}
        write("events-campus-calendar", registration, snapshot)
        stats["event_rows"] = len(event_rows)

    (out_dir / "manifest.json").write_text(json.dumps({"generated": datetime.now(timezone.utc).isoformat(),
                                                       "stats": stats, "entries": manifest}, indent=1),
                                           encoding="utf-8")
    return stats
