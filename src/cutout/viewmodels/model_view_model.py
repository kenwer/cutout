"""View model for getting the cutout model."""

from concurrent.futures import CancelledError, Future
from contextlib import suppress
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtQml import QmlElement

from cutout.core.model_file import ModelError
from cutout.core.model_installer import InstallCanceled, InstallPhase, ModelInstaller
from cutout.viewmodels.qt_types import QmlUncreatable
from cutout.viewmodels.workers import Workers

QML_IMPORT_NAME = "Cutout"
QML_IMPORT_MAJOR_VERSION = 1

_PROGRESS_INTERVAL_MS = 200
# A dead drive may never answer. The window is already closed by then.
_MAX_WAIT_SECONDS = 30


@QmlElement
@QmlUncreatable("It belongs to a SessionViewModel")
class ModelViewModel(QObject):
    """Expose the installer of the model to QML and run its jobs."""

    changed = Signal()
    progressChanged = Signal()
    # The model file is there and can be loaded.
    installed = Signal()

    def __init__(self, installer: ModelInstaller, workers: Workers) -> None:
        super().__init__()
        self._installer = installer
        self._workers = workers
        self._running: Future[None] | None = None
        self._timer = QTimer(self, interval=_PROGRESS_INTERVAL_MS)
        self._timer.timeout.connect(self.progressChanged)

    def stop(self) -> None:
        """Cancel the job and wait until its unfinished file is removed."""
        self._timer.stop()
        self._installer.cancel()
        if self._running:
            with suppress(CancelledError, TimeoutError):
                self._running.exception(_MAX_WAIT_SECONDS)

    @Slot()
    def acceptLicense(self) -> None:
        """Agree to the licenses of the model. Nothing can be started before."""
        self._installer.accept_license()
        self.changed.emit()

    @Slot()
    def download(self) -> None:
        """Download the model."""
        self._start(None)

    @Slot(QUrl)
    def copyFile(self, url: QUrl) -> None:
        """Copy the model from a file on this computer."""
        if url.isLocalFile():
            self._start(Path(url.toLocalFile()))

    @Slot()
    def cancel(self) -> None:
        """Stop the download or the copying."""
        self._installer.cancel()
        self.changed.emit()

    def _start(self, file: Path | None) -> None:
        if job := self._installer.start(file):
            self._running = self._workers.run(job.run, self._on_done)
            self._timer.start()
            self.progressChanged.emit()
            self.changed.emit()

    def _on_done(self, result: Path | InstallCanceled | ModelError) -> None:
        self._timer.stop()
        is_installed = self._installer.finish(result)
        # Before the change, so that the model is never shown as missing in between.
        if is_installed:
            self.installed.emit()
        self.changed.emit()

    def _get_accepted(self) -> bool:
        return self._installer.license_accepted

    def _get_active(self) -> bool:
        return self._installer.active

    def _get_copying(self) -> bool:
        return self._installer.phase is InstallPhase.COPYING

    def _get_canceling(self) -> bool:
        return self._installer.phase is InstallPhase.CANCELING

    def _get_canceled(self) -> bool:
        return self._installer.canceled

    def _get_problem(self) -> str:
        return self._installer.problem

    def _get_size(self) -> float:
        return self._installer.size

    def _get_done(self) -> float:
        return self._installer.done

    licenseAccepted = Property(bool, _get_accepted, notify=changed)
    active = Property(bool, _get_active, notify=changed)
    # From a file, not from the internet
    copying = Property(bool, _get_copying, notify=changed)
    canceling = Property(bool, _get_canceling, notify=changed)
    # The user has stopped the last try
    canceled = Property(bool, _get_canceled, notify=changed)
    # Why the last try failed, or empty
    problem = Property(str, _get_problem, notify=changed)
    # In bytes. An int of Qt is too small for a model of more than 2 GB.
    size = Property(float, _get_size, constant=True)
    done = Property(float, _get_done, notify=progressChanged)
