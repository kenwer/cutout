"""Load every QML file and fail on any warning.

Broken bindings are only runtime warnings in Qt. The qt_log_level_fail setting
in pyproject.toml turns them into test failures.
"""

from pathlib import Path
from typing import Any

import pytest
from fake_engine import FakeEngine
from main_window import exporter_of
from PySide6.QtQml import QQmlComponent, QQmlEngine
from pytestqt.qtbot import QtBot

from cutout.app import QML_DIR
from cutout.viewmodels import BackgroundModel, SessionViewModel, ViewTransformModel

QML_FILES = sorted(QML_DIR.rglob("*.qml"))

SESSION = SessionViewModel(FakeEngine)
EXPORTER = exporter_of(SESSION)
# Values for files whose root object has required properties, by file name.
INITIAL_PROPERTIES: dict[str, dict[str, Any]] = {
    "ActionButton.qml": {"shortcutText": "Ctrl+A"},
    "BackgroundButton.qml": {"model": BackgroundModel(), "choice": 0, "shortcutText": "B"},
    "ClearDialog.qml": {"count": 3, "width": 400},
    "CloseDialog.qml": {"width": 400},
    "ExistingFilesDialog.qml": {"exporter": EXPORTER, "width": 400},
    "ExportFlow.qml": {"exporter": EXPORTER},
    "ExportOptionsDialog.qml": {"exporter": EXPORTER},
    "ExportStatus.qml": {"exporter": EXPORTER},
    "ExportSummaryDialog.qml": {"exporter": EXPORTER, "maximumHeight": 300},
    "Main.qml": {"session": SESSION},
    "PhotoCanvas.qml": {
        "view": ViewTransformModel(),
        "originalTiles": [],
        "cutoutTiles": [],
        "background": 0,
        "showsOriginal": False,
    },
    "PhotoMessage.qml": {"session": SESSION},
    "PhotoRow.qml": {"name": "beetle.jpg", "photoState": 0},
}


@pytest.mark.parametrize("path", QML_FILES, ids=lambda path: path.name)
def test_qml_file_loads_without_warnings(qtbot: QtBot, path: Path) -> None:
    engine = QQmlEngine()
    component = QQmlComponent(engine, str(path))
    item = component.createWithInitialProperties(INITIAL_PROPERTIES.get(path.name, {}))
    assert item is not None, component.errorString()
    # Gives deferred bindings and Component.onCompleted handlers time to run.
    qtbot.wait(50)
    item.deleteLater()


def test_qml_files_were_found() -> None:
    assert QML_FILES
