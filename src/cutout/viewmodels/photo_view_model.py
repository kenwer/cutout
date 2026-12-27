"""View model for the photo that is shown."""

from enum import IntEnum
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import (
    Property,
    QCoreApplication,
    QObject,
    QSizeF,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtQml import QmlElement, qmlEngine

from cutout.core.image_files import PHOTO_SUFFIXES
from cutout.viewmodels.photo_images import PROVIDER_ID, TiledImage, TileProvider
from cutout.viewmodels.photo_loader import PhotoLoader

if TYPE_CHECKING:
    # The type stub of QEnum hides the type of the enum.
    def QEnum[T](enum: T) -> T: ...
else:
    from PySide6.QtCore import QEnum

QML_IMPORT_NAME = "Cutout"
QML_IMPORT_MAJOR_VERSION = 1


@QmlElement
class PhotoViewModel(QObject):
    """Open one photo and expose its state and image to QML."""

    @QEnum
    class State(IntEnum):
        """What the window shows."""

        Empty = 0
        Loading = 1
        Ready = 2
        Failed = 3

    changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._state = self.State.Empty
        self._name = ""
        self._error = ""
        self._number = 0
        self._size = QSizeF()
        self._tiles: list[dict[str, object]] = []
        self._provider: TileProvider | None = None
        self._loader = PhotoLoader()
        self._loader.loaded.connect(self._on_loaded)
        self._loader.failed.connect(self._on_failed)
        if app := QCoreApplication.instance():
            app.aboutToQuit.connect(self._loader.stop)

    @Slot(QUrl)
    def open(self, url: QUrl) -> None:
        """Load a photo in place of the current one."""
        self._number += 1
        self._name = url.fileName()
        self._show(TiledImage(self._size, [], []))
        if url.isLocalFile():
            self._state = self.State.Loading
            self._loader.load(self._number, Path(url.toLocalFile()))
            self.changed.emit()
        else:
            self._on_failed(self._number, self.tr("It is not a file on this computer"))

    @Slot(int, object)
    def _on_loaded(self, number: int, image: TiledImage) -> None:
        if number == self._number:
            self._show(image)
            self._state = self.State.Ready
            self.changed.emit()

    @Slot(int, str)
    def _on_failed(self, number: int, reason: str) -> None:
        if number == self._number:
            self._error = reason
            self._state = self.State.Failed
            self.changed.emit()

    def _show(self, image: TiledImage) -> None:
        if self._provider is None and (engine := qmlEngine(self)):
            self._provider = TileProvider()
            engine.addImageProvider(PROVIDER_ID, self._provider)
        if self._provider:
            self._provider.show(self._number, image.tiles)
        self._size = image.size
        self._tiles = [
            {"x": x, "y": y, "source": f"image://{PROVIDER_ID}/{self._number}/{index}"}
            for index, (x, y) in enumerate(image.positions)
        ]

    def _get_state(self) -> State:
        return self._state

    def _get_name(self) -> str:
        return self._name

    def _get_error(self) -> str:
        return self._error

    def _get_size(self) -> QSizeF:
        return self._size

    def _get_tiles(self) -> list[dict[str, object]]:
        return self._tiles

    def _get_file_patterns(self) -> str:
        # Some Linux dialogs are case sensitive, and cameras write names like DSC01234.HIF.
        suffixes = [*PHOTO_SUFFIXES, *(suffix.upper() for suffix in PHOTO_SUFFIXES)]
        return " ".join(f"*{suffix}" for suffix in suffixes)

    state = Property(int, _get_state, notify=changed)
    name = Property(str, _get_name, notify=changed)
    error = Property(str, _get_error, notify=changed)
    # The size of the last photo that was shown, also while the next one is loading, so that the
    # view can stay the same for a photo of equal size.
    photoSize = Property(QSizeF, _get_size, notify=changed)
    # The x, y and source of each Image. They are one property, because QML would otherwise combine
    # the positions of one photo with the sources of another while it updates.
    tiles = Property(list, _get_tiles, notify=changed)
    filePatterns = Property(str, _get_file_patterns, constant=True)
