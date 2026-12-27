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
    # A test or script that imports it first would send usage data, too.
    root = Path(__file__).parents[2]
    files = [path for folder in ("src", "tests", "tools") for path in (root / folder).rglob("*.py")]
    files.remove(Path(__file__))
    users = [path.name for path in files if "import onnxruntime" in path.read_text()]
    assert users == ["onnx_session.py"]


@pytest.mark.parametrize(
    ("platform", "gigabytes", "processor"),
    [
        ("darwin", 16, Processor.CPU),
        ("darwin", 24, Processor.CPU),
        ("darwin", 32, Processor.COREML_GPU),
        ("win32", 64, Processor.CPU),
    ],
)
def test_default_processor(
    monkeypatch: pytest.MonkeyPatch, platform: str, gigabytes: int, processor: Processor
) -> None:
    values = {"SC_PAGE_SIZE": 16384, "SC_PHYS_PAGES": gigabytes * 2**30 // 16384}
    monkeypatch.setattr("sys.platform", platform)
    monkeypatch.setattr("os.sysconf", values.__getitem__, raising=False)
    assert default_processor() is processor


@pytest.mark.parametrize("processor", Processor)
def test_unloadable_model_raises(tmp_path: Path, processor: Processor) -> None:
    (tmp_path / "model.onnx").write_bytes(b"not a model")
    with pytest.raises(Exception, match=r"model\.onnx|CoreMLExecutionProvider"):
        load_session(tmp_path / "model.onnx", processor, tmp_path / "cache")
