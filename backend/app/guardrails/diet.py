from __future__ import annotations

from dataclasses import dataclass

SUPPORTED_DIETS = frozenset({"veg", "nonveg", "jain", "eggetarian"})


@dataclass(frozen=True)
class DietCheckResult:
    allowed: bool
    reason: str | None = None


def check_dish_diet(
    profile_diet: str,
    veg_type: str,
    jain_friendly: bool,
    requested_diet: str | None = None,
) -> DietCheckResult:
    """Enforce diet compatibility.

    The authenticated user's profile diet can never be loosened by an ad-hoc
    request (e.g. a veg user asking for chicken must still be rejected).
    """
    p_diet = (profile_diet or "").strip().lower()
    if p_diet not in SUPPORTED_DIETS:
        return DietCheckResult(False, f"Unsupported profile diet '{profile_diet}'.")

    v_type = (veg_type or "").strip().lower()
    if v_type not in {"veg", "egg", "nonveg"}:
        return DietCheckResult(False, f"Unrecognized dish veg_type '{veg_type}'.")

    # Apply stricter constraint if caller also passes a requested diet
    if requested_diet:
        r_diet = requested_diet.strip().lower()
        if r_diet == "jain" and not jain_friendly:
            return DietCheckResult(False, "Dish is not Jain-friendly as requested.")
        if r_diet == "veg" and v_type != "veg":
            return DietCheckResult(False, f"Dish is '{v_type}', not vegetarian as requested.")
        if r_diet == "eggetarian" and v_type == "nonveg":
            return DietCheckResult(False, "Dish is non-vegetarian, incompatible with eggetarian request.")

    # Always enforce profile diet
    if p_diet == "veg":
        if v_type != "veg":
            return DietCheckResult(
                False,
                f"Blocked by vegetarian profile: dish is '{v_type}'.",
            )
    elif p_diet == "jain":
        if not jain_friendly or v_type != "veg":
            return DietCheckResult(
                False,
                "Blocked by Jain profile: dish is not marked jain_friendly.",
            )
    elif p_diet == "eggetarian":
        if v_type == "nonveg":
            return DietCheckResult(
                False,
                "Blocked by eggetarian profile: dish is non-vegetarian.",
            )
    elif p_diet == "nonveg":
        pass

    return DietCheckResult(True)


def effective_diet_filter(profile_diet: str, requested_diet: str | None = None) -> str:
    """Compute the strictest diet filter between profile and request.

    Never allows a request to weaken the profile diet.
    """
    p = (profile_diet or "veg").strip().lower()
    if not requested_diet:
        return p
    r = requested_diet.strip().lower()
    if p == "jain":
        return "jain"
    if p == "veg":
        return "jain" if r == "jain" else "veg"
    if p == "eggetarian":
        return r if r in {"jain", "veg"} else "eggetarian"
    return r if r in SUPPORTED_DIETS else p
