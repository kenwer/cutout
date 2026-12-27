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
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QML_DIR = ROOT / "src" / "cutout" / "qml"
VIEWMODEL_DIR = ROOT / "src" / "cutout" / "viewmodels"
BUILD_DIR = ROOT / "build"
MODULE = "Cutout"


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
        elif result.stdout != path.read_bytes():
            print(f"Would reformat: {path.relative_to(ROOT)}")
            failed = True
    return int(failed)


def fix_format() -> int:
    """Format all QML files in place."""
    return subprocess.run(["pyside6-qmlformat", "-i", *qml_files()]).returncode


def screenshot() -> int:
    """Render the main window without a display and save it as a PNG."""
    # Qt reads these when it is first loaded, hence the imports below them.
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("QT_QUICK_BACKEND", "software")

    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickWindow

    import cutout.viewmodels  # noqa: F401

    app = QGuiApplication([])
    engine = QQmlApplicationEngine()
    engine.load(QML_DIR / "Main.qml")
    if not engine.rootObjects():
        return 1
    window = engine.rootObjects()[0]
    assert isinstance(window, QQuickWindow)
    app.processEvents()

    target = BUILD_DIR / "screenshots" / "Main.png"
    target.parent.mkdir(parents=True, exist_ok=True)
    if not window.grabWindow().save(str(target)):
        print(f"Could not write {target}", file=sys.stderr)
        return 1
    print(target)
    return 0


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
