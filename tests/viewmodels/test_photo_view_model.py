from collections.abc import Callable
from pathlib import Path
from threading import Event

import pytest
from PySide6.QtCore import QSizeF, QUrl
from PySide6.QtGui import QImage
from pytestqt.qtbot import QtBot

from cutout.core.image_files import PhotoError
from cutout.viewmodels import PhotoViewModel, photo_loader
from cutout.viewmodels.photo_images import TiledImage, tile_pixels

State = PhotoViewModel.State
SIZES = {"first.png": (3, 2), "second.png": (5, 4)}


class SlowLoader:
    """Replaces load_photo. Each load waits until the test releases it."""

    def __init__(self) -> None:
        self.started: list[str] = []
        self.release = {name: Event() for name in SIZES}

    def __call__(self, path: Path) -> TiledImage:
        self.started.append(path.name)
        assert self.release[path.name].wait(10)
        width, height = SIZES[path.name]
        return tile_pixels(bytes(width * height * 4), width, height)


@pytest.fixture
def slow(monkeypatch: pytest.MonkeyPatch) -> SlowLoader:
    loader = SlowLoader()
    monkeypatch.setattr(photo_loader, "load_photo", loader)
    return loader


def wait_for(qtbot: QtBot, photo: PhotoViewModel, state: PhotoViewModel.State) -> None:
    qtbot.waitUntil(lambda: photo.property("state") == state)


def url(name: str) -> QUrl:
    return QUrl.fromLocalFile(f"/photos/{name}")


def test_photo_is_loaded(qtbot: QtBot, tmp_path: Path) -> None:
    path = tmp_path / "beetle.png"
    image = QImage(30, 20, QImage.Format.Format_RGB888)
    image.fill(0)
    assert image.save(str(path))
    photo = PhotoViewModel()
    assert photo.property("state") == State.Empty

    photo.open(QUrl.fromLocalFile(path))

    assert photo.property("state") == State.Loading
    assert photo.property("name") == "beetle.png"
    wait_for(qtbot, photo, State.Ready)
    assert photo.property("photoSize") == QSizeF(30, 20)
    assert len(photo.property("tiles")) == 1


def test_late_result_of_the_previous_photo_is_discarded(qtbot: QtBot, slow: SlowLoader) -> None:
    photo = PhotoViewModel()
    sizes: list[QSizeF] = []
    photo.changed.connect(lambda: sizes.append(photo.property("photoSize")))
    photo.open(url("first.png"))
    qtbot.waitUntil(lambda: slow.started == ["first.png"])

    photo.open(url("second.png"))
    slow.release["first.png"].set()
    # The second load only starts after the first has reported its result.
    qtbot.waitUntil(lambda: slow.started == ["first.png", "second.png"])
    qtbot.wait(50)
    assert photo.property("state") == State.Loading
    slow.release["second.png"].set()

    wait_for(qtbot, photo, State.Ready)
    assert photo.property("name") == "second.png"
    assert photo.property("photoSize") == QSizeF(5, 4)
    assert QSizeF(3, 2) not in sizes


def test_photo_that_has_not_started_is_skipped(qtbot: QtBot, slow: SlowLoader) -> None:
    photo = PhotoViewModel()
    photo.open(url("first.png"))
    qtbot.waitUntil(lambda: slow.started == ["first.png"])

    photo.open(url("second.png"))
    photo.open(url("first.png"))
    slow.release["first.png"].set()

    wait_for(qtbot, photo, State.Ready)
    assert slow.started == ["first.png", "first.png"]


def test_unreadable_photo_shows_the_reason_and_the_next_one_opens(
    qtbot: QtBot, tmp_path: Path
) -> None:
    path = tmp_path / "notes.jpg"
    path.write_text("not a photo")
    photo = PhotoViewModel()

    photo.open(QUrl.fromLocalFile(path))

    wait_for(qtbot, photo, State.Failed)
    assert photo.property("error") == "Not a JPEG, HEIF, PNG or TIFF photo"
    QImage(4, 4, QImage.Format.Format_RGB888).save(str(tmp_path / "ok.png"))
    photo.open(QUrl.fromLocalFile(tmp_path / "ok.png"))
    wait_for(qtbot, photo, State.Ready)


def fail(error: Exception) -> Callable[[Path], TiledImage]:
    def load(path: Path) -> TiledImage:
        raise error

    return load


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (PhotoError("The file is empty"), "The file is empty"),
        (MemoryError(), "An unexpected error occurred"),
    ],
)
def test_every_error_is_reported(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, error: Exception, reason: str
) -> None:
    monkeypatch.setattr(photo_loader, "load_photo", fail(error))
    photo = PhotoViewModel()

    photo.open(url("first.png"))

    wait_for(qtbot, photo, State.Failed)
    assert photo.property("error") == reason


def test_photo_from_the_internet_is_refused(qtbot: QtBot) -> None:
    photo = PhotoViewModel()

    photo.open(QUrl("https://example.com/beetle.jpg"))

    assert photo.property("state") == State.Failed
    assert photo.property("error") == "It is not a file on this computer"


def test_file_dialog_shows_camera_names(qtbot: QtBot) -> None:
    patterns = PhotoViewModel().property("filePatterns").split()

    assert {"*.jpg", "*.JPG", "*.HIF", "*.heic", "*.tiff"} <= set(patterns)
