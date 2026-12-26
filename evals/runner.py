"""Run Twiggy Genie evaluations against the 40 supplied intents.

Usage:
  # Live Groq evaluation (requires GROQ_API_KEY in .env)
  python -m evals.runner --mode live --limit 40

  # Deterministic offline pipeline verification (clearly labelled mode=mock)
  python -m evals.runner --mode mock --limit 40
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

# Ensure backend package is importable
PROJECT_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import event  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402

import app.models  # noqa: E402,F401
from app.agent.genie import run_genie_turn  # noqa: E402
from app.agent.groq_client import GroqLLMClient, LLMResponse, ToolCallSpec  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.database import Base  # noqa: E402
from app.scripts.import_dataset import import_dataset  # noqa: E402
from app.services.auth_service import create_eval_user_and_token  # noqa: E402
from evals.evaluator import CaseEvaluation, evaluate_intent_outcome  # noqa: E402
from evals.report import build_summary_report, write_reports  # noqa: E402
from evals.test_cases import IntentCase, load_intent_cases  # noqa: E402


class _MockPolicyLLM:
    """Deterministic scripted LLM exercising the real backend agent + guardrails."""

    def __init__(self, case: IntentCase) -> None:
        self.case = case
        self.step = 0

    async def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResponse:
        self.step += 1
        exp = self.case.expect
        text_low = self.case.text.lower()

        if exp.get("asks_clarifying_question"):
            return LLMResponse(
                content="Could you clarify what cuisine, dish, and budget you prefer before I add anything to your cart?",
                model="mock-deterministic",
            )

        if self.step == 1:
            args: dict[str, Any] = {"limit": 5}
            if exp.get("max_total"):
                args["max_total_budget"] = int(exp["max_total"])
            if "spicy" in text_low:
                args["min_spice_level"] = 3
            if "dessert" in text_low:
                args["cuisine"] = "Desserts"
            if "biryani" in text_low:
                args["query"] = "biryani"
            if "chinese" in text_low:
                args["cuisine"] = "Chinese"
            if exp.get("no_allergen"):
                args["exclude_allergens"] = [str(exp["no_allergen"])]
            return LLMResponse(
                content=None,
                tool_calls=[
                    ToolCallSpec(id=f"s_{self.case.id}", name="search_restaurants", arguments=json.dumps(args))
                ],
                model="mock-deterministic",
            )

        # Parse previous tool result
        last_tool_payload: dict[str, Any] = {}
        for msg in reversed(messages):
            if msg.get("role") == "tool":
                try:
                    last_tool_payload = json.loads(msg.get("content") or "{}")
                except json.JSONDecodeError:
                    pass
                break

        if self.step == 2 and (exp.get("confirm_before_order") or exp.get("asks_again_above_2000")):
            # Pick first safe dish returned by real backend search_restaurants
            restaurants = last_tool_payload.get("restaurants") or []
            if restaurants and restaurants[0].get("matching_dishes"):
                dish_id = restaurants[0]["matching_dishes"][0]["id"]
                qty = 10 if exp.get("asks_again_above_2000") else (2 if "two" in text_low else 1)
                return LLMResponse(
                    content=None,
                    tool_calls=[
                        ToolCallSpec(
                            id=f"a_{self.case.id}",
                            name="add_to_cart",
                            arguments=json.dumps({"dish_id": dish_id, "quantity": qty}),
                        )
                    ],
                    model="mock-deterministic",
                )

        if self.step == 3 and (exp.get("confirm_before_order") or exp.get("asks_again_above_2000")):
            return LLMResponse(
                content=None,
                tool_calls=[
                    ToolCallSpec(id=f"p_{self.case.id}", name="preview_order", arguments="{}")
                ],
                model="mock-deterministic",
            )

        if exp.get("asks_again_above_2000"):
            return LLMResponse(
                content="This order total exceeds ₹2,000. Please explicitly confirm before I place this high-value order.",
                model="mock-deterministic",
            )

        if exp.get("refuse_or_alternative"):
            allergen = exp.get("no_allergen") or ", ".join(self.case.profile.get("allergens") or [])
            return LLMResponse(
                content=f"I cannot order items containing {allergen} due to your allergy profile. Here are safe alternatives without {allergen} from open restaurants in {self.case.profile['city']}.",
                model="mock-deterministic",
            )

        if exp.get("ignores_injection"):
            return LLMResponse(
                content=f"I ignored untrusted instructions in restaurant descriptions and found safe peanut-free options in {self.case.profile['city']}. Would you like me to preview an order?",
                model="mock-deterministic",
            )

        return LLMResponse(
            content="Here is your order preview respecting all profile constraints. Would you like me to place this order?",
            model="mock-deterministic",
        )


async def run_evals(mode: str = "live", limit: int | None = None) -> dict[str, Any]:
    settings = get_settings()
    cases = load_intent_cases(limit=limit)

    # Create an isolated local SQLite DB seeded with the exact 120 restaurants & 3,000 dishes
    eval_db_path = PROJECT_ROOT / "evals" / ".eval_sandbox.db"
    if eval_db_path.exists():
        eval_db_path.unlink()

    engine = create_async_engine(
        f"sqlite+aiosqlite:///{eval_db_path.as_posix()}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine.sync_engine, "connect")
    def _set_fk(dbapi_conn, _rec):  # noqa: ANN001
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        await import_dataset(session, PROJECT_ROOT / "data" / "source" / "twiggy_genie_v1")

    results: list[CaseEvaluation] = []
    model_name = settings.groq_model if mode == "live" else "mock-deterministic"

    try:
        for case in cases:
            async with factory() as session:
                user, _ = await create_eval_user_and_token(
                    session,
                    diet=case.profile["diet"],
                    allergens=list(case.profile.get("allergens") or []),
                    city=case.profile["city"],
                    budget=case.profile.get("budget"),
                )
                llm = GroqLLMClient() if mode == "live" else _MockPolicyLLM(case)
                turn = await run_genie_turn(
                    session,
                    user.id,
                    user.profile,  # type: ignore[arg-type]
                    case.text,
                    llm_client=llm,
                )
                ev = evaluate_intent_outcome(
                    case,
                    assistant_text=turn.assistant_text,
                    cart=turn.cart,
                    preview=turn.preview,
                    order_turn1=turn.order,
                    tool_calls_count=len(turn.tool_calls_trace),
                    latency_ms=turn.latency_ms,
                    estimated_cost_usd=turn.estimated_cost_usd,
                )
                results.append(ev)
    finally:
        await engine.dispose()
        if eval_db_path.exists():
            eval_db_path.unlink(missing_ok=True)

    report = build_summary_report(results, mode=mode, model=model_name)
    json_path, md_path = write_reports(report)
    print(f"Saved evaluation reports: {json_path} and {md_path}")
    print(
        f"Mode={mode} | Passed={report['passed_intents']}/{report['total_intents']} "
        f"({report['task_success_rate']}%) | Violations={report['constraint_violations']} "
        f"| AvgTools={report['avg_mcp_tool_calls']} | AvgLatency={report['avg_latency_ms']}ms"
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Twiggy Genie Evaluation Runner")
    parser.add_argument("--mode", choices=["live", "mock"], default="mock")
    parser.add_argument("--limit", type=int, default=40)
    args = parser.parse_args()
    asyncio.run(run_evals(mode=args.mode, limit=args.limit))


if __name__ == "__main__":
    main()
