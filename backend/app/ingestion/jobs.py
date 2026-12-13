"""Short transactions claim and finish jobs. Network work runs outside transactions."""

import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path

from ingestion.catalog import DAY, flag, ingest, lock, now, save
from models.catalog import Attempt, Evidence, Job, Notice, Observation, Source
from sqlalchemy import func

LOG = logging.getLogger("bitewise.refresh")
LIMIT = 3


def enqueue(db, s, at):
    if not s.enabled or not s.permitted:
        raise ValueError("refresh disabled")
    active = db.query(Job).filter_by(active=s.id).first()
    if active:
        return active
    return save(
        db,
        Job(
            source_id=s.id,
            active=s.id,
            state="queued",
            created=at,
            ready=max(at, (s.attempted or 0) + s.throttle),
        ),
    )


def close(j, state, at):
    j.state = state
    j.active = None
    j.finished = at
    j.lease = None


def fail(s, j, at, error, stop=False):
    s.failures += 1
    j.error = error[:255]
    if stop or j.attempts >= LIMIT:
        close(j, "failed", at)
        s.permitted = False
    else:
        j.state = "retry"
        j.lease = None
        j.ready = at + max(s.throttle, 300) * 2 ** (j.attempts - 1)


def end_attempt(db, j, at):
    row = (
        db.query(Attempt)
        .filter_by(job_id=j.id, number=j.attempts, outcome="running")
        .first()
    )
    if row:
        row.finished = at
        row.outcome = j.state
        row.error = j.error
        row.duration_ms = j.duration_ms
        row.extraction_ms = j.extraction_ms
        row.bytes_read = j.bytes_read


def cancel(db, j, at):
    close(j, "cancelled", at)
    end_attempt(db, j, at)


def claim(db, at):
    lock(db)
    for j in db.query(Job).filter(Job.state == "running", Job.lease <= at).limit(100):
        fail(db.get(Source, j.source_id), j, at, "lease expired")
        end_attempt(db, j, at)
    db.flush()
    for s in (
        db.query(Source)
        .filter(
            Source.enabled,
            Source.permitted,
            Source.due <= at,
            ~db.query(Job).filter(Job.active == Source.id).exists(),
        )
        .order_by(Source.due)
        .limit(20)
    ):
        enqueue(db, s, at)
    for j in (
        db.query(Job)
        .filter(Job.state.in_(["queued", "retry"]), Job.ready <= at)
        .order_by(Job.ready, Job.id)
        .limit(50)
    ):
        s = db.get(Source, j.source_id)
        if not s.permitted or not s.enabled:
            close(j, "cancelled", at)
            continue
        j.state = "running"
        j.lease = at + 120
        j.started = s.attempted = at
        j.attempts += 1
        j.error = j.duration_ms = j.bytes_read = j.extraction_ms = None
        save(db, Attempt(job_id=j.id, number=j.attempts, started=at, outcome="running"))
        return (
            j.id,
            j.attempts,
            {
                key: getattr(s, key)
                for key in ("url", "etag", "modified", "digest", "adapter")
            },
        )
    return None


def request(spec):
    result = subprocess.run(
        [sys.executable, str(Path(__file__).with_name("fetch.py"))],
        input=json.dumps(spec),
        capture_output=True,
        text=True,
        timeout=35,
        env={
            k: v
            for k, v in os.environ.items()
            if k.upper()
            in {
                "SYSTEMROOT",
                "WINDIR",
                "PATH",
                "TEMP",
                "TMP",
                "BITEWISE_REFRESH_HOSTS",
                "SSL_CERT_FILE",
                "SSL_CERT_DIR",
            }
        },
        check=True,
    )
    return json.loads(result.stdout)


def finish(db, token, result, at, duration):
    lock(db)
    jid, attempt, _ = token
    j = db.get(Job, jid, populate_existing=True)
    if j.state != "running" or j.attempts != attempt or j.lease <= at:
        return
    s = db.get(Source, j.source_id, populate_existing=True)
    if not s.enabled or not s.permitted:
        cancel(db, j, at)
        return
    try:
        apply_result(db, s, j, result, at, duration)
    finally:
        end_attempt(db, j, at)


def apply_result(db, s, j, result, at, duration):
    j.duration_ms = duration
    j.extraction_ms = result.get("extraction_ms")
    j.bytes_read = result.get("size")
    if result.get("size") is not None:
        s.fetched = at
    if "error" in result:
        fail(s, j, at, result["error"], result.get("stop", False))
        return
    s.fetched = at
    if s.adapter == "menu_watch":
        if not result.get("unchanged"):
            if s.digest:
                flag(
                    db,
                    "menu page changed",
                    s,
                    previous=s.digest,
                    current=result["digest"],
                )
            s.changed = at
    elif not result.get("unchanged"):
        try:
            with db.begin_nested():
                s.version += 1
                db.flush()
                e = ingest(db, s.id, result["payload"], s.adapter)
                if s.topic != "metadata" and not (
                    db.query(Observation).filter_by(evidence_id=e.id).count()
                    or db.query(Notice).filter_by(evidence_id=e.id).count()
                ):
                    fail(s, j, at, "no usable facts")
                    return
        except (ValueError, TypeError, AttributeError, KeyError) as exc:
            flag(db, "invalid snapshot", s, error=type(exc).__name__)
            fail(s, j, at, "invalid snapshot")
            return
        s.changed = at
    if result.get("digest"):
        s.digest = result["digest"]
        s.etag = result.get("etag")
        s.modified = result.get("modified")
    s.failures = 0
    delay = s.interval
    if result.get("unchanged") and s.topic == "menu":
        delay = min(7 * DAY, int(delay * 1.25))
    if s.reliability in ("community", "third_party"):
        delay *= 2
    expiry = (
        db.query(func.min(Notice.ends))
        .join(Evidence)
        .filter(Evidence.source_id == s.id, Notice.ends > at)
        .scalar()
    )
    if expiry:
        delay = min(delay, max(3600, expiry - at))
    s.due = at + max(s.throttle, delay)
    j.error = None
    close(j, "unchanged" if result.get("unchanged") else "succeeded", at)


def run_one(factory, fetch=request):
    with factory.begin() as db:
        token = claim(db, now())
    if not token:
        return False
    start = time.monotonic()
    try:
        result = fetch(token[2])
    except Exception as exc:
        result = {"error": type(exc).__name__}
    duration = int(1000 * (time.monotonic() - start))
    with factory.begin() as db:
        finish(db, token, result, now(), duration)
        db.flush()
        job = db.get(Job, token[0])
        LOG.info(
            "job=%d source=%d attempt=%d state=%s ms=%d",
            job.id,
            job.source_id,
            token[1],
            job.state,
            duration,
        )
    return True
