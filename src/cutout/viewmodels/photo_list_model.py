"""The photos of the session as rows of a list."""

from collections.abc import Iterable
from enum import IntEnum
from pathlib import Path

from PySide6.QtCore import (
    QAbstractListModel,
    QByteArray,
    QModelIndex,
    QPersistentModelIndex,
    Qt,
)
from PySide6.QtQml import QmlElement

from cutout.core.session import Photo, PhotoState, Session
from cutout.viewmodels.qt_types import QEnum, QmlUncreatable, qml_name

QML_IMPORT_NAME = "Cutout"
QML_IMPORT_MAJOR_VERSION = 1

_NAME = Qt.ItemDataRole.UserRole + 1
_STATE = Qt.ItemDataRole.UserRole + 2


@QmlElement
@QmlUncreatable("It belongs to a SessionViewModel")
class PhotoListModel(QAbstractListModel):
    """Expose the name and state of every photo to QML."""

    @QEnum
    class State(IntEnum):
        """The names of PhotoState, for QML."""

        Waiting = 0
        Loading = 1
        Computing = 2
        Ready = 3
        Failed = 4

    def __init__(self, session: Session) -> None:
        super().__init__()
        self._session = session
        # Not the length of the list itself, because Qt expects it to change while it is told.
        self._count = 0

    def add(self, paths: Iterable[Path]) -> None:
        """Add photos to the session."""
        failed = [photo for photo in self._session.photos if photo.state is PhotoState.FAILED]
        self._session.add(paths)
        for photo in failed:
            if photo.state is not PhotoState.FAILED:
                self.refresh(photo)
        count = len(self._session.photos)
        if count > self._count:
            self.beginInsertRows(QModelIndex(), self._count, count - 1)
            self._count = count
            self.endInsertRows()

    def clear(self) -> None:
        """Remove all photos from the session."""
        self.beginResetModel()
        self._session.clear()
        self._count = 0
        self.endResetModel()

    def refresh(self, photo: Photo) -> None:
        """Tell the list that the state of a photo may have changed."""
        # A job can end after its photo was removed.
        if photo.index < self._count and self._session.photos[photo.index] is photo:
            row = self.index(photo.index)
            self.dataChanged.emit(row, row, [_STATE])

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex | None = None) -> int:
        """Return the number of photos."""
        return 0 if parent and parent.isValid() else self._count

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> object:
        """Return one value of a photo."""
        if not index.isValid():
            return None
        photo = self._session.photos[index.row()]
        if role == _NAME:
            return photo.path.name
        if role == _STATE:
            return self.State[qml_name(photo.state)].value
        return None

    def roleNames(self) -> dict[int, QByteArray]:
        """Return the names that delegates use."""
        return {_NAME: QByteArray(b"name"), _STATE: QByteArray(b"photoState")}
