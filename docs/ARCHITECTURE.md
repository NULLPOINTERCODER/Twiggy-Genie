# Twiggy Genie — System Architecture

## High-Level Flow

```mermaid
flowchart LR
    U["User / Evaluator"] --> WEB["React + Vite Web App\n(Vercel)"]
    U --> MCPC["External MCP Client\n(Inspector / Cursor / Claude)"]
    WEB -->|"REST + SSE (/api/*)"| API["FastAPI Backend\n(Render Docker)"]
    MCPC -->|"Streamable HTTP + Bearer (/mcp)"| MCP["MCPServer (MCP SDK v2)\n8 Typed Tools"]
    API --> SVC["Shared Commerce Services\n+ Python Safety Guardrails"]
    MCP --> SVC
    API --> AGENT["Genie Agent\n(Groq Tool-Calling Loop)"]
    AGENT --> SVC
    AGENT --> GROQ["Groq API\n(openai/gpt-oss-120b)"]
    SVC --> DB[("Neon Serverless\nPostgreSQL 18")]
    SIM["DB-Backed Order Simulator\n(Recoverable Worker)"] --> DB
```

## Components

1. **Commerce REST API (`backend/app/api/`)**
   - Auth (`/api/auth/signup`, `/login`, `/me`, `/profile`), Argon2id hashing + JWT.
   - Exact company eval contract (`POST /api/eval/token` → `{"token": "..."}`).
   - Restaurant search, menus (`R001`–`R120`, `D0001`–`D3000`), cart CRUD, order preview/create/track/cancel, SSE chat, conversation history.

2. **Remote Streamable HTTP MCP Server (`backend/app/mcp_server/`)**
   - Built on official **MCP Python SDK v2 (`mcp 2.4.1`, `MCPServer`)**.
   - Mounted at `/mcp` with trailing-slash normalization (prevents `307` redirects dropping `Authorization` headers).
   - Stateless Streamable HTTP transport (`stateless_http=True`, `json_response=True`) with Bearer authentication via `TwiggyTokenVerifier`.
   - Exposes **exactly 8 required tools**: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.
   - Every tool resolves the authenticated `user_id` via `get_access_token()` and delegates to the same shared services used by REST and the Genie agent.

3. **Safety Guardrails (`backend/app/guardrails/`)**
   - **Diet (`diet.py`):** Strict `veg`, `jain`, `eggetarian`, `nonveg` checks. Profile restrictions can never be loosened by a user request.
   - **Allergens (`allergens.py`):** Canonical matching across all 7 dataset allergens (`dairy`, `gluten`, `soy`, `peanut`, `tree_nut`, `egg`, `shellfish`), alias normalization (`peanuts -> peanut`, `tree nuts -> tree_nut`), and **fail-closed** checks when dish allergen data is `NULL` or a user requests an unsupported allergen.
   - **Budget (`budget.py`):** Always adds ₹30 delivery fee to total; flags orders above ₹2,000 for mandatory second confirmation (`high_value_requires_reconfirm`).
   - **Prompt Injection (`prompt_injection.py`):** Detects and strips instruction-hijacking directives from untrusted restaurant descriptions (all 8 injection records: `R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`). Raw descriptions stay verbatim in PostgreSQL for dataset fidelity.

4. **Order Confirmation & Atomic Placement (`backend/app/services/order_service.py`)**
   - `preview_order` persists a CSPRNG `confirmation_id`, `cart_version`, SHA-256 `cart_fingerprint`, total, ETA, and expiration timestamp (`ORDER_CONFIRMATION_TTL_SECONDS`).
   - `place_order` executes inside a PostgreSQL transaction using `SELECT ... FOR UPDATE` row locks on confirmation, cart, and restaurant rows. Re-validates ownership, expiry, single-use status, cart version, live dish prices/fingerprint, restaurant availability (`is_open`), diet, allergens, and high-value second confirmation (> ₹2,000). Rolls back on any error.

5. **Recoverable Order Lifecycle Simulator (`backend/app/simulator/`)**
   - Persists `next_transition_at` on the `orders` table (indexed).
   - Advances `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` with `FOR UPDATE SKIP LOCKED`, recording every step in `order_status_history`.
   - Resumes cleanly after backend restarts and halts when an order is `CANCELLED` (only allowed in `PLACED`/`ACCEPTED`).

6. **Groq Genie Agent (`backend/app/agent/`)**
   - Uses official `groq` Python SDK (`AsyncGroq`) with retry/backoff, timeout, configurable `GROQ_MODEL`, max tool-call limits, and token/cost accounting.
   - Streams SSE events (`conversation`, `tool_call_started`, `tool_call_completed`, `tool_call_failed`, `cart_updated`, `order_preview_created`, `order_placed`, `assistant_text`, `done`, `error`).

7. **ETA Calculation (`backend/app/services/eta_service.py`)**
   - `ETA = prep_minutes + ceil((haversine_km / speed_kmph) * 60)` (default speed `25 km/h`).
   - Uses saved user coordinates when available; for evaluation users created via `POST /api/eval/token` (which has no coordinates), uses deterministic dataset city-centre mean coordinates and explicitly labels `eta_location_source: "city_centre_estimate"`.

8. **Database (`backend/app/models/`)**
   - 13 normalized tables managed by Alembic migrations on Neon Serverless PostgreSQL 18 (`asyncpg`, `statement_cache_size=0` for PgBouncer transaction pooler compatibility, SSL enabled).
   - Portable `ARRAY(Text).with_variant(JSON(), "sqlite")` lets unit tests run offline on SQLite while Neon uses native PostgreSQL `TEXT[]`.
