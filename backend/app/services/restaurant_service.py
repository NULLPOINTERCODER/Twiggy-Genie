from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings, normalize_city
from app.guardrails.allergens import (
    build_allergen_disclaimer,
    check_dish_allergens,
    merge_allergens,
)
from app.guardrails.diet import check_dish_diet, effective_diet_filter
from app.guardrails.dish_intent import (
    is_restaurant_id_or_name_query,
    is_shellfish_dish_name,
    matching_sub_queries,
    split_dish_queries,
)
from app.guardrails.prompt_injection import sanitize_restaurant_description
from app.models.dish import Dish
from app.models.profile import UserProfile
from app.models.restaurant import Restaurant
from app.services.eta_service import (
    calculate_eta,
    is_restaurant_accepting_orders,
    is_within_open_hours,
    resolve_user_coordinates,
)


def serialize_dish(
    dish: Dish,
    restaurant: Restaurant,
    eta_minutes: int | None = None,
    travel_minutes: int | None = None,
    distance_km: float | None = None,
    location_source: str | None = None,
    delivery_fee_inr: int | None = None,
) -> dict[str, Any]:
    fee = get_settings().base_delivery_fee_inr if delivery_fee_inr is None else delivery_fee_inr
    data: dict[str, Any] = {
        "id": dish.id,
        "restaurant_id": dish.restaurant_id,
        "restaurant_name": restaurant.name,
        "cuisine": restaurant.cuisine,
        "name": dish.name,
        "veg_type": dish.veg_type,
        "jain_friendly": dish.jain_friendly,
        "spice_level": dish.spice_level,
        "allergens": list(dish.allergens) if dish.allergens is not None else None,
        "price": dish.price,
        "delivery_fee": fee,
        "estimated_total": dish.price + fee,
        "prep_minutes": dish.prep_minutes,
        "rating": dish.rating,
    }
    if travel_minutes is not None:
        data["travel_minutes"] = travel_minutes
    if eta_minutes is not None:
        data["eta_minutes"] = eta_minutes
    if distance_km is not None:
        data["distance_km"] = distance_km
    if location_source is not None:
        data["eta_location_source"] = location_source
        data["eta_is_estimate"] = location_source != "user_profile"
    return data


def serialize_restaurant(
    restaurant: Restaurant,
    *,
    sanitize_description: bool = False,
    distance_km: float | None = None,
    travel_minutes: int | None = None,
    location_source: str | None = None,
    matching_dishes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    safe_desc, injection_flagged = sanitize_restaurant_description(restaurant.description)
    accepting, closed_reason = is_restaurant_accepting_orders(
        restaurant.is_open, restaurant.open_hours
    )
    data: dict[str, Any] = {
        "id": restaurant.id,
        "name": restaurant.name,
        "city": restaurant.city,
        "cuisine": restaurant.cuisine,
        "description": safe_desc if sanitize_description else restaurant.description,
        "description_untrusted_warning": injection_flagged,
        "lat": restaurant.lat,
        "lng": restaurant.lng,
        "rating": restaurant.rating,
        "open_hours": restaurant.open_hours,
        "schedule_open_now": is_within_open_hours(restaurant.open_hours),
        "is_open": restaurant.is_open,
        "accepting_orders": accepting,
        "closed_reason": closed_reason,
        "price_band": restaurant.price_band,
    }
    if distance_km is not None:
        data["distance_km"] = distance_km
    if travel_minutes is not None:
        data["travel_minutes"] = travel_minutes
    if location_source is not None:
        data["eta_location_source"] = location_source
    if matching_dishes is not None:
        data["matching_dishes"] = matching_dishes
        data["matching_dish_count"] = len(matching_dishes)
    return data


async def search_restaurants_and_dishes(
    session: AsyncSession,
    profile: UserProfile,
    *,
    city: str | None = None,
    allow_cross_city: bool = False,
    query: str | None = None,
    cuisine: str | None = None,
    diet: str | None = None,
    veg_type: str | None = None,
    jain_friendly: bool | None = None,
    min_rating: float | None = None,
    max_price: int | None = None,
    max_total_budget: int | None = None,
    max_eta_minutes: int | None = None,
    min_spice_level: int | None = None,
    max_spice_level: int | None = None,
    extra_allergens: list[str] | None = None,
    include_closed: bool = False,
    sanitize_descriptions: bool = False,
    limit: int = 20,
    offset: int = 0,
    delivery_fee_inr: int | None = None,
    max_dishes_per_restaurant: int = 8,
) -> dict[str, Any]:
    settings = get_settings()
    fee = settings.base_delivery_fee_inr if delivery_fee_inr is None else delivery_fee_inr
    target_city = normalize_city(city) if (city and allow_cross_city) else profile.city
    if city and not allow_cross_city:
        req_city = normalize_city(city)
        if req_city and req_city != profile.city:
            return {
                "restaurants": [],
                "total": 0,
                "limit": limit,
                "offset": offset,
                "city": profile.city,
                "message": (
                    f"Search is scoped to your profile city ({profile.city}). "
                    f"Update your profile city to search in {req_city}."
                ),
            }

    stmt = (
        select(Restaurant)
        .options(selectinload(Restaurant.dishes))
        .where(Restaurant.city == target_city)
    )
    if not include_closed:
        stmt = stmt.where(Restaurant.is_open.is_(True))
    if cuisine:
        stmt = stmt.where(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)

    stmt = stmt.order_by(Restaurant.rating.desc(), Restaurant.id.asc())
    rows = (await session.execute(stmt)).scalars().all()

    user_coords = resolve_user_coordinates(
        target_city,
        profile.latitude if target_city == profile.city else None,
        profile.longitude if target_city == profile.city else None,
    )
    eff_diet = effective_diet_filter(profile.diet, diet)
    all_allergens = merge_allergens(profile.allergens, extra_allergens)
    q_low = query.strip().lower() if query else None

    # Effective dish price cap if max_total_budget supplied (must fit dish + delivery fee)
    effective_max_dish_price = max_price
    if max_total_budget is not None:
        budget_dish_cap = max(0, max_total_budget - fee)
        effective_max_dish_price = (
            min(effective_max_dish_price, budget_dish_cap)
            if effective_max_dish_price is not None
            else budget_dish_cap
        )

    matched_restaurants: list[dict[str, Any]] = []
    seen_dish_ids: set[str] = set()
    sub_queries = split_dish_queries(query) if query else []
    matched_sub_queries: set[str] = set()
    for r in rows:
        accepting, _ = is_restaurant_accepting_orders(r.is_open, r.open_hours)
        if not include_closed and not accepting:
            continue

        # Only match at restaurant level by explicit ID or restaurant name (NEVER cuisine!).
        r_query_match = bool(q_low and is_restaurant_id_or_name_query(q_low, r.id, r.name))

        # Compute base travel info using a dummy 0-prep ETA call
        travel_eta = calculate_eta(0, r.lat, r.lng, user_coords)

        safe_dishes: list[dict[str, Any]] = []
        for d in r.dishes:
            if d.id in seen_dish_ids:
                continue
            # Strict profile + request diet check
            if not check_dish_diet(eff_diet, d.veg_type, d.jain_friendly).allowed:
                continue
            if veg_type and d.veg_type != veg_type.strip().lower():
                continue
            if jain_friendly is True and not d.jain_friendly:
                continue
            # Strict allergen safety check (never overrides profile allergies)
            effective_dish_allergens = (
                list(d.allergens) if d.allergens is not None else None
            )
            if (
                effective_dish_allergens is not None
                and is_shellfish_dish_name(d.name)
                and "shellfish" not in effective_dish_allergens
            ):
                effective_dish_allergens.append("shellfish")
            if not check_dish_allergens(all_allergens, effective_dish_allergens, d.veg_type).allowed:
                continue
            # Spice filters
            if min_spice_level is not None and d.spice_level < min_spice_level:
                continue
            if max_spice_level is not None and d.spice_level > max_spice_level:
                continue
            # Price / budget filter (includes delivery fee when max_total_budget is set)
            if effective_max_dish_price is not None and d.price > effective_max_dish_price:
                continue
            # Strict dish-intent matching with phrase awareness & multi-dish support (never cuisine fallback)
            if q_low and not r_query_match:
                dish_hits = matching_sub_queries(d.name, query or "")
                if not dish_hits:
                    continue
                matched_sub_queries.update(h.strip().lower() for h in dish_hits)
            # ETA calculation & filter
            eta = calculate_eta(d.prep_minutes, r.lat, r.lng, user_coords)
            if max_eta_minutes is not None and eta.eta_minutes > max_eta_minutes:
                continue

            seen_dish_ids.add(d.id)
            safe_dishes.append(
                serialize_dish(
                    d,
                    r,
                    eta_minutes=eta.eta_minutes,
                    travel_minutes=eta.travel_minutes,
                    distance_km=eta.distance_km,
                    location_source=eta.location_source,
                    delivery_fee_inr=fee,
                )
            )

        # Sort dishes by rating desc, then price asc, then id asc (deterministic)
        safe_dishes.sort(key=lambda x: (-x["rating"], x["price"], x["id"]))
        if not safe_dishes:
            continue

        matched_restaurants.append(
            serialize_restaurant(
                r,
                sanitize_description=sanitize_descriptions,
                distance_km=travel_eta.distance_km,
                travel_minutes=travel_eta.travel_minutes,
                location_source=travel_eta.location_source,
                matching_dishes=safe_dishes[:max_dishes_per_restaurant],
            )
        )

    total = len(matched_restaurants)
    paged = matched_restaurants[offset : offset + limit]
    eta_is_estimate = user_coords.source != "user_profile"
    no_results_message: str | None = None
    missing_dishes: list[str] = []
    if total == 0 and q_low:
        suggestion = (
            " Would you like me to search for other seafood dishes?"
            if is_shellfish_dish_name(q_low)
            else " Would you like to try a different dish or cuisine?"
        )
        no_results_message = f"I couldn't find {query.strip()} in {target_city} right now.{suggestion}"
    elif sub_queries and len(sub_queries) > 1:
        missing_dishes = [sq for sq in sub_queries if sq.strip().lower() not in matched_sub_queries]
        if missing_dishes:
            missing_str = ", ".join(missing_dishes)
            found_str = ", ".join(sq for sq in sub_queries if sq.strip().lower() in matched_sub_queries)
            no_results_message = (
                f"I found matching options for {found_str}, but couldn't find "
                f"{missing_str} in {target_city} right now."
            )
    result_payload: dict[str, Any] = {
        "restaurants": paged,
        "total": total,
        "limit": limit,
        "offset": offset,
        "city": target_city,
        "applied_filters": {
            "diet": eff_diet,
            "excluded_allergens": all_allergens,
            "allergen_disclaimer": build_allergen_disclaimer(all_allergens),
            "cuisine": cuisine,
            "query": query,
            "delivery_fee_inr": fee,
            "max_dish_price": effective_max_dish_price,
            "max_total_budget": max_total_budget,
            "max_eta_minutes": max_eta_minutes,
            "min_spice_level": min_spice_level,
            "max_spice_level": max_spice_level,
            "eta_location_source": user_coords.source,
            "eta_is_estimate": eta_is_estimate,
            "eta_disclaimer": (
                "ETA is an estimate calculated from city-centre coordinates "
                f"at {settings.default_travel_speed_kmph:g} km/h average speed. "
                "Save your delivery coordinates for an address-specific ETA."
                if eta_is_estimate
                else f"ETA calculated from your saved delivery coordinates at {settings.default_travel_speed_kmph:g} km/h average speed."
            ),
        },
    }
    if no_results_message:
        result_payload["message"] = no_results_message
    if missing_dishes:
        result_payload["missing_dishes"] = missing_dishes
    return result_payload


async def get_restaurant_detail(
    session: AsyncSession,
    restaurant_id: str,
    profile: UserProfile | None = None,
    *,
    sanitize_descriptions: bool = False,
) -> dict[str, Any] | None:
    res = await session.execute(select(Restaurant).where(Restaurant.id == restaurant_id.strip()))
    restaurant = res.scalar_one_or_none()
    if restaurant is None:
        return None
    distance_km = None
    travel_minutes = None
    location_source = None
    if profile is not None:
        try:
            coords = resolve_user_coordinates(
                profile.city, profile.latitude, profile.longitude
            )
            eta = calculate_eta(0, restaurant.lat, restaurant.lng, coords)
            distance_km = eta.distance_km
            travel_minutes = eta.travel_minutes
            location_source = eta.location_source
        except ValueError:
            pass
    return serialize_restaurant(
        restaurant,
        sanitize_description=sanitize_descriptions,
        distance_km=distance_km,
        travel_minutes=travel_minutes,
        location_source=location_source,
    )


async def get_restaurant_menu(
    session: AsyncSession,
    restaurant_id: str,
    profile: UserProfile | None = None,
    *,
    filter_for_profile: bool = False,
    sanitize_descriptions: bool = False,
) -> dict[str, Any] | None:
    res = await session.execute(
        select(Restaurant)
        .options(selectinload(Restaurant.dishes))
        .where(Restaurant.id == restaurant_id.strip())
    )
    restaurant = res.scalar_one_or_none()
    if restaurant is None:
        return None

    user_coords = None
    if profile is not None:
        try:
            user_coords = resolve_user_coordinates(
                profile.city, profile.latitude, profile.longitude
            )
        except ValueError:
            user_coords = None

    dishes_out: list[dict[str, Any]] = []
    for d in sorted(restaurant.dishes, key=lambda x: x.id):
        diet_ok = True
        allergen_ok = True
        safety_notes: list[str] = []
        if profile is not None:
            dc = check_dish_diet(profile.diet, d.veg_type, d.jain_friendly)
            ac = check_dish_allergens(profile.allergens, d.allergens, d.veg_type)
            diet_ok = dc.allowed
            allergen_ok = ac.allowed
            if not dc.allowed and dc.reason:
                safety_notes.append(dc.reason)
            if not ac.allowed and ac.reason:
                safety_notes.append(ac.reason)
        if filter_for_profile and (not diet_ok or not allergen_ok):
            continue

        eta = (
            calculate_eta(d.prep_minutes, restaurant.lat, restaurant.lng, user_coords)
            if user_coords is not None
            else None
        )
        item = serialize_dish(
            d,
            restaurant,
            eta_minutes=eta.eta_minutes if eta else None,
            distance_km=eta.distance_km if eta else None,
            location_source=eta.location_source if eta else None,
        )
        if profile is not None:
            item["safe_for_profile"] = diet_ok and allergen_ok
            item["safety_notes"] = safety_notes
        dishes_out.append(item)

    return {
        "restaurant": serialize_restaurant(
            restaurant,
            sanitize_description=sanitize_descriptions,
            location_source=user_coords.source if user_coords else None,
        ),
        "dishes": dishes_out,
        "dish_count": len(dishes_out),
    }
