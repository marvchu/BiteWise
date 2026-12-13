"""One operator-approved HTTPS request per invocation, in a disposable process."""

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

MAX_BYTES = 2_000_000
ADAPTERS = {"json": json.loads}


def fetch(spec):
    url = urlsplit(spec["url"])
    allowed = os.getenv("BITEWISE_REFRESH_HOSTS", "").lower().split(",")
    if (
        url.scheme != "https"
        or url.hostname not in allowed
        or url.port not in (None, 443)
        or url.username is not None
        or spec["adapter"] not in ADAPTERS
    ):
        return {"error": "not permitted", "stop": True}
    address = socket.getaddrinfo(url.hostname, 443, type=socket.SOCK_STREAM)[0][4][0]
    ip = ipaddress.ip_address(address)
    if not ip.is_global or ip.is_multicast:
        return {"error": "restricted address", "stop": True}
    headers = {"User-Agent": "BiteWise/1.0", "Accept-Encoding": "identity"}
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
            digest = hashlib.sha256(body).hexdigest()
            result = dict(
                digest=digest,
                etag=r.getheader("ETag"),
                modified=r.getheader("Last-Modified"),
                size=len(body),
            )
            if digest == spec["digest"]:
                return dict(result, unchanged=True)
            started = time.monotonic()
            try:
                payload = ADAPTERS[spec["adapter"]](body)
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
