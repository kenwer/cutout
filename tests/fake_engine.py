"""A cutout engine for tests that needs no model."""

import numpy as np


class FakeEngine:
    """Takes every pixel that differs from the top left one for the object."""

    def find_object(self, pixels: bytes, size: tuple[int, int]) -> bytes | None:
        width, height = size
        image = np.frombuffer(pixels, np.uint8).reshape(height, width, 4)
        mask = (image != image[0, 0]).any(axis=2)
        return (mask * np.uint16(65535)).tobytes() if mask.any() else None
