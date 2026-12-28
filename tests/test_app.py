import pytest

from cutout.app import control_style


@pytest.mark.parametrize(
    ("platform", "style"),
    [("darwin", "macOS"), ("win32", "FluentWinUI3"), ("linux", "Fusion")],
)
def test_controls_look_native(platform: str, style: str) -> None:
    assert control_style(platform) == style
