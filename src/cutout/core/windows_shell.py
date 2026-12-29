"""What the Explorer can only do through its own functions when a path is long.

Windows calls the address of a file in the Explorer an ID list. It has no limit for its length.
"""

import sys
from collections.abc import Iterator
from pathlib import Path


def split_id_lists(data: bytes) -> Iterator[bytes]:
    """Yield the ID list of each file in the "Shell IDList Array" of a drop.

    The data has the number of files, the position of their folder and the position of each file.
    Raises ValueError if it is damaged, because Windows would read beyond its end.
    """
    numbers = memoryview(data[: len(data) // 4 * 4]).cast("I")
    if not numbers or len(numbers) < numbers[0] + 2:
        raise ValueError("The list of the files is cut off")
    folder, *files = (_items(data, start) for start in numbers[1 : numbers[0] + 2])
    for file in files:
        yield folder + file + bytes(2)


def _items(data: bytes, start: int) -> bytes:
    """Return the items from a position up to the empty one that ends them."""
    end = start
    while size := int.from_bytes(data[end : end + 2], "little"):
        end += size
    if end + 2 > len(data):
        raise ValueError("An address is cut off")
    return data[start:end]


if sys.platform == "win32":
    import ctypes
    from ctypes import POINTER, byref, c_void_p, wintypes

    _FILE_SYSTEM_PATH = 0x80058000
    _APARTMENT_THREADED = 2

    _shell = ctypes.WinDLL("shell32")
    _ole = ctypes.WinDLL("ole32")
    # Each returns 0 or a positive number if it has worked.
    _parse_name = _shell.SHParseDisplayName
    _parse_name.argtypes = [wintypes.LPCWSTR, c_void_p, POINTER(c_void_p), wintypes.ULONG, c_void_p]
    _parse_name.restype = ctypes.c_long
    _open_and_select = _shell.SHOpenFolderAndSelectItems
    _open_and_select.argtypes = [c_void_p, wintypes.UINT, c_void_p, wintypes.DWORD]
    _open_and_select.restype = ctypes.c_long
    _get_name = _shell.SHGetNameFromIDList
    _get_name.argtypes = [ctypes.c_char_p, wintypes.DWORD, POINTER(c_void_p)]
    _get_name.restype = ctypes.c_long
    _initialize = _ole.CoInitializeEx
    _initialize.argtypes = [c_void_p, wintypes.DWORD]
    _initialize.restype = ctypes.c_long
    _uninitialize = _ole.CoUninitialize
    _uninitialize.argtypes = []
    _uninitialize.restype = None
    _free = _ole.CoTaskMemFree
    _free.argtypes = [c_void_p]
    _free.restype = None

    def dropped_paths(data: bytes) -> list[Path | None]:
        """Return the path of each file in the "Shell IDList Array" of a drop.

        It is None for something that is not a file, and the list is empty for damaged data.
        """
        try:
            return [_path(id_list) for id_list in split_id_lists(data)]
        except ValueError:
            return []

    def _path(id_list: bytes) -> Path | None:
        name = c_void_p()
        if _get_name(id_list, _FILE_SYSTEM_PATH, byref(name)) < 0 or not name.value:
            return None
        try:
            return Path(ctypes.wstring_at(name.value))
        finally:
            _free(name)

    def select_file(path: Path) -> bool:
        """Select a file in the Explorer, and return whether it worked."""
        initialized = _initialize(None, _APARTMENT_THREADED) >= 0
        id_list = c_void_p()
        try:
            if _parse_name(str(path), None, byref(id_list), 0, None) < 0:
                return False
            # Without a list of files, it selects the item itself in its folder.
            return _open_and_select(id_list, 0, None, 0) >= 0
        finally:
            _free(id_list)
            if initialized:
                _uninitialize()

else:

    def dropped_paths(data: bytes) -> list[Path | None]:
        """Return nothing, because only the Explorer gives such data."""
        return []

    def select_file(path: Path) -> bool:
        """Return False, because there is no Explorer."""
        return False
