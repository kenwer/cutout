from pathlib import Path

import numpy as np
import pytest
from fake_engine import FakeEngine
from PIL import Image

from cutout.core.compressed_mask import CompressedMask
from cutout.core.cutout_engine import EngineProblem
from cutout.core.image_files import cutout_png, read_image, srgb_pixels
from cutout.core.main_view import (
    Background,
    Message,
    PhotoImage,
    best_image,
    cutout_pixels,
    is_opaque,
    main_message,
)
from cutout.core.session import ComputeJob, DecodedPhoto, LoadJob, Photo

ENGINE = FakeEngine()
MASK = CompressedMask.compress(np.uint16(65535).tobytes())


def make_decoded() -> DecodedPhoto:
    return DecodedPhoto(bytes([10, 20, 30, 255]), (1, 1), (0, 0))


def make_photo(**values: object) -> Photo:
    photo = Photo(0, Path("beetle.png"), decoded=make_decoded())
    for name, value in values.items():
        setattr(photo, name, value)
    return photo


def loading(photo: Photo) -> Photo:
    photo.job = LoadJob(1, photo, photo.path)
    return photo


def computing(photo: Photo) -> Photo:
    photo.job = ComputeJob(1, photo, make_decoded(), ENGINE)
    return photo


def message(photo: Photo, engine: FakeEngine | EngineProblem | None = ENGINE) -> Message:
    """Return the message when the best image is on the screen."""
    return main_message(photo, best_image(photo), None, engine)


def test_the_cutout_is_only_shown_when_it_is_ready() -> None:
    assert best_image(None) is None
    assert best_image(make_photo(decoded=None, mask=MASK)) is None
    original = best_image(make_photo())
    assert original and original.mask is None
    cutout = best_image(make_photo(mask=MASK))
    assert cutout and cutout.mask is MASK
    failed = best_image(make_photo(mask=MASK, error="The file is gone"))
    assert failed and failed.mask is None


def test_backgrounds_follow_each_other_in_a_circle() -> None:
    background = Background.CHECKERBOARD
    visited = [background := background.next() for _ in Background]
    assert visited == [Background.WHITE, Background.BLACK, Background.CHECKERBOARD]


def test_one_transparent_pixel_makes_an_image_not_opaque() -> None:
    # The colors do not matter.
    assert is_opaque(bytes([0, 0, 0, 255] * 5))
    assert not is_opaque(bytes([255, 255, 255, 255] * 4 + [255, 255, 255, 254]))


def test_images_are_the_same_if_nothing_has_to_be_made_again() -> None:
    photo = make_photo()
    image = best_image(photo)
    assert image and image.is_same(best_image(photo))
    assert not image.is_same(None)
    photo.mask = MASK
    assert not image.is_same(best_image(photo))
    # The same pixels, but the file was loaded again.
    assert not image.is_same(PhotoImage(photo, make_decoded(), None))


@pytest.mark.parametrize(
    ("photo", "expected"),
    [
        (make_photo(decoded=None), Message.LOADING),
        (loading(make_photo(decoded=None)), Message.LOADING),
        (make_photo(), Message.WAITING),
        (computing(make_photo()), Message.COMPUTING),
        (make_photo(mask=MASK), Message.NOTHING),
        (make_photo(mask=MASK, decoded=None), Message.LOADING),
        (make_photo(error="No object was found"), Message.NO_CUTOUT),
        (make_photo(error="No object was found", decoded=None), Message.NO_CUTOUT),
        (make_photo(error="The file is empty", decoded=None, readable=False), Message.UNREADABLE),
    ],
)
def test_message_for_each_state(photo: Photo, expected: Message) -> None:
    assert message(photo) is expected


@pytest.mark.parametrize(
    ("engine", "expected"),
    [
        (None, Message.LOADING_MODEL),
        (EngineProblem("missing", missing=True), Message.MODEL_MISSING),
        (EngineProblem("damaged"), Message.MODEL_FAILED),
    ],
)
def test_a_waiting_photo_tells_about_the_model(
    engine: EngineProblem | None, expected: Message
) -> None:
    assert message(make_photo(), engine) is expected
    assert message(make_photo(decoded=None), engine) is Message.LOADING
    assert message(make_photo(error="The file is empty", readable=False), engine) is (
        Message.UNREADABLE
    )


def test_a_photo_that_is_tried_again_tells_its_progress() -> None:
    error = "The file is empty"
    unread = make_photo(error=error, decoded=None, retrying=True)
    assert message(unread) is Message.LOADING
    assert message(loading(unread)) is Message.LOADING
    assert message(make_photo(error=error, retrying=True)) is Message.WAITING
    assert message(computing(make_photo(error=error, retrying=True))) is Message.COMPUTING


def test_message_without_photos() -> None:
    assert main_message(None, None, None, None) is Message.NO_PHOTOS


def test_a_finished_cutout_counts_as_computing_until_it_is_on_the_screen() -> None:
    photo = make_photo()
    original = best_image(photo)
    photo.mask = MASK
    assert main_message(photo, original, None, ENGINE) is Message.COMPUTING
    assert main_message(photo, best_image(photo), None, ENGINE) is Message.NOTHING


def test_an_image_that_cannot_be_made_is_reported() -> None:
    photo = make_photo()
    original = best_image(photo)
    assert main_message(photo, None, original, ENGINE) is Message.CANNOT_SHOW
    photo.mask = MASK
    assert main_message(photo, None, original, ENGINE) is Message.LOADING


def test_cutout_on_the_screen_has_the_opacity_of_the_png(tmp_path: Path) -> None:
    pixels = np.random.default_rng(0).integers(0, 256, (50, 60, 4), np.uint8)
    pixels[:20, :, 3] = 255
    mask = np.random.default_rng(1).integers(0, 65536, (50, 60), np.uint16)
    mask[0, :2] = 0, 65535
    path = tmp_path / "photo.png"
    Image.fromarray(pixels, "RGBA").save(path)
    image = read_image(path)
    (tmp_path / "cutout.png").write_bytes(cutout_png(image, mask.tobytes(), crop=False))
    exported = np.asarray(Image.open(tmp_path / "cutout.png"))

    shown = np.frombuffer(cutout_pixels(srgb_pixels(image), mask.tobytes()), np.uint8)

    shown = shown.reshape(50, 60, 4)
    assert (shown[..., 3] == exported[..., 3]).all()
    assert (shown[..., :3] == pixels[..., :3]).all()
