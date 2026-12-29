"""View model for the open photos and their cutouts."""

from collections.abc import Callable
from enum import IntEnum
from functools import partial
from pathlib import Path

from PySide6.QtCore import Property, QByteArray, QObject, QSizeF, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtQml import QmlElement

from cutout.core.cutout_engine import CutoutEngine, EngineProblem, try_load
from cutout.core.file_manager import Revealed, reveal
from cutout.core.image_files import PHOTO_SUFFIXES, photos_in_folder
from cutout.core.long_paths import long_path
from cutout.core.main_view import main_message
from cutout.core.model_installer import ModelInstaller
from cutout.core.session import Job, JobResult, Photo, PhotoState, Session
from cutout.core.windows_shell import dropped_paths
from cutout.viewmodels.current_image import CurrentImage
from cutout.viewmodels.export_view_model import ExportViewModel
from cutout.viewmodels.model_view_model import ModelViewModel
from cutout.viewmodels.photo_images import TileProvider
from cutout.viewmodels.photo_list_model import PhotoListModel
from cutout.viewmodels.qt_types import QEnum, QmlUncreatable, chosen_path, folder_url, qml_name
from cutout.viewmodels.workers import Workers

QML_IMPORT_NAME = "Cutout"
QML_IMPORT_MAJOR_VERSION = 1


@QmlElement
@QmlUncreatable("The app creates it, because it needs a cutout engine")
class SessionViewModel(QObject):
    """Expose the session to QML and run its jobs.

    Every change of the session is followed by _update, which starts the next jobs.
    """

    @QEnum
    class Message(IntEnum):
        """The names of the Message in main_view, for QML."""

        Nothing = 0
        NoPhotos = 1
        Loading = 2
        Waiting = 3
        Computing = 4
        LoadingModel = 5
        ModelMissing = 6
        ModelFailed = 7
        Unreadable = 8
        NoCutout = 9
        CannotShow = 10

    changed = Signal()
    # Separate, because the canvas loads its tiles again after every signal.
    imageChanged = Signal()

    def __init__(self, load_engine: Callable[[], CutoutEngine], installer: ModelInstaller) -> None:
        super().__init__()
        self._load_engine = load_engine
        self._session = Session()
        self._problem: EngineProblem | None = None
        self._loading_engine = False
        self._photo_folder: Path | None = None
        self._workers = Workers()
        self._photos = PhotoListModel(self._session)
        self._image = CurrentImage(self._workers)
        self._image.changed.connect(self.imageChanged)
        self._image.changed.connect(self.changed)
        self._exporter = ExportViewModel(self._session, self._workers)
        self._exporter.photoOutdated.connect(self._reload)
        self._model = ModelViewModel(installer, self._workers)
        self._model.installed.connect(self.loadModel)
        self._forget_messages()

    @property
    def tile_provider(self) -> TileProvider:
        """The images for the canvas. The QML engine takes ownership of it."""
        return self._image.provider

    def stop(self) -> bool:
        """End all work, and return whether a worker thread is still busy with some.

        Waits until a running export or download has removed its unfinished file, but not for a
        model call.
        """
        self._workers.stop()
        self._model.stop()
        self._exporter.stop()
        return self._workers.busy

    @Slot()
    def loadModel(self) -> None:
        """Load the cutout model, also again after a problem. Waiting photos then start."""
        if self._loading_engine or self._session.engine:
            return
        self._loading_engine = True
        self._problem = None
        self._workers.run(partial(try_load, self._load_engine), self._on_engine_loaded)
        self.changed.emit()

    # With the general type list, QML would read all files of a drop again for each of them, which
    # took 1.8 s for 100 files on macOS.
    @Slot("QList<QUrl>")
    def open(self, urls: list[QUrl]) -> None:
        """Add photos and the photos in folders to the list."""
        self._open([chosen_path(url) if url.isLocalFile() else None for url in urls])

    @Slot("QList<QUrl>", QByteArray)
    def openDrop(self, urls: list[QUrl], id_lists: QByteArray) -> None:
        """Open what was dropped on the window. The second value is for the Explorer.

        If the path of one file is too long, the Explorer gives no addresses, but only its own data.
        """
        if urls:
            self.open(urls)
        else:
            self._open(dropped_paths(bytes(id_lists.data())))

    def _open(self, dropped: list[Path | None]) -> None:
        """Open files and folders, and count those that are None as refused."""
        paths = [path for path in dropped if path]
        photos: list[Path] = []
        self._empty_folders = 0
        for path in paths:
            if long_path(path).is_dir():
                found = photos_in_folder(path)
                photos += found
                self._empty_folders += not found
            else:
                photos.append(path)
        if photos:
            self._photo_folder = photos[-1].parent
        count = self._get_count()
        self._photos.add(photos)
        self._refused = len(dropped) - len(paths)
        self._added = self._get_count() - count
        self._known = len(photos) - self._added
        self._reveal_problem = ""
        self._update()

    @Slot(int)
    def select(self, index: int) -> None:
        """Make a photo of the list the current one."""
        self._session.select(index)
        self._forget_messages()
        self._update()

    @Slot(int)
    def step(self, distance: int) -> None:
        """Go up or down in the list."""
        self._session.step(distance)
        self._forget_messages()
        self._update()

    @Slot()
    def selectNextFailed(self) -> None:
        """Go to the next failed photo."""
        if photo := self._session.next_failed():
            self.select(photo.index)

    @Slot()
    def clear(self) -> None:
        """Remove all photos from the list, except during an export, which needs them."""
        if self._exporter.is_active():
            return
        self._photos.clear()
        self._forget_messages()
        self._update()

    @Slot()
    def revealCurrent(self) -> None:
        """Show the file of the current photo in the file manager."""
        if photo := self._session.current:
            self._reveal_problem = ""
            self._workers.run(partial(reveal, photo.path), partial(self._on_revealed, photo))
            self.changed.emit()

    @Slot()
    def copyCurrentName(self) -> None:
        """Copy the file name of the current photo, without its folder."""
        if photo := self._session.current:
            QGuiApplication.clipboard().setText(photo.path.name)

    def _on_revealed(self, photo: Photo, result: Revealed) -> None:
        problem = ""
        if result is Revealed.MISSING:
            problem = f"{photo.path.name} no longer exists"
        elif result is Revealed.NOT_SELECTED and not QDesktopServices.openUrl(
            folder_url(photo.path.parent)
        ):
            problem = f"The folder of {photo.path.name} could not be opened"
        # The user may have gone to another photo in the meantime.
        if problem and photo is self._session.current:
            # It replaces the older message about the last opening.
            self._forget_messages()
            self._reveal_problem = problem
            self.changed.emit()

    def _forget_messages(self) -> None:
        self._reveal_problem = ""
        self._added = 0
        self._known = 0
        self._empty_folders = 0
        self._refused = 0

    def _on_engine_loaded(self, engine: CutoutEngine | EngineProblem) -> None:
        self._loading_engine = False
        if isinstance(engine, EngineProblem):
            self._problem = engine
        else:
            self._session.engine = engine
        self._update()

    def _on_job_done(self, job: Job, result: JobResult) -> None:
        self._session.finish(job.number, result)
        self._photos.refresh(job.photo)
        self._update()

    def _reload(self, photo: Photo) -> None:
        self._session.reload(photo)
        self._photos.refresh(photo)
        self._update()

    def _update(self) -> None:
        while job := self._session.start_next_job():
            self._workers.run(job.run, partial(self._on_job_done, job))
            self._photos.refresh(job.photo)
        self._image.update(self._session.current)
        self._exporter.update()
        self.changed.emit()

    def _get_photos(self) -> PhotoListModel:
        return self._photos

    def _get_exporter(self) -> ExportViewModel:
        return self._exporter

    def _get_model(self) -> ModelViewModel:
        return self._model

    def _get_needs_model_file(self) -> bool:
        return self._problem is not None and self._problem.needs_file

    def _get_count(self) -> int:
        return len(self._session.photos)

    def _get_ready_count(self) -> int:
        return self._session.count(PhotoState.READY)

    def _get_failed_count(self) -> int:
        return self._session.count(PhotoState.FAILED)

    def _get_current_index(self) -> int:
        return self._session.current.index if self._session.current else -1

    def _get_current_name(self) -> str:
        return self._session.current.path.name if self._session.current else ""

    def _get_current_error(self) -> str:
        return self._session.current.error if self._session.current else ""

    def _get_message(self) -> int:
        engine = self._session.engine or self._problem
        image = self._image
        message = main_message(self._session.current, image.shown, image.broken, engine)
        return self.Message[qml_name(message)].value

    def _get_model_problem(self) -> str:
        return self._problem.reason if self._problem else ""

    def _get_added_count(self) -> int:
        return self._added

    def _get_known_count(self) -> int:
        return self._known

    def _get_empty_folder_count(self) -> int:
        return self._empty_folders

    def _get_refused_count(self) -> int:
        return self._refused

    def _get_reveal_problem(self) -> str:
        return self._reveal_problem

    def _get_photo_folder(self) -> QUrl:
        return folder_url(self._photo_folder)

    def _get_has_image(self) -> bool:
        return self._image.shown is not None

    def _get_has_cutout(self) -> bool:
        return self._image.shown is not None and self._image.shown.mask is not None

    def _get_size(self) -> QSizeF:
        return self._image.size

    def _get_original_tiles(self) -> list[dict[str, object]]:
        return self._image.original_tiles

    def _get_cutout_tiles(self) -> list[dict[str, object]]:
        return self._image.cutout_tiles

    def _get_file_patterns(self) -> str:
        # Some Linux dialogs are case sensitive, and cameras write names like DSC01234.HIF.
        suffixes = [*PHOTO_SUFFIXES, *(suffix.upper() for suffix in PHOTO_SUFFIXES)]
        return " ".join(f"*{suffix}" for suffix in suffixes)

    photos = Property(QObject, _get_photos, constant=True)
    exporter = Property(ExportViewModel, _get_exporter, constant=True)
    model = Property(ModelViewModel, _get_model, constant=True)
    count = Property(int, _get_count, notify=changed)
    readyCount = Property(int, _get_ready_count, notify=changed)
    failedCount = Property(int, _get_failed_count, notify=changed)
    # -1 without photos
    currentIndex = Property(int, _get_current_index, notify=changed)
    currentName = Property(str, _get_current_name, notify=changed)
    currentError = Property(str, _get_current_error, notify=changed)
    message = Property(int, _get_message, notify=changed)
    # Why there is no model, or empty
    modelProblem = Property(str, _get_model_problem, notify=changed)
    # Whether the model has to be downloaded or chosen, as it is missing or damaged
    needsModelFile = Property(bool, _get_needs_model_file, notify=changed)
    # The result of the last opening, until the user goes to a photo or clears the list: how many
    # photos are new, how many were already in the list, how many folders have no photos or cannot
    # be read, and how many addresses are not files on this computer
    addedCount = Property(int, _get_added_count, notify=changed)
    knownCount = Property(int, _get_known_count, notify=changed)
    emptyFolderCount = Property(int, _get_empty_folder_count, notify=changed)
    refusedCount = Property(int, _get_refused_count, notify=changed)
    # Why the file of the current photo could not be shown in the file manager, or empty
    revealProblem = Property(str, _get_reveal_problem, notify=changed)
    # Where the last opened photo is, also after the list is cleared. Empty before the first photo.
    photoFolder = Property(QUrl, _get_photo_folder, notify=changed)
    hasImage = Property(bool, _get_has_image, notify=imageChanged)
    # Whether the image has a cutout that can be shown
    hasCutout = Property(bool, _get_has_cutout, notify=imageChanged)
    # The size of the last photo that was shown, also while the next one is loading, so that the
    # view can stay the same for a photo of equal size.
    photoSize = Property(QSizeF, _get_size, notify=imageChanged)
    # The x, y and source of each Image. They are one property, because QML would otherwise combine
    # the positions of one photo with the sources of another while it updates.
    originalTiles = Property(list, _get_original_tiles, notify=imageChanged)
    cutoutTiles = Property(list, _get_cutout_tiles, notify=imageChanged)
    filePatterns = Property(str, _get_file_patterns, constant=True)
