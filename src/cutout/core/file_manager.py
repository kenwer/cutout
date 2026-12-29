"""Show a file in the file manager of the system."""

import subprocess
import sys
from enum import Enum, auto
from pathlib import Path

from cutout.core.long_paths import long_path
from cutout.core.windows_shell import select_file

# The file manager may have to start first.
_MAX_WAIT_SECONDS = 30


class Revealed(Enum):
    """What came of showing a file."""

    SELECTED = auto()
    # The file manager cannot select files, or did not answer
    NOT_SELECTED = auto()
    MISSING = auto()


def reveal(path: Path, platform: str = sys.platform) -> Revealed:
    """Select a file in the file manager. This can take a while, so not on the GUI thread."""
    if not long_path(path).is_file():
        return Revealed.MISSING
    if platform == "win32":
        # The command "explorer /select" shows another folder if the path is long, and never reports
        # an error.
        return Revealed.SELECTED if select_file(path) else Revealed.NOT_SELECTED
    try:
        result = subprocess.run(
            _command(path, platform),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=_MAX_WAIT_SECONDS,
        )
    except OSError, subprocess.TimeoutExpired:
        return Revealed.NOT_SELECTED
    return Revealed.SELECTED if result.returncode == 0 else Revealed.NOT_SELECTED


def _command(path: Path, platform: str) -> list[str]:
    if platform == "darwin":
        return ["/usr/bin/open", "-R", str(path)]
    # The address has no commas, at which dbus-send would divide it, because as_uri escapes them.
    return [
        "dbus-send",
        "--session",
        "--print-reply",
        "--dest=org.freedesktop.FileManager1",
        "/org/freedesktop/FileManager1",
        "org.freedesktop.FileManager1.ShowItems",
        f"array:string:{path.as_uri()}",
        "string:",
    ]
