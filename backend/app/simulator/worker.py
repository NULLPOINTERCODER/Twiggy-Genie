from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import get_settings
from app.models.order import Order, OrderStatusHistory
from app.simulator.transitions import NEXT_STATUS, TERMINAL_STATUSES, can_transition

logger = logging.getLogger(__name__)


async def advance_due_orders(
    session: AsyncSession,
    *,
    now: datetime | None = None,
    interval_seconds: int | None = None,
) -> int:
    """Advance all orders whose persisted `next_transition_at` is due.

    Fully DB-backed so transitions resume cleanly after backend restarts and
    never advance cancelled or delivered orders.
    """
    settings = get_settings()
    ts = now or datetime.now(timezone.utc)
    step = (
        interval_seconds
        if interval_seconds is not None
        else settings.order_simulator_interval_seconds
    )

    stmt = (
        select(Order)
        .where(
            Order.status.notin_(list(TERMINAL_STATUSES)),
            Order.next_transition_at.is_not(None),
            Order.next_transition_at <= ts,
        )
        .with_for_update(skip_locked=True)
    )
    orders = (await session.execute(stmt)).scalars().all()
    advanced = 0
    for order in orders:
        nxt = NEXT_STATUS.get(order.status)
        if not nxt or not can_transition(order.status, nxt):
            order.next_transition_at = None
            continue
        prev = order.status
        order.status = nxt
        order.updated_at = ts
        order.next_transition_at = None if nxt in TERMINAL_STATUSES else ts + timedelta(seconds=step)
        session.add(
            OrderStatusHistory(
                order_id=order.id,
                from_status=prev,
                to_status=nxt,
                note=f"Automated simulator transition {prev} -> {nxt}.",
                created_at=ts,
            )
        )
        advanced += 1

    if advanced:
        await session.commit()
    return advanced


async def run_simulator_loop(
    session_factory: async_sessionmaker[AsyncSession],
    stop_event: asyncio.Event,
) -> None:
    """Background polling loop driving DB-backed order status transitions."""
    logger.info("Order lifecycle simulator started.")
    while not stop_event.is_set():
        try:
            async with session_factory() as session:
                count = await advance_due_orders(session)
                if count:
                    logger.info("Simulator advanced %d order(s).", count)
        except Exception:
            logger.exception("Error during order simulator tick.")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=5.0)
        except asyncio.TimeoutError:
            pass
    logger.info("Order lifecycle simulator stopped.")
