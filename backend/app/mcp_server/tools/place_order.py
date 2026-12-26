from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.profile import UserProfile
from app.services.cart_service import CommerceError
from app.services.order_service import place_order


class PlaceOrderOutput(BaseModel):
    ok: bool
    order: dict[str, Any] | None = None
    error: str | None = None
    error_code: str | None = None


async def execute_place_order(
    session: AsyncSession,
    user_id: uuid.UUID,
    profile: UserProfile,
    *,
    confirmation_id: str,
    confirm_high_value: bool = False,
) -> PlaceOrderOutput:
    try:
        order = await place_order(
            session,
            user_id,
            profile,
            confirmation_id=confirmation_id,
            confirm_high_value=confirm_high_value,
        )
        return PlaceOrderOutput(ok=True, order=order)
    except CommerceError as exc:
        return PlaceOrderOutput(ok=False, error=exc.message, error_code=exc.code)
