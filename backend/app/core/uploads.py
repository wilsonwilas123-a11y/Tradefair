"""Stored uploads (chat files, listing photos): type checks by content, and disk storage."""

import secrets
from pathlib import Path

from fastapi import HTTPException

from app.core.config import get_settings

MAX_UPLOAD = 5 * 1024 * 1024
IMAGE_TYPES = ("image/jpeg", "image/png", "image/webp")
AUDIO_TYPES = ("audio/mp4", "audio/mpeg", "audio/ogg", "audio/webm", "audio/aac")
CHAT_TYPES = IMAGE_TYPES + AUDIO_TYPES + ("application/pdf",)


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


def store(data: bytes) -> str:
    key = secrets.token_hex(24)
    root = Path(get_settings().UPLOAD_DIR)
    root.mkdir(parents=True, exist_ok=True)
    (root / key).write_bytes(data)
    return key


def load(key: str) -> bytes | None:
    path = Path(get_settings().UPLOAD_DIR) / key
    return path.read_bytes() if path.is_file() else None
