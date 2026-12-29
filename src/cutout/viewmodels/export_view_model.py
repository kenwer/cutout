"""View model for the export of all photos."""

from concurrent.futures import CancelledError, Future
from contextlib import suppress
from dataclasses import asdict
from functools import partial
from pathlib import Path

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtQml import QmlElement

from cutout.core.exporter import Exporter, ExportJob, ExportPhase, ExportResult
from cutout.core.long_paths import long_path
from cutout.core.session import Session
from cutout.viewmodels.qt_types import QmlUncreatable, chosen_path, folder_url
from cutout.viewmodels.workers import Workers

QML_IMPORT_NAME = "Cutout"
QML_IMPORT_MAJOR_VERSION = 1

# A write to a dead network drive may never return. The window is already closed by then.
_MAX_WAIT_SECONDS = 30


@QmlElement
@QmlUncreatable("It belongs to a SessionViewModel")
class ExportViewModel(QObject):
    """Expose the exporter to QML and run its jobs."""

    changed = Signal()
    # Separate, because the list of failures would scroll back to its start after every signal.
    summaryChanged = Signal()
    # A Photo whose file has changed. Only the SessionViewModel may change the session.
    photoOutdated = Signal(object)

    def __init__(self, session: Session, workers: Workers) -> None:
        super().__init__()
        self._exporter = Exporter(session)
        self._workers = workers
        self._running: Future[None] | None = None
        self._folder: Path | None = None
        self._shown_summary = self._exporter.summary

    def update(self) -> None:
        """Start the next job after a change of the session or the exporter."""
        if job := self._exporter.start_next_job():
            self._running = self._workers.run(job.run, partial(self._on_done, job))
        if self._exporter.summary is not self._shown_summary:
            self._shown_summary = self._exporter.summary
            self.summaryChanged.emit()
        self.changed.emit()

    def stop(self) -> None:
        """Cancel the export and wait until its unfinished file is removed."""
        self._exporter.cancel()
        if self._running:
            with suppress(CancelledError, TimeoutError):
                self._running.exception(_MAX_WAIT_SECONDS)

    def is_active(self) -> bool:
        """Return whether there is an export, also before its first file."""
        return self._exporter.active

    @Slot(QUrl)
    def chooseFolder(self, url: QUrl) -> None:
        """Remember the folder for this and the next exports."""
        if url.isLocalFile():
            self._folder = chosen_path(url)
            self.changed.emit()

    @Slot(bool)
    def start(self, crop: bool) -> None:
        """Export all photos to the chosen folder, cropped or with their full dimensions."""
        if self._folder:
            self._exporter.start(self._folder, crop=crop)
            self.update()

    @Slot(bool)
    def answer(self, replace: bool) -> None:
        """Answer whether existing files are replaced."""
        self._exporter.answer(replace=replace)
        self.update()

    @Slot()
    def cancel(self) -> None:
        """Stop the export. Finished PNGs stay."""
        self._exporter.cancel()
        self.update()

    @Slot(result=bool)
    def openFolder(self) -> bool:
        """Show the folder of the last export in the file manager, and return whether it worked."""
        summary = self._exporter.summary
        # Without this check, Linux may report success for a folder that does not exist.
        if not summary or not long_path(summary.folder).is_dir():
            return False
        return QDesktopServices.openUrl(QUrl.fromLocalFile(summary.folder))

    def _on_done(self, job: ExportJob, result: ExportResult) -> None:
        if photo := self._exporter.finish(job, result):
            self.photoOutdated.emit(photo)
        self.update()

    def _get_available(self) -> bool:
        return self._exporter.available

    def _get_asking(self) -> bool:
        return self._exporter.phase is ExportPhase.ASKING

    def _get_preparing(self) -> bool:
        return self._exporter.preparing

    def _get_canceling(self) -> bool:
        return self._exporter.phase is ExportPhase.CANCELING

    def _get_interrupted_by_closing(self) -> bool:
        return self._exporter.interrupted_by_closing

    def _get_folder(self) -> str:
        return str(self._folder or "")

    def _get_folder_name(self) -> str:
        # The root of a disk has no name.
        return (self._folder.name or str(self._folder)) if self._folder else ""

    def _get_folder_url(self) -> QUrl:
        return folder_url(self._folder)

    def _get_problem(self) -> str:
        return self._exporter.problem

    def _get_existing_count(self) -> int:
        return self._exporter.existing

    def _get_done_count(self) -> int:
        return self._exporter.done

    def _get_total_count(self) -> int:
        return self._exporter.total

    def _get_has_summary(self) -> bool:
        return self._exporter.summary is not None

    def _get_summary_canceled(self) -> bool:
        return self._exporter.summary is not None and self._exporter.summary.canceled

    def _get_summary_exported(self) -> int:
        return self._exporter.summary.exported if self._exporter.summary else 0

    def _get_summary_total(self) -> int:
        return self._exporter.summary.total if self._exporter.summary else 0

    def _get_summary_skipped(self) -> int:
        return self._exporter.summary.skipped if self._exporter.summary else 0

    def _get_summary_added(self) -> int:
        return self._exporter.summary.added if self._exporter.summary else 0

    def _get_summary_failures(self) -> list[dict[str, str]]:
        summary = self._exporter.summary
        return [asdict(failure) for failure in summary.failures] if summary else []

    # Photos are open, the model is loaded, and no export is active
    available = Property(bool, _get_available, notify=changed)
    active = Property(bool, is_active, notify=changed)
    # Before the first file, also while the user has to decide
    preparing = Property(bool, _get_preparing, notify=changed)
    # The user has to decide about the existing files
    asking = Property(bool, _get_asking, notify=changed)
    canceling = Property(bool, _get_canceling, notify=changed)
    interruptedByClosing = Property(bool, _get_interrupted_by_closing, notify=changed)
    # The path of the folder and what to call it, both empty until one is chosen
    folder = Property(str, _get_folder, notify=changed)
    folderName = Property(str, _get_folder_name, notify=changed)
    folderUrl = Property(QUrl, _get_folder_url, notify=changed)
    # Why the last export could not start, or empty
    problem = Property(str, _get_problem, notify=changed)
    existingCount = Property(int, _get_existing_count, notify=changed)
    doneCount = Property(int, _get_done_count, notify=changed)
    totalCount = Property(int, _get_total_count, notify=changed)
    # The values of the last export, from its end until the next one starts
    hasSummary = Property(bool, _get_has_summary, notify=summaryChanged)
    summaryCanceled = Property(bool, _get_summary_canceled, notify=summaryChanged)
    summaryExported = Property(int, _get_summary_exported, notify=summaryChanged)
    summaryTotal = Property(int, _get_summary_total, notify=summaryChanged)
    # How many photos were not tried, because the export was canceled
    summarySkipped = Property(int, _get_summary_skipped, notify=summaryChanged)
    # How many photos were opened during the export and are not part of it
    summaryAdded = Property(int, _get_summary_added, notify=summaryChanged)
    # The name and reason of each. Failures with the same reason follow each other.
    summaryFailures = Property(list, _get_summary_failures, notify=summaryChanged)
