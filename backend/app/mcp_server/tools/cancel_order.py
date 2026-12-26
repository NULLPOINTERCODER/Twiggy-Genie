from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.cart_service import CommerceError
from app.services.order_service import cancel_order


class CancelOrderOutput(BaseModel):
    ok: bool
    order: dict[str, Any] | None = None
    error: str | None = None
    error_code: str | None = None


async def execute_cancel_order(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    order_id: str,
    reason: str | None = None,
) -> CancelOrderOutput:
    try:
        oid = uuid.UUID(order_id.strip())
    except ValueError:
        return CancelOrderOutput(ok=False, error=f"Invalid order_id '{order_id}'.", error_code="invalid_order_id")
    try:
        order = await cancel_order(session, user_id, oid, reason=reason)
        return CancelOrderOutput(ok=True, order=order)
    except CommerceError as exc:
        return CancelOrderOutput(ok=False, error=exc.message, error_code=exc.code)
