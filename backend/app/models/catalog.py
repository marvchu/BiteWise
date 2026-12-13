"""Immutable observations and operational records. All time columns are UTC Unix seconds."""

from db.base import Base
from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)


def key():
    return Column(Integer, primary_key=True)


def ref(table, optional=False):
    return Column(Integer, ForeignKey(table + ".id"), nullable=optional, index=True)


def stamp(required=False):
    return Column(BigInteger, nullable=not required)


def label():
    return Column(String(255), nullable=False)


class Branch(Base):
    __tablename__ = "catalog_branches"
    id = key()
    location_id = ref("locations")
    identity = Column(String(64), nullable=False, unique=True)
    phone = Column(String(30))
    domain = Column(String(255))
    neighborhood = Column(String(100))
    cuisine = Column(String(100))
    closed = Column(Boolean, nullable=False, default=False)
    open_until = stamp()
    hours_evidence = Column(Text)
    __table_args__ = (UniqueConstraint("location_id"),)


class Submission(Base):
    __tablename__ = "submissions"
    id = key()
    restaurant_id = ref("restaurants", True)
    role = label()
    kind = label()
    details = Column(JSON, nullable=False)
    fingerprint = Column(String(64), unique=True, nullable=False)
    photo = Column(LargeBinary)
    status = Column(String(32), nullable=False, index=True, default="pending")
    created = stamp(True)
    ownership_id = ref("submissions", True)
    proof_hash = Column(String(64))
    __table_args__ = (
        CheckConstraint("role in ('community','restaurant')"),
        CheckConstraint("status in ('pending','approved','rejected','revoked')"),
    )


class Source(Base):
    __tablename__ = "catalog_sources"
    id = key()
    branch_id = ref("catalog_branches", True)
    submission_id = ref("submissions", True)
    provider = label()
    external_id = label()
    url = Column(String(2048), nullable=False)
    kind = label()
    reliability = label()
    topic = label()
    channel = label()
    enabled = Column(Boolean, nullable=False, default=True)
    permitted = Column(Boolean, nullable=False, default=False)
    interval = Column(Integer, nullable=False)
    throttle = Column(Integer, nullable=False, default=3600)
    due = Column(BigInteger, index=True)
    attempted = stamp()
    fetched = stamp()
    changed = stamp()
    extracted = stamp()
    verified_price = stamp()
    failures = Column(Integer, nullable=False, default=0)
    etag = Column(Text)
    modified = Column(Text)
    digest = Column(String(64))
    version = Column(Integer, nullable=False, default=0)
    adapter = label()
    __table_args__ = (
        UniqueConstraint("provider", "external_id"),
        CheckConstraint("interval >= 3600 AND throttle >= 300"),
        CheckConstraint(
            "reliability in ('official','reviewed','community','third_party')"
        ),
        CheckConstraint("channel in ('pickup','dine_in','delivery','unknown')"),
    )


class Evidence(Base):
    __tablename__ = "source_evidence"
    id = key()
    source_id = ref("catalog_sources")
    digest = Column(String(64), nullable=False)
    observed = Column(BigInteger, nullable=False, index=True)
    method = label()
    support = Column(JSON, nullable=False)
    version = Column(Integer, nullable=False)
    __table_args__ = (UniqueConstraint("source_id", "digest", "observed"),)


class Category(Base):
    __tablename__ = "menu_categories"
    id = key()
    name = Column(String(100), unique=True, nullable=False)


class Variant(Base):
    __tablename__ = "item_variants"
    id = key()
    branch_id = ref("catalog_branches")
    item_id = ref("menu_items")
    category_id = ref("menu_categories")
    identity = Column(String(64), unique=True, nullable=False)
    portion = label()
    kind = label()
    channel = label()
    __table_args__ = (
        UniqueConstraint("item_id"),
        CheckConstraint("kind in ('meal','side','snack','beverage','addon','unknown')"),
    )


class Observation(Base):
    __tablename__ = "price_observations"
    id = key()
    variant_id = ref("item_variants")
    evidence_id = ref("source_evidence")
    cents = Column(Integer, nullable=False)
    required_cents = Column(Integer, nullable=True)
    maximum = Column(Integer)
    calories = Column(Integer)
    calories_max = Column(Integer)
    restrictions = Column(Text)
    expires = Column(BigInteger, nullable=False, index=True)
    status = label()
    __table_args__ = (
        UniqueConstraint("variant_id", "evidence_id"),
        CheckConstraint(
            "cents between 1 and 10000 AND (maximum IS NULL OR maximum between cents and 10000)",
            name="listed_price_bounds",
        ),
        CheckConstraint(
            "cents > 0 and required_cents >= 0 and cents + required_cents <= 10000"
        ),
        CheckConstraint(
            "maximum is null or (maximum >= cents and maximum + required_cents <= 10000)"
        ),
        CheckConstraint("calories is null or calories between 0 and 5000"),
        CheckConstraint(
            "calories_max is null or (calories is not null and calories_max between calories and 5000)"
        ),
    )

    @property
    def displayed_cents(self):
        return (
            self.cents
            if self.required_cents is None
            else self.cents + self.required_cents
        )


class Notice(Base):
    __tablename__ = "offers_events"
    id = key()
    evidence_id = ref("source_evidence")
    identity = Column(String(64), nullable=False, index=True)
    title = label()
    kind = label()
    host = Column(String(255))
    venue = Column(String(500))
    restrictions = Column(Text, nullable=False)
    cents = Column(Integer)
    starts = stamp(True)
    ends = Column(BigInteger, nullable=False, index=True)
    status = label()
    __table_args__ = (
        UniqueConstraint("identity", "evidence_id"),
        CheckConstraint("ends > starts"),
        CheckConstraint("cents is null or cents between 0 and 10000"),
    )


class Review(Base):
    __tablename__ = "verification_records"
    id = key()
    evidence_id = ref("source_evidence", True)
    submission_id = ref("submissions", True)
    source_id = ref("catalog_sources", True)
    reason = label()
    details = Column(JSON, nullable=False)
    status = Column(String(32), index=True, nullable=False, default="pending")
    created = stamp(True)
    resolved = stamp()
    decision = Column(Text)


class Job(Base):
    __tablename__ = "ingestion_jobs"
    id = key()
    source_id = ref("catalog_sources")
    active = Column(Integer, unique=True)
    state = Column(String(32), nullable=False, index=True)
    created = stamp(True)
    ready = Column(BigInteger, nullable=False, index=True)
    started = stamp()
    finished = stamp()
    lease = stamp()
    attempts = Column(Integer, nullable=False, default=0)
    error = Column(String(255))
    duration_ms = Column(Integer)
    extraction_ms = Column(Integer)
    bytes_read = Column(Integer)
    __table_args__ = (
        CheckConstraint("active is null or active = source_id"),
        Index("queue_ready", "state", "ready"),
    )


class Quota(Base):
    __tablename__ = "submission_limits"
    id = Column(String(64), primary_key=True)
    expires = stamp(True)
    count = Column(Integer, nullable=False)


class Attempt(Base):
    __tablename__ = "refresh_attempts"
    id = key()
    job_id = ref("ingestion_jobs")
    number = Column(Integer, nullable=False)
    started = stamp(True)
    finished = stamp()
    outcome = label()
    error = Column(String(255))
    duration_ms = Column(Integer)
    extraction_ms = Column(Integer)
    bytes_read = Column(Integer)
    __table_args__ = (
        UniqueConstraint("job_id", "number"),
        CheckConstraint("number between 1 and 3"),
    )
