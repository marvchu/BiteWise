"""Re-apply the current item guards to stored records without re-fetching anything.

Extraction rules improve over time. This brings already stored items up to date: it
drops names that can never be items and strips a leading price from a name. It also
reclassifies add-on/meal flags and handles nutrition-panel pages. It only removes or
narrows data; it never adds values.
"""

from __future__ import annotations

from collections import Counter, defaultdict

from acquisition.contract import MenuItemRecord
from acquisition.extract.base import stable_id
from acquisition.extract.prices import classify_item, sold_by_weight, url_hints
from acquisition.extract.text_menu import LEADING_PRICE_RE, NUTRIENT_NAME_RE, junk_name


def revalidate_items(items: list[MenuItemRecord]) -> tuple[list[MenuItemRecord], Counter]:
    dropped: Counter = Counter()
    by_source: dict[str, list[MenuItemRecord]] = defaultdict(list)
    for item in items:
        by_source[item.source_id].append(item)
    nutrition_sources = {sid for sid, group in by_source.items()
                         if sum(1 for i in group if NUTRIENT_NAME_RE.search(i.name)) >= 3}

    kept: dict[str, MenuItemRecord] = {}
    for item in items:
        if item.source_id in nutrition_sources and "$" not in item.evidence and item.extraction_method != "jsonld":
            dropped["bare number on a nutrition-facts page"] += 1
            continue
        name = item.name
        if name.lstrip().startswith("$"):
            stripped = LEADING_PRICE_RE.sub("", name).strip(" -–—:|•*")
            if stripped and stripped != name:
                name = stripped
        if not name or junk_name(name):
            dropped["name is not a menu item"] += 1
            continue
        update = {}
        if name != item.name:
            update.update(name=name, id=stable_id(item.restaurant_id, name, item.category or "", str(item.price)))
            dropped["renamed: leading price stripped (kept)"] += 1
        is_addon, is_meal = classify_item(name, item.category, item.price)
        hints = url_hints(item.source_url)
        catering = item.is_catering or hints["catering"]
        if catering or hints["not_meal"] or sold_by_weight(f"{name} {item.evidence}"):
            is_meal = False
        if (is_addon, is_meal, catering) != (item.is_addon, item.is_meal, item.is_catering):
            update.update(is_addon=is_addon, is_meal=is_meal, is_catering=catering)
        new = item.model_copy(update=update) if update else item
        if new.id in kept:
            dropped["duplicate after rename"] += 1
            continue
        kept[new.id] = new
    return list(kept.values()), dropped
