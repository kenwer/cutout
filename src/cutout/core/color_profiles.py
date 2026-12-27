"""Make ICC profiles for photos that describe their colors only with numbers (nclx).

The numbers are the code points of ITU-T H.273. HEIF files store them instead of an ICC profile
or in addition to it.
"""

import struct
from collections.abc import Mapping

import numpy as np
from numpy.typing import NDArray

type Floats = NDArray[np.float64]

_SRGB_PRIMARIES = 1
_UNSPECIFIED = 2
_PRIMARIES_NAMES = {1: "BT.709", 9: "BT.2020", 12: "Display P3"}
# The curves of BT.709, BT.601 and BT.2020 describe a camera and not a display. Like macOS does for
# BT.709 and Display P3, they are shown with the sRGB curve.
_SRGB_CURVES = {1, 6, 13, 14, 15}
_PQ = 16
_HLG = 18

_CURVE_SIZE = 4096
_D50 = np.array([0.9642, 1.0, 0.8249])
_BRADFORD = np.array(
    [[0.8951, 0.2664, -0.1614], [-0.7502, 1.7135, 0.0367], [0.0389, -0.0685, 1.0296]]
)
# HDR photos are shown as if on a display with this peak, which becomes white.
_PEAK_NITS = 1000
# How much brighter dark areas become, and how gradually this ends towards white. Both were chosen
# to match the gray tones that ImageIO in macOS shows for HLG and PQ, within 4 of 255 levels.
_TONE_GAIN = 3
_TONE_KNEE = 1.5


def nclx_profile(nclx: Mapping[str, float]) -> bytes | None:
    """Return an ICC profile for the nclx values of pillow-heif.

    Returns None if the photo is sRGB, or if a value is not specified or not supported. Its pixels
    are then used as sRGB. HLG and PQ photos get a curve that fits their brightness into the range
    of a normal display.
    """
    primaries = nclx["color_primaries"]
    transfer = nclx["transfer_characteristics"]
    if primaries == _UNSPECIFIED or (primaries == _SRGB_PRIMARIES and transfer in _SRGB_CURVES):
        return None
    signal = np.linspace(0, 1, _CURVE_SIZE)
    if transfer in _SRGB_CURVES:
        name = "sRGB curve"
        light = np.where(signal <= 0.04045, signal / 12.92, ((signal + 0.055) / 1.055) ** 2.4)
    elif transfer == _HLG:
        name = "HLG for SDR"
        light = _tone_map(_hlg_light(signal))
    elif transfer == _PQ:
        name = "PQ for SDR"
        light = _tone_map(_pq_light(signal))
    else:
        return None
    primaries_name = _PRIMARIES_NAMES.get(int(primaries), f"Primaries {primaries:.0f}")
    return _icc_profile(f"{primaries_name}, {name}", _colorants(nclx), light)


def _hlg_light(signal: Floats) -> Floats:
    """Return the light of a display with a peak of 1, as in BT.2100."""
    a, b, c = 0.17883277, 0.28466892, 0.55991073
    scene = np.where(signal <= 0.5, signal**2 / 3, (np.exp((signal - c) / a) + b) / 12)
    # BT.2100 applies this exponent to the luminance of a pixel. A profile can only apply it to
    # each channel, which makes strong colors a little stronger.
    return scene**1.2


def _pq_light(signal: Floats) -> Floats:
    """Return the light of a display with a peak of 1, as in SMPTE ST 2084."""
    m1, m2, c1, c2, c3 = 0.1593017578125, 78.84375, 0.8359375, 18.8515625, 18.6875
    root = signal ** (1 / m2)
    nits = 10000 * (np.maximum(root - c1, 0) / (c2 - c3 * root)) ** (1 / m1)
    return np.minimum(nits / _PEAK_NITS, 1)


def _tone_map(light: Floats) -> Floats:
    """Brighten everything below white, which stays white."""
    limit = 1 + (_TONE_GAIN**_TONE_KNEE - 1) * light**_TONE_KNEE
    return _TONE_GAIN * light / limit ** (1 / _TONE_KNEE)


def _colorants(nclx: Mapping[str, float]) -> Floats:
    """Return the XYZ values of red, green and blue as columns, adapted to D50 as ICC requires."""

    def xyz(color: str) -> tuple[float, float, float]:
        x, y = nclx[f"color_primary_{color}_x"], nclx[f"color_primary_{color}_y"]
        return x, y, 1 - x - y

    primaries = np.array([xyz("red"), xyz("green"), xyz("blue")]).T
    white = np.array(xyz("white"))
    white /= white[1]
    colorants = primaries * _solve(primaries, white)
    adaptation = (_BRADFORD @ _D50 / (_BRADFORD @ white))[:, np.newaxis]
    return _solve(_BRADFORD, adaptation * (_BRADFORD @ colorants))


def _solve(matrix: Floats, result: Floats) -> Floats:
    return np.linalg.inv(matrix) @ result


def _icc_profile(name: str, colorants: Floats, light: Floats) -> bytes:
    """Return an RGB display profile of version 2.4, the most widely supported one."""
    ascii_name = name.encode("ascii") + b"\0"
    description = b"desc" + struct.pack(">4xI", len(ascii_name)) + ascii_name + bytes(78)
    curve = (
        b"curv" + struct.pack(">4xI", light.size) + (light * 65535).round().astype(">u2").tobytes()
    )
    contents = {
        b"desc": description,
        b"cprt": b"text" + bytes(4) + b"No copyright\0",
        b"wtpt": _xyz_tag(_D50),
        b"rXYZ": _xyz_tag(colorants[:, 0]),
        b"gXYZ": _xyz_tag(colorants[:, 1]),
        b"bXYZ": _xyz_tag(colorants[:, 2]),
        b"rTRC": curve,
        b"gTRC": curve,
        b"bTRC": curve,
    }
    offset = 128 + 4 + 12 * len(contents)
    table = struct.pack(">I", len(contents))
    # The three channels share one curve.
    offsets: dict[bytes, int] = {}
    data = b""
    for signature, content in contents.items():
        if content not in offsets:
            offsets[content] = offset + len(data)
            data += content + bytes(-len(content) % 4)
        table += struct.pack(">4sII", signature, offsets[content], len(content))
    header = struct.pack(
        ">I4xI4s4s4s6H4s28x3i48x",
        offset + len(data),
        0x02400000,
        b"mntr",
        b"RGB ",
        b"XYZ ",
        *(2026, 1, 1, 0, 0, 0),
        b"acsp",
        *_fixed_point(_D50),
    )
    return header + table + data


def _xyz_tag(xyz: Floats) -> bytes:
    return b"XYZ " + struct.pack(">4x3i", *_fixed_point(xyz))


def _fixed_point(values: Floats) -> list[int]:
    return [round(value * 65536) for value in values.tolist()]
