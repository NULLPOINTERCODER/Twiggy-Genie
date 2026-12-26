from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.schemas.auth import EvalTokenRequest, EvalTokenResponse
from app.services.auth_service import AuthError, create_eval_user_and_token

router = APIRouter(prefix="/api/eval", tags=["evaluation"])


@router.post("/token", response_model=EvalTokenResponse)
async def create_eval_token(
    payload: EvalTokenRequest,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> EvalTokenResponse:
    """Exact company evaluation token contract.

    Creates a fresh user and profile with the exact supplied diet, allergens,
    city, and budget, and returns strictly {"token": "..."}.
    """
    try:
        _, raw_token = await create_eval_user_and_token(
            session,
            diet=payload.diet,
            allergens=payload.allergens,
            city=payload.city,
            budget=payload.budget,
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return EvalTokenResponse(token=raw_token)
