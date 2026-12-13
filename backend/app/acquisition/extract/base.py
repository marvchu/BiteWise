"""Shared types for extractors."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional

from acquisition.extract.prices import classify_item


@dataclass
class RawItem:
    """An item as an extractor sees it, before it becomes a MenuItemRecord."""

    name: str
    price: Optional[Decimal]
    price_max: Optional[Decimal] = None
    description: Optional[str] = None
    section: Optional[str] = None
    sizes: list[dict] = field(default_factory=list)
    evidence: str = ""
    method: str = ""
    confidence: float = 0.8
    portion: Optional[str] = None
    calories: Optional[int] = None
    calories_max: Optional[int] = None

    def classify(self) -> tuple[bool, Optional[bool]]:
        return classify_item(self.name, self.section, self.price)


@dataclass
class ExtractionOutcome:
    items: list[RawItem]
    method: str
    notes: list[str] = field(default_factory=list)
    js_required: bool = False


def stable_id(*parts: str) -> str:
    return hashlib.sha1("|".join(p.strip().lower() for p in parts).encode()).hexdigest()[:16]
