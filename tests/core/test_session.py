from collections.abc import Callable
from pathlib import Path

import pytest
from fake_engine import FakeEngine
from os_errors import missing_file_reason
from PIL import Image

from cutout.core.session import ComputeJob, DecodedPhoto, Job, LoadJob, PhotoState, Session

WAITING, LOADING, COMPUTING, READY, FAILED = PhotoState
SIZE = (40, 30)


class BrokenEngine:
    def find_object(self, pixels: bytes, size: tuple[int, int]) -> bytes | None:
        raise RuntimeError("out of memory")


def save_photo(path: Path, *, spot: bool = True, size: tuple[int, int] = SIZE) -> Path:
    """Save a photo in which the fake engine finds a spot, or nothing."""
    image = Image.new("RGB", size, "white")
    if spot:
        image.paste("red", (5, 5, 15, 15))
    image.save(path, "PNG")
    return path


@pytest.fixture
def paths(tmp_path: Path) -> list[Path]:
    return [save_photo(tmp_path / f"{number}.png") for number in range(8)]


def start_jobs(session: Session) -> list[Job]:
    return list(iter(session.start_next_job, None))


def finish(session: Session, job: Job) -> None:
    session.finish(job.number, job.run())


def run_all(session: Session, check: Callable[[list[Job]], None] | None = None) -> list[Job]:
    """Run jobs until there are none left, the longest running one first, and return them."""
    done: list[Job] = []
    running = start_jobs(session)
    while running:
        if check:
            check(running)
        job = running.pop(0)
        finish(session, job)
        done.append(job)
        running += start_jobs(session)
    return done


def computed(jobs: list[Job]) -> list[int]:
    return [job.photo.index for job in jobs if isinstance(job, ComputeJob)]


def loaded(jobs: list[Job]) -> list[int]:
    return [job.photo.index for job in jobs if isinstance(job, LoadJob)]


def states(session: Session) -> list[PhotoState]:
    return [photo.state for photo in session.photos]


def decoded(session: Session) -> list[int]:
    return [photo.index for photo in session.photos if photo.decoded]


def test_an_empty_session_has_no_current_photo_and_no_jobs() -> None:
    session = Session(FakeEngine())
    assert session.current is None
    assert session.start_next_job() is None


def test_a_photo_goes_through_all_states(paths: list[Path]) -> None:
    session = Session(FakeEngine())
    session.add(paths[:1])
    photo = session.photos[0]
    assert session.current is photo
    assert photo.state is WAITING

    [job] = start_jobs(session)
    assert photo.state is LOADING
    finish(session, job)
    assert photo.state is WAITING
    assert photo.decoded
    assert photo.decoded.size == SIZE

    [job] = start_jobs(session)
    assert photo.state is COMPUTING
    finish(session, job)
    assert photo.state is READY
    assert photo.mask
    assert photo.mask.decompress() == FakeEngine().find_object(photo.decoded.pixels, SIZE)
    assert start_jobs(session) == []


def test_the_current_photo_is_computed_first_and_then_the_nearest(paths: list[Path]) -> None:
    session = Session(FakeEngine())
    session.add(paths)
    session.select(5)
    jobs = run_all(session)
    assert computed(jobs) == [5, 6, 4, 7, 3, 2, 1, 0]
    assert states(session) == [READY] * 8


def test_loading_and_computing_overlap_but_there_is_only_one_job_of_each(
    paths: list[Path],
) -> None:
    session = Session(FakeEngine())
    session.add(paths)
    most = 0

    def check(running: list[Job]) -> None:
        nonlocal most
        most = max(most, len(running))
        kinds = [type(job) for job in running]
        assert len(kinds) == len(set(kinds))

    run_all(session, check)
    assert most == 2


def test_selecting_another_photo_changes_the_order_of_jobs_not_started(paths: list[Path]) -> None:
    session = Session(FakeEngine())
    session.add(paths)
    [load] = start_jobs(session)
    finish(session, load)
    running = start_jobs(session)
    assert computed(running) == [0]
    session.select(6)
    for job in running:
        finish(session, job)
    assert session.photos[0].state is READY
    assert computed(run_all(session)) == [6, 7, 5, 4, 3, 2, 1]


def test_the_engine_is_kept_free_while_the_current_photo_loads(paths: list[Path]) -> None:
    session = Session(FakeEngine())
    session.add(paths)
    finish(session, start_jobs(session)[0])
    compute, load = start_jobs(session)
    finish(session, load)
    session.select(2)
    finish(session, compute)
    # Photo 1 is decoded, but would delay photo 2.
    assert decoded(session) == [1]
    running = start_jobs(session)
    assert loaded(running) == [2]
    assert computed(running) == []


def test_unreadable_photos_and_photos_without_object_do_not_stop_the_others(
    paths: list[Path], tmp_path: Path
) -> None:
    text = tmp_path / "text.jpg"
    text.write_text("text")
    plain = save_photo(tmp_path / "plain.png", spot=False)
    session = Session(FakeEngine())
    session.add([tmp_path / "missing.jpg", text, plain, paths[0]])
    run_all(session)
    assert states(session) == [FAILED, FAILED, FAILED, READY]
    assert [photo.error for photo in session.photos] == [
        missing_file_reason(),
        "Not a JPEG, HEIF, PNG or TIFF photo",
        "No object was found",
        "",
    ]


def test_an_error_of_the_engine_fails_the_photo_and_not_the_session(
    paths: list[Path], caplog: pytest.LogCaptureFixture
) -> None:
    session = Session(BrokenEngine())
    session.add(paths[:2])
    run_all(session)
    assert states(session) == [FAILED, FAILED]
    assert "unexpected" in session.photos[0].error
    assert "out of memory" in caplog.text


def test_a_failed_photo_without_object_can_still_be_shown(tmp_path: Path) -> None:
    session = Session(FakeEngine())
    session.add([save_photo(tmp_path / f"{number}.png", spot=False) for number in range(4)])
    run_all(session)
    session.select(3)
    assert 3 not in decoded(session)
    jobs = run_all(session)
    assert computed(jobs) == []
    assert 3 in decoded(session)
    assert states(session) == [FAILED] * 4


@pytest.mark.parametrize("kind", [LoadJob, ComputeJob])
def test_late_results_are_discarded_also_if_the_file_is_open_again(
    paths: list[Path], kind: type[Job]
) -> None:
    session = Session(FakeEngine())
    session.add(paths[:1])
    [late] = start_jobs(session)
    if kind is ComputeJob:
        finish(session, late)
        [late] = start_jobs(session)
    assert isinstance(late, kind)

    session.clear()
    assert session.current is None
    session.add(paths[:1])
    finish(session, late)
    photo = session.photos[0]
    assert photo.state is WAITING
    assert photo.decoded is None
    assert photo.mask is None
    assert loaded(run_all(session)) == [0]
    assert photo.state is READY


def test_a_discarded_model_call_still_occupies_the_engine(paths: list[Path]) -> None:
    session = Session(FakeEngine())
    session.add(paths[:1])
    finish(session, start_jobs(session)[0])
    [late] = start_jobs(session)
    session.clear()
    session.add(paths[1:2])
    [load] = start_jobs(session)
    finish(session, load)
    assert start_jobs(session) == []
    finish(session, late)
    assert computed(start_jobs(session)) == [0]


def test_photos_wait_for_the_model(paths: list[Path]) -> None:
    session = Session()
    session.add(paths)
    session.select(3)
    assert loaded(run_all(session)) == [3, 4, 2]
    assert decoded(session) == [2, 3, 4]
    assert states(session) == [WAITING] * 8

    session.engine = FakeEngine()
    assert computed(run_all(session)) == [3, 4, 2, 5, 1, 6, 0, 7]
    assert states(session) == [READY] * 8


def test_few_photos_stay_decoded_and_all_masks_are_kept_compressed(tmp_path: Path) -> None:
    size = (300, 200)
    session = Session(FakeEngine())
    session.add([save_photo(tmp_path / f"{number}.png", size=size) for number in range(20)])
    session.select(10)
    most = 0

    def check(running: list[Job]) -> None:
        nonlocal most
        # A job can hold the pixels of a photo that the session has dropped.
        # Counted by identity, because all photos look the same and can have the same time.
        held = {id(photo.decoded) for photo in session.photos if photo.decoded}
        held |= {id(job.decoded) for job in running if isinstance(job, ComputeJob)}
        most = max(most, len(held))
        if len(running) == 2 and session.photos[10].mask:
            # Also covers photos that are no longer wanted when their job is done.
            session.select((running[0].photo.index + 7) % 20)

    run_all(session, check)
    # Three around the current photo, one that is computed and the next one to compute
    assert 3 < most <= 5
    session.select(10)
    run_all(session)
    assert decoded(session) == [9, 10, 11]

    masks = [photo.mask for photo in session.photos if photo.mask]
    assert len(masks) == 20
    mask_size = size[0] * size[1] * 2
    assert all(len(mask.decompress()) == mask_size for mask in masks)
    assert sum(len(mask.data) for mask in masks) < 20 * mask_size / 10


def test_a_dropped_photo_is_loaded_again_and_keeps_its_mask(paths: list[Path]) -> None:
    session = Session(FakeEngine())
    session.add(paths)
    run_all(session)
    session.select(7)
    photo = session.photos[0]
    mask = photo.mask
    assert 0 not in decoded(session)

    session.select(0)
    [job] = start_jobs(session)
    assert job.photo is photo
    assert photo.state is READY
    finish(session, job)
    assert 0 in decoded(session)
    assert photo.state is READY
    assert photo.mask is mask
    assert computed(run_all(session)) == []


def test_a_file_that_changed_since_is_computed_again(paths: list[Path]) -> None:
    session = Session(FakeEngine())
    session.add(paths)
    run_all(session)
    session.select(7)
    save_photo(paths[0], size=(20, 20))
    session.select(0)
    assert computed(run_all(session)) == [0]
    mask = session.photos[0].mask
    assert mask
    assert len(mask.decompress()) == 20 * 20 * 2


def test_a_file_that_is_gone_fails_and_is_ready_again_after_opening_it(
    paths: list[Path], tmp_path: Path
) -> None:
    session = Session(FakeEngine())
    session.add(paths)
    run_all(session)
    session.select(7)
    paths[0].rename(tmp_path / "moved.png")
    session.select(0)
    run_all(session)
    assert session.photos[0].state is FAILED

    (tmp_path / "moved.png").rename(paths[0])
    session.add([paths[0]])
    assert len(session.photos) == 8
    assert session.photos[0].state is FAILED
    jobs = run_all(session)
    assert loaded(jobs) == [0]
    assert computed(jobs) == []
    assert session.photos[0].state is READY


def test_the_same_file_is_listed_once(paths: list[Path], tmp_path: Path) -> None:
    session = Session(FakeEngine())
    link, hard_link = tmp_path / "link.png", tmp_path / "hard.png"
    link.symlink_to(paths[0])
    hard_link.hardlink_to(paths[0])
    folder = tmp_path / "folder"
    folder.mkdir()
    missing = tmp_path / "missing.png"
    session.add([paths[0], paths[0], link, hard_link, folder / ".." / "0.png", missing])
    session.add([paths[0], missing, paths[1]])
    assert [photo.path for photo in session.photos] == [paths[0], missing, paths[1]]


def test_a_new_file_is_not_mistaken_for_a_deleted_one(paths: list[Path], tmp_path: Path) -> None:
    session = Session(FakeEngine())
    session.add(paths[:1])
    # Moving keeps the number of the file, like a new file that gets the number of a deleted one.
    other = paths[0].rename(tmp_path / "other.png")
    session.add([other])
    assert [photo.path for photo in session.photos] == [paths[0], other]


@pytest.mark.parametrize("reason", ["missing", "no object"])
def test_a_photo_that_is_opened_again_stays_failed_until_its_new_result(
    tmp_path: Path, reason: str
) -> None:
    path = tmp_path / "photo.png"
    if reason == "no object":
        save_photo(path, spot=False)
    session = Session(FakeEngine())
    session.add([path])
    run_all(session)
    assert states(session) == [FAILED]
    save_photo(path)

    session.add([path])

    seen: list[PhotoState] = []

    def check(running: list[Job]) -> None:
        seen.extend(states(session))
        # Opening it once more does not start over.
        session.add([path])
        assert session.next_failed() is session.photos[0]

    # The file is read again, also if the photo was still decoded.
    jobs = run_all(session, check)
    assert (loaded(jobs), computed(jobs)) == ([0], [0])
    assert seen == [FAILED, FAILED]
    assert states(session) == [READY]
    assert session.next_failed() is None


def test_a_photo_that_fails_again_has_the_new_reason(tmp_path: Path) -> None:
    path = tmp_path / "photo.png"
    session = Session(FakeEngine())
    session.add([path])
    run_all(session)
    photo = session.photos[0]
    before = photo.error
    save_photo(path, spot=False)
    session.add([path])
    assert photo.error == before
    run_all(session)
    assert photo.error == "No object was found"
    # It is not tried forever.
    assert start_jobs(session) == []


def test_without_a_model_a_photo_has_failed_until_it_can_be_read(paths: list[Path]) -> None:
    session = Session()
    paths[0].rename(paths[0].with_suffix(".moved"))
    session.add(paths)
    run_all(session)
    session.select(7)
    paths[0].with_suffix(".moved").rename(paths[0])

    # Also far away from the current photo, where the others are not loaded
    session.add(paths)

    assert states(session)[0] is FAILED
    assert 0 in loaded(run_all(session))
    assert states(session) == [WAITING] * 8
    assert decoded(session) == [6, 7]


def test_a_failed_photo_whose_file_changed_stays_failed_until_its_new_result(
    paths: list[Path],
) -> None:
    session = Session(FakeEngine())
    save_photo(paths[0], spot=False)
    session.add(paths)
    run_all(session)
    session.select(7)
    save_photo(paths[0])
    session.select(0)

    seen: list[PhotoState] = []
    jobs = run_all(session, lambda _: seen.append(states(session)[0]))

    assert computed(jobs) == [0]
    assert set(seen) == {FAILED, READY}
    assert states(session)[0] is READY


def test_adding_photos_keeps_the_current_one_and_the_results(paths: list[Path]) -> None:
    session = Session(FakeEngine())
    session.add(paths[:2])
    run_all(session)
    session.select(1)
    session.add(paths[2:4])
    assert session.current is session.photos[1]
    assert states(session) == [READY, READY, WAITING, WAITING]
    assert computed(run_all(session)) == [2, 3]


def test_a_photo_that_was_left_while_loading_does_not_stay_decoded(paths: list[Path]) -> None:
    session = Session()
    session.add(paths)
    [job] = start_jobs(session)
    session.select(7)
    result = job.run()
    assert isinstance(result, DecodedPhoto)
    session.finish(job.number, result)
    assert decoded(session) == []
    assert states(session)[0] is WAITING


def test_steps_stop_at_the_ends_of_the_list(paths: list[Path]) -> None:
    empty = Session()
    empty.step(1)
    assert empty.current is None
    session = Session()
    session.add(paths[:3])
    visited: list[int] = []
    for distance in (-1, 1, 1, 1, -1):
        session.step(distance)
        assert session.current
        visited.append(session.current.index)
    assert visited == [0, 1, 2, 2, 1]


def test_failed_photos_are_counted_and_found_in_turn(paths: list[Path]) -> None:
    session = Session(FakeEngine())
    assert session.next_failed() is None
    save_photo(paths[2], spot=False)
    paths[5].write_text("not a photo")
    session.add(paths)
    run_all(session)
    assert (session.count(READY), session.count(FAILED), session.count(WAITING)) == (6, 2, 0)

    visited: list[int] = []
    for _ in range(3):
        photo = session.next_failed()
        assert photo
        session.select(photo.index)
        visited.append(photo.index)
    assert visited == [2, 5, 2]
    # The only failed photo is found again, also if it is the current one.
    session.add([save_photo(paths[5])])
    run_all(session)
    assert session.next_failed() is session.photos[2]
