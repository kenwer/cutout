import struct
import sys
from pathlib import Path

import pytest

from cutout.core.windows_shell import dropped_paths, select_file, split_id_lists


def item(content: bytes) -> bytes:
    return struct.pack("<H", len(content) + 2) + content


END = bytes(2)
FOLDER = item(b"disk") + item(b"folder")
FILES = [item(b"a.png"), item(b"b.png")]


def drop_data() -> bytes:
    """Return the data of the Explorer for two files: the positions, the folder and the files."""
    lists = [part + END for part in (FOLDER, *FILES)]
    start = 4 * (len(lists) + 1)
    positions = [start + len(b"".join(lists[:index])) for index in range(len(lists))]
    return struct.pack("<4I", len(FILES), *positions) + b"".join(lists)


def test_each_file_gets_the_items_of_its_folder() -> None:
    assert list(split_id_lists(drop_data())) == [FOLDER + file + END for file in FILES]


def test_damaged_data_is_refused() -> None:
    data = drop_data()
    for length in range(len(data)):
        with pytest.raises(ValueError):
            list(split_id_lists(data[:length]))
        assert dropped_paths(data[:length]) == []


@pytest.mark.skipif(sys.platform != "win32", reason="Only Windows can fail to find the file")
def test_a_file_that_cannot_be_selected(tmp_path: Path) -> None:
    assert not select_file(tmp_path / "missing.png")
