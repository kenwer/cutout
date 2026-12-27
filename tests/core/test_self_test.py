import sys
from pathlib import Path

import pytest

from cutout import app
from cutout.core import self_test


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
    assert len(problems) == 2
    assert problems[0].startswith(f"libvips: loaded from {system_copy}")
    assert problems[1] == "libheif: not loaded"
