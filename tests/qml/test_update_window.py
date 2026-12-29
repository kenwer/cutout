"""Look for updates with the main window, using real input events and a local server."""

import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from itertools import pairwise
from pathlib import Path

import pytest
from fake_engine import FakeEngine
from main_window import (
    MenuBar,
    available_actions,
    click_button,
    find_button,
    open_window,
    visible_items,
    visible_texts,
)
from model_server import ModelServer, no_installer, run_server
from PySide6.QtCore import QObject, QPointF, Qt, QUrl, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot
from releases import feed, release, updates_from

from cutout.core.settings import SETTINGS_NAME, Settings, load_settings
from cutout.viewmodels import SessionViewModel, UpdateViewModel

Key = Qt.Key
Phase = UpdateViewModel.Phase
TESTS = Path(__file__).parent.parent
CHECK = "Check for updates..."
CHECK_AT_START = "Check for updates at start"
STATUS = "Version 0.4.0 is available"
AVAILABLE = "Cutout 0.4.0 is available"
FAILED = "The check for updates failed"
PAGE = "https://github.com/kenwer/cutout/releases"


class Browser(QObject):
    """Gets the addresses that the app opens."""

    def __init__(self) -> None:
        super().__init__()
        self.opened: list[str] = []

    @Slot(QUrl)
    def open(self, url: QUrl) -> None:
        self.opened.append(url.toString())


class Setup:
    """The main window with a server that has the releases."""

    def __init__(self, qtbot: QtBot, folder: Path, server: ModelServer) -> None:
        self.qtbot = qtbot
        self.server = server
        self.folder = folder / "data"
        self.updates = updates_from(server.url, self.folder)
        self.session = SessionViewModel(FakeEngine, no_installer())
        self.window, self.close = open_window(self.session, self.updates)
        self.menus = MenuBar(qtbot, self.window)
        qtbot.waitUntil(self.window.isExposed)

    def wait(self, text: str, *, visible: bool = True) -> None:
        self.qtbot.waitUntil(lambda: (text in visible_texts(self.window)) is visible)

    def wait_for(self, phase: UpdateViewModel.Phase) -> None:
        self.qtbot.waitUntil(lambda: self.updates.property("phase") == phase)

    def check(self) -> None:
        self.menus.choose("&Help", CHECK)

    def wait_for_focus(self, text: str) -> None:
        def has_focus() -> bool:
            item = self.window.activeFocusItem()
            return bool(item) and item.property("text") == text and item.property("visualFocus")

        self.qtbot.waitUntil(has_focus)

    def dialog_is_open(self) -> bool:
        return CHECK not in available_actions(self.window)

    def notes(self) -> QQuickItem:
        (area,) = (item for item in visible_items(self.window) if item.inherits("QQuickTextEdit"))
        return area


@pytest.fixture
def setup(qtbot: QtBot, tmp_path: Path) -> Iterator[Setup]:
    with run_server() as server:
        server.content = feed()
        setup = Setup(qtbot, tmp_path, server)
        yield setup
        server.go_on.set()
        setup.close()


@pytest.fixture
def browser() -> Iterator[Browser]:
    browser = Browser()
    schemes = ("https", "http", "file")
    # The type stub asks for bytes, which PySide does not accept.
    set_handler: Callable[[str, QObject, str], None] = getattr(QDesktopServices, "setUrlHandler")  # noqa: B009
    for scheme in schemes:
        set_handler(scheme, browser, "open")
    yield browser
    for scheme in schemes:
        QDesktopServices.unsetUrlHandler(scheme)


def test_no_newer_version(setup: Setup) -> None:
    setup.server.go_on.clear()
    setup.server.hangs_at_start = True
    setup.check()
    setup.wait("Looking for a newer version on GitHub")
    setup.wait_for_focus("Close")

    setup.server.go_on.set()

    setup.wait("Version 0.2.0 is the latest one for this computer.")
    setup.wait_for_focus("Close")
    QTest.keyClick(setup.window, Key.Key_Return)
    setup.qtbot.waitUntil(lambda: not setup.dialog_is_open())


def test_a_newer_version_and_its_page(setup: Setup, browser: Browser) -> None:
    setup.server.content = feed(release("0.4.0", "- Four"), release("0.3.0", "- Three"))

    setup.check()

    setup.wait(AVAILABLE)
    text = " ".join(visible_texts(setup.window))
    assert "You have version 0.2.0." in text
    assert "Four" in text and "Three" in text
    setup.wait_for_focus("Download page")
    assert not browser.opened
    QTest.keyClick(setup.window, Key.Key_Return)
    setup.qtbot.waitUntil(lambda: browser.opened == [f"{PAGE}/tag/v0.4.0"])
    setup.qtbot.waitUntil(lambda: not setup.dialog_is_open())


def test_the_check_at_start_only_changes_the_status_line(setup: Setup) -> None:
    setup.server.content = feed(release("0.4.0"))

    setup.updates.check_at_start()

    setup.wait(STATUS)
    assert not setup.dialog_is_open()
    click_button(setup.window, STATUS)
    setup.wait(AVAILABLE)
    QTest.keyClick(setup.window, Key.Key_Escape)
    setup.wait(AVAILABLE, visible=False)
    # Still there, and the server was not asked again.
    setup.wait(STATUS)
    assert len(setup.server.requests) == 1


def test_a_failure_at_start_is_silent(setup: Setup) -> None:
    setup.server.status = 403
    before = visible_texts(setup.window)

    setup.updates.check_at_start()
    setup.wait_for(Phase.Failed)

    setup.qtbot.wait(50)
    assert visible_texts(setup.window) == before
    assert not setup.dialog_is_open()


def test_a_check_that_failed_can_be_repeated(setup: Setup, browser: Browser) -> None:
    setup.server.status = 503
    setup.check()
    setup.wait(FAILED)
    setup.wait("! The server is overloaded or has a problem (HTTP 503).")
    setup.wait_for_focus("Try again")

    setup.server.status = 200
    setup.server.content = feed(release("0.4.0"))
    QTest.keyClick(setup.window, Key.Key_Return)
    setup.wait(AVAILABLE)
    click_button(setup.window, "Not now")
    setup.qtbot.waitUntil(lambda: not setup.dialog_is_open())

    # The version stays known after another failure.
    setup.server.status = 503
    setup.check()
    setup.wait(FAILED)
    click_button(setup.window, "Close")
    setup.qtbot.waitUntil(lambda: not setup.dialog_is_open())
    click_button(setup.window, STATUS)
    setup.wait(AVAILABLE)
    assert not browser.opened


def test_the_page_can_be_opened_after_a_failure(setup: Setup, browser: Browser) -> None:
    setup.server.status = 503
    setup.check()
    setup.wait(FAILED)
    click_button(setup.window, "Download page")
    setup.qtbot.waitUntil(lambda: browser.opened == [PAGE])


def test_closing_the_dialog_does_not_stop_the_check(setup: Setup) -> None:
    setup.server.content = feed(release("0.4.0"))
    setup.server.go_on.clear()
    setup.check()
    setup.wait("Checking for updates")
    QTest.keyClick(setup.window, Key.Key_Escape)
    setup.qtbot.waitUntil(lambda: not setup.dialog_is_open())

    setup.server.go_on.set()

    setup.wait(STATUS)
    assert not setup.dialog_is_open()


def test_the_menu_joins_the_check_at_start(setup: Setup) -> None:
    setup.server.go_on.clear()
    setup.updates.check_at_start()
    setup.check()
    setup.server.go_on.set()
    setup.wait("Version 0.2.0 is the latest one for this computer.")
    assert len(setup.server.requests) == 1


def test_the_check_at_start_can_be_switched_off(setup: Setup) -> None:
    def is_checked() -> bool:
        item = setup.menus.open("&Help")[CHECK_AT_START]
        checked = item.property("checked")
        setup.menus.close_menus()
        return checked

    assert is_checked()
    assert not setup.folder.exists()

    setup.menus.choose("&Help", CHECK_AT_START)

    assert not is_checked()
    assert load_settings(setup.folder) == Settings(check_for_updates=False)
    setup.updates.check_at_start()
    again = updates_from(setup.server.url, setup.folder)
    again.check_at_start()
    assert again.property("phase") == setup.updates.property("phase") == Phase.Idle
    assert not setup.server.requests

    # It can still be done by hand, and be switched on again.
    setup.check()
    setup.wait("Version 0.2.0 is the latest one for this computer.")
    QTest.keyClick(setup.window, Key.Key_Escape)
    setup.qtbot.waitUntil(lambda: not setup.dialog_is_open())
    setup.menus.choose("&Help", CHECK_AT_START)
    assert is_checked()
    assert load_settings(setup.folder) == Settings()


def test_a_setting_that_cannot_be_saved_is_reported(
    setup: Setup, caplog: pytest.LogCaptureFixture
) -> None:
    message = "! The setting could not be saved and is only valid until you close Cutout"
    # A file where the folder should be
    setup.folder.write_text("")

    setup.menus.choose("&Help", CHECK_AT_START)

    setup.wait(message)
    assert not setup.updates.property("checksAtStart")
    assert "Could not save the settings" in caplog.text
    setup.folder.unlink()
    setup.menus.choose("&Help", CHECK_AT_START)
    setup.wait(message, visible=False)


def test_notes_load_nothing_and_only_open_https(setup: Setup, browser: Browser) -> None:
    address = setup.server.url
    file = Path(__file__).as_uri()
    hostile = [
        f'<img src="{address}"> ![x]({address})',
        f'<link rel="stylesheet" href="{address}"><body background="{address}">',
        f"[a]({address}) [b]({file}) <a href='{file}'>c</a> <h1>d</h1>",
        "x" * 5000,
        "- [link](https://127.0.0.1/ok)",
    ]
    setup.server.content = feed(release("0.4.0", "\n\n".join(reversed(hostile))))

    setup.check()
    setup.wait(AVAILABLE)
    setup.window.grabWindow()
    setup.qtbot.wait(100)

    # Only the check itself
    assert len(setup.server.requests) == 1
    area = setup.notes()
    assert area.property("contentWidth") <= area.width()
    # Clicks everywhere
    button, no_key = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    view = area.parentItem().parentItem()
    for y in range(4, int(view.height()), 6):
        for x in range(10, int(view.width()) - 20, 10):
            position = view.mapToScene(QPointF(x, y)).toPoint()
            QTest.mouseClick(setup.window, button, no_key, position)
    assert set(browser.opened) == {"https://127.0.0.1/ok"}
    assert len(setup.server.requests) == 1


def test_the_notes_scroll_with_the_keyboard(setup: Setup) -> None:
    setup.server.content = feed(release("0.4.0", "- Text\n" * 100))
    setup.check()
    setup.wait(AVAILABLE)
    setup.wait_for_focus("Download page")
    view = setup.notes().parentItem().parentItem()
    setup.qtbot.waitUntil(lambda: view.property("contentHeight") > view.height() > 0)

    QTest.keyClick(setup.window, Key.Key_Down)

    assert view.property("contentY") > 0


@pytest.mark.parametrize("result", ["available", "failed", "latest"])
def test_the_dialog_fits_into_the_smallest_window(setup: Setup, result: str) -> None:
    setup.window.resize(setup.window.minimumSize())
    if result == "available":
        setup.server.content = feed(*(release(f"0.4.{n}", "- Text\n" * 50) for n in range(9)))
    elif result == "failed":
        setup.server.status, setup.server.headers = 403, {"X-RateLimit-Remaining": "0"}
    setup.check()
    setup.wait_for(Phase[result.title()])
    texts = {
        "available": ["Not now", "Download page"],
        "failed": ["Close", "Download page", "Try again"],
        "latest": ["Close"],
    }[result]
    setup.wait(texts[-1])
    setup.window.grabWindow()

    boxes: list[tuple[float, float]] = []
    for text in texts:
        button = find_button(setup.window, text)
        corner = button.mapToScene(button.boundingRect().bottomRight())
        assert corner.x() <= setup.window.width() and corner.y() <= setup.window.height()
        assert button.width() >= button.implicitWidth()
        boxes.append((corner.x() - button.width(), corner.x()))
    boxes.sort()
    assert all(end <= start for (_, end), (start, _) in pairwise(boxes))
    if result == "available":
        assert setup.notes().parentItem().parentItem().height() >= 100


def test_the_status_line_fits_into_the_smallest_window(setup: Setup, tmp_path: Path) -> None:
    setup.window.resize(setup.window.minimumSize())
    setup.server.content = feed(release("0.4.0"))
    (tmp_path / "notes.jpg").write_text("not a photo")
    missing = [QUrl.fromLocalFile(tmp_path / f"a long name {n}.jpg") for n in range(100)]
    setup.session.open(missing)
    setup.qtbot.waitUntil(lambda: setup.session.property("failedCount") > 0)
    setup.updates.check_at_start()
    setup.wait(STATUS)
    setup.window.grabWindow()

    button = find_button(setup.window, STATUS)
    assert button.width() >= button.implicitWidth()
    assert button.mapToScene(button.boundingRect().topRight()).x() <= setup.window.width()


# The code of the real app with a local server, another folder and a fake engine.
APP_SCRIPT = """
import sys
from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication
sys.path.insert(0, sys.argv[1])
import conftest
from cutout import app
from cutout.viewmodels import UpdateViewModel
from fake_engine import FakeEngine
from main_window import visible_texts

url, folder, text = sys.argv[2:]
app.FEED_URL = url
app.data_dir = lambda: Path(folder)
app.load_model = FakeEngine
app.version = lambda name: "0.2.0"
app.installer_name = lambda: "Cutout-linux-x86_64.AppImage"

class Updates(UpdateViewModel):
    def check_at_start(self):
        super().check_at_start()
        self.timer = QTimer(interval=20, timeout=self.act)
        self.timer.start()

    def act(self):
        [window] = QGuiApplication.topLevelWindows()
        if window.isExposed() and text in visible_texts(window):
            print("closing", self.property("phase"), flush=True)
            self.timer.stop()
            window.close()

app.UpdateViewModel = Updates
sys.argv = sys.argv[:1]
sys.exit(app.main())
"""


def run_app(server: ModelServer, folder: Path, text: str) -> list[str]:
    """Run the app until a text is in its window."""
    home = {name: str(folder) for name in ("HOME", "LOCALAPPDATA", "XDG_DATA_HOME")}
    result = subprocess.run(
        [sys.executable, "-c", APP_SCRIPT, TESTS, server.url, folder / "data", text],
        env=os.environ | home,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    errors = [line for line in result.stderr.splitlines() if "font family" not in line]
    assert errors == []
    return result.stdout.splitlines()


def test_a_server_that_hangs_delays_neither_the_window_nor_closing(tmp_path: Path) -> None:
    with run_server() as server:
        server.go_on.clear()
        server.hangs_at_start = True
        start = time.monotonic()

        assert run_app(server, tmp_path, "No photos") == [f"closing {Phase.Checking.value}"]

        # The app gives up after 30 seconds, and the server too.
        assert time.monotonic() - start < 15


def test_the_app_checks_at_start(tmp_path: Path) -> None:
    with run_server() as server:
        server.content = feed(release("0.4.0"))

        assert run_app(server, tmp_path, STATUS) == [f"closing {Phase.Available.value}"]

        assert len(server.requests) == 1
        assert not (tmp_path / "data" / SETTINGS_NAME).exists()
