"""View model for the main window."""

from importlib.metadata import version

from PySide6.QtCore import Property, QObject, Slot
from PySide6.QtGui import QKeySequence
from PySide6.QtQml import QmlElement

from cutout.core.app_info import window_title

QML_IMPORT_NAME = "Cutout"
QML_IMPORT_MAJOR_VERSION = 1


@QmlElement
class AppViewModel(QObject):
    """Expose application-wide values to QML."""

    def _title(self) -> str:
        return window_title("Cutout", version("cutout"))

    title = Property(str, _title, constant=True)

    @Slot(str, result=str)
    def shortcutText(self, shortcut: str) -> str:
        """Return a keyboard shortcut as the platform writes it."""
        return QKeySequence(shortcut).toString(QKeySequence.SequenceFormat.NativeText)
