"""Opt in with a dedicated verification database. Each run owns a random schema."""

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median
from time import perf_counter
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from app.main import app
from core.config import settings
from db.session import get_db
from fastapi.testclient import TestClient
from ingestion.catalog import ingest, now, register
from ingestion.jobs import claim, finish
from models.catalog import Job, Observation, Source
from services.health import report
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from test_catalog import snapshot, spec


@pytest.fixture
def pg(monkeypatch):
    url = os.environ.get("VERIFY_TEST_URL")
    if not url:
        pytest.skip("Set VERIFY_TEST_URL to isolated PostgreSQL")
    parsed = make_url(url)
    assert (
        parsed.database == "verification"
        and parsed.host == "127.0.0.1"
        and parsed.port == 55439
    )
    name = "test_" + uuid4().hex
    owner = create_engine(url)
    with owner.begin() as conn:
        conn.execute(text("create schema " + name))
    scoped = parsed.update_query_dict({"options": "-csearch_path=" + name})
    engine = create_engine(scoped)
    monkeypatch.setattr(
        settings, "database_url", scoped.render_as_string(hide_password=False)
    )
    monkeypatch.chdir(Path(__file__).resolve().parents[1])
    cfg = Config("alembic.ini")
    try:
        command.upgrade(cfg, "20260907_0003")
        with engine.begin() as conn:
            conn.execute(text("insert into restaurants (name) values ('Legacy')"))
        command.upgrade(cfg, "head")
        assert "catalog_sources" in inspect(engine).get_table_names()
        command.downgrade(cfg, "20260907_0003")
        assert "catalog_sources" not in inspect(engine).get_table_names()
        command.upgrade(cfg, "head")
        with engine.begin() as conn:
            assert conn.scalar(text("select count(*) from restaurants")) == 1
        yield sessionmaker(bind=engine, autoflush=False)
    finally:
        engine.dispose()
        with owner.begin() as conn:
            conn.execute(text("drop schema " + name + " cascade"))
        owner.dispose()


def test_atomic_ingestion(pg):
    p = snapshot()

    def submit(_):
        with pg.begin() as db:
            s = register(db, spec(permitted=True))
            return ingest(db, s.id, p).id

    def take(_):
        with pg.begin() as db:
            return claim(db, now())

    with ThreadPoolExecutor(4) as pool:
        assert len(set(pool.map(submit, range(8)))) == 1
        claims = [x for x in pool.map(take, range(8)) if x]
        assert len(claims) == 1
    with pg.begin() as db:
        assert (
            db.query(Source).count()
            == db.query(Observation).count()
            == db.query(Job).count()
            == 1
        )
        finish(
            db, claims[0], dict(payload=snapshot(price="8.50"), digest="v2"), now(), 10
        )
    with pg.begin() as db:
        assert db.query(Job).one().state == "succeeded"
        assert report(db)["metrics"]["valid_prices"] == 1


def test_http_benchmark(pg, monkeypatch):
    start = perf_counter()
    with pg.begin() as db:
        for branch in range(10):
            place = dict(
                spec()["place"],
                address=f"{branch} Main",
                latitude=37 + branch * 0.01,
                name=f"Test {branch}",
            )
            s = register(db, spec(external_id=str(branch), place=place))
            payload = dict(
                snapshot(), restaurant=place["name"], address=place["address"]
            )
            payload["menu_items"] = [
                dict(payload["menu_items"][0], name=f"Item {uuid4().hex[:8]}")
                for i in range(20)
            ]
            ingest(db, s.id, payload)
    print(f"200 imports {(perf_counter() - start):.3f}s")

    def session():
        with pg() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, session)
    with TestClient(app) as client:
        for endpoint in [
            "/homepage",
            "/restaurants?query=Item&max_price=10",
            "/menu-items/1",
        ]:
            times = []
            for i in range(21):
                start = perf_counter()
                response = client.get(endpoint)
                times.append(1000 * (perf_counter() - start))
                assert response.status_code == 200
            print(
                f"{endpoint} median {median(times[1:]):.2f} ms p95 {sorted(times[1:])[18]:.2f} ms"
            )
        assert len(client.get("/menu-items").json()) == 200
        assert len(client.get("/restaurants").json()) == 10
        assert len(client.get("/homepage").json()["meals_under_budget"]) == 5
