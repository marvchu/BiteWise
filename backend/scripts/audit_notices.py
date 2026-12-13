"""Read-only triage. No notice can be published by this command."""

import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


def reason(row, at):
    if not row.get("evidence") or not row.get("source_url", "").startswith("https://"):
        return "missing evidence"
    if "offer_type" in row:
        if row["status"] != "active":
            return "unverified"
        if not row["start_date"] or not row["end_date"]:
            return "missing date"
        if not row["start_date"] <= at.date().isoformat() <= row["end_date"]:
            return "outside window"
        if not any(
            row[k] for k in ("promo_price", "discount_amount", "discount_percent")
        ):
            return "no explicit savings"
        if row["applies_to_food"] is not True:
            return "food eligibility unclear"
    else:
        if not row["ends_at"]:
            return "missing end"
        end = datetime.fromisoformat(row["ends_at"])
        if end <= at:
            return "expired"
        if end <= datetime.fromisoformat(row["starts_at"]):
            return "invalid window"
        if not re.search(r"\b(free|complimentary|no cost)\b", row["evidence"], re.I):
            return "free access unclear"
    return "manual verification required"


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1] / "data" / "acquisition"
    at = datetime.now(timezone.utc)
    for name in ("offers", "free_food_events"):
        rows = json.loads((root / f"{name}.json").read_text("utf8"))["records"]
        print(name, dict(Counter(reason(row, at) for row in rows)))
