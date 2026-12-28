"""Build a standalone app for the current platform with Nuitka, and its installer.

The app is dist/Cutout.app on macOS and the folder dist/Cutout elsewhere, with the installer next to it.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path

from installers import APP_ID, APP_NAME, installer_name, make_installer
from nuitka_qml_plugin import unused_folders
from pictures import save_icon

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "src" / "cutout"
DIST_DIR = ROOT / "dist"


def platform_options(temporary: Path) -> list[str]:
    """Return the Nuitka options that only apply to the current platform.

    The temporary folder is for files that Nuitka reads.
    """
    app_version = version("cutout")
    if sys.platform == "darwin":
        # No platforminputcontexts plugins here: PySide6-Essentials only ships the
        # virtual keyboard one on macOS, without the frameworks it links to.
        return [
            "--macos-create-app-bundle",
            f"--macos-app-icon={save_icon(temporary / 'icon.icns')}",
            # Not "Cutout", which clashes with the package folder "cutout" next to it
            # on a case-insensitive disk. Users only see the name of the bundle.
            "--output-filename=cutout-app",
            f"--macos-app-name={APP_NAME}",
            f"--macos-app-version={app_version}",
            f"--macos-signed-app-name={APP_ID}",
        ]
    options = ["--include-qt-plugins=platforminputcontexts"]
    if sys.platform == "win32":
        options += [
            f"--output-filename={APP_NAME}.exe",
            f"--windows-icon-from-ico={save_icon(temporary / 'icon.ico')}",
            f"--windows-product-name={APP_NAME}",
            f"--windows-product-version={app_version}",
            f"--windows-file-version={app_version}",
            "--windows-console-mode=attach",
            "--assume-yes-for-downloads",
            "--msvc=latest",
        ]
    else:
        # Nuitka would run strip on all libraries. binutils cannot handle the libvips that the wheel
        # for x86_64 contains, because patchelf has moved parts of it, and may damage it. The wheels
        # hardly contain symbols anyway. The linker strips the program itself, see main.
        options += [f"--output-filename={APP_NAME}", "--unstripped"]
    return options


def nuitka_command(temporary: Path) -> list[str]:
    """Return the complete Nuitka command line, see platform_options for the folder."""
    command = [
        sys.executable,
        "-m",
        "nuitka",
        "--standalone",
        "--python-flag=-m",
        "--enable-plugin=pyside6",
        # Nuitka also selects these when it sees the QtQml import, but only after it has warned
        # about the app's QML files.
        "--include-qt-plugins=qml",
        f"--user-plugin={ROOT / 'tools' / 'nuitka_qml_plugin.py'}",
        "--include-package-data=cutout",
        "--noinclude-qt-translations",
        # Build leftovers in PySide6's qml folder that are not needed at runtime
        "--noinclude-dlls=*.cpp.o",
        "--noinclude-dlls=*.qsb",
        "--disable-ccache",
        "--remove-output",
        f"--output-dir={DIST_DIR}",
    ]
    for folder in unused_folders():
        command += [
            f"--noinclude-data-files=PySide6/qml/{folder}/*",
            f"--noinclude-dlls=PySide6/qml/{folder}/*",
        ]
    return [*command, *platform_options(temporary), str(PACKAGE)]


def main() -> int:
    """Build the app and its installer, and return the exit code."""
    installer = DIST_DIR / installer_name()
    bundle = sys.platform == "darwin"
    target = DIST_DIR / (f"{APP_NAME}.app" if bundle else APP_NAME)
    shutil.rmtree(target, ignore_errors=True)
    environment = dict(os.environ)
    if sys.platform == "linux":
        # Without the libraries, see platform_options. This saves 120 MB of debug information.
        environment["LDFLAGS"] = f"{environment.get('LDFLAGS', '')} -s".strip()
    with tempfile.TemporaryDirectory() as temporary:
        result = subprocess.run(nuitka_command(Path(temporary)), cwd=ROOT, env=environment)
    if result.returncode != 0:
        return result.returncode
    # Nuitka names its output after the package.
    (DIST_DIR / ("cutout.app" if bundle else "cutout.dist")).rename(target)
    if bundle:
        # Nuitka moves the content into the bundle and leaves this folder empty.
        (DIST_DIR / "cutout.dist").rmdir()
    print(target, flush=True)
    make_installer(target, version("cutout"), installer)
    print(installer)
    return 0


if __name__ == "__main__":
    sys.exit(main())
