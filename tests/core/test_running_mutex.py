import re
import subprocess
import sys
from pathlib import Path

import pytest

from cutout.core.model_file import MODEL_NAME
from cutout.core.model_installer import PART_NAME
from cutout.core.running_mutex import MUTEX_NAME
from cutout.core.settings import PART_NAME as SETTINGS_PART_NAME
from cutout.core.settings import SETTINGS_NAME

SETUP_SCRIPT = Path(__file__).parents[2] / "packaging" / "cutout.iss"
HOLD = "from cutout.core.running_mutex import hold_running_mutex; hold_running_mutex(); "


def test_the_installer_looks_for_the_same_mutex() -> None:
    assert f'#define RunningMutex "{MUTEX_NAME}"' in SETUP_SCRIPT.read_text(encoding="utf-8")


def test_uninstalling_only_deletes_files_that_the_app_has_made() -> None:
    section = re.search(
        r"^\[UninstallDelete\]$(.+?)^\[", SETUP_SCRIPT.read_text(encoding="utf-8"), re.M | re.S
    )
    assert section
    entries = re.findall(r'^Type: (\w+); Name: "(.+)"$', section[1], re.M)
    folder = r"{localappdata}\Cutout"
    cache = rf"{folder}\cache"
    names = [MODEL_NAME, PART_NAME, f".{MODEL_NAME}.lock", SETTINGS_NAME, SETTINGS_PART_NAME]
    assert entries == [
        *(("files", rf"{folder}\{name}") for name in names),
        ("files", rf"{cache}\qmlcache\*.qmlc"),
        ("dirifempty", rf"{cache}\qmlcache"),
        ("filesandordirs", rf"{cache}\qtpipelinecache-*"),
        ("dirifempty", cache),
        ("dirifempty", folder),
    ]


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows has the mutex")
@pytest.mark.parametrize("end", ["pass", "import os; os._exit(0)"])
def test_the_mutex_exists_until_the_process_ends(end: str) -> None:
    assert not _mutex_exists()
    command = [sys.executable, "-c", f"{HOLD}print(flush=True); input(); {end}"]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        assert process.stdout
        process.stdout.readline()
        assert _mutex_exists()
        process.communicate(b"\n", timeout=30)
    assert not _mutex_exists()


def _mutex_exists() -> bool:
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    kernel.OpenMutexW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    synchronize = 0x00100000
    handle = kernel.OpenMutexW(synchronize, False, MUTEX_NAME)
    if handle:
        kernel.CloseHandle(handle)
    return bool(handle)
