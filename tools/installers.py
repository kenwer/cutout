"""Make the installer for the current platform from the finished app.

The names of the files never change: the update in the app and links to the latest release use them.
"""

import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from pictures import ICON, save_dmg_background, save_icon

ROOT = Path(__file__).resolve().parent.parent
PACKAGING_DIR = ROOT / "packaging"
APP_NAME = "Cutout"
# Never change it: macOS remembers permissions for it.
APP_ID = "de.ken.cutout"
FILE_NAMES = {
    ("darwin", "arm64"): "Cutout-macos-arm64.dmg",
    ("win32", "amd64"): "Cutout-windows-x86_64-setup.exe",
    ("linux", "x86_64"): "Cutout-linux-x86_64.AppImage",
    ("linux", "aarch64"): "Cutout-linux-aarch64.AppImage",
}
DMG_ATTEMPTS = 5

APPIMAGE_URL = "https://github.com/AppImage"
# The tool makes the AppImage. The runtime is the program at its start, which mounts the rest. The
# tool would download the latest one, without a check.
APPIMAGETOOL = f"{APPIMAGE_URL}/appimagetool/releases/download/1.9.1/appimagetool-{{}}.AppImage"
RUNTIME = f"{APPIMAGE_URL}/type2-runtime/releases/download/20251108/runtime-{{}}"
SHA256 = {
    (APPIMAGETOOL, "x86_64"): "ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0",
    (APPIMAGETOOL, "aarch64"): "f0837e7448a0c1e4e650a93bb3e85802546e60654ef287576f46c71c126a9158",
    (RUNTIME, "x86_64"): "2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d",
    (RUNTIME, "aarch64"): "00cbdfcf917cc6c0ff6d3347d59e0ca1f7f45a6df1a428a0d6d8a78664d87444",
}
DESKTOP_FILE = f"""\
[Desktop Entry]
Type=Application
Name={APP_NAME}
Comment=Remove the background of photos
Exec={APP_NAME}
Icon={APP_ID}
Terminal=false
Categories=Graphics;
StartupWMClass={APP_ID}
"""


def installer_name() -> str:
    """Return the file name of the installer for this computer."""
    system = sys.platform, platform.machine().lower()
    if system not in FILE_NAMES:
        raise SystemExit(f"There is no installer for {' '.join(system)}")
    return FILE_NAMES[system]


def make_installer(app: Path, version: str, target: Path) -> None:
    """Pack the finished app into one file."""
    target.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        if sys.platform == "darwin":
            _make_dmg(app, target, Path(folder))
        elif sys.platform == "win32":
            _make_setup(app, version, target, Path(folder))
        else:
            _make_appimage(app, version, target, Path(folder))


def _make_dmg(app: Path, target: Path, folder: Path) -> None:
    # Only macOS has it. It needs neither Finder nor a display to arrange the window.
    from dmgbuild.core import DMGError, build_dmg  # pyright: ignore[reportMissingImports]

    settings = {
        "files": [str(app)],
        "symlinks": {"Applications": "/Applications"},
        "icon": str(save_icon(folder / "icon.icns")),
        "background": str(save_dmg_background(folder)),
        # Smaller than the other formats. Any macOS that the app supports can open it.
        "format": "ULMO",
        "filesystem": "HFS+",
        # The positions match the arrow in the background. The height includes the title bar.
        "window_rect": ((200, 160), (660, 428)),
        "icon_locations": {app.name: (165, 180), "Applications": (495, 180)},
        "icon_size": 128,
        "text_size": 13,
        "hide_extensions": [app.name],
        "show_toolbar": False,
        "show_sidebar": False,
        "show_status_bar": False,
        "show_pathbar": False,
    }
    for attempt in range(1, DMG_ATTEMPTS + 1):
        try:
            build_dmg(str(target), APP_NAME, settings=settings)
            return
        except DMGError as error:
            # The Macs of GitHub sometimes report "Resource busy".
            if attempt == DMG_ATTEMPTS:
                raise
            print(f"The DMG failed, trying again: {error}", flush=True)
            time.sleep(10)


def _make_setup(app: Path, version: str, target: Path, folder: Path) -> None:
    compiler = shutil.which("ISCC")
    if not compiler:
        program_files = Path(os.environ["ProgramFiles(x86)"])
        compiler = program_files / "Inno Setup 6" / "ISCC.exe"
        if not compiler.is_file():
            raise SystemExit("Install Inno Setup first: winget install JRSoftware.InnoSetup")
    command = [
        compiler,
        "/Qp",
        f"/DAppVersion={version}",
        f"/DSourceDir={app}",
        f"/DIconFile={save_icon(folder / 'icon.ico')}",
        f"/O{target.parent}",
        f"/F{target.stem}",
        PACKAGING_DIR / "cutout.iss",
    ]
    subprocess.run(command, check=True)


def _make_appimage(app: Path, version: str, target: Path, folder: Path) -> None:
    content = folder / "AppDir"
    shutil.copytree(app, content / "usr" / "lib" / "cutout", symlinks=True)
    (content / "AppRun").symlink_to(f"usr/lib/cutout/{APP_NAME}")
    (content / f"{APP_ID}.desktop").write_text(DESKTOP_FILE, encoding="utf-8")
    save_icon(content / f"{APP_ID}.png")
    icons = content / "usr" / "share" / "icons" / "hicolor" / "scalable" / "apps"
    icons.mkdir(parents=True)
    shutil.copy(ICON, icons / f"{APP_ID}.svg")
    tool = _download(APPIMAGETOOL, folder / "appimagetool")
    tool.chmod(0o755)
    runtime = _download(RUNTIME, folder / "runtime")
    command = [tool, "--no-appstream", "--runtime-file", runtime, content, target]
    # The tool is an AppImage itself. This way it needs no FUSE.
    environment = {**os.environ, "APPIMAGE_EXTRACT_AND_RUN": "1", "VERSION": version}
    environment["ARCH"] = platform.machine()
    subprocess.run(command, check=True, env=environment)


def _download(url: str, target: Path) -> Path:
    machine = platform.machine()
    with urllib.request.urlopen(url.format(machine), timeout=60) as response:
        content = response.read()
    if hashlib.sha256(content).hexdigest() != SHA256[url, machine]:
        raise SystemExit(f"{url.format(machine)} has another content than expected")
    target.write_bytes(content)
    return target
