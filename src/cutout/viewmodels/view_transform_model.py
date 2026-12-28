"""Zoom and position of the photo for QML."""

from PySide6.QtCore import Property, QObject, QPointF, QRectF, QSizeF, Signal, Slot
from PySide6.QtQml import QmlElement

from cutout.core.view_transform import ViewTransform

QML_IMPORT_NAME = "Cutout"
QML_IMPORT_MAJOR_VERSION = 1


@QmlElement
class ViewTransformModel(QObject):
    """Expose a ViewTransform to QML.

    QML binds viewport, devicePixelRatio and photoSize to what is on the screen, and places the
    photo with scale, offsetX and offsetY.
    """

    changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._transform = ViewTransform()
        self._viewport = QRectF()
        self._pixel_ratio = 1.0

    @Slot()
    def fit(self) -> None:
        """Show the whole photo."""
        self._transform.fit()
        self.changed.emit()

    @Slot()
    def showActualSize(self) -> None:
        """Show one photo pixel per physical screen pixel."""
        self._transform.show_actual_size()
        self.changed.emit()

    @Slot()
    def zoomIn(self) -> None:
        """Zoom in by one step."""
        self._transform.zoom_in()
        self.changed.emit()

    @Slot()
    def zoomOut(self) -> None:
        """Zoom out by one step."""
        self._transform.zoom_out()
        self.changed.emit()

    @Slot(float, QPointF)
    def zoomBy(self, factor: float, point: QPointF) -> None:
        """Zoom around a point of the view."""
        self._transform.zoom_by(factor, (point.x(), point.y()))
        self.changed.emit()

    @Slot(QPointF)
    def panBy(self, delta: QPointF) -> None:
        """Move the photo."""
        self._transform.pan_by((delta.x(), delta.y()))
        self.changed.emit()

    @Slot(QPointF, QPointF, bool, QPointF)
    def scroll(self, pixels: QPointF, angle: QPointF, zoom_key: bool, point: QPointF) -> None:
        """Handle a mouse wheel or trackpad, see ViewTransform.scroll."""
        self._transform.scroll(
            (pixels.x(), pixels.y()), (angle.x(), angle.y()), zoom_key, (point.x(), point.y())
        )
        self.changed.emit()

    def _update_view(self) -> None:
        area = self._viewport
        self._transform.set_view(
            (area.x(), area.y()), (area.width(), area.height()), self._pixel_ratio
        )
        self.changed.emit()

    def _get_viewport(self) -> QRectF:
        return self._viewport

    def _set_viewport(self, viewport: QRectF) -> None:
        self._viewport = viewport
        self._update_view()

    def _get_pixel_ratio(self) -> float:
        return self._pixel_ratio

    def _set_pixel_ratio(self, pixel_ratio: float) -> None:
        self._pixel_ratio = pixel_ratio
        self._update_view()

    def _get_photo_size(self) -> QSizeF:
        return QSizeF(*self._transform.photo_size)

    def _set_photo_size(self, size: QSizeF) -> None:
        self._transform.set_photo_size((size.width(), size.height()))
        self.changed.emit()

    def _get_scale(self) -> float:
        return self._transform.scale

    def _get_offset_x(self) -> float:
        return self._transform.offset[0]

    def _get_offset_y(self) -> float:
        return self._transform.offset[1]

    def _get_shows_pixels(self) -> bool:
        return self._transform.shows_pixels

    def _get_can_zoom_in(self) -> bool:
        return self._transform.can_zoom_in

    def _get_can_zoom_out(self) -> bool:
        return self._transform.can_zoom_out

    # The position of the view in the window and its size, in logical pixels
    viewport = Property(QRectF, _get_viewport, _set_viewport, notify=changed)
    devicePixelRatio = Property(float, _get_pixel_ratio, _set_pixel_ratio, notify=changed)
    photoSize = Property(QSizeF, _get_photo_size, _set_photo_size, notify=changed)
    scale = Property(float, _get_scale, notify=changed)
    offsetX = Property(float, _get_offset_x, notify=changed)
    offsetY = Property(float, _get_offset_y, notify=changed)
    showsPixels = Property(bool, _get_shows_pixels, notify=changed)
    canZoomIn = Property(bool, _get_can_zoom_in, notify=changed)
    canZoomOut = Property(bool, _get_can_zoom_out, notify=changed)
