"""Measure the time and memory that the cutout of one photo needs."""

import ctypes
import os
import sys
from collections.abc import Callable
from pathlib import Path
from time import perf_counter

import numpy as np

from cutout.core.birefnet import load_birefnet
from cutout.core.image_files import PhotoError, read_image, srgb_pixels
from cutout.core.model_file import ModelError
from cutout.core.onnx_session import Processor

GB = 10**9
_RUSAGE_INFO_V4 = 4


class _RusageInfo(ctypes.Structure):
    """The struct rusage_info_v4 of sys/resource.h. Only the used fields have names."""

    _fields_ = (
        ("_uuid", ctypes.c_uint8 * 16),
        ("_before_footprint", ctypes.c_uint64 * 7),
        ("footprint", ctypes.c_uint64),
        ("_before_peak", ctypes.c_uint64 * 20),
        ("peak_footprint", ctypes.c_uint64),
        ("_after_peak", ctypes.c_uint64 * 6),
    )


def memory_footprint() -> tuple[int, int]:
    """Return the current and the highest memory use of this process in bytes.

    This is the footprint that macOS shows as "Memory" in the Activity Monitor. Unlike the resident
    size, it includes memory of the GPU and compressed memory.
    """
    if sys.platform != "darwin":
        raise NotImplementedError(f"Cannot measure the memory on {sys.platform} yet")
    info = _RusageInfo()
    if ctypes.CDLL(None).proc_pid_rusage(os.getpid(), _RUSAGE_INFO_V4, ctypes.byref(info)):
        raise OSError("The memory use cannot be read")
    return info.footprint, info.peak_footprint


def run(photo: Path, processor: Processor) -> int:
    """Compute the mask of a photo twice, print the measurements and return the exit code.

    The second time shows what each further photo needs.
    """
    try:
        image = _step("Read photo", lambda: read_image(photo))
        size = (image.width, image.height)
        pixels = _step("Convert photo", lambda: srgb_pixels(image))
        engine = _step("Load model", lambda: load_birefnet(processor))
    except (PhotoError, ModelError) as error:
        print(error)
        return 1
    _step("First mask", lambda: engine.find_object(pixels, size))
    mask = _step("Second mask", lambda: engine.find_object(pixels, size))
    _, peak = memory_footprint()
    print(f"Peak memory: {peak / GB:.2f} GB")
    print(f"Processor: {processor.value}")
    print(f"Photo: {size[0]} x {size[1]} pixels, {_describe(mask)}")
    return 0


def _step[Result](name: str, action: Callable[[], Result]) -> Result:
    """Run an action, print its time and the memory in use afterwards, and return its result."""
    start = perf_counter()
    result = action()
    seconds = perf_counter() - start
    footprint, _ = memory_footprint()
    print(f"{name}: {seconds:.2f} s, then {footprint / GB:.2f} GB in use", flush=True)
    return result


def _describe(mask: bytes | None) -> str:
    if mask is None:
        return "no object found"
    return f"object covers {np.mean(np.frombuffer(mask, np.uint16) > 32767):.2%}"
