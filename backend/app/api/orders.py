from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_profile
from app.database import get_db
from app.models.user import User
from app.schemas.commerce import CancelOrderRequest, PlaceOrderRequest, PreviewOrderRequest
from app.services.cart_service import CommerceError
from app.services.order_service import (
    cancel_order,
    get_order_by_id,
    list_orders,
    place_order,
    preview_order,
)

router = APIRouter(prefix="/api/orders", tags=["orders"])


@router.post("/preview")
async def create_order_preview(
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
    payload: Annotated[PreviewOrderRequest | None, Body()] = None,
) -> dict[str, Any]:
    profile = require_profile(user)
    try:
        return await preview_order(
            session,
            user.id,
            profile,
            explicit_budget=payload.explicit_budget if payload else None,
        )
    except CommerceError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc


@router.post("", status_code=201)
async def create_order(
    payload: PlaceOrderRequest,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    profile = require_profile(user)
    try:
        return await place_order(
            session,
            user.id,
            profile,
            confirmation_id=payload.confirmation_id,
            confirm_high_value=payload.confirm_high_value,
        )
    except CommerceError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc


@router.get("")
async def get_orders(
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> list[dict[str, Any]]:
    return await list_orders(session, user.id)


@router.get("/{order_id}")
async def get_order(
    order_id: uuid.UUID,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    try:
        return await get_order_by_id(session, user.id, order_id)
    except CommerceError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc


@router.post("/{order_id}/cancel")
async def cancel_user_order(
    order_id: uuid.UUID,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
    payload: Annotated[CancelOrderRequest | None, Body()] = None,
) -> dict[str, Any]:
    try:
        return await cancel_order(
            session,
            user.id,
            order_id,
            reason=payload.reason if payload else None,
        )
    except CommerceError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
