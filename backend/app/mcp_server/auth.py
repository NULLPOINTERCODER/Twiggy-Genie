from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from typing import AsyncIterator

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken, TokenVerifier

from app.database import AsyncSessionLocal
from app.models.profile import UserProfile
from app.models.user import User
from app.services.auth_service import AuthError, authenticate_bearer_token

_session_factory: async_sessionmaker[AsyncSession] = AsyncSessionLocal


def set_mcp_session_factory(factory: async_sessionmaker[AsyncSession]) -> None:
    """Allow tests to inject an isolated async session factory."""
    global _session_factory
    _session_factory = factory


def get_mcp_session_factory() -> async_sessionmaker[AsyncSession]:
    return _session_factory


@asynccontextmanager
async def mcp_db_session() -> AsyncIterator[AsyncSession]:
    async with _session_factory() as session:
        yield session


class TwiggyTokenVerifier(TokenVerifier):
    """Verifies JWT access tokens and opaque evaluation tokens against the DB."""

    async def verify_token(self, token: str) -> AccessToken | None:
        if not token:
            return None
        try:
            async with mcp_db_session() as session:
                user = await authenticate_bearer_token(session, token)
        except AuthError:
            return None
        except Exception:
            return None
        return AccessToken(
            token=token,
            client_id=str(user.id),
            scopes=["twiggy"],
            subject=str(user.id),
            claims={"user_id": str(user.id), "is_eval": user.is_eval},
        )


async def get_authenticated_user_and_profile(
    session: AsyncSession,
) -> tuple[uuid.UUID, UserProfile]:
    """Resolve authenticated user ID & profile from the current MCP request context."""
    access = get_access_token()
    if access is None or not access.subject:
        raise PermissionError("Unauthorized: missing or invalid bearer token.")
    user_id = uuid.UUID(access.subject)
    res = await session.execute(
        select(User).options(selectinload(User.profile)).where(User.id == user_id)
    )
    user = res.scalar_one_or_none()
    if user is None or user.profile is None:
        raise PermissionError("Unauthorized: user profile not found.")
    return user.id, user.profile
