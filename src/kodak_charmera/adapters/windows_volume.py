import ctypes
import string
from pathlib import Path
from typing import Optional

from ..ports.volume_detector_port import VolumeDetectorPort

_DRIVE_REMOVABLE = 2
_DRIVE_FIXED = 3


class WindowsVolumeDetector(VolumeDetectorPort):

    def find_camera_volume(self, expected_name: str = "Untitled") -> Optional[Path]:
        for letter in string.ascii_uppercase[3:]:  # skip A/B/C
            drive = Path(f"{letter}:\\")
            if not drive.exists():
                continue
            drive_type = ctypes.windll.kernel32.GetDriveTypeW(str(drive))
            if drive_type not in (_DRIVE_REMOVABLE, _DRIVE_FIXED):
                continue
            if (drive / "DCIM").is_dir():
                return drive
        return None