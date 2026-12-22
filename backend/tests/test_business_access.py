"""`GET /businesses/{id}/access` — the endpoint the AI assistant service depends on.

The assistant must answer "who dey owe me?" without ever deciding a role for itself, and it must not be able to
ask about a business the caller does not belong to. It can only do that if the API tells it, in so many words,
what the caller may see. Before this endpoint existed the service had to infer role from which endpoints
happened to answer 403, which meant its local permission check was a guess dressed up as a rule.

What these tests protect, in order:

1. the permission list returned here is the **same set the gates enforce** — a mismatch makes the assistant
   either refuse a question the trader is entitled to, or fetch data it should not have fetched;
2. an outsider gets 404, the same code as a business that does not exist, so membership is not discoverable;
3. nothing sensitive rides along in the body: no token, no hash, no other member's private detail.
"""

from httpx import AsyncClient

from app.modules.businesses.models import ALL_PERMISSIONS
from tests.trade_support import headers, new_business, register_verified


async def _owner(client: AsyncClient, phone: str, email: str, name: str) -> tuple[str, dict]:
    auth = await register_verified(client, phone=phone, email=email, full_name=name)
    business = await new_business(client, auth["access_token"], f"{name}'s provisions store")
    return business["id"], auth


async def _role_id(client: AsyncClient, auth: dict, business_id: str, role_name: str) -> str:
    resp = await client.get(
        f"/api/v1/businesses/{business_id}/roles", headers=headers(auth["access_token"])
    )
    assert resp.status_code == 200, resp.text
    return {r["name"]: r["id"] for r in resp.json()}[role_name]


async def _access(client: AsyncClient, token: str, business_id: str):
    return await client.get(
        f"/api/v1/businesses/{business_id}/access", headers=headers(token)
    )


async def test_the_owner_sees_the_whole_permission_registry(client: AsyncClient) -> None:
    """Owners follow the registry, so a permission added next month reaches them without a migration."""
    business_id, auth = await _owner(client, "08090000101", "access-owner@example.com", "Aunty Bisi")
    resp = await _access(client, auth["access_token"], business_id)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["business_id"] == business_id
    assert body["business_name"] == "Aunty Bisi's provisions store"
    assert body["user_id"] == auth["user"]["id"]
    assert body["role_name"] == "Owner"
    assert body["is_owner"] is True
    assert sorted(body["permissions"]) == sorted(ALL_PERMISSIONS)
    # The assistant computes "today" from this rather than from the server clock or the phone's locale.
    assert body["timezone"] == "Africa/Lagos"


async def test_a_limited_employee_sees_only_their_role_and_no_more(client: AsyncClient) -> None:
    business_id, owner = await _owner(client, "08090000102", "access-hr@example.com", "Mallam Sani")
    cashier_role = await _role_id(client, owner, business_id, "Cashier")
    worker = await register_verified(
        client, phone="08090000103", email="access-cashier@example.com", full_name="Ifeoma"
    )
    hire = await client.post(
        f"/api/v1/businesses/{business_id}/employees",
        headers=headers(owner["access_token"]),
        json={"phone": "08090000103", "role_id": cashier_role},
    )
    assert hire.status_code == 201, hire.text

    resp = await _access(client, worker["access_token"], business_id)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["is_owner"] is False
    assert body["role_name"] == "Cashier"
    assert "financials:read" not in body["permissions"], (
        f"the cashier's access list is wider than the role: {body['permissions']}"
    )


async def test_the_access_list_agrees_with_what_the_gates_enforce(client: AsyncClient) -> None:
    """The invariant the assistant is built on.

    The service refuses a question locally when this list says the caller cannot see it. If the list and the
    gates disagree in the *strict* direction — the list grants something the endpoint refuses — the assistant
    tells a trader about a permission they do not have. If they disagree the other way, it refuses a question
    they were entitled to. Both are silent, so both are checked here.
    """
    business_id, owner = await _owner(client, "08090000104", "access-gates@example.com", "Ngozi Goods")
    stock_only = await client.post(
        f"/api/v1/businesses/{business_id}/roles",
        headers=headers(owner["access_token"]),
        json={"name": "Store keeper", "permissions": ["inventory:read"]},
    )
    assert stock_only.status_code == 201, stock_only.text
    worker = await register_verified(
        client, phone="08090000105", email="access-store@example.com", full_name="Tunde"
    )
    hire = await client.post(
        f"/api/v1/businesses/{business_id}/employees",
        headers=headers(owner["access_token"]),
        json={"phone": "08090000105", "role_id": stock_only.json()["id"]},
    )
    assert hire.status_code == 201, hire.text
    token = worker["access_token"]

    body = (await _access(client, token, business_id)).json()
    assert body["permissions"] == ["inventory:read"], body["permissions"]

    granted = await client.get(
        f"/api/v1/businesses/{business_id}/products", headers=headers(token)
    )
    refused = await client.get(
        f"/api/v1/businesses/{business_id}/debts", headers=headers(token)
    )
    assert granted.status_code == 200, granted.text
    assert refused.status_code == 403, refused.text
    # The refusal names the key, which is what lets the assistant repeat the rule instead of paraphrasing it.
    assert "financials:read" in refused.text


async def test_a_non_member_gets_the_same_answer_as_a_missing_business(client: AsyncClient) -> None:
    """404 for both. A 403 here would confirm the business exists and that somebody is hiding you from it."""
    business_id, _owner_auth = await _owner(client, "08090000106", "access-insider@example.com", "Uche Supplies")
    stranger = await register_verified(
        client, phone="08090000107", email="access-stranger@example.com", full_name="Stranger"
    )
    missing = await _access(client, stranger["access_token"], business_id)
    assert missing.status_code == 404, missing.text

    invented = await _access(client, stranger["access_token"], "00000000-0000-0000-0000-000000000000")
    assert invented.status_code == 404, invented.text
    assert invented.json()["detail"] == missing.json()["detail"], (
        "the two answers differ, which tells a caller which businesses exist"
    )


async def test_no_token_and_a_forged_token_are_both_refused(client: AsyncClient) -> None:
    business_id, _owner_auth = await _owner(client, "08090000108", "access-auth@example.com", "Halima Trade")
    anonymous = await client.get(f"/api/v1/businesses/{business_id}/access")
    assert anonymous.status_code == 401, anonymous.text

    forged = await client.get(
        f"/api/v1/businesses/{business_id}/access", headers=headers("not-a-real-jwt")
    )
    assert forged.status_code == 401, forged.text


async def test_a_deactivated_employee_loses_the_endpoint_immediately(client: AsyncClient) -> None:
    """Firing somebody must cut the assistant off in the same request, not at their next sign-in."""
    business_id, owner = await _owner(client, "08090000109", "access-fire@example.com", "Emeka Holdings")
    role = await _role_id(client, owner, business_id, "Cashier")
    worker = await register_verified(
        client, phone="08090000110", email="access-fired@example.com", full_name="Asha"
    )
    hire = await client.post(
        f"/api/v1/businesses/{business_id}/employees",
        headers=headers(owner["access_token"]),
        json={"phone": "08090000110", "role_id": role},
    )
    assert hire.status_code == 201, hire.text
    membership_id = hire.json()["membership_id"]
    token = worker["access_token"]
    assert (await _access(client, token, business_id)).status_code == 200

    off = await client.post(
        f"/api/v1/businesses/{business_id}/employees/{membership_id}/deactivate",
        headers=headers(owner["access_token"]),
        # The API requires a reason: a deactivated employee may still have open invoices.
        json={"reason": "Left the business"},
    )
    assert off.status_code == 200, off.text
    assert off.json()["is_active"] is False
    assert (await _access(client, token, business_id)).status_code == 404


async def test_the_branch_a_worker_belongs_to_is_reported(client: AsyncClient) -> None:
    """A branch cashier's numbers are their branch's. The assistant needs to know which branch that is."""
    business_id, owner = await _owner(client, "08090000111", "access-branch@example.com", "Bello Mart")
    branch = await client.post(
        f"/api/v1/businesses/{business_id}/branches",
        headers=headers(owner["access_token"]),
        json={"name": "Second Floor", "pin": "4821"},
    )
    assert branch.status_code == 201, branch.text
    role = await _role_id(client, owner, business_id, "Cashier")
    worker = await register_verified(
        client, phone="08090000112", email="access-branch-worker@example.com", full_name="Femi"
    )
    hire = await client.post(
        f"/api/v1/businesses/{business_id}/employees",
        headers=headers(owner["access_token"]),
        json={"phone": "08090000112", "role_id": role, "branch_id": branch.json()["id"]},
    )
    assert hire.status_code == 201, hire.text

    body = (await _access(client, worker["access_token"], business_id)).json()
    assert body["branch_id"] == branch.json()["id"]
    assert body["role_name"] == "Cashier"


async def test_the_body_carries_no_credential_or_another_members_detail(client: AsyncClient) -> None:
    """The assistant forwards this JSON into a response body the trader can see.

    A field containing a refresh token, a password hash, or a co-worker's phone number would leave this service
    and reach a log or a screen. The shape is asserted rather than the current behaviour being trusted.
    """
    business_id, auth = await _owner(client, "08090000113", "access-shape@example.com", "Rice Queen")
    body = (await _access(client, auth["access_token"], business_id)).json()
    assert set(body) == {
        "business_id", "business_name", "user_id", "role_name", "is_owner",
        "permissions", "branch_id", "branch_pin", "timezone",
    }, sorted(body)
    text = str(body)
    for leak in ("eyJ", "argon2", "$argon", "password", "access_token", "refresh_token"):
        assert leak not in text, f"{leak!r} appears in the access response"
