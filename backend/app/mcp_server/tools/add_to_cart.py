from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.profile import UserProfile
from app.services.cart_service import CommerceError, add_item_to_cart


class CartMutationOutput(BaseModel):
    ok: bool
    cart: dict[str, Any] | None = None
    error: str | None = None
    error_code: str | None = None


async def execute_add_to_cart(
    session: AsyncSession,
    user_id: uuid.UUID,
    profile: UserProfile,
    *,
    dish_id: str,
    quantity: int = 1,
    replace_other_restaurant: bool = False,
) -> CartMutationOutput:
    try:
        cart = await add_item_to_cart(
            session,
            user_id,
            profile,
            dish_id=dish_id,
            quantity=quantity,
            replace_other_restaurant=replace_other_restaurant,
        )
        return CartMutationOutput(ok=True, cart=cart)
    except CommerceError as exc:
        return CartMutationOutput(ok=False, error=exc.message, error_code=exc.code)
