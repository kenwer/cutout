"""What the rest of the app expects from the model that makes the cutouts."""

from typing import Protocol


class CutoutEngine(Protocol):
    """Finds the main object of a photo.

    An engine is only used by one thread at a time, because a second model call would double the
    memory. Choosing an object by a clicked point can be added as an optional argument.
    """

    def find_object(self, pixels: bytes, size: tuple[int, int]) -> bytes | None:
        """Return the mask of the main object, or None if the photo shows no object.

        The pixels are those of the whole photo as returned by srgb_pixels, and size is its
        (width, height). The mask has the same size and holds one 16 bit value in native byte
        order per pixel, as write_cutout expects it. 0 is background and 65535 is the object.
        """
        ...
