from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fake_engine import FakeEngine, PausedEngine
from model_server import no_installer
from PySide6.QtCore import QSizeF, QUrl
from PySide6.QtGui import QColor, QImage
from pytestqt.qtbot import QtBot

from cutout.core import main_view
from cutout.core.cutout_engine import CutoutEngine
from cutout.core.file_manager import Revealed
from cutout.core.model_file import ModelDamagedError, ModelMissingError
from cutout.viewmodels import SessionViewModel, current_image, session_view_model
from cutout.viewmodels.qt_types import qml_name

Message = SessionViewModel.Message
type Open = Callable[[Callable[[], CutoutEngine]], SessionViewModel]


@pytest.fixture
def start(qtbot: QtBot) -> Iterator[Open]:
    """Create a view model with an engine, and stop it at the end."""
    started: list[SessionViewModel] = []

    def create(load: Callable[[], CutoutEngine]) -> SessionViewModel:
        session = SessionViewModel(load, no_installer())
        started.append(session)
        session.loadModel()
        return session

    yield create
    for session in started:
        session.stop()


def save_photo(path: Path, *, spot: bool = True, size: tuple[int, int] = (30, 20)) -> QUrl:
    image = QImage(*size, QImage.Format.Format_RGB888)
    image.fill(QColor("white"))
    if spot:
        image.setPixelColor(3, 2, QColor("red"))
    assert image.save(str(path))
    return QUrl.fromLocalFile(path)


def wait_for(qtbot: QtBot, session: SessionViewModel, **expected: object) -> None:
    def reached() -> bool:
        return all(session.property(name) == value for name, value in expected.items())

    qtbot.waitUntil(reached, timeout=10_000)


def missing() -> CutoutEngine:
    raise ModelMissingError("The cutout model is missing")


def damaged() -> CutoutEngine:
    raise ModelDamagedError("The file is damaged")


def broken() -> CutoutEngine:
    raise RuntimeError("It is too big\nwith a second line")


def test_every_message_has_a_name_in_qml() -> None:
    names = [message.name for message in Message]
    assert [qml_name(message) for message in main_view.Message] == names


def test_photos_are_cut_out_on_their_own(qtbot: QtBot, start: Open, tmp_path: Path) -> None:
    session = start(FakeEngine)
    assert session.property("message") == Message.NoPhotos
    assert session.property("currentIndex") == -1

    session.open([save_photo(tmp_path / f"{number}.png") for number in range(5)])

    assert session.property("currentName") == "0.png"
    assert session.property("message") == Message.Loading
    wait_for(qtbot, session, readyCount=5, message=Message.Nothing, hasCutout=True)
    assert session.property("photoSize") == QSizeF(30, 20)
    # More can be added later, and the current photo stays.
    session.open([save_photo(tmp_path / "later.png")])
    wait_for(qtbot, session, count=6, readyCount=6, currentName="0.png")


def test_the_cutout_replaces_the_original(qtbot: QtBot, start: Open, tmp_path: Path) -> None:
    engine = PausedEngine()
    session = start(lambda: engine)
    session.open([save_photo(tmp_path / "a.png")])
    wait_for(qtbot, session, message=Message.Computing, hasImage=True, hasCutout=False)
    assert top_left_opacity(session, "originalTiles") == 255
    assert session.property("cutoutTiles") == []

    without_image: list[bool] = []
    session.imageChanged.connect(lambda: without_image.append(not session.property("hasImage")))
    engine.allow(1)

    wait_for(qtbot, session, hasCutout=True)
    assert top_left_opacity(session, "cutoutTiles") == 0
    # The original stays, so that it can be compared.
    assert top_left_opacity(session, "originalTiles") == 255
    # There was no moment without an image.
    assert without_image == [False]


def top_left_opacity(session: SessionViewModel, tiles: str) -> int:
    source = session.property(tiles)[0]["source"]
    id = source.removeprefix("image://photo/")
    size = QSizeF().toSize()
    return session.tile_provider.requestImage(id, size, size).pixelColor(0, 0).alpha()


def test_other_photos_do_not_reload_the_image(qtbot: QtBot, start: Open, tmp_path: Path) -> None:
    engine = PausedEngine(allowed=1)
    session = start(lambda: engine)
    session.open([save_photo(tmp_path / f"{number}.png") for number in range(3)])
    wait_for(qtbot, session, hasCutout=True)

    with qtbot.assertNotEmitted(session.imageChanged):
        engine.allow(2)
        wait_for(qtbot, session, readyCount=3)


def test_failures_are_counted_and_visited_in_turn(
    qtbot: QtBot, start: Open, tmp_path: Path
) -> None:
    session = start(FakeEngine)
    notes = tmp_path / "notes.jpg"
    notes.write_text("not a photo")
    session.open(
        [
            save_photo(tmp_path / "a.png"),
            save_photo(tmp_path / "empty.png", spot=False),
            save_photo(tmp_path / "b.png"),
            QUrl.fromLocalFile(notes),
        ]
    )
    wait_for(qtbot, session, readyCount=2, failedCount=2)

    session.selectNextFailed()
    assert session.property("currentName") == "empty.png"
    assert session.property("currentError") == "No object was found"
    wait_for(qtbot, session, message=Message.NoCutout, hasImage=True, hasCutout=False)
    session.selectNextFailed()
    assert session.property("currentName") == "notes.jpg"
    assert session.property("message") == Message.Unreadable
    assert not session.property("hasImage")
    session.selectNextFailed()
    assert session.property("currentName") == "empty.png"


def test_failures_stay_counted_while_they_are_tried_again(
    qtbot: QtBot, start: Open, tmp_path: Path
) -> None:
    engine = PausedEngine(allowed=2)
    session = start(lambda: engine)
    empty = save_photo(tmp_path / "empty.png", spot=False)
    session.open([empty, save_photo(tmp_path / "a.png")])
    wait_for(qtbot, session, readyCount=1, failedCount=1, message=Message.NoCutout)
    counts: list[object] = []
    session.changed.connect(lambda: counts.append(session.property("failedCount")))

    session.open([empty, save_photo(tmp_path / "b.png")])

    wait_for(qtbot, session, message=Message.Computing)
    assert set(counts) == {1}
    engine.allow(1)
    wait_for(qtbot, session, message=Message.NoCutout)
    assert set(counts) == {1}
    engine.allow(1)
    wait_for(qtbot, session, readyCount=2, failedCount=1)


def test_clearing_discards_running_work(qtbot: QtBot, start: Open, tmp_path: Path) -> None:
    engine = PausedEngine()
    session = start(lambda: engine)
    session.open([save_photo(tmp_path / "a.png"), save_photo(tmp_path / "b.png")])
    wait_for(qtbot, session, message=Message.Computing, hasImage=True)

    session.clear()

    assert session.property("message") == Message.NoPhotos
    assert (session.property("count"), session.property("hasImage")) == (0, False)
    session.open([save_photo(tmp_path / "c.png")])
    engine.allow(2)
    wait_for(qtbot, session, count=1, readyCount=1, hasCutout=True, currentName="c.png")


@pytest.mark.parametrize(
    ("load", "message", "reason"),
    [
        (missing, Message.ModelMissing, "The cutout model is missing"),
        (damaged, Message.ModelFailed, "The file is damaged"),
        (
            broken,
            Message.ModelFailed,
            "The cutout model could not be loaded: It is too big",
        ),
    ],
)
def test_photos_can_be_viewed_without_a_model(
    qtbot: QtBot,
    start: Open,
    tmp_path: Path,
    load: Callable[[], CutoutEngine],
    message: SessionViewModel.Message,
    reason: str,
) -> None:
    session = start(load)

    session.open([save_photo(tmp_path / "a.png")])

    wait_for(qtbot, session, message=message, hasImage=True, modelProblem=reason)


def test_waiting_photos_start_when_the_model_arrives(
    qtbot: QtBot, start: Open, tmp_path: Path
) -> None:
    results: list[Callable[[], CutoutEngine]] = [FakeEngine, missing]
    session = start(lambda: results.pop()())
    session.open([save_photo(tmp_path / "a.png")])
    wait_for(qtbot, session, message=Message.ModelMissing)

    session.loadModel()

    assert session.property("modelProblem") == ""
    wait_for(qtbot, session, readyCount=1, hasCutout=True)


def test_an_image_that_cannot_be_made_is_reported(
    qtbot: QtBot, start: Open, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object) -> None:
        raise MemoryError

    monkeypatch.setattr(current_image, "tile_pixels", fail)
    session = start(missing)

    session.open([save_photo(tmp_path / "a.png")])

    wait_for(qtbot, session, message=Message.CannotShow, hasImage=False)


def test_addresses_from_the_internet_are_refused(qtbot: QtBot, start: Open, tmp_path: Path) -> None:
    session = start(FakeEngine)

    session.open([QUrl("https://example.com/beetle.jpg"), save_photo(tmp_path / "a.png")])

    assert (session.property("count"), session.property("refusedCount")) == (1, 1)
    session.open([])
    assert session.property("refusedCount") == 0


def test_opening_tells_how_many_photos_are_new(qtbot: QtBot, start: Open, tmp_path: Path) -> None:
    session = start(FakeEngine)
    photos = [save_photo(tmp_path / f"{number}.png") for number in range(3)]

    def counts() -> tuple[int, int]:
        return session.property("addedCount"), session.property("knownCount")

    session.open(photos[:2])
    assert counts() == (2, 0)
    session.open(photos)
    assert counts() == (1, 2)
    session.step(1)
    assert counts() == (0, 0)


def test_folders_and_photos_can_be_opened_together(
    qtbot: QtBot, start: Open, tmp_path: Path
) -> None:
    folder, empty = tmp_path / "folder", tmp_path / "empty"
    folder.mkdir()
    empty.mkdir()
    save_photo(folder / "b.png")
    save_photo(folder / "c.png")
    session = start(FakeEngine)

    session.open([save_photo(tmp_path / "a.png"), *map(QUrl.fromLocalFile, (folder, empty))])

    assert (session.property("addedCount"), session.property("emptyFolderCount")) == (3, 1)
    session.step(1)
    assert session.property("currentName") == "b.png"
    assert session.property("emptyFolderCount") == 0


def test_the_folder_of_the_last_photos_is_remembered(
    qtbot: QtBot, start: Open, tmp_path: Path
) -> None:
    first, second, empty = (tmp_path / name for name in ("first", "second", "empty"))
    for folder in (first, second, empty):
        folder.mkdir()
    photo = save_photo(first / "a.png")
    save_photo(second / "b.png")
    session = start(FakeEngine)

    def remembered_after(*urls: QUrl) -> Path:
        session.open(list(urls))
        return Path(session.property("photoFolder").toLocalFile())

    assert session.property("photoFolder").isEmpty()
    assert remembered_after(photo) == first
    assert remembered_after(QUrl.fromLocalFile(second)) == second
    assert remembered_after(QUrl.fromLocalFile(empty)) == second
    assert remembered_after(QUrl("https://example.com/beetle.jpg")) == second
    assert remembered_after(QUrl.fromLocalFile(second), photo) == first
    session.clear()
    assert session.property("photoFolder") == QUrl.fromLocalFile(first)


def test_file_dialog_shows_camera_names(qtbot: QtBot, start: Open) -> None:
    patterns = start(FakeEngine).property("filePatterns").split()

    assert {"*.jpg", "*.JPG", "*.HIF", "*.heic", "*.tiff"} <= set(patterns)


@pytest.mark.parametrize("opens", [True, False])
def test_the_folder_is_opened_if_the_file_cannot_be_selected(
    qtbot: QtBot, start: Open, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, opens: bool
) -> None:
    opened: list[QUrl] = []

    class FileManager:
        @staticmethod
        def openUrl(url: QUrl) -> bool:
            opened.append(url)
            return opens

    monkeypatch.setattr(session_view_model, "QDesktopServices", FileManager)
    monkeypatch.setattr(session_view_model, "reveal", lambda path: Revealed.NOT_SELECTED)
    session = start(FakeEngine)
    session.revealCurrent()
    session.open([save_photo(tmp_path / "a.png")])

    session.revealCurrent()

    qtbot.waitUntil(lambda: opened == [QUrl.fromLocalFile(tmp_path)])
    problem = "" if opens else "The folder of a.png could not be opened"
    wait_for(qtbot, session, revealProblem=problem)
