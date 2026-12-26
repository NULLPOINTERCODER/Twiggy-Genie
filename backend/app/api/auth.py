from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_profile
from app.database import get_db
from app.models.user import User
from app.schemas.auth import (
    AuthTokenResponse,
    LoginRequest,
    ProfileResponse,
    ProfileUpdateRequest,
    SignupRequest,
    UserResponse,
)
from app.services.auth_service import (
    AuthError,
    login_user,
    signup_user,
    update_user_profile,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _serialize_user(user: User) -> UserResponse:
    p = require_profile(user)
    return UserResponse(
        id=str(user.id),
        email=user.email,
        is_eval=user.is_eval,
        profile=ProfileResponse(
            address=p.address,
            city=p.city,
            latitude=p.latitude,
            longitude=p.longitude,
            diet=p.diet,  # type: ignore[arg-type]
            allergens=list(p.allergens or []),
            default_budget=p.default_budget,
        ),
    )


@router.post("/signup", response_model=AuthTokenResponse, status_code=201)
async def signup(
    payload: SignupRequest,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AuthTokenResponse:
    try:
        user, token = await signup_user(
            session,
            email=payload.email,
            password=payload.password,
            city=payload.city,
            diet=payload.diet,
            allergens=payload.allergens,
            default_budget=payload.default_budget,
            address=payload.address,
            latitude=payload.latitude,
            longitude=payload.longitude,
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return AuthTokenResponse(access_token=token, user=_serialize_user(user))


@router.post("/login", response_model=AuthTokenResponse)
async def login(
    payload: LoginRequest,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> AuthTokenResponse:
    try:
        user, token = await login_user(session, payload.email, payload.password)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return AuthTokenResponse(access_token=token, user=_serialize_user(user))


@router.get("/me", response_model=UserResponse)
async def get_me(
    user: Annotated[User, Depends(get_current_user)],
) -> UserResponse:
    return _serialize_user(user)


@router.put("/profile", response_model=ProfileResponse)
async def update_profile(
    payload: ProfileUpdateRequest,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ProfileResponse:
    try:
        profile = await update_user_profile(
            session,
            user,
            address=payload.address,
            city=payload.city,
            latitude=payload.latitude,
            longitude=payload.longitude,
            diet=payload.diet,
            allergens=payload.allergens,
            default_budget=payload.default_budget,
            clear_budget=payload.clear_budget,
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return ProfileResponse(
        address=profile.address,
        city=profile.city,
        latitude=profile.latitude,
        longitude=profile.longitude,
        diet=profile.diet,  # type: ignore[arg-type]
        allergens=list(profile.allergens or []),
        default_budget=profile.default_budget,
    )
