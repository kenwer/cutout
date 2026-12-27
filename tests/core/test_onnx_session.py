import os
import subprocess
import sys
from pathlib import Path

import pytest

from cutout.core.onnx_session import Processor, default_processor, load_session


def test_importing_onnxruntime_starts_no_telemetry(tmp_path: Path) -> None:
    # onnxruntime stores an identifier in the home folder before it sends anything.
    environment = {**os.environ, "HOME": str(tmp_path)}
    environment.pop("ORT_DISABLE_TELEMETRY", None)
    code = "import cutout.core.onnx_session"
    subprocess.run([sys.executable, "-c", code], env=environment, check=True)
    assert list(tmp_path.rglob("*")) == []


def test_only_one_module_imports_onnxruntime() -> None:
    source = Path(__file__).parents[2] / "src"
    users = [path.name for path in source.rglob("*.py") if "import onnxruntime" in path.read_text()]
    assert users == ["onnx_session.py"]


def test_default_processor(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.platform", "darwin")
    assert default_processor() is Processor.COREML_GPU
    monkeypatch.setattr("sys.platform", "win32")
    assert default_processor() is Processor.CPU


@pytest.mark.parametrize("processor", Processor)
def test_unloadable_model_raises(tmp_path: Path, processor: Processor) -> None:
    (tmp_path / "model.onnx").write_bytes(b"not a model")
    with pytest.raises(Exception, match=r"model\.onnx|CoreMLExecutionProvider"):
        load_session(tmp_path / "model.onnx", processor, tmp_path / "cache")
