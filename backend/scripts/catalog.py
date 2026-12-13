"""Operator-only registration and offline import. No external requests."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from db.session import SessionLocal
from ingestion.catalog import ingest, register


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("registration", type=Path)
    parser.add_argument("snapshot", type=Path, nargs="?")
    args = parser.parse_args()
    with SessionLocal.begin() as db:
        s = register(db, json.loads(args.registration.read_text(encoding="utf8")))
        print("Source", s.id, "enabled", s.enabled)
        if args.snapshot and s.enabled:
            e = ingest(db, s.id, json.loads(args.snapshot.read_text(encoding="utf8")))
            print("Evidence", e.id, "Check verification records for quarantined rows")


if __name__ == "__main__":
    main()
