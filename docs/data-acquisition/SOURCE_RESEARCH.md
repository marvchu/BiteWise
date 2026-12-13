# Source and Platform Research

Research done 2026-12-13 for the Berkeley acquisition pipeline. "Policy" is what the
pipeline does today (`backend/app/acquisition/providers.py`). Anything marked
**review** is a judgement call the project owner should confirm.

General rules applied everywhere:

- robots.txt is checked for every host before any fetch, including `Crawl-delay`.
- Bot-protection interstitials (Cloudflare, Vercel checkpoint, PerimeterX, Imperva) and
  HTTP 401/403 refusals are recorded as `anti_bot` / `access_denied`. They are never bypassed:
  no client switching, header spoofing, CAPTCHA solving or proxying.
- Logins, paywalls and private APIs are not used.
- Publicly visible does not mean permitted. Sources whose terms prohibit automated
  collection are recorded in the source registry with `automation=disallowed_terms` and
  are only available through manual import.
- No paid API is called. No AI service is called. OCR and headless rendering are local and optional.

## Restaurant discovery sources

| Source | Access | Cost | Storage / license | Decision |
|---|---|---|---|---|
| **OpenStreetMap via Overpass API** | Public HTTP API, no key | Free | ODbL 1.0: attribution required; derived databases that are publicly distributed must be offered under ODbL | **Used** as the primary discovery source. 787 raw POIs in the Berkeley bbox, 579 after filtering. Attribution is stored in `restaurants.json` and each record's provenance. The public instance is often at capacity, so the CLI retries with backoff. For heavy use, self-host Overpass. |
| Google Places API (New) | API key with billing account | Since 2025-03-01, per-SKU free monthly caps replace the old $200 credit (Essentials 10k, Pro 5k, Enterprise 1k requests). Menu-like fields sit in higher tiers. | Terms restrict caching and storage of Places content; only `place_id` may be stored long-term | **Not used.** Requires a billing account, storage restrictions conflict with a persistent directory, and Places does not return menu prices. Could be used to *verify* operating status on demand if the owner adds a key. |
| Yelp Fusion API | API key | Free tier with limits | Display/caching restrictions; no menu prices | Not used. Yelp pages are flagged `disallowed_terms` (the ToS prohibits scraping). |
| Wikidata (P856 official website) | Public | Free, CC0 | CC0 | Implemented (`discovery/websites.py`). Wikimedia refuses user agents without contact info, so it only runs when `BITEWISE_BOT_CONTACT` is set. Off by default to avoid sending personal data. |
| Verified domain guessing | Fetch `name.com`-style candidates | Free | n/a (only a URL is stored) | **Used.** A candidate is accepted only if the page contains the restaurant name **and** its phone number or street address. 16 new official sites found in the first pass. |
| Cal Dining (`dining.berkeley.edu`) | Public site | Free | n/a | Refuses automated clients (HTTP 403 on robots.txt). Locations are in OSM; menus need manual import or an official feed. Ask Cal Dining for a menu export or API. |

## Restaurant-owned website builders (menu price sources)

| Platform | Seen on Berkeley sites | Server-rendered? | Extraction | Policy |
|---|---|---|---|---|
| Custom HTML | 78 | Mostly | Generic line parser, JSON-LD | Allowed (robots-gated) |
| Squarespace | 49 | Yes; Menu Block uses `.menu-section` / `.menu-item-title` / `.menu-item-price-top` | `adapter:squarespace_menu_block` | Allowed |
| WordPress | 43 | Yes; menus come from plugins (Five Star Restaurant Menu `.fdm-*`, MotoPress `.mprm-*`) or plain blocks | Plugin adapters, line parser, linked PDFs | Allowed |
| Wix | 26 | Partly; Wix Restaurants menus use `data-hook="item.name/price"` | `adapter:wix_restaurants`, render pass | Allowed |
| Weebly / Square Online classic | 18 | Yes | Line parser, PDFs | Allowed |
| Shopify | 16 | Yes; mostly retail (beans, merch, mooncakes) | Line parser; retail sections classified as non-meals | Allowed for the restaurant's own storefront |
| GoDaddy Builder | 10 | Yes | Line parser, PDFs | Allowed |
| BentoBox | 9 | Yes; `.menu-item__heading` / `.menu-item__details--price` | `adapter:bentobox` | Allowed. Several Berkeley BentoBox menus publish calories but **no prices** (e.g. Super Duper). |
| Duda | 6 | Yes; `.menuItemName` / `.menuItemPrice` | `adapter:duda_menu` | Allowed |
| Webflow | 4 | Yes | Line parser | Allowed |
| Popmenu | 0 in this run | Yes; schema.org JSON-LD | `jsonld`, `adapter:popmenu` | Allowed |
| "Poppy"/agents.md sites (e.g. Hinodeya, Hankki, Nippon Curry) | several | Behind Cloudflare challenge | none | The sites publish `agents.md` / `llms.txt` and invite agents, but the CDN challenges our client. Recorded as `anti_bot`. **Review:** ask the platform to allowlist `BiteWiseBot`, or import manually. |

One adapter serves every site on a platform: adapters key on the platform's CSS and data
conventions, not on individual restaurants.

## Ordering platforms

| Platform | Official API | Public menu access | Policy | Notes |
|---|---|---|---|---|
| **Toast** (`toasttab.com`, `order.toasttab.com`) | Partner APIs require Toast partnership plus merchant authorization | `order.toasttab.com` is behind a Cloudflare managed challenge, and menus load from a private GraphQL API | `manual_only` | The most common ordering link on Berkeley sites. Path to data: merchant-authorized export or the restaurant's own HTML/PDF menu. |
| **Square Online** (`*.square.site`) | Catalog API needs merchant OAuth | robots.txt allows product pages (`Crawl-delay: 5`) and publishes sitemaps | `disallowed_terms` | Square buyer terms prohibit accessing Square systems with robots, spiders or scrapers. Not automated despite the permissive robots.txt. |
| **Clover** online ordering | REST API needs a merchant token | Client-rendered | `requires_auth` | |
| **ChowNow** (`order.chownow.com`) | Partner-only API | robots.txt `Allow: /`, sitemaps of order pages, and location pages embed schema.org `Menu`/`MenuItem` JSON-LD with prices | `allowed`, **review** | Implemented as JSON-LD only, low rate. No diner-terms prohibition was found, but the diner terms were not fully reviewed. Prices are online-ordering prices and may differ from in-store. Flip `POLICIES["chownow"]` to `MANUAL_ONLY` to disable. |
| SpotOn | Partner-only | Client-rendered | `requires_auth` | |
| Olo | Partner-only (chains) | Client-rendered | `requires_auth` | |
| Snackpass (`order.snackpass.co`) | None public; `/api/` disallowed | Vercel security checkpoint | `manual_only` | Very popular with Berkeley students (boba, Southside). High-value manual-import target. |
| Shopify storefront | Storefront API exists | Server-rendered | `allowed` | Only the restaurant's own storefront |
| Menufy, BeyondMenu, Owner.com | None public | Mostly client-rendered | `manual_only` | |
| DoorDash (incl. `order.online` storefronts), Uber Eats, Grubhub/Seamless, Slice, Yelp | Partner-only | — | `disallowed_terms` | ToS prohibit scraping. Prices include marketplace markups, so they are not base prices anyway. |

## Social media (Phase 6)

| Platform | Automated access | Decision |
|---|---|---|
| Instagram | Graph API reads only accounts you manage (business login). Public profile pages require login for meaningful access. | No scraping. `import-promo --platform instagram --url <post> --text "<caption>" --published <date>` registers a post with its caption, keeps the URL and date, and runs offer detection. `--image` runs OCR when tesseract is installed. |
| Facebook Pages | Page Public Content Access needs app review | Manual import only |
| TikTok | Research API is for approved academic researchers only | Manual import only |
| Newsletters | Restaurant-sent email | Manual import: paste the text with `--platform newsletter` |
| Restaurant announcement/promo pages | Public website | Automated: promo links (`/specials`, `/happy-hour`, `/deals`, `/student`) are fetched and run through offer detection |

Every social profile found (from OSM tags and website links) is stored in the source
registry as `social_media` / `manual_only`, which gives a ready worklist for manual import.

## Campus free-food sources (Phase 7)

| Source | Access | Decision |
|---|---|---|
| **events.berkeley.edu** (LiveWhale Calendar) | Public JSON feed `/live/json/events/start_date/.../end_date/.../?page=N`; robots.txt allows it | **Used.** 1,100 events scanned over 60 days. Events are kept only when the text explicitly says food will be provided ("lunch will be provided", "free pizza"), and food certainty is graded guaranteed / limited / mentioned. Free admission alone never counts. |
| CalLink (Campus Labs Engage) | `/api/` disallowed by robots.txt, and event feeds redirect to sign-in | Manual URL registration only. **Review:** ask ASUC/LEAD Center for an export, or have student orgs submit events. |
| Basic Needs Center (`basicneeds.berkeley.edu`) | Refuses automated clients (HTTP 403) | Food Pantry registered manually in `data/acquisition/manual_food_programs.json`, with hours quoted verbatim and the posted Fall 2026 schedule plus the 1/19 reopening. Re-verify by hand each term. |
| Berkeley Student Union / ASUC | Not yet investigated in depth | Next step |
| Department event pages | Many are mirrored into events.berkeley.edu | Covered indirectly |

## Image menus and OCR

- 50+ sources are image menus, mostly on Squarespace (e.g. Mezzo).
- OCR runs only when `pytesseract` and the tesseract binary are installed locally. They are not installed on this machine, so image menus are registered with status `no_prices` and a note.
- **Review:** installing tesseract (free) or `rapidocr-onnxruntime` would unlock these. OCR output is capped at confidence 0.6 and should be reviewed by a person before publishing.
