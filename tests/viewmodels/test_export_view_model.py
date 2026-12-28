from collections.abc import Callable, Iterator
from pathlib import Path
from threading import Event

import pytest
from fake_engine import FakeEngine, PausedEngine
from main_window import exporter_of
from model_server import no_installer
from PIL import Image
from PySide6.QtCore import QObject, QUrl
from pytestqt.qtbot import QtBot

from cutout.core import exporter as core_exporter
from cutout.core.cutout_engine import CutoutEngine
from cutout.core.export import ExportTarget, OpenPhotos
from cutout.viewmodels import ExportViewModel, SessionViewModel, export_view_model

type Start = Callable[[CutoutEngine, int], SessionViewModel]


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    folder = tmp_path / "export"
    folder.mkdir()
    return folder


@pytest.fixture
def start(qtbot: QtBot, tmp_path: Path) -> Iterator[Start]:
    """Create a session with an engine and photos, and stop it at the end."""
    started: list[SessionViewModel] = []

    def create(engine: CutoutEngine, count: int) -> SessionViewModel:
        session = SessionViewModel(lambda: engine, no_installer())
        started.append(session)
        session.loadModel()
        session.open([save_photo(tmp_path / f"{number}.png") for number in range(count)])
        qtbot.waitUntil(lambda: exporter_of(session).property("available"))
        return session

    yield create
    for session in started:
        session.stop()


def save_photo(path: Path) -> QUrl:
    image = Image.new("RGB", (30, 20), "white")
    image.putpixel((3, 2), (255, 0, 0))
    image.save(path)
    return QUrl.fromLocalFile(path)


def start_export(session: SessionViewModel, folder: Path) -> ExportViewModel:
    exporter = exporter_of(session)
    exporter.chooseFolder(QUrl.fromLocalFile(folder))
    exporter.start(True)
    return exporter


def wait_for(qtbot: QtBot, item: QObject, **expected: object) -> None:
    def reached() -> bool:
        return all(item.property(name) == value for name, value in expected.items())

    qtbot.waitUntil(reached, timeout=10_000)


def names(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir())


def test_the_photo_i_look_at_does_not_wait_for_the_export(
    qtbot: QtBot, start: Start, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    writing, go_on = Event(), Event()
    write_export = core_exporter.write_export

    def slow_write(
        content: bytes, target: ExportTarget, photos: OpenPhotos, canceled: Callable[[], bool]
    ) -> Path:
        writing.set()
        go_on.wait(10)
        return write_export(content, target, photos, canceled)

    monkeypatch.setattr(core_exporter, "write_export", slow_write)
    session = start(FakeEngine(), 6)

    exporter = start_export(session, folder)

    qtbot.waitUntil(writing.is_set)
    session.select(5)
    wait_for(qtbot, session, hasCutout=True, readyCount=6)
    assert exporter.property("doneCount") == 0
    go_on.set()
    wait_for(qtbot, exporter, hasSummary=True, summaryExported=6, summaryTotal=6)
    assert names(folder) == [f"{number}_cutout.png" for number in range(6)]


def test_the_root_of_a_disk_is_called_by_its_path(
    start: Start, folder: Path, tmp_path: Path
) -> None:
    exporter = exporter_of(start(FakeEngine(), 1))
    assert (exporter.property("folder"), exporter.property("folderName")) == ("", "")

    for path, name in {folder: "export", Path(tmp_path.anchor): tmp_path.anchor}.items():
        exporter.chooseFolder(QUrl.fromLocalFile(path))
        assert (exporter.property("folder"), exporter.property("folderName")) == (str(path), name)


def test_clearing_and_a_second_export_are_refused(qtbot: QtBot, start: Start, folder: Path) -> None:
    engine = PausedEngine()
    session = start(engine, 3)
    exporter = start_export(session, folder)
    wait_for(qtbot, exporter, interruptedByClosing=True, totalCount=3)

    session.clear()
    exporter.start(False)

    assert session.property("count") == 3
    engine.allow(3)
    wait_for(qtbot, exporter, active=False, summaryExported=3)
    session.clear()
    assert session.property("count") == 0
    assert not exporter.property("available")


def test_a_changed_photo_is_computed_again(
    qtbot: QtBot, start: Start, folder: Path, tmp_path: Path
) -> None:
    session = start(FakeEngine(), 5)
    wait_for(qtbot, session, readyCount=5)
    image = Image.new("RGB", (90, 80), "white")
    image.putpixel((70, 60), (255, 0, 0))
    image.save(tmp_path / "4.png")

    exporter = start_export(session, folder)

    wait_for(qtbot, exporter, hasSummary=True, summaryExported=5)
    with Image.open(folder / "4_cutout.png") as cutout:
        assert cutout.size == (33, 33)
        assert cutout.getpixel((16, 16)) == (255, 0, 0, 255)


def test_stopping_during_a_write_leaves_no_file(
    qtbot: QtBot, start: Start, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    writing = Event()
    write_export = core_exporter.write_export

    def write_until_canceled(
        content: bytes, target: ExportTarget, photos: OpenPhotos, canceled: Callable[[], bool]
    ) -> Path:
        def wait_until_canceled() -> bool:
            assert names(folder)
            writing.set()
            while not canceled():
                pass
            return True

        return write_export(content, target, photos, wait_until_canceled)

    monkeypatch.setattr(core_exporter, "write_export", write_until_canceled)
    session = start(FakeEngine(), 2)
    start_export(session, folder)
    qtbot.waitUntil(writing.is_set)

    assert not session.stop()

    assert names(folder) == []


def test_the_folder_is_opened_in_the_file_manager(
    qtbot: QtBot, start: Start, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[QUrl] = []

    class FileManager:
        @staticmethod
        def openUrl(url: QUrl) -> bool:
            opened.append(url)
            return True

    monkeypatch.setattr(export_view_model, "QDesktopServices", FileManager)
    session = start(FakeEngine(), 1)
    exporter = exporter_of(session)
    assert not exporter.openFolder()
    start_export(session, folder)
    wait_for(qtbot, exporter, hasSummary=True)

    assert exporter.openFolder()
    assert opened == [QUrl.fromLocalFile(folder)]
    (folder / "0_cutout.png").unlink()
    folder.rmdir()
    assert not exporter.openFolder()
    assert len(opened) == 1
