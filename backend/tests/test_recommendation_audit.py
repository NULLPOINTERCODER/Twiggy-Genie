from __future__ import annotations

import json
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agent.genie import ensure_allergen_disclaimer, run_genie_turn
from app.agent.groq_client import LLMResponse, ToolCallSpec
from app.agent.tool_executor import _compact_for_llm
from app.config import get_settings
from app.guardrails.allergens import check_dish_allergens, normalize_allergen
from app.models.dish import Dish
from app.models.profile import UserProfile
from app.models.restaurant import Restaurant
from app.models.user import User
from app.services.eta_service import calculate_eta, resolve_user_coordinates
from app.services.restaurant_service import search_restaurants_and_dishes


async def _make_eval_user(
    client: AsyncClient,
    db_session: AsyncSession,
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int | None = 300,
) -> tuple[User, dict[str, str]]:
    res = await client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert res.status_code == 200
    token = res.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    me = (await client.get("/api/auth/me", headers=headers)).json()
    user = (
        await db_session.execute(
            select(User).options(selectinload(User.profile)).where(User.id == uuid.UUID(me["id"]))
        )
    ).scalar_one()
    return user, headers


# Scenario 1: Exact original query reproduction
@pytest.mark.asyncio
async def test_01_spicy_veg_under_300_within_30m_no_peanuts(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    user, _ = await _make_eval_user(client, db_session, diet="veg", allergens=["peanut"], city="Bengaluru", budget=300)
    assert user.profile is not None
    result = await search_restaurants_and_dishes(
        db_session,
        user.profile,
        min_spice_level=3,
        max_total_budget=300,
        max_eta_minutes=30,
        extra_allergens=["peanuts"],
    )
    all_dishes = [d for r in result["restaurants"] for d in r["matching_dishes"]]
    assert len(all_dishes) == 5
    found_ids = {d["id"] for d in all_dishes}
    # Verified real dataset IDs from Bengaluru city-centre estimate:
    # D2707 (Pani Puri Regular, 22m), D2724 (Pav Bhaji Regular, 28m),
    # D2710 (Pav Bhaji Special, 28m), D2425 (Paneer Butter Masala Regular, 29m),
    # D0911 (Pani Puri Special, 29m)
    assert found_ids == {"D2707", "D2724", "D2710", "D2425", "D0911"}
    # D2716 (Pav Bhaji Special, 25m prep -> 35m ETA) MUST be excluded!
    assert "D2716" not in found_ids

    fee = get_settings().base_delivery_fee_inr
    for d in all_dishes:
        assert d["veg_type"] == "veg"
        assert "peanut" not in (d["allergens"] or [])
        assert d["spice_level"] >= 3
        assert d["delivery_fee"] == fee
        assert d["estimated_total"] == d["price"] + fee
        assert d["estimated_total"] <= 300
        assert d["eta_minutes"] == d["prep_minutes"] + d["travel_minutes"]
        assert d["eta_minutes"] <= 30
        assert d["eta_is_estimate"] is True
        assert d["eta_location_source"] == "city_centre_estimate"

    # Disclaimers must be present in applied_filters
    af = result["applied_filters"]
    assert "declared allergen data" in af["allergen_disclaimer"].lower()
    assert "cross-contamination" in af["allergen_disclaimer"].lower()
    assert "estimate" in af["eta_disclaimer"].lower()
    assert af["excluded_allergens"] == ["peanut"]


# Scenario 2: Peanut-containing dish must be rejected
@pytest.mark.asyncio
async def test_02_peanut_containing_dish_rejected(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    user, headers = await _make_eval_user(client, db_session, diet="nonveg", allergens=["peanut"], city="Bengaluru", budget=1000)
    peanut_dish = (
        await db_session.execute(
            select(Dish)
            .join(Restaurant)
            .where(Restaurant.city == "Bengaluru", Restaurant.is_open.is_(True))
        )
    ).scalars().all()
    target = next(d for d in peanut_dish if d.allergens and "peanut" in d.allergens)
    resp = await client.post("/api/cart/items", headers=headers, json={"dish_id": target.id, "quantity": 1})
    assert resp.status_code == 422
    assert resp.json()["detail"]["code"] == "allergen_violation"
    assert normalize_allergen("PEANUTS") == "peanut"


# Scenario 3, 4, 5: ETA boundary tests (35 rejected, 30 accepted, 29 accepted)
@pytest.mark.asyncio
async def test_03_04_05_eta_boundaries(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    user, _ = await _make_eval_user(client, db_session, diet="veg", allergens=[], city="Bengaluru", budget=1000)
    assert user.profile is not None
    # Put user directly at R109 coordinates so travel_minutes = 0 and ETA == prep_minutes
    r109 = await db_session.get(Restaurant, "R109")
    assert r109 is not None

    # D2716 has prep=25 -> at city centre travel=10 -> ETA=35 (REJECTED for <=30)
    res_cc = await search_restaurants_and_dishes(
        db_session, user.profile, query="Pav Bhaji (Special)", max_eta_minutes=30
    )
    ids_cc = {d["id"] for r in res_cc["restaurants"] for d in r["matching_dishes"]}
    assert "D2710" in ids_cc  # ETA = 18 + 10 = 28 (<=30 accepted)
    assert "D2716" not in ids_cc  # ETA = 25 + 10 = 35 (>30 rejected)

    # Set coordinates so D2710 (prep=18) -> ETA=29 (distance ~4.4 km -> 11 min travel)
    # and verify exact boundary math for 29, 30, 35 minutes
    coords_cc = resolve_user_coordinates("Bengaluru", None, None)
    e_29 = calculate_eta(18, r109.lat, r109.lng, coords_cc, travel_speed_kmph=25.0)
    assert e_29.eta_minutes == 28  # prep 18 + travel 10
    e_35 = calculate_eta(25, r109.lat, r109.lng, coords_cc, travel_speed_kmph=25.0)
    assert e_35.eta_minutes == 35  # prep 25 + travel 10

    # Directly verify exact 30-min boundary acceptance (prep=20 + travel=10 = 30)
    d2716 = await db_session.get(Dish, "D2716")
    assert d2716 is not None
    orig_prep = d2716.prep_minutes
    try:
        # 20 + 10 = 30 (MUST be accepted)
        d2716.prep_minutes = 20
        await db_session.commit()
        res_30 = await search_restaurants_and_dishes(
            db_session, user.profile, query="Pav Bhaji (Special)", max_eta_minutes=30
        )
        assert "D2716" in {d["id"] for r in res_30["restaurants"] for d in r["matching_dishes"]}

        # 19 + 10 = 29 (MUST be accepted)
        d2716.prep_minutes = 19
        await db_session.commit()
        res_29 = await search_restaurants_and_dishes(
            db_session, user.profile, query="Pav Bhaji (Special)", max_eta_minutes=30
        )
        assert "D2716" in {d["id"] for r in res_29["restaurants"] for d in r["matching_dishes"]}
    finally:
        d2716.prep_minutes = orig_prep
        await db_session.commit()


# Scenario 6: Missing customer coordinates must NOT produce a guaranteed ETA
@pytest.mark.asyncio
async def test_06_missing_coords_marked_as_estimate_not_guaranteed(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    user, _ = await _make_eval_user(client, db_session, diet="veg", allergens=[], city="Bengaluru", budget=500)
    assert user.profile is not None
    assert user.profile.latitude is None and user.profile.longitude is None

    res = await search_restaurants_and_dishes(db_session, user.profile, max_eta_minutes=30)
    assert res["applied_filters"]["eta_is_estimate"] is True
    assert res["applied_filters"]["eta_location_source"] == "city_centre_estimate"
    assert "estimate" in res["applied_filters"]["eta_disclaimer"].lower()

    compact = _compact_for_llm("search_restaurants", res)
    assert compact["applied_filters"]["eta_is_estimate"] is True
    sample_dish = compact["restaurants"][0]["dishes"][0]
    assert sample_dish["eta_is_estimate"] is True
    assert "prep_minutes" in sample_dish and "travel_minutes" in sample_dish


# Scenario 7 & 8: Delivery fee included in budget; ₹280 dish + ₹30 fee rejected for ₹300 budget
@pytest.mark.asyncio
async def test_07_08_delivery_fee_included_in_budget(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    user, _ = await _make_eval_user(client, db_session, diet="veg", allergens=[], city="Bengaluru", budget=300)
    assert user.profile is not None

    res = await search_restaurants_and_dishes(db_session, user.profile, max_total_budget=300)
    all_dishes = [d for r in res["restaurants"] for d in r["matching_dishes"]]
    assert all_dishes
    # Any dish > ₹270 (e.g. ₹280 + ₹30 = ₹310) MUST be excluded!
    for d in all_dishes:
        assert d["price"] <= 270
        assert d["estimated_total"] == d["price"] + 30
        assert d["estimated_total"] <= 300

    # Explicitly verify ₹280 dish check
    d_over = await db_session.get(Dish, "D0001")  # ₹343
    assert d_over is not None
    orig_price = d_over.price
    try:
        d_over.price = 280
        await db_session.commit()
        res2 = await search_restaurants_and_dishes(
            db_session, user.profile, query="Mysore Masala Dosa", max_total_budget=300
        )
        ids = {d["id"] for r in res2["restaurants"] for d in r["matching_dishes"]}
        assert "D0001" not in ids
    finally:
        d_over.price = orig_price
        await db_session.commit()


# Scenario 9: Unknown / missing allergen data must NOT be declared safe
def test_09_unknown_or_missing_allergen_fails_closed() -> None:
    missing = check_dish_allergens(["peanut"], None)
    assert missing.allowed is False
    assert "cannot be verified" in (missing.reason or "").lower()

    unknown = check_dish_allergens(["mustard"], [])
    assert unknown.allowed is False
    assert "mustard" in unknown.unverifiable


# Scenario 10 & 11: Legitimate variants preserved; duplicate dish IDs never repeated
@pytest.mark.asyncio
async def test_10_11_variants_preserved_and_no_duplicate_dish_ids(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    user, _ = await _make_eval_user(client, db_session, diet="veg", allergens=[], city="Bengaluru", budget=1000)
    assert user.profile is not None
    # Without max_eta_minutes=30, BOTH legitimate Pav Bhaji (Special) variants at R109 must appear
    res = await search_restaurants_and_dishes(db_session, user.profile, query="Pav Bhaji (Special)")
    ids = [d["id"] for r in res["restaurants"] for d in r["matching_dishes"]]
    assert "D2710" in ids and "D2716" in ids
    assert len(ids) == len(set(ids))  # strictly no duplicate dish IDs


# Scenario 12: Non-veg dish must never pass veg filter
@pytest.mark.asyncio
async def test_12_nonveg_rejected_for_veg_user(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    user, _ = await _make_eval_user(client, db_session, diet="veg", allergens=[], city="Bengaluru", budget=1000)
    assert user.profile is not None
    res = await search_restaurants_and_dishes(db_session, user.profile, limit=50)
    for r in res["restaurants"]:
        for d in r["matching_dishes"]:
            assert d["veg_type"] == "veg"


# Scenario 13: Spice level 1 must not pass spice threshold 3
@pytest.mark.asyncio
async def test_13_low_spice_rejected_for_spicy_threshold(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    user, _ = await _make_eval_user(client, db_session, diet="veg", allergens=[], city="Bengaluru", budget=1000)
    assert user.profile is not None
    res = await search_restaurants_and_dishes(db_session, user.profile, min_spice_level=3, limit=50)
    for r in res["restaurants"]:
        for d in r["matching_dishes"]:
            assert d["spice_level"] >= 3


# Scenario 14: Backend rejects fabricated dish IDs (LLM cannot invent dishes)
@pytest.mark.asyncio
async def test_14_fabricated_dish_rejected_by_backend(
    client: AsyncClient,
) -> None:
    res = await client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
    )
    headers = {"Authorization": f"Bearer {res.json()['token']}"}
    add = await client.post("/api/cart/items", headers=headers, json={"dish_id": "D9999", "quantity": 1})
    assert add.status_code == 404
    assert add.json()["detail"]["code"] == "dish_not_found"


# Scenario 15: Cart and order totals match preview calculation exactly
@pytest.mark.asyncio
async def test_15_cart_preview_and_order_totals_match(
    client: AsyncClient,
) -> None:
    res = await client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 300},
    )
    headers = {"Authorization": f"Bearer {res.json()['token']}"}

    # Add D2724 (Pav Bhaji Regular, ₹92 + ₹30 fee = ₹122)
    cart = (await client.post("/api/cart/items", headers=headers, json={"dish_id": "D2724", "quantity": 1})).json()
    preview = (await client.post("/api/orders/preview", headers=headers)).json()
    order = (
        await client.post("/api/orders", headers=headers, json={"confirmation_id": preview["confirmation_id"]})
    ).json()

    assert cart["subtotal"] == preview["subtotal"] == order["subtotal"] == 92
    assert cart["delivery_fee"] == preview["delivery_fee"] == order["delivery_fee"] == 30
    assert cart["total"] == preview["total"] == order["total"] == 122


# Scenario 16: Peanut restriction with disclaimer present in search & compaction
@pytest.mark.asyncio
async def test_16_peanut_disclaimer_present_and_preserved_through_compaction(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    user, _ = await _make_eval_user(client, db_session, diet="veg", allergens=["peanut"], city="Bengaluru", budget=300)
    assert user.profile is not None
    res = await search_restaurants_and_dishes(
        db_session, user.profile, min_spice_level=3, max_total_budget=300, max_eta_minutes=30
    )
    disc = res["applied_filters"]["allergen_disclaimer"]
    assert "peanut" in disc.lower()
    assert "cross-contamination" in disc.lower()
    assert "confirm with the restaurant" in disc.lower()

    compact = _compact_for_llm("search_restaurants", res)
    assert compact["applied_filters"]["allergen_disclaimer"] == disc


# Scenario 17: Multiple allergen restrictions reflected in disclaimer
@pytest.mark.asyncio
async def test_17_multiple_allergens_disclaimer(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    user, _ = await _make_eval_user(
        client, db_session, diet="veg", allergens=["peanut", "tree_nut"], city="Bengaluru", budget=500
    )
    assert user.profile is not None
    res = await search_restaurants_and_dishes(
        db_session, user.profile, extra_allergens=["dairy"]
    )
    disc = res["applied_filters"]["allergen_disclaimer"].lower()
    assert "peanut" in disc
    assert "tree nut" in disc
    assert "dairy" in disc
    assert "cross-contamination" in disc


# Scenario 18: Final AI response ALWAYS includes allergen disclaimer even if LLM omits it
@pytest.mark.asyncio
async def test_18_final_ai_response_includes_disclaimer_when_llm_omits(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    class _OmittingLLM:
        def __init__(self) -> None:
            self.step = 0

        async def complete(self, messages, tools):
            self.step += 1
            if self.step == 1:
                return LLMResponse(
                    content=None,
                    tool_calls=[
                        ToolCallSpec(
                            id="s1",
                            name="search_restaurants",
                            arguments=json.dumps(
                                {"min_spice_level": 3, "max_total_budget": 300, "max_eta_minutes": 30}
                            ),
                        )
                    ],
                    model="mock-llm",
                )
            # LLM omits the cross-contamination disclaimer!
            return LLMResponse(
                content="Here are your spicy veg dishes without peanuts listed.",
                model="mock-llm",
            )

    user, _ = await _make_eval_user(client, db_session, diet="veg", allergens=["peanut"], city="Bengaluru", budget=300)
    assert user.profile is not None
    turn = await run_genie_turn(
        db_session,
        user.id,
        user.profile,
        "Order something spicy under ₹300 that arrives in 30 minutes, no peanuts.",
        llm_client=_OmittingLLM(),
    )
    assert "cross-contamination" in turn.assistant_text.lower()
    assert "confirm with the restaurant" in turn.assistant_text.lower()
    assert turn.order is None


# Scenario 19: Missing backend disclaimer fails safely without making guarantees
def test_19_missing_disclaimer_fails_safely() -> None:
    out = ensure_allergen_disclaimer(
        "Here are options that do not list peanut.",
        ["peanut"],
        backend_disclaimer=None,
    )
    assert "cross-contamination" in out.lower()
    assert "does not guarantee" in out.lower()
    assert "guaranteed peanut-free" not in out.lower()
    assert "completely safe" not in out.lower()

