from __future__ import annotations

from dataclasses import dataclass

from app.config import get_settings


@dataclass(frozen=True)
class BudgetCheckResult:
    within_budget: bool
    effective_budget: int | None
    requires_high_value_reconfirm: bool
    reason: str | None = None


def check_budget(
    total_inr: int,
    profile_budget: int | None = None,
    explicit_budget: int | None = None,
    high_value_threshold: int | None = None,
) -> BudgetCheckResult:
    """Evaluate total (subtotal + delivery fee) against budget & high-value threshold."""
    settings = get_settings()
    threshold = (
        high_value_threshold
        if high_value_threshold is not None
        else settings.high_value_order_threshold_inr
    )
    effective = explicit_budget if explicit_budget is not None else profile_budget
    high_value = total_inr > threshold

    within = True
    reason: str | None = None
    if effective is not None and total_inr > effective:
        within = False
        reason = (
            f"Order total ₹{total_inr} (including delivery fee) exceeds budget ₹{effective}."
        )
    elif high_value:
        reason = (
            f"Order total ₹{total_inr} exceeds ₹{threshold}; explicit second confirmation "
            "is required before placing this order."
        )

    return BudgetCheckResult(
        within_budget=within,
        effective_budget=effective,
        requires_high_value_reconfirm=high_value,
        reason=reason,
    )
