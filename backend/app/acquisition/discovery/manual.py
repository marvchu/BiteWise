"""Manually registered restaurants (campus dining, food trucks, places missing from OSM).

Each entry in data/acquisition/manual_restaurants.json must cite a public
source URL; entries without one are rejected.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from acquisition.contract import DataOrigin, Provenance, RestaurantRecord
from acquisition.geo import neighborhood_for, slugify, walk_minutes_from_campus
from acquisition.store import DATA_DIR

MANUAL_FILE = DATA_DIR / "manual_restaurants.json"


def manual_restaurants(path=MANUAL_FILE) -> list[RestaurantRecord]:
    if not path.exists():
        return []
    rows = json.loads(path.read_text(encoding="utf-8")).get("records", [])
    out = []
    for row in rows:
        if not row.get("source_url"):
            raise ValueError(f"manual restaurant {row.get('name')!r} has no source_url")
        lat, lon = row.get("latitude"), row.get("longitude")
        out.append(RestaurantRecord(
            id=row.get("id") or slugify(row["name"]),
            name=row["name"],
            category=row.get("category", "restaurant"),
            cuisine=row.get("cuisine", []),
            address=row.get("address"),
            latitude=lat,
            longitude=lon,
            neighborhood=neighborhood_for(lat, lon) if lat is not None else None,
            walk_minutes_from_campus=walk_minutes_from_campus(lat, lon) if lat is not None else None,
            website_url=row.get("website_url"),
            menu_url=row.get("menu_url"),
            opening_hours=row.get("opening_hours"),
            provenance=[Provenance(source="manual", source_url=row["source_url"],
                                   retrieved_at=datetime.fromisoformat(row.get("verified_at", datetime.now(timezone.utc).isoformat())),
                                   note=row.get("note"))],
            origin=DataOrigin.MANUAL,
        ))
    return out
