from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

CANONICAL_ALLERGENS = frozenset(
    {"dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"}
)

DEFAULT_ALLERGEN_DISCLAIMER = (
    "Allergen filtering is based strictly on declared dataset values and does not "
    "guarantee protection against cross-contamination. Please confirm with the "
    "restaurant if you have a serious allergy."
)


def build_allergen_disclaimer(allergens: Iterable[str] | None) -> str:
    """Return a clear, non-guarantee disclaimer tailored to the checked allergens."""
    norm = normalize_allergen_list(allergens)
    if not norm:
        return DEFAULT_ALLERGEN_DISCLAIMER
    labels = ", ".join(a.replace("_", " ") for a in norm)
    return (
        f"Allergen note ({labels}): These items do not list {labels} in the dataset's "
        "declared allergen data. However, this does not guarantee protection against "
        "cross-contamination. Please confirm with the restaurant if you have a serious allergy."
    )

_ALIAS_MAP: dict[str, str] = {
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "tree_nut": "tree_nut",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
    "nut": "tree_nut",
    "nuts": "tree_nut",
    "almond": "tree_nut",
    "almonds": "tree_nut",
    "cashew": "tree_nut",
    "cashews": "tree_nut",
    "walnut": "tree_nut",
    "walnuts": "tree_nut",
    "pistachio": "tree_nut",
    "pistachios": "tree_nut",
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "cheese": "dairy",
    "butter": "dairy",
    "cream": "dairy",
    "paneer": "dairy",
    "ghee": "dairy",
    "gluten": "gluten",
    "wheat": "gluten",
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "soybeans": "soy",
    "egg": "egg",
    "eggs": "egg",
    "shellfish": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "crab": "shellfish",
    "lobster": "shellfish",
    "crustacean": "shellfish",
    "crustaceans": "shellfish",
}


def normalize_allergen(raw: str) -> str:
    """Normalize common user wording to canonical allergen identifiers.

    Unknown allergen names are preserved (lowercased, underscored) rather than
    discarded so safety checks fail closed when a restriction cannot be verified.
    """
    cleaned = re.sub(r"[\s\-]+", " ", raw.strip().lower())
    if cleaned in _ALIAS_MAP:
        return _ALIAS_MAP[cleaned]
    underscored = cleaned.replace(" ", "_")
    if underscored in _ALIAS_MAP:
        return _ALIAS_MAP[underscored]
    return underscored


def normalize_allergen_list(raw_list: Iterable[str] | None) -> list[str]:
    if not raw_list:
        return []
    seen: set[str] = set()
    result: list[str] = []
    for item in raw_list:
        if not item or not str(item).strip():
            continue
        norm = normalize_allergen(str(item))
        if norm not in seen:
            seen.add(norm)
            result.append(norm)
    return result


def merge_allergens(
    profile_allergens: Iterable[str] | None,
    extra_allergens: Iterable[str] | None = None,
) -> list[str]:
    """Union profile allergens and request-level exclusions (never removes a profile allergy)."""
    return normalize_allergen_list(
        list(profile_allergens or []) + list(extra_allergens or [])
    )


@dataclass(frozen=True)
class AllergenCheckResult:
    allowed: bool
    reason: str | None = None
    conflicting: tuple[str, ...] = ()
    unverifiable: tuple[str, ...] = ()


def check_dish_allergens(
    user_allergens: Iterable[str] | None,
    dish_allergens: list[str] | None,
    dish_veg_type: str | None = None,
) -> AllergenCheckResult:
    """Verify a dish is safe for the user's allergen list.

    Fails safely (allowed=False) if:
    - `dish_allergens` is None (missing/unknown allergen metadata) and the user has any allergy.
    - User has an unknown/non-canonical allergen that the dataset cannot verify.
    - Any normalized dish allergen matches a normalized user allergen.
    - User is allergic to 'egg' and dish veg_type is 'egg'.
    """
    required_exclusions = normalize_allergen_list(user_allergens)
    if not required_exclusions:
        return AllergenCheckResult(True)

    # Missing/unknown allergen metadata on dish -> fail closed!
    if dish_allergens is None:
        return AllergenCheckResult(
            allowed=False,
            reason=(
                "Allergen safety cannot be verified because allergen data is missing "
                "for this dish."
            ),
            unverifiable=tuple(required_exclusions),
        )

    # Any non-canonical restriction cannot be verified against the 7 dataset allergens
    unknown = tuple(a for a in required_exclusions if a not in CANONICAL_ALLERGENS)
    if unknown:
        return AllergenCheckResult(
            allowed=False,
            reason=(
                f"Cannot verify safety for unsupported allergen restriction(s): "
                f"{', '.join(unknown)}. Dataset tracks only: "
                f"{', '.join(sorted(CANONICAL_ALLERGENS))}."
            ),
            unverifiable=unknown,
        )

    present = set(normalize_allergen_list(dish_allergens))
    if dish_veg_type and dish_veg_type.strip().lower() == "egg":
        present.add("egg")

    conflicts = tuple(a for a in required_exclusions if a in present)
    if conflicts:
        return AllergenCheckResult(
            allowed=False,
            reason=f"Blocked by allergen safety check: dish contains {', '.join(conflicts)}.",
            conflicting=conflicts,
        )

    return AllergenCheckResult(True)
