# Not strict: pillow-heif is only partly typed.
# pyright: standard
"""Read photos and turn cutouts into PNGs.

This is the only module that uses pyvips and pillow-heif. Its functions can be called
from any thread, also with the same image at the same time.
"""

import re
import struct
from contextlib import suppress
from math import inf
from pathlib import Path

import pillow_heif
import pyvips
from PIL.Image import Exif
from pillow_heif import HeifColorPrimaries, HeifMatrixCoefficients, HeifTransferCharacteristics

from cutout.core.color_profiles import nclx_profile
from cutout.core.long_paths import error_reason, long_path

MM_PER_INCH = 25.4
# Pixels that cropping leaves around the visible part of a cutout
CROP_MARGIN = 16

# Only for file dialogs and folders. Reading recognizes the format from the content.
PHOTO_SUFFIXES = (".jpg", ".jpeg", ".heic", ".heif", ".hif", ".png", ".tif", ".tiff")

_VIPS_SIGNATURES = (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")
_TIFF_SIGNATURES = (b"II*\0", b"MM\0*", b"II+\0", b"MM\0+")
_TIFF_SUFFIXES = {".tif", ".tiff"}
_HEIF_SIGNATURE = b"ftyp"
_HEIF_ROTATION_BOXES = (b"\0\0\0\x09irot", b"\0\0\0\x09imir")
_HEIF_NCLX_BOX = re.compile(rb"(colrnclx)(.{6})", re.DOTALL)
_HEIF_ERRORS = (ValueError, EOFError, SyntaxError, RuntimeError, OSError)
_PHOTO_COLORS = {"b-w", "grey16", "srgb", "rgb16", "cmyk"}

_ICC_FIELD = "icc-profile-data"
_ORIENTATION_FIELD = "orientation"
_EXIF_ORIENTATION = 274
_EXIF_X_RESOLUTION = 282
_EXIF_Y_RESOLUTION = 283
_EXIF_RESOLUTION_UNIT = 296
_EXIF_UNIT_CENTIMETER = 3


# The operation cache keeps decoded photos in memory after their last use, and returns the old
# content of a file that has changed.
pyvips.cache_set_max(0)


class PhotoError(Exception):
    """A photo cannot be read. The message is a reason for the user, without the file name."""


class CutoutError(Exception):
    """A cutout cannot be exported. The message is a reason for the user, without the file name."""


def photos_in_folder(folder: Path) -> list[Path]:
    """Return the photos directly in a folder by name, or none if it cannot be read."""
    with suppress(OSError):
        # macOS puts hidden files like ._DSC01234.HIF next to the photos on some drives.
        return sorted(
            folder / path.name
            for path in long_path(folder).iterdir()
            if path.suffix.lower() in PHOTO_SUFFIXES and not path.name.startswith(".")
        )
    return []


def read_image(path: Path) -> pyvips.Image:
    """Read a photo upright, with its full bit depth, color profile and resolution.

    The photo is completely decoded, so the file is not needed afterwards. Raises PhotoError
    if the file cannot be read.
    """
    try:
        data = long_path(path).read_bytes()
    except OSError as error:
        raise PhotoError(error_reason(error, "The file cannot be opened")) from error
    if not data:
        raise PhotoError("The file is empty")
    is_heif = data[4:8] == _HEIF_SIGNATURE
    # Many camera raw files are TIFFs that contain only a small preview as a normal image.
    is_tiff = data.startswith(_TIFF_SIGNATURES) and path.suffix.lower() in _TIFF_SUFFIXES
    if not (is_heif or is_tiff or data.startswith(_VIPS_SIGNATURES)):
        raise PhotoError("Not a JPEG, HEIF, PNG or TIFF photo")
    try:
        image = _read_heif(data) if is_heif else _read_with_vips(data)
    except (pyvips.Error, *_HEIF_ERRORS) as error:
        raise PhotoError("The file is damaged or its format is not supported") from error
    if image.format not in ("uchar", "ushort") or image.interpretation not in _PHOTO_COLORS:
        raise PhotoError("The color format of the photo is not supported")
    return image


def srgb_pixels(image: pyvips.Image, size: tuple[int, int] | None = None) -> bytes:
    """Return a photo as 8 bit sRGB for the screen and the model.

    Every pixel has 4 bytes: red, green, blue and alpha, not premultiplied. The rows follow each
    other without padding. The photo is stretched to the size (width, height) if one is given.
    """
    if size:
        image = _resize(image, size)
    color, alpha = _split_alpha(image)
    color = _to_srgb(color, 8)
    pixels = color.bandjoin(255 if alpha is None else _to_8_bit(alpha))
    return bytes(pixels.write_to_memory())


def scale_pixels(pixels: bytes, size: tuple[int, int], new_size: tuple[int, int]) -> bytes:
    """Stretch pixels in the format of srgb_pixels from one (width, height) to another."""
    image = pyvips.Image.new_from_memory(pixels, *size, 4, "uchar").copy(interpretation="srgb")
    return bytes(_resize(image, new_size).write_to_memory())


def scale_mask(mask: bytes, size: tuple[int, int], new_size: tuple[int, int]) -> bytes:
    """Stretch a mask in the format of cutout_png from one (width, height) to another."""
    image = pyvips.Image.new_from_memory(mask, *size, 1, "ushort")
    return bytes(_resize(image, new_size).write_to_memory())


def cutout_png(image: pyvips.Image, mask: bytes, *, crop: bool) -> bytes:
    """Return a photo as the content of a PNG file, with a mask as its transparency.

    The mask holds one 16 bit value in native byte order per pixel, row by row. It is multiplied
    with the transparency that the photo already has. Cropping removes empty areas up to a margin
    around everything that is not fully transparent.
    The PNG has the bit depth, color profile and resolution of the photo, but no other metadata.
    CMYK photos are converted to sRGB, because PNG cannot store CMYK. Raises CutoutError if
    nothing is visible or the PNG cannot be made.
    """
    try:
        return _cutout_png(image, mask, crop)
    except pyvips.Error as error:
        raise CutoutError("The PNG could not be created") from error


def color_profile(image: pyvips.Image) -> bytes | None:
    """Return the embedded ICC profile."""
    if not image.get_typeof(_ICC_FIELD):
        return None
    profile = image.get(_ICC_FIELD)
    return profile if isinstance(profile, bytes) else None


def dpi(image: pyvips.Image) -> tuple[float, float]:
    """Return the horizontal and vertical resolution."""
    return image.xres * MM_PER_INCH, image.yres * MM_PER_INCH


def _cutout_png(image: pyvips.Image, mask: bytes, crop: bool) -> bytes:
    alpha = pyvips.Image.new_from_memory(mask, image.width, image.height, 1, "ushort")
    color, photo_alpha = _split_alpha(image)
    if photo_alpha is not None:
        opaque = 255 if photo_alpha.format == "uchar" else 65535
        alpha = (alpha * photo_alpha / opaque).rint().cast("ushort")
    if image.format == "uchar":
        alpha = _to_8_bit(alpha)
    # line_art turns off a filter that would miss single pixels.
    left, top, width, height = alpha.find_trim(background=[0], threshold=0, line_art=True)
    if not width or not height:
        raise CutoutError("The cutout is completely transparent")
    if image.interpretation == "cmyk":
        color = _to_srgb(color, 8 if image.format == "uchar" else 16)
    # Image editors can bring back the colors of transparent pixels. The background can show things
    # that are not meant for others, and it makes the file up to ten times as large.
    cutout = (alpha > 0).ifthenelse(color, 0).bandjoin(alpha)
    if crop:
        right = min(left + width + CROP_MARGIN, image.width)
        bottom = min(top + height + CROP_MARGIN, image.height)
        left, top = max(left - CROP_MARGIN, 0), max(top - CROP_MARGIN, 0)
        cutout = cutout.crop(left, top, right - left, bottom - top)
    # Other metadata can contain the position of the photo, or an orientation that no longer fits.
    # Levels above 3 take longer for almost the same size, and "sub" was the best filter for photos.
    return bytes(
        cutout.pngsave_buffer(
            keep=pyvips.enums.ForeignKeep.ICC,
            compression=3,
            filter=pyvips.enums.ForeignPngFilter.SUB,
        )
    )


def _split_alpha(image: pyvips.Image) -> tuple[pyvips.Image, pyvips.Image | None]:
    if not image.hasalpha():
        return image, None
    return image.extract_band(0, n=image.bands - 1), image.extract_band(image.bands - 1)


def _to_8_bit(band: pyvips.Image) -> pyvips.Image:
    return band if band.format == "uchar" else (band >> 8).cast("uchar")


def _to_srgb(color: pyvips.Image, bits: int) -> pyvips.Image:
    """Convert an image without alpha, using its color profile if there is a usable one."""
    if color.get_typeof(_ICC_FIELD):
        # Fails for a damaged profile, or one for another kind of image, such as RGB for grayscale.
        with suppress(pyvips.Error):
            return color.icc_transform(
                "srgb", embedded=True, intent="relative", black_point_compensation=True, depth=bits
            )
    return color.colourspace("srgb" if bits == 8 else "rgb16")


def _resize(image: pyvips.Image, size: tuple[int, int]) -> pyvips.Image:
    width, height = size
    has_alpha = image.hasalpha()
    # Without this, the hidden colors of transparent pixels would bleed into their neighbors.
    resized = image.premultiply() if has_alpha else image
    resized = resized.resize(width / image.width, vscale=height / image.height)
    return resized.unpremultiply().rint().cast(image.format) if has_alpha else resized


def _read_with_vips(data: bytes) -> pyvips.Image:
    image = pyvips.Image.new_from_buffer(data, "", access="sequential", fail_on="error")
    return _upright(image.copy_memory())


def _upright(image: pyvips.Image) -> pyvips.Image:
    """Apply the stored orientation and remove it from the metadata."""
    return image.autorot().copy_memory()


def _read_heif(data: bytes) -> pyvips.Image:
    heif = _open_heif(data)
    width, height = heif.size
    # Modes are band names, followed by ";16" for photos with more than 8 bits.
    names, _, depth = heif.mode.partition(";")
    bands = len(names)
    row_size = width * bands * (2 if depth else 1)
    # This is the memory of pillow-heif. It is safe to share, because _upright copies the pixels
    # before this function returns.
    pixels = heif.data or b""
    if heif.stride != row_size:
        starts = range(0, height * heif.stride, heif.stride)
        pixels = b"".join(pixels[start : start + row_size] for start in starts)

    image = pyvips.Image.new_from_memory(
        pixels, width, height, bands, "ushort" if depth else "uchar"
    )
    grey, color = ("grey16", "rgb16") if depth else ("b-w", "srgb")
    exif = _parse_exif(heif.info.get("exif"))
    xres, yres = _exif_resolution(exif)
    image = image.copy(interpretation=color if bands >= 3 else grey, xres=xres, yres=yres)
    # pillow-heif gives the nclx values only if there is no ICC profile. libheif has already applied
    # their matrix and range.
    nclx = heif.info.get("nclx_profile")
    if nclx and bands >= 3:
        heif.info["icc_profile"] = nclx_profile(nclx)
    if profile := heif.info.get("icc_profile"):
        image.set_type(pyvips.GValue.blob_type, _ICC_FIELD, profile)
    if heif.premultiplied_alpha:
        image = image.unpremultiply().rint().cast(image.format)

    # libheif has already applied a rotation from the container. The EXIF orientation then
    # describes the same rotation. It only counts for files that have no other.
    if not any(box in data for box in _HEIF_ROTATION_BOXES):
        orientation = exif.get(_EXIF_ORIENTATION)
        if isinstance(orientation, int) and 2 <= orientation <= 8:
            image.set_type(pyvips.GValue.gint_type, _ORIENTATION_FIELD, orientation)
    return _upright(image)


def _open_heif(data: bytes) -> pillow_heif.HeifFile:
    try:
        return pillow_heif.open_heif(data, convert_hdr_to_8bit=False)
    except ValueError:
        # libheif rejects a photo if it does not know one of its nclx values.
        known = _HEIF_NCLX_BOX.sub(_without_unknown_values, data)
        if known == data:
            raise
        return pillow_heif.open_heif(known, convert_hdr_to_8bit=False)


def _without_unknown_values(box: re.Match[bytes]) -> bytes:
    kinds = (HeifColorPrimaries, HeifTransferCharacteristics, HeifMatrixCoefficients)
    values = struct.unpack(">3H", box[2])
    known = [
        value if value in set(kind) else kind.UNSPECIFIED
        for kind, value in zip(kinds, values, strict=True)
    ]
    return box[1] + struct.pack(">3H", *known)


def _parse_exif(data: bytes | None) -> Exif:
    exif = Exif()
    if data:
        # Pillow has no common error for damaged EXIF data, which is no reason to reject a photo.
        with suppress(Exception):
            exif.load(data)
    return exif


def _exif_resolution(exif: Exif) -> tuple[float, float]:
    """Return the resolution in pixels per mm. HEIF only stores it in the EXIF data."""
    centimeters = exif.get(_EXIF_RESOLUTION_UNIT) == _EXIF_UNIT_CENTIMETER
    unit = 10 if centimeters else MM_PER_INCH
    try:
        x = float(exif[_EXIF_X_RESOLUTION])
        y = float(exif[_EXIF_Y_RESOLUTION])
    except KeyError, TypeError, ValueError, ZeroDivisionError:
        x = y = 0
    if not (0 < x < inf and 0 < y < inf):
        return 72 / MM_PER_INCH, 72 / MM_PER_INCH
    return x / unit, y / unit
