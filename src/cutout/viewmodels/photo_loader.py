"""Loading of photos on a worker thread."""

import logging
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from cutout.core.image_files import PhotoError
from cutout.viewmodels.photo_images import load_photo

logger = logging.getLogger(__name__)


class PhotoLoader(QObject):
    """Loads one photo at a time and reports it with the number of its request.

    A running load cannot be interrupted, so the receiver ignores results with an old number.
    The view model does not emit from the worker thread itself, because QML can destroy it there
    and then. This object lives until its last load is done.
    """

    loaded = Signal(int, object)
    failed = Signal(int, str)

    def __init__(self) -> None:
        super().__init__()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="photo-loader")
        self._last: Future[None] | None = None

    def load(self, number: int, path: Path) -> None:
        """Load a photo, and drop the previous request if it has not started yet."""
        if self._last:
            self._last.cancel()
        self._last = self._executor.submit(self._run, number, path)

    def stop(self) -> None:
        """Drop waiting requests and wait for the running one."""
        self._executor.shutdown(cancel_futures=True)

    def _run(self, number: int, path: Path) -> None:
        try:
            image = load_photo(path)
        except PhotoError as error:
            self.failed.emit(number, str(error))
        except Exception:
            # Without a report, the window would show the photo as loading forever.
            logger.exception("Could not load a photo")
            self.failed.emit(number, "An unexpected error occurred")
        else:
            self.loaded.emit(number, image)
