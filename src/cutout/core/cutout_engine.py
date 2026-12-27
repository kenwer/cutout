"""What the rest of the app expects from the model that makes the cutouts."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from cutout.core.model_file import ModelDamagedError, ModelError, ModelMissingError

logger = logging.getLogger(__name__)


class CutoutEngine(Protocol):
    """Finds the main object of a photo.

    An engine is only used by one thread at a time, because a second model call would double the
    memory. Choosing an object by a clicked point can be added as an optional argument.
    """

    def find_object(self, pixels: bytes, size: tuple[int, int]) -> bytes | None:
        """Return the mask of the main object, or None if the photo shows no object.

        The pixels are those of the whole photo as returned by srgb_pixels, and size is its
        (width, height). The mask has the same size and holds one 16 bit value in native byte
        order per pixel, as cutout_png expects it. 0 is background and 65535 is the object.
        """
        ...


@dataclass(frozen=True)
class EngineProblem:
    """Why there is no engine. The reason is for the user."""

    reason: str
    # There is no model file yet, as opposed to one that does not work
    missing: bool = False
    # Another copy of the model file would solve the problem
    needs_file: bool = False


def try_load(load: Callable[[], CutoutEngine]) -> CutoutEngine | EngineProblem:
    """Load an engine and return every error as a problem."""
    try:
        return load()
    except ModelError as error:
        missing = isinstance(error, ModelMissingError)
        return EngineProblem(str(error), missing, missing or isinstance(error, ModelDamagedError))
    except Exception as error:
        logger.exception("Could not load the cutout model")
        detail = next(iter(str(error).splitlines()), "") or type(error).__name__
        return EngineProblem(f"The cutout model could not be loaded: {detail}")
