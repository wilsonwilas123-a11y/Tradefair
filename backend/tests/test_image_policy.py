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
    # fallback — the documented friction-not-proof path.
    assert uploads.require_fresh_camera_capture(_jpeg(), now.isoformat(), now=now)
    with pytest.raises(HTTPException):
        uploads.require_fresh_camera_capture(_jpeg(), "not-a-date", now=now)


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
