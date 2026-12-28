import sys
from array import array
from pathlib import Path

import numpy as np
import pytest
import pyvips

from cutout.core import birefnet
from cutout.core.birefnet import MODEL_SIZE, BiRefNet, load_birefnet, mask_from_opacity, model_input
from cutout.core.cutout_engine import CutoutEngine
from cutout.core.model_file import MODEL_NAME, data_dir
from cutout.core.onnx_session import Processor

SIZE = (300, 200)
BEETLE = (60, 50, 240, 150)

PROCESSORS = list(Processor) if sys.platform == "darwin" else [Processor.CPU]


class FakeSession:
    """Finds the pixels with little green, like a model that is never quite certain."""

    def run(self, _: list[str], inputs: dict[str, np.ndarray]) -> list[np.ndarray]:
        dark = inputs["input_image"][:, 1:2] < -1
        return [np.where(dark, 10, -10).astype(np.float32)]


@pytest.fixture
def engine(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> CutoutEngine:
    monkeypatch.setattr(birefnet, "load_session", lambda *_: FakeSession())
    return BiRefNet(tmp_path / "model.onnx", Processor.CPU, tmp_path)


def photo(*, with_beetle: bool) -> bytes:
    """Draw a dark red oval with legs on a light plate."""
    image = pyvips.Image.black(*SIZE).new_from_image([225, 226, 224, 255])
    if with_beetle:
        left, top, right, bottom = BEETLE
        x, y = (left + right) // 2, (top + bottom) // 2
        grid = pyvips.Image.xyz(*SIZE)
        across = (grid[0] - x) / ((right - left) / 2)
        down = (grid[1] - y) / ((bottom - top) / 2)
        image = (across**2 + down**2 < 1).ifthenelse([150, 20, 25, 255], image)
        for leg in (90, 150, 210):
            image = image.draw_line([60, 10, 10, 255], leg, 30, leg, 170)
    return bytes(image.cast("uchar").write_to_memory())


def assert_shows_beetle(mask: bytes | None) -> None:
    assert mask is not None
    values = np.frombuffer(mask, np.uint16).reshape(SIZE[1], SIZE[0])
    assert (values[80:120, 100:200] > 60000).all()
    assert (values[:20] == 0).all()
    assert (values[:, :40] == 0).all()


def test_mask_has_the_size_and_position_of_the_photo(engine: CutoutEngine) -> None:
    assert_shows_beetle(engine.find_object(photo(with_beetle=True), SIZE))


def test_plain_photo_shows_no_object(engine: CutoutEngine) -> None:
    assert engine.find_object(photo(with_beetle=False), SIZE) is None


def test_model_input_is_normalized() -> None:
    count = MODEL_SIZE[0] * MODEL_SIZE[1]
    result = model_input(bytes([255, 0, 0, 255]) * count)
    assert result.shape == (1, 3, *MODEL_SIZE)
    assert result.dtype == np.float32
    assert result[0, :, 5, 7] == pytest.approx([2.2489, -2.0357, -1.8044], abs=0.001)


def test_model_input_hides_the_color_of_transparent_pixels() -> None:
    assert not model_input(bytes([255, 0, 0, 0]) * MODEL_SIZE[0] * MODEL_SIZE[1]).any()


def test_mask_drops_invisible_traces() -> None:
    opacity = np.array([0, 0.0001, 0.0038, 0.004, 0.5, 1], np.float32)
    assert list(array("H", mask_from_opacity(opacity))) == [0, 0, 0, 262, 32768, 65535]


@pytest.mark.real_model
@pytest.mark.skipif(not (data_dir() / MODEL_NAME).exists(), reason="needs the cutout model")
@pytest.mark.parametrize("processor", PROCESSORS)
def test_real_model(processor: Processor) -> None:
    engine = load_birefnet(processor)
    assert_shows_beetle(engine.find_object(photo(with_beetle=True), SIZE))
    assert engine.find_object(photo(with_beetle=False), SIZE) is None


def test_old_and_cut_off_caches_are_deleted_before_loading(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(birefnet, "find_model", lambda _: tmp_path / "model.onnx")
    monkeypatch.setattr(birefnet, "_converted", lambda *_: b"")
    old = birefnet._coreml_cache().with_name("old")
    old.mkdir(parents=True)
    (old / "complete").touch()
    (tmp_path / "other").touch()
    existing: list[set[str]] = []
    end_early = True

    def convert(_: bytes, __: Processor, cache: Path) -> FakeSession:
        existing.append({path.name for path in cache.glob("*")})
        cache.mkdir(parents=True, exist_ok=True)
        (cache / "converted").touch()
        if end_early:
            raise KeyboardInterrupt
        return FakeSession()

    monkeypatch.setattr(birefnet, "load_session", convert)
    with pytest.raises(KeyboardInterrupt):
        load_birefnet(Processor.COREML_GPU)
    end_early = False
    load_birefnet(Processor.COREML_GPU)
    load_birefnet(Processor.COREML_GPU)

    assert existing == [set(), set(), {"converted", "complete"}]
    assert not old.exists()
    assert (tmp_path / "other").exists()


def test_only_the_first_loading_with_coreml_needs_disk_space(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(birefnet, "default_processor", lambda: Processor.CPU)
    assert birefnet.space_to_load() == 0
    monkeypatch.setattr(birefnet, "default_processor", lambda: Processor.COREML_GPU)
    assert birefnet.space_to_load() > 3_600_000_000
    cache = birefnet._coreml_cache()
    cache.mkdir(parents=True)
    (cache / "complete").touch()
    assert birefnet.space_to_load() == 0
