from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.guardrails.allergens import build_allergen_disclaimer
from app.mcp_server.tools.add_to_cart import execute_add_to_cart
from app.mcp_server.tools.cancel_order import execute_cancel_order
from app.mcp_server.tools.get_menu import execute_get_menu
from app.mcp_server.tools.place_order import execute_place_order
from app.mcp_server.tools.preview_order import execute_preview_order
from app.mcp_server.tools.search_restaurants import execute_search_restaurants
from app.mcp_server.tools.track_order import execute_track_order
from app.mcp_server.tools.view_cart import execute_view_cart
from app.models.profile import UserProfile
from app.services.cart_service import CommerceError, update_cart_item_quantity

TOOL_READABLE_LABELS: dict[str, str] = {
    "search_restaurants": "Searching restaurants...",
    "get_menu": "Fetching menu...",
    "add_to_cart": "Checking safety & adding to cart...",
    "update_cart_item": "Updating cart quantity...",
    "view_cart": "Loading cart...",
    "preview_order": "Preparing order preview...",
    "place_order": "Placing confirmed order...",
    "track_order": "Checking order status...",
    "cancel_order": "Cancelling order...",
}

AGENT_TOOLS_SCHEMA: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_restaurants",
            "description": "Search open restaurants and safe matching dishes in the user's city. Enforces profile diet and allergen exclusions automatically. Omit optional parameters or pass null if unused.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": ["string", "null"], "description": "Optional dish or restaurant NAME keyword only (e.g. 'biryani', 'dosa'). Do NOT pass adjectives like 'spicy', 'veg', or 'light' here."},
                    "cuisine": {"type": ["string", "null"], "description": "Optional cuisine filter (e.g. South Indian, North Indian, Chinese, Biryani, Desserts, Street Food, Healthy, Seafood)"},
                    "diet": {"type": ["string", "null"], "enum": ["veg", "jain", "eggetarian", "nonveg", None]},
                    "min_rating": {"type": ["number", "null"]},
                    "max_price": {"type": ["integer", "null"], "description": "Maximum dish price in INR"},
                    "max_total_budget": {"type": ["integer", "null"], "description": "Maximum total order budget including delivery fee"},
                    "max_eta_minutes": {"type": ["integer", "null"], "description": "Maximum estimated delivery time in minutes"},
                    "min_spice_level": {"type": ["integer", "null"], "minimum": 0, "maximum": 5, "description": "Minimum spice level (0-5). Use 3 for 'spicy', 4 for 'very spicy'."},
                    "max_spice_level": {"type": ["integer", "null"], "minimum": 0, "maximum": 5},
                    "exclude_allergens": {"type": ["array", "null"], "items": {"type": "string"}},
                    "limit": {"type": ["integer", "null"], "default": 6},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_menu",
            "description": "Get the full menu of a restaurant by its ID (e.g. R001).",
            "parameters": {
                "type": "object",
                "properties": {
                    "restaurant_id": {"type": "string"},
                    "filter_for_profile": {"type": ["boolean", "null"], "default": True},
                },
                "required": ["restaurant_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_to_cart",
            "description": "Add a dish by its dataset ID (e.g. D0001) to the user's cart after safety validation.",
            "parameters": {
                "type": "object",
                "properties": {
                    "dish_id": {"type": "string"},
                    "quantity": {"type": ["integer", "null"], "minimum": 1, "default": 1},
                    "replace_other_restaurant": {"type": ["boolean", "null"], "default": False},
                },
                "required": ["dish_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_cart_item",
            "description": "Update quantity of an existing cart item (quantity=0 removes it).",
            "parameters": {
                "type": "object",
                "properties": {
                    "item_id": {"type": "string", "description": "Cart item UUID from view_cart"},
                    "quantity": {"type": "integer", "minimum": 0},
                },
                "required": ["item_id", "quantity"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "view_cart",
            "description": "View the user's current cart, pricing, ETA, and validation status.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "preview_order",
            "description": "Validate the cart and generate a persisted confirmation_id before placing an order.",
            "parameters": {
                "type": "object",
                "properties": {
                    "explicit_budget": {"type": ["integer", "null"], "description": "Optional explicit total budget mentioned by the user"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "place_order",
            "description": "Place an order ONLY after explicit user confirmation with a valid confirmation_id from preview_order.",
            "parameters": {
                "type": "object",
                "properties": {
                    "confirmation_id": {"type": "string"},
                    "confirm_high_value": {"type": ["boolean", "null"], "default": False},
                },
                "required": ["confirmation_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "track_order",
            "description": "Track an existing order by order_id.",
            "parameters": {
                "type": "object",
                "properties": {"order_id": {"type": "string"}},
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cancel_order",
            "description": "Cancel an eligible order (PLACED or ACCEPTED) by order_id.",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "string"},
                    "reason": {"type": ["string", "null"]},
                },
                "required": ["order_id"],
            },
        },
    },
]


def _compact_for_llm(tool_name: str, result: dict[str, Any]) -> dict[str, Any]:
    """Keep LLM tool payloads compact while preserving exact verification fields."""
    if tool_name == "search_restaurants":
        compact_restaurants = []
        for r in (result.get("restaurants") or [])[:4]:
            dishes = [
                {
                    "id": d["id"],
                    "name": d["name"],
                    "price": d["price"],
                    "delivery_fee": d.get("delivery_fee"),
                    "estimated_total": d.get("estimated_total"),
                    "veg_type": d["veg_type"],
                    "jain_friendly": d["jain_friendly"],
                    "spice_level": d["spice_level"],
                    "allergens": d["allergens"],
                    "prep_minutes": d.get("prep_minutes"),
                    "travel_minutes": d.get("travel_minutes"),
                    "eta_minutes": d.get("eta_minutes"),
                    "eta_is_estimate": d.get("eta_is_estimate"),
                    "rating": d["rating"],
                }
                for d in (r.get("matching_dishes") or [])[:5]
            ]
            compact_restaurants.append(
                {
                    "id": r["id"],
                    "name": r["name"],
                    "cuisine": r["cuisine"],
                    "rating": r["rating"],
                    "is_open": r["is_open"],
                    "distance_km": r.get("distance_km"),
                    "description": r.get("description", ""),
                    "dishes": dishes,
                }
            )
        applied = dict(result.get("applied_filters") or {})
        if applied.get("excluded_allergens") and not applied.get("allergen_disclaimer"):
            applied["allergen_disclaimer"] = build_allergen_disclaimer(
                applied.get("excluded_allergens")
            )
        return {
            "city": result.get("city"),
            "total": result.get("total"),
            "restaurants": compact_restaurants,
            "applied_filters": applied,
            **({"message": result["message"]} if result.get("message") else {}),
            **({"missing_dishes": result["missing_dishes"]} if result.get("missing_dishes") else {}),
        }
    if tool_name == "get_menu" and result.get("ok"):
        r = result.get("restaurant") or {}
        dishes = [
            {
                "id": d["id"],
                "name": d["name"],
                "price": d["price"],
                "veg_type": d["veg_type"],
                "jain_friendly": d["jain_friendly"],
                "spice_level": d["spice_level"],
                "allergens": d["allergens"],
                "eta_minutes": d.get("eta_minutes"),
                "rating": d["rating"],
                "safe": d.get("safe_for_profile", True),
            }
            for d in (result.get("dishes") or [])[:15]
        ]
        return {
            "ok": True,
            "restaurant": {
                "id": r.get("id"),
                "name": r.get("name"),
                "cuisine": r.get("cuisine"),
                "is_open": r.get("is_open"),
                "description": r.get("description", ""),
            },
            "dish_count": result.get("dish_count"),
            "dishes": dishes,
            "allergen_disclaimer": result.get("allergen_disclaimer") or build_allergen_disclaimer([]),
        }
    return result


async def execute_agent_tool(
    session: AsyncSession,
    user_id: uuid.UUID,
    profile: UserProfile,
    name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    """Execute a tool call through the shared business services."""
    # Drop explicit nulls so service defaults apply cleanly.
    clean_args = {k: v for k, v in (arguments or {}).items() if v is not None}
    try:
        if name == "search_restaurants":
            q_raw = str(clean_args.get("query") or "").strip().lower()
            if q_raw in {"spicy", "hot"}:
                clean_args.pop("query", None)
                clean_args["min_spice_level"] = max(int(clean_args.get("min_spice_level") or 0), 3)
            elif q_raw in {"very spicy", "extra spicy"}:
                clean_args.pop("query", None)
                clean_args["min_spice_level"] = max(int(clean_args.get("min_spice_level") or 0), 4)
            out = await execute_search_restaurants(session, profile, **clean_args)
            return out.model_dump()
        if name == "get_menu":
            out = await execute_get_menu(session, profile, **clean_args)
            return out.model_dump()
        if name == "add_to_cart":
            out = await execute_add_to_cart(session, user_id, profile, **clean_args)
            return out.model_dump()
        if name == "update_cart_item":
            item_id = uuid.UUID(str(clean_args["item_id"]))
            qty = int(clean_args["quantity"])
            cart = await update_cart_item_quantity(session, user_id, profile, item_id, qty)
            return {"ok": True, "cart": cart}
        if name == "view_cart":
            out = await execute_view_cart(session, user_id, profile)
            return out.model_dump()
        if name == "preview_order":
            out = await execute_preview_order(session, user_id, profile, **clean_args)
            return out.model_dump()
        if name == "place_order":
            out = await execute_place_order(session, user_id, profile, **clean_args)
            return out.model_dump()
        if name == "track_order":
            out = await execute_track_order(session, user_id, **clean_args)
            return out.model_dump()
        if name == "cancel_order":
            out = await execute_cancel_order(session, user_id, **clean_args)
            return out.model_dump()
        return {"ok": False, "error": f"Unknown tool '{name}'."}
    except (CommerceError, ValueError, KeyError, TypeError) as exc:
        msg = getattr(exc, "message", str(exc))
        code = getattr(exc, "code", "tool_error")
        return {"ok": False, "error": msg, "error_code": code}


def safe_parse_tool_args(raw_args: str | dict[str, Any] | None) -> dict[str, Any]:
    if raw_args is None:
        return {}
    if isinstance(raw_args, dict):
        return raw_args
    try:
        parsed = json.loads(raw_args)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}
