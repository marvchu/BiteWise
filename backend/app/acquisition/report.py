"""Coverage and quality report over the contract files (Markdown)."""

from __future__ import annotations

import glob
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from acquisition.contract import (
    ExtractionStatus,
    FreeFoodEventRecord,
    MenuItemRecord,
    OfferRecord,
    RestaurantRecord,
    SourceRecord,
    SourceType,
)
from acquisition.store import read_records

UNDER = Decimal("10.00")


def _table(headers: list[str], rows: list[list]) -> str:
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    out += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(out)


def worklist(restaurants: list[RestaurantRecord], with_items: set[str], max_walk: int = 15) -> list[RestaurantRecord]:
    """Places close to campus with no extracted prices, closest first (chains and grocery last)."""
    todo = [r for r in restaurants if r.id not in with_items and (r.walk_minutes_from_campus or 99) <= max_walk
            and r.category not in ("grocery", "convenience")]
    return sorted(todo, key=lambda r: (r.walk_minutes_from_campus or 99, r.name))


def next_action(r: RestaurantRecord, sources: list[SourceRecord]) -> str:
    mine = [s for s in sources if s.restaurant_id == r.id]
    ordering = [s for s in mine if s.source_type == SourceType.ORDERING_PAGE]
    if ordering and any(s.automation.value in ("manual_only", "disallowed_terms", "requires_auth") for s in ordering):
        providers = sorted({s.provider or "ordering page" for s in ordering})
        return f"manual menu import (ordering on {', '.join(providers)}: automation not permitted)"
    if any(s.source_type == SourceType.IMAGE_MENU for s in mine):
        return "image menu: OCR (install tesseract) or manual import"
    home = next((s for s in mine if s.source_type == SourceType.OFFICIAL_WEBSITE), None)
    if not r.website_url or home is None:
        return "no official website known: find site or manual import"
    if home.status in (ExtractionStatus.BLOCKED, ExtractionStatus.FETCH_ERROR):
        return f"site unreachable for bot ({(home.limitations or home.status.value)[:50]}): ask owner / manual import"
    if any(s.status == ExtractionStatus.NO_PRICES for s in mine):
        return "menu published without prices: confirm in store or manual import"
    return "no menu page found on site: manual import"


def build_report(data_dir: Path) -> str:
    restaurants = read_records(data_dir / "restaurants.json", RestaurantRecord)
    sources = read_records(data_dir / "sources.json", SourceRecord)
    items = read_records(data_dir / "menu_items.json", MenuItemRecord)
    offers = read_records(data_dir / "offers.json", OfferRecord)
    events = read_records(data_dir / "free_food_events.json", FreeFoodEventRecord)
    now = datetime.now(timezone.utc)

    with_items = {i.restaurant_id for i in items}
    meals = [i for i in items if i.is_meal and not i.is_catering and not i.is_addon and i.price is not None]
    cheap = [i for i in meals if i.price < UNDER]
    cheap_restaurants = {i.restaurant_id for i in cheap}
    price_sources = [s for s in sources if s.status == ExtractionStatus.SUCCESS]
    reliable_restaurants = {s.restaurant_id for s in price_sources}
    upcoming = [e for e in events if (e.ends_at or e.starts_at) >= now or e.recurring]

    lines = [f"# Data Acquisition Coverage Report", "", f"Generated {now:%Y-%m-%d %H:%M} UTC from `backend/data/acquisition/`.", ""]
    lines.append(_table(["Metric", "Value"], [
        ["Food establishments discovered (Berkeley)", len(restaurants)],
        ["…with an official website", sum(1 for r in restaurants if r.website_url)],
        ["…within a 15-minute walk of Sather Gate", sum(1 for r in restaurants if (r.walk_minutes_from_campus or 99) <= 15)],
        ["Sources registered", len(sources)],
        ["Sources that yielded prices", len(price_sources)],
        ["Restaurants with at least one extracted price", len(with_items)],
        ["Restaurants with a reliable menu price source", len(reliable_restaurants)],
        ["Menu item prices extracted", len(items)],
        ["…flagged as add-ons/modifiers", sum(1 for i in items if i.is_addon)],
        ["…flagged as catering/trays", sum(1 for i in items if i.is_catering)],
        ["Meals / substantial items (classified)", len(meals)],
        ["Meals under $10", len(cheap)],
        ["Restaurants with a meal under $10", len(cheap_restaurants)],
        ["Items with printed calories", sum(1 for i in items if i.calories is not None)],
        ["Offers detected (consolidated)", len(offers)],
        ["…with an explicit validity window (active/upcoming/expired)", sum(1 for o in offers if o.status.value != "unverified")],
        ["Campus free-food events/programs (upcoming or recurring)", len(upcoming)],
    ]))

    lines += ["", "## Coverage by neighborhood", ""]
    by_hood: dict[str, list[RestaurantRecord]] = defaultdict(list)
    for r in restaurants:
        by_hood[r.neighborhood or "Other Berkeley"].append(r)
    rows = []
    for hood, rs in sorted(by_hood.items(), key=lambda kv: -len(kv[1])):
        ids = {r.id for r in rs}
        rows.append([hood, len(rs), sum(1 for r in rs if r.website_url), len(ids & with_items), len(ids & cheap_restaurants),
                     sum(1 for i in items if i.restaurant_id in ids)])
    lines.append(_table(["Neighborhood", "Establishments", "Websites", "With prices", "With meal < $10", "Items"], rows))

    lines += ["", "## Coverage by category", ""]
    cat = Counter(r.category for r in restaurants)
    cat_items = Counter(r.category for r in restaurants if r.id in with_items)
    lines.append(_table(["Category", "Establishments", "With prices"], [[c, n, cat_items.get(c, 0)] for c, n in cat.most_common()]))

    lines += ["", "## Website platform vs extraction success", ""]
    homes = [s for s in sources if s.source_type == SourceType.OFFICIAL_WEBSITE]
    prov_total = Counter(s.provider or "unreachable" for s in homes)
    prov_ok = Counter((s.provider or "unreachable") for s in homes if s.restaurant_id in with_items)
    lines.append(_table(["Platform", "Sites", "Sites with prices", "Success rate"],
                        [[p, n, prov_ok.get(p, 0), f"{prov_ok.get(p, 0) / n:.0%}"] for p, n in prov_total.most_common()]))

    lines += ["", "## Extraction methods (successful sources)", ""]
    meth = Counter(s.extraction_method for s in price_sources)
    meth_items = Counter(i.extraction_method for i in items)
    lines.append(_table(["Method", "Sources", "Items"], [[m, n, meth_items.get(m, 0)] for m, n in meth.most_common()]))

    lines += ["", "## Source status by type", ""]
    st = Counter((s.source_type.value, s.status.value) for s in sources)
    lines.append(_table(["Source type", "Status", "Count"], [[t, s, n] for (t, s), n in sorted(st.items())]))

    lines += ["", "## Ordering platforms referenced by restaurant sites", ""]
    order = Counter((s.provider, s.automation.value) for s in sources if s.source_type == SourceType.ORDERING_PAGE)
    lines.append(_table(["Provider", "Automation policy", "Links"], [[p, a, n] for (p, a), n in order.most_common()]))

    lines += ["", "## Offers by type and status", ""]
    ot = Counter((o.offer_type.value, o.status.value) for o in offers)
    lines.append(_table(["Type", "Status", "Count"], [[t, s, n] for (t, s), n in sorted(ot.items())]))

    lines += ["", "## Manual intervention needed", ""]
    manual = Counter()
    for s in sources:
        if s.status in (ExtractionStatus.BLOCKED, ExtractionStatus.JS_REQUIRED) and s.source_type != SourceType.SOCIAL_MEDIA:
            reason = (s.limitations or s.automation.value).split(":")[0]
            manual[(s.source_type.value, s.status.value, reason[:60])] += 1
    lines.append(_table(["Source type", "Status", "Reason", "Count"], [[a, b, c, n] for (a, b, c), n in manual.most_common(20)]))

    lines += ["", "## Priority worklist: closest establishments still without prices", "",
              "Sorted by walking time from Sather Gate. The next action is derived from each place's source registry.", ""]
    lines.append(_table(["Establishment", "Neighborhood", "Walk (min)", "Next action"],
                        [[r.name, r.neighborhood or "", r.walk_minutes_from_campus, next_action(r, sources)]
                         for r in worklist(restaurants, with_items)[:40]]))

    runs = [json.loads(Path(p).read_text(encoding="utf-8")) for p in glob.glob(str(data_dir / "runs" / "menus_*.json"))]
    if runs:
        run = max(runs, key=lambda r: r["restaurants"])  # the most recent *full* run, not a partial re-run
        fails = Counter(f["category"] for f in run["failures"])
        lines += ["", "## Last full run", "",
                  f"{run['restaurants']} restaurant sites processed in {run['seconds']} s "
                  f"({run['seconds'] / max(1, run['restaurants']):.1f} s per site, 12 workers, 2 s per-host politeness delay).", "",
                  _table(["Failure category", "Count"], [[k, v] for k, v in fails.most_common()])]
    return "\n".join(lines) + "\n"
