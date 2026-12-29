import platform
import re
import sys
from pathlib import Path

import pytest

from cutout.core.app_info import INSTALLER_NAMES, installer_name, window_title


def test_window_title_includes_version() -> None:
    assert window_title("Cutout", "1.2.0") == "Cutout 1.2.0"


def test_window_title_without_version() -> None:
    assert window_title("Cutout", "") == "Cutout"


@pytest.mark.parametrize(
    ("system", "machine", "name"),
    [
        ("darwin", "arm64", "Cutout-macos-arm64.dmg"),
        ("darwin", "x86_64", None),
        ("win32", "AMD64", "Cutout-windows-x86_64-setup.exe"),
        ("win32", "ARM64", "Cutout-windows-x86_64-setup.exe"),
        ("linux", "x86_64", "Cutout-linux-x86_64.AppImage"),
        ("linux", "aarch64", "Cutout-linux-aarch64.AppImage"),
        ("linux", "riscv64", None),
    ],
)
def test_installer_for_this_computer(
    monkeypatch: pytest.MonkeyPatch, system: str, machine: str, name: str | None
) -> None:
    monkeypatch.setattr(sys, "platform", system)
    monkeypatch.setattr(platform, "machine", lambda: machine)
    assert installer_name() == name


def test_installers_are_those_that_github_adds_to_a_release() -> None:
    workflow = Path(__file__).parents[2] / ".github" / "workflows" / "build.yml"
    names = re.findall(r"^ +installer: (Cutout-\S+)$", workflow.read_text(), re.MULTILINE)
    assert set(names) == set(INSTALLER_NAMES.values())
