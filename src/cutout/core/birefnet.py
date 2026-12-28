# Not strict: onnxruntime has no type information.
# pyright: standard
"""Find the main object of a photo with BiRefNet, see ADR 0002."""

import mmap
import shutil
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from cutout.core.coreml_model import VERSION, convert_for_coreml
from cutout.core.image_files import scale_mask, scale_pixels
from cutout.core.model_file import MODEL, find_model
from cutout.core.onnx_session import Processor, default_processor, load_session

MODEL_SIZE = (1024, 1024)
# The colors the model was trained with
_MEAN = np.array([0.485, 0.456, 0.406], np.float32)
_DEVIATION = np.array([0.229, 0.224, 0.225], np.float32)
# The smallest opacity that is visible in an 8 bit PNG
_MIN_OPACITY = 1 / 256
# A file that tells that the cache of CoreML is not cut off
_COMPLETE = "complete"
# What CoreML (1.25 GB) and macOS itself (0.63 GB) store when they convert the model
_CONVERTED_SIZE = 1_900_000_000


class BiRefNet:
    """A loaded BiRefNet model, which is a CutoutEngine.

    It needs about 8 GB of memory on the CPU and 2.5 GB with CoreML.
    """

    def __init__(self, model: Path | bytes, processor: Processor, coreml_cache: Path) -> None:
        self._session = load_session(model, processor, coreml_cache)

    def find_object(self, pixels: bytes, size: tuple[int, int]) -> bytes | None:
        """Return the mask of the main object, or None if the photo shows no object."""
        inputs = {"input_image": model_input(scale_pixels(pixels, size, MODEL_SIZE))}
        logits = self._session.run(["output_image"], inputs)[0]
        opacity = 1 / (1 + np.exp(-np.asarray(logits, np.float32)[0, 0]))
        if not shows_object(opacity):
            return None
        return scale_mask(mask_from_opacity(opacity), MODEL_SIZE, size)


def load_birefnet(processor: Processor | None = None, folder: Path | None = None) -> BiRefNet:
    """Check and load the model, by default from the folder for app data.

    This takes several seconds. Raises a ModelError if there is no intact model file.
    """
    model = find_model(folder)
    cache = _coreml_cache()
    processor = processor or default_processor()
    if processor is not Processor.COREML_GPU:
        return BiRefNet(model, processor, cache)
    remove_unusable_caches(cache)
    engine = BiRefNet(_converted(model, cache.name), processor, cache)
    (cache / _COMPLETE).touch()
    return engine


def space_to_load() -> int:
    """Return how many bytes of disk space the first loading needs, in addition to the model."""
    if default_processor() is not Processor.COREML_GPU or (_coreml_cache() / _COMPLETE).exists():
        return 0
    return _CONVERTED_SIZE


def _coreml_cache() -> Path:
    """Return the folder for the converted model, which can be made again at any time.

    Its name changes with the model and its conversion, because CoreML would not notice another one.
    """
    name = f"{MODEL.sha256[:16]}v{VERSION}"
    return Path.home() / "Library" / "Caches" / "cutout" / "coreml" / name


def _converted(model: Path, cache_key: str) -> bytes:
    """Return the content of the model file for CoreML."""
    with (
        model.open("rb") as file,
        mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as mapped,
        memoryview(mapped) as content,
    ):
        return convert_for_coreml(content, cache_key)


def remove_unusable_caches(cache: Path) -> None:
    """Delete converted models of other versions, and one that is not complete.

    If the app ends while CoreML is writing the model, CoreML would use it as it is, and then fail
    at every start.
    """
    for folder in cache.parent.glob("*"):
        if folder != cache or not (folder / _COMPLETE).exists():
            shutil.rmtree(folder)


def model_input(pixels: bytes) -> NDArray[np.float32]:
    """Convert pixels in the size of the model to its input.

    Transparent pixels become the mean color, because their hidden color can be anything.
    """
    width, height = MODEL_SIZE
    image = np.frombuffer(pixels, np.uint8).reshape(height, width, 4).astype(np.float32) / 255
    color = (image[..., :3] - _MEAN) / _DEVIATION * image[..., 3:]
    return color.transpose(2, 0, 1)[np.newaxis].astype(np.float32)


def mask_from_opacity(opacity: NDArray[np.float32]) -> bytes:
    """Convert opacities from 0 to 1 to a 16 bit mask.

    The model never returns exactly 0. Without a limit, a cutout could not be cropped, because
    invisible traces of the background are spread over the whole photo.
    """
    visible = np.where(opacity < _MIN_OPACITY, 0, opacity)
    return np.rint(visible * 65535).astype(np.uint16).tobytes()


def shows_object(opacity: NDArray[np.float32]) -> bool:
    """Tell from the output of the model whether it has found an object.

    The model is almost always certain. In all test photos the highest opacity was either below
    0.003 or above 0.97, also for very small objects, so the exact limit does not matter.
    """
    return bool(opacity.max() > 0.5)
