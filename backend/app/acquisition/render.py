"""Headless rendering for client-rendered restaurant pages (optional, local, free).

Used only for sources the static pass marked JS_REQUIRED (or Wix/Weebly pages
with no server-rendered prices). Rules: robots.txt is checked first with the
same Fetcher; bot-challenge pages are detected and skipped; images, media and
fonts are blocked; one page at a time with a per-host delay.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlsplit

from acquisition.http import CHALLENGE_MARKERS, USER_AGENT, Fetcher, content_hash


@dataclass
class Rendered:
    url: str
    final_url: str
    html: str
    content_hash: str
    fetched_at: datetime


class Renderer:
    def __init__(self, fetcher: Fetcher, timeout_ms: int = 30000, host_delay: float = 3.0):
        from playwright.sync_api import sync_playwright

        self.fetcher = fetcher
        self.timeout_ms = timeout_ms
        self.host_delay = host_delay
        self._last: dict[str, float] = {}
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=True)
        self._context = self._browser.new_context(user_agent=USER_AGENT, java_script_enabled=True)
        self._context.route("**/*", self._block_heavy)

    @staticmethod
    def _block_heavy(route):
        if route.request.resource_type in ("image", "media", "font"):
            return route.abort()
        return route.continue_()

    def render(self, url: str) -> Optional[Rendered]:
        if not self.fetcher.robots_allows(url):
            return None
        host = urlsplit(url).netloc
        wait = self.host_delay - (time.monotonic() - self._last.get(host, 0))
        if wait > 0:
            time.sleep(wait)
        self._last[host] = time.monotonic()
        page = self._context.new_page()
        try:
            page.goto(url, timeout=self.timeout_ms, wait_until="domcontentloaded")
            try:
                page.wait_for_load_state("networkidle", timeout=12000)
            except Exception:  # noqa: BLE001 - long-polling sites never go idle
                pass
            # Lazy-loaded menu sections often render on scroll.
            for _ in range(4):
                page.mouse.wheel(0, 4000)
                page.wait_for_timeout(400)
            html = page.content()
            final_url = page.url
        except Exception:  # noqa: BLE001 - navigation errors/timeouts
            return None
        finally:
            page.close()
        if any(marker.decode() in html[:20000] for marker in CHALLENGE_MARKERS):
            return None  # bot checkpoint: never bypassed
        return Rendered(url=url, final_url=final_url, html=html, content_hash=content_hash(html.encode()),
                        fetched_at=datetime.now(timezone.utc))

    def close(self) -> None:
        try:
            self._context.close()
            self._browser.close()
        finally:
            self._pw.stop()
