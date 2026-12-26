# Twiggy Genie — REST & MCP API Reference

Base URL (local): `http://localhost:8000`
Authentication: `Authorization: Bearer <jwt_or_eval_token>`

## Health
- `GET /health` — Verifies database connectivity, MCP endpoint path, and Groq configuration status.

## Authentication & Profile
- `POST /api/auth/signup` — Create user account + profile. Returns `{access_token, token_type, user}`.
- `POST /api/auth/login` — Authenticate with email/password (Argon2). Returns `{access_token, token_type, user}`.
- `GET /api/auth/me` — Return authenticated user and profile.
- `PUT /api/auth/profile` — Update address, city, lat/lng, diet, allergens, or default budget.

## Exact Company Evaluation Token Contract
- `POST /api/eval/token`
  - Request: `{"diet": "veg|jain|eggetarian|nonveg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}`
  - Response: `{"token": "twg_eval_..."}` *(exact single-key response; creates a fresh isolated user every call)*

## Restaurants & Menus
- `GET /api/restaurants` — Query params: `city`, `query`, `cuisine`, `diet`, `veg_type`, `jain_friendly`, `min_rating`, `max_price`, `max_total_budget`, `max_eta_minutes`, `min_spice_level`, `max_spice_level`, `exclude_allergens`, `include_closed`, `limit`, `offset`.
- `GET /api/restaurants/{restaurant_id}` — Restaurant detail (e.g. `R001`).
- `GET /api/restaurants/{restaurant_id}/menu` — Full 25-dish menu with `cuisine` joined and profile safety annotations.

## Cart
- `GET /api/cart`
- `POST /api/cart/items` — `{"dish_id": "D0001", "quantity": 1, "replace_other_restaurant": false}`
- `PUT /api/cart/items/{item_id}` — `{"quantity": 2}` (`0` removes item)
- `DELETE /api/cart/items/{item_id}`
- `DELETE /api/cart`

## Orders
- `POST /api/orders/preview` — Optional `{"explicit_budget": 300}`. Persists single-use `confirmation_id`.
- `POST /api/orders` — `{"confirmation_id": "cfm_...", "confirm_high_value": false}`
- `GET /api/orders`
- `GET /api/orders/{order_id}`
- `POST /api/orders/{order_id}/cancel` — Optional `{"reason": "..."}`

## Chat & Conversations
- `POST /api/chat` — `{"message": "...", "conversation_id": "..."}` → `text/event-stream` (SSE).
- `GET /api/conversations`
- `GET /api/conversations/{conversation_id}`
- `DELETE /api/conversations/{conversation_id}`

## Remote MCP Endpoint (`POST /mcp`)
Transport: Streamable HTTP · Auth: `Authorization: Bearer <token>`

Exact 8 tools:
1. `search_restaurants`
2. `get_menu`
3. `add_to_cart`
4. `view_cart`
5. `preview_order`
6. `place_order`
7. `track_order`
8. `cancel_order`
