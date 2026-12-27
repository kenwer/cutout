"""Use the main window with real input events.

Most of these tests do not depend on the pixel ratio, and also pass on a real screen and graphics
card: QT_QPA_PLATFORM=cocoa QT_QUICK_BACKEND=rhi uv run pytest tests/qml -k "not high_dpi"
"""

import os
import subprocess
import sys
import textwrap
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QMimeData,
    QPoint,
    QPointF,
    Qt,
    QUrl,
)
from PySide6.QtGui import (
    QDragEnterEvent,
    QDropEvent,
    QImage,
    QInputDevice,
    QNativeGestureEvent,
    QPointingDevice,
    QWheelEvent,
)
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from cutout.app import QML_DIR
from cutout.core.tiles import MAX_TILE_SIDE
from cutout.viewmodels import PhotoViewModel, ViewTransformModel

State = PhotoViewModel.State
POINTER = QPointF(300, 200)
NO_BUTTON = Qt.MouseButton.NoButton
NO_KEY = Qt.KeyboardModifier.NoModifier
# Larger than the limit of every graphics card, which is 32768 on the best ones
WIDE = (40000, 101)


@dataclass
class Main:
    """The main window and the objects behind it."""

    window: QQuickWindow
    photo: PhotoViewModel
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


@pytest.fixture
def main(qtbot: QtBot) -> Iterator[Main]:
    engine = QQmlApplicationEngine()
    engine.load(QML_DIR / "Main.qml")
    window = engine.rootObjects()[0]
    assert isinstance(window, QQuickWindow)
    photo = window.findChild(PhotoViewModel)
    view = window.findChild(ViewTransformModel)
    assert photo and view
    qtbot.waitUntil(window.isExposed)
    yield Main(window, photo, view)
    window.close()
    engine.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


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
    main.photo.open(QUrl.fromLocalFile(path))
    qtbot.waitUntil(lambda: main.photo.property("state") == State.Ready)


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
    (button,) = (
        item
        for item in main.window.findChildren(QQuickItem)
        if item.property("text") == text and item.inherits("QQuickButton")
    )
    center = button.mapToScene(QPointF(button.width() / 2, button.height() / 2))
    QTest.mouseClick(main.window, Qt.MouseButton.LeftButton, NO_KEY, center.toPoint())


def test_mouse_wheel_zooms_around_the_pointer(large: Main) -> None:
    press(large, Qt.Key.Key_1)
    before = large.photo_point(POINTER)

    scroll(large, QPoint(), QPoint(0, 120))

    assert large.percent() == pytest.approx(125)
    assert large.photo_point(POINTER) == pytest.approx(before, abs=1)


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


def test_photo_can_be_dropped_on_the_window(qtbot: QtBot, main: Main, tmp_path: Path) -> None:
    path = write_photo(tmp_path / "dropped.png", 20, 10)
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(path)])
    action = Qt.DropAction.CopyAction
    button = Qt.MouseButton.LeftButton

    enter = QDragEnterEvent(POINTER, action, data, button, NO_KEY)
    QCoreApplication.sendEvent(main.window, enter)
    assert enter.isAccepted()
    QCoreApplication.sendEvent(main.window, QDropEvent(POINTER, action, data, button, NO_KEY))

    qtbot.waitUntil(lambda: main.photo.property("state") == State.Ready)
    assert main.photo.property("name") == "dropped.png"


def visible_texts(main: Main) -> list[str]:
    items = main.window.findChildren(QQuickItem)
    return [item.property("text") for item in items if item.isVisible() and item.property("text")]


def test_window_shows_why_a_photo_cannot_be_opened(
    qtbot: QtBot, main: Main, tmp_path: Path
) -> None:
    path = tmp_path / "empty.jpg"
    path.touch()

    main.photo.open(QUrl.fromLocalFile(path))

    qtbot.waitUntil(lambda: main.photo.property("state") == State.Failed)
    assert "empty.jpg cannot be opened.\nThe file is empty." in visible_texts(main)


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

    first, top = main.photo_point(QPointF(0, 0))
    first, top = round(first), round(-top)
    assert first < center < first + image.width()
    for y in (0, 50, WIDE[1] - 1):
        pixels = [color(image, x, top + y) for x in range(image.width())]
        expected = [((first + x) % 256, (first + x) // 256, y) for x in range(image.width())]
        assert pixels == expected


@pytest.mark.parametrize("scale", ["1.5", "2"])
def test_actual_size_is_exact_on_a_high_dpi_screen(scale: str) -> None:
    command = [sys.executable, "-m", "pytest", __file__, "-q", "-k", "beyond_the_texture_limit"]
    # Qt only reads the scale when the application starts.
    result = subprocess.run(
        command,
        env={**os.environ, "QT_SCALE_FACTOR": scale},
        capture_output=True,
        text=True,
        timeout=100,
    )
    assert result.returncode == 0, result.stdout


def test_window_can_be_closed_while_a_photo_is_loading() -> None:
    script = """
        import sys, time
        from PySide6.QtCore import QTimer, QUrl
        from PySide6.QtGui import QGuiApplication
        from cutout import app
        from cutout.viewmodels import PhotoViewModel, photo_loader
        from cutout.viewmodels.photo_images import tile_pixels

        def load_slowly(path):
            print("started", flush=True)
            time.sleep(1)
            print("finished", flush=True)
            return tile_pixels(bytes(4), 1, 1)

        def open_and_close():
            window = QGuiApplication.topLevelWindows()[0]
            photo = window.findChild(PhotoViewModel)
            photo.open(QUrl.fromLocalFile("/a.png"))
            photo.open(QUrl.fromLocalFile("/b.png"))
            QTimer.singleShot(300, window.close)

        photo_loader.load_photo = load_slowly
        execute = QGuiApplication.exec
        def exec_with_timer(*args):
            QTimer.singleShot(0, open_and_close)
            return execute()
        QGuiApplication.exec = exec_with_timer
        sys.exit(app.main())
    """
    result = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(script)], capture_output=True, text=True, timeout=30
    )
    assert result.returncode == 0, result.stderr
    assert "Traceback" not in result.stderr
    assert result.stdout.split() in (["started", "finished"], ["started", "finished"] * 2)
