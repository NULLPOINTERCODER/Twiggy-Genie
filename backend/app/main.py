from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api import auth, carts, chat, conversations, eval as eval_api, orders, restaurants, voice
from app.config import get_settings
from app.database import AsyncSessionLocal, engine
from app.mcp_server.server import create_mcp_asgi_app, mcp_server
from app.services.search_cache import search_cache
from app.simulator.worker import run_simulator_loop

settings = get_settings()
mcp_asgi_app = create_mcp_asgi_app()


@asynccontextmanager
async def lifespan(app: FastAPI):
    stop_event = asyncio.Event()
    sim_task: asyncio.Task | None = None
    async with mcp_server.session_manager.run():
        if settings.order_simulator_enabled:
            sim_task = asyncio.create_task(run_simulator_loop(AsyncSessionLocal, stop_event))
        try:
            yield
        finally:
            stop_event.set()
            if sim_task is not None:
                sim_task.cancel()
                try:
                    await sim_task
                except (asyncio.CancelledError, Exception):
                    pass
    await engine.dispose()


app = FastAPI(
    title="Twiggy Genie API",
    version="1.0.0",
    description=(
        "AI Food Ordering Platform over MCP — Twiggy Commerce REST API, "
        "Remote Streamable HTTP MCP Server (/mcp), and Groq-powered Genie Agent."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "Mcp-Session-Id"],
    expose_headers=["Mcp-Session-Id"],
)


@app.middleware("http")
async def normalize_mcp_trailing_slash(request: Request, call_next):
    # Prevent Starlette 307 redirects on POST /mcp which can drop Authorization headers in clients.
    if request.scope.get("path") == "/mcp":
        request.scope["path"] = "/mcp/"
    return await call_next(request)


@app.get("/health")
async def health() -> JSONResponse:
    db_ok = False
    error_detail: str | None = None
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
            db_ok = True
    except Exception as exc:
        error_detail = str(exc)

    payload: dict[str, Any] = {
        "status": "ok" if db_ok else "degraded",
        "database": "connected" if db_ok else "error",
        "mcp_endpoint": "/mcp",
        "groq_configured": bool(settings.groq_api_key),
        "groq_model": settings.groq_model,
        "environment": settings.environment,
        "search_cache": search_cache.stats(),
    }
    if error_detail and settings.environment != "production":
        payload["error"] = error_detail
    return JSONResponse(status_code=200 if db_ok else 503, content=payload)


# REST API routers
app.include_router(auth.router)
app.include_router(eval_api.router)
app.include_router(restaurants.router)
app.include_router(carts.router)
app.include_router(orders.router)
app.include_router(chat.router)
app.include_router(conversations.router)
app.include_router(voice.router)

# Remote Streamable HTTP MCP Server mounted at /mcp
app.mount("/mcp", mcp_asgi_app)
