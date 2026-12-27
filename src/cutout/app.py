"""Application entry point."""

import sys
from pathlib import Path

from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine

# Imported because it registers the QML types.
import cutout.viewmodels  # noqa: F401  # pyright: ignore[reportUnusedImport]

QML_DIR = Path(__file__).parent / "qml"


def main() -> int:
    """Run the application and return its exit code."""
    if "--self-test" in sys.argv[1:]:
        # Imported here, so that a normal start does not load the image libraries.
        from cutout.core import self_test

        return self_test.run()
    app = QGuiApplication(sys.argv)
    engine = QQmlApplicationEngine()
    engine.load(QML_DIR / "Main.qml")
    if not engine.rootObjects():
        return 1
    return app.exec()
