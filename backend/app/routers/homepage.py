from typing import Literal

from db.session import get_db
from fastapi import APIRouter, Depends, HTTPException, Query
from routers.location_params import user_coordinates
from schemas.homepage import HomepageResponse
from services import menu_items as menu_items_service
from services.catalog import notices
from services.filters import Filters
from sqlalchemy.orm import Session

router = APIRouter(tags=["homepage"])

SECTION_LIMIT = 5


@router.get("/homepage", response_model=HomepageResponse)
def get_homepage(
    max_price: float | None = Query(default=None, ge=0),
    sort: Literal["price", "distance_miles", "recommended"] = "price",
    coordinates: tuple[float, float] | None = Depends(user_coordinates),
    filters: Filters = Depends(),
    db: Session = Depends(get_db),
):
    if sort == "distance_miles" and coordinates is None:
        raise HTTPException(
            status_code=422, detail="Location is required to sort by distance"
        )
    items = menu_items_service.list_menu_items(
        db, sort=sort, coordinates=coordinates, filters=filters
    )
    meals_under_budget = [
        m for m in items if max_price is None or m.price <= max_price
    ][:SECTION_LIMIT]
    featured_candidates = meals_under_budget or sorted(items, key=lambda m: m.price)[:1]
    deals, events = notices(db, today=True)
    return HomepageResponse(
        featured=featured_candidates[0] if featured_candidates else None,
        meals_under_budget=meals_under_budget,
        active_deals=deals,
        free_food_today=events,
        best_calories_per_dollar=sorted(
            (m for m in items if m.calories_per_dollar is not None),
            key=lambda m: -m.calories_per_dollar,
        )[:SECTION_LIMIT],
    )


@router.get("/deals")
def deals(kind: str | None = None, db: Session = Depends(get_db)):
    return [d for d in notices(db)[0] if not kind or d["deal_type"] == kind]


@router.get("/free-food")
def events(today: bool = False, db: Session = Depends(get_db)):
    return notices(db, today=today)[1]
