from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, JSON, LargeBinary, String, Text, false, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utc_now
from app.db.base import Base


class FeatureSwitch(Base):
    __tablename__ = "feature_switches"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    updated_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        server_default=func.now(),
        onupdate=utc_now,
        nullable=False,
    )


class PlatformAdminAudit(Base):
    """Append-only record of platform administrator actions."""

    __tablename__ = "platform_admin_audit"
    __table_args__ = (
        Index("ix_platform_admin_audit_created_at", "created_at"),
        Index("ix_platform_admin_audit_actor_created", "actor_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    actor_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now(), nullable=False
    )


class SecurityEvent(Base):
    """One flagged request from the signing checker (see
    ``app/core/request_signing.py``): a bad/absent/replayed signature or a
    stale timestamp. Server-side only — the admin surface lists these, the
    app never sees them beyond the generic 401. Rows are swept by the
    24-hour admin-log retention loop (``app/core/log_retention.py``)."""

    __tablename__ = "security_events"
    __table_args__ = (
        Index("ix_security_events_created_at", "created_at"),
        Index("ix_security_events_ip_address", "ip_address"),
        Index("ix_security_events_user_id", "user_id"),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    reason: Mapped[str] = mapped_column(String(64), nullable=False)
    method: Mapped[str] = mapped_column(String(10), nullable=False)
    path: Mapped[str] = mapped_column(String(512), nullable=False)
    user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    ip_address: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now(), nullable=False
    )


class MazeBlock(Base):
    """One honeytoken auto-block episode (maze Step 3): the tripping
    subject is refused real routes while the block is active, while
    decoys keep responding to it. Subject is the verified account
    (`user:<id>`) when the trip rode a valid token, else the network
    fallback (`ip:<addr>`) - the only identity an unauthenticated
    scanner leaves behind. First trip expires after 24h; a repeat trip
    after expiry (or after an admin unblock) escalates to
    `expires_at IS NULL` - held until an admin clears it. The admin
    surface lists these for manual review."""

    __tablename__ = "maze_blocks"
    __table_args__ = (Index("ix_maze_blocks_subject_key", "subject_key"),)

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    subject_key: Mapped[str] = mapped_column(String(128), nullable=False)
    subject_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    trip_path: Mapped[str] = mapped_column(String(512), nullable=False)
    trip_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    escalated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    unblocked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class AuditLog(Base):
    """Encrypted audit record (maze bot hits, honeypot triggers, rate-limit
    bans). The payload is encrypted before it reaches the database
    (``app/core/audit_crypto.py``); only the event type, mode and time are
    plaintext so the feed can be filtered without decrypting."""

    __tablename__ = "audit_log"
    __table_args__ = (
        Index("ix_audit_log_created_at", "created_at"),
        Index("ix_audit_log_event_type", "event_type"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, server_default=func.now(), nullable=False
    )

