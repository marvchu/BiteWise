"""Restaurant discovery from OpenStreetMap via the Overpass API.

OSM data is (c) OpenStreetMap contributors, licensed ODbL 1.0. It is a
*discovery* source: names, coordinates, websites, hours. It never provides
menu prices. Attribution is required wherever derived data is displayed.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Iterable, Optional

from acquisition.contract import OperatingStatus, Provenance, RestaurantRecord
from acquisition.geo import (
    NON_BERKELEY_CITIES,
    haversine_m,
    neighborhood_for,
    normalize_name,
    slugify,
    walk_minutes_from_campus,
)

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
OSM_LICENSE = "ODbL-1.0 (c) OpenStreetMap contributors"
BERKELEY_BBOX = (37.845, -122.30, 37.895, -122.235)  # south, west, north, east

OVERPASS_QUERY = """[out:json][timeout:90];
(
  nwr["amenity"~"^(restaurant|cafe|fast_food|food_court|ice_cream|bar|pub|biergarten)$"]({s},{w},{n},{e});
  nwr["shop"~"^(bakery|deli|convenience|supermarket|pastry|greengrocer)$"]({s},{w},{n},{e});
);
out center tags;"""

# Approximate southern edge of Berkeley by longitude band; OSM points south of
# this without an explicit Berkeley city tag are treated as Oakland.
_SOUTH_EDGE_LAT = 37.8475


def overpass_query(bbox: tuple[float, float, float, float] = BERKELEY_BBOX) -> str:
    s, w, n, e = bbox
    return OVERPASS_QUERY.format(s=s, w=w, n=n, e=e)


def _category(tags: dict[str, str]) -> Optional[str]:
    amenity = tags.get("amenity")
    shop = tags.get("shop")
    if amenity in ("restaurant", "cafe", "fast_food", "food_court", "ice_cream"):
        if amenity == "fast_food" and tags.get("street_vendor") == "yes":
            return "food_truck"
        return amenity
    if amenity in ("bar", "pub", "biergarten"):
        # Only bars that serve food.
        if tags.get("food") == "yes" or tags.get("cuisine") or tags.get("kitchen") == "yes":
            return "bar_with_food"
        return None
    if shop in ("bakery", "pastry"):
        return "bakery"
    if shop == "deli":
        return "deli"
    if shop in ("supermarket", "greengrocer"):
        return "grocery"
    if shop == "convenience":
        # Most convenience stores are liquor/corner stores; keep only ones that
        # explicitly advertise prepared food.
        if tags.get("food") == "yes" or tags.get("cuisine") or tags.get("takeaway") == "yes":
            return "convenience_prepared_food"
        return None
    return None


def _is_berkeley(tags: dict[str, str], lat: float) -> bool:
    city = (tags.get("addr:city") or "").strip().lower()
    if city:
        return city == "berkeley"
    if lat < _SOUTH_EDGE_LAT:
        return False
    postcode = tags.get("addr:postcode", "")
    if postcode and not postcode.startswith(("94702", "94703", "94704", "94705", "94707", "94708", "94709", "94710", "94720")):
        return False
    return True


def _address(tags: dict[str, str]) -> Optional[str]:
    street = tags.get("addr:street")
    number = tags.get("addr:housenumber")
    if not street:
        return None
    line = f"{number} {street}" if number else street
    city = tags.get("addr:city", "Berkeley")
    state = tags.get("addr:state", "CA")
    postcode = tags.get("addr:postcode")
    return f"{line}, {city}, {state}" + (f" {postcode}" if postcode else "")


def _clean_url(url: Optional[str]) -> Optional[str]:
    if not url:
        return None
    url = url.strip().split(";")[0].strip()
    if not url:
        return None
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    return url


def _social(tags: dict[str, str]) -> dict[str, str]:
    social: dict[str, str] = {}
    for platform in ("instagram", "facebook", "tiktok", "twitter", "yelp"):
        value = tags.get(f"contact:{platform}") or tags.get(platform)
        if not value:
            continue
        value = value.strip().split(";")[0]
        if platform == "instagram" and not value.startswith("http"):
            value = f"https://www.instagram.com/{value.lstrip('@')}/"
        if platform == "facebook" and not value.startswith("http"):
            value = f"https://www.facebook.com/{value}"
        # Some OSM values are a URL duplicated without separator.
        dup = re.match(r"^(https?://.+?)(https?://.+)$", value)
        if dup and dup.group(1) == dup.group(2):
            value = dup.group(1)
        social[platform] = value
    return social


def _status(tags: dict[str, str]) -> OperatingStatus:
    hours = (tags.get("opening_hours") or "").strip().lower()
    if hours in ("closed", "off"):
        return OperatingStatus.PERMANENTLY_CLOSED
    if tags.get("disused") == "yes" or tags.get("abandoned") == "yes":
        return OperatingStatus.PERMANENTLY_CLOSED
    return OperatingStatus.UNKNOWN


def parse_overpass(payload: dict[str, Any], retrieved_at: Optional[datetime] = None) -> list[RestaurantRecord]:
    retrieved_at = retrieved_at or datetime.now(timezone.utc)
    records: list[RestaurantRecord] = []
    for element in payload.get("elements", []):
        tags = element.get("tags") or {}
        name = (tags.get("name") or "").strip()
        if not name:
            continue
        lat = element.get("lat") or (element.get("center") or {}).get("lat")
        lon = element.get("lon") or (element.get("center") or {}).get("lon")
        if lat is None or lon is None:
            continue
        category = _category(tags)
        if category is None or not _is_berkeley(tags, lat):
            continue
        osm_ref = f"{element['type']}/{element['id']}"
        cuisine = [c.strip() for c in re.split(r"[;,]", tags.get("cuisine", "")) if c.strip()]
        if category == "cafe" and tags.get("amenity") == "cafe" and _inside_campus_building(tags):
            category = "campus_dining"
        records.append(
            RestaurantRecord(
                id=slugify(name),  # disambiguated in dedupe()
                name=name,
                category=category,
                cuisine=cuisine,
                address=_address(tags),
                latitude=Decimal(str(round(lat, 6))),
                longitude=Decimal(str(round(lon, 6))),
                neighborhood=neighborhood_for(lat, lon),
                walk_minutes_from_campus=walk_minutes_from_campus(lat, lon),
                website_url=_clean_url(tags.get("website") or tags.get("contact:website")),
                phone=(tags.get("phone") or tags.get("contact:phone") or None),
                opening_hours=tags.get("opening_hours"),
                menu_url=_clean_url(tags.get("website:menu") or tags.get("menu:url")),
                social=_social(tags),
                brand=tags.get("brand"),
                operating_status=_status(tags),
                external_ids={"osm": osm_ref, **({"wikidata": tags["brand:wikidata"]} if tags.get("brand:wikidata") else {})},
                provenance=[
                    Provenance(
                        source="osm",
                        source_url=f"https://www.openstreetmap.org/{osm_ref}",
                        retrieved_at=retrieved_at,
                        license=OSM_LICENSE,
                        note=f"OSM check_date={tags.get('check_date') or tags.get('check_date:opening_hours') or 'n/a'}",
                    )
                ],
            )
        )
    return dedupe(records)


def _inside_campus_building(tags: dict[str, str]) -> bool:
    operator = (tags.get("operator") or "").lower()
    return "cal dining" in operator or "uc berkeley" in operator or "university of california" in operator


def dedupe(records: Iterable[RestaurantRecord], radius_m: float = 60.0) -> list[RestaurantRecord]:
    """Merge records with the same normalized name within ``radius_m`` and assign unique ids."""
    kept: list[RestaurantRecord] = []
    for record in records:
        key = normalize_name(record.name)
        match = next(
            (
                k for k in kept
                if normalize_name(k.name) == key
                and haversine_m((float(k.latitude), float(k.longitude)), (float(record.latitude), float(record.longitude))) <= radius_m
            ),
            None,
        )
        if match is None:
            kept.append(record)
            continue
        for field in ("address", "website_url", "phone", "opening_hours", "menu_url", "brand"):
            if getattr(match, field) is None and getattr(record, field) is not None:
                setattr(match, field, getattr(record, field))
        match.social = {**record.social, **match.social}
        match.cuisine = sorted(set(match.cuisine) | set(record.cuisine))
        match.provenance.extend(record.provenance)
        match.external_ids.setdefault("osm_alt", record.external_ids.get("osm", ""))

    seen: dict[str, int] = {}
    for record in sorted(kept, key=lambda r: (r.id, r.external_ids.get("osm", ""))):
        base = record.id
        if base in seen:
            seen[base] += 1
            suffix = slugify(record.address.split(",")[0]) if record.address else str(seen[base])
            record.id = f"{base}-{suffix}"
            if record.id in seen:
                record.id = f"{record.id}-{seen[base]}"
        seen.setdefault(record.id, 0)
    return sorted(kept, key=lambda r: r.id)


def load_snapshot(path) -> dict[str, Any]:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)
