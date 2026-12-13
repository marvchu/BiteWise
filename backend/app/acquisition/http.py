"""Polite HTTP fetching for acquisition.

- Checks robots.txt for every host before fetching (fails closed only when
  robots explicitly disallows; unreachable robots.txt is treated as allow,
  matching the robots exclusion standard).
- Per-host minimum delay between requests.
- Timeouts, exponential backoff with jitter on 429/5xx/network errors.
- Respects Retry-After.
- Conditional requests (ETag / Last-Modified) against an on-disk cache.
- Content hashing so unchanged pages can be skipped downstream.
- Structured JSON-lines log of every request.
"""

from __future__ import annotations

import hashlib
import json
import random
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

import os

# Some sites (e.g. Wikimedia) require contact details in the User-Agent. Set
# BITEWISE_BOT_CONTACT (a URL or email you control) to enable them; none is sent by default.
_CONTACT = os.environ.get("BITEWISE_BOT_CONTACT", "").strip()
USER_AGENT = ("BiteWiseBot/0.1 (+student food-price research project; respects robots.txt"
              + (f"; contact: {_CONTACT}" if _CONTACT else "") + ")")
RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504}
CHALLENGE_MARKERS = (b"cf_chl", b"challenge-platform", b"Just a moment...", b"captcha", b"px-captcha", b"Incapsula", b"_Incapsula_")


def is_challenge(status: int, body: bytes) -> bool:
    """Bot-protection interstitials (Cloudflare, PerimeterX, Imperva). Never bypassed."""
    return status in (403, 429, 503) and any(m in body[:20000] for m in CHALLENGE_MARKERS)


class FetchError(Exception):
    def __init__(self, category: str, message: str, status: Optional[int] = None):
        super().__init__(message)
        self.category = category  # robots_disallowed, http_4xx, http_5xx, timeout, network, too_large
        self.status = status


@dataclass
class FetchResult:
    url: str
    final_url: str
    status: int
    content: bytes
    content_type: str
    content_hash: str
    fetched_at: datetime
    from_cache: bool = False
    not_modified: bool = False
    etag: Optional[str] = None
    last_modified: Optional[str] = None

    @property
    def text(self) -> str:
        for enc in ("utf-8", "cp1252", "latin-1"):
            try:
                return self.content.decode(enc)
            except UnicodeDecodeError:
                continue
        return self.content.decode("utf-8", errors="replace")


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass
class Fetcher:
    cache_dir: Optional[Path] = None
    log_path: Optional[Path] = None
    min_host_delay: float = 2.0
    timeout: float = 20.0
    max_retries: int = 3
    max_bytes: int = 15_000_000
    respect_robots: bool = True
    cache_ttl_seconds: Optional[float] = None  # serve cache without revalidation within TTL
    _client: httpx.Client = field(init=False)
    _robots: dict[str, Optional[RobotFileParser]] = field(default_factory=dict, init=False)
    _challenged: set[str] = field(default_factory=set, init=False)
    _denied: set[str] = field(default_factory=set, init=False)
    _crawl_delay: dict[str, float] = field(default_factory=dict, init=False)
    _last_hit: dict[str, float] = field(default_factory=dict, init=False)
    _host_locks: dict[str, threading.Lock] = field(default_factory=dict, init=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False)

    def __post_init__(self) -> None:
        self._client = httpx.Client(
            headers={"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.8"},
            follow_redirects=True,
            timeout=self.timeout,
        )
        if self.cache_dir:
            self.cache_dir.mkdir(parents=True, exist_ok=True)

    # ---- logging -------------------------------------------------------
    def _log(self, **event) -> None:
        if not self.log_path:
            return
        event["ts"] = datetime.now(timezone.utc).isoformat()
        line = json.dumps(event, default=str)
        with self._lock:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")

    # ---- politeness ----------------------------------------------------
    def _host_lock(self, host: str) -> threading.Lock:
        with self._lock:
            return self._host_locks.setdefault(host, threading.Lock())

    def _wait_turn(self, host: str) -> None:
        last = self._last_hit.get(host)
        if last is not None:
            delay = max(self.min_host_delay, min(self._crawl_delay.get(host, 0.0), 30.0)) - (time.monotonic() - last)
            if delay > 0:
                time.sleep(delay)
        self._last_hit[host] = time.monotonic()

    def robots_allows(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        with self._host_lock(parts.netloc):
            if origin not in self._robots:
                parser: Optional[RobotFileParser] = RobotFileParser()
                try:
                    self._wait_turn(parts.netloc)
                    resp = self._client.get(origin + "/robots.txt", timeout=10)
                    if is_challenge(resp.status_code, resp.content):
                        self._challenged.add(origin)
                        parser = None
                    elif resp.status_code in (401, 403):
                        # The server refuses this client outright (WAF / auth). Not a robots rule,
                        # but every page fetch would be refused too; record as access denied.
                        self._denied.add(origin)
                        parser = None
                    elif resp.status_code >= 400:
                        parser = None  # no robots.txt -> allowed
                    else:
                        parser.parse(resp.text.splitlines())
                        delay = parser.crawl_delay(USER_AGENT) or parser.crawl_delay("*")
                        if delay:
                            self._crawl_delay[parts.netloc] = float(delay)
                except httpx.HTTPError:
                    parser = None
                self._robots[origin] = parser
            parser = self._robots[origin]
        if parser is None:
            return True
        return parser.can_fetch(USER_AGENT, url) and parser.can_fetch("*", url)

    # ---- cache ---------------------------------------------------------
    def _cache_paths(self, url: str) -> tuple[Path, Path] | None:
        if not self.cache_dir:
            return None
        key = hashlib.sha1(url.encode()).hexdigest()
        return self.cache_dir / f"{key}.body", self.cache_dir / f"{key}.json"

    def _read_cache(self, url: str) -> Optional[tuple[bytes, dict]]:
        paths = self._cache_paths(url)
        if not paths or not paths[0].exists() or not paths[1].exists():
            return None
        try:
            return paths[0].read_bytes(), json.loads(paths[1].read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None  # concurrent write or corrupt entry: treat as a miss

    def _write_cache(self, url: str, result: FetchResult) -> None:
        paths = self._cache_paths(url)
        if not paths:
            return
        body_tmp = paths[0].with_suffix(f".{threading.get_ident()}.tmp")
        body_tmp.write_bytes(result.content)
        body_tmp.replace(paths[0])
        meta_tmp = paths[1].with_suffix(f".{threading.get_ident()}.tmp")
        meta_tmp.write_text(
            json.dumps(
                {
                    "url": url,
                    "final_url": result.final_url,
                    "status": result.status,
                    "content_type": result.content_type,
                    "etag": result.etag,
                    "last_modified": result.last_modified,
                    "fetched_at": result.fetched_at.isoformat(),
                    "stored_at": time.time(),
                }
            ),
            encoding="utf-8",
        )
        meta_tmp.replace(paths[1])

    # ---- fetch ---------------------------------------------------------
    def get(self, url: str, *, accept: str = "*/*", use_cache: bool = True) -> FetchResult:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https"):
            raise FetchError("invalid_url", f"unsupported URL {url}")
        origin = f"{parts.scheme}://{parts.netloc}"
        allowed = self.robots_allows(url)
        if origin in self._challenged:
            self._log(event="fetch", url=url, outcome="anti_bot")
            raise FetchError("anti_bot", f"bot-protection challenge on {origin}; not bypassed")
        if origin in self._denied:
            self._log(event="fetch", url=url, outcome="access_denied")
            raise FetchError("access_denied", f"server refuses automated client on {origin} (HTTP 401/403 on robots.txt)")
        if not allowed:
            self._log(event="fetch", url=url, outcome="robots_disallowed")
            raise FetchError("robots_disallowed", f"robots.txt disallows {url}")

        cached = self._read_cache(url) if use_cache else None
        headers = {"Accept": accept}
        if cached:
            body, meta = cached
            if self.cache_ttl_seconds and time.time() - meta.get("stored_at", 0) < self.cache_ttl_seconds:
                return FetchResult(
                    url=url,
                    final_url=meta["final_url"],
                    status=meta["status"],
                    content=body,
                    content_type=meta["content_type"],
                    content_hash=content_hash(body),
                    fetched_at=datetime.fromisoformat(meta["fetched_at"]),
                    from_cache=True,
                    etag=meta.get("etag"),
                    last_modified=meta.get("last_modified"),
                )
            if meta.get("etag"):
                headers["If-None-Match"] = meta["etag"]
            if meta.get("last_modified"):
                headers["If-Modified-Since"] = meta["last_modified"]

        attempt = 0
        while True:
            attempt += 1
            started = time.monotonic()
            with self._host_lock(parts.netloc):
                self._wait_turn(parts.netloc)
            try:
                resp = self._client.get(url, headers=headers)
            except httpx.TimeoutException as exc:
                err = FetchError("timeout", str(exc))
            except httpx.HTTPError as exc:
                err = FetchError("network", f"{type(exc).__name__}: {exc}")
            else:
                elapsed = round(time.monotonic() - started, 3)
                if resp.status_code == 304 and cached:
                    body, meta = cached
                    self._log(event="fetch", url=url, status=304, outcome="not_modified", elapsed=elapsed)
                    return FetchResult(
                        url=url,
                        final_url=meta["final_url"],
                        status=200,
                        content=body,
                        content_type=meta["content_type"],
                        content_hash=content_hash(body),
                        fetched_at=datetime.now(timezone.utc),
                        from_cache=True,
                        not_modified=True,
                        etag=meta.get("etag"),
                        last_modified=meta.get("last_modified"),
                    )
                if resp.status_code < 400:
                    body = resp.content
                    if len(body) > self.max_bytes:
                        raise FetchError("too_large", f"{len(body)} bytes", resp.status_code)
                    result = FetchResult(
                        url=url,
                        final_url=str(resp.url),
                        status=resp.status_code,
                        content=body,
                        content_type=resp.headers.get("content-type", ""),
                        content_hash=content_hash(body),
                        fetched_at=datetime.now(timezone.utc),
                        etag=resp.headers.get("etag"),
                        last_modified=resp.headers.get("last-modified"),
                    )
                    try:
                        self._write_cache(url, result)
                    except OSError:
                        pass  # cache is best-effort (Windows file locks under concurrency)
                    self._log(
                        event="fetch", url=url, final_url=result.final_url, status=resp.status_code,
                        outcome="ok", bytes=len(body), elapsed=elapsed, attempt=attempt,
                    )
                    return result
                if is_challenge(resp.status_code, resp.content):
                    self._challenged.add(origin)
                    self._log(event="fetch", url=url, status=resp.status_code, outcome="anti_bot")
                    raise FetchError("anti_bot", f"bot-protection challenge on {origin}; not bypassed", resp.status_code)
                category = "http_5xx" if resp.status_code >= 500 else "http_4xx"
                if resp.status_code in (401, 403):
                    category = "access_denied"
                if resp.status_code == 429:
                    category = "rate_limited"
                err = FetchError(category, f"HTTP {resp.status_code} for {url}", resp.status_code)
                if resp.status_code not in RETRYABLE_STATUS:
                    self._log(event="fetch", url=url, status=resp.status_code, outcome=category, attempt=attempt)
                    raise err
                retry_after = resp.headers.get("retry-after")
                if retry_after and retry_after.isdigit():
                    time.sleep(min(int(retry_after), 60))
            self._log(event="fetch", url=url, outcome=err.category, error=str(err), attempt=attempt)
            if attempt > self.max_retries:
                raise err
            time.sleep(min(30.0, (2 ** attempt) + random.random()))

    def close(self) -> None:
        self._client.close()
