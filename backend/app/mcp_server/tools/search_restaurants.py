from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.profile import UserProfile
from app.services.restaurant_service import search_restaurants_and_dishes


class SearchRestaurantsOutput(BaseModel):
    city: str
    total: int
    limit: int
    offset: int
    restaurants: list[dict[str, Any]]
    applied_filters: dict[str, Any] = Field(default_factory=dict)
    message: str | None = None
    missing_dishes: list[str] | None = None


async def execute_search_restaurants(
    session: AsyncSession,
    profile: UserProfile,
    *,
    city: str | None = None,
    query: str | None = None,
    cuisine: str | None = None,
    diet: str | None = None,
    min_rating: float | None = None,
    max_price: int | None = None,
    max_total_budget: int | None = None,
    max_eta_minutes: int | None = None,
    min_spice_level: int | None = None,
    max_spice_level: int | None = None,
    exclude_allergens: list[str] | None = None,
    limit: int = 10,
    offset: int = 0,
) -> SearchRestaurantsOutput:
    """Shared implementation for search_restaurants (MCP + Genie agent)."""
    eff_budget = max_total_budget
    data = await search_restaurants_and_dishes(
        session,
        profile,
        city=city,
        query=query,
        cuisine=cuisine,
        diet=diet,
        min_rating=min_rating,
        max_price=max_price,
        max_total_budget=eff_budget,
        max_eta_minutes=max_eta_minutes,
        min_spice_level=min_spice_level,
        max_spice_level=max_spice_level,
        extra_allergens=exclude_allergens,
        include_closed=False,
        sanitize_descriptions=True,  # Strip prompt injections before returning to AI
        limit=max(1, min(limit, 50)),
        offset=max(0, offset),
    )
    return SearchRestaurantsOutput(**data)
