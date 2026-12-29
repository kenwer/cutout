"""Get the cutout model with the main window, using real input events and a local server."""

import os
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fake_engine import FakeEngine
from main_window import (
    MenuBar,
    available_actions,
    click_button,
    find_button,
    model_of,
    open_window,
    visible_items,
    visible_texts,
)
from model_server import CONTENT, ModelServer, model_at, run_server
from PIL import Image
from PySide6.QtCore import QMetaObject, QObject, Qt, QUrl
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from cutout.core.cutout_engine import CutoutEngine
from cutout.core.model_file import MODEL_NAME, ModelDamagedError, ModelMissingError
from cutout.core.model_installer import CHUNK_SIZE, PART_NAME, ModelInstaller
from cutout.core.settings import Settings, save_settings
from cutout.viewmodels import SessionViewModel

Key = Qt.Key
TESTS = Path(__file__).parent.parent
OFFER = "Get the cutout model"
LICENSE = "License of the cutout model"


class Setup:
    """The main window with one photo and without a model."""

    def __init__(self, qtbot: QtBot, folder: Path, server: ModelServer) -> None:
        self.server = server
        self.model_file = folder / "data" / MODEL_NAME
        self.session = SessionViewModel(
            self._load, ModelInstaller(model_at(server.url), self.model_file.parent)
        )
        self.window, self.close = open_window(self.session)
        self.qtbot = qtbot
        qtbot.waitUntil(self.window.isExposed)
        self.photo = folder / "a.png"
        image = Image.new("RGB", (60, 50), "white")
        image.putpixel((3, 2), (255, 0, 0))
        image.save(self.photo)
        self.session.loadModel()
        self.session.open([QUrl.fromLocalFile(self.photo)])
        self.wait("Get the model...")

    def _load(self) -> CutoutEngine:
        if not self.model_file.exists():
            raise ModelMissingError("The cutout model is missing")
        if self.model_file.read_bytes() != CONTENT:
            raise ModelDamagedError("The file is damaged")
        return FakeEngine()

    def press(self, *keys: Qt.Key) -> None:
        for key in keys:
            QTest.keyClick(self.window, key)

    def wait(self, text: str, *, visible: bool = True) -> None:
        self.qtbot.waitUntil(lambda: (text in visible_texts(self.window)) is visible)

    def wait_for_cutout(self) -> None:
        self.qtbot.waitUntil(lambda: self.session.property("hasCutout"))

    def wait_for_half(self) -> None:
        """Wait for the progress. The last bytes before the pause of the server do not count yet."""
        self.wait(f"The cutout starts when the model is ready ({self._percent_before_pause()}%).")

    def _percent_before_pause(self) -> int:
        half = len(CONTENT) // 2
        return 100 * (half - half % CHUNK_SIZE) // len(CONTENT)

    def tab_to(self, text: str) -> None:
        for _ in range(12):
            item = self.window.activeFocusItem()
            if item and item.property("text") == text:
                return
            self.press(Key.Key_Tab)
        raise AssertionError(f"The focus does not reach {text}")

    def offer(self) -> None:
        """Open the offer with the keyboard."""
        self.tab_to("Get the model...")
        self.press(Key.Key_Space)
        self.wait(OFFER)
        self.qtbot.waitUntil(lambda: self.window.activeFocusItem().property("text") == "Download")

    def accept(self) -> None:
        self.wait(LICENSE)
        self.tab_to("I accept")
        self.press(Key.Key_Return)


@pytest.fixture
def setup(qtbot: QtBot, tmp_path: Path) -> Iterator[Setup]:
    with run_server() as server:
        setup = Setup(qtbot, tmp_path, server)
        yield setup
        server.go_on.set()
        setup.close()


def test_the_offer_names_what_the_user_has_to_know(setup: Setup) -> None:
    setup.offer()

    text = " ".join(visible_texts(setup.window))
    assert "needs an AI model to find the object" in text
    assert "GB)" in text
    assert "Source: https://huggingface.co/ZhengPeng7/BiRefNet-V2-DIS5K" in text
    assert "you must acknowledge DINOv3" in text


def test_waiting_cutouts_start_after_the_download(setup: Setup) -> None:
    setup.server.go_on.clear()
    setup.offer()
    setup.press(Key.Key_Return)
    setup.accept()

    setup.wait_for_half()
    setup.wait("Downloading the model: 0 of 2 MB")
    assert "Export..." not in available_actions(setup.window)
    setup.server.go_on.set()

    setup.wait_for_cutout()
    assert setup.model_file.read_bytes() == CONTENT
    assert "Export..." in available_actions(setup.window)
    assert setup.session.property("modelProblem") == ""


@pytest.mark.parametrize("way", ["Decline", "Escape"])
def test_nothing_is_downloaded_without_consent(setup: Setup, way: str) -> None:
    setup.offer()
    setup.press(Key.Key_Return)
    setup.wait(LICENSE)

    if way == "Escape":
        setup.press(Key.Key_Escape)
    else:
        setup.tab_to(way)
        setup.press(Key.Key_Return)

    setup.wait(LICENSE, visible=False)
    assert not model_of(setup.session).property("active")
    assert not setup.server.requests and not setup.model_file.parent.exists()
    # The photo is still there, and it is offered again.
    assert setup.session.property("hasImage")
    setup.offer()
    setup.press(Key.Key_Return)
    setup.wait(LICENSE)


def test_the_license_can_be_read_with_the_keyboard(setup: Setup) -> None:
    setup.offer()
    setup.press(Key.Key_Return)
    setup.wait(LICENSE)
    area = setup.window.activeFocusItem()
    assert "DINOv3 License" in area.property("text")
    view = area.parentItem().parentItem()

    def position() -> float:
        return view.property("contentY")

    setup.qtbot.waitUntil(lambda: view.height() > 0)
    setup.press(Key.Key_Down)
    first = position()
    setup.press(Key.Key_PageDown)
    second = position()
    setup.press(Key.Key_End)

    assert 0 < first < second < position()
    assert position() == pytest.approx(view.property("contentHeight") - view.height())
    setup.press(Key.Key_Home)
    assert position() == 0


def test_a_failed_download_can_be_repeated(setup: Setup) -> None:
    setup.server.status = 503
    setup.offer()
    setup.press(Key.Key_Return)
    setup.accept()

    setup.wait("! That did not work. The server is overloaded or has a problem (HTTP 503).")

    setup.server.status = 200
    # The license was already accepted.
    setup.tab_to("Download again")
    setup.press(Key.Key_Return)
    setup.wait_for_cutout()


def test_canceling_a_download(setup: Setup) -> None:
    setup.server.go_on.clear()
    setup.offer()
    setup.press(Key.Key_Return)
    setup.accept()
    setup.wait_for_half()

    click_button(setup.window, "Cancel download")

    setup.wait("You canceled it.")
    assert not (setup.model_file.parent / PART_NAME).exists() and not setup.model_file.exists()
    setup.server.go_on.set()
    setup.offer()
    setup.press(Key.Key_Return)
    setup.wait_for_cutout()


# Only tests see the file dialog of Qt, which changes controls that the macOS style does not allow.
@pytest.mark.qt_log_ignore("quickimpl/qml/SideBar.qml.*does not support customization", extend=True)
@pytest.mark.parametrize("content", [CONTENT, b"another file"])
def test_choosing_a_file(setup: Setup, tmp_path: Path, content: bytes) -> None:
    file = tmp_path / "from a colleague.onnx"
    file.write_bytes(content)
    setup.offer()
    setup.tab_to("Choose file...")
    setup.press(Key.Key_Return)
    setup.accept()
    (dialog,) = (
        item
        for item in setup.window.findChildren(QObject)
        if item.inherits("QQuickFileDialog") and "model" in item.property("title")
    )
    setup.qtbot.waitUntil(lambda: dialog.property("visible"))

    dialog.setProperty("selectedFile", QUrl.fromLocalFile(file))
    # Its method accept would take the selection from the list of files, which has none.
    QMetaObject.invokeMethod(dialog, "accepted")
    QMetaObject.invokeMethod(dialog, "close")

    if content == CONTENT:
        setup.wait_for_cutout()
        assert setup.model_file.read_bytes() == CONTENT
    else:
        setup.wait(
            "! That did not work. The file is not the cutout model, or another version of it."
        )
    assert file.read_bytes() == content
    assert not setup.server.requests


def test_a_damaged_model_can_be_replaced(setup: Setup) -> None:
    setup.model_file.parent.mkdir()
    setup.model_file.write_bytes(b"damaged")
    setup.session.loadModel()
    setup.wait("No cutout can be made.\nThe file is damaged.")

    setup.offer()
    setup.press(Key.Key_Return)
    setup.accept()

    setup.wait_for_cutout()


def model_reports(setup: Setup, reason: str) -> int:
    """Return how often the window says what is wrong with the model."""
    labels = (item for item in visible_items(setup.window) if item.inherits("QQuickText"))
    return sum(label.property("text").count(reason) for label in labels)


def not_working() -> CutoutEngine:
    raise RuntimeError("no memory")


@pytest.mark.parametrize(
    ("state", "reason"),
    [
        ("missing", "The cutout model is missing"),
        ("damaged", "The file is damaged"),
        ("not working", "The cutout model could not be loaded: no memory"),
    ],
)
def test_a_problem_with_the_model_is_reported_once(
    setup: Setup, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, state: str, reason: str
) -> None:
    if state == "damaged":
        setup.model_file.parent.mkdir()
        setup.model_file.write_bytes(b"damaged")
    elif state == "not working":
        monkeypatch.setattr(setup.session, "_load_engine", not_working)
    setup.session.loadModel()
    setup.qtbot.waitUntil(lambda: setup.session.property("modelProblem") == reason)
    can_get = state != "not working"

    # A photo to look at
    assert model_reports(setup, reason) == 1
    assert ("Get the model..." in visible_texts(setup.window)) is can_get

    # The message over the photo is about the photo.
    notes = tmp_path / "notes.jpg"
    notes.write_text("not a photo")
    setup.session.open([QUrl.fromLocalFile(notes)])
    setup.session.select(1)
    setup.wait(f"! {reason}")
    assert model_reports(setup, reason) == 1

    # No photos
    setup.session.clear()
    setup.wait(f"{reason}.")
    assert model_reports(setup, reason) == 1
    assert ("Get the model..." in visible_texts(setup.window)) is can_get


def test_the_missing_model_is_still_reported_after_canceling_without_photos(setup: Setup) -> None:
    setup.session.clear()
    setup.server.go_on.clear()
    setup.offer()
    setup.press(Key.Key_Return)
    setup.accept()
    setup.wait("Cancel download")
    assert model_reports(setup, "is missing") == 0

    click_button(setup.window, "Cancel download")

    setup.wait("The cutout model is missing.\nYou canceled it.")
    assert model_reports(setup, "is missing") == 1


def test_about_names_the_model_and_its_license(setup: Setup) -> None:
    MenuBar(setup.qtbot, setup.window).choose("&Help", "About")
    setup.wait("Close")

    (area,) = (item for item in visible_items(setup.window) if item.inherits("QQuickTextEdit"))
    text = area.property("text")
    for expected in (
        "BiRefNet-V2-DIS5K",
        "https://huggingface.co/ZhengPeng7/BiRefNet-V2-DIS5K",
        "Built with DINOv3",
        "MIT License",
        "Limitation of Liability",
        "Copyright (c) 2025 Peng Zheng",
    ):
        assert expected in text
    # A picture that cannot be loaded has no size.
    images = [item for item in visible_items(setup.window) if item.inherits("QQuickImage")]
    (icon,) = (image for image in images if image.property("source").fileName() == "icon.svg")
    assert icon.property("paintedWidth") == icon.width() > 0
    setup.press(Key.Key_Return)
    setup.wait("Close", visible=False)


def test_about_scrolls_without_a_click_and_a_click_shows_no_frame(setup: Setup) -> None:
    MenuBar(setup.qtbot, setup.window).choose("&Help", "About")
    setup.wait("Close")
    (area,) = (item for item in visible_items(setup.window) if item.inherits("QQuickTextEdit"))
    view = area.parentItem().parentItem()
    text = view.parentItem()
    setup.qtbot.waitUntil(lambda: view.height() > 0)
    assert setup.window.activeFocusItem().property("text") == "Close"

    setup.press(Key.Key_Down)
    assert view.property("contentY") > 0

    center = text.mapToScene(text.boundingRect().center()).toPoint()
    button, no_key = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    QTest.mouseClick(setup.window, button, no_key, center)
    assert area.hasActiveFocus()
    assert not text.property("showsFocus")
    # Space is still for the button.
    setup.press(Key.Key_Tab, Key.Key_Space)
    setup.wait("Close", visible=False)


def test_the_progress_fits_into_a_small_window(setup: Setup) -> None:
    setup.window.resize(setup.window.minimumSize())
    setup.server.go_on.clear()
    setup.offer()
    setup.press(Key.Key_Return)
    setup.accept()
    setup.wait("Cancel download")

    for text in ("Cancel download", "100%"):
        button = find_button(setup.window, text)
        assert (
            button.mapToScene(button.boundingRect().topRight()).x() <= setup.window.minimumWidth()
        )


# The code of the real app, but with a local server, another folder and a fake engine. It must never
# find the real model, so load_model is replaced in both tasks, and the home folder is another one.
APP_SCRIPT = """
import sys
from pathlib import Path
from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QGuiApplication
sys.path.insert(0, sys.argv[1])
import conftest
from cutout import app
from cutout.core.model_file import ModelMissingError
from cutout.core.model_installer import PART_NAME
from cutout.viewmodels import SessionViewModel
from fake_engine import FakeEngine
from main_window import model_of
from model_server import model_at

task, url, folder, photo = sys.argv[2], sys.argv[3], Path(sys.argv[4]), sys.argv[5]

def missing():
    raise ModelMissingError("The cutout model is missing")

def report_connections(event, arguments):
    if event.startswith("socket."):
        print(event, flush=True)

app.MODEL = model_at(url)
app.FEED_URL = url
app.data_dir = lambda: folder
app.space_to_load = lambda: 0
app.load_model = FakeEngine if task == "cutout" else missing
if task == "cutout":
    sys.addaudithook(report_connections)

class Session(SessionViewModel):
    def loadModel(self):
        super().loadModel()
        self.open([QUrl.fromLocalFile(photo)])
        self.timer = QTimer(interval=20, timeout=self.act)
        self.timer.start()

    def act(self):
        [window] = QGuiApplication.topLevelWindows()
        part = folder / PART_NAME
        if task == "cutout":
            if self.property("hasCutout"):
                print("cutout", flush=True)
                self.timer.stop()
                window.close()
        elif self.property("needsModelFile") and not model_of(self).property("active"):
            model_of(self).acceptLicense()
            model_of(self).download()
        elif part.exists() and part.stat().st_size:
            print("closing", flush=True)
            self.timer.stop()
            window.close()

app.SessionViewModel = Session
sys.argv = sys.argv[:1]
sys.exit(app.main())
"""


def run_app(task: str, url: str, folder: Path, photo: Path) -> list[str]:
    home = photo.parent / "home"
    home.mkdir()
    result = subprocess.run(
        [sys.executable, "-c", APP_SCRIPT, TESTS, task, url, folder, photo],
        env=os.environ | {"HOME": str(home), "LOCALAPPDATA": str(home), "XDG_DATA_HOME": str(home)},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    errors = [line for line in result.stderr.splitlines() if "font family" not in line]
    assert errors == []
    return result.stdout.splitlines()


def test_closing_ends_a_download_and_removes_the_file(setup: Setup, tmp_path: Path) -> None:
    setup.server.go_on.clear()
    folder = tmp_path / "other data"
    start = time.monotonic()

    assert run_app("close", setup.server.url, folder, setup.photo) == ["closing"]

    # The server never sent the rest.
    assert time.monotonic() - start < 15
    assert [path.suffix for path in folder.iterdir()] == [".lock"]


def test_no_connection_is_opened_with_the_model_and_without_the_check(
    setup: Setup, tmp_path: Path
) -> None:
    save_settings(tmp_path, Settings(check_for_updates=False))
    assert run_app("cutout", setup.server.url, tmp_path, setup.photo) == ["cutout"]
    assert not setup.server.requests
