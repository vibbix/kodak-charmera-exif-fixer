"""
Integration tests for FFmpeg rebox and transcode paths, including timezone metadata.

All tests require ffmpeg/ffprobe on PATH and tests/videos/MOVI0062.avi.
Source AVI: MJPEG video + PCM s16le audio, ~3.87 s.

ffmpeg always stores creation_time as UTC in the mp4 container, so assertions
compare the UTC-normalised ISO string that ffprobe returns.
"""
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

skip_transcode_on_windows = pytest.mark.skipif(
    sys.platform == "win32",
    reason="transcode (libx264/aac) not supported on Windows",
)

from kodak_charmera.adapters.ffmpeg_cli import FfmpegCliAdapter
from kodak_charmera.core.config import AppConfig
from kodak_charmera.core.models import CameraFile, FileType, ProcessingStatus
from kodak_charmera.core.video_converter import VideoConverter

TEST_VIDEO = Path(__file__).parent / "videos" / "MOVI0062.avi"
SOURCE_DT = datetime(2026, 4, 19, 15, 31, 57)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _probe_streams(path: Path) -> list[dict]:
    r = subprocess.run(
        ["ffprobe", "-v", "quiet", "-show_entries", "stream=codec_name,codec_type",
         "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    )
    return json.loads(r.stdout)["streams"]


def _probe_creation_time(path: Path) -> str | None:
    r = subprocess.run(
        ["ffprobe", "-v", "quiet", "-show_entries", "format_tags=creation_time",
         "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    )
    data = json.loads(r.stdout)
    return data.get("format", {}).get("tags", {}).get("creation_time")


def _probe_duration(path: Path) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
         "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    )
    return float(json.loads(r.stdout)["format"]["duration"])


def _make_camera_file(avi_path: Path) -> CameraFile:
    return CameraFile(
        source_path=TEST_VIDEO,
        file_type=FileType.VIDEO,
        file_size=avi_path.stat().st_size,
        file_modified=SOURCE_DT,
        destination_path=avi_path,
    )


# ---------------------------------------------------------------------------
# FfmpegCliAdapter — unit-level tests (call the adapter directly)
# ---------------------------------------------------------------------------

@pytest.mark.integration
class TestFfmpegCliRebox:
    def test_produces_mp4_file(self, tmp_path: Path):
        out = tmp_path / "out.mp4"
        ffmpeg = FfmpegCliAdapter()
        result = ffmpeg.rebox_avi_as_mp4(TEST_VIDEO, out)
        assert result == out
        assert out.exists()

    def test_output_is_mp4_container(self, tmp_path: Path):
        out = tmp_path / "out.mp4"
        FfmpegCliAdapter().rebox_avi_as_mp4(TEST_VIDEO, out)
        assert out.suffix == ".mp4"

    def test_stream_copy_preserves_video_codec(self, tmp_path: Path):
        out = tmp_path / "out.mp4"
        FfmpegCliAdapter().rebox_avi_as_mp4(TEST_VIDEO, out)
        streams = _probe_streams(out)
        video = next(s for s in streams if s["codec_type"] == "video")
        assert video["codec_name"] == "mjpeg"

    def test_stream_copy_preserves_audio_codec(self, tmp_path: Path):
        out = tmp_path / "out.mp4"
        FfmpegCliAdapter().rebox_avi_as_mp4(TEST_VIDEO, out)
        streams = _probe_streams(out)
        audio = next(s for s in streams if s["codec_type"] == "audio")
        assert audio["codec_name"] == "pcm_s16le"

    def test_duration_preserved(self, tmp_path: Path):
        out = tmp_path / "out.mp4"
        FfmpegCliAdapter().rebox_avi_as_mp4(TEST_VIDEO, out)
        source_dur = _probe_duration(TEST_VIDEO)
        result_dur = _probe_duration(out)
        assert abs(result_dur - source_dur) < 0.1


@pytest.mark.integration
@skip_transcode_on_windows
class TestFfmpegCliTranscode:
    def test_produces_mp4_file(self, tmp_path: Path):
        out = tmp_path / "out.mp4"
        result = FfmpegCliAdapter().convert_avi_to_mp4(TEST_VIDEO, out)
        assert result == out
        assert out.exists()

    def test_video_codec_is_h264(self, tmp_path: Path):
        out = tmp_path / "out.mp4"
        FfmpegCliAdapter().convert_avi_to_mp4(TEST_VIDEO, out)
        streams = _probe_streams(out)
        video = next(s for s in streams if s["codec_type"] == "video")
        assert video["codec_name"] == "h264"

    def test_audio_codec_is_aac(self, tmp_path: Path):
        out = tmp_path / "out.mp4"
        FfmpegCliAdapter().convert_avi_to_mp4(TEST_VIDEO, out)
        streams = _probe_streams(out)
        audio = next(s for s in streams if s["codec_type"] == "audio")
        assert audio["codec_name"] == "aac"

    def test_duration_preserved(self, tmp_path: Path):
        out = tmp_path / "out.mp4"
        FfmpegCliAdapter().convert_avi_to_mp4(TEST_VIDEO, out)
        source_dur = _probe_duration(TEST_VIDEO)
        result_dur = _probe_duration(out)
        assert abs(result_dur - source_dur) < 0.5


# ---------------------------------------------------------------------------
# Timezone — creation_time metadata written to mp4 container
#
# ffmpeg always normalizes creation_time to UTC in the mp4 container.
# Expected UTC values:
#   SOURCE_DT = 2026-04-19 15:31:57 (naive, treated as local time when no tz)
#   +05:30  →  15:31:57 - 05:30 = 10:01:57 Z
#   UTC     →  15:31:57 Z
# ---------------------------------------------------------------------------

@pytest.mark.integration
class TestTimezoneInVideo:
    def test_utc_offset_written_to_rebox(self, tmp_path: Path):
        out = tmp_path / "out.mp4"
        FfmpegCliAdapter().rebox_avi_as_mp4(
            TEST_VIDEO, out,
            creation_time=datetime(2026, 4, 19, 15, 31, 57,
                                   tzinfo=_fixed_tz("+05:30")),
        )
        ct = _probe_creation_time(out)
        assert ct == "2026-04-19T10:01:57.000000Z"

    @skip_transcode_on_windows
    def test_utc_offset_written_to_transcode(self, tmp_path: Path):
        out = tmp_path / "out.mp4"
        FfmpegCliAdapter().convert_avi_to_mp4(
            TEST_VIDEO, out,
            creation_time=datetime(2026, 4, 19, 15, 31, 57,
                                   tzinfo=_fixed_tz("+05:30")),
        )
        ct = _probe_creation_time(out)
        assert ct == "2026-04-19T10:01:57.000000Z"

    def test_utc_timezone_stored_verbatim(self, tmp_path: Path):
        out = tmp_path / "out.mp4"
        from datetime import timezone
        FfmpegCliAdapter().rebox_avi_as_mp4(
            TEST_VIDEO, out,
            creation_time=datetime(2026, 4, 19, 15, 31, 57, tzinfo=timezone.utc),
        )
        ct = _probe_creation_time(out)
        assert ct == "2026-04-19T15:31:57.000000Z"


# ---------------------------------------------------------------------------
# VideoConverter integration (full config path)
# ---------------------------------------------------------------------------

@pytest.mark.integration
class TestVideoConverter:
    def test_rebox_mode_default(self, tmp_path: Path):
        avi = tmp_path / "MOVI0062.avi"
        shutil.copy2(TEST_VIDEO, avi)
        config = AppConfig()
        assert config.rebox_avi is True

        file = _make_camera_file(avi)
        VideoConverter(FfmpegCliAdapter(), config).convert(file)

        assert file.destination_path is not None
        assert file.destination_path.suffix == ".mp4"
        assert file.status == ProcessingStatus.COMPLETED
        streams = _probe_streams(file.destination_path)
        video = next(s for s in streams if s["codec_type"] == "video")
        assert video["codec_name"] == "mjpeg"  # stream-copied

    @skip_transcode_on_windows
    def test_transcode_mode(self, tmp_path: Path):
        avi = tmp_path / "MOVI0062.avi"
        shutil.copy2(TEST_VIDEO, avi)
        config = AppConfig()
        config.rebox_avi = False
        config.delete_avi_after_convert = False

        file = _make_camera_file(avi)
        VideoConverter(FfmpegCliAdapter(), config).convert(file)

        streams = _probe_streams(file.destination_path)
        video = next(s for s in streams if s["codec_type"] == "video")
        assert video["codec_name"] == "h264"

    def test_rebox_with_timezone(self, tmp_path: Path):
        avi = tmp_path / "MOVI0062.avi"
        shutil.copy2(TEST_VIDEO, avi)
        config = AppConfig()
        config.rebox_avi = True
        config.timezone = "+05:30"
        config.delete_avi_after_convert = False

        file = _make_camera_file(avi)
        VideoConverter(FfmpegCliAdapter(), config).convert(file)

        ct = _probe_creation_time(file.destination_path)
        assert ct == "2026-04-19T10:01:57.000000Z"

    @skip_transcode_on_windows
    def test_transcode_with_timezone(self, tmp_path: Path):
        avi = tmp_path / "MOVI0062.avi"
        shutil.copy2(TEST_VIDEO, avi)
        config = AppConfig()
        config.rebox_avi = False
        config.timezone = "+05:30"
        config.delete_avi_after_convert = False

        file = _make_camera_file(avi)
        VideoConverter(FfmpegCliAdapter(), config).convert(file)

        ct = _probe_creation_time(file.destination_path)
        assert ct == "2026-04-19T10:01:57.000000Z"

    def test_delete_avi_after_convert(self, tmp_path: Path):
        avi = tmp_path / "MOVI0062.avi"
        shutil.copy2(TEST_VIDEO, avi)
        config = AppConfig()
        config.delete_avi_after_convert = True

        file = _make_camera_file(avi)
        VideoConverter(FfmpegCliAdapter(), config).convert(file)

        assert not avi.exists()
        assert file.destination_path is not None
        assert file.destination_path.exists()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _fixed_tz(offset_str: str):
    from datetime import timedelta, timezone
    sign = 1 if offset_str[0] == "+" else -1
    h, m = map(int, offset_str[1:].split(":"))
    return timezone(sign * timedelta(hours=h, minutes=m))
