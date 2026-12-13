# Acquisition Ingestion Contract (v1.0)

This is what the acquisition workstream produces and how the data-infrastructure
workstream (catalog, verification, scheduling, portal) consumes it. The contract is
**additive and backward compatible**:

- New fields may appear.
- Existing fields keep their meaning.
- `contract_version` is bumped on any breaking change.

Pydantic models live in `backend/app/acquisition/contract.py`. Files live in
`backend/data/acquisition/`.

Each file has the shape `{"contract_version": "1.0", "generated_at": ..., "count": N, "records": [...]}`.
Records are sorted by `id`, and files are written atomically.

| File | Model | Content |
|---|---|---|
| `restaurants.json` | `RestaurantRecord` | Every discovered Berkeley food place: OSM attributes, neighborhood, walk minutes from Sather Gate, website, ordering, menu and social URLs, external ids, provenance |
| `sources.json` | `SourceRecord` | The source registry: every URL the pipeline knows about, with type, provider, automation policy, restrictions, last attempt and success, status, content hash, ETag/Last-Modified, refresh interval and limitations |
| `menu_items.json` | `MenuItemRecord` | Items with a price as printed, plus a verbatim `evidence` line, `source_url`, `extraction_method` and `confidence` |
| `offers.json` | `OfferRecord` | Explicitly advertised deals with evidence and validity status |
| `free_food_events.json` | `FreeFoodEventRecord` | Campus events that explicitly mention food, and recurring food programs |
| `manual_*.json` | — | Inputs a person curated (manual restaurants, food programs), each with a `source_url` |

## Guarantees

- **No fabricated values.**
  - `price` is the number printed next to the item. Items with no price have no price; they are not imputed.
  - `calories` appears only when printed next to the item.
  - Ingredients, dietary information and allergen information are never generated.
- **Evidence.**
  - Every item and offer carries `evidence`, the verbatim text it came from, plus `source_url` and `extracted_at`.
  - Confidence by method: JSON-LD and site adapters are 0.9–0.95, the generic line parser is 0.75, PDF is 0.7, and OCR is at most 0.6.
- **Origin.** `origin` is one of:
  - `imported`: automated, from a public source.
  - `manual`: entered by a person, with a URL.
  - `fixture`: test data that is never loaded. Only tests use it.
- **Classification flags.**
  - `is_addon`: sides, sauces, toppings, size or modifier lines.
  - `is_catering`: party trays, "serves 10", per-person catering.
  - `is_meal`: substantial food. It is false for drinks, desserts, retail, add-ons, and anything over $60.
  - Under-$10 meal counts use `is_meal and not is_catering`.
- **Offers.**
  - `status = active` only when an explicit date window covers today.
  - Everything else is `unverified`, with `reverify_after_days`.
  - Ordinary menu items are never offers.
  - Drink-only happy hours have `applies_to_food=false`.
- **Events.**
  - `food_certainty` is `guaranteed` only when the text says food will be served or provided.
  - `limited` means "while supplies last" or first-N.
  - `mentioned` means food is referenced without a commitment.
  - Free admission alone is never counted.
  - Cancelled events are dropped, and members-only audiences are flagged.
- **Access.** Each source's `automation` policy is one of:
  - `allowed`
  - `manual_only`
  - `requires_auth`
  - `disallowed_terms`
  - `blocked`, which means robots.txt or bot protection stopped the fetch.

  The pipeline never fetches the last four automatically.

## Consuming the data

### Option A: Codex catalog intake (preferred for the verified catalog)

```bash
cd backend
python scripts/acquire.py export-catalog --out data/acquisition/export
# then, in the data-infrastructure worktree:
python scripts/catalog.py <export>/menu-<id>/registration.json <export>/menu-<id>/snapshot.json --dry-run
```

`export-catalog` writes one `registration.json` and `snapshot.json` pair per menu source,
per offer and for the campus calendar, plus a `manifest.json`. These match
`docs/CATALOG_CONTRACT.md` on the infrastructure branch:

- Prices are decimal strings ≤ $100, and `observed` is unix time.
- Registrations are always exported with `permitted: false`. A person, or the
  verification workflow, flips this after reviewing the source's terms, so the
  infrastructure side stays the authority on publication.
- Plain-http sources, catering items, items over $100 and offers without an
  explicit date window are skipped. Each skip is counted in the manifest.

### Option B: Direct load into the current app schema (dev/demo)

```bash
python scripts/acquire.py load-db --dry-run                      # counts only
python scripts/acquire.py load-db --database-url sqlite:///./acq_test.db
```

The loader (`app/acquisition/loader.py`) works as follows:

- It loads only restaurants that have priced items, and by default only meal items.
- It is idempotent. Restaurants match by normalized name within 75 m, and items match by normalized name.
- It removes only rows whose `source_url` belongs to an acquisition source, so manually entered and seed rows are untouched.
- It never loads `fixture` records.

It writes into the existing `restaurants` / `locations` / `menu_items` tables and needs no schema change.

## Runbook

```bash
cd backend
python scripts/acquire.py discover --snapshot        # parse the saved OSM snapshot (add --fetch to re-query Overpass)
python scripts/acquire.py websites                   # verified domain guessing / Wikidata (needs BITEWISE_BOT_CONTACT for Wikidata)
python scripts/acquire.py menus --max-walk 25        # crawl official sites; incremental, conditional requests
python scripts/acquire.py render --limit 50          # optional Playwright pass for JS-rendered menus (pip install playwright; playwright install chromium)
python scripts/acquire.py events --days 60           # campus free-food events
python scripts/acquire.py import-menu <restaurant_id> menu.txt --source-url https://...
python scripts/acquire.py import-promo <restaurant_id> --url https://instagram.com/p/... --text "..." --published 2026-12-01
python scripts/acquire.py report                     # regenerate docs/data-acquisition/COVERAGE_REPORT.md
```

Refresh behavior:

- `menus` sends conditional requests (ETag/Last-Modified) and compares content hashes. An unchanged page keeps its items and only updates `last_attempted_at`.
- A failed page keeps its last good items and records the failure.
- Run logs go to `data/acquisition/logs/fetch.jsonl` and `data/acquisition/runs/`. Both are gitignored.

Set `BITEWISE_BOT_CONTACT` to a contact URL or email to add it to the user agent
(`BiteWiseBot/0.1 (+contact)`). Without it, no personal data is sent.
