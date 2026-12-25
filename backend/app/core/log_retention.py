"""Retention sweep for admin-facing logs.

Two logs land in the admin surface and both are operational noise with a
short useful life:

* ``platform_admin_audit`` — who did what in the admin endpoints;
* ``security_events`` — requests the signing checker flagged.

Rows older than ``ADMIN_LOG_RETENTION_HOURS`` (24 h by default) are deleted
by ``purge_expired_admin_logs``, which the app lifespan runs once at boot
and then hourly (see ``app/main.py``). ``0`` disables the sweep entirely so
an operator can keep full history deliberately. Business audit trails are
*not* swept here — those belong to traders and their disputes, not to this
housekeeping.
"""

from datetime import timedelta

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.time import utc_now
from app.db.session import AsyncSessionLocal
from app.modules.admin.models import PlatformAdminAudit, SecurityEvent


async def purge_expired_admin_logs(
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    now=None,
) -> int:
    """Delete admin-log rows older than the retention window. Returns rows swept."""
    hours = get_settings().ADMIN_LOG_RETENTION_HOURS
    if hours <= 0:
        return 0
    # Naive UTC, matching how the timestamps are stored/compared elsewhere
    # (see communication._oldest_visible): mixing aware cutoffs with the
    # naive values SQLite returns misaligns the window.
    moment = (now or utc_now()).replace(tzinfo=None)
    cutoff = moment - timedelta(hours=hours)
    factory = session_factory or AsyncSessionLocal
    total = 0
    async with factory() as db:
        for model in (SecurityEvent, PlatformAdminAudit):
            result = await db.execute(delete(model).where(model.created_at < cutoff))
            total += result.rowcount or 0
        await db.commit()
    return total
