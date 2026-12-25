from httpx import AsyncClient

from tests.conftest import complete_phone_verification


async def _register(
    client: AsyncClient, phone: str, name: str, email: str
) -> dict[str, str]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "phone": phone,
            "full_name": name,
            "password": "StrongPassword123",
            "email": email,
            "date_of_birth": "1990-01-01",
            "terms_accepted": True,
            "privacy_accepted": True,
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    # Full access follows tracking consent (the OTP step alone no longer
    # unlocks it), so a tenant that wants to create a business consents first.
    # This mirrors what the app must do for a real user, and keeps the
    # isolation test about isolation.
    verified = await complete_phone_verification(client, data["access_token"], phone)
    consented = await client.post(
        "/api/v1/auth/me/tracking-consent",
        headers={"Authorization": f"Bearer {verified['access_token']}"},
        json={"granted": True},
    )
    assert consented.status_code == 200, consented.text
    return {
        "user_id": verified["user"]["id"],
        "token": verified["access_token"],
    }


async def test_business_onboarding_unique_seller_code_and_isolation(
    client: AsyncClient,
) -> None:
    user_a = await _register(
        client, "08011112222", "Chidinma Frozen Foods", "chidinma@example.com"
    )
    user_b = await _register(
        client, "08033334444", "Ibrahim Electronics", "ibrahim@example.com"
    )

    headers_a = {"Authorization": f"Bearer {user_a['token']}"}
    headers_b = {"Authorization": f"Bearer {user_b['token']}"}

    biz_a_resp = await client.post(
        "/api/v1/businesses",
        headers=headers_a,
        json={
            "name": "Chidinma Cold Room",
            "category": "frozen_food",
            "operating_type": "both",
            "state": "Lagos",
            "city": "Ikeja",
            "bank_names": ["GTBank", "OPay"],
        },
    )
    assert biz_a_resp.status_code == 201, biz_a_resp.text
    biz_a = biz_a_resp.json()
    assert biz_a["seller_code"].startswith("TF-")
    assert biz_a["country_code"] == "NG"
    assert biz_a["currency"] == "NGN"
    assert biz_a["timezone"] == "Africa/Lagos"

    biz_b_resp = await client.post(
        "/api/v1/businesses",
        headers=headers_b,
        json={
            "name": "Ibrahim Gadgets Accra",
            "category": "electronics",
            "operating_type": "retailer",
            "country_code": "GH",
            "currency": "GHS",
            "timezone": "Africa/Accra",
        },
    )
    assert biz_b_resp.status_code == 201
    biz_b = biz_b_resp.json()
    assert biz_b["seller_code"] != biz_a["seller_code"]
    assert biz_b["country_code"] == "GH"
    assert biz_b["currency"] == "GHS"

    # Default Main Branch created automatically
    branches_a = await client.get(
        f"/api/v1/businesses/{biz_a['id']}/branches",
        headers=headers_a,
    )
    assert branches_a.status_code == 200
    assert len(branches_a.json()) == 1
    assert branches_a.json()[0]["is_headquarters"] is True

    # Onboarding progress check
    onboarding = await client.get(
        f"/api/v1/businesses/{biz_a['id']}/onboarding",
        headers=headers_a,
    )
    assert onboarding.status_code == 200
    assert "banks_configured" in onboarding.json()["completed_steps"]

    # Multi-tenant isolation: User B must NOT access User A's business
    # Returns 404 to avoid revealing business existence/ownership
    cross_get = await client.get(
        f"/api/v1/businesses/{biz_a['id']}",
        headers=headers_b,
    )
    assert cross_get.status_code == 404

    cross_patch = await client.patch(
        f"/api/v1/businesses/{biz_a['id']}",
        headers=headers_b,
        json={"name": "Hijacked Business"},
    )
    assert cross_patch.status_code == 404

    cross_branch = await client.post(
        f"/api/v1/businesses/{biz_a['id']}/branches",
        headers=headers_b,
        json={"name": "Rogue Branch"},
    )
    assert cross_branch.status_code == 404
