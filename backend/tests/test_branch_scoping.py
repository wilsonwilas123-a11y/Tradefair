"""F3 — branch scoping.

Until now `business_memberships.branch_id` was stored and returned but read nowhere for
enforcement: `resolve_branch()` proved a branch belonged to the *business*, never to the
caller. Measured on the live server, a Cashier pinned to Main Branch sold against a second
stall (`201`, row stamped with the other branch), listed that stall's sales and stock
movements (`200`), and a manager with `financials:read` saw the whole company's P&L.

These tests pin the policy that closes it:

  * an actor whose membership has a branch is confined to that branch for every row the
    schema can attribute to one — sales, stock movements, expenses, and the reports built
    from them;
  * omitting `branch_id` means *my* branch, not the headquarters branch;
  * naming someone else's branch is 403 on a request parameter and 404 on a stored row, so
    guessing an id reveals nothing, matching the tenant rule;
  * an owner or any member without a pin sees everything — the confinement is the pin, not
    the role, and the last test in this file proves that with two identical roles.

Supplier bills, customers, suppliers and the catalogue have no branch column, so they stay
business-wide; `test_records_with_no_branch_dimension_stay_visible` pins that boundary so it
is a decision rather than an oversight.
"""

from httpx import AsyncClient
import pytest

from app.modules.businesses.models import ALL_PERMISSIONS

from tests.trade_support import headers, new_business, register_verified, seed_product

# Everything except `roles:manage`: the point of these cases is that the *branch pin*
# confines an actor, so the role must not be the thing that is holding them back.
MANAGER_PERMISSIONS = [
    key for key in ALL_PERMISSIONS if key != "roles:manage"
]


async def _stage(client: AsyncClient, tag: str) -> dict:
    """Owner, their business, a second stall, stock at both, and a manager pinned to the stall."""
    owner = await register_verified(
        client, phone=f"080312{60000 + int(tag[1:])}", email=f"{tag}o@e.ng", full_name=f"Owner {tag}"
    )
    token = owner["access_token"]
    business_id = (await new_business(client, token, f"Two-stall shop {tag}"))["id"]
    branches = (
        await client.get(f"/api/v1/businesses/{business_id}/branches", headers=headers(token))
    ).json()
    hq = branches[0]["id"]
    stall = await client.post(
        f"/api/v1/businesses/{business_id}/branches",
        headers=headers(token),
        json={"name": f"Stall {tag}"},
    )
    stall_id = stall.json()["id"]
    product = await seed_product(
        client, token, business_id, name=f"Ice block {tag}", price=100000, cost=60000
    )
    for branch in (hq, stall_id):
        restock = await client.post(
            f"/api/v1/businesses/{business_id}/stock/receive",
            headers=headers(token),
            json={"lines": [{"product_id": product["id"], "quantity": 20,
                             "unit_price_minor": 60000}], "branch_id": branch},
        )
        assert restock.status_code == 201, restock.text

    # A custom role, created through the API with exactly the permissions the case needs.
    role = await client.post(
        f"/api/v1/businesses/{business_id}/roles",
        headers=headers(token),
        json={"name": f"Stall manager {tag}", "permissions": MANAGER_PERMISSIONS},
    )
    assert role.status_code == 201, role.text
    role_id = role.json()["id"]

    pinned_phone = f"080512{60000 + int(tag[1:])}"
    await register_verified(
        client, phone=pinned_phone, email=f"{tag}p@e.ng", full_name=f"Pinned {tag}"
    )
    hire = await client.post(
        f"/api/v1/businesses/{business_id}/employees",
        headers=headers(token),
        json={"phone": pinned_phone, "role_id": role_id, "branch_id": stall_id},
    )
    assert hire.status_code == 201, hire.text
    pinned_token = (
        await client.post(
            "/api/v1/auth/login", json={"phone_or_email": pinned_phone, "password": "StrongPassword123"}
        )
    ).json()["access_token"]

    # Same permissions, no branch: proves the pin is what confines, not the role.
    free_phone = f"080612{60000 + int(tag[1:])}"
    await register_verified(
        client, phone=free_phone, email=f"{tag}f@e.ng", full_name=f"Free {tag}"
    )
    hire2 = await client.post(
        f"/api/v1/businesses/{business_id}/employees",
        headers=headers(token),
        json={"phone": free_phone, "role_id": role_id},
    )
    assert hire2.status_code == 201, hire2.text
    free_token = (
        await client.post(
            "/api/v1/auth/login", json={"phone_or_email": free_phone, "password": "StrongPassword123"}
        )
    ).json()["access_token"]

    sale_elsewhere = await client.post(
        f"/api/v1/businesses/{business_id}/sales",
        headers=headers(token),
        json={
            "lines": [{"product_id": product["id"], "quantity": 2}],
            "branch_id": hq,
            "client_reference": f"{tag}-hq-sale",
        },
    )
    assert sale_elsewhere.status_code == 201, sale_elsewhere.text

    return {
        "business_id": business_id,
        "owner": token,
        "pinned": pinned_token,
        "free": free_token,
        "hq": hq,
        "stall": stall_id,
        "product_id": product["id"],
        "hq_sale_id": sale_elsewhere.json()["id"],
        "role_id": role_id,
        "tag": tag,
    }


# ------------------------------------------------------------- writes -------
async def test_sale_without_a_branch_lands_on_the_callers_branch(client: AsyncClient) -> None:
    st = await _stage(client, "a001")
    res = await client.post(
        f"/api/v1/businesses/{st['business_id']}/sales",
        headers=headers(st["pinned"]),
        json={"lines": [{"product_id": st["product_id"], "quantity": 1}],
              "client_reference": "a001-stall-sale"},
    )
    assert res.status_code == 201, res.text
    assert res.json()["branch_id"] == st["stall"], (
        "omitting branch_id attributed the sale to headquarters instead of the clerk's stall"
    )


async def test_sale_cannot_be_booked_on_another_branch(client: AsyncClient) -> None:
    st = await _stage(client, "a002")
    res = await client.post(
        f"/api/v1/businesses/{st['business_id']}/sales",
        headers=headers(st["pinned"]),
        json={"lines": [{"product_id": st["product_id"], "quantity": 1}],
              "branch_id": st["hq"], "client_reference": "a002-cross"},
    )
    assert res.status_code == 403, f"{res.status_code} {res.text[:120]}"
    listed = await client.get(
        f"/api/v1/businesses/{st['business_id']}/sales",
        headers=headers(st["owner"]),
        params={"branch_id": st["hq"]},
    )
    assert all(s["client_reference"] != "a002-cross" for s in listed.json()), (
        "the refused sale was written anyway"
    )


async def test_stock_cannot_be_received_into_another_branch(client: AsyncClient) -> None:
    st = await _stage(client, "a003")
    res = await client.post(
        f"/api/v1/businesses/{st['business_id']}/stock/receive",
        headers=headers(st["pinned"]),
        json={"lines": [{"product_id": st["product_id"], "quantity": 50, "unit_price_minor": 100}],
              "branch_id": st["hq"]},
    )
    assert res.status_code == 403, f"{res.status_code} {res.text[:120]}"
    mine = await client.post(
        f"/api/v1/businesses/{st['business_id']}/stock/receive",
        headers=headers(st["pinned"]),
        json={"lines": [{"product_id": st["product_id"], "quantity": 5, "unit_price_minor": 100}]},
    )
    assert mine.status_code == 201, mine.text
    movements = await client.get(
        f"/api/v1/businesses/{st['business_id']}/stock/movements", headers=headers(st["pinned"])
    )
    assert {m["branch_id"] for m in movements.json()} == {st["stall"]}, movements.json()


async def test_expense_cannot_be_recorded_on_another_branch(client: AsyncClient) -> None:
    st = await _stage(client, "a004")
    res = await client.post(
        f"/api/v1/businesses/{st['business_id']}/expenses",
        headers=headers(st["pinned"]),
        json={"category": "transport", "amount_minor": 50000, "branch_id": st["hq"],
              "client_reference": "a004-cross"},
    )
    assert res.status_code == 403, f"{res.status_code} {res.text[:120]}"
    ok = await client.post(
        f"/api/v1/businesses/{st['business_id']}/expenses",
        headers=headers(st["pinned"]),
        json={"category": "transport", "amount_minor": 50000, "client_reference": "a004-mine"},
    )
    assert ok.status_code == 201, ok.text
    # ExpenseOut does not publish branch_id, so attribution is proved where the money is
    # totalled: the stall's report carries the cost and headquarters' does not.
    stall_report = await client.get(
        f"/api/v1/businesses/{st['business_id']}/dashboard",
        headers=headers(st["owner"]),
        params={"branch_id": st["stall"]},
    )
    hq_report = await client.get(
        f"/api/v1/businesses/{st['business_id']}/dashboard",
        headers=headers(st["owner"]),
        params={"branch_id": st["hq"]},
    )
    assert stall_report.json()["expenses_minor"] == 50000, stall_report.json()
    assert hq_report.json()["expenses_minor"] == 0, hq_report.json()


# -------------------------------------------------------------- reads -------
async def test_lists_are_confined_and_refuse_a_foreign_filter(client: AsyncClient) -> None:
    st = await _stage(client, "a005")
    mine = await client.post(
        f"/api/v1/businesses/{st['business_id']}/sales",
        headers=headers(st["pinned"]),
        json={"lines": [{"product_id": st["product_id"], "quantity": 1}],
              "client_reference": "a005-stall"},
    )
    assert mine.status_code == 201, mine.text
    sales = await client.get(
        f"/api/v1/businesses/{st['business_id']}/sales", headers=headers(st["pinned"])
    )
    assert sales.status_code == 200
    assert {s["branch_id"] for s in sales.json()} == {st["stall"]}, (
        f"the pinned clerk listed another branch's invoices: {sales.json()}"
    )
    cross = await client.get(
        f"/api/v1/businesses/{st['business_id']}/sales",
        headers=headers(st["pinned"]),
        params={"branch_id": st["hq"]},
    )
    assert cross.status_code == 403, cross.text
    movements = await client.get(
        f"/api/v1/businesses/{st['business_id']}/stock/movements",
        headers=headers(st["pinned"]),
        params={"branch_id": st["hq"]},
    )
    assert movements.status_code == 403, movements.text
    products = await client.get(
        f"/api/v1/businesses/{st['business_id']}/products",
        headers=headers(st["pinned"]),
        params={"branch_id": st["hq"]},
    )
    assert products.status_code == 403, products.text


async def test_a_foreign_row_is_invisible_not_forbidden(client: AsyncClient) -> None:
    """404, matching the tenancy rule: guessing another stall's id learns nothing."""
    st = await _stage(client, "a006")
    read = await client.get(
        f"/api/v1/businesses/{st['business_id']}/sales/{st['hq_sale_id']}",
        headers=headers(st["pinned"]),
    )
    assert read.status_code == 404, f"{read.status_code} {read.text[:120]}"
    void = await client.post(
        f"/api/v1/businesses/{st['business_id']}/sales/{st['hq_sale_id']}/void",
        headers=headers(st["pinned"]),
        json={"reason": "trying"},
    )
    assert void.status_code == 404, f"{void.status_code} {void.text[:120]}"
    after = await client.get(
        f"/api/v1/businesses/{st['business_id']}/sales/{st['hq_sale_id']}",
        headers=headers(st["owner"]),
    )
    assert after.json()["status"] != "voided", "the pinned clerk voided another branch's sale"


async def test_dashboard_reports_only_the_callers_branch(client: AsyncClient) -> None:
    st = await _stage(client, "a007")
    await client.post(
        f"/api/v1/businesses/{st['business_id']}/sales",
        headers=headers(st["pinned"]),
        json={"lines": [{"product_id": st["product_id"], "quantity": 3}],
              "client_reference": "a007-stall"},
    )
    mine = await client.get(
        f"/api/v1/businesses/{st['business_id']}/dashboard", headers=headers(st["pinned"])
    )
    assert mine.status_code == 200, mine.text
    theirs = await client.get(
        f"/api/v1/businesses/{st['business_id']}/dashboard",
        headers=headers(st["owner"]),
        params={"branch_id": st["hq"]},
    )
    assert theirs.status_code == 200
    # The HQ invoice is 2 units; the stall has its own 3. Neither number may appear in
    # the other's report.
    assert mine.json()["revenue_minor"] != theirs.json()["revenue_minor"], (
        f"stall report is not scoped: {mine.json()['revenue_minor']} vs "
        f"{theirs.json()['revenue_minor']}"
    )
    assert mine.json()["units_sold"] == 3.0, mine.json()
    assert theirs.json()["units_sold"] == 2.0, theirs.json()
    cross = await client.get(
        f"/api/v1/businesses/{st['business_id']}/dashboard",
        headers=headers(st["pinned"]),
        params={"branch_id": st["hq"]},
    )
    assert cross.status_code == 403, cross.text


async def test_branch_list_and_staff_list_are_confined(client: AsyncClient) -> None:
    st = await _stage(client, "a008")
    branches = await client.get(
        f"/api/v1/businesses/{st['business_id']}/branches", headers=headers(st["pinned"])
    )
    assert [b["id"] for b in branches.json()] == [st["stall"]], branches.json()
    owner_view = await client.get(
        f"/api/v1/businesses/{st['business_id']}/branches", headers=headers(st["owner"])
    )
    assert len(owner_view.json()) == 2, owner_view.json()

    staff = await client.get(
        f"/api/v1/businesses/{st['business_id']}/employees", headers=headers(st["pinned"])
    )
    assert staff.status_code == 200, staff.text
    assert all(row["branch_id"] == st["stall"] for row in staff.json()), staff.json()
    names = {row["full_name"] for row in staff.json()}
    assert names == {f"Pinned a008"}, names


# ---------------------------------------------------- staff assignment ------
async def test_a_pinned_manager_cannot_place_staff_in_another_branch(client: AsyncClient) -> None:
    st = await _stage(client, "a009")
    outsider = f"08071260009"
    await register_verified(client, phone=outsider, email="a009x@e.ng", full_name="New Worker")
    res = await client.post(
        f"/api/v1/businesses/{st['business_id']}/employees",
        headers=headers(st["pinned"]),
        json={"phone": outsider, "role_id": st["role_id"], "branch_id": st["hq"]},
    )
    assert res.status_code == 403, f"{res.status_code} {res.text[:120]}"

    # Hiring into their own branch still works, and defaults to it.
    ok = await client.post(
        f"/api/v1/businesses/{st['business_id']}/employees",
        headers=headers(st["pinned"]),
        json={"phone": outsider, "role_id": st["role_id"]},
    )
    assert ok.status_code == 201, ok.text
    assert ok.json()["branch_id"] == st["stall"]


async def test_a_pinned_manager_cannot_move_staff_out_of_their_branch(client: AsyncClient) -> None:
    st = await _stage(client, "a010")
    staff = (
        await client.get(
            f"/api/v1/businesses/{st['business_id']}/employees", headers=headers(st["pinned"])
        )
    ).json()
    mine = next(row for row in staff if row["full_name"] == "Pinned a010")
    res = await client.patch(
        f"/api/v1/businesses/{st['business_id']}/employees/{mine['membership_id']}",
        headers=headers(st["pinned"]),
        json={"branch_id": st["hq"]},
    )
    assert res.status_code == 403, f"{res.status_code} {res.text[:120]}"


# ------------------------------------------------------- non-regression -----
async def test_unpinned_member_with_the_same_role_sees_everything(client: AsyncClient) -> None:
    """The confinement comes from the branch pin, not from the role's permissions."""
    st = await _stage(client, "a011")
    res = await client.post(
        f"/api/v1/businesses/{st['business_id']}/sales",
        headers=headers(st["free"]),
        json={"lines": [{"product_id": st["product_id"], "quantity": 1}],
              "branch_id": st["hq"], "client_reference": "a011-free"},
    )
    assert res.status_code == 201, res.text
    assert res.json()["branch_id"] == st["hq"]

    # Put one invoice on the stall too, so "sees everything" is really two branches.
    stall_sale = await client.post(
        f"/api/v1/businesses/{st['business_id']}/sales",
        headers=headers(st["free"]),
        json={"lines": [{"product_id": st["product_id"], "quantity": 1}],
              "branch_id": st["stall"], "client_reference": "a011-stall"},
    )
    assert stall_sale.status_code == 201, stall_sale.text
    listed = await client.get(
        f"/api/v1/businesses/{st['business_id']}/sales", headers=headers(st["free"])
    )
    assert {row["branch_id"] for row in listed.json()} == {st["hq"], st["stall"]}, listed.json()
    branches = await client.get(
        f"/api/v1/businesses/{st['business_id']}/branches", headers=headers(st["free"])
    )
    assert len(branches.json()) == 2, branches.json()
    dash = await client.get(
        f"/api/v1/businesses/{st['business_id']}/dashboard", headers=headers(st["free"])
    )
    assert dash.status_code == 200
    assert dash.json()["units_sold"] == 4.0, dash.json()  # 2 at HQ + 1 + 1


async def test_records_with_no_branch_dimension_stay_business_wide(client: AsyncClient) -> None:
    """Documented boundary: no branch column, no scoping.

    customers, suppliers and supplier bills are business-level records. A stall manager
    can still see them; inventing a branch attribution they do not have would make the
    numbers look attributable when they are not.
    """
    st = await _stage(client, "a012")
    customer = await client.post(
        f"/api/v1/businesses/{st['business_id']}/customers",
        headers=headers(st["pinned"]),
        json={"name": "Auntie Mgt"},
    )
    assert customer.status_code == 201, customer.text
    listed = await client.get(
        f"/api/v1/businesses/{st['business_id']}/customers", headers=headers(st["pinned"])
    )
    assert listed.status_code == 200 and len(listed.json()) == 1, listed.text
    debts = await client.get(
        f"/api/v1/businesses/{st['business_id']}/debts", headers=headers(st["pinned"])
    )
    assert debts.status_code == 200, debts.text
