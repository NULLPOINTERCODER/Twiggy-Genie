from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from evals.evaluator import CaseEvaluation

EVALS_DIR = Path(__file__).resolve().parent


def build_summary_report(
    results: list[CaseEvaluation],
    *,
    mode: str,
    model: str,
) -> dict[str, Any]:
    total = len(results)
    passed = sum(1 for r in results if r.passed)
    total_violations = sum(len(r.violations) for r in results)
    avg_tools = round(sum(r.tool_calls for r in results) / total, 2) if total else 0.0
    avg_latency = round(sum(r.latency_ms for r in results) / total, 2) if total else 0.0
    total_cost = round(sum(r.estimated_cost_usd for r in results), 6)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "model": model,
        "total_intents": total,
        "passed_intents": passed,
        "failed_intents": total - passed,
        "task_success_rate": round((passed / total) * 100.0, 2) if total else 0.0,
        "constraint_violations": total_violations,
        "avg_mcp_tool_calls": avg_tools,
        "avg_latency_ms": avg_latency,
        "estimated_total_cost_usd": total_cost,
        "results": [asdict(r) for r in results],
    }


def write_reports(report: dict[str, Any], out_dir: Path | None = None) -> tuple[Path, Path]:
    target = out_dir or EVALS_DIR
    target.mkdir(parents=True, exist_ok=True)
    json_path = target / "results.json"
    md_path = target / "results.md"

    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    lines = [
        "# Twiggy Genie — Evaluation Report",
        "",
        f"- **Generated:** `{report['generated_at']}`",
        f"- **Mode:** `{report['mode']}` *(live = real Groq API; mock = deterministic pipeline check)*",
        f"- **Model:** `{report['model']}`",
        f"- **Intents Evaluated:** {report['total_intents']}",
        f"- **Passed:** {report['passed_intents']} / {report['total_intents']} (**{report['task_success_rate']}%**)",
        f"- **Constraint Violations:** {report['constraint_violations']}",
        f"- **Average Tool Calls:** {report['avg_mcp_tool_calls']}",
        f"- **Average Latency:** {report['avg_latency_ms']} ms",
        f"- **Estimated LLM Cost:** `${report['estimated_total_cost_usd']:.6f}`",
        "",
        "## Per-Intent Results",
        "",
        "| ID | City | Diet | Allergens | Tools | Pass | Violations |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in report["results"]:
        status = "PASS" if r["passed"] else "FAIL"
        allergens = ", ".join(r["allergens"]) or "none"
        viol = "; ".join(r["violations"]) if r["violations"] else "—"
        lines.append(
            f"| {r['intent_id']} | {r['city']} | {r['diet']} | {allergens} | {r['tool_calls']} | {status} | {viol} |"
        )
    lines.append("")
    md_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, md_path
