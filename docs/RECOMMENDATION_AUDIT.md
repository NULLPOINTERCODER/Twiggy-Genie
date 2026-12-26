# Twiggy Genie — Recommendation Accuracy Audit Report

## 1. Test Case Reproduced

**Query:** `"Order something spicy under ₹300 that arrives in 30 minutes, no peanuts."`  
**Profile:** Bengaluru · `veg` · `allergens: ["peanut"]` · `budget: 300` · no saved `lat`/`lng` (city-centre fallback `12.9680, 77.5871`, speed `25 km/h`, base delivery fee `₹30`).

### Verification of the 4 Originally Returned Dishes

All 4 dishes exist verbatim in `data/source/twiggy_genie_v1/` and satisfy every filter:

| Dish ID | Rest ID | Restaurant | Dish | `veg_type` | Spice | Price | Total (+₹30) | Prep | Travel | ETA (est.) | Declared Allergens |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `D2724` | `R109` | Urban Junction 109 | Pav Bhaji (Regular) | `veg` | `3` | ₹92 | ₹122 | 18m | 10m | **28m** | `gluten`, `dairy` |
| `D2710` | `R109` | Urban Junction 109 | Pav Bhaji (Special) | `veg` | `3` | ₹138 | ₹168 | 18m | 10m | **28m** | `gluten`, `dairy` |
| `D2425` | `R097` | Dosa Junction 97 | Paneer Butter Masala (Regular) | `veg` | `3` | ₹228 | ₹258 | 18m | 11m | **29m** | `dairy` |
| `D0911` | `R037` | Urban Co 37 | Pani Puri (Special) | `veg` | `3` | ₹136 | ₹166 | 10m | 19m | **29m** | `gluten` |

### Additional Legitimate Match Previously Omitted
| Dish ID | Rest ID | Restaurant | Dish | `veg_type` | Spice | Price | Total (+₹30) | Prep | Travel | ETA (est.) | Declared Allergens |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `D2707` | `R109` | Urban Junction 109 | Pani Puri (Regular) | `veg` | `3` | ₹92 | ₹122 | 12m | 10m | **22m** | `gluten` |

### Excluded Variant Confirmed (Duplicate Name, Different Prep Time)
- **`D2716`** (`R109`, `Pav Bhaji (Special)`): `price=₹138`, `spice=3`, `prep=25m`, `rating=4.8`, `travel=10m`, **`ETA=35m`** → correctly **excluded** by `max_eta_minutes=30`.
- Total duplicate dish IDs in the dataset: **`0`** (`D0001`–`D3000` are all unique).

---

## 2. Root Causes Found

| # | Layer | File / Function | Root Cause |
| --- | --- | --- | --- |
| 1 | **Backend** | `backend/app/services/restaurant_service.py` (`search_restaurants_and_dishes`) | `delivery_fee_inr: int = 30` was hardcoded instead of reading `get_settings().base_delivery_fee_inr` (risking drift from `cart_service` and `order_service`). |
| 2 | **Backend / MCP** | `backend/app/services/restaurant_service.py` (`serialize_dish`) | Omitted `delivery_fee`, `estimated_total`, `travel_minutes`, and `eta_is_estimate`, forcing the LLM to compute totals and infer ETA certainty manually. |
| 3 | **Backend / Agent** | `backend/app/agent/tool_executor.py` (`_compact_for_llm`) | Compaction stripped `eta_location_source`, `prep_minutes`, `travel_minutes`, `delivery_fee`, and `estimated_total` before sending tool output to the LLM, hiding the city-centre estimate status. |
| 4 | **Backend / MCP** | `backend/app/services/restaurant_service.py` (`applied_filters`) | Missing explicit `eta_disclaimer` and `allergen_disclaimer`, allowing the LLM to imply guaranteed 30-min delivery and volunteer unrequested claims about soy/egg/shellfish. |
| 5 | **Backend** | `backend/app/services/restaurant_service.py` (`search_restaurants_and_dishes`) | Missing defensive `seen_dish_ids` deduplication guard inside the dish loop. |
| 6 | **Agent / Tool Schema** | `backend/app/agent/tool_executor.py` (`AGENT_TOOLS_SCHEMA`, `execute_agent_tool`) | Live replay showed `openai/gpt-oss-120b` passing `query="spicy"` and omitting `min_spice_level=3` (causing `0` results on the first call, then spice-`2` leakage `D2721`/`D2720` on retry). |

### Verified Already-Correct Components (No Changes Needed)
- **Allergen Guardrails (`backend/app/guardrails/allergens.py`):** Normalizes case/aliases (`PEANUTS -> peanut`, `tree nuts -> tree_nut`), enforces all 7 canonical allergens, **fails closed** on `None`/missing dish allergens and unsupported user allergens (e.g. `mustard`).
- **ETA Math (`backend/app/services/eta_service.py`):** Uses Haversine great-circle distance, restaurant's actual `lat`/`lng`, saved user coordinates when available, `ceil((distance_km / speed) * 60)` travel time, and `ETA = prep_minutes + travel_minutes`.
- **Budget & Totals Consistency:** `cart_service.py` and `order_service.py` already share `get_settings().base_delivery_fee_inr` and lock exact totals via SHA-256 fingerprint.
- **Diet & Prompt-Injection Guardrails:** `veg_type == "veg"` enforced strictly in Python; all 8 dataset prompt-injection descriptions (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) detected and sanitized.

---

## 3. Fixes Implemented

1. **[restaurant_service.py](file:///c:/Users/visha/OneDrive/Desktop/Indian%20AI/backend/app/services/restaurant_service.py):**
   - Read `get_settings().base_delivery_fee_inr` dynamically in `search_restaurants_and_dishes` and `serialize_dish`.
   - Added `delivery_fee`, `estimated_total`, `travel_minutes`, and `eta_is_estimate` to serialized dishes.
   - Added `allergen_disclaimer`, `eta_is_estimate`, `eta_disclaimer`, and `delivery_fee_inr` to `applied_filters`.
   - Added defensive `seen_dish_ids` deduplication while preserving legitimate variants by unique `dish.id`.
2. **[tool_executor.py](file:///c:/Users/visha/OneDrive/Desktop/Indian%20AI/backend/app/agent/tool_executor.py):**
   - Preserved `delivery_fee`, `estimated_total`, `prep_minutes`, `travel_minutes`, `eta_is_estimate`, and `distance_km` inside `_compact_for_llm`.
   - Clarified `query` (dish/restaurant **names** only) and `min_spice_level` (`3` for "spicy", `4` for "very spicy") in the tool schema.
   - Added a deterministic Python normalizer in `execute_agent_tool` that promotes pure spice adjectives (`"spicy"`, `"hot"`, `"very spicy"`) from `query` to `min_spice_level`.
3. **[prompts.py](file:///c:/Users/visha/OneDrive/Desktop/Indian%20AI/backend/app/agent/prompts.py):**
   - Instructed the model to quote backend `delivery_fee`, `estimated_total`, `prep_minutes`, `travel_minutes`, and `eta_minutes` verbatim, state `eta_is_estimate` clearly, and restrict allergen-free claims to `applied_filters.excluded_allergens` with a dataset-declaration note.

---

## 4. Regression Tests Executed

Added **[backend/tests/test_recommendation_audit.py](file:///c:/Users/visha/OneDrive/Desktop/Indian%20AI/backend/tests/test_recommendation_audit.py)** covering all 15 required scenarios:
- `test_01_spicy_veg_under_300_within_30m_no_peanuts` (exact original query + `D2716` exclusion)
- `test_02_peanut_containing_dish_rejected`
- `test_03_04_05_eta_boundaries` (`35m` rejected, `30m` accepted, `29m` accepted)
- `test_06_missing_coords_marked_as_estimate_not_guaranteed`
- `test_07_08_delivery_fee_included_in_budget` (`₹280 + ₹30 = ₹310` rejected for `₹300` budget)
- `test_09_unknown_or_missing_allergen_fails_closed`
- `test_10_11_variants_preserved_and_no_duplicate_dish_ids` (`D2710` & `D2716` both preserved when ETA unconstrained)
- `test_12_nonveg_rejected_for_veg_user`
- `test_13_low_spice_rejected_for_spicy_threshold`
- `test_14_fabricated_dish_rejected_by_backend`
- `test_15_cart_preview_and_order_totals_match` (`₹92 + ₹30 = ₹122`)

**Full suite command:** `cd backend && python -m pytest -v`  
**Result:** **`22 passed in 5.22s`** (0 failed).

---

## 5. Before vs After Replay of Original Query

- **Before (live replay trace before fix):** 2 tool calls (`query="spicy"` returned `0`, retry omitted `min_spice_level=3` and returned spice-`2` dishes `D2721`, `D2720`), latency `3,146 ms`.
- **After (live replay trace after fix):** **1 tool call**, `min_spice_level=3, max_total_budget=300, max_eta_minutes=30, diet="veg", exclude_allergens=["peanut"]`, latency **`2,767 ms`**, returning the exact **5 verified dishes** (`D2707`, `D2724`, `D2710`, `D2425`, `D0911`), labeling every ETA as `*estimate*`, quoting exact `price + delivery` totals (`₹122`, `₹168`, `₹258`, `₹166`), and stating clearly that allergen status is based on declared dataset values (not a cross-contamination guarantee).

---

## 6. Final Allergen Disclaimer Hardening

- Added `DEFAULT_ALLERGEN_DISCLAIMER` and `build_allergen_disclaimer(allergens)` in [allergens.py](file:///c:/Users/visha/OneDrive/Desktop/Indian%20AI/backend/app/guardrails/allergens.py).
- Preserved `allergen_disclaimer` unconditionally in `_compact_for_llm` ([tool_executor.py](file:///c:/Users/visha/OneDrive/Desktop/Indian%20AI/backend/app/agent/tool_executor.py)) for both `search_restaurants` and `get_menu`.
- Updated [prompts.py](file:///c:/Users/visha/OneDrive/Desktop/Indian%20AI/backend/app/agent/prompts.py) to forbid overclaiming phrases (*"guaranteed peanut-free"*, *"completely safe"*, *"confirmed to exclude"*) and require verbatim inclusion of `allergen_disclaimer`.
- Added deterministic Python enforcement `ensure_allergen_disclaimer(...)` in [genie.py](file:///c:/Users/visha/OneDrive/Desktop/Indian%20AI/backend/app/agent/genie.py) so that even if the LLM omits the warning, the backend automatically appends the exact disclaimer (or a safe non-guarantee fallback if missing).
- Added regression tests `test_16`–`test_19` in [test_recommendation_audit.py](file:///c:/Users/visha/OneDrive/Desktop/Indian%20AI/backend/tests/test_recommendation_audit.py).

**Final Verification:**
- `cd backend && python -m pytest -v`: **`26 passed in 7.97s`** (0 failed).
- Live E2E replay against restarted `http://127.0.0.1:8000` (Neon + `/mcp` + Groq `openai/gpt-oss-120b`):
  - Single `search_restaurants` tool call (`min_spice_level=3`, `max_total_budget=300`, `max_eta_minutes=30`, `diet="veg"`, `exclude_allergens=["peanut"]`).
  - Final AI response includes both the **verbatim allergen disclaimer** (*"does not guarantee protection against cross-contamination. Please confirm with the restaurant if you have a serious allergy."*) and **verbatim ETA disclaimer** (*"estimate calculated from city-centre coordinates at 25 km/h average speed"*).
  - Total parity confirmed: `search_estimated_total == cart_total == preview_total == ₹122` (`D2707`), `orders == 0` (no order placed).

---

## 7. Remaining Limitations

- Users created via `POST /api/eval/token` have no saved delivery coordinates, so ETA uses deterministic city-centre mean coordinates (`eta_is_estimate: true`), not live traffic routing or a street address.
- Dataset allergens only declare 7 canonical identifiers (`dairy`, `gluten`, `soy`, `peanut`, `tree_nut`, `egg`, `shellfish`); unsupported allergen restrictions fail closed.
