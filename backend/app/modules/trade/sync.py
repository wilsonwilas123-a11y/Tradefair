"""Offline-sync change feed (Stage 6): what changed since the device last looked.

The write half of offline support already exists — sales, expenses,
bills and marketplace orders are `client_reference`-idempotent, so a
replayed outbox entry is answered 409-with-the-existing-id rather
than double-booked (see `docs/OFFLINE_SCOPE.md`). This module is the
read half: one cursor-paginated feed over the two append-only ledgers
that record every money or stock mutation — `audit_events` (who
changed which financial record, and how) and `stock_movements`
(every quantity that entered or left a branch) — so a device can ask
"what happened since my cursor?" instead of re-downloading every
list, and (per OFFLINE_SCOPE's second-device note) two devices at one
business can reconcile against the same truth.

Cursor: opaque base64 JSON carrying one `(created_at, id)` position
per stream. The id tie-break matters — many ledger rows share a
microsecond under load, and a timestamp-only cursor silently drops
the rest of that instant. `created_at` (when the server wrote the
row), never `occurred_at` (when the goods moved, which a queued
write can back-date): a back-dated row must still be *delivered*,
in the order the server learned of it. Arrival order is the truth.

Branch pins: audit events carry no branch column (the existing
`/audit-events` route is business-scoped the same way), so the audit
stream is business-wide; stock movements are filtered to the
caller's branch pin when they have one (`BusinessContext.scope_branch`).
"""

from __future__ import annotations

import base64
import json
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.trade.models import AuditEvent, StockMovement

_AUDIT = "audit"
_MOVEMENTS = "movements"


def _as_db_ts(value: datetime) -> datetime:
    """Normalise to naive UTC for comparison.

    Rows come back timezone-aware from Postgres and naive from SQLite;
    the cursor must compare equal to a stored row's `created_at`
    either way, so both sides are reduced to naive UTC before binding.
    """
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def _encode_cursor(positions: dict[str, Optional[tuple[datetime, str]]]) -> str:
    payload: dict[str, Any] = {}
    for key in (_AUDIT, _MOVEMENTS):
        pos = positions.get(key)
        payload[key] = [pos[0].isoformat(), pos[1]] if pos else None
    raw = json.dumps(payload, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode_cursor(cursor: Optional[str]) -> dict[str, Optional[tuple[datetime, str]]]:
    """Parse an opaque cursor; anything malformed is a 422, never a guess.

    A guessed-at position could silently skip ledger rows — the one
    failure a sync protocol must never have. The client recovers by
    re-syncing from scratch (no cursor), which is cheap and correct.
    """
    if not cursor:
        return {_AUDIT: None, _MOVEMENTS: None}
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode()))
        if not isinstance(data, dict):
            raise ValueError("cursor payload is not an object")
        positions: dict[str, Optional[tuple[datetime, str]]] = {}
        for key in (_AUDIT, _MOVEMENTS):
            raw = data.get(key)
            if raw is None:
                positions[key] = None
                continue
            ts_raw, row_id = raw
            ts = datetime.fromisoformat(str(ts_raw).replace("Z", "+00:00"))
            positions[key] = (_as_db_ts(ts), str(row_id))
        return positions
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - any malformed cursor is the same 422
        raise HTTPException(
            status_code=422,  # literal: this Starlette has no HTTP_422_* constant
            detail="Invalid sync cursor. Re-sync without a cursor to start over.",
        ) from exc


async def _fetch_after(
    db: AsyncSession,
    model: Any,
    *,
    business_id: str,
    position: Optional[tuple[datetime, str]],
    limit: int,
    extra_filters: tuple = (),
) -> tuple[list[Any], bool]:
    """Rows strictly after `position`, oldest first, plus whether more follow."""
    stmt = select(model).where(model.business_id == business_id, *extra_filters)
    if position is not None:
        ts, row_id = position
        stmt = stmt.where(
            or_(
                model.created_at > ts,
                and_(model.created_at == ts, model.id > row_id),
            )
        )
    stmt = stmt.order_by(model.created_at.asc(), model.id.asc()).limit(limit + 1)
    rows = list((await db.scalars(stmt)).all())
    return rows[:limit], len(rows) > limit


async def list_changes(
    db: AsyncSession,
    *,
    business_id: str,
    cursor: Optional[str] = None,
    limit: int = 100,
    branch_id: Optional[str] = None,
) -> dict[str, Any]:
    """One page of changes after `cursor`, for both ledgers.

    `limit` applies per stream. `has_more` is true when either stream
    filled its page and another row follows; keep calling with
    `next_cursor` until it is false, then store that cursor for the
    next foreground sync. An empty page returns the incoming cursor
    unchanged (normalised), so round-tripping is lossless.
    """
    positions = _decode_cursor(cursor)

    audit_rows, audit_more = await _fetch_after(
        db, AuditEvent, business_id=business_id,
        position=positions[_AUDIT], limit=limit,
    )
    movement_filters = (
        (StockMovement.branch_id == branch_id,) if branch_id else ()
    )
    movement_rows, movement_more = await _fetch_after(
        db, StockMovement, business_id=business_id,
        position=positions[_MOVEMENTS], limit=limit,
        extra_filters=movement_filters,
    )

    next_positions = dict(positions)
    if audit_rows:
        last = audit_rows[-1]
        next_positions[_AUDIT] = (_as_db_ts(last.created_at), last.id)
    if movement_rows:
        last = movement_rows[-1]
        next_positions[_MOVEMENTS] = (_as_db_ts(last.created_at), last.id)

    return {
        "audit_events": audit_rows,
        "stock_movements": movement_rows,
        "next_cursor": _encode_cursor(next_positions),
        "has_more": audit_more or movement_more,
    }
