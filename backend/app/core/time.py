from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    LAGOS_TZ: timezone | ZoneInfo = ZoneInfo("Africa/Lagos")
except ZoneInfoNotFoundError:
    LAGOS_TZ = timezone(timedelta(hours=1), name="Africa/Lagos")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(dt: datetime | None) -> datetime | None:
    """Stamp a naive datetime read back from the database as UTC.

    SQLite hands back `DateTime(timezone=True)` columns without a tzinfo, so comparing one
    against `utc_now()` raises `TypeError: can't compare offset-naive and offset-aware
    datetimes` — a 500 on any list route that computes "is this expired?". Postgres returns an
    aware value and is unaffected, which is precisely the kind of bug the two-engine rule exists
    to catch. `deps.py` and `billing/service.py` already normalise the same way.
    """
    if dt is None or dt.tzinfo is not None:
        return dt
    return dt.replace(tzinfo=timezone.utc)


def to_lagos(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(LAGOS_TZ)


def lagos_now() -> datetime:
    return utc_now().astimezone(LAGOS_TZ)


def lagos_today() -> date:
    return lagos_now().date()
