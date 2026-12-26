"""The invitation flow, end to end, through HTTP.

These tests exist because acceptance is the security boundary of the feature: an invitation is a
claim on a *contact*, and the only thing between a leaked invite link and a till in someone else's
shop is the check that the person accepting owns the verified email or phone the invite was
addressed to.

Staging notes, because two of them are the reason a first draft of this file passed vacuously:

* The manager who must be refused is staged with a custom role holding 17 of the 18 permissions —
  everything except `roles:manage`, including `employees:manage`. That is the point: they hold the
  permission that hires an existing account, so the 403 proves the owner-only rule and not a
  missing key.
* Expiry is forced by writing `expires_at` through the session factory. Nothing in the product can
  shorten a 7-day invitation, and waiting is not a test.
* A verified *email* is staged by setting the flag directly, which is exactly what a Google/Apple
  sign-in does (auth/service.py:977-978). There is no email verification route in this app, and a
  test that pretended otherwise would be asserting a flow that cannot run.
"""

from datetime import datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.time import as_utc, utc_now
from app.modules.auth.models import User
from app.modules.businesses.models import BusinessMembership, Invitation
from tests.trade_support import add_member, headers, new_business, register_verified

OWNER = ("08034001101", "inv-owner@e.ng")
INVITEE = ("08034001102", "tunde@shop.co")
MANAGER = ("08034001103", "inv-manager@e.ng")
STRANGER = ("08034001104", "inv-stranger@e.ng")
OUTSIDER = ("08034001105", "inv-outsider@e.ng")

ALL_BUT_ROLES = [
    "sales:create", "sales:read", "sales:edit", "sales:delete", "financials:read",
    "inventory:read", "inventory:manage", "stock_transfers:approve", "customers:read",
    "customers:manage", "suppliers:read", "suppliers:manage", "expenses:manage",
    "employees:read", "employees:manage", "business:manage", "reports:read", "listings:manage", "orders:manage",
]


async def _owner_business(client: AsyncClient) -> tuple[str, dict]:
    auth = await register_verified(client, phone=OWNER[0], email=OWNER[1], full_name="Bola Ade")
    business = await new_business(client, auth["access_token"], "Mama Bola Stores")
    return business["id"], auth


async def _cashier_role(client: AsyncClient, token: str, business_id: str) -> str:
    res = await client.get(
        f"/api/v1/businesses/{business_id}/roles", headers=headers(token)
    )
    assert res.status_code == 200, res.text
    return next(r["id"] for r in res.json() if r["name"] == "Cashier")


async def _invite(client, token, business_id, **body):
    payload = {"role_id": body.pop("role_id"), **body}
    return await client.post(
        f"/api/v1/businesses/{business_id}/invitations",
        headers=headers(token),
        json=payload,
    )


# ------------------------------------------------------------- creating ----


async def test_owner_invites_by_phone_and_gets_a_single_use_token(
    client: AsyncClient,
) -> None:
    business_id, auth = await _owner_business(client)
    role_id = await _cashier_role(client, auth["access_token"], business_id)

    res = await _invite(
        client, auth["access_token"], business_id,
        phone=INVITEE[0], role_id=role_id, message="Come and help at the counter",
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["status"] == "pending"
    assert body["channel"] == "phone"
    assert body["contact"] in {INVITEE[0], "+2348034001102"}
    assert body["role_name"] == "Cashier"
    assert body["permissions"]  # snapshot of the role, shown to the invitee
    assert len(body["token"]) >= 20
    assert body["invite_url"].endswith(body["token"])
    # No provider is configured in the test environment, and claiming otherwise is the bug.
    assert body["delivered"] is False
    assert "no SMS provider" in body["delivery_error"]
    # as_utc, because SQLite hands back a naive timestamp and the product helper already
    # exists for exactly that difference between the engines.
    ttl = as_utc(datetime.fromisoformat(body["expires_at"].replace("Z", "+00:00"))) - utc_now()
    assert timedelta(days=6) < ttl <= timedelta(days=7), ttl


async def test_a_manager_with_every_permission_except_roles_manage_still_cannot_invite(
    client: AsyncClient, session_factory
) -> None:
    """The owner-only rule, not a missing permission key."""
    business_id, owner_auth = await _owner_business(client)
    manager = await register_verified(client, phone=MANAGER[0], email=MANAGER[1], full_name="Manager")
    await add_member(
        session_factory,
        business_id=business_id,
        user_id=manager["user"]["id"],
        permissions=ALL_BUT_ROLES,
        role_name="Deputy",
    )
    role_id = await _cashier_role(client, owner_auth["access_token"], business_id)

    res = await _invite(
        client, manager["access_token"], business_id, phone=INVITEE[0], role_id=role_id
    )
    assert res.status_code == 403, res.text
    assert "owner" in res.json()["detail"].lower()

    listed = await client.get(
        f"/api/v1/businesses/{business_id}/invitations", headers=headers(manager["access_token"])
    )
    assert listed.status_code == 403, listed.text


async def test_an_outsider_probing_a_business_gets_404_not_403(
    client: AsyncClient,
) -> None:
    business_id, owner_auth = await _owner_business(client)
    stranger = await register_verified(client, phone=STRANGER[0], email="inv-stranger@e.ng")
    res = await client.get(
        f"/api/v1/businesses/{business_id}/invitations", headers=headers(stranger["access_token"])
    )
    assert res.status_code == 404, res.text
    created = await client.post(
        f"/api/v1/businesses/{business_id}/invitations",
        headers=headers(stranger["access_token"]),
        json={"phone": INVITEE[0], "role_id": "does-not-matter"},
    )
    assert created.status_code == 404, created.text


@pytest.mark.parametrize(
    "payload, reason",
    [
        ({"phone": INVITEE[0], "email": INVITEE[1]}, "both channels"),
        ({}, "neither channel"),
        ({"phone": "123"}, "phone too short to be a number"),
    ],
)
async def test_the_contact_is_exactly_one_usable_address(
    client: AsyncClient, payload: dict, reason: str
) -> None:
    business_id, auth = await _owner_business(client)
    role_id = await _cashier_role(client, auth["access_token"], business_id)
    res = await _invite(client, auth["access_token"], business_id, role_id=role_id, **payload)
    assert res.status_code == 422, f"{reason}: {res.status_code} {res.text[:200]}"


async def test_is_owner_cannot_be_invited_into_the_payload(client: AsyncClient) -> None:
    business_id, auth = await _owner_business(client)
    role_id = await _cashier_role(client, auth["access_token"], business_id)
    res = await client.post(
        f"/api/v1/businesses/{business_id}/invitations",
        headers=headers(auth["access_token"]),
        json={"phone": INVITEE[0], "role_id": role_id, "is_owner": True},
    )
    assert res.status_code == 422, res.text


async def test_role_must_belong_to_this_business(client: AsyncClient) -> None:
    mine_id, mine = await _owner_business(client)
    other = await register_verified(
        client, phone=OUTSIDER[0], email=OUTSIDER[1], full_name="Other Owner"
    )
    other_business = await new_business(client, other["access_token"], "Other Shop")
    other_role = await _cashier_role(client, other["access_token"], other_business["id"])

    res = await _invite(
        client, mine["access_token"], mine_id, phone=INVITEE[0], role_id=other_role
    )
    assert res.status_code == 404, res.text
    assert "Role" in res.json()["detail"]


# ------------------------------------------------------------ duplicates ----


async def test_a_second_pending_invite_for_the_same_contact_is_refused(
    client: AsyncClient,
) -> None:
    business_id, auth = await _owner_business(client)
    role_id = await _cashier_role(client, auth["access_token"], business_id)

    first = await _invite(client, auth["access_token"], business_id, phone=INVITEE[0], role_id=role_id)
    assert first.status_code == 201, first.text
    second = await _invite(client, auth["access_token"], business_id, phone=INVITEE[0], role_id=role_id)
    assert second.status_code == 409, second.text
    assert "already invited" in second.json()["detail"]

    revoke = await client.delete(
        f"/api/v1/businesses/{business_id}/invitations/{first.json()['id']}",
        headers=headers(auth["access_token"]),
    )
    assert revoke.status_code == 204, revoke.text
    third = await _invite(client, auth["access_token"], business_id, phone=INVITEE[0], role_id=role_id)
    assert third.status_code == 201, third.text


async def test_the_partial_unique_index_really_is_partial(
    client: AsyncClient, session_factory
) -> None:
    """A contact who already *answered* an invitation must be invitable again.

    A plain unique index on (business_id, invitee_phone) would have blocked this, and the
    difference only shows up if a row exists in a non-pending state.
    """
    business_id, auth = await _owner_business(client)
    role_id = await _cashier_role(client, auth["access_token"], business_id)
    first = await _invite(client, auth["access_token"], business_id, phone=INVITEE[0], role_id=role_id)
    inviter = first.json()["id"]

    async with session_factory() as session:
        row = await session.scalar(select(Invitation).where(Invitation.id == inviter))
        row.status = "declined"
        row.declined_at = utc_now()
        await session.commit()

    again = await _invite(client, auth["access_token"], business_id, phone=INVITEE[0], role_id=role_id)
    assert again.status_code == 201, again.text


async def test_someone_who_already_works_here_is_not_invited(client: AsyncClient) -> None:
    business_id, auth = await _owner_business(client)
    invitee = await register_verified(client, phone=INVITEE[0], email=INVITEE[1])
    del invitee  # the hire below is what matters; the account is only needed to exist
    role_id = await _cashier_role(client, auth["access_token"], business_id)
    # Hire them through the API, which is the state under test.
    hired = await client.post(
        f"/api/v1/businesses/{business_id}/employees",
        headers=headers(auth["access_token"]),
        json={"role_id": role_id, "phone": INVITEE[0]},
    )
    assert hired.status_code == 201, hired.text

    res = await _invite(client, auth["access_token"], business_id, phone=INVITEE[0], role_id=role_id)
    assert res.status_code == 409, res.text
    assert "already works" in res.json()["detail"]


# ---------------------------------------------------------------- accept ----


async def _stage_pending_invite(client, session_factory=None):
    business_id, auth = await _owner_business(client)
    role_id = await _cashier_role(client, auth["access_token"], business_id)
    res = await _invite(
        client, auth["access_token"], business_id,
        phone=INVITEE[0], role_id=role_id, message="Come and help at the counter",
    )
    assert res.status_code == 201, res.text
    return business_id, auth, role_id, res.json()


async def test_accepting_creates_one_membership_and_retries_are_harmless(
    client: AsyncClient, session_factory
) -> None:
    business_id, auth, role_id, invite = await _stage_pending_invite(client)
    invitee = await register_verified(
        client, phone=INVITEE[0], email=INVITEE[1], full_name="Tunde Bakare"
    )

    listed = await client.get("/api/v1/me/invitations", headers=headers(invitee["access_token"]))
    assert listed.status_code == 200, listed.text
    assert [i["id"] for i in listed.json()] == [invite["id"]]
    assert listed.json()[0]["business"]["name"] == "Mama Bola Stores"
    assert listed.json()[0]["inviter_name"] == "Bola Ade"

    first = await client.post(
        f"/api/v1/me/invitations/{invite['id']}/accept", headers=headers(invitee["access_token"])
    )
    assert first.status_code == 200, first.text
    result = first.json()
    assert result["already_member"] is False
    assert result["business_id"] == business_id
    assert result["role_name"] == "Cashier"

    second = await client.post(
        f"/api/v1/me/invitations/{invite['id']}/accept", headers=headers(invitee["access_token"])
    )
    assert second.status_code == 200, second.text
    assert second.json()["membership_id"] == result["membership_id"]
    assert second.json()["already_member"] is True

    async with session_factory() as session:
        rows = (
            await session.scalars(
                select(BusinessMembership).where(
                    BusinessMembership.business_id == business_id,
                    BusinessMembership.user_id == invitee["user"]["id"],
                )
            )
        ).all()
        assert len(rows) == 1, f"a double tap wrote {len(rows)} memberships"
        assert rows[0].role_id == role_id
        assert rows[0].is_owner is False

        stored = await session.scalar(select(Invitation).where(Invitation.id == invite["id"]))
        assert stored.status == "accepted"
        assert stored.accepted_user_id == invitee["user"]["id"]
        # The raw token must not be recoverable from the row.
        assert invite["token"] not in (stored.token_hash or "")
        assert stored.token_hash != invite["token"]

    # The owner's staff list now shows them, with the role that was offered.
    employees = await client.get(
        f"/api/v1/businesses/{business_id}/employees", headers=headers(auth["access_token"])
    )
    assert employees.status_code == 200, employees.text
    row = next(e for e in employees.json() if e["phone"] and e["phone"].endswith("8034001102"))
    assert row["role_name"] == "Cashier"

    detail = await client.get(
        f"/api/v1/businesses/{business_id}", headers=headers(auth["access_token"])
    )
    assert detail.json()["has_employees"] is True

    # And it leaves the invitee's own pending list.
    after = await client.get("/api/v1/me/invitations", headers=headers(invitee["access_token"]))
    assert after.json() == []


async def test_a_person_whose_verified_number_differs_cannot_accept(
    client: AsyncClient,
) -> None:
    business_id, auth, role_id, invite = await _stage_pending_invite(client)
    # Registered, phone verified, but a *different* number than the invitation's.
    wrong = await register_verified(client, phone=STRANGER[0], email="inv-wrong@e.ng")
    res = await client.post(
        f"/api/v1/me/invitations/{invite['id']}/accept", headers=headers(wrong["access_token"])
    )
    # Not the addressee at all: indistinguishable from a nonexistent
    # invitation (uniform 404 contract). The helpful 403 remains only for
    # the addressee whose contact is not yet verified.
    assert res.status_code == 404, res.text
    assert res.json()["detail"] == "Invitation not found."

    listed = await client.get("/api/v1/me/invitations", headers=headers(wrong["access_token"]))
    assert listed.json() == [], "the invitation leaked into someone else's list"


async def test_an_unverified_account_cannot_see_or_take_an_invitation(
    client: AsyncClient,
) -> None:
    """The register-only path: no OTP, so no verified contact to match on."""
    business_id, auth, role_id, invite = await _stage_pending_invite(client)
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "phone": INVITEE[0],
            "email": INVITEE[1],
            "full_name": "Unverified Tunde",
            "password": "Str0ngPassw0rd!23",
            "date_of_birth": "1990-01-01",
            "terms_accepted": True,
            "privacy_accepted": True,
        },
    )
    # INVITEE[0] was not registered by the helper in this test, so this is a fresh account whose
    # phone has never been proven. If registration is refused the precondition is wrong, not the
    # rule, so say which.
    assert resp.status_code == 201, resp.text
    token = resp.json()["access_token"]

    listed = await client.get("/api/v1/me/invitations", headers=headers(token))
    assert listed.status_code == 200, listed.text
    assert listed.json() == []

    res = await client.post(
        f"/api/v1/me/invitations/{invite['id']}/accept", headers=headers(token)
    )
    assert res.status_code == 403, res.text
    assert "Verify your phone number" in res.json()["detail"]


async def test_an_expired_invitation_is_refused(client: AsyncClient, session_factory) -> None:
    business_id, auth, role_id, invite = await _stage_pending_invite(client)
    invitee = await register_verified(client, phone=INVITEE[0], email=INVITEE[1])
    async with session_factory() as session:
        row = await session.scalar(select(Invitation).where(Invitation.id == invite["id"]))
        row.expires_at = utc_now() - timedelta(minutes=1)
        await session.commit()

    res = await client.post(
        f"/api/v1/me/invitations/{invite['id']}/accept", headers=headers(invitee["access_token"])
    )
    assert res.status_code == 409, res.text
    assert "expired" in res.json()["detail"]

    async with session_factory() as session:
        still = (
            await session.scalars(
                select(BusinessMembership).where(BusinessMembership.user_id == invitee["user"]["id"])
            )
        ).all()
        assert still == [], "an expired invitation must not have enrolled anybody"


async def test_an_accepted_invitation_cannot_undo_a_deactivation(
    client: AsyncClient, session_factory
) -> None:
    """A fired employee cannot use their old invitation to re-open their own seat.

    Measured, not assumed: with the accepted-status branch and the early return both deleted, this
    request still returned 409 — the status check further down rejects a non-pending invitation,
    and `users.phone`/`users.email` are unique, so no other account can match the contact either.
    The layer that *does* change is the wording: the person is told their access was removed and to
    ask the owner, instead of being told someone else used their invite. Asserting the inactive
    row and the blocked read is what keeps that from silently becoming a grant if one of the three
    layers is ever refactored away.
    """
    business_id, auth, role_id, invite = await _stage_pending_invite(client)
    invitee = await register_verified(client, phone=INVITEE[0], email=INVITEE[1])

    accepted = await client.post(
        f"/api/v1/me/invitations/{invite['id']}/accept", headers=headers(invitee["access_token"])
    )
    assert accepted.status_code == 200, accepted.text
    membership_id = accepted.json()["membership_id"]

    fired = await client.post(
        f"/api/v1/businesses/{business_id}/employees/{membership_id}/deactivate",
        headers=headers(auth["access_token"]),
        json={"reason": "stopped showing up"},
    )
    assert fired.status_code == 200, fired.text

    again = await client.post(
        f"/api/v1/me/invitations/{invite['id']}/accept", headers=headers(invitee["access_token"])
    )
    assert again.status_code == 409, again.text
    assert "add you again" in again.json()["detail"], again.json()["detail"]

    async with session_factory() as session:
        row = await session.scalar(
            select(BusinessMembership).where(BusinessMembership.id == membership_id)
        )
        assert row is not None and row.is_active is False, "the old invite re-opened a closed seat"

    # Their access is still refused, not merely reported as inactive.
    blocked = await client.get(
        f"/api/v1/businesses/{business_id}/sales", headers=headers(invitee["access_token"])
    )
    assert blocked.status_code == 404, blocked.text


async def test_a_revoked_invitation_is_refused(client: AsyncClient) -> None:
    business_id, auth, role_id, invite = await _stage_pending_invite(client)
    invitee = await register_verified(client, phone=INVITEE[0], email=INVITEE[1])
    revoke = await client.delete(
        f"/api/v1/businesses/{business_id}/invitations/{invite['id']}",
        headers=headers(auth["access_token"]),
    )
    assert revoke.status_code == 204, revoke.text

    res = await client.post(
        f"/api/v1/me/invitations/{invite['id']}/accept", headers=headers(invitee["access_token"])
    )
    # 409, not 403: the invitee *is* the right person, the offer simply no longer exists. A 403
    # would tell them to fix their account when there is nothing to fix.
    assert res.status_code == 409, res.text
    assert "revoked" in res.json()["detail"]
    listed = await client.get("/api/v1/me/invitations", headers=headers(invitee["access_token"]))
    assert listed.json() == []


async def test_declining_removes_it_and_a_later_accept_fails(client: AsyncClient) -> None:
    business_id, auth, role_id, invite = await _stage_pending_invite(client)
    invitee = await register_verified(client, phone=INVITEE[0], email=INVITEE[1])

    declined = await client.post(
        f"/api/v1/me/invitations/{invite['id']}/decline", headers=headers(invitee["access_token"])
    )
    assert declined.status_code == 204, declined.text

    listed = await client.get("/api/v1/me/invitations", headers=headers(invitee["access_token"]))
    assert listed.json() == []

    change_mind = await client.post(
        f"/api/v1/me/invitations/{invite['id']}/accept", headers=headers(invitee["access_token"])
    )
    assert change_mind.status_code == 409, change_mind.text
    assert "declined" in change_mind.json()["detail"]

    owner_view = await client.get(
        f"/api/v1/businesses/{business_id}/invitations?status=declined",
        headers=headers(auth["access_token"]),
    )
    assert [i["status"] for i in owner_view.json()] == ["declined"]


async def test_accepting_after_the_role_was_deleted_says_so(
    client: AsyncClient,
) -> None:
    business_id, auth = await _owner_business(client)
    created = await client.post(
        f"/api/v1/businesses/{business_id}/roles",
        headers=headers(auth["access_token"]),
        json={"name": "Runner", "permissions": ["sales:read"]},
    )
    assert created.status_code == 201, created.text
    role_id = created.json()["id"]

    invite = await _invite(
        client, auth["access_token"], business_id, phone=INVITEE[0], role_id=role_id
    )
    assert invite.status_code == 201, invite.text
    invitee = await register_verified(client, phone=INVITEE[0], email=INVITEE[1])

    gone = await client.delete(
        f"/api/v1/businesses/{business_id}/roles/{role_id}", headers=headers(auth["access_token"])
    )
    assert gone.status_code in (200, 204), gone.text

    res = await client.post(
        f"/api/v1/me/invitations/{invite.json()['id']}/accept", headers=headers(invitee["access_token"])
    )
    assert res.status_code == 409, res.text
    assert "no longer exists" in res.json()["detail"]


# ------------------------------------------------------- email channel ----


async def test_an_email_invitation_needs_a_verified_email_on_the_account(
    client: AsyncClient, session_factory
) -> None:
    business_id, auth = await _owner_business(client)
    role_id = await _cashier_role(client, auth["access_token"], business_id)
    invite_res = await _invite(
        client, auth["access_token"], business_id, email=INVITEE[1], role_id=role_id
    )
    assert invite_res.status_code == 201, invite_res.text
    invite = invite_res.json()
    assert invite["channel"] == "email"
    invitee = await register_verified(client, phone=STRANGER[0], email=INVITEE[1])

    blocked = await client.post(
        f"/api/v1/me/invitations/{invite['id']}/accept", headers=headers(invitee["access_token"])
    )
    assert blocked.status_code == 403, blocked.text
    detail = blocked.json()["detail"]
    assert "Google or Apple" in detail, detail  # the only thing that sets that flag today

    # Stage what an OAuth sign-in would have set, then the same call succeeds.
    async with session_factory() as session:
        user = await session.scalar(select(User).where(User.id == invitee["user"]["id"]))
        user.is_email_verified = True
        await session.commit()

    accepted = await client.post(
        f"/api/v1/me/invitations/{invite['id']}/accept", headers=headers(invitee["access_token"])
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["business_id"] == business_id


# ----------------------------------------------------------- the link ----


async def test_the_invite_link_resolves_without_any_authentication(
    client: AsyncClient,
) -> None:
    business_id, auth, role_id, invite = await _stage_pending_invite(client)

    res = await client.get(f"/api/v1/invitations/{invite['token']}")  # no headers= on purpose
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["business"]["name"] == "Mama Bola Stores"
    assert body["inviter_name"] == "Bola Ade"
    assert body["role_name"] == "Cashier"
    assert body["message"] == "Come and help at the counter"
    assert body["status"] == "pending"
    # Masked: whoever forwards the link learns the shop's name, not the whole phone number.
    assert "8034001102" not in res.text
    assert "…" in body["contact_hint"]

    bogus = await client.get(f"/api/v1/invitations/{'x' * 40}")
    assert bogus.status_code == 404, bogus.text
    short = await client.get("/api/v1/invitations/abc")
    assert short.status_code == 422, short.text


async def test_listing_invitations_never_repeats_the_token(client: AsyncClient) -> None:
    business_id, auth, role_id, invite = await _stage_pending_invite(client)
    res = await client.get(
        f"/api/v1/businesses/{business_id}/invitations", headers=headers(auth["access_token"])
    )
    assert res.status_code == 200, res.text
    assert "token" not in res.text, "the live invite token came back on a list call"
    assert res.json()[0]["status"] == "pending"


# ------------------------------------------------------- branch pinning ----


async def test_an_invitation_carries_the_branch_it_offered(
    client: AsyncClient, session_factory
) -> None:
    business_id, auth = await _owner_business(client)
    stall = await client.post(
        f"/api/v1/businesses/{business_id}/branches",
        headers=headers(auth["access_token"]),
        json={"name": "Stall 2", "country_code": "NG", "city": "Lagos"},
    )
    assert stall.status_code == 201, stall.text
    stall_id = stall.json()["id"]
    role_id = await _cashier_role(client, auth["access_token"], business_id)

    invite = await _invite(
        client, auth["access_token"], business_id,
        phone=INVITEE[0], role_id=role_id, branch_id=stall_id,
    )
    assert invite.status_code == 201, invite.text
    assert invite.json()["branch_id"] == stall_id

    invitee = await register_verified(client, phone=INVITEE[0], email=INVITEE[1])
    accepted = await client.post(
        f"/api/v1/me/invitations/{invite.json()['id']}/accept",
        headers=headers(invitee["access_token"]),
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["branch_id"] == stall_id

    # The point of carrying it: the invited employee is confined like any other pinned member.
    other = await client.post(
        f"/api/v1/businesses/{business_id}/branches",
        headers=headers(auth["access_token"]),
        json={"name": "Stall 3", "country_code": "NG", "city": "Ikeja"},
    )
    forbidden = await client.get(
        f"/api/v1/businesses/{business_id}/sales",
        headers=headers(invitee["access_token"]),
        params={"branch_id": other.json()["id"]},
    )
    assert forbidden.status_code == 403, forbidden.text


# ------------------------------------------------------------- the cap ----


async def test_a_business_cannot_hoard_pending_invitations(
    client: AsyncClient, monkeypatch
) -> None:
    from app.modules.invitations import service

    monkeypatch.setattr(service, "PENDING_INVITATION_LIMIT", 2)
    business_id, auth = await _owner_business(client)
    role_id = await _cashier_role(client, auth["access_token"], business_id)

    for index in range(2):
        res = await _invite(
            client, auth["access_token"], business_id,
            phone=f"080340022{index:02d}", role_id=role_id,
        )
        assert res.status_code == 201, res.text

    third = await _invite(
        client, auth["access_token"], business_id, phone="08034002299", role_id=role_id
    )
    assert third.status_code == 409, third.text
    assert "unanswered" in third.json()["detail"]


# ------------------------------------------------------- delivery claims ----


async def test_a_working_sms_gateway_is_reported_as_delivered(
    client: AsyncClient, monkeypatch
) -> None:
    sent: list[tuple[str, str]] = []

    async def fake_send_sms(phone: str, message: str) -> None:
        sent.append((phone, message))

    def fake_settings():
        from app.core.config import get_settings as real

        settings = real()
        settings.SMS_PROVIDER_URL = "http://sms.invalid"
        return settings

    monkeypatch.setattr("app.modules.invitations.service.send_sms", fake_send_sms)
    monkeypatch.setattr("app.modules.invitations.service.get_settings", fake_settings)

    business_id, auth = await _owner_business(client)
    role_id = await _cashier_role(client, auth["access_token"], business_id)
    res = await _invite(
        client, auth["access_token"], business_id, phone=INVITEE[0], role_id=role_id
    )
    assert res.status_code == 201, res.text
    assert res.json()["delivered"] is True, res.json()
    assert res.json()["delivery_error"] is None
    assert len(sent) == 1
    assert "+2348034001102" in sent[0][0]
    assert "Mama Bola Stores" in sent[0][1]
    assert "Cashier" in sent[0][1]


async def test_a_failing_gateway_does_not_undo_the_invitation(
    client: AsyncClient, monkeypatch
) -> None:
    from app.core.sms import SmsDeliveryError

    async def boom(phone: str, message: str) -> None:
        raise SmsDeliveryError("gateway returned 502")

    def fake_settings():
        from app.core.config import get_settings as real

        settings = real()
        settings.SMS_PROVIDER_URL = "http://sms.invalid"
        return settings

    monkeypatch.setattr("app.modules.invitations.service.send_sms", boom)
    monkeypatch.setattr("app.modules.invitations.service.get_settings", fake_settings)

    business_id, auth = await _owner_business(client)
    role_id = await _cashier_role(client, auth["access_token"], business_id)
    res = await _invite(
        client, auth["access_token"], business_id, phone=INVITEE[0], role_id=role_id
    )
    assert res.status_code == 201, res.text
    assert res.json()["delivered"] is False
    assert "502" in res.json()["delivery_error"]

    listed = await client.get(
        f"/api/v1/businesses/{business_id}/invitations", headers=headers(auth["access_token"])
    )
    assert [i["status"] for i in listed.json()] == ["pending"], "a failed send lost the invite"
