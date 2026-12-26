from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.guardrails.dish_intent import dish_matches_query, split_dish_queries
from app.models.dish import Dish
from app.models.user import User
from app.services.restaurant_service import search_restaurants_and_dishes


async def _eval_user(
    client: AsyncClient,
    db_session: AsyncSession,
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int = 1000,
) -> User:
    res = await client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert res.status_code == 200
    tok = res.json()["token"]
    me = (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"})).json()
    return (
        await db_session.execute(
            select(User).options(selectinload(User.profile)).where(User.id == uuid.UUID(me["id"]))
        )
    ).scalar_one()


# 1. "Paneer butter masala" returns only genuine matches
@pytest.mark.asyncio
async def test_01_paneer_butter_masala_returns_only_genuine_matches(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    user = await _eval_user(client, db_session, diet="veg", city="Bengaluru")
    assert user.profile is not None
    res = await search_restaurants_and_dishes(
        db_session, user.profile, query="Paneer butter masala"
    )
    dishes = [d for r in res["restaurants"] for d in r["matching_dishes"]]
    assert dishes
    for d in dishes:
        assert "paneer butter masala" in d["name"].lower()
        assert "dosa" not in d["name"].lower()
        db_d = await db_session.get(Dish, d["id"])
        assert db_d is not None and d["price"] == db_d.price


# 2. "Veg korma" returns only genuine matches (none exist in dataset)
@pytest.mark.asyncio
async def test_02_veg_korma_returns_empty_when_missing(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    user = await _eval_user(client, db_session, diet="veg", city="Bengaluru")
    assert user.profile is not None
    res = await search_restaurants_and_dishes(db_session, user.profile, query="Veg korma")
    assert res["total"] == 0
    assert res["restaurants"] == []


# 3. "Paneer butter masala - Veg korma" searches both alternatives cleanly
def test_03_multi_dish_splitting_and_distinct_matching() -> None:
    parts = split_dish_queries("Paneer butter masala - Veg korma")
    assert parts == ["Paneer butter masala", "Veg korma"]

    assert dish_matches_query("Paneer Butter Masala (Regular)", "Paneer butter masala") is True
    assert dish_matches_query("Paneer Tikka Masala", "Paneer butter masala") is False
    assert dish_matches_query("Masala Dosa", "Paneer butter masala") is False
    assert dish_matches_query("Masala Dosa", "masala") is False
    assert dish_matches_query("Paneer Butter Masala", "Veg korma") is False


# 4. "Paneer butter masala" never returns Masala Dosa
@pytest.mark.asyncio
async def test_04_paneer_butter_masala_never_returns_masala_dosa(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    user = await _eval_user(client, db_session, diet="veg", city="Bengaluru")
    assert user.profile is not None
    res = await search_restaurants_and_dishes(
        db_session, user.profile, query="Paneer butter masala"
    )
    dishes = [d for r in res["restaurants"] for d in r["matching_dishes"]]
    assert dishes
    assert all("masala dosa" not in d["name"].lower() for d in dishes)


# 5. "Masala Dosa" never matches Paneer Butter Masala
@pytest.mark.asyncio
async def test_05_masala_dosa_never_matches_paneer_butter_masala(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    user = await _eval_user(client, db_session, diet="veg", city="Bengaluru")
    assert user.profile is not None
    res = await search_restaurants_and_dishes(db_session, user.profile, query="Masala Dosa")
    dishes = [d for r in res["restaurants"] for d in r["matching_dishes"]]
    assert dishes
    assert all("paneer butter masala" not in d["name"].lower() for d in dishes)
    assert all("masala dosa" in d["name"].lower() for d in dishes)


# 6. Multi-dish partial match returns available dish and explains missing one
@pytest.mark.asyncio
async def test_06_multi_dish_partial_match_explains_unavailable_dish(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    user = await _eval_user(client, db_session, diet="veg", city="Bengaluru")
    assert user.profile is not None
    res = await search_restaurants_and_dishes(
        db_session, user.profile, query="Paneer butter masala - Veg korma"
    )
    dishes = [d for r in res["restaurants"] for d in r["matching_dishes"]]
    assert dishes
    ids = [d["id"] for d in dishes]
    assert len(ids) == len(set(ids))
    assert all("paneer butter masala" in d["name"].lower() for d in dishes)
    assert all("dosa" not in d["name"].lower() for d in dishes)
    assert res.get("missing_dishes") == ["Veg korma"]
    assert "couldn't find veg korma" in (res.get("message") or "").lower()
