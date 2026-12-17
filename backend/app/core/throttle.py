"""Failed-attempt tracking in the application database.

Shared by every worker and instance, and survives restarts. Keys are stored as
SHA-256 so the table holds no raw IP addresses or login identifiers.

Each attempt is its own row: concurrent writers never overwrite one another, and
the count is read after the writer's own insert has committed.
"""

import hashlib
import time

from sqlalchemy import Float, Index, Integer, String, delete, func, select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ThrottleAttempt(Base):
    __tablename__ = "throttle_attempts"
    __table_args__ = (Index("ix_throttle_attempts_key_time", "key_hash", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[float] = mapped_column(Float(precision=53), nullable=False)
    expires_at: Mapped[float] = mapped_column(Float(precision=53), nullable=False, index=True)


class ThrottleBlock(Base):
    __tablename__ = "throttle_blocks"

    key_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    blocked_until: Mapped[float] = mapped_column(Float(precision=53), nullable=False)


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


async def retry_after(db: AsyncSession, key: str) -> int:
    """Seconds left on a block, or 0 when the key is not blocked."""
    until = await db.scalar(
        select(ThrottleBlock.blocked_until).where(ThrottleBlock.key_hash == _hash(key))
    )
    remaining = (until or 0) - time.time()
    return int(remaining) + 1 if remaining > 0 else 0


async def record_failure(
    db: AsyncSession, key: str, *, limit: int, window: int, block: int
) -> bool:
    """Record one failure and commit. True when the key is now blocked."""
    now = time.time()
    key_hash = _hash(key)
    await db.execute(delete(ThrottleAttempt).where(ThrottleAttempt.expires_at <= now))
    await db.execute(delete(ThrottleBlock).where(ThrottleBlock.blocked_until <= now))
    db.add(ThrottleAttempt(key_hash=key_hash, created_at=now, expires_at=now + window))
    await db.commit()

    count = await db.scalar(
        select(func.count())
        .select_from(ThrottleAttempt)
        .where(ThrottleAttempt.key_hash == key_hash, ThrottleAttempt.created_at > now - window)
    )
    if count < limit:
        await db.commit()
        return False

    dialect = postgresql if db.get_bind().dialect.name == "postgresql" else sqlite
    stmt = dialect.insert(ThrottleBlock).values(key_hash=key_hash, blocked_until=now + block)
    await db.execute(
        stmt.on_conflict_do_update(
            index_elements=[ThrottleBlock.key_hash],
            set_={"blocked_until": stmt.excluded.blocked_until},
        )
    )
    await db.commit()
    return True


async def clear(db: AsyncSession, key: str) -> None:
    """Forget a key's attempts (not an active block), and commit."""
    await db.execute(delete(ThrottleAttempt).where(ThrottleAttempt.key_hash == _hash(key)))
    await db.commit()
