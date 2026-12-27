from collections.abc import Callable
from functools import partial
from pathlib import Path

import pytest
from PySide6.QtCore import QSizeF

from cutout.core.compressed_mask import CompressedMask
from cutout.core.session import DecodedPhoto, Photo
from cutout.viewmodels import current_image
from cutout.viewmodels.current_image import CurrentImage
from cutout.viewmodels.workers import Workers


class ManualWorkers(Workers):
    """Runs work only when the test says so."""

    def __init__(self) -> None:
        super().__init__()
        self.waiting: list[Callable[[], None]] = []

    def run[T](self, work: Callable[[], T], done: Callable[[T], None]) -> None:
        self.waiting.append(lambda: done(work()))

    def finish(self) -> None:
        (work,) = self.waiting
        self.waiting.clear()
        work()


def make_photo(width: int) -> Photo:
    return Photo(0, Path("a.png"), decoded=DecodedPhoto(bytes(width * 4), (width, 1), (0, 0)))


@pytest.fixture
def workers() -> ManualWorkers:
    return ManualWorkers()


def test_late_image_of_the_previous_photo_is_discarded(workers: ManualWorkers) -> None:
    image = CurrentImage(workers)
    first, second, third = make_photo(1), make_photo(2), make_photo(3)
    image.update(first)
    image.update(second)
    image.update(third)

    workers.finish()

    assert image.original_tiles == []
    # The second photo was left before its turn, so its image is never made.
    workers.finish()
    assert image.shown and image.shown.photo is third
    assert image.size == QSizeF(3, 1)
    assert workers.waiting == []


def test_another_photo_hides_the_image_but_keeps_its_size(workers: ManualWorkers) -> None:
    image = CurrentImage(workers)
    image.update(make_photo(2))
    workers.finish()
    assert (len(image.original_tiles), len(image.cutout_tiles)) == (1, 0)

    image.update(make_photo(2))

    assert (image.shown, image.original_tiles, image.size) == (None, [], QSizeF(2, 1))


def test_the_original_stays_until_the_cutout_is_made(workers: ManualWorkers) -> None:
    image = CurrentImage(workers)
    photo = make_photo(1)
    image.update(photo)
    workers.finish()
    original = image.shown
    photo.mask = CompressedMask.compress(bytes(2))

    image.update(photo)
    image.update(photo)

    assert image.shown is original
    workers.finish()
    assert image.shown and image.shown.mask is photo.mask
    # Both are there now, and are different images.
    assert len(image.original_tiles) == len(image.cutout_tiles) == 1
    assert image.original_tiles != image.cutout_tiles


def test_an_image_that_cannot_be_made_is_tried_again_when_coming_back(
    workers: ManualWorkers, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object) -> None:
        raise MemoryError

    image = CurrentImage(workers)
    photo = make_photo(1)
    with monkeypatch.context() as context:
        context.setattr(current_image, "tile_pixels", fail)
        image.update(photo)
        workers.finish()
    assert image.broken and image.broken.photo is photo
    image.update(photo)
    assert workers.waiting == []

    image.update(None)
    image.update(photo)
    workers.finish()

    assert image.shown and not image.broken


def test_nothing_is_delivered_after_stopping() -> None:
    workers = Workers()
    delivered: list[int] = []
    workers.run(partial(int, 1), delivered.append)
    workers.stop()
    workers.run(partial(int, 2), delivered.append)

    assert delivered == []
