import base64
import hashlib
import hmac
import os
import struct
import uuid
import time
import binascii
from datetime import datetime
from typing import Any
from urllib.parse import quote

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag
from fastapi import HTTPException, status
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.rate_limit import login_attempt_limiter
from app.core.time import utc_now
from app.modules.admin.models import FeatureSwitch, MazeBlock, PlatformAdminAudit, SecurityEvent
from app.modules.auth.models import User
from app.modules.businesses.models import Business

DEFAULT_SWITCHES: dict[str, str] = {
    "ad_free": "Ad-free subscription capability; purchase behavior is not active.",
    "boost": "Boost capability; purchase behavior is not active.",
    "verified_status": "Paid verified-status capability; purchase behavior is not active.",
    "ai_premium": "Premium AI capability; purchase behavior is not active.",
    "escrow": "Escrow capability; transaction behavior is not active.",
    "wallet": "Wallet capability; transaction behavior is not active.",
}
_TOTP_PERIOD_SECONDS = 30
_TOTP_WINDOW = 1


async def ensure_default_switches(db: AsyncSession) -> None:
    """Create missing switches disabled, including on fresh test/dev schemas."""
    for key, description in DEFAULT_SWITCHES.items():
        existing = await db.get(FeatureSwitch, key)
        if existing is None:
            db.add(FeatureSwitch(key=key, enabled=False, description=description))
    await db.flush()


async def list_switches(db: AsyncSession) -> list[FeatureSwitch]:
    await ensure_default_switches(db)
    await db.commit()
    rows = await db.scalars(select(FeatureSwitch).order_by(FeatureSwitch.key))
    return list(rows)


async def get_switch(db: AsyncSession, key: str) -> FeatureSwitch:
    if key not in DEFAULT_SWITCHES:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Switch not found.")
    await ensure_default_switches(db)
    await db.commit()
    row = await db.get(FeatureSwitch, key)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Switch not found.")
    return row


async def update_switch(
    db: AsyncSession, actor: User, key: str, enabled: bool
) -> FeatureSwitch:
    row = await get_switch(db, key)
    row.enabled = enabled
    row.updated_by = actor.id
    row.updated_at = utc_now()
    await append_audit(
        db, actor, action="feature_switch.updated", entity_type="feature_switch",
        entity_id=key, detail={"enabled": enabled},
    )
    await db.commit()
    await db.refresh(row)
    return row


async def append_audit(
    db: AsyncSession,
    actor: User,
    *,
    action: str,
    entity_type: str,
    entity_id: str | None = None,
    detail: dict[str, Any] | None = None,
) -> PlatformAdminAudit:
    row = PlatformAdminAudit(
        id=str(uuid.uuid4()),
        actor_id=actor.id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        detail=detail or {},
        created_at=utc_now(),
    )
    db.add(row)
    await db.flush()
    return row


async def list_audit(
    db: AsyncSession, *, actor_id: str | None, action: str | None, limit: int
) -> list[PlatformAdminAudit]:
    query = select(PlatformAdminAudit)
    if actor_id is not None:
        query = query.where(PlatformAdminAudit.actor_id == actor_id)
    if action is not None:
        query = query.where(PlatformAdminAudit.action == action)
    rows = await db.scalars(
        query.order_by(PlatformAdminAudit.created_at.desc(), PlatformAdminAudit.id.desc())
        .limit(limit)
    )
    return list(rows)


async def list_security_events(db: AsyncSession, *, limit: int) -> list[SecurityEvent]:
    """Newest signing-checker flags first. Retention (24 h by default) is
    enforced by the sweep in app/core/log_retention.py, so this list is
    naturally a rolling day of flags."""
    rows = await db.scalars(
        select(SecurityEvent)
        .order_by(SecurityEvent.created_at.desc(), SecurityEvent.id.desc())
        .limit(limit)
    )
    return list(rows)


async def dashboard(db: AsyncSession) -> dict[str, int | datetime]:
    await ensure_default_switches(db)
    await db.commit()
    users = await db.scalar(select(func.count()).select_from(User))
    active_users = await db.scalar(
        select(func.count()).select_from(User).where(User.is_active.is_(True))
    )
    businesses = await db.scalar(select(func.count()).select_from(Business))
    enabled_switches = await db.scalar(
        select(func.count()).select_from(FeatureSwitch).where(FeatureSwitch.enabled.is_(True))
    )
    audit_events = await db.scalar(select(func.count()).select_from(PlatformAdminAudit))
    return {
        "users": int(users or 0),
        "active_users": int(active_users or 0),
        "businesses": int(businesses or 0),
        "enabled_switches": int(enabled_switches or 0),
        "audit_events": int(audit_events or 0),
        "generated_at": utc_now(),
    }


def _encryption_key() -> bytes:
    return hashlib.sha256(get_settings().SECRET_KEY.encode("utf-8")).digest()


def _encrypt_secret(secret: str) -> str:
    nonce = os.urandom(12)
    ciphertext = AESGCM(_encryption_key()).encrypt(nonce, secret.encode("ascii"), None)
    return base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")


def _decrypt_secret(encrypted: str) -> str:
    try:
        raw = base64.urlsafe_b64decode(encrypted.encode("ascii"))
        plaintext = AESGCM(_encryption_key()).decrypt(raw[:12], raw[12:], None)
        return plaintext.decode("ascii")
    except (InvalidTag, ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Administrator 2FA secret cannot be decrypted.",
        ) from exc


def _totp_counter(secret: str, counter: int) -> str:
    key = base64.b32decode(secret, casefold=True)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    binary = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{binary % 1_000_000:06d}"


def matching_totp_counter(
    secret: str, code: str, *, at: datetime | None = None, after: int | None = None
) -> int | None:
    now = at or utc_now()
    current = int(now.timestamp()) // _TOTP_PERIOD_SECONDS
    for counter in range(current - _TOTP_WINDOW, current + _TOTP_WINDOW + 1):
        if counter >= 0 and (after is None or counter > after):
            if hmac.compare_digest(_totp_counter(secret, counter), code):
                return counter
    return None


async def begin_two_factor(db: AsyncSession, actor: User) -> dict[str, str]:
    if actor.admin_totp_enabled:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Administrator 2FA is already enabled.")
    secret = base64.b32encode(os.urandom(20)).decode("ascii").rstrip("=")
    actor.admin_totp_temp_secret_encrypted = _encrypt_secret(secret)
    await append_audit(
        db, actor, action="admin_2fa.setup_started", entity_type="admin_2fa",
        entity_id=actor.id, detail={},
    )
    await db.commit()
    issuer = quote("TradeFair", safe="")
    account = quote(actor.email or actor.id, safe="")
    uri = f"otpauth://totp/{issuer}:{account}?secret={secret}&issuer={issuer}&algorithm=SHA1&digits=6&period=30"
    return {"secret": secret, "otpauth_uri": uri}


async def confirm_two_factor(db: AsyncSession, actor: User, code: str) -> None:
    if actor.admin_totp_enabled or not actor.admin_totp_temp_secret_encrypted:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No pending administrator 2FA setup.")
    limit_key = f"admin_totp_setup:{actor.id}"
    if await login_attempt_limiter.is_locked(limit_key):
        retry_after = await login_attempt_limiter.retry_after(limit_key)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many invalid administrator 2FA codes.",
            headers={"Retry-After": str(retry_after)},
        )
    secret = _decrypt_secret(actor.admin_totp_temp_secret_encrypted)
    counter = matching_totp_counter(secret, code)
    if counter is None:
        await login_attempt_limiter.record_failure(limit_key)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired 2FA code.")
    await login_attempt_limiter.clear(limit_key)
    actor.admin_totp_secret_encrypted = actor.admin_totp_temp_secret_encrypted
    actor.admin_totp_temp_secret_encrypted = None
    actor.admin_totp_enabled = True
    actor.admin_totp_last_counter = counter
    await append_audit(
        db, actor, action="admin_2fa.enabled", entity_type="admin_2fa",
        entity_id=actor.id, detail={},
    )
    await db.commit()


async def verify_admin_totp(
    db: AsyncSession, actor: User, code: str | None
) -> bool:
    if not actor.admin_totp_enabled:
        return True
    encrypted = actor.admin_totp_secret_encrypted
    if not code or not encrypted:
        return False
    counter = matching_totp_counter(
        _decrypt_secret(encrypted),
        code,
        after=actor.admin_totp_last_counter,
    )
    if counter is None:
        return False
    consumed = await db.execute(
        update(User)
        .where(
            User.id == actor.id,
            or_(
                User.admin_totp_last_counter.is_(None),
                User.admin_totp_last_counter < counter,
            ),
        )
        .values(admin_totp_last_counter=counter)
    )
    if consumed.rowcount != 1:
        await db.rollback()
        return False
    await db.commit()
    await db.refresh(actor)
    return True


_ADMIN_CHALLENGE_TTL_SECONDS = 15 * 60


def _challenge_secret() -> bytes:
    return hashlib.sha256(get_settings().SECRET_KEY.encode("utf-8")).digest()


def create_admin_challenge_token(actor_id: str, ttl_seconds: int = _ADMIN_CHALLENGE_TTL_SECONDS) -> tuple[str, int]:
    expires = int(time.time()) + max(1, ttl_seconds)
    payload = base64.urlsafe_b64encode(
        f"{actor_id}:{expires}:{uuid.uuid4()}".encode("utf-8")
    ).decode("ascii").rstrip("=")
    signature = hmac.new(_challenge_secret(), payload.encode("ascii"), hashlib.sha256).digest()
    signed = base64.urlsafe_b64encode(signature).decode("ascii").rstrip("=")
    return f"{payload}.{signed}", expires - int(time.time())


def verify_admin_challenge_token(actor_id: str, challenge: str | None) -> bool:
    if not challenge or "." not in challenge:
        return False
    payload, supplied_signature = challenge.rsplit(".", 1)
    expected_signature = hmac.new(
        _challenge_secret(), payload.encode("ascii"), hashlib.sha256
    ).digest()
    try:
        supplied = base64.urlsafe_b64decode(supplied_signature + "=" * (-len(supplied_signature) % 4))
    except (ValueError, binascii.Error):
        return False
    if not hmac.compare_digest(expected_signature, supplied):
        return False
    try:
        decoded = base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)).decode("utf-8")
        token_actor_id, expires_text, _nonce = decoded.rsplit(":", 2)
    except (ValueError, UnicodeDecodeError, binascii.Error):
        return False
    if token_actor_id != actor_id:
        return False
    try:
        expires = int(expires_text)
    except ValueError:
        return False
    return expires > int(time.time())


async def create_admin_challenge(
    db: AsyncSession, actor: User, code: str
) -> tuple[str, int]:
    if not actor.admin_totp_enabled:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Administrator 2FA is not enabled.",
        )
    limit_key = f"admin_totp_access:{actor.id}"
    if await login_attempt_limiter.is_locked(limit_key):
        retry_after = await login_attempt_limiter.retry_after(limit_key)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many invalid administrator 2FA codes.",
            headers={"Retry-After": str(retry_after)},
        )
    if not await verify_admin_totp(db, actor, code):
        await login_attempt_limiter.record_failure(limit_key)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired 2FA code.",
        )
    await login_attempt_limiter.clear(limit_key)
    token, expires_in = create_admin_challenge_token(actor.id)
    await append_audit(
        db, actor, action="admin_2fa.challenge", entity_type="admin_2fa",
        entity_id=actor.id, detail={},
    )
    await db.commit()
    return token, expires_in


async def disable_two_factor(db: AsyncSession, actor: User, code: str) -> None:
    if not actor.admin_totp_enabled or not actor.admin_totp_secret_encrypted:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Administrator 2FA is not enabled.")
    limit_key = f"admin_totp_disable:{actor.id}"
    if await login_attempt_limiter.is_locked(limit_key):
        retry_after = await login_attempt_limiter.retry_after(limit_key)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many invalid administrator 2FA codes.",
            headers={"Retry-After": str(retry_after)},
        )
    secret = _decrypt_secret(actor.admin_totp_secret_encrypted)
    counter = matching_totp_counter(
        secret, code, after=actor.admin_totp_last_counter
    )
    if counter is None:
        await login_attempt_limiter.record_failure(limit_key)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid, expired, or replayed 2FA code.")
    await login_attempt_limiter.clear(limit_key)
    actor.admin_totp_enabled = False
    actor.admin_totp_secret_encrypted = None
    actor.admin_totp_temp_secret_encrypted = None
    actor.admin_totp_last_counter = None
    await append_audit(
        db, actor, action="admin_2fa.disabled", entity_type="admin_2fa",
        entity_id=actor.id, detail={},
    )
    await db.commit()


async def list_maze_blocks(db: AsyncSession) -> list[MazeBlock]:
    """Currently-active honeytoken auto-blocks (maze Step 3), newest
    first - the manual-review queue behind the security feed."""
    now = utc_now()
    rows = (await db.scalars(
        select(MazeBlock)
        .where(MazeBlock.unblocked_at.is_(None))
        .where(or_(MazeBlock.expires_at.is_(None), MazeBlock.expires_at > now))
        .order_by(MazeBlock.created_at.desc(), MazeBlock.id.desc())
    )).all()
    return list(rows)


async def unblock_maze_block(db: AsyncSession, actor: User, block_id: str) -> MazeBlock:
    block = await db.get(MazeBlock, block_id)
    if block is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Block not found.")
    if block.unblocked_at is None:
        block.unblocked_at = utc_now()
        await append_audit(
            db, actor, action="maze_block.unblocked", entity_type="maze_block",
            entity_id=block.id, detail={"subject_key": block.subject_key},
        )
        await db.commit()
        await db.refresh(block)
    return block
