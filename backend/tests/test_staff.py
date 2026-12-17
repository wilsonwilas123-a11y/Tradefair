"""Employee and role management, and the permission effects those endpoints are supposed to have.

Two things are being tested here, and the second one only means something because of the first.

The endpoints themselves: hiring through the API, moving someone between roles, deactivating
them, and the guards on role editing.

The gates. `tests/test_trade_reporting.py` and `tests/test_trade_catalogue.py` assert that a
cashier cannot read the P&L, but until this file existed the only way to *make* a cashier was
for the test helper to rewrite the permissions of the built-in Cashier role in that business.
A test that mutates the definition of "Cashier" and then checks what a cashier can do is
checking its own handiwork; it would have stayed green if `require_business_access` ignored
permissions entirely, because the role it asserted on was not the role the product ships. So
the permission cases below stage every employee with `POST /roles` and `POST /employees`, and
the first case in the file is the one that refuses to be staged any more: the built-in roles
cannot be overwritten.
"""

from httpx import AsyncClient
import pytest

from tests.trade_support import (
    add_member,
    headers,
    new_business,
    receive,
    register_verified,
    seed_product,
)

RoleNotFound = "Role not found."


async def _owner(client: AsyncClient, phone: str, email: str, name: str) -> tuple[str, dict]:
    """A verified owner and their business."""
    auth = await register_verified(client, phone=phone, email=email, full_name=name)
    business = await new_business(client, auth["access_token"], f"{name}'s shop")
    return business["id"], auth


async def _hire(
    client: AsyncClient,
    owner_auth: dict,
    business_id: str,
    *,
    role_id: str,
    phone: str,
    email: str,
    full_name: str,
    branch_id: str | None = None,
) -> dict:
    """Register a worker and add them to the business through the API."""
    worker = await register_verified(
        client, phone=phone, email=email, full_name=full_name
    )
    body: dict = {"phone": phone, "role_id": role_id}
    if branch_id:
        body["branch_id"] = branch_id
    resp = await client.post(
        f"/api/v1/businesses/{business_id}/employees",
        headers=headers(owner_auth["access_token"]),
        json=body,
    )
    assert resp.status_code == 201, resp.text
    result = resp.json()
    result["_auth"] = worker
    return result


async def _roles(client: AsyncClient, auth: dict, business_id: str) -> dict[str, dict]:
    resp = await client.get(
        f"/api/v1/businesses/{business_id}/roles", headers=headers(auth["access_token"])
    )
    assert resp.status_code == 200, resp.text
    return {r["name"]: r for r in resp.json()}


async def _make_role(
    client: AsyncClient, auth: dict, business_id: str, name: str, permissions: list[str]
) -> dict:
    resp = await client.post(
        f"/api/v1/businesses/{business_id}/roles",
        headers=headers(auth["access_token"]),
        json={"name": name, "permissions": permissions},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


# ------------------------------------------------ built-in roles are fixed ----


async def test_builtin_cashier_role_cannot_be_rewritten(client: AsyncClient) -> None:
    """The hole this whole file exists to close.

    A custom role is what the app offers; Owner and Cashier are the two shapes every business
    starts with, and they are also the shapes the tests and the support team reason about. If
    a manager can set Cashier's permissions, then "a cashier cannot see the books" is a claim
    about whichever row happens to be called Cashier.
    """
    business_id, auth = await _owner(client, "08031230001", "b1@example.com", "Bola Adebayo")
    roles = await _roles(client, auth, business_id)
    cashier = roles["Cashier"]
    owner = roles["Owner"]
    assert cashier["is_system"] is True and cashier["editable"] is False
    assert sorted(cashier["permissions"]) == [
        "customers:read",
        "inventory:read",
        "sales:create",
        "sales:read",
    ]
    assert owner["is_system"] is True and owner["editable"] is False

    # The exact overwrite the old test helper performed, now attempted over HTTP.
    resp = await client.patch(
        f"/api/v1/businesses/{business_id}/roles/{cashier['id']}",
        headers=headers(auth["access_token"]),
        json={"permissions": ["sales:create", "financials:read"]},
    )
    assert resp.status_code == 409, resp.text
    assert "built-in" in resp.json()["detail"]
    assert sorted(cashier["permissions"]) == [
        "customers:read",
        "inventory:read",
        "sales:create",
        "sales:read",
    ]

    # Renaming is refused for the same reason: the name is part of the guarantee.
    rename = await client.patch(
        f"/api/v1/businesses/{business_id}/roles/{cashier['id']}",
        headers=headers(auth["access_token"]),
        json={"name": "Superuser"},
    )
    assert rename.status_code == 409, rename.text

    assert sorted((await _roles(client, auth, business_id))["Cashier"]["permissions"]) == [
        "customers:read",
        "inventory:read",
        "sales:create",
        "sales:read",
    ], "the refused write must not have landed anyway"


async def test_owner_role_holds_every_permission_and_cannot_be_diluted(
    client: AsyncClient,
) -> None:
    """The Owner row *is* the definition of owner access, so it is the registry itself.

    Any new permission key must reach owners without a migration, and must not be revocable
    through the API — otherwise the owner's access would depend on a row this API can edit.
    """
    from app.modules.businesses.models import ALL_PERMISSIONS

    business_id, auth = await _owner(client, "08031230002", "b2@example.com", "Chidi Nwosu")
    owner = (await _roles(client, auth, business_id))["Owner"]
    assert sorted(owner["permissions"]) == sorted(ALL_PERMISSIONS)

    resp = await client.patch(
        f"/api/v1/businesses/{business_id}/roles/{owner['id']}",
        headers=headers(auth["access_token"]),
        json={"permissions": ["sales:create"]},
    )
    assert resp.status_code == 409, resp.text

    deleted = await client.delete(
        f"/api/v1/businesses/{business_id}/roles/{owner['id']}",
        headers=headers(auth["access_token"]),
    )
    assert deleted.status_code == 409, deleted.text


# ------------------------------------------------------------ hiring people ----


async def test_hiring_by_local_phone_format_finds_the_registered_account(
    client: AsyncClient,
) -> None:
    """The owner reads a number off a receipt: "0803 123 4567".

    Accounts are stored E.164, so matching on the raw string would 404 on the format people
    actually type — the one failure mode that makes the whole screen look broken.
    """
    business_id, auth = await _owner(client, "08031230003", "b3@example.com", "Fatima Bello")
    worker = await register_verified(
        client, phone="08031239876", email="w3@example.com", full_name="Musa Ibrahim"
    )
    cashier = (await _roles(client, auth, business_id))["Cashier"]

    resp = await client.post(
        f"/api/v1/businesses/{business_id}/employees",
        headers=headers(auth["access_token"]),
        json={"phone": "08031234567", "role_id": cashier["id"]},
    )
    assert resp.status_code == 404, resp.text
    # Reworded when invitations shipped: the point of the 404 is still that the owner is told
    # what to do next, and "invitations are not supported yet" is no longer the truth.
    detail = resp.json()["detail"].lower()
    assert "register first" in detail and "invitations" in detail, detail

    hire = await client.post(
        f"/api/v1/businesses/{business_id}/employees",
        headers=headers(auth["access_token"]),
        json={"phone": "0803 123-9876", "role_id": cashier["id"]},
    )
    assert hire.status_code == 201, hire.text
    body = hire.json()
    assert body["user_id"] == worker["user"]["id"]
    assert body["phone"] == "+2348031239876"
    assert body["role_name"] == "Cashier"
    assert body["is_owner"] is False and body["is_active"] is True
    # The survey answer "do you have staff?" is now a fact, and onboarding/plan gates read it.
    detail = await client.get(
        f"/api/v1/businesses/{business_id}", headers=headers(auth["access_token"])
    )
    assert detail.json()["has_employees"] is True


async def test_hiring_validation(client: AsyncClient) -> None:
    """Each way a hire request can be wrong has its own answer."""
    business_id, auth = await _owner(client, "08031230004", "b4@example.com", "Godwin Eze")
    other_business_id, other_auth = await _owner(
        client, "08031230005", "b5@example.com", "Ify Obi"
    )
    cashier = (await _roles(client, auth, business_id))["Cashier"]
    other_cashier = (await _roles(client, other_auth, other_business_id))["Cashier"]
    h = headers(auth["access_token"])
    url = f"/api/v1/businesses/{business_id}/employees"

    # Nothing to identify the person by.
    assert (
        await client.post(url, headers=h, json={"role_id": cashier["id"]})
    ).status_code == 422
    # A malformed number is a typing mistake, so it says so rather than "user not found".
    bad = await client.post(url, headers=h, json={"phone": "12", "role_id": cashier["id"]})
    assert bad.status_code == 422, bad.text
    # Nobody registered with it.
    ghost = await client.post(
        url, headers=h, json={"phone": "08099998888", "role_id": cashier["id"]}
    )
    assert ghost.status_code == 404, ghost.text
    # A role from another business must not be usable, and must not be confirmable as existing.
    foreign = await client.post(
        url, headers=h, json={"phone": "08099998888", "role_id": other_cashier["id"]}
    )
    assert foreign.status_code == 404 and foreign.json()["detail"] == RoleNotFound
    # A branch that is not in this business.
    await register_verified(
        client, phone="08031239001", email="w6@example.com", full_name="Tola Ade"
    )
    bogus_branch = await client.post(
        url,
        headers=h,
        json={"phone": "08031239001", "role_id": cashier["id"], "branch_id": "no-such-branch"},
    )
    assert bogus_branch.status_code == 404, bogus_branch.text
    assert bogus_branch.json()["detail"] == "Branch not found."


async def test_hiring_twice_is_refused_then_reinstated_on_the_same_row(
    client: AsyncClient,
) -> None:
    """A rehired clerk keeps the membership row, because their invoices do.

    Inserting a second membership is impossible (`(business_id, user_id)` is unique) and
    deleting the first would orphan every sale they rang up, so the row is what history
    points at — rehire flips it back on.
    """
    business_id, auth = await _owner(client, "08031230006", "b6@example.com", "Joy Bassey")
    cashier = (await _roles(client, auth, business_id))["Cashier"]
    hired = await _hire(
        client,
        auth,
        business_id,
        role_id=cashier["id"],
        phone="08031239002",
        email="w7@example.com",
        full_name="Sola Bello",
    )
    h = headers(auth["access_token"])
    url = f"/api/v1/businesses/{business_id}/employees"

    again = await client.post(
        url, headers=h, json={"phone": "08031239002", "role_id": cashier["id"]}
    )
    assert again.status_code == 409, again.text
    assert "already works" in again.json()["detail"]

    off = await client.post(
        f"{url}/{hired['membership_id']}/deactivate", headers=h, json={"reason": "resigned"}
    )
    assert off.status_code == 200, off.text
    assert off.json()["is_active"] is False

    back = await client.post(
        url, headers=h, json={"phone": "08031239002", "role_id": cashier["id"]}
    )
    assert back.status_code == 201, back.text
    assert back.json()["membership_id"] == hired["membership_id"]
    assert back.json()["is_active"] is True
    active_only = await client.get(f"{url}?include_inactive=false", headers=h)
    assert len(active_only.json()) == 2, active_only.text

    # And the trail records the hire against the membership row itself, not against nothing.
    events = (
        await client.get(
            f"/api/v1/businesses/{business_id}/audit-events", headers=headers(auth["access_token"])
        )
    ).json()
    adds = [e for e in events if e["action"] == "employee.add"]
    assert len(adds) == 2, adds
    assert {e["entity_id"] for e in adds} == {hired["membership_id"]}, (
        "an audit row that does not point at the membership it describes is decoration"
    )
    assert adds[0]["detail"]["reinstated"] is True
    assert adds[1]["detail"]["role_name"] == "Cashier"


# ------------------------------------------------------- permissions, honestly ----


async def test_hired_cashier_can_sell_and_cannot_see_the_books(
    client: AsyncClient,
) -> None:
    """The claim the previous suite could not honestly make.

    Every step here goes through the API: the role is the one `create_business()` made, and
    the membership is the one `POST /employees` made. Nothing rewrote a permission list to
    arrange the outcome, so a 403 on /dashboard is the gate working and not the fixture.
    """
    business_id, auth = await _owner(client, "08031230007", "b7@example.com", "Ada Umeh")
    rice = await seed_product(
        client, auth["access_token"], business_id, name="Rice 50kg", price=4500000, cost=3800000
    )
    await receive(
        client,
        auth["access_token"],
        business_id,
        [{"product_id": rice["id"], "quantity": 6, "unit_price_minor": 3800000}],
    )
    cashier = (await _roles(client, auth, business_id))["Cashier"]
    hired = await _hire(
        client,
        auth,
        business_id,
        role_id=cashier["id"],
        phone="08031239003",
        email="w8@example.com",
        full_name="Tunde Alabi",
    )
    ch = headers(hired["_auth"]["access_token"])

    sale = await client.post(
        f"/api/v1/businesses/{business_id}/sales",
        headers=ch,
        json={"lines": [{"product_id": rice["id"], "quantity": 2}]},
    )
    assert sale.status_code == 201, sale.text
    assert sale.json()["created_by"] == hired["_auth"]["user"]["id"], (
        "the invoice must record who rang it up, or the staff screen cannot answer that"
    )

    for path in ("dashboard", "debts", "expenses", "audit-events"):
        denied = await client.get(f"/api/v1/businesses/{business_id}/{path}", headers=ch)
        assert denied.status_code == 403, f"{path}: {denied.status_code} {denied.text}"
        assert "financials:read" in str(denied.json()["detail"])

    # And the write gates they lack: they can read stock, not change it.
    denied = await client.post(
        f"/api/v1/businesses/{business_id}/stock/receive",
        headers=ch,
        json={"lines": [{"product_id": rice["id"], "quantity": 1}]},
    )
    assert denied.status_code == 403 and "inventory:manage" in str(denied.json()["detail"])


async def test_role_assigned_through_the_api_changes_what_the_employee_can_do(
    client: AsyncClient,
) -> None:
    """A custom role takes effect on the next request, with no re-login.

    This is the reason `require_business_access` reads the role every time instead of trusting
    a claim in the token: a trader who moves someone out of the books must be able to do it
    and have it hold *now*, while the person is still standing at the counter.
    """
    business_id, auth = await _owner(client, "08031230008", "b8@example.com", "Zainab Yusuf")
    reader = await _make_role(client, auth, business_id, "Viewer", ["sales:read"])
    worker = await _hire(
        client,
        auth,
        business_id,
        role_id=reader["id"],
        phone="08031239004",
        email="w9@example.com",
        full_name="Emeka Obi",
    )
    wh = headers(worker["_auth"]["access_token"])

    assert (
        await client.get(f"/api/v1/businesses/{business_id}/sales", headers=wh)
    ).status_code == 200
    blocked = await client.post(
        f"/api/v1/businesses/{business_id}/sales",
        headers=wh,
        json={"lines": [{"product_id": "no-such-product", "quantity": 1}]},
    )
    assert blocked.status_code == 403 and "sales:create" in str(blocked.json()["detail"])

    # Widen the role, then confirm the same token sees the change immediately.
    widened = await client.patch(
        f"/api/v1/businesses/{business_id}/roles/{reader['id']}",
        headers=headers(auth["access_token"]),
        json={"permissions": ["sales:read", "sales:create", "inventory:read"]},
    )
    assert widened.status_code == 200, widened.text
    assert widened.json()["employee_count"] == 1
    # .../sales with no stock to sell still fails, but as a 404 (unknown product), which is
    # only reachable past the permission gate.
    after = await client.post(
        f"/api/v1/businesses/{business_id}/sales",
        headers=wh,
        json={"lines": [{"product_id": "no-such-product", "quantity": 1}]},
    )
    assert after.status_code == 404, after.text

    # Narrow it again: the employee loses the ability without being touched directly.
    await client.patch(
        f"/api/v1/businesses/{business_id}/roles/{reader['id']}",
        headers=headers(auth["access_token"]),
        json={"permissions": ["sales:read"]},
    )
    revoked = await client.post(
        f"/api/v1/businesses/{business_id}/sales",
        headers=wh,
        json={"lines": [{"product_id": "no-such-product", "quantity": 1}]},
    )
    assert revoked.status_code == 403, revoked.text


async def test_deactivating_an_employee_revokes_access_without_losing_history(
    client: AsyncClient,
) -> None:
    """Fire them: the login stops working for the shop, the paperwork keeps their name.

    A 404 rather than 403 on the business is deliberate — `require_business_access` cannot
    tell an outsider whether a business exists, and a deactivated membership must not reveal
    more than a stranger probing UUIDs would learn.
    """
    business_id, auth = await _owner(client, "08031230009", "b9@example.com", "Peter Adamu")
    rice = await seed_product(
        client, auth["access_token"], business_id, name="Beans", price=40000, cost=30000
    )
    await receive(
        client,
        auth["access_token"],
        business_id,
        [{"product_id": rice["id"], "quantity": 5, "unit_price_minor": 30000}],
    )
    cashier = (await _roles(client, auth, business_id))["Cashier"]
    hired = await _hire(
        client,
        auth,
        business_id,
        role_id=cashier["id"],
        phone="08031239005",
        email="w10@example.com",
        full_name="Rakiya Sanni",
    )
    ch = headers(hired["_auth"]["access_token"])
    sale = await client.post(
        f"/api/v1/businesses/{business_id}/sales",
        headers=ch,
        json={"lines": [{"product_id": rice["id"], "quantity": 1}]},
    )
    assert sale.status_code == 201, sale.text
    sale_id = sale.json()["id"]
    sold_by = sale.json()["created_by"]
    assert sold_by == hired["_auth"]["user"]["id"]

    # A deactivation with no reason is refused: this person may have invoices open, and
    # "why is Rakiya gone?" has to be answerable from the trail later.
    h = headers(auth["access_token"])
    url = f"/api/v1/businesses/{business_id}/employees"
    no_reason = await client.post(f"{url}/{hired['membership_id']}/deactivate", headers=h, json={})
    assert no_reason.status_code == 422, no_reason.text
    no_reason2 = await client.post(
        f"{url}/{hired['membership_id']}/deactivate", headers=h, json={"reason": "  "}
    )
    assert no_reason2.status_code == 422, no_reason2.text

    off = await client.post(
        f"{url}/{hired['membership_id']}/deactivate",
        headers=h,
        json={"reason": "left to run her own shop"},
    )
    assert off.status_code == 200, off.text

    denied = await client.get(f"/api/v1/businesses/{business_id}/sales", headers=ch)
    assert denied.status_code == 404, denied.text

    # The row they created still names them, and still lists them among the staff history.
    still = await client.get(
        f"/api/v1/businesses/{business_id}/sales/{sale_id}", headers=h
    )
    assert still.status_code == 200, still.text
    assert still.json()["created_by"] == sold_by, (
        "deactivation must not erase who recorded the sale"
    )
    listed = await client.get(f"{url}?include_inactive=true", headers=h)
    assert [e["is_active"] for e in listed.json()] == [True, False]
    assert listed.json()[1]["full_name"] == "Rakiya Sanni"

    events = await client.get(f"/api/v1/businesses/{business_id}/audit-events", headers=h)
    assert events.status_code == 200, events.text
    deactivate = [e for e in events.json() if e["action"] == "employee.deactivate"]
    assert len(deactivate) == 1
    assert deactivate[0]["reason"] == "left to run her own shop"
    assert deactivate[0]["actor_label"], "the trail must snapshot who did it"

    restore = await client.post(f"{url}/{hired['membership_id']}/restore", headers=h)
    assert restore.status_code == 200, restore.text
    assert restore.json()["is_active"] is True
    assert (
        await client.get(f"/api/v1/businesses/{business_id}/sales", headers=ch)
    ).status_code == 200, "restoring must give the access back"


async def test_double_deactivate_is_not_a_silent_success(client: AsyncClient) -> None:
    """Already gone is a conflict, so the app cannot report a change that did not happen."""
    business_id, auth = await _owner(client, "08031230010", "b10@example.com", "Uche Nnamdi")
    cashier = (await _roles(client, auth, business_id))["Cashier"]
    hired = await _hire(
        client,
        auth,
        business_id,
        role_id=cashier["id"],
        phone="08031239006",
        email="w11@example.com",
        full_name="Blessing Etim",
    )
    h = headers(auth["access_token"])
    url = f"/api/v1/businesses/{business_id}/employees/{hired['membership_id']}/deactivate"
    assert (await client.post(url, headers=h, json={"reason": "contract ended"})).status_code == 200
    twice = await client.post(url, headers=h, json={"reason": "contract ended"})
    assert twice.status_code == 409, twice.text
    restore_first = await client.post(
        f"/api/v1/businesses/{business_id}/employees/{hired['membership_id']}/restore", headers=h
    )
    assert restore_first.status_code == 200
    assert (
        await client.post(
            f"/api/v1/businesses/{business_id}/employees/{hired['membership_id']}/restore",
            headers=h,
        )
    ).status_code == 409


async def test_the_owner_cannot_be_demoted_or_removed(client: AsyncClient) -> None:
    """`is_owner` is a column no route writes, so the owner's own row is inert here.

    If this were reachable, a stolen manager account could delete the owner from the business
    they own — and `roles` RESTRICT means the account could then be unreachable rather than
    merely demoted.
    """
    business_id, auth = await _owner(client, "08031230011", "b11@example.com", "Halima Yusuf")
    h = headers(auth["access_token"])
    listed = await client.get(
        f"/api/v1/businesses/{business_id}/employees", headers=h
    )
    owner_row = [e for e in listed.json() if e["is_owner"]]
    assert len(owner_row) == 1, "exactly one owner, and the list says who"
    owner_id = owner_row[0]["membership_id"]
    owner_role = owner_row[0]["role_id"]

    demote = await client.patch(
        f"/api/v1/businesses/{business_id}/employees/{owner_id}",
        headers=h,
        json={"role_id": (await _roles(client, auth, business_id))["Cashier"]["id"]},
    )
    assert demote.status_code == 409, demote.text
    assert "owner" in demote.json()["detail"].lower()

    remove = await client.post(
        f"/api/v1/businesses/{business_id}/employees/{owner_id}/deactivate",
        headers=h,
        json={"reason": "trying it"},
    )
    assert remove.status_code == 409, remove.text
    assert "owner" in remove.json()["detail"].lower()

    still = await client.get(f"/api/v1/businesses/{business_id}/employees", headers=h)
    assert [e for e in still.json() if e["is_owner"]][0]["role_id"] == owner_role
    assert [e for e in still.json() if e["is_owner"]][0]["is_active"] is True


# ------------------------------------------------- escalation is refused ----


async def test_a_manager_cannot_grant_permissions_they_do_not_hold(
    client: AsyncClient,
) -> None:
    """The rule that makes `roles:manage` safe to hand out.

    Without it, giving a shift lead the ability to manage staff is giving them the ability to
    give themselves the books: add `financials:read` to their own role, read the P&L, then
    hand that role to whoever they like. Every role write therefore compares the requested set
    against the actor's own — and the check runs on role *assignment* too, since a role that
    already exists is an equally good ladder.
    """
    business_id, auth = await _owner(client, "08031230012", "b12@example.com", "Segun Adio")
    manager_role = await _make_role(
        client,
        auth,
        business_id,
        "Shift lead",
        ["employees:manage", "roles:manage", "employees:read", "sales:read", "sales:create"],
    )
    manager = await _hire(
        client,
        auth,
        business_id,
        role_id=manager_role["id"],
        phone="08031239007",
        email="w12@example.com",
        full_name="Nkechi Balon",
    )
    mh = headers(manager["_auth"]["access_token"])

    create = await client.post(
        f"/api/v1/businesses/{business_id}/roles",
        headers=mh,
        json={"name": "Bookkeeper", "permissions": ["financials:read", "reports:read"]},
    )
    assert create.status_code == 403, create.text
    detail = create.json()["detail"]
    assert "financials:read" in detail and "reports:read" in detail and "you do not have" in detail

    # Widen their *own* role: same rule, since the effect is identical.
    self_edit = await client.patch(
        f"/api/v1/businesses/{business_id}/roles/{manager_role['id']}",
        headers=mh,
        json={"permissions": ["sales:read", "financials:read"]},
    )
    assert self_edit.status_code == 403, self_edit.text
    roles = await _roles(client, auth, business_id)
    assert "financials:read" not in roles["Shift lead"]["permissions"], "refused means not stored"
    assert roles["Shift lead"]["permissions"] == sorted(
        ["employees:manage", "roles:manage", "employees:read", "sales:read", "sales:create"]
    )

    # A legal role the manager *can* create: only permissions they hold.
    legal = await client.post(
        f"/api/v1/businesses/{business_id}/roles",
        headers=mh,
        json={"name": "Counter", "permissions": ["sales:create", "sales:read"]},
    )
    assert legal.status_code == 201, legal.text
    assert legal.json()["permissions"] == ["sales:create", "sales:read"]

    # Assigning an over-privileged existing role is the same ladder, so it is refused too.
    # Assigning the Owner role is the same ladder wearing a job title, so it is refused
    # before anything is written.
    outsider = await register_verified(
        client, phone="08031239008", email="w13@example.com", full_name="Zara Yusuf"
    )
    await new_business(client, outsider["access_token"], "Outsider shop")
    assign = await client.post(
        f"/api/v1/businesses/{business_id}/employees",
        headers=mh,
        json={
            "phone": "08031239008",
            "role_id": (await _roles(client, auth, business_id))["Owner"]["id"],
        },
    )
    assert assign.status_code == 403, assign.text
    assert "financials:read" in assign.json()["detail"]
    listed = await client.get(
        f"/api/v1/businesses/{business_id}/employees", headers=mh
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 2, "owner + the manager; nobody was added by the refused call"
    assert (await _roles(client, auth, business_id))["Cashier"]["permissions"] == [
        "customers:read",
        "inventory:read",
        "sales:create",
        "sales:read",
    ], "the manager's activity left the built-in role exactly as shipped"


async def test_unknown_permissions_are_refused_not_stored(client: AsyncClient) -> None:
    """A typo must not become a role that looks powerful and does nothing.

    `require_business_access` matches on exact strings, so `"financilas:read"` would gate
    nothing while the staff screen showed the permission as granted — the mismatch surfaces
    months later as either a leak or a mystery.
    """
    business_id, auth = await _owner(client, "08031230013", "b13@example.com", "Ruth Okon")
    h = headers(auth["access_token"])
    url = f"/api/v1/businesses/{business_id}/roles"

    typo = await client.post(
        url, headers=h, json={"name": "Oops", "permissions": ["financilas:read"]}
    )
    assert typo.status_code == 422, typo.text
    assert "financilas:read" in typo.json()["detail"] and "Allowed:" in typo.json()["detail"]

    # An empty list is legal: a role with no permissions is how you stage "waiting to be
    # assigned", and the app needs to be able to hold such a person.
    empty = await client.post(url, headers=h, json={"name": "Waiting", "permissions": []})
    assert empty.status_code == 201 and empty.json()["permissions"] == []

    # Duplicates collapse rather than double-counting into the JSON column.
    dup = await client.post(
        url, headers=h, json={"name": "Duplicated", "permissions": ["sales:read", "sales:read"]}
    )
    assert dup.status_code == 201 and dup.json()["permissions"] == ["sales:read"]

    # The same key rejected on create is rejected on update.
    patched = await client.patch(
        f"{url}/{empty.json()['id']}", headers=h, json={"permissions": ["bogus:read"]}
    )
    assert patched.status_code == 422, patched.text


async def test_role_names_are_unique_per_business_and_deletion_is_guarded(
    client: AsyncClient,
) -> None:
    """Two "Supervisor" roles would make the staff screen ambiguous; deleting a held role
    would leave memberships pointing at a row that no longer exists, quietly turning the
    derived permission set into "nothing"."""
    business_id, auth = await _owner(client, "08031230014", "b14@example.com", "Ayo Falade")
    h = headers(auth["access_token"])
    url = f"/api/v1/businesses/{business_id}/roles"

    first = await _make_role(client, auth, business_id, "Supervisor", ["sales:read"])
    clash = await client.post(url, headers=h, json={"name": "Supervisor", "permissions": []})
    assert clash.status_code == 409, clash.text
    assert "Supervisor" in clash.json()["detail"]

    # Same name is fine in a *different* business — uniqueness is per business.
    other_id, other_auth = await _owner(client, "08031230015", "b15@example.com", "Bimpe Tari")
    elsewhere = await _make_role(client, other_auth, other_id, "Supervisor", ["sales:read"])
    assert elsewhere["id"] != first["id"]

    # Unused custom role: deletable, and gone from the list.
    unused = await _make_role(client, auth, business_id, "Retired", [])
    deleted = await client.delete(f"{url}/{unused['id']}", headers=h)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["deleted"] is True
    assert "Retired" not in await _roles(client, auth, business_id)

    # Held role: refused, and the refusal says how many.
    hired = await _hire(
        client,
        auth,
        business_id,
        role_id=first["id"],
        phone="08031239009",
        email="w14@example.com",
        full_name="Kemi Ola",
    )
    held = await client.delete(f"{url}/{first['id']}", headers=h)
    assert held.status_code == 409, held.text
    assert "employee record" in held.json()["detail"]
    assert (await _roles(client, auth, business_id))["Supervisor"]["employee_count"] == 1

    # Deactivating them does not free the role: the membership row still points at it, which
    # is the whole reason employees are not deleted.
    await client.post(
        f"/api/v1/businesses/{business_id}/employees/{hired['membership_id']}/deactivate",
        headers=h,
        json={"reason": "season over"},
    )
    roles = await _roles(client, auth, business_id)
    assert roles["Supervisor"]["employee_count"] == 0
    assert roles["Supervisor"]["ever_held_by"] == 1
    after_deactivation = await client.delete(f"{url}/{first['id']}", headers=h)
    assert after_deactivation.status_code == 409, after_deactivation.text


async def test_moving_an_employee_between_roles_takes_effect_immediately(
    client: AsyncClient,
) -> None:
    """The counter-to-books promotion, and back."""
    business_id, auth = await _owner(client, "08031230016", "b16@example.com", "Ifeanyi Eze")
    rice = await seed_product(
        client, auth["access_token"], business_id, name="Garri", price=120000, cost=90000
    )
    await receive(
        client,
        auth["access_token"],
        business_id,
        [{"product_id": rice["id"], "quantity": 3, "unit_price_minor": 90000}],
    )
    counter = await _make_role(
        client, auth, business_id, "Counter", ["sales:create", "sales:read", "inventory:read"]
    )
    books = await _make_role(
        client,
        auth,
        business_id,
        "Bookkeeper",
        ["sales:read", "financials:read", "reports:read"],
    )
    worker = await _hire(
        client,
        auth,
        business_id,
        role_id=counter["id"],
        phone="08031239010",
        email="w15@example.com",
        full_name="Amina Garba",
    )
    wh = headers(worker["_auth"]["access_token"])
    assert (
        await client.get(f"/api/v1/businesses/{business_id}/dashboard", headers=wh)
    ).status_code == 403

    h = headers(auth["access_token"])
    moved = await client.patch(
        f"/api/v1/businesses/{business_id}/employees/{worker['membership_id']}",
        headers=h,
        json={"role_id": books["id"]},
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["role_name"] == "Bookkeeper"
    assert sorted(moved.json()["permissions"]) == sorted(
        ["sales:read", "financials:read", "reports:read"]
    )
    assert (
        await client.get(f"/api/v1/businesses/{business_id}/dashboard", headers=wh)
    ).status_code == 200
    # sales:create is gone with the old role, so the same person can no longer ring a sale up.
    sale = await client.post(
        f"/api/v1/businesses/{business_id}/sales",
        headers=wh,
        json={"lines": [{"product_id": rice["id"], "quantity": 1}]},
    )
    assert sale.status_code == 403 and "sales:create" in str(sale.json()["detail"])

    events = (
        await client.get(f"/api/v1/businesses/{business_id}/audit-events", headers=h)
    ).json()
    move = [e for e in events if e["action"] == "employee.update"]
    assert len(move) == 1
    assert move[0]["detail"]["role_id"]["from"] == counter["id"]
    assert move[0]["detail"]["role_id"]["to"] == books["id"]


async def test_an_outsider_cannot_see_the_staff_list(client: AsyncClient) -> None:
    """UUIDs are not access control, and the staff list is the most sensitive read there is:
    names, phone numbers and what each person is allowed to do."""
    business_id, auth = await _owner(client, "08031230017", "b17@example.com", "Tunde Agbai")
    await _hire(
        client,
        auth,
        business_id,
        role_id=(await _roles(client, auth, business_id))["Cashier"]["id"],
        phone="08031239011",
        email="w16@example.com",
        full_name="Grace Obi",
    )
    outsider = await register_verified(
        client, phone="08031239012", email="w17@example.com", full_name="Total Stranger"
    )
    other_id, other_auth = await _owner(client, "08031230018", "b18@example.com", "James Etor")

    for path in (
        f"/api/v1/businesses/{business_id}/employees",
        f"/api/v1/businesses/{business_id}/roles",
    ):
        resp = await client.get(path, headers=headers(outsider["access_token"]))
        assert resp.status_code == 404, f"{path}: {resp.status_code}"
        assert resp.json()["detail"] == "Business not found."

    # A member of the same *other* business cannot write into this one either.
    manager_role = await _make_role(
        client, other_auth, other_id, "Shift lead", ["employees:manage", "roles:manage"]
    )
    insider = await _hire(
        client,
        other_auth,
        other_id,
        role_id=manager_role["id"],
        phone="08031239013",
        email="w18@example.com",
        full_name="Nadia Sule",
    )
    stolen = await client.post(
        f"/api/v1/businesses/{business_id}/roles",
        headers=headers(insider["_auth"]["access_token"]),
        json={"name": "Sneaky", "permissions": ["sales:read"]},
    )
    assert stolen.status_code == 404, stolen.text
    assert "Shift lead" not in await _roles(client, auth, business_id)


async def test_staff_list_reports_permissions_and_membership_state(
    client: AsyncClient,
) -> None:
    """One call has to answer "what can each person do, and are they still here?" — the
    screen an owner looks at before deciding who to blame for a stock loss."""
    business_id, auth = await _owner(client, "08031230019", "b19@example.com", "Kate Illa")
    await _hire(
        client,
        auth,
        business_id,
        role_id=(await _roles(client, auth, business_id))["Cashier"]["id"],
        phone="08031239014",
        email="w19@example.com",
        full_name="Sunday Dele",
    )
    listed = (
        await client.get(
            f"/api/v1/businesses/{business_id}/employees", headers=headers(auth["access_token"])
        )
    ).json()
    assert [e["is_owner"] for e in listed] == [True, False], "owner first"
    owner_row, worker = listed
    assert owner_row["role_name"] == "Owner"
    assert owner_row["role_is_system"] is True
    assert owner_row["phone_verified"] is True and owner_row["account_active"] is True
    assert worker["permissions"] == [
        "customers:read",
        "inventory:read",
        "sales:create",
        "sales:read",
    ]
    assert worker["branch_name"] is None
    assert worker["joined_at"]

    roles = await _roles(client, auth, business_id)
    assert roles["Cashier"]["employee_count"] == 1
    assert roles["Owner"]["employee_count"] == 1


@pytest.mark.parametrize("role_name", ["Cashier", "Owner"])
async def test_the_helper_refuses_to_rewrite_a_built_in_role(
    client: AsyncClient, session_factory, role_name: str
) -> None:
    """The regression lock for the fixture bug, stated directly.

    `add_member` used to overwrite permissions silently. It now raises, so a future test that
    tries to stage a case by editing what Cashier means fails loudly instead of passing for
    the wrong reason.
    """
    business_id, auth = await _owner(client, "08031230020", "b20@example.com", "Leo Danjuma")
    role = (await _roles(client, auth, business_id))[role_name]
    worker = await register_verified(
        client, phone="08031239015", email="w20@example.com", full_name="Zainab Bello"
    )
    from sqlalchemy import select

    from app.modules.businesses.models import Role

    async with session_factory() as session:
        before = await session.scalar(select(Role).where(Role.id == role["id"]))
        assert before is not None
        before_permissions = sorted(before.permissions or [])

    with pytest.raises(AssertionError) as excinfo:
        await add_member(
            session_factory,
            business_id=business_id,
            user_id=worker["user"]["id"],
            permissions=["sales:create"],
            role_name=role_name,
        )
    assert "will not rewrite a role" in str(excinfo.value)

    async with session_factory() as session:
        after = await session.scalar(select(Role).where(Role.id == role["id"]))
        assert sorted(after.permissions or []) == before_permissions



async def test_deactivating_through_the_generic_field_cannot_skip_the_reason(
    client: AsyncClient,
) -> None:
    """`PATCH {is_active: false}` is the same change by another name.

    If it were allowed, whether the reason guard applies would depend on which endpoint the
    app happened to call — and a guard you can route around is not a guard.
    """
    business_id, auth = await _owner(client, "08031230021", "b21@example.com", "Nora Kalu")
    cashier = (await _roles(client, auth, business_id))["Cashier"]
    hired = await _hire(
        client,
        auth,
        business_id,
        role_id=cashier["id"],
        phone="08031239016",
        email="w21@example.com",
        full_name="Ada Nwafor",
    )
    h = headers(auth["access_token"])
    employees = f"/api/v1/businesses/{business_id}/employees"

    sneaky = await client.patch(
        f"{employees}/{hired['membership_id']}", headers=h, json={"is_active": False}
    )
    assert sneaky.status_code == 422, sneaky.text
    assert "deactivate" in sneaky.json()["detail"]
    listed = await client.get(employees, headers=h)
    worker = [e for e in listed.json() if not e["is_owner"]][0]
    assert worker["is_active"] is True, "the refused PATCH must not have landed"

    # Restoring is allowed here — it is the direction that needs no justification.
    off = await client.post(
        f"{employees}/{hired['membership_id']}/deactivate", headers=h, json={"reason": "paused"}
    )
    assert off.status_code == 200, off.text
    back = await client.patch(
        f"{employees}/{hired['membership_id']}", headers=h, json={"is_active": True}
    )
    assert back.status_code == 200, back.text
    assert back.json()["is_active"] is True


# ------------------------- F4: derived signals are not client-writable -------
# Found by attacking the running server after the frontend started sending these
# fields again. The columns are the backend's own conclusions — a hire sets
# has_employees/employees_have_phones, a created branch sets has_multiple_branches —
# and BusinessUpdate also accepted them, so:
#   hire -> (1,1,0); add branch -> (1,1,1); PATCH all false -> (0,0,0)
# while the membership and the branch rows were still in the database, with nothing
# recomputing them on read. Create keeps accepting them (declared onboarding intent).

@pytest.mark.parametrize(
    "field, idx",
    [
        ("has_employees", 1),
        ("employees_have_phones", 2),
        ("has_multiple_branches", 3),
    ],
)
async def test_derived_signals_cannot_be_erased_by_patch(
    client: AsyncClient, field: str, idx: int
) -> None:
    business_id, auth = await _owner(
        client, f"080312{4000 + idx:05d}", f"signal{idx}@e.ng", f"Signal {idx} Owner"
    )
    token = auth["access_token"]
    roles = await client.get(f"/api/v1/businesses/{business_id}/roles", headers=headers(token))
    cashier = next(r for r in roles.json() if r["name"] == "Cashier")
    await _hire(
        client, auth, business_id,
        role_id=cashier["id"], phone=f"080512{4000 + idx:05d}",
        email=f"worker{idx}@e.ng", full_name="Worker",
    )
    await client.post(
        f"/api/v1/businesses/{business_id}/branches", headers=headers(token), json={"name": "Stall 2"}
    )

    before = (await client.get(f"/api/v1/businesses/{business_id}", headers=headers(token))).json()
    assert before["has_employees"] is True, before
    assert before["has_multiple_branches"] is True, before
    assert before["employees_have_phones"] is True, before

    res = await client.patch(
        f"/api/v1/businesses/{business_id}", headers=headers(token), json={field: False}
    )
    assert res.status_code == 422, (
        f"PATCH {field}=False returned {res.status_code}; the derived column is still "
        "client-writable"
    )
    assert field in res.text

    after = (await client.get(f"/api/v1/businesses/{business_id}", headers=headers(token))).json()
    assert after[field] is True, f"{field} was erased anyway: {after[field]}"

    # The membership and the branch are untouched, which is the point: the data was
    # always there, only the summary column was lying.
    staff = await client.get(f"/api/v1/businesses/{business_id}/employees", headers=headers(token))
    assert len(staff.json()) == 2, staff.json()
    branches = await client.get(f"/api/v1/businesses/{business_id}/branches", headers=headers(token))
    assert len(branches.json()) == 2, branches.json()


async def test_a_normal_business_patch_still_works(client: AsyncClient) -> None:
    """The guard must not have turned the whole endpoint into a refusal.

    This test asserted `name` on the operational PATCH until the storefront split moved the
    shop's identity behind an owner-only route. Rewritten, not deleted: the operational half
    still has to work, and the identity half has to work *somewhere*, so both are asserted here
    — `timezone`/`currency`/`city` through PATCH /businesses/{id}, `name` through
    PATCH /businesses/{id}/storefront, and the read-back through the business detail to prove
    the storefront write really landed on the same row rather than a shadow document.
    """
    business_id, auth = await _owner(client, "08031119001", "plain@e.ng", "Plain Owner")
    res = await client.patch(
        f"/api/v1/businesses/{business_id}",
        headers=headers(auth["access_token"]),
        json={"timezone": "UTC", "currency": "NGN", "city": "Ikeja"},
    )
    assert res.status_code == 200, res.text
    assert res.json()["timezone"] == "UTC"
    assert res.json()["city"] == "Ikeja"

    renamed = await client.patch(
        f"/api/v1/businesses/{business_id}/storefront",
        headers=headers(auth["access_token"]),
        json={"name": "Renamed shop"},
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["name"] == "Renamed shop"

    detail = await client.get(
        f"/api/v1/businesses/{business_id}", headers=headers(auth["access_token"])
    )
    assert detail.json()["name"] == "Renamed shop"


async def test_create_still_accepts_declared_onboarding_signals(client: AsyncClient) -> None:
    """Documented boundary: intent at creation, derivation afterwards."""
    auth = await register_verified(client, phone="08031119002", email="intent@e.ng", full_name="Intent Owner")
    resp = await client.post(
        "/api/v1/businesses",
        headers=headers(auth["access_token"]),
        json={
            "name": "Declared shop", "category": "frozen_food",
            "has_employees": True, "has_multiple_branches": True,
        },
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["has_employees"] is True
    assert resp.json()["has_multiple_branches"] is True
