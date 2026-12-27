"""The original and the cutout of the current photo, made on a worker thread."""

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
        # The original is always there with an image, so that it can be shown without delay.
        self.original_tiles: list[dict[str, object]] = []
        # Empty while there is no cutout
        self.cutout_tiles: list[dict[str, object]] = []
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
            self._show(None, [])
        self._make_next()

    def _make_next(self) -> None:
        image = best_image(self._photo)
        if self._busy or not image or image.is_same(self.shown) or image.is_same(self.broken):
            return
        self._busy = True
        self._workers.run(partial(_make, image), partial(self._on_made, image))

    def _on_made(self, image: PhotoImage, made: list[TiledImage] | None) -> None:
        self._busy = False
        if image.photo is self._photo:
            if made:
                self.broken = None
                self.size = made[0].size
                self._show(image, made)
            else:
                self.broken = image
                self.changed.emit()
        self._make_next()

    def _show(self, image: PhotoImage | None, made: list[TiledImage]) -> None:
        self.shown = image
        sources = self.provider.show(dict(enumerate(made, self._number)))
        self._number += len(made)
        self.original_tiles, self.cutout_tiles = [*sources.values(), [], []][:2]
        self.changed.emit()


def _make(image: PhotoImage) -> list[TiledImage] | None:
    """Return the original, followed by the cutout if there is one."""
    try:
        size = image.decoded.size
        original = tile_pixels(image.decoded.pixels, *size)
        cutout = image.cutout()
        return [original] if cutout is None else [original, tile_pixels(cutout, *size)]
    except Exception:
        logger.exception("Could not make the image of a photo")
        return None
