# BiteWise data infrastructure handoff

Worktree Marvin/data-infra-verification, based on c5a33e4. Pushed to origin. No merge, public deployment, paid API, live collection or source permission changes. The acquisition worktree supplies sources and adapters. This checkout had PostgreSQL 17, synchronous SQLAlchemy, Alembic, a Chipotle importer, FastAPI and React. Redis and an asynchronous ingestion service were absent. PostgreSQL now holds the queue and observations.

## Rollout boundary

**Migrate and stage verified evidence before switching traffic.** The old tables and URLs still exist. Only eligible observations supply public prices. Unverified legacy and approximate seed rows are deliberately invisible to public menu queries. A migrated database with only legacy rows will have an empty meal feed. Existing legacy fixture tests use an explicit session marker. Never set it in the server. Never run seed_dev_data.py on a shared or managed database. That script replaces data.

The isolated verification database had 0 restaurants, 0 sources, 0 prices, 0 offers or events, 0 submissions and 0 jobs after tests. Synthetic data existed only in test sessions, disposable schemas and a rolled-back CLI transaction. Coverage, freshness and success rates for actual Berkeley sources are unknown. No real source is scheduled. The new worker must be deployed as a separate process to run continuously.

## Start in an isolated worktree

PowerShell from the repository root. The dedicated Compose project binds only loopback port 55439 and uses a separate volume. The original Compose file is untouched. Keep the same password for that volume. This worktree already has an ignored local key under .venv. For another environment use its secret manager.

```powershell
if (!(Test-Path .venv/Scripts/python.exe)) { python -m venv .venv }
if (!(Test-Path .venv/verify-key)) { [guid]::NewGuid().ToString('N') | Set-Content .venv/verify-key }
$env:VERIFY_PASSWORD = Get-Content .venv/verify-key
$env:DATABASE_URL = "postgresql+psycopg://verification:$($env:VERIFY_PASSWORD)@127.0.0.1:55439/verification"
docker compose -f compose.verification.yaml up -d --wait
.venv/Scripts/python -m pip install -r backend/requirements.txt
npm.cmd --prefix frontend ci
Set-Location backend
../.venv/Scripts/python -m alembic upgrade head
../.venv/Scripts/python -m alembic check
../.venv/Scripts/python scripts/catalog.py --schemas
```

Run the API from backend with the same database environment. Set BITEWISE_ADMIN_TOKEN to a private random bearer token of at least 32 characters. If unset or short, operations return 403. Use a stable random BITEWISE_QUOTA_SALT across API processes for consistent anonymous limits. Keep both outside Git and frontend environments.

```powershell
../.venv/Scripts/python -m uvicorn main:app --app-dir app --port 18091 --host 127.0.0.1 --no-access-log
```

In another terminal at repository root run the following. The Vite target defaults to the original 8000 if the variable is absent.

```powershell
$env:BITEWISE_API_TARGET = "http://127.0.0.1:18091"
npm.cmd --prefix frontend run dev -- --host 127.0.0.1 --port 15191 --strictPort
```

Open http://127.0.0.1:15191. In production use TLS, send /api/* to FastAPI with /api stripped, and serve the React entry point for /ops, /restaurant and /contribute. Keep /api/ops behind staff access controls. Stop the test database from the root with `docker compose -f compose.verification.yaml stop` in the configured shell. No volume deletion is needed.

## Database and migration

Back up first and test on a copy. 20261213_0004 adds catalog_branches, catalog_sources, source_evidence, menu_categories, item_variants, price_observations, offers_events, verification_records, submissions, submission_limits and ingestion_jobs. 20261213_0005 adds refresh_attempts. Both are additive on 20260907_0003. A downgrade to 0003 drops all new data and is suitable only for disposable tests. Roll back application traffic first and preserve a full backup if a migration must be reversed. If acquisition adds another Alembic head, inspect both migration graphs and reconcile explicitly before deployment.

Locations belong to restaurants. The catalog adds a branch profile per managed location. Each variant points to a legacy item ID for details and captures branch, portion, category, food type and ordering channel. Legacy menu_items.price is an initial compatibility value. Read effective prices through services.catalog.prices, never directly from that column. Integer USD cents in observations are authoritative. Add required modifier cents to both range endpoints. Optional extras are separate. Unknown calories stay null. Dates in new tables are UTC Unix seconds. Public datetimes are timezone aware.

## Register sources and coordinate extraction

Read [the ingestion contract](CATALOG_CONTRACT.md). From backend with the correct environment, run `python scripts/catalog.py registration.json snapshot.json --dry-run` then remove the flag after reviewing evidence and pending reasons. Omit the snapshot to register only. Use the configured virtual environment. The API also accepts a privileged correction at POST /ops/publish with registration, snapshot and reason. A source approval and a price approval are separate. The operator is responsible for validating publisher identity, public URL, permissions, branch, channel and observation date. The configured trust level comes from registration, never an extractor score.

Only structured JSON retrieval is built in. The acquisition agent should provide pure static adapters to the registry, or run the offline importer. No current adapter discovers restaurants. Preserve the original Chipotle export for staging. Include confirmed location scope and enrich facts before publishing. No new protein estimates. Do not upload private URL parameters or personal data into public fields.

## Scheduler and operating cost

From backend run `python scripts/refresh.py --workers 2` under a process supervisor. Use --once for one claim per worker. Workers support 1–8 threads per process. The default is one. They check the database every 15 seconds while idle and drain on SIGINT or SIGTERM. Enable polling only for expressly permitted sources with permitted true and a comma-separated BITEWISE_REFRESH_HOSTS list of exact lowercase hosts. The default list is empty. A host allowlist is not permission. Check source terms and permitted paths before enabling a source.

| Topic | Starting interval |
| --- | --- |
| event | 4 hours |
| promotion | 8 hours |
| daily | 24 hours |
| menu | 5 days |
| happy_hour | 3 days |
| metadata | 30 days |

Registration interval and throttle are seconds. Minimum interval is one hour, minimum throttle five minutes, default throttle one hour. Set these when registering. Replaying a registration preserves its existing schedule. Scheduling considers unchanged menus, trust and remaining notice lifetime. Failures back off exponentially from the throttle with three attempts maximum. Prohibited responses, redirects, rate limits and denied destinations pause polling. Review before retry or resume. A successful HTTP check never renews observation dates. A verified menu becomes stale after 14 days or earlier explicit expiry. Notices disappear after seven days without new evidence or when their window ends. The worker does not invent fresh observations on 304 responses.

Jobs use a unique active source slot, short claim transactions, a 120-second lease, stale-attempt checks, and cancellation that discards late results. A running network request may finish before cancellation takes effect. PostgreSQL advisory locks serialize catalog writes including validation. Network work runs outside locks. The fetcher uses HTTPS port 443, explicit host permission, public address checks, TLS hostname validation, no redirects, identity encoding, a 2 MB input cap, 10-second socket timeout and 35-second subprocess deadline. Conditional ETag and Last-Modified requests and SHA-256 avoid re-extracting identical content. Valid partial snapshots preserve other observations. Missing items never mean removal. A changed body requires a new structured extraction. Evidence retains parsed snapshots, not arbitrary remote HTML.

No AI, OCR service, external routing or paid APIs are called by this platform. Costs are local PostgreSQL, CPU, disk and allowed HTTP traffic. The report exposes database bytes, worker activity, attempts, bytes, processing time, retries, monthly growth and provider failures. Last 500 jobs feed operational aggregates, latest 50 jobs and evidence records are listed, and up to 100 pending entries per queue appear. Rates with no denominator are unknown. No dollar billing estimate or external monitoring agent is configured. Review disk use, archive old evidence and rejected photos under an approved retention policy, and monitor paused sources and stale data. History is retained by default.

## Search and verification policy

Use /homepage, /restaurants and /menu-items with max_price (inclusive), kind, channel, cuisine, open_now, reliability, verified_days, special and max_miles. Distance requires latitude and longitude. For example `/menu-items?max_price=9.99&kind=meal&sort=recommended`. Default channels are pickup and dine-in. Delivery is opt-in. Specials filter locations and channels carrying an offer, without applying speculative discounts to every item. /deals accepts kind and /free-food accepts today=true for Berkeley local time. Event results can include upcoming events. Restaurant search returns a row per matching branch. Distance uses Haversine and the existing frontend walking approximation. Open status requires an explicit reviewed time window. Calories-per-dollar only uses available calories.

Source verified means evidence matched the accepted contract. This is never a claim of restaurant confirmation. Availability stays unconfirmed. Latest eligible observation wins within each source. Explicit withdrawals prevent earlier prices resurfacing within that series. Then official, reviewed, third-party and community sources rank in that order, with recency breaking ties. Equal-trust simultaneous disagreements are withheld. Other disagreements show a conflict flag. Extreme changes and low-trust rows require staff review. Rejected suspicious facts need corrected evidence. The recommendation sort prefers complete meals and uncontested prices, then balances price, miles, source trust, age and known opening status. Default order remains price. The above-budget featured fallback remains labeled.

## Manual acceptance and moderation

1. Use isolated data. Register an approved source and import an evidenced snapshot twice. Check /ops for one evidence record and verify branch, observation time and required-modifier total in details. Omit calories and confirm missing metrics remain blank.
2. Try radius, price, meal, delivery and checked-date filters. Import another observation with a different price. Inspect /ops/history/{item_id} with bearer authorization. Deltas are source and channel specific. Trends compare current unconflicted meals with their prior source observation. Repeated promotions are candidates based on multiple windows, not predictions.
3. On /contribute submit an observed correction or sanitized menu photo. On /ops enter the admin token, load the report, inspect evidence and supply a reason. Reject or approve. Approval alone never publishes. Use the correction form with registration and snapshot JSON linked by submission_id, matching observed time and restaurant. Inspect any additional review rows. Export report JSON only to private storage.
4. On /restaurant request ownership of an existing listing. Save the one-time private key. Staff must obtain the separate challenge through a business contact found independently of the request. Enter that code with a reason within 14 days. Never ask for the private key. Owners use the request number and key for later submissions. Every update still requires review. Revoke via POST /ops/submission/{id}/revoke to disable associated sources and invalidate dependent updates.
5. Test /ops/source/{id}/refresh, disable, enable and resume, /ops/job/{id}/cancel or retry, /ops/branch/{id}/close, reopen or open with until, and /ops/notice/{id}/withdraw. POST JSON containing reason to each action. Retrying or resuming authorizes polling again. Only exercise network actions on permitted test infrastructure. Private endpoints require Authorization Bearer credentials.
6. Confirm expired notices and closed branches vanish from new queries. The UI checks rendered notice expiry every 15 seconds. Reload to pick up newly added offers or price changes.

## Test and benchmark record

Run from repository root after the setup above with the isolated database environment. Browser smoke testing also needs an installed Chrome. The optional integrations are skipped without their flags.

```powershell
.venv/Scripts/python -m pip install playwright ruff
npm.cmd --prefix frontend run lint
npm.cmd --prefix frontend run build
$env:VERIFY_TEST_URL = $env:DATABASE_URL
$env:VERIFY_BROWSER = "chrome"
Set-Location backend
../.venv/Scripts/python -m pytest -q -s
```

97 tests passed in 10.34 seconds, including PostgreSQL and headless Chrome. The original baseline had 56 tests. Alembic check reported no drift. The migration test used random schemas, upgraded from 0003, downgraded to 0003 and upgraded again while preserving a legacy row. Eight concurrent imports yielded one observation and eight claims yielded one active job. A 375 px Chrome smoke test exercised filtering, contribution, private review and rejection on the production frontend bundle. A separate PostgreSQL dry run reported one observation and left no evidence. Oxlint, Vite build and Ruff formatting and core checks E4,E7,E9,F,I passed. No separate project type-check command. The installed Starlette TestClient emits a deprecation warning for httpx.

Measured locally using FastAPI TestClient against Docker PostgreSQL 17, synthetic 10 branches × 20 items. Import took 1.794 s. One warm-up plus 20 sequential requests per endpoint, p95 by nearest rank. These are small local measurements without external network or production traffic.

| Route | Median | p95 |
| --- | ---: | ---: |
| /homepage | 37.62 ms | 45.89 ms |
| /restaurants?query=Item&max_price=10 | 32.00 ms | 42.15 ms |
| /menu-items/1 | 10.98 ms | 13.20 ms |

## Security, limitations and next steps

- Anonymous submissions use hourly keyed host buckets and a global cap, 10 and 200 respectively, plus a 500-pending limit. Bound request bodies at the reverse proxy as well. Configure trusted client forwarding deliberately. Images are decoded, limited to 10 megapixels, resized and re-encoded without EXIF. Never include private details in a photo or a review note. No public photo serving. No automatic OCR. Human review and structured fields are available.
- Private operations use a shared bearer token. Add individual staff authentication, audit attribution and access logs with privacy redaction before broader deployment. Never log bearer keys, raw payloads or precise user coordinates. Protect database backups and exports. A private owner key can be revoked through the claim. Ownership verification depends on independent staff contact.
- Duplicate candidates are separated or disabled for review. Approving a branch candidate accepts it as distinct. Reject and register against a verified canonical identity when appropriate. No destructive fuzzy merges, bulk identity rewrites, automatic relocation tracking or recurring hours engine. Similar spelling alerts can be noisy. Confirm meal completeness, add-on interpretation and eligibility using source evidence.
- Coverage and latency at actual Berkeley scale remain unmeasured. Filtering and grouping still materialize live candidates in Python. Benchmark before adding SQL pagination, geospatial indexing, lock partitioning or a separate queue. The worker reports running jobs and attempt times, not fleet-wide utilization. Coordinate provider-wide budgets externally when many source IDs share one host. Current limits are per source.
- Next integrate one permitted adapter with the acquisition branch, exercise conditional responses and scheduled re-verification on that source, validate operating permissions and freshness policy, and monitor the review backlog. Do not promote legacy exports solely to populate the feed.

## Changes by commit

| Commit | Main paths and purpose |
| --- | --- |
| 4b5fdf6 | docs/DATA_INFRASTRUCTURE_PROGRESS.md audit |
| fc19e28 | compose.verification.yaml, backend/app/models, backend/alembic/versions and database tests |
| 6ead427 | backend/app/ingestion/catalog.py, backend/scripts/catalog.py, contract and tests |
| f80d4f2 | ingestion/fetch.py, ingestion/jobs.py, scripts/refresh.py |
| 60ded6a | backend/app/schemas, services/catalog.py, services/menu_items.py, services/restaurants.py, routers/homepage.py, requirements and fixtures |
| ab98c63 | backend/app/main.py, routers/operations.py, routers/contributions.py, services/health.py, frontend Portal, App, main and Vite configuration |
| 5ab9686 | services/filters.py, public routes, frontend hooks, Catalog, meal dialog and App styles |
| 9bdbd4c | attempt migration, metadata and challenge handling, legacy importer safeguards, health trends and integration tests |
| d862479 | CLI dry runs, schemas, intake cap, scope and trend checks |

Use `git diff --name-only c5a33e4..HEAD` for the complete file manifest. The root package-lock.json was untracked before this work and remains untouched.


## Combined release update, December 13, 2026

This supersedes earlier snapshot counts. From the repository root use Python 3.13 in .venv, install backend/requirements.txt, run npm --prefix frontend ci and start Docker Desktop. For a new verification volume set VERIFY_PASSWORD to a dedicated random password and preserve it locally. The launcher also recognizes .venv/verify-key and ~/.bitewise/verify-key. Run npm run dev:local. It upgrades the isolated database through 0006, reapplies eligible reviewed fingerprints, and serves http://127.0.0.1:15191. Search for Pad See Ew, check the listed price and source link, then try the $10 filter. Normal public API mode excludes these unconfirmed listings.

579 establishments and 5,871 extracted rows yielded 1,402 review candidates. Only 156 listings from 13 restaurants passed individual selection for preview. 25 are below $10. Approvals bind the source, restaurant and item. Changed or stale fingerprints are skipped on startup. Existing observations age out after 14 days. Disable invalid sources separately. The legacy load-db command requires explicit --legacy-write for non-dry runs and must never target the managed database. Draft export-catalog pairs are blocked at registration.

Run python backend/scripts/audit_notices.py to repeat triage. 51 unverified offers and one weekly special without explicit savings were withheld. One event ended, three lacked end times and eleven lacked explicit free access evidence. Triage never grants approval.

For watch setup use the same verification DATABASE_URL documented in CATALOG_CONTRACT.md. Run python backend/scripts/preview_acquisition.py backend/data/acquisition --approved backend/data/reviewed_preview.json --watch --apply. Set BITEWISE_REFRESH_HOSTS to the comma-separated approved hostnames and run python backend/scripts/refresh.py separately. Use one worker. Keep the environment scoped to this database. Only selected automation-allowed HTML sources are enrolled. The current interval is 14 days. A successful first fetch sets a baseline. Later changes create review tasks without updating price timestamps. No automated re-extraction or price renewal from these pages. Keep the worker running for scheduled checks. Restarting the preview alone does not start it. Three of 13 initial checks stopped on robots policy. No paid APIs or Instagram access.

Local synthetic PostgreSQL run with 200 imports took 1.831 seconds. Median and p95 were 34.58 and 44.48 ms for homepage, 30.48 and 35.69 ms for filtered restaurants, 8.74 and 10.34 ms for item detail. These are local measurements.
