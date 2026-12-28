"""Find the file with the weights of the cutout model and check that it is intact."""

import hashlib
import os
import sys
from dataclasses import dataclass
from pathlib import Path

MODEL_NAME = "BiRefNet-V2-DIS5K.onnx"
MODEL_PAGE = "https://huggingface.co/ZhengPeng7/BiRefNet-V2-DIS5K"


@dataclass(frozen=True)
class ModelVersion:
    """One exact version of the model file, and where it can be downloaded."""

    url: str
    size: int
    sha256: str


# See ADR 0002
MODEL = ModelVersion(
    f"{MODEL_PAGE}/resolve/aac41a2f9b42a1a43b6b386f938c8dfbad41e91f/onnx/model.onnx",
    1_251_744_247,
    "7d0e39e5daf93491f0266424908e6abd9ae1871bca5780459d347e2bea69576a",
)


class ModelError(Exception):
    """The cutout model cannot be used. The message is a reason for the user."""


class ModelMissingError(ModelError):
    """There is no model file yet."""


class ModelDamagedError(ModelError):
    """The model file has the wrong content."""


def data_dir() -> Path:
    """Return the folder for files that the app needs to keep. It may not exist yet."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Cutout"
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA")
        return (Path(base) if base else Path.home() / "AppData" / "Local") / "Cutout"
    base = os.environ.get("XDG_DATA_HOME")
    return (Path(base) if base else Path.home() / ".local" / "share") / "cutout"


def find_model(folder: Path | None = None) -> Path:
    """Return the path of the checked model file, by default from the folder for app data.

    Raises ModelMissingError, ModelDamagedError, or ModelError if the file cannot be read.
    """
    path = (folder or data_dir()) / MODEL_NAME
    check_model(path)
    return path


def check_model(path: Path, sha256: str = MODEL.sha256) -> None:
    """Raise a ModelError if a file is not the model."""
    try:
        with path.open("rb") as file:
            digest = hashlib.file_digest(file, "sha256").hexdigest()
    except FileNotFoundError as error:
        raise ModelMissingError("The cutout model is missing") from error
    except OSError as error:
        reason = error.strerror or type(error).__name__
        raise ModelError(f"The cutout model cannot be read: {reason}") from error
    if digest != sha256:
        raise ModelDamagedError("The file of the cutout model is damaged or another version")
