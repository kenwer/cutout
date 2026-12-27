"""Load every QML file and fail on any warning.

Broken bindings are only runtime warnings in Qt. The qt_log_level_fail setting
in pyproject.toml turns them into test failures.
"""

from pathlib import Path
from typing import Any

import pytest
from PySide6.QtQml import QQmlComponent, QQmlEngine
from pytestqt.qtbot import QtBot

from cutout.app import QML_DIR
from cutout.viewmodels import ViewTransformModel

QML_FILES = sorted(QML_DIR.rglob("*.qml"))

# Values for files whose root object has required properties, by file name.
INITIAL_PROPERTIES: dict[str, dict[str, Any]] = {
    "ActionButton.qml": {"shortcutText": "Ctrl+A"},
    "PhotoCanvas.qml": {"view": ViewTransformModel(), "tiles": []},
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
