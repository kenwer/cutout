"""Decorators of PySide that have no usable types, and values of core in the form QML needs.

qmllint only knows enums that are written out in a view model, so the view models repeat them.
"""

from collections.abc import Callable
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QUrl

from cutout.core.long_paths import real_path

if TYPE_CHECKING:
    # The type stub of QEnum hides the type of the enum.
    def QEnum[T](enum: T) -> T: ...

    # The stub of QmlUncreatable is not callable.
    def QmlUncreatable[T](reason: str) -> Callable[[T], T]: ...
else:
    from PySide6.QtCore import QEnum
    from PySide6.QtQml import QmlUncreatable

__all__ = ["QEnum", "QmlUncreatable", "chosen_path", "folder_url", "qml_name"]


def chosen_path(url: QUrl) -> Path:
    """Return the path of a file or folder from a dialog or a drop."""
    return real_path(Path(url.toLocalFile()))


def folder_url(folder: Path | None) -> QUrl:
    """Return the address of a folder for a dialog, or an empty one."""
    return QUrl.fromLocalFile(folder) if folder else QUrl()


def qml_name(value: Enum) -> str:
    """Return the name of a value as QML writes it, for example NoPhotos for NO_PHOTOS."""
    return value.name.title().replace("_", "")
