from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_profile
from app.database import get_db
from app.models.user import User
from app.services.restaurant_service import (
    get_restaurant_detail,
    get_restaurant_menu,
    search_restaurants_and_dishes,
)

router = APIRouter(prefix="/api/restaurants", tags=["restaurants"])


@router.get("")
async def list_restaurants(
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
    city: str | None = Query(default=None),
    query: str | None = Query(default=None),
    cuisine: str | None = Query(default=None),
    diet: str | None = Query(default=None),
    veg_type: str | None = Query(default=None),
    jain_friendly: bool | None = Query(default=None),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_price: int | None = Query(default=None, gt=0),
    max_total_budget: int | None = Query(default=None, gt=0),
    max_eta_minutes: int | None = Query(default=None, gt=0),
    min_spice_level: int | None = Query(default=None, ge=0, le=5),
    max_spice_level: int | None = Query(default=None, ge=0, le=5),
    exclude_allergens: str | None = Query(
        default=None, description="Comma-separated allergens to exclude in addition to profile"
    ),
    include_closed: bool = Query(default=False),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    profile = require_profile(user)
    extra = (
        [a.strip() for a in exclude_allergens.split(",") if a.strip()]
        if exclude_allergens
        else None
    )
    return await search_restaurants_and_dishes(
        session,
        profile,
        city=city,
        query=query,
        cuisine=cuisine,
        diet=diet,
        veg_type=veg_type,
        jain_friendly=jain_friendly,
        min_rating=min_rating,
        max_price=max_price,
        max_total_budget=max_total_budget,
        max_eta_minutes=max_eta_minutes,
        min_spice_level=min_spice_level,
        max_spice_level=max_spice_level,
        extra_allergens=extra,
        include_closed=include_closed,
        limit=limit,
        offset=offset,
    )


@router.get("/{restaurant_id}")
async def get_restaurant(
    restaurant_id: str,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    profile = require_profile(user)
    detail = await get_restaurant_detail(session, restaurant_id, profile)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Restaurant '{restaurant_id}' not found.")
    return detail


@router.get("/{restaurant_id}/menu")
async def get_menu(
    restaurant_id: str,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
    filter_for_profile: bool = Query(default=False),
) -> dict[str, Any]:
    profile = require_profile(user)
    menu = await get_restaurant_menu(
        session,
        restaurant_id,
        profile,
        filter_for_profile=filter_for_profile,
    )
    if menu is None:
        raise HTTPException(status_code=404, detail=f"Restaurant '{restaurant_id}' not found.")
    return menu
