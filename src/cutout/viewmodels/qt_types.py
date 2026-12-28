"""Decorators of PySide that have no usable types, and values of core in the form QML needs.

qmllint only knows enums that are written out in a view model, so the view models repeat them.
"""

from collections.abc import Callable
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QUrl

if TYPE_CHECKING:
    # The type stub of QEnum hides the type of the enum.
    def QEnum[T](enum: T) -> T: ...

    # The stub of QmlUncreatable is not callable.
    def QmlUncreatable[T](reason: str) -> Callable[[T], T]: ...
else:
    from PySide6.QtCore import QEnum
    from PySide6.QtQml import QmlUncreatable

__all__ = ["QEnum", "QmlUncreatable", "folder_url", "qml_name"]


def folder_url(folder: Path | None) -> QUrl:
    """Return the address of a folder for a dialog, or an empty one."""
    return QUrl.fromLocalFile(folder) if folder else QUrl()


def qml_name(value: Enum) -> str:
    """Return the name of a value as QML writes it, for example NoPhotos for NO_PHOTOS."""
    return value.name.title().replace("_", "")
