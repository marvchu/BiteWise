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

- [x] Phase 0 — Repository audit and baseline
- [ ] Phase 1 — Berkeley restaurant discovery (target ≥150)
- [ ] Phase 2 — Persistent source registry
- [ ] Phase 3 — Ordering-platform research + provider detection
- [ ] Phase 4 — Universal menu extraction pipeline
- [ ] Phase 5 — Offers / deals extraction
- [ ] Phase 6 — Social media promotion discovery (permitted methods only)
- [ ] Phase 7 — Campus free food events
- [ ] Phase 8 — Initial population
- [ ] Phase 9 — Reliability (backoff, caching, hashing, logs, idempotency)
- [ ] Phase 10 — Evaluation + handoff
