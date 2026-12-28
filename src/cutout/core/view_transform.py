"""Zoom and position of the photo in its view.

Points and distances in the view are in logical pixels, as reported by the mouse. A high DPI
screen has several physical pixels per logical pixel, and their ratio is the pixel ratio.
"""

import math

MAX_ZOOM = 8.0
ZOOM_PER_WHEEL_NOTCH = 1.25
ZOOM_PER_STEP = 1.25
WHEEL_NOTCH = 120

type Point = tuple[float, float]
type Size = tuple[float, float]


class ViewTransform:
    """Where the photo is in the view, and how large.

    The view is fitted until the user zooms, and stays fitted when it is resized. After that, a
    resize keeps the zoom and the photo point in the center. The photo cannot be moved out of the
    view: it is centered while it is smaller, and leaves no gap at the edges while it is larger.
    """

    def __init__(self) -> None:
        self._photo: Size = (0.0, 0.0)
        self._view: Size = (0.0, 0.0)
        self._origin: Point = (0.0, 0.0)
        self._pixel_ratio = 1.0
        # Physical pixels per photo pixel, so that 100% stays 100% on a screen with another ratio.
        self._zoom = 1.0
        self._offset: Point = (0.0, 0.0)
        self._fitted = True

    @property
    def photo_size(self) -> Size:
        """The size of the photo in photo pixels."""
        return self._photo

    @property
    def zoom(self) -> float:
        """Physical screen pixels per photo pixel, so 1.0 is 100%."""
        return self._zoom

    @property
    def scale(self) -> float:
        """Logical pixels per photo pixel."""
        return self._zoom / self._pixel_ratio

    @property
    def offset(self) -> Point:
        """The position in the view of the top left corner of the photo.

        At 100% the photo pixels lie exactly on physical pixels. Otherwise each would be spread
        over its neighbors, and the photo would be blurred.
        """
        if self._zoom != 1:
            return self._offset
        x, y = (
            round((origin + offset) * self._pixel_ratio) / self._pixel_ratio - origin
            for origin, offset in zip(self._origin, self._offset, strict=True)
        )
        return x, y

    @property
    def fitted(self) -> bool:
        """Whether the view follows its size to show the whole photo."""
        return self._fitted

    @property
    def shows_pixels(self) -> bool:
        """Whether to show photo pixels unchanged, instead of blending neighbors.

        At 100% they match the physical pixels. From 200% on they are large enough to be seen as
        squares, but in between some would look larger than others.
        """
        return self._zoom == 1 or self._zoom >= 2

    def set_photo_size(self, size: Size) -> None:
        """Fit a photo of another size. For the same size, zoom and position stay the same."""
        if size != self._photo:
            self._photo = size
            self.fit()

    def set_view(self, origin: Point, size: Size, pixel_ratio: float) -> None:
        """Set the position of the view in its window, its size, and the pixel ratio."""
        if (origin, size, pixel_ratio) == (self._origin, self._view, self._pixel_ratio):
            return
        center = self.photo_point(self._center())
        self._origin = origin
        self._view = size
        self._pixel_ratio = pixel_ratio
        if self._fitted:
            self.fit()
        else:
            self._place(self._zoom, center, self._center())

    def fit(self) -> None:
        """Show the whole photo as large as possible, and keep it fitted."""
        self._fitted = True
        self._zoom = self._fit_zoom()
        self._offset = self._clamp((0.0, 0.0))

    def show_actual_size(self) -> None:
        """Show one photo pixel per physical screen pixel, around the center of the view."""
        self._zoom_to(1.0, self._center())

    def zoom_by(self, factor: float, point: Point) -> None:
        """Zoom, keeping the photo point under a point of the view in place."""
        if not (math.isfinite(factor) and factor > 0):
            return
        smallest, largest = self._limits()
        zoom = min(max(self._zoom * factor, smallest), largest)
        if zoom != self._zoom:
            self._zoom_to(zoom, point)

    @property
    def can_zoom_in(self) -> bool:
        """Whether the photo can be shown larger."""
        return self._zoom < self._limits()[1]

    @property
    def can_zoom_out(self) -> bool:
        """Whether the photo can be shown smaller."""
        return self._zoom > self._limits()[0]

    def zoom_in(self) -> None:
        """Zoom in by one step, around the center of the view."""
        self.zoom_by(ZOOM_PER_STEP, self._center())

    def zoom_out(self) -> None:
        """Zoom out by one step, around the center of the view."""
        self.zoom_by(1 / ZOOM_PER_STEP, self._center())

    def pan_by(self, delta: Point) -> None:
        """Move the photo by a distance in the view."""
        self._offset = self._clamp((self._offset[0] + delta[0], self._offset[1] + delta[1]))

    def scroll(self, pixels: Point, angle: Point, zoom_key: bool, point: Point) -> None:
        """Zoom with a mouse wheel and pan with a trackpad.

        Only devices that scroll smoothly report a distance in pixels. The angle is in eighths
        of a degree. With the zoom key held, every device zooms.
        """
        if zoom_key or pixels == (0, 0):
            self.zoom_by(ZOOM_PER_WHEEL_NOTCH ** (angle[1] / WHEEL_NOTCH), point)
        else:
            self.pan_by(pixels)

    def photo_point(self, point: Point) -> Point:
        """Return the photo point, in photo pixels, that is under a point of the view."""
        x, y = self._offset
        return (point[0] - x) / self.scale, (point[1] - y) / self.scale

    def _center(self) -> Point:
        return self._view[0] / 2, self._view[1] / 2

    def _fit_zoom(self) -> float:
        if min(*self._photo, *self._view) <= 0:
            return 1.0
        ratios = (view / photo for view, photo in zip(self._view, self._photo, strict=True))
        return min(ratios) * self._pixel_ratio

    def _limits(self) -> tuple[float, float]:
        fit = self._fit_zoom()
        return min(fit, 1.0), max(fit, MAX_ZOOM)

    def _zoom_to(self, zoom: float, point: Point) -> None:
        self._fitted = False
        self._place(zoom, self.photo_point(point), point)

    def _place(self, zoom: float, photo_point: Point, point: Point) -> None:
        self._zoom = zoom
        x, y = (
            position - photo * self.scale
            for position, photo in zip(point, photo_point, strict=True)
        )
        self._offset = self._clamp((x, y))

    def _clamp(self, offset: Point) -> Point:
        def clamp(position: float, photo: float, view: float) -> float:
            free = view - photo * self.scale
            return free / 2 if free >= 0 else min(0.0, max(free, position))

        return (
            clamp(offset[0], self._photo[0], self._view[0]),
            clamp(offset[1], self._photo[1], self._view[1]),
        )
