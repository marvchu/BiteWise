from datetime import datetime
from typing import Optional

from schemas.locations import LocationSummary
from schemas.provenance import Provenance


class MenuItem(Provenance):
    """Raw menu item data, as it would come from the database."""

    kind: str | None = None
    cuisine: str | None = None
    channel: str | None = None
    open_now: bool | None = None
    required_modifier_cents: int | None = None
    expires_at: datetime | None = None
    conflicting_sources: bool = False
    id: int
    restaurant_id: int
    restaurant_name: Optional[str] = None
    name: str
    price: float
    price_max: Optional[float] = None
    category: Optional[str] = None
    calories: Optional[float] = None
    calories_max: Optional[float] = None
    distance_miles: Optional[float] = None
    location: Optional[LocationSummary] = None


class MenuItemWithMetrics(MenuItem):
    """Menu item enriched with computed value metrics.

    calories_per_dollar is None when price or calorie data is unavailable.
    """

    calories_per_dollar: Optional[float] = None
