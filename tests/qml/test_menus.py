"""Use the menus of the main window with real input events.

Without a display the menus are in the window, as on Windows and Linux. What macOS does with them is
only visible in the running app.
"""

import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fake_engine import PausedEngine
from main_window import (
    MenuBar,
    available_actions,
    click,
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
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlProperty, qmlContext
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from cutout.core.cutout_engine import CutoutEngine
from cutout.core.file_manager import Revealed
from cutout.core.model_file import ModelMissingError
from cutout.viewmodels import (
    AppViewModel,
    BackgroundModel,
    SessionViewModel,
    ViewTransformModel,
    session_view_model,
)

Key = Qt.Key
CTRL = Qt.KeyboardModifier.ControlModifier
SHOW_ORIGINAL = "Show original (hold O)"
NEXT_BACKGROUND = "Next background (B)"
PREVIOUS_PHOTO, NEXT_PHOTO = (
    f"{name} photo ({AppViewModel().shortcutText(key)})"
    for name, key in (("Previous", "Up"), ("Next", "Down"))
)
REVEAL = {"darwin": "Reveal in Finder", "win32": "Show in Explorer"}.get(
    sys.platform, "Show in file manager"
)
CHOICES = {"Checkered", "White", "Black"}
ALWAYS = {
    "Add photos...",
    "Add folder...",
    "Quit",
    "Background",
    "Check for updates...",
    "Check for updates at start",
    "About",
    NEXT_BACKGROUND,
    *CHOICES,
}
# The photos are so small that "Fit" already shows them as large as possible.
WITH_PHOTOS = {
    REVEAL,
    "Copy filename",
    "Clear list",
    "Export...",
    PREVIOUS_PHOTO,
    NEXT_PHOTO,
    "Zoom out",
    "Fit",
    "100%",
}


class Menus(MenuBar):
    """The main window with its menu bar."""

    def __init__(self, qtbot: QtBot, load: Callable[[], CutoutEngine]) -> None:
        self.session = SessionViewModel(load, no_installer())
        window, self.close = open_window(self.session)
        super().__init__(qtbot, window)
        self.session.loadModel()
        qtbot.waitUntil(self.window.isExposed)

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
        "Add photos...": "Ctrl+O",
        "Add folder...": "Ctrl+Shift+O",
        "Export...": "Ctrl+E",
        "Zoom in": "Ctrl++",
        "Zoom out": "Ctrl+-",
        "Fit": "Ctrl+0",
        "100%": "Ctrl+1",
    }


def test_commands_have_no_shortcuts_that_dialogs_need(menus: Menus) -> None:
    # The menu bar of macOS would keep keys like the arrows from the dialogs.
    context = qmlContext(menus.window)
    assert context
    shortcuts = {
        QQmlProperty(action, "shortcut", context).read()
        for action in menus.window.findChildren(QObject)
        if action.inherits("QQuickAction")
    }

    # Those outside macOS are numbers of StandardKey.
    named = {shortcut for shortcut in shortcuts if isinstance(shortcut, str) and shortcut}
    assert "Ctrl+O" in named
    assert all(shortcut.startswith("Ctrl+") for shortcut in named)


def test_arrow_keys_move_in_an_open_menu(menus: Menus) -> None:
    menus.open("&File")

    QTest.keyClick(menus.window, Key.Key_Down)
    QTest.keyClick(menus.window, Key.Key_Down)

    chosen = {text for text, item in menus.items().items() if item.property("highlighted")}
    assert chosen == {"Add folder..."}
    assert menus.session.property("currentIndex") == 0


def test_view_menu_changes_the_view_and_the_photo(menus: Menus) -> None:
    fitted = menus.view("scale")
    menus.choose("&View", "100%")
    assert menus.view("scale") != fitted
    menus.choose("&View", "Fit")
    assert menus.view("scale") == fitted
    menus.choose("&View", "Zoom out")
    assert menus.view("scale") != fitted
    menus.choose("&View", "Zoom in")
    assert menus.view("scale") == pytest.approx(fitted)

    visited: list[int] = []
    for command in (NEXT_PHOTO, PREVIOUS_PHOTO, "Next failed photo"):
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
    menus.choose("&View", NEXT_PHOTO)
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
        (["&File", "Export..."], "Export all cutouts as PNG"),
        (["&Help", "About"], "Close"),
        (["&Help", "Check for updates..."], "The check for updates failed"),
    ],
)
def test_no_command_is_available_while_a_dialog_is_open(
    menus: Menus, path: list[str], title: str
) -> None:
    menus.choose(*path)
    menus.wait(title)

    assert available_actions(menus.window) <= {"Quit", "Select All"}
    for key in (Key.Key_1, Key.Key_O, Key.Key_E):
        QTest.keyClick(menus.window, key, CTRL)
    QTest.keyClick(menus.window, Key.Key_B)
    assert menus.background() == BackgroundModel.Choice.Checkerboard.value
    assert not open_file_dialogs(menus)

    QTest.keyClick(menus.window, Key.Key_Escape)
    menus.wait(title, visible=False)
    menus.qtbot.waitUntil(lambda: "Fit" in available_actions(menus.window))


def open_file_dialogs(menus: Menus) -> list[QObject]:
    return [
        dialog
        for dialog in menus.window.findChildren(QObject)
        if dialog.inherits("QQuickFileDialog") or dialog.inherits("QQuickFolderDialog")
        if dialog.property("visible")
    ]


# The file dialog that Qt draws without a display does not fit the macOS style.
@pytest.mark.qt_log_ignore("current style does not support customization", extend=True)
@pytest.mark.parametrize("command", ["Add photos...", "Add folder..."])
def test_file_dialogs_open_and_block_the_other_commands(menus: Menus, command: str) -> None:
    menus.choose("&File", command)

    menus.qtbot.waitUntil(lambda: len(open_file_dialogs(menus)) == 1)
    assert available_actions(menus.window) <= {"Quit", "Select All"}
    open_file_dialogs(menus)[0].setProperty("visible", False)
    menus.qtbot.waitUntil(lambda: "Fit" in available_actions(menus.window))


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
    menus.choose("&File", "Export...")
    menus.wait("Export all cutouts as PNG")
    QTest.keyClick(menus.window, Key.Key_Return)
    menus.wait("Exporting: 3 of 4 done")

    assert menus.enabled() & {"Cancel export", "Export...", "Clear list"} == {"Cancel export"}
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
    click(menus.window, menus.open("&File")["Quit"])

    menus.qtbot.waitUntil(lambda: not menus.window.isVisible())


def test_menu_bar_is_above_the_buttons(menus: Menus) -> None:
    bar = menus.find("QQuickMenuBarItem")
    assert set(bar) == {"&File", "&Edit", "&View", "&Help"}
    top = find_button(menus.window, "Fit").mapToScene(QPointF(0, 0)).y()
    assert all(item.mapToScene(QPointF(0, item.height())).y() <= top for item in bar.values())


def right_click(menus: Menus, photo: str) -> None:
    """Click on a photo of the list with the right button."""
    (row,) = (item for item in visible_items(menus.window) if item.property("name") == photo)
    right_click_at(menus, row.mapToScene(QPointF(row.width() / 2, row.height() / 2)))


def right_click_at(menus: Menus, position: QPointF) -> None:
    button, key = Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier
    QTest.mouseClick(menus.window, button, key, position.toPoint())
    # The items only get their positions with the next frame.
    menus.window.grabWindow()


def test_right_click_opens_a_menu_for_the_photo(
    menus: Menus, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    revealed: list[Path] = []

    def reveal(path: Path) -> Revealed:
        revealed.append(path)
        return Revealed.SELECTED

    monkeypatch.setattr(session_view_model, "reveal", reveal)

    right_click(menus, "b.png")

    assert menus.session.property("currentName") == "b.png"
    assert set(menus.items()) == {REVEAL, "Copy filename", "Clear list"}
    click(menus.window, menus.items()[REVEAL])
    menus.qtbot.waitUntil(lambda: revealed == [tmp_path / "b.png"])
    menus.qtbot.waitUntil(lambda: not menus.items())

    right_click(menus, "a.png")
    click(menus.window, menus.items()["Copy filename"])
    assert QGuiApplication.clipboard().text() == "a.png"
    menus.qtbot.waitUntil(lambda: not menus.items())

    right_click(menus, "a.png")
    click(menus.window, menus.items()["Clear list"])
    menus.wait("Clear the list?")
    assert menus.session.property("count") == 3


def test_right_click_below_the_photos_opens_no_menu(menus: Menus) -> None:
    (row,) = (item for item in visible_items(menus.window) if item.property("name") == "c.jpg")

    right_click_at(menus, row.mapToScene(QPointF(row.width() / 2, row.height() * 2)))
    menus.qtbot.wait(100)

    assert not menus.items()
    assert menus.session.property("currentIndex") == 0


def test_arrow_keys_move_in_the_menu_of_a_photo(menus: Menus) -> None:
    right_click(menus, "b.png")

    QTest.keyClick(menus.window, Key.Key_Down)
    QTest.keyClick(menus.window, Key.Key_Down)

    chosen = {text for text, item in menus.items().items() if item.property("highlighted")}
    assert chosen == {"Copy filename"}
    assert menus.session.property("currentName") == "b.png"


def test_menu_of_a_photo_ends_holding_the_original(menus: Menus) -> None:
    QTest.keyPress(menus.window, Key.Key_O)
    assert menus.shows_original()

    right_click(menus, "a.png")

    assert not menus.shows_original()
    QTest.keyRelease(menus.window, Key.Key_O)


def test_list_cannot_be_cleared_from_its_menu_during_an_export(
    menus: Menus, engine: PausedEngine, tmp_path: Path
) -> None:
    path = tmp_path / "d.png"
    Image.new("RGB", (60, 50), "white").save(path)
    menus.session.open([QUrl.fromLocalFile(path)])
    target = tmp_path / "export"
    target.mkdir()
    exporter = exporter_of(menus.session)
    exporter.chooseFolder(QUrl.fromLocalFile(target))
    exporter.start(True)
    menus.wait("Exporting: 3 of 4 done")

    right_click(menus, "a.png")

    enabled = {text for text, item in menus.items().items() if item.isEnabled()}
    assert enabled == {REVEAL, "Copy filename"}


def test_status_line_says_that_the_file_is_gone(menus: Menus, tmp_path: Path) -> None:
    (tmp_path / "a.png").unlink()

    menus.choose("&Edit", REVEAL)

    menus.wait("! a.png no longer exists")
    menus.choose("&View", NEXT_PHOTO)
    menus.wait("! a.png no longer exists", visible=False)
