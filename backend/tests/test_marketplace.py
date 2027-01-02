"""Discovery, wholesale pricing and the order desk."""

from datetime import datetime, timedelta, timezone
from io import BytesIO

from PIL import Image

from tests.trade_support import headers, new_business, receive, register_verified, seed_product


def camera_jpeg(*, days_ago: int = 0, color: tuple[int, int, int] = (120, 60, 30)) -> bytes:
    """A JPEG as a phone camera writes it: pixels plus an EXIF capture time."""
    taken = datetime.now(timezone.utc) - timedelta(days=days_ago)
    stamp = taken.strftime("%Y:%m:%d %H:%M:%S")
    exif = Image.Exif()
    exif[306] = stamp
    exif[36867] = stamp
    exif[271] = "CamPhone"
    buf = BytesIO()
    Image.new("RGB", (32, 24), color).save(buf, "JPEG", exif=exif.tobytes())
    return buf.getvalue()


async def _seller(client, phone="08037001101"):
    owner = await register_verified(client, phone=phone, email=f"{phone}@e.ng", full_name="Seller One")
    tok = owner["access_token"]
    biz = await new_business(client, tok, "Mama Put Wholesale")
    base = f"/api/v1/businesses/{biz['id']}"
    rice = await seed_product(client, tok, biz["id"], name="Rice 50kg", price=5000000, cost=4000000,
                              category="Grains")
    await receive(client, tok, biz["id"], [{"product_id": rice["id"], "quantity": 20, "unit_price_minor": 4000000}])
    return tok, biz, base, rice


async def _publish(client, tok, base, rice, **extra):
    body = {"description": "Long grain parboiled", "min_order_quantity": 2,
            "price_tiers": [{"min_quantity": 10, "unit_price_minor": 4500000}], **extra}
    res = await client.put(f"{base}/listings/{rice['id']}", headers=headers(tok), json=body)
    assert res.status_code == 200, res.text
    return res.json()


async def _go_public(client, tok, base):
    res = await client.patch(f"{base}/storefront", headers=headers(tok), json={"is_discoverable": True})
    assert res.status_code == 200, res.text


async def test_listing_is_hidden_until_shop_and_listing_are_public(client) -> None:
    tok, biz, base, rice = await _seller(client)
    await _publish(client, tok, base, rice)
    assert (await client.get("/api/v1/marketplace/listings")).json()["total"] == 0  # shop not discoverable
    await _go_public(client, tok, base)
    res = (await client.get("/api/v1/marketplace/listings")).json()
    item = res["items"][0]
    assert res["total"] == 1 and item["name"] == "Rice 50kg" and item["in_stock"] is True
    assert "cost_price_minor" not in item and "on_hand" not in item
    assert item["wholesale_tiers"] == [{"min_quantity": 10.0, "unit_price_minor": 4500000}]
    assert (await client.get(f"/api/v1/marketplace/listings/{item['id']}")).status_code == 200
    await client.delete(f"{base}/listings/{rice['id']}", headers=headers(tok))
    assert (await client.get("/api/v1/marketplace/listings")).json()["total"] == 0


async def test_search_filters_sort_and_discovery(client) -> None:
    tok, biz, base, rice = await _seller(client)
    beans = await seed_product(client, tok, biz["id"], name="Brown beans", price=3000000, cost=2000000,
                               category="Grains")
    for p in (rice, beans):
        await _publish(client, tok, base, p, **({"price_tiers": []} if p is beans else {}))
    await _go_public(client, tok, base)
    get = lambda qs: client.get(f"/api/v1/marketplace/listings{qs}")  # noqa: E731
    assert (await get("?q=beans")).json()["total"] == 1
    assert (await get("?q=100%25")).json()["total"] == 0            # wildcard is literal
    assert (await get("?wholesale=true")).json()["items"][0]["name"] == "Rice 50kg"
    assert (await get("?max_price=3500000")).json()["items"][0]["name"] == "Brown beans"
    assert (await get("?category=grains&sort=price_asc")).json()["items"][0]["name"] == "Brown beans"
    assert (await get("?in_stock=true")).json()["total"] == 1       # beans never received
    assert (await get("?limit=1&offset=1")).json()["items"].__len__() == 1
    assert (await get("?q=Mama")).json()["total"] == 2               # seller name matches
    assert (await get("?q=Mama&product_only=true")).json()["total"] == 0
    assert (await get("?q=beans&product_only=true")).json()["total"] == 1
    assert (await client.get("/api/v1/marketplace/categories")).json() == [{"category": "grains", "listings": 2}]
    sellers = (await client.get("/api/v1/marketplace/sellers?q=wholesale")).json()
    assert sellers["items"][0]["name"] == "Mama Put Wholesale" and sellers["items"][0]["listings"] == 2
    detail = await client.get(f"/api/v1/marketplace/sellers/{sellers['items'][0]['seller_code']}")
    assert detail.status_code == 200 and "email" not in detail.json()
    assert detail.json()["categories"] == [{"category": "grains", "listings": 2}]


async def test_order_lifecycle_creates_the_invoice_and_takes_stock(client) -> None:
    tok, biz, base, rice = await _seller(client)
    await _publish(client, tok, base, rice)
    await _go_public(client, tok, base)
    listing_id = (await client.get("/api/v1/marketplace/listings")).json()["items"][0]["id"]
    buyer = await register_verified(client, phone="08037001102", email="b@e.ng", full_name="Buyer Bola")
    bh = headers(buyer["access_token"])

    small = await client.post("/api/v1/marketplace/orders", headers=bh,
                              json={"lines": [{"listing_id": listing_id, "quantity": 1}]})
    assert small.status_code == 422 and "minimum" in small.json()["detail"]
    big = await client.post("/api/v1/marketplace/orders", headers=bh,
                            json={"lines": [{"listing_id": listing_id, "quantity": 50}]})
    assert big.status_code == 409 and "in stock" in big.json()["detail"]

    body = {"lines": [{"listing_id": listing_id, "quantity": 10}], "note": "Deliver Monday",
            "client_reference": "ord-1"}
    placed = await client.post("/api/v1/marketplace/orders", headers=bh, json=body)
    assert placed.status_code == 201, placed.text
    order = placed.json()
    assert order["status"] == "requested" and order["total_minor"] == 45000000  # wholesale tier
    assert (await client.post("/api/v1/marketplace/orders", headers=bh, json=body)).status_code == 409

    th = headers(tok)
    queue = (await client.get(f"{base}/orders?status=requested", headers=th)).json()
    assert queue["total"] == 1 and queue["items"][0]["buyer"]["name"] == "Buyer Bola"
    other = await register_verified(client, phone="08037001103", email="c@e.ng", full_name="Nosy")
    assert (await client.get(f"/api/v1/marketplace/orders/{order['id']}", headers=headers(other["access_token"]))).status_code == 404
    assert (await client.get(f"{base}/orders", headers=headers(other["access_token"]))).status_code == 404

    approved = await client.post(f"{base}/orders/{order['id']}/approve", headers=th, json={"note": "Ok"})
    assert approved.status_code == 200, approved.text
    stock = (await client.get(f"{base}/reports/stock", headers=th)).json()
    assert stock["products"][0]["on_hand"] == 20                       # a promise, not yet a sale
    assert (await client.get(f"{base}/debts", headers=th)).json()["receivables_total_minor"] == 0
    inv = (await client.get(f"/api/v1/marketplace/orders/{order['id']}/invoice", headers=bh)).json()
    assert inv["is_final"] and inv["invoice_number"] == order["order_number"] and inv["total_minor"] == 45000000

    assert (await client.post(f"/api/v1/marketplace/orders/{order['id']}/received", headers=bh)).status_code == 409
    assert (await client.post(f"{base}/orders/{order['id']}/ship", headers=th, json={})).status_code == 200
    ack = await client.post(f"/api/v1/marketplace/orders/{order['id']}/received", headers=bh)
    assert ack.json()["status"] == "shipped"                           # buyer's word, seller finalises
    assert ack.json()["history"][-1]["note"] == "Buyer confirmed receipt"

    done = await client.post(f"{base}/orders/{order['id']}/complete", headers=th, json={})
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "completed"
    stock = (await client.get(f"{base}/reports/stock", headers=th)).json()
    assert stock["products"][0]["on_hand"] == 10                       # now the stock moves
    assert (await client.get(f"{base}/debts", headers=th)).json()["receivables_total_minor"] == 45000000
    sales = (await client.get(f"{base}/sales", headers=th)).json()
    assert len(sales) == 1 and sales[0]["total_minor"] == 45000000
    inv = (await client.get(f"/api/v1/marketplace/orders/{order['id']}/invoice", headers=bh)).json()
    assert inv["invoice_number"].startswith("TF-")                     # the ledger's invoice number
    assert (await client.post(f"{base}/orders/{order['id']}/complete", headers=th, json={})).status_code == 409
    assert (await client.post(f"{base}/orders/{order['id']}/approve", headers=th, json={})).status_code == 409
    mine = (await client.get("/api/v1/marketplace/orders?status=completed", headers=bh)).json()
    assert mine["total"] == 1
    statuses = [h["status"] for h in mine["items"][0]["history"]]
    assert statuses == ["requested", "approved", "shipped", "shipped", "completed"]


async def test_completing_with_payment_records_it_and_short_stock_blocks_completion(client) -> None:
    tok, biz, base, rice = await _seller(client)
    await _publish(client, tok, base, rice)
    await _go_public(client, tok, base)
    lid = (await client.get("/api/v1/marketplace/listings")).json()["items"][0]["id"]
    buyer = await register_verified(client, phone="08037001106", email="f@e.ng", full_name="Pay Buyer")
    bh, th = headers(buyer["access_token"]), headers(tok)
    order = (await client.post("/api/v1/marketplace/orders", headers=bh,
                               json={"lines": [{"listing_id": lid, "quantity": 10}]})).json()
    await client.post(f"{base}/orders/{order['id']}/approve", headers=th, json={})
    # the shop sells most of the rice elsewhere before the order is finished
    await client.post(f"{base}/sales", headers=th, json={
        "lines": [{"product_id": rice["id"], "quantity": 15}], "payments": [{"amount_minor": 75000000}]})
    blocked = await client.post(f"{base}/orders/{order['id']}/complete", headers=th, json={"paid_method": "transfer"})
    assert blocked.status_code == 409
    assert (await client.get(f"{base}/orders/{order['id']}", headers=th)).json()["status"] == "approved"
    await receive(client, tok, biz["id"], [{"product_id": rice["id"], "quantity": 10, "unit_price_minor": 4000000}])
    done = await client.post(f"{base}/orders/{order['id']}/complete", headers=th, json={"paid_method": "transfer"})
    assert done.status_code == 200, done.text
    assert (await client.get(f"{base}/debts", headers=th)).json()["receivables_total_minor"] == 0   # paid in full


async def test_approval_refuses_what_the_shelf_cannot_cover(client) -> None:
    tok, biz, base, rice = await _seller(client)
    await _publish(client, tok, base, rice)
    await _go_public(client, tok, base)
    lid = (await client.get("/api/v1/marketplace/listings")).json()["items"][0]["id"]
    buyer = await register_verified(client, phone="08037001107", email="g@e.ng", full_name="Early Buyer")
    order = (await client.post("/api/v1/marketplace/orders", headers=headers(buyer["access_token"]),
                               json={"lines": [{"listing_id": lid, "quantity": 15}]})).json()
    await client.post(f"{base}/sales", headers=headers(tok), json={
        "lines": [{"product_id": rice["id"], "quantity": 10}], "payments": [{"amount_minor": 50000000}]})
    res = await client.post(f"{base}/orders/{order['id']}/approve", headers=headers(tok), json={})
    assert res.status_code == 409 and "Not enough" in res.json()["detail"]


async def test_photos_upload_validate_and_follow_visibility(client) -> None:
    # Anti-scam image policy (docs/IMAGE_UPLOAD_POLICY.md): product photos are
    # fresh camera JPEGs only — re-encoded with EXIF stripped before storage.
    tok, biz, base, rice = await _seller(client)
    fresh = camera_jpeg()
    assert (await client.post(f"{base}/listings/{rice['id']}/photos", headers=headers(tok),
                              files={"file": ("a.jpg", fresh, "image/jpeg")})).status_code == 404   # not published yet
    await _publish(client, tok, base, rice)
    url = f"{base}/listings/{rice['id']}/photos"
    ok = await client.post(url, headers=headers(tok), files={"file": ("rice.jpg", fresh, "image/jpeg")})
    assert ok.status_code == 201, ok.text
    # A PNG (screenshot/download shape) is not a camera photo here.
    png_buf = BytesIO()
    Image.new("RGB", (8, 8), (1, 2, 3)).save(png_buf, "PNG")
    assert (await client.post(url, headers=headers(tok),
                              files={"file": ("a.png", png_buf.getvalue(), "image/png")})).status_code == 415
    assert (await client.post(url, headers=headers(tok), files={"file": ("a.mp3", b"ID3" + b"0" * 9, "audio/mpeg")})).status_code == 415
    # JPEG magic over junk: passes the byte check, dies at decode — even with a
    # fresh capture time claimed alongside.
    now_iso = datetime.now(timezone.utc).isoformat()
    fake = await client.post(url, headers=headers(tok),
                             data={"captured_at": now_iso, "exif_make": "CamPhone", "exif_model": "CamPhone 12"},
                             files={"file": ("a.jpg", b"\xff\xd8\xff" + b"\x00" * 40, "image/jpeg")})
    assert fake.status_code == 415, fake.text
    # No capture time anywhere (a gallery pick the picker re-encoded): refused.
    plain_buf = BytesIO()
    Image.new("RGB", (8, 8), (9, 9, 9)).save(plain_buf, "JPEG")
    assert (await client.post(url, headers=headers(tok),
                              files={"file": ("a.jpg", plain_buf.getvalue(), "image/jpeg")})).status_code == 422
    # An old gallery photo: EXIF present but stale.
    assert (await client.post(url, headers=headers(tok),
                              files={"file": ("a.jpg", camera_jpeg(days_ago=30), "image/jpeg")})).status_code == 422
    assert (await client.get(ok.json()["url"])).status_code == 404   # shop not public yet
    await _go_public(client, tok, base)
    shown = await client.get(ok.json()["url"])
    assert shown.status_code == 200 and shown.headers["x-content-type-options"] == "nosniff"
    assert shown.content != fresh and shown.content.startswith(b"\xff\xd8\xff")  # re-encoded, not the upload
    with Image.open(BytesIO(shown.content)) as served:
        assert served.format == "JPEG" and len(served.getexif()) == 0  # no EXIF/GPS reaches buyers
    item = (await client.get("/api/v1/marketplace/listings")).json()["items"][0]
    assert item["photos"][0]["url"] == ok.json()["url"]
    assert "images" not in item  # external image links no longer exist on a listing
    for i in range(5):
        res = await client.post(url, headers=headers(tok),
                                files={"file": ("r.jpg", camera_jpeg(color=(i * 40, 10, 10)), "image/jpeg")})
        assert res.status_code == 201, res.text
    assert (await client.post(url, headers=headers(tok),
                              files={"file": ("r.jpg", camera_jpeg(), "image/jpeg")})).status_code == 409
    other = await register_verified(client, phone="08037001108", email="h@e.ng", full_name="Intruder")
    assert (await client.delete(f"{url}/{ok.json()['id']}", headers=headers(other["access_token"]))).status_code in (403, 404)
    assert (await client.delete(f"{url}/{ok.json()['id']}", headers=headers(tok))).status_code == 204
    assert (await client.get(ok.json()["url"])).status_code == 404


async def test_reject_cancel_and_seller_cancel_after_approval_leave_the_books_untouched(client) -> None:
    tok, biz, base, rice = await _seller(client)
    await _publish(client, tok, base, rice)
    await _go_public(client, tok, base)
    lid = (await client.get("/api/v1/marketplace/listings")).json()["items"][0]["id"]
    buyer = await register_verified(client, phone="08037001104", email="d@e.ng", full_name="Buyer Dee")
    bh, th = headers(buyer["access_token"]), headers(tok)
    line = {"lines": [{"listing_id": lid, "quantity": 5}]}

    a = (await client.post("/api/v1/marketplace/orders", headers=bh, json=line)).json()
    cancelled = await client.post(f"/api/v1/marketplace/orders/{a['id']}/cancel", headers=bh, json={})
    assert cancelled.json()["status"] == "cancelled"

    b = (await client.post("/api/v1/marketplace/orders", headers=bh, json=line)).json()
    assert (await client.post(f"{base}/orders/{b['id']}/reject", headers=th, json={})).status_code == 422
    rejected = await client.post(f"{base}/orders/{b['id']}/reject", headers=th, json={"note": "Out of season"})
    assert rejected.json()["status"] == "rejected" and rejected.json()["seller_note"] == "Out of season"

    c = (await client.post("/api/v1/marketplace/orders", headers=bh, json=line)).json()
    await client.post(f"{base}/orders/{c['id']}/approve", headers=th, json={})
    assert (await client.post(f"/api/v1/marketplace/orders/{c['id']}/cancel", headers=bh, json={})).status_code == 409
    back = await client.post(f"{base}/orders/{c['id']}/cancel", headers=th, json={"note": "No driver available"})
    assert back.json()["status"] == "cancelled"
    assert (await client.get(f"{base}/reports/stock", headers=th)).json()["products"][0]["on_hand"] == 20
    assert (await client.get(f"{base}/sales", headers=th)).json() == []            # nothing was ever sold


async def test_you_cannot_order_from_your_own_shop_or_a_hidden_one(client) -> None:
    tok, biz, base, rice = await _seller(client)
    await _publish(client, tok, base, rice)
    await _go_public(client, tok, base)
    lid = (await client.get("/api/v1/marketplace/listings")).json()["items"][0]["id"]
    own = await client.post("/api/v1/marketplace/orders", headers=headers(tok),
                            json={"lines": [{"listing_id": lid, "quantity": 2}]})
    assert own.status_code == 403
    await client.patch(f"{base}/storefront", headers=headers(tok), json={"is_discoverable": False})
    buyer = await register_verified(client, phone="08037001105", email="e@e.ng", full_name="Late Buyer")
    late = await client.post("/api/v1/marketplace/orders", headers=headers(buyer["access_token"]),
                             json={"lines": [{"listing_id": lid, "quantity": 2}]})
    assert late.status_code == 404
    assert (await client.post("/api/v1/marketplace/orders", json={"lines": []})).status_code == 401


async def test_buyers_follow_a_shop_and_the_count_follows(client) -> None:
    tok, biz, base, rice = await _seller(client, phone="08037001120")
    await _publish(client, tok, base, rice)
    await _go_public(client, tok, base)
    code = biz["seller_code"]
    fan = await register_verified(client, phone="08037001121", email="fan@e.ng", full_name="Fan One")
    other = await register_verified(client, phone="08037001122", email="other@e.ng", full_name="Fan Two")
    ftok, otok = fan["access_token"], other["access_token"]
    url = f"/api/v1/marketplace/sellers/{code}/follow"

    assert (await client.get(url, headers=headers(ftok))).json() == {"is_followed": False, "followers_count": 0}
    first = await client.put(url, headers=headers(ftok))
    assert first.status_code == 200 and first.json() == {"is_followed": True, "followers_count": 1}
    again = await client.put(url, headers=headers(ftok))  # double tap: still one follow
    assert again.json() == {"is_followed": True, "followers_count": 1}
    await client.put(url, headers=headers(otok))
    detail = (await client.get(f"/api/v1/marketplace/sellers/{code}")).json()
    assert detail["followers_count"] == 2 and "is_followed" not in detail  # public view has no viewer state

    gone = await client.delete(url, headers=headers(ftok))
    assert gone.json() == {"is_followed": False, "followers_count": 1}
    assert (await client.delete(url, headers=headers(ftok))).json()["followers_count"] == 1  # idempotent

    assert (await client.put(url)).status_code == 401
    missing = await client.put("/api/v1/marketplace/sellers/NOPE99/follow", headers=headers(ftok))
    assert missing.status_code == 404

    await client.patch(f"{base}/storefront", headers=headers(tok), json={"is_discoverable": False})
    hidden = await client.put(url, headers=headers(ftok))
    assert hidden.status_code == 404  # a hidden shop cannot gain followers
