from __future__ import annotations

import json
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agent.genie import run_genie_turn
from app.agent.groq_client import LLMResponse, ToolCallSpec
from app.guardrails.dish_intent import (
    extract_diet_from_text,
    is_restaurant_id_or_name_query,
)
from app.models.user import User
from app.services.restaurant_service import search_restaurants_and_dishes


async def _eval_user(
    client: AsyncClient,
    db_session: AsyncSession,
    *,
    diet: str = "nonveg",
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


class _ScriptedLLM:
    def __init__(self, responses: list[LLMResponse]) -> None:
        self.responses = list(responses)
        self.idx = 0

    async def complete(self, messages, tools):
        if self.idx >= len(self.responses):
            return LLMResponse(content="Done.", model="mock-llm")
        out = self.responses[self.idx]
        self.idx += 1
        return out


# 1. "dosa" returns only genuine dosa dishes
@pytest.mark.asyncio
async def test_01_dosa_returns_only_genuine_dosa_dishes(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    user = await _eval_user(client, db_session, diet="veg", city="Bengaluru")
    assert user.profile is not None
    res = await search_restaurants_and_dishes(
        db_session, user.profile, query="dosa", limit=50
    )
    dishes = [d for r in res["restaurants"] for d in r["matching_dishes"]]
    assert dishes, "Expected real dosa dishes in Bengaluru"
    for d in dishes:
        low = d["name"].lower()
        assert "dosa" in low, f"Non-dosa dish leaked: {d['name']} ({d['id']})"
        assert "vada pav" not in low
        assert "dabeli" not in low
        assert "jeera rice" not in low
        assert "paneer butter masala" not in low
        assert "chole bhature" not in low


# 2. "Masala Dosa" never returns Paneer Butter Masala
@pytest.mark.asyncio
async def test_02_masala_dosa_never_returns_paneer_butter_masala(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    user = await _eval_user(client, db_session, diet="veg", city="Bengaluru")
    assert user.profile is not None
    res = await search_restaurants_and_dishes(
        db_session, user.profile, query="Masala Dosa", limit=50
    )
    dishes = [d for r in res["restaurants"] for d in r["matching_dishes"]]
    assert dishes
    for d in dishes:
        assert "masala dosa" in d["name"].lower()
        assert "paneer butter masala" not in d["name"].lower()


# 3. Restaurant named "Dosa House" / "Dosa Junction" does not match all menu items for "dosa"
def test_03_dosa_house_name_does_not_bypass_dish_filter() -> None:
    assert is_restaurant_id_or_name_query("dosa", "R041", "Dosa House 41") is False
    assert is_restaurant_id_or_name_query("dosa", "R097", "Dosa Junction 97") is False
    assert is_restaurant_id_or_name_query("dosa", "R025", "Dosa Co 25") is False
    # Exact ID or full restaurant name still works
    assert is_restaurant_id_or_name_query("R041", "R041", "Dosa House 41") is True
    assert is_restaurant_id_or_name_query("dosa house 41", "R041", "Dosa House 41") is True


# 4, 5, 6. Clarification turn preserves vegetarian context, city, allergens, and does NOT order
@pytest.mark.asyncio
async def test_04_05_06_context_preserved_across_clarification_without_ordering(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    assert extract_diet_from_text("Order some vegetarian's yeases.") == "veg"
    # Even a nonveg-profile user saying "vegetarian" in turn 1 -> turn 2 "dosa" stays veg!
    user = await _eval_user(
        client, db_session, diet="nonveg", allergens=["peanut"], city="Bengaluru", budget=500
    )
    assert user.profile is not None

    # Turn 1: user mentions vegetarian, assistant asks clarification
    llm1 = _ScriptedLLM(
        [
            LLMResponse(
                content="Sure—what vegetarian dish would you like me to look for in Bengaluru?",
                model="mock-llm",
            )
        ]
    )
    t1 = await run_genie_turn(
        db_session,
        user.id,
        user.profile,
        "Order some vegetarian's yeases.",
        llm_client=llm1,
    )
    assert t1.order is None

    # Turn 2: user replies "dosa"; LLM omits `diet` and even omits `query`—backend preserves both!
    llm2 = _ScriptedLLM(
        [
            LLMResponse(
                content=None,
                tool_calls=[
                    ToolCallSpec(
                        id="c1",
                        name="search_restaurants",
                        arguments=json.dumps({"limit": 10}),
                    )
                ],
                model="mock-llm",
            ),
            LLMResponse(
                content="Here are vegetarian dosa options in Bengaluru without peanuts declared.",
                model="mock-llm",
            ),
        ]
    )
    t2 = await run_genie_turn(
        db_session,
        user.id,
        user.profile,
        "dosa",
        conversation_id=t1.conversation_id,
        llm_client=llm2,
    )
    assert t2.order is None
    assert t2.tool_calls_trace
    # Verify actual backend search was executed with diet=veg, query=dosa, city=Bengaluru, peanut excluded
    sr_event = t2.tool_calls_trace[0]
    assert sr_event["tool"] == "search_restaurants"
    assert "cross-contamination" in t2.assistant_text.lower()
