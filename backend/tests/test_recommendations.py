"""The recommendation scorers: their maths, their floors, and what they say when they have nothing.

Two kinds of wrong are being guarded, and they fail in opposite directions.

A **maths** error is invisible: a decay curve that returns 1.0 for everything still produces a ranked list,
and a weighting that makes a view worth more than an order still fills the screen. So the pure functions are
asserted over their boundaries — at the half-life, one day either side of the restock floor, the empty list,
the negative age a fast device clock produces.

A **policy** error is the one a trader feels. Fourteen days of history before a restock warning, five thousand
monthly buyers and twenty thousand orders before "users like you" run at all: those numbers exist because
acting on a thin signal costs somebody money. Each floor is tested from both sides, and each fallback is
tested for the thing it must do besides returning rows — say which path produced them.

Every threshold is asserted against `settings`, never against a literal repeated in this file, so changing a
knob in config fails here instead of silently agreeing with a stale expectation.
"""

from datetime import timedelta

from httpx import AsyncClient
from pydantic import ValidationError
import pytest

from app.core.config import get_settings
from app.core.time import utc_now
from app.modules.recommendations.scoring import (
    WeightedEvent, apply_proximity, collaborative_gate, decay, dedupe_preserving_order,
    has_enough_signal, proximity_band, rank, restock_verdict, score_products,
)
from app.modules.recommendations.schemas import EventIn, EventsIn
from app.modules.recommendations.service import RecConfig
from tests.trade_support import headers, new_business, receive, register_verified, seed_product


# ---------------------------------------------------------------- the decay maths


def test_decay_halves_every_half_life_and_never_leaves_the_unit_interval() -> None:
    assert decay(0, 7) == 1.0
    assert abs(decay(7, 7) - 0.5) < 1e-12
    assert abs(decay(14, 7) - 0.25) < 1e-12
    assert abs(decay(21, 7) - 0.125) < 1e-12
    assert 0.0 < decay(365, 7) < 0.001


def test_decay_refuses_to_become_a_bonus_for_a_broken_clock_or_a_bad_half_life() -> None:
    # A device clock ahead of the server is routine in an offline queue, and it must not outrank a
    # sale that happened this second.
    assert decay(-5, 7) == 1.0
    # A misconfigured half-life of zero or less would divide by it; the answer is "no signal", not a crash
    # and not a flat list where everything is newest.
    assert decay(3, 0) == 0.0
    assert decay(3, -7) == 0.0


def test_events_are_weighted_by_kind_and_faded_by_age() -> None:
    events = [
        WeightedEvent(product_id="p-order", kind="order", days_ago=0, weight=12),
        WeightedEvent(product_id="p-view", kind="view", days_ago=0, weight=1),
        WeightedEvent(product_id="p-old-order", kind="order", days_ago=14, weight=12),
    ]
    totals = score_products(events, half_life_days=7)
    assert totals["p-order"] == pytest.approx(12.0)
    assert totals["p-view"] == pytest.approx(1.0)
    # An order a fortnight old is worth a quarter of today's — and still beats a view from right now,
    # which is the ordering the weights exist to encode.
    assert totals["p-old-order"] == pytest.approx(3.0)
    assert totals["p-old-order"] > totals["p-view"]


def test_zero_weight_and_unknown_kind_contribute_nothing() -> None:
    totals = score_products(
        [
            WeightedEvent(product_id="p-a", kind="hover", days_ago=0, weight=0),
            WeightedEvent(product_id="p-b", kind="view", days_ago=0, weight=1),
        ],
        half_life_days=7,
    )
    assert "p-a" not in totals, "a weightless event still made the list"
    assert totals["p-b"] == pytest.approx(1.0)


def test_ranking_breaks_ties_deterministically_and_honours_the_limit() -> None:
    totals = {"zeta": 5.0, "alpha": 5.0, "mid": 9.0}
    assert rank(totals, 3) == ["mid", "alpha", "zeta"]
    assert rank(totals, 1) == ["mid"]
    assert rank({}, 5) == []
    assert rank(totals, 0) == []
    assert rank(totals, -3) == []


def test_signal_floor_treats_one_event_as_an_anecdote() -> None:
    assert has_enough_signal(3, 3) is True
    assert has_enough_signal(2, 3) is False
    # A threshold of 0 or 1 must not turn the floor off: the guard is "at least one", always.
    assert has_enough_signal(0, 0) is False
    assert has_enough_signal(0, 1) is False


def test_filler_does_not_repeat_what_is_already_on_screen() -> None:
    assert dedupe_preserving_order(["a", "b", "a", "c"], {"b"}) == ["a", "c"]
    assert dedupe_preserving_order([], {"b"}) == []


# ---------------------------------------------------------------- restock floor


def test_restock_is_refused_until_the_history_floor_is_met() -> None:
    settings = get_settings()
    floor = settings.REC_RESTOCK_MIN_HISTORY_DAYS

    # One day short of the floor. This is the case that would otherwise let a single bulk sale masquerade
    # as a run rate and send the trader out to buy stock they do not need.
    almost = restock_verdict(
        product_id="p1", first_sale_days_ago=floor - 1, units_sold=400,
        on_hand=1, reorder_level=50, min_history_days=floor,
    )
    assert almost.should_restock is False
    assert "history" in almost.reason

    # Exactly at the floor, with the same numbers, the warning fires: the rule is >=, not >.
    at_floor = restock_verdict(
        product_id="p1", first_sale_days_ago=floor, units_sold=400,
        on_hand=1, reorder_level=50, min_history_days=floor,
    )
    assert at_floor.should_restock is True
    assert "reorder level" in at_floor.reason


def test_restock_survives_products_that_track_no_stock() -> None:
    """No reorder level means nothing to warn about — said plainly, not skipped in silence."""
    verdict = restock_verdict(
        product_id="p9", first_sale_days_ago=40, units_sold=100,
        on_hand=None, reorder_level=None, min_history_days=14,
    )
    assert verdict.should_restock is False
    assert "reorder level" in verdict.reason


def test_restock_warns_on_runway_even_above_the_reorder_level() -> None:
    """400 in stock looks fine until it is 20 a day: the warning is about days left, not level."""
    verdict = restock_verdict(
        product_id="p2", first_sale_days_ago=20, units_sold=8000,
        on_hand=1000, reorder_level=50, min_history_days=14,
    )
    assert verdict.should_restock is True
    assert "days" in verdict.reason

    calm = restock_verdict(
        product_id="p3", first_sale_days_ago=20, units_sold=40,
        on_hand=1000, reorder_level=50, min_history_days=14,
    )
    assert calm.should_restock is False
    assert "2.00/day" in calm.reason


# ---------------------------------------------------------------- proximity


def test_proximity_prefers_the_same_lga_then_the_same_state() -> None:
    same_city = proximity_band({"state": "Lagos", "city": "Ikeja"}, {"state": "Lagos", "city": "Ikeja"})
    same_state = proximity_band({"state": "Lagos", "city": "Ikeja"}, {"state": "Lagos", "city": "Yaba"})
    other_state = proximity_band({"state": "Lagos", "city": "Ikeja"}, {"state": "Kano", "city": "Nassarawa"})
    assert same_city > same_state > other_state


def test_an_unknown_buyer_place_is_neutral_and_does_not_sink_the_feed() -> None:
    """A buyer with no shop has no stored location. Treating that as "far away" would show every new
    buyer an empty feed, which is a worse product than showing them something a little further off."""
    neutral = proximity_band(None, {"state": "Lagos", "city": "Ikeja"})
    assert neutral == pytest.approx(1.0)
    assert proximity_band({"state": "", "city": ""}, {"state": "Lagos", "city": "Ikeja"}) == pytest.approx(1.0)


def test_proximity_only_scales_it_cannot_overrule_a_real_difference() -> None:
    totals = {"near": 1.0, "far": 40.0}
    scaled = apply_proximity(totals, {"near": 1.3, "far": 0.7})
    assert rank(scaled, 2)[0] == "far", "distance outvoted forty times the engagement"
    close = apply_proximity({"near": 1.0, "far": 1.02}, {"near": 1.3, "far": 0.7})
    assert rank(close, 2)[0] == "near", "distance failed to break a near-tie"


# ---------------------------------------------------------------- collaborative gate


def test_collaborative_filtering_is_off_until_both_thresholds_are_met() -> None:
    s = get_settings()
    need_mau, need_orders = s.REC_MIN_MONTHLY_ACTIVE_BUYERS, s.REC_MIN_ORDERS_90_DAYS

    # The shipped default: the flag itself is off, so volume alone must not enable it.
    gate = collaborative_gate(
        enabled=False, monthly_active_buyers=need_mau * 10, orders_last_90_days=need_orders * 10,
        min_monthly_active_buyers=need_mau, min_orders_last_90_days=need_orders,
    )
    assert gate.allowed is False
    assert any("config" in r for r in gate.reasons)

    for label, kwargs in {
        "short on buyers": {"monthly_active_buyers": need_mau - 1, "orders_last_90_days": need_orders},
        "short on orders": {"monthly_active_buyers": need_mau, "orders_last_90_days": need_orders - 1},
    }.items():
        refused = collaborative_gate(enabled=True, min_monthly_active_buyers=need_mau,
                                     min_orders_last_90_days=need_orders, **kwargs)
        assert refused.allowed is False, label
        # The refusal names the number, because "not now" with no figure is undebatable and unusable.
        assert any(str(v) in r for r in refused.reasons for v in kwargs.values()), label

    both = collaborative_gate(
        enabled=True, monthly_active_buyers=need_mau, orders_last_90_days=need_orders,
        min_monthly_active_buyers=need_mau, min_orders_last_90_days=need_orders,
    )
    assert both.allowed is True


def test_shipped_configuration_keeps_collaborative_filtering_switched_off() -> None:
    """Not a tautology: this pins the *default a deployment gets*, which is the thing that would silently
    change if someone flipped the flag while tuning something else."""
    cfg = RecConfig.from_settings()
    assert cfg.collaborative_enabled is False
    assert cfg.min_monthly_active_buyers == 5000
    assert cfg.min_orders_90_days == 20000
    assert cfg.restock_min_history_days == 14
    assert cfg.quicksell_half_life_days == 7
    # And the ordering that makes the weights mean anything: an order beats a save beats a view.
    assert cfg.weights["order"] > cfg.weights["save"] > cfg.weights["view"] > 0


# ---------------------------------------------------------------- request shapes


def test_event_bodies_reject_unknown_kinds_and_stray_keys() -> None:
    """A typo must fail here rather than write a row no scorer will ever count."""
    with pytest.raises(ValidationError):
        EventIn(kind="click", product_id="p" * 20)
    with pytest.raises(ValidationError):
        EventIn(kind="view", product_id="p" * 20, widget="yes")
    with pytest.raises(ValidationError):
        EventsIn(events=[])
    assert EventIn(kind="sale", product_id="p" * 20, quantity=4).kind == "sale"


# ---------------------------------------------------------------- through the API


async def _shop(client: AsyncClient, *, phone: str, name: str, state="Lagos", city="Ikeja"):
    owner = await register_verified(client, phone=phone, email=f"{phone}@e.ng", full_name=f"Owner {name}")
    tok = owner["access_token"]
    biz = await new_business(client, tok, name)
    return tok, biz


async def _log(client, tok, biz_id, events, *, backfilled=False):
    return await client.post(
        f"/api/v1/businesses/{biz_id}/recommendations/events",
        headers=headers(tok),
        json={"events": events, "backfilled": backfilled},
    )


async def test_events_log_and_quick_sell_ranks_recent_activity(client: AsyncClient) -> None:
    tok, biz = await _shop(client, phone="08067440001", name="Quick Roasters")
    rice = await seed_product(client, tok, biz["id"], name="Rice 50kg", price=5000000, cost=4000000)
    beans = await seed_product(client, tok, biz["id"], name="Beans Ebba", price=3000000, cost=2000000)

    res = await _log(client, tok, biz["id"], [
        {"kind": "sale", "product_id": rice["id"], "quantity": 4},
        {"kind": "sale", "product_id": rice["id"], "quantity": 3},
        {"kind": "view", "product_id": beans["id"]},
    ])
    assert res.status_code == 201, res.text
    assert res.json() == {"recorded": 3, "ignored": 0, "known_kinds": ["order", "sale", "save", "view"]}

    body = (await client.get(
        f"/api/v1/businesses/{biz['id']}/recommendations/quick-sell", headers=headers(tok)
    )).json()
    assert body["source"] == "quicksell"
    ids = [item["product_id"] for item in body["items"]]
    assert ids[0] == rice["id"], "two sales did not outrank one view"
    assert body["items"][0]["events"] == 2
    # The thresholds travel with the answer so the handset can compute the same thing offline.
    assert body["config"]["quicksell_half_life_days"] == get_settings().REC_QUICKSELL_HALF_LIFE_DAYS


async def test_a_kind_the_build_does_not_know_is_refused_not_recorded(client: AsyncClient) -> None:
    tok, biz = await _shop(client, phone="08067440002", name="Refuse Roasters")
    rice = await seed_product(client, tok, biz["id"], name="Rice 50kg", price=5000000)
    res = await _log(client, tok, biz["id"], [{"kind": "hover", "product_id": rice["id"]}])
    assert res.status_code == 422, res.text
    assert (await client.get(
        f"/api/v1/businesses/{biz['id']}/recommendations/quick-sell", headers=headers(tok)
    )).json()["items"] == []


async def test_future_dated_events_are_clamped_to_now(client: AsyncClient) -> None:
    """An offline handset with a fast clock must not be able to park a sale next week and rank it first."""
    tok, biz = await _shop(client, phone="08067440003", name="Clock Roasters")
    rice = await seed_product(client, tok, biz["id"], name="Rice 50kg", price=5000000)
    future = (utc_now() + timedelta(days=400)).isoformat()
    assert (await _log(client, tok, biz["id"], [{"kind": "sale", "product_id": rice["id"], "occurred_at": future}])).status_code == 201

    body = (await client.get(
        f"/api/v1/businesses/{biz['id']}/recommendations/quick-sell", headers=headers(tok)
    )).json()
    assert body["items"][0]["last_days_ago"] <= 0.01


async def test_quicksell_is_empty_with_a_reason_before_there_is_activity(client: AsyncClient) -> None:
    tok, biz = await _shop(client, phone="08067440004", name="Quiet Roasters")
    body = (await client.get(
        f"/api/v1/businesses/{biz['id']}/recommendations/quick-sell", headers=headers(tok)
    )).json()
    assert body["items"] == []
    assert body["source"] == "fallback"
    assert "not enough" in body["reason"].lower()


async def test_restock_waits_for_the_history_floor_then_fires(client: AsyncClient) -> None:
    """The exact requirement: no warning before 14 days of sales history, and a warning after it."""
    tok, biz = await _shop(client, phone="08067440005", name="Restock Roasters")
    rice = await seed_product(client, tok, biz["id"], name="Rice 50kg", price=5000000,
                              cost=4000000, reorder_level=20)
    await receive(client, tok, biz["id"],
                  [{"product_id": rice["id"], "quantity": 60, "unit_price_minor": 4000000}])

    def _sale(quantity: int, days_ago: int, tag: str):
        return client.post(
            f"/api/v1/businesses/{biz['id']}/sales",
            headers=headers(tok),
            json={
                "lines": [{"product_id": rice["id"], "quantity": quantity}],
                "client_reference": tag,
                "occurred_at": (utc_now() - timedelta(days=days_ago)).isoformat(),
            },
        )

    # Eleven days of history: real movement, and still too little to predict a run-out.
    first = await _sale(10, 11, "rec-sell-early")
    assert first.status_code == 201, first.text
    early = (await client.get(
        f"/api/v1/businesses/{biz['id']}/recommendations/restock", headers=headers(tok)
    )).json()
    assert early["items"] == []
    assert early["min_history_days"] == get_settings().REC_RESTOCK_MIN_HISTORY_DAYS
    assert "14" in early["reason"], early["reason"]

    # Push the same product's history past the floor and drain the stock under its reorder level.
    assert (await _sale(30, 16, "rec-sell-late")).status_code == 201
    late = (await client.get(
        f"/api/v1/businesses/{biz['id']}/recommendations/restock", headers=headers(tok)
    )).json()
    assert [i["product_id"] for i in late["items"]] == [rice["id"]]
    assert late["source"] == "restock"
    assert late["items"][0]["on_hand"] == 20.0
    assert "reorder level" in late["items"][0]["reason"]


async def test_voided_sales_do_not_create_demand(client: AsyncClient) -> None:
    tok, biz = await _shop(client, phone="08067440006", name="Void Roasters")
    rice = await seed_product(client, tok, biz["id"], name="Rice 50kg", price=5000000,
                              cost=4000000, reorder_level=5)
    await receive(client, tok, biz["id"], [{"product_id": rice["id"], "quantity": 100, "unit_price_minor": 4000000}])
    created = await client.post(
        f"/api/v1/businesses/{biz['id']}/sales",
        headers=headers(tok),
        json={
            "lines": [{"product_id": rice["id"], "quantity": 90}],
            "client_reference": "void-me",
            "occurred_at": (utc_now() - timedelta(days=30)).isoformat(),
        },
    )
    assert created.status_code == 201, created.text
    sale = created.json()
    voided = await client.post(
        f"/api/v1/businesses/{biz['id']}/sales/{sale['id']}/void",
        headers=headers(tok), json={"reason": "Keyed the wrong bag count"},
    )
    assert voided.status_code == 200, voided.text

    body = (await client.get(
        f"/api/v1/businesses/{biz['id']}/recommendations/restock", headers=headers(tok)
    )).json()
    assert body["items"] == [], "a cancelled sale was counted as demand"


async def test_buyer_feed_falls_back_then_personalises(client: AsyncClient) -> None:
    seller_tok, seller_biz = await _shop(client, phone="08067440007", name="Feed Seller")
    rice = await seed_product(client, seller_tok, seller_biz["id"], name="Rice 50kg", price=5000000,
                              cost=4000000, category="Grains")
    await receive(client, seller_tok, seller_biz["id"], [{"product_id": rice["id"], "quantity": 50, "unit_price_minor": 4000000}])
    assert (await client.put(
        f"/api/v1/businesses/{seller_biz['id']}/listings/{rice['id']}",
        headers=headers(seller_tok),
        json={"description": "Long grain", "min_order_quantity": 1},
    )).status_code == 200
    assert (await client.patch(
        f"/api/v1/businesses/{seller_biz['id']}/storefront",
        headers=headers(seller_tok), json={"is_discoverable": True},
    )).status_code == 200

    buyer = await register_verified(client, phone="08067440008", email="b8@e.ng", full_name="Buyer Bisi")
    bt = buyer["access_token"]

    # No history of their own: the fallback path, and the response says so.
    cold = (await client.get("/api/v1/recommendations/feed", headers=headers(bt))).json()
    assert cold["source"] == "fallback"
    assert "popular and nearby" in cold["reason"].lower()

    # Two saves later the feed is theirs, and the saved product leads with a stated reason.
    listing_id = (await client.get("/api/v1/marketplace/listings")).json()["items"][0]["id"]
    logged = await client.post(
        "/api/v1/recommendations/events",
        headers=headers(bt),
        json={"events": [{"kind": "save", "product_id": rice["id"]}] * 2},
    )
    assert logged.status_code == 201, logged.text
    assert logged.json() == {"recorded": 2, "ignored": 0, "known_kinds": ["order", "sale", "save", "view"]}
    warm = (await client.get("/api/v1/recommendations/feed", headers=headers(bt))).json()
    assert warm["source"] == "personal"
    assert warm["items"][0]["product_id"] == rice["id"]
    assert "You viewed, saved or ordered" in warm["items"][0]["why"]
    assert warm["config"]["weights"]["save"] == get_settings().REC_WEIGHT_SAVE


async def test_unpublished_products_never_appear_in_a_feed(client: AsyncClient) -> None:
    """Events outlive listings: a trader unpublishes a product, and the log still holds its views."""
    tok, biz = await _shop(client, phone="08067440009", name="Unpublished Roasters")
    rice = await seed_product(client, tok, biz["id"], name="Rice 50kg", price=5000000)
    await _log(client, tok, biz["id"], [{"kind": "order", "product_id": rice["id"]}])
    buyer = await register_verified(client, phone="08067440010", email="b10@e.ng", full_name="Buyer No")
    body = (await client.get("/api/v1/recommendations/feed", headers=headers(buyer["access_token"]))).json()
    assert rice["id"] not in [i["product_id"] for i in body["items"]]


async def test_also_bought_refuses_below_its_thresholds(client: AsyncClient, monkeypatch) -> None:
    tok, biz = await _shop(client, phone="08067440011", name="Gate Roasters")
    rice = await seed_product(client, tok, biz["id"], name="Rice 50kg", price=5000000)
    await _log(client, tok, biz["id"], [{"kind": "view", "product_id": rice["id"]}])

    buyer = await register_verified(client, phone="08067440012", email="b12@e.ng", full_name="Buyer Gate")
    body = (await client.get(
        f"/api/v1/recommendations/also-bought/{rice['id']}", headers=headers(buyer["access_token"])
    )).json()
    assert body["allowed"] is False
    assert body["items"] == []
    assert any("disabled" in r for r in body["reasons"])
    assert body["thresholds"]["monthly_active_buyers"] == get_settings().REC_MIN_MONTHLY_ACTIVE_BUYERS


async def test_also_bought_runs_once_the_flag_and_the_thresholds_clear(
    client: AsyncClient, session_factory, monkeypatch
) -> None:
    """Turn the gate on and lower it to this test's population, then prove the co-order appears.

    The rows are written directly because ordering from two products is a lot of HTTP for what is being
    asserted here — that the gate, not the maths, is what was keeping the list empty.
    """
    from app.modules.marketplace.models import Order, OrderItem
    from app.db.base import Base  # noqa: F401  (imported for the same metadata the app uses)

    monkeypatch.setenv("REC_COLLABORATIVE_ENABLED", "true")
    monkeypatch.setenv("REC_MIN_MONTHLY_ACTIVE_BUYERS", "1")
    monkeypatch.setenv("REC_MIN_ORDERS_90_DAYS", "1")
    get_settings.cache_clear()

    tok, biz = await _shop(client, phone="08067440013", name="Co Roasters")
    rice = await seed_product(client, tok, biz["id"], name="Rice 50kg", price=5000000)
    beans = await seed_product(client, tok, biz["id"], name="Beans Ebba", price=3000000)
    oil = await seed_product(client, tok, biz["id"], name="Palm Oil 5L", price=2000000)
    # Publish the two products that share an order. `also_bought` filters its output through the
    # published-listing join, so an unpublished product must not be recommended even when the co-order
    # data says it should be — that is the same rule the feed uses, tested from the other direction here.
    for product in (rice, beans):
        assert (await client.put(
            f"/api/v1/businesses/{biz['id']}/listings/{product['id']}",
            headers=headers(tok),
            json={"description": product["name"], "min_order_quantity": 1},
        )).status_code == 200
    assert (await client.patch(
        f"/api/v1/businesses/{biz['id']}/storefront", headers=headers(tok), json={"is_discoverable": True}
    )).status_code == 200

    # One buyer-side event, recorded *by the buyer* through the buyer route. The monthly-active-buyer
    # gate counts distinct users with a view/save/order, so without this the refusal is correct and the
    # test would be proving nothing about the model. Co-occurrence itself comes from the order items.

    buyer = await register_verified(client, phone="08067440014", email="b14@e.ng", full_name="Buyer Co")
    browsed = await client.post(
        "/api/v1/recommendations/events",
        headers=headers(buyer["access_token"]),
        json={"events": [{"kind": "view", "product_id": rice["id"]}]},
    )
    assert browsed.status_code == 201, browsed.text

    async with session_factory() as db:
        order = Order(
            order_number="TF-CO-1", buyer_id=buyer["user"]["id"], business_id=biz["id"],
            status="requested", currency="NGN", total_minor=100,
        )
        db.add(order)
        await db.flush()
        for product, description in ((rice, "Rice 50kg"), (beans, "Beans Ebba")):
            db.add(OrderItem(
                order_id=order.id, product_id=product["id"], description=description,
                unit="pc", quantity=1, unit_price_minor=1, line_total_minor=1,
            ))
        await db.commit()

    body = (await client.get(
        f"/api/v1/recommendations/also-bought/{rice['id']}", headers=headers(buyer["access_token"])
    )).json()
    assert body["allowed"] is True, body["reasons"]
    assert [i["product_id"] for i in body["items"]] == [beans["id"]], body
    assert body["items"][0]["co_orders"] == 1

    # And the answer changes when the flag goes back off, so it is genuinely config-driven.
    monkeypatch.setenv("REC_COLLABORATIVE_ENABLED", "false")
    get_settings.cache_clear()
    again = (await client.get(
        f"/api/v1/recommendations/also-bought/{rice['id']}", headers=headers(buyer["access_token"])
    )).json()
    assert again["allowed"] is False
    get_settings.cache_clear()


async def test_workspace_routes_are_not_readable_by_outsiders(client: AsyncClient) -> None:
    """A quick-sell list is a view onto a shop's sales velocity, so it cannot be world-readable."""
    tok, biz = await _shop(client, phone="08067440015", name="Private Roasters")
    stranger = await register_verified(client, phone="08067440016", email="b16@e.ng", full_name="Nosy Parker")
    for path in ("quick-sell", "restock", "events"):
        res = await client.get(
            f"/api/v1/businesses/{biz['id']}/recommendations/{path}", headers=headers(stranger["access_token"])
        )
        assert res.status_code in (404, 405), res.text
    unauth = await client.get(f"/api/v1/businesses/{biz['id']}/recommendations/quick-sell")
    assert unauth.status_code == 401


async def test_a_staff_member_without_sales_read_cannot_see_the_lists(client: AsyncClient) -> None:
    """The gate is the ledger's own `sales:read`, not a new invention.

    A cashier who cannot open the sales dashboard must not be able to read the restock advice that comes
    out of it — the advice is a view onto velocity and stock levels, so a separate recommendation
    permission would be a second way to leak the first. The role is built through the API with exactly one
    unrelated permission, so this fails loudly if the built-in Cashier role ever gains `sales:read`.
    """
    tok, biz = await _shop(client, phone="08067440017", name="Cashier Roasters")
    role = await client.post(
        f"/api/v1/businesses/{biz['id']}/roles",
        headers=headers(tok),
        json={"name": "Counter hand", "permissions": ["customers:read"]},
    )
    assert role.status_code == 201, role.text

    phone = "08067440018"
    await register_verified(client, phone=phone, email="s18@e.ng", full_name="Counterhand Chris")
    hire = await client.post(
        f"/api/v1/businesses/{biz['id']}/employees",
        headers=headers(tok),
        json={"phone": phone, "role_id": role.json()["id"]},
    )
    assert hire.status_code == 201, hire.text
    staff_token = (await client.post(
        "/api/v1/auth/login", json={"phone_or_email": phone, "password": "StrongPassword123"}
    )).json()["access_token"]

    res = await client.get(
        f"/api/v1/businesses/{biz['id']}/recommendations/quick-sell", headers=headers(staff_token)
    )
    assert res.status_code == 403, res.text
    assert "sales:read" in res.json()["detail"]

    # Recording an event needs only membership, so the same staffer can still log what happened at the
    # counter — the gate is on reading the shop's numbers, not on contributing to them.
    rice = await seed_product(client, tok, biz["id"], name="Rice 50kg", price=5000000)
    allowed = await client.post(
        f"/api/v1/businesses/{biz['id']}/recommendations/events",
        headers=headers(staff_token),
        json={"events": [{"kind": "view", "product_id": rice["id"]}]},
    )
    assert allowed.status_code == 201, allowed.text


async def test_config_endpoint_exposes_only_what_the_device_needs(client: AsyncClient) -> None:
    buyer = await register_verified(client, phone="08067440019", email="b19@e.ng", full_name="Buyer Cfg")
    body = (await client.get("/api/v1/recommendations/config", headers=headers(buyer["access_token"]))).json()
    assert set(body) == {
        "quicksell_half_life_days", "restock_min_history_days", "weights",
        "feed_half_life_days", "fallback_window_days",
    }
    # The collaborative gates are a platform decision and must not reach a handset that could reimplement
    # (and therefore bypass) them.
    assert "min_monthly_active_buyers" not in body
