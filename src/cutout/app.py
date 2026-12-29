"""Application entry point."""

import argparse
import os
import sys
from importlib.metadata import version
from pathlib import Path

from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle

from cutout.core.app_info import installer_name
from cutout.core.cutout_engine import CutoutEngine
from cutout.core.model_file import MODEL, data_dir
from cutout.core.model_installer import ModelInstaller, remove_unfinished
from cutout.core.running_mutex import hold_running_mutex
from cutout.core.update_feed import FEED_URL
from cutout.core.updater import Updater
from cutout.viewmodels import SessionViewModel, UpdateViewModel
from cutout.viewmodels.photo_images import PROVIDER_ID

QML_DIR = Path(__file__).parent / "qml"


def main() -> int:
    """Run the application and return its exit code."""
    options = _parse_options()
    # Imported here, so that a normal start does not load more than it needs.
    if options.self_test:
        from cutout.core import self_test

        return self_test.run()
    if options.measure:
        from cutout.core import measure
        from cutout.core.onnx_session import Processor, default_processor

        processor = default_processor()
        if options.cpu or options.gpu:
            processor = Processor.CPU if options.cpu else Processor.COREML_GPU
        return measure.run(options.measure, processor)
    hold_running_mutex()
    app = QGuiApplication(sys.argv)
    if sys.platform != "darwin":
        # The bundle has the icon on macOS, where Qt would replace the one in the Dock.
        app.setWindowIcon(QIcon(str(QML_DIR / "icon.svg")))
    # Linux finds the entry in the app menu with it, see DESKTOP_FILE in tools/installers.py.
    app.setDesktopFileName("de.ken.cutout")
    QQuickStyle.setStyle(control_style(sys.platform))
    session = SessionViewModel(load_model, ModelInstaller(MODEL, data_dir(), space_to_load))
    updater = Updater(FEED_URL, version("cutout"), installer_name())
    updates = UpdateViewModel(updater, data_dir())
    engine = load_window(session, updates)
    if not engine.rootObjects():
        return 1
    session.loadModel()
    updates.check_at_start()
    exit_code = app.exec()
    is_checking = updates.stop()
    if session.stop() or is_checking:
        # A model call or a server can take many seconds and cannot be interrupted. A normal exit
        # would wait for them, or remove libraries that the model still uses.
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(exit_code)
    # The window uses the view models until it is gone.
    del engine
    return exit_code


def control_style(platform: str) -> str:
    """Return the style of the controls that looks native on a platform."""
    return {"darwin": "macOS", "win32": "FluentWinUI3"}.get(platform, "Fusion")


def load_window(session: SessionViewModel, updates: UpdateViewModel) -> QQmlApplicationEngine:
    """Open the main window for a session. Only main looks for updates after that."""
    engine = QQmlApplicationEngine()
    engine.addImageProvider(PROVIDER_ID, session.tile_provider)
    engine.setInitialProperties({"session": session, "updates": updates})
    engine.load(QML_DIR / "Main.qml")
    return engine


def load_model() -> CutoutEngine:
    """Load the real cutout model. Only main does this, so that no test uses it by accident."""
    remove_unfinished(data_dir())
    # Imported here, because this can take longer than opening the window.
    from cutout.core.birefnet import load_birefnet

    return load_birefnet()


def space_to_load() -> int:
    """Return how much disk space the first loading of the real model needs."""
    from cutout.core import birefnet

    return birefnet.space_to_load()


def _parse_options() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="cutout", allow_abbrev=False)
    parser.add_argument("--self-test", action="store_true", help="check the native libraries")
    parser.add_argument(
        "--measure", type=Path, metavar="PHOTO", help="print time and memory for one cutout"
    )
    processor = parser.add_mutually_exclusive_group()
    processor.add_argument("--cpu", action="store_true", help="measure on the CPU")
    processor.add_argument("--gpu", action="store_true", help="measure on the GPU")
    # Qt has options of its own.
    return parser.parse_known_args()[0]
