import sys
from pathlib import Path

import pytest

from cutout import app
from cutout.core import onnx_session, self_test
from cutout.core.onnx_session import Processor, default_processor


def test_self_test_passes_from_source(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["cutout", "--self-test"])
    assert app.main() == 0
    assert capsys.readouterr().out == "Self-test passed\n"


def test_wrong_pixels_are_reported(tmp_path: Path) -> None:
    problems = self_test.check_sample("photo-10bit.heif", 16, tmp_path)
    assert problems[0] == "photo-10bit.heif: read with wrong pixels"


def test_system_library_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    system_copy = Path("/opt/homebrew/lib/libvips.42.dylib")
    monkeypatch.setattr(self_test, "loaded_libraries", lambda: [system_copy])
    problems = self_test.check_libraries()
    assert len(problems) == 3
    assert problems[0].startswith(f"libvips: loaded from {system_copy}")
    assert problems[1] == "libheif: not loaded"
    assert problems[2] == "onnxruntime_pybind11_state: not loaded"


@pytest.mark.parametrize("processor", dict.fromkeys([Processor.CPU, default_processor()]))
def test_wrong_model_output_is_reported(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, processor: Processor
) -> None:
    monkeypatch.setattr(self_test, "MODEL_WEIGHTS", -self_test.MODEL_WEIGHTS)
    problems = self_test.check_model(processor, tmp_path)
    assert problems == [f"model.onnx: wrong output on {processor.value}"]


@pytest.mark.skipif(sys.platform != "darwin", reason="needs CoreML")
def test_model_that_coreml_leaves_to_the_cpu_is_reported(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Not imported directly, because only onnx_session switches off the telemetry before.
    datasets = Path(onnx_session.onnxruntime.__file__).parent / "datasets"
    monkeypatch.setattr(self_test, "DATA_DIR", datasets)
    monkeypatch.setattr(self_test, "MODEL_NAME", "logreg_iris.onnx")
    problems = self_test.check_model(Processor.COREML_GPU, tmp_path)
    assert len(problems) == 1
    assert "fallback to CPU EP has been explicitly disabled" in problems[0]
