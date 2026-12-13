from collections import Counter, defaultdict

from ingestion.catalog import TRUST, now
from models import Location, MenuItem, Restaurant
from models.catalog import (
    Branch,
    Evidence,
    Job,
    Notice,
    Observation,
    Review,
    Source,
    Submission,
)
from services.catalog import VISIBLE, notices, prices
from sqlalchemy import func, text


def report(db):
    at = now()
    live = list(prices(db, at=at))
    meals = [m for m in live if m.kind == "meal" and m.channel != "delivery"]
    deals, events = notices(db, at)
    sources = db.query(Source).order_by(Source.id).all()
    providers = {s.id: s.provider for s in sources}
    branches = db.query(Branch, Location).join(Location).all()
    reliable = {
        s.branch_id
        for s in sources
        if s.enabled and s.topic == "menu" and TRUST[s.reliability] >= 2
    }
    covered = set()
    neighborhoods = defaultdict(Counter)
    for b, l in branches:
        area = neighborhoods[b.neighborhood or "Unknown"]
        area["branches"] += 1
        if b.id in reliable:
            area["covered"] += 1
            covered.add(l.restaurant_id)
    total = db.query(Restaurant).count()
    jobs = db.query(Job).order_by(Job.id.desc()).limit(500).all()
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
    return dict(
        metrics=dict(
            restaurants=total,
            with_reliable_menu=len(covered),
            without_reliable_menu=total - len(covered),
            extracted_items=db.query(MenuItem).count(),
            valid_prices=len(live),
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
            running_jobs=states["running"],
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
            .filter_by(status="pending")
            .order_by(Submission.id)
            .limit(100)
        ],
        evidence=[
            dict(id=e.id, source=e.source_id, observed=e.observed)
            for e in db.query(Evidence).order_by(Evidence.id.desc()).limit(50)
        ],
    )


def time_month(t):
    from datetime import datetime, timezone

    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m")
