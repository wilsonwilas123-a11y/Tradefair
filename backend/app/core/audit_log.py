"""Write encrypted audit records. Called inside the caller's DB session so the
record commits with the event it describes."""

from __future__ import annotations

import logging
from typing import Any

from app.core.audit_crypto import AuditEventType, encrypt_record
from app.core.time import utc_now

log = logging.getLogger(__name__)


async def write_audit(db: Any, event_type: AuditEventType, payload: dict[str, Any]) -> bool:
    """Encrypt and stage one audit record. Returns False (and logs) on failure.
    Never raises: an audit failure must not change a response."""
    from app.modules.admin.models import AuditLog

    try:
        mode, blob = encrypt_record(payload)
    except Exception as exc:  # noqa: BLE001 - missing key or bad key must not break requests
        log.error("audit record skipped (encryption failed): %s", exc)
        return False
    db.add(AuditLog(
        event_type=AuditEventType(event_type).value,
        mode=mode,
        ciphertext=blob,
        created_at=utc_now(),
    ))
    return True
