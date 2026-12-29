"""The open photos, their states and results, and which job runs next.

The session starts no threads. Its owner calls it from one thread only, runs the jobs elsewhere
and hands their results back:

    while job := session.start_next_job():
        run in the background: result = job.run()
        then: session.finish(job.number, result)
"""

import logging
from abc import ABC, abstractmethod
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from enum import Enum, auto
from itertools import chain, count
from pathlib import Path

from cutout.core.compressed_mask import CompressedMask
from cutout.core.cutout_engine import CutoutEngine
from cutout.core.image_files import PhotoError, read_image, srgb_pixels
from cutout.core.long_paths import error_reason, long_path

logger = logging.getLogger(__name__)

# How many photos stay decoded on each side of the current one
KEPT_NEIGHBORS = 1


class PhotoState(Enum):
    """What the user sees as the status of a photo."""

    WAITING = auto()
    LOADING = auto()
    COMPUTING = auto()
    READY = auto()
    FAILED = auto()


@dataclass(frozen=True)
class DecodedPhoto:
    """The pixels of a photo in the format of srgb_pixels, with its (width, height)."""

    pixels: bytes
    size: tuple[int, int]
    # Changes when the file is written again
    file_version: tuple[int, int]


@dataclass(frozen=True)
class Failure:
    """A job had no result. The reason is for the user."""

    reason: str


type JobResult = DecodedPhoto | CompressedMask | Failure


@dataclass(eq=False)
class Photo:
    """One photo of the list. Only the session changes it."""

    index: int
    path: Path
    decoded: DecodedPhoto | None = None
    mask: CompressedMask | None = None
    error: str = ""
    # The photo is tried again. The error stays until there is a new result.
    retrying: bool = False
    # False after an error while reading, as opposed to a photo without an object
    readable: bool = True
    # The content that the mask belongs to
    file_version: tuple[int, int] | None = None
    # The running job whose result is still wanted
    job: Job | None = None

    @property
    def state(self) -> PhotoState:
        """Return the state. It does not say whether the photo is decoded at the moment."""
        return PhotoState.FAILED if self.error else self.progress

    @property
    def progress(self) -> PhotoState:
        """Return the state without the error, for a photo that is tried again."""
        if isinstance(self.job, ComputeJob):
            return PhotoState.COMPUTING
        if self.mask:
            return PhotoState.READY
        return PhotoState.LOADING if self.job else PhotoState.WAITING

    @property
    def needs_result(self) -> bool:
        """Return whether the photo has neither a cutout nor an error, or is tried again."""
        return self.retrying or (not self.error and self.mask is None)

    def set_error(self, error: str) -> None:
        """Set the result of the last try, which is empty if it was successful."""
        self.error = error
        self.retrying = False


@dataclass(frozen=True, eq=False)
class Job(ABC):
    """Work for another thread. Only run may be called there."""

    number: int
    photo: Photo

    @abstractmethod
    def run(self) -> JobResult:
        """Do the work. Errors are returned as a Failure and never raised."""


@dataclass(frozen=True, eq=False)
class LoadJob(Job):
    """Reads and decodes a photo."""

    path: Path

    def run(self) -> JobResult:
        """Return a DecodedPhoto or a Failure."""
        try:
            # Read first, so that a change while the photo is read is noticed at the next load.
            version = file_version(self.path)
            image = read_image(self.path)
            return DecodedPhoto(srgb_pixels(image), (image.width, image.height), version)
        except PhotoError as error:
            return Failure(str(error))
        except OSError as error:
            return Failure(error_reason(error, "The file cannot be opened"))
        except Exception:
            logger.exception("Could not load a photo")
            return Failure("An unexpected error occurred")


@dataclass(frozen=True, eq=False)
class ComputeJob(Job):
    """Finds the object of a decoded photo."""

    decoded: DecodedPhoto
    engine: CutoutEngine

    def run(self) -> JobResult:
        """Return a CompressedMask or a Failure."""
        try:
            mask = self.engine.find_object(self.decoded.pixels, self.decoded.size)
            if mask is None:
                return Failure("No object was found")
            return CompressedMask.compress(mask)
        except Exception:
            logger.exception("Could not compute a cutout")
            return Failure("The cutout could not be computed because of an unexpected error")


class Session:
    """Holds the photos and decides what is computed next.

    At most one photo is loaded and one is computed at a time. The current photo goes first, then
    those nearest to it. Set the engine when the model is available. Until then only the current
    photo, its neighbors and photos that are tried again are loaded.
    """

    def __init__(self, engine: CutoutEngine | None = None) -> None:
        self.engine = engine
        self._photos: list[Photo] = []
        self._current: Photo | None = None
        self._by_path: dict[Path, Photo] = {}
        self._by_file: dict[tuple[int, int], Photo] = {}
        self._numbers = count(1)
        # Also holds jobs whose result is no longer wanted, because they still need memory
        self._running: dict[int, Job] = {}

    @property
    def photos(self) -> Sequence[Photo]:
        """All photos in the order they were added. Their index never changes."""
        return self._photos

    @property
    def current(self) -> Photo | None:
        """The photo that the user looks at, or None if there are no photos."""
        return self._current

    def add(self, paths: Iterable[Path]) -> None:
        """Append photos. The first photo of an empty list becomes the current one.

        A file that is already in the list is not added again, but tried again if it had failed.
        It stays failed until there is a new result.
        """
        for path in paths:
            self._add(path.absolute())
        if self._current is None and self._photos:
            self._current = self._photos[0]

    def select(self, index: int) -> None:
        """Make another photo the current one."""
        self._current = self._photos[index]
        self._drop_decoded()

    def step(self, distance: int) -> None:
        """Make the photo at a distance in the list the current one, at most the first or last."""
        if self._current:
            self.select(min(max(self._current.index + distance, 0), len(self._photos) - 1))

    def count(self, state: PhotoState) -> int:
        """Return how many photos have a state."""
        return sum(photo.state is state for photo in self._photos)

    def next_failed(self) -> Photo | None:
        """Return the failed photo after the current one, starting again at the top of the list."""
        start = self._current.index + 1 if self._current else 0
        photos = chain(self._photos[start:], self._photos[:start])
        return next((photo for photo in photos if photo.state is PhotoState.FAILED), None)

    def clear(self) -> None:
        """Remove all photos and discard the results of running jobs."""
        for job in self._running.values():
            job.photo.job = None
        self._photos = []
        self._current = None
        self._by_path.clear()
        self._by_file.clear()

    def reload(self, photo: Photo) -> None:
        """Load a photo again and compute a new mask, because its file has changed."""
        photo.job = None
        photo.decoded = None
        photo.mask = None

    def start_next_job(self) -> Job | None:
        """Return the next job, which counts as running until finish is called.

        Call it after every change until it returns None.
        """
        job = self._next_compute_job() or self._next_load_job()
        if job:
            self._running[job.number] = job
            job.photo.job = job
        return job

    def finish(self, number: int, result: JobResult) -> None:
        """Take the result of a job, or discard it if it is no longer wanted."""
        job = self._running.pop(number)
        photo = job.photo
        if photo.job is not job:
            return
        photo.job = None
        match result:
            case DecodedPhoto():
                if photo.file_version != result.file_version:
                    # The mask belongs to the previous content of the file.
                    photo.mask = None
                    photo.retrying = photo.error != ""
                photo.file_version = result.file_version
                photo.decoded = result
                if photo.retrying and (photo.mask or self.engine is None):
                    # Reading was all that could be tried.
                    photo.set_error("")
            case CompressedMask():
                photo.mask = result
                photo.set_error("")
            case Failure():
                photo.set_error(result.reason)
                photo.readable = not isinstance(job, LoadJob)
        self._drop_decoded()

    def _add(self, path: Path) -> None:
        file = _file_id(path)
        photo = self._by_path.get(path)
        if photo is None and file:
            photo = self._by_file.get(file)
            # The number of a deleted file can be used again for another one.
            if photo and _file_id(photo.path) != file:
                photo = None
        if photo is None:
            photo = Photo(len(self._photos), path)
            self._photos.append(photo)
        elif photo.error and not photo.retrying:
            photo.retrying = True
            photo.readable = True
            # The file may have been replaced.
            photo.job = None
            photo.decoded = None
        self._by_path[path] = photo
        if file:
            self._by_file[file] = photo

    def _next_load_job(self) -> LoadJob | None:
        if self._is_running(LoadJob):
            return None
        for photo in self._photos_to_decode():
            if photo.decoded is None and photo.readable:
                return LoadJob(next(self._numbers), photo, photo.path)
        return None

    def _next_compute_job(self) -> ComputeJob | None:
        if self.engine is None or self._is_running(ComputeJob):
            return None
        for photo in self._photos_to_decode():
            if photo.needs_result:
                if photo.decoded:
                    return ComputeJob(next(self._numbers), photo, photo.decoded, self.engine)
                if photo is self._current:
                    # Another photo would keep the engine busy when this one is loaded.
                    return None
        return None

    def _is_running(self, kind: type[Job]) -> bool:
        return any(isinstance(job, kind) for job in self._running.values())

    def _photos_to_decode(self) -> list[Photo]:
        """Return the photos that should be decoded now, the most important first.

        These are the current photo, its neighbors, and one more to compute, so that the engine
        does not have to wait for it. Without an engine, that is one to try again.
        """
        photos: list[Photo] = []
        for distance, photo in self._by_distance():
            if distance <= KEPT_NEIGHBORS:
                photos.append(photo)
            elif self.engine is None and not photo.retrying:
                continue
            elif photo.needs_result and not isinstance(photo.job, ComputeJob):
                photos.append(photo)
                break
        return photos

    def _by_distance(self) -> Iterator[tuple[int, Photo]]:
        """Yield all photos with their distance from the current one, the next before the last."""
        if self._current is None:
            return
        index = self._current.index
        yield 0, self._current
        for distance in range(1, max(index + 1, len(self._photos) - index)):
            if index + distance < len(self._photos):
                yield distance, self._photos[index + distance]
            if index >= distance:
                yield distance, self._photos[index - distance]

    def _drop_decoded(self) -> None:
        keep = self._photos_to_decode()
        for photo in self._photos:
            # The job of a computing photo needs the pixels anyway, so dropping them saves nothing.
            if photo.decoded and photo not in keep and not isinstance(photo.job, ComputeJob):
                photo.decoded = None


def file_version(path: Path) -> tuple[int, int]:
    """Return a value that changes when a file is written again. Raises OSError."""
    status = long_path(path).stat()
    return status.st_mtime_ns, status.st_size


def _file_id(path: Path) -> tuple[int, int] | None:
    """Return what all names of a file have in common, such as links and other capitalization."""
    try:
        status = long_path(path).stat()
    except OSError:
        return None
    # Some file systems have no numbers for their files.
    return (status.st_dev, status.st_ino) if status.st_ino else None
