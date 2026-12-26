from __future__ import annotations

from typing import Any

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.profile import UserProfile
from app.services.restaurant_service import get_restaurant_menu


class GetMenuOutput(BaseModel):
    ok: bool
    restaurant: dict[str, Any] | None = None
    dishes: list[dict[str, Any]] = []
    dish_count: int = 0
    error: str | None = None


async def execute_get_menu(
    session: AsyncSession,
    profile: UserProfile,
    *,
    restaurant_id: str,
    filter_for_profile: bool = False,
) -> GetMenuOutput:
    data = await get_restaurant_menu(
        session,
        restaurant_id,
        profile,
        filter_for_profile=filter_for_profile,
        sanitize_descriptions=True,
    )
    if data is None:
        return GetMenuOutput(ok=False, error=f"Restaurant '{restaurant_id}' not found.")
    return GetMenuOutput(ok=True, **data)
