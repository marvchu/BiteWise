"""Load contract files into the existing BiteWise tables (restaurants, locations, menu_items).

Backward compatible: no schema changes. Fields the current tables cannot hold
(evidence, provenance, offers, events, sizes) stay in the contract files until
the data-infrastructure workstream adds tables for them.

Idempotent: restaurants are matched by name + nearby location (<= 75 m), menu
items by (restaurant, normalized name). Items previously loaded from an
acquisition source that no longer lists them are removed; rows from other
origins (dev seed, Chipotle importer) are never touched unless they match.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Optional

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from acquisition.contract import DataOrigin, MenuItemRecord, RestaurantRecord, SourceRecord
from acquisition.geo import haversine_m, normalize_name
from acquisition.store import read_records
from models.location import Location
from models.menu_item import MenuItem
from models.restaurant import Restaurant


def _loadable_item(item: MenuItemRecord, include_non_meals: bool) -> bool:
    if item.origin == DataOrigin.FIXTURE or item.price is None or item.is_addon or item.is_catering:
        return False
    return include_non_meals or item.is_meal is True


def _find_restaurant(db: Session, record: RestaurantRecord, cache: list[Restaurant]) -> Optional[Restaurant]:
    key = normalize_name(record.name)
    for restaurant in cache:
        if normalize_name(restaurant.name) != key:
            continue
        if record.latitude is None or not restaurant.locations:
            return restaurant
        for loc in restaurant.locations:
            if haversine_m((float(loc.latitude), float(loc.longitude)), (float(record.latitude), float(record.longitude))) <= 75:
                return restaurant
    return None


def load(db: Session, restaurants: list[RestaurantRecord], items: list[MenuItemRecord], sources: list[SourceRecord],
         *, include_non_meals: bool = False, only_with_items: bool = True, commit: bool = True) -> dict:
    stats = {"restaurants_created": 0, "restaurants_updated": 0, "locations_created": 0, "items_created": 0,
             "items_updated": 0, "items_removed": 0, "items_skipped": 0}
    by_restaurant: dict[str, list[MenuItemRecord]] = {}
    for item in items:
        if _loadable_item(item, include_non_meals):
            by_restaurant.setdefault(item.restaurant_id, []).append(item)
        else:
            stats["items_skipped"] += 1
    acquisition_urls = {s.url for s in sources}
    cache = db.query(Restaurant).all()

    for record in restaurants:
        if record.origin == DataOrigin.FIXTURE or record.latitude is None:
            continue
        record_items = by_restaurant.get(record.id, [])
        if only_with_items and not record_items:
            continue
        restaurant = _find_restaurant(db, record, cache)
        if restaurant is None:
            restaurant = Restaurant(name=record.name[:255])
            db.add(restaurant)
            db.flush()
            cache.append(restaurant)
            stats["restaurants_created"] += 1
        else:
            stats["restaurants_updated"] += 1
        restaurant.website_url = record.website_url or restaurant.website_url
        restaurant.source_url = (record.menu_url or (record.provenance[0].source_url if record.provenance else None)
                                 or restaurant.source_url)

        if record.address or record.latitude is not None:
            near = next((loc for loc in restaurant.locations if haversine_m(
                (float(loc.latitude), float(loc.longitude)), (float(record.latitude), float(record.longitude))) <= 75), None)
            if near is None:
                restaurant.locations.append(Location(
                    address=(record.address or f"{record.latitude}, {record.longitude}")[:500],
                    latitude=Decimal(str(record.latitude)), longitude=Decimal(str(record.longitude))))
                stats["locations_created"] += 1
            elif record.address:
                near.address = record.address[:500]

        existing = {normalize_name(i.name): i for i in restaurant.menu_items}
        wanted: set[str] = set()
        for item in sorted(record_items, key=lambda i: (i.price, -i.confidence)):
            key = normalize_name(item.name)
            if key in wanted:
                continue  # same dish listed twice (e.g. lunch + dinner menu); keep the cheapest
            wanted.add(key)
            row = existing.get(key)
            if row is None:
                row = MenuItem(name=item.name[:255])
                restaurant.menu_items.append(row)
                stats["items_created"] += 1
            else:
                stats["items_updated"] += 1
            row.description = item.description
            row.category = (item.category or None) and item.category[:100]
            row.price = item.price
            row.price_max = item.price_max
            row.calories = item.calories
            row.calories_max = item.calories_max
            row.source_url = item.source_url[:2048]

        for key, row in existing.items():
            if key not in wanted and row.source_url in acquisition_urls:
                db.delete(row)
                stats["items_removed"] += 1
    if commit:
        db.commit()
    else:
        db.flush()
    return stats


def load_into_db(data_dir: Path, database_url: Optional[str] = None, dry_run: bool = False,
                 include_non_meals: bool = False) -> dict:
    from core.config import settings

    engine = create_engine(database_url or settings.database_url)
    session = sessionmaker(bind=engine)()
    restaurants = read_records(data_dir / "restaurants.json", RestaurantRecord)
    items = read_records(data_dir / "menu_items.json", MenuItemRecord)
    sources = read_records(data_dir / "sources.json", SourceRecord)
    try:
        stats = load(session, restaurants, items, sources, include_non_meals=include_non_meals, commit=not dry_run)
        if dry_run:
            session.rollback()
            stats["dry_run"] = True
        return stats
    finally:
        session.close()
