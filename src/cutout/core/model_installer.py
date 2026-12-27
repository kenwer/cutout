"""Get the file of the cutout model, from the internet or from a file that the user has.

The installer starts no threads itself, like the Exporter. Its owner runs the job of start on
another thread and passes the result to finish.
"""

import hashlib
import logging
import math
import os
import shutil
import sys
from collections.abc import Callable, Generator, Iterator
from contextlib import closing, suppress
from dataclasses import dataclass, field
from enum import Enum, auto
from pathlib import Path
from queue import Empty, Full, Queue
from threading import Event, Thread
from typing import BinaryIO

from cutout.core.model_download import download
from cutout.core.model_file import MODEL_NAME, ModelError, ModelVersion, check_model

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

logger = logging.getLogger(__name__)

# Small enough to show progress on a slow connection
CHUNK_SIZE = 1 << 17
_CHUNKS_AHEAD = 16
_POLL_SECONDS = 0.1
# The unfinished file. It is in the same folder, so that renaming it cannot leave half a file.
PART_NAME = f".{MODEL_NAME}.part"
# Locked while a copy of the app writes the unfinished file. It is never deleted, because another
# copy could be about to lock it.
_LOCK_NAME = f".{MODEL_NAME}.lock"


class InstallPhase(Enum):
    """What the installer is doing."""

    IDLE = auto()
    DOWNLOADING = auto()
    COPYING = auto()
    # Waits for the job to stop
    CANCELING = auto()


class InstallCanceled:
    """The job was canceled and has left no file."""


class _CanceledError(Exception):
    pass


@dataclass
class Progress:
    """How many bytes have arrived. Written by the job and read by the owner of the installer."""

    done: int = 0


@dataclass(frozen=True, eq=False)
class InstallJob:
    """Work for another thread. Only run may be called there."""

    model: ModelVersion
    folder: Path
    # A file to copy, or None to download the model
    file: Path | None
    # How much space is needed in addition to the model. Finding out can take some time.
    extra_space: Callable[[], int]
    progress: Progress = field(default_factory=Progress)
    canceled: Event = field(default_factory=Event)

    def run(self) -> Path | InstallCanceled | ModelError:
        """Return the path of the checked model. Errors are returned and never raised."""
        try:
            return self._install()
        except _CanceledError:
            return InstallCanceled()
        except ModelError as error:
            return error
        except OSError as error:
            return ModelError(f"The model cannot be saved: {error.strerror or error}")
        except Exception:
            logger.exception("Could not install the cutout model")
            return ModelError("An unexpected error occurred")

    def _install(self) -> Path:
        target = self.folder / MODEL_NAME
        part = self.folder / PART_NAME
        self.folder.mkdir(parents=True, exist_ok=True)
        with (self.folder / _LOCK_NAME).open("ab") as lock:
            if not _try_lock(lock):
                raise ModelError("Another window of Cutout is already getting the model")
            part.unlink(missing_ok=True)
            # Another window may have finished it in the meantime.
            if _is_intact(target, self.model):
                return target
            self._check_space()
            try:
                self._write(part)
                # Replaces a link, but not the file that it points to.
                part.replace(target)
            finally:
                # If this fails too, the first error is the interesting one.
                with suppress(OSError):
                    part.unlink(missing_ok=True)
        return target

    def _check_space(self) -> None:
        needed = self.model.size + self.extra_space()
        free = shutil.disk_usage(self.folder).free
        if free < needed:
            # Rounded in different directions, so that the numbers are never equal
            raise ModelError(
                f"There is not enough space on the disk: {math.ceil(needed / 1e8) / 10} GB are "
                f"needed, and {math.floor(free / 1e8) / 10} GB are free"
            )

    def _write(self, part: Path) -> None:
        """Write the unfinished file and check it."""
        digest = hashlib.sha256()
        # Mode x never follows a link.
        with (
            closing(_read_ahead(self._read_source(), self.canceled)) as chunks,
            part.open("xb") as file,
        ):
            for chunk in chunks:
                self.progress.done += len(chunk)
                if self.progress.done > self.model.size:
                    break
                # Both release the GIL.
                digest.update(chunk)
                file.write(chunk)
            if self.progress.done < self.model.size:
                raise ModelError(
                    "The file is incomplete" if self.file else "The connection was interrupted"
                )
            if self.progress.done > self.model.size or digest.hexdigest() != self.model.sha256:
                raise ModelError("The file is damaged or not the right version of the model")
            file.flush()
            # Some drives report only now that they are full.
            os.fsync(file.fileno())
        if self.canceled.is_set():
            raise _CanceledError

    def _read_source(self) -> Iterator[bytes]:
        if self.file is None:
            return download(self.model, CHUNK_SIZE)
        return _read_file(self.file, self.model.size)


class ModelInstaller:
    """Gets the model after the user has accepted its license. One job runs at a time."""

    def __init__(
        self, model: ModelVersion, folder: Path, extra_space: Callable[[], int] = lambda: 0
    ) -> None:
        self.phase = InstallPhase.IDLE
        self.license_accepted = False
        # Why the last job failed, or empty
        self.problem = ""
        # Whether the user stopped the last job
        self.canceled = False
        self._model = model
        self._folder = folder
        self._extra_space = extra_space
        self._job: InstallJob | None = None

    @property
    def active(self) -> bool:
        """Return whether a job is running."""
        return self.phase is not InstallPhase.IDLE

    @property
    def size(self) -> int:
        """Return the size of the model in bytes."""
        return self._model.size

    @property
    def done(self) -> int:
        """Return how many bytes have arrived."""
        return self._job.progress.done if self._job else 0

    def accept_license(self) -> None:
        """Remember that the user agrees, until the app ends."""
        self.license_accepted = True

    def start(self, file: Path | None = None) -> InstallJob | None:
        """Return a job that copies a file, or downloads the model without one.

        Returns None if the license is not accepted or a job is running.
        """
        if self.active or not self.license_accepted:
            return None
        self.phase = InstallPhase.COPYING if file else InstallPhase.DOWNLOADING
        self.problem = ""
        self.canceled = False
        self._job = InstallJob(self._model, self._folder, file, self._extra_space)
        return self._job

    def cancel(self) -> None:
        """Stop the job. It ends soon, also if the server does not respond."""
        if self._job:
            self._job.canceled.set()
            self.phase = InstallPhase.CANCELING

    def finish(self, result: Path | InstallCanceled | ModelError) -> bool:
        """Take the result of the job, and return whether the model is there."""
        self.phase = InstallPhase.IDLE
        self._job = None
        self.canceled = isinstance(result, InstallCanceled)
        self.problem = str(result) if isinstance(result, ModelError) else ""
        return isinstance(result, Path)


def remove_unfinished(folder: Path) -> None:
    """Delete what a crash has left, but not what another window is writing."""
    part = folder / PART_NAME
    with suppress(OSError):
        if part.exists(follow_symlinks=False):
            with (folder / _LOCK_NAME).open("ab") as lock:
                if _try_lock(lock):
                    part.unlink(missing_ok=True)


def _is_intact(path: Path, model: ModelVersion) -> bool:
    try:
        if path.stat().st_size != model.size:
            return False
        check_model(path, model.sha256)
    except OSError, ModelError:
        return False
    return True


def _try_lock(file: BinaryIO) -> bool:
    """Lock a file until it is closed or the app ends, unless someone else has locked it."""
    try:
        if sys.platform == "win32":
            file.seek(0)
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError, PermissionError:
        return False
    return True


def _read_file(path: Path, size: int) -> Iterator[bytes]:
    """Yield the content of a file, unless its size shows that it is not the model."""
    try:
        if path.stat().st_size != size:
            raise ModelError("The file is not the cutout model, or another version of it")
        with path.open("rb") as file:
            while chunk := file.read(CHUNK_SIZE):
                yield chunk
    except OSError as error:
        raise ModelError(f"The file cannot be read: {error.strerror or error}") from error


def _read_ahead(source: Iterator[bytes], canceled: Event) -> Generator[bytes]:
    """Yield the chunks of a source, which is read on a thread of its own.

    A server or a network drive can hang in a call that cannot be interrupted. The caller then
    still ends at once, and the thread ends with its call or with the app.
    """
    chunks: Queue[bytes | ModelError | None] = Queue(_CHUNKS_AHEAD)
    abandoned = Event()

    def put(item: bytes | ModelError | None) -> None:
        while not abandoned.is_set():
            with suppress(Full):
                chunks.put(item, timeout=_POLL_SECONDS)
                return

    def read() -> None:
        try:
            for chunk in source:
                put(chunk)
                if abandoned.is_set():
                    return
            put(None)
        except ModelError as error:
            put(error)
        except Exception:
            logger.exception("Could not read the cutout model")
            put(ModelError("An unexpected error occurred"))

    Thread(target=read, name="model reader", daemon=True).start()
    try:
        while not canceled.is_set():
            try:
                item = chunks.get(timeout=_POLL_SECONDS)
            except Empty:
                continue
            if item is None:
                return
            if isinstance(item, ModelError):
                raise item
            yield item
        raise _CanceledError
    finally:
        abandoned.set()
