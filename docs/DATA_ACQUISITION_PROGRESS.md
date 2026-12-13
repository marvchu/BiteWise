# Data Acquisition Progress

Owner: data-acquisition worktree (`Marvin/data-acquisition-restaurant-intel`).
Sibling workstream: data infrastructure & verification (`Marvin/data-infra-verification`) owns DB schema
changes, validation, scheduling, community submissions and admin tooling. This workstream produces
**contract files** (see `docs/data-acquisition/INGESTION_CONTRACT.md`) and a backward-compatible loader
into the existing `restaurants` / `locations` / `menu_items` tables.

## Phase 0 — Baseline (measured 2026-12-13, before any changes)

| Metric | Baseline |
|---|---|
| Restaurants in dev DB (`bitewise_dev.db`) | 5 (dev seed, approximate/unverified prices) |
| Menu items in dev DB | 10 (dev seed, approximate) |
| Real ingestion pipelines | 1 (`ingestion/chipotle.py`, parses a hand-made JSON export) |
| Chipotle items in `data/chipotle_telegraph_bowls.json` | 6 bowls, "fully loaded" prices, no source evidence |
| Source registry | none |
| Deals / promotions | schema stub only (`schemas/deals.py`), no table, no data |
| Free food events | schema stub only (`schemas/free_food_events.py`), no table, no data |
| Evidence / provenance per price | `menu_items.source_url` only |
| Backend tests | 56 passing |

Existing architecture notes:

- FastAPI app in `backend/app`, modules imported top-level (`app/` on `sys.path`).
- SQLAlchemy models: `Restaurant(name, website_url, source_url)`, `Location(address, lat, lng)`,
  `MenuItem(name, description, category, price NOT NULL, price_max, calories, calories_max, source_url)`.
- Alembic migrations up to `20260907_0003`. Postgres via docker compose. No Redis in the repo yet.
- Known issue: `backend/app/backend-*.log` files are committed (port 8000 bind error in log); harmless.
- Known data-quality issue: Chipotle "fully loaded" prices are the price of a bowl with every paid add-on,
  which overstates the base meal price. Kept as-is (owned by existing code) but documented.

## Checklist

- [x] Phase 0: Repository audit and baseline
- [x] Phase 1: Berkeley restaurant discovery. 579 establishments from OSM (ODbL), 374 with a verified official website (16 found by verified domain guessing), 273 within a 15-minute walk.
- [x] Phase 2: Persistent source registry (`sources.json`, 1,443 sources, with status, hashes, ETag/Last-Modified, automation policy and limitations).
- [x] Phase 3: Ordering-platform research and provider detection. See `docs/data-acquisition/SOURCE_RESEARCH.md`. Eight site-builder adapters plus ChowNow JSON-LD.
- [x] Phase 4: Layered extraction: JSON-LD → platform adapters → generic line parser → PDF → OCR (optional, not installed) → Playwright render (optional). Paid AI is not used.
- [x] Phase 5: Offers. 52 consolidated, all with evidence. Only 1 has an explicit validity window; the rest stay `unverified`.
- [x] Phase 6: Social promotions. Automated scraping was rejected because of terms and login requirements. Added `import-promo` (URL, caption, screenshot) and `import-menu`. Social profiles are registered as `manual_only`.
- [x] Phase 7: Campus free food. LiveWhale feed scanned (1,100 events), 14 upcoming items graded by food certainty, plus the Basic Needs pantry (manual record).
- [x] Phase 8: Initial population (see the metrics table below).
- [x] Phase 9: Reliability: robots.txt, per-host delay, backoff and Retry-After, conditional requests, content hashing, disk cache, JSON-lines logs, incremental merges, idempotent loader, `revalidate` without the network.
- [x] Phase 10: Evaluation. Results are in `docs/data-acquisition/EVALUATION.md`; the remaining-work worklist is in the coverage report.

## Population vs. targets (2026-12-13)

| Target | Goal | Result |
|---|---|---|
| Establishments discovered | 150 | **579** |
| Restaurants with a reliable menu (priced official source) | 100 | **96** (short by 4; see the worklist) |
| Menu prices with evidence | 2,000 | **5,468** |
| Meals under $10 | 200 | **728** (at 65 restaurants) |
| Reusable extraction adapters | 5 | **8 site adapters**, plus JSON-LD, PDF and render |
| Fabricated values | 0 | **0**: every price has verbatim evidence and a source URL |

Biggest gap: Southside/Telegraph and campus places sell mostly through Toast, Snackpass or
Square. Those platforms are behind bot protection or prohibit automated access, so they need
manual import or the owner's permission.
