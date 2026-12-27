"""The anti-scam image policy (docs/IMAGE_UPLOAD_POLICY.md).

Product photos: fresh camera JPEGs only, re-encoded EXIF-free before storage,
no external image links. Profile pictures: the one gallery upload allowed —
still re-encoded and served from our storage, never hotlinked.
"""

from datetime import datetime, timedelta, timezone
from io import BytesIO

import pytest
from fastapi import HTTPException
from PIL import Image
from pydantic import ValidationError

from app.core import uploads
from app.modules.marketplace.schemas import ListingUpsert
from tests.trade_support import headers, register_verified


def _jpeg(*, taken: datetime | None = None, size: tuple[int, int] = (32, 24)) -> bytes:
    buf = BytesIO()
    image = Image.new("RGB", size, (120, 60, 30))
    if taken is None:
        image.save(buf, "JPEG")
    else:
        stamp = taken.strftime("%Y:%m:%d %H:%M:%S")
        exif = Image.Exif()
        exif[306] = stamp
        exif[36867] = stamp
        exif[271] = "CamPhone"
        image.save(buf, "JPEG", exif=exif.tobytes())
    return buf.getvalue()


def _png() -> bytes:
    buf = BytesIO()
    Image.new("RGBA", (16, 16), (255, 0, 0, 128)).save(buf, "PNG")
    return buf.getvalue()


# ------------------------------------------------------------- unit: EXIF ----


def test_camera_capture_time_reads_the_file_exif():
    now = datetime.now(timezone.utc)
    assert uploads.camera_capture_time(_jpeg(taken=now)) is not None
    assert uploads.camera_capture_time(_jpeg()) is None


def test_require_fresh_camera_capture_windows():
    now = datetime.now(timezone.utc)
    assert uploads.require_fresh_camera_capture(_jpeg(taken=now - timedelta(days=6)), now=now)
    with pytest.raises(HTTPException) as stale:
        uploads.require_fresh_camera_capture(_jpeg(taken=now - timedelta(days=8)), now=now)
    assert stale.value.status_code == 422
    with pytest.raises(HTTPException) as future:
        uploads.require_fresh_camera_capture(_jpeg(taken=now + timedelta(days=2)), now=now)
    assert future.value.status_code == 422
    with pytest.raises(HTTPException) as missing:
        uploads.require_fresh_camera_capture(_jpeg(), now=now)
    assert missing.value.status_code == 422


def test_require_fresh_camera_capture_fallback_and_garbage():
    now = datetime.now(timezone.utc)
    # Picker re-encoded the file (no EXIF): the reported capture time is the
    # fallback — the documented friction-not-proof path. The fallback still
    # demands a real camera identity: a bare timestamp with no make/model is
    # exactly what gallery restampers/stamping tools send.
    assert uploads.require_fresh_camera_capture(
        _jpeg(), now.isoformat(), exif_make="CamPhone", exif_model="CamPhone 12", now=now)
    with pytest.raises(HTTPException) as no_identity:
        uploads.require_fresh_camera_capture(_jpeg(), now.isoformat(), now=now)
    assert no_identity.value.status_code == 422
    with pytest.raises(HTTPException) as virtual:
        uploads.require_fresh_camera_capture(
            _jpeg(), now.isoformat(), exif_make="Generic", exif_model="Virtual Camera", now=now)
    assert virtual.value.status_code == 422
    with pytest.raises(HTTPException):
        uploads.require_fresh_camera_capture(_jpeg(), "not-a-date", exif_make="CamPhone", now=now)


def test_clean_image_strips_exif_and_shrinks():
    now = datetime.now(timezone.utc)
    cleaned, content_type = uploads.clean_image(_jpeg(taken=now, size=(2100, 100)), "image/jpeg")
    assert content_type == "image/jpeg"
    with Image.open(BytesIO(cleaned)) as image:
        assert len(image.getexif()) == 0
        assert image.size == (2000, 96) or image.size[0] == 2000


def test_clean_image_rejects_polyglots_and_type_lies():
    with pytest.raises(HTTPException) as junk:
        uploads.clean_image(b"\xff\xd8\xff" + b"\x00" * 40, "image/jpeg")
    assert junk.value.status_code == 415
    with pytest.raises(HTTPException) as lie:
        uploads.clean_image(_png(), "image/jpeg")
    assert lie.value.status_code == 415


def test_listing_upsert_rejects_image_links():
    with pytest.raises(ValidationError):
        ListingUpsert(image_urls=["https://example.com/rice.jpg"])  # type: ignore[call-arg]
    assert "image_urls" not in ListingUpsert().model_dump()


# ------------------------------------------------------------ HTTP: avatar ----


async def test_avatar_upload_is_the_one_gallery_upload(client) -> None:
    auth = await register_verified(client, phone="08039990001", email="pic@e.ng", full_name="Pic User")
    tok = headers(auth["access_token"])
    # A PNG from the gallery is fine here — and is stored as a stripped JPEG.
    res = await client.post("/api/v1/auth/me/avatar", headers=tok,
                            files={"file": ("me.png", _png(), "image/png")})
    assert res.status_code == 200, res.text
    avatar_url = res.json()["avatar_url"]
    assert avatar_url.startswith("/api/v1/auth/avatars/")

    shown = await client.get(avatar_url)
    assert shown.status_code == 200 and shown.headers["content-type"] == "image/jpeg"
    with Image.open(BytesIO(shown.content)) as image:
        assert image.format == "JPEG" and len(image.getexif()) == 0

    # Replacing it mints a new key (cache-busting) and serves the new photo.
    again = await client.post("/api/v1/auth/me/avatar", headers=tok,
                              files={"file": ("me.jpg", _jpeg(), "image/jpeg")})
    assert again.status_code == 200, again.text
    assert again.json()["avatar_url"] != avatar_url
    assert (await client.get(avatar_url)).status_code == 404  # previous upload deleted


async def test_avatar_upload_validates_type_and_auth(client) -> None:
    auth = await register_verified(client, phone="08039990002", email="pic2@e.ng", full_name="Pic Two")
    tok = headers(auth["access_token"])
    assert (await client.post("/api/v1/auth/me/avatar", headers=tok,
                              files={"file": ("a.mp3", b"ID3" + b"0" * 9, "audio/mpeg")})).status_code == 415
    assert (await client.post("/api/v1/auth/me/avatar", headers=tok,
                              files={"file": ("a.png", b"<svg/>", "image/png")})).status_code == 415
    assert (await client.post("/api/v1/auth/me/avatar",
                              files={"file": ("a.png", _png(), "image/png")})).status_code == 401
    # Serving refuses anything that is not one of our random keys.
    assert (await client.get("/api/v1/auth/avatars/not-a-key")).status_code == 404
    assert (await client.get("/api/v1/auth/avatars/" + "a" * 48)).status_code == 404


# ------------------------------------------- copied-photo detection ----


def _gradient_jpeg(seed: int, *, size: tuple[int, int] = (64, 48), quality: int = 92,
                   software: str | None = None) -> bytes:
    """A textured photo-like JPEG with a fresh EXIF capture time."""
    w, h = size
    img = Image.new("RGB", (w, h))
    img.putdata([((x * 5 + seed * 37) % 256, (y * 7 + seed * 11) % 256,
                  ((x + y) * 3 + seed * 53) % 256)
                 for y in range(h) for x in range(w)])
    stamp = datetime.now(timezone.utc).strftime("%Y:%m:%d %H:%M:%S")
    exif = Image.Exif()
    exif[306] = stamp
    exif[36867] = stamp
    exif[271] = "CamPhone"
    exif[272] = "CamPhone 12"
    if software:
        exif[305] = software
    buf = BytesIO()
    img.save(buf, "JPEG", quality=quality, exif=exif.tobytes())
    return buf.getvalue()


def _restamped(data: bytes, *, quality: int = 55) -> bytes:
    """The forger's move: recompress the copy and stamp a fresh EXIF date."""
    with Image.open(BytesIO(data)) as opened:
        img = opened.convert("RGB")
    stamp = datetime.now(timezone.utc).strftime("%Y:%m:%d %H:%M:%S")
    exif = Image.Exif()
    exif[306] = stamp
    exif[36867] = stamp
    # The determined forger stamps a plausible camera identity too — which is
    # exactly why the perceptual fingerprint, not EXIF, carries this test.
    exif[271] = "CamPhone"
    exif[272] = "CamPhone 12"
    buf = BytesIO()
    img.save(buf, "JPEG", quality=quality, exif=exif.tobytes())
    return buf.getvalue()


def test_perceptual_hash_matches_copies_not_strangers():
    shot = _gradient_jpeg(1)
    yours = _gradient_jpeg(2)
    digest = uploads.perceptual_hash(shot)
    assert uploads.hash_distance(digest, uploads.perceptual_hash(_restamped(shot))) \
        <= uploads.DUPLICATE_HASH_THRESHOLD
    assert uploads.hash_distance(digest, uploads.perceptual_hash(yours)) \
        > uploads.DUPLICATE_HASH_THRESHOLD


def test_editor_stamp_is_detected():
    stamped = _gradient_jpeg(3, software="EXIFTool 13.20")
    assert uploads.software_tag(stamped) == "EXIFTool 13.20"
    with pytest.raises(HTTPException) as refused:
        uploads.reject_editor_stamped(stamped)
    assert refused.value.status_code == 422
    uploads.reject_editor_stamped(_gradient_jpeg(3))  # a camera file passes


async def _listed_seller(client, phone: str, email: str):
    from tests.trade_support import new_business, seed_product

    owner = await register_verified(client, phone=phone, email=email, full_name="Seller")
    tok = owner["access_token"]
    biz = await new_business(client, tok, f"Shop {phone[-4:]}")
    base = f"/api/v1/businesses/{biz['id']}"
    prod = await seed_product(client, tok, biz["id"], name="Widget", price=100000, cost=80000)
    res = await client.put(f"{base}/listings/{prod['id']}", headers=headers(tok),
                           json={"description": "A widget", "is_published": True})
    assert res.status_code == 200, res.text
    return tok, biz, base, prod


async def test_copied_photo_is_blocked_across_sellers(client) -> None:
    tok_a, biz_a, base_a, prod_a = await _listed_seller(client, "08038880001", "dup-a@e.ng")
    tok_b, _, base_b, prod_b = await _listed_seller(client, "08038880002", "dup-b@e.ng")
    shot, own = _gradient_jpeg(11), _gradient_jpeg(22)
    url_a = f"{base_a}/listings/{prod_a['id']}/photos"
    url_b = f"{base_b}/listings/{prod_b['id']}/photos"
    post = lambda url, tok, data: client.post(url, headers=headers(tok),  # noqa: E731
                                             files={"file": ("p.jpg", data, "image/jpeg")})

    assert (await post(url_a, tok_a, shot)).status_code == 201
    assert (await post(url_b, tok_b, shot)).status_code == 409            # exact copy
    assert (await post(url_b, tok_b, _restamped(shot))).status_code == 409  # recompressed + restamped
    assert (await post(url_b, tok_b, own)).status_code == 201             # B's own photo is fine

    # The same seller reusing their own shot on another of their listings: allowed.
    from tests.trade_support import seed_product
    prod_a2 = await seed_product(client, tok_a, biz_a["id"], name="Widget Mk2",
                                 price=100000, cost=80000)
    await client.put(f"{base_a}/listings/{prod_a2['id']}", headers=headers(tok_a),
                     json={"description": "Again", "is_published": True})
    assert (await post(f"{base_a}/listings/{prod_a2['id']}/photos", tok_a, shot)).status_code == 201


async def test_editor_stamped_photo_is_refused(client) -> None:
    tok, _, base, prod = await _listed_seller(client, "08038880003", "dup-c@e.ng")
    res = await client.post(f"{base}/listings/{prod['id']}/photos", headers=headers(tok),
                            files={"file": ("p.jpg", _gradient_jpeg(33, software="Adobe Photoshop 26"),
                                            "image/jpeg")})
    assert res.status_code == 422, res.text


# ------------------------------------------------- the lock on uploads ----


async def test_uploads_must_carry_the_signature_lock(client, monkeypatch) -> None:
    """Every request — uploads included — must carry the lock when required."""
    import time
    import uuid

    from app.core.config import get_settings
    from app.core.request_signing import MULTIPART_BODY_MARKER, compute_signature

    auth = await register_verified(client, phone="08038880004", email="lock@e.ng", full_name="Locked")
    path = "/api/v1/auth/me/avatar"
    monkeypatch.setattr(get_settings(), "REQUEST_SIGNING_REQUIRED", True)

    def signed(**overrides):
        ts = overrides.get("timestamp", int(time.time()))
        nonce = overrides.get("nonce", uuid.uuid4().hex)
        sig = overrides.get("signature", compute_signature(
            auth["signing_key"], "POST", path, ts, nonce, MULTIPART_BODY_MARKER))
        return {"Authorization": f"Bearer {auth['access_token']}",
                "X-TF-Timestamp": str(ts), "X-TF-Nonce": nonce, "X-TF-Signature": sig}

    unsigned = await client.post(path, headers=headers(auth["access_token"]),
                                 files={"file": ("a.png", _png(), "image/png")})
    assert unsigned.status_code == 401, unsigned.text
    assert unsigned.json()["code"] == "request_signature_invalid"

    forged = await client.post(path, headers=signed(signature="00" * 32),
                               files={"file": ("a.png", _png(), "image/png")})
    assert forged.status_code == 401, forged.text

    locked = await client.post(path, headers=signed(),
                               files={"file": ("a.png", _png(), "image/png")})
    assert locked.status_code == 200, locked.text
