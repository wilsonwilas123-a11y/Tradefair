"""Conversations, product sharing, attachments, deal rooms and live delivery."""

import pytest

from app.core.config import get_settings
from app.modules.communication.hub import hub
from tests.test_marketplace import _go_public, _publish, _seller
from tests.trade_support import headers, register_verified

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


@pytest.fixture(autouse=True)
def _uploads(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "UPLOAD_DIR", str(tmp_path / "uploads"))


async def _setup(client):
    tok, biz, base, rice = await _seller(client, phone="08038001101")
    await _publish(client, tok, base, rice)
    await _go_public(client, tok, base)
    seller = (await client.get("/api/v1/marketplace/sellers")).json()["items"][0]
    listing = (await client.get("/api/v1/marketplace/listings")).json()["items"][0]
    buyer = await register_verified(client, phone="08038001102", email="cb@e.ng", full_name="Chat Buyer")
    return tok, base, seller, listing, buyer


class FakeSocket:
    def __init__(self):
        self.sent = []

    async def send_json(self, event):
        self.sent.append(event)


async def test_enquiry_flow_with_product_share_unread_and_live_push(client) -> None:
    tok, base, seller, listing, buyer = await _setup(client)
    bh, th = headers(buyer["access_token"]), headers(tok)
    conv = await client.post("/api/v1/chat/conversations", headers=bh, json={"seller_code": seller["seller_code"]})
    assert conv.status_code == 201, conv.text
    cid = conv.json()["id"]
    again = await client.post("/api/v1/chat/conversations", headers=bh, json={"seller_code": seller["seller_code"]})
    assert again.json()["id"] == cid                                  # one thread per buyer and shop

    owner_socket = FakeSocket()
    owner_id = (await client.get("/api/v1/auth/me", headers=th)).json()["id"]
    hub.add(owner_id, owner_socket)
    try:
        sent = await client.post(f"/api/v1/chat/conversations/{cid}/messages", headers=bh,
                                 json={"body": "Is the 50kg rice available?", "listing_id": listing["id"]})
        assert sent.status_code == 201, sent.text
        assert sent.json()["kind"] == "product" and sent.json()["listing"]["name"] == "Rice 50kg"
    finally:
        hub.remove(owner_id, owner_socket)
    assert owner_socket.sent and owner_socket.sent[0]["message"]["body"].startswith("Is the 50kg")

    inbox = (await client.get("/api/v1/chat/conversations", headers=th)).json()
    assert inbox[0]["side"] == "seller" and inbox[0]["unread"] == 1
    await client.post(f"/api/v1/chat/conversations/{cid}/read", headers=th)
    assert (await client.get("/api/v1/chat/conversations", headers=th)).json()[0]["unread"] == 0
    reply = await client.post(f"/api/v1/chat/conversations/{cid}/messages", headers=th, json={"body": "Yes, 20 bags."})
    assert reply.status_code == 201
    assert (await client.get("/api/v1/chat/conversations", headers=bh)).json()[0]["unread"] == 1
    thread = (await client.get(f"/api/v1/chat/conversations/{cid}/messages", headers=bh)).json()
    assert [m["body"] for m in thread][-1] == "Yes, 20 bags."
    assert [m["sender_side"] for m in thread] == ["buyer", "seller"]
    newer = await client.get(f"/api/v1/chat/conversations/{cid}/messages",
                             headers=bh, params={"after": thread[0]["created_at"]})
    assert len(newer.json()) == 1


async def test_strangers_cannot_read_or_post_and_own_shop_is_refused(client) -> None:
    tok, base, seller, listing, buyer = await _setup(client)
    cid = (await client.post("/api/v1/chat/conversations", headers=headers(buyer["access_token"]),
                             json={"seller_code": seller["seller_code"]})).json()["id"]
    nosy = headers((await register_verified(client, phone="08038001103", email="n@e.ng", full_name="Nosy"))["access_token"])
    assert (await client.get(f"/api/v1/chat/conversations/{cid}/messages", headers=nosy)).status_code == 404
    assert (await client.post(f"/api/v1/chat/conversations/{cid}/messages", headers=nosy, json={"body": "hi"})).status_code == 404
    assert (await client.get("/api/v1/chat/conversations", headers=nosy)).json() == []
    own = await client.post("/api/v1/chat/conversations", headers=headers(tok), json={"seller_code": seller["seller_code"]})
    assert own.status_code == 403
    assert (await client.post("/api/v1/chat/conversations", json={"seller_code": "TF-X"})).status_code == 401
    empty = await client.post(f"/api/v1/chat/conversations/{cid}/messages", headers=headers(buyer["access_token"]), json={})
    assert empty.status_code == 422


async def test_attachments_are_checked_and_only_participants_download(client) -> None:
    tok, base, seller, listing, buyer = await _setup(client)
    bh = headers(buyer["access_token"])
    cid = (await client.post("/api/v1/chat/conversations", headers=bh, json={"seller_code": seller["seller_code"]})).json()["id"]
    url = f"/api/v1/chat/conversations/{cid}/attachments"
    ok = await client.post(url, headers=bh, files={"file": ("../evil/proof.png", PNG, "image/png")})
    assert ok.status_code == 201 and ok.json()["filename"] == "proof.png"
    assert (await client.post(url, headers=bh, files={"file": ("a.exe", b"MZ" + b"0" * 10, "application/x-msdownload")})).status_code == 415
    voice = await client.post(url, headers=bh, files={"file": ("note.m4a", b"\x00\x00\x00\x18ftypM4A " + b"0" * 20, "audio/mp4")})
    assert voice.status_code == 201, voice.text
    assert (await client.post(url, headers=bh, files={"file": ("fake.m4a", b"not audio at all", "audio/mp4")})).status_code == 415
    assert (await client.post(url, headers=bh, files={"file": ("a.png", b"<script>alert(1)</script>", "image/png")})).status_code == 415
    assert (await client.post(url, headers=bh, files={"file": ("big.pdf", b"%PDF-" + b"0" * (5 * 1024 * 1024), "application/pdf")})).status_code == 413
    msg = await client.post(f"/api/v1/chat/conversations/{cid}/messages", headers=bh,
                            json={"body": "Payment proof", "attachment_id": ok.json()["id"]})
    assert msg.json()["kind"] == "file"
    note = await client.post(f"/api/v1/chat/conversations/{cid}/messages", headers=bh,
                             json={"attachment_id": voice.json()["id"]})
    assert note.json()["kind"] == "voice" and note.json()["attachment"]["content_type"] == "audio/mp4"
    heard = await client.get(f"/api/v1/chat/attachments/{voice.json()['id']}", headers=headers(tok))
    assert heard.status_code == 200 and heard.headers["content-type"] == "audio/mp4"
    got = await client.get(f"/api/v1/chat/attachments/{ok.json()['id']}", headers=headers(tok))
    assert got.status_code == 200 and got.content == PNG and got.headers["x-content-type-options"] == "nosniff"
    nosy = headers((await register_verified(client, phone="08038001104", email="n2@e.ng", full_name="Nosy Two"))["access_token"])
    assert (await client.get(f"/api/v1/chat/attachments/{ok.json()['id']}", headers=nosy)).status_code == 404
    # someone else's upload id cannot be attached to your message
    stolen = await client.post(f"/api/v1/chat/conversations/{cid}/messages", headers=headers(tok),
                               json={"attachment_id": ok.json()["id"]})
    assert stolen.status_code == 404


async def test_orders_open_a_deal_room_that_narrates_the_deal(client) -> None:
    tok, base, seller, listing, buyer = await _setup(client)
    bh, th = headers(buyer["access_token"]), headers(tok)
    order = (await client.post("/api/v1/marketplace/orders", headers=bh,
                               json={"lines": [{"listing_id": listing["id"], "quantity": 4}]})).json()
    await client.post(f"{base}/orders/{order['id']}/approve", headers=th, json={"note": "Ready Friday"})
    inbox = (await client.get("/api/v1/chat/conversations", headers=bh)).json()
    room = next(c for c in inbox if c["order_id"] == order["id"])
    texts = [m["body"] for m in (await client.get(f"/api/v1/chat/conversations/{room['id']}/messages", headers=bh)).json()]
    assert any("requested" in t for t in texts) and any("approved" in t and "Ready Friday" in t for t in texts)
    assert (await client.get(f"/api/v1/chat/conversations/{room['id']}/messages", headers=th)).status_code == 200


async def test_message_flood_is_throttled(client) -> None:
    tok, base, seller, listing, buyer = await _setup(client)
    bh = headers(buyer["access_token"])
    cid = (await client.post("/api/v1/chat/conversations", headers=bh, json={"seller_code": seller["seller_code"]})).json()["id"]
    codes = [(await client.post(f"/api/v1/chat/conversations/{cid}/messages", headers=bh, json={"body": "x"})).status_code
             for _ in range(32)]
    assert codes[:30] == [201] * 30 and codes[-1] == 429


async def test_websocket_handshake_and_live_push(client) -> None:
    """A real socket against a real server: bad auth is refused, good auth gets pushes."""
    import asyncio
    import json
    import socket

    import uvicorn
    import websockets

    tok, base, seller, listing, buyer = await _setup(client)
    bh, th = headers(buyer["access_token"]), headers(tok)
    cid = (await client.post("/api/v1/chat/conversations", headers=bh, json={"seller_code": seller["seller_code"]})).json()["id"]

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(client._transport.app, port=port, log_level="error"))
    task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.05)
    try:
        url = f"ws://127.0.0.1:{port}/api/v1/chat/ws"
        async with websockets.connect(url) as bad:
            await bad.send(json.dumps({"type": "auth", "token": "not-a-token"}))
            with pytest.raises(websockets.ConnectionClosed):
                await asyncio.wait_for(bad.recv(), 3)
        async with websockets.connect(url) as ws:
            await ws.send(json.dumps({"type": "auth", "token": buyer["access_token"]}))
            assert json.loads(await asyncio.wait_for(ws.recv(), 3))["type"] == "ready"
            await client.post(f"/api/v1/chat/conversations/{cid}/messages", headers=th, json={"body": "Hello from the shop"})
            pushed = json.loads(await asyncio.wait_for(ws.recv(), 3))
            assert pushed["type"] == "message" and pushed["message"]["body"] == "Hello from the shop"
    finally:
        server.should_exit = True
        await task
