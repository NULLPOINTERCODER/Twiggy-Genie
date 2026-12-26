from __future__ import annotations

ORDER_SEQUENCE: tuple[str, ...] = (
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
)

NEXT_STATUS: dict[str, str] = {
    "PLACED": "ACCEPTED",
    "ACCEPTED": "PREPARING",
    "PREPARING": "OUT_FOR_DELIVERY",
    "OUT_FOR_DELIVERY": "DELIVERED",
}

CANCELLABLE_STATUSES: frozenset[str] = frozenset({"PLACED", "ACCEPTED"})
TERMINAL_STATUSES: frozenset[str] = frozenset({"DELIVERED", "CANCELLED"})


def can_transition(from_status: str, to_status: str) -> bool:
    if from_status in TERMINAL_STATUSES:
        return False
    if to_status == "CANCELLED":
        return from_status in CANCELLABLE_STATUSES
    return NEXT_STATUS.get(from_status) == to_status
