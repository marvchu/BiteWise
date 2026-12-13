from collections import Counter, defaultdict

from ingestion.catalog import DAY, TRUST, now
from models import Location, MenuItem, Restaurant
from models.catalog import (
    Attempt,
    Branch,
    Evidence,
    Job,
    Notice,
    Observation,
    Review,
    Source,
    Submission,
    Variant,
)
from services.catalog import VISIBLE, notices, prices
from sqlalchemy import func, text
from sqlalchemy.orm import defer


def report(db):
    at = now()
    live = [m for m in prices(db, at=at) if m.verification_status in VISIBLE]
    meals = [m for m in live if m.kind == "meal" and m.channel != "delivery"]
    deals, events = notices(db, at)
    sources = db.query(Source).order_by(Source.id).all()
    providers = {s.id: s.provider for s in sources}
    branches = db.query(Branch, Location).join(Location).all()
    reliable = {
        s.branch_id
        for s in sources
        if s.enabled
        and s.adapter != "listed_v1"
        and s.topic == "menu"
        and TRUST[s.reliability] >= 2
    }
    menu_branches = {s.branch_id for s in sources if s.enabled and s.topic == "menu"}
    covered = set()
    neighborhoods = defaultdict(Counter)
    for b, location in branches:
        area = neighborhoods[b.neighborhood or "Unknown"]
        area["branches"] += 1
        if b.id in reliable:
            area["covered"] += 1
            covered.add(location.restaurant_id)
    total = db.query(Restaurant).count()
    jobs = db.query(Job).order_by(Job.id.desc()).limit(500).all()
    attempts = db.query(Attempt).filter(Attempt.job_id.in_([j.id for j in jobs])).all()
    extractions = sum(a.outcome == "succeeded" for a in attempts)
    extraction_errors = sum(
        a.error in ("extraction failed", "invalid snapshot", "no usable facts")
        for a in attempts
    )
    states = Counter(j.state for j in jobs)
    failures = Counter()
    per_source = defaultdict(Counter)
    for j in jobs:
        counts = per_source[j.source_id]
        counts["attempts"] += j.attempts
        counts["retries"] += max(j.attempts - 1, 0)
        counts["failed_jobs"] += int(j.state == "failed")
        counts["jobs"] += 1
        counts["bytes_last_attempts"] += j.bytes_read or 0
        if j.state == "failed":
            failures[providers[j.source_id]] += 1
    for c in per_source.values():
        c["failure_fraction"] = c["failed_jobs"] / c["jobs"]
    reasons = dict(
        db.query(Review.reason, func.count())
        .filter_by(status="pending")
        .group_by(Review.reason)
    )
    growth = Counter()
    for t, count in (
        db.query(Evidence.observed, func.count(Observation.id))
        .join(Observation)
        .group_by(Evidence.observed)
    ):
        growth[time_month(t)] += count
    recurring = (
        db.query(
            Notice.title, Evidence.source_id, func.count(func.distinct(Notice.starts))
        )
        .join(Evidence)
        .filter(Notice.status.in_(VISIBLE), Notice.kind != "event")
        .group_by(Notice.title, Evidence.source_id)
        .having(func.count(func.distinct(Notice.starts)) > 1)
    )
    final = states["failed"] + states["succeeded"] + states["unchanged"]
    size = (
        db.scalar(text("select pg_database_size(current_database())"))
        if db.get_bind().dialect.name == "postgresql"
        else None
    )
    trends = price_trends(db, live, at)
    return dict(
        price_trends=trends[:100],
        metrics=dict(
            restaurants=total,
            with_reliable_menu=len(covered),
            without_menu=total
            - len(
                {
                    location.restaurant_id
                    for b, location in branches
                    if b.id in menu_branches
                }
            ),
            without_reliable_menu=total - len(covered),
            extracted_items=db.query(MenuItem).count(),
            valid_prices=len(live),
            preview_observations=db.query(Observation)
            .filter_by(status="listed")
            .count(),
            recent_decreases=sum(row["delta_cents"] < 0 for row in trends),
            recent_increases=sum(row["delta_cents"] > 0 for row in trends),
            **{
                f"meals_under_{cap}": sum(m.price < cap for m in meals)
                for cap in (5, 10, 15)
            },
            promotions=len(deals),
            student_discounts=sum(d["deal_type"] == "student_discount" for d in deals),
            upcoming_events=sum(e["starts_at"].timestamp() > at for e in events),
            stale_observations=db.query(Observation)
            .filter(Observation.expires <= at)
            .count(),
            conflicts=reasons.get("source conflict", 0)
            + reasons.get("conflicting duplicate", 0),
            duplicate_candidates=reasons.get("duplicate branch", 0)
            + reasons.get("similar item", 0),
            pending_reviews=sum(reasons.values()),
            pending_submissions=db.query(Submission)
            .filter_by(status="pending")
            .count(),
            running_jobs=db.query(Job).filter_by(state="running").count(),
            successful_refreshes=states["succeeded"] + states["unchanged"],
            failed_jobs=states["failed"],
            retries=sum(c["retries"] for c in per_source.values()),
            attempt_time_ms=sum(a.duration_ms or 0 for a in attempts),
            extraction_time_ms=sum(a.extraction_ms or 0 for a in attempts),
            bytes_received=sum(a.bytes_read or 0 for a in attempts),
            extraction_success_fraction=extractions / (extractions + extraction_errors)
            if extractions + extraction_errors
            else None,
            refresh_success_fraction=(states["succeeded"] + states["unchanged"]) / final
            if final
            else None,
            database_bytes=size,
        ),
        neighborhood_coverage=neighborhoods,
        monthly_observations=growth,
        job_states=states,
        provider_failures=failures,
        source_activity=per_source,
        recurring_candidates=[
            dict(title=t, source_id=s, windows=n) for t, s, n in recurring.limit(100)
        ],
        sources=[
            dict(
                id=s.id,
                provider=s.provider,
                external_id=s.external_id,
                enabled=s.enabled,
                permitted=s.permitted,
                branch=s.branch_id,
                attempted=s.attempted,
                fetched=s.fetched,
                changed=s.changed,
                extracted=s.extracted,
                verified_price=s.verified_price,
                due=s.due,
            )
            for s in sources
        ],
        jobs=[
            dict(
                id=j.id,
                source=j.source_id,
                state=j.state,
                error=j.error,
                attempts=j.attempts,
                created=j.created,
                ms=j.duration_ms,
                extraction_ms=j.extraction_ms,
            )
            for j in jobs[:50]
        ],
        reviews=[
            dict(
                id=r.id,
                reason=r.reason,
                source=r.source_id,
                evidence=r.evidence_id,
                details=r.details,
            )
            for r in db.query(Review)
            .filter_by(status="pending")
            .order_by(Review.id)
            .limit(100)
        ],
        submissions=[
            dict(
                id=s.id,
                role=s.role,
                kind=s.kind,
                restaurant_id=s.restaurant_id,
                ownership_id=s.ownership_id,
            )
            for s in db.query(Submission)
            .options(defer(Submission.photo))
            .filter_by(status="pending")
            .order_by(Submission.id)
            .limit(100)
        ],
        evidence=[
            dict(id=e.id, source=e.source_id, observed=e.observed)
            for e in db.query(Evidence)
            .options(defer(Evidence.support))
            .order_by(Evidence.id.desc())
            .limit(50)
        ],
    )


def time_month(t):
    from datetime import datetime, timezone

    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m")


def price_trends(db, live, at):
    """Compare last two verified prices within one series, never across channels."""
    active = {
        (m.id, m.source_id)
        for m in live
        if m.kind == "meal" and not m.conflicting_sources
    }
    series = (
        db.query(
            Variant.item_id.label("item"),
            Evidence.source_id.label("source"),
            Evidence.observed.label("observed"),
            Observation.cents.label("base"),
            Observation.required_cents.label("required"),
            Observation.status.label("status"),
            func.row_number()
            .over(
                partition_by=(Observation.variant_id, Evidence.source_id),
                order_by=(Evidence.observed.desc(), Evidence.id.desc()),
            )
            .label("position"),
        )
        .select_from(Observation)
        .join(Evidence)
        .join(Variant, Variant.id == Observation.variant_id)
        .filter(Observation.status.in_((*VISIBLE, "unavailable", "conflicting")))
        .subquery()
    )
    pairs = defaultdict(list)
    for row in (
        db.query(series).filter(series.c.position <= 2).order_by(series.c.position)
    ):
        if (row.item, row.source) in active:
            pairs[row.item, row.source].append(row)
    trends = []
    for (item, source), values in pairs.items():
        if len(values) != 2:
            continue
        new, old = values
        if (
            old.status not in VISIBLE
            or new.observed <= old.observed
            or new.observed < at - 7 * DAY
        ):
            continue
        delta = new.base + new.required - old.base - old.required
        if delta:
            trends.append(
                dict(item=item, source=source, observed=new.observed, delta_cents=delta)
            )
    return sorted(trends, key=lambda row: row["observed"], reverse=True)
