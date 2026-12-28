# Not strict: onnxruntime has no type information.
# pyright: standard
"""Load ONNX models. This is the only module that imports onnxruntime."""

import os
import sys
from enum import Enum
from pathlib import Path

# Official builds send usage data to Microsoft, already when they are imported. Nothing may leave
# the computer, see UC06.
os.environ["ORT_DISABLE_TELEMETRY"] = "1"

import onnxruntime

# The app needs up to 21 GB with the GPU. The CPU needs 8 GB for one photo. See ADR 0003.
_MIN_GPU_MEMORY = 32 * 2**30


class Processor(Enum):
    """The hardware that runs a model."""

    CPU = "CPU"
    COREML_GPU = "CoreML GPU"


def default_processor() -> Processor:
    """Return the fastest processor that gives correct masks and has enough memory."""
    if sys.platform != "darwin":
        return Processor.CPU
    memory = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    return Processor.COREML_GPU if memory >= _MIN_GPU_MEMORY else Processor.CPU


def load_session(
    model: Path | bytes, processor: Processor, coreml_cache: Path
) -> onnxruntime.InferenceSession:
    """Load a model from a file or from its content.

    CoreML keeps its converted copy of the model in the cache folder. It recognizes a model only
    by its COREML_CACHE_KEY, or without one by its path. Another model with the same key or path
    needs another folder.

    CoreML does not support every operation. A model that it cannot run completely is not loaded,
    because each part around such an operation would need its own working memory.
    """
    options = onnxruntime.SessionOptions()
    providers: list[str | tuple[str, dict[str, str]]]
    if processor is Processor.COREML_GPU:
        # The default format needs several times the memory, and the Neural Engine, which is on
        # by default, returns wrong masks. See ADR 0002.
        coreml_options = {
            "ModelFormat": "MLProgram",
            "MLComputeUnits": "CPUAndGPU",
            "ModelCacheDirectory": str(coreml_cache),
        }
        # onnxruntime only accepts this option without the CPU in the list.
        providers = [("CoreMLExecutionProvider", coreml_options)]
        options.add_session_config_entry("session.disable_cpu_ep_fallback", "1")
    else:
        providers = ["CPUExecutionProvider"]
        # Needs 2 GB more for the cutout model, without being faster.
        options.enable_mem_pattern = False
    # Without this, a CoreML error would only be printed and the slower CPU used instead.
    session = onnxruntime.InferenceSession(model, options, providers=providers, enable_fallback=0)
    # Otherwise it keeps the content, only to be able to change the provider later.
    session._model_bytes = None
    return session
