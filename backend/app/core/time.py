from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    LAGOS_TZ: timezone | ZoneInfo = ZoneInfo("Africa/Lagos")
except ZoneInfoNotFoundError:
    LAGOS_TZ = timezone(timedelta(hours=1), name="Africa/Lagos")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def to_lagos(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(LAGOS_TZ)


def lagos_now() -> datetime:
    return utc_now().astimezone(LAGOS_TZ)


def lagos_today() -> date:
    return lagos_now().date()
