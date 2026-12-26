from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import PROJECT_ROOT, get_settings
from app.models.dish import Dish
from app.models.restaurant import Restaurant
from app.scripts.import_dataset import import_dataset


@pytest.mark.asyncio
async def test_dataset_counts_ids_and_idempotent_import(db_session: AsyncSession) -> None:
    r_count = (await db_session.execute(select(func.count()).select_from(Restaurant))).scalar_one()
    d_count = (await db_session.execute(select(func.count()).select_from(Dish))).scalar_one()
    assert r_count == 120
    assert d_count == 3000

    r001 = await db_session.get(Restaurant, "R001")
    d0001 = await db_session.get(Dish, "D0001")
    assert r001 is not None and r001.name == "Chaat Hub 1" and r001.city == "Bengaluru"
    assert d0001 is not None and d0001.restaurant_id == "R001" and d0001.name == "Mysore Masala Dosa"
    assert d0001.veg_type == "veg" and d0001.price == 343

    # Verify spice_level=0 records are preserved verbatim
    s0_count = (
        await db_session.execute(select(func.count()).select_from(Dish).where(Dish.spice_level == 0))
    ).scalar_one()
    assert s0_count == 430

    # Verify closed count
    closed = (
        await db_session.execute(
            select(func.count()).select_from(Restaurant).where(Restaurant.is_open.is_(False))
        )
    ).scalar_one()
    assert closed == 9

    # Repeat import -> zero duplicates, zero changes
    summary = await import_dataset(db_session, PROJECT_ROOT / "data" / "source" / "twiggy_genie_v1")
    assert summary.restaurants_inserted == 0
    assert summary.dishes_inserted == 0
    assert summary.db_restaurant_count == 120
    assert summary.db_dish_count == 3000


@pytest.mark.asyncio
async def test_signup_login_profile_and_invalid_tokens(client: AsyncClient) -> None:
    email = "alice@example.com"
    r = await client.post(
        "/api/auth/signup",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "city": "Bengaluru",
            "diet": "veg",
            "allergens": ["peanuts"],
            "default_budget": 450,
            "address": "Indiranagar, Bengaluru",
            "latitude": 12.9716,
            "longitude": 77.5946,
        },
    )
    assert r.status_code == 201, r.text
    data = r.json()
    token = data["access_token"]
    assert data["user"]["profile"]["allergens"] == ["peanut"]

    # Duplicate email rejected
    dup = await client.post(
        "/api/auth/signup",
        json={"email": email, "password": "StrongPassword123!", "city": "Bengaluru"},
    )
    assert dup.status_code == 409

    # Wrong password rejected
    bad = await client.post("/api/auth/login", json={"email": email, "password": "wrong"})
    assert bad.status_code == 401

    # Valid login works
    login = await client.post(
        "/api/auth/login", json={"email": email, "password": "StrongPassword123!"}
    )
    assert login.status_code == 200

    # Invalid bearer token rejected
    inv = await client.get("/api/auth/me", headers={"Authorization": "Bearer not-a-real-token"})
    assert inv.status_code == 401

    # Expired JWT rejected
    settings = get_settings()
    expired_jwt = jwt.encode(
        {
            "sub": data["user"]["id"],
            "typ": "access",
            "exp": int((datetime.now(timezone.utc) - timedelta(minutes=5)).timestamp()),
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    exp = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired_jwt}"})
    assert exp.status_code == 401

    # Profile update works
    upd = await client.put(
        "/api/auth/profile",
        headers={"Authorization": f"Bearer {token}"},
        json={"default_budget": 600, "city": "Mumbai", "allergens": ["tree nuts"]},
    )
    assert upd.status_code == 200
    assert upd.json()["city"] == "Mumbai"
    assert upd.json()["allergens"] == ["tree_nut"]
    assert upd.json()["default_budget"] == 600


@pytest.mark.asyncio
async def test_exact_eval_token_contract_and_isolation(client: AsyncClient) -> None:
    payload = {
        "diet": "veg",
        "allergens": ["peanut"],
        "city": "Bengaluru",
        "budget": 500,
    }
    r1 = await client.post("/api/eval/token", json=payload)
    assert r1.status_code == 200, r1.text
    body1 = r1.json()
    assert list(body1.keys()) == ["token"]
    tok1 = body1["token"]
    assert isinstance(tok1, str) and len(tok1) > 20

    # Second call creates a DISTINCT fresh user + token
    r2 = await client.post("/api/eval/token", json=payload)
    assert r2.status_code == 200
    tok2 = r2.json()["token"]
    assert tok1 != tok2

    me1 = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok1}"})
    me2 = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok2}"})
    assert me1.status_code == 200 and me2.status_code == 200
    assert me1.json()["id"] != me2.json()["id"]
    p1 = me1.json()["profile"]
    assert p1["diet"] == "veg"
    assert p1["allergens"] == ["peanut"]
    assert p1["city"] == "Bengaluru"
    assert p1["default_budget"] == 500
    assert p1["latitude"] is None and p1["longitude"] is None

    # Unsupported diet fails validation
    bad = await client.post(
        "/api/eval/token",
        json={"diet": "keto", "allergens": [], "city": "Bengaluru", "budget": 500},
    )
    assert bad.status_code == 422
