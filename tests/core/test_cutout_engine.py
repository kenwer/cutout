from collections.abc import Callable

import pytest
from fake_engine import FakeEngine

from cutout.core.cutout_engine import CutoutEngine, EngineProblem, try_load
from cutout.core.model_file import ModelDamagedError, ModelError, ModelMissingError

SIZE = (4, 3)


def test_fake_engine_returns_a_mask_in_the_size_of_the_photo() -> None:
    engine: CutoutEngine = FakeEngine()
    background, spot = bytes([9, 9, 9, 255]), bytes([200, 9, 9, 255])
    mask = engine.find_object(background * 5 + spot + background * 6, SIZE)
    assert mask == bytes(10) + b"\xff\xff" + bytes(12)


def test_fake_engine_finds_nothing_on_a_plain_photo() -> None:
    assert FakeEngine().find_object(bytes([9, 9, 9, 255]) * 12, SIZE) is None


def test_a_loaded_engine_is_returned() -> None:
    assert isinstance(try_load(FakeEngine), FakeEngine)


def failing(error: Exception) -> Callable[[], CutoutEngine]:
    def load() -> CutoutEngine:
        raise error

    return load


@pytest.mark.parametrize(
    ("error", "problem"),
    [
        (
            ModelMissingError("It is missing"),
            EngineProblem("It is missing", missing=True, needs_file=True),
        ),
        (ModelDamagedError("It is damaged"), EngineProblem("It is damaged", needs_file=True)),
        (ModelError("Permission denied"), EngineProblem("Permission denied")),
        (
            RuntimeError("Compiling failed\nmore details"),
            EngineProblem("The cutout model could not be loaded: Compiling failed"),
        ),
        (MemoryError(), EngineProblem("The cutout model could not be loaded: MemoryError")),
    ],
)
def test_every_error_while_loading_has_a_reason(error: Exception, problem: EngineProblem) -> None:
    assert try_load(failing(error)) == problem
