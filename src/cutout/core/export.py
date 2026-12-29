"""Choose the file names of the exported cutouts and write them without damaging other files."""

import os
import unicodedata
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import suppress
from dataclasses import dataclass, replace
from itertools import count
from pathlib import Path
from secrets import token_hex

from cutout.core.image_files import CutoutError
from cutout.core.long_paths import error_reason, long_path

# Small enough to react quickly to canceling, also on a slow network drive
_CHUNK_SIZE = 1 << 20


class ExportCanceledError(Exception):
    """The export was canceled before the file was complete."""


class OpenPhotos:
    """The files that an export must not replace.

    It recognizes a file through a symbolic link, a hard link and another spelling of its path.
    """

    def __init__(self, paths: Iterable[Path]) -> None:
        self._ids: set[tuple[int, int]] = set()
        self._paths: set[str] = set()
        for path in paths:
            self.add(path)

    def add(self, path: Path) -> None:
        """Protect one more photo, for example one that is opened during an export."""
        # The path is also needed, because many programs save a photo as a new file.
        self._paths.add(_path_key(path))
        if file_id := _file_id(path):
            self._ids.add(file_id)

    def __contains__(self, path: Path) -> bool:
        return _file_id(path) in self._ids or _path_key(path) in self._paths


@dataclass(frozen=True)
class ExportTarget:
    """The planned file for the cutout of one photo."""

    photo: Path
    folder: Path
    number: int = 1
    # The file existed when the export was planned, and may be replaced.
    replaces: bool = False

    @property
    def path(self) -> Path:
        """The first name has no number, the following ones start with 2."""
        suffix = "" if self.number == 1 else f"_{self.number}"
        return self.folder / f"{self.photo.stem}_cutout{suffix}.png"

    def alternatives(self) -> Iterator[ExportTarget]:
        """Yield this target and then the ones with higher numbers, which replace nothing."""
        yield self
        for number in count(self.number + 1):
            yield replace(self, number=number, replaces=False)


def plan_export(
    photos: Sequence[Path], folder: Path, open_photos: OpenPhotos, *, replace_existing: bool
) -> list[ExportTarget]:
    """Choose a different file name for each photo, in the same order.

    Nothing is written. To find out whether to ask the user, plan with replace_existing and look
    for targets with replaces. Use this plan to replace exactly those files, or make another one
    without replace_existing to keep them and give the new files a number.
    """
    taken: set[str] = set()
    targets: list[ExportTarget] = []
    for photo in photos:
        for target in ExportTarget(photo, folder).alternatives():
            path = target.path
            if _name_key(path.name) in taken or path in open_photos:
                continue
            exists = long_path(path).exists(follow_symlinks=False)
            if exists and not (replace_existing and long_path(path).is_file()):
                continue
            taken.add(_name_key(path.name))
            targets.append(replace(target, replaces=exists))
            break
    return targets


def write_export(
    content: bytes,
    target: ExportTarget,
    open_photos: OpenPhotos,
    canceled: Callable[[], bool] = lambda: False,
) -> Path:
    """Write a PNG from cutout_png to its planned file and return the path.

    The path has another number than planned if a file has appeared there in the meantime. The
    file only gets its name when it is complete. Raises CutoutError with a reason for the user,
    or ExportCanceledError. Both leave the folder as it was.
    """
    temporary = target.folder / f".cutout-{token_hex(8)}.tmp"
    try:
        try:
            _write(temporary, content, canceled)
            return _give_name(temporary, target, open_photos)
        finally:
            # If this fails too, the first error is the interesting one.
            with suppress(OSError):
                long_path(temporary).unlink(missing_ok=True)
    except OSError as error:
        raise CutoutError(error_reason(error, "The file cannot be written")) from error


def _write(path: Path, content: bytes, canceled: Callable[[], bool]) -> None:
    with long_path(path).open("xb") as file:
        for start in range(0, len(content), _CHUNK_SIZE):
            if canceled():
                raise ExportCanceledError
            file.write(content[start : start + _CHUNK_SIZE])
        file.flush()
        # Some drives report only now that they are full.
        os.fsync(file.fileno())
    if canceled():
        raise ExportCanceledError


def _give_name(temporary: Path, target: ExportTarget, open_photos: OpenPhotos) -> Path:
    for candidate in target.alternatives():
        path = candidate.path
        if path in open_photos:
            continue
        if candidate.replaces:
            long_path(temporary).replace(long_path(path))
            return path
        # Renaming replaces an existing file on most systems. Creating an empty file first fails
        # if there is one, and unlike a hard link it works on every file system.
        try:
            long_path(path).open("xb").close()
        except FileExistsError:
            continue
        try:
            long_path(temporary).replace(long_path(path))
        except BaseException:
            long_path(path).unlink(missing_ok=True)
            raise
        return path
    raise AssertionError("There is always another number")


def _name_key(name: str) -> str:
    """Return the same text for all names that some file system takes for the same file."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFD", name).casefold())


def _path_key(path: Path) -> str:
    return _name_key(os.path.realpath(long_path(path)))


def _file_id(path: Path) -> tuple[int, int] | None:
    try:
        status = long_path(path).stat()
    except OSError:
        return None
    return status.st_dev, status.st_ino
