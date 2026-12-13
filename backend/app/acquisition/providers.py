"""Website/ordering-platform fingerprinting and per-provider access policy.

Policy summary (details and citations in docs/data-acquisition/PLATFORM_RESEARCH.md):
restaurant-owned website builders (Squarespace, WordPress, Wix, BentoBox,
Popmenu, GoDaddy, Webflow, Duda, custom) serve the restaurant's own published
menu and are fetched only when robots.txt allows. Third-party marketplaces and
merchant ordering systems either require merchant authorization for their
APIs, render menus only through authenticated/private JS endpoints, or have
terms prohibiting automated collection; those are recorded but not scraped.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlsplit

from acquisition.contract import AutomationPolicy, Reliability


@dataclass(frozen=True)
class ProviderPolicy:
    name: str
    kind: str  # "site_builder" | "ordering" | "marketplace"
    automation: AutomationPolicy
    reliability: Reliability
    note: str


POLICIES: dict[str, ProviderPolicy] = {
    # Restaurant-owned website builders: content is the restaurant's own publication.
    "squarespace": ProviderPolicy("squarespace", "site_builder", AutomationPolicy.ALLOWED, Reliability.OFFICIAL,
                                  "Server-rendered; menu blocks use .menu-item markup. Respect robots.txt."),
    "wordpress": ProviderPolicy("wordpress", "site_builder", AutomationPolicy.ALLOWED, Reliability.OFFICIAL,
                                "Server-rendered; menu plugins vary (FDM, MotoPress, custom)."),
    "wix": ProviderPolicy("wix", "site_builder", AutomationPolicy.ALLOWED, Reliability.OFFICIAL,
                          "Mostly server-side rendered HTML; Wix Restaurants menus may be client-rendered."),
    "bentobox": ProviderPolicy("bentobox", "site_builder", AutomationPolicy.ALLOWED, Reliability.OFFICIAL,
                               "Server-rendered menus (.menu-item / .menu-item__heading / .menu-item__details--price)."),
    "popmenu": ProviderPolicy("popmenu", "site_builder", AutomationPolicy.ALLOWED, Reliability.OFFICIAL,
                              "Restaurant-owned site; menu items often embedded as schema.org JSON-LD."),
    "godaddy": ProviderPolicy("godaddy", "site_builder", AutomationPolicy.ALLOWED, Reliability.OFFICIAL,
                              "GoDaddy Website Builder; menus usually plain text or PDF."),
    "webflow": ProviderPolicy("webflow", "site_builder", AutomationPolicy.ALLOWED, Reliability.OFFICIAL, "Server-rendered."),
    "duda": ProviderPolicy("duda", "site_builder", AutomationPolicy.ALLOWED, Reliability.OFFICIAL,
                           "Duda sites; restaurant menu widget renders items in HTML."),
    "weebly": ProviderPolicy("weebly", "site_builder", AutomationPolicy.ALLOWED, Reliability.OFFICIAL, "Server-rendered."),
    "custom": ProviderPolicy("custom", "site_builder", AutomationPolicy.ALLOWED, Reliability.OFFICIAL, "Generic parsers."),
    # Merchant ordering systems: menu data lives behind JS apps / merchant-authorized APIs.
    "toast": ProviderPolicy("toast", "ordering", AutomationPolicy.MANUAL_ONLY, Reliability.OFFICIAL_PLATFORM,
                            "Ordering pages are client-rendered via private GraphQL; Toast APIs require partner + "
                            "merchant authorization. Record URL; menu via merchant export or manual entry."),
    "square_online": ProviderPolicy("square_online", "ordering", AutomationPolicy.DISALLOWED_TERMS, Reliability.OFFICIAL_PLATFORM,
                                    "Square buyer terms prohibit robots/spiders/scrapers on Square systems; Catalog API "
                                    "needs merchant OAuth. Manual import or merchant-authorized export only."),
    "clover": ProviderPolicy("clover", "ordering", AutomationPolicy.REQUIRES_AUTH, Reliability.OFFICIAL_PLATFORM,
                             "Clover REST API needs merchant token; online ordering page is JS-rendered."),
    "chownow": ProviderPolicy("chownow", "ordering", AutomationPolicy.ALLOWED, Reliability.OFFICIAL_PLATFORM,
                              "Public location order pages embed schema.org Menu JSON-LD; robots.txt 'Allow: /' and "
                              "ChowNow publishes sitemaps of these pages. No diner-terms prohibition found (review "
                              "pending). Online-ordering price; may differ from in-store. JSON-LD only, low rate."),
    "spoton": ProviderPolicy("spoton", "ordering", AutomationPolicy.REQUIRES_AUTH, Reliability.OFFICIAL_PLATFORM,
                             "SpotOn ordering is client-rendered; API is partner-only."),
    "olo": ProviderPolicy("olo", "ordering", AutomationPolicy.REQUIRES_AUTH, Reliability.OFFICIAL_PLATFORM,
                          "Olo APIs are partner-only (brand-level chains)."),
    "shopify": ProviderPolicy("shopify", "ordering", AutomationPolicy.ALLOWED, Reliability.OFFICIAL_PLATFORM,
                              "Shopify storefront /products.json is a public, documented storefront feature; "
                              "only used when robots.txt allows."),
    "menufy": ProviderPolicy("menufy", "ordering", AutomationPolicy.MANUAL_ONLY, Reliability.OFFICIAL_PLATFORM,
                             "Third-party ordering storefront; prices may differ from in-store."),
    "beyondmenu": ProviderPolicy("beyondmenu", "ordering", AutomationPolicy.MANUAL_ONLY, Reliability.OFFICIAL_PLATFORM,
                                 "Third-party ordering storefront; prices may differ from in-store."),
    "owner": ProviderPolicy("owner", "ordering", AutomationPolicy.MANUAL_ONLY, Reliability.OFFICIAL_PLATFORM,
                            "Owner.com storefront; client-rendered."),
    "snackpass": ProviderPolicy("snackpass", "ordering", AutomationPolicy.MANUAL_ONLY, Reliability.OFFICIAL_PLATFORM,
                                "order.snackpass.co sits behind a Vercel bot checkpoint; /api/ disallowed. Manual only."),
    "slice": ProviderPolicy("slice", "marketplace", AutomationPolicy.DISALLOWED_TERMS, Reliability.THIRD_PARTY,
                            "Marketplace; terms restrict automated collection."),
    "doordash": ProviderPolicy("doordash", "marketplace", AutomationPolicy.DISALLOWED_TERMS, Reliability.THIRD_PARTY,
                               "Marketplace ToS prohibits scraping; prices include marketplace markup."),
    "ubereats": ProviderPolicy("ubereats", "marketplace", AutomationPolicy.DISALLOWED_TERMS, Reliability.THIRD_PARTY,
                               "Marketplace ToS prohibits scraping; prices include marketplace markup."),
    "grubhub": ProviderPolicy("grubhub", "marketplace", AutomationPolicy.DISALLOWED_TERMS, Reliability.THIRD_PARTY,
                              "Marketplace ToS prohibits scraping; prices include marketplace markup."),
    "yelp": ProviderPolicy("yelp", "marketplace", AutomationPolicy.DISALLOWED_TERMS, Reliability.THIRD_PARTY,
                           "Yelp ToS prohibits scraping; Fusion API excludes menu prices."),
}

# Host suffix -> provider, for links/URLs.
HOST_PROVIDERS: list[tuple[str, str]] = [
    ("toasttab.com", "toast"),
    ("square.site", "square_online"),
    ("squareup.com", "square_online"),
    ("clover.com", "clover"),
    ("chownow.com", "chownow"),
    ("direct.chownow.com", "chownow"),
    ("spoton.com", "spoton"),
    ("olo.com", "olo"),
    ("menufy.com", "menufy"),
    ("beyondmenu.com", "beyondmenu"),
    ("owner.com", "owner"),
    ("slicelife.com", "slice"),
    ("snackpass.co", "snackpass"),
    ("doordash.com", "doordash"),
    ("order.online", "doordash"),
    ("ubereats.com", "ubereats"),
    ("grubhub.com", "grubhub"),
    ("seamless.com", "grubhub"),
    ("yelp.com", "yelp"),
    ("myshopify.com", "shopify"),
]

# Page-body markers -> site builder.
BODY_MARKERS: list[tuple[str, str]] = [
    (r"getbento\.com|bentobox", "bentobox"),
    (r"popmenu\.com|img\.popmenu|popmenu-", "popmenu"),
    (r"static1\.squarespace\.com|squarespace\.com|Squarespace", "squarespace"),
    (r"static\.wixstatic\.com|_wixCssImports|wix\.com", "wix"),
    (r"/wp-content/|/wp-includes/|wordpress", "wordpress"),
    (r"img1\.wsimg\.com|godaddy", "godaddy"),
    (r"webflow\.(com|io)|data-wf-site", "webflow"),
    (r"multiscreensite\.com|dudaone|irp\.cdn-website\.com", "duda"),
    (r"editmysite\.com|weebly", "weebly"),
    (r"cdn\.shopify\.com", "shopify"),
]


def provider_for_url(url: str) -> Optional[str]:
    host = (urlsplit(url).hostname or "").lower()
    for suffix, provider in HOST_PROVIDERS:
        if host == suffix or host.endswith("." + suffix):
            return provider
    return None


def detect_site_builder(html: str) -> str:
    head = html[:200_000]
    for pattern, provider in BODY_MARKERS:
        if re.search(pattern, head, re.I):
            return provider
    return "custom"


def policy(provider: Optional[str]) -> ProviderPolicy:
    return POLICIES.get(provider or "custom", POLICIES["custom"])
