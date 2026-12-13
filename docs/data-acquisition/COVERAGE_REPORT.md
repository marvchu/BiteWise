# Data Acquisition Coverage Report

Generated 2026-12-13 23:22 UTC from `backend/data/acquisition/`.

| Metric | Value |
|---|---|
| Food establishments discovered (Berkeley) | 579 |
| …with an official website | 374 |
| …within a 15-minute walk of Sather Gate | 273 |
| Sources registered | 1443 |
| Sources that yielded prices | 153 |
| Restaurants with at least one extracted price | 96 |
| Restaurants with a reliable menu price source | 96 |
| Menu item prices extracted | 5468 |
| …flagged as add-ons/modifiers | 203 |
| …flagged as catering/trays | 234 |
| Meals / substantial items (classified) | 3552 |
| Meals under $10 | 728 |
| Restaurants with a meal under $10 | 65 |
| Items with printed calories | 1 |
| Offers detected (consolidated) | 52 |
| …with an explicit validity window (active/upcoming/expired) | 1 |
| Campus free-food events/programs (upcoming or recurring) | 14 |

## Coverage by neighborhood

| Neighborhood | Establishments | Websites | With prices | With meal < $10 | Items |
|---|---|---|---|---|---|
| Downtown | 139 | 95 | 25 | 20 | 1105 |
| Southside / Telegraph | 99 | 44 | 6 | 4 | 189 |
| University Ave | 51 | 34 | 7 | 7 | 615 |
| West Berkeley / 4th St | 45 | 40 | 8 | 2 | 618 |
| Campus | 44 | 13 | 2 | 2 | 69 |
| North Shattuck | 43 | 34 | 10 | 8 | 615 |
| Elmwood / College Ave | 42 | 27 | 12 | 8 | 759 |
| Other Berkeley | 42 | 29 | 8 | 4 | 226 |
| South Shattuck / Adeline | 40 | 28 | 9 | 4 | 444 |
| Solano / Thousand Oaks | 34 | 30 | 9 | 6 | 828 |

## Coverage by category

| Category | Establishments | With prices |
|---|---|---|
| restaurant | 265 | 61 |
| cafe | 144 | 22 |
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
| custom | 80 | 30 | 38% |
| squarespace | 53 | 15 | 28% |
| wordpress | 47 | 19 | 40% |
| wix | 27 | 11 | 41% |
| shopify | 19 | 11 | 58% |
| weebly | 18 | 2 | 11% |
| godaddy | 10 | 4 | 40% |
| bentobox | 9 | 2 | 22% |
| duda | 7 | 0 | 0% |
| webflow | 4 | 2 | 50% |

## Extraction methods (successful sources)

| Method | Sources | Items |
|---|---|---|
| html_text | 90 | 3060 |
| pdf_text | 32 | 750 |
| jsonld | 9 | 741 |
| adapter:wix_restaurants | 8 | 255 |
| adapter:squarespace_menu_block | 7 | 452 |
| adapter:generic_menu_item | 5 | 210 |
| jsonld:chownow | 2 | 0 |

## Source status by type

| Source type | Status | Count |
|---|---|---|
| html_menu | blocked | 7 |
| html_menu | fetch_error | 4 |
| html_menu | js_required | 50 |
| html_menu | never_attempted | 1 |
| html_menu | no_prices | 150 |
| html_menu | partial | 17 |
| html_menu | success | 85 |
| image_menu | blocked | 10 |
| image_menu | never_attempted | 28 |
| image_menu | no_prices | 24 |
| official_website | blocked | 55 |
| official_website | fetch_error | 33 |
| official_website | js_required | 68 |
| official_website | no_prices | 142 |
| official_website | partial | 35 |
| official_website | success | 29 |
| ordering_page | blocked | 229 |
| ordering_page | never_attempted | 1 |
| ordering_page | no_prices | 8 |
| ordering_page | success | 2 |
| pdf_menu | blocked | 2 |
| pdf_menu | fetch_error | 1 |
| pdf_menu | no_prices | 16 |
| pdf_menu | partial | 4 |
| pdf_menu | success | 32 |
| promotion_page | js_required | 1 |
| promotion_page | no_prices | 16 |
| promotion_page | partial | 4 |
| promotion_page | success | 5 |
| social_media | blocked | 384 |

## Ordering platforms referenced by restaurant sites

| Provider | Automation policy | Links |
|---|---|---|
| toast | manual_only | 62 |
| doordash | disallowed_terms | 51 |
| square_online | disallowed_terms | 42 |
| yelp | disallowed_terms | 42 |
| ubereats | disallowed_terms | 11 |
| chownow | allowed | 7 |
| grubhub | disallowed_terms | 7 |
| slice | disallowed_terms | 6 |
| shopify | allowed | 5 |
| spoton | requires_auth | 3 |
| snackpass | manual_only | 2 |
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
| percent_off | unverified | 11 |

## Manual intervention needed

| Source type | Status | Reason | Count |
|---|---|---|---|
| ordering_page | blocked | disallowed_terms | 159 |
| official_website | js_required | page has little server-rendered text; likely client-rendered | 68 |
| ordering_page | blocked | manual_only | 64 |
| html_menu | js_required | page has little server-rendered text; likely client-rendered | 50 |
| official_website | blocked | anti_bot | 38 |
| official_website | blocked | access_denied | 16 |
| image_menu | blocked | access_denied | 8 |
| ordering_page | blocked | requires_auth | 5 |
| html_menu | blocked | anti_bot | 5 |
| pdf_menu | blocked | access_denied | 2 |
| html_menu | blocked | robots_disallowed | 2 |
| image_menu | blocked | robots_disallowed | 2 |
| ordering_page | blocked | allowed | 1 |
| promotion_page | js_required | page has little server-rendered text; likely client-rendered | 1 |
| official_website | blocked | robots_disallowed | 1 |

## Priority worklist: closest establishments still without prices

Sorted by walking time from Sather Gate. The next action is derived from each place's source registry.

| Establishment | Neighborhood | Walk (min) | Next action |
|---|---|---|---|
| Golden Bear Cafe | Campus | 1 | site unreachable for bot (access_denied: server refuses automated client on ): ask owner / manual import |
| Asado | Southside / Telegraph | 2 | no official website known: find site or manual import |
| Equator Coffee | Southside / Telegraph | 2 | no official website known: find site or manual import |
| House of Pi | Southside / Telegraph | 2 | no official website known: find site or manual import |
| Root 150 | Southside / Telegraph | 2 | no official website known: find site or manual import |
| True Blue Burgers | Southside / Telegraph | 2 | no official website known: find site or manual import |
| Chipotle | Southside / Telegraph | 3 | image menu: OCR (install tesseract) or manual import |
| Hinodeya | Southside / Telegraph | 3 | site unreachable for bot (anti_bot: bot-protection challenge on https://hino): ask owner / manual import |
| Kash Cafe | Southside / Telegraph | 3 | no official website known: find site or manual import |
| Momo House | Southside / Telegraph | 3 | menu published without prices: confirm in store or manual import |
| Nippon Curry | Southside / Telegraph | 3 | site unreachable for bot (anti_bot: bot-protection challenge on https://nipp): ask owner / manual import |
| Nono’s Doughnuts & Cafe | Southside / Telegraph | 3 | no official website known: find site or manual import |
| Panda Express | Southside / Telegraph | 3 | no official website known: find site or manual import |
| RareTea | Southside / Telegraph | 3 | site unreachable for bot (http_4xx: HTTP 404 for https://www.rareteausa.com/): ask owner / manual import |
| Sheng Kee Bakery | Southside / Telegraph | 3 | manual menu import (ordering on doordash: automation not permitted) |
| Take Eat Easy | Southside / Telegraph | 3 | no official website known: find site or manual import |
| Yi Fang Tea | Southside / Telegraph | 3 | no official website known: find site or manual import |
| Bears Ramen House | Southside / Telegraph | 4 | no official website known: find site or manual import |
| Blondie's Pizza | Southside / Telegraph | 4 | site unreachable for bot (http_4xx: HTTP 404 for https://www.abespizza.com/b): ask owner / manual import |
| Boba Ninja | Southside / Telegraph | 4 | no official website known: find site or manual import |
| Cafe Durant | Southside / Telegraph | 4 | no official website known: find site or manual import |
| Chicha San Chen | Southside / Telegraph | 4 | no official website known: find site or manual import |
| Crumbl Cookies | Southside / Telegraph | 4 | no official website known: find site or manual import |
| D'yar | Southside / Telegraph | 4 | no official website known: find site or manual import |
| De Matcha | Southside / Telegraph | 4 | menu published without prices: confirm in store or manual import |
| Dumpling Kitchen | Southside / Telegraph | 4 | no official website known: find site or manual import |
| Durant Food Court | Southside / Telegraph | 4 | no official website known: find site or manual import |
| Free Speech Movement Cafe | Campus | 4 | menu published without prices: confirm in store or manual import |
| Fresh roll | Southside / Telegraph | 4 | no official website known: find site or manual import |
| Gypsy's Trattoria Italiano | Southside / Telegraph | 4 | no official website known: find site or manual import |
| Han Jul Kimbab & Roll Grab & Go | Southside / Telegraph | 4 | no official website known: find site or manual import |
| HanKki | Southside / Telegraph | 4 | site unreachable for bot (anti_bot: bot-protection challenge on https://hank): ask owner / manual import |
| I.B.'s | Southside / Telegraph | 4 | no official website known: find site or manual import |
| Insomnia Cookies | Southside / Telegraph | 4 | no official website known: find site or manual import |
| Katsumi Sushi | Southside / Telegraph | 4 | no official website known: find site or manual import |
| Kimchi Garden | Southside / Telegraph | 4 | site unreachable for bot (http_4xx: HTTP 404 for https://kimchigarden.busine): ask owner / manual import |
| King Pin Donuts | Southside / Telegraph | 4 | no official website known: find site or manual import |
| Kip's Bar and Grill | Southside / Telegraph | 4 | no official website known: find site or manual import |
| KoStop | Southside / Telegraph | 4 | no official website known: find site or manual import |
| L'Gusto | Southside / Telegraph | 4 | no official website known: find site or manual import |

## Last full run

382 restaurant sites processed in 272.5 s (0.7 s per site, 12 workers, 2 s per-host politeness delay).

| Failure category | Count |
|---|---|
| anti_bot | 46 |
| robots_disallowed | 22 |
| http_4xx | 19 |
| network | 13 |
| rate_limited | 4 |
| http_5xx | 1 |
| too_large | 1 |
| timeout | 1 |

