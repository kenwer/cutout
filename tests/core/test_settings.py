from pathlib import Path

import pytest

from cutout.core.settings import SETTINGS_NAME, Settings, load_settings, save_settings

OFF = Settings(check_for_updates=False)


def test_settings_are_remembered(tmp_path: Path) -> None:
    folder = tmp_path / "new" / "Cutout"
    assert load_settings(folder) == Settings(check_for_updates=True)
    assert not folder.exists()

    for settings in (OFF, Settings()):
        save_settings(folder, settings)
        assert load_settings(folder) == settings

    assert [path.name for path in folder.iterdir()] == [SETTINGS_NAME]


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"\0" * 40,
        b"{",
        b"[]",
        b"null",
        b"\xff",
        b"[" * 200_000,
        b'{"check_for_updates": 1}',
        b'{"check_for_updates": null}',
    ],
)
def test_a_damaged_file_does_not_switch_the_check_on_again(tmp_path: Path, content: bytes) -> None:
    (tmp_path / SETTINGS_NAME).write_bytes(content)

    assert load_settings(tmp_path) == OFF

    save_settings(tmp_path, Settings())
    assert load_settings(tmp_path) == Settings()


def test_a_file_that_cannot_be_read_does_not_either(tmp_path: Path) -> None:
    (tmp_path / SETTINGS_NAME).mkdir()
    assert load_settings(tmp_path) == OFF


def test_settings_of_another_version(tmp_path: Path) -> None:
    (tmp_path / SETTINGS_NAME).write_text('{"language": "de"}')
    assert load_settings(tmp_path) == Settings()


def test_a_failure_keeps_the_old_settings(tmp_path: Path) -> None:
    save_settings(tmp_path, OFF)
    (tmp_path / f".{SETTINGS_NAME}.part").mkdir()

    with pytest.raises(OSError):
        save_settings(tmp_path, Settings())

    assert load_settings(tmp_path) == OFF
