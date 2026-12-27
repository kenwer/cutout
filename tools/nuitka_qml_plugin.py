"""Nuitka plugin that bundles only the QML modules the app imports.

Importing QtQuick makes Nuitka bundle PySide6's whole qml folder, and every QML
plugin in it pulls in its own Qt libraries. tools/build.py excludes the folders
the app does not need. Nuitka would still scan the libraries in them and bundle
what they link to, or fail on a library that only PySide6-Addons ships, so this
plugin drops those dependencies as well.
"""

import json
import os
import subprocess
from pathlib import Path

from nuitka.plugins.PluginBase import (  # pyright: ignore[reportMissingImports]
    NuitkaPluginBase,  # pyright: ignore[reportUnknownVariableType]
)
from nuitka.utils.FileOperations import getDllBasename  # pyright: ignore[reportMissingImports]
from PySide6.QtCore import QLibraryInfo

APP_QML_DIR = Path(__file__).resolve().parent.parent / "src" / "cutout" / "qml"


def qt_qml_dir() -> Path:
    """Return PySide6's qml folder, whose place in the wheel depends on the platform."""
    return Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.QmlImportsPath))


def used_modules() -> set[str]:
    """Return the folders of the Qt QML modules the app imports, directly or not."""
    command = [
        "pyside6-qmlimportscanner",
        "-rootPath",
        str(APP_QML_DIR),
        "-importPath",
        str(qt_qml_dir()),
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    # Modules without a path are built in or come from the app's own Python code.
    modules = {
        entry["relativePath"] for entry in json.loads(result.stdout) if "relativePath" in entry
    }
    if "QtQuick" not in modules:
        raise SystemExit(
            f"The QML import scan did not find QtQuick:\n{result.stdout}{result.stderr}"
        )
    return modules


def unused_folders() -> list[str]:
    """Return the topmost folders in PySide6's qml folder that hold no used module."""
    used = used_modules()
    needed = used | {parent.as_posix() for module in used for parent in Path(module).parents}
    root = qt_qml_dir()
    unused: list[str] = []

    def walk(folder: Path) -> None:
        for child in sorted(path for path in folder.iterdir() if path.is_dir()):
            relative = child.relative_to(root).as_posix()
            if relative in needed:
                walk(child)
            else:
                unused.append(relative)

    walk(root)
    return unused


def _resolve(path: str | Path) -> str:
    return os.path.normcase(os.path.realpath(path))


class QmlExclusionPlugin(NuitkaPluginBase):
    """Drop the unused QML plugins together with their dependencies."""

    plugin_name = "cutout-qml-exclusion"
    plugin_desc = "Drop unused QML plugins and their dependencies."

    def __init__(self) -> None:
        folders = [qt_qml_dir() / folder for folder in unused_folders()]
        self.excluded = tuple(_resolve(folder) + os.sep for folder in folders)
        self.excluded_basenames = {
            getDllBasename(path.name)
            for folder in folders
            for path in folder.rglob("*")
            if path.is_file()
        } - {None}

    # Nuitka's base methods have no annotations, so pyright infers too narrow return types.
    def isAcceptableMissingDLL(  # pyright: ignore[reportIncompatibleMethodOverride]
        self, package_name: str, dll_basename: str
    ) -> bool | None:
        """Let Nuitka drop an unused plugin whose own dependency is missing."""
        return True if dll_basename in self.excluded_basenames else None

    def removeDllDependencies(  # pyright: ignore[reportIncompatibleMethodOverride]
        self, dll_filename: str, dll_filenames: list[str]
    ) -> list[str]:
        """Remove all dependencies of the unused plugins."""
        return dll_filenames if _resolve(dll_filename).startswith(self.excluded) else []
