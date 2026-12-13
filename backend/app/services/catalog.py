"""Publication policy shared by all public routes and the quality report."""

import os
from collections import defaultdict
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from ingestion.catalog import DAY, TRUST, now
from models import Location, MenuItem, Restaurant
from models.catalog import Branch, Evidence, Notice, Observation, Source, Variant
from schemas.locations import LocationSummary
from schemas.menu_items import MenuItem as Meal
from services.distance import nearest_location
from sqlalchemy import func
from sqlalchemy.orm import defer

VISIBLE = ("source_verified", "restaurant_confirmed")
PACIFIC = ZoneInfo("America/Los_Angeles")


def date(t):
    return datetime.fromtimestamp(t, timezone.utc)


def provenance(s, e, status):
    return dict(
        source_type=s.kind,
        source_id=s.id,
        source_url=None if s.submission_id else s.url,
        reliability=s.reliability,
        last_checked=date(e.observed),
        verification_status=status,
        availability_unconfirmed=True,
    )


def prices(db, coordinates=None, item_id=None, at=None):
    at = at or now()
    allowed = (
        (*VISIBLE, "listed")
        if os.getenv("BITEWISE_PREVIEW_LISTINGS") == "1"
        else VISIBLE
    )
    # A later removal or expired fact must not resurrect an older price.
    ranking = (
        db.query(
            Observation.id.label("oid"),
            func.row_number()
            .over(
                partition_by=(Observation.variant_id, Evidence.source_id),
                order_by=(Evidence.observed.desc(), Evidence.id.desc()),
            )
            .label("pos"),
        )
        .join(Evidence)
        .filter(
            Observation.status.in_((*allowed, "unavailable", "conflicting")),
            Evidence.observed <= at,
        )
    )
    if item_id is not None:
        ranking = ranking.join(Variant, Observation.variant_id == Variant.id).filter(
            Variant.item_id == item_id
        )
    latest = ranking.subquery()
    rows = (
        db.query(
            Observation,
            Evidence,
            Source,
            Variant,
            Branch,
            Location,
            Restaurant,
            MenuItem,
        )
        .select_from(Observation)
        .options(defer(Evidence.support))
        .join(latest, latest.c.oid == Observation.id)
        .join(Evidence, Evidence.id == Observation.evidence_id)
        .join(Source, Source.id == Evidence.source_id)
        .join(Variant, Variant.id == Observation.variant_id)
        .join(Branch, Branch.id == Variant.branch_id)
        .join(Location, Location.id == Branch.location_id)
        .join(Restaurant, Restaurant.id == Location.restaurant_id)
        .join(MenuItem, MenuItem.id == Variant.item_id)
        .filter(
            latest.c.pos == 1,
            Source.enabled,
            Branch.closed.is_(False),
            Source.branch_id == Branch.id,
            Source.channel == Variant.channel,
            MenuItem.restaurant_id == Restaurant.id,
            Observation.expires > at,
        )
    )
    groups = defaultdict(list)
    for row in rows:
        groups[row[3].id].append(row)
    for choices in groups.values():
        choices.sort(
            key=lambda row: (TRUST[row[2].reliability], row[1].observed, row[1].id),
            reverse=True,
        )
        o, e, s, v, b, location, r, i = choices[0]
        if o.status not in allowed:
            continue
        disagreements = [
            row
            for row in choices[1:]
            if row[0].status not in allowed
            or row[0].displayed_cents != o.displayed_cents
            or row[0].maximum != o.maximum
        ]
        conflict = bool(disagreements)
        if any(
            TRUST[x[2].reliability] == TRUST[s.reliability]
            and x[1].observed == e.observed
            for x in disagreements
        ):
            continue
        _, distance = nearest_location([location], coordinates)
        yield Meal(
            id=i.id,
            restaurant_id=r.id,
            restaurant_name=r.name,
            name=i.name + (f" ({v.portion})" if v.portion else ""),
            category=i.category,
            price=o.displayed_cents / 100,
            price_max=(o.maximum + o.required_cents) / 100
            if o.maximum and o.required_cents is not None
            else None,
            calories=o.calories,
            calories_max=o.calories_max,
            location=LocationSummary.model_validate(location, from_attributes=True),
            distance_miles=distance,
            channel=v.channel,
            kind=v.kind,
            cuisine=b.cuisine,
            restrictions=o.restrictions,
            open_now=True
            if b.open_until and b.open_until > at and b.hours_evidence
            else None,
            required_modifier_cents=o.required_cents,
            expires_at=date(o.expires),
            conflicting_sources=conflict,
            **provenance(s, e, o.status),
        )


def notices(db, at=None, today=False):
    at = at or now()
    deals, events = [], []
    seen = set()
    published = set()
    rows = (
        db.query(Notice, Evidence, Source, Branch, Location, Restaurant)
        .select_from(Notice)
        .options(defer(Evidence.support))
        .join(Evidence)
        .join(Source, Source.id == Evidence.source_id)
        .outerjoin(Branch, Branch.id == Source.branch_id)
        .outerjoin(Location, Location.id == Branch.location_id)
        .outerjoin(Restaurant, Restaurant.id == Location.restaurant_id)
        .filter(
            Source.enabled,
            Evidence.observed <= at,
            Evidence.observed > at - 7 * DAY,
            Notice.status.in_((*VISIBLE, "unavailable")),
        )
        .order_by(Evidence.observed.desc(), Evidence.id.desc())
    )
    for n, e, s, b, location, r in rows:
        if n.identity in seen:
            continue
        seen.add(n.identity)
        if n.status not in VISIBLE or n.ends <= at or (b and b.closed):
            continue
        key = (
            s.branch_id,
            n.title.casefold(),
            n.kind,
            n.starts,
            n.ends,
            n.host,
            n.venue,
            n.cents,
            n.restrictions,
            s.channel,
        )
        if key in published:
            continue
        published.add(key)
        common = dict(
            id=n.id,
            title=n.title,
            starts_at=date(n.starts),
            ends_at=date(n.ends),
            restrictions=n.restrictions,
            **provenance(s, e, n.status),
        )
        if n.kind == "event":
            if (
                today
                and date(n.starts).astimezone(PACIFIC).date()
                > date(at).astimezone(PACIFIC).date()
            ):
                continue
            events.append(dict(common, host_name=n.host, location_name=n.venue))
        elif n.starts <= at and r:
            deals.append(
                dict(
                    common,
                    restaurant_id=r.id,
                    restaurant_name=r.name,
                    location_id=location.id,
                    address=location.address,
                    deal_type=n.kind,
                    description=n.restrictions,
                    price_cents=n.cents,
                    channel=s.channel,
                )
            )
    return deals, sorted(events, key=lambda event: event["starts_at"])


def history(db, item_id):
    groups = defaultdict(list)
    rows = (
        db.query(Observation, Evidence, Source, Variant)
        .select_from(Observation)
        .options(defer(Evidence.support))
        .join(Evidence)
        .join(Source, Source.id == Evidence.source_id)
        .join(Variant, Variant.id == Observation.variant_id)
        .filter(
            Variant.item_id == item_id,
            Observation.status.in_((*VISIBLE, "unavailable")),
        )
        .order_by(Evidence.observed, Evidence.id)
    )
    for o, e, s, v in rows:
        series = groups[s.id]
        cents = o.cents + o.required_cents if o.status in VISIBLE else None
        prev = series[-1]["cents"] if series else None
        series.append(
            dict(
                observed=e.observed,
                cents=cents,
                channel=v.channel,
                source_id=s.id,
                change_cents=cents - prev
                if cents is not None and prev is not None
                else None,
            )
        )
    return [
        dict(
            points=series,
            always_under_ten=len(series) > 1
            and all(x["cents"] is not None and x["cents"] < 1000 for x in series),
        )
        for series in groups.values()
    ]
