from fake_engine import FakeEngine

from cutout.core.cutout_engine import CutoutEngine

SIZE = (4, 3)


def test_fake_engine_returns_a_mask_in_the_size_of_the_photo() -> None:
    engine: CutoutEngine = FakeEngine()
    background, spot = bytes([9, 9, 9, 255]), bytes([200, 9, 9, 255])
    mask = engine.find_object(background * 5 + spot + background * 6, SIZE)
    assert mask == bytes(10) + b"\xff\xff" + bytes(12)


def test_fake_engine_finds_nothing_on_a_plain_photo() -> None:
    assert FakeEngine().find_object(bytes([9, 9, 9, 255]) * 12, SIZE) is None
