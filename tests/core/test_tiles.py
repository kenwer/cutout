import pytest

from cutout.core.tiles import MAX_TILE_SIDE, Tile, split_into_tiles


def test_small_photo_is_one_tile() -> None:
    assert split_into_tiles(300, 200) == [Tile(0, 0, 300, 200)]


def test_last_tiles_are_smaller() -> None:
    assert split_into_tiles(5, 4, side=3) == [
        Tile(0, 0, 3, 3),
        Tile(3, 0, 2, 3),
        Tile(0, 3, 3, 1),
        Tile(3, 3, 2, 1),
    ]


@pytest.mark.parametrize("size", [(4096, 4096), (4097, 8192), (40000, 1), (1, 40000)])
def test_tiles_cover_the_photo_within_the_limit(size: tuple[int, int]) -> None:
    tiles = split_into_tiles(*size)

    assert sum(tile.width * tile.height for tile in tiles) == size[0] * size[1]
    assert all(0 < side <= MAX_TILE_SIDE for tile in tiles for side in (tile.width, tile.height))
