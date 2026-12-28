# Not strict: onnxruntime has no type information.
# pyright: standard
"""Check that the native libraries work, mainly inside the packaged app.

Packaging can leave out a native library, or make the app fall back to a copy
installed on the system. Neither shows up when running from source.
"""

import ctypes
import ssl
import sys
import tempfile
from array import array
from compression import zstd
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from cutout.core.image_files import color_profile, cutout_png, dpi, read_image
from cutout.core.model_download import tls_context
from cutout.core.model_licenses import license_text
from cutout.core.onnx_session import Processor, default_processor, load_session

DATA_DIR = Path(__file__).parent / "self_test_data"
SIZE = 32
DPI = 300
# PNG stores whole pixels per meter, so 300 DPI cannot be kept exactly.
DPI_TOLERANCE = 0.02
LIBRARIES = ("libvips", "libheif", "onnxruntime_pybind11_state")
MODEL_NAME = "model.onnx"
# Not symmetric, so that a flipped or transposed result is noticed
MODEL_WEIGHTS = np.array([[1, -2, 3], [0, 4, -5], [-1, 2, -3]], np.float32)
# CoreML calculates smaller inputs on the CPU even if it may use the GPU.
MODEL_INPUT_SIZE = 1024
# Rounding differs between processors.
MODEL_TOLERANCE = 1e-4


def sample_pixels(bits: int) -> array[int]:
    """Return the RGB pixels of a sample file, scaled from its bit depth to 16 bit."""
    unused = 16 - bits
    return array(
        "H",
        (
            (x * 4099 + y * 2311 + band * 21845 + 1) % 65536 >> unused << unused
            for y in range(SIZE)
            for x in range(SIZE)
            for band in range(3)
        ),
    )


def sample_mask() -> array[int]:
    """Return a mask that contains every kind of transparency."""
    last = SIZE * SIZE - 1
    return array("H", (index * 65535 // last for index in range(last + 1)))


def check_sample(name: str, bits: int, output_dir: Path) -> list[str]:
    """Read a sample file, write it as a cutout, and return what went wrong."""
    problems: list[str] = []
    photo = read_image(DATA_DIR / name)
    pixels = sample_pixels(bits)
    if photo.format != "ushort":
        return [f"{name}: read as {photo.format} instead of 16 bit"]
    if photo.write_to_memory() != pixels.tobytes():
        problems.append(f"{name}: read with wrong pixels")
    profile = color_profile(photo)
    if not profile:
        problems.append(f"{name}: read without its color profile")
    if not _is_sample_dpi(dpi(photo)):
        problems.append(f"{name}: read with {dpi(photo)} DPI")

    mask = sample_mask()
    output = output_dir / f"{name}.png"
    output.write_bytes(cutout_png(photo, mask.tobytes(), crop=False))
    cutout = read_image(output)
    expected = array("H")
    for index, alpha in enumerate(mask):
        expected.extend(pixels[index * 3 : index * 3 + 3] if alpha else [0, 0, 0])
        expected.append(alpha)
    if cutout.format != "ushort" or cutout.write_to_memory() != expected.tobytes():
        problems.append(f"{name}: the PNG has wrong pixels")
    if color_profile(cutout) != profile:
        problems.append(f"{name}: the PNG has another color profile")
    if not _is_sample_dpi(dpi(cutout)):
        problems.append(f"{name}: the PNG has {dpi(cutout)} DPI")
    return problems


def model_input() -> NDArray[np.float32]:
    """Return the input for the small model, with values from 0 to 1."""
    y, x = np.indices((MODEL_INPUT_SIZE, MODEL_INPUT_SIZE))
    return ((x * 5 + y * 3) % 17 / 16).astype(np.float32)[np.newaxis, np.newaxis]


def model_output(values: NDArray[np.float32]) -> NDArray[np.float32]:
    """Calculate without onnxruntime what the small model returns: a convolution and a sigmoid."""
    windows = np.lib.stride_tricks.sliding_window_view(values, MODEL_WEIGHTS.shape, axis=(2, 3))
    sums = (windows * MODEL_WEIGHTS).sum(axis=(-2, -1))
    return (1 / (1 + np.exp(-sums))).astype(np.float32)


def check_model(processor: Processor, cache: Path) -> list[str]:
    """Run the small model on one processor and return what went wrong."""
    values = model_input()
    try:
        # Otherwise the CPU could do the work of CoreML without anyone noticing.
        session = load_session(DATA_DIR / MODEL_NAME, processor, cache, mixed=False)
        output = np.asarray(session.run(["output"], {"input": values})[0])
    except Exception as error:
        # onnxruntime has no common error class.
        return [f"{MODEL_NAME}: failed on {processor.value}: {error}"]
    expected = model_output(values)
    if output.shape != expected.shape or not np.allclose(output, expected, atol=MODEL_TOLERANCE):
        return [f"{MODEL_NAME}: wrong output on {processor.value}"]
    return []


def check_zstd() -> list[str]:
    """Return a problem if the compression for masks does not work."""
    mask = sample_mask().tobytes()
    if zstd.decompress(zstd.compress(mask)) != mask:
        return ["zstd: decompressing returns other data"]
    return []


def check_model_download() -> list[str]:
    """Return what is missing to offer and download the cutout model. Opens no connection."""
    problems: list[str] = []
    # Certificates in a folder are only read when they are needed.
    has_folder = ssl.get_default_verify_paths().capath is not None
    if not tls_context().cert_store_stats()["x509_ca"] and not has_folder:
        problems.append("TLS: no certificates to check a server with")
    if "DINOv3 License" not in license_text():
        problems.append("The license of the cutout model is missing")
    return problems


def check_libraries() -> list[str]:
    """Return which native libraries are missing or were not loaded from inside the app."""
    # Nuitka defines __compiled__ in every module it compiles.
    root = Path(__file__).parents[2] if "__compiled__" in globals() else Path(sys.prefix)
    root = root.resolve()
    loaded = loaded_libraries()
    problems: list[str] = []
    for library in LIBRARIES:
        paths = [path for path in loaded if path.name.startswith(library)]
        if not paths:
            problems.append(f"{library}: not loaded")
        problems += [
            f"{library}: loaded from {path}, outside of {root}"
            for path in paths
            if not path.resolve().is_relative_to(root)
        ]
    return problems


def loaded_libraries() -> list[Path]:
    """Return the paths of all native libraries in this process."""
    if sys.platform == "win32":
        return _loaded_on_windows()
    if sys.platform == "linux":
        # Also lists other files that are mapped into memory, which does no harm here.
        lines = Path("/proc/self/maps").read_text().splitlines()
        columns = (line.split(maxsplit=5) for line in lines)
        names = dict.fromkeys(column[5] for column in columns if len(column) == 6)
        return [Path(name) for name in names if name.startswith("/")]
    process = ctypes.CDLL(None)
    process._dyld_get_image_name.restype = ctypes.c_char_p
    names = (process._dyld_get_image_name(index) for index in range(process._dyld_image_count()))
    return [Path(name.decode()) for name in names if name]


if sys.platform == "win32":

    def _loaded_on_windows() -> list[Path]:
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        # Without these types, ctypes cuts handles to 32 bit.
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        list_modules = kernel.K32EnumProcessModules
        list_modules.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(wintypes.HMODULE),
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
        ]
        kernel.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]

        modules = (wintypes.HMODULE * 4096)()
        needed = wintypes.DWORD()
        size = ctypes.sizeof(modules)
        if not list_modules(kernel.GetCurrentProcess(), modules, size, ctypes.byref(needed)):
            raise ctypes.WinError(ctypes.get_last_error())
        count = min(needed.value, size) // ctypes.sizeof(wintypes.HMODULE)
        # The longest path that Windows supports
        name = ctypes.create_unicode_buffer(32768)
        return [
            Path(name.value)
            for module in modules[:count]
            if kernel.GetModuleFileNameW(module, name, len(name))
        ]


def run() -> int:
    """Run all checks, print the result and return the exit code."""
    with tempfile.TemporaryDirectory() as folder:
        problems = [
            *check_sample("photo-16bit.tiff", 16, Path(folder)),
            *check_sample("photo-10bit.heif", 10, Path(folder)),
            *(
                problem
                for processor in dict.fromkeys([Processor.CPU, default_processor()])
                for problem in check_model(processor, Path(folder))
            ),
            *check_zstd(),
            *check_model_download(),
            *check_libraries(),
        ]
    print("\n".join(problems) or "Self-test passed")
    return 1 if problems else 0


def _is_sample_dpi(value: tuple[float, float]) -> bool:
    return all(abs(axis - DPI) < DPI_TOLERANCE for axis in value)
