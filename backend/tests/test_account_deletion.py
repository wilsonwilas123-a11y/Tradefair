"""Account deletion (owner decision: delete everything, retain payment
records anonymized): password confirmation, admin refusal, business
ownership transfer / anonymized shell / subtree delete, payment retention
under a tombstone identity, and personal-data hard deletion."""

import json

import httpx
import pytest
from sqlalchemy import select, update

from app.core.config import get_settings
from app.modules.admin.models import SecurityEvent
from app.modules.auth.models import PushToken, User, UserSession
from app.modules.businesses.models import Business, BusinessMembership
from app.modules.marketplace.models import Listing, Order
from app.modules.payments import paystack as paystack_module
from app.modules.payments.models import Payment, PayoutStepUp
from tests.test_payout_change_lifecycle import _approved_order, _change, _live_seller, _promote_now, _request_code
from tests.test_payments_perks import _hook
from tests.trade_support import PASSWORD, add_member, headers, register_verified

SECRET = "sk_test_unit_secret"
TOKEN = "ExponentPushToken[deletion-test-token]"


class _FakePaystack:
    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        if request.url.path == "/subaccount":
            return httpx.Response(200, json={"status": True, "data": {
                "subaccount_code": f"ACCT_{body['account_number'][-4:]}",
                "settlement_bank": "Access Bank", "account_name": "MAMA PUT"}})
        if request.url.path == "/transaction/initialize":
            return httpx.Response(200, json={"status": True, "data": {
                "authorization_url": "https://checkout.paystack.com/abc", "reference": body["reference"]}})
        return httpx.Response(404, json={"status": False, "message": "nope"})


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(get_settings(), "PAYSTACK_SECRET_KEY", SECRET)
    monkeypatch.setattr(paystack_module, "TRANSPORT", httpx.MockTransport(_FakePaystack()))


@pytest.fixture
def sms(monkeypatch):
    sent: list[str] = []

    async def fake_sms(phone: str, message: str) -> None:
        sent.append(message)

    monkeypatch.setattr("app.modules.payments.service.send_sms", fake_sms)
    return sent


async def _tombstone(session_factory) -> User:
    async with session_factory() as db:
        return await db.scalar(select(User).where(User.email == "deleted@tradefair.invalid"))


async def _paid_seller(client, sms, session_factory, phone: str, buyer_phone: str):
    tok, biz, base, th, lid = await _live_seller(client, phone)
    buyer = await register_verified(client, phone=buyer_phone, email=f"b{buyer_phone}@e.ng",
                                     full_name="Del Buyer")
    bh = headers(buyer["access_token"])
    res = await _change(client, base, th, sms, "1000001111", session_factory=session_factory)
    assert res.status_code == 200, res.text
    await _promote_now(session_factory, biz["id"])
    await client.get(f"{base}/payout-account", headers=th)
    order = await _approved_order(client, th, bh, lid, base)
    async with session_factory() as db:
        await db.execute(update(Order).where(Order.id == order["id"])
                         .values(buyer_note="Call me on 08099999999 when ready"))
        await db.commit()
    pay = (await client.post(f"/api/v1/marketplace/orders/{order['id']}/pay", headers=bh)).json()
    event = {"event": "charge.success", "data": {"reference": pay["reference"], "status": "success",
                                                 "amount": pay["amount_minor"], "currency": "NGN",
                                                 "channel": "card"}}
    assert (await _hook(client, event)).status_code == 200
    return tok, biz, base, th, bh, order, pay


async def test_wrong_password_refuses_and_account_survives(client, session_factory) -> None:
    user = await register_verified(client, phone="08090001101", email="del1@e.ng", full_name="Del One")
    th = headers(user["access_token"])
    res = await client.request("DELETE", "/api/v1/auth/me", headers=th, json={"password": "WrongPassword1"})
    assert res.status_code == 403, res.text
    assert (await client.get("/api/v1/auth/me", headers=th)).status_code == 200
    assert (await client.request("DELETE", "/api/v1/auth/me", headers=th, json={})).status_code == 422
    assert (await client.request("DELETE", "/api/v1/auth/me", json={"password": PASSWORD})).status_code == 401


async def test_admin_account_cannot_self_delete(client, session_factory) -> None:
    user = await register_verified(client, phone="08090001102", email="deladm@e.ng", full_name="Del Admin")
    async with session_factory() as db:
        await db.execute(update(User).where(User.id == user["user"]["id"]).values(is_admin=True))
        await db.commit()
    res = await client.request("DELETE", "/api/v1/auth/me", headers=headers(user["access_token"]),
                               json={"password": PASSWORD})
    assert res.status_code == 409, res.text
    login = await client.post("/api/v1/auth/login",
                              json={"phone_or_email": "08090001102", "password": PASSWORD})
    assert login.status_code == 200, login.text


async def test_deletion_transfers_business_and_retains_payment(client, fake, sms, session_factory) -> None:
    tok, biz, base, th, bh, order, pay = await _paid_seller(
        client, sms, session_factory, "08090002201", "08090002202")
    seller_id = (await client.get("/api/v1/auth/me", headers=th)).json()["id"]
    staff = await register_verified(client, phone="08090002203", email="staff@e.ng", full_name="Staff Member")
    await add_member(session_factory, business_id=biz["id"], user_id=staff["user"]["id"], role_name="Cashier")
    async with session_factory() as db:  # normalize the fixture membership for the transfer rule
        await db.execute(update(BusinessMembership)
                         .where(BusinessMembership.business_id == biz["id"],
                                BusinessMembership.user_id == staff["user"]["id"])
                         .values(is_active=True, is_owner=False))
        await db.commit()
    assert (await client.put("/api/v1/auth/me/push-tokens", headers=th,
                             json={"token": TOKEN})).status_code == 200
    code, _info = await _request_code(client, base, th, sms, session_factory)  # unconsumed step-up row
    assert code

    res = await client.request("DELETE", "/api/v1/auth/me", headers=th, json={"password": PASSWORD})
    assert res.status_code == 204, res.text

    assert (await client.get("/api/v1/auth/me", headers=th)).status_code == 401
    assert (await client.post("/api/v1/auth/login",
                             json={"phone_or_email": "08090002201", "password": PASSWORD})).status_code == 401
    tomb = await _tombstone(session_factory)
    assert tomb is not None
    async with session_factory() as db:
        assert await db.get(User, seller_id) is None
        assert (await db.scalars(select(UserSession).where(UserSession.user_id == seller_id))).all() == []
        assert (await db.scalars(select(PushToken).where(PushToken.user_id == seller_id))).all() == []
        assert (await db.scalars(select(PayoutStepUp).where(PayoutStepUp.user_id == seller_id))).all() == []
        business = await db.get(Business, biz["id"])
        assert business.owner_id == staff["user"]["id"]
        staff_row = await db.scalar(select(BusinessMembership).where(
            BusinessMembership.business_id == biz["id"], BusinessMembership.user_id == staff["user"]["id"]))
        assert staff_row is not None and staff_row.is_owner is True
        # The buyer is a different, surviving user: their identity on the
        # retained records is untouched (only the deleter's links scrub).
        buyer_id = (await db.scalar(select(Order.buyer_id).where(Order.id == order["id"])))
        payment = await db.scalar(select(Payment).where(Payment.reference == pay["reference"]))
        assert payment is not None and payment.buyer_id == buyer_id and payment.status == "success"
        retained_order = await db.get(Order, order["id"])
        assert retained_order.buyer_id == buyer_id
        event = await db.scalar(select(SecurityEvent).where(SecurityEvent.reason == "account_deleted"))
        assert event is not None and event.user_id == tomb.id


async def test_sole_owned_business_with_history_becomes_anonymized_shell(client, fake, sms, session_factory) -> None:
    tok, biz, base, th, bh, order, pay = await _paid_seller(
        client, sms, session_factory, "08090003301", "08090003302")
    res = await client.request("DELETE", "/api/v1/auth/me", headers=th, json={"password": PASSWORD})
    assert res.status_code == 204, res.text
    tomb = await _tombstone(session_factory)
    async with session_factory() as db:
        business = await db.get(Business, biz["id"])
        assert business is not None
        assert business.name == "Deleted business" and business.owner_id == tomb.id
        assert business.is_active is False and business.phone is None and business.email is None
        listing = (await db.scalars(select(Listing).where(Listing.business_id == biz["id"]))).first()
        assert listing is not None and listing.is_published is False
        payment = await db.scalar(select(Payment).where(Payment.reference == pay["reference"]))
        assert payment is not None and payment.status == "success"


async def test_sole_owned_business_without_history_is_deleted(client, fake, sms, session_factory) -> None:
    tok, biz, base, th, _lid = await _live_seller(client, "08090004401")
    res = await client.request("DELETE", "/api/v1/auth/me", headers=th, json={"password": PASSWORD})
    assert res.status_code == 204, res.text
    async with session_factory() as db:
        assert await db.get(Business, biz["id"]) is None
        assert (await db.scalars(select(Listing).where(Listing.business_id == biz["id"]))).all() == []


async def test_buyer_deletion_scrubs_their_identity_from_retained_records(client, fake, sms, session_factory) -> None:
    tok, biz, base, th, bh, order, pay = await _paid_seller(
        client, sms, session_factory, "08090005501", "08090005502")
    res = await client.request("DELETE", "/api/v1/auth/me", headers=bh, json={"password": PASSWORD})
    assert res.status_code == 204, res.text
    tomb = await _tombstone(session_factory)
    assert tomb is not None
    async with session_factory() as db:
        payment = await db.scalar(select(Payment).where(Payment.reference == pay["reference"]))
        assert payment is not None and payment.buyer_id == tomb.id and payment.status == "success"
        retained_order = await db.get(Order, order["id"])
        assert retained_order.buyer_id == tomb.id and retained_order.buyer_note is None
        # The seller's business is untouched by their buyer's deletion:
        business = await db.get(Business, biz["id"])
        assert business is not None and business.name != "Deleted business"
