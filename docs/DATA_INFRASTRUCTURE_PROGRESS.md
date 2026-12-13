# Data infrastructure progress

Branch Marvin/data-infra-verification, baseline c5a33e4. Acquisition and source-specific extraction remain separate.

- [x] 0. Audit. 56 baseline tests pass on SQLite. Three Alembic revisions, Postgres 17 Compose, no Redis or asynchronous jobs in this checkout. The Chipotle script overwrites by name and address, with no durable observation, retry, source freshness or within-batch uniqueness. Numeric coercion accepts invalid values. Legacy seed scripts replace data. Never run them against the catalog.
- [x] 1–4. Additive schema, evidence, validation, source and branch identity, deduplication.
- [x] 5–6. Durable jobs, bounded conditional refresh and recovery.
- [x] 7–8. History, freshness, expiration and conflict resolution.
- [x] 9–11. Health dashboard, moderation, community and restaurant intake.
- [x] 12. Search and frontend integration.
- [x] 13–14. Monitoring, migration and concurrency checks, test and deployment handoff.

The old API reads every item including unverified seed rows and joins the closest branch regardless of price scope. Homepage deals and events are placeholders. React uses /api proxy, location in memory and a map dialog. Preserve response keys and explicit above-budget fallback, require evidence in normal operation and isolate legacy test fixtures. No inferred protein, walking routes or availability. Use a separate database, port and volume. No live collection or paid services.
Phase 1. Revision 20261213_0004 adds eleven tables. Isolated PostgreSQL 17 upgrade and Alembic check passed, 56 regression tests passed.

Phases 2–4. Privileged registration and offline adapter contract in CATALOG_CONTRACT.md. 76 tests pass. Suspected duplicates stay distinct. Operator review replaces destructive merges.

Phases 5–6. 78 tests pass. Worker verified against empty PostgreSQL. Only allowlisted and permitted HTTPS sources. Metadata-only adaptation remains pending. Immutable evidence caches prior successful extractions.

Phases 7–8. 81 tests pass. Latest eligible observations per source, then trust and time. Equal-priority simultaneous conflicts withheld. Fourteen-day prices and seven-day notice verification windows. Only test sessions bypass publication for pre-existing fixture tests.

Phases 9–11. /ops, /contribute and /restaurant added. Approval is separate from publication. Manual review of sanitized photos, no OCR. 84 tests pass, frontend lint and build pass.

Phase 12. Filters and recommended order shared by homepage, menu and restaurant routes. One result per branch. 85 tests, production build and lint passed.

Phases 13–14. Revision 20261213_0005 stores attempt outcomes, timings and bytes. Metadata refresh now opens review tasks. Ownership approval requires a callback challenge. 94 tests passed with PostgreSQL and Chrome enabled. No external sources polled. See DATA_INFRASTRUCTURE_HANDOFF.md for deployment and limitations.

Final verification. 97 tests pass including separate branches, source trends, submission privacy, conflicts, attempts, migration round trips, concurrent claims and Chrome. Added schema export, dry runs and a pending submission cap. The isolated database contains zero production or synthetic listings after tests.

## Acquisition preview, 2026-12-13

The remote acquisition branch was at 2fcf35e. The separate checkout also had uncommitted acquisition changes. No merge or edits to that checkout. A private local snapshot of 5,871 menu records yielded 1,402 candidates for further review after strict source, price, evidence and identity checks. Selected 126 listed prices from eight locations for a local preview. 23 were below $10. Checked a repeat import, the actual API counts, price search, details and source link. No claimed checkout totals, promotions, events or polling from this snapshot. 105 tests passed including PostgreSQL and Chrome. See CATALOG_CONTRACT.md for the isolated preview workflow.


## Combined release, 2026-12-13

- [x] Integrated 2fcf35e plus a copy of Claude's pending files in c482b5c. Removed a Toast URL query token from the working data. The original acquisition branch already carries the URL in history. Kept the acquisition checkout untouched.
- [x] Staged 156 reviewed listed prices from 13 restaurants, including 25 under $10. Verified API counts on repeat staging.
- [x] Audited 52 offers and 15 events. Held all pending evidence.
- [x] Started 13 permitted HTML page watches. Ten initial baselines succeeded, one robots restriction and two invalid robots responses stopped further attempts.
- [x] 148 tests passed including PostgreSQL and Chrome. Alembic check, frontend lint and production build passed. One Starlette test client deprecation warning.
