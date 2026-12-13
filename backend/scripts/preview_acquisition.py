"""Inspect acquisition v1 snapshots and stage individually selected listed prices locally."""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from db.session import SessionLocal, engine
from ingestion.catalog import DAY, fingerprint, ingest, money, norm, now, register
from models.catalog import Observation


def load(folder, name):
    raw = json.loads((folder / (name + ".json")).read_text(encoding="utf8"))
    rows = raw["records"]
    if raw["contract_version"] != "1.0" or len(rows) != raw["count"]:
        raise ValueError(f"Invalid {name} envelope")
    index = {row["id"]: row for row in rows}
    if len(index) != len(rows):
        raise ValueError(f"Duplicate {name} identifiers")
    return index


def host(url):
    return (urlsplit(url or "").hostname or "").removeprefix("www.")


def listed(item, s, r):
    if (
        not s
        or not r
        or s["restaurant_id"] != r["id"]
        or item["restaurant_id"] != r["id"]
        or item["source_id"] != s["id"]
        or item["source_url"] != s["url"]
    ):
        raise ValueError("source mismatch")
    if (
        item["origin"] != "imported"
        or r["origin"] != "imported"
        or s["status"] != "success"
        or s["reliability"] != "official"
        or s["source_type"] not in ("html_menu", "official_website", "pdf_menu")
    ):
        raise ValueError("unsupported origin")
    if (
        not s["url"].startswith("https://")
        or not host(s["url"])
        or host(s["url"]) != host(r["website_url"])
    ):
        raise ValueError("domain mismatch")
    if (
        not r["address"]
        or "berkeley" not in norm(r["address"])
        or r["operating_status"] == "closed"
        or re.search(
            r"hayward|walnut[-_ ]?creek|palo[-_ ]?alto|oakland|san[-_ ]?francisco",
            urlsplit(s["url"]).path,
            re.I,
        )
    ):
        raise ValueError("branch uncertain")
    if (
        item["is_meal"] is not True
        or item["is_addon"] is not False
        or item["is_catering"] is not False
        or item["price_max"]
        or item["sizes"]
        or item["availability"]
        or item["currency"] != "USD"
    ):
        raise ValueError("ambiguous offer")
    if not isinstance(item["price"], str) or not 150 <= money(item["price"]) <= 10000:
        raise ValueError("unsupported price")
    t = datetime.fromisoformat(item["extracted_at"])
    if not t.tzinfo or not now() - 14 * DAY < int(t.timestamp()) <= now():
        raise ValueError("stale observation")
    evidence = item["evidence"]
    if (
        not evidence
        or not item["name"].strip()
        or norm(item["name"]) not in norm(evidence)
        or re.search(
            r"\b(unavailable|catering|extra|add-on|sold out|merchandise)\b",
            evidence,
            re.I,
        )
    ):
        raise ValueError("unsupported item")
    if item["extraction_method"] == "jsonld":
        offer = json.loads(evidence)["offers"]
        if (
            not isinstance(offer, dict)
            or offer.get("priceCurrency") != "USD"
            or Decimal(str(offer["price"])) != Decimal(item["price"])
        ):
            raise ValueError("offer mismatch")
    elif item["extraction_method"] == "html_text":
        tokens = re.findall(r"\$[ |]*(\d+(?:\.\d{1,2})?)(?![\d.,])", evidence)
        if not tokens or {Decimal(v) for v in tokens} != {Decimal(item["price"])}:
            raise ValueError("ambiguous evidence")
    else:
        raise ValueError("unsupported extraction")
    return int(t.timestamp())


def inspect_export(folder):
    restaurants = load(folder, "restaurants")
    sources = load(folder, "sources")
    items = load(folder, "menu_items")
    skips = Counter()
    candidates = {}
    for i in items.values():
        s = sources.get(i["source_id"])
        r = restaurants.get(i["restaurant_id"])
        try:
            observed = listed(i, s, r)
        except (
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            ArithmeticError,
        ) as exc:
            skips[str(exc)[:60]] += 1
            continue
        candidates[fingerprint(i, s, r)] = (i, s, r, observed)
    print(
        "Raw",
        len(items),
        "eligible for review",
        len(candidates),
        "excluded",
        dict(skips),
    )
    return candidates


def stage(db, candidates, approved, watch=False):
    if not approved or approved - set(candidates):
        raise ValueError("Missing or changed approval. Review source data again.")
    batches = defaultdict(list)
    for digest in sorted(approved):
        i, s, r, observed = candidates[digest]
        batches[s["id"], observed, i["extraction_method"]].append((i, s, r))
    for (sid, observed, method), batch in batches.items():
        _, s, r = batch[0]
        items = [entry[0] for entry in batch]
        place = dict(
            name=r["name"],
            address=r["address"],
            latitude=r["latitude"],
            longitude=r["longitude"],
            domain=host(r["website_url"]),
            neighborhood=r["neighborhood"],
            cuisine=r["cuisine"][0] if r["cuisine"] else None,
        )
        source = register(
            db,
            dict(
                place=place,
                provider="acquisition-preview",
                external_id=sid,
                url=s["url"],
                kind="official_menu",
                channel="unknown",
                topic="menu",
                adapter="listed_v1",
                reliability="reviewed",
                permitted=False,
            ),
        )
        if not source.enabled:
            raise ValueError(f"Review duplicate source {sid}")
        if watch and s["automation"] == "allowed" and s["source_type"] == "html_menu":
            register(
                db,
                dict(
                    place=place,
                    provider="menu-watch",
                    external_id=sid,
                    url=s["url"],
                    kind="official_menu",
                    channel="unknown",
                    topic="metadata",
                    adapter="menu_watch",
                    reliability="reviewed",
                    permitted=True,
                    interval=max(7, s["refresh_interval_days"]) * DAY,
                ),
            )
        facts = [
            dict(
                name=i["name"],
                price=i["price"],
                currency="USD",
                category=i["category"] or "Menu",
                kind="meal",
                channel="unknown",
                portion=i["portion"] or "",
                required_modifiers=None,
                complete=False,
                restrictions="Listed price only. Ordering method and extra charges unconfirmed.",
                calories=i["calories"],
                calories_max=i["calories_max"],
            )
            for i in items
        ]
        snapshot = dict(
            restaurant=r["name"],
            address=r["address"],
            observed=observed,
            menu_items=facts,
            evidence="\n".join(i["evidence"] for i in items),
            acquisition_ids=[i["id"] for i in items],
            restaurant_id=r["id"],
        )
        e = ingest(db, source.id, snapshot, method)
        accepted = (
            db.query(Observation).filter_by(evidence_id=e.id, status="listed").count()
        )
        if accepted != len(items):
            raise ValueError(
                f"Review {sid} before staging, {accepted}/{len(items)} accepted"
            )
    print("Listed prices", len(approved), "batches", len(batches))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--report", type=Path)
    p.add_argument("--approved", type=Path)
    p.add_argument("--apply", action="store_true")
    p.add_argument("--watch", action="store_true")
    p.add_argument(
        "--preview", action="store_true", help="Ignore aged or changed fingerprints"
    )
    args = p.parse_args()
    candidates = inspect_export(args.folder)
    if args.report:
        with args.report.open("x", encoding="utf8") as stream:
            json.dump(
                {
                    k: dict(restaurant=r["name"], address=r["address"], item=i)
                    for k, (i, s, r, t) in candidates.items()
                },
                stream,
                indent=2,
            )
    if args.approved:
        target = engine.url
        if (target.host, target.port, target.database) != (
            "127.0.0.1",
            55439,
            "verification",
        ):
            p.error("Only the dedicated verification database is supported")
        with SessionLocal() as db:
            approved = set(json.loads(args.approved.read_text(encoding="utf8")))
            if args.preview:
                skipped = approved - candidates.keys()
                if skipped:
                    print("Skipped changed or expired approvals", len(skipped))
                approved -= skipped
                if not approved:
                    return
            stage(db, candidates, approved, args.watch)
            if args.apply:
                db.commit()
            else:
                db.rollback()
    elif args.apply:
        p.error("Select reviewed record fingerprints with --approved")


if __name__ == "__main__":
    main()
