import pytest
from app.main import app
from db.base import Base
from db.session import get_db
from fastapi.testclient import TestClient
from ingestion.catalog import ingest, money, now, register
from ingestion.fetch import fetch
from ingestion.jobs import claim, enqueue, finish
from models.catalog import Evidence, Job, Notice, Observation, Review, Variant
from services.catalog import history, notices, prices
from services.menu_items import list_menu_items
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool


@pytest.fixture
def catalog():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    with Session(engine, autoflush=False) as db:
        yield db
    engine.dispose()


def spec(**overrides):
    return dict(
        dict(
            provider="sample",
            external_id="1",
            place=dict(name="Test", address="1 Main", latitude=37, longitude=-122),
            url="https://example.org/menu",
            kind="official_menu",
            reliability="official",
            topic="menu",
            channel="pickup",
        ),
        **overrides,
    )


def snapshot(**changes):
    item = dict(
        name="Bowl",
        category="rice",
        price="8.95",
        currency="USD",
        channel="pickup",
        kind="meal",
        complete=True,
        required_modifiers=["1.00"],
    )
    return dict(
        restaurant="Test",
        address="1 Main",
        observed=now() - 60,
        evidence="test excerpt",
        menu_items=[dict(item, **changes)],
    )


def test_identity(catalog):
    db = catalog
    s = register(db, spec())
    assert register(db, spec()).id == s.id
    p = snapshot()
    p["menu_items"] *= 2
    ingest(db, s.id, p)
    ingest(db, s.id, p)
    assert db.query(Evidence).count() == db.query(Observation).count() == 1
    o = db.query(Observation).one()
    assert o.cents + o.required_cents == 995 and o.calories is None
    with pytest.raises(ValueError):
        ingest(db, s.id, dict(p, address="wrong"))
    ingest(db, s.id, snapshot(portion="large"))
    assert db.query(Variant).count() == 2
    second = register(
        db, spec(external_id="2", place=dict(spec()["place"], address="1 Main St"))
    )
    assert not second.enabled and db.query(Review).one().reason == "duplicate branch"


@pytest.mark.parametrize(
    "bad", ["5105551212", "0", "-2", "1.234", "1e1", "NaN", "100.01", ""]
)
def test_money(bad):
    with pytest.raises(ValueError):
        money(bad)


@pytest.mark.parametrize(
    "changes",
    [
        dict(price="0.50"),
        dict(currency=None),
        dict(channel="delivery"),
        dict(calories=-1),
        dict(calories=3.2),
        dict(name="extra rice"),
        dict(required_modifiers=None),
        dict(price_max="7"),
        dict(complete=False),
        dict(expires=1),
    ],
)
def test_quarantine(catalog, changes):
    s = register(catalog, spec())
    ingest(catalog, s.id, snapshot(**changes))
    assert catalog.query(Review).count() == 1 and not catalog.query(Observation).count()


def test_notices(catalog):
    s = register(catalog, spec(topic="event", place=None, kind="campus"))
    event = dict(
        title="Lunch",
        host="club",
        venue="hall",
        kind="event",
        starts=now() - 10,
        ends=now() + 500,
        restrictions="students",
    )
    ingest(
        catalog,
        s.id,
        dict(observed=now(), evidence="post", offers=[event, dict(event, ends=1)]),
    )
    assert catalog.query(Notice).count() == catalog.query(Review).count() == 1


def test_jobs(catalog):
    db = catalog
    t = now()
    s = register(db, spec(permitted=True))
    token = claim(db, t)
    assert enqueue(db, s, t).id == token[0]
    assert claim(db, t) is None
    finish(db, token, dict(payload=snapshot(), digest="abc", etag="etag"), t + 1, 10)
    db.flush()
    assert s.fetched and s.extracted and s.verified_price
    first = s.verified_price
    token = claim(db, s.due)
    assert token[2]["etag"] == "etag"
    finish(db, token, dict(unchanged=True), s.due + 1, 10)
    db.flush()
    assert s.verified_price == first and s.version == 1
    t = s.due
    token = claim(db, t)
    finish(db, token, dict(payload={}, digest="xyz"), t, 1)
    db.flush()
    assert s.digest == "abc" and db.query(Observation).count() == 1
    assert claim(db, t + 1) is None
    token = claim(db, t + 3600)
    assert token[1] == 2
    assert claim(db, t + 3800) is None
    assert claim(db, t + 7500) is None
    token = claim(db, t + 11000)
    finish(db, token, dict(error="timeout"), t + 11001, 10)
    db.flush()
    assert not s.permitted and db.get(Job, token[0]).state == "failed"


def test_fetch_requires_permission(monkeypatch):
    monkeypatch.delenv("BITEWISE_REFRESH_HOSTS", raising=False)
    assert fetch(dict(url="https://example.org"))["stop"]


def test_publication(catalog):
    db = catalog
    s = register(db, spec())
    p = snapshot()
    ingest(db, s.id, p)
    meal = list(prices(db))[0]
    assert (
        meal.price == 9.95
        and meal.source_type == "official_menu"
        and meal.availability_unconfirmed
    )
    assert not list(prices(db, at=now() + 15 * 86400))
    assert not list_menu_items(db, max_price=9)
    ingest(db, s.id, dict(snapshot(price="7.00"), observed=now() - 30))
    assert history(db, meal.id)[0]["points"][1]["change_cents"] == -195
    other = register(db, spec(external_id="second", reliability="reviewed"))
    ingest(db, other.id, dict(snapshot(price="5.00"), observed=now() - 10))
    current = list(prices(db))[0]
    assert current.price == 8 and current.conflicting_sources
    ingest(db, s.id, dict(snapshot(removed=True), observed=now()))
    assert not list(prices(db))


def test_expiration(catalog):
    db = catalog
    t = now()
    for kind in ("event", "student_discount"):
        s = register(
            db,
            spec(topic="event" if kind == "event" else "promotion", external_id=kind),
        )
        row = dict(
            kind=kind,
            title="Lunch",
            starts=t - 1,
            ends=t + 30,
            host="club",
            venue="hall",
            restrictions="ID",
        )
        ingest(db, s.id, dict(snapshot(), offers=[row]))
    assert all(notices(db, t))
    assert notices(db, t + 30) == ([], [])


def test_untrusted_and_legacy_hidden(catalog):
    db = catalog
    s = register(db, spec(reliability="community"))
    ingest(db, s.id, snapshot())
    assert not list_menu_items(db)


@pytest.fixture
def api(catalog, monkeypatch):
    monkeypatch.setenv("BITEWISE_ADMIN_TOKEN", "a" * 40)
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: catalog)
    with TestClient(app) as client:
        yield client


def test_admin(catalog, api):
    db = catalog
    s = register(db, spec(reliability="third_party"))
    ingest(db, s.id, snapshot())
    db.commit()
    assert api.get("/ops/report").status_code == 403
    assert api.get("/menu-items").json() == []
    api.headers["Authorization"] = "Bearer " + "a" * 40
    report = api.get("/ops/report").json()
    assert report["metrics"]["pending_reviews"] == 1
    assert api.post(
        "/ops/review/1/approve", json={"reason": "verified by staff"}
    ).is_success
    assert api.get("/homepage").json()["featured"]["price"] == 9.95
    assert api.post("/ops/source/1/disable", json={"reason": "broken"}).is_success
    assert api.get("/menu-items/1").status_code == 404


def test_owner(catalog, api):
    register(catalog, spec())
    catalog.commit()
    data = dict(
        role="restaurant",
        kind="ownership",
        restaurant_id=1,
        description="Test listing",
        url="https://example.org/",
        observed=now(),
    )
    result = api.post("/contributions", json=data).json()
    update = dict(data, kind="menu", ownership_id=result["id"], proof=result["proof"])
    assert api.post("/contributions", json=update).status_code == 403
    api.headers["Authorization"] = "Bearer " + "a" * 40
    assert (
        api.post("/ops/submission/1/approve", json={"reason": "no code"}).status_code
        == 403
    )
    assert api.post(
        "/ops/submission/1/approve",
        json={
            "reason": "independent callback verified",
            "challenge": result["challenge"],
        },
    ).is_success
    assert api.post("/contributions", json=dict(update, proof="bad")).status_code == 403
    assert api.post("/contributions", json=update).status_code == 201
    assert api.post("/contributions", json=update).status_code == 409
    assert result["proof"] not in api.get("/ops/submission/2").text
    assert api.post("/ops/submission/1/revoke", json={"reason": "expired"}).is_success
    assert api.post("/contributions", json=update).status_code == 403
    assert api.get("/menu-items").json() == []


def test_student(catalog, api):
    data = dict(
        role="community",
        kind="opening",
        suggestion="New",
        description="Student report",
        observed=now(),
    )
    assert api.post("/contributions", json=dict(data, photo="bad")).status_code == 422
    assert api.post("/contributions", json=data).status_code == 201
    for _ in range(8):
        assert api.post("/contributions", json=data).status_code == 409
    assert api.post("/contributions", json=data).status_code == 429


def test_filter_search(catalog, api):
    db = catalog
    s = register(db, spec(place=dict(spec()["place"], cuisine="Thai")))
    ingest(db, s.id, snapshot())
    db.commit()
    for endpoint in ("/menu-items", "/restaurants", "/homepage"):
        result = api.get(
            endpoint
            + "?kind=meal&cuisine=thai&max_miles=1&latitude=37&longitude=-122&sort=recommended"
        )
        assert result.status_code == 200 and result.json()
        result = api.get(endpoint + "?kind=snack").json()
        assert not (result["featured"] if endpoint == "/homepage" else result)
    assert api.get("/menu-items?max_miles=1").status_code == 422
    for q in (
        "open_now=true",
        "special=student_discount",
        "channel=delivery",
        "reliability=community",
    ):
        assert not api.get("/menu-items?" + q).json()
    assert api.get("/free-food").json() == []


def test_cancel_ignores_late_response(catalog, api):
    from models.catalog import Attempt

    db = catalog
    register(db, spec(permitted=True))
    t = now()
    token = claim(db, t)
    db.commit()
    api.headers["Authorization"] = "Bearer " + "a" * 40
    assert api.post(
        "/ops/job/1/cancel", json={"reason": "source permissions changed"}
    ).is_success
    finish(db, token, dict(payload=snapshot()), t + 10, 50)
    assert db.query(Attempt).one().outcome == "cancelled"
    assert not db.query(Evidence).count()


def test_partial_failure_and_staleness(catalog):
    db = catalog
    s = register(db, spec())
    p = snapshot()
    ingest(db, s.id, p)
    broken = snapshot(price="5105552323")
    broken["menu_items"].append(dict(p["menu_items"][0], name="Noodles"))
    ingest(db, s.id, broken)
    assert len(list(prices(db))) == 2
    assert db.query(Review).count() == 1
    with pytest.raises(ValueError):
        ingest(db, s.id, dict(p, evidence=""))
    assert not list(prices(db, at=now() + 15 * 86400))


def test_metadata_and_closed_branches(catalog, api):
    db = catalog
    s = register(db, spec())
    ingest(db, s.id, snapshot())
    meta = register(db, spec(topic="metadata", external_id="hours"))
    ingest(
        db,
        meta.id,
        dict(snapshot(), metadata=[dict(open_until=now() + 600, cuisine="Thai")]),
    )
    db.commit()
    assert not api.get("/menu-items?open_now=true").json()
    api.headers["Authorization"] = "Bearer " + "a" * 40
    for i in [1, 2]:
        assert api.post(
            f"/ops/review/{i}/approve", json={"reason": "checked"}
        ).is_success
    assert api.get("/menu-items?open_now=true&cuisine=Thai").json()
    assert api.post(
        "/ops/branch/1/close", json={"reason": "confirmed closure"}
    ).is_success
    assert not api.get("/menu-items").json()


def test_channel_history_and_conflicting_prices(catalog):
    db = catalog
    a = register(db, spec())
    b = register(db, spec(channel="delivery", external_id="delivery"))
    c = register(db, spec(external_id="other"))
    t = now() - 120
    ingest(db, a.id, dict(snapshot(), observed=t))
    ingest(db, b.id, dict(snapshot(channel="delivery", price="12"), observed=t))
    assert len(history(db, 1)[0]["points"]) == 1
    ingest(db, c.id, dict(snapshot(price="5"), observed=t))
    assert not list_menu_items(db)
    ingest(db, a.id, dict(snapshot(price="9.50"), observed=t + 10))
    assert history(db, 1)[0]["points"][-1]["change_cents"] == 55


def test_sanitized_photo_and_private_publication(catalog, api):
    import base64
    from io import BytesIO

    from PIL import Image

    photo = BytesIO()
    Image.new("RGB", (12, 12)).save(photo, format="JPEG", comment=b"PRIVATE")
    data = dict(
        role="community",
        kind="menu",
        suggestion="Test",
        description="Menu attached",
        observed=now(),
        photo=base64.b64encode(photo.getvalue()).decode(),
    )
    assert api.post("/contributions", json=data).status_code == 201
    assert api.get("/ops/submission/1").status_code == 403
    api.headers["Authorization"] = "Bearer " + "a" * 40
    assert b"PRIVATE" not in base64.b64decode(
        api.get("/ops/submission/1").json()["photo"]
    )
    change = dict(
        registration=spec(
            kind="student_photo", submission_id=1, reliability="reviewed", url=""
        ),
        snapshot=dict(snapshot(), observed=data["observed"]),
        reason="independent menu check",
    )
    assert api.post("/ops/publish", json=change).status_code == 422
    catalog.rollback()
    assert api.post(
        "/ops/submission/1/approve", json={"reason": "verified photo"}
    ).is_success
    assert api.post("/ops/publish", json=change).is_success
    assert api.get("/menu-items").json()[0]["source_url"] is None
    assert api.post("/ops/submission/1/revoke", json={"reason": "withdrawn"}).is_success
    assert not api.get("/menu-items").json()


def test_conditional_fetch(monkeypatch):
    import hashlib
    from unittest.mock import MagicMock

    import ingestion.fetch as transport

    monkeypatch.setenv("BITEWISE_REFRESH_HOSTS", "example.org")
    monkeypatch.setattr(
        transport.socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [(0, 0, 0, "", ("8.8.8.8", 443))],
    )
    monkeypatch.setattr(transport.socket, "create_connection", MagicMock())
    monkeypatch.setattr(transport.ssl, "create_default_context", MagicMock())
    connection = MagicMock()
    monkeypatch.setattr(
        transport.http.client, "HTTPSConnection", lambda *_args, **_kwargs: connection
    )
    response = connection.getresponse.return_value
    response.status = 304
    job = dict(
        url="https://example.org",
        adapter="json",
        etag="tag",
        modified="date",
        digest=hashlib.sha256(b"broken").hexdigest(),
    )
    assert fetch(job)["unchanged"]
    headers = connection.request.call_args.kwargs["headers"]
    assert headers["If-None-Match"] == "tag" and headers["If-Modified-Since"] == "date"
    response.status = 200
    response.read.return_value = b"broken"
    response.getheader.side_effect = lambda key, default=None: default
    assert fetch(job)["unchanged"]
    assert fetch(dict(job, digest="changed"))["error"] == "extraction failed"
    response.status = 403
    assert fetch(job)["stop"]


def test_legacy_scope_and_no_cross_branch_leak(catalog, api):
    db = catalog
    s = register(db, spec())
    p = dict(snapshot(description="Verified item"), locations=[{"address": "1 Main"}])
    ingest(db, s.id, p)
    other = register(
        db,
        spec(
            external_id="2",
            place=dict(
                spec()["place"], restaurant_id=1, address="20 Main", latitude=38
            ),
        ),
    )
    with pytest.raises(ValueError):
        ingest(db, other.id, dict(p, address="20 Main"))
    ingest(db, other.id, dict(snapshot(price="12"), address="20 Main"))
    db.commit()
    results = api.get("/restaurants?latitude=38&longitude=-122&max_price=10").json()
    assert (
        len(results) == 1
        and results[0]["address"] == "1 Main"
        and results[0]["distance_miles"] > 60
    )
    assert len(api.get("/restaurants").json()) == 2


def test_same_source_price_trends(catalog):
    from services.health import report

    db = catalog
    s = register(db, spec())
    ingest(db, s.id, snapshot())
    ingest(db, s.id, dict(snapshot(price="6"), observed=now() - 10))
    result = report(db)
    assert result["metrics"]["recent_decreases"] == 1
    assert result["price_trends"][0]["delta_cents"] == -295
    assert history(db, 1)[0]["always_under_ten"]


def test_unavailable_and_incomplete_evidence(catalog):
    s = register(catalog, spec())
    for invalid in (None, "", "  "):
        with pytest.raises(ValueError):
            ingest(catalog, s.id, dict(snapshot(), evidence=invalid))
    with pytest.raises(ValueError):
        register(catalog, spec(url=""))
    with pytest.raises(ValueError):
        register(catalog, spec(kind="third_party"))
    with pytest.raises(ValueError):
        register(catalog, spec(url="https://user:pass@example.org/menu"))
    p = snapshot()
    p["menu_items"].append(snapshot(price="12")["menu_items"][0])
    ingest(catalog, s.id, p)
    assert not list(prices(catalog))
    assert catalog.query(Observation).one().status == "conflicting"


def test_watch_only_alerts_on_change(catalog):
    s = register(catalog, spec(adapter="menu_watch", topic="metadata", permitted=True))
    for digest in ("a", "b"):
        t = s.due
        token = claim(catalog, t)
        finish(catalog, token, {"digest": digest * 64, "size": 123}, t + 1, 10)
    assert catalog.query(Review).one().reason == "menu page changed"
    assert not catalog.query(Observation).count()
    assert not catalog.query(Evidence).count()


def test_watch_robots_denied(monkeypatch):
    import ingestion.fetch as http

    def request(spec, policy=False):
        assert policy and spec["url"] == "https://example.org/robots.txt"
        return {"rules": "User-agent: *\nDisallow: /menu"}

    monkeypatch.setattr(http, "download", request)
    assert fetch(dict(adapter="menu_watch", url="https://example.org/menu"))["stop"]
    with pytest.raises(ValueError):
        register(None, spec(adapter="review_only"))
