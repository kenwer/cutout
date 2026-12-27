"""The background of the cutouts for QML."""

from enum import IntEnum

from PySide6.QtCore import Property, QObject, Signal, Slot
from PySide6.QtQml import QmlElement

from cutout.core.main_view import Background
from cutout.viewmodels.qt_types import QEnum, qml_name

QML_IMPORT_NAME = "Cutout"
QML_IMPORT_MAJOR_VERSION = 1


@QmlElement
class BackgroundModel(QObject):
    """Holds the chosen background. It belongs to no photo, so it stays for all of them."""

    @QEnum
    class Choice(IntEnum):
        """The names of the Background in main_view, for QML."""

        Checkerboard = 0
        White = 1
        Black = 2

    changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._background = Background.CHECKERBOARD

    @Slot()
    def next(self) -> None:
        """Choose the next background."""
        self._background = self._background.next()
        self.changed.emit()

    def _get_current(self) -> int:
        return self.Choice[qml_name(self._background)].value

    def _set_current(self, choice: int) -> None:
        name = self.Choice(choice).name
        self._background = next(value for value in Background if qml_name(value) == name)
        self.changed.emit()

    current = Property(int, _get_current, _set_current, notify=changed)
