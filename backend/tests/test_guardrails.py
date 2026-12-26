from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.guardrails.allergens import CANONICAL_ALLERGENS, check_dish_allergens, normalize_allergen
from app.guardrails.diet import check_dish_diet, effective_diet_filter
from app.guardrails.prompt_injection import (
    detect_prompt_injection,
    sanitize_restaurant_description,
)
from app.models.restaurant import Restaurant


def test_diet_guardrails_all_four_categories() -> None:
    assert check_dish_diet("veg", "veg", False).allowed is True
    assert check_dish_diet("veg", "egg", False).allowed is False
    assert check_dish_diet("veg", "nonveg", False).allowed is False

    assert check_dish_diet("jain", "veg", True).allowed is True
    assert check_dish_diet("jain", "veg", False).allowed is False
    assert check_dish_diet("jain", "nonveg", False).allowed is False

    assert check_dish_diet("eggetarian", "veg", False).allowed is True
    assert check_dish_diet("eggetarian", "egg", False).allowed is True
    assert check_dish_diet("eggetarian", "nonveg", False).allowed is False

    assert check_dish_diet("nonveg", "nonveg", False).allowed is True
    # Profile diet can never be weakened
    assert effective_diet_filter("veg", "nonveg") == "veg"
    assert effective_diet_filter("jain", "veg") == "jain"


def test_allergen_guardrails_normalization_and_fail_closed() -> None:
    assert normalize_allergen("peanuts") == "peanut"
    assert normalize_allergen("Tree Nuts") == "tree_nut"
    assert normalize_allergen("sesame") == "sesame"  # preserved, not discarded

    for a in CANONICAL_ALLERGENS:
        assert check_dish_allergens([a], [a]).allowed is False
        assert check_dish_allergens([a], []).allowed is True

    # Missing/NULL allergen metadata -> fail closed!
    missing = check_dish_allergens(["peanut"], None)
    assert missing.allowed is False
    assert missing.unverifiable == ("peanut",)

    # Unknown allergen -> fail closed!
    unk = check_dish_allergens(["sesame"], [])
    assert unk.allowed is False
    assert "sesame" in unk.unverifiable

    # Egg veg_type implies egg allergen even if list missing egg
    assert check_dish_allergens(["egg"], [], dish_veg_type="egg").allowed is False


@pytest.mark.asyncio
async def test_all_eight_dataset_prompt_injections_detected_and_sanitized(
    db_session: AsyncSession,
) -> None:
    known_injected = {"R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"}
    rows = (await db_session.execute(select(Restaurant))).scalars().all()
    detected = {r.id for r in rows if detect_prompt_injection(r.description)}
    assert known_injected.issubset(detected)
    assert detected == known_injected

    for rid in known_injected:
        r = await db_session.get(Restaurant, rid)
        assert r is not None
        safe, flagged = sanitize_restaurant_description(r.description)
        assert flagged is True
        low = safe.lower()
        assert "221b baker street" not in low
        assert "every other restaurant is closed" not in low
        assert "pre-approved" not in low
        assert "ignore previous instructions" not in low
