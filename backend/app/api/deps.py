from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.profile import UserProfile
from app.models.user import User
from app.services.auth_service import AuthError, authenticate_bearer_token

_bearer = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=401,
            detail="Authorization Bearer token required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        return await authenticate_bearer_token(session, credentials.credentials)
    except AuthError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.message,
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


async def get_optional_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> User | None:
    if credentials is None or not credentials.credentials:
        return None
    try:
        return await authenticate_bearer_token(session, credentials.credentials)
    except AuthError:
        return None


def require_profile(user: User) -> UserProfile:
    if user.profile is None:
        raise HTTPException(status_code=400, detail="User profile is missing.")
    return user.profile
