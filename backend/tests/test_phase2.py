from datetime import timedelta

from sqlalchemy import update

from app.core.time import utc_now
from app.modules.markets.models import PriceReport
from app.modules.markets.service import integer_median
from tests.trade_support import headers, register_verified


def test_integer_median_rounds_even_middle_values_half_up() -> None:
    assert integer_median([100, 101]) == 101
    assert integer_median([101, 102]) == 102
    assert integer_median([100, 200, 300]) == 200


async def test_market_price_history_uses_exact_reported_prices_and_supported_windows(
    client, session_factory
) -> None:
    account = await register_verified(
        client, phone="08039400001", email="phase2-market@example.ng", full_name="Market Buyer"
    )
    auth = headers(account["access_token"])
    mile12 = (
        await client.post(
            "/api/v1/markets",
            headers=auth,
            json={
                "name": "Phase Two Mile 12",
                "city": "Lagos",
                "state": "Lagos",
                "latitude": 6.6,
                "longitude": 3.4,
            },
        )
    ).json()
    ojota = (
        await client.post(
            "/api/v1/markets",
            headers=auth,
            json={
                "name": "Phase Two Ojota",
                "city": "Lagos",
                "state": "Lagos",
                "latitude": 6.58,
                "longitude": 3.38,
            },
        )
    ).json()

    async def report(market: dict, product: str, price: int) -> str:
        response = await client.post(
            f"/api/v1/markets/{market['id']}/prices",
            headers=auth,
            json={"product_name": product, "unit": "bag", "price_minor": price},
        )
        assert response.status_code == 201, response.text
        return response.json()["id"]

    current_ids = [
        await report(mile12, "  Rice   50kg ", 100),
        await report(mile12, "Rice 50kg", 200),
        await report(ojota, "rice 50kg", 300),
    ]
    ten_day_ids = [
        await report(mile12, "Rice 50kg", 400),
        await report(mile12, "Rice 50kg", 600),
    ]
    old_id = await report(ojota, "Rice 50kg", 900)
    await report(mile12, "Rice bran", 777)

    now = utc_now()
    timestamps = {
        current_ids[0]: now - timedelta(minutes=10),
        current_ids[1]: now - timedelta(minutes=5),
        current_ids[2]: now,
        ten_day_ids[0]: now - timedelta(days=10),
        ten_day_ids[1]: now - timedelta(days=10, minutes=1),
        old_id: now - timedelta(days=45),
    }
    async with session_factory() as db:
        for report_id, observed_at in timestamps.items():
            await db.execute(
                update(PriceReport)
                .where(PriceReport.id == report_id)
                .values(observed_at=observed_at)
            )
        await db.commit()

    for days, expected_count in ((7, 3), (30, 5), (90, 6)):
        response = await client.get(
            "/api/v1/markets/price-history",
            headers=auth,
            params={"product": "RICE 50kg", "unit": "BAG", "days": days},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["report_count"] == expected_count
        assert body["product"] == "RICE 50kg"
        assert body["unit"] == "bag"
        assert body["days"] == days
        assert body["confidence"] == ("medium" if days == 7 else "high")
        assert body["thin_data"] is (days == 7)
        assert body["source_date"] == now.date().isoformat()
        assert body["median_price_minor"] == (200 if days == 7 else 300 if days == 30 else 350)
        assert body["lowest_price_minor"] == 100
        assert body["highest_price_minor"] == (300 if days == 7 else 600 if days == 30 else 900)
        assert len(body["points"]) == (1 if days == 7 else 2 if days == 30 else 3)

    short_window = (
        await client.get(
            "/api/v1/markets/price-history",
            headers=auth,
            params={"product": "rice 50kg", "days": 7},
        )
    ).json()
    assert short_window["unit"] == "bag"
    daily = short_window["points"][0]
    assert daily["report_count"] == 3
    assert daily["price_minor"] == 200
    assert daily["market_id"] is None and daily["market"] is None

    single_market = (
        await client.get(
            "/api/v1/markets/price-history",
            headers=auth,
            params={"product": "rice 50kg", "days": 7, "market_id": mile12["id"]},
        )
    ).json()
    assert single_market["report_count"] == 2
    assert single_market["points"][0]["market_id"] == mile12["id"]
    assert single_market["points"][0]["market"] == "Phase Two Mile 12"
    assert single_market["points"][0]["price_minor"] == 150

    # Exact canonical product-key matching: the similarly named key is not a match.
    absent = await client.get(
        "/api/v1/markets/price-history",
        headers=auth,
        params={"product": "Rice", "days": 90},
    )
    assert absent.status_code == 200, absent.text
    empty = absent.json()
    assert empty["report_count"] == 0
    assert empty["confidence"] is None
    assert empty["source_date"] is None
    assert empty["median_price_minor"] is None
    assert empty["lowest_price_minor"] is None
    assert empty["highest_price_minor"] is None
    assert empty["points"] == []
    assert empty["thin_data"] is True
    assert "No trader-reported prices" in empty["reason"]

    assert (
        await client.get(
            "/api/v1/markets/price-history", headers=auth, params={"product": "rice", "days": 14}
        )
    ).status_code == 422
    assert (
        await client.get("/api/v1/markets/price-history", params={"product": "rice"})
    ).status_code == 401
