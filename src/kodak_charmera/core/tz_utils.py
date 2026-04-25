import zoneinfo
from datetime import datetime, timedelta, timezone as dt_timezone

_EXIF_DT_FORMATS = ("%Y:%m:%d %H:%M:%S", "%Y:%m:%d:%H:%M:%S")


def parse_exif_dt(dt_str: str) -> datetime | None:
    for fmt in _EXIF_DT_FORMATS:
        try:
            return datetime.strptime(dt_str, fmt)
        except ValueError:
            continue
    return None


def resolve_tz_offset(tz_str: str, naive_dt: datetime) -> str:
    """Return a +HH:MM / -HH:MM offset string for the given timezone spec."""
    if tz_str[0] in ("+", "-"):
        return tz_str
    if tz_str == "auto":
        # TODO: detect local tz
        offset = naive_dt.astimezone().utcoffset()
    else:
        offset = naive_dt.replace(tzinfo=zoneinfo.ZoneInfo(tz_str)).utcoffset()
    assert offset is not None
    total_sec = int(offset.total_seconds())
    sign = "+" if total_sec >= 0 else "-"
    total_sec = abs(total_sec)
    return f"{sign}{total_sec // 3600:02d}:{(total_sec % 3600) // 60:02d}"


def apply_tz_to_datetime(tz_str: str, naive_dt: datetime) -> datetime:
    """Return a timezone-aware datetime by attaching the tz spec to a naive datetime."""
    if tz_str == "auto":
        return naive_dt.astimezone()
    if tz_str[0] in ("+", "-"):
        parts = tz_str[1:].split(":")
        hours, minutes = int(parts[0]), int(parts[1]) if len(parts) > 1 else 0
        sign = 1 if tz_str[0] == "+" else -1
        offset = dt_timezone(sign * timedelta(hours=hours, minutes=minutes))
        return naive_dt.replace(tzinfo=offset)
    return naive_dt.replace(tzinfo=zoneinfo.ZoneInfo(tz_str))
