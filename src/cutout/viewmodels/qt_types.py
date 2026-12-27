"""Decorators of PySide that have no usable types, and the names of core enums in QML.

qmllint only knows enums that are written out in a view model, so the view models repeat them.
"""

from collections.abc import Callable
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    # The type stub of QEnum hides the type of the enum.
    def QEnum[T](enum: T) -> T: ...

    # The stub of QmlUncreatable is not callable.
    def QmlUncreatable[T](reason: str) -> Callable[[T], T]: ...
else:
    from PySide6.QtCore import QEnum
    from PySide6.QtQml import QmlUncreatable

__all__ = ["QEnum", "QmlUncreatable", "qml_name"]


def qml_name(value: Enum) -> str:
    """Return the name of a value as QML writes it, for example NoPhotos for NO_PHOTOS."""
    return value.name.title().replace("_", "")
