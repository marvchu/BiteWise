"""Operator-only registration and offline import. No external requests."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from db.session import SessionLocal
from ingestion.catalog import Fact, Metadata, Offer, Registration, ingest, register
from models.catalog import Notice, Observation, Review


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("registration", type=Path, nargs="?")
    parser.add_argument(
        "--schemas",
        action="store_true",
        help="Print JSON schemas without database access",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Validate in a rolled back transaction"
    )
    parser.add_argument("snapshot", type=Path, nargs="?")
    args = parser.parse_args()
    if args.schemas:
        print(
            json.dumps(
                {
                    m.__name__: m.model_json_schema()
                    for m in (Registration, Fact, Offer, Metadata)
                },
                indent=2,
            )
        )
        return
    if not args.registration:
        parser.error("provide registration JSON")
    with SessionLocal() as db:
        s = register(db, json.loads(args.registration.read_text(encoding="utf8")))
        print("Source", s.id, "enabled", s.enabled)
        if args.snapshot and s.enabled:
            e = ingest(db, s.id, json.loads(args.snapshot.read_text(encoding="utf8")))
            print(
                "Evidence",
                e.id,
                "observations",
                db.query(Observation).filter_by(evidence_id=e.id).count(),
                "notices",
                db.query(Notice).filter_by(evidence_id=e.id).count(),
            )
            for r in db.query(Review).filter_by(evidence_id=e.id, status="pending"):
                print("Pending", r.reason, "row", r.details.get("index", "-"))
        if args.dry_run:
            db.rollback()
            print("Dry run rolled back")
        else:
            db.commit()


if __name__ == "__main__":
    main()
