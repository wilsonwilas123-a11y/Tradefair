"""The storefront split, and the separation of a person from the shop they work in.

Three things are asserted here, and the third is the one that was impossible to test before:

* the shop's identity (`name`, `description`, `phone`, `email`, logo, cover, tagline, announcement,
  socials, discoverability) moves only through `PATCH /businesses/{id}/storefront`, which refuses
  anyone who is not the owner;
* the operating record (`currency`, `timezone`, `city`, `category`, banks, hours) still moves
  through `PATCH /businesses/{id}` for a member holding `business:manage` — the split must not have
  switched the endpoint off;
* a person editing their **own** profile changes nothing on the business row. That needed
  `PATCH /auth/me` to exist: with no profile write at all, the rule was vacuously true rather than
  enforced, and a test for it would have passed without proving anything.
"""

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.modules.businesses.models import Business
from tests.trade_support import add_member, headers, new_business, register_verified

OWNER = ("08034003101", "sf-owner@e.ng")
CLERK = ("08034003102", "sf-clerk@e.ng")
OUTSIDER = ("08034003103", "sf-outsider@e.ng")

# Everything the old `business:manage` key used to unlock, minus the one thing it must not.
MANAGE_ALL = [
    "sales:create", "sales:read", "sales:edit", "sales:delete", "financials:read",
    "inventory:read", "inventory:manage", "stock_transfers:approve", "customers:read",
    "customers:manage", "suppliers:read", "suppliers:manage", "expenses:manage",
    "employees:read", "employees:manage", "roles:manage", "reports:read", "listings:manage", "orders:manage", "business:manage",
]


async def _shop(client: AsyncClient) -> tuple[str, dict]:
    auth = await register_verified(client, phone=OWNER[0], email=OWNER[1], full_name="Shop Owner")
    business = await new_business(client, auth["access_token"], "Agboju Provisions")
    return business["id"], auth


async def _clerk(client: AsyncClient, session_factory, business_id: str) -> dict:
    auth = await register_verified(client, phone=CLERK[0], email=CLERK[1], full_name="Musa clerk")
    await add_member(
        session_factory,
        business_id=business_id,
        user_id=auth["user"]["id"],
        permissions=MANAGE_ALL,
        role_name="Deputy",
    )
    return auth


# ------------------------------------------------------- owner-only writes ----


async def test_the_owner_sets_the_shop_appearance(client: AsyncClient) -> None:
    business_id, auth = await _shop(client)
    res = await client.patch(
        f"/api/v1/businesses/{business_id}/storefront",
        headers=headers(auth["access_token"]),
        json={
            "name": "Agboju Provisions & Sons",
            "description": "Rice, garri, oil. Wholesale and retail.",
            "logo_url": "https://cdn.example.co/logo.png",
            "cover_image_url": "https://cdn.example.co/cover.jpg",
            "tagline": "Open till 10pm everyday",
            "announcement": "Price of rice revised this week",
            "is_discoverable": True,
            "social_links": {"whatsapp": "https://wa.me/2348034003101", "instagram": "https://instagram.com/agboju"},
            "contact_phone": "08034003101",
            "contact_email": "Hello@Agboju.Co.NG",
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["name"] == "Agboju Provisions & Sons"
    assert body["logo_url"] == "https://cdn.example.co/logo.png"
    assert body["is_discoverable"] is True
    assert body["social_links"]["instagram"] == "https://instagram.com/agboju"
    # Lower-cased on the way in, the same rule auth applies to an account address.
    assert body["contact_email"] == "hello@agboju.co.ng"
    assert body["storefront_updated_at"] is not None
    assert body["storefront_updated_by"] == auth["user"]["id"]

    # The same row, seen through the plain business read: there is no second storefront document.
    detail = await client.get(
        f"/api/v1/businesses/{business_id}", headers=headers(auth["access_token"])
    )
    assert detail.json()["name"] == "Agboju Provisions & Sons"
    assert detail.json()["phone"] == "08034003101"


async def test_a_manager_with_business_manage_cannot_touch_the_storefront(
    client: AsyncClient, session_factory
) -> None:
    """The defect this split exists to close.

    `business:manage` used to be enough to rename the shop and re-point its phone number. The
    clerk here holds every permission in the registry including that one, so the 403 can only come
    from the owner rule.
    """
    business_id, owner = await _shop(client)
    before = await client.get(
        f"/api/v1/businesses/{business_id}", headers=headers(owner["access_token"])
    )
    original_phone = before.json()["phone"]
    assert original_phone, "the staging helper creates the business with a contact number"
    clerk = await _clerk(client, session_factory, business_id)

    for body in (
        {"name": "Musa's Shop"},
        {"description": "rewritten by the clerk"},
        {"contact_phone": "08034009999"},
        {"contact_email": "musa@elsewhere.ng"},
        {"is_discoverable": True},
    ):
        res = await client.patch(
            f"/api/v1/businesses/{business_id}/storefront",
            headers=headers(clerk["access_token"]),
            json=body,
        )
        assert res.status_code == 403, f"{body} -> {res.status_code} {res.text[:160]}"
        assert "owner" in res.json()["detail"].lower()

    still = await client.get(
        f"/api/v1/businesses/{business_id}", headers=headers(owner["access_token"])
    )
    assert still.json()["name"] == "Agboju Provisions"
    # Unchanged, not "none": the shop had a contact number before the clerk tried to re-point it.
    assert still.json()["phone"] == original_phone


@pytest.mark.parametrize("field", ["name", "description", "phone", "email"])
async def test_the_operational_patch_refuses_identity_fields_and_names_the_route(
    client: AsyncClient, field: str
) -> None:
    business_id, auth = await _shop(client)
    value = "Something else" if field in {"name", "description"} else "08034003199"
    if field == "email":
        value = "else@where.ng"
    res = await client.patch(
        f"/api/v1/businesses/{business_id}",
        headers=headers(auth["access_token"]),
        json={field: value},
    )
    assert res.status_code == 422, res.text
    assert "storefront" in res.text.lower(), "the refusal must point at the route that works"

    after = await client.get(
        f"/api/v1/businesses/{business_id}", headers=headers(auth["access_token"])
    )
    assert after.json()[field] != value, "the refusal must also have written nothing"


async def test_the_operational_fields_still_work_for_a_manager(
    client: AsyncClient, session_factory
) -> None:
    business_id, _owner = await _shop(client)
    clerk = await _clerk(client, session_factory, business_id)
    res = await client.patch(
        f"/api/v1/businesses/{business_id}",
        headers=headers(clerk["access_token"]),
        json={"currency": "NGN", "timezone": "Africa/Lagos", "city": "Mushin", "category": "grains"},
    )
    assert res.status_code == 200, res.text
    assert res.json()["city"] == "Mushin"
    assert res.json()["category"] == "grains"


async def test_a_member_reads_the_storefront_an_outsider_does_not(
    client: AsyncClient, session_factory
) -> None:
    business_id, _owner = await _shop(client)
    clerk = await _clerk(client, session_factory, business_id)
    mine = await client.get(
        f"/api/v1/businesses/{business_id}/storefront", headers=headers(clerk["access_token"])
    )
    assert mine.status_code == 200, mine.text
    assert mine.json()["business_id"] == business_id

    stranger = await register_verified(client, phone=OUTSIDER[0], email=OUTSIDER[1])
    theirs = await client.get(
        f"/api/v1/businesses/{business_id}/storefront", headers=headers(stranger["access_token"])
    )
    assert theirs.status_code == 404, theirs.text


# ------------------------------------------------------------ validation ----


@pytest.mark.parametrize(
    "body, needle",
    [
        ({"logo_url": "ftp://files.example.co/logo.png"}, "http(s)"),
        ({"cover_image_url": "javascript:alert(1)"}, "http(s)"),
        ({"social_links": {"instagram": "not-a-url"}}, "social_links.instagram"),
        ({"contact_email": "not-an-email"}, "valid email"),
        ({"verification_status": "verified"}, "Extra inputs"),
        ({"is_active": False}, "Extra inputs"),
    ],
)
async def test_bad_storefront_input_is_refused_before_it_is_stored(
    client: AsyncClient, body: dict, needle: str
) -> None:
    business_id, auth = await _shop(client)
    res = await client.patch(
        f"/api/v1/businesses/{business_id}/storefront",
        headers=headers(auth["access_token"]),
        json=body,
    )
    assert res.status_code == 422, res.text
    assert needle.lower() in res.text.lower(), res.text[:200]


async def test_a_storefront_field_can_be_cleared_with_null(client: AsyncClient) -> None:
    business_id, auth = await _shop(client)
    await client.patch(
        f"/api/v1/businesses/{business_id}/storefront",
        headers=headers(auth["access_token"]),
        json={"logo_url": "https://cdn.example.co/logo.png", "announcement": "Sale today"},
    )
    res = await client.patch(
        f"/api/v1/businesses/{business_id}/storefront",
        headers=headers(auth["access_token"]),
        json={"logo_url": None, "announcement": None},
    )
    assert res.status_code == 200, res.text
    assert res.json()["logo_url"] is None
    assert res.json()["announcement"] is None


async def test_the_storefront_change_is_audited(client: AsyncClient) -> None:
    business_id, auth = await _shop(client)
    await client.patch(
        f"/api/v1/businesses/{business_id}/storefront",
        headers=headers(auth["access_token"]),
        json={"tagline": "Open till 10pm", "is_discoverable": True},
    )
    res = await client.get(
        f"/api/v1/businesses/{business_id}/audit-events", headers=headers(auth["access_token"])
    )
    assert res.status_code == 200, res.text
    events = res.json()
    items = events.get("items", events) if isinstance(events, dict) else events
    match = [e for e in items if e.get("action") == "storefront.update"]
    assert match, f"no storefront.update in {len(items)} audit events"
    assert match[0]["detail"]["fields"] == ["is_discoverable", "tagline"]


# ----------------------------------------------- the person vs the shop ----


async def test_an_employee_editing_their_profile_does_not_move_the_storefront(
    client: AsyncClient, session_factory
) -> None:
    """Requirement 1, made testable by PATCH /auth/me.

    Asserted from both ends: the personal row changes, the business row does not, and the staff
    list — which is where the two are displayed side by side — shows the new personal name against
    an unchanged shop name.
    """
    business_id, owner = await _shop(client)
    await client.patch(
        f"/api/v1/businesses/{business_id}/storefront",
        headers=headers(owner["access_token"]),
        json={"name": "Agboju Provisions", "logo_url": "https://cdn.example.co/logo.png"},
    )
    clerk = await _clerk(client, session_factory, business_id)
    business_row_before = clerk["user"]["id"]

    # Avatar moves go through the upload endpoint now (an external picture
    # link here would be refused — see test_image_policy.py); the personal
    # record this test guards is the name.
    res = await client.patch(
        "/api/v1/auth/me",
        headers=headers(clerk["access_token"]),
        json={"full_name": "Musa Ibrahim"},
    )
    assert res.status_code == 200, res.text
    assert res.json()["full_name"] == "Musa Ibrahim"

    async with session_factory() as session:
        business = await session.scalar(select(Business).where(Business.id == business_id))
        assert business.name == "Agboju Provisions"
        assert business.logo_url == "https://cdn.example.co/logo.png"
        assert business.storefront_updated_by == owner["user"]["id"]
        assert business.storefront_updated_by != business_row_before

    shop = await client.get(
        f"/api/v1/businesses/{business_id}/storefront", headers=headers(clerk["access_token"])
    )
    assert shop.json()["name"] == "Agboju Provisions"

    employees = await client.get(
        f"/api/v1/businesses/{business_id}/employees", headers=headers(owner["access_token"])
    )
    row = next(e for e in employees.json() if e["user_id"] == clerk["user"]["id"])
    assert row["full_name"] == "Musa Ibrahim", "the staff list should show the person's current name"


async def test_the_profile_route_refuses_the_fields_that_are_not_theirs(
    client: AsyncClient,
) -> None:
    await _shop(client)
    auth = await register_verified(client, phone=CLERK[0], email=CLERK[1], full_name="Musa clerk")
    for body in ({"is_admin": True}, {"email": "someone@else.ng"}, {"phone": "08034009999"},
                 {"access_tier": "full"}):
        res = await client.patch(
            "/api/v1/auth/me", headers=headers(auth["access_token"]), json=body
        )
        assert res.status_code == 422, f"{body} -> {res.status_code} {res.text[:140]}"


async def test_an_unauthenticated_caller_cannot_edit_any_profile(client: AsyncClient) -> None:
    res = await client.patch("/api/v1/auth/me", json={"full_name": "Nobody"})
    assert res.status_code == 401, res.text


async def test_the_avatar_cannot_be_an_external_link_and_the_name_not_blank(client: AsyncClient) -> None:
    await _shop(client)
    auth = await register_verified(client, phone=OUTSIDER[0], email=OUTSIDER[1], full_name="Third Party")
    # Profile photos are uploaded (POST /auth/me/avatar), never linked: an
    # external URL would hotlink a picture the uploader may not own.
    for url in ("file:///etc/passwd", "https://cdn.example.co/musa.png"):
        bad_avatar = await client.patch(
            "/api/v1/auth/me", headers=headers(auth["access_token"]), json={"avatar_url": url}
        )
        assert bad_avatar.status_code == 422, (url, bad_avatar.text)
    blank = await client.patch(
        "/api/v1/auth/me", headers=headers(auth["access_token"]), json={"full_name": "   "}
    )
    assert blank.status_code == 422, blank.text
