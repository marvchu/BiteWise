"""
Core menu-item business logic: value-metric calculation, filtering,
and sorting.
"""

from typing import Optional

from models.menu_item import MenuItem as MenuItemModel
from models.restaurant import Restaurant
from schemas.locations import LocationSummary
from schemas.menu_items import MenuItem, MenuItemWithMetrics
from services.catalog import prices
from services.distance import nearest_location
from services.filters import filter_items, recommended
from sqlalchemy.orm import Session, joinedload

VALID_SORT_KEYS = {"calories_per_dollar", "price", "distance_miles"}


def model_to_schema(item: MenuItemModel, coordinates=None) -> MenuItem:
    location, distance = nearest_location(item.restaurant.locations, coordinates)
    return MenuItem(
        id=item.id,
        restaurant_id=item.restaurant_id,
        restaurant_name=item.restaurant.name,
        name=item.name,
        price=float(item.price),
        price_max=float(item.price_max) if item.price_max is not None else None,
        category=item.category,
        calories=item.calories,
        calories_max=item.calories_max,
        distance_miles=distance,
        location=LocationSummary(
            id=location.id,
            address=location.address,
            latitude=float(location.latitude),
            longitude=float(location.longitude),
        )
        if location
        else None,
    )


def compute_metrics(item: MenuItem) -> MenuItemWithMetrics:
    """Attach calories-per-dollar to a menu item."""
    calories_per_dollar = None

    if item.price > 0:
        if item.calories is not None:
            calories_per_dollar = round(item.calories / item.price, 2)

    return MenuItemWithMetrics(
        **item.model_dump(),
        calories_per_dollar=calories_per_dollar,
    )


def list_menu_items(
    db: Session,
    max_price: Optional[float] = None,
    min_calories: Optional[float] = None,
    max_calories: Optional[float] = None,
    sort: Optional[str] = None,
    coordinates: tuple[float, float] | None = None,
    filters=None,
) -> list[MenuItemWithMetrics]:
    """Fetch menu items from the database, then enrich and sort them."""
    if db.info.get("legacy_test_fixtures"):
        items = _fixtures(db, max_price, min_calories, max_calories, coordinates)
    else:
        items = [
            compute_metrics(item)
            for item in prices(db, coordinates)
            if (max_price is None or item.price <= max_price)
            and (
                min_calories is None
                or item.calories is not None
                and item.calories >= min_calories
            )
            and (
                max_calories is None
                or item.calories is not None
                and item.calories <= max_calories
            )
            and item.kind != "addon"
        ]
    return sort_items(filter_items(db, items, filters, coordinates), sort, coordinates)


def _fixtures(db, max_price, min_calories, max_calories, coordinates):
    query = db.query(MenuItemModel).options(
        joinedload(MenuItemModel.restaurant).selectinload(Restaurant.locations)
    )

    if max_price is not None:
        query = query.filter(MenuItemModel.price <= max_price)

    if min_calories is not None:
        query = query.filter(MenuItemModel.calories.is_not(None))
        query = query.filter(MenuItemModel.calories >= min_calories)

    if max_calories is not None:
        query = query.filter(MenuItemModel.calories.is_not(None))
        query = query.filter(MenuItemModel.calories <= max_calories)

    items = [
        compute_metrics(model_to_schema(item, coordinates)) for item in query.all()
    ]

    return items


def sort_items(items, sort, coordinates):
    if sort == "recommended":
        return sorted(items, key=recommended)
    if sort is not None:
        if sort not in VALID_SORT_KEYS:
            raise ValueError(
                f"Invalid sort key: {sort}. Must be one of {VALID_SORT_KEYS}"
            )

        if sort == "distance_miles" and coordinates is None:
            raise ValueError("Location is required to sort by distance")
        ascending = sort in {"price", "distance_miles"}
        missing_last = lambda i: getattr(i, sort) is None  # noqa: E731

        if ascending:
            items.sort(
                key=lambda i: (missing_last(i), getattr(i, sort) or 0, i.price, i.id)
            )
        else:
            items.sort(key=lambda i: (missing_last(i), -(getattr(i, sort) or 0)))

    return items


def get_menu_item(
    db: Session, menu_item_id: int, coordinates=None
) -> Optional[MenuItemWithMetrics]:
    if not db.info.get("legacy_test_fixtures"):
        meal = next(prices(db, coordinates, menu_item_id), None)
        return compute_metrics(meal) if meal else None
    item = (
        db.query(MenuItemModel)
        .options(joinedload(MenuItemModel.restaurant))
        .filter(MenuItemModel.id == menu_item_id)
        .one_or_none()
    )
    return compute_metrics(model_to_schema(item, coordinates)) if item else None
