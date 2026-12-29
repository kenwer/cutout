import errno
import os
import sys
from pathlib import Path

import pytest

from cutout.core.long_paths import error_reason, long_path, real_path, with_prefix, without_prefix


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        (r"C:\photos\a.jpg", r"\\?\C:\photos\a.jpg"),
        ("C:/photos/./b/../a.jpg", r"\\?\C:\photos\a.jpg"),
        ("C:\\", "\\\\?\\C:\\"),
        (r"\\server\share\photos\a.jpg", r"\\?\UNC\server\share\photos\a.jpg"),
        ("//server/share/a.jpg", r"\\?\UNC\server\share\a.jpg"),
        (r"\\?\C:\photos\a.jpg", r"\\?\C:\photos\a.jpg"),
        (r"\\?\UNC\server\share\a.jpg", r"\\?\UNC\server\share\a.jpg"),
        (r"\\.\C:\a.jpg", r"\\.\C:\a.jpg"),
    ],
)
def test_the_prefix_is_added_once(path: str, expected: str) -> None:
    assert with_prefix(path) == expected


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        (r"\\?\C:\photos\a.jpg", r"C:\photos\a.jpg"),
        (r"\\?\UNC\server\share\a.jpg", r"\\server\share\a.jpg"),
        (r"\\?\unc\server\share\a.jpg", r"\\server\share\a.jpg"),
        (r"C:\photos\a.jpg", r"C:\photos\a.jpg"),
        (r"\\server\share\a.jpg", r"\\server\share\a.jpg"),
        # Has no other form
        (r"\\?\Volume{1}\a.jpg", r"\\?\Volume{1}\a.jpg"),
    ],
)
def test_the_prefix_is_removed(path: str, expected: str) -> None:
    assert without_prefix(path) == expected


@pytest.mark.skipif(sys.platform == "win32", reason="Windows needs another form")
def test_other_systems_use_the_path_as_it_is() -> None:
    path = Path("photos/../a~1.jpg")
    assert long_path(path) is path
    assert real_path(path) is path


@pytest.mark.parametrize(
    ("code", "name", "too_long"),
    [
        (errno.EINVAL, "a" * 256, True),
        # Windows counts UTF-16 units, of which this character has two.
        (errno.EINVAL, "\N{FISH}" * 128, True),
        (errno.EINVAL, "a" * 255, False),
        (errno.EINVAL, "\N{FISH}" * 127, False),
        (errno.EACCES, "a" * 256, False),
    ],
)
def test_reason_for_a_name_that_is_too_long(code: int, name: str, too_long: bool) -> None:
    for path in (rf"\\?\C:\photos\{name}", rf"\\?\C:\{name}\a.jpg"):
        error = OSError(code, os.strerror(code), path)
        expected = "The file name is too long" if too_long else os.strerror(code)
        assert error_reason(error, "Unknown") == expected


def test_reason_without_a_path_or_a_text() -> None:
    assert error_reason(OSError(errno.EINVAL, "Invalid"), "Unknown") == "Invalid"
    assert error_reason(OSError(), "Unknown") == "Unknown"
