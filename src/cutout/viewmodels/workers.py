"""Work on other threads, with the results on the GUI thread."""

import logging
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from functools import partial

from PySide6.QtCore import QObject, Signal, Slot

logger = logging.getLogger(__name__)

# One each to load and compute a photo and to make the image for the screen. The model is loaded
# before the first photo is computed.
_THREADS = 3

# Never deleted, because the last reference could be the one of a worker thread. It would then delete
# the QObject while the GUI thread delivers its last signal, and crash the app.
_stopped: set[Workers] = set()


class Workers(QObject):
    """Runs functions on worker threads.

    Only this object emits from there. It lives until its last function is done, while QML could
    destroy a view model at any time.
    """

    _done = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self._executor = ThreadPoolExecutor(_THREADS, thread_name_prefix="worker")
        self._futures: set[Future[None]] = set()
        self._stopped = False
        self._done.connect(self._deliver)

    def run[T](self, work: Callable[[], T], done: Callable[[T], None]) -> None:
        """Call work on a worker thread, then done with its result on the GUI thread.

        Work returns its errors, because done is not called after an exception.
        """
        if self._stopped:
            return
        self._futures = {future for future in self._futures if not future.done()}
        self._futures.add(self._executor.submit(self._run, work, done))

    def stop(self) -> bool:
        """Start and deliver nothing from now on, and return whether something is still running."""
        self._stopped = True
        _stopped.add(self)
        self._executor.shutdown(wait=False, cancel_futures=True)
        return any(not future.done() for future in self._futures)

    def _run[T](self, work: Callable[[], T], done: Callable[[T], None]) -> None:
        try:
            result = work()
        except Exception:
            logger.exception("Work on another thread failed")
        else:
            self._done.emit(partial(done, result))

    @Slot(object)
    def _deliver(self, done: Callable[[], None]) -> None:
        if not self._stopped:
            done()
