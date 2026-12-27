"""Create the sample photos that the self-test reads.

Only needed again when the sample pixels in cutout.core.self_test change.
"""

import pillow_heif
import pyvips
from PIL.Image import Exif

from cutout.core.self_test import DATA_DIR, DPI, SIZE, sample_pixels


def main() -> None:
    """Write both files to the package."""
    DATA_DIR.mkdir(exist_ok=True)
    # Not sRGB, so that a lost profile cannot be mistaken for the default.
    profile = pyvips.Operation.call("profile_load", "p3")

    pixels = sample_pixels(16).tobytes()
    image = pyvips.Image.new_from_memory(pixels, SIZE, SIZE, 3, "ushort")
    image = image.copy(interpretation="rgb16", xres=DPI / 25.4, yres=DPI / 25.4)
    image.set_type(pyvips.GValue.blob_type, "icc-profile-data", profile)
    image.tiffsave(str(DATA_DIR / "photo-16bit.tiff"), compression="deflate")

    exif = Exif()
    exif[282] = exif[283] = float(DPI)
    exif[296] = 2
    heif = pillow_heif.from_bytes("RGB;16", (SIZE, SIZE), sample_pixels(10).tobytes())
    # Quality -1 is lossless, but only without subsampling and conversion to YCbCr.
    heif.save(
        DATA_DIR / "photo-10bit.heif",
        quality=-1,
        chroma=444,
        matrix_coefficients=0,
        icc_profile=profile,
        exif=exif.tobytes(),
    )


if __name__ == "__main__":
    main()
