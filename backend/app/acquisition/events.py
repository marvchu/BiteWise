"""Campus free-food event intelligence.

Sources (see docs/data-acquisition/SOURCE_RESEARCH.md):
- events.berkeley.edu (LiveWhale Calendar) public JSON feed under /live/json/,
  allowed by robots.txt. Official campus calendar.
- Basic Needs Center food programs (recurring pantry / meal programs).
- CalLink (Campus Labs Engage): /api/ disallowed by robots.txt and event feeds
  require sign-in -> manual URL registration only.

An event is only emitted when its text explicitly mentions food being
provided; free admission alone never counts. Certainty is graded:
GUARANTEED ("lunch will be provided"), LIMITED ("while supplies last"),
MENTIONED (food words present but provision not explicit).
"""

from __future__ import annotations

import html as html_lib
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from acquisition.contract import FoodCertainty, FreeFoodEventRecord
from acquisition.extract.base import stable_id
from acquisition.http import FetchError, Fetcher

LIVEWHALE_BASE = "https://events.berkeley.edu/live/json/events"
LIVEWHALE_FIELDS = "description,summary,location,group_title,tags,event_types,registration,custom_admission_information,custom_room,cost"

FOOD_NOUNS = (r"(food|lunch|dinner|breakfast|brunch|pizza|snacks?|refreshments?|meals?|boba|donuts?|doughnuts?|"
              r"bagels?|cookies?|tacos?|burritos?|sandwich(es)?|coffee and (pastries|snacks)|light bites|treats|"
              r"ice cream|dessert|hors d'?oeuvres|appetizers|catering|potluck|bbq|barbecue|dim sum|empanadas|"
              r"cake|cupcakes|popcorn|bento|banh mi|ramen|thanksgiving dinner|groceries|produce)")
GUARANTEED_RE = re.compile(
    rf"\bfree {FOOD_NOUNS}\b|\b(light )?{FOOD_NOUNS}( (and|&) (drinks|beverages|refreshments))? (will be|is|are|to be|shall be) (provided|served|available|offered)\b|"
    rf"\b(provid(e|es|ing)|serv(e|es|ing)|offer(s|ing)?) (free |complimentary |light |a |some )*{FOOD_NOUNS}\b|"
    rf"\bcomplimentary {FOOD_NOUNS}\b|\b{FOOD_NOUNS} (provided|included)\b|\bwith (free )?{FOOD_NOUNS}( and drinks)? provided\b|"
    rf"\b(join us|come) for (free )?{FOOD_NOUNS}\b|\bfood (pantry|distribution|giveaway)\b|\bfree (grocer(y|ies)|produce)\b",
    re.I,
)
LIMITED_RE = re.compile(r"\bwhile (supplies|they) last\b|\bfirst[- ]come,? first[- ]serve[d]?\b|\blimited (quantities|supply|food)\b", re.I)
MENTIONED_RE = re.compile(rf"\b{FOOD_NOUNS}\b", re.I)
NOT_FREE_FOOD_RE = re.compile(r"\b(food (systems|security|justice|policy|science|studies|history|writing|insecurity)|"
                              r"(lunch|brown bag)[- ](talk|seminar|lecture)s? \(bring your own|bring your own (lunch|food)|"
                              r"byo[lf]|food for thought|potluck: bring|ticket(s)? required|\$\d+ (per|ticket|admission))\b", re.I)
RESTRICTED_RE = re.compile(r"\b(members only|for (members|majors|staff|faculty|graduate students|grad students|"
                           r"undergraduates|transfer students|first[- ]gen\w*|residents|employees) only|open only to|"
                           r"invitation only|invite[- ]only|by invitation|closed event|private event)\b", re.I)
RSVP_RE = re.compile(r"\b(rsvp|register|registration|sign[- ]?up)\b", re.I)


def _strip_html(text: Optional[str]) -> str:
    if not text:
        return ""
    text = re.sub(r"<(br|/p|/li|/div)[^>]*>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"[ \t]+", " ", html_lib.unescape(text)).strip()


def classify_food(text: str) -> tuple[FoodCertainty, Optional[str]]:
    """Return certainty and the sentence that supports it."""
    if not text:
        return FoodCertainty.NONE, None
    sentences = re.split(r"(?<=[.!?\n])\s+", text)
    guaranteed = next((s for s in sentences if GUARANTEED_RE.search(s) and not NOT_FREE_FOOD_RE.search(s)), None)
    if guaranteed:
        if LIMITED_RE.search(text):
            return FoodCertainty.LIMITED, guaranteed.strip()[:400]
        return FoodCertainty.GUARANTEED, guaranteed.strip()[:400]
    mentioned = next((s for s in sentences if MENTIONED_RE.search(s) and not NOT_FREE_FOOD_RE.search(s)), None)
    if mentioned and re.search(r"\b(free|provided|served|complimentary|available)\b", mentioned, re.I):
        return FoodCertainty.MENTIONED, mentioned.strip()[:400]
    return FoodCertainty.NONE, None


def _food_description(evidence: str) -> Optional[str]:
    match = MENTIONED_RE.findall(evidence)
    words = sorted({(m[0] if isinstance(m, tuple) else m).lower() for m in match})
    return ", ".join(words) or None


def _parse_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def parse_livewhale(payload: dict, verified_at: datetime) -> list[FreeFoodEventRecord]:
    events: list[FreeFoodEventRecord] = []
    for row in payload.get("data", []):
        if row.get("is_canceled"):
            continue
        title = _strip_html(row.get("title"))
        body = "\n".join(filter(None, [
            title,
            _strip_html(row.get("summary")),
            _strip_html(row.get("description")),
            _strip_html(row.get("custom_admission_information")),
        ]))
        certainty, evidence = classify_food(body)
        if certainty == FoodCertainty.NONE:
            continue
        starts = _parse_dt(row.get("date_iso"))
        if starts is None:
            continue
        ends = _parse_dt(row.get("date2_iso"))
        restricted = RESTRICTED_RE.search(body)
        location = _strip_html(row.get("location")) or None
        if row.get("custom_room") and location and row["custom_room"] not in location:
            location = f"{_strip_html(row['custom_room'])}, {location}"
        events.append(FreeFoodEventRecord(
            id=stable_id("livewhale", str(row.get("id")), row.get("date_iso") or ""),
            title=title,
            host_name=_strip_html(row.get("group_title")) or None,
            starts_at=starts,
            ends_at=ends,
            location_name=location,
            food_description=_food_description(evidence or ""),
            food_certainty=certainty,
            audience="restricted" if restricted else "public",
            eligibility=restricted.group(0) if restricted else None,
            rsvp_required=True if (row.get("has_registration") or RSVP_RE.search(body)) else None,
            registration_url=row.get("url") if row.get("has_registration") else None,
            recurring="repeats" if row.get("repeats") else None,
            source_url=row.get("url") or LIVEWHALE_BASE,
            source_name="events.berkeley.edu",
            evidence=evidence or title,
            verified_at=verified_at,
        ))
    return events


def fetch_livewhale(fetcher: Fetcher, days: int = 21, now: Optional[datetime] = None) -> tuple[list[FreeFoodEventRecord], dict]:
    now = now or datetime.now(timezone.utc)
    start = now.date()
    end = (now + timedelta(days=days)).date()
    events: list[FreeFoodEventRecord] = []
    stats = {"livewhale_pages": 0, "livewhale_events_scanned": 0}
    page = 1
    while page <= 20:
        url = (f"{LIVEWHALE_BASE}/start_date/{start.isoformat()}/end_date/{end.isoformat()}/max/2000/"
               f"response_fields/{LIVEWHALE_FIELDS}/?page={page}")
        try:
            result = fetcher.get(url, accept="application/json", use_cache=False)
        except FetchError as exc:
            stats["livewhale_error"] = f"{exc.category}: {exc}"
            break
        payload = json.loads(result.text)
        stats["livewhale_pages"] += 1
        stats["livewhale_events_scanned"] += len(payload.get("data", []))
        events.extend(parse_livewhale(payload, result.fetched_at))
        meta = payload.get("meta", {})
        if page >= (meta.get("total_pages") or 1):
            break
        page += 1
    # The calendar lists the same event under several groups; collapse by title + start.
    unique: dict[tuple, FreeFoodEventRecord] = {}
    for event in events:
        unique.setdefault((event.title.lower(), event.starts_at), event)
    return list(unique.values()), stats


def collect_events(fetcher: Fetcher, days: int = 21) -> tuple[list[FreeFoodEventRecord], dict]:
    from acquisition.campus_food import recurring_programs

    events, stats = fetch_livewhale(fetcher, days=days)
    programs, program_stats = recurring_programs(fetcher)
    stats.update(program_stats)
    stats["events"] = len(events)
    stats["recurring_programs"] = len(programs)
    return events + programs, stats


def expire(events: list[FreeFoodEventRecord], now: Optional[datetime] = None) -> list[FreeFoodEventRecord]:
    now = now or datetime.now(timezone.utc)
    return [e for e in events if (e.ends_at or e.starts_at + timedelta(hours=3)) >= now or e.recurring]
