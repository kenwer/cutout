"""Use the main window with real input events.

Most of these tests do not depend on the pixel ratio, and also pass on a real screen and graphics
card: QT_QPA_PLATFORM=cocoa QT_QUICK_BACKEND=rhi uv run pytest tests/qml -k "not high_dpi"
"""

import os
import subprocess
import sys
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from itertools import pairwise
from math import ceil
from pathlib import Path

import numpy as np
import pytest
from fake_engine import FakeEngine, PausedEngine
from main_window import (
    MenuBar,
    background_box,
    choose_background,
    exporter_of,
    open_backgrounds,
    open_dialogs,
)
from model_server import no_installer
from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QMetaObject,
    QMetaType,
    QMimeData,
    QObject,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    Qt,
    QUrl,
)
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QGuiApplication,
    QImage,
    QInputDevice,
    QKeyEvent,
    QNativeGestureEvent,
    QPointingDevice,
    QWheelEvent,
    QWindow,
)
from PySide6.QtQml import QQmlExpression, QQmlProperty, qmlContext
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot
from releases import no_updates

from cutout.app import load_window
from cutout.core.cutout_engine import CutoutEngine
from cutout.core.model_file import ModelMissingError
from cutout.core.tiles import MAX_TILE_SIDE
from cutout.viewmodels import SessionViewModel, ViewTransformModel

Message = SessionViewModel.Message
POINTER = QPointF(500, 250)
NO_BUTTON = Qt.MouseButton.NoButton
NO_KEY = Qt.KeyboardModifier.NoModifier
# Larger than the limit of every graphics card, which is 32768 on the best ones
WIDE = (40000, 101)


@dataclass
class Main:
    """The main window and the objects behind it."""

    window: QQuickWindow
    session: SessionViewModel
    view: ViewTransformModel

    def photo_point(self, position: QPointF) -> tuple[float, float]:
        """Return the photo point at a position in the window."""
        point = position - self.view.property("viewport").topLeft()
        scale = self.view.property("scale")
        return (
            (point.x() - self.view.property("offsetX")) / scale,
            (point.y() - self.view.property("offsetY")) / scale,
        )

    def percent(self) -> float:
        return self.view.property("scale") * self.window.effectiveDevicePixelRatio() * 100


def color(image: QImage, x: int, y: int) -> tuple[int, int, int]:
    pixel = image.pixelColor(x, y)
    return pixel.red(), pixel.green(), pixel.blue()


type OpenWindow = Callable[[Callable[[], CutoutEngine]], Main]


@pytest.fixture
def open_window(qtbot: QtBot) -> Iterator[OpenWindow]:
    """Open the window with an engine, and close it at the end."""
    opened: list[Callable[[], None]] = []

    def open_with(load: Callable[[], CutoutEngine]) -> Main:
        session = SessionViewModel(load, no_installer())
        updates = no_updates()
        engine = load_window(session, updates)
        window = engine.rootObjects()[0]
        assert isinstance(window, QQuickWindow)
        view = window.findChild(ViewTransformModel)
        assert view

        def close() -> None:
            window.close()
            session.stop()
            updates.stop()
            engine.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

        opened.append(close)
        session.loadModel()
        qtbot.waitUntil(window.isExposed)
        return Main(window, session, view)

    yield open_with
    for close in opened:
        close()


def model_missing() -> CutoutEngine:
    raise ModelMissingError("The cutout model is missing")


@pytest.fixture
def main(open_window: OpenWindow) -> Main:
    """The window without a model, so that it shows the originals."""
    return open_window(model_missing)


def write_photo(path: Path, width: int, height: int) -> Path:
    """Write a photo in which the color of every pixel tells its position."""
    row = bytearray(width * 3)
    row[0::3] = bytes(x % 256 for x in range(width))
    row[1::3] = bytes(x // 256 for x in range(width))
    rows = bytearray()
    for y in range(height):
        row[2::3] = bytes([y % 256]) * width
        rows += row
    image = QImage(bytes(rows), width, height, width * 3, QImage.Format.Format_RGB888)
    assert image.save(str(path))
    return path


def open_photo(qtbot: QtBot, main: Main, path: Path) -> None:
    main.session.open([QUrl.fromLocalFile(path)])
    main.session.select(main.session.property("count") - 1)
    wait_for(qtbot, main, hasImage=True)


def wait_for(qtbot: QtBot, main: Main, **expected: object) -> None:
    def reached() -> bool:
        return all(main.session.property(name) == value for name, value in expected.items())

    qtbot.waitUntil(reached, timeout=10_000)


@pytest.fixture
def large(qtbot: QtBot, main: Main, tmp_path: Path) -> Main:
    open_photo(qtbot, main, write_photo(tmp_path / "large.png", 5000, 3000))
    return main


def press(main: Main, key: Qt.Key) -> None:
    QTest.keyClick(main.window, key, Qt.KeyboardModifier.ControlModifier)


def scroll(main: Main, pixels: QPoint, angle: QPoint, key: Qt.KeyboardModifier = NO_KEY) -> None:
    phase = Qt.ScrollPhase.NoScrollPhase
    position = main.window.mapToGlobal(POINTER)
    event = QWheelEvent(POINTER, position, pixels, angle, NO_BUTTON, key, phase, False)
    QCoreApplication.sendEvent(main.window, event)


def pinch(main: Main, *factors: float) -> None:
    device = QPointingDevice(
        "trackpad",
        1,
        QInputDevice.DeviceType.TouchPad,
        QPointingDevice.PointerType.Finger,
        QInputDevice.Capability.Position,
        2,
        0,
    )
    gesture = Qt.NativeGestureType
    steps = [(gesture.BeginNativeGesture, 0.0)]
    steps += [(gesture.ZoomNativeGesture, factor - 1) for factor in factors]
    steps += [(gesture.EndNativeGesture, 0.0)]
    position = main.window.mapToGlobal(POINTER)
    for kind, value in steps:
        event = QNativeGestureEvent(kind, device, 2, POINTER, POINTER, position, value, QPointF())
        QCoreApplication.sendEvent(main.window, event)


def test_shortcuts_switch_between_fit_and_actual_size(large: Main) -> None:
    fitted = large.percent()
    assert fitted < 100

    press(large, Qt.Key.Key_1)
    assert large.percent() == pytest.approx(100)
    press(large, Qt.Key.Key_0)
    assert large.percent() == pytest.approx(fitted)


def test_buttons_switch_between_fit_and_actual_size(large: Main) -> None:
    fitted = large.percent()

    click_button(large, "100%")
    assert large.percent() == pytest.approx(100)
    click_button(large, "Fit")
    assert large.percent() == pytest.approx(fitted)


def click_button(main: Main, text: str) -> None:
    QTest.mouseClick(main.window, Qt.MouseButton.LeftButton, NO_KEY, center_of(main, text))


def center_of(main: Main, text: str) -> QPoint:
    button = find_button(main, text)
    return button.mapToScene(QPointF(button.width() / 2, button.height() / 2)).toPoint()


def find_button(main: Main, text: str) -> QQuickItem:
    (button,) = (
        item
        for item in main.window.findChildren(QQuickItem)
        if item.isVisible()
        and item.property("text") == text
        and item.inherits("QQuickAbstractButton")
    )
    return button


def test_mouse_wheel_zooms_around_the_pointer(large: Main) -> None:
    press(large, Qt.Key.Key_1)
    before = large.photo_point(POINTER)

    scroll(large, QPoint(), QPoint(0, 120))

    assert large.percent() == pytest.approx(125)
    assert large.photo_point(POINTER) == pytest.approx(before, abs=1)


def test_buttons_and_keys_zoom_around_the_center(large: Main) -> None:
    press(large, Qt.Key.Key_1)
    viewport = large.view.property("viewport")
    before = large.photo_point(viewport.center())

    click_button(large, "+")
    assert large.percent() == pytest.approx(125)
    press(large, Qt.Key.Key_Equal)
    press(large, Qt.Key.Key_Plus)
    assert large.percent() == pytest.approx(100 * 1.25**3)
    assert large.photo_point(viewport.center()) == pytest.approx(before, abs=1)
    press(large, Qt.Key.Key_Minus)
    click_button(large, "\u2212")
    assert large.percent() == pytest.approx(125)


def test_zoom_buttons_are_gray_at_the_limits(large: Main) -> None:
    assert not find_button(large, "\u2212").isEnabled()
    for _ in range(30):
        press(large, Qt.Key.Key_Plus)

    assert large.percent() == pytest.approx(800)
    assert not find_button(large, "+").isEnabled()
    assert find_button(large, "\u2212").isEnabled()


def test_trackpad_pans_and_zooms_with_the_zoom_key(large: Main) -> None:
    press(large, Qt.Key.Key_1)
    x, y = large.view.property("offsetX"), large.view.property("offsetY")

    scroll(large, QPoint(12, 0), QPoint(24, 0))
    scroll(large, QPoint(0, -8), QPoint(0, -16))

    assert large.view.property("offsetX") == pytest.approx(x + 12)
    assert large.view.property("offsetY") == pytest.approx(y - 8)
    scroll(large, QPoint(0, 60), QPoint(0, 120), Qt.KeyboardModifier.ControlModifier)
    assert large.percent() == pytest.approx(125)


def test_pinch_zooms_around_the_pointer(large: Main) -> None:
    press(large, Qt.Key.Key_1)
    before = large.photo_point(POINTER)

    # A second gesture must continue from the zoom of the first one.
    pinch(large, 1.2, 1.25)
    pinch(large, 1.5, 0.5)

    assert large.percent() == pytest.approx(112.5)
    assert large.photo_point(POINTER) == pytest.approx(before, abs=1)


def test_drag_moves_the_photo(large: Main) -> None:
    press(large, Qt.Key.Key_1)
    start = POINTER.toPoint()
    end = start + QPoint(-90, 60)
    before = large.photo_point(POINTER)

    QTest.mousePress(large.window, Qt.MouseButton.LeftButton, NO_KEY, start)
    for step in range(1, 11):
        QTest.mouseMove(large.window, start + QPoint(-9, 6) * step)
    QTest.mouseRelease(large.window, Qt.MouseButton.LeftButton, NO_KEY, end)

    # The photo point stays under the pointer, except for the distance that starts a drag.
    ratio = large.window.effectiveDevicePixelRatio()
    after = large.photo_point(QPointF(end))
    assert after == pytest.approx(before, abs=12 * ratio)


def drop(main: Main, data: QMimeData) -> None:
    action, button = Qt.DropAction.CopyAction, Qt.MouseButton.LeftButton
    enter = QDragEnterEvent(POINTER, action, data, button, NO_KEY)
    QCoreApplication.sendEvent(main.window, enter)
    assert enter.isAccepted()
    event = QDropEvent(POINTER, Qt.DropAction.MoveAction | action, data, button, NO_KEY)
    event.setDropAction(Qt.DropAction.MoveAction)
    event.ignore()
    QCoreApplication.sendEvent(main.window, event)
    # Otherwise the icons fly back to Finder, or the other app believes that the files were moved.
    assert event.isAccepted()
    assert event.dropAction() is action


def test_photos_can_be_dropped_on_the_window(qtbot: QtBot, main: Main, tmp_path: Path) -> None:
    paths = [write_photo(tmp_path / name, 20, 10) for name in ("a.png", "b.png")]
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(path) for path in paths])

    drop(main, data)

    wait_for(qtbot, main, count=2, currentName="a.png", hasImage=True)
    assert main.session.property("photoFolder") == QUrl.fromLocalFile(tmp_path)


class CountingMimeData(QMimeData):
    """Counts how often its files are read, which is slow in a drag of another app."""

    reads = 0

    def retrieveData(self, mimetype: str, preferredType: QMetaType | QMetaType.Type) -> object:
        self.reads += 1
        return super().retrieveData(mimetype, preferredType)


def test_a_drop_reads_its_files_only_once(main: Main, tmp_path: Path) -> None:
    def reads(count: int) -> int:
        data = CountingMimeData()
        data.setUrls(urls([tmp_path / f"{number}.png" for number in range(count)]))
        drop(main, data)
        assert main.session.property("count") == count
        return data.reads

    assert reads(1) == reads(50) > 0


def visible_texts(main: Main) -> list[str]:
    return [item.property("text") for item in visible_items(main) if item.property("text")]


def visible_items(main: Main) -> Iterator[QQuickItem]:
    return items_in(main.window.contentItem())


def items_in(root: QQuickItem) -> Iterator[QQuickItem]:
    """Yield all visible items, also the rows of a list, which are not children for Qt."""
    items = [root]
    while items:
        item = items.pop()
        if item.isVisible():
            yield item
            items += item.childItems()


def urls(paths: list[Path]) -> list[QUrl]:
    return [QUrl.fromLocalFile(path) for path in paths]


def rows(main: Main) -> dict[str, tuple[int, bool]]:
    """Return the state of each visible row, and whether it is highlighted."""
    return {
        item.property("name"): (item.property("photoState"), item.property("highlighted"))
        for item in visible_items(main)
        if item.property("photoState") is not None
    }


def test_window_shows_why_a_photo_cannot_be_opened(
    qtbot: QtBot, main: Main, tmp_path: Path
) -> None:
    path = tmp_path / "empty.jpg"
    path.touch()

    main.session.open(urls([path]))

    wait_for(qtbot, main, message=Message.Unreadable)
    assert "empty.jpg cannot be opened.\nThe file is empty." in visible_texts(main)
    assert "! Failed" in visible_texts(main)


def test_message_says_that_the_model_is_missing(large: Main) -> None:
    text = "The cutout model is missing.\nPhotos can be viewed, but not cut out."
    assert text in visible_texts(large)


@pytest.fixture
def three(qtbot: QtBot, main: Main, tmp_path: Path) -> Main:
    main.session.open(urls([write_photo(tmp_path / f"{n}.png", 20, 10) for n in range(3)]))
    wait_for(qtbot, main, hasImage=True)
    return main


def current(main: Main) -> int:
    (row,) = (int(name[0]) for name, (_, highlighted) in rows(main).items() if highlighted)
    assert row == main.session.property("currentIndex")
    return row


@pytest.mark.parametrize("focused", ["", "Fit", "Checkered", "0.png"])
def test_up_and_down_change_the_photo_wherever_the_focus_is(three: Main, focused: str) -> None:
    if focused:
        focus(three, focused)

    visited: list[int] = []
    for key in (Qt.Key.Key_Down, Qt.Key.Key_Down, Qt.Key.Key_Down, Qt.Key.Key_Up):
        QTest.keyClick(three.window, key)
        visited.append(current(three))

    assert visited == [1, 2, 2, 1]


def test_a_click_changes_the_photo(three: Main) -> None:
    (row,) = (
        item
        for item in visible_items(three)
        if item.property("photoState") is not None and item.property("name") == "2.png"
    )
    center = row.mapToScene(QPointF(row.width() / 2, row.height() / 2))
    QTest.mouseClick(three.window, Qt.MouseButton.LeftButton, NO_KEY, center.toPoint())
    assert current(three) == 2


def test_clear_list_asks_first(qtbot: QtBot, three: Main) -> None:
    MenuBar(qtbot, three.window).choose("&Edit", "Clear list")
    qtbot.waitUntil(lambda: "Clear the list?" in visible_texts(three))
    # The keys belong to the dialog now.
    QTest.keyClick(three.window, Qt.Key.Key_Down)
    assert three.session.property("currentIndex") == 0

    # "Cancel" has the focus.
    QTest.keyClick(three.window, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: "Clear the list?" not in visible_texts(three))
    assert three.session.property("count") == 3

    MenuBar(qtbot, three.window).choose("&Edit", "Clear list")
    qtbot.waitUntil(lambda: "Clear the list?" in visible_texts(three))
    QTest.keyClick(three.window, Qt.Key.Key_Backtab)
    QTest.keyClick(three.window, Qt.Key.Key_Return)
    wait_for(qtbot, three, count=0, hasImage=False)
    assert "Drop photos or a folder here, or add them in the File menu." in visible_texts(three)
    assert rows(three) == {}


def test_view_stays_usable_and_keeps_its_place_when_the_cutout_arrives(
    qtbot: QtBot, open_window: OpenWindow, tmp_path: Path
) -> None:
    engine = PausedEngine()
    main = open_window(lambda: engine)
    main.session.open(urls([write_photo(tmp_path / "large.png", 5000, 3000)]))
    wait_for(qtbot, main, message=Message.Computing, hasImage=True)
    assert "Computing the cutout" in visible_texts(main)

    press(main, Qt.Key.Key_1)
    scroll(main, QPoint(-30, -20), QPoint(-60, -40))
    before = main.percent(), main.photo_point(POINTER)
    assert before[0] == pytest.approx(100)
    engine.allow(1)

    wait_for(qtbot, main, hasCutout=True)
    assert (main.percent(), main.photo_point(POINTER)) == before


BACKGROUNDS = {
    "Checkered": {(255, 255, 255), (204, 204, 204)},
    "White": {(255, 255, 255)},
    "Black": {(0, 0, 0)},
}
RED = (255, 0, 0)
EXPORT_TITLE = "Export all cutouts as PNG"


def write_dot(path: Path) -> Path:
    """Write a photo with one red pixel. The fake engine removes the others, which are blue."""
    image = QImage(64, 64, QImage.Format.Format_RGB888)
    image.fill("blue")
    image.setPixelColor(40, 40, "red")
    assert image.save(str(path))
    return path


@pytest.fixture
def dots(qtbot: QtBot, open_window: OpenWindow, tmp_path: Path) -> Main:
    """The window with the cutouts of two photos, at 100%."""
    main = open_window(FakeEngine)
    main.session.open(urls([write_dot(tmp_path / f"{number}.png") for number in range(2)]))
    wait_for(qtbot, main, readyCount=2, hasCutout=True)
    press(main, Qt.Key.Key_1)
    return main


def photo_colors(main: Main) -> dict[tuple[int, int], tuple[int, int, int]]:
    """Return the color of each pixel of a photo of 64 x 64 pixels that is shown at 100%."""
    shown = main.window.grabWindow()
    left, top = (round(-value) for value in main.photo_point(QPointF(0, 0)))
    return {(x, y): color(shown, left + x, top + y) for x in range(64) for y in range(64)}


def chosen_background(main: Main) -> str:
    return background_box(main.window).property("displayText")


def background_of(main: Main) -> str:
    """Return the chosen background, after checking that the photo is on it."""
    name = chosen_background(main)
    colors = photo_colors(main)
    assert colors.pop((40, 40)) == RED
    assert set(colors.values()) == BACKGROUNDS[name]
    return name


def shows_original(main: Main) -> bool:
    colors = photo_colors(main)
    assert colors.pop((40, 40)) == RED
    return set(colors.values()) == {(0, 0, 255)}


def test_background_is_chosen_in_the_list_and_with_a_key(qtbot: QtBot, dots: Main) -> None:
    assert background_of(dots) == "Checkered"
    with qtbot.assertNotEmitted(dots.session.imageChanged):
        for name in ("Black", "White", "Checkered"):
            choose_background(qtbot, dots.window, name)
            assert background_of(dots) == name

        visited: list[str] = []
        for _ in range(3):
            QTest.keyClick(dots.window, Qt.Key.Key_B)
            visited.append(background_of(dots))
    assert visited == ["White", "Black", "Checkered"]


def test_view_and_background_stay_for_the_next_photo(
    qtbot: QtBot, open_window: OpenWindow, tmp_path: Path
) -> None:
    main = open_window(FakeEngine)
    paths = [write_photo(tmp_path / f"{number}.png", 3000, 2000) for number in range(2)]
    main.session.open(urls([*paths, write_photo(tmp_path / "2.png", 2000, 3000)]))
    wait_for(qtbot, main, hasCutout=True)
    choose_background(qtbot, main.window, "Black")
    press(main, Qt.Key.Key_1)
    scroll(main, QPoint(), QPoint(0, 120))
    scroll(main, QPoint(-30, 20), QPoint(-60, 40))
    before = main.percent(), main.photo_point(POINTER)
    assert before[0] == pytest.approx(125)

    QTest.keyClick(main.window, Qt.Key.Key_Down)
    wait_for(qtbot, main, currentName="1.png", hasCutout=True)
    assert (main.percent(), main.photo_point(POINTER)) == before

    QTest.keyClick(main.window, Qt.Key.Key_Down)
    wait_for(qtbot, main, currentName="2.png", hasCutout=True)
    fitted = main.percent()
    assert fitted < 100
    press(main, Qt.Key.Key_0)
    assert main.percent() == fitted
    assert chosen_background(main) == "Black"


def focus(main: Main, name: str) -> None:
    (item,) = (
        item
        for item in visible_items(main)
        if (item.inherits("QQuickAbstractButton") or item.inherits("QQuickComboBox"))
        and name in (item.property(key) for key in ("text", "name", "displayText"))
    )
    item.forceActiveFocus()
    assert item.hasActiveFocus()


@pytest.mark.parametrize("focused", ["", "Fit", "0.png", "Checkered", "Show original"])
def test_original_is_shown_while_the_key_is_held(dots: Main, focused: str) -> None:
    if focused:
        focus(dots, focused)
    assert not shows_original(dots)

    QTest.keyPress(dots.window, Qt.Key.Key_O)
    assert shows_original(dots)
    # A held key sends more events, on some systems also releases.
    for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease, QEvent.Type.KeyPress):
        repeated = QKeyEvent(kind, Qt.Key.Key_O, NO_KEY, "o", True)
        QCoreApplication.sendEvent(dots.window, repeated)
        assert shows_original(dots)

    QTest.keyRelease(dots.window, Qt.Key.Key_O)
    assert not shows_original(dots)


def test_original_is_shown_while_the_button_is_held(dots: Main) -> None:
    center = center_of(dots, "Show original")

    QTest.mousePress(dots.window, Qt.MouseButton.LeftButton, NO_KEY, center)
    assert shows_original(dots)
    QTest.mouseRelease(dots.window, Qt.MouseButton.LeftButton, NO_KEY, center)
    assert not shows_original(dots)

    focus(dots, "Show original")
    QTest.keyPress(dots.window, Qt.Key.Key_Space)
    assert shows_original(dots)
    # Moving the focus on also ends it, as the button does not get the release.
    focus(dots, "Fit")
    assert not shows_original(dots)
    QTest.keyRelease(dots.window, Qt.Key.Key_Space)
    assert not shows_original(dots)


def hold(main: Main, how: str) -> None:
    if how == "key":
        QTest.keyPress(main.window, Qt.Key.Key_O)
    else:
        center = center_of(main, "Show original")
        QTest.mousePress(main.window, Qt.MouseButton.LeftButton, NO_KEY, center)
    assert shows_original(main)


def release(main: Main, how: str) -> None:
    if how == "key":
        QTest.keyRelease(main.window, Qt.Key.Key_O)
    else:
        center = center_of(main, "Show original")
        QTest.mouseRelease(main.window, Qt.MouseButton.LeftButton, NO_KEY, center)


@pytest.mark.parametrize("how", ["key", "button"])
def test_original_disappears_when_the_window_loses_the_focus(
    qtbot: QtBot, dots: Main, how: str
) -> None:
    dots.window.requestActivate()
    qtbot.waitUntil(dots.window.isActive)
    hold(dots, how)

    other = QWindow()
    other.show()
    other.requestActivate()
    qtbot.waitUntil(lambda: not dots.window.isActive())
    assert not shows_original(dots)

    # The release went to the other window.
    other.close()
    dots.window.requestActivate()
    qtbot.waitUntil(dots.window.isActive)
    assert not shows_original(dots)
    release(dots, how)
    hold(dots, how)
    release(dots, how)
    assert not shows_original(dots)


@pytest.mark.parametrize("how", ["key", "button"])
def test_keys_belong_to_an_open_dialog(qtbot: QtBot, dots: Main, how: str) -> None:
    hold(dots, how)
    press(dots, Qt.Key.Key_E)
    qtbot.waitUntil(lambda: EXPORT_TITLE in visible_texts(dots))
    assert not root_shows_original(dots)

    release(dots, how)
    QTest.keyClick(dots.window, Qt.Key.Key_B)
    QTest.keyPress(dots.window, Qt.Key.Key_O)
    assert not root_shows_original(dots)
    QTest.keyClick(dots.window, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: EXPORT_TITLE not in visible_texts(dots))
    assert background_of(dots) == "Checkered"
    assert not shows_original(dots)


def root_shows_original(main: Main) -> bool:
    """Tell it without the pixels, which are dimmed while a dialog is open."""
    return main.window.property("showsOriginal")


@pytest.mark.parametrize("how", ["key", "button"])
def test_original_of_the_next_photo_is_shown_while_holding(
    qtbot: QtBot, dots: Main, how: str
) -> None:
    hold(dots, how)
    QTest.keyClick(dots.window, Qt.Key.Key_Down)
    wait_for(qtbot, dots, currentName="1.png", hasCutout=True)
    assert shows_original(dots)

    release(dots, how)
    assert not shows_original(dots)


def test_holding_does_nothing_until_there_is_a_cutout(
    qtbot: QtBot, open_window: OpenWindow, tmp_path: Path
) -> None:
    engine = PausedEngine()
    main = open_window(lambda: engine)
    main.session.open(urls([write_dot(tmp_path / "0.png")]))
    wait_for(qtbot, main, message=Message.Computing, hasImage=True)
    press(main, Qt.Key.Key_1)

    hold(main, "key")
    release(main, "key")
    assert shows_original(main)
    # The cutout does not appear while the original is wanted.
    hold(main, "key")
    engine.allow(1)
    wait_for(qtbot, main, hasCutout=True)
    assert shows_original(main)
    release(main, "key")
    assert not shows_original(main)


def test_original_is_in_the_same_place(
    qtbot: QtBot, open_window: OpenWindow, tmp_path: Path
) -> None:
    main = open_window(FakeEngine)
    # Only the first pixel is removed, so both images look the same everywhere else.
    main.session.open(urls([write_photo(tmp_path / "large.png", 5000, 3000)]))
    wait_for(qtbot, main, hasCutout=True)
    press(main, Qt.Key.Key_1)
    scroll(main, QPoint(), QPoint(0, 60))
    scroll(main, QPoint(-31, 17), QPoint(-62, 34))
    area = main.view.property("viewport").toAlignedRect()
    area = QRect(area.topLeft() * area_ratio(main), area.size() * area_ratio(main))
    cutout = main.window.grabWindow().copy(area)

    QTest.keyPress(main.window, Qt.Key.Key_O)

    assert root_shows_original(main)
    assert main.window.grabWindow().copy(area) == cutout


def area_ratio(main: Main) -> float:
    return main.window.effectiveDevicePixelRatio()


def test_shortcuts_are_shown(dots: Main) -> None:
    assert tooltip(dots, "Show original") == "Show original (hold O)"
    assert tooltip(dots, "Fit").startswith("Fit (")
    assert tooltip(dots, "+").startswith("Zoom in (")
    assert tooltip_of(background_box(dots.window)) == "Next background (B)"


def tooltip(main: Main, text: str) -> str:
    return tooltip_of(find_button(main, text))


def tooltip_of(item: QQuickItem) -> str:
    context = qmlContext(item)
    assert context
    return str(QQmlProperty(item, "ToolTip.text", context).read())


class SoftEngine:
    """Makes the left half of a photo half transparent and removes the right half."""

    def find_object(self, pixels: bytes, size: tuple[int, int]) -> bytes:
        width, height = size
        row = np.zeros(width, np.uint16)
        row[: width // 2] = 128 * 257
        return np.tile(row, height).tobytes()


@pytest.mark.parametrize("steps", [-3, -1, 0, 2, 5])
def test_soft_edges_have_no_fringe(
    qtbot: QtBot, open_window: OpenWindow, tmp_path: Path, steps: int
) -> None:
    """The removed green must not appear at any zoom, and the red has its calculated color."""
    main = open_window(SoftEngine)
    image = QImage(400, 400, QImage.Format.Format_RGB888)
    image.fill(QColor(0, 255, 0))
    for y in range(400):
        for x in range(200):
            image.setPixelColor(x, y, QColor(200, 0, 0))
    path = tmp_path / "soft.png"
    assert image.save(str(path))
    main.session.open(urls([path]))
    wait_for(qtbot, main, hasCutout=True)
    press(main, Qt.Key.Key_1)
    scroll(main, QPoint(), QPoint(0, 120 * steps))
    ratio = main.window.effectiveDevicePixelRatio()
    scale = main.view.property("scale")
    viewport = main.view.property("viewport")
    edge = viewport.x() + main.view.property("offsetX") + 200 * scale
    middle = viewport.y() + main.view.property("offsetY") + 200 * scale

    def row() -> np.ndarray:
        """Return the colors from 20 pixels before the edge of the object to 20 behind it."""
        shown = main.window.grabWindow()
        start = round(edge * ratio) - 20
        colors = [color(shown, start + x, round(middle * ratio)) for x in range(40)]
        return np.array(colors, int)

    choose_background(qtbot, main.window, "White")
    on_white = row()
    choose_background(qtbot, main.window, "Black")
    on_black = row()

    # 128 of 255 is the opacity: 200 * 128 / 255 = 100, and white shines through with 127.
    assert on_white[0] == pytest.approx([227, 127, 127], abs=1)
    assert on_black[0] == pytest.approx([100, 0, 0], abs=1)
    assert on_white[-1].tolist() == [255, 255, 255]
    assert on_black[-1].tolist() == [0, 0, 0]
    # Between them is a mixture of the two and nothing else, so neither green nor a dark line.
    assert (on_black[:, 1:] == 0).all()
    opacity = on_black[:, 0] / 200
    expected = np.outer(opacity, [200, 0, 0]) + np.outer(1 - opacity, [255, 255, 255])
    assert on_white == pytest.approx(expected, abs=3)
    assert (np.diff(on_black[:, 0]) <= 0).all()


def test_failures_are_counted_and_a_click_goes_to_the_next(
    qtbot: QtBot, open_window: OpenWindow, tmp_path: Path
) -> None:
    main = open_window(FakeEngine)
    paths = [write_photo(tmp_path / "0.png", 20, 10), tmp_path / "1.jpg", tmp_path / "2.jpg"]
    main.session.open(urls(paths))
    wait_for(qtbot, main, readyCount=1, failedCount=2)
    assert {"1 of 3 ready", "2 failed"} <= set(visible_texts(main))

    visited: list[int] = []
    for _ in range(3):
        click_button(main, "2 failed")
        visited.append(current(main))

    assert visited == [1, 2, 1]


def test_status_line_tells_how_many_photos_were_added(main: Main) -> None:
    paths = [Path(f"/missing/{number}.png") for number in range(100)]

    main.session.open(urls(paths[:69]))
    assert "Added: 69" in visible_texts(main)
    main.session.open(urls(paths))
    assert "Added: 31. Already in the list: 69" in visible_texts(main)
    main.session.select(5)
    assert not any("Added" in text for text in visible_texts(main))


def test_added_folder_replaces_the_invitation(qtbot: QtBot, main: Main, tmp_path: Path) -> None:
    folder = tmp_path / "photos"
    folder.mkdir()
    write_photo(folder / "a.png", 30, 20)

    invitation = "Drop photos or a folder here, or add them in the File menu."
    assert invitation in visible_texts(main)
    assert "Add folder..." not in visible_texts(main)

    MenuBar(qtbot, main.window).choose("&File", "Add folder...")
    qtbot.waitUntil(lambda: bool(open_dialogs(main.window, "QQuickFolderDialog")))
    (dialog,) = open_dialogs(main.window, "QQuickFolderDialog")
    dialog.setProperty("selectedFolder", QUrl.fromLocalFile(folder))
    QMetaObject.invokeMethod(dialog, "accept")
    qtbot.waitUntil(lambda: "Added: 1" in visible_texts(main))
    assert invitation not in visible_texts(main)

    main.session.open(urls([tmp_path]))
    assert "Folders without readable photos: 1" in visible_texts(main)


@pytest.mark.qt_log_ignore("quickimpl/qml/SideBar.qml.*does not support customization", extend=True)
@pytest.mark.parametrize(
    ("command", "kind", "selection"),
    [
        ("Add photos...", "QQuickFileDialog", "selectedFile"),
        ("Add folder...", "QQuickFolderDialog", "selectedFolder"),
    ],
)
def test_dialogs_start_at_the_last_photos(
    qtbot: QtBot, main: Main, tmp_path: Path, command: str, kind: str, selection: str
) -> None:
    folders = [tmp_path / name for name in ("first", "second")]
    photos: list[Path] = []
    for folder in folders:
        folder.mkdir()
        photos.append(write_photo(folder / "a.png", 30, 20))

    def open_dialog() -> QObject:
        MenuBar(qtbot, main.window).choose("&File", command)
        qtbot.waitUntil(lambda: bool(open_dialogs(main.window, kind)))
        (dialog,) = open_dialogs(main.window, kind)
        return dialog

    main.session.open(urls(photos[:1]))
    dialog = open_dialog()
    assert dialog.property("currentFolder") == QUrl.fromLocalFile(folders[0])
    chosen = photos[0] if command == "Add photos..." else folders[0]
    dialog.setProperty(selection, QUrl.fromLocalFile(chosen))
    QMetaObject.invokeMethod(dialog, "accept")
    qtbot.waitUntil(lambda: not open_dialogs(main.window, kind))
    main.window.requestActivate()

    main.session.open(urls(photos[1:]))
    assert open_dialog().property("currentFolder") == QUrl.fromLocalFile(folders[1])


def rectangle(item: QQuickItem) -> QRectF:
    """Return the place of an item in the window."""
    # Not boundingRect, which is only the place of the letters for a text
    return item.mapRectToScene(QRectF(0, 0, item.width(), item.height()))


def menu_bar_height(main: Main) -> float:
    (bar,) = (item for item in visible_items(main) if item.inherits("QQuickMenuBar"))
    return bar.height()


def current_style() -> str:
    return os.environ.get("QT_QUICK_CONTROLS_STYLE", "")


def test_controls_fit_in_the_smallest_window(
    qtbot: QtBot, open_window: OpenWindow, tmp_path: Path
) -> None:
    main = open_window(FakeEngine)
    size = main.window.minimumSize()
    # The menu bar and buttons of this style are higher.
    height = 430 if current_style() == "FluentWinUI3" else 400
    assert (size.width(), size.height()) == (640, height)
    main.window.resize(size)
    (tmp_path / "1.jpg").touch()
    main.session.open(urls([write_photo(tmp_path / "0.png", 90, 60), tmp_path / "1.jpg"]))
    wait_for(qtbot, main, readyCount=1, failedCount=1, hasCutout=True)
    main.window.grabWindow()

    # With the widest list, the photo has the least space.
    drag_border(main, 400)
    main.window.grabWindow()
    buttons = buttons_that_fit(main)
    assert rectangle(find_button(main, "1 failed")).bottom() <= size.height()
    assert not any(button.property("highlighted") for button in buttons)

    assert photo_height(main) >= 240

    main.session.clear()
    assert not buttons[-1].isEnabled()


def test_controls_fit_in_the_smallest_window_during_an_export(
    qtbot: QtBot, open_window: OpenWindow, tmp_path: Path
) -> None:
    engine = PausedEngine()
    main = open_window(lambda: engine)
    main.window.resize(main.window.minimumSize())
    main.session.open(urls([write_photo(tmp_path / "0.png", 90, 60)]))
    wait_for(qtbot, main, hasImage=True)
    exporter = exporter_of(main.session)
    exporter.chooseFolder(QUrl.fromLocalFile(tmp_path))
    exporter.start(True)
    qtbot.waitUntil(lambda: "Exporting: 0 of 1 done" in visible_texts(main))
    main.window.grabWindow()

    drag_border(main, 400)
    main.window.grabWindow()
    buttons_that_fit(main)
    assert photo_height(main) >= 240
    cancel = find_button(main, "Cancel export")
    assert cancel.property("availableWidth") >= cancel.property("implicitContentWidth")
    place = rectangle(cancel)
    assert place.right() <= main.window.width()
    assert place.bottom() <= main.window.height()
    ratio = main.window.effectiveDevicePixelRatio()
    area = QRectF(place.topLeft() * ratio, place.size() * ratio).toRect()
    button = main.window.grabWindow().copy(area)
    pixels = Counter(
        button.pixelColor(x, y).name() for x in range(area.width()) for y in range(area.height())
    )
    # The rest is its text, and the space around it in the macOS style.
    assert pixels["#d32f2f"] > pixels.total() / 4
    (bar,) = (item for item in visible_items(main) if item.inherits("QQuickProgressBar"))
    assert rectangle(bar).right() <= place.left()
    assert rectangle(bar).bottom() <= main.window.height()
    engine.allow(1)


def photo_height(main: Main) -> float:
    """Return the height of the photo as on a real screen."""
    height = main.view.property("viewport").height()
    if current_style() in ("Fusion", "FluentWinUI3"):
        return height
    # Without a display, the menu bar of macOS is in the window too.
    return height + menu_bar_height(main)


def test_texts_of_menus_are_not_cut(qtbot: QtBot, main: Main) -> None:
    menus = MenuBar(qtbot, main.window)
    context = qmlContext(main.window)
    assert context
    # Wider than the menus of the styles, as with the fonts of some systems
    assert QQmlProperty(main.window, "font.pixelSize", context).write(20)
    for path in (["&File"], ["&Edit"], ["&View", "Background"], ["&Help"]):
        for text, item in menus.open(*path).items():
            assert item.property("availableWidth") >= item.property("implicitContentWidth"), text
        menus.close_menus()


def buttons_that_fit(main: Main) -> list[QQuickItem]:
    """Return the buttons above the photo, and check that nothing there is cut or overlaps."""
    buttons = [find_button(main, text) for text in ("Show original", "\u2212", "+", "Fit", "100%")]
    controls = [background_box(main.window), *buttons]
    (bar,) = (item for item in visible_items(main) if item.inherits("QQuickToolBar"))
    places = [rectangle(item) for item in controls]
    photo = main.view.property("viewport")
    assert rectangle(bar).bottomLeft() == photo.topLeft()
    assert rectangle(bar).width() == photo.width()
    assert all(left.right() <= right.left() for left, right in pairwise(places))
    assert all(rectangle(bar).contains(place) for place in places)
    for button in buttons:
        text = button.property("implicitContentWidth")
        assert button.property("availableWidth") >= text
    return buttons


@pytest.mark.parametrize("style", ["Fusion", "FluentWinUI3"])
def test_controls_fit_with_the_styles_of_other_systems(style: str) -> None:
    tests = "controls_fit_in_the_smallest or texts_of_menus_are_not_cut"
    result = run_again(tests, QT_QUICK_CONTROLS_STYLE=style)
    assert result.returncode == 0, result.stdout


def run_again(test: str, **environment: str) -> subprocess.CompletedProcess[str]:
    """Run a test of this file in another process, for what Qt only reads at the start."""
    command = [sys.executable, "-m", "pytest", __file__, "-q", "-k", test]
    return subprocess.run(
        command,
        env={**os.environ, **environment},
        capture_output=True,
        text=True,
        timeout=100,
    )


def drag_border(main: Main, distance: int) -> None:
    """Move the border between the list and the photo."""
    border = main.view.property("viewport").topLeft().toPoint() + QPoint(-1, 100)
    button = Qt.MouseButton.LeftButton
    QTest.mousePress(main.window, button, NO_KEY, border)
    for step in range(1, 11):
        QTest.mouseMove(main.window, border + QPoint(distance * step // 10, 0))
    QTest.mouseRelease(main.window, button, NO_KEY, border + QPoint(distance, 0))


def test_border_between_list_and_photo_can_be_moved(qtbot: QtBot, three: Main) -> None:
    def photo_left() -> float:
        return three.view.property("viewport").x()

    before = photo_left()
    drag_border(three, 100)
    qtbot.waitUntil(lambda: photo_left() == pytest.approx(before + 100, abs=3))
    moved = photo_left()
    QTest.keyClick(three.window, Qt.Key.Key_Down)
    assert current(three) == 1

    # The list keeps its width in another window size, but it leaves space for the photo.
    three.window.resize(1200, 700)
    qtbot.waitUntil(lambda: three.view.property("viewport").right() == 1200)
    assert photo_left() == moved
    drag_border(three, 700)
    three.window.resize(three.window.minimumSize())
    qtbot.waitUntil(lambda: three.view.property("viewport").right() == 640)
    assert three.view.property("viewport").width() >= 300
    buttons_that_fit(three)


def name_in_status_line(main: Main) -> QQuickItem:
    """Return the text at the left edge below the photo."""
    bottom = main.view.property("viewport").bottom()
    texts = (item for item in visible_items(main) if item.inherits("QQuickLabel"))
    return min(
        (item for item in texts if rectangle(item).top() >= bottom),
        key=lambda item: rectangle(item).left(),
    )


LONG = "Epinephelidae_Epinephelus_merra_NiMic_IDN-Bangka-LHG_2026-10-01_09-24-31_dive_NKM"


def test_status_line_shows_the_name_of_the_current_photo(
    qtbot: QtBot, main: Main, tmp_path: Path
) -> None:
    assert name_in_status_line(main).property("text") == "No photos"
    # Windows does not allow the characters of a tag in a name.
    markup = "&lt;b.png" if sys.platform == "win32" else "<b>b<b>.png"
    names = ["a.png", markup, f"{LONG}07065.png"]
    main.session.open(urls([write_photo(tmp_path / name, 30, 20) for name in names]))

    places = []
    for index, name in enumerate(names):
        main.session.select(index)
        wait_for(qtbot, main, hasImage=True, currentName=name)
        main.window.grabWindow()
        label = name_in_status_line(main)
        assert label.property("text") == name
        context = qmlContext(label)
        assert context
        is_plain = QQmlExpression(context, label, "textFormat === Text.PlainText")
        assert is_plain.evaluate() == (True, False)
        assert not label.property("truncated")
        places.append(main.view.property("viewport"))
    assert places[0] == places[1] == places[2]
    (bar,) = (item for item in visible_items(main) if item.inherits("QQuickToolBar"))
    assert places[0].top() == rectangle(bar).bottom()


def test_name_that_does_not_fit_is_cut_and_has_a_tooltip(
    qtbot: QtBot, main: Main, tmp_path: Path
) -> None:
    main.window.resize(main.window.minimumSize())
    name = f"{LONG}{LONG}07065.png"
    open_photo(qtbot, main, write_photo(tmp_path / name, 30, 20))
    main.session.open(urls([tmp_path / name, tmp_path / "missing.png", tmp_path]))
    wait_for(qtbot, main, failedCount=1)
    main.window.grabWindow()

    label = name_in_status_line(main)
    assert label.property("text") == name
    assert label.property("truncated")
    assert label.property("lineCount") == 1
    assert label.width() >= 200
    line = [
        item
        for item in visible_items(main)
        if item.inherits("QQuickLabel") and rectangle(item).top() >= rectangle(label).top() - 5
    ]
    places = sorted((rectangle(item) for item in line), key=lambda place: place.left())
    assert len(places) >= 3
    assert all(left.right() <= right.left() for left, right in pairwise(places))
    assert places[-1].right() <= main.window.width()

    main.session.open(urls([tmp_path / name, tmp_path / "missing.png"]))
    main.window.grabWindow()
    (message,) = (
        item
        for item in visible_items(main)
        if item.inherits("QQuickLabel") and item.property("text") == "Already in the list: 2"
    )
    assert not message.property("truncated")
    assert label.property("truncated")

    shown = visible_texts(main).count(name)
    QTest.mouseMove(main.window, rectangle(label).center().toPoint())
    qtbot.waitUntil(lambda: visible_texts(main).count(name) == shown + 1)


def test_selected_row_and_photo_area_have_their_colors(
    qtbot: QtBot, main: Main, tmp_path: Path
) -> None:
    (tmp_path / "0.jpg").touch()
    main.session.open(urls([tmp_path / "0.jpg", tmp_path / "1.jpg"]))
    wait_for(qtbot, main, failedCount=2)
    shown = main.window.grabWindow()
    ratio = main.window.effectiveDevicePixelRatio()

    def pixel(place: QRectF) -> str:
        return shown.pixelColor(((place.topLeft() + QPointF(3, 3)) * ratio).toPoint()).name()

    list_items = [item for item in visible_items(main) if item.property("photoState") is not None]
    assert len(list_items) == 2
    for row in list_items:
        selected = row.property("highlighted")
        assert selected is (row.property("name") == "0.jpg")
        context = qmlContext(row)
        assert context
        background, text = (
            QQmlProperty(row, f"palette.{role}", context).read().name()
            for role in (("highlight", "highlightedText") if selected else ("base", "text"))
        )
        assert pixel(rectangle(row)) == background
        labels = [item for item in items_in(row) if item.inherits("QQuickLabel")]
        assert [item.property("color").name() for item in labels] == [text, text]
    # A display is needed to try the dark mode.
    dark = QGuiApplication.styleHints().colorScheme() is Qt.ColorScheme.Dark
    assert pixel(main.view.property("viewport")) == ("#4a4a4a" if dark else "#b4b4b4")


def test_open_list_of_backgrounds_has_the_keys(qtbot: QtBot, three: Main) -> None:
    items = open_backgrounds(qtbot, three.window)
    assert set(items) == set(BACKGROUNDS)

    QTest.keyClick(three.window, Qt.Key.Key_Down)
    assert current(three) == 0
    QTest.keyClick(three.window, Qt.Key.Key_Return)
    assert chosen_background(three) == "White"

    # Then they belong to the photos again.
    QTest.keyClick(three.window, Qt.Key.Key_Down)
    assert current(three) == 1
    assert chosen_background(three) == "White"


def test_long_list_only_creates_the_visible_rows(main: Main) -> None:
    main.session.open(urls([Path(f"/missing/{number}.png") for number in range(1000)]))
    main.window.grabWindow()
    assert 5 < len(rows(main)) < 50
    main.session.select(900)
    main.window.grabWindow()
    assert "900.png" in rows(main)


def test_next_photo_replaces_the_current_one(qtbot: QtBot, large: Main, tmp_path: Path) -> None:
    open_photo(qtbot, large, write_photo(tmp_path / "small.png", 20, 10))
    press(large, Qt.Key.Key_1)
    image = large.window.grabWindow()
    x, y = (round(-value) for value in large.photo_point(QPointF(0, 0)))

    assert color(image, x + 19, y + 9) == (19, 0, 9)
    assert image.pixelColor(x + 20, y + 9) == image.pixelColor(x - 1, y)


@pytest.mark.parametrize("center", [500, MAX_TILE_SIDE, 5 * MAX_TILE_SIDE, WIDE[0] - 500])
def test_actual_size_is_exact_beyond_the_texture_limit(
    qtbot: QtBot, main: Main, tmp_path: Path, center: int
) -> None:
    open_photo(qtbot, main, write_photo(tmp_path / "wide.png", *WIDE))
    press(main, Qt.Key.Key_1)
    ratio = main.window.effectiveDevicePixelRatio()
    main.view.panBy(QPointF((WIDE[0] / 2 - center) / ratio, 0))

    image = main.window.grabWindow()

    # The first pixel that the photo covers completely
    left = ceil(main.view.property("viewport").x() * ratio)
    first, top = main.photo_point(QPointF(left / ratio, 0))
    first, top = round(first), round(-top)
    width = image.width() - left
    assert first < center < first + width
    for y in (0, 50, WIDE[1] - 1):
        pixels = [color(image, left + x, top + y) for x in range(width)]
        expected = [((first + x) % 256, (first + x) // 256, y) for x in range(width)]
        assert pixels == expected


@pytest.mark.parametrize("scale", ["1.5", "2"])
def test_actual_size_is_exact_on_a_high_dpi_screen(scale: str) -> None:
    result = run_again("beyond_the_texture_limit", QT_SCALE_FACTOR=scale)
    assert result.returncode == 0, result.stdout


# Work that hangs, as a model call cannot be interrupted either
CLOSE_SCRIPT = """
import sys, time
from pathlib import Path
from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QGuiApplication
sys.path.insert(0, sys.argv[2])
from cutout import app
from cutout.core import session as core_session
from cutout.viewmodels import SessionViewModel
from fake_engine import FakeEngine

stage, photo = sys.argv[1], sys.argv[3]
ready = lambda session: False

def hang(*_):
    print("started", flush=True)
    time.sleep(60)

if stage == "loading":
    app.load_model = FakeEngine
    core_session.read_image = hang
elif stage == "model":
    app.load_model = hang
elif stage == "computing":
    FakeEngine.find_object = hang
    app.load_model = FakeEngine
else:
    app.load_model = FakeEngine
    ready = lambda session: session.property("hasCutout")

class Session(SessionViewModel):
    def loadModel(self):
        super().loadModel()
        self.open([QUrl.fromLocalFile(photo)])
        self.timer = QTimer(interval=20, timeout=self.close_when_reached)
        self.timer.start()
        self.ticks = 0

    def close_when_reached(self):
        self.ticks += 1
        if ready(self) or (stage != "ready" and self.ticks == 25):
            self.timer.stop()
            print("closed", flush=True)
            QGuiApplication.topLevelWindows()[0].close()

app.SessionViewModel = Session
sys.argv = sys.argv[:1]
sys.exit(app.main())
"""


@pytest.mark.parametrize("stage", ["loading", "model", "computing", "ready"])
def test_window_can_be_closed_at_any_time(tmp_path: Path, stage: str) -> None:
    photo = write_photo(tmp_path / "photo.png", 20, 10)
    tests = str(Path(__file__).parent.parent)
    result = subprocess.run(
        [sys.executable, "-c", CLOSE_SCRIPT, stage, tests, str(photo)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    errors = [line for line in result.stderr.splitlines() if "font family" not in line]
    assert errors == []
    assert result.stdout.split() == (["closed"] if stage == "ready" else ["started", "closed"])
