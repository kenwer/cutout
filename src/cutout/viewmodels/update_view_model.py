"""View model for newer versions of the app."""

import logging
from enum import IntEnum
from pathlib import Path

from PySide6.QtCore import Property, QObject, Signal, Slot
from PySide6.QtQml import QmlElement

from cutout.core.app_info import RELEASES_PAGE
from cutout.core.settings import Settings, load_settings, save_settings
from cutout.core.update_feed import Update, UpdateError
from cutout.core.updater import Updater
from cutout.viewmodels.qt_types import QEnum, QmlUncreatable, qml_name
from cutout.viewmodels.workers import Workers

QML_IMPORT_NAME = "Cutout"
QML_IMPORT_MAJOR_VERSION = 1

logger = logging.getLogger(__name__)


@QmlElement
@QmlUncreatable("The app creates it, because it needs the address of the releases")
class UpdateViewModel(QObject):
    """Expose the updater to QML, run its jobs, and hold the setting for it."""

    @QEnum
    class Phase(IntEnum):
        """The names of the UpdatePhase in updater, for QML."""

        Idle = 0
        Checking = 1
        Latest = 2
        Available = 3
        Failed = 4

    changed = Signal()
    settingsChanged = Signal()

    def __init__(self, updater: Updater, settings_folder: Path) -> None:
        super().__init__()
        self._updater = updater
        self._folder = settings_folder
        self._settings = load_settings(settings_folder)
        self._saving_failed = False
        # Not those of the session, so that a server that does not respond never delays a photo
        self._workers = Workers()

    def check_at_start(self) -> None:
        """Look for a newer version, unless the user has switched this off."""
        if self._settings.check_for_updates:
            self.check()

    def stop(self) -> bool:
        """Give up a check, and return whether it is still running."""
        self._workers.stop()
        return self._workers.busy

    @Slot()
    def check(self) -> None:
        """Look for a newer version."""
        if job := self._updater.start_check():
            self._workers.run(job.run, self._on_checked)
            self.changed.emit()

    @Slot()
    def forgetProblem(self) -> None:
        """Show the known version again after a check that failed."""
        self._updater.forget_problem()
        self.changed.emit()

    def _on_checked(self, result: Update | UpdateError | None) -> None:
        self._updater.finish_check(result)
        self.changed.emit()

    def _get_phase(self) -> int:
        return self.Phase[qml_name(self._updater.phase)].value

    def _get_problem(self) -> str:
        return self._updater.problem

    def _get_installed_version(self) -> str:
        return self._updater.installed

    def _get_new_version(self) -> str:
        return self._updater.update.version if self._updater.update else ""

    def _get_notes(self) -> str:
        return self._updater.update.notes if self._updater.update else ""

    def _get_page(self) -> str:
        return self._updater.update.page if self._updater.update else RELEASES_PAGE

    def _get_checks_at_start(self) -> bool:
        return self._settings.check_for_updates

    def _set_checks_at_start(self, value: bool) -> None:
        self._settings = Settings(check_for_updates=value)
        try:
            save_settings(self._folder, self._settings)
        except OSError:
            logger.exception("Could not save the settings")
            self._saving_failed = True
        else:
            self._saving_failed = False
        self.settingsChanged.emit()

    def _get_saving_failed(self) -> bool:
        return self._saving_failed

    phase = Property(int, _get_phase, notify=changed)
    # Why the last check failed, or empty
    problem = Property(str, _get_problem, notify=changed)
    installedVersion = Property(str, _get_installed_version, constant=True)
    # Empty if no newer version is known. It stays known while another check runs or if it fails.
    newVersion = Property(str, _get_new_version, notify=changed)
    # HTML that contains only what release_notes.py has made
    notes = Property(str, _get_notes, notify=changed)
    # Where the new version can be downloaded, or all versions if none is known
    page = Property(str, _get_page, notify=changed)
    checksAtStart = Property(
        bool, _get_checks_at_start, _set_checks_at_start, notify=settingsChanged
    )
    # Whether the setting is only valid until the app is closed
    savingFailed = Property(bool, _get_saving_failed, notify=settingsChanged)
