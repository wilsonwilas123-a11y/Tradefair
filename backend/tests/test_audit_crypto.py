"""Audit log encryption: round trips in both modes, key separation, and
confirmation that no plaintext reaches the database."""

import pytest
from sqlalchemy import select

from app.core.audit_crypto import (
    AuditEventType,
    AuditKeyError,
    decrypt_record,
    encrypt_record,
    generate_asymmetric_keypair,
    generate_fernet_key,
)
from app.core.audit_log import write_audit
from app.core.config import get_settings
from app.modules.admin.models import AuditLog

RECORD = {"ip": "203.0.113.9", "path": "/wp-admin", "user_agent": "sqlmap/1.7"}


def test_asymmetric_round_trip_and_server_cannot_read(monkeypatch):
    private_hex, public_hex = generate_asymmetric_keypair()
    monkeypatch.setattr(get_settings(), "AUDIT_LOG_MODE", "asymmetric")
    monkeypatch.setattr(get_settings(), "AUDIT_LOG_PUBLIC_KEY", public_hex)
    mode, blob = encrypt_record(RECORD)
    assert mode == "asymmetric"
    assert b"203.0.113.9" not in blob and b"sqlmap" not in blob
    assert decrypt_record(mode, blob, private_key_hex=private_hex) == RECORD
    # Without the private key (the public API's position) nothing is readable.
    with pytest.raises(AuditKeyError):
        decrypt_record(mode, blob)
    # A different admin key cannot read it.
    other_private, _ = generate_asymmetric_keypair()
    with pytest.raises(ValueError):
        decrypt_record(mode, blob, private_key_hex=other_private)


def test_symmetric_round_trip(monkeypatch):
    monkeypatch.setattr(get_settings(), "AUDIT_LOG_MODE", "symmetric")
    key = generate_fernet_key()
    monkeypatch.setattr(get_settings(), "AUDIT_LOG_FERNET_KEY", key)
    mode, blob = encrypt_record(RECORD)
    assert mode == "symmetric"
    assert b"203.0.113.9" not in blob
    assert decrypt_record(mode, blob, fernet_key=key) == RECORD
    with pytest.raises(ValueError):
        decrypt_record(mode, blob, fernet_key=generate_fernet_key())


def test_tampered_ciphertext_is_rejected(monkeypatch):
    monkeypatch.setattr(get_settings(), "AUDIT_LOG_MODE", "symmetric")
    key = generate_fernet_key()
    monkeypatch.setattr(get_settings(), "AUDIT_LOG_FERNET_KEY", key)
    mode, blob = encrypt_record(RECORD)
    tampered = blob[:-2] + (b"AA" if blob[-2:] != b"AA" else b"BB")
    with pytest.raises(ValueError):
        decrypt_record(mode, tampered, fernet_key=key)


def test_missing_public_key_raises(monkeypatch):
    monkeypatch.setattr(get_settings(), "AUDIT_LOG_MODE", "asymmetric")
    monkeypatch.setattr(get_settings(), "AUDIT_LOG_PUBLIC_KEY", None)
    with pytest.raises(AuditKeyError):
        encrypt_record(RECORD)


@pytest.mark.asyncio
async def test_write_audit_stores_ciphertext_only(session_factory):
    async with session_factory() as db:
        assert await write_audit(db, AuditEventType.bot_hit, RECORD)
        await db.commit()
    async with session_factory() as db:
        row = (await db.scalars(select(AuditLog))).one()
        assert row.event_type == "bot_hit"
        assert row.mode == "asymmetric"
        assert b"203.0.113.9" not in row.ciphertext
        assert b"/wp-admin" not in row.ciphertext


@pytest.mark.asyncio
async def test_maze_trip_writes_an_encrypted_honeypot_record(client, session_factory):
    resp = await client.post("/api/v1/auth/admin/login", json={"username": "a", "password": "b"})
    assert resp.status_code == 200
    async with session_factory() as db:
        rows = (await db.scalars(select(AuditLog).where(
            AuditLog.event_type == "honeypot_trigger"))).all()
        assert rows, "the trip must leave an encrypted audit record"
        assert all(b"/auth/admin/login" not in r.ciphertext for r in rows)
