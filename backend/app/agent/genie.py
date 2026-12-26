from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agent.groq_client import GroqLLMClient, LLMNotConfiguredError, estimate_cost_usd
from app.agent.prompts import build_system_prompt
from app.agent.tool_executor import (
    AGENT_TOOLS_SCHEMA,
    TOOL_READABLE_LABELS,
    _compact_for_llm,
    execute_agent_tool,
    safe_parse_tool_args,
)
from app.config import get_settings
from app.guardrails.allergens import DEFAULT_ALLERGEN_DISCLAIMER, build_allergen_disclaimer
from app.guardrails.dish_intent import extract_diet_from_text, extract_requested_dish_intent
from app.models.conversation import Conversation, ConversationMessage
from app.models.profile import UserProfile
from app.models.types import utcnow
from app.services.search_cache import (
    build_search_cache_key,
    is_cacheable_search_message,
    search_cache,
)


@dataclass
class AgentTurnResult:
    conversation_id: str
    assistant_text: str
    tool_calls_trace: list[dict[str, Any]] = field(default_factory=list)
    cart: dict[str, Any] | None = None
    preview: dict[str, Any] | None = None
    order: dict[str, Any] | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    estimated_cost_usd: float = 0.0
    latency_ms: float = 0.0
    model: str = ""


async def _get_or_create_conversation(
    session: AsyncSession,
    user_id: uuid.UUID,
    conversation_id: str | None,
    first_message: str,
) -> Conversation:
    if conversation_id:
        try:
            cid = uuid.UUID(conversation_id)
        except ValueError as exc:
            raise ValueError("Invalid conversation_id format.") from exc
        res = await session.execute(
            select(Conversation)
            .options(selectinload(Conversation.messages))
            .where(Conversation.id == cid, Conversation.user_id == user_id)
        )
        conv = res.scalar_one_or_none()
        if conv is None:
            raise LookupError("Conversation not found.")
        return conv

    title = first_message.strip()[:80] or "New conversation"
    conv = Conversation(user_id=user_id, title=title)
    session.add(conv)
    await session.flush()
    await session.refresh(conv, attribute_names=["messages"])
    return conv


def _build_llm_history(profile: UserProfile, conv: Conversation) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": build_system_prompt(profile)}
    ]
    # Keep the most recent 40 persisted messages for context
    for m in conv.messages[-40:]:
        if m.role == "user":
            messages.append({"role": "user", "content": m.content or ""})
        elif m.role == "assistant":
            entry: dict[str, Any] = {"role": "assistant", "content": m.content or ""}
            if m.tool_calls_json:
                entry["tool_calls"] = m.tool_calls_json
            messages.append(entry)
        elif m.role == "tool":
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": m.tool_call_id or "",
                    "name": m.tool_name or "",
                    "content": m.content or "{}",
                }
            )
    return messages


def ensure_allergen_disclaimer(
    text: str,
    active_allergens: list[str],
    backend_disclaimer: str | None = None,
) -> str:
    """Guarantee a non-misleading allergen disclaimer is present when allergens apply.

    Uses the exact backend-provided disclaimer when available; otherwise falls
    back to a conservative safe disclaimer without making safety guarantees.
    """
    if not text or not active_allergens:
        return text
    low = text.lower()
    if "cross-contamination" in low or "cross‑contamination" in low:
        return text
    disclaimer = (backend_disclaimer or "").strip() or build_allergen_disclaimer(active_allergens) or DEFAULT_ALLERGEN_DISCLAIMER
    return f"{text.rstrip()}\n\n{disclaimer}"


async def run_genie_stream(
    session: AsyncSession,
    user_id: uuid.UUID,
    profile: UserProfile,
    user_message: str,
    *,
    conversation_id: str | None = None,
    llm_client: Any | None = None,
    max_tool_calls: int | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Run one multi-step Genie turn, yielding structured SSE event dicts."""
    settings = get_settings()
    client = llm_client or GroqLLMClient()
    limit = max_tool_calls or settings.agent_max_tool_calls
    started = time.perf_counter()

    conv = await _get_or_create_conversation(session, user_id, conversation_id, user_message)
    conv.updated_at = utcnow()
    user_msg_row = ConversationMessage(
        conversation_id=conv.id,
        role="user",
        content=user_message,
    )
    session.add(user_msg_row)
    await session.commit()
    await session.refresh(conv, attribute_names=["messages"])

    yield {"event": "conversation", "data": {"conversation_id": str(conv.id), "title": conv.title}}

    # Fast path: serve identical repeated search queries from TTL cache (0 Groq API calls!)
    cache_key: tuple[Any, ...] | None = None
    if is_cacheable_search_message(user_message) and len(conv.messages) <= 1:
        search_cache.ttl_seconds = settings.search_cache_ttl_seconds
        cache_key = build_search_cache_key(user_message, profile)
        cached = search_cache.get(cache_key)
        if cached is not None:
            session.add(
                ConversationMessage(
                    conversation_id=conv.id,
                    role="assistant",
                    content=cached.assistant_text,
                )
            )
            conv.updated_at = utcnow()
            await session.commit()
            yield {
                "event": "tool_call_completed",
                "data": {
                    "tool": "search_restaurants",
                    "label": "Cached search (0 AI tokens)",
                    "summary": cached.tool_summary,
                },
            }
            yield {"event": "search_results", "data": cached.search_result}
            yield {"event": "assistant_text", "data": {"text": cached.assistant_text}}
            latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
            yield {
                "event": "done",
                "data": {
                    "conversation_id": str(conv.id),
                    "assistant_text": cached.assistant_text,
                    "tool_calls_count": 1,
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                    "estimated_cost_usd": 0.0,
                    "latency_ms": latency_ms,
                    "model": "cache",
                    "cached": True,
                    "cart": None,
                    "preview": None,
                    "order": None,
                },
            }
            return

    messages = _build_llm_history(profile, conv)
    total_prompt = 0
    total_completion = 0
    model_used = ""
    tool_count = 0
    trace: list[dict[str, Any]] = []
    latest_cart: dict[str, Any] | None = None
    latest_preview: dict[str, Any] | None = None
    latest_order: dict[str, Any] | None = None
    active_allergens: list[str] = list(profile.allergens or [])
    latest_allergen_disclaimer: str | None = None
    inferred_dish_query = extract_requested_dish_intent(user_message)
    # Preserve explicit diet constraint from prior user turns in the same
    # conversation (e.g. turn 1: "vegetarian..." -> turn 2: "dosa").
    inferred_diet: str | None = extract_diet_from_text(user_message)
    if inferred_diet is None:
        for prev_msg in reversed(conv.messages):
            if prev_msg.role == "user" and prev_msg.content:
                inferred_diet = extract_diet_from_text(prev_msg.content)
                if inferred_diet is not None:
                    break
    final_text = ""

    for _ in range(limit + 1):
        try:
            resp = await client.complete(messages, AGENT_TOOLS_SCHEMA)
        except LLMNotConfiguredError as exc:
            final_text = str(exc)
            yield {"event": "error", "data": {"message": final_text, "code": "llm_not_configured"}}
            break
        except Exception as exc:
            final_text = f"I encountered an issue reaching the AI service: {exc}"
            yield {"event": "error", "data": {"message": final_text, "code": "llm_error"}}
            break

        total_prompt += resp.prompt_tokens
        total_completion += resp.completion_tokens
        model_used = resp.model or model_used

        if not resp.tool_calls:
            raw_text = (resp.content or "").strip()
            if trace and active_allergens:
                final_text = ensure_allergen_disclaimer(
                    raw_text, active_allergens, latest_allergen_disclaimer
                )
            else:
                final_text = raw_text
            session.add(
                ConversationMessage(
                    conversation_id=conv.id,
                    role="assistant",
                    content=final_text,
                )
            )
            conv.updated_at = utcnow()
            await session.commit()
            # Cache ONLY pure read-only single-search turns (never cart/order actions)
            if (
                cache_key is not None
                and final_text
                and trace
                and all(t["tool"] == "search_restaurants" and t["ok"] for t in trace)
            ):
                last_sr = trace[-1]["result"]
                search_cache.set(
                    cache_key,
                    assistant_text=final_text,
                    search_result=last_sr,
                    tool_summary=_summarize_tool_result("search_restaurants", last_sr),
                )
            yield {"event": "assistant_text", "data": {"text": final_text}}
            break

        # Persist assistant tool-calling turn
        tc_payload = [
            {
                "id": tc.id,
                "type": "function",
                "function": {"name": tc.name, "arguments": tc.arguments},
            }
            for tc in resp.tool_calls
        ]
        session.add(
            ConversationMessage(
                conversation_id=conv.id,
                role="assistant",
                content=resp.content or "",
                tool_calls_json=tc_payload,
            )
        )
        messages.append(
            {
                "role": "assistant",
                "content": resp.content or "",
                "tool_calls": tc_payload,
            }
        )

        for tc in resp.tool_calls:
            if tool_count >= limit:
                err_out = {"ok": False, "error": f"Tool call limit ({limit}) reached for this turn."}
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "name": tc.name,
                        "content": json.dumps(err_out),
                    }
                )
                session.add(
                    ConversationMessage(
                        conversation_id=conv.id,
                        role="tool",
                        tool_call_id=tc.id,
                        tool_name=tc.name,
                        content=json.dumps(err_out),
                    )
                )
                yield {"event": "tool_call_failed", "data": {"tool": tc.name, "error": err_out["error"]}}
                continue

            tool_count += 1
            args = safe_parse_tool_args(tc.arguments)
            # Enforce strict dish-intent query & preserved conversation diet
            # so short clarification replies like "dosa" keep prior context.
            if tc.name == "search_restaurants":
                if inferred_dish_query and not args.get("query"):
                    args["query"] = inferred_dish_query
                if inferred_diet and not args.get("diet"):
                    args["diet"] = inferred_diet
            label = TOOL_READABLE_LABELS.get(tc.name, f"Running {tc.name}...")
            yield {
                "event": "tool_call_started",
                "data": {"tool": tc.name, "label": label, "arguments": args},
            }

            result = await execute_agent_tool(session, user_id, profile, tc.name, args)
            ok = result.get("ok", True) is not False
            if tc.name == "search_restaurants":
                af = result.get("applied_filters") or {}
                if af.get("excluded_allergens"):
                    for a in af["excluded_allergens"]:
                        if a not in active_allergens:
                            active_allergens.append(a)
                if af.get("allergen_disclaimer"):
                    latest_allergen_disclaimer = str(af["allergen_disclaimer"])
            elif tc.name == "get_menu" and result.get("allergen_disclaimer"):
                latest_allergen_disclaimer = str(result["allergen_disclaimer"])
            llm_result_json = json.dumps(_compact_for_llm(tc.name, result), default=str)
            result_json = json.dumps(result, default=str)

            trace.append({"tool": tc.name, "arguments": args, "ok": ok, "result": result})
            session.add(
                ConversationMessage(
                    conversation_id=conv.id,
                    role="tool",
                    tool_call_id=tc.id,
                    tool_name=tc.name,
                    content=llm_result_json,
                )
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "name": tc.name,
                    "content": llm_result_json,
                }
            )

            if ok:
                yield {
                    "event": "tool_call_completed",
                    "data": {"tool": tc.name, "label": label, "summary": _summarize_tool_result(tc.name, result)},
                }
            else:
                yield {
                    "event": "tool_call_failed",
                    "data": {"tool": tc.name, "error": result.get("error", "Tool failed")},
                }

            # Domain state events for live right-panel sync & rich chat cards
            if tc.name == "search_restaurants" and ok:
                yield {"event": "search_results", "data": result}
            elif tc.name in {"add_to_cart", "update_cart_item", "view_cart"}:
                cart_obj = result.get("cart") if "cart" in result else (result if tc.name == "view_cart" else None)
                if cart_obj is not None:
                    latest_cart = cart_obj
                    yield {"event": "cart_updated", "data": cart_obj}
            elif tc.name == "preview_order" and ok and result.get("preview"):
                latest_preview = result["preview"]
                yield {"event": "order_preview_created", "data": latest_preview}
            elif tc.name == "place_order" and ok and result.get("order"):
                latest_order = result["order"]
                yield {"event": "order_placed", "data": latest_order}

        await session.commit()
    else:
        final_text = "I reached the maximum number of tool calls for this request. Please clarify or try a simpler step."
        yield {"event": "assistant_text", "data": {"text": final_text}}

    latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
    cost = round(estimate_cost_usd(model_used, total_prompt, total_completion), 6)
    yield {
        "event": "done",
        "data": {
            "conversation_id": str(conv.id),
            "assistant_text": final_text,
            "tool_calls_count": len(trace),
            "prompt_tokens": total_prompt,
            "completion_tokens": total_completion,
            "estimated_cost_usd": cost,
            "latency_ms": latency_ms,
            "model": model_used,
            "cart": latest_cart,
            "preview": latest_preview,
            "order": latest_order,
        },
    }


async def run_genie_turn(
    session: AsyncSession,
    user_id: uuid.UUID,
    profile: UserProfile,
    user_message: str,
    *,
    conversation_id: str | None = None,
    llm_client: Any | None = None,
    max_tool_calls: int | None = None,
) -> AgentTurnResult:
    """Non-streaming wrapper returning the complete AgentTurnResult (used by evals & tests)."""
    trace: list[dict[str, Any]] = []
    done_data: dict[str, Any] = {}
    conv_id = conversation_id or ""
    async for evt in run_genie_stream(
        session,
        user_id,
        profile,
        user_message,
        conversation_id=conversation_id,
        llm_client=llm_client,
        max_tool_calls=max_tool_calls,
    ):
        name = evt["event"]
        data = evt["data"]
        if name == "conversation":
            conv_id = data["conversation_id"]
        elif name in {"tool_call_completed", "tool_call_failed"}:
            trace.append(data)
        elif name == "done":
            done_data = data

    return AgentTurnResult(
        conversation_id=done_data.get("conversation_id", conv_id),
        assistant_text=done_data.get("assistant_text", ""),
        tool_calls_trace=trace,
        cart=done_data.get("cart"),
        preview=done_data.get("preview"),
        order=done_data.get("order"),
        prompt_tokens=done_data.get("prompt_tokens", 0),
        completion_tokens=done_data.get("completion_tokens", 0),
        estimated_cost_usd=done_data.get("estimated_cost_usd", 0.0),
        latency_ms=done_data.get("latency_ms", 0.0),
        model=done_data.get("model", ""),
    )


def _summarize_tool_result(tool_name: str, result: dict[str, Any]) -> str:
    if tool_name == "search_restaurants":
        return f"Found {result.get('total', 0)} matching restaurant(s) in {result.get('city', '')}"
    if tool_name == "get_menu":
        rname = (result.get("restaurant") or {}).get("name", "")
        return f"Loaded {result.get('dish_count', 0)} dishes from {rname}"
    if tool_name in {"add_to_cart", "update_cart_item"}:
        cart = result.get("cart") or {}
        return f"Cart now has {cart.get('item_count', 0)} item(s) (₹{cart.get('total', 0)})"
    if tool_name == "view_cart":
        return f"{result.get('item_count', 0)} item(s) in cart (₹{result.get('total', 0)})"
    if tool_name == "preview_order":
        p = result.get("preview") or {}
        return f"Preview ready: ₹{p.get('total', 0)}, ETA {p.get('eta_minutes', '?')} min"
    if tool_name == "place_order":
        o = result.get("order") or {}
        return f"Order placed ({o.get('status', 'PLACED')})"
    if tool_name == "track_order":
        o = result.get("order") or {}
        return f"Order status: {o.get('status', 'unknown')}"
    if tool_name == "cancel_order":
        return "Order cancelled"
    return "Done"
