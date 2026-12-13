"""Berkeley geography helpers: neighborhoods and walking time from campus.

Neighborhood boxes are deliberately coarse, hand-drawn approximations used for
coverage reporting and prioritization, not for addresses.
"""

from __future__ import annotations

import math
import re
import unicodedata
from typing import Optional

# Sather Gate, the conventional center of campus foot traffic.
CAMPUS_CENTER = (37.8703, -122.2595)

# (name, min_lat, max_lat, min_lon, max_lon); first match wins, so order matters.
NEIGHBORHOODS: list[tuple[str, float, float, float, float]] = [
    ("Campus", 37.8695, 37.8765, -122.2660, -122.2505),
    ("Southside / Telegraph", 37.8620, 37.8695, -122.2625, -122.2480),
    ("Downtown", 37.8645, 37.8745, -122.2740, -122.2625),
    ("Northside", 37.8745, 37.8830, -122.2665, -122.2530),
    ("North Shattuck", 37.8745, 37.8900, -122.2750, -122.2665),
    ("University Ave", 37.8655, 37.8740, -122.3000, -122.2740),
    ("Elmwood / College Ave", 37.8490, 37.8620, -122.2600, -122.2450),
    ("South Shattuck / Adeline", 37.8460, 37.8645, -122.2800, -122.2600),
    ("Solano / Thousand Oaks", 37.8830, 37.8950, -122.2900, -122.2650),
    ("West Berkeley / 4th St", 37.8450, 37.8800, -122.3100, -122.2850),
]

PRIORITY_NEIGHBORHOODS = {"Campus", "Southside / Telegraph", "Downtown", "Northside", "North Shattuck", "University Ave"}

NON_BERKELEY_CITIES = {"oakland", "albany", "emeryville", "piedmont", "kensington", "el cerrito"}


def haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    d = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6_371_000 * math.asin(math.sqrt(d))


def walk_minutes_from_campus(lat: float, lon: float) -> int:
    """Approximate walking minutes from Sather Gate: straight line x1.25 detour at 80 m/min."""
    return max(1, round(haversine_m(CAMPUS_CENTER, (lat, lon)) * 1.25 / 80))


def neighborhood_for(lat: float, lon: float) -> Optional[str]:
    for name, lat0, lat1, lon0, lon1 in NEIGHBORHOODS:
        if lat0 <= lat <= lat1 and lon0 <= lon <= lon1:
            return name
    return None


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return text or "unnamed"


def normalize_name(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"&", " and ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text)
    text = re.sub(r"\b(the|restaurant|cafe|caffe|berkeley)\b", " ", text)
    return " ".join(text.split())
