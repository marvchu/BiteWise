"""BiteWise data acquisition CLI.

Usage (from backend/):
    python scripts/acquire.py discover [--snapshot PATH | --fetch]
    python scripts/acquire.py menus [--max-walk 25] [--limit N] [--only ID ...] [--workers 8] [--refresh]
    python scripts/acquire.py events [--days 21]
    python scripts/acquire.py report
    python scripts/acquire.py load-db [--database-url URL] [--dry-run]

Outputs go to backend/data/acquisition/*.json (the ingestion contract).
Raw HTTP cache and logs go to backend/data/acquisition/{cache,logs}/ (gitignored).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from acquisition.contract import (  # noqa: E402
    ExtractionStatus,
    FreeFoodEventRecord,
    MenuItemRecord,
    OfferRecord,
    RestaurantRecord,
    SourceRecord,
)
from acquisition.http import Fetcher  # noqa: E402
from acquisition.store import DATA_DIR, read_records, write_records  # noqa: E402

RESTAURANTS = DATA_DIR / "restaurants.json"
SOURCES = DATA_DIR / "sources.json"
MENU_ITEMS = DATA_DIR / "menu_items.json"
OFFERS = DATA_DIR / "offers.json"
EVENTS = DATA_DIR / "free_food_events.json"
RUNS = DATA_DIR / "runs"
CACHE = DATA_DIR / "cache"
LOGS = DATA_DIR / "logs"
OSM_SNAPSHOT = DATA_DIR / "raw" / "osm_berkeley_food.json"


def _fetcher(min_delay: float = 2.0, ttl_hours: float | None = None) -> Fetcher:
    return Fetcher(cache_dir=CACHE, log_path=LOGS / "http.jsonl", min_host_delay=min_delay,
                   cache_ttl_seconds=ttl_hours * 3600 if ttl_hours else None)


def cmd_discover(args) -> None:
    from acquisition.discovery.osm import OVERPASS_URL, overpass_query, parse_overpass

    if args.fetch:
        fetcher = Fetcher(timeout=180, min_host_delay=5, max_retries=5)
        import httpx

        for attempt in range(6):
            resp = httpx.post(OVERPASS_URL, data={"data": overpass_query()}, timeout=180,
                              headers={"User-Agent": "BiteWiseBot/0.1"})
            if resp.status_code == 200 and resp.text.lstrip().startswith("{"):
                OSM_SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
                OSM_SNAPSHOT.write_text(resp.text, encoding="utf-8")
                break
            time.sleep(15 * (2 ** attempt))
        else:
            raise SystemExit("Overpass unavailable; retry later or pass --snapshot")
        fetcher.close()
    snapshot = Path(args.snapshot) if args.snapshot else OSM_SNAPSHOT
    payload = json.loads(snapshot.read_text(encoding="utf-8"))
    retrieved = payload.get("osm3s", {}).get("timestamp_osm_base")
    retrieved_at = datetime.fromisoformat(retrieved.replace("Z", "+00:00")) if retrieved else datetime.now(timezone.utc)
    discovered = parse_overpass(payload, retrieved_at)

    # Merge: keep acquisition-derived fields (menu_url, ordering_url, verification) from previous runs.
    previous = {r.id: r for r in read_records(RESTAURANTS, RestaurantRecord)}
    from acquisition.discovery.manual import manual_restaurants

    manual = manual_restaurants()
    merged = []
    for record in discovered + manual:
        old = previous.get(record.id)
        if old:
            record.menu_url = record.menu_url or old.menu_url
            record.ordering_url = record.ordering_url or old.ordering_url
            record.last_verified_at = old.last_verified_at
            record.social = {**old.social, **record.social}
            # Keep websites found by later discovery steps (Wikidata / verified domain guesses).
            extra = [p for p in old.provenance if p.source in ("wikidata", "domain_guess", "manual")]
            if not record.website_url and old.website_url and extra:
                record.website_url = old.website_url
            record.provenance.extend(extra)
        merged.append(record)
    unique = {r.id: r for r in merged}
    n = write_records(RESTAURANTS, unique.values(), kind="restaurants",
                      extra={"attribution": "Contains data (c) OpenStreetMap contributors, ODbL 1.0"})
    print(f"restaurants: {n} written to {RESTAURANTS}")


def _select(restaurants: list[RestaurantRecord], args) -> list[RestaurantRecord]:
    chosen = [r for r in restaurants if r.website_url]
    if args.only:
        chosen = [r for r in chosen if r.id in set(args.only)]
    if args.max_walk is not None:
        chosen = [r for r in chosen if (r.walk_minutes_from_campus or 999) <= args.max_walk]
    chosen.sort(key=lambda r: r.walk_minutes_from_campus or 999)
    if args.limit:
        chosen = chosen[: args.limit]
    return chosen


def cmd_menus(args) -> None:
    from acquisition.pipeline import Acquirer

    logging.basicConfig(level=logging.WARNING)
    restaurants = read_records(RESTAURANTS, RestaurantRecord)
    targets = _select(restaurants, args)
    print(f"acquiring {len(targets)} restaurant websites (workers={args.workers})", flush=True)
    fetcher = _fetcher(ttl_hours=None if args.refresh else 72)
    acq = Acquirer(fetcher)
    started = time.monotonic()

    def progress(i, total, res):
        if i % 10 == 0 or i == total:
            print(f"  {i}/{total} done ({time.monotonic() - started:.0f}s)", flush=True)

    results = acq.acquire_many(targets, workers=args.workers, progress=progress)
    fetcher.close()

    touched = {r.restaurant.id for r in results}
    by_id = {r.id: r for r in restaurants}
    for res in results:
        by_id[res.restaurant.id] = res.restaurant
    sources = [s for s in read_records(SOURCES, SourceRecord) if s.restaurant_id not in touched or s.restaurant_id is None]
    items = [i for i in read_records(MENU_ITEMS, MenuItemRecord) if i.restaurant_id not in touched]
    offers = [o for o in read_records(OFFERS, OfferRecord) if o.restaurant_id not in touched]
    for res in results:
        sources.extend(res.sources)
        items.extend(res.items)
        offers.extend(res.offers)

    write_records(RESTAURANTS, by_id.values(), kind="restaurants",
                  extra={"attribution": "Contains data (c) OpenStreetMap contributors, ODbL 1.0"})
    write_records(SOURCES, {s.id: s for s in sources}.values(), kind="sources")
    write_records(MENU_ITEMS, {i.id: i for i in items}.values(), kind="menu_items")
    write_records(OFFERS, {o.id: o for o in offers}.values(), kind="offers")

    RUNS.mkdir(parents=True, exist_ok=True)
    run = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "restaurants": len(results),
        "seconds": round(time.monotonic() - started, 1),
        "with_items": sum(1 for r in results if r.items),
        "items": sum(len(r.items) for r in results),
        "offers": sum(len(r.offers) for r in results),
        "failures": [{"restaurant": r.restaurant.id, **f} for r in results for f in r.failures],
        "per_restaurant": [
            {"id": r.restaurant.id, "items": len(r.items), "offers": len(r.offers), "seconds": round(r.seconds, 1),
             "sources": [{"url": s.url, "type": s.source_type.value, "status": s.status.value, "provider": s.provider,
                          "method": s.extraction_method, "items": s.item_count} for s in r.sources]}
            for r in sorted(results, key=lambda r: r.restaurant.id)
        ],
    }
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    (RUNS / f"menus_{stamp}.json").write_text(json.dumps(run, indent=1), encoding="utf-8")
    print(f"done: {run['with_items']}/{len(results)} restaurants with items, {run['items']} items, "
          f"{run['offers']} offers, {len(run['failures'])} failures, {run['seconds']}s")


def cmd_render(args) -> None:
    """Second pass: render client-side pages for restaurants that still have no prices."""
    from acquisition.pipeline import RenderPass, render_targets
    from acquisition.render import Renderer

    restaurants = {r.id: r for r in read_records(RESTAURANTS, RestaurantRecord)}
    sources = read_records(SOURCES, SourceRecord)
    items = read_records(MENU_ITEMS, MenuItemRecord)
    offers = read_records(OFFERS, OfferRecord)
    with_items = {i.restaurant_id for i in items}
    targets = render_targets(sources, with_items)
    order = sorted(targets, key=lambda rid: restaurants[rid].walk_minutes_from_campus or 999)
    if args.limit:
        order = order[: args.limit]
    print(f"rendering {len(order)} restaurants ({sum(len(targets[r]) for r in order)} pages)", flush=True)
    fetcher = _fetcher()
    renderer = Renderer(fetcher)
    gained = 0
    try:
        for n, rid in enumerate(order, 1):
            res = RenderPass(renderer).run(restaurants[rid], targets[rid])
            sources.extend(res.sources)
            items.extend(res.items)
            offers.extend(res.offers)
            gained += bool(res.items)
            if n % 10 == 0:
                print(f"  {n}/{len(order)} rendered, {gained} gained prices", flush=True)
    finally:
        renderer.close()
        fetcher.close()
    write_records(RESTAURANTS, restaurants.values(), kind="restaurants",
                  extra={"attribution": "Contains data (c) OpenStreetMap contributors, ODbL 1.0"})
    write_records(SOURCES, {s.id: s for s in sources}.values(), kind="sources")
    write_records(MENU_ITEMS, {i.id: i for i in items}.values(), kind="menu_items")
    write_records(OFFERS, {o.id: o for o in offers}.values(), kind="offers")
    print(f"render done: {gained}/{len(order)} restaurants gained prices")


def cmd_events(args) -> None:
    from acquisition.events import collect_events

    fetcher = _fetcher(min_delay=3.0)
    events, stats = collect_events(fetcher, days=args.days)
    fetcher.close()
    previous = read_records(EVENTS, FreeFoodEventRecord)
    now = datetime.now(timezone.utc)
    # Keep previously seen events that have not ended (sources may page them out).
    merged = {e.id: e for e in previous if (e.ends_at or e.starts_at) >= now}
    merged.update({e.id: e for e in events})
    n = write_records(EVENTS, merged.values(), kind="free_food_events")
    print(f"events: {n} written ({stats})")


def cmd_websites(args) -> None:
    from acquisition.discovery.websites import discover_websites

    restaurants = read_records(RESTAURANTS, RestaurantRecord)
    # Most guessed domains do not exist; fail fast.
    fetcher = Fetcher(cache_dir=CACHE, log_path=LOGS / "http.jsonl", min_host_delay=1.0, timeout=10, max_retries=0)
    stats = discover_websites(fetcher, restaurants, workers=args.workers, max_walk=args.max_walk)
    fetcher.close()
    write_records(RESTAURANTS, restaurants, kind="restaurants",
                  extra={"attribution": "Contains data (c) OpenStreetMap contributors, ODbL 1.0"})
    print(f"websites: {stats}")


def cmd_export_catalog(args) -> None:
    from acquisition.catalog_export import export_catalog

    stats = export_catalog(DATA_DIR, Path(args.out), expand_recurring=args.expand_recurring)
    print(json.dumps(stats, indent=1))


def _merge(path: Path, model, new_records, kind: str) -> None:
    existing = {r.id: r for r in read_records(path, model)}
    existing.update({r.id: r for r in new_records})
    write_records(path, existing.values(), kind=kind)


def _known_restaurant(restaurant_id: str) -> None:
    if restaurant_id not in {r.id for r in read_records(RESTAURANTS, RestaurantRecord)}:
        raise SystemExit(f"unknown restaurant id {restaurant_id!r}; see restaurants.json")


def cmd_import_menu(args) -> None:
    from acquisition.manual_import import import_menu

    _known_restaurant(args.restaurant)
    observed = datetime.fromisoformat(args.observed) if args.observed else None
    source, items, notes = import_menu(args.restaurant, Path(args.file), args.source_url, observed)
    _merge(SOURCES, SourceRecord, [source], "sources")
    _merge(MENU_ITEMS, MenuItemRecord, items, "menu_items")
    print(f"imported {len(items)} items from {args.file}" + (f" ({'; '.join(notes)})" if notes else ""))


def cmd_import_promo(args) -> None:
    from acquisition.manual_import import import_promotion

    _known_restaurant(args.restaurant)
    text = Path(args.text_file).read_text(encoding="utf-8") if args.text_file else args.text
    published = datetime.fromisoformat(args.published) if args.published else None
    source, offers, notes = import_promotion(args.restaurant, args.url, text=text,
                                             image=Path(args.image) if args.image else None,
                                             published=published, platform=args.platform)
    _merge(SOURCES, SourceRecord, [source], "sources")
    _merge(OFFERS, OfferRecord, offers, "offers")
    print(f"imported {len(offers)} offers" + (f" ({'; '.join(notes)})" if notes else ""))


def cmd_revalidate(args) -> None:
    """Re-apply current item guards to stored items (no network)."""
    from acquisition.revalidate import revalidate_items

    items = read_records(MENU_ITEMS, MenuItemRecord)
    kept, changes = revalidate_items(items)
    sources = read_records(SOURCES, SourceRecord)
    counts: dict[str, int] = {}
    for item in kept:
        counts[item.source_id] = counts.get(item.source_id, 0) + 1
    for source in sources:
        if source.item_count and source.status == ExtractionStatus.SUCCESS:
            source.item_count = counts.get(source.id, 0)
            if not source.item_count:
                source.status = ExtractionStatus.NO_PRICES
                source.provides_prices = False
                source.limitations = "items rejected on revalidation (not menu items)"
    if not args.dry_run:
        write_records(MENU_ITEMS, kept, kind="menu_items")
        write_records(SOURCES, sources, kind="sources")
    print(json.dumps({"before": len(items), "after": len(kept), **changes}, indent=1))


def cmd_report(args) -> None:
    from acquisition.report import build_report

    print(build_report(DATA_DIR))


def cmd_load_db(args) -> None:
    if not args.dry_run and not args.legacy_write:
        raise SystemExit("Legacy writes require --legacy-write on an isolated database")
    from acquisition.loader import load_into_db

    stats = load_into_db(DATA_DIR, database_url=args.database_url, dry_run=args.dry_run)
    print(json.dumps(stats, indent=1))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("discover")
    p.add_argument("--snapshot")
    p.add_argument("--fetch", action="store_true")
    p.set_defaults(func=cmd_discover)
    p = sub.add_parser("menus")
    p.add_argument("--max-walk", type=int, default=None)
    p.add_argument("--limit", type=int)
    p.add_argument("--only", nargs="*")
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--refresh", action="store_true", help="ignore cache TTL and revalidate")
    p.set_defaults(func=cmd_menus)
    p = sub.add_parser("render", help="render client-side pages (needs playwright + chromium)")
    p.add_argument("--limit", type=int)
    p.set_defaults(func=cmd_render)
    p = sub.add_parser("events")
    p.add_argument("--days", type=int, default=21)
    p.set_defaults(func=cmd_events)
    p = sub.add_parser("websites", help="find official websites for establishments without one")
    p.add_argument("--max-walk", type=int, default=None)
    p.add_argument("--workers", type=int, default=12)
    p.set_defaults(func=cmd_websites)
    p = sub.add_parser("export-catalog", help="write registration/snapshot pairs for scripts/catalog.py")
    p.add_argument("--out", default=str(DATA_DIR / "export" / "catalog"))
    p.add_argument("--expand-recurring", action="store_true",
                   help="also emit next-7-day occurrences for recurring offers (labelled schedule-derived)")
    p.set_defaults(func=cmd_export_catalog)
    p = sub.add_parser("import-menu", help="import a user-provided menu file (pdf/html/txt/image)")
    p.add_argument("--restaurant", required=True)
    p.add_argument("--file", required=True)
    p.add_argument("--source-url", required=True, help="public URL where this menu is published")
    p.add_argument("--observed", help="ISO datetime the menu was observed (default now)")
    p.set_defaults(func=cmd_import_menu)
    p = sub.add_parser("import-promo", help="register a social/announcement post with its caption or screenshot")
    p.add_argument("--restaurant", required=True)
    p.add_argument("--url", required=True, help="original post URL")
    p.add_argument("--text")
    p.add_argument("--text-file")
    p.add_argument("--image")
    p.add_argument("--published", help="ISO datetime the post was published")
    p.add_argument("--platform", choices=["instagram", "facebook", "tiktok", "newsletter", "website"])
    p.set_defaults(func=cmd_import_promo)
    p = sub.add_parser("revalidate", help="re-apply current item guards to stored items (no network)")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(func=cmd_revalidate)
    p = sub.add_parser("report")
    p.set_defaults(func=cmd_report)
    p = sub.add_parser("load-db")
    p.add_argument("--legacy-write", action="store_true")
    p.add_argument("--database-url")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(func=cmd_load_db)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
