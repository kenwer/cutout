"""View model for the main window."""

from importlib.metadata import version

from PySide6.QtCore import Property, QObject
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
