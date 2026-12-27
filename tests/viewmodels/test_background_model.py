from pytestqt.qtbot import QtBot

from cutout.core import main_view
from cutout.viewmodels import BackgroundModel
from cutout.viewmodels.qt_types import qml_name

Choice = BackgroundModel.Choice


def test_every_background_has_a_name_in_qml() -> None:
    names = [choice.name for choice in Choice]
    assert [qml_name(background) for background in main_view.Background] == names


def test_background_can_be_chosen_and_switched(qtbot: QtBot) -> None:
    model = BackgroundModel()
    assert model.property("current") == Choice.Checkerboard

    with qtbot.waitSignal(model.changed):
        model.setProperty("current", Choice.Black.value)
    assert model.property("current") == Choice.Black
    with qtbot.waitSignal(model.changed):
        model.next()
    assert model.property("current") == Choice.Checkerboard
