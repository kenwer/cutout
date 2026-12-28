"""Use the menus of the main window with real input events.

Without a display the menus are in the window, as on Windows and Linux. What macOS does with them is
only visible in the running app.
"""

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fake_engine import PausedEngine
from main_window import (
    click_button,
    exporter_of,
    find_button,
    model_of,
    open_window,
    visible_items,
    visible_texts,
)
from model_server import no_installer
from PIL import Image
from PySide6.QtCore import QObject, QPointF, Qt, QUrl
from PySide6.QtQml import QQmlProperty, qmlContext
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from cutout.core.cutout_engine import CutoutEngine
from cutout.core.model_file import ModelMissingError
from cutout.viewmodels import BackgroundModel, SessionViewModel, ViewTransformModel

Key = Qt.Key
CTRL = Qt.KeyboardModifier.ControlModifier
SHOW_ORIGINAL = "Show original (hold O)"
NEXT_BACKGROUND = "Next background (B)"
CHOICES = {"Checkered", "White", "Black"}
ALWAYS = {"Open", "Open folder", "Quit", "Background", "About", NEXT_BACKGROUND, *CHOICES}
WITH_PHOTOS = {"Clear list", "Export", "Previous photo", "Next photo", "Fit", "100%"}


class Menus:
    """The main window with its menu bar."""

    def __init__(self, qtbot: QtBot, load: Callable[[], CutoutEngine]) -> None:
        self.session = SessionViewModel(load, no_installer())
        self.window, self.close = open_window(self.session)
        self.session.loadModel()
        self.qtbot = qtbot
        qtbot.waitUntil(self.window.isExposed)

    def find(self, kind: str) -> dict[str, QQuickItem]:
        """Return the visible items of a type by their text."""
        found = (item for item in visible_items(self.window) if item.inherits(kind))
        return {item.property("text"): item for item in found if item.property("text")}

    def click(self, item: QQuickItem) -> None:
        center = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
        button, key = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
        QTest.mouseClick(self.window, button, key, center)

    def open(self, *path: str) -> dict[str, QQuickItem]:
        """Open a menu, or a menu in a menu, and return the items of all open menus."""
        for title in path:
            before = self.find("QQuickMenuItem")
            menus = self.find("QQuickMenuBarItem") | before
            self.click(menus[title])
            self.qtbot.waitUntil(lambda before=before: len(self.items()) > len(before))
            # The items only get their positions with the next frame.
            self.window.grabWindow()
        return self.items()

    def items(self) -> dict[str, QQuickItem]:
        return self.find("QQuickMenuItem")

    def close_menus(self) -> None:
        while self.items():
            QTest.keyClick(self.window, Key.Key_Escape)
            self.qtbot.wait(20)

    def choose(self, *path: str) -> None:
        """Choose a command in the menus, and wait until they are closed."""
        item = self.open(*path[:-1])[path[-1]]
        assert item.isEnabled()
        self.click(item)
        self.qtbot.waitUntil(lambda: not self.items())

    def enabled(self) -> set[str]:
        """Return the available commands of all menus."""
        enabled: set[str] = set()
        for path in (["&File"], ["&Edit"], ["&View", "Background"], ["&Help"]):
            enabled |= {text for text, item in self.open(*path).items() if item.isEnabled()}
            self.close_menus()
        return enabled

    def wait(self, text: str, *, visible: bool = True) -> None:
        self.qtbot.waitUntil(lambda: (text in visible_texts(self.window)) is visible)

    def view(self, name: str) -> object:
        view = self.window.findChild(ViewTransformModel)
        assert view
        return view.property(name)

    def background(self) -> int:
        background = self.window.findChild(BackgroundModel)
        assert background
        return background.property("current")

    def shows_original(self) -> bool:
        return self.window.property("showsOriginal")


@pytest.fixture
def open_menus(qtbot: QtBot) -> Iterator[Callable[[Callable[[], CutoutEngine]], Menus]]:
    opened: list[Menus] = []

    def open_with(load: Callable[[], CutoutEngine]) -> Menus:
        opened.append(Menus(qtbot, load))
        return opened[-1]

    yield open_with
    for menus in opened:
        menus.close()


@pytest.fixture
def engine() -> Iterator[PausedEngine]:
    engine = PausedEngine(allowed=2)
    yield engine
    engine.allow(10)


@pytest.fixture
def menus(
    open_menus: Callable[[Callable[[], CutoutEngine]], Menus], engine: PausedEngine, tmp_path: Path
) -> Menus:
    """The window with two cutouts and one file that is not a photo."""
    menus = open_menus(lambda: engine)
    for name in ("a.png", "b.png"):
        image = Image.new("RGB", (60, 50), "white")
        image.putpixel((3, 2), (255, 0, 0))
        image.save(tmp_path / name)
    (tmp_path / "c.jpg").write_text("not a photo")
    menus.session.open([QUrl.fromLocalFile(tmp_path / name) for name in ("a.png", "b.png")])
    menus.session.open([QUrl.fromLocalFile(tmp_path / "c.jpg")])
    menus.qtbot.waitUntil(lambda: menus.session.property("readyCount") == 2)
    menus.qtbot.waitUntil(lambda: menus.session.property("failedCount") == 1)
    menus.qtbot.waitUntil(lambda: menus.session.property("hasCutout"))
    return menus


def model_missing() -> CutoutEngine:
    raise ModelMissingError("The cutout model is missing")


def test_commands_are_only_available_when_they_can_do_something(
    open_menus: Callable[[Callable[[], CutoutEngine]], Menus],
) -> None:
    menus = open_menus(PausedEngine)

    assert menus.enabled() == ALWAYS


def test_commands_for_photos_are_available_with_photos(menus: Menus) -> None:
    assert menus.enabled() == ALWAYS | WITH_PHOTOS | {SHOW_ORIGINAL, "Next failed photo"}


def test_menus_show_the_shortcuts(menus: Menus) -> None:
    # Not the text of the keys, which depends on the system
    shown: dict[str, object] = {}
    for path in ("&File", "&View"):
        for text, item in menus.open(path).items():
            context = qmlContext(menus.window)
            assert context
            shown[text] = QQmlProperty(item, "action.shortcut", context).read()
        menus.close_menus()
    del shown["Quit"]

    assert {text: key for text, key in shown.items() if key} == {
        "Open": "Ctrl+O",
        "Open folder": "Ctrl+Shift+O",
        "Export": "Ctrl+E",
        "Fit": "Ctrl+0",
        "100%": "Ctrl+1",
        "Previous photo": "Up",
        "Next photo": "Down",
    }


def test_view_menu_changes_the_view_and_the_photo(menus: Menus) -> None:
    fitted = menus.view("scale")
    menus.choose("&View", "100%")
    assert menus.view("scale") != fitted
    menus.choose("&View", "Fit")
    assert menus.view("scale") == fitted

    visited: list[int] = []
    for command in ("Next photo", "Previous photo", "Next failed photo"):
        menus.choose("&View", command)
        visited.append(menus.session.property("currentIndex"))
    assert visited == [1, 0, 2]


def test_background_menu_marks_the_chosen_one(menus: Menus) -> None:
    choice = BackgroundModel.Choice
    # Choosing the same one again keeps it.
    for name in ("Black", "Black", "White"):
        menus.choose("&View", "Background", name)
        assert menus.background() == choice[name].value
        items = menus.open("&View", "Background")
        assert {text for text in CHOICES if items[text].property("checked")} == {name}
        menus.close_menus()

    menus.choose("&View", "Background", NEXT_BACKGROUND)
    assert menus.background() == choice.Black.value


def test_original_stays_until_it_is_chosen_again(menus: Menus) -> None:
    menus.choose("&View", SHOW_ORIGINAL)
    assert menus.shows_original()
    menus.choose("&View", "Next photo")
    assert menus.shows_original()
    assert menus.open("&View")[SHOW_ORIGINAL].property("checked")
    menus.close_menus()

    menus.choose("&View", SHOW_ORIGINAL)
    assert not menus.shows_original()


@pytest.mark.parametrize("how", ["key", "button"])
def test_holding_ends_the_original_of_the_menu(menus: Menus, how: str) -> None:
    menus.choose("&View", SHOW_ORIGINAL)

    if how == "key":
        QTest.keyClick(menus.window, Key.Key_O)
    else:
        click_button(menus.window, "Show original")

    assert not menus.shows_original()


def test_clearing_the_list_ends_the_original(menus: Menus) -> None:
    menus.choose("&View", SHOW_ORIGINAL)
    menus.choose("&Edit", "Clear list")
    menus.wait("Clear the list?")
    QTest.keyClick(menus.window, Key.Key_Backtab)
    QTest.keyClick(menus.window, Key.Key_Return)

    menus.wait("No photos")

    assert not menus.shows_original()


@pytest.mark.parametrize(
    ("path", "title"),
    [
        (["&Edit", "Clear list"], "Clear the list?"),
        (["&File", "Export"], "Export all cutouts as PNG"),
        (["&Help", "About"], "Close"),
    ],
)
def test_no_command_is_available_while_a_dialog_is_open(
    menus: Menus, path: list[str], title: str
) -> None:
    menus.choose(*path)
    menus.wait(title)

    assert available_actions(menus) <= {"Quit", "Select All"}
    for key in (Key.Key_1, Key.Key_O, Key.Key_E):
        QTest.keyClick(menus.window, key, CTRL)
    QTest.keyClick(menus.window, Key.Key_B)
    assert menus.background() == BackgroundModel.Choice.Checkerboard.value
    assert not open_file_dialogs(menus)

    QTest.keyClick(menus.window, Key.Key_Escape)
    menus.wait(title, visible=False)
    menus.qtbot.waitUntil(lambda: "Fit" in available_actions(menus))


def available_actions(menus: Menus) -> set[str]:
    """Return the enabled actions. macOS can choose them although a dialog is open."""
    return {
        action.property("text")
        for action in menus.window.findChildren(QObject)
        if action.inherits("QQuickAction") and action.property("enabled")
    }


def open_file_dialogs(menus: Menus) -> list[QObject]:
    return [
        dialog
        for dialog in menus.window.findChildren(QObject)
        if dialog.inherits("QQuickFileDialog") or dialog.inherits("QQuickFolderDialog")
        if dialog.property("visible")
    ]


# The file dialog that Qt draws without a display does not fit the macOS style.
@pytest.mark.qt_log_ignore("current style does not support customization", extend=True)
@pytest.mark.parametrize("command", ["Open", "Open folder"])
def test_file_dialogs_open_and_block_the_other_commands(menus: Menus, command: str) -> None:
    menus.choose("&File", command)

    menus.qtbot.waitUntil(lambda: len(open_file_dialogs(menus)) == 1)
    assert available_actions(menus) <= {"Quit", "Select All"}
    open_file_dialogs(menus)[0].setProperty("visible", False)
    menus.qtbot.waitUntil(lambda: "Fit" in available_actions(menus))


def test_export_can_be_canceled_in_the_menu(
    menus: Menus, engine: PausedEngine, tmp_path: Path
) -> None:
    path = tmp_path / "d.png"
    Image.new("RGB", (60, 50), "white").save(path)
    menus.session.open([QUrl.fromLocalFile(path)])
    exporter = exporter_of(menus.session)
    target = tmp_path / "export"
    target.mkdir()
    exporter.chooseFolder(QUrl.fromLocalFile(target))
    menus.choose("&File", "Export")
    menus.wait("Export all cutouts as PNG")
    QTest.keyClick(menus.window, Key.Key_Return)
    menus.wait("Exporting: 3 of 4 done")

    assert menus.enabled() & {"Cancel export", "Export", "Clear list"} == {"Cancel export"}
    menus.choose("&File", "Cancel export")

    menus.wait("Export canceled")


def test_model_is_offered_in_the_help_menu(
    open_menus: Callable[[Callable[[], CutoutEngine]], Menus],
) -> None:
    menus = open_menus(model_missing)
    menus.wait("Get the model...")
    assert menus.enabled() == ALWAYS | {"Get the model..."}

    menus.choose("&Help", "Get the model...")

    menus.wait("Get the cutout model")
    assert not model_of(menus.session).property("active")


def test_quit_closes_the_window(menus: Menus) -> None:
    menus.click(menus.open("&File")["Quit"])

    menus.qtbot.waitUntil(lambda: not menus.window.isVisible())


def test_menu_bar_is_above_the_buttons(menus: Menus) -> None:
    bar = menus.find("QQuickMenuBarItem")
    assert set(bar) == {"&File", "&Edit", "&View", "&Help"}
    top = find_button(menus.window, "Open").mapToScene(QPointF(0, 0)).y()
    assert all(item.mapToScene(QPointF(0, item.height())).y() <= top for item in bar.values())
