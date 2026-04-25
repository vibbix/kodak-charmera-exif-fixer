import zoneinfo
from datetime import datetime

from .config import AppConfig
from .models import CameraFile, ExifFix, ProcessingStatus
from ..ports.exiftool_port import ExiftoolPort

_EXIF_DT_FORMATS = ("%Y:%m:%d %H:%M:%S", "%Y:%m:%d:%H:%M:%S")


def _parse_exif_dt(dt_str: str) -> datetime | None:
    for fmt in _EXIF_DT_FORMATS:
        try:
            return datetime.strptime(dt_str, fmt)
        except ValueError:
            continue
    return None


def _resolve_tz_offset(tz_str: str, naive_dt: datetime) -> str:
    """Return a +HH:MM / -HH:MM offset string for the given timezone spec."""
    if tz_str[0] in ("+", "-"):
        return tz_str  # already a formatted offset
    if tz_str == "auto":
        offset = naive_dt.astimezone().utcoffset()
    else:
        offset = naive_dt.replace(tzinfo=zoneinfo.ZoneInfo(tz_str)).utcoffset()
    assert offset is not None
    total_sec = int(offset.total_seconds())
    sign = "+" if total_sec >= 0 else "-"
    total_sec = abs(total_sec)
    return f"{sign}{total_sec // 3600:02d}:{(total_sec % 3600) // 60:02d}"


class ExifFixer:

    def __init__(self, exiftool: ExiftoolPort, config: AppConfig):
        self._exiftool = exiftool
        self._config = config

    def fix(self, file: CameraFile) -> CameraFile:
        fix = file.exif_fix
        has_tz = bool(self._config.timezone)

        if (fix is None or not fix.has_fixes) and not has_tz:
            file.status = ProcessingStatus.COMPLETED
            return file

        assert file.destination_path is not None
        file.status = ProcessingStatus.FIXING_EXIF

        self._exiftool.write_exif(
            file.destination_path,
            modify_date=fix.fixed_modify_date if fix else None,
            datetime_original=fix.fixed_datetime_original if fix else None,
            create_date=fix.fixed_create_date if fix else None,
            exif_image_width=fix.fixed_width if fix else None,
            exif_image_height=fix.fixed_height if fix else None,
            offset_time=self._compute_offset(fix, file) if has_tz else None,
        )
        file.status = ProcessingStatus.COMPLETED
        return file

    def _compute_offset(self, fix: ExifFix | None, file: CameraFile) -> str | None:
        dt_str = (fix.fixed_datetime_original if fix else None) or (
            file.exif_data.datetime_original if file.exif_data else None
        )
        if not dt_str:
            return None
        try:
            dt = _parse_exif_dt(dt_str)
            if dt is None:
                return None
            return _resolve_tz_offset(self._config.timezone, dt)  # type: ignore[arg-type]
        except Exception:
            return None
