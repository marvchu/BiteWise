"""Opt-in local production-bundle smoke test, no external requests."""

import os
import secrets
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from app.main import app
from db.session import get_db
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from ingestion.catalog import ingest, register
from test_catalog import catalog as catalog
from test_catalog import snapshot, spec


@pytest.mark.skipif(
    not os.getenv("VERIFY_BROWSER"), reason="build frontend and set VERIFY_BROWSER"
)
def test_portal(catalog, monkeypatch):
    from playwright.sync_api import sync_playwright

    token = secrets.token_urlsafe(32)
    monkeypatch.setenv("BITEWISE_ADMIN_TOKEN", token)
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: catalog)
    s = register(catalog, spec())
    ingest(catalog, s.id, snapshot())
    catalog.commit()
    dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    site = FastAPI()
    site.mount("/api", app)
    site.mount("/assets", StaticFiles(directory=dist / "assets"))

    @site.get("/{path:path}")
    def index(path: str):
        return FileResponse(
            dist / (path if path in {"bite.svg", "bowl.svg"} else "index.html")
        )

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        root = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(
            uvicorn.Config(site, access_log=False, log_level="error")
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            with sync_playwright() as pw:
                browser = pw.chromium.launch(
                    channel=os.getenv("VERIFY_BROWSER"), headless=True
                )
                page = browser.new_page(viewport={"width": 375, "height": 812})
                page.set_default_timeout(5000)
                page.route(
                    "**/*",
                    lambda route: (
                        route.continue_()
                        if route.request.url.startswith(root + "/")
                        else route.abort()
                    ),
                )
                errors = []
                page.on("pageerror", lambda err: errors.append(str(err)))
                for path in ["/", "/restaurant", "/contribute", "/ops"]:
                    page.goto(root + path)
                    page.locator("h1").first.wait_for()
                    if path == "/":
                        page.get_by_role(
                            "heading", name="Bowl", exact=True
                        ).first.wait_for()
                        page.get_by_role("button", name="Filters", exact=True).click()
                        page.get_by_label("Pickup or dine-in").select_option("pickup")
                        page.get_by_role("button", name="Use dark theme").click()
                        page.get_by_role("button", name="Use light theme").click()
                        page.get_by_label("All food", exact=True).select_option("snack")
                        page.get_by_text("No food matches these filters").wait_for()
                        page.get_by_role("button", name="Clear filters").first.click()
                        page.get_by_role(
                            "button", name="View Bowl details"
                        ).first.click()
                        page.get_by_role("dialog").wait_for()
                        page.keyboard.press("Escape")
                        page.get_by_role("searchbox").fill("Bowl")
                        page.get_by_role("button", name="Search", exact=True).click()
                        page.locator(".restaurant-result").wait_for()
                        page.get_by_text("Back to all food", exact=False).click()
                        page.locator("#featured-title").wait_for()
                        for tab, empty in [
                            ("Deals", "No active deals right now"),
                            ("Free food", "No verified events today"),
                        ]:
                            page.get_by_role("button", name=tab, exact=True).click()
                            page.get_by_text(empty).wait_for()
                        page.get_by_role(
                            "button", name="Restaurants", exact=True
                        ).click()
                        page.locator(".restaurant-result").wait_for()
                        page.get_by_role("button", name="Bowls", exact=True).click()
                        assert page.get_by_role("searchbox").input_value() == "bowl"
                        page.get_by_role("button", name="Discover", exact=True).click()
                        page.set_viewport_size({"width": 1280, "height": 900})
                        page.get_by_role("button", name="Next Food categories").click()
                        page.wait_for_function(
                            "document.querySelector('.shortcuts .rail').scrollLeft>10"
                        )
                        page.set_viewport_size({"width": 375, "height": 812})
                    if path == "/contribute":
                        page.locator("select[name=restaurant_id]").select_option("1")
                        page.locator("textarea").fill("Synthetic menu test")
                        page.locator("input[name=observed]").fill("2025-01-01T10:00")
                        page.get_by_text("Send for review").click()
                        page.get_by_text("Pending review", exact=False).wait_for()
                    if path == "/ops":
                        page.get_by_label("Admin token").fill(token)
                        page.get_by_text("Load report").click()
                        page.get_by_text("View submission").click()
                        page.get_by_text("Synthetic menu test", exact=False).wait_for()
                        page.get_by_text("Close", exact=True).click()
                        page.get_by_label("Decision reason", exact=False).fill(
                            "Test rejection"
                        )
                        page.get_by_text("reject", exact=True).click()
                        page.get_by_text("Saved.", exact=False).wait_for()
                    assert page.evaluate(
                        "document.documentElement.scrollWidth <= innerWidth"
                    ), path
                assert not errors
                browser.close()
        finally:
            server.should_exit = True
            thread.join(5)
