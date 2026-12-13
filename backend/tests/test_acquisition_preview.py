import json
from datetime import datetime, timezone

import pytest
from models.catalog import Observation
from scripts.preview_acquisition import inspect_export, stage
from services.catalog import prices
from services.health import report
from test_catalog import catalog as catalog


def write(folder, name, row):
    (folder / (name + ".json")).write_text(
        json.dumps(dict(contract_version="1.0", records=[row], count=1)),
        encoding="utf8",
    )


@pytest.fixture
def export(tmp_path):
    url = "https://example.org/berkeley"
    write(
        tmp_path,
        "restaurants",
        dict(
            id="b",
            name="Example",
            origin="imported",
            address="1 Test St, Berkeley",
            latitude=37.86,
            longitude=-122.26,
            neighborhood="Campus",
            cuisine=[],
            website_url=url,
            operating_status="unknown",
        ),
    )
    write(
        tmp_path,
        "sources",
        dict(
            id="s",
            restaurant_id="b",
            url=url,
            status="success",
            reliability="official",
            source_type="html_menu",
        ),
    )
    item = dict(
        id="meal",
        restaurant_id="b",
        source_id="s",
        origin="imported",
        name="Lunch bowl",
        source_url=url,
        price="8.50",
        price_max=None,
        currency="USD",
        is_meal=True,
        is_addon=False,
        is_catering=False,
        extraction_method="html_text",
        evidence="Lunch bowl | $8.50",
        extracted_at=datetime.now(timezone.utc).isoformat(),
        sizes=[],
        availability=None,
        category="Lunch",
        portion=None,
        calories=None,
        calories_max=None,
    )
    write(tmp_path, "menu_items", item)
    return tmp_path, item


def test_listed_preview_only(catalog, export, monkeypatch):
    path, item = export
    candidates = inspect_export(path)
    assert len(candidates) == 1
    for _ in range(2):
        stage(catalog, candidates, set(candidates))
    assert catalog.query(Observation).one().required_cents is None
    monkeypatch.delenv("BITEWISE_PREVIEW_LISTINGS", raising=False)
    assert not list(prices(catalog))
    monkeypatch.setenv("BITEWISE_PREVIEW_LISTINGS", "1")
    meal = next(prices(catalog))
    assert (
        meal.price == 8.5
        and meal.channel == "unknown"
        and meal.verification_status == "listed"
        and meal.required_modifier_cents is None
    )
    assert report(catalog)["metrics"]["valid_prices"] == 0
    write(path, "menu_items", dict(item, price="9.50", evidence="Lunch bowl $9.50"))
    with pytest.raises(ValueError):
        stage(catalog, inspect_export(path), set(candidates))


@pytest.mark.parametrize(
    "change",
    [
        dict(origin="fixture"),
        dict(is_catering=True),
        dict(source_url="https://example.org/hayward"),
        dict(is_addon=True),
        dict(evidence="Lunch bowl $1.00"),
        dict(price="7.00"),
        dict(extracted_at="2020-01-01T00:00:00Z"),
    ],
)
def test_excluded_records(export, change):
    path, item = export
    write(path, "menu_items", dict(item, **change))
    assert not inspect_export(path)
