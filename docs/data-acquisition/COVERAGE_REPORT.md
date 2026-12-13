# Data Acquisition Coverage Report

Generated 2026-12-13 22:00 UTC from `backend/data/acquisition/`.

| Metric | Value |
|---|---|
| Food establishments discovered (Berkeley) | 579 |
| …with an official website | 358 |
| …within a 15-minute walk of Sather Gate | 273 |
| Sources registered | 1350 |
| Sources that yielded prices | 166 |
| Restaurants with at least one extracted price | 91 |
| Restaurants with a reliable menu price source | 91 |
| Menu item prices extracted | 5383 |
| …flagged as add-ons/modifiers | 263 |
| …flagged as catering/trays | 89 |
| Meals / substantial items (classified) | 3708 |
| Meals under $10 | 786 |
| Restaurants with a meal under $10 | 66 |
| Items with printed calories | 1 |
| Offers detected (consolidated) | 48 |
| …with an explicit validity window (active/upcoming/expired) | 1 |
| Campus free-food events/programs (upcoming or recurring) | 14 |

## Coverage by neighborhood

| Neighborhood | Establishments | Websites | With prices | With meal < $10 | Items |
|---|---|---|---|---|---|
| Downtown | 139 | 92 | 24 | 20 | 1073 |
| Southside / Telegraph | 99 | 41 | 5 | 4 | 180 |
| University Ave | 51 | 32 | 7 | 7 | 615 |
| West Berkeley / 4th St | 45 | 39 | 8 | 2 | 618 |
| Campus | 44 | 13 | 2 | 2 | 69 |
| North Shattuck | 43 | 33 | 9 | 8 | 611 |
| Elmwood / College Ave | 42 | 25 | 12 | 9 | 763 |
| Other Berkeley | 42 | 27 | 6 | 4 | 175 |
| South Shattuck / Adeline | 40 | 27 | 9 | 4 | 449 |
| Solano / Thousand Oaks | 34 | 29 | 9 | 6 | 830 |

## Coverage by category

| Category | Establishments | With prices |
|---|---|---|
| restaurant | 265 | 59 |
| cafe | 144 | 19 |
| fast_food | 103 | 7 |
| bakery | 26 | 3 |
| ice_cream | 15 | 0 |
| grocery | 14 | 0 |
| bar_with_food | 8 | 3 |
| convenience_prepared_food | 2 | 0 |
| food_court | 1 | 0 |
| food_truck | 1 | 0 |

## Website platform vs extraction success

| Platform | Sites | Sites with prices | Success rate |
|---|---|---|---|
| unreachable | 88 | 0 | 0% |
| custom | 78 | 28 | 36% |
| squarespace | 49 | 15 | 31% |
| wordpress | 43 | 19 | 44% |
| wix | 26 | 11 | 42% |
| weebly | 18 | 2 | 11% |
| shopify | 15 | 8 | 53% |
| godaddy | 10 | 4 | 40% |
| bentobox | 9 | 2 | 22% |
| duda | 6 | 0 | 0% |
| webflow | 4 | 2 | 50% |

## Extraction methods (successful sources)

| Method | Sources | Items |
|---|---|---|
| html_text | 92 | 3019 |
| pdf_text | 33 | 751 |
| jsonld | 15 | 741 |
| adapter:squarespace_menu_block | 10 | 453 |
| adapter:wix_restaurants | 8 | 255 |
| adapter:generic_menu_item | 5 | 164 |
| jsonld:chownow | 3 | 0 |

## Source status by type

| Source type | Status | Count |
|---|---|---|
| html_menu | blocked | 7 |
| html_menu | fetch_error | 4 |
| html_menu | js_required | 44 |
| html_menu | no_prices | 122 |
| html_menu | partial | 14 |
| html_menu | success | 99 |
| image_menu | blocked | 8 |
| image_menu | never_attempted | 28 |
| image_menu | no_prices | 21 |
| official_website | blocked | 55 |
| official_website | fetch_error | 33 |
| official_website | js_required | 65 |
| official_website | no_prices | 134 |
| official_website | partial | 33 |
| official_website | success | 26 |
| ordering_page | blocked | 214 |
| ordering_page | never_attempted | 1 |
| ordering_page | no_prices | 6 |
| ordering_page | success | 3 |
| pdf_menu | blocked | 2 |
| pdf_menu | fetch_error | 1 |
| pdf_menu | no_prices | 13 |
| pdf_menu | partial | 2 |
| pdf_menu | success | 33 |
| promotion_page | js_required | 1 |
| promotion_page | no_prices | 16 |
| promotion_page | partial | 2 |
| promotion_page | success | 5 |
| social_media | blocked | 358 |

## Ordering platforms referenced by restaurant sites

| Provider | Automation policy | Links |
|---|---|---|
| toast | manual_only | 58 |
| doordash | disallowed_terms | 49 |
| square_online | disallowed_terms | 40 |
| yelp | disallowed_terms | 38 |
| ubereats | disallowed_terms | 10 |
| grubhub | disallowed_terms | 7 |
| chownow | allowed | 6 |
| slice | disallowed_terms | 6 |
| shopify | allowed | 5 |
| spoton | requires_auth | 3 |
| clover | requires_auth | 1 |
| olo | requires_auth | 1 |

## Offers by type and status

| Type | Status | Count |
|---|---|---|
| daily_special | active | 1 |
| daily_special | unverified | 8 |
| happy_hour | unverified | 15 |
| loyalty | unverified | 7 |
| lunch_special | unverified | 10 |
| percent_off | unverified | 7 |

## Manual intervention needed

| Source type | Status | Reason | Count |
|---|---|---|---|
| ordering_page | blocked | disallowed_terms | 150 |
| official_website | js_required | page has little server-rendered text; likely client-rendered | 65 |
| ordering_page | blocked | manual_only | 58 |
| html_menu | js_required | page has little server-rendered text; likely client-rendered | 44 |
| official_website | blocked | anti_bot | 38 |
| official_website | blocked | access_denied | 16 |
| image_menu | blocked | access_denied | 6 |
| ordering_page | blocked | requires_auth | 5 |
| html_menu | blocked | anti_bot | 5 |
| pdf_menu | blocked | access_denied | 2 |
| html_menu | blocked | robots_disallowed | 2 |
| image_menu | blocked | robots_disallowed | 2 |
| ordering_page | blocked | allowed | 1 |
| promotion_page | js_required | page has little server-rendered text; likely client-rendered | 1 |
| official_website | blocked | robots_disallowed | 1 |

## Last full run

358 restaurant sites processed in 261.0 s (0.7 s per site, 12 workers, 2 s per-host politeness delay).

| Failure category | Count |
|---|---|
| anti_bot | 43 |
| access_denied | 24 |
| http_4xx | 18 |
| network | 13 |
| robots_disallowed | 5 |
| rate_limited | 4 |
| http_5xx | 1 |
| too_large | 1 |
| timeout | 1 |

