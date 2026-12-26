from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.guardrails.allergens import check_dish_allergens
from app.guardrails.diet import check_dish_diet
from app.guardrails.dish_intent import is_shellfish_dish_name
from app.models.cart import Cart, CartItem
from app.models.dish import Dish
from app.models.profile import UserProfile
from app.models.restaurant import Restaurant
from app.services.eta_service import (
    calculate_eta,
    is_restaurant_accepting_orders,
    resolve_user_coordinates,
)


class CommerceError(Exception):
    def __init__(self, message: str, status_code: int = 400, code: str = "commerce_error"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


def compute_cart_fingerprint(
    restaurant_id: str | None,
    items: list[tuple[str, int, int]],
) -> str:
    """Deterministic SHA-256 hash of (restaurant_id, sorted [(dish_id, qty, unit_price)])."""
    payload = {
        "restaurant_id": restaurant_id,
        "items": sorted(items, key=lambda x: x[0]),
    }
    encoded = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


async def get_or_create_cart(session: AsyncSession, user_id: uuid.UUID) -> Cart:
    res = await session.execute(
        select(Cart)
        .options(
            selectinload(Cart.restaurant),
            selectinload(Cart.items).selectinload(CartItem.dish).selectinload(Dish.restaurant),
        )
        .where(Cart.user_id == user_id)
        .execution_options(populate_existing=True)
    )
    cart = res.scalar_one_or_none()
    if cart is None:
        cart = Cart(user_id=user_id, version=1)
        session.add(cart)
        await session.flush()
        await session.refresh(cart, attribute_names=["items", "restaurant"])
    return cart


async def serialize_cart(
    cart: Cart,
    profile: UserProfile | None = None,
) -> dict[str, Any]:
    settings = get_settings()
    items_out: list[dict[str, Any]] = []
    subtotal = 0
    max_prep = 0
    validation_issues: list[str] = []

    restaurant = cart.restaurant
    for item in cart.items:
        dish = item.dish
        line_total = dish.price * item.quantity
        subtotal += line_total
        if dish.prep_minutes > max_prep:
            max_prep = dish.prep_minutes
        if item.unit_price_snapshot != dish.price:
            validation_issues.append(
                f"Price changed for {dish.name} ({dish.id}): cart had ₹{item.unit_price_snapshot}, current ₹{dish.price}."
            )
        if profile is not None:
            dc = check_dish_diet(profile.diet, dish.veg_type, dish.jain_friendly)
            if not dc.allowed:
                validation_issues.append(f"{dish.name} ({dish.id}): {dc.reason}")
            ac = check_dish_allergens(profile.allergens, dish.allergens, dish.veg_type)
            if not ac.allowed:
                validation_issues.append(f"{dish.name} ({dish.id}): {ac.reason}")

        items_out.append(
            {
                "id": str(item.id),
                "dish_id": dish.id,
                "name": dish.name,
                "veg_type": dish.veg_type,
                "jain_friendly": dish.jain_friendly,
                "spice_level": dish.spice_level,
                "allergens": list(dish.allergens) if dish.allergens is not None else None,
                "quantity": item.quantity,
                "unit_price": dish.price,
                "snapshot_unit_price": item.unit_price_snapshot,
                "line_total": line_total,
                "prep_minutes": dish.prep_minutes,
            }
        )

    delivery_fee = settings.base_delivery_fee_inr if items_out else 0
    total = subtotal + delivery_fee

    eta_minutes: int | None = None
    distance_km: float | None = None
    location_source: str | None = None
    restaurant_info: dict[str, Any] | None = None
    if restaurant is not None:
        accepting, closed_reason = is_restaurant_accepting_orders(
            restaurant.is_open, restaurant.open_hours
        )
        if not accepting and closed_reason:
            validation_issues.append(closed_reason)
        restaurant_info = {
            "id": restaurant.id,
            "name": restaurant.name,
            "city": restaurant.city,
            "cuisine": restaurant.cuisine,
            "is_open": restaurant.is_open,
            "accepting_orders": accepting,
            "open_hours": restaurant.open_hours,
        }
        if profile is not None and items_out:
            try:
                coords = resolve_user_coordinates(
                    profile.city, profile.latitude, profile.longitude
                )
                eta = calculate_eta(max_prep, restaurant.lat, restaurant.lng, coords)
                eta_minutes = eta.eta_minutes
                distance_km = eta.distance_km
                location_source = eta.location_source
            except ValueError:
                pass

    return {
        "cart_id": str(cart.id),
        "version": cart.version,
        "restaurant": restaurant_info,
        "items": items_out,
        "item_count": sum(i["quantity"] for i in items_out),
        "subtotal": subtotal,
        "delivery_fee": delivery_fee,
        "total": total,
        "eta_minutes": eta_minutes,
        "distance_km": distance_km,
        "eta_location_source": location_source,
        "is_valid": len(validation_issues) == 0,
        "validation_issues": validation_issues,
    }


async def add_item_to_cart(
    session: AsyncSession,
    user_id: uuid.UUID,
    profile: UserProfile,
    dish_id: str,
    quantity: int = 1,
    replace_other_restaurant: bool = False,
) -> dict[str, Any]:
    if quantity <= 0:
        raise CommerceError("Quantity must be a positive integer.", status_code=422, code="invalid_quantity")

    clean_did = dish_id.strip()
    d_res = await session.execute(
        select(Dish).options(selectinload(Dish.restaurant)).where(Dish.id == clean_did)
    )
    dish = d_res.scalar_one_or_none()
    if dish is None:
        raise CommerceError(f"Dish '{clean_did}' not found.", status_code=404, code="dish_not_found")

    restaurant = dish.restaurant
    accepting, closed_reason = is_restaurant_accepting_orders(
        restaurant.is_open, restaurant.open_hours
    )
    if not accepting:
        raise CommerceError(
            closed_reason or f"Restaurant '{restaurant.name}' ({restaurant.id}) is closed.",
            status_code=409,
            code="restaurant_closed",
        )

    # Mandatory profile diet check
    diet_check = check_dish_diet(profile.diet, dish.veg_type, dish.jain_friendly)
    if not diet_check.allowed:
        raise CommerceError(
            f"Cannot add '{dish.name}' ({dish.id}): {diet_check.reason}",
            status_code=422,
            code="diet_violation",
        )

    # Mandatory profile allergen check (fail-closed + shellfish dish-name safeguard)
    eff_allergens = list(dish.allergens) if dish.allergens is not None else None
    if eff_allergens is not None and is_shellfish_dish_name(dish.name) and "shellfish" not in eff_allergens:
        eff_allergens.append("shellfish")
    allergen_check = check_dish_allergens(profile.allergens, eff_allergens, dish.veg_type)
    if not allergen_check.allowed:
        raise CommerceError(
            f"Cannot add '{dish.name}' ({dish.id}): {allergen_check.reason}",
            status_code=422,
            code="allergen_violation",
        )

    cart = await get_or_create_cart(session, user_id)

    # Single-restaurant cart enforcement
    if cart.items and cart.restaurant_id and cart.restaurant_id != restaurant.id:
        if not replace_other_restaurant:
            raise CommerceError(
                f"Your cart currently contains items from {cart.restaurant.name if cart.restaurant else cart.restaurant_id}. "
                "Clear your cart or set replace_other_restaurant=true to switch restaurants.",
                status_code=409,
                code="restaurant_mismatch",
            )
        await session.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
        cart.items.clear()
        cart.restaurant_id = restaurant.id
        cart.restaurant = restaurant

    if cart.restaurant_id is None:
        cart.restaurant_id = restaurant.id
        cart.restaurant = restaurant

    existing_item = next((i for i in cart.items if i.dish_id == dish.id), None)
    if existing_item is not None:
        existing_item.quantity += quantity
        existing_item.unit_price_snapshot = dish.price
    else:
        new_item = CartItem(
            cart_id=cart.id,
            dish_id=dish.id,
            quantity=quantity,
            unit_price_snapshot=dish.price,
        )
        session.add(new_item)

    cart.version += 1
    await session.commit()
    cart = await get_or_create_cart(session, user_id)
    return await serialize_cart(cart, profile)


async def update_cart_item_quantity(
    session: AsyncSession,
    user_id: uuid.UUID,
    profile: UserProfile,
    item_id: uuid.UUID,
    quantity: int,
) -> dict[str, Any]:
    cart = await get_or_create_cart(session, user_id)
    target = next((i for i in cart.items if i.id == item_id), None)
    if target is None:
        raise CommerceError("Cart item not found.", status_code=404, code="cart_item_not_found")

    if quantity <= 0:
        await session.delete(target)
        cart.version += 1
        await session.flush()
        remaining = [i for i in cart.items if i.id != item_id]
        if not remaining:
            cart.restaurant_id = None
    else:
        # Re-validate safety on update
        dish = target.dish
        dc = check_dish_diet(profile.diet, dish.veg_type, dish.jain_friendly)
        if not dc.allowed:
            raise CommerceError(dc.reason or "Diet violation", status_code=422, code="diet_violation")
        ac = check_dish_allergens(profile.allergens, dish.allergens, dish.veg_type)
        if not ac.allowed:
            raise CommerceError(ac.reason or "Allergen violation", status_code=422, code="allergen_violation")
        target.quantity = quantity
        target.unit_price_snapshot = dish.price
        cart.version += 1

    await session.commit()
    cart = await get_or_create_cart(session, user_id)
    return await serialize_cart(cart, profile)


async def remove_cart_item(
    session: AsyncSession,
    user_id: uuid.UUID,
    profile: UserProfile,
    item_id: uuid.UUID,
) -> dict[str, Any]:
    return await update_cart_item_quantity(session, user_id, profile, item_id, 0)


async def clear_cart(
    session: AsyncSession,
    user_id: uuid.UUID,
    profile: UserProfile,
) -> dict[str, Any]:
    cart = await get_or_create_cart(session, user_id)
    await session.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.restaurant_id = None
    cart.version += 1
    await session.commit()
    cart = await get_or_create_cart(session, user_id)
    return await serialize_cart(cart, profile)
