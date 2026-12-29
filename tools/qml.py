"""Lint, format and screenshot the QML files.

qmllint cannot see types defined in Python. This script first generates a QML
module description from the view models, so that a misspelled property name is
reported instead of an unresolved import.
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PySide6.QtCore import QObject
    from PySide6.QtQuick import QQuickWindow

    from cutout.viewmodels import PhotoListModel

ROOT = Path(__file__).resolve().parent.parent
QML_DIR = ROOT / "src" / "cutout" / "qml"
VIEWMODEL_DIR = ROOT / "src" / "cutout" / "viewmodels"
BUILD_DIR = ROOT / "build"
MODULE = "Cutout"
# For a version that does not exist
NOTES = """### Added

- Leave photos out of the export with a checkbox in the list
- Export as TIFF, with the same bit depth as the photo

### Fixed

- Photos on a network drive open again after the drive was disconnected
"""
# pyside6-metaobjectdump writes these Python types as they are. PySide converts them like this.
QT_TYPES = {"float": "double", "list": "QList<QVariant>"}


def qml_files() -> list[Path]:
    """Return all QML files of the app."""
    return sorted(QML_DIR.rglob("*.qml"))


def generate_module() -> Path:
    """Describe the Python QML types for qmllint and return the import path."""
    import_path = BUILD_DIR / "qmltypes"
    shutil.rmtree(import_path, ignore_errors=True)
    module_dir = import_path / MODULE
    module_dir.mkdir(parents=True)

    dumps: list[Path] = []
    for source in sorted(VIEWMODEL_DIR.rglob("*.py")):
        if "@Qml" not in source.read_text(encoding="utf-8"):
            continue
        dump = import_path / f"{source.stem}.json"
        subprocess.run(["pyside6-metaobjectdump", source, "-o", dump], check=True)
        text = dump.read_text(encoding="utf-8")
        for python_type, qt_type in QT_TYPES.items():
            text = text.replace(f'"type": "{python_type}"', f'"type": "{qt_type}"')
        dump.write_text(text, encoding="utf-8")
        dumps.append(dump)

    if dumps:
        # The registrar warns that it cannot find QObject, which is harmless,
        # so its output is only shown when it fails.
        command: list[str | Path] = [
            "pyside6-qmltyperegistrar",
            "--generate-qmltypes",
            module_dir / "types.qmltypes",
            "--import-name",
            MODULE,
            "--major-version",
            "1",
            "-o",
            import_path / "unused.cpp",
            *dumps,
        ]
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode != 0:
            sys.exit(result.stdout + result.stderr)
        (module_dir / "qmldir").write_text(f"module {MODULE}\ntypeinfo types.qmltypes\n")
    return import_path


def lint() -> int:
    """Run qmllint and treat every warning as a failure."""
    import_path = generate_module()
    command: list[str | Path] = [
        "pyside6-qmllint",
        "-I",
        import_path,
        "--max-warnings",
        "0",
        *qml_files(),
    ]
    return 1 if subprocess.run(command).returncode else 0


def check_format() -> int:
    """Report QML files that qmlformat would change."""
    failed = False
    for path in qml_files():
        result = subprocess.run(["pyside6-qmlformat", path], capture_output=True)
        if result.returncode != 0:
            print(result.stderr.decode(), file=sys.stderr)
            failed = True
        # On Windows, the output has the line endings of Windows.
        elif result.stdout.replace(b"\r\n", b"\n") != path.read_bytes():
            print(f"Would reformat: {path.relative_to(ROOT)}")
            failed = True
    return int(failed)


def fix_format() -> int:
    """Format all QML files in place."""
    return subprocess.run(["pyside6-qmlformat", "-i", *qml_files()]).returncode


def screenshot() -> int:
    """Render the main window without a display, in the states that the user can see.

    The controls have the Fusion style, because the macOS style needs a real window. To see what
    users of macOS see, set QT_QPA_PLATFORM=cocoa. Windows then open on the screen.
    """
    # Qt reads these when it is first loaded, hence the imports below them.
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if os.environ["QT_QPA_PLATFORM"] == "offscreen":
        os.environ.setdefault("QT_QUICK_BACKEND", "software")
    sys.path.insert(0, str(ROOT / "tests"))

    from fake_engine import PausedEngine
    from main_window import exporter_of, model_of
    from model_server import no_installer, run_server
    from PySide6.QtCore import QDeadlineTimer, QEvent, QPoint, Qt, QUrl
    from PySide6.QtGui import QColor, QGuiApplication, QImage
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickWindow
    from PySide6.QtQuickControls2 import QQuickStyle
    from PySide6.QtTest import QTest
    from releases import feed, no_updates, release, updates_from

    from cutout.app import control_style, load_window
    from cutout.core.cutout_engine import CutoutEngine
    from cutout.core.model_file import MODEL, ModelMissingError, ModelVersion
    from cutout.core.model_installer import ModelInstaller
    from cutout.viewmodels import PhotoListModel, SessionViewModel, UpdateViewModel

    app = QGuiApplication([])
    offscreen = app.platformName() == "offscreen"
    QQuickStyle.setStyle("Fusion" if offscreen else control_style(sys.platform))
    target_dir = BUILD_DIR / "screenshots"
    target_dir.mkdir(parents=True, exist_ok=True)
    for old in target_dir.glob("*.png"):
        old.unlink()
    Message = SessionViewModel.Message
    PhotoState = PhotoListModel.State

    def open_window(
        load: Callable[[], CutoutEngine],
        installer: ModelInstaller | None = None,
        updates: UpdateViewModel | None = None,
    ) -> tuple[SessionViewModel, QQuickWindow]:
        session = SessionViewModel(load, installer or no_installer())
        updates = updates or no_updates()
        engine = load_window(session, updates)
        opened.append((session, updates, engine))
        window = engine.rootObjects()[0]
        assert isinstance(window, QQuickWindow)
        session.loadModel()
        return session, window

    def wait_until(condition: Callable[[], bool]) -> None:
        deadline = QDeadlineTimer(10_000)
        while not condition():
            if deadline.hasExpired():
                sys.exit("The window did not reach the expected state")
            app.processEvents()

    def wait(session: QObject, **expected: int) -> None:
        """Wait for values of a view model, so that the pictures do not depend on the speed."""
        wait_until(lambda: all(session.property(name) == value for name, value in expected.items()))

    def save(session: SessionViewModel, window: QQuickWindow, name: str) -> None:
        photos = session.property("photos")
        while any(row_state(photos, row) == PhotoState.Loading for row in range(photos.rowCount())):
            app.processEvents()
        # The progress indicator fades in.
        QTest.qWait(500)
        target = target_dir / f"Main-{name}.png"
        if not window.grabWindow().save(str(target)):
            sys.exit(f"Could not write {target}")
        print(target)

    def model_missing() -> CutoutEngine:
        raise ModelMissingError("The cutout model is missing")

    # Keeps the windows open
    opened: list[tuple[SessionViewModel, UpdateViewModel, QQmlApplicationEngine]] = []
    with tempfile.TemporaryDirectory() as folder:
        beetle, plate, notes, moth, wasp = paths = [
            Path(folder) / name
            for name in ("beetle.png", "empty plate.png", "notes.jpg", "moth.png", "wasp.png")
        ]
        for path in (beetle, moth, wasp):
            draw_beetle(path)
        empty = QImage(1800, 1200, QImage.Format.Format_RGB888)
        empty.fill(QColor("#dcd6c4"))
        empty.save(str(plate))
        notes.write_text("not a photo")
        urls = [QUrl.fromLocalFile(path) for path in paths]

        # Enough for the beetle and the plate. The moth is then computed until the end.
        engine = PausedEngine(allowed=2)
        session, window = open_window(lambda: engine)
        save(session, window, "empty")
        session.open(urls)
        wait(session, readyCount=1, failedCount=2, message=Message.Nothing)
        save(session, window, "ready")
        choose_background(window, "White")
        save(session, window, "ready-white")
        choose_background(window, "Black")
        save(session, window, "ready-black")
        # A native menu would not be in the picture and wait for the user.
        if offscreen:
            QTest.mouseClick(window, Qt.MouseButton.RightButton, pos=QPoint(60, 50))
            save(session, window, "photo-menu")
            QTest.keyClick(window, Qt.Key.Key_Escape)
        QTest.keyPress(window, Qt.Key.Key_O)
        save(session, window, "original")
        QTest.keyRelease(window, Qt.Key.Key_O)
        size = window.size()
        window.resize(window.minimumSize())
        save(session, window, "small")
        window.resize(size)
        choose_background(window, "Checkerboard")
        session.select(paths.index(plate))
        wait(session, message=Message.NoCutout, hasImage=True)
        save(session, window, "no-object")
        session.select(paths.index(notes))
        save(session, window, "unreadable")
        session.select(paths.index(moth))
        wait(session, message=Message.Computing)
        save(session, window, "computing")
        session.select(paths.index(wasp))
        wait(session, message=Message.Waiting)
        save(session, window, "waiting")
        trigger(window, "Clear list")
        save(session, window, "clear-list")
        engine.allow(len(paths))
        session.stop()

        for name, size in {"model": (960, 640), "model-small": (640, 400)}.items():
            with run_server() as server:
                # The size of the real model, so that the dialogs show it
                model = ModelVersion(server.url, MODEL.size, MODEL.sha256)
                installer = ModelInstaller(model, Path(folder) / name)
                session, window = open_window(model_missing, installer)
                window.resize(*size)
                wait(session, needsModelFile=True)
                save(session, window, f"{name}-missing-no-photos")
                session.open(urls)
                wait(session, message=Message.ModelMissing)
                save(session, window, f"{name}-missing")
                trigger(window, "About")
                save(session, window, f"{name}-about")
                press_button(window, "Close")
                press_button(window, "Get the model...")
                save(session, window, f"{name}-offer")
                press_button(window, "Download")
                save(session, window, f"{name}-license")
                # The server sends 150 MB and then waits.
                server.headers = {"Content-Length": str(model.size)}
                server.content = bytes(300_000_000)
                server.go_on.clear()
                press_button(window, "I accept")
                downloader = model_of(session)
                wait_until(lambda downloader=downloader: downloader.property("done") >= 149_000_000)
                save(session, window, f"{name}-progress")
                server.go_on.set()
                wait_until(lambda downloader=downloader: downloader.property("problem"))
                save(session, window, f"{name}-error")
                session.stop()

        for name, size in {"export": (960, 640), "export-small": (640, 400)}.items():
            target = Path(folder) / f"Specimens of {name}"
            target.mkdir()
            (target / "beetle_cutout.png").touch()
            engine = PausedEngine(allowed=1)
            session, window = open_window(lambda engine=engine: engine)
            window.resize(*size)
            missing = [QUrl.fromLocalFile(f"{folder}/missing {number}.jpg") for number in range(95)]
            session.open([*urls, *missing])
            # The plate is computed until the end.
            wait(session, readyCount=1, failedCount=1, message=Message.Nothing)
            exporter = exporter_of(session)
            exporter.chooseFolder(QUrl.fromLocalFile(target))
            trigger(window, "Export...")
            save(session, window, f"{name}-options")
            # The button in the dialog has the focus.
            QTest.keyClick(window, Qt.Key.Key_Return)
            wait(exporter, asking=True)
            save(session, window, f"{name}-existing-files")
            exporter.answer(False)
            wait(exporter, doneCount=2)
            save(session, window, f"{name}-progress")
            exporter.cancel()
            save(session, window, f"{name}-canceled")
            press_button(window, "Close")
            exporter.start(True)
            wait(exporter, asking=True)
            exporter.answer(False)
            wait(exporter, doneCount=2)
            window.close()
            save(session, window, f"{name}-close")
            engine.allow(len(urls))
            wait(exporter, hasSummary=True)
            save(session, window, f"{name}-summary")
            session.stop()
        for name, size in {"update": (960, 640), "update-small": (640, 400)}.items():
            with run_server() as server:
                updates = updates_from(server.url, Path(folder) / name)
                session, window = open_window(model_missing, updates=updates)
                window.resize(*size)
                for result, content in {
                    "latest": feed(),
                    "failed": b"",
                    "available": feed(release("0.4.0", NOTES), release("0.3.0", NOTES)),
                }.items():
                    server.content = content
                    trigger(window, "Check for updates...")
                    phase = UpdateViewModel.Phase[result.title()]
                    wait(updates, phase=phase)
                    save(session, window, f"{name}-{result}")
                    press_button(window, "Not now" if result == "available" else "Close")
                save(session, window, f"{name}-status-line")
                updates.stop()
                session.stop()
    for *_, window_engine in opened:
        window_engine.deleteLater()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    return 0


def row_state(photos: PhotoListModel, row: int) -> object:
    """Return the state of one photo of the list."""
    (role,) = (role for role, name in photos.roleNames().items() if name == b"photoState")
    return photos.data(photos.index(row), role)


def press_button(window: QQuickWindow, text: str) -> None:
    """Press the visible button with a text."""
    from main_window import visible_items
    from PySide6.QtCore import QMetaObject

    for item in visible_items(window):
        if item.inherits("QQuickAbstractButton") and item.property("text") == text:
            QMetaObject.invokeMethod(item, "click")
            return
    sys.exit(f"There is no button {text}")


def trigger(window: QObject, text: str) -> None:
    """Choose a command that is only in the menus, which macOS does not show in the window."""
    from PySide6.QtCore import QMetaObject, QObject

    for action in window.findChildren(QObject):
        if action.inherits("QQuickAction") and action.property("text") == text:
            QMetaObject.invokeMethod(action, "trigger")
            return
    sys.exit(f"There is no command {text}")


def choose_background(window: QObject, name: str) -> None:
    """Choose a background by the name of its Choice."""
    from cutout.viewmodels import BackgroundModel

    model = window.findChild(BackgroundModel)
    assert model
    model.setProperty("current", BackgroundModel.Choice[name].value)


def draw_beetle(path: Path) -> None:
    """Write a drawing that stands in for a specimen photo."""
    from PySide6.QtCore import QLineF, QPointF
    from PySide6.QtGui import QColor, QImage, QPainter, QPen

    image = QImage(1800, 1200, QImage.Format.Format_RGB888)
    image.fill(QColor("#dcd6c4"))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor("#2b1d14"), 12))
    for x in (650, 900, 1150):
        painter.drawLine(QLineF(x, 600, x - 90, 180))
        painter.drawLine(QLineF(x, 600, x - 90, 1020))
    painter.drawLine(QLineF(1300, 580, 1600, 380))
    painter.drawLine(QLineF(1300, 620, 1600, 820))
    painter.setBrush(QColor("#5b3420"))
    painter.drawEllipse(QPointF(1320, 600), 110, 100)
    painter.drawEllipse(QPointF(850, 600), 420, 250)
    painter.drawLine(QLineF(430, 600, 1270, 600))
    painter.end()
    image.save(str(path))


def main() -> int:
    """Run the action named on the command line."""
    actions = {
        "lint": lint,
        "check-format": check_format,
        "format": fix_format,
        "screenshot": screenshot,
    }
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=actions)
    return actions[parser.parse_args().action]()


if __name__ == "__main__":
    sys.exit(main())
