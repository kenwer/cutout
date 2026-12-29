"""Tell the user about a newer version of the app.

The updater starts no threads itself, like the ModelInstaller. Its owner runs the job of start_check
on another thread and passes the result to finish_check.
"""

import logging
from dataclasses import dataclass
from enum import Enum, auto

from cutout.core.update_feed import Update, UpdateError, fetch_releases, find_update

logger = logging.getLogger(__name__)


class UpdatePhase(Enum):
    """What the updater is doing, or what came out of it."""

    # Nothing was checked yet.
    IDLE = auto()
    CHECKING = auto()
    # There is no newer version.
    LATEST = auto()
    AVAILABLE = auto()
    FAILED = auto()


@dataclass(frozen=True)
class CheckJob:
    """Work for another thread. Only run may be called there."""

    feed_url: str
    installed: str
    # None if there are no installers for this kind of computer
    installer_name: str | None

    def run(self) -> Update | UpdateError | None:
        """Return the newer version if there is one. Errors are returned and never raised."""
        try:
            if self.installer_name is None:
                raise UpdateError("There are no installers of Cutout for this kind of computer")
            releases = fetch_releases(self.feed_url)
            return find_update(releases, self.installed, self.installer_name)
        except UpdateError as error:
            return error
        except Exception:
            logger.exception("Could not check for updates")
            return UpdateError("An unexpected error occurred")


class Updater:
    """Holds what is known about a newer version. One job runs at a time."""

    def __init__(self, feed_url: str, installed: str, installer_name: str | None) -> None:
        self.phase = UpdatePhase.IDLE
        # The newer version. It stays known if a later check fails.
        self.update: Update | None = None
        # Why the last check failed, or empty
        self.problem = ""
        self.installed = installed
        self._feed_url = feed_url
        self._installer_name = installer_name

    def start_check(self) -> CheckJob | None:
        """Return a job that looks for a newer version, or None if one is running."""
        if self.phase is UpdatePhase.CHECKING:
            return None
        self.phase = UpdatePhase.CHECKING
        self.problem = ""
        return CheckJob(self._feed_url, self.installed, self._installer_name)

    def finish_check(self, result: Update | UpdateError | None) -> None:
        """Take the result of the job."""
        if isinstance(result, UpdateError):
            self.phase = UpdatePhase.FAILED
            self.problem = str(result)
        else:
            self.phase = UpdatePhase.AVAILABLE if result else UpdatePhase.LATEST
            self.update = result

    def forget_problem(self) -> None:
        """Go back to the version that is known from an earlier check, if the last one failed."""
        if self.phase is UpdatePhase.FAILED:
            self.phase = UpdatePhase.AVAILABLE if self.update else UpdatePhase.IDLE
            self.problem = ""
