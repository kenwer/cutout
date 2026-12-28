import gc
import os
import struct
from array import array
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pillow_heif
import pytest
import pyvips
from PIL import Image

from cutout.core.image_files import (
    CROP_MARGIN,
    CutoutError,
    PhotoError,
    color_profile,
    cutout_png,
    dpi,
    photos_in_folder,
    read_image,
    srgb_pixels,
)

# A photo that is upright only after a quarter turn clockwise.
STORED_SIZE = (32, 16)
UPRIGHT_SIZE = (16, 32)
ROTATED = 6
OPAQUE = 65535


def vips_image(
    pixel: list[int], interpretation: str, bits: int = 8, size: tuple[int, int] = (4, 3)
) -> pyvips.Image:
    """Return an image in which all pixels are the same."""
    image = pyvips.Image.black(*size, bands=len(pixel)) + pixel
    return image.cast("uchar" if bits == 8 else "ushort").copy(interpretation=interpretation)


def mask_for(image: pyvips.Image, value: int = OPAQUE) -> bytes:
    return array("H", [value] * image.width * image.height).tobytes()


def write_png(image: pyvips.Image, mask: bytes, path: Path) -> None:
    path.write_bytes(cutout_png(image, mask, crop=False))


def read_png(content: bytes) -> pyvips.Image:
    return pyvips.Image.new_from_buffer(content, "").copy_memory()


def exif_data(orientation: int) -> bytes:
    exif = Image.Exif()
    exif[274] = orientation
    exif[282] = exif[283] = 300.0
    exif[296] = 2
    return exif.tobytes()


def stored_photo() -> Image.Image:
    """Return a blue image with a red bar, which is at the right side when upright."""
    image = Image.new("RGB", STORED_SIZE, (0, 0, 255))
    image.paste((255, 0, 0), (0, 0, 32, 8))
    return image


def save_heif(path: Path, container: int, exif: int) -> None:
    """Save a HEIF whose orientation differs between the container and the EXIF data."""
    photo = stored_photo()
    heif = pillow_heif.from_bytes("RGB", photo.size, photo.tobytes())
    # pillow-heif also stores the EXIF orientation in the container.
    heif.save(path, exif=exif_data(container), quality=-1, chroma=444, matrix_coefficients=0)
    old, new = exif_data(container)[6:], exif_data(exif)[6:]
    content = path.read_bytes()
    assert content.count(old) == 1
    path.write_bytes(content.replace(old, new))


def test_folder_gives_its_photos_by_name(tmp_path: Path) -> None:
    for name in ("b.HIF", "a.jpg", "._a.jpg", "notes.txt", "subfolder/c.jpg"):
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.touch()

    assert photos_in_folder(tmp_path) == [tmp_path / "a.jpg", tmp_path / "b.HIF"]
    assert photos_in_folder(tmp_path / "missing") == []


def assert_upright(path: Path) -> None:
    image = read_image(path)
    assert (image.width, image.height) == UPRIGHT_SIZE
    pixels = srgb_pixels(image)
    left, right = pixels[:4], pixels[15 * 4 : 16 * 4]
    # JPEG does not keep the colors exactly.
    assert left[2] > 250 and left[0] < 5
    assert right[0] > 250 and right[2] < 5


@pytest.mark.parametrize("name", ["photo.jpg", "photo.png", "photo.tif"])
def test_rotated_photo_is_upright(tmp_path: Path, name: str) -> None:
    stored_photo().save(tmp_path / name, exif=exif_data(ROTATED))
    assert_upright(tmp_path / name)


@pytest.mark.parametrize(
    ("container", "exif"),
    [(ROTATED, ROTATED), (ROTATED, 1), (1, ROTATED), (ROTATED, 3)],
    ids=["both", "container only", "EXIF only", "contradicting EXIF"],
)
def test_rotated_heif_is_upright(tmp_path: Path, container: int, exif: int) -> None:
    save_heif(tmp_path / "photo.heic", container, exif)
    assert_upright(tmp_path / "photo.heic")


@pytest.mark.parametrize("orientation", range(1, 9))
def test_heif_exif_orientation_matches_jpeg(tmp_path: Path, orientation: int) -> None:
    save_heif(tmp_path / "exif.heic", 1, orientation)
    save_heif(tmp_path / "container.heic", orientation, orientation)
    stored_photo().save(tmp_path / "photo.png", exif=exif_data(orientation))
    expected = srgb_pixels(read_image(tmp_path / "photo.png"))
    assert srgb_pixels(read_image(tmp_path / "exif.heic")) == expected
    assert srgb_pixels(read_image(tmp_path / "container.heic")) == expected


@pytest.mark.parametrize("name", ["photo.jpg", "photo.heic"])
def test_exported_png_is_upright_and_has_no_exif(tmp_path: Path, name: str) -> None:
    if name.endswith("heic"):
        save_heif(tmp_path / name, ROTATED, ROTATED)
    else:
        xmp = b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><a tiff:Orientation="6"/></x:xmpmeta>'
        stored_photo().save(tmp_path / name, exif=exif_data(ROTATED), xmp=xmp)
    photo = read_image(tmp_path / name)
    output = tmp_path / "cutout.png"
    write_png(photo, mask_for(photo), output)
    assert_upright(output)
    assert dpi(read_image(output)) == pytest.approx((300, 300), abs=0.02)
    content = output.read_bytes()
    assert b"eXIf" not in content
    assert b"Orientation" not in content


def test_8_bit_photo_gives_8_bit_png(tmp_path: Path) -> None:
    photo = pyvips.Image.new_from_memory(bytes(range(12)), 2, 2, 3, "uchar")
    mask = b"".join(value.to_bytes(2, "little") for value in (0, 0x1234, 0x80FF, 0xFFFF))
    write_png(photo, mask, tmp_path / "cutout.png")
    cutout = read_image(tmp_path / "cutout.png")
    assert cutout.format == "uchar"
    assert cutout.write_to_memory() == bytes(
        [0, 0, 0, 0, 3, 4, 5, 0x12, 6, 7, 8, 0x80, 9, 10, 11, 0xFF]
    )


@pytest.mark.parametrize(
    ("bits", "alpha", "mask", "expected"),
    [
        (8, 128, OPAQUE, 128),
        (8, 255, 0x80FF, 0x80),
        (8, 128, 0x8000, 64),
        (16, 30000, OPAQUE, 30000),
        (16, OPAQUE, 30000, 30000),
        (16, 32768, 32768, 16384),
    ],
)
def test_mask_is_multiplied_with_transparency(
    tmp_path: Path, bits: int, alpha: int, mask: int, expected: int
) -> None:
    photo = vips_image([10, 20, 30, alpha], "srgb" if bits == 8 else "rgb16", bits)
    write_png(photo, mask_for(photo, mask), tmp_path / "cutout.png")
    cutout = read_image(tmp_path / "cutout.png")
    assert cutout(0, 0) == [10, 20, 30, expected]


@pytest.mark.parametrize("bits", [8, 16])
def test_color_of_transparent_pixels_is_removed(bits: int) -> None:
    full = 255 if bits == 8 else OPAQUE
    kind = "srgb" if bits == 8 else "rgb16"
    visible = vips_image([10, 20, 30, full], kind, bits, (1, 1))
    hidden = vips_image([10, 20, 30, 0], kind, bits, (1, 1))
    photo = hidden.join(visible, "horizontal").join(visible, "horizontal")
    cutout = read_png(cutout_png(photo, array("H", [OPAQUE, OPAQUE, 0]).tobytes(), crop=False))
    assert [cutout(x, 0) for x in range(3)] == [[0] * 4, [10, 20, 30, full], [0] * 4]


def cropped(mask: dict[tuple[int, int], int], bits: int = 16) -> pyvips.Image:
    """Crop a photo of 100 x 80 pixels, whose color tells the position of each pixel."""
    position = pyvips.Image.xyz(100, 80) + 1
    photo = position.bandjoin(7).cast("ushort" if bits == 16 else "uchar")
    photo = photo.copy(interpretation="rgb16" if bits == 16 else "srgb")
    values = array("H", bytes(100 * 80 * 2))
    for (x, y), value in mask.items():
        values[y * 100 + x] = value
    return read_png(cutout_png(photo, values.tobytes(), crop=True))


@pytest.mark.parametrize(
    ("visible", "box"),
    [
        ([(50, 40)], (50 - CROP_MARGIN, 40 - CROP_MARGIN, 51 + CROP_MARGIN, 41 + CROP_MARGIN)),
        # The margin fits exactly, or is one pixel too large
        ([(CROP_MARGIN, CROP_MARGIN)], (0, 0, 2 * CROP_MARGIN + 1, 2 * CROP_MARGIN + 1)),
        ([(CROP_MARGIN - 1, CROP_MARGIN - 1)], (0, 0, 2 * CROP_MARGIN, 2 * CROP_MARGIN)),
        (
            [(99 - CROP_MARGIN, 79 - CROP_MARGIN)],
            (99 - 2 * CROP_MARGIN, 79 - 2 * CROP_MARGIN, 100, 80),
        ),
        (
            [(100 - CROP_MARGIN, 80 - CROP_MARGIN)],
            (100 - 2 * CROP_MARGIN, 80 - 2 * CROP_MARGIN, 100, 80),
        ),
        ([(0, 0)], (0, 0, 1 + CROP_MARGIN, 1 + CROP_MARGIN)),
        ([(0, 40), (99, 41)], (0, 40 - CROP_MARGIN, 100, 42 + CROP_MARGIN)),
        ([(0, 79), (99, 0)], (0, 0, 100, 80)),
    ],
)
def test_crop_keeps_visible_pixels_and_a_margin(
    visible: list[tuple[int, int]], box: tuple[int, int, int, int]
) -> None:
    # The lowest opacity that is not fully transparent
    cutout = cropped(dict.fromkeys(visible, 1))
    left, top, right, bottom = box
    assert (cutout.width, cutout.height) == (right - left, bottom - top)
    for x, y in visible:
        assert cutout(x - left, y - top) == [x + 1, y + 1, 7, 1]


def test_crop_ignores_what_an_8_bit_png_cannot_show() -> None:
    cutout = cropped({(0, 0): 255, (50, 40): 256}, bits=8)
    assert (cutout.width, cutout.height) == (2 * CROP_MARGIN + 1, 2 * CROP_MARGIN + 1)
    assert cutout(CROP_MARGIN, CROP_MARGIN) == [51, 41, 7, 1]


def test_crop_uses_the_transparency_of_the_photo() -> None:
    hidden = vips_image([10, 20, 30, 0], "srgb", size=(60, 50))
    visible = vips_image([10, 20, 30, 255], "srgb", size=(10, 50))
    photo = hidden.join(visible, "horizontal")
    cutout = read_png(cutout_png(photo, mask_for(photo), crop=True))
    assert (cutout.width, cutout.height) == (10 + CROP_MARGIN, 50)


@pytest.mark.parametrize("crop", [True, False])
@pytest.mark.parametrize(("alpha", "mask"), [(255, 0), (0, OPAQUE), (255, 255)])
def test_completely_transparent_cutout_is_an_error(crop: bool, alpha: int, mask: int) -> None:
    photo = vips_image([10, 20, 30, alpha], "srgb")
    with pytest.raises(CutoutError, match="completely transparent"):
        cutout_png(photo, mask_for(photo, mask), crop=crop)


@pytest.mark.parametrize(
    ("pixel", "interpretation", "bits", "expected"),
    [
        ([90], "b-w", 8, [90, 0x12]),
        ([90, 255], "b-w", 8, [90, 0x12]),
        ([30000], "grey16", 16, [30000, 0x1234]),
        ([30000, OPAQUE], "grey16", 16, [30000, 0x1234]),
    ],
)
def test_grayscale_cutout(
    tmp_path: Path, pixel: list[int], interpretation: str, bits: int, expected: list[int]
) -> None:
    vips_image(pixel, interpretation, bits).tiffsave(str(tmp_path / "photo.tif"))
    photo = read_image(tmp_path / "photo.tif")
    write_png(photo, mask_for(photo, 0x1234), tmp_path / "cutout.png")
    assert read_image(tmp_path / "cutout.png")(0, 0) == expected


@pytest.mark.parametrize("bits", [8, 16])
def test_cmyk_cutout_is_srgb(tmp_path: Path, bits: int) -> None:
    ink = [200, 10, 10, 0]
    pixel = ink if bits == 8 else [value * 257 for value in ink]
    photo = vips_image(pixel, "cmyk", bits).icc_transform("cmyk", input_profile="cmyk", depth=bits)
    photo.tiffsave(str(tmp_path / "photo.tif"))
    photo = read_image(tmp_path / "photo.tif")
    assert color_profile(photo)
    write_png(photo, mask_for(photo), tmp_path / "cutout.png")
    cutout = read_image(tmp_path / "cutout.png")
    assert (cutout.bands, cutout.format) == (4, photo.format)
    assert color_profile(cutout) != color_profile(photo)
    assert list(srgb_pixels(cutout)) == pytest.approx(list(srgb_pixels(photo)), abs=1)


@pytest.mark.parametrize(
    ("pixel", "interpretation", "bits", "expected"),
    [
        ([10, 20, 30], "srgb", 8, [10, 20, 30, 255]),
        ([10, 20, 30, 40], "srgb", 8, [10, 20, 30, 40]),
        ([2570, 5140, 7710], "rgb16", 16, [10, 20, 30, 255]),
        ([2570, 5140, 7710, 10280], "rgb16", 16, [10, 20, 30, 40]),
        ([90], "b-w", 8, [90, 90, 90, 255]),
        ([90, 40], "b-w", 8, [90, 90, 90, 40]),
        ([23130], "grey16", 16, [90, 90, 90, 255]),
        ([0, 0, 0, 0], "cmyk", 8, [255, 255, 255, 255]),
        ([0, 0, 0, 0, 40], "cmyk", 8, [255, 255, 255, 40]),
        ([0, 0, 0, 0], "cmyk", 16, [255, 255, 255, 255]),
    ],
)
def test_srgb_pixels(
    tmp_path: Path, pixel: list[int], interpretation: str, bits: int, expected: list[int]
) -> None:
    vips_image(pixel, interpretation, bits).tiffsave(str(tmp_path / "photo.tif"))
    photo = read_image(tmp_path / "photo.tif")
    assert srgb_pixels(photo) == bytes(expected) * 12
    assert srgb_pixels(photo, (7, 5)) == bytes(expected) * 35


@pytest.mark.parametrize("bits", [8, 16])
def test_srgb_pixels_use_the_color_profile(tmp_path: Path, bits: int) -> None:
    green = [value * (1 if bits == 8 else 257) for value in (80, 200, 80)]
    photo = vips_image(green, "srgb" if bits == 8 else "rgb16", bits)
    photo = photo.icc_transform("p3", input_profile="srgb", depth=bits)
    photo.pngsave(str(tmp_path / "photo.png"))
    photo = read_image(tmp_path / "photo.png")
    # In Display P3, the same green has a clearly different value.
    assert photo(0, 0)[0] > 100 * (1 if bits == 8 else 257)
    assert list(srgb_pixels(photo)[:4]) == pytest.approx([80, 200, 80, 255], abs=2)
    # The photo itself keeps its values and its profile.
    write_png(photo, mask_for(photo), tmp_path / "cutout.png")
    cutout = read_image(tmp_path / "cutout.png")
    assert cutout(0, 0)[:3] == photo(0, 0)
    assert color_profile(cutout) == color_profile(photo)


@pytest.mark.parametrize("kind", ["damaged", "for RGB"])
def test_unusable_profile_is_ignored(tmp_path: Path, kind: str) -> None:
    rgb = vips_image([0, 0, 0], "srgb").icc_transform("srgb", input_profile="srgb")
    profile = b"damaged" if kind == "damaged" else color_profile(rgb)
    Image.new("L", (4, 3), 90).save(tmp_path / "photo.tif", icc_profile=profile)
    photo = read_image(tmp_path / "photo.tif")
    assert color_profile(photo) == profile
    assert srgb_pixels(photo)[:4] == bytes([90, 90, 90, 255])


SRGB = 1, 13, 6
DISPLAY_P3 = 12, 13, 6
BT_2020 = 9, 14, 9
HLG = 9, 18, 9
PQ = 9, 16, 9


def save_nclx(path: Path, color: list[int], nclx: tuple[int, int, int], **options: object) -> None:
    """Save a 10 bit HEIF with one color and these primaries, transfer curve and matrix."""
    pixels = array("H", [value << 6 for value in color] * 64 * 64).tobytes()
    valid = [value if value < 50 else 2 for value in nclx]
    primaries, transfer, matrix = valid
    pillow_heif.from_bytes("RGB;16", (64, 64), pixels).save(
        path,
        quality=-1,
        chroma=444,
        color_primaries=primaries,
        transfer_characteristics=transfer,
        matrix_coefficients=matrix,
        **{"full_range_flag": 1, **options},
    )
    if list(nclx) != valid:
        # The encoder only accepts known values, so unknown ones are written into the file here.
        stored = b"colrnclx" + struct.pack(">3H", *valid)
        data = path.read_bytes()
        assert data.count(stored) == 1
        path.write_bytes(data.replace(stored, b"colrnclx" + struct.pack(">3H", *nclx)))


def test_display_p3_heif_without_icc_profile(tmp_path: Path) -> None:
    green = vips_image([80 * 257, 200 * 257, 80 * 257], "rgb16", 16)
    p3 = [
        int(value) >> 6 for value in green.icc_transform("p3", input_profile="srgb", depth=16)(0, 0)
    ]
    save_nclx(tmp_path / "photo.heic", p3, DISPLAY_P3)
    photo = read_image(tmp_path / "photo.heic")
    assert list(srgb_pixels(photo)[:4]) == pytest.approx([80, 200, 80, 255], abs=1)


@pytest.mark.parametrize(
    ("nclx", "signal", "macos"),
    [
        (HLG, 0, 0),
        (HLG, 256, 48),
        (HLG, 512, 104),
        (HLG, 768, 188),
        (HLG, 1023, 255),
        (PQ, 0, 0),
        (PQ, 256, 35),
        (PQ, 512, 135),
        (PQ, 640, 212),
        (PQ, 768, 255),
        (PQ, 1023, 255),
    ],
)
def test_hdr_heif_is_as_bright_as_in_macos(
    tmp_path: Path, nclx: tuple[int, int, int], signal: int, macos: int
) -> None:
    save_nclx(tmp_path / "photo.heic", [signal] * 3, nclx)
    pixel = srgb_pixels(read_image(tmp_path / "photo.heic"))[:4]
    assert list(pixel) == pytest.approx([macos, macos, macos, 255], abs=4)


@pytest.mark.parametrize("nclx", [DISPLAY_P3, BT_2020, HLG, PQ])
def test_png_of_heif_without_icc_profile_looks_the_same(
    tmp_path: Path, nclx: tuple[int, int, int]
) -> None:
    save_nclx(tmp_path / "photo.heic", [700, 500, 300], nclx)
    photo = read_image(tmp_path / "photo.heic")
    write_png(photo, mask_for(photo), tmp_path / "cutout.png")
    cutout = read_image(tmp_path / "cutout.png")
    assert cutout(0, 0)[:3] == photo(0, 0)
    assert srgb_pixels(cutout) == srgb_pixels(photo)
    red, green, blue = srgb_pixels(photo)[:3]
    # All of these have wider primaries than sRGB, so the same color has more extreme sRGB values.
    assert red - blue > (700 - 300) / 4
    assert red > green > blue


@pytest.mark.parametrize(
    "nclx",
    [
        SRGB,
        (1, 1, 1),
        (2, 2, 2),
        (12, 2, 6),
        (2, 18, 9),
        (12, 4, 6),
        (77, 13, 6),
        (12, 99, 6),
        (1, 13, 99),
        # The first value consists of line feeds, which a pattern could miss.
        (0x0A0A, 0, 3),
        (65535, 65535, 65535),
    ],
)
def test_other_nclx_values_are_used_as_srgb(tmp_path: Path, nclx: tuple[int, int, int]) -> None:
    save_nclx(tmp_path / "photo.heic", [700, 500, 300], nclx)
    photo = read_image(tmp_path / "photo.heic")
    assert color_profile(photo) is None
    assert list(srgb_pixels(photo)[:4]) == pytest.approx([175, 125, 75, 255], abs=1)


@pytest.mark.parametrize("primaries", [1, 4, 5, 6, 7, 8, 9, 10, 11, 12])
def test_white_stays_white_with_all_primaries(tmp_path: Path, primaries: int) -> None:
    save_nclx(tmp_path / "photo.heic", [1023, 1023, 1023], (primaries, 18, 6))
    photo = read_image(tmp_path / "photo.heic")
    assert color_profile(photo)
    assert list(srgb_pixels(photo)[:4]) == pytest.approx([255] * 4, abs=1)


def test_grayscale_heif_gets_no_rgb_profile(tmp_path: Path) -> None:
    pillow_heif.from_bytes("L", (64, 64), bytes([90]) * 64 * 64).save(
        tmp_path / "photo.heic", quality=-1, color_primaries=9, transfer_characteristics=18
    )
    photo = read_image(tmp_path / "photo.heic")
    assert photo.bands == 1
    assert color_profile(photo) is None


def test_limited_range_is_applied_only_once(tmp_path: Path) -> None:
    save_nclx(tmp_path / "photo.heic", [700, 500, 300], DISPLAY_P3, full_range_flag=0)
    photo = read_image(tmp_path / "photo.heic")
    assert photo(0, 0) == pytest.approx([700 << 6, 500 << 6, 300 << 6], abs=2 << 6)


def test_icc_profile_wins_over_nclx(tmp_path: Path) -> None:
    rgb = vips_image([0, 0, 0], "srgb").icc_transform("srgb", input_profile="srgb")
    profile = color_profile(rgb)
    # pillow-heif writes the values only into the HEVC data here, not into a box of their own.
    save_nclx(tmp_path / "photo.heic", [700, 500, 300], HLG, icc_profile=profile)
    photo = read_image(tmp_path / "photo.heic")
    assert color_profile(photo) == profile
    assert list(srgb_pixels(photo)[:4]) == pytest.approx([175, 125, 75, 255], abs=1)


def test_scaling_ignores_the_color_of_transparent_pixels() -> None:
    red = vips_image([255, 0, 0, 255], "srgb", size=(8, 8))
    hidden_green = vips_image([0, 255, 0, 0], "srgb", size=(8, 8))
    pixels = srgb_pixels(red.join(hidden_green, "horizontal"), (5, 4))
    visible = [pixels[i : i + 3] for i in range(0, len(pixels), 4) if pixels[i + 3] > 0]
    assert set(visible) == {bytes([255, 0, 0])}


@pytest.mark.parametrize("size", [(1, 1), (1024, 1024), (333, 77), (4999, 3)])
def test_scaled_size_is_exact(size: tuple[int, int]) -> None:
    photo = vips_image([10, 20, 30], "srgb", size=(701, 467))
    assert len(srgb_pixels(photo, size)) == size[0] * size[1] * 4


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


def test_heif_with_damaged_exif_is_read(tmp_path: Path) -> None:
    save_heif(tmp_path / "photo.heic", 1, 1)
    content = (tmp_path / "photo.heic").read_bytes()
    # Zero as the denominator of the resolution
    damaged = content.replace(struct.pack(">LL", 300, 1), struct.pack(">LL", 300, 0))
    assert damaged != content
    (tmp_path / "photo.heic").write_bytes(damaged)
    assert dpi(read_image(tmp_path / "photo.heic")) == (72, 72)


def test_unreadable_photos_give_a_reason(tmp_path: Path) -> None:
    def reason(name: str, content: bytes | None = None) -> str:
        if content is not None:
            (tmp_path / name).write_bytes(content)
        with pytest.raises(PhotoError) as error:
            read_image(tmp_path / name)
        return str(error.value)

    unsupported = "Not a JPEG, HEIF, PNG or TIFF photo"
    damaged = "The file is damaged or its format is not supported"
    assert reason("missing.jpg") == os.strerror(2)
    assert reason("empty.jpg", b"") == "The file is empty"
    assert reason("text.jpg", b"not a photo") == unsupported
    assert reason("drawing.svg", b"<svg xmlns='http://www.w3.org/2000/svg'/>") == unsupported

    noise = Image.effect_noise((200, 200), 80)
    for name in ("photo.jpg", "photo.png", "photo.tif"):
        noise.save(tmp_path / name)
        content = (tmp_path / name).read_bytes()
        assert reason(name, content[: len(content) // 2]) == damaged
    assert reason("raw.nef", content) == unsupported
    pillow_heif.from_pillow(noise.convert("RGB")).save(tmp_path / "photo.heic")
    content = (tmp_path / "photo.heic").read_bytes()
    assert reason("photo.heic", content[: len(content) // 2]) == damaged

    pyvips.Image.black(4, 4, bands=3).cast("float").tiffsave(str(tmp_path / "float.tif"))
    assert reason("float.tif") == "The color format of the photo is not supported"


@pytest.mark.parametrize("name", ["photo.jpg", "photo.png", "photo.tif", "photo[1].jpg"])
def test_changed_photo_is_read_again(tmp_path: Path, name: str) -> None:
    path = tmp_path / name
    Image.new("RGB", (8, 8), (255, 255, 255)).save(path)
    before = path.stat()
    old = read_image(path)
    Image.new("RGB", (8, 8), (0, 0, 0)).save(path)
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert srgb_pixels(read_image(path)) == bytes([0, 0, 0, 255]) * 64
    assert srgb_pixels(old) == bytes([255, 255, 255, 255]) * 64


def test_one_photo_can_be_used_by_several_threads(tmp_path: Path) -> None:
    save_heif(tmp_path / "photo.heic", ROTATED, ROTATED)
    photo = read_image(tmp_path / "photo.heic")
    expected = srgb_pixels(photo, (50, 100))
    with ThreadPoolExecutor(8) as pool:
        shared = [pool.submit(srgb_pixels, photo, (50, 100)) for _ in range(40)]
        paths = [tmp_path / "photo.heic"] * 40
        read = [
            pool.submit(lambda path: srgb_pixels(read_image(path), (50, 100)), p) for p in paths
        ]
        assert all(job.result() == expected for job in shared + read)


def test_heif_pixels_outlive_the_file_and_the_decoder(tmp_path: Path) -> None:
    # Large enough that freed memory is soon used again
    size = (1001, 700)

    def save(name: str, start: int) -> bytes:
        pixels = bytes((start + index) % 251 for index in range(size[0] * size[1] * 3))
        heif = pillow_heif.from_bytes("RGB", size, pixels)
        heif.save(tmp_path / name, quality=-1, chroma=444, matrix_coefficients=0)
        return pixels

    expected = save("photo.heic", 0)
    save("other.heic", 100)
    photo = read_image(tmp_path / "photo.heic")
    (tmp_path / "photo.heic").unlink()
    gc.collect()

    def read_other(_: int) -> bool:
        read_image(tmp_path / "other.heic")
        return True

    with ThreadPoolExecutor(8) as pool:
        others = pool.map(read_other, range(16))
        same = pool.map(lambda _: photo.copy().write_to_memory() == expected, range(64))
        assert all(others) and all(same)
