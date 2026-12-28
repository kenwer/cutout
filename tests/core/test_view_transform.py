import math

import pytest

from cutout.core.view_transform import MAX_ZOOM, ZOOM_PER_STEP, ZOOM_PER_WHEEL_NOTCH, ViewTransform

PIXEL_RATIOS = [1.0, 1.25, 1.5, 2.0]


def make_transform(
    photo: tuple[float, float] = (4000, 3000),
    view: tuple[float, float] = (800, 500),
    pixel_ratio: float = 1.0,
    origin: tuple[float, float] = (0, 0),
) -> ViewTransform:
    transform = ViewTransform()
    transform.set_view(origin, view, pixel_ratio)
    transform.set_photo_size(photo)
    return transform


@pytest.mark.parametrize("pixel_ratio", PIXEL_RATIOS)
def test_photo_starts_fitted_and_centered(pixel_ratio: float) -> None:
    transform = make_transform(pixel_ratio=pixel_ratio)

    assert transform.fitted
    assert transform.scale == pytest.approx(500 / 3000)
    assert transform.offset == pytest.approx(((800 - 4000 / 6) / 2, 0))


@pytest.mark.parametrize("pixel_ratio", PIXEL_RATIOS)
def test_actual_size_is_one_photo_pixel_per_physical_pixel(pixel_ratio: float) -> None:
    transform = make_transform(pixel_ratio=pixel_ratio)

    transform.show_actual_size()

    assert transform.zoom == 1
    assert transform.scale * pixel_ratio == pytest.approx(1)
    assert not transform.fitted


@pytest.mark.parametrize("pixel_ratio", PIXEL_RATIOS)
@pytest.mark.parametrize("photo", [(4001, 3001), (101, 99)])
def test_actual_size_aligns_photo_pixels_with_physical_pixels(
    pixel_ratio: float, photo: tuple[float, float]
) -> None:
    origin = (201, 57)
    transform = make_transform(photo, (801, 501), pixel_ratio, origin)

    transform.show_actual_size()
    for _ in range(5):
        transform.pan_by((0.3, -0.7))
        for start, offset in zip(origin, transform.offset, strict=True):
            physical = (start + offset) * pixel_ratio
            assert physical == pytest.approx(round(physical), abs=1e-6)


def test_slow_pan_at_actual_size_adds_up() -> None:
    transform = make_transform()
    transform.show_actual_size()
    start = transform.offset[0]

    for _ in range(10):
        transform.pan_by((-0.3, 0))

    assert transform.offset[0] == start - 3


@pytest.mark.parametrize("pixel_ratio", PIXEL_RATIOS)
@pytest.mark.parametrize("point", [(0, 0), (400, 250), (650, 120)])
def test_zoom_keeps_the_photo_point_under_the_pointer(
    pixel_ratio: float, point: tuple[float, float]
) -> None:
    transform = make_transform(pixel_ratio=pixel_ratio)
    transform.show_actual_size()
    before = transform.photo_point(point)

    for factor in (1.1, 1.7, 0.8, 1.3):
        transform.zoom_by(factor, point)
        assert transform.photo_point(point) == pytest.approx(before)

    assert transform.zoom == pytest.approx(1.1 * 1.7 * 0.8 * 1.3)


def test_zoom_has_limits() -> None:
    transform = make_transform()

    transform.zoom_by(1000, (0, 0))
    assert transform.zoom == MAX_ZOOM
    transform.zoom_by(0.00001, (0, 0))
    assert transform.scale == pytest.approx(500 / 3000)


def test_steps_zoom_around_the_center_until_the_limits() -> None:
    transform = make_transform()
    assert transform.can_zoom_in and not transform.can_zoom_out
    transform.show_actual_size()
    center = transform.photo_point((400, 250))

    transform.zoom_in()
    assert transform.zoom == ZOOM_PER_STEP
    assert transform.photo_point((400, 250)) == pytest.approx(center)
    transform.zoom_out()
    assert transform.zoom == 1

    transform.zoom_by(1000, (0, 0))
    assert transform.can_zoom_out and not transform.can_zoom_in


def test_photo_smaller_than_the_view_can_be_shown_at_actual_size() -> None:
    transform = make_transform(photo=(80, 50))
    assert transform.zoom == 10

    transform.zoom_by(0.0001, (0, 0))

    assert transform.zoom == 1
    assert transform.offset == (360, 225)


@pytest.mark.parametrize("factor", [0, -1, math.nan, math.inf])
def test_meaningless_zoom_is_ignored(factor: float) -> None:
    transform = make_transform()

    transform.zoom_by(factor, (0, 0))

    assert transform.fitted


def test_pan_moves_the_photo_and_stops_at_its_edges() -> None:
    transform = make_transform()
    transform.show_actual_size()
    x, y = transform.offset

    transform.pan_by((10, -20))
    assert transform.offset == (x + 10, y - 20)
    transform.pan_by((1e6, 1e6))
    assert transform.offset == (0, 0)
    transform.pan_by((-1e6, -1e6))
    assert transform.offset == (800 - 4000, 500 - 3000)


def test_fitted_photo_cannot_be_moved_and_follows_the_view() -> None:
    transform = make_transform()
    offset = transform.offset

    transform.pan_by((30, 30))
    assert transform.offset == offset
    transform.set_view((0, 0), (400, 3000), 1)

    assert transform.scale == pytest.approx(0.1)


def test_resize_keeps_zoom_and_center() -> None:
    transform = make_transform()
    transform.zoom_by(5, (700, 100))
    zoom = transform.zoom
    center = transform.photo_point((400, 250))

    transform.set_view((0, 0), (600, 400), 1)

    assert transform.zoom == zoom
    assert transform.photo_point((300, 200)) == pytest.approx(center)


def test_actual_size_stays_on_a_screen_with_another_pixel_ratio() -> None:
    transform = make_transform(pixel_ratio=2)
    transform.show_actual_size()

    transform.set_view((0, 0), (800, 500), 1)

    assert transform.zoom == 1
    assert transform.scale == 1


def test_only_a_photo_of_another_size_is_fitted_again() -> None:
    transform = make_transform()
    transform.zoom_by(5, (700, 100))
    offset = transform.offset

    transform.set_photo_size((4000, 3000))
    assert transform.offset == offset
    transform.set_photo_size((3000, 4000))
    assert transform.fitted


def test_mouse_wheel_zooms() -> None:
    transform = make_transform()
    zoom = transform.zoom

    transform.scroll((0, 0), (0, 240), False, (100, 100))

    assert transform.zoom == pytest.approx(zoom * ZOOM_PER_WHEEL_NOTCH**2)


def test_trackpad_pans_in_both_directions() -> None:
    transform = make_transform()
    transform.show_actual_size()
    x, y = transform.offset

    transform.scroll((5, -7), (10, -14), False, (100, 100))
    transform.scroll((3, 0), (6, 0), False, (100, 100))

    assert transform.zoom == 1
    assert transform.offset == (x + 8, y - 7)


def test_trackpad_zooms_with_the_zoom_key() -> None:
    transform = make_transform()
    transform.show_actual_size()

    transform.scroll((0, -60), (0, -120), True, (100, 100))

    assert transform.zoom == pytest.approx(1 / ZOOM_PER_WHEEL_NOTCH)


@pytest.mark.parametrize(
    ("zoom", "expected"), [(0.9, False), (1, True), (1.9, False), (2, True), (8, True)]
)
def test_pixels_are_shown_unchanged_at_100_and_from_200_percent(
    zoom: float, expected: bool
) -> None:
    transform = make_transform()
    transform.show_actual_size()

    transform.zoom_by(zoom, (0, 0))

    assert transform.shows_pixels == expected


def test_nothing_fails_without_a_photo_or_a_view() -> None:
    transform = ViewTransform()

    transform.fit()
    transform.show_actual_size()
    transform.zoom_by(2, (5, 5))
    transform.pan_by((1, 1))
    transform.set_view((0, 0), (0, 0), 2)
    transform.set_photo_size((100, 100))

    assert transform.fitted
