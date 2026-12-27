import re
import sys
from pathlib import Path

import numpy as np
import pytest
import pyvips
from fake_engine import FakeEngine

from cutout import app
from cutout.core import measure
from cutout.core.onnx_session import Processor, default_processor

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="memory is only read on macOS")


@pytest.fixture
def photo(tmp_path: Path) -> Path:
    path = tmp_path / "photo.png"
    pyvips.Image.black(40, 20, bands=3).draw_rect([255] * 3, 10, 0, 10, 20, fill=True).pngsave(path)
    return path


def test_footprint_grows_with_the_memory_in_use() -> None:
    before, _ = measure.memory_footprint()
    block = np.ones(50_000_000, np.uint8)
    during, peak = measure.memory_footprint()
    assert during - before > 0.9 * block.nbytes
    assert peak >= during


@pytest.mark.parametrize(
    ("options", "processor"),
    [
        ([], default_processor()),
        (["--cpu"], Processor.CPU),
        (["--gpu"], Processor.COREML_GPU),
    ],
)
def test_option_prints_time_and_memory(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    photo: Path,
    options: list[str],
    processor: Processor,
) -> None:
    used: list[Processor] = []
    monkeypatch.setattr(measure, "load_birefnet", lambda value: used.append(value) or FakeEngine())
    monkeypatch.setattr(sys, "argv", ["cutout", "--measure", str(photo), *options])
    assert app.main() == 0
    assert used == [processor]
    output = capsys.readouterr().out
    assert re.search(r"^Second mask: \d+\.\d\d s, then \d+\.\d\d GB in use$", output, re.M)
    assert re.search(r"^Peak memory: \d+\.\d\d GB$", output, re.M)
    assert "Photo: 40 x 20 pixels, object covers 25.00%" in output


def test_unreadable_photo_is_reported(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert measure.run(tmp_path / "missing.jpg", Processor.CPU) == 1
    assert capsys.readouterr().out == "No such file or directory\n"
