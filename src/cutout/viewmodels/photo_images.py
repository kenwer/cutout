"""Photos as images for the canvas."""

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QRect, QSize, QSizeF
from PySide6.QtGui import QImage
from PySide6.QtQuick import QQuickImageProvider

from cutout.core.image_files import read_image, srgb_pixels
from cutout.core.tiles import split_into_tiles

PROVIDER_ID = "photo"


@dataclass(frozen=True)
class TiledImage:
    """An image divided into tiles, each small enough for the graphics card."""

    size: QSizeF
    positions: list[tuple[int, int]]
    tiles: list[QImage]


def tile_pixels(pixels: bytes, width: int, height: int) -> TiledImage:
    """Divide 8 bit RGBA pixels with straight alpha into tiles that own their pixels."""
    whole = QImage(pixels, width, height, width * 4, QImage.Format.Format_RGBA8888)
    areas = split_into_tiles(width, height)
    # The format that graphics cards use, as Qt would otherwise convert it on the GUI thread.
    tiles = [
        whole.copy(QRect(*area)).convertToFormat(QImage.Format.Format_RGBA8888_Premultiplied)
        for area in areas
    ]
    return TiledImage(QSizeF(width, height), [(area.x, area.y) for area in areas], tiles)


def load_photo(path: Path) -> TiledImage:
    """Read a photo for the canvas. Takes long, so call it on a worker thread."""
    image = read_image(path)
    return tile_pixels(srgb_pixels(image), image.width, image.height)


class TileProvider(QQuickImageProvider):
    """Gives QML the tiles of the current image, at image://photo/<image number>/<tile index>."""

    def __init__(self) -> None:
        super().__init__(QQuickImageProvider.ImageType.Image)
        self._number = 0
        self._tiles: list[QImage] = []

    def show(self, number: int, tiles: list[QImage]) -> None:
        """Replace the current image."""
        self._number = number
        self._tiles = tiles

    def requestImage(self, id: str, size: QSize, requestedSize: QSize) -> QImage:
        """Return one tile, or a null image if it is no longer current."""
        number, index = map(int, id.split("/"))
        return self._tiles[index] if number == self._number else QImage()
