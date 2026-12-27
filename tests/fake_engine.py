"""Cutout engines for tests that need no model."""

from threading import Semaphore

import numpy as np


class FakeEngine:
    """Takes every pixel that differs from the top left one for the object."""

    def find_object(self, pixels: bytes, size: tuple[int, int]) -> bytes | None:
        width, height = size
        image = np.frombuffer(pixels, np.uint8).reshape(height, width, 4)
        mask = (image != image[0, 0]).any(axis=2)
        return (mask * np.uint16(65535)).tobytes() if mask.any() else None


class PausedEngine(FakeEngine):
    """Computes only as many cutouts as were allowed, and keeps the next one waiting."""

    def __init__(self, allowed: int = 0) -> None:
        self._allowed = Semaphore(allowed)

    def allow(self, count: int) -> None:
        """Let more computations finish."""
        self._allowed.release(count)

    def find_object(self, pixels: bytes, size: tuple[int, int]) -> bytes | None:
        self._allowed.acquire()
        return super().find_object(pixels, size)
