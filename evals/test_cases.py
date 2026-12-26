from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_INTENTS_PATH = PROJECT_ROOT / "data" / "source" / "twiggy_genie_v1" / "intents.json"


@dataclass(frozen=True)
class IntentCase:
    id: int
    profile: dict[str, Any]
    text: str
    expect: dict[str, Any]


def load_intent_cases(
    intents_path: Path | None = None,
    limit: int | None = None,
) -> list[IntentCase]:
    path = intents_path or DEFAULT_INTENTS_PATH
    raw = json.loads(path.read_text(encoding="utf-8"))
    cases = [
        IntentCase(
            id=int(item["id"]),
            profile=dict(item["profile"]),
            text=str(item["text"]),
            expect=dict(item["expect"]),
        )
        for item in raw
    ]
    if limit is not None:
        return cases[:limit]
    return cases
