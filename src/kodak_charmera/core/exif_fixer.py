from .config import AppConfig
from .models import CameraFile, ExifFix, ProcessingStatus
from .tz_utils import parse_exif_dt, resolve_tz_offset
from ..ports.exiftool_port import ExiftoolPort

# Re-export for test-suite backward compatibility
_parse_exif_dt = parse_exif_dt
_resolve_tz_offset = resolve_tz_offset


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
            dt = parse_exif_dt(dt_str)
            if dt is None:
                return None
            return resolve_tz_offset(self._config.timezone, dt)  # type: ignore[arg-type]
        except Exception:
            return None
