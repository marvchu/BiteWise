"""Registration is privileged. Adapters supply facts, never trust levels."""

import hashlib
import json
import re
import time
import unicodedata
from decimal import Decimal
from difflib import SequenceMatcher
from typing import Annotated, Literal
from urllib.parse import urlsplit

from models import Location, MenuItem, Restaurant
from models.catalog import (
    Branch,
    Category,
    Evidence,
    Notice,
    Observation,
    Review,
    Source,
    Submission,
    Variant,
)
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    StringConstraints,
    ValidationError,
)
from services.distance import distance_miles
from sqlalchemy import text
from sqlalchemy.orm import defer

DAY = 86400
INTERVAL = {
    "menu": 120,
    "promotion": 8,
    "event": 4,
    "daily": 24,
    "happy_hour": 72,
    "metadata": 720,
}
TRUST = {"official": 3, "reviewed": 2, "third_party": 1, "community": 0}
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
]
Channel = Literal["pickup", "dine_in", "delivery", "unknown"]


def now():
    return int(time.time())


def norm(s):
    return " ".join(unicodedata.normalize("NFKC", s).casefold().split())


def fingerprint(*parts):
    return hashlib.sha256(
        json.dumps(parts, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def lock(db):
    # Short writes only. Never hold while fetching a source.
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("select pg_advisory_xact_lock(17408312)"))


def save(db, obj):
    db.add(obj)
    db.flush()
    return obj


def flag(db, reason, source=None, evidence=None, **details):
    return save(
        db,
        Review(
            reason=reason,
            source_id=source.id if source else None,
            evidence_id=evidence.id if evidence else None,
            details=details,
            created=now(),
        ),
    )


class Contract(BaseModel):
    model_config = ConfigDict(
        extra="forbid", str_strip_whitespace=True, allow_inf_nan=False
    )


class Place(Contract):
    name: Name
    address: Name
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    phone: Name | None = Field(None, max_length=30)
    domain: Name | None = None
    neighborhood: Name | None = Field(None, max_length=100)
    cuisine: Name | None = Field(None, max_length=100)
    restaurant_id: int | None = None


class Registration(Contract):
    place: Place | None = None
    provider: Name
    external_id: Name
    url: str = Field("", max_length=2048)
    kind: Literal[
        "official_menu",
        "official_ordering",
        "announcement",
        "restaurant_submission",
        "student_photo",
        "campus",
        "third_party",
        "manual",
    ]
    reliability: Literal["official", "reviewed", "community", "third_party"]
    topic: Literal["menu", "promotion", "event", "daily", "happy_hour", "metadata"]
    channel: Channel
    permitted: bool = False
    interval: StrictInt | None = Field(None, ge=3600, le=90 * DAY)
    throttle: StrictInt = Field(3600, ge=300, le=90 * DAY)
    adapter: Name = "json"
    submission_id: int | None = None


def resolve_branch(db, p):
    identity = fingerprint(norm(p.name), norm(p.address))
    phone = re.sub(r"\D", "", p.phone or "") or None
    domain = norm(p.domain) if p.domain else None
    candidates = []
    for b, location, r in (
        db.query(Branch, Location, Restaurant)
        .join(Location, Location.id == Branch.location_id)
        .join(Restaurant, Restaurant.id == Location.restaurant_id)
    ):
        miles = distance_miles(
            p.latitude, p.longitude, float(location.latitude), float(location.longitude)
        )
        if b.identity == identity:
            if miles > 0.1 or (p.restaurant_id and p.restaurant_id != r.id):
                raise ValueError("branch coordinates or restaurant mismatch")
            return b, []
        if (
            miles < 0.08
            or norm(location.address) == norm(p.address)
            or (phone and phone == b.phone)
            or (domain and domain == b.domain)
        ) and (
            SequenceMatcher(None, norm(r.name), norm(p.name)).ratio() >= 0.78
            or (phone and phone == b.phone)
            or (domain and domain == b.domain)
        ):
            candidates.append(b.id)
    r = (
        db.get(Restaurant, p.restaurant_id)
        if p.restaurant_id
        else save(db, Restaurant(name=p.name))
    )
    if not r or norm(r.name) != norm(p.name):
        raise ValueError("restaurant mismatch")
    location = save(
        db,
        Location(
            restaurant_id=r.id,
            address=p.address,
            latitude=Decimal(str(p.latitude)),
            longitude=Decimal(str(p.longitude)),
        ),
    )
    return save(
        db,
        Branch(
            identity=identity,
            location_id=location.id,
            phone=phone,
            domain=domain,
            neighborhood=p.neighborhood,
            cuisine=p.cuisine,
        ),
    ), candidates


def register(db, data):
    spec = Registration.model_validate(data)
    url = urlsplit(spec.url)
    if (spec.url or not spec.submission_id) and (
        url.scheme != "https"
        or not url.hostname
        or url.username is not None
        or url.password is not None
        or "\\" in spec.url
    ):
        raise ValueError("public HTTPS evidence URL required")
    if spec.adapter == "review_only":
        raise ValueError("Review acquisition drafts before registration")
    if spec.adapter == "menu_watch" and spec.topic != "metadata":
        raise ValueError("Watch sources cannot publish prices")
    if spec.adapter == "listed_v1" and (
        spec.permitted
        or spec.channel != "unknown"
        or spec.topic != "menu"
        or spec.submission_id
    ):
        raise ValueError("Only offline menu listings are supported")
    if spec.topic != "event" and not spec.place:
        raise ValueError("location required")
    if spec.reliability == "official" and spec.kind not in (
        "official_menu",
        "official_ordering",
        "announcement",
        "campus",
    ):
        raise ValueError("invalid official source")
    if (
        spec.kind in ("student_photo", "restaurant_submission")
        and not spec.submission_id
    ):
        raise ValueError("approved submission required")
    lock(db)
    if spec.submission_id:
        sub = db.get(Submission, spec.submission_id)
        if (
            not sub
            or sub.status != "approved"
            or sub.kind == "ownership"
            or spec.permitted
            or spec.reliability == "official"
            or (spec.kind == "restaurant_submission" and sub.role != "restaurant")
            or (spec.kind == "student_photo" and not sub.photo)
        ):
            raise ValueError("invalid submission")
        if sub.restaurant_id and (
            not spec.place or sub.restaurant_id != spec.place.restaurant_id
        ):
            raise ValueError("submission restaurant mismatch")
    branch, candidates = resolve_branch(db, spec.place) if spec.place else (None, [])
    values = spec.model_dump(exclude={"place", "interval", "permitted", "throttle"})
    if not spec.url:
        values["url"] = f"urn:bitewise:submission:{spec.submission_id}"
    values["branch_id"] = branch.id if branch else None
    source = (
        db.query(Source)
        .filter_by(provider=spec.provider, external_id=spec.external_id)
        .first()
    )
    if source:
        if any(getattr(source, k) != v for k, v in values.items()):
            raise ValueError(
                "source identity changed, review before registering a new ID"
            )
        return source
    source = save(
        db,
        Source(
            **values,
            interval=spec.interval or INTERVAL[spec.topic] * 3600,
            permitted=spec.permitted,
            throttle=spec.throttle,
            due=now(),
            enabled=not candidates,
        ),
    )
    if candidates:
        flag(db, "duplicate branch", source, candidates=candidates)
    return source


class Fact(Contract):
    name: Name
    category: Name = Field(max_length=100)
    description: str | None = Field(None, max_length=2000)
    kind: Literal["meal", "snack", "side", "beverage", "addon", "unknown"]
    portion: str = Field("", max_length=255)
    price: str
    price_max: str | None = None
    currency: Literal["USD"]
    channel: Channel
    required_modifiers: list[str] = Field(max_length=50)
    complete: Literal[True]
    calories: StrictInt | None = Field(None, ge=0, le=5000)
    calories_max: StrictInt | None = Field(None, ge=0, le=5000)
    restrictions: str | None = Field(None, max_length=1000)
    expires: StrictInt | None = None
    removed: bool = False


class ListedFact(Fact):
    """An explicitly reviewed menu listing, without checkout information."""

    channel: Literal["unknown"]
    required_modifiers: None
    complete: Literal[False]
    price_max: None = None
    removed: Literal[False] = False


class Metadata(Contract):
    cuisine: Name | None = Field(None, max_length=100)
    neighborhood: Name | None = Field(None, max_length=100)
    closed: bool | None = Field(None, strict=True)
    open_until: StrictInt | None = None


class Offer(Contract):
    title: Name
    kind: Literal[
        "student_discount",
        "happy_hour",
        "fixed_price",
        "percent_off",
        "free_item",
        "bogo",
        "event",
    ]
    host: Name | None = None
    venue: Name | None = None
    restrictions: Name
    starts: StrictInt
    ends: StrictInt
    price: str | None = None
    currency: Literal["USD"] | None = None
    removed: bool = False


def money(value):
    if not re.fullmatch(r"\$?\d{1,3}(?:\.\d{1,2})?", value):
        raise ValueError("invalid USD format")
    cents = int(Decimal(value.lstrip("$")) * 100)
    if not 0 < cents <= 10000:
        raise ValueError("price outside supported range")
    return cents


def status(source):
    return {"community": "community_reported", "third_party": "pending"}.get(
        source.reliability, "source_verified"
    )


def record_price(db, s, e, row, b, location):
    listed = (
        s.adapter == "listed_v1"
        and s.kind == "official_menu"
        and s.reliability == "reviewed"
        and not s.permitted
    )
    f = (ListedFact if listed else Fact).model_validate(row)
    if len(norm(f.category)) > 100:
        raise ValueError("category too long")
    if (
        not b
        or s.topic != "menu"
        or f.channel != s.channel
        or (f.channel == "unknown" and not listed)
    ):
        raise ValueError("price scope mismatch")
    base = money(f.price)
    high = money(f.price_max) if f.price_max is not None else None
    required = None if listed else sum(map(money, f.required_modifiers))
    display = base if listed else base + required
    if (display if high is None else high + required) > 10000 or (high and high < base):
        raise ValueError("invalid price range")
    if f.calories_max is not None and (
        f.calories is None or f.calories_max < f.calories
    ):
        raise ValueError("invalid calorie range")
    if f.kind == "meal" and (
        base < 150
        or re.search(
            r"\b(add[ -]?on|extra|side|drink|supplement)\b",
            norm(f.name + " " + f.category),
        )
    ):
        raise ValueError("possible modifier or decimal error")
    expiry = min(
        e.observed + 14 * DAY,
        f.expires if f.expires is not None else e.observed + 14 * DAY,
    )
    if expiry <= now() or e.observed > now():
        raise ValueError("stale or future observation")
    key = fingerprint(b.id, norm(f.name), norm(f.portion), s.channel)
    v = db.query(Variant).filter_by(identity=key).first()
    if not v:
        if f.removed:
            raise ValueError("unknown withdrawal")
        cat = db.query(Category).filter_by(name=norm(f.category)).first() or save(
            db, Category(name=norm(f.category))
        )
        item = save(
            db,
            MenuItem(
                restaurant_id=location.restaurant_id,
                name=f.name,
                category=f.category,
                price=Decimal(display) / 100,
            ),
        )
        v = save(
            db,
            Variant(
                branch_id=b.id,
                item_id=item.id,
                identity=key,
                category_id=cat.id,
                portion=f.portion,
                kind=f.kind,
                channel=s.channel,
            ),
        )
        for other, name in (
            db.query(Variant, MenuItem.name)
            .join(MenuItem, MenuItem.id == Variant.item_id)
            .filter(
                Variant.branch_id == b.id,
                Variant.channel == s.channel,
                Variant.id != v.id,
            )
        ):
            if (
                norm(other.portion) == norm(f.portion)
                and SequenceMatcher(None, norm(name), norm(f.name)).ratio() > 0.88
            ):
                flag(db, "similar item", s, e, variants=[v.id, other.id])
    elif v.kind != f.kind:
        raise ValueError("category classification changed")
    existing = (
        db.query(Observation).filter_by(variant_id=v.id, evidence_id=e.id).first()
    )
    if existing:
        if (
            existing.cents,
            existing.required_cents,
            existing.maximum,
            existing.calories,
            existing.calories_max,
            existing.restrictions,
            existing.expires,
            existing.status == "unavailable",
        ) != (
            base,
            required,
            high,
            f.calories,
            f.calories_max,
            f.restrictions,
            expiry,
            f.removed,
        ):
            existing.status = "conflicting"
            raise ValueError("conflicting duplicate")
        return
    state = "unavailable" if f.removed and status(s) == "source_verified" else status(s)
    if listed:
        state = "listed"
    previous = (
        db.query(Observation, Evidence)
        .options(defer(Evidence.support))
        .join(Evidence)
        .filter(Observation.variant_id == v.id)
        .order_by(Evidence.observed.desc(), Evidence.id.desc())
    )
    seen = set()
    for old, ev in previous:
        if old.status not in ("source_verified", "unavailable"):
            continue
        if ev.source_id in seen:
            continue
        seen.add(ev.source_id)
        if old.expires <= now() or old.status != "source_verified" or f.removed:
            continue
        before = old.displayed_cents
        after = display
        if ev.source_id == s.id and (
            max(before, after) >= 2 * min(before, after)
            or (ev.observed == e.observed and before != after)
        ):
            state = "pending"
            flag(
                db, "suspicious change", s, e, variant=v.id, before=before, after=after
            )
        elif ev.source_id != s.id and before != after:
            flag(db, "source conflict", s, e, variant=v.id, other=ev.id)
    save(
        db,
        Observation(
            variant_id=v.id,
            evidence_id=e.id,
            cents=base,
            required_cents=required,
            maximum=high,
            calories=f.calories,
            calories_max=f.calories_max,
            expires=expiry,
            status=state,
            restrictions=f.restrictions,
        ),
    )
    if state == "source_verified":
        s.verified_price = max(s.verified_price or 0, e.observed)
    if state in ("pending", "community_reported"):
        flag(db, "price review", s, e, variant=v.id, removed=f.removed)


def record_offer(db, s, e, row):
    f = Offer.model_validate(row)
    if (f.kind == "event") != (s.topic == "event") or s.topic in ("menu", "metadata"):
        raise ValueError("wrong source topic")
    if (
        f.starts <= 0
        or (s.topic == "happy_hour" and f.kind != "happy_hour")
        or (f.kind == "happy_hour" and f.ends - f.starts > DAY)
    ):
        raise ValueError("invalid offer scope or times")
    if f.kind == "event" and (not f.venue or not f.host or f.price is not None):
        raise ValueError("free event needs venue and host, no price")
    if (
        f.ends <= max(now(), f.starts)
        or e.observed < now() - 7 * DAY
        or f.ends > e.observed + 366 * DAY
    ):
        raise ValueError("invalid or expired window")
    if (f.price is not None and not f.currency) or (
        f.kind == "fixed_price" and f.price is None
    ):
        raise ValueError("missing promotion price or currency")
    identity = fingerprint(s.id, norm(f.title), f.kind, f.starts)
    prior = db.query(Notice).filter_by(identity=identity, evidence_id=e.id).first()
    if prior:
        prior.status = "conflicting"
        raise ValueError("duplicate offer")
    notice = save(
        db,
        Notice(
            identity=identity,
            evidence_id=e.id,
            status="unavailable"
            if f.removed and status(s) == "source_verified"
            else status(s),
            cents=money(f.price) if f.price is not None else None,
            **f.model_dump(exclude={"removed", "price", "currency"}),
        ),
    )
    if notice.status in ("pending", "community_reported"):
        flag(db, "offer review", s, e, notice=notice.id, removed=f.removed)


def ingest(db, source_id, payload, method="structured"):
    """Caller controls transaction. No inferred branch, currency or missing modifiers."""
    lock(db)
    s = db.get(Source, source_id, populate_existing=True)
    if not s or not s.enabled:
        raise ValueError("disabled or missing source")
    if not isinstance(payload, dict):
        raise ValueError("snapshot must be an object")
    observed = payload.get("observed")
    if s.submission_id:
        sub = db.get(Submission, s.submission_id)
        if sub.status != "approved" or observed != sub.details["observed"]:
            raise ValueError("submission observation mismatch")
    if s.topic == "menu" and "locations" in payload:
        locations = payload["locations"]
        if (
            not isinstance(locations, list)
            or len(locations) != 1
            or not isinstance(locations[0], dict)
            or not isinstance(locations[0].get("address"), str)
            or not isinstance(payload.get("address"), str)
            or norm(locations[0]["address"]) != norm(payload["address"])
        ):
            raise ValueError("split legacy snapshots by verified branch")
    rows = payload.get(
        {"menu": "menu_items", "metadata": "metadata"}.get(s.topic, "offers")
    )
    if (
        not isinstance(observed, int)
        or isinstance(observed, bool)
        or not 0 < observed <= now()
        or not isinstance(rows, list)
        or not 0 < len(rows) <= 1000
    ):
        raise ValueError("missing observation or incomplete extraction")
    if (
        len(json.dumps(payload)) > 2_000_000
        or not isinstance(payload.get("evidence"), str)
        or not payload["evidence"].strip()
    ):
        raise ValueError("missing evidence or oversized extraction")
    b = db.get(Branch, s.branch_id) if s.branch_id else None
    location = db.get(Location, b.location_id) if b else None
    if b and (
        not isinstance(payload.get("restaurant"), str)
        or not isinstance(payload.get("address"), str)
        or norm(payload.get("restaurant", ""))
        != norm(db.get(Restaurant, location.restaurant_id).name)
        or norm(payload.get("address", "")) != norm(location.address)
    ):
        raise ValueError("wrong restaurant or location")
    digest = fingerprint(payload)
    existing = (
        db.query(Evidence)
        .filter_by(source_id=s.id, digest=digest, observed=observed)
        .first()
    )
    if existing:
        return existing
    if method in ("structured", "operator_review"):
        s.version += 1
    e = save(
        db,
        Evidence(
            source_id=s.id,
            digest=digest,
            observed=observed,
            method=method,
            support=payload,
            version=s.version,
        ),
    )
    if s.topic == "metadata":
        if len(rows) != 1:
            raise ValueError("one branch per metadata snapshot")
        data = Metadata.model_validate(rows[0])
        if e.observed < now() - 31 * DAY:
            raise ValueError("stale metadata")
        if (
            not data.model_dump(exclude_none=True)
            or (data.closed and data.open_until is not None)
            or (
                data.open_until is not None
                and not now() < data.open_until <= now() + DAY
            )
        ):
            raise ValueError("invalid metadata")
        if data.closed is not None or data.open_until is not None:
            flag(
                db,
                "branch availability",
                s,
                e,
                branch=b.id,
                closed=data.closed,
                open_until=data.open_until,
            )
        if data.cuisine or data.neighborhood:
            flag(
                db,
                "branch metadata",
                s,
                e,
                branch=b.id,
                cuisine=data.cuisine,
                neighborhood=data.neighborhood,
            )
        s.extracted = now()
        return e
    for i, row in enumerate(rows):
        try:
            if s.topic == "menu":
                record_price(db, s, e, row, b, location)
            else:
                record_offer(db, s, e, row)
        except ValidationError as exc:
            flag(
                db,
                "invalid fields",
                s,
                e,
                index=i,
                fields=[str(err["loc"]) for err in exc.errors()][:10],
            )
        except ValueError as exc:
            flag(db, str(exc)[:255], s, e, index=i)
    s.extracted = now()
    return e
