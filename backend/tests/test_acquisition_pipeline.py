"""Discovery, events, HTTP politeness and the DB loader (synthetic fixtures only)."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from acquisition.contract import (
    DataOrigin,
    FoodCertainty,
    MenuItemRecord,
    RestaurantRecord,
    SourceRecord,
    SourceType,
)
from acquisition.discovery.osm import parse_overpass
from acquisition.events import classify_food, parse_livewhale
from acquisition.http import FetchError, Fetcher, is_challenge
from acquisition.loader import load
from acquisition.providers import detect_site_builder, policy, provider_for_url
from db.base import Base
from models import MenuItem, Restaurant

NOW = datetime(2026, 12, 13, tzinfo=timezone.utc)


# --------------------------------------------------------------- discovery

def overpass(*elements):
    return {"elements": list(elements)}


def node(id_, name, lat, lon, **tags):
    return {"type": "node", "id": id_, "lat": lat, "lon": lon, "tags": {"name": name, **tags}}


def test_osm_parse_filters_and_dedupes():
    payload = overpass(
        node(1, "Taqueria A", 37.8680, -122.2590, amenity="fast_food", **{"addr:city": "Berkeley", "website": "taq.example"}),
        node(2, "Taqueria A", 37.8681, -122.2591, amenity="fast_food", phone="+1 510"),  # duplicate within 60 m
        node(3, "Oakland Diner", 37.8300, -122.2600, amenity="restaurant", **{"addr:city": "Oakland"}),
        node(4, "Dive Bar", 37.8690, -122.2680, amenity="bar"),  # bar without food -> excluded
        node(5, "Corner Liquor", 37.8690, -122.2680, shop="convenience"),  # no prepared food -> excluded
        node(6, "Taqueria A", 37.8800, -122.2700, amenity="fast_food"),  # same name far away -> separate
        {"type": "node", "id": 7, "lat": 37.87, "lon": -122.26, "tags": {"amenity": "cafe"}},  # unnamed
    )
    records = parse_overpass(payload, NOW)
    assert [r.name for r in records] == ["Taqueria A", "Taqueria A"]
    assert len({r.id for r in records}) == 2
    merged = next(r for r in records if r.phone)
    assert merged.website_url == "https://taq.example" and merged.neighborhood == "Southside / Telegraph"
    assert merged.provenance[0].license.startswith("ODbL")


# --------------------------------------------------------------- providers

def test_provider_detection_and_policy():
    assert provider_for_url("https://order.toasttab.com/online/x") == "toast"
    assert provider_for_url("https://www.doordash.com/store/x") == "doordash"
    assert provider_for_url("https://example.com") is None
    assert detect_site_builder('<link href="https://static1.squarespace.com/x.css">') == "squarespace"
    assert detect_site_builder("<html>plain</html>") == "custom"
    assert policy("doordash").automation.value == "disallowed_terms"
    assert policy("square_online").automation.value == "disallowed_terms"


# --------------------------------------------------------------- http

def test_challenge_detection():
    assert is_challenge(403, b"<title>Just a moment...</title>")
    assert not is_challenge(200, b"<title>Just a moment...</title>")
    assert not is_challenge(404, b"not found")


def _fetcher(handler, tmp_path=None):
    fetcher = Fetcher(cache_dir=tmp_path, min_host_delay=0, max_retries=2, respect_robots=True)
    fetcher._client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)
    return fetcher


def test_robots_disallow_is_respected():
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private/")
        return httpx.Response(200, text="ok")

    fetcher = _fetcher(handler)
    assert fetcher.get("https://site.test/menu").status == 200
    with pytest.raises(FetchError) as exc:
        fetcher.get("https://site.test/private/menu")
    assert exc.value.category == "robots_disallowed"


def test_anti_bot_challenge_is_not_bypassed():
    def handler(request):
        return httpx.Response(403, text="<html>cf_chl challenge</html>")

    with pytest.raises(FetchError) as exc:
        _fetcher(handler).get("https://protected.test/")
    assert exc.value.category == "anti_bot"


def test_retry_then_success_and_conditional_cache(tmp_path, monkeypatch):
    monkeypatch.setattr("acquisition.http.time.sleep", lambda s: None)
    calls = {"n": 0}

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(503)
        if request.headers.get("if-none-match") == '"v1"':
            return httpx.Response(304)
        return httpx.Response(200, text="menu", headers={"etag": '"v1"'})

    fetcher = _fetcher(handler, tmp_path)
    first = fetcher.get("https://flaky.test/menu")
    assert first.text == "menu" and calls["n"] == 2
    second = fetcher.get("https://flaky.test/menu")
    assert second.not_modified and second.text == "menu" and second.content_hash == first.content_hash


def test_404_is_not_retried():
    calls = {"n": 0}

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        calls["n"] += 1
        return httpx.Response(404)

    with pytest.raises(FetchError) as exc:
        _fetcher(handler).get("https://gone.test/menu")
    assert exc.value.category == "http_4xx" and calls["n"] == 1


# --------------------------------------------------------------- events

def test_food_certainty_grading():
    assert classify_food("Lunch will be provided.")[0] == FoodCertainty.GUARANTEED
    assert classify_food("Free pizza! While supplies last.")[0] == FoodCertainty.LIMITED
    assert classify_food("Light food and drinks will be served.")[0] == FoodCertainty.GUARANTEED
    assert classify_food("Free admission. Talk on food systems policy.")[0] == FoodCertainty.NONE
    assert classify_food("Free and open to the public.")[0] == FoodCertainty.NONE


def test_livewhale_parse_skips_cancelled_and_non_food():
    payload = {"data": [
        {"id": 1, "title": "Info Session", "date_iso": "2027-01-20T12:00:00-08:00", "summary": "<p>Free pizza provided!</p>",
         "group_title": "Club X", "location": "Dwinelle 370", "url": "https://events.berkeley.edu/e/1"},
        {"id": 2, "title": "Lecture", "date_iso": "2027-01-20T12:00:00-08:00", "summary": "Free admission"},
        {"id": 3, "title": "Cancelled mixer", "date_iso": "2027-01-21T12:00:00-08:00", "summary": "Snacks provided",
         "is_canceled": 1},
        {"id": 4, "title": "Members Social", "date_iso": "2027-01-22T18:00:00-08:00",
         "summary": "Dinner will be served. Members only."},
    ]}
    events = parse_livewhale(payload, NOW)
    assert [e.title for e in events] == ["Info Session", "Members Social"]
    assert events[0].audience == "public" and events[0].host_name == "Club X"
    assert events[1].audience == "restricted"


# --------------------------------------------------------------- loader

@pytest.fixture()
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    yield db
    db.close()


def _restaurant(**kw):
    base = dict(id="taq-a", name="Taqueria A", category="fast_food", address="1 Telegraph Ave, Berkeley, CA",
                latitude=Decimal("37.868"), longitude=Decimal("-122.259"))
    return RestaurantRecord(**{**base, **kw})


def _item(name, price, **kw):
    base = dict(id=name, restaurant_id="taq-a", name=name, price=Decimal(price), source_id="s", source_url="https://taq.example/menu",
                evidence=f"{name} ${price}", extraction_method="html_text", extracted_at=NOW, is_meal=True)
    return MenuItemRecord(**{**base, **kw})


def test_loader_is_idempotent_and_filters_non_meals(session):
    sources = [SourceRecord(id="s", restaurant_id="taq-a", url="https://taq.example/menu", source_type=SourceType.HTML_MENU)]
    items = [_item("Burrito", "9.50"), _item("Salsa", "0.75", is_addon=True, is_meal=False),
             _item("Party Tray", "80", is_catering=True, is_meal=False), _item("Horchata", "3.50", is_meal=False),
             _item("Fixture Taco", "1.00", origin=DataOrigin.FIXTURE)]
    first = load(session, [_restaurant()], items, sources)
    assert first["restaurants_created"] == 1 and first["items_created"] == 1
    second = load(session, [_restaurant()], items, sources)
    assert second["restaurants_created"] == 0 and second["items_created"] == 0 and second["items_updated"] == 1
    assert [i.name for i in session.query(MenuItem).all()] == ["Burrito"]

    # Price change and item removal are applied incrementally.
    third = load(session, [_restaurant()], [_item("Burrito", "9.95")], sources)
    assert third["items_updated"] == 1
    assert session.query(MenuItem).one().price == Decimal("9.95")
    load(session, [_restaurant()], [_item("Quesadilla", "8.00")], sources)
    assert [i.name for i in session.query(MenuItem).all()] == ["Quesadilla"]
    assert session.query(Restaurant).count() == 1


def test_loader_never_touches_rows_from_other_origins(session):
    other = Restaurant(name="Taqueria A")
    other.menu_items.append(MenuItem(name="Seeded Bowl", price=Decimal("5.00"), source_url="https://seed.example"))
    session.add(other)
    session.commit()
    load(session, [_restaurant()], [_item("Burrito", "9.50")], [])
    assert sorted(i.name for i in session.query(MenuItem).all()) == ["Burrito", "Seeded Bowl"]


# ---------------------------------------------------------- catalog export

def test_catalog_export_writes_contract_rows_and_skips_unsafe(tmp_path):
    import json

    from acquisition.catalog_export import export_catalog
    from acquisition.contract import ExtractionStatus, OfferRecord, OfferStatus, OfferType
    from acquisition.store import write_records

    r = RestaurantRecord(id="r1", name="Fixture Cafe", category="cafe", address="1 Test St, Berkeley, CA",
                         latitude=Decimal("37.87"), longitude=Decimal("-122.26"), origin=DataOrigin.FIXTURE)
    s = SourceRecord(id="s1", restaurant_id="r1", url="https://fixture.example/menu",
                     source_type=SourceType.HTML_MENU, status=ExtractionStatus.SUCCESS)
    insecure = SourceRecord(id="s2", restaurant_id="r1", url="http://fixture.example/old",
                            source_type=SourceType.HTML_MENU, status=ExtractionStatus.SUCCESS)

    def item(id_, name, price, source="s1", **kw):
        return MenuItemRecord(id=id_, restaurant_id="r1", name=name, price=Decimal(price), source_id=source,
                              source_url="https://fixture.example/menu", evidence=f"{name} ${price}",
                              extraction_method="test", extracted_at=NOW, origin=DataOrigin.FIXTURE, **kw)

    items = [item("i1", "Rice Bowl", "9.50", is_meal=True), item("i2", "Party Tray", "80", is_catering=True),
             item("i3", "Feast", "150", is_meal=False), item("i4", "Old Bowl", "8", source="s2", is_meal=True)]
    offers = [
        OfferRecord(id="o1", restaurant_id="r1", offer_type=OfferType.STUDENT_DISCOUNT, title="10% off with Cal ID",
                    source_url="https://fixture.example/deals", evidence="10% off with Cal ID", observed_at=NOW,
                    status=OfferStatus.UNVERIFIED, extraction_method="test", origin=DataOrigin.FIXTURE),
        OfferRecord(id="o2", restaurant_id="r1", offer_type=OfferType.FIXED_PRICE, title="Finals week $5 bowl",
                    promo_price=Decimal("5"), start_date=NOW.date(), end_date=(NOW + timedelta(days=5)).date(),
                    source_url="https://fixture.example/deals", evidence="Finals week $5 bowl Dec 13-18",
                    observed_at=NOW, status=OfferStatus.ACTIVE, extraction_method="test", origin=DataOrigin.FIXTURE),
    ]
    data = tmp_path / "data"
    write_records(data / "restaurants.json", [r], kind="restaurants")
    write_records(data / "sources.json", [s, insecure], kind="sources")
    write_records(data / "menu_items.json", items, kind="menu_items")
    write_records(data / "offers.json", offers, kind="offers")
    write_records(data / "free_food_events.json", [], kind="free_food_events")

    stats = export_catalog(data, tmp_path / "out")
    assert stats["menu_sources"] == 1 and stats["facts"] == 1
    assert stats["offer_rows"] == 1  # the undated student discount is not exported
    reg = json.loads((tmp_path / "out" / "menu-s1" / "registration.json").read_text(encoding="utf-8"))
    snap = json.loads((tmp_path / "out" / "menu-s1" / "snapshot.json").read_text(encoding="utf-8"))
    assert reg["adapter"] == "review_only"
    assert reg["permitted"] is False and reg["url"].startswith("https://") and reg["interval"] >= 3600
    assert snap["menu_items"] == [{"name": "Rice Bowl", "category": "Menu", "kind": "meal", "portion": "",
                                   "price": "9.50", "currency": "USD", "channel": "unknown",
                                   "required_modifiers": None, "complete": False}]
    assert "Rice Bowl $9.50" in snap["evidence"]
    assert not (tmp_path / "out" / "menu-s2").exists()


def test_revalidate_drops_nutrition_rows_and_strips_leading_price():
    from acquisition.revalidate import revalidate_items

    def item(id_, name, price, evidence, source="s1"):
        return MenuItemRecord(id=id_, restaurant_id="r1", name=name, price=Decimal(price), source_id=source,
                              source_url="https://fixture.example/p", evidence=evidence, extraction_method="html_text",
                              extracted_at=NOW, origin=DataOrigin.FIXTURE, is_meal=True)

    items = [item("a", "Sugars (g)", "50", "Sugars (g) | 50"), item("b", "Total Fat (g)", "6", "Total Fat (g) | 6"),
             item("c", "Protein", "9", "Protein | 9"), item("d", "Latte", "1", "Latte | 1"),
             item("e", "Mocha", "5.25", "Mocha | $5.25"),
             item("f", "$20 Tekka Don", "20", "$20 Tekka Don | $20", source="s2"),
             item("g", "15% Off", "30", "15% Off $30+", source="s2")]
    kept, changes = revalidate_items(items)
    assert sorted(i.name for i in kept) == ["Mocha", "Tekka Don"]
    assert changes["bare number on a nutrition-facts page"] == 4
    assert next(i for i in kept if i.name == "Tekka Don").id != "f"
