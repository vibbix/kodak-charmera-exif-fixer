"""
Tests for EXIF date/dimension fixing and timezone offset writing.

Unit tests run standalone; integration tests (marked with @pytest.mark.integration)
require exiftool on PATH and use tests/images/PICT0011.jpg.

Known bugs in PICT0011.jpg:
  - ModifyDate / DateTimeOriginal / CreateDate stored as "2026:04:19:15:31:57"
    (6 colon-separated parts) instead of "2026:04:19 15:31:57"
  - ExifImageWidth=640 / ExifImageHeight=480, but actual size is 1440x1080
"""
import shutil
from datetime import datetime
from pathlib import Path

import pytest

from kodak_charmera.adapters.exiftool_cli import ExiftoolCliAdapter
from kodak_charmera.adapters.local_filesystem import LocalFilesystemAdapter
from kodak_charmera.core.config import AppConfig
from kodak_charmera.core.exif_fixer import ExifFixer
from kodak_charmera.core.tz_utils import parse_exif_dt as _parse_exif_dt, resolve_tz_offset as _resolve_tz_offset
from kodak_charmera.core.models import CameraFile, ExifFix, FileType
from kodak_charmera.core.scanner import CameraScanner

TEST_IMAGE = Path(__file__).parent / "images" / "PICT0011.jpg"


# ---------------------------------------------------------------------------
# Unit tests — no exiftool required
# ---------------------------------------------------------------------------

class TestFixDate:
    def test_charmera_format_is_corrected(self):
        assert CameraScanner._fix_date("2026:04:19:15:31:57") == "2026:04:19 15:31:57"

    def test_already_valid_format_returns_none(self):
        assert CameraScanner._fix_date("2026:04:19 15:31:57") is None

    def test_none_input_returns_none(self):
        assert CameraScanner._fix_date(None) is None

    def test_partial_parts_returns_none(self):
        assert CameraScanner._fix_date("2026:04:19") is None


class TestFixDimension:
    def test_mismatched_returns_actual(self):
        assert CameraScanner._fix_dimension(640, 1440) == 1440

    def test_matching_returns_none(self):
        assert CameraScanner._fix_dimension(1440, 1440) is None

    def test_missing_exif_dim_returns_none(self):
        assert CameraScanner._fix_dimension(None, 1440) is None

    def test_missing_actual_dim_returns_none(self):
        assert CameraScanner._fix_dimension(640, None) is None


class TestParseExifDt:
    def test_parses_space_format(self):
        dt = _parse_exif_dt("2026:04:19 15:31:57")
        assert dt == datetime(2026, 4, 19, 15, 31, 57)

    def test_parses_colon_format(self):
        dt = _parse_exif_dt("2026:04:19:15:31:57")
        assert dt == datetime(2026, 4, 19, 15, 31, 57)

    def test_invalid_returns_none(self):
        assert _parse_exif_dt("not a date") is None


class TestResolveTzOffset:
    def test_raw_offset_passthrough(self):
        dt = datetime(2026, 4, 19, 15, 31, 57)
        assert _resolve_tz_offset("+05:30", dt) == "+05:30"
        assert _resolve_tz_offset("-04:00", dt) == "-04:00"

    def test_named_timezone_summer(self):
        # America/New_York is UTC-4 in April (EDT)
        dt = datetime(2026, 4, 19, 15, 31, 57)
        assert _resolve_tz_offset("America/New_York", dt) == "-04:00"

    def test_named_timezone_winter(self):
        # America/New_York is UTC-5 in January (EST)
        dt = datetime(2026, 1, 15, 12, 0, 0)
        assert _resolve_tz_offset("America/New_York", dt) == "-05:00"

    def test_half_hour_offset(self):
        dt = datetime(2026, 4, 19, 15, 31, 57)
        assert _resolve_tz_offset("Asia/Kolkata", dt) == "+05:30"

    def test_utc(self):
        dt = datetime(2026, 4, 19, 15, 31, 57)
        assert _resolve_tz_offset("UTC", dt) == "+00:00"


# ---------------------------------------------------------------------------
# Integration tests — require exiftool on PATH
# ---------------------------------------------------------------------------

@pytest.fixture
def image_copy(tmp_path: Path) -> Path:
    dst = tmp_path / "PICT0011.jpg"
    shutil.copy2(TEST_IMAGE, dst)
    return dst


@pytest.mark.integration
def test_scanner_detects_date_bug():
    exiftool = ExiftoolCliAdapter()
    filesystem = LocalFilesystemAdapter()
    scanner = CameraScanner(filesystem, exiftool)
    exif = exiftool.read_exif(TEST_IMAGE)
    fix = scanner._compute_exif_fix(exif)

    assert fix.fixed_modify_date == "2026:04:19 15:31:57"
    assert fix.fixed_datetime_original == "2026:04:19 15:31:57"
    assert fix.fixed_create_date == "2026:04:19 15:31:57"


@pytest.mark.integration
def test_scanner_detects_dimension_bug():
    exiftool = ExiftoolCliAdapter()
    filesystem = LocalFilesystemAdapter()
    scanner = CameraScanner(filesystem, exiftool)
    exif = exiftool.read_exif(TEST_IMAGE)
    fix = scanner._compute_exif_fix(exif)

    assert fix.fixed_width == 1440
    assert fix.fixed_height == 1080
    assert fix.has_fixes


@pytest.mark.integration
def test_fixer_corrects_dates(image_copy: Path):
    exiftool = ExiftoolCliAdapter()
    config = AppConfig()
    fixer = ExifFixer(exiftool, config)

    file = CameraFile(
        source_path=TEST_IMAGE,
        file_type=FileType.PHOTO,
        file_size=image_copy.stat().st_size,
        file_modified=datetime(2026, 4, 19, 15, 31, 57),
        exif_fix=ExifFix(
            fixed_modify_date="2026:04:19 15:31:57",
            fixed_datetime_original="2026:04:19 15:31:57",
            fixed_create_date="2026:04:19 15:31:57",
        ),
        destination_path=image_copy,
    )

    fixer.fix(file)

    result = exiftool.read_exif(image_copy)
    assert result.modify_date == "2026:04:19 15:31:57"
    assert result.datetime_original == "2026:04:19 15:31:57"
    assert result.create_date == "2026:04:19 15:31:57"


@pytest.mark.integration
def test_fixer_corrects_dimensions(image_copy: Path):
    exiftool = ExiftoolCliAdapter()
    config = AppConfig()
    fixer = ExifFixer(exiftool, config)

    file = CameraFile(
        source_path=TEST_IMAGE,
        file_type=FileType.PHOTO,
        file_size=image_copy.stat().st_size,
        file_modified=datetime(2026, 4, 19, 15, 31, 57),
        exif_fix=ExifFix(fixed_width=1440, fixed_height=1080),
        destination_path=image_copy,
    )

    fixer.fix(file)

    result = exiftool.read_exif(image_copy)
    assert result.exif_image_width == 1440
    assert result.exif_image_height == 1080


@pytest.mark.integration
def test_fixer_writes_timezone_offset(image_copy: Path):
    exiftool = ExiftoolCliAdapter()
    config = AppConfig()
    config.timezone = "+05:30"
    fixer = ExifFixer(exiftool, config)

    file = CameraFile(
        source_path=TEST_IMAGE,
        file_type=FileType.PHOTO,
        file_size=image_copy.stat().st_size,
        file_modified=datetime(2026, 4, 19, 15, 31, 57),
        exif_fix=ExifFix(
            fixed_modify_date="2026:04:19 15:31:57",
            fixed_datetime_original="2026:04:19 15:31:57",
            fixed_create_date="2026:04:19 15:31:57",
            fixed_width=1440,
            fixed_height=1080,
        ),
        destination_path=image_copy,
    )

    fixer.fix(file)

    result = exiftool.read_exif(image_copy)
    assert result.offset_time_original == "+05:30"


@pytest.mark.integration
def test_fixer_writes_named_timezone(image_copy: Path):
    exiftool = ExiftoolCliAdapter()
    config = AppConfig()
    config.timezone = "America/New_York"
    fixer = ExifFixer(exiftool, config)

    file = CameraFile(
        source_path=TEST_IMAGE,
        file_type=FileType.PHOTO,
        file_size=image_copy.stat().st_size,
        file_modified=datetime(2026, 4, 19, 15, 31, 57),
        exif_fix=ExifFix(
            fixed_modify_date="2026:04:19 15:31:57",
            fixed_datetime_original="2026:04:19 15:31:57",
            fixed_create_date="2026:04:19 15:31:57",
        ),
        destination_path=image_copy,
    )

    fixer.fix(file)

    result = exiftool.read_exif(image_copy)
    assert result.offset_time_original == "-04:00"  # EDT in April
