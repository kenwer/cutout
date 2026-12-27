"""Masks in a form that is small enough to keep for all photos."""

from compression import zstd
from dataclasses import dataclass
from typing import Self


@dataclass(frozen=True)
class CompressedMask:
    """A mask without loss of quality, in about 2% of its size."""

    data: bytes

    @classmethod
    def compress(cls, mask: bytes) -> Self:
        """Compress a mask in the format of CutoutEngine.find_object."""
        return cls(zstd.compress(mask))

    def decompress(self) -> bytes:
        """Return the original mask, as cutout_png expects it."""
        return zstd.decompress(self.data)
