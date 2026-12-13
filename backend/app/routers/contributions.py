"""Anonymous intake. Original image bytes, EXIF and IP addresses are never saved."""

import base64
import hashlib
import hmac
import io
import os
import secrets
from typing import Literal

from db.session import get_db
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from ingestion.catalog import (
    DAY,
    Contract,
    Name,
    fingerprint,
    lock,
    money,
    norm,
    now,
    save,
)
from models import Restaurant
from models.catalog import Quota, Submission
from PIL import Image, ImageOps
from pydantic import Field, HttpUrl, StrictInt
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

router = APIRouter(tags=["contributions"])
SALT = os.getenv("BITEWISE_QUOTA_SALT", "").encode() or secrets.token_bytes(32)


class Contribution(Contract):
    role: Literal["community", "restaurant"]
    kind: Literal[
        "menu",
        "special",
        "student_discount",
        "happy_hour",
        "price",
        "hours",
        "closure",
        "opening",
        "event",
        "ownership",
        "withdraw",
    ]
    restaurant_id: StrictInt | None = None
    suggestion: Name | None = None
    description: str = Field(min_length=5, max_length=2000)
    url: HttpUrl | None = None
    price: str | None = None
    observed: StrictInt
    restrictions: str | None = Field(None, max_length=500)
    photo: str | None = None
    ownership_id: StrictInt | None = None
    proof: str | None = Field(None, max_length=128)


def clean_photo(data):
    if not data:
        return None
    try:
        raw = base64.b64decode(data, validate=True)
        with Image.open(io.BytesIO(raw), formats=["JPEG", "PNG"]) as image:
            if (
                image.width * image.height > 10000000
                or getattr(image, "n_frames", 1) != 1
            ):
                raise ValueError()
            image.thumbnail((2000, 2000))
            pixels = ImageOps.exif_transpose(image).convert("RGB")
            pixels.info.clear()
            out = io.BytesIO()
            pixels.save(out, "JPEG", quality=82)
            if out.tell() > 1500000:
                raise ValueError()
            return out.getvalue()
    except Exception as exc:
        raise HTTPException(422, "Use one JPEG or PNG under 10 megapixels") from exc


def limit(db, host):
    t = now()
    lock(db)
    db.query(Quota).filter(Quota.expires <= t).delete(synchronize_session=False)
    for bucket, cap in [(host, 10), ("global", 200)]:
        key = hmac.new(
            SALT, f"{bucket}/{t // 3600}".encode(), hashlib.sha256
        ).hexdigest()
        row = db.get(Quota, key) or save(db, Quota(id=key, count=0, expires=t + 3600))
        if row.count >= cap:
            raise HTTPException(429, "Hourly limit reached")
        row.count += 1
    db.commit()


def create(db, body):
    try:
        c = Contribution.model_validate_json(body)
        if c.price is not None:
            money(c.price)
        if c.url and (c.url.username or c.url.password or len(str(c.url)) > 2048):
            raise ValueError()
        if not 0 < c.observed <= now():
            raise ValueError()
    except ValueError as exc:
        raise HTTPException(
            422, "Check submission fields and observation date"
        ) from exc
    photo = clean_photo(c.photo)
    lock(db)
    if db.query(Submission.id).filter_by(status="pending").count() >= 500:
        raise HTTPException(503, "Review queue full")
    if c.restaurant_id is not None and not db.get(Restaurant, c.restaurant_id):
        raise HTTPException(422, "Unknown restaurant")
    if not c.restaurant_id and not c.suggestion and c.kind != "event":
        raise HTTPException(422, "Select or suggest a restaurant")
    secret = None
    if c.kind == "ownership":
        if c.role != "restaurant" or not c.restaurant_id or c.ownership_id or not c.url:
            raise HTTPException(
                422, "Ownership requests need a listing and official URL"
            )
        secret = secrets.token_urlsafe(32)
    elif c.role == "restaurant":
        claim = db.get(Submission, c.ownership_id) if c.ownership_id else None
        if not (
            claim
            and claim.kind == "ownership"
            and claim.status == "approved"
            and claim.restaurant_id == c.restaurant_id
            and hmac.compare_digest(claim.proof_hash, fingerprint(c.proof))
        ):
            raise HTTPException(403, "Approved ownership and private proof required")
    elif c.ownership_id or c.proof or c.kind == "withdraw":
        raise HTTPException(403, "Owner action")
    details = c.model_dump(
        mode="json",
        exclude={"proof", "photo", "ownership_id", "restaurant_id", "role", "kind"},
    )
    digest = fingerprint(
        c.restrictions,
        c.kind,
        c.role,
        c.restaurant_id,
        c.ownership_id,
        norm(c.description),
        c.price,
        c.suggestion,
        str(c.url),
        c.observed // DAY,
        hashlib.sha256(photo or b"").hexdigest(),
    )
    if db.query(Submission.id).filter_by(fingerprint=digest).first():
        raise HTTPException(409, "Already submitted")
    row = save(
        db,
        Submission(
            role=c.role,
            kind=c.kind,
            restaurant_id=c.restaurant_id,
            ownership_id=c.ownership_id,
            details=details,
            fingerprint=digest,
            photo=photo,
            created=now(),
            proof_hash=fingerprint(secret) if secret else None,
        ),
    )
    result = {"id": row.id, "status": "pending"}
    if secret:
        result["proof"] = secret
        result["challenge"] = fingerprint(secret)[:16]
    db.commit()
    return result


@router.get("/listings")
def listings(db: Session = Depends(get_db)):
    return [
        dict(id=r.id, name=r.name)
        for r in db.query(Restaurant).order_by(Restaurant.name).limit(1000)
    ]


@router.post("/contributions", status_code=201)
async def contribute(
    request: Request, response: Response, db: Session = Depends(get_db)
):
    response.headers["Cache-Control"] = "no-store"
    await run_in_threadpool(
        limit, db, request.client.host if request.client else "unknown"
    )
    body = bytearray()
    async for part in request.stream():
        if len(body) + len(part) > 3000000:
            raise HTTPException(413, "Upload too large")
        body.extend(part)
    return await run_in_threadpool(create, db, bytes(body))
