# /// script
# requires-python = ">=3.14"
# dependencies = ["pillow>=12"]
# ///
"""Use the packaged app like a person on Windows or Linux, and take pictures of it.

Sends real key events, so the window has to stay in front. It is meant for the computers of GitHub,
not for your own. The app has no option or code for this: only what is on the screen is checked.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from itertools import groupby
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageGrab

type Box = tuple[int, int, int, int]
type Color = tuple[int, int, int]

# The area around the photo, see Main.qml
PHOTO_AREA = {"light": (0xB4, 0xB4, 0xB4), "dark": (0x4A, 0x4A, 0x4A)}
FOLDER = "more"
# The background of each photo that this script makes
PHOTOS = {"beetle.png": (0xDC, 0xD6, 0xC4), f"{FOLDER}/moth.png": (0xC4, 0xD0, 0xDC)}
MIN_PHOTO_HEIGHT = 240
# The commands by the letter of their menu, without those that need the cutout model
MENUS = {
    "f": ["Add photos", "Add folder", "Quit"],
    "e": ["Show in file manager", "Copy filename", "Clear list"],
    "v": [
        *("Background", "Zoom in", "Zoom out", "Fit", "100%"),
        *("Previous photo", "Next photo", "Next failed photo"),
    ],
    "h": ["Get the model", "Check for updates", "Check for updates at start", "About"],
}
TIMEOUT = 60

if sys.platform == "win32":
    import ctypes
    import winreg
    from ctypes import wintypes

    USER32 = ctypes.WinDLL("user32", use_last_error=True)
    USER32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    # Otherwise Windows scales the positions. The value means "per monitor, version 2".
    USER32.SetProcessDpiAwarenessContext(-4)

    KEYS = {"alt": 0x12, "ctrl": 0x11, "shift": 0x10, "Return": 0x0D, "Escape": 0x1B}
    KEYS |= {"Tab": 0x09, "Down": 0x28, "F4": 0x73, "win": 0x5B}
    # Windows wants to know it for these keys.
    EXTENDED = {"Down", "win"}
    KEY_UP, KEY_EXTENDED = 2, 1

    def prepare(scheme: str) -> dict[str, str]:
        """Choose light or dark, and return the environment for the app."""
        path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as key:
            for name in ("AppsUseLightTheme", "SystemUsesLightTheme"):
                winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, int(scheme == "light"))
        # Minimizes the windows of the computer itself, so that they are not in the pictures.
        press("win+m")
        return dict(os.environ)

    def find_window(pid: int) -> int | None:
        found: list[int] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def check(window: int, _: int) -> bool:
            owner = wintypes.DWORD()
            USER32.GetWindowThreadProcessId(window, ctypes.byref(owner))
            if owner.value == pid and USER32.IsWindowVisible(window):
                title = ctypes.create_unicode_buffer(100)
                USER32.GetWindowTextW(window, title, len(title))
                if title.value.startswith("Cutout"):
                    found.append(window)
            return True

        USER32.EnumWindows(check, 0)
        return found[0] if found else None

    def active_window() -> int:
        return USER32.GetForegroundWindow()

    def place(window: int, width: int, height: int) -> None:
        """Move a window to the corner of the screen and give it a size, including its frame."""
        USER32.SetForegroundWindow(window)
        USER32.MoveWindow(window, 0, 0, width, height, True)

    def content(window: int) -> Box:
        """Return where the window is on the screen, without its frame."""
        size, corner = wintypes.RECT(), wintypes.POINT()
        USER32.GetClientRect(window, ctypes.byref(size))
        USER32.ClientToScreen(window, ctypes.byref(corner))
        return corner.x, corner.y, corner.x + size.right, corner.y + size.bottom

    def press(keys: str) -> None:
        """Press a key together with others, for example ctrl+o."""
        names = keys.split("+")
        for name in names:
            USER32.keybd_event(
                KEYS.get(name) or ord(name.upper()), 0, KEY_EXTENDED * (name in EXTENDED), 0
            )
        for name in reversed(names):
            flags = KEY_UP | KEY_EXTENDED * (name in EXTENDED)
            USER32.keybd_event(KEYS.get(name) or ord(name.upper()), 0, flags, 0)

    def write(text: str) -> None:
        """Type a text on a keyboard with the US layout."""
        for character in text:
            code = USER32.VkKeyScanW(ord(character))
            shift = code & 0x100
            if shift:
                USER32.keybd_event(KEYS["shift"], 0, 0, 0)
            USER32.keybd_event(code & 0xFF, 0, 0, 0)
            USER32.keybd_event(code & 0xFF, 0, KEY_UP, 0)
            if shift:
                USER32.keybd_event(KEYS["shift"], 0, KEY_UP, 0)
            time.sleep(0.01)

    def copied_text() -> str:
        command = ["powershell", "-NoProfile", "-Command", "Get-Clipboard"]
        return subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip()

    def enter_path(path: Path) -> None:
        """Type a path in the file dialog, where the field for it has the focus."""
        write(str(path))

else:

    def run(*command: str | int) -> str:
        words = [str(word) for word in command]
        return subprocess.run(words, capture_output=True, text=True, check=True).stdout

    def prepare(scheme: str) -> dict[str, str]:
        """Return the environment for the app, which makes it light or dark."""
        # With GTK, as in GNOME. Qt then also uses the file dialogs of GTK.
        theme = {"light": "Adwaita", "dark": "Adwaita:dark"}[scheme]
        return {**os.environ, "XDG_CURRENT_DESKTOP": "GNOME", "GTK_THEME": theme}

    def find_window(pid: int) -> int | None:
        command = ["xdotool", "search", "--all", "--onlyvisible", "--pid", str(pid), "--name"]
        # xdotool fails if there is no window yet.
        result = subprocess.run([*command, "^Cutout"], capture_output=True, text=True)
        return int(result.stdout.split()[0]) if result.stdout.strip() else None

    def active_window() -> int:
        return int(run("xdotool", "getactivewindow"))

    def place(window: int, width: int, height: int) -> None:
        """Move a window to the corner of the screen and give it a size."""
        run("xdotool", "windowactivate", "--sync", window)
        run("xdotool", "windowmove", window, 0, 0)
        run("xdotool", "windowsize", window, width, height)

    def content(window: int) -> Box:
        """Return where the window is on the screen, without its frame."""
        # xdotool counts the frame twice.
        lines = run("xwininfo", "-id", window).splitlines()
        values = dict(line.strip().split(":", 1) for line in lines if ":" in line)
        x, y = (int(values[f"Absolute upper-left {axis}"]) for axis in "XY")
        return x, y, x + int(values["Width"]), y + int(values["Height"])

    def press(keys: str) -> None:
        """Press a key together with others, for example ctrl+o."""
        run("xdotool", "key", "--clearmodifiers", keys)

    def write(text: str) -> None:
        """Type a text."""
        run("xdotool", "type", "--delay", 20, text)

    def copied_text() -> str:
        return run("xclip", "-selection", "clipboard", "-out")

    def enter_path(path: Path) -> None:
        """Type a path in the file dialog, after opening the field for it."""
        press("ctrl+l")
        write(str(path))


def wait_until(condition: Callable[[], bool], what: str) -> None:
    deadline = time.monotonic() + TIMEOUT
    while not condition():
        if time.monotonic() > deadline:
            raise SystemExit(f"Still waiting after {TIMEOUT} seconds: {what}")
        time.sleep(0.2)


def read_settings() -> str:
    """Return the content of the file, see model_file.py for its folder."""
    if sys.platform == "win32":
        folder = Path(os.environ["LOCALAPPDATA"]) / "Cutout"
    else:
        base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
        folder = Path(base) / "cutout"
    path = folder / "settings.json"
    return path.read_text() if path.exists() else ""


def draw_photos(folder: Path) -> None:
    """Make a photo, and a folder with another one and a file that is not a photo."""
    # The folder is not the one of the first photo, where the dialog of Windows starts. It would
    # stay open after the path of that one is typed.
    (folder / FOLDER).mkdir()
    for name, background in PHOTOS.items():
        image = Image.new("RGB", (1800, 1200), background)
        draw = ImageDraw.Draw(image)
        draw.ellipse((430, 350, 1270, 850), fill="#5b3420", outline="#2b1d14", width=12)
        draw.ellipse((1210, 500, 1430, 700), fill="#5b3420", outline="#2b1d14", width=12)
        image.save(folder / name)
    (folder / FOLDER / "notes.jpg").write_text("not a photo")


def expect(condition: bool, what: str) -> None:
    if not condition:
        raise SystemExit(f"Expected on the screen: {what}")


def differ(one: Image.Image, other: Image.Image) -> bool:
    """Return whether two pictures of the window differ in more than a detail of a button."""
    difference = ImageChops.difference(one, other).convert("L").point(lambda value: value and 255)
    return difference.histogram()[255] > 1000


class Session:
    """One run of the app."""

    def __init__(self, program: Path, scheme: str, target: Path) -> None:
        self.scheme = scheme
        self.target = target
        self.count = 0
        self.fitted = True
        self.process = subprocess.Popen([program], env=prepare(scheme))
        wait_until(lambda: find_window(self.process.pid) is not None, "the window opens")
        window = find_window(self.process.pid)
        assert window
        self.window = window
        place(window, 960, 680)
        wait_until(lambda: self.photo_height() > MIN_PHOTO_HEIGHT, "the photo area is shown")

    def app(self) -> Image.Image:
        """Return what the window shows, without its frame."""
        return ImageGrab.grab().convert("RGB").crop(content(self.window))

    def settle(self) -> Image.Image:
        """Return what the window shows once it stops changing, as menus and dialogs fade in."""
        last = self.app()
        for _ in range(20):
            time.sleep(0.5)
            now = self.app()
            if now.tobytes() == last.tobytes():
                break
            last = now
        return last

    def save(self, name: str) -> Image.Image:
        """Save a picture of the whole screen, and return what the window shows."""
        shown = self.settle()
        if self.process.poll() is not None:
            raise SystemExit(f"The app ended with code {self.process.returncode}")
        self.count += 1
        path = self.target / f"{self.scheme}-{self.count:02}-{name.replace(' ', '-').lower()}.png"
        ImageGrab.grab().save(path)
        print(path, flush=True)
        return shown

    def photo_height(self) -> int:
        """Measure the area for the photo at its right edge, where the photo can cover the gray."""
        shown = self.app()
        colors = (PHOTO_AREA[self.scheme], *PHOTOS.values())
        # A few pixels away from the edge, because Windows 11 rounds the corners of the window.
        column = [shown.getpixel((shown.width - 5, y)) in colors for y in range(shown.height)]
        return max((len(list(run)) for inside, run in groupby(column) if inside), default=0)

    def shows(self, color: Color) -> bool:
        """Return whether a color covers a visible part of the window."""
        shown = self.settle()
        colors = shown.getcolors(shown.width * shown.height) or []
        return any(count > 1000 and found == color for count, found in colors)

    def choose(self, command: str) -> None:
        """Choose a command in its menu with the keyboard."""
        (menu,) = (letter for letter, commands in MENUS.items() if command in commands)
        press(f"alt+{menu}")
        self.settle()
        # The keys skip commands that are not available.
        available = [name for name in MENUS[menu] if name != "Zoom out" or not self.fitted]
        for _ in range(available.index(command) + 1):
            press("Down")
            time.sleep(0.1)
        self.save(f"menu-{command}")
        press("Return")
        if command in ("Zoom in", "Zoom out", "Fit", "100%"):
            self.fitted = command in ("Zoom out", "Fit")

    def open(self, command: str, path: Path) -> None:
        """Open photos with one of the two file dialogs."""
        self.choose(command)
        wait_until(lambda: active_window() != self.window, "the file dialog opens")
        time.sleep(1)
        enter_path(path)
        self.save(command)
        for _ in range(3):
            # The first time can also only close the suggestions.
            press("Return")
            time.sleep(2)
            if active_window() == self.window:
                return
        raise SystemExit("The file dialog stays open")

    def use(self, photos: Path) -> None:
        """Use all commands that work without the cutout model."""
        beetle, moth = PHOTOS.values()
        # A dialog makes the rest of the window darker.
        gray = PHOTO_AREA[self.scheme]
        self.save("empty")
        # The check asks the real GitHub. The dialog opens whatever comes out of it.
        for command in ("Get the model", "Check for updates", "About"):
            self.choose(command)
            expect(not self.shows(gray), f"the dialog of {command}")
            self.save(command)
            press("Escape")
            expect(self.shows(gray), "no dialog")

        # It is on in the first run, and the second one starts with what the first one has saved.
        self.choose("Check for updates at start")
        checks = json.dumps(self.scheme != "light")
        wait_until(lambda: checks in read_settings(), f"the settings say {checks}")

        self.open("Add photos", photos / "beetle.png")
        expect(self.shows(beetle), "the beetle")
        self.save("photo")
        self.open("Add folder", photos / FOLDER)
        self.save("photos")

        checkered = self.settle()
        self.choose("Background")
        # The first one is already chosen.
        press("Down")
        press("Down")
        self.save("menu-Black")
        press("Return")
        # Without a cutout, only the choice above the photo shows it.
        expect(self.settle() != checkered, "the black background")

        fitted = self.settle()
        self.choose("100%")
        expect(differ(self.settle(), fitted), "a larger photo")
        self.save("100%")
        self.choose("Fit")
        expect(not differ(self.settle(), fitted), "the whole photo")
        self.choose("Zoom in")
        expect(differ(self.settle(), fitted), "a larger photo")
        self.save("Zoom in")
        self.choose("Zoom out")
        expect(not differ(self.settle(), fitted), "the whole photo again")
        # Without this, the photo would keep its size in the smaller window below.
        self.choose("Fit")
        self.choose("Next photo")
        expect(self.shows(moth) and not self.shows(beetle), "the moth")
        self.choose("Previous photo")
        expect(self.shows(beetle) and not self.shows(moth), "the beetle again")

        self.choose("Copy filename")
        wait_until(lambda: copied_text() == "beetle.png", "the filename is copied")
        self.choose("Show in file manager")
        wait_until(lambda: active_window() != self.window, "the file manager opens")
        # It loads its content after that.
        time.sleep(5)
        self.save("Show in file manager")
        press("alt+F4")
        wait_until(lambda: active_window() == self.window, "the file manager closes")

        place(self.window, 100, 100)
        self.save("smallest")
        self.check_photo_height()
        self.choose("Next failed photo")
        expect(not self.shows(beetle), "the message about the failed photo")
        self.save("smallest-failed")
        self.check_photo_height()

        self.choose("Clear list")
        expect(not self.shows(gray), "the question before the list is cleared")
        self.save("Clear list")
        # Cancel has the focus.
        press("Tab")
        press("Return")
        expect(self.shows(gray) and not self.shows(beetle), "an empty list")
        self.save("cleared")
        self.choose("Quit")
        code = self.process.wait(TIMEOUT)
        if code != 0:
            raise SystemExit(f"The app ended with code {code}")

    def check_photo_height(self) -> None:
        left, top, right, bottom = content(self.window)
        height = self.photo_height()
        print(
            f"The photo is {height} high in a window of {right - left} x {bottom - top}", flush=True
        )
        if height < MIN_PHOTO_HEIGHT:
            raise SystemExit(f"The photo has to be at least {MIN_PHOTO_HEIGHT} high")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path)
    parser.add_argument("target", type=Path, help="folder for the pictures")
    options = parser.parse_args()
    options.target.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        photos = Path(folder).resolve()
        draw_photos(photos)
        for scheme in PHOTO_AREA:
            session = Session(options.program.resolve(), scheme, options.target)
            try:
                session.use(photos)
            except BaseException:
                ImageGrab.grab().save(options.target / f"{scheme}-stopped.png")
                raise
            finally:
                session.process.kill()


if __name__ == "__main__":
    main()
