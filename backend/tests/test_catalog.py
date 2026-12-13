import pytest
from db.base import Base
from ingestion.catalog import ingest, money, now, register
from models.catalog import Evidence, Notice, Observation, Review, Variant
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


from ingestion.fetch import fetch
from ingestion.jobs import claim, enqueue, finish
from models.catalog import Job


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
    token = claim(db, t + 7500)
    finish(db, token, dict(error="timeout"), t + 7501, 10)
    db.flush()
    assert not s.permitted and db.get(Job, token[0]).state == "failed"


def test_fetch_requires_permission(monkeypatch):
    monkeypatch.delenv("BITEWISE_REFRESH_HOSTS", raising=False)
    assert fetch(dict(url="https://example.org"))["stop"]


from services.catalog import history, notices, prices
from services.menu_items import list_menu_items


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


from app.main import app
from db.session import get_db
from fastapi.testclient import TestClient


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
    assert api.post(
        "/ops/submission/1/approve", json={"reason": "independent callback verified"}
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
