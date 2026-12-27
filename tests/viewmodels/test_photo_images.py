import pytest
from PySide6.QtCore import QSize, QSizeF

from cutout.core import tiles
from cutout.viewmodels.photo_images import TileProvider, tile_pixels


def test_tiles_hold_the_pixels_of_the_photo() -> None:
    width, height = tiles.MAX_TILE_SIDE + 2, 2
    pixels = b"".join(
        bytes([x % 256, x // 256, y, 255]) for y in range(height) for x in range(width)
    )

    image = tile_pixels(pixels, width, height)

    assert image.size == QSizeF(width, height)
    assert image.positions == [(0, 0), (width - 2, 0)]
    assert [tile.size() for tile in image.tiles] == [QSize(width - 2, 2), QSize(2, 2)]
    assert image.tiles[0].pixelColor(300, 1).getRgb() == (44, 1, 1, 255)
    assert image.tiles[1].pixelColor(1, 0).getRgb() == (1, 16, 0, 255)


def test_transparency_is_kept() -> None:
    image = tile_pixels(bytes([255, 0, 0, 128]), 1, 1)

    assert image.tiles[0].pixelColor(0, 0).getRgb() == (255, 0, 0, 128)


@pytest.mark.parametrize(("id", "found"), [("7/0", True), ("6/0", False)])
def test_provider_only_returns_the_current_image(id: str, found: bool) -> None:
    provider = TileProvider()
    provider.show(7, tile_pixels(bytes(4), 1, 1).tiles)

    assert provider.requestImage(id, QSize(), QSize()).isNull() != found
