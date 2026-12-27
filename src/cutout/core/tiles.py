"""Division of a photo into tiles that a graphics card can show."""

from typing import NamedTuple

# Graphics cards limit the size of one image, the weakest supported ones to 8192 pixels. A power
# of two keeps the borders of the tiles invisible when the photo is shown smaller.
MAX_TILE_SIDE = 4096


class Tile(NamedTuple):
    """A rectangle of whole photo pixels."""

    x: int
    y: int
    width: int
    height: int


def split_into_tiles(width: int, height: int, side: int = MAX_TILE_SIDE) -> list[Tile]:
    """Return tiles that cover a photo without gaps or overlap, row by row."""
    return [
        Tile(x, y, min(side, width - x), min(side, height - y))
        for y in range(0, height, side)
        for x in range(0, width, side)
    ]
