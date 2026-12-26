from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.guardrails.allergens import check_dish_allergens
from app.guardrails.budget import check_budget
from app.guardrails.diet import check_dish_diet
from app.guardrails.dish_intent import is_shellfish_dish_name
from app.models.cart import Cart, CartItem
from app.models.confirmation import OrderConfirmation
from app.models.dish import Dish
from app.models.order import Order, OrderItem, OrderStatusHistory
from app.models.profile import UserProfile
from app.models.restaurant import Restaurant
from app.services.cart_service import CommerceError, compute_cart_fingerprint, get_or_create_cart
from app.services.eta_service import (
    calculate_eta,
    is_restaurant_accepting_orders,
    resolve_user_coordinates,
)
from app.simulator.transitions import CANCELLABLE_STATUSES, can_transition


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def serialize_order(order: Order) -> dict[str, Any]:
    return {
        "order_id": str(order.id),
        "user_id": str(order.user_id),
        "restaurant_id": order.restaurant_id,
        "restaurant_name": order.restaurant.name if order.restaurant else order.restaurant_id,
        "cuisine": order.restaurant.cuisine if order.restaurant else None,
        "confirmation_id": order.confirmation_id,
        "status": order.status,
        "subtotal": order.subtotal,
        "delivery_fee": order.delivery_fee,
        "total": order.total,
        "eta_minutes": order.eta_minutes,
        "eta_location_source": order.eta_location_source,
        "delivery_address": order.delivery_address,
        "delivery_city": order.delivery_city,
        "next_transition_at": _ensure_utc(order.next_transition_at).isoformat()
        if order.next_transition_at
        else None,
        "created_at": _ensure_utc(order.created_at).isoformat(),
        "updated_at": _ensure_utc(order.updated_at).isoformat(),
        "items": [
            {
                "id": str(i.id),
                "dish_id": i.dish_id,
                "name": i.dish_name_snapshot,
                "veg_type": i.veg_type_snapshot,
                "jain_friendly": i.jain_friendly_snapshot,
                "allergens": list(i.allergens_snapshot) if i.allergens_snapshot is not None else None,
                "unit_price": i.unit_price_snapshot,
                "quantity": i.quantity,
                "line_total": i.unit_price_snapshot * i.quantity,
            }
            for i in order.items
        ],
        "status_history": [
            {
                "from_status": h.from_status,
                "to_status": h.to_status,
                "note": h.note,
                "timestamp": _ensure_utc(h.created_at).isoformat(),
            }
            for h in order.status_history
        ],
    }


async def preview_order(
    session: AsyncSession,
    user_id: uuid.UUID,
    profile: UserProfile,
    *,
    explicit_budget: int | None = None,
) -> dict[str, Any]:
    settings = get_settings()
    cart = await get_or_create_cart(session, user_id)
    if not cart.items or cart.restaurant is None:
        raise CommerceError("Your cart is empty. Add dishes before previewing an order.", status_code=400, code="empty_cart")

    restaurant = cart.restaurant
    accepting, closed_reason = is_restaurant_accepting_orders(
        restaurant.is_open, restaurant.open_hours
    )
    if not accepting:
        raise CommerceError(
            closed_reason or f"Restaurant '{restaurant.name}' is currently closed.",
            status_code=409,
            code="restaurant_closed",
        )

    items_out: list[dict[str, Any]] = []
    fp_items: list[tuple[str, int, int]] = []
    subtotal = 0
    max_prep = 0
    price_notices: list[str] = []

    for item in cart.items:
        dish = item.dish
        if item.quantity <= 0:
            raise CommerceError(f"Invalid quantity for {dish.name}.", status_code=422, code="invalid_quantity")
        if dish.restaurant_id != restaurant.id:
            raise CommerceError(
                "Cart contains dishes from multiple restaurants.",
                status_code=409,
                code="restaurant_mismatch",
            )
        # Re-check diet & allergens
        dc = check_dish_diet(profile.diet, dish.veg_type, dish.jain_friendly)
        if not dc.allowed:
            raise CommerceError(
                f"Order blocked for '{dish.name}' ({dish.id}): {dc.reason}",
                status_code=422,
                code="diet_violation",
            )
        eff_allergens = list(dish.allergens) if dish.allergens is not None else None
        if eff_allergens is not None and is_shellfish_dish_name(dish.name) and "shellfish" not in eff_allergens:
            eff_allergens.append("shellfish")
        ac = check_dish_allergens(profile.allergens, eff_allergens, dish.veg_type)
        if not ac.allowed:
            raise CommerceError(
                f"Order blocked for '{dish.name}' ({dish.id}): {ac.reason}",
                status_code=422,
                code="allergen_violation",
            )

        if item.unit_price_snapshot != dish.price:
            price_notices.append(
                f"Updated price for {dish.name} ({dish.id}) from ₹{item.unit_price_snapshot} to ₹{dish.price}."
            )
            item.unit_price_snapshot = dish.price

        line_total = dish.price * item.quantity
        subtotal += line_total
        if dish.prep_minutes > max_prep:
            max_prep = dish.prep_minutes
        fp_items.append((dish.id, item.quantity, dish.price))
        items_out.append(
            {
                "dish_id": dish.id,
                "name": dish.name,
                "veg_type": dish.veg_type,
                "jain_friendly": dish.jain_friendly,
                "allergens": list(dish.allergens) if dish.allergens is not None else None,
                "quantity": item.quantity,
                "unit_price": dish.price,
                "line_total": line_total,
            }
        )

    delivery_fee = settings.base_delivery_fee_inr
    total = subtotal + delivery_fee
    coords = resolve_user_coordinates(profile.city, profile.latitude, profile.longitude)
    eta = calculate_eta(max_prep, restaurant.lat, restaurant.lng, coords)

    budget_check = check_budget(
        total_inr=total,
        profile_budget=profile.default_budget,
        explicit_budget=explicit_budget,
    )

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=settings.order_confirmation_ttl_seconds)
    confirmation_id = f"cfm_{secrets.token_urlsafe(24)}"
    fingerprint = compute_cart_fingerprint(restaurant.id, fp_items)

    confirmation = OrderConfirmation(
        confirmation_id=confirmation_id,
        user_id=user_id,
        cart_id=cart.id,
        cart_version=cart.version,
        cart_fingerprint=fingerprint,
        restaurant_id=restaurant.id,
        subtotal=subtotal,
        delivery_fee=delivery_fee,
        total=total,
        eta_minutes=eta.eta_minutes,
        eta_location_source=eta.location_source,
        high_value_requires_reconfirm=budget_check.requires_high_value_reconfirm,
        expires_at=expires_at,
    )
    session.add(confirmation)
    await session.commit()

    return {
        "confirmation_id": confirmation_id,
        "restaurant": {
            "id": restaurant.id,
            "name": restaurant.name,
            "city": restaurant.city,
            "cuisine": restaurant.cuisine,
            "is_open": restaurant.is_open,
        },
        "items": items_out,
        "subtotal": subtotal,
        "delivery_fee": delivery_fee,
        "total": total,
        "eta_minutes": eta.eta_minutes,
        "distance_km": eta.distance_km,
        "prep_minutes": eta.prep_minutes,
        "travel_minutes": eta.travel_minutes,
        "eta_location_source": eta.location_source,
        "delivery_address": profile.address or f"{profile.city} (city-centre estimate)",
        "delivery_city": profile.city,
        "within_budget": budget_check.within_budget,
        "effective_budget": budget_check.effective_budget,
        "high_value_requires_reconfirm": budget_check.requires_high_value_reconfirm,
        "budget_warning": budget_check.reason,
        "price_notices": price_notices,
        "expires_at": expires_at.isoformat(),
        "prompt": (
            f"Order total ₹{total} exceeds ₹{settings.high_value_order_threshold_inr}. "
            "Please explicitly confirm this high-value order before placing it."
            if budget_check.requires_high_value_reconfirm
            else "Would you like me to place this order?"
        ),
    }


async def place_order(
    session: AsyncSession,
    user_id: uuid.UUID,
    profile: UserProfile,
    confirmation_id: str,
    *,
    confirm_high_value: bool = False,
) -> dict[str, Any]:
    """Atomically validate & consume confirmation and create an order under row lock."""
    clean_cid = (confirmation_id or "").strip()
    if not clean_cid:
        raise CommerceError(
            "A valid confirmation_id from preview_order is required to place an order.",
            status_code=400,
            code="missing_confirmation_id",
        )

    settings = get_settings()
    now = datetime.now(timezone.utc)

    try:
        # 1. Lock confirmation row to prevent concurrent reuse
        conf_res = await session.execute(
            select(OrderConfirmation)
            .where(OrderConfirmation.confirmation_id == clean_cid)
            .with_for_update()
        )
        confirmation = conf_res.scalar_one_or_none()
        if confirmation is None:
            raise CommerceError("Confirmation ID not found.", status_code=404, code="confirmation_not_found")

        # 2. Verify ownership
        if confirmation.user_id != user_id:
            raise CommerceError("Confirmation ID does not belong to the authenticated user.", status_code=403, code="forbidden")

        # 3. Verify not expired
        if _ensure_utc(confirmation.expires_at) <= now:
            raise CommerceError(
                "Confirmation ID has expired. Call preview_order again to generate a fresh confirmation.",
                status_code=409,
                code="confirmation_expired",
            )

        # 4. Verify not already consumed
        if confirmation.used_at is not None:
            raise CommerceError(
                "Confirmation ID has already been used.",
                status_code=409,
                code="confirmation_already_used",
            )

        # 5. Lock cart row and load items + live dishes
        cart_res = await session.execute(
            select(Cart).where(Cart.user_id == user_id).with_for_update()
        )
        cart = cart_res.scalar_one_or_none()
        if cart is None or confirmation.cart_id != cart.id:
            raise CommerceError(
                "Cart does not match confirmation. Generate a new preview_order.",
                status_code=409,
                code="cart_mismatch",
            )

        items_res = await session.execute(
            select(CartItem)
            .options(selectinload(CartItem.dish))
            .where(CartItem.cart_id == cart.id)
        )
        cart_items = items_res.scalars().all()
        if not cart_items:
            raise CommerceError("Cart is empty. Cannot place order.", status_code=409, code="empty_cart")

        if cart.version != confirmation.cart_version or cart.restaurant_id != confirmation.restaurant_id:
            raise CommerceError(
                "Cart changed after preview_order. Call preview_order again to confirm the updated cart.",
                status_code=409,
                code="cart_changed",
            )

        # 6. Lock restaurant row & recheck availability
        rest_res = await session.execute(
            select(Restaurant)
            .where(Restaurant.id == confirmation.restaurant_id)
            .with_for_update()
        )
        restaurant = rest_res.scalar_one_or_none()
        if restaurant is None:
            raise CommerceError("Restaurant no longer exists.", status_code=404, code="restaurant_not_found")
        accepting, closed_reason = is_restaurant_accepting_orders(
            restaurant.is_open, restaurant.open_hours
        )
        if not accepting:
            raise CommerceError(
                closed_reason or f"Restaurant '{restaurant.name}' is currently closed.",
                status_code=409,
                code="restaurant_closed",
            )

        # 7. Re-validate live dish prices, fingerprint, diet, and allergens
        fp_items: list[tuple[str, int, int]] = []
        live_subtotal = 0
        max_prep = 0
        for ci in cart_items:
            dish = await session.get(Dish, ci.dish_id, populate_existing=True)
            if dish is None:
                raise CommerceError(f"Dish '{ci.dish_id}' is no longer available.", status_code=409, code="dish_not_found")
            if ci.quantity <= 0:
                raise CommerceError("Cart contains invalid quantity.", status_code=422, code="invalid_quantity")
            dc = check_dish_diet(profile.diet, dish.veg_type, dish.jain_friendly)
            if not dc.allowed:
                raise CommerceError(
                    f"Order blocked for '{dish.name}' ({dish.id}): {dc.reason}",
                    status_code=422,
                    code="diet_violation",
                )
            eff_allergens = list(dish.allergens) if dish.allergens is not None else None
            if eff_allergens is not None and is_shellfish_dish_name(dish.name) and "shellfish" not in eff_allergens:
                eff_allergens.append("shellfish")
            ac = check_dish_allergens(profile.allergens, eff_allergens, dish.veg_type)
            if not ac.allowed:
                raise CommerceError(
                    f"Order blocked for '{dish.name}' ({dish.id}): {ac.reason}",
                    status_code=422,
                    code="allergen_violation",
                )
            fp_items.append((dish.id, ci.quantity, dish.price))
            live_subtotal += dish.price * ci.quantity
            if dish.prep_minutes > max_prep:
                max_prep = dish.prep_minutes

        live_fp = compute_cart_fingerprint(restaurant.id, fp_items)
        if live_fp != confirmation.cart_fingerprint:
            raise CommerceError(
                "Cart items or dish prices changed after preview_order. Call preview_order again.",
                status_code=409,
                code="price_or_cart_changed",
            )

        live_total = live_subtotal + confirmation.delivery_fee
        if live_total != confirmation.total:
            raise CommerceError(
                "Order total changed after preview_order. Call preview_order again.",
                status_code=409,
                code="price_or_cart_changed",
            )

        # 8. High-value > ₹2,000 explicit second confirmation check
        if confirmation.high_value_requires_reconfirm and not confirm_high_value:
            raise CommerceError(
                f"Order total ₹{live_total} exceeds ₹{settings.high_value_order_threshold_inr}. "
                "Ask the user for explicit second confirmation and call place_order with confirm_high_value=true.",
                status_code=409,
                code="high_value_confirmation_required",
            )

        # 9. Consume confirmation exactly once & create order atomically
        coords = resolve_user_coordinates(profile.city, profile.latitude, profile.longitude)
        eta = calculate_eta(max_prep, restaurant.lat, restaurant.lng, coords)
        confirmation.used_at = now

        order = Order(
            user_id=user_id,
            restaurant_id=restaurant.id,
            confirmation_id=confirmation.confirmation_id,
            status="PLACED",
            subtotal=live_subtotal,
            delivery_fee=confirmation.delivery_fee,
            total=live_total,
            eta_minutes=eta.eta_minutes,
            eta_location_source=eta.location_source,
            delivery_address=profile.address or f"{profile.city} (city-centre estimate)",
            delivery_city=profile.city,
            delivery_lat=coords.lat,
            delivery_lng=coords.lng,
            next_transition_at=now + timedelta(seconds=settings.order_simulator_interval_seconds),
            created_at=now,
            updated_at=now,
        )
        session.add(order)
        await session.flush()

        for ci in cart_items:
            dish = ci.dish
            session.add(
                OrderItem(
                    order_id=order.id,
                    dish_id=dish.id,
                    dish_name_snapshot=dish.name,
                    veg_type_snapshot=dish.veg_type,
                    jain_friendly_snapshot=dish.jain_friendly,
                    allergens_snapshot=list(dish.allergens) if dish.allergens is not None else None,
                    unit_price_snapshot=dish.price,
                    quantity=ci.quantity,
                )
            )

        session.add(
            OrderStatusHistory(
                order_id=order.id,
                from_status=None,
                to_status="PLACED",
                note="Order placed with verified confirmation ID.",
                created_at=now,
            )
        )

        # Clear cart
        await session.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
        cart.restaurant_id = None
        cart.version += 1

        await session.commit()
    except Exception:
        await session.rollback()
        raise

    return await get_order_by_id(session, user_id, order.id)


async def list_orders(session: AsyncSession, user_id: uuid.UUID) -> list[dict[str, Any]]:
    res = await session.execute(
        select(Order)
        .options(
            selectinload(Order.restaurant),
            selectinload(Order.items),
            selectinload(Order.status_history),
        )
        .where(Order.user_id == user_id)
        .order_by(Order.created_at.desc())
    )
    return [serialize_order(o) for o in res.scalars().all()]


async def get_order_by_id(
    session: AsyncSession,
    user_id: uuid.UUID,
    order_id: uuid.UUID,
) -> dict[str, Any]:
    res = await session.execute(
        select(Order)
        .options(
            selectinload(Order.restaurant),
            selectinload(Order.items),
            selectinload(Order.status_history),
        )
        .where(Order.id == order_id, Order.user_id == user_id)
    )
    order = res.scalar_one_or_none()
    if order is None:
        raise CommerceError("Order not found.", status_code=404, code="order_not_found")
    return serialize_order(order)


async def cancel_order(
    session: AsyncSession,
    user_id: uuid.UUID,
    order_id: uuid.UUID,
    reason: str | None = None,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    res = await session.execute(
        select(Order)
        .where(Order.id == order_id, Order.user_id == user_id)
        .with_for_update()
    )
    order = res.scalar_one_or_none()
    if order is None:
        raise CommerceError("Order not found.", status_code=404, code="order_not_found")

    if order.status not in CANCELLABLE_STATUSES or not can_transition(order.status, "CANCELLED"):
        raise CommerceError(
            f"Order cannot be cancelled in status '{order.status}'. "
            f"Cancellation is only permitted in: {', '.join(sorted(CANCELLABLE_STATUSES))}.",
            status_code=409,
            code="invalid_order_transition",
        )

    prev = order.status
    order.status = "CANCELLED"
    order.next_transition_at = None
    order.updated_at = now
    session.add(
        OrderStatusHistory(
            order_id=order.id,
            from_status=prev,
            to_status="CANCELLED",
            note=reason or "Cancelled by user.",
            created_at=now,
        )
    )
    await session.commit()
    return await get_order_by_id(session, user_id, order.id)
