import hashlib
from pathlib import Path

import pytest

from cutout.core.birefnet import load_birefnet
from cutout.core.model_file import (
    MODEL_NAME,
    ModelDamagedError,
    ModelError,
    ModelMissingError,
    check_model,
    data_dir,
    find_model,
)


def test_missing_model(tmp_path: Path) -> None:
    with pytest.raises(ModelMissingError, match="missing"):
        find_model(tmp_path / "not created yet")


def test_damaged_model(tmp_path: Path) -> None:
    (tmp_path / MODEL_NAME).write_bytes(b"incomplete")
    with pytest.raises(ModelDamagedError, match="damaged"):
        find_model(tmp_path)


def test_damaged_model_is_not_loaded(tmp_path: Path) -> None:
    (tmp_path / MODEL_NAME).write_bytes(b"incomplete")
    with pytest.raises(ModelDamagedError):
        load_birefnet(folder=tmp_path)


def test_unreadable_model_is_neither_missing_nor_damaged(tmp_path: Path) -> None:
    (tmp_path / MODEL_NAME).mkdir()
    with pytest.raises(ModelError, match="The cutout model cannot be read: ") as error:
        find_model(tmp_path)
    assert not isinstance(error.value, ModelMissingError | ModelDamagedError)


def test_intact_model(tmp_path: Path) -> None:
    path = tmp_path / MODEL_NAME
    path.write_bytes(b"weights")
    check_model(path, hashlib.sha256(b"weights").hexdigest())


@pytest.mark.parametrize(
    ("platform", "variable", "expected"),
    [
        ("darwin", "", "home/Library/Application Support/Cutout"),
        ("win32", "LOCALAPPDATA", "data/Cutout"),
        ("win32", "", "home/AppData/Local/Cutout"),
        ("linux", "XDG_DATA_HOME", "data/cutout"),
        ("linux", "", "home/.local/share/cutout"),
    ],
)
def test_data_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, platform: str, variable: str, expected: str
) -> None:
    monkeypatch.setattr("sys.platform", platform)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    for name in ("LOCALAPPDATA", "XDG_DATA_HOME"):
        monkeypatch.delenv(name, raising=False)
    if variable:
        monkeypatch.setenv(variable, str(tmp_path / "data"))
    assert data_dir() == tmp_path / expected
