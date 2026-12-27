"""Photos as images for the canvas."""

from dataclasses import dataclass

from PySide6.QtCore import QRect, QSize, QSizeF
from PySide6.QtGui import QImage
from PySide6.QtQuick import QQuickImageProvider

from cutout.core.main_view import is_opaque
from cutout.core.tiles import split_into_tiles

PROVIDER_ID = "photo"


@dataclass(frozen=True)
class TiledImage:
    """An image divided into tiles, each small enough for the graphics card."""

    size: QSizeF
    positions: list[tuple[int, int]]
    tiles: list[QImage]


def tile_pixels(pixels: bytes | memoryview, width: int, height: int) -> TiledImage:
    """Divide 8 bit RGBA pixels with straight alpha into tiles.

    The tiles of an opaque image share its pixels, which saves 131 MB for 33 megapixels.
    """
    # The format that graphics cards use, as Qt would otherwise convert it on the GUI thread.
    premultiplied = QImage.Format.Format_RGBA8888_Premultiplied
    areas = split_into_tiles(width, height)
    stride = width * 4
    if is_opaque(pixels):
        # Opaque pixels are the same in both formats. PySide keeps the buffer until the last copy
        # of the QImage is gone, also the ones inside Qt.
        buffer = memoryview(pixels)
        tiles = [
            QImage(buffer[y * stride + x * 4 :], tile_width, tile_height, stride, premultiplied)
            for x, y, tile_width, tile_height in areas
        ]
    else:
        whole = QImage(pixels, width, height, stride, QImage.Format.Format_RGBA8888)
        tiles = [whole.copy(QRect(*area)).convertToFormat(premultiplied) for area in areas]
    return TiledImage(QSizeF(width, height), [(area.x, area.y) for area in areas], tiles)


class TileProvider(QQuickImageProvider):
    """Gives QML the tiles of images, at image://photo/<image number>/<tile index>.

    It can hold several images at once, so that QML can switch between them without delay.
    """

    def __init__(self) -> None:
        super().__init__(QQuickImageProvider.ImageType.Image)
        self._images: dict[int, TiledImage] = {}

    def show(self, images: dict[int, TiledImage]) -> dict[int, list[dict[str, object]]]:
        """Replace all images, and return the x, y and source of each tile for the canvas.

        Every new image needs a new number, because QML does not notice another image otherwise.
        """
        self._images = images
        return {
            number: [
                {"x": x, "y": y, "source": f"image://{PROVIDER_ID}/{number}/{index}"}
                for index, (x, y) in enumerate(image.positions)
            ]
            for number, image in images.items()
        }

    def requestImage(self, id: str, size: QSize, requestedSize: QSize) -> QImage:
        """Return one tile, or a null image if its image was replaced."""
        number, index = map(int, id.split("/"))
        image = self._images.get(number)
        return image.tiles[index] if image else QImage()
