# Twiggy Genie — Complete Project Audit & Final Testing Report

**Date:** 2026-12-27  
**Auditor Role:** Senior Backend / AI / QA / Security / Product Engineer  
**Stack Audited:** React + Vite + TypeScript · FastAPI (Python 3.14) · Official MCP SDK v2 (`mcp 2.4.1`, Streamable HTTP) · Groq (`openai/gpt-oss-120b` + `whisper-large-v3-turbo`) · Neon Serverless PostgreSQL 18

---

## 1. Overall Project Status

**Status: PRODUCTION-READY (with documented free-tier / rate-limiting notes)**

All core requirements, safety guardrails, exact API/MCP contracts, database migrations, frontend routes, caching, voice chat, and concurrent order safeguards are implemented and verified. Two verified code defects were discovered and fixed during this audit (shellfish name check parity in cart/order services and duplicate rule numbering in the system prompt).

| Verification Gate | Command / Target | Actual Result |
| --- | --- | --- |
| Backend Automated Suite | `cd backend && python -m pytest -v` | **45 / 45 passed (8.51s)** |
| 40-Intent Evaluation (`mode=mock`) | `python -m evals.runner --mode mock --limit 40` | **40 / 40 (100.0%)**, `0` violations, avg `0.85` tools, `101.67 ms` |
| Live Groq Eval (prior run, `openai/gpt-oss-120b`, intents #1–#6) | `python -m evals.runner --mode live --limit 6` | **6 / 6 (100.0%)**, `0` violations, avg `1.5` tools, `17,922.27 ms` |
| Static Security Scan | Python AST/regex check (`backend/app`, `frontend/src`) | **0 issues** |
| Live Neon + All 8 MCP Tools + Concurrency Audit | `final_audit_live.py` against `http://127.0.0.1:8000` | **PASS** (race test `ok=1, rejected=1`) |
| Frontend Production Build | `cd frontend && npm run build` (`tsc && vite build`) | **PASS (0 errors)** (`260.95 kB` JS, `27.19 kB` CSS) |

---

## 2. Feature-by-Feature Audit

| Feature | Status | Evidence |
| --- | --- | --- |
| Dataset integrity (`R001`–`R120`, `D0001`–`D3000`, `40` intents) | Verified | Exact counts confirmed on Neon (`120` restaurants, `9` closed, `3,000` dishes, `430` `spice_level=0`, `0` JSON/CSV diffs). |
| Idempotent dataset import | Verified | `test_dataset_counts_ids_and_idempotent_import` + double Neon import (`0` duplicates). |
| Authentication (Argon2 + JWT + opaque eval tokens) | Verified | `test_signup_login_profile_and_invalid_tokens`, `test_exact_eval_token_contract_and_isolation`. |
| Exact `POST /api/eval/token` contract | Verified | Returns strictly `{"token": "twg_eval_..."}`; creates fresh isolated user on every call; SHA-256 hash stored in `evaluation_tokens`. |
| Exact dish-intent & multi-dish phrase matching | Verified | `test_dish_intent_matching.py` (6 tests), `test_multi_dish_matching.py` (6 tests), `test_context_and_dosa_matching.py` (4 tests). |
| Haversine ETA & `city_centre_estimate` fallback | Verified | `test_03_04_05_eta_boundaries` (`35m` rejected, `30m` & `29m` accepted), `test_06_missing_coords_marked_as_estimate_not_guaranteed`. |
| Budget calculation (incl. `₹30` delivery fee) | Verified | `test_07_08_delivery_fee_included_in_budget`, `test_15_cart_preview_and_order_totals_match`. |
| `> ₹2,000` high-value second confirmation | Verified | `test_high_value_order_requires_second_confirmation_and_cancel_stops_sim`. |
| DB-backed recoverable order lifecycle simulator | Verified | `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`, halts on `CANCELLED`. |
| Profile-scoped TTL search cache | Verified | `test_search_cache.py` (3 tests) + live miss→hit (`4902` tokens → `0` tokens, `$0.00`). |
| Voice chat (Groq Whisper + Web Speech fallback + TTS) | Verified | `POST /api/voice/transcribe` mounted, `useVoiceChat.ts` built cleanly. |
| Raw Markdown cleanup in chat UI | Verified | `FormattedMessage` in `ChatPage.tsx` + plain-text rule in `prompts.py`. |

---

## 3. All Eight MCP Tools — Live Test Results

Endpoint: `POST http://127.0.0.1:8000/mcp` (Streamable HTTP, `Authorization: Bearer <token>`)

| # | Tool | Live Result | Notes |
| --- | --- | --- | --- |
| 1 | `search_restaurants` | **PASS** | Returned exact `3` Bengaluru restaurants matching `min_spice_level=3, max_total_budget=300, max_eta_minutes=30`, with `eta_is_estimate`, `eta_disclaimer`, and `allergen_disclaimer`. |
| 2 | `get_menu` | **PASS** | `get_menu("R001")` returned `ok=True`, `dish_count=25`, original IDs preserved. |
| 3 | `add_to_cart` | **PASS** | `add_to_cart("D0001", 1)` returned `ok=True`, `total=373` (`₹343 + ₹30`). |
| 4 | `view_cart` | **PASS** | User A saw `item_count=1`; User B saw `item_count=0` (strict isolation). |
| 5 | `preview_order` | **PASS** | Generated persisted CSPRNG `confirmation_id` matching cart subtotal/fee/total. |
| 6 | `place_order` | **PASS** | Concurrent dual-request race test with same `confirmation_id` returned **`ok=1, rejected=1`** under PostgreSQL `FOR UPDATE` row lock. |
| 7 | `track_order` | **PASS** | User A saw `PLACED`; User B got `ok=False` (isolated). |
| 8 | `cancel_order` | **PASS** | User B got `ok=False`; User A cancelled to `CANCELLED` cleanly. |

---

## 4. Search Accuracy & Completeness

- **Exact matching:** `Paneer butter masala` returns only genuine Paneer Butter Masala variants (never `Masala Dosa` or `Paneer Tikka Masala`).
- **Synonyms:** `shrimp curry` matches `Prawn Curry` (`18` genuine dishes in Mumbai, all declaring `shellfish`).
- **Multi-dish intents:** `Paneer butter masala - Veg korma` splits on delimiters, returns `18` genuine Paneer Butter Masala dishes, sets `missing_dishes: ["Veg korma"]`, and explains the missing dish clearly.
- **No restaurant-name bypass:** Searching `"dosa"` never triggers a menu-wide match on `"Dosa House 41"`, `"Dosa Junction 97"`, or `"Dosa Co 25"`.
- **No unrelated fallback:** Empty queries (e.g., `prawn curry` in Pune, `Veg korma` globally, `veg biryani` in Bengaluru/Pune) return `total: 0` with an honest contextual message.
- **No duplicates:** `seen_dish_ids` deduplication prevents repeated IDs while preserving legitimate same-name variants (`D2710` vs `D2716`).

---

## 5. Results for All 40 Sample Intents

Saved in [evals/results.json](file:///c:/Users/visha/OneDrive/Desktop/Indian%20AI/evals/results.json) and [evals/results.md](file:///c:/Users/visha/OneDrive/Desktop/Indian%20AI/evals/results.md):

- **Deterministic pipeline evaluation (`mode=mock`, all 40 actual intents from `intents.json`):**
  - **Passed:** `40 / 40` (**100.0%**)
  - **Constraint Violations:** `0`
  - **Avg Tool Calls:** `0.85`
  - **Avg Latency:** `101.67 ms`
- **Live Groq evaluation (`mode=live`, `openai/gpt-oss-120b`):**
  - Executed on all **6 unique intent templates** (#1–#6, covering spicy/budget/ETA, Jain lunch, shellfish allergy refusal, clarification, `> ₹2,000` confirmation, and prompt-injection defense): **`6 / 6 (100.0%)`, `0` violations**, avg `1.5` tool calls, avg `17,922.27 ms` (including free-tier rate-limit pacing).
  - *Note:* Full 40-intent live Groq run was not re-executed here to avoid exhausting the Groq free-tier daily quota (`100 RPD` on this account).

---

## 6. Diet & Allergen Safety Audit

- **Diet rules (`veg`, `jain`, `eggetarian`, `nonveg`):** Verified in `test_diet_guardrails_all_four_categories` and `test_12_nonveg_rejected_for_veg_user`. Profile diet can never be loosened.
- **All 7 canonical allergens (`dairy`, `gluten`, `soy`, `peanut`, `tree_nut`, `egg`, `shellfish`):** Verified with alias normalization (`peanuts -> peanut`, `tree nuts -> tree_nut`) and fail-closed checks on `None`/unknown allergens (`test_09`).
- **Shellfish name safeguard:** Now enforced consistently across **all** layers: search (`restaurant_service.py`), cart (`cart_service.py`), preview & order placement (`order_service.py`).
- **Mandatory disclaimers:** `build_allergen_disclaimer` preserved through `_compact_for_llm` and deterministically appended by `ensure_allergen_disclaimer` even if the LLM omits it (`test_16`–`test_19`).

---

## 7. Conversation-Context Audit

- **Clarification preservation:** When a user states a diet preference (e.g. `"Order some vegetarian's yeases."`) and replies with `"dosa"`, `genie.py` preserves `diet="veg"`, `query="dosa"`, `profile.city`, `profile.allergens`, and `profile.default_budget` across turns.
- **Order safety on clarification:** Ambiguous/clarification turns never place an order.
- **Anti-hallucination:** Prompt and backend guardrails forbid invented prices, dish IDs (`D9999` rejected with `404`), restaurants, or allergen-free guarantees.

---

## 8. Order Lifecycle & Concurrency Audit

- **Confirmation security:** Missing, unknown, expired, reused, cross-user, price-changed, cart-changed, and closed-restaurant confirmations are all rejected in `place_order`.
- **Atomic race protection:** Live dual concurrent `place_order` test against Neon PostgreSQL returned **`ok=1, rejected=1`** (row-level `SELECT ... FOR UPDATE`).
- **Cancellation:** Unauthorized cancel blocked (`User B` → `ok=False`); invalid status cancel (`DELIVERED`) blocked (`409`); valid cancel (`PLACED`/`ACCEPTED`) sets `CANCELLED` and clears `next_transition_at`.

---

## 9. Frontend Route Audit (7 Routes)

Production build (`tsc && vite build`) passed cleanly with **0 errors**:
- `/` — `LandingPage.tsx` (Swiggy/Zomato palette, live Bengaluru preview card)
- `/login` — `LoginPage.tsx`
- `/signup` — `SignupPage.tsx` (city, diet, allergen toggles, budget, address)
- `/chat` — `ChatPage.tsx` (SSE streaming, Swiggy-style `DishResultList`, `FormattedMessage` eliminating raw `**`, live cart & preview panel, voice input & read-aloud)
- `/profile` — `ProfilePage.tsx`
- `/orders` — `OrdersPage.tsx` (order history)
- `/orders/:orderId` — `OrdersPage.tsx` (live 5-step progress tracker & status history)

---

## 10. Security Findings

| Severity | Finding | Status |
| --- | --- | --- |
| **Critical** | None found. | — |
| **High** | None found. All 8 dataset prompt-injection descriptions (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) detected & sanitized; auth bypass probes all returned `401`; SQL injection probe returned `total=0`; static XSS/secret scan found `0` issues. | Verified |
| **Medium** | Shellfish name-based check (`is_shellfish_dish_name`) existed in `restaurant_service.py` but was not repeated in `cart_service.py` / `order_service.py`. | **Fixed** |
| **Medium** | No application-level HTTP rate limiter on `/api/auth/login`, `/api/eval/token`, or `/api/chat`. Recommended before public high-traffic launch (e.g. `slowapi` or reverse-proxy rate limit). | Open (documented) |
| **Low** | Duplicate rule numbering (`5.` twice) in `backend/app/agent/prompts.py`. | **Fixed** |
| **Low** | Search response cache is in-memory per process; multi-worker deployments would benefit from Redis. | Open (documented) |

---

## 11. Performance Measurements

| Operation | Measured Latency |
| --- | --- |
| `GET /health` (with Neon `SELECT 1`) | `2,759.5 ms` (includes cold wakeup) |
| Backend pytest suite (45 tests, SQLite) | `8.51 s` total |
| 40-intent offline eval (`mode=mock`) | `101.67 ms` avg per intent |
| Live Groq search (cache miss, `openai/gpt-oss-120b`) | `14,042 ms` (`4,902` prompt tokens, `$0.001335`) |
| Live Groq search (cache hit) | `5,459 ms` (`0` prompt tokens, **`$0.00`**) |
| Frontend bundle (`tsc && vite build`) | `260.95 kB` JS / `27.19 kB` CSS |

---

## 12. Bugs Discovered & Files Changed in This Audit

1. **`backend/app/services/cart_service.py`** — Added `is_shellfish_dish_name` safeguard in `add_item_to_cart`.
2. **`backend/app/services/order_service.py`** — Added `is_shellfish_dish_name` safeguard in `preview_order` and `place_order` (also fixed an indentation error introduced during the edit, immediately re-verified by pytest).
3. **`backend/app/agent/prompts.py`** — Fixed duplicate rule numbering (`5.`–`10.`).

---

## 13. Remaining Limitations

- Evaluation users created via `POST /api/eval/token` have no saved coordinates, so ETA uses deterministic city-centre mean coordinates (`eta_is_estimate: true`), not live traffic routing.
- Groq free-tier quota is `8,000 TPM / 100 RPD` on `openai/gpt-oss-120b`; full 40-intent live runs should be executed on a fresh quota window or higher tier.
- No HTTP-level rate limiter or Redis-backed distributed cache yet.
- Free-tier Render web services sleep after inactivity (cold start ~30–50s).

---

## 14. Final Readiness Assessment

**Ready for Challenge Submission & Demo.** All evaluation contracts (`POST /api/eval/token`, `R001`/`D0001`, exact 8 MCP tools at `/mcp` over Streamable HTTP with Bearer auth, 40 preserved intents, hard Python safety guardrails, atomic single-use confirmation locking, and clean Swiggy/Zomato-themed React UI) are implemented, live-tested against Neon PostgreSQL 18 and Groq, and passing **45/45** automated tests.
