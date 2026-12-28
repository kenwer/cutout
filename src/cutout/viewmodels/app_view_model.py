"""View model for the main window."""

from importlib.metadata import version

from PySide6.QtCore import Property, QObject, Slot
from PySide6.QtGui import QKeySequence
from PySide6.QtQml import QmlElement
from PySide6.QtQuickControls2 import QQuickStyle

from cutout.core.app_info import window_title
from cutout.core.model_file import MODEL_PAGE
from cutout.core.model_licenses import license_text

QML_IMPORT_NAME = "Cutout"
QML_IMPORT_MAJOR_VERSION = 1


@QmlElement
class AppViewModel(QObject):
    """Expose application-wide values to QML."""

    def _title(self) -> str:
        return window_title("Cutout", version("cutout"))

    title = Property(str, _title, constant=True)

    def _control_style(self) -> str:
        return QQuickStyle.name()

    # For the few things that depend on it, such as the space between buttons
    controlStyle = Property(str, _control_style, constant=True)

    def _model_page(self) -> str:
        return MODEL_PAGE

    def _model_license(self) -> str:
        return license_text()

    # Where the cutout model comes from, for people
    modelPage = Property(str, _model_page, constant=True)
    # The licenses of the cutout model as Markdown
    modelLicense = Property(str, _model_license, constant=True)

    @Slot(str, result=str)
    def shortcutText(self, shortcut: str) -> str:
        """Return a keyboard shortcut as the platform writes it."""
        return QKeySequence(shortcut).toString(QKeySequence.SequenceFormat.NativeText)
