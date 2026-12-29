r"""Access files whose path has more than 260 characters on Windows.

By default, Windows only accepts such paths with the prefix \\?\. Everything else in the app has
paths without it, so that it is neither shown nor compared. Only the calls that access a file add
it, with long_path.
"""

import errno
import ntpath
import sys
from pathlib import Path

_PREFIX = "\\\\?\\"
_NETWORK_PREFIX = "\\\\?\\UNC\\"
_DEVICE_PREFIX = "\\\\.\\"
# In UTF-16 units, on all file systems of Windows
_MAX_NAME_LENGTH = 255

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    # The longest path that Windows knows
    _MAX_PATH_LENGTH = 32768

    _get_long_path_name = ctypes.WinDLL("kernel32").GetLongPathNameW
    _get_long_path_name.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    _get_long_path_name.restype = wintypes.DWORD

    def long_path(path: Path) -> Path:
        """Return the form of a path that a file is accessed with. Do not show or compare it."""
        return Path(with_prefix(str(path)))

    def real_path(path: Path) -> Path:
        """Return the path of a file or folder that the user has chosen, with its real names.

        Windows itself gives out short names like HOLOCE~1.HIF if a path is too long. Links and
        drive letters stay as they are.
        """
        text = str(path)
        # Looking up each folder can be slow on a network drive.
        if "~" in text:
            buffer = ctypes.create_unicode_buffer(_MAX_PATH_LENGTH)
            if _get_long_path_name(with_prefix(text), buffer, len(buffer)):
                text = buffer.value
        return Path(without_prefix(text))

else:

    def long_path(path: Path) -> Path:
        """Return the path unchanged, because only Windows needs another form."""
        return path

    def real_path(path: Path) -> Path:
        """Return the path unchanged, because only Windows has short names."""
        return path


def with_prefix(path: str) -> str:
    """Return a Windows path in the form that can be long."""
    # With the prefix, Windows takes the path literally, so it must be complete and normalized.
    path = ntpath.abspath(path)
    if path.startswith((_PREFIX, _DEVICE_PREFIX)):
        return path
    if path.startswith("\\\\"):
        return _NETWORK_PREFIX + path[2:]
    return _PREFIX + path


def without_prefix(path: str) -> str:
    """Return a Windows path in the form that people know."""
    if path.upper().startswith(_NETWORK_PREFIX):
        return "\\\\" + path[len(_NETWORK_PREFIX) :]
    # A drive without a letter has no other form.
    if path.startswith(_PREFIX) and path[len(_PREFIX) + 1 :].startswith(":"):
        return path[len(_PREFIX) :]
    return path


def error_reason(error: OSError, fallback: str) -> str:
    """Return why a photo or a PNG could not be accessed, for the user."""
    # Windows has no error of its own for this. It reports an invalid argument, which has other
    # causes too.
    if error.errno == errno.EINVAL and _has_too_long_name(error.filename):
        return "The file name is too long"
    return error.strerror or fallback


def _has_too_long_name(path: object) -> bool:
    names = ntpath.normpath(path).split("\\") if isinstance(path, str) else []
    return any(
        len(name.encode("utf-16-le", "surrogatepass")) // 2 > _MAX_NAME_LENGTH for name in names
    )
