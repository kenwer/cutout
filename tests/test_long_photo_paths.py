"""Everything that accesses photos and exports, in folders that need long_path.

On Windows, one of them has a really long path. On every system, the other one is only reachable
through long_path: the tests replace this function, so an access that leaves it out finds nothing.
"""

import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import NamedTuple

import pytest
from fake_engine import FakeEngine
from main_window import exporter_of
from model_server import no_installer
from PIL import Image
from PySide6.QtCore import QByteArray, QObject, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from pytestqt.qtbot import QtBot

from cutout.core import export, file_manager
from cutout.core.export import ExportTarget, OpenPhotos, write_export
from cutout.core.file_manager import Revealed, reveal
from cutout.core.image_files import CutoutError
from cutout.core.long_paths import long_path, real_path
from cutout.viewmodels import SessionViewModel, session_view_model

if sys.platform == "win32":
    import ctypes
    import winreg

    def long_paths_enabled() -> bool:
        path = r"SYSTEM\CurrentControlSet\Control\FileSystem"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
            return bool(winreg.QueryValueEx(key, "LongPathsEnabled")[0])


class Folder(NamedTuple):
    """A folder as the app gets it, and as the tests can access it."""

    path: Path
    accessible: Path

    def names(self) -> list[str]:
        return sorted(path.name for path in self.accessible.iterdir())

    def save(self, name: str, color: str = "red", size: tuple[int, int] = (30, 20)) -> Path:
        """Save a photo in which the fake engine finds a spot, and return its path for the app."""
        image = Image.new("RGB", size, "white")
        image.paste(color, (3, 2, 6, 5))
        image.save(self.accessible / name)
        return self.path / name


@pytest.fixture(params=["redirected", "long"])
def folder(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Folder:
    if request.param == "long":
        path = tmp_path.joinpath(*(str(number) * 100 for number in range(3)))
        long_path(path).mkdir(parents=True)
        if sys.platform == "win32" and not long_paths_enabled():
            with pytest.raises(FileNotFoundError):
                path.stat()
        return Folder(path, long_path(path))

    missing, real = tmp_path / "missing", tmp_path / "real"
    real.mkdir()

    def redirect(path: Path) -> Path:
        return real / path.relative_to(missing) if path.is_relative_to(missing) else path

    for name, module in list(sys.modules.items()):
        if name.startswith("cutout.") and hasattr(module, "long_path"):
            monkeypatch.setattr(module, "long_path", redirect)
    return Folder(missing, real)


@pytest.fixture
def session(qtbot: QtBot) -> Iterator[SessionViewModel]:
    session = SessionViewModel(FakeEngine, no_installer())
    session.loadModel()
    yield session
    session.stop()


@pytest.fixture
def wait_for(qtbot: QtBot) -> Callable[..., None]:
    def wait(item: QObject, **expected: object) -> None:
        def reached() -> bool:
            return all(item.property(name) == value for name, value in expected.items())

        qtbot.waitUntil(reached, timeout=10_000)

    return wait


def test_photos_are_opened_exported_and_replaced(
    session: SessionViewModel,
    folder: Folder,
    wait_for: Callable[..., None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    folder.save("a.png")
    folder.save("b.png")
    session.open([QUrl.fromLocalFile(folder.path)])
    wait_for(session, count=2, readyCount=2, currentName="a.png")

    # Opened a second time, also with another name
    (folder.accessible / "c.png").hardlink_to(folder.accessible / "a.png")
    session.open([QUrl.fromLocalFile(folder.path / name) for name in ("a.png", "c.png")])
    assert (session.property("count"), session.property("knownCount")) == (2, 2)

    exporter = exporter_of(session)
    exporter.chooseFolder(QUrl.fromLocalFile(folder.path))
    exporter.start(False)
    wait_for(exporter, hasSummary=True, summaryExported=2)
    exported = ["a.png", "a_cutout.png", "b.png", "b_cutout.png", "c.png"]
    assert folder.names() == exported

    # The export notices the changed photo and makes a new cutout of it.
    folder.save("a.png", size=(50, 40))
    exporter.start(False)
    wait_for(exporter, asking=True, existingCount=2)
    exporter.answer(True)
    wait_for(exporter, active=False, summaryExported=2)
    assert folder.names() == exported
    with Image.open(folder.accessible / "a_cutout.png") as image:
        assert image.size == (50, 40)

    opened: list[QUrl] = []

    def open_url(url: QUrl) -> bool:
        opened.append(url)
        return True

    monkeypatch.setattr(QDesktopServices, "openUrl", open_url)
    assert exporter.openFolder()
    assert opened == [QUrl.fromLocalFile(folder.path)]


def test_an_open_photo_is_not_replaced(folder: Folder) -> None:
    (folder.accessible / "x_cutout.png").write_bytes(b"photo")
    (folder.accessible / "link").symlink_to(folder.accessible, target_is_directory=True)
    (folder.accessible / "hard.png").hardlink_to(folder.accessible / "x_cutout.png")
    target = ExportTarget(Path("x.jpg"), folder.path, replaces=True)

    by_path = OpenPhotos([folder.path / "link" / "x_cutout.png"])
    # Like an image editor that saves by renaming a new file, so only the path is the same
    (folder.accessible / "new").write_bytes(b"edited")
    (folder.accessible / "new").replace(folder.accessible / "x_cutout.png")
    assert write_export(b"png", target, by_path) == folder.path / "x_cutout_2.png"

    (folder.accessible / "hard.png").unlink()
    (folder.accessible / "hard.png").hardlink_to(folder.accessible / "x_cutout.png")
    by_file = OpenPhotos([folder.path / "hard.png"])
    assert write_export(b"png", target, by_file) == folder.path / "x_cutout_3.png"
    assert (folder.accessible / "x_cutout.png").read_bytes() == b"edited"


def test_a_failed_export_leaves_no_file(folder: Folder, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_: object) -> None:
        raise OSError(28, "No space left on device")

    target = ExportTarget(Path("x.jpg"), folder.path)
    monkeypatch.setattr(Path, "replace", fail)
    with pytest.raises(CutoutError, match="No space"):
        write_export(b"png", target, OpenPhotos([]))
    assert folder.names() == []
    monkeypatch.setattr(export.os, "fsync", fail)
    with pytest.raises(CutoutError, match="No space"):
        write_export(b"png", target, OpenPhotos([]))
    assert folder.names() == []


def test_the_file_manager_gets_the_path_without_the_prefix(
    folder: Folder, monkeypatch: pytest.MonkeyPatch
) -> None:
    selected: list[Path] = []
    monkeypatch.setattr(file_manager, "select_file", selected.append)
    path = folder.save("a.png")
    assert reveal(path, "win32") is Revealed.NOT_SELECTED
    assert selected == [path]
    assert reveal(folder.path / "missing.png", "win32") is Revealed.MISSING


def test_a_link_keeps_its_name(session: SessionViewModel, tmp_path: Path) -> None:
    folder = Folder(tmp_path, tmp_path)
    folder.save("photo~1.png")
    (tmp_path / "link~1.png").symlink_to(tmp_path / "photo~1.png")
    (tmp_path / "folder~1").symlink_to(tmp_path, target_is_directory=True)
    path = tmp_path / "folder~1" / "link~1.png"
    session.open([QUrl.fromLocalFile(path)])
    assert session.property("currentName") == path.name
    assert session.property("photoFolder") == QUrl.fromLocalFile(path.parent)


def test_a_drop_without_addresses(
    session: SessionViewModel, folder: Folder, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = [folder.save("a.png"), None, folder.save("b.png")]
    monkeypatch.setattr(session_view_model, "dropped_paths", lambda data: paths if data else [])
    session.openDrop([], QByteArray(b"data"))
    assert (session.property("addedCount"), session.property("refusedCount")) == (2, 1)
    assert session.property("photoFolder") == QUrl.fromLocalFile(folder.path)
    session.openDrop([], QByteArray())
    assert (session.property("addedCount"), session.property("refusedCount")) == (0, 0)


if sys.platform == "win32":

    def short_path(path: Path) -> str:
        """Return a path with the prefix and with short names, if the drive has them."""
        buffer = ctypes.create_unicode_buffer(32768)
        get = ctypes.WinDLL("kernel32").GetShortPathNameW
        assert get(str(long_path(path)), buffer, len(buffer))
        return buffer.value

    @pytest.mark.parametrize("folder", ["long"], indirect=True)
    def test_short_names_and_the_prefix_are_not_shown(
        session: SessionViewModel, folder: Folder, wait_for: Callable[..., None]
    ) -> None:
        path = folder.save("Holocentrus adscensionis.png")
        short = short_path(path)
        if "~" not in Path(short).name:
            pytest.skip("This drive has no short names")
        for form in (short.removeprefix("\\\\?\\"), short, str(long_path(path)), str(path)):
            session.open([QUrl.fromLocalFile(form)])
            wait_for(session, count=1, readyCount=1, currentName=path.name)
            assert session.property("photoFolder") == QUrl.fromLocalFile(path.parent)
        session.copyCurrentName()
        assert QGuiApplication.clipboard().text() == path.name

    def test_a_drive_made_with_subst_keeps_its_letter(tmp_path: Path) -> None:
        folder = tmp_path / "a folder with a long name"
        folder.mkdir()
        (folder / "a photo with a long name.png").touch()
        name = Path(short_path(folder / "a photo with a long name.png")).name
        if "~" not in name:
            pytest.skip("This drive has no short names")
        subprocess.run(["subst", "Q:", str(folder)], check=True)
        try:
            assert real_path(Path("Q:\\") / name) == Path("Q:\\a photo with a long name.png")
        finally:
            subprocess.run(["subst", "Q:", "/D"], check=True)
