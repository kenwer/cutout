import errno
import os
import sys
import unicodedata
from collections.abc import Iterator
from pathlib import Path

import pytest

from cutout.core import export
from cutout.core.export import (
    ExportCanceledError,
    ExportTarget,
    OpenPhotos,
    plan_export,
    write_export,
)
from cutout.core.image_files import CutoutError

NEW = b"new" * 1_000_000


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    folder = tmp_path / "export"
    folder.mkdir()
    return folder


def names(photos: list[Path], folder: Path, *, replace: bool = False) -> list[str]:
    targets = plan_export(photos, folder, OpenPhotos(photos), replace_existing=replace)
    assert [target.photo for target in targets] == photos
    return [target.path.name for target in targets]


def plan_one(photo: Path, folder: Path, *, replace: bool = False) -> ExportTarget:
    [target] = plan_export([photo], folder, OpenPhotos([photo]), replace_existing=replace)
    return target


def content(folder: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in folder.iterdir()}


@pytest.fixture
def case_sensitive(tmp_path: Path) -> bool:
    (tmp_path / "case").touch()
    return not (tmp_path / "CASE").exists()


def test_name_of_the_cutout(folder: Path) -> None:
    photos = [Path("/a/beetle.jpg"), Path("/a/fly.2.HIF"), Path("/a/x_cutout.png")]
    assert names(photos, folder) == ["beetle_cutout.png", "fly.2_cutout.png", "x_cutout_cutout.png"]


@pytest.mark.parametrize("replace", [True, False])
def test_equal_names_get_a_number(folder: Path, replace: bool) -> None:
    photos = [Path("/a/beetle.jpg"), Path("/a/beetle.tif"), Path("/b/beetle.jpg")]
    assert names(photos, folder, replace=replace) == [
        "beetle_cutout.png",
        "beetle_cutout_2.png",
        "beetle_cutout_3.png",
    ]


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("Beetle", "bEETLE"),
        ("Käfer", unicodedata.normalize("NFD", "Käfer")),
        ("KÄFER", unicodedata.normalize("NFD", "käfer")),
        ("groß", "GROSS"),
    ],
)
def test_names_that_some_file_systems_take_as_equal(folder: Path, first: str, second: str) -> None:
    photos = [Path(f"/a/{first}.jpg"), Path(f"/b/{second}.jpg")]
    assert names(photos, folder) == [f"{first}_cutout.png", f"{second}_cutout_2.png"]


def test_existing_files_are_found_and_replaced_or_kept(folder: Path) -> None:
    for name in ("a_cutout.png", "a_cutout_2.png", "c_cutout.png"):
        (folder / name).touch()
    photos = [Path("/1/a.jpg"), Path("/1/b.jpg"), Path("/2/a.jpg"), Path("/3/a.jpg")]
    plan = plan_export(photos, folder, OpenPhotos(photos), replace_existing=True)
    assert [(target.path.name, target.replaces) for target in plan] == [
        ("a_cutout.png", True),
        ("b_cutout.png", False),
        ("a_cutout_2.png", True),
        ("a_cutout_3.png", False),
    ]
    plan = plan_export(photos, folder, OpenPhotos(photos), replace_existing=False)
    assert [(target.path.name, target.replaces) for target in plan] == [
        ("a_cutout_3.png", False),
        ("b_cutout.png", False),
        ("a_cutout_4.png", False),
        ("a_cutout_5.png", False),
    ]


def test_existing_file_with_other_case_is_found(folder: Path, case_sensitive: bool) -> None:
    (folder / "BEETLE_CUTOUT.PNG").touch()
    expected = "beetle_cutout.png" if case_sensitive else "beetle_cutout_2.png"
    assert names([Path("/a/beetle.jpg")], folder) == [expected]


def test_only_files_can_be_replaced(folder: Path) -> None:
    (folder / "a_cutout.png").mkdir()
    (folder / "b_cutout.png").symlink_to(folder / "missing")
    photos = [Path("/1/a.jpg"), Path("/1/b.jpg")]
    assert names(photos, folder, replace=True) == ["a_cutout_2.png", "b_cutout_2.png"]


@pytest.mark.parametrize(
    "kind", ["same", "symbolic link", "opened by link", "hard link", "folder link", "missing"]
)
def test_open_photo_is_never_replaced(tmp_path: Path, folder: Path, kind: str) -> None:
    photo = folder / "beetle.jpg"
    photo.touch()
    existing = folder / "beetle_cutout.png"
    other = tmp_path / "other.png"
    match kind:
        case "symbolic link":
            other.write_bytes(b"photo")
            existing.symlink_to(other)
        case "opened by link":
            existing.write_bytes(b"photo")
            other.symlink_to(existing)
        case "hard link":
            other.write_bytes(b"photo")
            existing.hardlink_to(other)
        case "folder link":
            existing.write_bytes(b"photo")
            (tmp_path / "link").symlink_to(folder)
            other = tmp_path / "link" / ".." / "export" / existing.name
        case "missing":
            other = existing
        case _:
            existing.write_bytes(b"photo")
            other = existing
    before = content(folder)

    open_photos = OpenPhotos([photo, other])
    [target, _] = plan_export([photo, other], folder, open_photos, replace_existing=True)
    assert (target.path.name, target.replaces) == ("beetle_cutout_2.png", False)
    # Also if the photo was opened after the export was planned
    late = ExportTarget(photo, folder, replaces=True)
    assert write_export(NEW, late, open_photos) == folder / "beetle_cutout_2.png"
    assert content(folder) == before | {"beetle_cutout_2.png": NEW}


def test_open_photo_with_other_case_is_never_replaced(folder: Path, case_sensitive: bool) -> None:
    (folder / "Beetle_Cutout.png").write_bytes(b"photo")
    photos = [Path("/a/beetle.jpg"), folder / "beetle_CUTOUT.PNG"]
    # The comparison ignores the case everywhere, so the name is also avoided where it is free.
    assert names(photos, folder, replace=True)[0] == "beetle_cutout_2.png"


def test_photo_saved_again_during_the_export_is_not_replaced(tmp_path: Path, folder: Path) -> None:
    photo = folder / "a_cutout.png"
    photo.write_bytes(b"photo")
    open_photos = OpenPhotos([photo])
    # Like an image editor that saves by renaming a new file
    (tmp_path / "saved").write_bytes(b"edited")
    (tmp_path / "saved").replace(photo)
    write_export(NEW, ExportTarget(Path("/a/a.jpg"), folder, replaces=True), open_photos)
    assert content(folder) == {"a_cutout.png": b"edited", "a_cutout_2.png": NEW}


@pytest.mark.parametrize("replace", [True, False])
def test_write(folder: Path, replace: bool) -> None:
    (folder / "a_cutout.png").write_bytes(b"old")
    target = plan_one(Path("/a/a.jpg"), folder, replace=replace)
    path = write_export(NEW, target, OpenPhotos([]))
    assert path == target.path
    if replace:
        assert content(folder) == {"a_cutout.png": NEW}
    else:
        assert content(folder) == {"a_cutout.png": b"old", "a_cutout_2.png": NEW}


def test_exported_file_has_the_usual_permissions(folder: Path) -> None:
    (folder / "normal").touch()
    path = write_export(NEW, plan_one(Path("/a/a.jpg"), folder), OpenPhotos([]))
    assert path.stat().st_mode == (folder / "normal").stat().st_mode


@pytest.mark.parametrize("replace", [True, False])
def test_file_that_appears_after_planning_is_kept(folder: Path, replace: bool) -> None:
    target = plan_one(Path("/a/a.jpg"), folder, replace=replace)
    (folder / "a_cutout.png").write_bytes(b"other")
    (folder / "a_cutout_2.png").write_bytes(b"other")
    assert write_export(NEW, target, OpenPhotos([])).name == "a_cutout_3.png"
    assert content(folder) == {
        "a_cutout.png": b"other",
        "a_cutout_2.png": b"other",
        "a_cutout_3.png": NEW,
    }


@pytest.fixture(params=["nothing", "replace", "keep"])
def target(request: pytest.FixtureRequest, folder: Path) -> ExportTarget:
    """Return a target in a folder without or with an existing file."""
    if request.param != "nothing":
        (folder / "a_cutout.png").write_bytes(b"old")
    return plan_one(Path("/a/a.jpg"), folder, replace=request.param == "replace")


@pytest.mark.parametrize("checks", range(5))
def test_canceling_leaves_the_folder_unchanged(
    folder: Path, target: ExportTarget, checks: int
) -> None:
    def cancel_later() -> Iterator[bool]:
        yield from [False] * checks
        yield True

    before = content(folder)
    answers = cancel_later()
    if checks == 4:
        # One question before each of the three parts, and one before the file gets its name
        write_export(NEW, target, OpenPhotos([]), lambda: next(answers))
        assert content(folder) == before | {target.path.name: NEW}
        return
    with pytest.raises(ExportCanceledError):
        write_export(NEW, target, OpenPhotos([]), lambda: next(answers))
    assert content(folder) == before


@pytest.mark.parametrize("step", ["write", "rename"])
def test_failure_leaves_the_folder_unchanged(
    folder: Path, target: ExportTarget, step: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = content(folder)
    seen: list[set[str]] = []

    def fail(*_: object) -> None:
        seen.append(set(content(folder)) - set(before))
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    if step == "write":
        monkeypatch.setattr(export.os, "fsync", fail)
    else:
        monkeypatch.setattr(Path, "replace", fail)
    with pytest.raises(CutoutError, match=os.strerror(errno.ENOSPC)):
        write_export(NEW, target, OpenPhotos([]))
    assert any(name.endswith(".tmp") for name in seen[0])
    assert content(folder) == before


@pytest.mark.skipif(sys.platform == "win32", reason="Windows ignores the mode of a folder")
def test_folder_without_write_permission(folder: Path, target: ExportTarget) -> None:
    before = content(folder)
    folder.chmod(0o555)
    try:
        with pytest.raises(CutoutError, match=os.strerror(errno.EACCES)):
            write_export(NEW, target, OpenPhotos([]))
    finally:
        folder.chmod(0o755)
    assert content(folder) == before


def test_missing_folder(tmp_path: Path) -> None:
    target = plan_one(Path("/a/a.jpg"), tmp_path / "missing")
    with pytest.raises(CutoutError, match=os.strerror(errno.ENOENT)):
        write_export(NEW, target, OpenPhotos([]))


def test_too_long_name(folder: Path) -> None:
    target = plan_one(Path("/a") / ("a" * 250 + ".jpg"), folder)
    # What Windows answers to opening such a file
    code = errno.EINVAL if sys.platform == "win32" else errno.ENAMETOOLONG
    with pytest.raises(CutoutError, match=os.strerror(code)):
        write_export(NEW, target, OpenPhotos([]))
    assert content(folder) == {}
