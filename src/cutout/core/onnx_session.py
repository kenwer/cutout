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
    model: Path, processor: Processor, coreml_cache: Path, *, mixed: bool = True
) -> onnxruntime.InferenceSession:
    """Load a model.

    CoreML keeps its converted copy of the model in the cache folder. It recognizes a model only
    by its path, so another model at the same path needs another folder.

    CoreML does not support every operation. By default the CPU does the rest. If mixed is False,
    a model that the chosen processor cannot run completely is not loaded.
    """
    options = onnxruntime.SessionOptions()
    providers: list[str | tuple[str, dict[str, str]]] = ["CPUExecutionProvider"]
    if processor is Processor.COREML_GPU:
        # The default format needs several times the memory, and the Neural Engine, which is on
        # by default, returns wrong masks. See ADR 0002.
        coreml_options = {
            "ModelFormat": "MLProgram",
            "MLComputeUnits": "CPUAndGPU",
            "ModelCacheDirectory": str(coreml_cache),
        }
        providers.insert(0, ("CoreMLExecutionProvider", coreml_options))
        if not mixed:
            # onnxruntime only accepts this option without the CPU in the list.
            providers.pop()
            options.add_session_config_entry("session.disable_cpu_ep_fallback", "1")
    else:
        # Needs 2 GB more for the cutout model, without being faster.
        options.enable_mem_pattern = False
    # Without this, a CoreML error would only be printed and the slower CPU used instead.
    return onnxruntime.InferenceSession(model, options, providers=providers, enable_fallback=0)
