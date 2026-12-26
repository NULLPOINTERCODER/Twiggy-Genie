from __future__ import annotations

import json
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.genie import run_genie_turn
from app.agent.groq_client import LLMResponse, ToolCallSpec
from app.main import mcp_server
from app.models.user import User


class _ScriptedLLM:
    def __init__(self, steps: list[LLMResponse]) -> None:
        self.steps = list(steps)
        self.idx = 0

    async def complete(self, messages, tools):
        if self.idx >= len(self.steps):
            return LLMResponse(content="Done.", model="mock-llm")
        out = self.steps[self.idx]
        self.idx += 1
        return out


@pytest.mark.asyncio
async def test_mcp_auth_eight_tools_and_end_to_end_flow(client: AsyncClient) -> None:
    # Unauthenticated MCP call rejected with 401
    unauth = await client.post(
        "/mcp",
        headers={"Accept": "application/json, text/event-stream"},
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
    )
    assert unauth.status_code == 401

    # Invalid token rejected with 401
    bad = await client.post(
        "/mcp",
        headers={
            "Authorization": "Bearer invalid_tok",
            "Accept": "application/json, text/event-stream",
        },
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
    )
    assert bad.status_code == 401

    # Create isolated eval token A and B
    t_a = (
        await client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 1000},
        )
    ).json()["token"]
    t_b = (
        await client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 1000},
        )
    ).json()["token"]

    async def mcp_call(token: str, req_id: int, method: str, params: dict):
        res = await client.post(
            "/mcp",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
            },
            json={"jsonrpc": "2.0", "id": req_id, "method": method, "params": params},
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert "result" in body, body
        return body["result"]

    async with mcp_server.session_manager.run():
        # Initialize
        init = await mcp_call(
            t_a,
            1,
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "pytest-client", "version": "1.0"},
            },
        )
        assert init["serverInfo"]["name"] == "Twiggy Genie MCP"

        # List tools -> EXACT 8 required tools
        listed = await mcp_call(t_a, 2, "tools/list", {})
        names = {t["name"] for t in listed["tools"]}
        assert names == {
            "search_restaurants",
            "get_menu",
            "add_to_cart",
            "view_cart",
            "preview_order",
            "place_order",
            "track_order",
            "cancel_order",
        }

        async def call_tool(token: str, req_id: int, tool_name: str, args: dict):
            res = await mcp_call(token, req_id, "tools/call", {"name": tool_name, "arguments": args})
            if "structuredContent" in res and res["structuredContent"] is not None:
                return res["structuredContent"]
            return json.loads(res["content"][0]["text"])

        # search_restaurants
        sr = await call_tool(t_a, 3, "search_restaurants", {"max_total_budget": 400, "limit": 5})
        assert sr["total"] > 0 and sr["city"] == "Bengaluru"

        # get_menu("R001")
        menu = await call_tool(t_a, 4, "get_menu", {"restaurant_id": "R001"})
        assert menu["ok"] is True and menu["dish_count"] == 25

        # add_to_cart("D0001", 1)
        added = await call_tool(t_a, 5, "add_to_cart", {"dish_id": "D0001", "quantity": 1})
        assert added["ok"] is True and added["cart"]["total"] == 373

        # view_cart (User A sees D0001; User B sees empty cart!)
        vc_a = await call_tool(t_a, 6, "view_cart", {})
        vc_b = await call_tool(t_b, 7, "view_cart", {})
        assert vc_a["item_count"] == 1
        assert vc_b["item_count"] == 0

        # preview_order
        prev = await call_tool(t_a, 8, "preview_order", {})
        assert prev["ok"] is True
        cid = prev["preview"]["confirmation_id"]

        # place_order
        placed = await call_tool(t_a, 9, "place_order", {"confirmation_id": cid})
        assert placed["ok"] is True
        oid = placed["order"]["order_id"]

        # track_order: User A succeeds, User B isolated
        tr_a = await call_tool(t_a, 10, "track_order", {"order_id": oid})
        tr_b = await call_tool(t_b, 11, "track_order", {"order_id": oid})
        assert tr_a["ok"] is True and tr_a["order"]["status"] == "PLACED"
        assert tr_b["ok"] is False

        # cancel_order
        canc = await call_tool(t_a, 12, "cancel_order", {"order_id": oid, "reason": "MCP test"})
        assert canc["ok"] is True and canc["order"]["status"] == "CANCELLED"


@pytest.mark.asyncio
async def test_genie_agent_multi_turn_preview_then_confirm(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    me = await client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
    )
    tok = me.json()["token"]
    u_info = (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"})).json()
    from sqlalchemy.orm import selectinload

    user = (
        await db_session.execute(
            select(User).options(selectinload(User.profile)).where(User.id == uuid.UUID(u_info["id"]))
        )
    ).scalar_one()

    # Turn 1: add D0001 + preview, MUST NOT place order prematurely
    llm1 = _ScriptedLLM(
        [
            LLMResponse(
                content=None,
                tool_calls=[
                    ToolCallSpec(
                        id="c1",
                        name="add_to_cart",
                        arguments=json.dumps({"dish_id": "D0001", "quantity": 1}),
                    )
                ],
                prompt_tokens=100,
                completion_tokens=20,
                model="mock-llm",
            ),
            LLMResponse(
                content=None,
                tool_calls=[ToolCallSpec(id="c2", name="preview_order", arguments="{}")],
                prompt_tokens=120,
                completion_tokens=15,
                model="mock-llm",
            ),
            LLMResponse(
                content="Preview ready. Would you like me to place this order?",
                prompt_tokens=150,
                completion_tokens=25,
                model="mock-llm",
            ),
        ]
    )
    res1 = await run_genie_turn(db_session, user.id, user.profile, "Order Mysore Masala Dosa", llm_client=llm1)
    assert res1.preview is not None
    assert res1.order is None
    cid = res1.preview["confirmation_id"]

    # Turn 2: explicit confirmation places order with real confirmation_id
    llm2 = _ScriptedLLM(
        [
            LLMResponse(
                content=None,
                tool_calls=[
                    ToolCallSpec(
                        id="c3",
                        name="place_order",
                        arguments=json.dumps({"confirmation_id": cid}),
                    )
                ],
                prompt_tokens=100,
                completion_tokens=15,
                model="mock-llm",
            ),
            LLMResponse(
                content="Your order has been placed!",
                prompt_tokens=120,
                completion_tokens=12,
                model="mock-llm",
            ),
        ]
    )
    res2 = await run_genie_turn(
        db_session,
        user.id,
        user.profile,
        "Yes, please place the order",
        conversation_id=res1.conversation_id,
        llm_client=llm2,
    )
    assert res2.order is not None
    assert res2.order["status"] == "PLACED"
    assert res2.tool_calls_trace
