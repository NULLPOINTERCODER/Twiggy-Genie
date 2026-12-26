from __future__ import annotations

import ssl
from collections.abc import AsyncGenerator
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from app.config import get_settings


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


def normalize_async_database_url(raw_url: str) -> tuple[str, dict[str, Any]]:
    """Convert standard postgres URLs to asyncpg dialect and extract SSL connect_args."""
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://") and "+asyncpg" not in url and "+psycopg" not in url:
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]

    connect_args: dict[str, Any] = {}
    if url.startswith("postgresql+asyncpg://"):
        parts = urlsplit(url)
        query = parse_qs(parts.query)
        ssl_mode = query.pop("sslmode", [None])[0]
        query.pop("channel_binding", None)
        query.pop("ssl", None)
        if ssl_mode and ssl_mode.lower() in {"require", "verify-ca", "verify-full"}:
            ctx = ssl.create_default_context()
            connect_args["ssl"] = ctx
        # Neon PgBouncer transaction pooler compatibility
        connect_args["statement_cache_size"] = 0
        url = urlunsplit(
            (parts.scheme, parts.netloc, parts.path, urlencode(query, doseq=True), parts.fragment)
        )
    return url, connect_args


def _build_engine(raw_url: str) -> AsyncEngine:
    url, connect_args = normalize_async_database_url(raw_url)
    kwargs: dict[str, Any] = {"echo": False, "future": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        kwargs["connect_args"] = connect_args
        kwargs["pool_pre_ping"] = True
        kwargs["pool_recycle"] = 300
        # Serverless Postgres (Neon) scales well with small pool or NullPool on short CLI runs
        kwargs["pool_size"] = 5
        kwargs["max_overflow"] = 10

    eng = create_async_engine(url, **kwargs)
    if url.startswith("sqlite"):

        @event.listens_for(eng.sync_engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, connection_record):  # noqa: ANN001
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return eng


def build_cli_engine(raw_url: str) -> AsyncEngine:
    """Engine using NullPool for scripts and migrations."""
    url, connect_args = normalize_async_database_url(raw_url)
    if url.startswith("sqlite"):
        return create_async_engine(url, connect_args={"check_same_thread": False}, poolclass=NullPool)
    return create_async_engine(url, connect_args=connect_args, poolclass=NullPool)


settings = get_settings()
engine: AsyncEngine = _build_engine(settings.database_url)
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session
