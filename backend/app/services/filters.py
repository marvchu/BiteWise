from typing import Literal

from fastapi import HTTPException
from ingestion.catalog import DAY, TRUST, now
from pydantic import BaseModel, Field
from services.catalog import notices


class Filters(BaseModel):
    kind: Literal["meal", "snack", "side", "beverage", "unknown"] | None = None
    channel: Literal["pickup", "delivery", "dine_in"] | None = None
    cuisine: str | None = Field(None, max_length=100)
    max_miles: float | None = Field(None, ge=0, le=100)
    open_now: bool = False
    verified_days: int | None = Field(None, ge=1, le=14)
    reliability: Literal["official", "reviewed", "third_party", "community"] | None = (
        None
    )
    special: Literal["any", "student_discount", "happy_hour", "free_item"] | None = None


def filter_items(db, items, filters, coords):
    f = filters or Filters()
    if f.max_miles is not None and not coords:
        raise HTTPException(422, "Location required for radius")
    eligible = None
    if f.special:
        eligible = {
            (d["location_id"], d["channel"])
            for d in notices(db)[0]
            if f.special == "any" or d["deal_type"] == f.special
        }
    cutoff = now() - DAY * (f.verified_days or 14)
    return [
        m
        for m in items
        if (not f.kind or m.kind == f.kind)
        and (m.channel == f.channel if f.channel else m.channel != "delivery")
        and (not f.cuisine or f.cuisine.casefold() == (m.cuisine or "").casefold())
        and (not f.open_now or m.open_now)
        and (not f.reliability or f.reliability == m.reliability)
        and (
            not f.verified_days
            or m.last_checked
            and m.last_checked.timestamp() >= cutoff
        )
        and (
            f.max_miles is None
            or m.distance_miles is not None
            and m.distance_miles <= f.max_miles
        )
        and (eligible is None or m.location and (m.location.id, m.channel) in eligible)
    ]


def recommended(m):
    # Tie-breakers stay deterministic. These weights do not alter displayed dollars.
    return (
        m.kind != "meal",
        m.conflicting_sources,
        m.price
        + (m.distance_miles or 0) * 2
        + (3 - TRUST.get(m.reliability, 0)) * 0.75
        + ((now() - m.last_checked.timestamp()) / DAY * 0.1 if m.last_checked else 2)
        - (0.5 if m.open_now else 0),
        m.id,
    )
