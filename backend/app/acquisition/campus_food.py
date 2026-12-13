"""Recurring campus food programs (Basic Needs Center).

These pages publish schedules as prose. We keep the schedule text verbatim as
evidence, parse only what is unambiguous (closure notices and reopen dates),
and never infer hours for a semester that has not been published.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo

from acquisition.contract import DataOrigin, FoodCertainty, FreeFoodEventRecord
from acquisition.extract.base import stable_id
from acquisition.extract.html_menu import html_lines, soupify
from acquisition.http import FetchError, Fetcher

PACIFIC = ZoneInfo("America/Los_Angeles")

PROGRAMS = [
    {
        "url": "https://basicneeds.berkeley.edu/pantry",
        "title": "Basic Needs Food Pantry",
        "host": "UC Berkeley Basic Needs Center",
        "location": "bNorth, lower level of MLK Jr. Student Union",
        "food": "free groceries and pantry staples",
        "audience": "students",
        "eligibility": "UC Berkeley students, grad students, visiting scholars and postdocs; Cal ID required; up to once per week",
        "reopen_label": r"food pantry reopens",
    },
]

DAY_LINE_RE = re.compile(r"^(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b[^:]*:\s*(.*)$", re.I)
REOPEN_RE = re.compile(r"reopens?:?\s*(?:mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)[a-z]*,?\s*(\d{1,2})/(\d{1,2})"
                       r"(?:/(\d{2,4}))?(?:\s*at\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm))?", re.I)
CLOSED_NOTICE_RE = re.compile(r"\b(closed for [^.]+?|will be closed[^.]*)(?=\.|$|-)", re.I)


def _reopen(lines: list[str], label: str, now: datetime) -> Optional[datetime]:
    for line in lines:
        if re.search(label, line, re.I):
            match = REOPEN_RE.search(line)
            if not match:
                continue
            month, day, year, hour, minute, mer = match.groups()
            year_i = int(year) + (2000 if year and len(year) == 2 else 0) if year else now.year
            if not year and (int(month), int(day)) < (now.month, now.day):
                year_i += 1
            h = int(hour or 9)
            if mer and mer.lower() == "pm" and h < 12:
                h += 12
            return datetime(year_i, int(month), int(day), h, int(minute or 0), tzinfo=PACIFIC)
    return None


def _schedule(lines: list[str]) -> tuple[Optional[str], list[str]]:
    """Return the hours heading (e.g. 'Food Pantry Hours (Fall 2026)') and the weekday lines under it."""
    heading = None
    out: list[str] = []
    for i, line in enumerate(lines):
        if re.search(r"\bhours\b", line, re.I) and len(line) < 80 and heading is None:
            heading = line
            # Weekday lines may be split as "Monday:" / "1 - 2:30 pm | 3 - 4:30 pm".
            j = i + 1
            while j < len(lines) and len(out) < 7:
                match = DAY_LINE_RE.match(lines[j])
                if match:
                    times = match.group(2) or (lines[j + 1] if j + 1 < len(lines) else "")
                    out.append(f"{match.group(1).title()}: {times.strip()}")
                elif out and not re.search(r"\d", lines[j]):
                    break
                j += 1
            break
    return heading, out


MANUAL_PROGRAMS_FILE = Path(__file__).resolve().parents[2] / "data" / "acquisition" / "manual_food_programs.json"


def manual_programs(path: Path = MANUAL_PROGRAMS_FILE) -> list[FreeFoodEventRecord]:
    if not path.exists():
        return []
    rows = json.loads(path.read_text(encoding="utf-8")).get("records", [])
    return [FreeFoodEventRecord(id=stable_id("program", row["source_url"]), origin=DataOrigin.MANUAL, **row) for row in rows]


def recurring_programs(fetcher: Fetcher, now: Optional[datetime] = None) -> tuple[list[FreeFoodEventRecord], dict]:
    now = now or datetime.now(timezone.utc)
    events: list[FreeFoodEventRecord] = []
    stats: dict = {"program_pages": 0}
    for program in PROGRAMS:
        try:
            result = fetcher.get(program["url"], use_cache=False)
        except FetchError as exc:
            stats[f"error:{program['url']}"] = exc.category
            manual = [m for m in manual_programs() if m.source_url == program["url"]]
            events.extend(manual)
            stats["manual_fallback"] = stats.get("manual_fallback", 0) + len(manual)
            continue
        stats["program_pages"] += 1
        lines, _ = html_lines(soupify(result.text))
        heading, schedule = _schedule(lines)
        reopen = _reopen(lines, program["reopen_label"], now.astimezone(PACIFIC))
        closure = next((m.group(0) for l in lines for m in [CLOSED_NOTICE_RE.search(l)] if m), None)
        evidence_parts = [p for p in [closure, next((l for l in lines if re.search(program["reopen_label"], l, re.I)), None),
                                      heading, *schedule] if p]
        starts_at = reopen or now
        schedule_text = "; ".join(schedule) if schedule else None
        note = None
        if heading and reopen:
            note = f"Posted schedule is '{heading}'; confirm hours for the reopening term on the source page."
        events.append(FreeFoodEventRecord(
            id=stable_id("program", program["url"]),
            title=program["title"] + (" (reopens)" if reopen and reopen > now else ""),
            host_name=program["host"],
            starts_at=starts_at,
            ends_at=None,
            location_name=program["location"],
            food_description=program["food"],
            food_certainty=FoodCertainty.GUARANTEED,
            audience=program["audience"],
            eligibility=program["eligibility"] + (f". {note}" if note else ""),
            rsvp_required=True,  # virtual line sign-up
            registration_url=program["url"],
            recurring=f"weekly during term: {schedule_text}" if schedule_text else "weekly during term (see source)",
            source_url=program["url"],
            source_name="basicneeds.berkeley.edu",
            evidence=" | ".join(evidence_parts)[:600] or program["title"],
            verified_at=result.fetched_at,
        ))
    return events, stats
