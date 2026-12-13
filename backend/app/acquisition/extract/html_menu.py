"""HTML menu extraction: JSON-LD, provider adapters, and generic text parsing.

Order of preference inside one HTML page:
1. schema.org JSON-LD Menu / MenuItem / Offer (structured, most reliable)
2. Provider adapters keyed on stable CSS class / data-hook conventions
   (BentoBox, Squarespace menu block, WordPress Five Star Restaurant Menu,
   Wix Restaurants, Duda menu widget, generic "menu-item" markup)
3. Generic line parser over the visible text
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Iterable, Optional
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Tag

from acquisition.extract.base import ExtractionOutcome, RawItem
from acquisition.extract.prices import NON_ITEM_RE, find_prices, size_prices, to_decimal
from acquisition.extract.text_menu import dedupe_items, parse_lines

BLOCK_TAGS = {"p", "div", "li", "tr", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article",
              "br", "dd", "dt", "span", "strong", "b", "em", "header", "footer", "figcaption", "label"}
STRIP_TAGS = ["script", "style", "noscript", "svg", "iframe", "form", "button", "select", "nav", "template"]


def soupify(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "lxml")


# --------------------------------------------------------------------- JSON-LD

def _iter_jsonld(soup: BeautifulSoup) -> Iterable[Any]:
    for script in soup.find_all("script", attrs={"type": re.compile("ld\\+json", re.I)}):
        try:
            data = json.loads(script.string or script.get_text() or "")
        except (json.JSONDecodeError, TypeError):
            continue
        stack = [data]
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(node)
            elif isinstance(node, dict):
                yield node
                for key in ("@graph", "hasMenu", "hasMenuSection", "hasMenuItem", "menu", "mainEntity", "itemListElement"):
                    if key in node:
                        stack.append(node[key])


def _types(node: dict) -> set[str]:
    value = node.get("@type", [])
    return {value} if isinstance(value, str) else set(value or [])


def _offer_prices(offers: Any) -> list[Decimal]:
    prices: list[Decimal] = []
    for offer in offers if isinstance(offers, list) else [offers]:
        if not isinstance(offer, dict):
            continue
        for key in ("price", "lowPrice", "highPrice"):
            if offer.get(key) not in (None, ""):
                value = to_decimal(str(offer[key]))
                if value is not None:
                    prices.append(value)
    return prices


def extract_jsonld(soup: BeautifulSoup) -> list[RawItem]:
    items: list[RawItem] = []
    for node in _iter_jsonld(soup):
        if "MenuSection" in _types(node):
            section = node.get("name")
            for child in node.get("hasMenuItem", []) or []:
                if isinstance(child, dict):
                    child.setdefault("_section", section)
        if not ({"MenuItem", "Product"} & _types(node)):
            continue
        name = (node.get("name") or "").strip()
        prices = _offer_prices(node.get("offers"))
        if not name or not prices:
            continue
        items.append(
            RawItem(
                name=name,
                price=min(prices),
                price_max=max(prices) if max(prices) != min(prices) else None,
                description=(node.get("description") or "").strip() or None,
                section=node.get("_section"),
                evidence=json.dumps({"name": name, "offers": node.get("offers")}, default=str)[:500],
                method="jsonld",
                confidence=0.95,
            )
        )
    return dedupe_items(items)


# ------------------------------------------------------------ provider adapters

@dataclass(frozen=True)
class ClassAdapter:
    """CSS-selector adapter. One adapter serves every site on that platform."""

    name: str
    item: str
    title: str
    price: str
    description: Optional[str] = None
    section: Optional[str] = None  # selector for a section container
    section_title: Optional[str] = None  # selector within the section container


ADAPTERS: list[ClassAdapter] = [
    ClassAdapter("bentobox", ".menu-item", ".menu-item__heading, .menu-item__name",
                 ".menu-item__details--price, .menu-item__price", ".menu-item__details--description, .menu-item__description",
                 ".menu-section", ".menu-section__header h2, .menu-section__header h3, .menu-section__header"),
    ClassAdapter("squarespace_menu_block", ".menu-item", ".menu-item-title",
                 ".menu-item-price-top, .menu-item-price-bottom", ".menu-item-description",
                 ".menu-section", ".menu-section-title"),
    ClassAdapter("wp_five_star_menu", ".fdm-item", ".fdm-item-title", ".fdm-item-price", ".fdm-item-content",
                 ".fdm-section", ".fdm-section-header h3, .fdm-section-header"),
    ClassAdapter("wp_motopress_menu", ".mprm-menu-item, .mprm-side", ".mprm-link, .mprm-title, h3", ".mprm-price",
                 ".mprm-excerpt, .mprm-content", ".mprm-category, .mprm-category-content",
                 ".mprm-category-title, .mprm-title"),
    ClassAdapter("wix_restaurants", "[data-hook='item.container'], [data-hook='wixrest-menus-item']",
                 "[data-hook='item.name'], [data-hook='wixrest-menus-item-title']",
                 "[data-hook='item.price'], [data-hook='wixrest-menus-item-price']",
                 "[data-hook='item.description'], [data-hook='wixrest-menus-item-description']",
                 "[data-hook='section.container'], [data-hook='wixrest-menus-section']",
                 "[data-hook='section.name'], [data-hook='wixrest-menus-section-title']"),
    ClassAdapter("duda_menu", ".menuItemBox, .menu-item-box", ".menuItemName, .menu-item-name",
                 ".menuItemPrice, .menu-item-price", ".menuItemDesc, .menu-item-desc",
                 ".menuSection, .menu-section", ".menuSectionTitle, .menu-section-title"),
    ClassAdapter("popmenu", "[class*='pm-menu-item'], [class*='MenuItem__item'], [data-cy='menu-item']",
                 "[class*='item-name'], [class*='itemName'], h3, h4", "[class*='price'], [class*='Price']",
                 "[class*='description'], [class*='Description']",
                 "[class*='menu-section'], [class*='MenuSection']", "h2, h3"),
    ClassAdapter("generic_menu_item", "[class*='menu-item'], [class*='menu_item'], [class*='menuItem'], [class*='food-item'], [class*='dish']",
                 "[class*='title'], [class*='name'], h3, h4, h5, strong", "[class*='price']",
                 "[class*='desc']", None, None),
]


def _text(node: Optional[Tag]) -> str:
    return re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip() if node else ""


def _section_map(soup: BeautifulSoup, adapter: ClassAdapter) -> dict[int, str]:
    """Map id(item node) -> innermost section title."""
    mapping: dict[int, str] = {}
    if not adapter.section or not adapter.section_title:
        return mapping
    try:
        sections = soup.select(adapter.section)
    except Exception:  # noqa: BLE001
        return mapping
    for section in sections:  # document order: inner sections overwrite outer
        title = _text(section.select_one(adapter.section_title))
        if not title or len(title) > 80 or find_prices(title):
            continue
        for node in section.select(adapter.item):
            mapping[id(node)] = title
    return mapping


def _nearest_heading(node: Tag) -> Optional[str]:
    heading = node.find_previous(["h2", "h3"])
    text = _text(heading)
    return text if text and len(text) < 60 and not find_prices(text) else None


def extract_with_adapter(soup: BeautifulSoup, adapter: ClassAdapter) -> list[RawItem]:
    items: list[RawItem] = []
    try:
        nodes = soup.select(adapter.item)
    except Exception:  # noqa: BLE001 - selector unsupported
        return items
    sections = _section_map(soup, adapter)
    for node in nodes:
        # Skip containers that hold other items (nested matches of broad selectors).
        try:
            if node.select_one(adapter.item):
                continue
        except Exception:  # noqa: BLE001
            pass
        title = _text(node.select_one(adapter.title))
        price_nodes = node.select(adapter.price)
        price_text = " ".join(_text(p) for p in price_nodes)
        if not title or not price_text:
            continue
        sizes = size_prices(price_text)
        prices = [Decimal(s["price"]) for s in sizes] or [p for p, _, _ in find_prices(price_text)]
        if not prices:
            bare = re.fullmatch(r"\$?\s?(\d{1,3})(?:\s*\+)?", price_text.strip())
            value = to_decimal(bare.group(1)) if bare else None
            prices = [value] if value else []
        if not prices:
            continue
        title_clean = re.sub(r"\s*\$?\d{1,3}(?:\.\d{2})?\s*$", "", title).strip()
        if NON_ITEM_RE.search(title_clean) or len(title_clean) > 90:
            continue
        desc = _text(node.select_one(adapter.description)) if adapter.description else ""
        items.append(
            RawItem(
                name=title_clean,
                price=min(prices),
                price_max=max(prices) if max(prices) != min(prices) else None,
                description=desc or None,
                section=sections.get(id(node)) or _nearest_heading(node),
                sizes=sizes,
                evidence=_text(node)[:500],
                method=f"adapter:{adapter.name}",
                confidence=0.9,
            )
        )
    return dedupe_items(items)


# ----------------------------------------------------------------- generic text

def html_lines(soup: BeautifulSoup) -> tuple[list[str], set[str]]:
    soup = BeautifulSoup(str(soup), "lxml")  # work on a copy
    for tag in soup(STRIP_TAGS):
        tag.decompose()
    for tag in soup.select("header, footer, [role='navigation'], .header, .footer, #header, #footer"):
        # Keep headers/footers that contain prices (some sites put the menu there).
        if not find_prices(tag.get_text(" ")):
            tag.decompose()
    headings = {_text(h) for h in soup.find_all(["h1", "h2", "h3", "h4"]) if _text(h) and len(_text(h)) < 60}
    for br in soup.find_all("br"):
        br.replace_with("\n")
    lines: list[str] = []
    body = soup.body or soup
    for text in body.get_text("\n").split("\n"):
        text = text.strip()
        if text:
            lines.append(text)
    return lines, headings


def extract_html(html: str) -> ExtractionOutcome:
    soup = soupify(html)
    notes: list[str] = []
    jsonld = extract_jsonld(soup)
    if len(jsonld) >= 3:
        return ExtractionOutcome(jsonld, "jsonld", notes)
    best: list[RawItem] = []
    best_method = ""
    for adapter in ADAPTERS:
        found = extract_with_adapter(soup, adapter)
        if len(found) > len(best):
            best, best_method = found, f"adapter:{adapter.name}"
    lines, headings = html_lines(soup)
    generic = parse_lines(lines, headings, method="html_text")
    # Prefer the structured adapter unless the generic parser finds far more.
    if best and len(best) >= 0.6 * len(generic):
        return ExtractionOutcome(best, best_method, notes)
    if generic:
        return ExtractionOutcome(generic, "html_text", notes)
    js_required = len(lines) < 25 and bool(soup.find("div", id=re.compile("root|app|__next", re.I)))
    if js_required:
        notes.append("page has little server-rendered text; likely client-rendered")
    return ExtractionOutcome(jsonld or best, "none", notes, js_required=js_required)


# ----------------------------------------------------------- link discovery

MENU_LINK_RE = re.compile(r"\b(menus?|food|eat|dinner|lunch|breakfast|brunch|our food|carta|order online|order now|"
                          r"specials?|happy hour|deals?|promotions?|student)\b", re.I)
SKIP_LINK_RE = re.compile(r"(mailto:|tel:|javascript:|#$|/cart|/account|/login|/signin|facebook\.com/sharer|"
                          r"\.(jpg|jpeg|png|gif|webp|mp4|zip)(\?|$)|/wp-json|/feed/?$|/tag/|/author/)", re.I)


@dataclass
class Link:
    url: str
    text: str
    kind: str  # "menu", "pdf", "ordering", "promo", "social", "image"


SOCIAL_HOSTS = {"instagram.com": "instagram", "facebook.com": "facebook", "tiktok.com": "tiktok",
                "twitter.com": "twitter", "x.com": "twitter"}


def discover_links(html: str, base_url: str) -> list[Link]:
    from acquisition.providers import provider_for_url

    soup = soupify(html)
    base_host = (urlsplit(base_url).hostname or "").removeprefix("www.")
    links: dict[str, Link] = {}
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].strip()
        if not href or SKIP_LINK_RE.search(href):
            continue
        url = urljoin(base_url, href).split("#")[0]
        if not url.startswith("http"):
            continue
        text = _text(anchor)[:80] or (anchor.get("aria-label") or anchor.get("title") or "")
        host = (urlsplit(url).hostname or "").removeprefix("www.")
        path = urlsplit(url).path.lower()
        kind: Optional[str] = None
        social = next((v for k, v in SOCIAL_HOSTS.items() if host == k or host.endswith("." + k)), None)
        if social:
            kind = "social"
        elif provider_for_url(url):
            kind = "ordering"
        elif path.endswith(".pdf") and (MENU_LINK_RE.search(text) or MENU_LINK_RE.search(path) or "menu" in path):
            kind = "pdf"
        elif path.endswith(".pdf"):
            kind = "pdf_other"
        elif host == base_host or host.endswith("." + base_host):
            if re.search(r"special|happy|deal|promo|student|discount", text + " " + path, re.I):
                kind = "promo"
            elif MENU_LINK_RE.search(text) or re.search(r"menu|food|eat|order", path):
                kind = "menu"
        if kind and kind != "pdf_other" and url not in links:
            links[url] = Link(url=url, text=text, kind=kind)
        elif kind == "pdf_other" and url not in links:
            links[url] = Link(url=url, text=text, kind="pdf_other")
    # Menu images: <img> whose alt/src mentions menu.
    for img in soup.find_all("img"):
        src = img.get("src") or img.get("data-src") or ""
        alt = img.get("alt") or ""
        if src and re.search(r"menu", src + " " + alt, re.I) and not re.search(
                r"\.svg(\?|$)|icon|logo|hamburger|menu-(open|close|toggle)|nav", src + " " + alt, re.I):
            url = urljoin(base_url, src)
            links.setdefault(url, Link(url=url, text=alt[:80], kind="image"))
    return list(links.values())
