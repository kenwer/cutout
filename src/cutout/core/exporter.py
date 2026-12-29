"""The export of all photos: its phases, the order of its jobs, and its summary.

The exporter starts no threads and computes no cutouts. It writes the cutouts that the session has
finished and waits for the others. Its owner calls it from the thread of the session:

    if job := exporter.start_next_job():
        run in the background: result = job.run()
        then: exporter.finish(job, result)
"""

import logging
import os
from abc import ABC, abstractmethod
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum, auto
from pathlib import Path
from threading import Event

from cutout.core.compressed_mask import CompressedMask
from cutout.core.export import (
    ExportCanceledError,
    ExportTarget,
    OpenPhotos,
    plan_export,
    write_export,
)
from cutout.core.image_files import CutoutError, PhotoError, cutout_png, read_image
from cutout.core.long_paths import error_reason, long_path
from cutout.core.session import Failure, Photo, PhotoState, Session, file_version

logger = logging.getLogger(__name__)

# How often a photo is cut out again because its file has changed, so that the export always ends
_MAX_RELOADS = 2


class ExportPhase(Enum):
    """What the export is doing."""

    IDLE = auto()
    # Looks for existing files
    PLANNING = auto()
    # Waits for the user to decide about existing files
    ASKING = auto()
    WRITING = auto()
    # Waits for the running job to stop
    CANCELING = auto()


@dataclass(frozen=True)
class ExportFailure:
    """A photo without a PNG. The reason is for the user."""

    name: str
    reason: str


@dataclass(frozen=True)
class ExportSummary:
    """The result of an export."""

    folder: Path
    total: int
    exported: int
    # Failures with the same reason follow each other.
    failures: Sequence[ExportFailure]
    canceled: bool
    # Photos that were opened during the export and are not part of it
    added: int

    @property
    def skipped(self) -> int:
        """Return how many photos were not tried, because the export was canceled."""
        return self.total - self.exported - len(self.failures)


@dataclass(frozen=True)
class ExportPlan:
    """The files to write, for both answers to the question about existing files."""

    open_photos: OpenPhotos
    replacing: Sequence[ExportTarget]
    keeping: Sequence[ExportTarget]

    @property
    def existing(self) -> int:
        """Return how many files would be replaced."""
        return sum(target.replaces for target in self.replacing)


class PhotoChanged:
    """The file of a photo is not the one its mask was made from."""


class ExportCanceled:
    """The job was canceled and has left no file."""


type ExportResult = ExportPlan | Path | PhotoChanged | ExportCanceled | Failure


class ExportJob(ABC):
    """Work for another thread. Only run may be called there."""

    @abstractmethod
    def run(self) -> ExportResult:
        """Do the work. Errors are returned as a Failure and never raised."""


@dataclass(frozen=True, eq=False)
class PlanJob(ExportJob):
    """Chooses the file names. Looking for existing files can be slow, as on a network drive."""

    photos: Sequence[Path]
    folder: Path

    def run(self) -> ExportResult:
        """Return an ExportPlan or a Failure."""
        try:
            if not long_path(self.folder).is_dir():
                return Failure("The folder does not exist")
            if not os.access(long_path(self.folder), os.W_OK):
                return Failure("The folder is write-protected")
            open_photos = OpenPhotos(self.photos)
            replacing, keeping = (
                plan_export(self.photos, self.folder, open_photos, replace_existing=replace)
                for replace in (True, False)
            )
            return ExportPlan(open_photos, replacing, keeping)
        except OSError as error:
            return Failure(error_reason(error, "The folder cannot be used"))
        except Exception:
            logger.exception("Could not plan the export")
            return Failure("An unexpected error occurred")


@dataclass(frozen=True, eq=False)
class WriteJob(ExportJob):
    """Reads a photo again with its full bit depth and writes its cutout."""

    photo: Photo
    target: ExportTarget
    mask: CompressedMask
    # The file that the mask was made from
    file_version: tuple[int, int] | None
    crop: bool
    open_photos: OpenPhotos
    canceled: Event

    def run(self) -> ExportResult:
        """Return the path of the PNG, PhotoChanged, ExportCanceled or a Failure."""
        try:
            return self._write()
        except ExportCanceledError:
            return ExportCanceled()
        except Exception:
            logger.exception("Could not export a cutout")
            return Failure("An unexpected error occurred")

    def _write(self) -> ExportResult:
        self._stop_if_canceled()
        if not long_path(self.target.folder).is_dir():
            # Do not read all other photos in vain, for example after a drive was unplugged.
            return Failure("The export folder no longer exists")
        try:
            if file_version(self.target.photo) != self.file_version:
                return PhotoChanged()
            image = read_image(self.target.photo)
            # Also notices a change while the photo was read.
            if file_version(self.target.photo) != self.file_version:
                return PhotoChanged()
        except PhotoError as error:
            return Failure(_unreadable(str(error)))
        except OSError as error:
            return Failure(_unreadable(error_reason(error, "The file cannot be opened")))
        self._stop_if_canceled()
        try:
            content = cutout_png(image, self.mask.decompress(), crop=self.crop)
        except CutoutError as error:
            return Failure(str(error))
        del image
        try:
            return write_export(content, self.target, self.open_photos, self.canceled.is_set)
        except CutoutError as error:
            return Failure(f"The PNG cannot be written: {error}")

    def _stop_if_canceled(self) -> None:
        if self.canceled.is_set():
            raise ExportCanceledError


class Exporter:
    """Exports the photos of a session, one at a time.

    An export covers the photos that are open when it starts. Photos must not be removed from the
    session while it is active.
    """

    def __init__(self, session: Session) -> None:
        self.phase = ExportPhase.IDLE
        # Why the last export could not start, or empty
        self.problem = ""
        self.summary: ExportSummary | None = None
        self._session = session
        self._folder = Path()
        self._crop = True
        self._photos: list[Photo] = []
        self._plan: ExportPlan | None = None
        self._protected = 0
        self._has_answer = False
        self._waiting: dict[Photo, ExportTarget] = {}
        self._reloads: Counter[Photo] = Counter()
        self._exported = 0
        self._failures: list[ExportFailure] = []
        self._job: ExportJob | None = None
        self._canceled = Event()

    @property
    def active(self) -> bool:
        """Return whether there is an export, also before its first file."""
        return self.phase is not ExportPhase.IDLE

    @property
    def available(self) -> bool:
        """Return whether an export can start now."""
        has_model = self._session.engine is not None
        return not self.active and has_model and len(self._session.photos) > 0

    @property
    def preparing(self) -> bool:
        """Return whether nothing can be written yet, so there is no progress to show."""
        return self.phase in (ExportPhase.PLANNING, ExportPhase.ASKING)

    @property
    def interrupted_by_closing(self) -> bool:
        """Return whether closing the app would stop work that the user expects to be done."""
        return self.phase in (ExportPhase.PLANNING, ExportPhase.WRITING)

    @property
    def total(self) -> int:
        """Return the number of photos in the export."""
        return len(self._photos)

    @property
    def done(self) -> int:
        """Return how many photos are exported or have failed."""
        return self._exported + len(self._failures)

    @property
    def existing(self) -> int:
        """Return how many files already exist, for the question to the user."""
        return self._plan.existing if self._plan else 0

    def start(self, folder: Path, *, crop: bool) -> None:
        """Start an export of all photos, unless it is not available."""
        if not self.available:
            return
        self.phase = ExportPhase.PLANNING
        self.problem = ""
        self.summary = None
        self._folder = folder
        self._crop = crop
        self._photos = list(self._session.photos)
        self._protected = len(self._photos)
        self._has_answer = False
        self._canceled = Event()

    def answer(self, *, replace: bool) -> None:
        """Replace the existing files or keep them, and start writing."""
        if self.phase is ExportPhase.ASKING and self._plan:
            targets = self._plan.replacing if replace else self._plan.keeping
            self._waiting = dict(zip(self._photos, targets, strict=True))
            self._has_answer = True
            self.phase = ExportPhase.WRITING

    def cancel(self) -> None:
        """Stop the export. Finished PNGs stay."""
        if not self.active:
            return
        self._canceled.set()
        # A model call belongs to the session, so there is no need to wait for it.
        if self._job:
            self.phase = ExportPhase.CANCELING
        else:
            self._end()

    def start_next_job(self) -> ExportJob | None:
        """Return the next job, which counts as running until finish is called.

        Call it after every change of the session or the exporter.
        """
        self._protect_new_photos()
        if self._job:
            return None
        if self.phase is ExportPhase.PLANNING:
            self._job = PlanJob([photo.path for photo in self._photos], self._folder)
        elif self.phase is ExportPhase.WRITING:
            self._job = self._next_write_job()
            if not self._job and not self._waiting:
                self._end()
        return self._job

    def finish(self, job: ExportJob, result: ExportResult) -> Photo | None:
        """Take the result of a job.

        If it returns a photo, its mask is outdated. Pass it to Session.reload.
        """
        assert job is self._job
        self._job = None
        outdated = None
        if isinstance(job, WriteJob):
            outdated = self._finish_photo(job, result)
        elif isinstance(result, ExportPlan):
            self._plan = result
            if self.phase is ExportPhase.PLANNING:
                self.phase = ExportPhase.ASKING
                if not result.existing:
                    self.answer(replace=False)
        elif isinstance(result, Failure) and self.phase is ExportPhase.PLANNING:
            self.problem = result.reason
            self._end()
        if self.phase is ExportPhase.CANCELING:
            self._end()
            return None
        return outdated

    def _finish_photo(self, job: WriteJob, result: ExportResult) -> Photo | None:
        photo = job.photo
        match result:
            case Path():
                self._exported += 1
            case Failure():
                self._fail(photo, result.reason)
            case PhotoChanged() if self._reloads[photo] == _MAX_RELOADS:
                self._fail(photo, "The photo was changed again and again during the export")
            case PhotoChanged():
                self._reloads[photo] += 1
                self._waiting[photo] = job.target
                # The session may have noticed the change by itself in the meantime.
                return photo if photo.mask is job.mask else None
            case _:
                pass
        return None

    def _next_write_job(self) -> WriteJob | None:
        """Take the first photo with a cutout, and all that have failed.

        Photos that are tried again are awaited, like those without a result.
        """
        assert self._plan
        self._take_failed()
        for photo, target in self._waiting.items():
            if photo.mask and not photo.retrying:
                del self._waiting[photo]
                return WriteJob(
                    photo,
                    target,
                    photo.mask,
                    photo.file_version,
                    self._crop,
                    self._plan.open_photos,
                    self._canceled,
                )
        return None

    def _take_failed(self) -> None:
        for photo in list(self._waiting):
            if photo.state is PhotoState.FAILED and not photo.retrying:
                del self._waiting[photo]
                self._fail(photo, photo.error if photo.readable else _unreadable(photo.error))

    def _protect_new_photos(self) -> None:
        if self._plan and self.active:
            for photo in self._session.photos[self._protected :]:
                self._plan.open_photos.add(photo.path)
            self._protected = len(self._session.photos)

    def _fail(self, photo: Photo, reason: str) -> None:
        self._failures.append(ExportFailure(photo.path.name, reason))

    def _end(self) -> None:
        """Make the summary, unless the export has ended before it could write anything."""
        if self._has_answer:
            # Canceling is not the reason why these have no PNG.
            self._take_failed()
            reasons = list(dict.fromkeys(failure.reason for failure in self._failures))
            self.summary = ExportSummary(
                self._folder,
                self.total,
                self._exported,
                sorted(self._failures, key=lambda failure: reasons.index(failure.reason)),
                self._canceled.is_set(),
                len(self._session.photos) - self.total,
            )
        self.phase = ExportPhase.IDLE
        # Would otherwise keep the masks in memory after the list was cleared.
        self._photos = []
        self._plan = None
        self._waiting = {}
        self._reloads.clear()
        self._exported = 0
        self._failures = []


def _unreadable(reason: str) -> str:
    """Say that a reason is about the photo, because the export folder has the same problems."""
    return f"The photo cannot be read: {reason}"
