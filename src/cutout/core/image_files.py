# Not strict: pillow-heif is only partly typed.
# pyright: standard
"""Read photos and write cutouts.

This is the only module that uses pyvips and pillow-heif.
"""

from pathlib import Path

import pillow_heif
import pyvips
from PIL.Image import Exif

HEIF_SUFFIXES = {".heic", ".heif", ".hif"}
MM_PER_INCH = 25.4

_ICC_FIELD = "icc-profile-data"
_EXIF_X_RESOLUTION = 282
_EXIF_Y_RESOLUTION = 283
_EXIF_RESOLUTION_UNIT = 296
_EXIF_UNIT_CENTIMETER = 3


def read_image(path: Path) -> pyvips.Image:
    """Read a photo with its full bit depth, color profile and resolution."""
    if path.suffix.lower() in HEIF_SUFFIXES:
        return _read_heif(path)
    return pyvips.Image.new_from_file(str(path))


def write_cutout(image: pyvips.Image, mask: bytes, path: Path) -> None:
    """Write a photo as PNG, with a mask as its transparency.

    The mask holds one 16 bit value in native byte order per pixel, row by row.
    The PNG has the bit depth, color profile and resolution of the photo.
    """
    alpha = pyvips.Image.new_from_memory(mask, image.width, image.height, 1, "ushort")
    if image.format == "uchar":
        alpha = (alpha >> 8).cast("uchar")
    image.bandjoin(alpha).pngsave(str(path))


def color_profile(image: pyvips.Image) -> bytes | None:
    """Return the embedded ICC profile."""
    if not image.get_typeof(_ICC_FIELD):
        return None
    profile = image.get(_ICC_FIELD)
    return profile if isinstance(profile, bytes) else None


def dpi(image: pyvips.Image) -> tuple[float, float]:
    """Return the horizontal and vertical resolution."""
    return image.xres * MM_PER_INCH, image.yres * MM_PER_INCH


def _read_heif(path: Path) -> pyvips.Image:
    heif = pillow_heif.open_heif(path, convert_hdr_to_8bit=False)
    width, height = heif.size
    # Modes are band names, followed by ";16" for photos with more than 8 bits.
    names, _, depth = heif.mode.partition(";")
    bands = len(names)
    row_size = width * bands * (2 if depth else 1)
    data = bytes(heif.data or b"")
    if heif.stride != row_size:
        starts = range(0, height * heif.stride, heif.stride)
        data = b"".join(data[start : start + row_size] for start in starts)

    image = pyvips.Image.new_from_memory(data, width, height, bands, "ushort" if depth else "uchar")
    grey, color = ("grey16", "rgb16") if depth else ("b-w", "srgb")
    xres, yres = _heif_resolution(heif.info.get("exif"))
    image = image.copy(interpretation=color if bands >= 3 else grey, xres=xres, yres=yres)
    if profile := heif.info.get("icc_profile"):
        image.set_type(pyvips.GValue.blob_type, _ICC_FIELD, profile)
    return image


def _heif_resolution(data: bytes | None) -> tuple[float, float]:
    """Return the resolution in pixels per mm. HEIF only stores it in the EXIF data."""
    exif = Exif()
    if data:
        exif.load(data)
    x = float(exif.get(_EXIF_X_RESOLUTION, 72))
    y = float(exif.get(_EXIF_Y_RESOLUTION, 72))
    centimeters = exif.get(_EXIF_RESOLUTION_UNIT) == _EXIF_UNIT_CENTIMETER
    unit = 10 if centimeters else MM_PER_INCH
    return x / unit, y / unit
