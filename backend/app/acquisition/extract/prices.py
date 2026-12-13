"""Price parsing and item classification helpers shared by all extractors."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Optional

MIN_PRICE = Decimal("0.50")
MAX_PRICE = Decimal("150.00")

# "$12", "$12.50", "12.50", "12.5" (common typo on menus), "$ 9.95"
_PRICE_TOKEN = r"\$\s?\d{1,3}(?:[.,]\d{1,2})?|\d{1,3}\.\d{2}|\d{1,3}\.\d(?!\d)"
PRICE_RE = re.compile(rf"(?<![\w.$])(?:{_PRICE_TOKEN})(?![\d%])")
BARE_INT_RE = re.compile(r"^\s*\$?\s?(\d{1,3})\s*$")
# "S 8.50 / L 11.00", "Small $8 | Large $11", "Half 9 Full 15"
SIZE_PAIR_RE = re.compile(
    r"(?P<label>\b(?:sm(?:all)?|md|med(?:ium)?|lg|large|reg(?:ular)?|half|full|single|double|triple|"
    r"cup|bowl|pint|quart|\d+\s?(?:oz|pc|pcs|piece|pieces|in|inch|\"))\b\.?|\b[SML]\b)\s*[:\-]?\s*"
    r"(?P<price>\$?\s?\d{1,3}(?:\.\d{1,2})?)",
    re.I,
)


def to_decimal(token: str) -> Optional[Decimal]:
    token = token.replace("$", "").replace(" ", "").replace(",", ".")
    try:
        value = Decimal(token).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None
    if value < MIN_PRICE or value > MAX_PRICE:
        return None
    return value


def find_prices(text: str) -> list[tuple[Decimal, int, int]]:
    """Return (price, start, end) for every price-looking token."""
    found = []
    for match in PRICE_RE.finditer(text):
        token = match.group(0)
        # Reject times like "11.30" adjacent to am/pm and phone fragments.
        tail = text[match.end(): match.end() + 4].lower()
        if re.match(r"\s?(am|pm|a\.m|p\.m)", tail):
            continue
        if "$" not in token and re.match(r"\s?(mi|miles|oz|lb|g\b|%|cal|kcal)", tail):
            continue
        value = to_decimal(token)
        if value is not None:
            found.append((value, match.start(), match.end()))
    return found


def price_only(line: str) -> Optional[list[Decimal]]:
    """If the line contains nothing but one or more prices (and separators), return them."""
    stripped = line.strip()
    if not stripped:
        return None
    bare = BARE_INT_RE.match(stripped)
    if bare:
        value = to_decimal(bare.group(1))
        return [value] if value is not None else None
    prices = find_prices(stripped)
    if not prices:
        return None
    remainder = PRICE_RE.sub("", stripped)
    remainder = re.sub(r"[\s/|,\-–—+&]|and|or", "", remainder, flags=re.I)
    if remainder:
        return None
    return [p for p, _, _ in prices]


def size_prices(text: str) -> list[dict]:
    sizes = []
    for match in SIZE_PAIR_RE.finditer(text):
        value = to_decimal(match.group("price"))
        if value is not None:
            sizes.append({"label": match.group("label").strip().rstrip("."), "price": str(value)})
    return sizes if len(sizes) >= 2 else []


ADDON_SECTION_RE = re.compile(
    r"\b(add[\s-]?ons?|adds?|extras?|sides?|sauces?|dressings?|toppings?|modifiers?|substitutions?|"
    r"condiments?|enhancements?|make it a|upgrades?|build your own.*(?:add|extra))\b",
    re.I,
)
ADDON_NAME_RE = re.compile(r"^\s*(\+|add\b|extra\b|sub\b|substitute\b|side of\b|with\b)", re.I)
DRINK_RE = re.compile(
    r"\b(drinks?|beverages?|coffee|espresso|latte|cappuccino|mocha|americano|tea|teas|chai|boba|milk tea|"
    r"smoothies?|juices?|sodas?|lemonade|beer|beers|wines?|cocktails?|sake|soju|draft|bottled|"
    r"kombucha|horchata|agua fresca|frappe|refreshers?|shakes?|milkshakes?)\b",
    re.I,
)
DESSERT_RE = re.compile(r"\b(desserts?|sweets|ice cream|gelato|cookies?|pastr(y|ies)|cakes?|pies?|donuts?|macarons?|"
                        r"brownies?|churros?|mochi|cupcakes?|croissants?|muffins?|scones?)\b", re.I)
SIDE_ITEM_RE = re.compile(
    r"^\s*(side\b.*|small (fries|salad|soup)|(french |garlic |sweet potato |cajun )?fries|chips( (and|&) (salsa|guac(amole)?))?|"
    r"(steamed |white |brown |jasmine )?rice|side salad|guacamole|salsa|(garlic |plain )?naan|bread|roll|miso soup|"
    r"kimchi|edamame|(hard boiled |fried )?egg|pickles?|extra .*|sauce|dressing|dip)\s*$",
    re.I,
)
NON_ITEM_RE = re.compile(
    r"(\bdelivery fee|\bservice (fee|charge)|\btax\b|gratuity|\btips?\b|minimum|gift ?cards?|catering|"
    r"\bphone\b|\bcall us\b|copyright|©|all rights reserved|\bmon(day)?\b.*\b(am|pm)\b|\bhours?\b|"
    r"\bsuite\b|\bberkeley,? ca\b|\bopen\b.*\b(daily|am|pm)\b|\bclosed\b|\bcredit card|\bcash only\b|"
    r"\bper person\b|\bdeposit\b|\bshipping\b|\bsubtotal\b|\bcorkage\b|\bcover charge\b|\bjobs?\b|\bhiring\b)",
    re.I,
)


DRINK_SECTION_RE = re.compile(
    r"\b(red|white|ros[eé]|sparkling|bubbles|by the glass|by the bottle|bottles?|wines?|vino|spirits?|whiske?y|"
    r"bourbon|tequila|mezcal|gin|vodka|rum|amaro|amari|arak|digestifs?|aperitifs?|aperitivo|vermouth|brandy|cognac|scotch|sherry|beers?|draft|drink menu|liqueurs?|ciders?|on tap|taps?|brews?|sake|soju|cocktails?|"
    r"mocktails?|n/?a beverages?|zero proof|espresso|tea|teas|boba|milk tea|latte|smoothies?|juices?)\b", re.I)
RETAIL_RE = re.compile(r"\b(shop|products?|merch|merchandise|bundles?|gift|retail|whole bean|beans|loose leaf|"
                       r"bags?|tins?|subscriptions?|apparel|t-?shirts?|mugs?|grocery|pantry|wholesale|bottle shop)\b", re.I)
SIZE_ONLY_RE = re.compile(
    r"^\s*(reg(ular)?|sm(all)?|md|med(ium)?|lg|large|x-?large|xl|half|full|single|double|triple|whole|"
    r"half order|full order|cup|bowl|pint|quart|\d+\s?(oz|pc|pcs|piece|pieces|in|inch))\b\.?\s*(\(.*\))?\s*$",
    re.I,
)
MAX_MEAL_PRICE = Decimal("50.00")  # above this a single-person meal is implausible (trays, bottles, platters)
ADDON_SECTION_MAX_PRICE = Decimal("10.00")  # "choose a sauce" sections with $17 pastas are dishes, not add-ons

# Page-level hints from the source URL path (e.g. /catering-menu, /drink-menu, /products/...).
CATERING_URL_RE = re.compile(r"cater", re.I)
DRINK_URL_RE = re.compile(r"(drink|wine|cocktail|beverage|bar[-_]?menu|spirits|beer)", re.I)
RETAIL_URL_RE = re.compile(r"(/shop\b|/store\b|/products?/|/collections?/|supplement|merch|/gift)", re.I)


PER_WEIGHT_RE = re.compile(r"\d\s*/\s*\|?\s*(lb|lbs|pound|kg|bag)\b|\bper (lb|pound)\b|\b(house|espresso|breakfast) blend\b", re.I)


def sold_by_weight(text: str) -> bool:
    """Coffee beans, bulk tea, deli by the pound: retail, never a single meal."""
    return bool(PER_WEIGHT_RE.search(text or ""))


def url_hints(url: Optional[str]) -> dict[str, bool]:
    """Classification hints from the path of the page an item came from."""
    from urllib.parse import urlsplit

    path = urlsplit(url or "").path
    return {"catering": bool(CATERING_URL_RE.search(path)),
            "not_meal": bool(DRINK_URL_RE.search(path) or RETAIL_URL_RE.search(path))}


def classify_item(name: str, section: Optional[str], price: Optional[Decimal]) -> tuple[bool, Optional[bool]]:
    """Return (is_addon, is_meal). ``is_meal`` is None when we cannot tell."""
    section = section or ""
    is_addon = bool(ADDON_NAME_RE.search(name)) or (
        bool(ADDON_SECTION_RE.search(section)) and not DRINK_RE.search(section)
        and (price is None or price < ADDON_SECTION_MAX_PRICE))
    if is_addon:
        return True, False
    if RETAIL_RE.search(section) or RETAIL_RE.search(name):
        return False, False
    if DRINK_SECTION_RE.search(section) and not re.search(r"\b(food|plates?|bites|snacks|bowls?|sandwich|toast)\b", section, re.I):
        return False, False
    if price is not None and price > MAX_MEAL_PRICE:
        return False, False
    if DRINK_RE.search(section) or (DRINK_RE.search(name) and not re.search(r"\b(bowl|plate|sandwich|burrito|combo)\b", name, re.I)):
        return False, False
    if DESSERT_RE.search(section) or DESSERT_RE.search(name):
        return False, False
    if SIDE_ITEM_RE.search(name):
        return False, False
    if price is not None and price < Decimal("4.00"):
        return False, False
    if price is None:
        return False, None
    return False, True
