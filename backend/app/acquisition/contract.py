"""Versioned data contract for acquisition output.

Every record produced by the acquisition pipeline is one of these models. They
are serialized to JSON files under ``backend/data/acquisition/`` and are the
only interface between acquisition and the database/verification workstream.
See ``docs/data-acquisition/INGESTION_CONTRACT.md``.

Rules encoded here:
- Missing values are ``None``; never zero or an empty string.
- Prices are ``Decimal`` strings with two places; a price is never estimated.
- Every menu item and offer carries a source URL and a verbatim evidence snippet.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator

CONTRACT_VERSION = "1.0"


class DataOrigin(str, Enum):
    """Distinguishes real imported data from fixtures."""

    IMPORTED = "imported"  # fetched from a real public source
    MANUAL = "manual"  # registered by a human with a cited source
    FIXTURE = "fixture"  # test/dev data; must never be loaded into production


class SourceType(str, Enum):
    DISCOVERY_DIRECTORY = "discovery_directory"  # e.g. OpenStreetMap; no prices
    OFFICIAL_WEBSITE = "official_website"
    HTML_MENU = "html_menu"
    PDF_MENU = "pdf_menu"
    IMAGE_MENU = "image_menu"
    ORDERING_PAGE = "ordering_page"
    PROMOTION_PAGE = "promotion_page"
    SOCIAL_MEDIA = "social_media"
    EVENT_CALENDAR = "event_calendar"
    OTHER = "other"


class Reliability(str, Enum):
    OFFICIAL = "official"  # operated by the restaurant itself
    OFFICIAL_PLATFORM = "official_platform"  # restaurant's account on an ordering platform
    THIRD_PARTY = "third_party"  # directory / aggregator
    COMMUNITY = "community"  # crowd-sourced (e.g. OSM)
    UNKNOWN = "unknown"


class AutomationPolicy(str, Enum):
    ALLOWED = "allowed"  # robots.txt allows and no known ToS prohibition
    DISALLOWED_ROBOTS = "disallowed_robots"
    DISALLOWED_TERMS = "disallowed_terms"  # ToS forbids automated access
    REQUIRES_AUTH = "requires_auth"
    MANUAL_ONLY = "manual_only"
    UNKNOWN = "unknown"


class ExtractionStatus(str, Enum):
    NEVER_ATTEMPTED = "never_attempted"
    SUCCESS = "success"
    PARTIAL = "partial"  # some items extracted, some rows dropped
    NO_MENU_FOUND = "no_menu_found"
    NO_PRICES = "no_prices"  # menu found but it has no prices
    BLOCKED = "blocked"  # robots/ToS/auth; not attempted
    JS_REQUIRED = "js_required"  # content rendered client-side only
    FETCH_ERROR = "fetch_error"
    PARSE_ERROR = "parse_error"


class OperatingStatus(str, Enum):
    OPEN = "open"
    TEMPORARILY_CLOSED = "temporarily_closed"
    PERMANENTLY_CLOSED = "permanently_closed"
    UNKNOWN = "unknown"


class Provenance(BaseModel):
    source: str  # short id, e.g. "osm", "website"
    source_url: Optional[str] = None
    retrieved_at: datetime
    license: Optional[str] = None
    note: Optional[str] = None


class RestaurantRecord(BaseModel):
    """A physical food establishment. ``id`` is a stable slug."""

    id: str
    name: str
    category: str  # restaurant, cafe, fast_food, bakery, grocery, food_truck, food_court, campus_dining, ...
    cuisine: list[str] = Field(default_factory=list)
    address: Optional[str] = None
    latitude: Optional[Decimal] = None
    longitude: Optional[Decimal] = None
    neighborhood: Optional[str] = None
    walk_minutes_from_campus: Optional[int] = None
    website_url: Optional[str] = None
    phone: Optional[str] = None
    opening_hours: Optional[str] = None  # OSM opening_hours syntax, verbatim
    ordering_url: Optional[str] = None
    menu_url: Optional[str] = None
    social: dict[str, str] = Field(default_factory=dict)
    brand: Optional[str] = None
    operating_status: OperatingStatus = OperatingStatus.UNKNOWN
    external_ids: dict[str, str] = Field(default_factory=dict)  # e.g. {"osm": "node/123"}
    provenance: list[Provenance] = Field(default_factory=list)
    last_verified_at: Optional[datetime] = None
    origin: DataOrigin = DataOrigin.IMPORTED


class SourceRecord(BaseModel):
    """One known URL for a restaurant and how to (re)visit it."""

    id: str  # stable hash of restaurant_id + url
    restaurant_id: Optional[str] = None  # None for non-restaurant sources (event calendars)
    url: str
    source_type: SourceType
    provider: Optional[str] = None  # squarespace, toast, square_online, wordpress, ...
    extraction_method: Optional[str] = None  # adapter name
    reliability: Reliability = Reliability.UNKNOWN
    automation: AutomationPolicy = AutomationPolicy.UNKNOWN
    restrictions: Optional[str] = None
    provides_prices: Optional[bool] = None
    last_attempted_at: Optional[datetime] = None
    last_success_at: Optional[datetime] = None
    status: ExtractionStatus = ExtractionStatus.NEVER_ATTEMPTED
    content_hash: Optional[str] = None
    etag: Optional[str] = None
    last_modified: Optional[str] = None
    refresh_interval_days: int = 30
    item_count: Optional[int] = None
    limitations: Optional[str] = None
    discovered_from: Optional[str] = None


class MenuItemRecord(BaseModel):
    id: str  # stable hash of restaurant_id + normalized name + size label
    restaurant_id: str
    name: str
    description: Optional[str] = None
    category: Optional[str] = None  # section heading from the menu, verbatim-ish
    price: Optional[Decimal] = None  # base price; None when not listed
    price_max: Optional[Decimal] = None  # upper bound when a range or multiple sizes
    currency: str = "USD"
    sizes: list[dict] = Field(default_factory=list)  # [{"label": "Large", "price": "12.00"}]
    portion: Optional[str] = None  # "Serves 1", "6 pcs", "12 oz" as printed
    calories: Optional[int] = None  # only when printed next to the item; never estimated
    calories_max: Optional[int] = None
    is_catering: bool = False  # party trays / "serves 10"; excluded from meal counts
    is_addon: bool = False  # sides/sauces/toppings/modifiers, never a meal
    is_meal: Optional[bool] = None  # heuristic: substantial food (not drink/side/addon)
    availability: Optional[str] = None  # e.g. "Lunch, Mon-Fri 11-3" when stated
    source_id: str
    source_url: str
    evidence: str  # verbatim text the price came from
    extraction_method: str
    extracted_at: datetime
    confidence: float = 1.0
    origin: DataOrigin = DataOrigin.IMPORTED

    @field_validator("price", "price_max")
    @classmethod
    def _positive(cls, value: Optional[Decimal]) -> Optional[Decimal]:
        if value is not None and value <= 0:
            raise ValueError("price must be positive or None")
        return value


class OfferType(str, Enum):
    STUDENT_DISCOUNT = "student_discount"
    HAPPY_HOUR = "happy_hour"
    LUNCH_SPECIAL = "lunch_special"
    DAILY_SPECIAL = "daily_special"
    BOGO = "bogo"
    COMBO = "combo"
    PERCENT_OFF = "percent_off"
    FIXED_PRICE = "fixed_price"
    LOYALTY = "loyalty"
    LATE_NIGHT = "late_night"
    COUPON = "coupon"
    OTHER = "other"


class OfferStatus(str, Enum):
    ACTIVE = "active"  # validity explicitly established
    UNVERIFIED = "unverified"  # observed, but no validity window stated
    EXPIRED = "expired"
    UPCOMING = "upcoming"


class OfferRecord(BaseModel):
    id: str
    restaurant_id: str
    offer_type: OfferType
    title: str
    description: Optional[str] = None
    promo_price: Optional[Decimal] = None
    original_price: Optional[Decimal] = None
    discount_percent: Optional[Decimal] = None
    discount_amount: Optional[Decimal] = None
    required_purchase: Optional[str] = None
    days: list[str] = Field(default_factory=list)  # ["Mon", ...]
    start_time: Optional[str] = None  # "15:00"
    end_time: Optional[str] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    eligibility: Optional[str] = None
    requires_student_id: Optional[bool] = None
    requires_coupon: Optional[bool] = None
    dine_in_only: Optional[bool] = None
    applies_to_food: Optional[bool] = None  # False for drink-only happy hours
    source_id: Optional[str] = None
    source_url: str
    evidence: str
    observed_at: datetime
    status: OfferStatus = OfferStatus.UNVERIFIED
    reverify_after_days: int = 14
    extraction_method: str
    origin: DataOrigin = DataOrigin.IMPORTED


class FoodCertainty(str, Enum):
    GUARANTEED = "guaranteed"  # explicitly states food will be provided
    LIMITED = "limited"  # while supplies last / first come first served
    MENTIONED = "mentioned"  # food word present but not clearly provided
    NONE = "none"


class FreeFoodEventRecord(BaseModel):
    id: str
    title: str
    host_name: Optional[str] = None
    starts_at: datetime
    ends_at: Optional[datetime] = None
    location_name: Optional[str] = None
    food_description: Optional[str] = None
    food_certainty: FoodCertainty
    audience: Optional[str] = None  # "public", "members", "students", ...
    eligibility: Optional[str] = None
    rsvp_required: Optional[bool] = None
    registration_url: Optional[str] = None
    recurring: Optional[str] = None
    source_url: str
    source_name: str
    evidence: str
    verified_at: datetime
    origin: DataOrigin = DataOrigin.IMPORTED
