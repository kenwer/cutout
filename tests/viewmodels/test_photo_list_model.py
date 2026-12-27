from pathlib import Path

from PySide6.QtCore import QModelIndex, QPersistentModelIndex
from PySide6.QtTest import QAbstractItemModelTester
from pytestqt.qtbot import QtBot

from cutout.core.session import PhotoState, Session
from cutout.viewmodels import PhotoListModel
from cutout.viewmodels.qt_types import qml_name

State = PhotoListModel.State


def value(model: PhotoListModel, row: int, name: str) -> object:
    (role,) = (role for role, text in model.roleNames().items() if text == name.encode())
    return model.data(model.index(row), role)


def make_model(count: int) -> tuple[PhotoListModel, Session]:
    session = Session()
    model = PhotoListModel(session)
    model.add(Path(f"/photos/{number}.png") for number in range(count))
    return model, session


def test_every_state_has_a_name_in_qml() -> None:
    assert [qml_name(state) for state in PhotoState] == [state.name for state in State]


def test_rows_follow_the_session(qtbot: QtBot) -> None:
    model, _ = make_model(0)
    # Fails the test if the signals do not match the rows.
    tester = QAbstractItemModelTester(model, QAbstractItemModelTester.FailureReportingMode.Warning)
    inserted: list[tuple[int, int]] = []
    model.rowsInserted.connect(lambda _, first, last: inserted.append((first, last)))

    model.add([Path("/photos/a.png"), Path("/photos/b.png")])
    model.add([Path("/photos/b.png"), Path("/photos/c.png")])
    model.add([Path("/photos/c.png")])

    assert inserted == [(0, 1), (2, 2)]
    assert [value(model, row, "name") for row in range(3)] == ["a.png", "b.png", "c.png"]
    assert value(model, 0, "photoState") == State.Waiting
    model.clear()
    assert model.rowCount() == 0
    tester.deleteLater()


def changed_rows(model: PhotoListModel) -> list[int]:
    rows: list[int] = []

    def on_changed(first: QModelIndex, last: QPersistentModelIndex) -> None:
        rows.extend(range(first.row(), last.row() + 1))

    model.dataChanged.connect(on_changed)
    return rows


def test_a_change_of_one_photo_updates_only_its_row(qtbot: QtBot) -> None:
    model, session = make_model(1000)
    rows = changed_rows(model)
    photo = session.photos[500]

    model.refresh(photo)

    assert rows == [500]
    model.clear()
    model.refresh(photo)
    model.add([Path("/photos/other.png")])
    model.refresh(session.photos[0])
    assert rows == [500, 0]


def test_a_failed_photo_that_is_opened_again_is_updated(qtbot: QtBot) -> None:
    model, session = make_model(3)
    session.photos[1].error = "The file is empty"
    session.photos[2].error = "The file is empty"
    rows = changed_rows(model)

    model.add([session.photos[1].path])

    assert rows == [1]
    assert value(model, 1, "photoState") == State.Waiting
    assert value(model, 2, "photoState") == State.Failed
