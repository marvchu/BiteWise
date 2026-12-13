"""Acquisition orchestration: website probing, source registry, menu + offer extraction."""

from __future__ import annotations

import logging
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional
from urllib.parse import urlsplit

from acquisition.contract import (
    AutomationPolicy,
    ExtractionStatus,
    MenuItemRecord,
    OfferRecord,
    Reliability,
    RestaurantRecord,
    SourceRecord,
    SourceType,
)
from acquisition.extract.base import ExtractionOutcome, RawItem, stable_id
from acquisition.extract.html_menu import discover_links, extract_html, extract_jsonld, html_lines, soupify
from acquisition.extract.offers import consolidate, detect_offers
from acquisition.extract.pdf_menu import extract_image, extract_pdf
from acquisition.extract.prices import sold_by_weight, url_hints
from acquisition.http import FetchError, Fetcher, FetchResult
from acquisition.providers import detect_site_builder, policy, provider_for_url

log = logging.getLogger("acquisition")

MAX_MENU_PAGES = 5
MAX_PDFS = 3
MAX_PROMO_PAGES = 2
MIN_ITEMS_HOMEPAGE = 4
MIN_ITEMS_MENU_PAGE = 3
SOCIAL_HOST_RE = re.compile(r"(^|\.)(instagram\.com|facebook\.com|fb\.com|tiktok\.com|twitter\.com|x\.com|linktr\.ee)$")


@dataclass
class RestaurantResult:
    restaurant: RestaurantRecord
    sources: list[SourceRecord] = field(default_factory=list)
    items: list[MenuItemRecord] = field(default_factory=list)
    offers: list[OfferRecord] = field(default_factory=list)
    failures: list[dict] = field(default_factory=list)
    seconds: float = 0.0


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _source(restaurant_id: str, url: str, source_type: SourceType, **kw) -> SourceRecord:
    return SourceRecord(id=stable_id(restaurant_id, url), restaurant_id=restaurant_id, url=url, source_type=source_type, **kw)


def _is_pdf(result: FetchResult) -> bool:
    return "pdf" in result.content_type.lower() or result.content[:5] == b"%PDF-"


def _is_image(result: FetchResult) -> bool:
    return result.content_type.lower().startswith("image/")


def _to_records(restaurant_id: str, source: SourceRecord, outcome: ExtractionOutcome, fetched_at: datetime) -> list[MenuItemRecord]:
    records = []
    for raw in outcome.items:
        is_addon, is_meal = raw.classify()
        hints = url_hints(source.url)
        catering = _is_catering(raw) or hints["catering"]
        if catering or hints["not_meal"] or sold_by_weight(f"{raw.name} {raw.evidence or ''}"):
            is_meal = False
        records.append(
            MenuItemRecord(
                id=stable_id(restaurant_id, raw.name, raw.section or "", str(raw.price)),
                restaurant_id=restaurant_id,
                name=raw.name,
                description=raw.description,
                category=raw.section,
                price=raw.price,
                price_max=raw.price_max,
                sizes=raw.sizes,
                portion=raw.portion,
                calories=raw.calories,
                calories_max=raw.calories_max,
                is_catering=catering,
                is_addon=is_addon,
                is_meal=is_meal,
                source_id=source.id,
                source_url=source.url,
                evidence=raw.evidence or raw.name,
                extraction_method=raw.method or outcome.method,
                extracted_at=fetched_at,
                confidence=raw.confidence,
            )
        )
    return records


CATERING_RE = re.compile(r"\b(catering|party (tray|platter|pack)|platters?|trays?|family (meal|pack|style)|"
                         r"serves\s+([3-9]|\d{2})|feeds\s+([3-9]|\d{2})|by the (dozen|pound)|half pan|full pan|gallon)\b", re.I)


def _is_catering(raw: RawItem) -> bool:
    text = " ".join(filter(None, [raw.name, raw.section, raw.portion]))
    return bool(CATERING_RE.search(text))


def _plausible(items: list[RawItem], minimum: int) -> bool:
    """Reject pages where a few stray prices (gift cards, delivery fees) look like a menu."""
    if len(items) < minimum:
        return False
    names = [i.name for i in items]
    sentence_like = sum(1 for n in names if len(n.split()) > 8)
    if sentence_like > len(names) * 0.3:
        return False
    distinct_prices = {i.price for i in items}
    non_addon = [i for i in items if not i.classify()[0]]
    return len(distinct_prices) >= 2 and len(non_addon) >= max(2, minimum - 1)


NON_MENU_PAGE_RE = re.compile(r"mail[\s_-]?order|merch|gift|careers?|jobs|contact|store-locator|locations?$|"
                              r"about|press|blog|privacy|terms|accessibility|franchis|wholesale|shipping|creative-commons",
                              re.I)


def _menu_link_rank(link) -> tuple:
    text = f"{link.text} {link.url}".lower()
    return (
        0 if re.search(r"\bmenus?\b", text) else 1,
        0 if re.search(r"lunch|dinner|food|takeout|to-go|togo", text) else 1,
        1 if re.search(r"drink|wine|cocktail|bar|beer|catering|event|private", text) else 0,
        len(link.url),
    )


class Acquirer:
    def __init__(self, fetcher: Fetcher, *, max_menu_pages: int = MAX_MENU_PAGES, max_pdfs: int = MAX_PDFS):
        self.fetcher = fetcher
        self.max_menu_pages = max_menu_pages
        self.max_pdfs = max_pdfs

    # ------------------------------------------------------------------
    def _fetch(self, url: str, result: RestaurantResult, source: SourceRecord) -> Optional[FetchResult]:
        source.last_attempted_at = _now()
        try:
            fetched = self.fetcher.get(url)
        except FetchError as exc:
            blocked = exc.category in ("robots_disallowed", "anti_bot", "access_denied")
            source.status = ExtractionStatus.BLOCKED if blocked else ExtractionStatus.FETCH_ERROR
            if exc.category == "robots_disallowed":
                source.automation = AutomationPolicy.DISALLOWED_ROBOTS
            elif exc.category in ("anti_bot", "access_denied"):
                source.automation = AutomationPolicy.MANUAL_ONLY
            source.limitations = f"{exc.category}: {str(exc)[:200]}"
            result.failures.append({"url": url, "category": exc.category, "status": exc.status})
            return None
        source.content_hash = fetched.content_hash
        source.etag = fetched.etag
        source.last_modified = fetched.last_modified
        return fetched

    def _extract_into(self, fetched: FetchResult, source: SourceRecord, result: RestaurantResult, minimum: int) -> ExtractionOutcome:
        if _is_pdf(fetched):
            source.source_type = SourceType.PDF_MENU
            outcome = extract_pdf(fetched.content)
        elif _is_image(fetched):
            source.source_type = SourceType.IMAGE_MENU
            outcome = extract_image(fetched.content)
        else:
            outcome = extract_html(fetched.text)
        source.extraction_method = outcome.method
        if outcome.items and _plausible(outcome.items, minimum):
            records = _to_records(result.restaurant.id, source, outcome, fetched.fetched_at)
            result.items.extend(records)
            source.status = ExtractionStatus.SUCCESS
            source.last_success_at = fetched.fetched_at
            source.provides_prices = True
            source.item_count = len(records)
        elif outcome.js_required:
            source.status = ExtractionStatus.JS_REQUIRED
            source.limitations = "; ".join(outcome.notes) or "client-rendered page"
        else:
            source.status = ExtractionStatus.NO_PRICES if not outcome.items else ExtractionStatus.PARTIAL
            source.item_count = len(outcome.items)
            if outcome.notes:
                source.limitations = "; ".join(outcome.notes)
        return outcome

    def _offers_from(self, fetched: FetchResult, source: SourceRecord, result: RestaurantResult) -> None:
        if _is_pdf(fetched) or _is_image(fetched):
            return
        lines, _ = html_lines(soupify(fetched.text))
        result.offers.extend(
            detect_offers(lines, restaurant_id=result.restaurant.id, source_url=source.url, source_id=source.id,
                          observed_at=fetched.fetched_at)
        )

    # ------------------------------------------------------------------
    def acquire(self, restaurant: RestaurantRecord) -> RestaurantResult:
        started = time.monotonic()
        result = RestaurantResult(restaurant=restaurant)
        url = restaurant.website_url
        if not url:
            result.seconds = 0
            return result

        host = (urlsplit(url).hostname or "").lower()
        if SOCIAL_HOST_RE.search(host):
            name = next((p for p in ("instagram", "facebook", "tiktok", "twitter") if p in host), "social")
            restaurant.social.setdefault(name, url)
            restaurant.website_url = None  # OSM "website" is really a social profile
            for platform_name, social_url in restaurant.social.items():
                result.sources.append(_source(
                    restaurant.id, social_url, SourceType.SOCIAL_MEDIA, provider=platform_name,
                    reliability=Reliability.OFFICIAL, automation=AutomationPolicy.MANUAL_ONLY,
                    restrictions="Login-gated / ToS restricts automated collection; use manual URL or screenshot import.",
                    status=ExtractionStatus.BLOCKED, discovered_from="osm:website", refresh_interval_days=7))
            result.seconds = time.monotonic() - started
            return result

        platform = provider_for_url(url)
        if platform and (policy(platform).automation != AutomationPolicy.ALLOWED or policy(platform).kind != "site_builder"):
            pol = policy(platform)
            result.sources.append(_source(restaurant.id, url, SourceType.ORDERING_PAGE, provider=platform,
                                          reliability=pol.reliability, automation=pol.automation,
                                          restrictions=pol.note, status=ExtractionStatus.BLOCKED,
                                          discovered_from="osm:website"))
            restaurant.ordering_url = restaurant.ordering_url or url
            result.seconds = time.monotonic() - started
            return result

        home = _source(restaurant.id, url, SourceType.OFFICIAL_WEBSITE, reliability=Reliability.OFFICIAL,
                       automation=AutomationPolicy.ALLOWED, discovered_from="osm:website", refresh_interval_days=30)
        result.sources.append(home)
        fetched = self._fetch(url, result, home)
        if fetched is None:
            result.seconds = time.monotonic() - started
            return result

        if _is_pdf(fetched):
            self._extract_into(fetched, home, result, MIN_ITEMS_MENU_PAGE)
            result.seconds = time.monotonic() - started
            return result

        html = fetched.text
        builder = detect_site_builder(html)
        home.provider = builder
        restaurant.last_verified_at = fetched.fetched_at
        final_host = (urlsplit(fetched.final_url).hostname or "").removeprefix("www.")
        orig_host = (urlsplit(url).hostname or "").removeprefix("www.")
        if final_host and final_host != orig_host:
            home.limitations = f"redirects to {fetched.final_url}"

        self._extract_into(fetched, home, result, MIN_ITEMS_HOMEPAGE)
        self._offers_from(fetched, home, result)

        links = discover_links(html, fetched.final_url)
        for link in links:
            if link.kind == "social":
                platform_name = next((p for p in ("instagram", "facebook", "tiktok", "twitter") if p in link.url), None)
                if platform_name and platform_name not in restaurant.social:
                    restaurant.social[platform_name] = link.url
            elif link.kind == "ordering":
                if sum(1 for s in result.sources if s.source_type == SourceType.ORDERING_PAGE) >= 3:
                    continue
                prov = provider_for_url(link.url)
                pol = policy(prov)
                restaurant.ordering_url = restaurant.ordering_url or link.url
                if not any(s.url == link.url for s in result.sources):
                    result.sources.append(_source(
                        restaurant.id, link.url, SourceType.ORDERING_PAGE, provider=prov, reliability=pol.reliability,
                        automation=pol.automation, restrictions=pol.note,
                        status=ExtractionStatus.BLOCKED if pol.automation != AutomationPolicy.ALLOWED else ExtractionStatus.NEVER_ATTEMPTED,
                        discovered_from=url, refresh_interval_days=30))

        menu_links = sorted([l for l in links if l.kind == "menu" and not NON_MENU_PAGE_RE.search(l.url + " " + l.text)],
                            key=_menu_link_rank)[: self.max_menu_pages]
        pdf_links = [l for l in links if l.kind == "pdf"][: self.max_pdfs]
        promo_links = [l for l in links if l.kind == "promo"][:MAX_PROMO_PAGES]
        image_links = [l for l in links if l.kind == "image"][:2]

        visited = {fetched.final_url, url}
        for link in menu_links:
            if link.url in visited:
                continue
            visited.add(link.url)
            src = _source(restaurant.id, link.url, SourceType.HTML_MENU, provider=builder, reliability=Reliability.OFFICIAL,
                          automation=AutomationPolicy.ALLOWED, discovered_from=url, refresh_interval_days=14)
            result.sources.append(src)
            page = self._fetch(link.url, result, src)
            if page is None:
                continue
            outcome = self._extract_into(page, src, result, MIN_ITEMS_MENU_PAGE)
            if src.status == ExtractionStatus.SUCCESS and not restaurant.menu_url:
                restaurant.menu_url = link.url
            self._offers_from(page, src, result)
            if not _is_pdf(page) and outcome.method != "jsonld":
                # Menu pages frequently link the actual PDF menus.
                for sub in discover_links(page.text, page.final_url):
                    if sub.kind == "pdf" and all(sub.url != p.url for p in pdf_links) and len(pdf_links) < self.max_pdfs + 2:
                        pdf_links.append(sub)

        for link in pdf_links:
            if link.url in visited:
                continue
            visited.add(link.url)
            src = _source(restaurant.id, link.url, SourceType.PDF_MENU, reliability=Reliability.OFFICIAL,
                          automation=AutomationPolicy.ALLOWED, discovered_from=url, refresh_interval_days=30)
            result.sources.append(src)
            page = self._fetch(link.url, result, src)
            if page is not None:
                self._extract_into(page, src, result, MIN_ITEMS_MENU_PAGE)
                if src.status == ExtractionStatus.SUCCESS and not restaurant.menu_url:
                    restaurant.menu_url = link.url

        for link in promo_links:
            if link.url in visited:
                continue
            visited.add(link.url)
            src = _source(restaurant.id, link.url, SourceType.PROMOTION_PAGE, reliability=Reliability.OFFICIAL,
                          automation=AutomationPolicy.ALLOWED, discovered_from=url, refresh_interval_days=7)
            result.sources.append(src)
            page = self._fetch(link.url, result, src)
            if page is not None:
                self._extract_into(page, src, result, MIN_ITEMS_MENU_PAGE)
                self._offers_from(page, src, result)

        # Ordering platforms whose policy allows automated reads (structured data only).
        for src in [s for s in result.sources if s.source_type == SourceType.ORDERING_PAGE
                    and s.automation == AutomationPolicy.ALLOWED and s.status == ExtractionStatus.NEVER_ATTEMPTED][:2]:
            page = self._fetch(src.url, result, src)
            if page is None:
                continue
            soup = soupify(page.text)
            raw = extract_jsonld(soup)
            outcome = ExtractionOutcome(raw, "jsonld")
            if raw and _plausible(raw, MIN_ITEMS_MENU_PAGE):
                records = _to_records(restaurant.id, src, outcome, page.fetched_at)
                result.items.extend(records)
                src.status, src.extraction_method = ExtractionStatus.SUCCESS, f"jsonld:{src.provider}"
                src.last_success_at, src.provides_prices, src.item_count = page.fetched_at, True, len(records)
            else:
                src.status = ExtractionStatus.NO_PRICES
                src.limitations = "no schema.org MenuItem prices on page (multi-location org page or client-rendered)"

        has_items = any(s.status == ExtractionStatus.SUCCESS for s in result.sources)
        for link in image_links:
            # Register image menus; OCR only runs when installed locally.
            src = _source(restaurant.id, link.url, SourceType.IMAGE_MENU, reliability=Reliability.OFFICIAL,
                          automation=AutomationPolicy.ALLOWED, discovered_from=url, refresh_interval_days=30)
            result.sources.append(src)
            if not has_items:
                page = self._fetch(link.url, result, src)
                if page is not None:
                    self._extract_into(page, src, result, MIN_ITEMS_MENU_PAGE)

        for platform_name, social_url in restaurant.social.items():
            result.sources.append(_source(
                restaurant.id, social_url, SourceType.SOCIAL_MEDIA, provider=platform_name,
                reliability=Reliability.OFFICIAL, automation=AutomationPolicy.MANUAL_ONLY,
                restrictions="Login-gated / ToS restricts automated collection; use manual URL or screenshot import.",
                status=ExtractionStatus.BLOCKED, discovered_from="osm/website", refresh_interval_days=7))

        result.items = _dedupe_records(result.items)
        result.offers = consolidate(_dedupe_offers(result.offers))
        result.seconds = time.monotonic() - started
        return result

    def acquire_many(self, restaurants: list[RestaurantRecord], workers: int = 8, progress=None) -> list[RestaurantResult]:
        results: list[RestaurantResult] = []
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(self._safe_acquire, r): r for r in restaurants}
            for i, future in enumerate(as_completed(futures), 1):
                res = future.result()
                results.append(res)
                if progress:
                    progress(i, len(futures), res)
        return results

    def _safe_acquire(self, restaurant: RestaurantRecord) -> RestaurantResult:
        try:
            return self.acquire(restaurant)
        except Exception as exc:  # noqa: BLE001 - one bad site must not stop the run
            log.exception("acquire failed for %s", restaurant.id)
            res = RestaurantResult(restaurant=restaurant)
            res.failures.append({"url": restaurant.website_url, "category": "unhandled", "error": repr(exc)[:300]})
            return res


def _dedupe_records(items: list[MenuItemRecord]) -> list[MenuItemRecord]:
    best: dict[tuple, MenuItemRecord] = {}
    for item in items:
        key = (re.sub(r"\W+", " ", item.name.lower()).strip(), item.price)
        current = best.get(key)
        if current is None or item.confidence > current.confidence or (
            item.confidence == current.confidence and len(item.evidence) > len(current.evidence)
        ):
            best[key] = item
    ids: Counter = Counter()
    out = []
    for item in best.values():
        ids[item.id] += 1
        if ids[item.id] > 1:
            item.id = stable_id(item.id, str(ids[item.id]))
        out.append(item)
    return out


def _dedupe_offers(offers: list[OfferRecord]) -> list[OfferRecord]:
    seen: dict[str, OfferRecord] = {}
    for offer in offers:
        seen.setdefault(offer.id, offer)
    return list(seen.values())


def affordable_meals(items: list[MenuItemRecord], limit: Decimal = Decimal("10.00")) -> list[MenuItemRecord]:
    return [i for i in items if i.is_meal and not i.is_addon and i.price is not None and i.price < limit]


# ---------------------------------------------------------------- render pass

RENDER_PROVIDERS = {"wix", "weebly", "webflow", "duda", "custom", "godaddy", "wordpress", "squarespace"}


def render_targets(sources: list[SourceRecord], restaurants_with_items: set[str]) -> dict[str, list[SourceRecord]]:
    """Sources worth rendering, grouped by restaurant (restaurants without any items first)."""
    targets: dict[str, list[SourceRecord]] = {}
    for s in sources:
        if s.restaurant_id is None or s.restaurant_id in restaurants_with_items:
            continue
        js = s.status == ExtractionStatus.JS_REQUIRED
        menu_no_prices = (s.status == ExtractionStatus.NO_PRICES and s.source_type in (SourceType.HTML_MENU, SourceType.OFFICIAL_WEBSITE)
                          and (s.provider or "custom") in RENDER_PROVIDERS)
        if js or menu_no_prices:
            targets.setdefault(s.restaurant_id, []).append(s)
    return targets


class RenderPass:
    def __init__(self, renderer, max_links: int = 3):
        self.renderer = renderer
        self.max_links = max_links

    def run(self, restaurant: RestaurantRecord, sources: list[SourceRecord]) -> RestaurantResult:
        result = RestaurantResult(restaurant=restaurant)
        queue = list(sources)
        seen = {s.url for s in sources}
        followed = 0
        while queue:
            source = queue.pop(0)
            rendered = self.renderer.render(source.url)
            source.last_attempted_at = _now()
            if rendered is None:
                source.limitations = (source.limitations or "") + " | render failed/blocked"
                continue
            outcome = extract_html(rendered.html)
            source.content_hash = rendered.content_hash
            if outcome.items and _plausible(outcome.items, MIN_ITEMS_MENU_PAGE):
                outcome.method = f"rendered:{outcome.method}"
                for raw in outcome.items:
                    raw.method = f"rendered:{raw.method or outcome.method}"
                records = _to_records(restaurant.id, source, outcome, rendered.fetched_at)
                result.items.extend(records)
                source.status, source.extraction_method = ExtractionStatus.SUCCESS, outcome.method
                source.last_success_at, source.provides_prices, source.item_count = rendered.fetched_at, True, len(records)
                if not restaurant.menu_url:
                    restaurant.menu_url = source.url
            lines, _ = html_lines(soupify(rendered.html))
            result.offers.extend(detect_offers(lines, restaurant_id=restaurant.id, source_url=source.url,
                                               source_id=source.id, observed_at=rendered.fetched_at))
            if source.source_type == SourceType.OFFICIAL_WEBSITE and followed < self.max_links:
                links = sorted([l for l in discover_links(rendered.html, rendered.final_url)
                                if l.kind == "menu" and l.url not in seen and not NON_MENU_PAGE_RE.search(l.url + " " + l.text)],
                               key=_menu_link_rank)[: self.max_links - followed]
                for link in links:
                    seen.add(link.url)
                    followed += 1
                    new = _source(restaurant.id, link.url, SourceType.HTML_MENU, provider=source.provider,
                                  reliability=Reliability.OFFICIAL, automation=AutomationPolicy.ALLOWED,
                                  discovered_from=source.url, refresh_interval_days=14)
                    result.sources.append(new)
                    queue.append(new)
        result.items = _dedupe_records(result.items)
        result.offers = consolidate(_dedupe_offers(result.offers))
        return result
