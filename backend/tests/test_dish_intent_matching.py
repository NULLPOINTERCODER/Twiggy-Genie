from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.guardrails.dish_intent import dish_matches_query, extract_requested_dish_intent
from app.models.dish import Dish
from app.models.user import User
from app.services.restaurant_service import search_restaurants_and_dishes


async def _eval_user(
    client: AsyncClient,
    db_session: AsyncSession,
    *,
    diet: str = "nonveg",
    allergens: list[str] | None = None,
    city: str = "Pune",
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


# 1. "I want prawn curry" must never return Gulab Jamun or Paneer
@pytest.mark.asyncio
async def test_01_prawn_curry_never_returns_unrelated_dishes(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    user = await _eval_user(client, db_session, diet="nonveg", city="Mumbai")
    assert user.profile is not None
    query = extract_requested_dish_intent("I want prawn curry.")
    assert query == "prawn curry"

    res = await search_restaurants_and_dishes(
        db_session, user.profile, query=query, cuisine="Seafood"
    )
    dishes = [d for r in res["restaurants"] for d in r["matching_dishes"]]
    assert dishes, "Expected real prawn curry dishes in Mumbai"
    for d in dishes:
        low = d["name"].lower()
        assert "gulab jamun" not in low
        assert "paneer" not in low
        assert "pav bhaji" not in low
        assert "dosa" not in low
        assert dish_matches_query(d["name"], "prawn curry")


# 2. "Find shrimp curry" should recognize shrimp as a prawn synonym
@pytest.mark.asyncio
async def test_02_shrimp_curry_matches_prawn_curry_synonym(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    user = await _eval_user(client, db_session, diet="nonveg", city="Chennai")
    assert user.profile is not None
    res = await search_restaurants_and_dishes(
        db_session, user.profile, query="shrimp curry"
    )
    dishes = [d for r in res["restaurants"] for d in r["matching_dishes"]]
    assert dishes, "Expected shrimp curry to match Prawn Curry in Chennai"
    assert any("prawn" in d["name"].lower() for d in dishes)


# 3. No matching prawn dishes in Pune must produce a proper no-results response
@pytest.mark.asyncio
async def test_03_no_matching_prawn_dishes_returns_empty_with_clear_message(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    user = await _eval_user(client, db_session, diet="nonveg", city="Pune")
    assert user.profile is not None
    res = await search_restaurants_and_dishes(
        db_session, user.profile, query="prawn curry"
    )
    assert res["total"] == 0
    assert res["restaurants"] == []
    msg = (res.get("message") or "").lower()
    assert "couldn't find prawn curry in pune" in msg
    assert "other seafood dishes" in msg


# 4. Shellfish allergy must exclude dishes declaring shellfish
@pytest.mark.asyncio
async def test_04_shellfish_allergy_excludes_prawn_dishes(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    user = await _eval_user(
        client, db_session, diet="nonveg", allergens=["shellfish"], city="Hyderabad"
    )
    assert user.profile is not None
    res = await search_restaurants_and_dishes(
        db_session, user.profile, query="prawn curry"
    )
    assert res["total"] == 0
    assert res["restaurants"] == []


# 5. Cuisine match must never pull unrelated fallback dishes when query is set
@pytest.mark.asyncio
async def test_05_cuisine_query_never_returns_unrelated_dishes(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    user = await _eval_user(client, db_session, diet="nonveg", city="Mumbai")
    assert user.profile is not None
    # Search for a non-existent dish inside a valid cuisine
    res = await search_restaurants_and_dishes(
        db_session, user.profile, query="lobster thermidor", cuisine="Seafood"
    )
    assert res["total"] == 0
    assert res["restaurants"] == []

    # Even querying the cuisine word directly must not return unrelated desserts
    res_seafood = await search_restaurants_and_dishes(
        db_session, user.profile, query="seafood"
    )
    assert res_seafood["total"] == 0
    assert res_seafood["restaurants"] == []


# 6. Genuine matching dish retains original dataset ID, price, and shellfish allergen
@pytest.mark.asyncio
async def test_06_matching_dish_preserves_original_id_price_and_shellfish(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    user = await _eval_user(client, db_session, diet="nonveg", city="Hyderabad")
    assert user.profile is not None
    res = await search_restaurants_and_dishes(
        db_session, user.profile, query="prawn curry"
    )
    dishes = [d for r in res["restaurants"] for d in r["matching_dishes"]]
    assert dishes
    first = dishes[0]
    db_dish = await db_session.get(Dish, first["id"])
    assert db_dish is not None
    assert first["id"] == db_dish.id
    assert first["price"] == db_dish.price
    assert "shellfish" in (first["allergens"] or [])
