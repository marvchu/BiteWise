"""Find official websites for establishments that OSM lists without one.

Two permitted, free methods:
1. Wikidata (CC0): brand:wikidata -> P856 "official website" (chains).
2. Domain guessing with verification: try a handful of domains derived from
   the name (e.g. "Thai Basil" -> thaibasil.com, thaibasilberkeley.com) and
   accept one only if the fetched page names the restaurant AND matches its
   phone number or street address. No search engines are scraped.
"""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Optional

from acquisition.contract import Provenance, RestaurantRecord
from acquisition.geo import normalize_name
from acquisition.http import FetchError, Fetcher

STOPWORDS = {"the", "and", "of", "restaurant", "cafe", "caffe", "kitchen", "house", "bar", "grill", "co", "company"}


def _digits(text: Optional[str]) -> str:
    return re.sub(r"\D", "", text or "")


def candidate_domains(name: str) -> list[str]:
    base = normalize_name(name)
    words = base.split()
    if not words:
        return []
    joined = "".join(words)
    core = "".join(w for w in words if w not in STOPWORDS) or joined
    stems = []
    for stem in (joined, core):
        if stem and stem not in stems and len(stem) >= 4:
            stems.append(stem)
    domains = []
    for stem in stems:
        domains += [f"{stem}.com", f"{stem}berkeley.com", f"{stem}.net"]
    if len(words) > 1:
        domains.append("-".join(words) + ".com")
    # De-duplicate, keep order.
    seen, out = set(), []
    for d in domains:
        if d not in seen:
            seen.add(d)
            out.append(d)
    return out[:6]


def verify_page(record: RestaurantRecord, text: str) -> Optional[str]:
    """Return the matching evidence when the page is this restaurant's site."""
    page = re.sub(r"\s+", " ", text.lower())
    name_key = normalize_name(record.name)
    if not name_key or name_key not in normalize_name(page[:200_000]):
        return None
    phone = _digits(record.phone)[-10:]
    if len(phone) >= 10:
        page_digits = re.sub(r"\D", "", page)
        if phone in page_digits or phone[-7:] in page_digits:
            return f"name + phone {phone}"
    if record.address:
        number_street = record.address.split(",")[0].lower()
        number = number_street.split()[0] if number_street.split() else ""
        street_word = next((w for w in number_street.split()[1:] if len(w) > 3), "")
        if number.isdigit() and re.search(rf"\b{number}\b[^<]{{0,40}}{re.escape(street_word)}", page):
            return f"name + address {number_street}"
    return None


def _try_domains(fetcher: Fetcher, record: RestaurantRecord) -> Optional[tuple[str, str]]:
    for domain in candidate_domains(record.name):
        url = f"https://{domain}/"
        try:
            result = fetcher.get(url, accept="text/html")
        except FetchError:
            continue
        if "html" not in result.content_type.lower():
            continue
        evidence = verify_page(record, result.text)
        if evidence:
            return result.final_url, evidence
    return None


def wikidata_websites(fetcher: Fetcher, qids: list[str]) -> dict[str, str]:
    """P856 via /wiki/Special:EntityData (robots.txt disallows /w/api.php for crawlers)."""
    out: dict[str, str] = {}
    for qid in qids:
        url = f"https://www.wikidata.org/wiki/Special:EntityData/{qid}.json"
        try:
            payload = json.loads(fetcher.get(url, accept="application/json").text)
        except (FetchError, ValueError):
            continue
        for entity in payload.get("entities", {}).values():
            for claim in entity.get("claims", {}).get("P856", []):
                value = claim.get("mainsnak", {}).get("datavalue", {}).get("value")
                if isinstance(value, str) and value.startswith("http"):
                    out[qid] = value
                    break
    return out


def discover_websites(fetcher: Fetcher, restaurants: list[RestaurantRecord], workers: int = 12,
                      max_walk: Optional[int] = None) -> dict:
    now = datetime.now(timezone.utc)
    targets = [r for r in restaurants if not r.website_url and r.category not in ("grocery",)
               and (max_walk is None or (r.walk_minutes_from_campus or 999) <= max_walk)]
    stats = {"candidates": len(targets), "wikidata": 0, "domain_guess": 0}

    qids = sorted({r.external_ids["wikidata"] for r in targets if r.external_ids.get("wikidata")})
    sites = wikidata_websites(fetcher, qids) if qids else {}
    for record in targets:
        qid = record.external_ids.get("wikidata")
        if qid and qid in sites:
            record.website_url = sites[qid]
            record.provenance.append(Provenance(source="wikidata", source_url=f"https://www.wikidata.org/wiki/{qid}",
                                                retrieved_at=now, license="CC0-1.0", note="P856 official website (brand)"))
            stats["wikidata"] += 1

    remaining = [r for r in targets if not r.website_url]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for record, found in zip(remaining, pool.map(lambda r: _try_domains(fetcher, r), remaining)):
            if found:
                url, evidence = found
                record.website_url = url
                record.provenance.append(Provenance(source="domain_guess", source_url=url, retrieved_at=now,
                                                    note=f"verified: {evidence}"))
                stats["domain_guess"] += 1
    return stats
