# Twiggy Genie — System Architecture

## 1. High-Level Architecture Diagram

```mermaid
flowchart LR
    U["User / Evaluator"] --> WEB["React + Vite + TS\n(Vercel)"]
    U --> MCPC["External MCP Client\n(Inspector / Cursor / Claude)"]
    WEB -->|"REST + SSE (/api/*)"| API["FastAPI Backend\n(Render Docker)"]
    MCPC -->|"Streamable HTTP + Bearer (/mcp)"| MCP["MCPServer (MCP SDK v2)\n8 Typed Tools"]
    API --> SVC["Shared Commerce Services\n+ Python Safety Guardrails"]
    MCP --> SVC
    API --> AGENT["Genie Agent\n(Groq Tool-Calling Loop)"]
    AGENT --> CACHE["TTL Search Cache\n(Profile-Scoped)"]
    AGENT --> SVC
    AGENT --> GROQ["Groq API\n(openai/gpt-oss-120b\n+ whisper-large-v3-turbo)"]
    SVC --> DB[("Neon Serverless\nPostgreSQL 18")]
    SIM["DB-Backed Order Simulator\n(Recoverable Worker)"] --> DB
```

---

## 2. Core Components

1. **Commerce REST API (`backend/app/api/`)**
   - Auth: `POST /api/auth/signup`, `POST /api/auth/login`, `GET /api/auth/me`, `PUT /api/auth/profile` (Argon2 + JWT HS256).
   - Evaluation contract: `POST /api/eval/token` creates a fresh isolated user + profile on every call and returns strictly `{"token": "twg_eval_..."}`.
   - Restaurants & menus (`R001`–`R120`, `D0001`–`D3000` preserved verbatim), cart CRUD, order preview/create/track/cancel, SSE chat (`/api/chat`), conversations, and voice transcription (`/api/voice/transcribe` via Groq Whisper).

2. **Remote Streamable HTTP MCP Server (`backend/app/mcp_server/`)**
   - Official **MCP Python SDK v2 (`mcp 2.4.1`, `MCPServer`)**, mounted at `/mcp` with trailing-slash normalization (avoids `307` redirects dropping `Authorization` headers).
   - Stateless Streamable HTTP transport (`stateless_http=True`, `json_response=True`) with Bearer authentication via `TwiggyTokenVerifier` (supports both JWTs and SHA-256-hashed opaque eval tokens).
   - Exposes **exactly 8 required tools**: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.

3. **Python Safety Guardrails (`backend/app/guardrails/`)**
   - **Diet (`diet.py`):** Strict `veg`, `jain`, `eggetarian`, `nonveg` enforcement; profile restrictions can never be loosened.
   - **Allergens (`allergens.py`):** Canonical matching across `dairy`, `gluten`, `soy`, `peanut`, `tree_nut`, `egg`, `shellfish` + alias normalization + fail-closed checks when dish metadata is `NULL` or an unsupported allergen is requested. Also builds the mandatory non-guarantee `allergen_disclaimer`.
   - **Dish Intent (`dish_intent.py`):** Phrase-aware matching, multi-dish splitting (`"Paneer butter masala - Veg korma"`), controlled synonyms (`prawn` ↔ `shrimp`), shellfish dish-name safeguard (`prawn`, `shrimp`, `crab`, `lobster`), restaurant-name bypass prevention (`"Dosa House"` ≠ all items match `"dosa"`), and diet extraction across clarification turns.
   - **Budget (`budget.py`):** Always includes the `₹30` delivery fee; flags orders `> ₹2,000` for mandatory second confirmation.
   - **Prompt Injection (`prompt_injection.py`):** Detects and strips instruction-hijacking directives from untrusted restaurant descriptions (all 8 injection records: `R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`).

4. **Groq Genie Agent (`backend/app/agent/`)**
   - Official `groq` Python SDK (`AsyncGroq`) with retries, timeouts, configurable `GROQ_MODEL`, max tool-call limits, compact tool payloads (`_compact_for_llm`), and token/cost accounting.
   - Streams SSE events (`conversation`, `tool_call_started`, `tool_call_completed`, `tool_call_failed`, `search_results`, `cart_updated`, `order_preview_created`, `order_placed`, `assistant_text`, `done`, `error`).
   - Deterministic `ensure_allergen_disclaimer(...)` post-check guarantees allergen disclaimers can never be omitted by the LLM.

5. **Order Confirmation & Lifecycle Simulator**
   - `preview_order` persists a CSPRNG `confirmation_id`, `cart_version`, SHA-256 `cart_fingerprint`, total, ETA, and expiry.
   - `place_order` executes atomically inside a PostgreSQL transaction using `SELECT ... FOR UPDATE` row locks on confirmation, cart, and restaurant rows (verified under concurrent race test: `ok=1, rejected=1`).
   - Recoverable DB-backed simulator advances `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` via `next_transition_at` with `FOR UPDATE SKIP LOCKED`, recording every step in `order_status_history` and halting on `CANCELLED`.

6. **Profile-Scoped TTL Search Cache (`backend/app/services/search_cache.py`)**
   - Bounded in-memory LRU/TTL cache keyed by `(normalized_message, city, diet, sorted_allergens, default_budget, rounded_lat, rounded_lng)`.
   - Serves repeated read-only search queries with `0` Groq API calls and `$0.00` token cost. Never caches mutating or contextual commands (`add`, `cart`, `preview`, `confirm`, `place`, `cancel`, `make it two`, etc.).

---

## 3. Data Model (13 Tables + `alembic_version`)

```mermaid
erDiagram
    users ||--|| user_profiles : has
    users ||--o{ evaluation_tokens : owns
    users ||--o| carts : has
    users ||--o{ orders : places
    users ||--o{ conversations : owns
    restaurants ||--o{ dishes : serves
    carts ||--o{ cart_items : contains
    dishes ||--o{ cart_items : references
    orders ||--o{ order_items : snapshots
    orders ||--o{ order_status_history : logs
    conversations ||--o{ conversation_messages : contains
```

| Table | Primary Key | Purpose |
| --- | --- | --- |
| `users` | UUID | Account email, Argon2 password hash (nullable for eval-only), `is_eval` flag. |
| `user_profiles` | UUID | `city`, `diet`, `allergens` (`TEXT[]`), `default_budget`, `address`, optional `latitude`/`longitude`. |
| `evaluation_tokens` | UUID | SHA-256 hash of opaque `twg_eval_...` bearer tokens, prefix, optional expiry/revocation. |
| `restaurants` | VARCHAR (`R001`–`R120`) | Preserved dataset IDs, `city`, `cuisine`, `description` (verbatim), `lat`, `lng`, `rating`, `open_hours`, `is_open`, `price_band`. |
| `dishes` | VARCHAR (`D0001`–`D3000`) | Preserved dataset IDs, FK `restaurant_id`, `name`, `veg_type`, `jain_friendly`, `spice_level` (`0–5`), `allergens` (`TEXT[]`), `price`, `prep_minutes`, `rating`. |
| `carts` / `cart_items` | UUID | Single active cart per user, `version` integer for optimistic fingerprinting, unique `(cart_id, dish_id)`. |
| `order_confirmations` | UUID | Single-use CSPRNG `confirmation_id`, `cart_version`, SHA-256 `cart_fingerprint`, `high_value_requires_reconfirm`, `expires_at`, `used_at`. |
| `orders` / `order_items` | UUID | Immutable item/price/diet/allergen snapshots, `status`, `eta_minutes`, `eta_location_source`, `next_transition_at` (indexed). |
| `order_status_history` | UUID | Audit trail of every lifecycle transition. |
| `conversations` / `conversation_messages` | UUID | Persisted multi-turn user, assistant, and tool messages (`tool_calls_json`). |

---

## 4. Key Design Trade-offs

| Decision | Chosen Approach | Trade-off |
| --- | --- | --- |
| **REST + MCP hosting** | Mounted MCP at `/mcp` inside the single FastAPI service | Simplifies deployment, shared DB pool, and free-tier Render hosting; couples MCP scaling with REST API scaling. |
| **MCP transport mode** | `stateless_http=True`, `json_response=True` | Eliminates sticky-session issues on serverless/container hosts and works cleanly with Inspector/Cursor/curl; no server-initiated push over idle GET streams. |
| **Search cache** | Bounded in-memory LRU/TTL cache per process | Zero extra infrastructure or Redis cost and instant cache hits; not shared across multiple workers or restarts. |
| **ETA fallback for eval users** | Deterministic city-centre mean coordinates (`eta_is_estimate: true`) | Allows immediate ETA calculation for the 4-field `POST /api/eval/token` contract without fabricating user addresses; less precise than street-level routing or live traffic. |
| **Wall-clock `open_hours`** | `is_open` always enforced; clock gating controlled by `ENFORCE_OPEN_HOURS_CLOCK=false` | Prevents automated evaluations run at arbitrary times (e.g., 3 AM IST) from falsely failing on the 111 open restaurants. |
| **Allergen safety** | Fail-closed on `NULL`/unknown allergens + shellfish name check + mandatory post-check disclaimer | Guarantees safety never depends on LLM wording; unsupported allergen restrictions return no dishes rather than guessing. |
| **Offline test DB compatibility** | `ARRAY(Text).with_variant(JSON(), "sqlite")` | Runs all 45 pytest tests and 40-intent evals fast and offline without touching Neon; production still uses native PostgreSQL `TEXT[]`. |
| **No HTTP rate limiter yet** | Relies on upstream Groq limits (`8,000 TPM / 100 RPD`) | Keeps MVP dependencies minimal; adding `slowapi` or reverse-proxy rate limits is recommended before high-traffic production use. |
