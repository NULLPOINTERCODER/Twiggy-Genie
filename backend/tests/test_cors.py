from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.config import Settings, get_settings


def test_cors_origin_list_normalizes_trailing_slashes_and_blocks_wildcard() -> None:
    cfg = Settings(
        frontend_url="https://example-frontend.vercel.app/  ",
        cors_origins="https://example-frontend.vercel.app/, *, http://localhost:5173/ , http://localhost:5173",
    )
    assert cfg.cors_origin_list == [
        "https://example-frontend.vercel.app",
        "http://localhost:5173",
    ]
    assert "*" not in cfg.cors_origin_list


@pytest.mark.asyncio
async def test_cors_preflight_login_and_actual_login(client: AsyncClient) -> None:
    settings = get_settings()
    allowed_origin = settings.cors_origin_list[0]

    # 1. OPTIONS preflight for /api/auth/login with Authorization, Content-Type, Accept
    preflight = await client.options(
        "/api/auth/login",
        headers={
            "Origin": allowed_origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Authorization, Content-Type, Accept",
        },
    )
    assert preflight.status_code == 200, preflight.text
    assert preflight.headers.get("access-control-allow-origin") == allowed_origin
    assert preflight.headers.get("access-control-allow-credentials") == "true"

    allowed_headers = {
        h.strip().lower()
        for h in (preflight.headers.get("access-control-allow-headers") or "").split(",")
        if h.strip()
    }
    assert {"authorization", "content-type", "accept"}.issubset(allowed_headers)

    allowed_methods = {
        m.strip().upper()
        for m in (preflight.headers.get("access-control-allow-methods") or "").split(",")
        if m.strip()
    }
    assert {"GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}.issubset(allowed_methods)

    # 2. Disallowed origin must be rejected with HTTP 400
    bad_preflight = await client.options(
        "/api/auth/login",
        headers={
            "Origin": "https://disallowed-origin.example.com",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type",
        },
    )
    assert bad_preflight.status_code == 400
    assert "access-control-allow-origin" not in bad_preflight.headers

    # 3. Actual signup + login POST with allowed Origin succeeds with CORS header
    email = "cors-test@example.com"
    password = "StrongPassword123!"
    signup = await client.post(
        "/api/auth/signup",
        headers={"Origin": allowed_origin},
        json={"email": email, "password": password, "city": "Bengaluru"},
    )
    assert signup.status_code == 201, signup.text
    assert signup.headers.get("access-control-allow-origin") == allowed_origin

    login = await client.post(
        "/api/auth/login",
        headers={"Origin": allowed_origin},
        json={"email": email, "password": password},
    )
    assert login.status_code == 200, login.text
    assert login.headers.get("access-control-allow-origin") == allowed_origin
    assert login.headers.get("access-control-allow-credentials") == "true"
    assert "access_token" in login.json()

    # 4. OPTIONS preflight for /mcp with Authorization header succeeds
    mcp_preflight = await client.options(
        "/mcp",
        headers={
            "Origin": allowed_origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Authorization, Content-Type, Accept",
        },
    )
    assert mcp_preflight.status_code == 200, mcp_preflight.text
    assert mcp_preflight.headers.get("access-control-allow-origin") == allowed_origin
