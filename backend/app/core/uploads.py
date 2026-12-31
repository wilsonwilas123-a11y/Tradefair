"""Stored uploads (chat files, listing photos): type checks by content, and disk storage.

Images are never stored as received: `clean_image` decodes and re-encodes them
so EXIF/GPS metadata dies before anything is served (docs/IMAGE_UPLOAD_POLICY.md).
Product photos additionally must prove they were freshly taken with a camera
(`require_fresh_camera_capture`) — the server cannot see which app picked the
file, so freshness of the camera timestamp is the enforceable part.
"""

import re
import secrets
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import get_settings

MAX_UPLOAD = 5 * 1024 * 1024
IMAGE_TYPES = ("image/jpeg", "image/png", "image/webp")
AUDIO_TYPES = ("audio/mp4", "audio/mpeg", "audio/ogg", "audio/webm", "audio/aac")
CHAT_TYPES = IMAGE_TYPES + AUDIO_TYPES + ("application/pdf",)

# Longest edge of a stored photo, in pixels. Phone originals (12 MP+) are far
# more than a listing grid needs, and shrinking them keeps storage and the
# buyer's data bill sane.
MAX_IMAGE_DIMENSION = 2000
# A product photo must have been taken within this window. Device clocks and
# EXIF's naive local times can be off by hours; seven days absorbs that while
# still rejecting the months-old gallery shots and downloads scammers reuse.
FRESH_PHOTO_WINDOW = timedelta(days=7)
FUTURE_PHOTO_TOLERANCE = timedelta(days=1)

_EXIF_TIME_TAGS = (36867, 36868, 306)  # DateTimeOriginal, DateTimeDigitized, DateTime


def _matches(content_type: str, data: bytes) -> bool:
    """The declared type must agree with the file's first bytes; a browser's word is not proof."""
    if content_type == "image/jpeg":
        return data.startswith(b"\xff\xd8\xff")
    if content_type == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if content_type == "image/webp":
        return data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    if content_type == "application/pdf":
        return data.startswith(b"%PDF-")
    if content_type in ("audio/mp4", "audio/aac"):  # m4a/mp4 container, or raw ADTS AAC
        return data[4:8] == b"ftyp" or data[:2] in (b"\xff\xf1", b"\xff\xf9")
    if content_type == "audio/mpeg":
        return data.startswith(b"ID3") or data[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")
    if content_type == "audio/ogg":
        return data.startswith(b"OggS")
    if content_type == "audio/webm":
        return data.startswith(b"\x1a\x45\xdf\xa3")
    return False


def validate(content_type: str, data: bytes, allowed: tuple[str, ...]) -> None:
    if content_type not in allowed:
        raise HTTPException(415, "That file type is not allowed here.")
    if not data or len(data) > MAX_UPLOAD:
        raise HTTPException(413, "Files must be between 1 byte and 5 MB.")
    if not _matches(content_type, data):
        raise HTTPException(415, "That file's contents do not match its type.")


_SAFE_KEY_RE = re.compile(r"^[a-f0-9]{16,128}$")


def _safe_upload_path(key: str) -> Path | None:
    if not isinstance(key, str) or not _SAFE_KEY_RE.fullmatch(key):
        return None
    root = Path(get_settings().UPLOAD_DIR).resolve()
    target = (root / key).resolve()
    if not target.is_relative_to(root) or target == root:
        return None
    return target


def store(data: bytes) -> str:
    key = secrets.token_hex(24)
    root = Path(get_settings().UPLOAD_DIR)
    root.mkdir(parents=True, exist_ok=True)
    (root / key).write_bytes(data)
    return key


def load(key: str) -> bytes | None:
    path = _safe_upload_path(key)
    return path.read_bytes() if path is not None and path.is_file() else None


def delete(key: str) -> None:
    path = _safe_upload_path(key)
    if path is None:
        return
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass  # a leftover file is harmless once its row is gone


def _parse_exif_datetime(value: object) -> datetime | None:
    """EXIF timestamps are naive local strings like '2026:12:24 10:11:12'."""
    if isinstance(value, bytes):
        value = value.decode("utf-8", "ignore")
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.strptime(value.strip(), "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None
    return parsed.replace(tzinfo=timezone.utc)


def _parse_iso_datetime(value: str) -> datetime | None:
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


def camera_capture_time(data: bytes) -> datetime | None:
    """When the camera says the photo was taken, from the file's own EXIF."""
    try:
        with Image.open(BytesIO(data)) as image:
            exif = image.getexif()
            if not exif:
                return None
            candidates = [exif.get(tag) for tag in _EXIF_TIME_TAGS]
            try:
                # DateTimeOriginal normally lives in the ExIF IFD, not IFD0.
                candidates += [exif.get_ifd(0x8769).get(tag) for tag in _EXIF_TIME_TAGS]
            except Exception:  # noqa: BLE001 - a malformed IFD must not 500 the upload
                pass
            for value in candidates:
                parsed = _parse_exif_datetime(value)
                if parsed is not None:
                    return parsed
    except (UnidentifiedImageError, OSError, ValueError):
        return None
    return None


def _exif_tag(data: bytes, tag: int) -> str | None:
    try:
        with Image.open(BytesIO(data)) as image:
            exif = image.getexif()
            value = exif.get(tag) if exif else None
    except (UnidentifiedImageError, OSError, ValueError):
        return None
    if isinstance(value, bytes):
        value = value.decode("utf-8", "ignore")
    text = str(value).strip() if value is not None else ""
    return text or None


def device_model(data: bytes) -> str | None:
    """'<Make> <Model>' from the file's EXIF — the camera that took it, when
    the file is willing to say. Recorded on every stored photo so a seller's
    photoshoot history is auditable (and inconsistent devices stand out)."""
    make, model = _exif_tag(data, 271), _exif_tag(data, 272)
    combined = " ".join(part for part in (make, model) if part)
    return combined or None


_PLACEHOLDER_CAMERAS = ("", "unknown", "virtual", "generic", "emulator", "camera", "obs")


def _placeholder_camera(make: str | None, model: str | None) -> bool:
    """Virtual cameras, emulators and EXIF-wiping tools share a tell: no real
    camera identity. A genuine phone camera names its make and/or model
    (some OEMs leave one of the two blank), so refusal needs either a
    positive virtual tell or *no* real name at all."""
    make_l = (make or "").strip().lower()
    model_l = (model or "").strip().lower()
    virtual_marks = ("emulator", "virtual", "sdk built", "vbox", "qemu")
    if any(mark in model_l or mark in make_l for mark in virtual_marks):
        return True
    real_make = make_l not in _PLACEHOLDER_CAMERAS
    real_model = model_l not in _PLACEHOLDER_CAMERAS
    return not (real_make or real_model)


def require_fresh_camera_capture(data: bytes, captured_at: str | None = None, *,
                                 exif_make: str | None = None, exif_model: str | None = None,
                                 now: datetime | None = None) -> datetime:
    """Prove a product photo was freshly taken, not picked from a gallery.

    The file's own EXIF timestamp is authoritative when present. Some phone
    pickers re-encode the file and drop its EXIF, so the app may also send the
    capture time it read from the camera result (`captured_at`, plus the
    camera make/model it reported) as a fallback. Either way a real camera
    identity is required: a missing or placeholder make/model (virtual
    cameras, emulators, EXIF-stamping tools that leave blanks) is refused.
    That fallback is forgeable by a determined client — as is EXIF itself
    with the right tool — so this is friction against casual gallery/
    screenshot/download reuse, not cryptographic proof. The copied-photo
    fingerprint is the barrier forgery cannot restamp away.
    See docs/IMAGE_UPLOAD_POLICY.md.
    """
    moment = camera_capture_time(data)
    if moment is not None:
        if _placeholder_camera(_exif_tag(data, 271), _exif_tag(data, 272)):
            raise HTTPException(
                422,
                "This photo does not look like it came from a camera. "
                "Take a fresh photo with the camera in the app.",
            )
    elif captured_at:
        moment = _parse_iso_datetime(captured_at) or _parse_exif_datetime(captured_at)
        if moment is not None and _placeholder_camera(exif_make, exif_model):
            raise HTTPException(
                422,
                "This photo does not look like it came from a camera. "
                "Take a fresh photo with the camera in the app.",
            )
    if moment is None:
        raise HTTPException(
            422,
            "Take the photo with the camera in the app. Gallery photos and "
            "screenshots cannot be listed — this stops copied product pictures.",
        )
    current = now or datetime.now(timezone.utc)
    if moment > current + FUTURE_PHOTO_TOLERANCE:
        raise HTTPException(422, "That photo's camera time is in the future. Take a fresh photo with the camera.")
    if current - moment > FRESH_PHOTO_WINDOW:
        raise HTTPException(422, "That photo is more than 7 days old. Take a fresh one with the camera.")
    return moment


def _flatten(image: Image.Image) -> Image.Image:
    """An RGB image for JPEG output; transparency goes onto white, not black."""
    if image.mode == "RGB":
        return image
    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.split()[3])
        return background
    return image.convert("RGB")


def clean_image(data: bytes, content_type: str, *, max_dimension: int = MAX_IMAGE_DIMENSION,
                to_jpeg: bool = False) -> tuple[bytes, str]:
    """Decode and re-encode an image so nothing but pixels survives.

    EXIF (GPS, device serials, timestamps), ICC profiles and any trailing junk
    die in the re-encode; orientation is applied to the pixels first so photos
    do not come out sideways. The decoded format must agree with the declared
    type — a polyglot that merely starts with JPEG magic bytes fails here even
    though `validate` let it through.
    """
    declared = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}.get(content_type)
    if declared is None:
        raise HTTPException(415, "That file type is not allowed here.")
    try:
        with Image.open(BytesIO(data)) as opened:
            opened.load()
            if opened.format != declared:
                raise HTTPException(415, "That file's contents do not match its type.")
            image = ImageOps.exif_transpose(opened)
            image.thumbnail((max_dimension, max_dimension))
            out = BytesIO()
            if to_jpeg or declared == "JPEG":
                _flatten(image).save(out, "JPEG", quality=88, optimize=True)
                return out.getvalue(), "image/jpeg"
            if declared == "PNG":
                image.save(out, "PNG", optimize=True)
            else:
                image.save(out, "WEBP", quality=88)
            return out.getvalue(), content_type
    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise HTTPException(415, "That file is not a readable image.") from exc


# --- copied-photo detection ---------------------------------------------------
# EXIF timestamps can be restamped by a determined forger, so freshness alone
# is not the barrier. These two checks are: editor stamps give away photos
# re-saved on a computer, and a perceptual hash catches the copied photo
# itself — recompressed, resized or lightly cropped versions of a shot that
# is already another seller's listing photo hash near-identically and are
# refused before storage. (A unique photo copied from the wider internet and
# restamped still needs device attestation to catch — Play Integrity/App
# Attest, tracked in docs/IMAGE_UPLOAD_POLICY.md.)

DUPLICATE_HASH_THRESHOLD = 6  # max Hamming distance (of 64) counted as "the same photo"
_EDITOR_SOFTWARE = ("exiftool", "photoshop", "gimp", "paint.net", "affinity")


def software_tag(data: bytes) -> str | None:
    """The EXIF Software tag (305): what last wrote this file, when it says."""
    try:
        with Image.open(BytesIO(data)) as image:
            exif = image.getexif()
            value = exif.get(305) if exif else None
    except (UnidentifiedImageError, OSError, ValueError):
        return None
    if isinstance(value, bytes):
        value = value.decode("utf-8", "ignore")
    return str(value) if value else None


def reject_editor_stamped(data: bytes) -> None:
    """Refuse photos whose EXIF proudly names a desktop editor.

    Phone cameras do not write these strings; EXIFTool restamping and desktop
    re-saves do. A narrow blocklist on purpose — phone editing apps keep their
    own names and are judged by the freshness + duplicate checks instead.
    """
    software = (software_tag(data) or "").lower()
    if any(marker in software for marker in _EDITOR_SOFTWARE):
        raise HTTPException(
            422,
            "That photo looks edited rather than straight from the camera. "
            "Take a fresh photo with the camera in the app.",
        )


def perceptual_hash(data: bytes) -> str:
    """A dHash: 64 bits of adjacent-pixel comparisons, as 16 hex chars."""
    try:
        with Image.open(BytesIO(data)) as image:
            small = image.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
            pixels = list(small.getdata())
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise HTTPException(415, "That file is not a readable image.") from exc
    bits = 0
    for row in range(8):
        offset = row * 9
        for col in range(8):
            bits = (bits << 1) | (1 if pixels[offset + col] > pixels[offset + col + 1] else 0)
    return f"{bits:016x}"


def hash_distance(a: str, b: str) -> int:
    """Hamming distance between two perceptual hashes (0 = identical)."""
    return bin(int(a, 16) ^ int(b, 16)).count("1")
