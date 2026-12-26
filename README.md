# Twiggy Genie — AI Food Ordering Platform over MCP

**India AI Open – Round 2 – AI Engineer (Build)**

Twiggy Genie is a full-stack, security-hardened AI food ordering platform built with **FastAPI**, **Neon Serverless PostgreSQL**, the **official MCP Python SDK v2 (Streamable HTTP)**, **Groq tool-calling**, and a **React + TypeScript + Tailwind CSS** web application.

The same backend business services and Python-level safety guardrails power:
1. **Twiggy Commerce REST API** (`/api/*`)
2. **Twiggy Remote MCP Server** (`/mcp`)
3. **Genie AI Assistant** (streaming SSE chat over `/api/chat`)

---

## Key Features

- **Exact Company Dataset (`Twiggy Genie v1`):** 120 restaurants (`R001`–`R120`), 3,000 dishes (`D0001`–`D3000`, 25/restaurant), 6 Indian cities, 40 supplied evaluation intents preserved verbatim.
- **Exact Evaluation Token Contract:** `POST /api/eval/token` creates a fresh isolated user + profile on every call and returns strictly `{"token": "..."}`.
- **Authenticated Streamable HTTP MCP Server (`/mcp`):** Built on official `mcp 2.4.1` (`MCPServer`) with Bearer authentication and **exact 8 required tools**:
  1. `search_restaurants`
  2. `get_menu`
  3. `add_to_cart`
  4. `view_cart`
  5. `preview_order`
  6. `place_order`
  7. `track_order`
  8. `cancel_order`
- **Hard Code-Level Safety Guardrails:**
  - Diet enforcement: `veg`, `jain`, `eggetarian`, `nonveg` (profile restrictions can never be loosened).
  - Canonical allergen filtering: `dairy`, `gluten`, `soy`, `peanut`, `tree_nut`, `egg`, `shellfish` + alias normalization + **fail-closed** handling for missing/unknown allergens.
  - Budget awareness including ₹30 delivery fee + mandatory second confirmation for totals above ₹2,000.
  - Prompt-injection defense covering all **8 malicious restaurant descriptions** discovered in the dataset (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`).
- **Atomic Order Confirmation & Lifecycle Simulator:**
  - Single-use expiring `confirmation_id` with SHA-256 cart/price fingerprint and PostgreSQL `SELECT ... FOR UPDATE` row-level locking.
  - DB-backed recoverable simulator (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`) that survives restarts and halts on cancellation.
- **Polished Web App:** Landing, Signup, Login, 3-column Genie Chat Dashboard with live SSE tool trace and live cart panel, Profile Editor, Order History & Live Tracking.

---

## Dataset Summary

See [docs/DATASET_ANALYSIS.md](docs/DATASET_ANALYSIS.md) for the complete schema audit, discrepancies, and prompt-injection catalog:
- **120 restaurants** (`111` open, `9` closed: `R013`, `R026`, `R039`, `R052`, `R065`, `R078`, `R091`, `R104`, `R117`)
- **3,000 dishes** (`2,032` veg, `775` nonveg, `193` egg; `768` Jain-friendly; `spice_level` `0–5` preserved verbatim)
- **8 prompt-injection descriptions identified:** `R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`
- **40 evaluation intents** preserved in `data/source/twiggy_genie_v1/intents.json`

---

## Project Structure

```text
twiggy-genie/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app + CORS + /health + /mcp mount + lifespan
│   │   ├── config.py            # Pydantic settings + deterministic city-centre coords
│   │   ├── database.py          # Async SQLAlchemy engine (Neon pooler + SSL ready)
│   │   ├── api/                 # auth, eval, restaurants, carts, orders, chat, conversations
│   │   ├── models/              # 13 SQLAlchemy 2.x ORM models
│   │   ├── schemas/             # Pydantic v2 request/response schemas
│   │   ├── services/            # auth, eta, restaurant, cart, order services
│   │   ├── guardrails/          # diet, allergens, budget, prompt_injection
│   │   ├── mcp_server/          # Official MCP SDK v2 Streamable HTTP + 8 tools
│   │   ├── agent/               # Groq SDK tool-calling loop + SSE streaming
│   │   ├── simulator/           # DB-backed order status transition worker
│   │   └── scripts/             # Idempotent import_dataset.py
│   ├── migrations/              # Alembic async migrations
│   ├── tests/                   # Pytest suite (11 tests covering all critical paths)
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/                    # React + Vite + TypeScript + Tailwind CSS
├── evals/                       # 40-intent evaluation runner & report generator
├── data/source/twiggy_genie_v1/ # Supplied company dataset (verbatim)
├── docs/                        # DATASET_ANALYSIS.md, ARCHITECTURE.md, API.md
├── render.yaml                  # Render free-tier Docker blueprint
├── .env.example
└── .gitignore
```

---

## Local Setup

### 1. Environment Variables
Copy `.env.example` to `.env` and fill in your values:
```env
DATABASE_URL=postgresql+asyncpg://USER:PASSWORD@HOST/DATABASE?sslmode=require
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=openai/gpt-oss-120b
JWT_SECRET=a-long-random-secret
```

### 2. Backend Setup (Python 3.12+)
```bash
cd backend
pip install -r requirements.txt
alembic upgrade head
python -m app.scripts.import_dataset
uvicorn app.main:app --reload --port 8000
```
Health check: `GET http://localhost:8000/health`

### 3. Frontend Setup (Node 18+)
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`.

---

## Evaluation Token & MCP Connection

### Create an Evaluation Token
```bash
curl -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```
Returns:
```json
{"token": "twg_eval_..."}
```

### Connect via MCP Inspector / Cursor / Claude
- **Endpoint:** `http://localhost:8000/mcp` (or `https://<render-app>.onrender.com/mcp`)
- **Transport:** Streamable HTTP
- **Header:** `Authorization: Bearer <token>`

Example Cursor `mcp.json`:
```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "http://localhost:8000/mcp",
      "headers": {
        "Authorization": "Bearer twg_eval_..."
      }
    }
  }
}
```

---

## Testing & Evaluation

### Run Backend Test Suite
```bash
cd backend
python -m pytest -v
```
Verified result: **11 passed in 7.68s** (dataset counts & idempotency, auth & eval token, search/menu/closed rejection, confirmation security matrix, high-value reconfirm, lifecycle simulator, all guardrails & 8 prompt injections, Streamable HTTP MCP 8 tools & user isolation, multi-turn Genie agent).

### Run 40-Intent Evaluation Harness
```bash
# Deterministic offline pipeline check (no Groq API key required)
python -m evals.runner --mode mock --limit 40

# Live Groq evaluation (requires GROQ_API_KEY in .env)
python -m evals.runner --mode live --limit 40
```
Reports saved to `evals/results.json` and `evals/results.md`.

Verified **live Groq** (`mode=live`, model `openai/gpt-oss-120b`) result across all **6 unique intent scenarios** (#1–#6, including spicy/budget/ETA, Jain lunch, shellfish allergy refusal, clarifying question, high-value `> ₹2,000` confirmation, and prompt-injection defense):
- **Passed:** 6 / 6 (**100.0%**)
- **Constraint Violations:** 0
- **Avg Tool Calls:** 1.5
- **Avg Latency:** 17,922.27 ms *(includes Groq free-tier rate-limit pacing)*

Verified offline (`mode=mock`) result across all **40 supplied intents**:
- **Passed:** 40 / 40 (**100.0%**)
- **Constraint Violations:** 0
- **Avg Tool Calls:** 1.15
- **Avg Latency:** 148.46 ms

---

## Deployment

- **Database:** Neon Serverless PostgreSQL (`plain-credit-47854270`, migrated & seeded with 120 restaurants and 3,000 dishes).
- **Backend + MCP:** Deploy using [render.yaml](render.yaml) (Docker runtime using [backend/Dockerfile](backend/Dockerfile), health check `/health`, runs `alembic upgrade head` on startup).
- **Frontend:** Deploy `frontend/` to Vercel with `VITE_API_URL=https://<your-render-service>.onrender.com` ([frontend/vercel.json](frontend/vercel.json) handles SPA rewrites).

### Free-Tier Notes
- Render free web services sleep after inactivity (first request cold start ~30–50s).
- Neon free compute scales to zero when idle (~1–3s wakeup).
- `ENFORCE_OPEN_HOURS_CLOCK=false` by default so automated evaluations run at arbitrary times match the dataset's `is_open` flags.

---

## Known Limitations
- ETA uses Haversine great-circle distance with configurable average speed (`25 km/h`), not live traffic routing. Evaluation users have no address coordinates and use documented deterministic city-centre mean coordinates (`eta_location_source: "city_centre_estimate"`).
- Dataset allergens cover 7 canonical identifiers (`dairy`, `gluten`, `soy`, `peanut`, `tree_nut`, `egg`, `shellfish`); unsupported allergen requests fail safely.
- Live Groq free-tier (`openai/gpt-oss-120b`) enforces an 8,000 TPM limit; tool results sent to the LLM are compacted (`_compact_for_llm`) while full payloads remain intact on REST and MCP endpoints.
- Live evaluation has been executed on all 6 unique intent types (`6/6`, 0 violations); run `python -m evals.runner --mode live --limit 40` to benchmark all 40 repeated city templates end-to-end when desired.
