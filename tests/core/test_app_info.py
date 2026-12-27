from cutout.core.app_info import window_title


def test_window_title_includes_version() -> None:
    assert window_title("Cutout", "1.2.0") == "Cutout 1.2.0"


def test_window_title_without_version() -> None:
    assert window_title("Cutout", "") == "Cutout"
