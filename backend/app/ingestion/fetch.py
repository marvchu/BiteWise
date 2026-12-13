"""Operator-approved HTTPS checks per invocation, in a disposable process."""

import hashlib
import http.client
import ipaddress
import json
import os
import socket
import ssl
import sys
import time
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

MAX_BYTES = 2_000_000
ADAPTERS = {"json": json.loads}


def check_policy(spec):
    url = urlsplit(spec["url"])
    response = download(
        dict(
            spec,
            url=url._replace(path="/robots.txt", query="", fragment="").geturl(),
            etag=None,
            modified=None,
            digest=None,
        ),
        policy=True,
    )
    if response.get("error") == "HTTP 404":
        return None
    if "rules" not in response:
        return response
    rules = RobotFileParser()
    rules.parse(response["rules"].splitlines())
    for agent in ("BiteWiseBot", "*"):
        if (
            not rules.can_fetch(agent, spec["url"])
            or rules.crawl_delay(agent)
            or rules.request_rate(agent)
        ):
            return {"error": "robots restrictions", "stop": True}
    return None


def fetch(spec):
    if spec.get("adapter") == "menu_watch":
        denied = check_policy(spec)
        if denied:
            return denied
    return download(spec)


def download(spec, policy=False):
    url = urlsplit(spec["url"])
    allowed = os.getenv("BITEWISE_REFRESH_HOSTS", "").lower().split(",")
    if (
        url.scheme != "https"
        or url.hostname not in allowed
        or url.port not in (None, 443)
        or url.username is not None
        or (spec.get("adapter") not in ADAPTERS and spec.get("adapter") != "menu_watch")
    ):
        return {"error": "not permitted", "stop": True}
    address = socket.getaddrinfo(url.hostname, 443, type=socket.SOCK_STREAM)[0][4][0]
    ip = ipaddress.ip_address(address)
    if not ip.is_global or ip.is_multicast:
        return {"error": "restricted address", "stop": True}
    headers = {"User-Agent": "BiteWiseBot/1.0", "Accept-Encoding": "identity"}
    if spec["etag"]:
        headers["If-None-Match"] = spec["etag"]
    if spec["modified"]:
        headers["If-Modified-Since"] = spec["modified"]
    conn = http.client.HTTPSConnection(url.hostname, timeout=10)
    try:
        with socket.create_connection((address, 443), timeout=10) as raw:
            conn.sock = ssl.create_default_context().wrap_socket(
                raw, server_hostname=url.hostname
            )
            conn.request(
                "GET",
                (url.path or "/") + ("?" + url.query if url.query else ""),
                headers=headers,
            )
            r = conn.getresponse()
            if r.status == 304 and spec["digest"]:
                return {"unchanged": True}
            if r.status != 200:
                return {"error": f"HTTP {r.status}", "stop": r.status < 500}
            body = r.read(MAX_BYTES + 1)
            if (
                len(body) > MAX_BYTES
                or r.getheader("Content-Encoding", "identity") != "identity"
            ):
                return {"error": "size or encoding", "stop": True}
            if policy:
                if b"<html" in body.lower():
                    return {"error": "invalid robots response", "stop": True}
                return {"rules": body.decode("utf-8-sig")}
            digest = hashlib.sha256(body).hexdigest()
            result = dict(
                digest=digest,
                etag=r.getheader("ETag"),
                modified=r.getheader("Last-Modified"),
                size=len(body),
            )
            if digest == spec["digest"]:
                return dict(result, unchanged=True)
            if spec.get("adapter") == "menu_watch":
                if (
                    not body
                    or "text/html" not in r.getheader("Content-Type", "").lower()
                ):
                    return {"error": "unexpected menu format", "stop": True}
                return result
            started = time.monotonic()
            try:
                payload = ADAPTERS[spec.get("adapter")](body)
                if not isinstance(payload, dict):
                    raise ValueError()
                json.dumps(payload, allow_nan=False)
            except Exception:
                return {"error": "extraction failed", "size": len(body)}
            return dict(
                result,
                payload=payload,
                extraction_ms=int(1000 * (time.monotonic() - started)),
            )
    finally:
        conn.close()


if __name__ == "__main__":
    try:
        print(json.dumps(fetch(json.load(sys.stdin))))
    except Exception as exc:
        print(json.dumps({"error": type(exc).__name__}))
