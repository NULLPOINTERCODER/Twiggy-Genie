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
from app.models.user import User
from app.services.search_cache import (
    SearchResponseCache,
    build_search_cache_key,
    is_cacheable_search_message,
    search_cache,
)


async def _eval_user(
    client: AsyncClient,
    db_session: AsyncSession,
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int = 500,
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


class _CountingLLM:
    def __init__(self) -> None:
        self.calls = 0

    async def complete(self, messages, tools):
        self.calls += 1
        if self.calls % 2 == 1:
            return LLMResponse(
                content=None,
                tool_calls=[
                    ToolCallSpec(
                        id=f"s_{self.calls}",
                        name="search_restaurants",
                        arguments=json.dumps({"query": "dosa", "diet": "veg"}),
                    )
                ],
                prompt_tokens=200,
                completion_tokens=40,
                model="mock-llm",
            )
        return LLMResponse(
            content="Here are vegetarian dosa options in Bengaluru.",
            prompt_tokens=300,
            completion_tokens=60,
            model="mock-llm",
        )


def test_non_search_commands_are_not_cacheable() -> None:
    assert is_cacheable_search_message("dosa") is True
    assert is_cacheable_search_message("spicy paneer under 300") is True
    assert is_cacheable_search_message("add D0001 to cart") is False
    assert is_cacheable_search_message("yes, place the order") is False
    assert is_cacheable_search_message("cancel my order") is False
    assert is_cacheable_search_message("make it two") is False


def test_cache_ttl_expiry() -> None:
    cache = SearchResponseCache(ttl_seconds=60)
    cache.set(
        ("k",),
        assistant_text="hello",
        search_result={"total": 1},
        tool_summary="Found 1",
        ttl_seconds=0,
    )
    assert cache.get(("k",)) is None


@pytest.mark.asyncio
async def test_repeated_search_uses_cache_and_saves_llm_calls(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    search_cache.clear()
    u1 = await _eval_user(client, db_session, diet="veg", allergens=["peanut"], city="Bengaluru", budget=500)
    u2 = await _eval_user(client, db_session, diet="veg", allergens=["peanut"], city="Bengaluru", budget=500)
    u_diff = await _eval_user(client, db_session, diet="veg", allergens=["dairy"], city="Bengaluru", budget=500)
    assert u1.profile and u2.profile and u_diff.profile

    # Cache keys are strictly scoped by allergen/diet/city/budget
    assert build_search_cache_key("dosa", u1.profile) == build_search_cache_key("DOSA!", u2.profile)
    assert build_search_cache_key("dosa", u1.profile) != build_search_cache_key("dosa", u_diff.profile)

    llm = _CountingLLM()
    # First search -> cache miss (2 LLM calls: tool call + final text)
    t1 = await run_genie_turn(db_session, u1.id, u1.profile, "dosa", llm_client=llm)
    assert llm.calls == 2
    assert t1.prompt_tokens > 0

    # Second identical search (even by another user with the EXACT same profile) -> cache HIT (0 new LLM calls!)
    t2 = await run_genie_turn(db_session, u2.id, u2.profile, "Dosa!", llm_client=llm)
    assert llm.calls == 2  # NO new AI API calls!
    assert t2.prompt_tokens == 0
    assert t2.completion_tokens == 0
    assert t2.estimated_cost_usd == 0.0
    assert t2.model == "cache"
    assert t2.assistant_text == t1.assistant_text

    # Different allergen profile -> MUST miss cache and call LLM freshly (safety isolation)
    t3 = await run_genie_turn(db_session, u_diff.id, u_diff.profile, "dosa", llm_client=llm)
    assert llm.calls == 4
    assert t3.model == "mock-llm"

    stats = search_cache.stats()
    assert stats["hits"] == 1
    assert stats["misses"] == 2
    assert stats["entries"] == 2
