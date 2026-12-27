"""Photos as images for the canvas."""

from dataclasses import dataclass

from PySide6.QtCore import QRect, QSize, QSizeF
from PySide6.QtGui import QImage
from PySide6.QtQuick import QQuickImageProvider

from cutout.core.tiles import split_into_tiles

PROVIDER_ID = "photo"


@dataclass(frozen=True)
class TiledImage:
    """An image divided into tiles, each small enough for the graphics card."""

    size: QSizeF
    positions: list[tuple[int, int]]
    tiles: list[QImage]


def tile_pixels(pixels: bytes | memoryview, width: int, height: int) -> TiledImage:
    """Divide 8 bit RGBA pixels with straight alpha into tiles that own their pixels."""
    whole = QImage(pixels, width, height, width * 4, QImage.Format.Format_RGBA8888)
    areas = split_into_tiles(width, height)
    # The format that graphics cards use, as Qt would otherwise convert it on the GUI thread.
    tiles = [
        whole.copy(QRect(*area)).convertToFormat(QImage.Format.Format_RGBA8888_Premultiplied)
        for area in areas
    ]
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
