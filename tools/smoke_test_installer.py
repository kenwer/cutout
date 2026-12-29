# /// script
# requires-python = ">=3.14"
# dependencies = ["pillow>=12", "pyobjc-framework-quartz>=12; sys_platform == 'darwin'"]
# ///
"""Install the app from its installer and check that it works. Meant for the computers of GitHub.

On Windows it also updates and uninstalls the app, and deletes the cutout model like a user who
uninstalls it. It refuses to start if there is already an installed app or a model. On macOS it uses
a temporary folder. The app stays installed on Linux and Windows, for tools/drive_app.py.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from PIL import ImageGrab

# The title of the main window, but not that of the installer
TITLE = re.compile(r"Cutout \d")
TIMEOUT = 120
# How long the window has to stay open
STAYS_OPEN = 10

if sys.platform == "win32":
    import ctypes
    import winreg
    from ctypes import wintypes

    from drive_app import press, write

    USER32 = ctypes.WinDLL("user32", use_last_error=True)

    def window_titles() -> list[str]:
        """Return the titles of all visible windows."""
        titles: list[str] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def add(window: int, _: int) -> bool:
            if USER32.IsWindowVisible(window):
                title = ctypes.create_unicode_buffer(200)
                USER32.GetWindowTextW(window, title, len(title))
                titles.append(title.value)
            return True

        USER32.EnumWindows(add, 0)
        return titles

    def can_finish() -> bool:
        """Return whether Setup shows its last page, which has a button to finish."""
        texts: list[str] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def add(window: int, _: int) -> bool:
            if USER32.IsWindowVisible(window):
                text = ctypes.create_unicode_buffer(200)
                USER32.GetWindowTextW(window, text, len(text))
                texts.append(text.value)
            return True

        USER32.EnumChildWindows(USER32.GetForegroundWindow(), add, 0)
        return "&Finish" in texts

elif sys.platform == "darwin":
    import Quartz  # pyright: ignore[reportMissingImports]

    def window_titles() -> list[str]:
        """Return a made up title for each window of the app. The real ones need a permission."""
        windows = Quartz.CGWindowListCopyWindowInfo(
            Quartz.kCGWindowListOptionOnScreenOnly, Quartz.kCGNullWindowID
        )
        return [
            "Cutout 0"
            for window in windows
            if window["kCGWindowOwnerName"] == "Cutout" and window["kCGWindowLayer"] == 0
        ]

else:

    def window_titles() -> list[str]:
        """Return the titles of all visible windows."""
        command = ["xdotool", "search", "--onlyvisible", "--name", ".", "getwindowname", "%@"]
        # xdotool fails if there is no window.
        return subprocess.run(command, capture_output=True, text=True).stdout.splitlines()


def expect(condition: bool, what: str) -> None:
    if not condition:
        raise SystemExit(f"Expected: {what}")
    print(f"OK: {what}", flush=True)


def wait_until(condition: Callable[[], bool], what: str, timeout: float = TIMEOUT) -> None:
    deadline = time.monotonic() + timeout
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.2)
    expect(condition(), what)


def is_open() -> bool:
    return any(TITLE.match(title) for title in window_titles())


def check_window(what: str, process: subprocess.Popen[bytes] | None = None) -> None:
    """Check that the window opens and stays open, and that the process still runs."""
    wait_until(is_open, f"the window opens {what}")
    deadline = time.monotonic() + STAYS_OPEN
    while time.monotonic() < deadline:
        if not is_open():
            raise SystemExit(f"The window closed again {what}")
        time.sleep(0.5)
    print(f"OK: it is still open after {STAYS_OPEN} seconds", flush=True)
    if process:
        expect(process.poll() is None, "the process still runs")


@contextmanager
def running(program: Path) -> Iterator[subprocess.Popen[bytes]]:
    """Run the app, and check that it prints no error of Python."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        path = Path(folder) / "output.txt"
        with path.open("wb") as output:
            process = subprocess.Popen([program], stdout=output, stderr=subprocess.STDOUT)
        try:
            yield process
        finally:
            process.terminate()
            process.wait(TIMEOUT)
            text = path.read_text(encoding="utf-8", errors="replace")
            print(f"Output of the app:\n{text}", flush=True)
        expect("Traceback" not in text, "no error of Python")


def check_app(program: Path) -> None:
    """Run the self-test of an installed app and open its window."""
    subprocess.run([program, "--self-test"], check=True, timeout=TIMEOUT)
    with running(program) as app:
        check_window("in the installed app", app)


def test_macos(dmg: Path, pictures: Path) -> None:
    with tempfile.TemporaryDirectory() as folder:
        disk, app = Path(folder) / "disk", Path(folder) / "Applications" / "Cutout.app"
        disk.mkdir()
        attach = ["hdiutil", "attach", "-nobrowse", "-readonly", "-mountpoint", disk, dmg]
        subprocess.run(attach, check=True)
        try:
            link = disk / "Applications"
            expect(link.is_symlink() and link.readlink() == Path("/Applications"), "the link")
            expect(any(disk.glob(".background*")), "the background of the DMG")
            # Like dragging it there in Finder, this keeps the links and the signature.
            subprocess.run(["ditto", disk / app.name, app], check=True)
        finally:
            subprocess.run(["hdiutil", "detach", disk], check=True)
        subprocess.run(["codesign", "--verify", "--deep", "--strict", app], check=True)
        check_app(app / "Contents" / "MacOS" / "cutout-app")


def test_linux(appimage: Path, pictures: Path) -> None:
    libraries = subprocess.run(["ldconfig", "-p"], capture_output=True, text=True, check=True)
    expect("libfuse.so.2" not in libraries.stdout, "libfuse2 is not installed")
    appimage.chmod(0o755)
    subprocess.run([appimage, "--self-test"], check=True, timeout=TIMEOUT)
    with running(appimage) as app:
        check_window("from the AppImage", app)
        ImageGrab.grab().save(pictures / "appimage.png")


def test_windows(setup: Path, pictures: Path) -> None:
    if sys.platform != "win32":
        return
    local = Path(os.environ["LOCALAPPDATA"])
    folder, data = local / "Programs" / "Cutout", local / "Cutout"
    program, uninstaller = folder / "Cutout.exe", folder / "unins000.exe"
    model, settings = data / "BiRefNet-V2-DIS5K.onnx", data / "settings.json"
    start_menu = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Cutout.lnk"
    silent = ["/VERYSILENT", "/SUPPRESSMSGBOXES"]
    if folder.exists() or data.exists():
        raise SystemExit("There is already an installed app or its data")

    def picture(name: str) -> None:
        time.sleep(1)
        ImageGrab.grab().save(pictures / f"{name}.png")

    def install(*options: str) -> int:
        return subprocess.run([setup, *silent, *options], timeout=600).returncode

    def uninstall() -> None:
        subprocess.run([uninstaller, *silent], check=True)
        # It goes on in a copy of itself, which removes the first one at the end.
        wait_until(lambda: not uninstaller.exists(), "the app is uninstalled")

    def listed() -> dict[str, str]:
        """Return what the list of installed apps says about the app."""
        path = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
        found: dict[str, str] = {}
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as apps:
            for index in range(winreg.QueryInfoKey(apps)[0]):
                with winreg.OpenKey(apps, winreg.EnumKey(apps, index)) as app:
                    values = [winreg.EnumValue(app, i) for i in range(winreg.QueryInfoKey(app)[1])]
                entry = {name: str(value) for name, value, _ in values}
                if entry.get("DisplayName", "").startswith("Cutout"):
                    found = entry
        return found

    @contextmanager
    def setup_window() -> Iterator[subprocess.Popen[bytes]]:
        with subprocess.Popen([setup]) as process:
            try:
                yield process
            except BaseException:
                picture("setup-stopped")
                # Otherwise it would wait for an answer until the job is canceled.
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)])
                raise

    # Files that are not from the app are never deleted.
    with tempfile.TemporaryDirectory() as other:
        photo = Path(other) / "photo.jpg"
        photo.write_text("a photo of the user")
        expect(install(f"/DIR={other}") != 0, "another folder is refused")
        expect([*Path(other).iterdir()] == [photo], "its content is unchanged")
    folder.mkdir(parents=True)
    (folder / "photo.jpg").write_text("a photo of the user")
    expect(install() != 0, "a folder with other files is refused")
    expect([path.name for path in folder.iterdir()] == ["photo.jpg"], "its content is unchanged")
    shutil.rmtree(folder)

    # As if the user had switched off the check for updates
    data.mkdir()
    settings.write_text('{"check_for_updates": false}')

    # As a user does it, with the window of the installer
    with setup_window() as process:
        wait_until(lambda: any(t.startswith("Setup - ") for t in window_titles()), "Setup opens")
        picture("setup-1")
        press("Return")
        wait_until(uninstaller.exists, "the files are copied")
        # The uninstaller is not the last file. On a slow computer, the others take much longer.
        wait_until(can_finish, "the last page of Setup is shown")
        picture("setup-2")
        press("Return")
        check_window("after the installation")
        picture("setup-3-started")
        expect(process.wait(TIMEOUT) == 0, "Setup has ended")
    expect(start_menu.is_file(), "the Start menu has the app")
    entry = listed()
    print(entry)
    expect(entry["DisplayIcon"] == str(program), "the list of installed apps has the app")

    # Again, while the app runs
    with setup_window() as process:
        wait_until(lambda: "Setup" in window_titles(), "Setup asks to close the app")
        picture("setup-running")
        press("Escape")
        expect(process.wait(TIMEOUT) != 0, "Setup ends after Cancel")
    expect(is_open(), "the app still runs")
    subprocess.run(["taskkill", "/IM", program.name], check=True)
    wait_until(lambda: not is_open(), "the app closes")
    press("win")
    time.sleep(3)
    write("Cutout")
    time.sleep(5)
    picture("start-menu")
    press("Escape")
    subprocess.run([program, "--self-test"], check=True, timeout=TIMEOUT)

    # An update as the app will do it, with a model and a link in the folder of the app to another
    model.write_text("the cutout model")
    old = folder / "from-an-older-version.txt"
    with tempfile.TemporaryDirectory() as other, running(program) as app:
        photo = Path(other) / "photo.jpg"
        photo.write_text("a photo of the user")
        check_window("before the update", app)
        old.write_text("not in the new version")
        subprocess.run(["cmd", "/c", "mklink", "/J", folder / "link", other], check=True)
        update = subprocess.Popen([setup, *silent, "/RELAUNCH"])
        time.sleep(STAYS_OPEN)
        expect(update.poll() is None and old.exists(), "the installer waits for the app")
        expect(app.poll() is None and is_open(), "it has not closed the app")
        app.terminate()
        app.wait(TIMEOUT)
        expect(update.wait(600) == 0, "the update is installed")
        expect(not old.exists() and not (folder / "link").exists(), "the old files are gone")
        expect(photo.exists(), "the folder behind the link is unchanged")
    check_window("in the new version")
    expect(model.read_text() == "the cutout model", "the update kept the model")
    expect("false" in settings.read_text(), "the update kept the settings")

    # Uninstalling, first while the app runs
    subprocess.run([uninstaller, *silent])
    time.sleep(5)
    expect(program.exists() and model.exists(), "it is not uninstalled while it runs")
    subprocess.run(["taskkill", "/IM", program.name, "/F"], check=True)
    note, own = data / "note.txt", folder / "note.txt"
    for path in (note, own):
        path.write_text("a file of the user")
    expect(any(data.glob("cache/*")), "Qt has made its cache")
    (data / ".settings.json.part").write_text("left by a crash")
    uninstall()
    expect(not model.exists(), "the model is gone")
    expect(not settings.exists(), "the settings are gone")
    print(*data.rglob("*"), sep="\n")
    expect([*data.iterdir()] == [note], "another file next to it is unchanged")
    expect([*folder.iterdir()] == [own], "another file in the folder of the app too")
    expect(not start_menu.exists() and not listed(), "the menu and the list have no entry left")

    for path in (note, own):
        path.unlink()
    data.rmdir()
    expect(install() == 0, "it can be installed again, into an empty folder")
    data.mkdir(exist_ok=True)
    model.write_text("the cutout model")
    uninstall()
    wait_until(lambda: not data.exists(), "the folder of the model is gone")
    wait_until(lambda: not folder.exists(), "the folder of the app is gone")
    expect(install() == 0, "it is installed for the next step")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("installer", type=Path)
    parser.add_argument("pictures", type=Path, help="folder for pictures of the screen")
    options = parser.parse_args()
    options.pictures.mkdir(parents=True, exist_ok=True)
    tests = {"darwin": test_macos, "win32": test_windows}
    expect(not is_open(), "no window of the app is open yet")
    tests.get(sys.platform, test_linux)(options.installer.resolve(), options.pictures)
    print("The installer works")


if __name__ == "__main__":
    main()
