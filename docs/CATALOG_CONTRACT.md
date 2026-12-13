# Adapter contract v1

From backend run `python scripts/catalog.py registration.json [snapshot.json]`. Only trusted operators register sources after checking public URL, location, restaurant identity, channel and publication permissions. Never put private URLs, access tokens or contributor data in these files. See ingestion/catalog.py Registration, Place, Fact and Offer for the strict schemas. Tests in tests/test_catalog.py illustrate synthetic inputs. Do not import tests or dev seeds in production.

Registration requires provider and stable external_id (unique pair for one location, topic, channel and URL), public HTTPS url, kind, reliability, topic, channel and place (name, address, latitude, longitude, optional phone/domain/cuisine/neighborhood). Campus events may omit place. Supply an existing restaurant_id inside place to group distinct branches. Exact normalized name and address match requires proximity. Possible duplicates create separate disabled sources for review. Register changed identities separately. Disable the obsolete source to reverse a mapping without deleting history. No automatic fuzzy merges.

One snapshot is a JSON object with observed (UTC Unix seconds from the evidence), evidence (nonempty supporting excerpt), restaurant and address matching the registration, plus menu_items or offers. No implicit observation time. Each item needs name, category, kind, channel, complete true, currency USD, price as decimal string and required_modifiers as an exhaustive array of positive price strings (empty for none). Explicit USD suffices without a dollar sign. Keep optional add-ons as separate addon rows. Use portion for sizes. Only include price_max for a known base range. Omit unknown calories. Mark explicit withdrawals with removed true on the original fact. Missing rows never imply removal.

For offers supply title, kind, restrictions, starts and ends (absolute seconds, one continuous window per row). Use separate occurrences for recurring windows. Include currency with any price. Free event kind event needs host and venue. Use an event source for events. Student discounts and happy hours have their own kinds. Supply explicit restrictions even when the source states none.

Original Chipotle CLI and JSON remain usable as legacy staging. To publish, split by verified address and enrich with the required scope, times, evidence, currency, modifiers and classification. Never assume one export applies to every location. No legacy rows are automatically attested. No extractor may select its own trust. Official and operator-reviewed sources are eligible for source verification only. Student and third-party reports require review. HTTP success alone proves no real-world availability.

## Integration checklist

1. Run `python scripts/catalog.py --schemas` for the JSON schemas of Registration, Fact, Offer and Metadata. Validation also enforces cross-field rules. Run `python scripts/catalog.py registration.json snapshot.json --dry-run` against an isolated migrated database before importing. Dry runs roll back inserts and may consume sequence numbers. Pending messages identify zero-based row indexes where available.
2. Preserve original name, category, address, optional description and calories from permitted exports. Legacy locations, when included, must contain one address matching the snapshot. Convert exact numeric tokens to decimal strings without float rounding. Do not turn missing nutrition, estimated prices or missing modifier totals into zero. Place unverified exports in staging. Never manufacture an observation date to get past freshness limits.
3. A registered source may supply repeated snapshots. For a reviewed photo or owner submission, provide submission_id, match its observed value and existing restaurant_id inside place, leave permitted false and use reviewed reliability after review. When no URL exists omit it. The stored submission URN is private. An approved contribution alone never creates public rows.
4. Metadata snapshots use metadata as a single-element array. Possible fields are cuisine, neighborhood, closed and open_until. An explicit open window must end within the next 24 hours. Metadata changes queue for staff review. Send one absolute window per happy hour occurrence. The offer source binds the channel. Promotions do not silently change regular menu prices.
5. Adapter integration belongs in the static ADAPTERS dictionary in backend/app/ingestion/fetch.py. A callable accepts bytes from a single allowed request and returns a JSON-serializable snapshot dictionary, including source-authored or independently verified observed time. No registration fields, credentials or additional network requests. Raise on incomplete extraction. The worker validates before advancing HTTP cache validators. Use a new source identifier when switching extractor versions or URL scope. No dynamic imports from database values.
6. Run isolated tests for the new adapter and compare public /menu-items, /deals and /free-food against source evidence. A successful CLI return means the transaction completed. Review the per-evidence counts and quarantined rows before declaring coverage.

## Offline acquisition v1 preview

This workflow is independent of the production registration path. From this worktree root, with Docker Desktop running and the verification environment set up per DATA_INFRASTRUCTURE_HANDOFF.md, run `npm run dev:local`. It starts isolated PostgreSQL, upgrades to revision 20261213_0006 and runs the API and UI on loopback ports 18091 and 15191. It uses the existing verification password or .venv/verify-key. It does not start a network worker. Ctrl+C stops the app processes. The database volume persists. Other checkouts need their own reviewed import.

The operator can inspect an offline acquisition directory with the configured virtual environment and verification DATABASE_URL:

```powershell
.venv/Scripts/python backend/scripts/preview_acquisition.py .venv/acq-snapshot --report .venv/candidates-new.json
.venv/Scripts/python backend/scripts/preview_acquisition.py .venv/acq-snapshot --approved .venv/selected.json
```

Use a new report filename and a private JSON array of selected report keys after inspecting each source, address, item, evidence and price. Each key pins the full source, location and item. Changes require another review. The second command rolls back unless --apply is added. The importer checks for the dedicated local database. No reviewed input files are committed.

Preview-only listed_v1 sources store unknown channel and null modifier costs with listed status. Only BITEWISE_PREVIEW_LISTINGS=1 includes these in menu queries, subject to existing expiry and branch filters. Keep this variable unset outside local development. Listed prices do not count as verified totals. Never infer a pickup price, confirmed portion, free food guarantee or active discount from a general listing. Revision 0006 refuses a downgrade when null modifier costs are present. Preserve the database before any migration. The original full catalog contract still requires explicit channel and required modifiers.


## Integrated acquisition update

The current preview launcher stages backend/data/reviewed_preview.json from backend/data/acquisition in the isolated verification database only. The review_only export adapter is intentionally rejected. Never remove that marker to publish raw acquisition results. Supply independently checked facts using the catalog contract. menu_watch monitors HTML changes separately from offline listed_v1 observations. See DATA_INFRASTRUCTURE_HANDOFF.md for the updated workflow.
