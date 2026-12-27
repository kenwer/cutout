import sys
from importlib.metadata import version

from pytestqt.qtbot import QtBot

from cutout.viewmodels import AppViewModel


def test_title_shows_installed_version(qtbot: QtBot) -> None:
    assert AppViewModel().property("title") == f"Cutout {version('cutout')}"


def test_shortcut_is_written_as_on_the_platform(qtbot: QtBot) -> None:
    expected = "\u23181" if sys.platform == "darwin" else "Ctrl+1"
    assert AppViewModel().shortcutText("Ctrl+1") == expected
