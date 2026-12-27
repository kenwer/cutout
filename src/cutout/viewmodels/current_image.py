"""The image of the current photo, made on a worker thread."""

import logging
from functools import partial

from PySide6.QtCore import QObject, QSizeF, Signal

from cutout.core.main_view import PhotoImage, best_image
from cutout.core.session import Photo
from cutout.viewmodels.photo_images import TiledImage, TileProvider, tile_pixels
from cutout.viewmodels.workers import Workers

logger = logging.getLogger(__name__)


class CurrentImage(QObject):
    """Keeps the best image of the current photo on the screen.

    One image is made at a time. If the user has gone on to another photo, it is thrown away.
    """

    changed = Signal()

    def __init__(self, workers: Workers) -> None:
        super().__init__()
        self.provider = TileProvider()
        # The image on the screen, or None
        self.shown: PhotoImage | None = None
        # An image that cannot be made, for example because there is not enough memory
        self.broken: PhotoImage | None = None
        # The size of the last image, also while there is none
        self.size = QSizeF()
        self.tiles: list[dict[str, object]] = []
        self._workers = workers
        self._photo: Photo | None = None
        self._number = 0
        self._busy = False

    def update(self, photo: Photo | None) -> None:
        """Follow a change of the current photo or its state."""
        if photo is not self._photo:
            self._photo = photo
            self.broken = None
        if self.shown and self.shown.photo is not photo:
            self._show(None, TiledImage(self.size, [], []))
        self._make_next()

    def _make_next(self) -> None:
        image = best_image(self._photo)
        if self._busy or not image or image.is_same(self.shown) or image.is_same(self.broken):
            return
        self._busy = True
        self._workers.run(partial(_make, image), partial(self._on_made, image))

    def _on_made(self, image: PhotoImage, tiled: TiledImage | None) -> None:
        self._busy = False
        if image.photo is self._photo:
            if tiled:
                self.broken = None
                self._show(image, tiled)
            else:
                self.broken = image
                self.changed.emit()
        self._make_next()

    def _show(self, image: PhotoImage | None, tiled: TiledImage) -> None:
        self._number += 1
        self.shown = image
        self.size = tiled.size
        self.tiles = self.provider.show({self._number: tiled})[self._number]
        self.changed.emit()


def _make(image: PhotoImage) -> TiledImage | None:
    try:
        return tile_pixels(image.pixels(), *image.decoded.size)
    except Exception:
        logger.exception("Could not make the image of a photo")
        return None
