from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.cart_service import CommerceError
from app.services.order_service import get_order_by_id


class TrackOrderOutput(BaseModel):
    ok: bool
    order: dict[str, Any] | None = None
    error: str | None = None
    error_code: str | None = None


async def execute_track_order(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    order_id: str,
) -> TrackOrderOutput:
    try:
        oid = uuid.UUID(order_id.strip())
    except ValueError:
        return TrackOrderOutput(ok=False, error=f"Invalid order_id '{order_id}'.", error_code="invalid_order_id")
    try:
        order = await get_order_by_id(session, user_id, oid)
        return TrackOrderOutput(ok=True, order=order)
    except CommerceError as exc:
        return TrackOrderOutput(ok=False, error=exc.message, error_code=exc.code)
