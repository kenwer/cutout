"""Load every QML file and fail on any warning.

Broken bindings are only runtime warnings in Qt. The qt_log_level_fail setting
in pyproject.toml turns them into test failures.
"""

import re
from pathlib import Path
from typing import Any

import pytest
from fake_engine import FakeEngine
from main_window import exporter_of, model_of
from model_server import no_installer
from PySide6.QtCore import QUrl
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickItem
from pytestqt.qtbot import QtBot
from releases import no_updates

from cutout.app import QML_DIR
from cutout.viewmodels import (
    AppViewModel,
    BackgroundModel,
    SessionViewModel,
    ViewTransformModel,
)

QML_FILES = sorted(QML_DIR.rglob("*.qml"))

SESSION = SessionViewModel(FakeEngine, no_installer())
EXPORTER = exporter_of(SESSION)
MODEL = model_of(SESSION)
KEY_TARGET = QQuickItem()
UPDATES = no_updates()
LICENSE = {"source": "https://127.0.0.1", "markdown": "# License"}
# Values for files whose root object has required properties, by file name.
INITIAL_PROPERTIES: dict[str, dict[str, Any]] = {
    "AboutDialog.qml": {**LICENSE, "width": 400, "maximumHeight": 300},
    "ActionButton.qml": {"shortcutText": "Ctrl+A"},
    "ClearDialog.qml": {"count": 3, "width": 400},
    "CloseDialog.qml": {"width": 400},
    "ExistingFilesDialog.qml": {"exporter": EXPORTER, "width": 400},
    "ExportFlow.qml": {"exporter": EXPORTER, "blocked": False},
    "ExportOptionsDialog.qml": {"exporter": EXPORTER},
    "ExportStatus.qml": {"exporter": EXPORTER, "hasMacStyle": False},
    "ExportSummaryDialog.qml": {"exporter": EXPORTER, "maximumHeight": 300},
    "LongText.qml": {"text": "# License", "name": "License"},
    "Main.qml": {"session": SESSION, "updates": UPDATES},
    "MainMenu.qml": {
        "backgrounds": BackgroundModel(),
        "blocked": False,
    },
    "ModelFlow.qml": {"model": MODEL, "blocked": False, "needsModel": True, **LICENSE},
    "ModelLicenseDialog.qml": {"markdown": "# License", "width": 400, "maximumHeight": 300},
    "ModelOfferDialog.qml": {"model": MODEL, "source": LICENSE["source"], "width": 400},
    "ModelStatus.qml": {"model": MODEL},
    "PhotoCanvas.qml": {
        "view": ViewTransformModel(),
        "originalTiles": [],
        "cutoutTiles": [],
        "background": 0,
        "showsOriginal": False,
    },
    "PhotoList.qml": {"session": SESSION},
    "PhotoMessage.qml": {"session": SESSION},
    "PhotoRow.qml": {"name": "beetle.jpg", "photoState": 0},
    "PhotoToolBar.qml": {
        "appModel": AppViewModel(),
        "session": SESSION,
        "backgrounds": BackgroundModel(),
        "backgroundKey": "B",
        "showsOriginal": False,
        "blocked": False,
        "keyTarget": KEY_TARGET,
    },
    "StatusLine.qml": {
        "session": SESSION,
        "updates": UPDATES,
        "modelProblem": "",
        "hasMacStyle": False,
    },
    "UpdateDialog.qml": {"updates": UPDATES, "width": 400, "maximumHeight": 300},
    "UpdateFlow.qml": {"updates": UPDATES, "blocked": False},
}


@pytest.mark.parametrize("path", QML_FILES, ids=lambda path: path.name)
def test_qml_file_loads_without_warnings(qtbot: QtBot, path: Path) -> None:
    engine = QQmlEngine()
    action = QQmlComponent(engine)
    action.setData(b"import QtQuick.Controls\nAction {}", QUrl())
    names = re.findall(r"required property Action (\w+)", path.read_text())
    properties = {name: action.create() for name in names} | INITIAL_PROPERTIES.get(path.name, {})
    menu = QQmlComponent(engine)
    menu.setData(b"import QtQuick.Controls\nMenu {}", QUrl())
    names = re.findall(r"required property Menu (\w+)", path.read_text())
    properties |= {name: menu.create() for name in names}
    component = QQmlComponent(engine, str(path))
    item = component.createWithInitialProperties(properties)
    assert item is not None, component.errorString()
    # Gives deferred bindings and Component.onCompleted handlers time to run.
    qtbot.wait(50)
    item.deleteLater()


def test_qml_files_were_found() -> None:
    assert QML_FILES
