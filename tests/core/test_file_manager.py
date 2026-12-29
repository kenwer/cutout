import subprocess
from pathlib import Path

import pytest

from cutout.core import file_manager
from cutout.core.file_manager import Revealed, reveal


class Commands:
    """Stands in for subprocess.run, so that no file manager opens."""

    def __init__(self) -> None:
        self.started: list[list[str]] = []
        self.exit_code = 0
        self.error: Exception | None = None

    def run(self, command: list[str], **_: object) -> subprocess.CompletedProcess[bytes]:
        self.started.append(command)
        if self.error:
            raise self.error
        return subprocess.CompletedProcess(command, self.exit_code)


@pytest.fixture
def commands(monkeypatch: pytest.MonkeyPatch) -> Commands:
    commands = Commands()
    monkeypatch.setattr(subprocess, "run", commands.run)
    return commands


@pytest.fixture
def photo(tmp_path: Path) -> Path:
    path = tmp_path / "beetle, 1.jpg"
    path.touch()
    return path


def test_finder_selects_the_file(commands: Commands, photo: Path) -> None:
    assert reveal(photo, "darwin") is Revealed.SELECTED
    assert commands.started == [["/usr/bin/open", "-R", str(photo)]]


@pytest.mark.parametrize(
    ("works", "result"), [(True, Revealed.SELECTED), (False, Revealed.NOT_SELECTED)]
)
def test_explorer_selects_the_file(
    commands: Commands, photo: Path, monkeypatch: pytest.MonkeyPatch, works: bool, result: Revealed
) -> None:
    selected: list[Path] = []

    def select(path: Path) -> bool:
        selected.append(path)
        return works

    monkeypatch.setattr(file_manager, "select_file", select)
    assert reveal(photo, "win32") is result
    assert selected == [photo]
    assert not commands.started


def test_linux_gets_an_address_without_commas(commands: Commands, photo: Path) -> None:
    assert reveal(photo, "linux") is Revealed.SELECTED
    (command,) = commands.started
    (address,) = (part for part in command if part.startswith("array:string:file:///"))
    assert address.endswith("/beetle%2C%201.jpg")


@pytest.mark.parametrize(
    ("exit_code", "error"),
    [(1, None), (0, FileNotFoundError()), (0, subprocess.TimeoutExpired("dbus-send", 30))],
)
def test_a_file_manager_that_cannot_select_is_reported(
    commands: Commands, photo: Path, exit_code: int, error: Exception | None
) -> None:
    commands.exit_code = exit_code
    commands.error = error

    assert reveal(photo, "linux") is Revealed.NOT_SELECTED


def test_a_missing_file_starts_nothing(commands: Commands, tmp_path: Path) -> None:
    assert reveal(tmp_path / "gone.jpg") is Revealed.MISSING
    assert not commands.started
