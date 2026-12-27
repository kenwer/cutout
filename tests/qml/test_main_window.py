"""Use the main window with real input events.

Most of these tests do not depend on the pixel ratio, and also pass on a real screen and graphics
card: QT_QPA_PLATFORM=cocoa QT_QUICK_BACKEND=rhi uv run pytest tests/qml -k "not high_dpi"
"""

import os
import subprocess
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from fake_engine import FakeEngine, PausedEngine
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
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from cutout.app import load_window
from cutout.core.cutout_engine import CutoutEngine
from cutout.core.model_file import ModelMissingError
from cutout.core.tiles import MAX_TILE_SIDE
from cutout.viewmodels import SessionViewModel, ViewTransformModel

Message = SessionViewModel.Message
POINTER = QPointF(300, 200)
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
        session = SessionViewModel(load)
        engine = load_window(session)
        window = engine.rootObjects()[0]
        assert isinstance(window, QQuickWindow)
        view = window.findChild(ViewTransformModel)
        assert view

        def close() -> None:
            window.close()
            session.stop()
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
    (button,) = (
        item
        for item in main.window.findChildren(QQuickItem)
        if item.isVisible() and item.property("text") == text and item.inherits("QQuickButton")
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


def test_photos_can_be_dropped_on_the_window(qtbot: QtBot, main: Main, tmp_path: Path) -> None:
    paths = [write_photo(tmp_path / name, 20, 10) for name in ("a.png", "b.png")]
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(path) for path in paths])
    action = Qt.DropAction.CopyAction
    button = Qt.MouseButton.LeftButton

    enter = QDragEnterEvent(POINTER, action, data, button, NO_KEY)
    QCoreApplication.sendEvent(main.window, enter)
    assert enter.isAccepted()
    QCoreApplication.sendEvent(main.window, QDropEvent(POINTER, action, data, button, NO_KEY))

    wait_for(qtbot, main, count=2, currentName="a.png", hasImage=True)


def visible_texts(main: Main) -> list[str]:
    return [item.property("text") for item in visible_items(main) if item.property("text")]


def visible_items(main: Main) -> Iterator[QQuickItem]:
    """Yield all items, also the rows of the list, which are not children in the sense of Qt."""
    items = [main.window.contentItem()]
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


@pytest.mark.parametrize("focus", ["", "Open", "Clear list", "0.png"])
def test_up_and_down_change_the_photo_wherever_the_focus_is(three: Main, focus: str) -> None:
    for item in visible_items(three):
        if focus and focus in (item.property("text"), item.property("name")):
            item.forceActiveFocus()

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
    click_button(three, "Clear list")
    qtbot.waitUntil(lambda: "Clear the list?" in visible_texts(three))
    # The keys belong to the dialog now.
    QTest.keyClick(three.window, Qt.Key.Key_Down)
    assert three.session.property("currentIndex") == 0

    # "Cancel" has the focus.
    QTest.keyClick(three.window, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: "Clear the list?" not in visible_texts(three))
    assert three.session.property("count") == 3

    click_button(three, "Clear list")
    qtbot.waitUntil(lambda: "Clear the list?" in visible_texts(three))
    QTest.keyClick(three.window, Qt.Key.Key_Backtab)
    QTest.keyClick(three.window, Qt.Key.Key_Return)
    wait_for(qtbot, three, count=0, hasImage=False)
    assert "Drop photos here, or open them." in visible_texts(three)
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

    wait_for(qtbot, main, showsCutout=True)
    assert (main.percent(), main.photo_point(POINTER)) == before


def test_cutout_is_shown_on_a_checkerboard(
    qtbot: QtBot, open_window: OpenWindow, tmp_path: Path
) -> None:
    main = open_window(FakeEngine)
    # The fake engine removes every pixel that is black like the first one.
    image = QImage(64, 64, QImage.Format.Format_RGB888)
    image.fill(0)
    image.setPixelColor(40, 40, "red")
    path = tmp_path / "dot.png"
    assert image.save(str(path))
    main.session.open(urls([path]))
    wait_for(qtbot, main, showsCutout=True)
    press(main, Qt.Key.Key_1)

    shown = main.window.grabWindow()

    left, top = (round(-value) for value in main.photo_point(QPointF(0, 0)))
    colors = {color(shown, left + x, top + y) for x in range(64) for y in range(64)}
    assert colors == {(255, 255, 255), (204, 204, 204), (255, 0, 0)}
    assert color(shown, left + 40, top + 40) == (255, 0, 0)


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

    left = round(main.view.property("viewport").x() * ratio)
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
    ready = lambda session: session.property("showsCutout")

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
