"""What the main view shows for the current photo: which image, and which message."""

from dataclasses import dataclass
from enum import Enum, auto

import numpy as np

from cutout.core.compressed_mask import CompressedMask
from cutout.core.cutout_engine import CutoutEngine, EngineProblem
from cutout.core.session import DecodedPhoto, Photo, PhotoState


@dataclass(frozen=True, eq=False)
class PhotoImage:
    """The original of a photo, and its cutout if there is a mask."""

    photo: Photo
    decoded: DecodedPhoto
    mask: CompressedMask | None

    def is_same(self, other: PhotoImage | None) -> bool:
        """Compare without looking at the pixels, which would take too long."""
        return (
            other is not None
            and self.photo is other.photo
            and self.decoded is other.decoded
            and self.mask is other.mask
        )

    def cutout(self) -> memoryview | None:
        """Return the cutout in the format of srgb_pixels. Call it on a worker thread."""
        if self.mask is None:
            return None
        return cutout_pixels(self.decoded.pixels, self.mask.decompress())


class Background(Enum):
    """What is shown behind the transparent parts of a cutout. It never changes the export."""

    CHECKERBOARD = auto()
    WHITE = auto()
    BLACK = auto()

    def next(self) -> Background:
        """Return the background that follows, and the first one after the last."""
        backgrounds = list(Background)
        return backgrounds[(backgrounds.index(self) + 1) % len(backgrounds)]


class Message(Enum):
    """What the main view says about the current photo, in addition to its image."""

    NOTHING = auto()
    NO_PHOTOS = auto()
    LOADING = auto()
    WAITING = auto()
    COMPUTING = auto()
    LOADING_MODEL = auto()
    MODEL_MISSING = auto()
    MODEL_FAILED = auto()
    UNREADABLE = auto()
    NO_CUTOUT = auto()
    CANNOT_SHOW = auto()


def best_image(photo: Photo | None) -> PhotoImage | None:
    """Return the original with its cutout if that is ready, or None if it is not decoded."""
    if photo is None or photo.decoded is None:
        return None
    mask = photo.mask if photo.state is PhotoState.READY else None
    return PhotoImage(photo, photo.decoded, mask)


def main_message(
    photo: Photo | None,
    shown: PhotoImage | None,
    broken: PhotoImage | None,
    engine: CutoutEngine | EngineProblem | None,
) -> Message:
    """Return the message for the current photo.

    Shown is the image of it that is on the screen, and broken one that could not be made. The
    engine is None while it is loading.
    """
    if photo is None:
        return Message.NO_PHOTOS
    # A photo that is tried again counts as failed, but here its progress says more.
    state = photo.progress if photo.retrying else photo.state
    if state is PhotoState.FAILED:
        return Message.NO_CUTOUT if photo.readable else Message.UNREADABLE
    if broken and broken.is_same(best_image(photo)):
        return Message.CANNOT_SHOW
    if shown is None:
        return Message.LOADING
    if state is PhotoState.READY:
        # Until the finished cutout is on the screen, nothing has changed for the user.
        return Message.NOTHING if shown.mask else Message.COMPUTING
    if state is PhotoState.COMPUTING:
        return Message.COMPUTING
    if engine is None:
        return Message.LOADING_MODEL
    if isinstance(engine, EngineProblem):
        return Message.MODEL_MISSING if engine.missing else Message.MODEL_FAILED
    return Message.WAITING


def is_opaque(pixels: bytes | memoryview) -> bool:
    """Return whether an image in the format of srgb_pixels has no transparency."""
    return bool(np.frombuffer(pixels, np.uint8)[3::4].min(initial=255) == 255)


def cutout_pixels(pixels: bytes, mask: bytes) -> memoryview:
    """Multiply the alpha of pixels in the format of srgb_pixels with a mask of the same size.

    The mask has the format of cutout_png, and the opacity is the same as in an 8 bit PNG.
    """
    # Every step releases the GIL, unlike a conversion to bytes, so the window stays responsive.
    cutout = np.frombuffer(pixels, np.uint8).reshape(-1, 4).copy()
    opacity = np.frombuffer(mask, np.uint16) * cutout[:, 3].astype(np.uint32)
    cutout[:, 3] = (opacity + 127) // 255 >> 8
    return cutout.data.cast("B")
