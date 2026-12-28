"""Export with the main window, using real input events."""

import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from threading import Event

import pytest
from fake_engine import PausedEngine
from main_window import (
    available_actions,
    click_button,
    exporter_of,
    find_button,
    open_dialogs,
    open_window,
    visible_items,
    visible_texts,
)
from model_server import no_installer
from PIL import Image
from PySide6.QtCore import QMetaObject, Qt, QUrl
from PySide6.QtQml import QQmlExpression, qmlContext
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from cutout.core.exporter import ExportResult, WriteJob
from cutout.viewmodels import ExportViewModel, SessionViewModel

Key = Qt.Key
TESTS = Path(__file__).parent.parent


class Export:
    """The main window with three photos, of which one is not a photo, and an empty folder."""

    def __init__(self, qtbot: QtBot, folder: Path) -> None:
        self.engine = PausedEngine()
        self.session = SessionViewModel(lambda: self.engine, no_installer())
        self.window, self.close = open_window(self.session)
        self.folder = folder / "export"
        self.folder.mkdir()
        self._qtbot = qtbot
        paths = [folder / name for name in ("a.png", "b.png", "notes.jpg")]
        for path in paths[:2]:
            save_photo(path)
        paths[2].write_text("not a photo")
        qtbot.waitUntil(self.window.isExposed)
        assert "Export..." not in available_actions(self.window)
        self.session.open([QUrl.fromLocalFile(path) for path in paths])
        assert "Export..." not in available_actions(self.window)
        self.session.loadModel()
        qtbot.waitUntil(lambda: "Export..." in available_actions(self.window))
        # It would otherwise be random when the export counts it.
        qtbot.waitUntil(lambda: self.session.property("failedCount") == 1)

    @property
    def exporter(self) -> ExportViewModel:
        return exporter_of(self.session)

    def press(self, *keys: Qt.Key) -> None:
        for key in keys:
            QTest.keyClick(self.window, key)

    def tab_to(self, text: str) -> None:
        """Move the focus with the keyboard to the control with a text."""
        for _ in range(10):
            if focused_text(self.window) == text:
                return
            self.press(Key.Key_Tab)
        raise AssertionError(f"The focus does not reach {text}")

    def wait(self, text: str, *, visible: bool = True) -> None:
        self._qtbot.waitUntil(lambda: (text in visible_texts(self.window)) is visible)

    def open_options(self) -> None:
        QTest.keyClick(self.window, Key.Key_E, Qt.KeyboardModifier.ControlModifier)
        self.wait("Export all cutouts as PNG")

    def start(self) -> None:
        """Start an export with the keyboard only."""
        self.exporter.chooseFolder(QUrl.fromLocalFile(self.folder))
        self.open_options()
        focused = self.window.activeFocusItem()
        assert focused.property("text") == "Export" and focused.property("visualFocus")
        self.press(Key.Key_Return)

    def names(self) -> list[str]:
        return sorted(path.name for path in self.folder.iterdir())


def save_photo(path: Path) -> None:
    image = Image.new("RGB", (60, 50), "white")
    image.putpixel((3, 2), (255, 0, 0))
    image.save(path)


@pytest.fixture
def export(qtbot: QtBot, tmp_path: Path) -> Iterator[Export]:
    export = Export(qtbot, tmp_path)
    yield export
    export.engine.allow(10)
    export.close()


def progress_bars(window: QQuickWindow) -> list[QQuickItem]:
    return [item for item in visible_items(window) if item.inherits("QQuickProgressBar")]


def focused_text(window: QQuickWindow) -> str:
    item = window.activeFocusItem()
    return item.property("text") if item else ""


def test_export_shows_progress_and_a_summary(export: Export) -> None:
    export.start()

    export.wait("Exporting: 1 of 3 done")
    assert "Clear list" not in available_actions(export.window)
    assert find_button(export.window, "Cancel export").isEnabled()
    assert "Export..." not in available_actions(export.window)
    (bar,) = progress_bars(export.window)
    assert bar.property("position") == pytest.approx(1 / 3)
    # I can keep inspecting.
    export.press(Key.Key_Down)
    assert export.session.property("currentIndex") == 1
    export.engine.allow(1)
    export.wait("Exporting: 2 of 3 done")
    export.engine.allow(1)

    export.wait("Export finished")
    assert {
        "2 of 3 cutouts were exported.",
        "! 1 failed",
        "The photo cannot be read: Not a JPEG, HEIF, PNG or TIFF photo:",
        "notes.jpg",
    } <= set(visible_texts(export.window))
    assert not any("canceled" in text for text in visible_texts(export.window))
    assert export.names() == ["a_cutout.png", "b_cutout.png"]
    # "Close" has the focus.
    export.press(Key.Key_Return)
    export.wait("Export finished", visible=False)
    assert "Clear list" in available_actions(export.window)
    assert "Export..." in available_actions(export.window)
    assert "Cancel export" not in visible_texts(export.window)
    assert not progress_bars(export.window)


@pytest.mark.parametrize(("full", "size"), [(False, (20, 19)), (True, (60, 50))])
def test_the_size_is_chosen_with_the_keyboard(
    export: Export, full: bool, size: tuple[int, int]
) -> None:
    export.engine.allow(2)
    export.exporter.chooseFolder(QUrl.fromLocalFile(export.folder))
    export.open_options()
    export.wait("Crop empty areas")
    if full:
        export.tab_to("Keep the full dimensions of the photo")
        export.press(Key.Key_Space)
    export.tab_to("Export")
    export.press(Key.Key_Return)

    export.wait("Export finished")

    with Image.open(export.folder / "a_cutout.png") as image:
        assert image.size == size


def test_a_folder_has_to_be_chosen_first(export: Export) -> None:
    export.open_options()
    export.wait("No folder chosen")

    assert focused_text(export.window) == "Choose folder..."
    assert not find_button(export.window, "Export").isEnabled()
    export.press(Key.Key_Escape)
    export.wait("No folder chosen", visible=False)
    assert "Export..." in available_actions(export.window)


def test_the_chosen_folder_is_used(qtbot: QtBot, export: Export) -> None:
    export.open_options()
    export.wait("Choose folder...")
    export.press(Key.Key_Return)
    qtbot.waitUntil(lambda: bool(open_dialogs(export.window, "QQuickFolderDialog")))
    (dialog,) = open_dialogs(export.window, "QQuickFolderDialog")

    dialog.setProperty("selectedFolder", QUrl.fromLocalFile(export.folder))
    QMetaObject.invokeMethod(dialog, "accept")

    export.wait("export")
    assert str(export.folder) not in visible_texts(export.window)
    # The offscreen platform does not do this when another window closes.
    export.window.requestActivate()
    qtbot.waitUntil(lambda: focused_text(export.window) == "Export")

    click_button(export.window, "Choose folder...")
    qtbot.waitUntil(lambda: bool(open_dialogs(export.window, "QQuickFolderDialog")))
    (dialog,) = open_dialogs(export.window, "QQuickFolderDialog")
    assert dialog.property("currentFolder") == QUrl.fromLocalFile(export.folder)


@pytest.mark.parametrize("way", ["mouse", "keyboard"])
def test_the_path_of_the_folder_is_in_a_tooltip(export: Export, tmp_path: Path, way: str) -> None:
    export.window.resize(export.window.minimumSize())
    # Names that would be formatted text, and a path that is wider than the window. Windows does not
    # allow the characters of a tag.
    markup = "&lt;b" if sys.platform == "win32" else "<b>photos</b>"
    folder = tmp_path / markup / ("long name " * 12).strip() / "Fish"
    folder.mkdir(parents=True)
    export.exporter.chooseFolder(QUrl.fromLocalFile(folder))
    QTest.keyClick(export.window, Key.Key_E, Qt.KeyboardModifier.ControlModifier)
    export.wait("Fish")
    assert str(folder) not in visible_texts(export.window)

    if way == "mouse":
        (label,) = (
            item for item in visible_items(export.window) if item.property("text") == "Fish"
        )
        center = label.mapToScene(label.boundingRect().center()).toPoint()
        QTest.mouseMove(export.window, center)
    else:
        export.tab_to("Choose folder...")

    export.wait(str(folder))
    (tip,) = (item for item in visible_items(export.window) if item.property("text") == str(folder))
    assert (
        0
        <= tip.mapToScene(tip.boundingRect().topLeft()).x()
        < right_end(tip)
        <= export.window.minimumWidth()
    )
    assert tip.property("lineCount") > 1
    context = qmlContext(tip)
    assert context
    is_plain = QQmlExpression(context, tip, "textFormat === Text.PlainText")
    assert is_plain.evaluate() == (True, False)

    # Escape is for the dialog, not only for the tooltip.
    export.press(Key.Key_Escape)
    export.wait("Export all cutouts as PNG", visible=False)


def test_a_folder_that_is_gone_can_be_replaced(export: Export) -> None:
    export.folder.rmdir()
    export.start()

    export.wait("! The export could not start. The folder does not exist.")

    export.press(Key.Key_Escape)
    export.wait("Export all cutouts as PNG", visible=False)
    # The same problem is reported again.
    export.start()
    export.wait("! The export could not start. The folder does not exist.")


@pytest.mark.parametrize(
    ("keys", "expected"),
    [
        ([Key.Key_Return], None),
        ([Key.Key_Escape], None),
        ([Key.Key_Tab, Key.Key_Return], ["a_cutout.png", "a_cutout_2.png", "b_cutout.png"]),
        ([Key.Key_Tab, Key.Key_Tab, Key.Key_Return], ["a_cutout.png", "b_cutout.png"]),
    ],
)
def test_existing_files_are_asked_about_with_the_keyboard(
    export: Export, keys: list[Qt.Key], expected: list[str] | None
) -> None:
    old = export.folder / "a_cutout.png"
    old.write_text("old")
    export.start()
    export.wait("Replace existing files?")
    assert "Preparing the export" in visible_texts(export.window)
    assert "Clear list" not in available_actions(export.window)

    export.press(*keys)

    export.wait("Replace existing files?", visible=False)
    if expected is None:
        assert not export.exporter.property("active")
        assert (export.names(), old.read_text()) == (["a_cutout.png"], "old")
        return
    export.engine.allow(2)
    export.wait("Export finished")
    assert export.names() == expected
    assert (old.read_bytes() == b"old") is (len(expected) == 3)


@pytest.mark.parametrize(
    ("photos", "existing", "text"),
    [
        (3, 2, "2 of the 3 PNGs already exist in this folder."),
        (3, 1, "1 of the 3 PNGs already exists in this folder."),
        (3, 3, "All 3 PNGs already exist in this folder."),
        (1, 1, "The PNG already exists in this folder."),
    ],
)
def test_the_question_says_how_many_files_exist(
    export: Export, tmp_path: Path, photos: int, existing: int, text: str
) -> None:
    names = ("a", "b", "notes")
    if photos == 1:
        export.session.clear()
        export.session.open([QUrl.fromLocalFile(tmp_path / "a.png")])
    for name in names[:existing]:
        (export.folder / f"{name}_cutout.png").touch()

    export.start()

    export.wait(f"{text} Keeping both gives the new files a number.")


def test_an_export_can_be_canceled_during_a_computation(export: Export) -> None:
    export.engine.allow(1)
    export.start()
    export.wait("Exporting: 2 of 3 done")

    click_button(export.window, "Cancel export")

    # The second photo is still computing.
    export.wait("Export canceled")
    assert {
        "1 of 3 cutouts were exported.",
        "Not exported, because you canceled: 1",
        "! 1 failed",
    } <= set(visible_texts(export.window))
    assert export.names() == ["a_cutout.png"]


def test_the_button_cancels_but_the_shortcut_of_the_export_does_not(export: Export) -> None:
    export.engine.allow(1)
    export.start()
    export.wait("Exporting: 2 of 3 done")

    QTest.keyClick(export.window, Key.Key_E, Qt.KeyboardModifier.ControlModifier)
    assert export.exporter.property("active")
    assert not export.exporter.property("canceling")
    assert "Export all cutouts as PNG" not in visible_texts(export.window)

    export.tab_to("Cancel export")
    export.press(Key.Key_Space)
    export.wait("Export canceled")
    export.press(Key.Key_Return)
    export.wait("Export canceled", visible=False)
    # The button is gone, but the keys still reach the window.
    QTest.keyPress(export.window, Key.Key_O)
    assert export.window.property("showsOriginal")
    QTest.keyRelease(export.window, Key.Key_O)
    export.press(Key.Key_Down)
    assert export.session.property("currentIndex") == 1


def test_the_button_says_that_a_file_is_still_being_made(
    export: Export, monkeypatch: pytest.MonkeyPatch
) -> None:
    run, go_on = WriteJob.run, Event()

    def run_later(job: WriteJob) -> ExportResult:
        go_on.wait(10)
        return run(job)

    monkeypatch.setattr(WriteJob, "run", run_later)
    export.engine.allow(1)
    export.start()
    export.wait("Cancel export")
    export.wait("Exporting: 1 of 3 done")

    click_button(export.window, "Cancel export")

    export.wait("Canceling")
    assert not find_button(export.window, "Canceling").isEnabled()
    go_on.set()
    export.wait("Export canceled")
    assert "Canceling" not in visible_texts(export.window)


def test_closing_asks_during_an_export(export: Export) -> None:
    export.start()
    export.wait("Exporting: 1 of 3 done")

    assert not export.window.close()

    export.wait("Stop the export?")
    assert focused_text(export.window) == "Continue export"
    export.press(Key.Key_Return)
    export.wait("Stop the export?", visible=False)
    assert export.exporter.property("active")

    assert not export.window.close()
    export.wait("Stop the export?")
    export.press(Key.Key_Tab, Key.Key_Return)
    assert not export.window.isVisible()


def test_the_question_before_closing_ends_with_the_export(export: Export) -> None:
    export.start()
    export.wait("Exporting: 1 of 3 done")
    export.window.close()
    export.wait("Stop the export?")

    export.engine.allow(2)

    export.wait("Export finished")
    export.wait("Stop the export?", visible=False)
    assert export.window.close()


def right_end(item: QQuickItem) -> float:
    return item.mapToScene(item.boundingRect().topRight()).x()


def test_arrow_keys_change_the_size_in_the_options(export: Export) -> None:
    crop, full = "Crop empty areas", "Keep the full dimensions of the photo"
    export.exporter.chooseFolder(QUrl.fromLocalFile(export.folder))
    QTest.keyClick(export.window, Key.Key_E, Qt.KeyboardModifier.ControlModifier)
    export.wait("Export all cutouts as PNG")
    export.tab_to(crop)

    # At the ends, the keys do nothing.
    for key, chosen in (
        (Key.Key_Up, crop),
        (Key.Key_Down, full),
        (Key.Key_Down, full),
        (Key.Key_Up, crop),
    ):
        export.press(key)
        assert focused_text(export.window) == chosen
        checked = {
            text for text in (crop, full) if find_button(export.window, text).property("checked")
        }
        assert checked == {chosen}
    assert export.session.property("currentIndex") == 0


def test_long_lists_of_failures_scroll_in_a_small_window(export: Export, tmp_path: Path) -> None:
    export.window.resize(export.window.minimumSize())
    missing = [QUrl.fromLocalFile(tmp_path / f"missing-{number}.jpg") for number in range(100)]
    export.session.open(missing)
    export.start()
    export.wait("Exporting: 101 of 103 done")
    # The status line has room for all of it.
    (bar,) = progress_bars(export.window)
    assert right_end(bar) <= export.window.minimumWidth()
    export.engine.allow(2)
    export.wait("Export finished")
    export.wait("! 101 failed")
    dialog = find_button(export.window, "Close")
    bottom = dialog.mapToScene(dialog.boundingRect().bottomLeft()).y()
    assert bottom < export.window.minimumHeight()

    # From "Close" to the list
    export.press(Key.Key_Tab)
    export.press(*[Key.Key_Down] * 100)

    export.wait("missing-99.jpg")
    # The list of photos behind the dialog did not move.
    assert export.session.property("currentIndex") == 0


# The model hangs, as a model call cannot be interrupted either, and the disk is slow.
CLOSE_SCRIPT = """
import sys, time
from pathlib import Path
from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QGuiApplication
sys.path.insert(0, sys.argv[1])
from cutout import app
from cutout.core import exporter
from cutout.viewmodels import SessionViewModel
from fake_engine import FakeEngine
from main_window import click_button, visible_texts

photos = [QUrl.fromLocalFile(path) for path in sys.argv[2:4]]
folder = Path(sys.argv[4])

class Engine(FakeEngine):
    calls = 0
    def find_object(self, *args):
        self.calls += 1
        if self.calls == 2:
            print("computing", flush=True)
            time.sleep(60)
        return super().find_object(*args)

write_export = exporter.write_export

def slow_write(content, target, open_photos, canceled):
    def slowly_canceled():
        time.sleep(0.5)
        if canceled():
            print("canceled with", *(path.suffix for path in folder.iterdir()), flush=True)
            return True
        return False
    return write_export(content * 100, target, open_photos, slowly_canceled)

exporter.write_export = slow_write
app.load_model = Engine

class Session(SessionViewModel):
    def loadModel(self):
        super().loadModel()
        self.open(photos)
        self.exporter.chooseFolder(QUrl.fromLocalFile(folder))
        self.timer = QTimer(interval=20, timeout=self.act)
        self.timer.start()

    def act(self):
        [window] = QGuiApplication.topLevelWindows()
        if self.exporter.available:
            self.exporter.start(True)
        elif "Stop the export?" in visible_texts(window):
            self.timer.stop()
            print("confirmed", flush=True)
            click_button(window, "Stop and close")
        elif any(folder.iterdir()):
            window.close()

app.SessionViewModel = Session
sys.argv = sys.argv[:1]
sys.exit(app.main())
"""


def test_closing_removes_the_unfinished_file_and_does_not_wait_for_the_model(
    tmp_path: Path,
) -> None:
    photos = [tmp_path / name for name in ("a.png", "b.png")]
    for photo in photos:
        save_photo(photo)
    folder = tmp_path / "export"
    folder.mkdir()

    result = subprocess.run(
        [sys.executable, "-c", CLOSE_SCRIPT, TESTS, *photos, folder],
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0, result.stderr
    errors = [line for line in result.stderr.splitlines() if "font family" not in line]
    assert errors == []
    assert result.stdout.splitlines() == ["computing", "confirmed", "canceled with .tmp"]
    assert list(folder.iterdir()) == []
