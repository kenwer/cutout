"""Facts about the application itself."""

import platform
import sys

REPOSITORY = "kenwer/cutout"
RELEASES_PAGE = f"https://github.com/{REPOSITORY}/releases"
# The installer for each system and processor. The names never change, see ADR 0006: installed
# copies look for them in the releases.
INSTALLER_NAMES = {
    ("darwin", "arm64"): "Cutout-macos-arm64.dmg",
    ("win32", "amd64"): "Cutout-windows-x86_64-setup.exe",
    ("linux", "x86_64"): "Cutout-linux-x86_64.AppImage",
    ("linux", "aarch64"): "Cutout-linux-aarch64.AppImage",
}


def window_title(name: str, version: str) -> str:
    """Return the main window title, omitting the version when it is unknown."""
    return f"{name} {version}" if version else name


def installer_name() -> str | None:
    """Return the name of the installer that fits this copy of the app, or None if there is none."""
    # Windows on ARM runs the same app, but would be reported as another processor.
    machine = "amd64" if sys.platform == "win32" else platform.machine().lower()
    return INSTALLER_NAMES.get((sys.platform, machine))
