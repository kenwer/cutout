from pathlib import Path

import pillow_heif
import pyvips

from cutout.core.image_files import color_profile, dpi, read_image, write_cutout


def test_8_bit_photo_gives_8_bit_png(tmp_path: Path) -> None:
    photo = pyvips.Image.new_from_memory(bytes(range(12)), 2, 2, 3, "uchar")
    mask = b"".join(value.to_bytes(2, "little") for value in (0, 0x1234, 0x80FF, 0xFFFF))
    write_cutout(photo, mask, tmp_path / "cutout.png")
    cutout = read_image(tmp_path / "cutout.png")
    assert cutout.format == "uchar"
    assert cutout.write_to_memory() == bytes(
        [0, 1, 2, 0, 3, 4, 5, 0x12, 6, 7, 8, 0x80, 9, 10, 11, 0xFF]
    )


def test_8_bit_heif_without_metadata(tmp_path: Path) -> None:
    # The odd width makes libheif pad the rows.
    size = (35, 20)
    pixels = bytes(index % 251 for index in range(size[0] * size[1] * 3))
    heif = pillow_heif.from_bytes("RGB", size, pixels)
    heif.save(tmp_path / "photo.HEIC", quality=-1, chroma=444, matrix_coefficients=0)
    photo = read_image(tmp_path / "photo.HEIC")
    assert (photo.width, photo.height, photo.format) == (*size, "uchar")
    assert photo.write_to_memory() == pixels
    assert color_profile(photo) is None
    assert dpi(photo) == (72, 72)
