from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.confirmation import OrderConfirmation
from app.models.dish import Dish
from app.models.order import Order
from app.models.restaurant import Restaurant
from app.simulator.worker import advance_due_orders


async def _eval_headers(client: AsyncClient, diet="veg", allergens=None, city="Bengaluru", budget=500):
    res = await client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['token']}"}


@pytest.mark.asyncio
async def test_restaurant_search_menu_and_closed_rejection(client: AsyncClient) -> None:
    headers = await _eval_headers(client, diet="veg", allergens=["peanut"], city="Bengaluru", budget=300)

    # Search respects city, diet, allergen, budget (including ₹30 delivery fee)
    res = await client.get(
        "/api/restaurants?max_total_budget=300&min_spice_level=3",
        headers=headers,
    )
    assert res.status_code == 200
    data = res.json()
    assert data["city"] == "Bengaluru"
    assert data["applied_filters"]["eta_location_source"] == "city_centre_estimate"
    for r in data["restaurants"]:
        assert r["city"] == "Bengaluru"
        assert r["is_open"] is True
        for d in r["matching_dishes"]:
            assert d["veg_type"] == "veg"
            assert "peanut" not in (d["allergens"] or [])
            assert d["price"] <= 270  # ₹300 budget minus ₹30 delivery fee
            assert d["spice_level"] >= 3

    # Cross-city query does not leak other cities
    cross = await client.get("/api/restaurants?city=Mumbai", headers=headers)
    assert cross.status_code == 200
    assert cross.json()["total"] == 0

    # Menu preserves R001 and D0001
    menu = await client.get("/api/restaurants/R001/menu", headers=headers)
    assert menu.status_code == 200
    dishes = menu.json()["dishes"]
    assert len(dishes) == 25
    d0001 = next(d for d in dishes if d["id"] == "D0001")
    assert d0001["name"] == "Mysore Masala Dosa"
    assert d0001["cuisine"] == "South Indian"
    assert d0001["safe_for_profile"] is True

    # Closed restaurant R013 (Bengaluru) cannot accept orders
    m_closed = await client.get("/api/restaurants/R013/menu", headers=headers)
    assert m_closed.status_code == 200
    assert m_closed.json()["restaurant"]["is_open"] is False
    closed_dish = m_closed.json()["dishes"][0]["id"]
    add_closed = await client.post(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": closed_dish, "quantity": 1},
    )
    assert add_closed.status_code == 409
    assert add_closed.json()["detail"]["code"] == "restaurant_closed"


@pytest.mark.asyncio
async def test_cart_order_confirmation_security_and_lifecycle(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    headers_a = await _eval_headers(client, diet="veg", allergens=["peanut"], city="Bengaluru", budget=1500)
    headers_b = await _eval_headers(client, diet="veg", allergens=[], city="Bengaluru", budget=1500)

    # Add D0001 (₹343, veg, no peanut, R001)
    add = await client.post("/api/cart/items", headers=headers_a, json={"dish_id": "D0001", "quantity": 1})
    assert add.status_code == 201, add.text
    cart = add.json()
    assert cart["subtotal"] == 343
    assert cart["delivery_fee"] == 30
    assert cart["total"] == 373
    assert cart["eta_minutes"] > 10
    item_id = cart["items"][0]["id"]

    # Reject nonveg dish D0002 (Chettinad Chicken) for veg user
    bad_diet = await client.post("/api/cart/items", headers=headers_a, json={"dish_id": "D0002", "quantity": 1})
    assert bad_diet.status_code == 422
    assert bad_diet.json()["detail"]["code"] == "diet_violation"

    # Preview 1 -> then modify cart -> old confirmation must fail!
    p1 = await client.post("/api/orders/preview", headers=headers_a)
    assert p1.status_code == 200
    cid1 = p1.json()["confirmation_id"]

    upd = await client.put(f"/api/cart/items/{item_id}", headers=headers_a, json={"quantity": 2})
    assert upd.status_code == 200
    assert upd.json()["subtotal"] == 686

    stale = await client.post("/api/orders", headers=headers_a, json={"confirmation_id": cid1})
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "cart_changed"

    # Preview 2 -> User B tries to use User A's confirmation -> 403!
    p2 = await client.post("/api/orders/preview", headers=headers_a)
    cid2 = p2.json()["confirmation_id"]
    steal = await client.post("/api/orders", headers=headers_b, json={"confirmation_id": cid2})
    assert steal.status_code == 403

    # Expire confirmation manually -> 409!
    c_row = (
        await db_session.execute(
            select(OrderConfirmation).where(OrderConfirmation.confirmation_id == cid2)
        )
    ).scalar_one()
    c_row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=10)
    await db_session.commit()
    exp = await client.post("/api/orders", headers=headers_a, json={"confirmation_id": cid2})
    assert exp.status_code == 409
    assert exp.json()["detail"]["code"] == "confirmation_expired"

    # Price change after preview -> 409!
    p3 = await client.post("/api/orders/preview", headers=headers_a)
    cid3 = p3.json()["confirmation_id"]
    dish = await db_session.get(Dish, "D0001")
    assert dish is not None
    orig_price = dish.price
    dish.price = orig_price + 50
    await db_session.commit()
    try:
        price_chg = await client.post("/api/orders", headers=headers_a, json={"confirmation_id": cid3})
        assert price_chg.status_code == 409
        assert price_chg.json()["detail"]["code"] == "price_or_cart_changed"
    finally:
        dish.price = orig_price
        await db_session.commit()

    # Restaurant closed after preview -> 409!
    p4 = await client.post("/api/orders/preview", headers=headers_a)
    cid4 = p4.json()["confirmation_id"]
    r001 = await db_session.get(Restaurant, "R001")
    assert r001 is not None
    r001.is_open = False
    await db_session.commit()
    try:
        closed_err = await client.post("/api/orders", headers=headers_a, json={"confirmation_id": cid4})
        assert closed_err.status_code == 409
        assert closed_err.json()["detail"]["code"] == "restaurant_closed"
    finally:
        r001.is_open = True
        await db_session.commit()

    # Valid confirmation succeeds atomically!
    p5 = await client.post("/api/orders/preview", headers=headers_a)
    cid5 = p5.json()["confirmation_id"]
    placed = await client.post("/api/orders", headers=headers_a, json={"confirmation_id": cid5})
    assert placed.status_code == 201, placed.text
    order = placed.json()
    order_id = order["order_id"]
    assert order["status"] == "PLACED"
    assert order["total"] == 716

    # Reusing same confirmation fails!
    reused = await client.post("/api/orders", headers=headers_a, json={"confirmation_id": cid5})
    assert reused.status_code == 409
    assert reused.json()["detail"]["code"] == "confirmation_already_used"

    # User B cannot track or cancel User A's order!
    assert (await client.get(f"/api/orders/{order_id}", headers=headers_b)).status_code == 404
    assert (await client.post(f"/api/orders/{order_id}/cancel", headers=headers_b)).status_code == 404

    # Simulator advances PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED
    o_row = await db_session.get(Order, __import__("uuid").UUID(order_id))
    assert o_row is not None
    for expected in ("ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"):
        o_row.next_transition_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        await db_session.commit()
        adv = await advance_due_orders(db_session, interval_seconds=5)
        assert adv == 1
        await db_session.refresh(o_row)
        assert o_row.status == expected

    # Cannot cancel delivered order
    cant_cancel = await client.post(f"/api/orders/{order_id}/cancel", headers=headers_a)
    assert cant_cancel.status_code == 409


@pytest.mark.asyncio
async def test_high_value_order_requires_second_confirmation_and_cancel_stops_sim(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    headers = await _eval_headers(client, diet="veg", allergens=[], city="Bengaluru", budget=5000)
    await client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 7})  # 2401 + 30 = 2431
    prev = await client.post("/api/orders/preview", headers=headers)
    assert prev.status_code == 200
    assert prev.json()["high_value_requires_reconfirm"] is True
    cid = prev.json()["confirmation_id"]

    # Without confirm_high_value=true -> rejected!
    blocked = await client.post("/api/orders", headers=headers, json={"confirmation_id": cid})
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "high_value_confirmation_required"

    # With confirm_high_value=true -> placed!
    ok = await client.post(
        "/api/orders",
        headers=headers,
        json={"confirmation_id": cid, "confirm_high_value": True},
    )
    assert ok.status_code == 201
    oid = ok.json()["order_id"]

    # Cancel while PLACED stops simulator
    canc = await client.post(f"/api/orders/{oid}/cancel", headers=headers, json={"reason": "Changed mind"})
    assert canc.status_code == 200
    assert canc.json()["status"] == "CANCELLED"
    assert canc.json()["next_transition_at"] is None
    assert await advance_due_orders(db_session) == 0
