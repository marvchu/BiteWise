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
