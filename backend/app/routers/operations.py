"""Private operational API. No credentials in query strings or responses."""

import base64
import os
import secrets

from db.session import get_db
from fastapi import APIRouter, Depends, Header, HTTPException, Response
from ingestion.catalog import (
    DAY,
    Contract,
    Name,
    Registration,
    ingest,
    lock,
    now,
    register,
    save,
)
from ingestion.jobs import cancel, enqueue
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
from pydantic import Field
from services.catalog import history
from services.health import report
from sqlalchemy.orm import Session


def authorize(authorization: str = Header("")):
    key = os.getenv("BITEWISE_ADMIN_TOKEN", "")
    if len(key) < 32 or not secrets.compare_digest(
        authorization.encode(), ("Bearer " + key).encode()
    ):
        raise HTTPException(403, "Admin access required")


router = APIRouter(
    prefix="/ops", dependencies=[Depends(authorize)], tags=["operations"]
)


def require(db, model, identifier):
    row = db.get(model, identifier)
    if not row:
        raise HTTPException(404, "Record missing")
    return row


@router.get("/report")
def dashboard(response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    return report(db)


@router.get("/history/{item_id}")
def series(item_id: int, db: Session = Depends(get_db)):
    return history(db, item_id)


@router.get("/evidence/{identifier}")
def evidence(identifier: int, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    e = require(db, Evidence, identifier)
    s = require(db, Source, e.source_id)
    return dict(
        url=s.url,
        submission=s.submission_id,
        method=e.method,
        observed=e.observed,
        support=e.support,
    )


@router.get("/submission/{identifier}")
def submission(identifier: int, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    sub = require(db, Submission, identifier)
    return dict(
        id=sub.id,
        status=sub.status,
        details=sub.details,
        restaurant=sub.restaurant_id,
        ownership=sub.ownership_id,
        photo=base64.b64encode(sub.photo).decode() if sub.photo else None,
    )


class Decision(Contract):
    reason: Name
    until: int | None = None
    challenge: str | None = Field(None, max_length=32)


def audit(db, d, action, identifier, sub=None, source=None):
    save(
        db,
        Review(
            reason=action,
            source_id=source,
            submission_id=sub,
            details={"record": identifier, "until": d.until},
            created=now(),
            resolved=now(),
            decision=d.reason,
            status="resolved",
        ),
    )


@router.post("/{entity}/{identifier}/{action}")
def decide(
    entity: str,
    identifier: int,
    action: str,
    d: Decision,
    db: Session = Depends(get_db),
):
    lock(db)
    sub_id = source_id = None
    if entity == "source" and action in ("enable", "disable", "resume", "refresh"):
        s = require(db, Source, identifier)
        source_id = s.id
        if (
            action == "enable"
            and s.submission_id
            and require(db, Submission, s.submission_id).status != "approved"
        ):
            raise HTTPException(409, "Submission no longer approved")
        if action == "refresh":
            if not s.permitted or not s.enabled:
                raise HTTPException(409, "Permission required")
            enqueue(db, s, now())
        elif action == "resume":
            if s.submission_id or s.adapter == "listed_v1" or not s.enabled:
                raise HTTPException(409, "Cannot poll this source")
            s.permitted = True
            s.due = now()
        else:
            if (
                action == "enable"
                and db.query(Review)
                .filter_by(source_id=s.id, reason="duplicate branch")
                .filter(Review.status != "approved")
                .first()
            ):
                raise HTTPException(409, "Review duplicate first")
            s.enabled = action == "enable"
            if not s.enabled:
                s.permitted = False
                j = db.query(Job).filter_by(active=s.id).first()
                if j:
                    cancel(db, j, now())
    elif entity == "job" and action in ("cancel", "retry"):
        j = require(db, Job, identifier)
        s = require(db, Source, j.source_id)
        source_id = s.id
        if action == "cancel" and j.active:
            cancel(db, j, now())
            s.due = now() + s.interval
        elif (
            action == "retry"
            and j.state == "failed"
            and s.enabled
            and not s.submission_id
        ):
            s.permitted = True
            enqueue(db, s, now())
        else:
            raise HTTPException(409, "Invalid job transition")
    elif entity == "branch" and action in ("close", "reopen", "open"):
        b = require(db, Branch, identifier)
        if action == "open" and (not d.until or not now() < d.until <= now() + DAY):
            raise HTTPException(
                422, "Provide an evidenced closing time within 24 hours"
            )
        b.open_until = d.until if action == "open" else None
        b.hours_evidence = d.reason
        b.closed = action == "close"
    elif entity == "submission" and action in ("approve", "reject", "revoke"):
        sub = require(db, Submission, identifier)
        sub_id = sub.id
        if sub.status != ("approved" if action == "revoke" else "pending"):
            raise HTTPException(409, "Already decided")
        if (
            action == "approve"
            and sub.ownership_id
            and require(db, Submission, sub.ownership_id).status != "approved"
        ):
            raise HTTPException(409, "Ownership revoked")
        if action == "approve" and sub.kind == "ownership":
            if sub.created < now() - 14 * DAY or not secrets.compare_digest(
                sub.proof_hash[:16].encode(), (d.challenge or "").encode()
            ):
                raise HTTPException(
                    403,
                    "Obtain the current challenge from an independent restaurant contact",
                )
        sub.status = {"approve": "approved", "reject": "rejected", "revoke": "revoked"}[
            action
        ]
        if action == "revoke":
            ids = [sub.id]
            for child in db.query(Submission).filter_by(ownership_id=sub.id):
                child.status = "revoked"
                ids.append(child.id)
            for s in db.query(Source).filter(Source.submission_id.in_(ids)):
                s.enabled = False
    elif entity == "review" and action in ("approve", "reject"):
        r = require(db, Review, identifier)
        if r.status != "pending":
            raise HTTPException(409, "Already reviewed")
        source_id = r.source_id
        if r.reason in ("offer review", "price review"):
            obj = (
                require(db, Notice, r.details["notice"])
                if r.reason == "offer review"
                else db.query(Observation)
                .filter_by(evidence_id=r.evidence_id, variant_id=r.details["variant"])
                .one()
            )
            if obj.status not in ("pending", "community_reported"):
                raise HTTPException(409, "Review the conflicting evidence separately")
            obj.status = (
                ("unavailable" if r.details.get("removed") else "source_verified")
                if action == "approve"
                else "rejected"
            )
            if obj.status == "source_verified" and r.reason == "price review":
                s = require(db, Source, r.source_id)
                s.verified_price = max(
                    s.verified_price or 0, require(db, Evidence, r.evidence_id).observed
                )
        elif r.reason in ("branch availability", "branch metadata"):
            if action == "approve":
                b = require(db, Branch, r.details["branch"])
                if r.reason == "branch availability":
                    until = r.details.get("open_until")
                    if until and not now() < until <= now() + DAY:
                        raise HTTPException(409, "Stale hours")
                    if r.details.get("closed") is not None:
                        b.closed = r.details["closed"]
                    b.open_until = until
                    b.hours_evidence = f"Evidence {r.evidence_id}"
                else:
                    b.cuisine = r.details["cuisine"] or b.cuisine
                    b.neighborhood = r.details["neighborhood"] or b.neighborhood
        elif r.reason == "duplicate branch":
            require(db, Source, r.source_id).enabled = action == "approve"
        elif action == "approve" and r.reason not in (
            "source conflict",
            "similar item",
            "suspicious change",
        ):
            raise HTTPException(409, "Invalid facts require new evidence")
        r.status = "approved" if action == "approve" else "rejected"
        r.decision = d.reason
        r.resolved = now()
    elif entity == "notice" and action == "withdraw":
        require(db, Notice, identifier).status = "unavailable"
    else:
        raise HTTPException(400, "Unknown action")
    audit(db, d, entity + " " + action, identifier, sub_id, source_id)
    db.commit()
    return {"saved": True}


class Correction(Contract):
    registration: Registration
    snapshot: dict = Field(max_length=20)
    reason: Name


@router.post("/publish")
def publish(change: Correction, db: Session = Depends(get_db)):
    try:
        s = register(db, change.registration.model_dump())
        e = ingest(db, s.id, change.snapshot, "operator_review")
        audit(
            db, Decision(reason=change.reason), "correct", e.id, s.submission_id, s.id
        )
        db.commit()
        return {"evidence": e.id}
    except (ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(
            422, "Check source registration, approval and evidence"
        ) from exc
