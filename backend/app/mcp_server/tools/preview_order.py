from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.profile import UserProfile
from app.services.cart_service import CommerceError
from app.services.order_service import preview_order


class PreviewOrderOutput(BaseModel):
    ok: bool
    preview: dict[str, Any] | None = None
    error: str | None = None
    error_code: str | None = None


async def execute_preview_order(
    session: AsyncSession,
    user_id: uuid.UUID,
    profile: UserProfile,
    *,
    explicit_budget: int | None = None,
) -> PreviewOrderOutput:
    try:
        data = await preview_order(session, user_id, profile, explicit_budget=explicit_budget)
        return PreviewOrderOutput(ok=True, preview=data)
    except CommerceError as exc:
        return PreviewOrderOutput(ok=False, error=exc.message, error_code=exc.code)
