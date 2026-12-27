"""Application entry point."""

import os
import sys
from pathlib import Path

from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine

from cutout.core.cutout_engine import CutoutEngine
from cutout.viewmodels import SessionViewModel
from cutout.viewmodels.photo_images import PROVIDER_ID

QML_DIR = Path(__file__).parent / "qml"


def main() -> int:
    """Run the application and return its exit code."""
    if "--self-test" in sys.argv[1:]:
        # Imported here, so that a normal start does not load the image libraries.
        from cutout.core import self_test

        return self_test.run()
    app = QGuiApplication(sys.argv)
    session = SessionViewModel(load_model)
    engine = load_window(session)
    if not engine.rootObjects():
        return 1
    session.loadModel()
    exit_code = app.exec()
    if session.stop():
        # A model call can take several seconds and cannot be interrupted. A normal exit would wait
        # for it, or remove libraries that it still uses.
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(exit_code)
    # The window uses the session until it is gone.
    del engine
    return exit_code


def load_window(session: SessionViewModel) -> QQmlApplicationEngine:
    """Open the main window for a session."""
    engine = QQmlApplicationEngine()
    engine.addImageProvider(PROVIDER_ID, session.tile_provider)
    engine.setInitialProperties({"session": session})
    engine.load(QML_DIR / "Main.qml")
    return engine


def load_model() -> CutoutEngine:
    """Load the real cutout model. Only main does this, so that no test uses it by accident."""
    # Imported here, because this can take longer than opening the window.
    from cutout.core.birefnet import load_birefnet

    return load_birefnet()
