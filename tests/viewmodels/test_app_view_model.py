from importlib.metadata import version

from pytestqt.qtbot import QtBot

from cutout.viewmodels import AppViewModel


def test_title_shows_installed_version(qtbot: QtBot) -> None:
    assert AppViewModel().property("title") == f"Cutout {version('cutout')}"
