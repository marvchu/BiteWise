# Phase 10: Evaluation (2026-12-13)

## Manual inspection

Random samples of stored items were compared with each item's verbatim `evidence` line,
which comes from the restaurant's own page. Sampling used Python `random.sample` with a fixed seed.

| Sample | Items | Name ↔ price matches evidence | Issues found |
|---|---|---|---|
| Audit 1 (seed 7, before fixes) | 30 | 26 | 3 nutrition-panel rows (Peet's "Sugars (g) \| 50"), 1 quantity label ("Large - Dozen" taking the per-each price) |
| Audit 2 (seed 11, Peet's excluded) | 30 | 29 | 1 misparse ("$10.00/bowl" as a name). Meal-flag errors: spirits (amari, arak) and herbal syrups counted as meals; a $55 catering tray counted as a meal; $17 pastas in a "choose a sauce" section counted as add-ons |
| Audit 3 (seed 2026, after fixes) | 40 | **40** | Meal-flag errors only: 2 false positives (coffee beans by the pound, both now fixed) and 2 false negatives (a salmon platter and a sushi roll flagged as not meals, the conservative direction) |

Fixes made because of the audits. All have regression tests and have been applied to
stored data with `acquire.py revalidate`, which needs no network:

- Rows from nutrition-facts panels are rejected. On a page with such a panel, bare numbers are not treated as prices. This dropped 388 Peet's rows.
- Names that are promo banners ("15% Off"), quantity labels ("Large - Dozen") or start with "$" are rejected. A leading price is stripped from a name ("$20 Tekka Don" becomes "Tekka Don").
- Spirits sections, drink, catering and shop pages (by URL path), and anything sold by weight cannot be meals. Party-size dishes over $50 are not single meals.
- In add-on sections, items priced $10 or more are dishes, not add-ons.

**Fabrication check:** in all 100 sampled items, the stored price appears verbatim in the
evidence text. No price, calorie value or dietary attribute was inferred.

## Throughput (last full run)

- 382 restaurant websites processed in 272.5 s, using 12 workers with a 2 s per-host delay (about 0.7 s per site of wall time).
- Re-runs are cheaper: conditional requests and content hashes skip unchanged pages.
- Failures in that run: anti_bot 46, robots_disallowed 22, http_4xx 19, network 13, rate_limited 4, and 1 each of http_5xx, too_large and timeout.
- None of these was retried around the block. Each is recorded on its source.
- Playwright render pass: a 6-site trial gained 0 prices, because those sites publish menus without prices. A full pass ran over 70 minutes with no visible output and was stopped before saving anything. It is optional and needs batching or a time limit per site before routine use.

## Coverage against targets

| Target | Goal | Result |
|---|---|---|
| Establishments | 150 | 579 |
| Restaurants with a reliable priced menu | 100 | 96 |
| Prices with evidence | 2,000 | 5,468 |
| Meals under $10 | 200 | 728 (65 restaurants) |
| Adapters | 5 | 8 site adapters, plus JSON-LD, PDF and render |
| Fabricated data | 0 | 0 |

Coverage is uneven:

| Area | Establishments | With prices |
|---|---|---|
| Downtown | 139 | 25 |
| Southside / Telegraph | 99 | 6 |
| Campus | 44 | 2 |

The places closest to students mostly have:

1. No website at all (an OSM listing plus a Toast, Snackpass or DoorDash link).
2. Sites behind bot protection (Hinodeya, Nippon Curry, Hankki).
3. Menus as images (Chipotle and many Squarespace sites).
4. Menus without prices (Momo House).

## Prioritized remaining work

1. **Manual menu imports for the 40 closest unpriced places.** These are listed with a next action in `COVERAGE_REPORT.md` → "Priority worklist". `acquire.py import-menu <id> <file> --source-url <url>` takes a PDF, HTML, text file or photo.
2. **Install OCR** (tesseract or `rapidocr-onnxruntime`, both free). Image menus are the largest single blocker among sites that are reachable. OCR output is capped at confidence 0.6 and should be reviewed.
3. **Ask for permission or a feed** where automation is blocked:
   - Cal Dining (403).
   - Sites on the agents.md platform (Hinodeya, Nippon Curry, Hankki). They invite agents but their CDN challenges them.
   - Basic Needs (403).
   - CalLink (export from LEAD Center/ASUC).
4. **Review the ChowNow decision** in `SOURCE_RESEARCH.md`. ChowNow is automated today (JSON-LD only, robots allows it); disable it there if its diner terms are judged restrictive.
5. **Set `BITEWISE_BOT_CONTACT`**, which enables the Wikidata website lookup, then re-run `websites` and `menus` to find more official sites.
6. **Make the render pass practical:** a time limit per site and incremental saves. Then run it only for Wix and Duda sites marked `js_required`.
7. **Re-verify offers.** Only 1 of 52 has an explicit validity window, so all others stay `unverified`. The verification workflow in the infrastructure workstream should confirm them before they are shown as active.
8. **Calories:** only 1 item has printed calories. Chain nutrition PDFs (Chipotle, Panda Express) are the obvious next source, but only with explicit per-item values.
