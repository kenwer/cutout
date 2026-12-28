import errno
import os
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from fake_engine import FakeEngine
from os_errors import missing_file_reason
from PIL import Image

from cutout.core import export, exporter
from cutout.core.export import ExportTarget, OpenPhotos
from cutout.core.exporter import (
    Exporter,
    ExportFailure,
    ExportJob,
    ExportPhase,
    ExportSummary,
    PlanJob,
    WriteJob,
)
from cutout.core.session import Session

SIZE = (60, 50)
IDLE, PLANNING, ASKING, WRITING, CANCELING = ExportPhase


def save_photo(path: Path, spot: tuple[int, int, int, int] | None = (5, 5, 15, 15)) -> Path:
    """Save a photo in which the fake engine finds a spot, or nothing."""
    image = Image.new("RGB", SIZE, "white")
    if spot:
        image.paste("red", spot)
    image.save(path, "PNG")
    return path


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    folder = tmp_path / "export"
    folder.mkdir()
    return folder


@pytest.fixture
def paths(tmp_path: Path) -> list[Path]:
    return [save_photo(tmp_path / f"{number}.png") for number in range(4)]


@pytest.fixture
def session(paths: list[Path]) -> Session:
    session = Session(FakeEngine())
    session.add(paths)
    return session


def compute_all(session: Session) -> None:
    while job := session.start_next_job():
        session.finish(job.number, job.run())


def start_job(export: Exporter) -> ExportJob:
    job = export.start_next_job()
    assert job
    return job


def start_write(export: Exporter) -> WriteJob:
    job = start_job(export)
    assert isinstance(job, WriteJob)
    return job


def finish(session: Session, export: Exporter, job: ExportJob) -> None:
    if photo := export.finish(job, job.run()):
        session.reload(photo)


def plan(session: Session, folder: Path, *, crop: bool = True) -> Exporter:
    """Start an export and look for existing files."""
    export = Exporter(session)
    export.start(folder, crop=crop)
    finish(session, export, start_job(export))
    return export


def run_to_end(
    session: Session, export: Exporter, before: Callable[[ExportJob], None] = lambda job: None
) -> ExportSummary:
    """Take turns between the jobs of the session and those of the export."""
    while export.active:
        if job := export.start_next_job():
            before(job)
            finish(session, export, job)
        elif session_job := session.start_next_job():
            session.finish(session_job.number, session_job.run())
    assert export.summary
    return export.summary


def names(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir())


def size(path: Path) -> tuple[int, int]:
    with Image.open(path) as image:
        return image.size


def test_missing_cutouts_are_awaited(session: Session, folder: Path) -> None:
    summary = run_to_end(session, plan(session, folder))

    assert names(folder) == [f"{number}_cutout.png" for number in range(4)]
    assert summary == ExportSummary(folder, 4, 4, [], canceled=False, added=0)
    assert summary.skipped == 0


@pytest.mark.parametrize(("crop", "expected"), [(True, (31, 31)), (False, SIZE)])
def test_cropping_can_be_chosen(
    session: Session, folder: Path, crop: bool, expected: tuple[int, int]
) -> None:
    run_to_end(session, plan(session, folder, crop=crop))
    assert size(folder / "0_cutout.png") == expected


def test_finished_cutouts_are_written_before_the_others(session: Session, folder: Path) -> None:
    session.select(2)
    while session.photos[2].mask is None:
        job = session.start_next_job()
        assert job
        session.finish(job.number, job.run())

    export = plan(session, folder)

    job = start_write(export)
    assert job.photo.index == 2
    # One at a time
    assert export.start_next_job() is None
    finish(session, export, job)
    # The others wait for the session, which still decides what is computed next.
    assert export.start_next_job() is None
    assert (export.phase, export.done, export.total) == (WRITING, 1, 4)


def test_an_export_needs_photos_and_a_model(paths: list[Path], folder: Path) -> None:
    session = Session()
    export = Exporter(session)
    assert not export.available
    session.add(paths)
    assert not export.available
    export.start(folder, crop=True)
    assert not export.active

    session.engine = FakeEngine()
    assert export.available
    export.start(folder, crop=True)
    assert export.active
    # There is no second export at the same time.
    assert not export.available


def test_failures_do_not_stop_the_others(paths: list[Path], tmp_path: Path, folder: Path) -> None:
    notes = tmp_path / "notes.jpg"
    notes.write_text("not a photo")
    more_notes = tmp_path / "more.jpg"
    more_notes.write_text("not a photo")
    empty = save_photo(tmp_path / "empty.png", spot=None)
    session = Session(FakeEngine())
    session.add([notes, paths[0], empty, more_notes, paths[1], paths[2]])
    compute_all(session)
    paths[1].unlink()

    summary = run_to_end(session, plan(session, folder))

    assert (summary.total, summary.exported) == (6, 2)
    # Equal reasons follow each other.
    assert summary.failures == [
        ExportFailure("notes.jpg", "The photo cannot be read: Not a JPEG, HEIF, PNG or TIFF photo"),
        ExportFailure("more.jpg", "The photo cannot be read: Not a JPEG, HEIF, PNG or TIFF photo"),
        ExportFailure("empty.png", "No object was found"),
        ExportFailure("1.png", f"The photo cannot be read: {missing_file_reason()}"),
    ]
    assert names(folder) == ["0_cutout.png", "2_cutout.png"]


@pytest.mark.parametrize("replace", [True, False])
def test_existing_files_are_asked_about_once(session: Session, folder: Path, replace: bool) -> None:
    for number in (1, 3):
        (folder / f"{number}_cutout.png").write_text("old")

    export = plan(session, folder)

    assert (export.phase, export.existing, export.preparing) == (ASKING, 2, True)
    compute_all(session)
    assert export.start_next_job() is None
    export.answer(replace=replace)
    assert not export.preparing
    assert run_to_end(session, export).exported == 4
    if replace:
        assert names(folder) == [f"{number}_cutout.png" for number in range(4)]
        assert size(folder / "1_cutout.png") == (31, 31)
    else:
        assert {"1_cutout_2.png", "3_cutout_2.png"} < set(names(folder))
        assert (folder / "1_cutout.png").read_text() == "old"


def test_the_question_can_be_canceled(session: Session, folder: Path) -> None:
    (folder / "1_cutout.png").write_text("old")
    export = plan(session, folder)

    export.cancel()

    assert (export.phase, export.summary) == (IDLE, None)
    assert names(folder) == ["1_cutout.png"]


@pytest.mark.parametrize("missing", [True, False])
def test_an_unusable_folder_is_reported(session: Session, folder: Path, missing: bool) -> None:
    if missing:
        folder.rmdir()
    elif os.name == "nt" or os.geteuid() == 0:
        pytest.skip("Cannot make a folder that is write-protected here")
    else:
        folder.chmod(0o500)

    export = plan(session, folder)

    reason = "The folder does not exist" if missing else "The folder is write-protected"
    assert (export.phase, export.problem, export.summary) == (IDLE, reason, None)
    export.start(folder, crop=True)
    assert export.problem == ""


def test_canceling_while_waiting_for_a_cutout_ends_at_once(session: Session, folder: Path) -> None:
    export = plan(session, folder)
    assert export.start_next_job() is None
    assert export.interrupted_by_closing

    export.cancel()

    assert export.phase is IDLE
    summary = export.summary
    assert summary
    assert summary == ExportSummary(folder, 4, 0, [], canceled=True, added=0)
    assert summary.skipped == 4


def test_photos_that_had_failed_before_canceling_are_not_counted_as_skipped(
    paths: list[Path], tmp_path: Path, folder: Path
) -> None:
    notes = tmp_path / "notes.jpg"
    notes.write_text("not a photo")
    session = Session(FakeEngine())
    session.add([*paths, notes])
    compute_all(session)
    export = plan(session, folder)
    finish(session, export, start_write(export))

    export.cancel()

    summary = export.summary
    assert summary
    assert [failure.name for failure in summary.failures] == ["notes.jpg"]
    assert (summary.total, summary.exported, summary.skipped) == (5, 1, 3)


def test_photos_that_are_tried_again_are_skipped_by_canceling(
    session: Session, paths: list[Path], folder: Path
) -> None:
    save_photo(paths[0], spot=None)
    compute_all(session)
    session.add(paths[:1])
    export = plan(session, folder)
    finish(session, export, start_write(export))

    export.cancel()

    summary = export.summary
    assert summary
    assert (summary.exported, summary.failures, summary.skipped) == (1, [], 3)


def test_finished_files_stay_after_canceling(
    session: Session, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    compute_all(session)
    export = plan(session, folder)
    finish(session, export, start_write(export))
    job = start_write(export)

    def cancel_first(
        content: bytes, target: ExportTarget, photos: OpenPhotos, canceled: Callable[[], bool]
    ) -> Path:
        export.cancel()
        return write_export(content, target, photos, canceled)

    write_export = exporter.write_export
    monkeypatch.setattr(exporter, "write_export", cancel_first)
    result = job.run()

    assert export.phase is CANCELING
    assert not export.interrupted_by_closing
    assert export.start_next_job() is None
    export.finish(job, result)
    assert export.phase is IDLE
    assert export.summary == ExportSummary(folder, 4, 1, [], canceled=True, added=0)
    assert names(folder) == ["0_cutout.png"]


def test_canceling_while_looking_for_existing_files_ends_when_that_is_done(
    session: Session, folder: Path
) -> None:
    export = Exporter(session)
    export.start(folder, crop=True)
    job = start_job(export)
    assert isinstance(job, PlanJob)

    export.cancel()

    assert export.phase is CANCELING
    export.finish(job, job.run())
    assert (export.phase, export.summary) == (IDLE, None)


def change(path: Path, corner: int) -> None:
    """Move the spot, so that the old mask would cut out the background."""
    version = path.stat().st_mtime_ns
    save_photo(path, spot=(corner, 5, corner + 10, 15))
    # Not every file system stores the exact time.
    os.utime(path, ns=(version + 10**9, version + 10**9))


def only_red(path: Path) -> bool:
    with Image.open(path) as image:
        colors = {color for _, color in image.getcolors() or []}
    return colors == {(255, 0, 0, 255), (0, 0, 0, 0)}


@pytest.mark.parametrize("while_reading", [True, False])
def test_a_changed_photo_is_cut_out_again(
    session: Session,
    paths: list[Path],
    folder: Path,
    monkeypatch: pytest.MonkeyPatch,
    while_reading: bool,
) -> None:
    compute_all(session)
    export = plan(session, folder)
    if while_reading:
        read_image = exporter.read_image
        todo = [paths[3]]

        def change_first(path: Path) -> object:
            if path in todo:
                todo.remove(path)
                change(path, 40)
            return read_image(path)

        monkeypatch.setattr(exporter, "read_image", change_first)
    else:
        change(paths[3], 40)

    summary = run_to_end(session, export)

    assert summary.exported == 4
    assert size(folder / "3_cutout.png") == (36, 31)
    assert only_red(folder / "3_cutout.png")


def test_a_photo_that_changes_all_the_time_fails(
    session: Session, paths: list[Path], folder: Path
) -> None:
    compute_all(session)

    def change_always(job: ExportJob) -> None:
        if isinstance(job, WriteJob) and job.photo.index == 0:
            change(paths[0], 40)

    summary = run_to_end(session, plan(session, folder), change_always)

    reason = "The photo was changed again and again during the export"
    assert summary.failures == [ExportFailure("0.png", reason)]
    assert summary.exported == 3


def test_a_new_mask_from_the_session_is_not_thrown_away(
    session: Session, paths: list[Path], folder: Path
) -> None:
    compute_all(session)
    export = plan(session, folder)
    job = start_write(export)
    change(paths[0], 40)
    result = job.run()
    session.reload(session.photos[0])
    compute_all(session)

    assert export.finish(job, result) is None

    assert run_to_end(session, export).exported == 4
    assert only_red(folder / "0_cutout.png")


@pytest.mark.parametrize("during", [False, True])
def test_photos_that_are_tried_again_are_awaited(
    session: Session, paths: list[Path], folder: Path, during: bool
) -> None:
    for path in paths[:2]:
        save_photo(path, spot=None)
    compute_all(session)
    save_photo(paths[0])
    if during:
        export = Exporter(session)
        export.start(folder, crop=True)
        # Before the first failure is counted
        session.add(paths[:2])
        finish(session, export, start_job(export))
    else:
        session.add(paths[:2])
        export = plan(session, folder)

    summary = run_to_end(session, export)

    assert summary.exported == 3
    assert summary.failures == [ExportFailure("1.png", "No object was found")]


def test_photos_added_during_the_export_are_protected_but_not_exported(
    session: Session, folder: Path
) -> None:
    old = save_photo(folder / "1_cutout.png")
    before = old.read_bytes()
    export = plan(session, folder)
    export.answer(replace=True)
    finish_first = export.start_next_job()
    assert finish_first is None
    session.add([old])

    summary = run_to_end(session, export)

    assert (summary.total, summary.exported, summary.added) == (4, 4, 1)
    assert old.read_bytes() == before
    assert "1_cutout_2.png" in names(folder)


def test_photo_that_is_added_during_a_write_is_protected(session: Session, folder: Path) -> None:
    old = save_photo(folder / "0_cutout.png")
    before = old.read_bytes()
    compute_all(session)
    export = plan(session, folder)
    export.answer(replace=True)
    job = start_write(export)
    session.add([old])
    assert export.start_next_job() is None

    assert job.run() == folder / "0_cutout_2.png"
    assert old.read_bytes() == before


def test_a_full_disk_fails_every_photo_with_the_same_reason(
    session: Session, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(*_: object) -> None:
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    monkeypatch.setattr(export, "_write", full)

    summary = run_to_end(session, plan(session, folder))

    reason = f"The PNG cannot be written: {os.strerror(errno.ENOSPC)}"
    assert summary.failures == [ExportFailure(f"{number}.png", reason) for number in range(4)]
    assert names(folder) == []


def test_a_folder_that_disappears_is_noticed_without_reading_the_photos(
    session: Session, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    compute_all(session)
    export = plan(session, folder)
    finish(session, export, start_write(export))
    (folder / "0_cutout.png").unlink()
    folder.rmdir()
    monkeypatch.delattr(exporter, "read_image")

    summary = run_to_end(session, export)

    assert summary.exported == 1
    assert {failure.reason for failure in summary.failures} == {
        "The export folder no longer exists"
    }
    assert not folder.exists()


def test_an_unexpected_error_is_a_failure(
    session: Session, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object, **__: object) -> bytes:
        raise MemoryError

    monkeypatch.setattr(exporter, "cutout_png", fail)
    summary = run_to_end(session, plan(session, folder))
    assert {failure.reason for failure in summary.failures} == {"An unexpected error occurred"}


def test_choosing_the_next_job_is_fast_with_many_photos(folder: Path, tmp_path: Path) -> None:
    session = Session(FakeEngine())
    session.add([tmp_path / f"missing-{number}.png" for number in range(1000)])
    export = plan(session, folder)

    start = time.perf_counter()
    assert export.start_next_job() is None

    assert time.perf_counter() - start < 0.1
