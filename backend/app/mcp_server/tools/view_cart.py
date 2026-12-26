from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.profile import UserProfile
from app.services.cart_service import get_or_create_cart, serialize_cart


class ViewCartOutput(BaseModel):
    cart_id: str
    version: int
    restaurant: dict[str, Any] | None = None
    items: list[dict[str, Any]]
    item_count: int
    subtotal: int
    delivery_fee: int
    total: int
    eta_minutes: int | None = None
    distance_km: float | None = None
    eta_location_source: str | None = None
    is_valid: bool
    validation_issues: list[str]


async def execute_view_cart(
    session: AsyncSession,
    user_id: uuid.UUID,
    profile: UserProfile,
) -> ViewCartOutput:
    cart = await get_or_create_cart(session, user_id)
    await session.commit()
    data = await serialize_cart(cart, profile)
    return ViewCartOutput(**data)
