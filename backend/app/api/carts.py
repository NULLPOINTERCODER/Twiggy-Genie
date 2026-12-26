from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_profile
from app.database import get_db
from app.models.user import User
from app.schemas.commerce import AddCartItemRequest, UpdateCartItemRequest
from app.services.cart_service import (
    CommerceError,
    add_item_to_cart,
    clear_cart,
    get_or_create_cart,
    remove_cart_item,
    serialize_cart,
    update_cart_item_quantity,
)

router = APIRouter(prefix="/api/cart", tags=["cart"])


@router.get("")
async def get_cart(
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    profile = require_profile(user)
    cart = await get_or_create_cart(session, user.id)
    await session.commit()
    return await serialize_cart(cart, profile)


@router.post("/items", status_code=201)
async def add_cart_item(
    payload: AddCartItemRequest,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    profile = require_profile(user)
    try:
        return await add_item_to_cart(
            session,
            user.id,
            profile,
            dish_id=payload.dish_id,
            quantity=payload.quantity,
            replace_other_restaurant=payload.replace_other_restaurant,
        )
    except CommerceError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}) from exc


@router.put("/items/{item_id}")
async def update_cart_item(
    item_id: uuid.UUID,
    payload: UpdateCartItemRequest,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    profile = require_profile(user)
    try:
        return await update_cart_item_quantity(
            session, user.id, profile, item_id, payload.quantity
        )
    except CommerceError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}) from exc


@router.delete("/items/{item_id}")
async def delete_cart_item(
    item_id: uuid.UUID,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    profile = require_profile(user)
    try:
        return await remove_cart_item(session, user.id, profile, item_id)
    except CommerceError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}) from exc


@router.delete("")
async def delete_cart(
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    profile = require_profile(user)
    return await clear_cart(session, user.id, profile)
