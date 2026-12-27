"""Adversarial suite, Stage 3: object-level authorization (IDOR) battery.

Two sellers (A, B) and two buyers (C, D) with real resources: businesses,
products, listings, orders, customers, a chat conversation, an
invitation, a listing photo. The adversary is always a real authenticated
user who simply presents someone else's resource ids through every
parameterized route (116 of them at audit time). The contract under test:
a stranger gets the same 404 — same status, same body — as for an id that
does not exist at all. Public-by-design reads (a published, discoverable
listing and its photos) are asserted 200 and documented as such; everything
private must 404.

The business sweep relies on dependency-before-body-validation order:
the membership gate (require_business_access) runs before payload
validation, so a stranger with `{}` still meets the 404 first.
"""

import itertools
import uuid

import pytest

from app.core.security_middleware import rate_limiter
from app.core.uploads import store as store_upload
from app.modules.marketplace.models import ListingPhoto, Order
from tests.trade_support import headers, new_business, receive, register_verified, seed_product

pytestmark = pytest.mark.asyncio

BASE = "/api/v1/businesses"
_n = itertools.count(3000)


def _ids() -> tuple[str, str]:
    n = next(_n)
    return f"0803903{n:04d}", f"s3-{n}@e.ng"


async def _shop(client, name: str, *, discoverable: bool):
    phone, email = _ids()
    owner = await register_verified(client, phone=phone, email=email)
    tok = owner["access_token"]
    biz = await new_business(client, tok, name)
    item = await seed_product(
        client, tok, biz["id"], name=f"{name} Widget", price=1200000,
        cost=960000, category="Grains")
    await receive(client, tok, biz["id"],
                  [{"product_id": item["id"], "quantity": 20, "unit_price_minor": 960000}])
    put = await client.put(
        f"{BASE}/{biz['id']}/listings/{item['id']}", headers=headers(tok),
        json={"description": "Listed", "min_order_quantity": 2,
              "price_tiers": [{"min_quantity": 10, "unit_price_minor": 1080000}]})
    assert put.status_code == 200, put.text
    listing_id = put.json().get("id")
    if not listing_id:
        mine = await client.get(f"{BASE}/{biz['id']}/listings", headers=headers(tok))
        listing_id = next(r["id"] for r in mine.json() if r["product_id"] == item["id"])
    if discoverable:
        pub = await client.patch(f"{BASE}/{biz['id']}/storefront", headers=headers(tok),
                                 json={"is_discoverable": True})
        assert pub.status_code == 200, pub.text
    return owner, biz, item, listing_id


async def _world(client, session_factory) -> dict:
    a, biz_a, prod_a, listing_a = await _shop(client, "Alpha Stores", discoverable=True)
    b, biz_b, prod_b, listing_b = await _shop(client, "Beta Stores", discoverable=False)
    phone_c, email_c = _ids()
    c = await register_verified(client, phone=phone_c, email=email_c)
    phone_d, email_d = _ids()
    d = await register_verified(client, phone=phone_d, email=email_d)

    n = next(_n)
    async with session_factory() as db:
        order1 = Order(order_number=f"TFIDOR{n}A", buyer_id=d["user"]["id"],
                       business_id=biz_a["id"], total_minor=4500000)
        order2 = Order(order_number=f"TFIDOR{n}B", buyer_id=c["user"]["id"],
                       business_id=biz_b["id"], total_minor=2000)
        db.add_all([order1, order2])
        photo_key = store_upload(b"stage3-invisible-photo")
        photo_b = ListingPhoto(listing_id=listing_b, content_type="image/jpeg",
                               size_bytes=24, storage_key=photo_key)
        db.add(photo_b)
        await db.commit()
        await db.refresh(order1)
        await db.refresh(order2)
        await db.refresh(photo_b)
        order1_id, order2_id, photo_b_id = order1.id, order2.id, photo_b.id

    cust_a = await client.post(f"{BASE}/{biz_a['id']}/customers",
                               headers=headers(a["access_token"]), json={"name": "Cust Alpha"})
    assert cust_a.status_code == 201, cust_a.text
    cust_b = await client.post(f"{BASE}/{biz_b['id']}/customers",
                               headers=headers(b["access_token"]), json={"name": "Cust Beta"})
    assert cust_b.status_code == 201, cust_b.text

    conv = await client.post("/api/v1/chat/conversations", headers=headers(c["access_token"]),
                             json={"seller_code": biz_a["seller_code"]})
    assert conv.status_code == 201, conv.text

    roles = await client.get(f"{BASE}/{biz_a['id']}/roles", headers=headers(a["access_token"]))
    assert roles.status_code == 200, roles.text
    invite = await client.post(
        f"{BASE}/{biz_a['id']}/invitations", headers=headers(a["access_token"]),
        json={"role_id": roles.json()[0]["id"], "email": f"invitee{n}@e.ng"})
    assert invite.status_code == 201, invite.text

    return {
        "a": a, "b": b, "c": c, "d": d,
        "biz_a": biz_a, "biz_b": biz_b,
        "prod_a": prod_a, "prod_b": prod_b,
        "listing_a": listing_a, "listing_b": listing_b,
        "order1": order1_id, "order2": order2_id,
        "cust_a": cust_a.json()["id"], "cust_b": cust_b.json()["id"],
        "conv": conv.json()["id"], "invite": invite.json()["id"],
        "photo_b": photo_b_id,
    }


async def _call(client, method: str, path: str, token: str, *, files=None):
    if method == "GET":
        return await client.get(path, headers=headers(token))
    if files is not None:
        return await client.request(method, path, headers=headers(token), files=files)
    return await client.request(method, path, headers=headers(token), json={})


# ------------------------------------------------------ the business sweep ----


async def test_stranger_gets_404_on_every_business_route(client, session_factory) -> None:
    w = await _world(client, session_factory)
    biz = w["biz_a"]["id"]
    prod = w["prod_a"]["id"]
    cust = w["cust_a"]
    order = w["order1"]
    fake = str(uuid.uuid4())
    stranger = w["c"]["access_token"]  # buyer C: authenticated, member of nothing

    routes: list[tuple[str, str]] = [
        ("GET", f"{BASE}/{biz}"), ("PATCH", f"{BASE}/{biz}"),
        ("GET", f"{BASE}/{biz}/access"),
        ("GET", f"{BASE}/{biz}/audit-events"),
        ("GET", f"{BASE}/{biz}/bills"), ("POST", f"{BASE}/{biz}/bills"),
        ("POST", f"{BASE}/{biz}/bills/{fake}/payments"),
        ("POST", f"{BASE}/{biz}/bills/{fake}/void"),
        ("GET", f"{BASE}/{biz}/branches"), ("POST", f"{BASE}/{biz}/branches"),
        ("GET", f"{BASE}/{biz}/customers"), ("POST", f"{BASE}/{biz}/customers"),
        ("GET", f"{BASE}/{biz}/customers/{cust}"), ("PATCH", f"{BASE}/{biz}/customers/{cust}"),
        ("GET", f"{BASE}/{biz}/customers/{cust}/balance"),
        ("GET", f"{BASE}/{biz}/customers/{cust}/statement"),
        ("GET", f"{BASE}/{biz}/dashboard"),
        ("GET", f"{BASE}/{biz}/debts"),
        ("GET", f"{BASE}/{biz}/deliveries"), ("POST", f"{BASE}/{biz}/deliveries"),
        ("GET", f"{BASE}/{biz}/employees"), ("POST", f"{BASE}/{biz}/employees"),
        ("GET", f"{BASE}/{biz}/employees/{fake}"), ("PATCH", f"{BASE}/{biz}/employees/{fake}"),
        ("POST", f"{BASE}/{biz}/employees/{fake}/deactivate"),
        ("POST", f"{BASE}/{biz}/employees/{fake}/restore"),
        ("GET", f"{BASE}/{biz}/expenses"), ("POST", f"{BASE}/{biz}/expenses"),
        ("POST", f"{BASE}/{biz}/expenses/{fake}/pay"),
        ("POST", f"{BASE}/{biz}/expenses/{fake}/void"),
        ("GET", f"{BASE}/{biz}/insights/demand"), ("GET", f"{BASE}/{biz}/insights/profit"),
        ("GET", f"{BASE}/{biz}/insights/purchasing"),
        ("GET", f"{BASE}/{biz}/insights/stock-forecast"),
        ("GET", f"{BASE}/{biz}/invitations"), ("POST", f"{BASE}/{biz}/invitations"),
        ("DELETE", f"{BASE}/{biz}/invitations/{fake}"),
        ("GET", f"{BASE}/{biz}/listings"),
        ("PUT", f"{BASE}/{biz}/listings/{prod}"), ("DELETE", f"{BASE}/{biz}/listings/{prod}"),
        ("DELETE", f"{BASE}/{biz}/listings/{prod}/photos/{fake}"),
        ("PUT", f"{BASE}/{biz}/location"),
        ("GET", f"{BASE}/{biz}/market-intel/recommendations"),
        ("POST", f"{BASE}/{biz}/market-intel/shopping-plan"),
        ("GET", f"{BASE}/{biz}/onboarding"),
        ("GET", f"{BASE}/{biz}/orders"),
        ("GET", f"{BASE}/{biz}/orders/{order}"),
        ("POST", f"{BASE}/{biz}/orders/{order}/approve"),
        ("POST", f"{BASE}/{biz}/orders/{order}/cancel"),
        ("POST", f"{BASE}/{biz}/orders/{order}/complete"),
        ("POST", f"{BASE}/{biz}/orders/{order}/reject"),
        ("POST", f"{BASE}/{biz}/orders/{order}/ship"),
        ("GET", f"{BASE}/{biz}/orders/{order}/invoice"),
        ("GET", f"{BASE}/{biz}/partners"), ("GET", f"{BASE}/{biz}/partners/billing"),
        ("PUT", f"{BASE}/{biz}/partners/{fake}"), ("DELETE", f"{BASE}/{biz}/partners/{fake}"),
        ("GET", f"{BASE}/{biz}/partners/{fake}/rates"),
        ("GET", f"{BASE}/{biz}/payments"),
        ("GET", f"{BASE}/{biz}/payout-account"), ("PUT", f"{BASE}/{biz}/payout-account"),
        ("GET", f"{BASE}/{biz}/products"), ("POST", f"{BASE}/{biz}/products"),
        ("GET", f"{BASE}/{biz}/products/{prod}"), ("PATCH", f"{BASE}/{biz}/products/{prod}"),
        ("POST", f"{BASE}/{biz}/recommendations/events"),
        ("GET", f"{BASE}/{biz}/recommendations/quick-sell"),
        ("GET", f"{BASE}/{biz}/recommendations/restock"),
        ("GET", f"{BASE}/{biz}/reports/expenses"),
        ("GET", f"{BASE}/{biz}/reports/payables-aging"),
        ("GET", f"{BASE}/{biz}/reports/receivables-aging"),
        ("GET", f"{BASE}/{biz}/reports/sales"), ("GET", f"{BASE}/{biz}/reports/stock"),
        ("GET", f"{BASE}/{biz}/roles"), ("POST", f"{BASE}/{biz}/roles"),
        ("PATCH", f"{BASE}/{biz}/roles/{fake}"), ("DELETE", f"{BASE}/{biz}/roles/{fake}"),
        ("GET", f"{BASE}/{biz}/sales"), ("POST", f"{BASE}/{biz}/sales"),
        ("GET", f"{BASE}/{biz}/sales/{fake}"), ("GET", f"{BASE}/{biz}/sales/{fake}/invoice"),
        ("POST", f"{BASE}/{biz}/sales/{fake}/payments"),
        ("POST", f"{BASE}/{biz}/sales/{fake}/payments/{fake}/refund"),
        ("POST", f"{BASE}/{biz}/sales/{fake}/void"),
        ("GET", f"{BASE}/{biz}/seller-ads"), ("POST", f"{BASE}/{biz}/seller-ads"),
        ("PATCH", f"{BASE}/{biz}/seller-ads/{fake}"),
        ("POST", f"{BASE}/{biz}/seller-ads/{fake}/purchase"),
        ("POST", f"{BASE}/{biz}/stock/adjust"),
        ("GET", f"{BASE}/{biz}/stock/movements"),
        ("POST", f"{BASE}/{biz}/stock/receive"),
        ("GET", f"{BASE}/{biz}/storefront"), ("PATCH", f"{BASE}/{biz}/storefront"),
        ("GET", f"{BASE}/{biz}/suppliers"), ("POST", f"{BASE}/{biz}/suppliers"),
        ("PATCH", f"{BASE}/{biz}/suppliers/{fake}"),
        ("GET", f"{BASE}/{biz}/suppliers/{fake}/payable"),
    ]

    failures: list[str] = []
    for i, (method, path) in enumerate(routes):
        if i and i % 60 == 0:
            # The sweep itself trips the per-IP middleware limiter (which
            # is behaving correctly); reset so every route meets the gate.
            rate_limiter.reset()
        resp = await _call(client, method, path, stranger)
        if resp.status_code != 404:
            failures.append(f"{method} {path} -> {resp.status_code} {resp.text[:100]!r}")

    # Multipart photo upload gets a real file so only the gate can refuse it.
    rate_limiter.reset()
    resp = await _call(client, "POST", f"{BASE}/{biz}/listings/{prod}/photos", stranger,
                       files={"file": ("x.jpg", b"\xff\xd8\xff\xe0" + b"\x00" * 32, "image/jpeg")})
    if resp.status_code != 404:
        failures.append(f"POST {BASE}/{biz}/listings/{prod}/photos -> {resp.status_code} {resp.text[:100]!r}")

    assert not failures, "stranger did not get a uniform 404:\n" + "\n".join(failures)

    # And nothing was actually modified by the probing above.
    owner = w["a"]["access_token"]
    product = await client.get(f"{BASE}/{biz}/products/{prod}", headers=headers(owner))
    assert product.status_code == 200, product.text
    order_resp = await client.get(f"/api/v1/marketplace/orders/{order}",
                                  headers=headers(w["d"]["access_token"]))
    assert order_resp.json()["status"] == "requested", order_resp.text


async def test_member_cannot_reach_other_business_resources_by_id(client, session_factory) -> None:
    """A is a genuine member of biz_a but presents B's resource ids under
    A's path: scoping must reject them (404), and leave B's data intact."""
    w = await _world(client, session_factory)
    a_tok = w["a"]["access_token"]
    biz_a, biz_b = w["biz_a"]["id"], w["biz_b"]["id"]

    cases = [
        ("GET", f"{BASE}/{biz_a}/products/{w['prod_b']['id']}"),
        ("PATCH", f"{BASE}/{biz_a}/products/{w['prod_b']['id']}"),
        ("PUT", f"{BASE}/{biz_a}/listings/{w['prod_b']['id']}"),
        ("GET", f"{BASE}/{biz_a}/customers/{w['cust_b']}"),
        ("GET", f"{BASE}/{biz_a}/orders/{w['order2']}"),
        ("POST", f"{BASE}/{biz_a}/orders/{w['order2']}/approve"),
    ]
    for method, path in cases:
        resp = await _call(client, method, path, a_tok)
        assert resp.status_code == 404, f"{method} {path} -> {resp.status_code} {resp.text}"

    # B's product is untouched (rename attempt above included a body-free
    # PATCH; verify through the owner's eyes regardless).
    b_view = await client.get(f"{BASE}/{biz_b}/products/{w['prod_b']['id']}",
                              headers=headers(w["b"]["access_token"]))
    assert b_view.status_code == 200 and b_view.json()["name"] == w["prod_b"]["name"], b_view.text


# --------------------------------------------------- standalone resources ----


async def test_buyer_order_routes_are_invisible_to_strangers(client, session_factory) -> None:
    w = await _world(client, session_factory)
    oid = w["order1"]  # buyer D, seller biz_a
    for label, tok in (("buyer-stranger C", w["c"]["access_token"]),
                       ("other-seller B", w["b"]["access_token"])):
        for method, suffix in (("GET", ""), ("GET", "/invoice"), ("GET", "/payments"),
                               ("GET", "/payment-channels"), ("POST", "/cancel"),
                               ("POST", "/received"), ("POST", "/pay")):
            resp = await _call(client, method, f"/api/v1/marketplace/orders/{oid}{suffix}", tok)
            assert resp.status_code == 404, f"{label}: {method} {suffix} -> {resp.status_code} {resp.text}"

    mine = await client.get(f"/api/v1/marketplace/orders/{oid}",
                            headers=headers(w["d"]["access_token"]))
    assert mine.status_code == 200 and mine.json()["status"] == "requested", mine.text


async def test_public_listing_visibility_boundary(client, session_factory) -> None:
    w = await _world(client, session_factory)
    c_tok = w["c"]["access_token"]

    published = await client.get(f"/api/v1/marketplace/listings/{w['listing_a']}",
                                 headers=headers(c_tok))
    assert published.status_code == 200, published.text  # public by design

    hidden = await client.get(f"/api/v1/marketplace/listings/{w['listing_b']}",
                              headers=headers(c_tok))
    assert hidden.status_code == 404, hidden.text  # seller not discoverable

    hidden_photo = await client.get(f"/api/v1/marketplace/photos/{w['photo_b']}",
                                    headers=headers(c_tok))
    assert hidden_photo.status_code == 404, hidden_photo.text


async def test_chat_conversation_invisible_to_strangers(client, session_factory) -> None:
    w = await _world(client, session_factory)
    conv = w["conv"]  # C (buyer) <-> biz_a
    d_tok = w["d"]["access_token"]

    assert (await client.get(f"/api/v1/chat/conversations/{conv}/messages",
                             headers=headers(w["c"]["access_token"]))).status_code == 200
    assert (await client.get(f"/api/v1/chat/conversations/{conv}/messages",
                             headers=headers(d_tok))).status_code == 404
    assert (await client.post(f"/api/v1/chat/conversations/{conv}/messages",
                              headers=headers(d_tok), json={"body": "sneaky"})).status_code == 404
    assert (await client.post(f"/api/v1/chat/conversations/{conv}/read",
                              headers=headers(d_tok), json={})).status_code == 404

    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    sent = await client.post(f"/api/v1/chat/conversations/{conv}/attachments",
                             headers=headers(w["c"]["access_token"]),
                             files={"file": ("note.png", png, "image/png")})
    assert sent.status_code == 201, sent.text
    att_id = sent.json().get("id") or sent.json().get("attachment_id")
    assert att_id, sent.text
    assert (await client.get(f"/api/v1/chat/attachments/{att_id}",
                             headers=headers(d_tok))).status_code == 404


async def test_other_users_session_cannot_be_revoked(client, session_factory) -> None:
    w = await _world(client, session_factory)
    resp = await client.delete(f"/api/v1/auth/sessions/{w['a']['session_id']}",
                               headers=headers(w["b"]["access_token"]))
    assert resp.status_code == 404, resp.text
    # A is still signed in.
    assert (await client.get("/api/v1/auth/me",
                             headers=headers(w["a"]["access_token"]))).status_code == 200


async def test_invitation_acceptance_by_wrong_user_refused(client, session_factory) -> None:
    w = await _world(client, session_factory)
    for action in ("accept", "decline"):
        resp = await client.post(f"/api/v1/me/invitations/{w['invite']}/{action}",
                                 headers=headers(w["d"]["access_token"]), json={})
        assert resp.status_code == 404, f"{action} -> {resp.status_code} {resp.text}"


async def test_admin_routes_do_not_leak_existence_to_non_admins(client, session_factory) -> None:
    w = await _world(client, session_factory)
    b_tok = w["b"]["access_token"]
    # The partner route is PATCH-only (a GET is a 405 whatever the id).
    first = await client.patch(f"/api/v1/admin/partners/{uuid.uuid4()}",
                               headers=headers(b_tok), json={})
    second = await client.patch(f"/api/v1/admin/partners/{uuid.uuid4()}",
                                headers=headers(b_tok), json={})
    assert first.status_code == second.status_code == 403
    assert first.json() == second.json()

    real_user = await client.get(f"/api/v1/billing/admin/audit/{w['a']['user']['id']}",
                                 headers=headers(b_tok))
    fake_user = await client.get(f"/api/v1/billing/admin/audit/{uuid.uuid4()}",
                                 headers=headers(b_tok))
    assert real_user.status_code == fake_user.status_code == 403
    assert real_user.json() == fake_user.json()


# -------------------------------------------- oracle shapes & enumeration ----


async def test_existence_oracle_shape_equality(client, session_factory) -> None:
    """Existing-but-not-yours and does-not-exist must be indistinguishable:
    same status AND same body."""
    w = await _world(client, session_factory)
    c_tok = w["c"]["access_token"]

    pairs = [
        (f"/api/v1/marketplace/orders/{w['order1']}", f"/api/v1/marketplace/orders/{uuid.uuid4()}"),
        (f"{BASE}/{w['biz_a']['id']}/dashboard", f"{BASE}/{uuid.uuid4()}/dashboard"),
        (f"/api/v1/marketplace/listings/{w['listing_b']}", f"/api/v1/marketplace/listings/{uuid.uuid4()}"),
    ]
    for real_path, fake_path in pairs:
        real = await client.get(real_path, headers=headers(c_tok))
        fake = await client.get(fake_path, headers=headers(c_tok))
        assert real.status_code == fake.status_code == 404, (real_path, real.status_code)
        assert real.json() == fake.json(), (real_path, real.text, fake.text)


async def test_id_enumeration_sweep_finds_nothing(client, session_factory) -> None:
    w = await _world(client, session_factory)
    c_tok = w["c"]["access_token"]
    guesses = ["1", "2", "3", "42", "0", "00000000-0000-0000-0000-000000000001",
               str(uuid.uuid4()), str(uuid.uuid4()), "TF-IDOR", "latest"]
    for guess in guesses:
        resp = await client.get(f"/api/v1/marketplace/orders/{guess}", headers=headers(c_tok))
        assert resp.status_code == 404, f"order id {guess!r} -> {resp.status_code} {resp.text}"

    # Even the owner enumerating inside their own business finds nothing:
    # ids are scoped to the business, fabricated ones simply miss.
    a_tok = w["a"]["access_token"]
    for guess in ("1", "2", str(uuid.uuid4())):
        resp = await client.patch(f"{BASE}/{w['biz_a']['id']}/products/{guess}",
                                  headers=headers(a_tok), json={"name": "x"})
        assert resp.status_code == 404, f"product id {guess!r} -> {resp.status_code} {resp.text}"
