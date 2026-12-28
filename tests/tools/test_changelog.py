import pytest
from changelog import has_version, release_notes, set_version

CHANGELOG = """\
# Changelog

## [Unreleased]

### Added

- Open photos
- [Dev] A test
  that needs two lines
- Export PNGs
  with a profile

### Changed

- [Dev] Faster tests

### Fixed

- A crash

## [0.1.0] - 2026-01-01

### Added

- A window
"""
NOTES = """\
### Added

- Open photos
- Export PNGs
  with a profile

### Fixed

- A crash
"""


def test_set_version() -> None:
    changed = set_version(CHANGELOG, "0.2.0", "2026-02-03")
    assert changed == CHANGELOG.replace(
        "## [Unreleased]\n", "## [Unreleased]\n\n## [0.2.0] - 2026-02-03\n"
    )
    assert has_version(changed, "0.2.0")
    assert not has_version(CHANGELOG, "0.2.0")


def test_notes_leave_out_dev_entries_and_empty_groups() -> None:
    assert release_notes(CHANGELOG, "[Unreleased]") == NOTES
    changed = set_version(CHANGELOG, "0.2.0", "2026-02-03")
    assert release_notes(changed, "[0.2.0]") == NOTES


def test_notes_of_the_last_section() -> None:
    assert release_notes(CHANGELOG, "[0.1.0]") == "### Added\n\n- A window\n"


def test_notes_with_only_dev_entries() -> None:
    changelog = "## [Unreleased]\n\n### Added\n\n- [Dev] A test\n"
    assert release_notes(changelog, "[Unreleased]") == "Only internal changes.\n"


@pytest.mark.parametrize(
    ("changelog", "version", "problem"),
    [
        (CHANGELOG, "0.1.0", "already has"),
        ("# Changelog\n", "0.1.0", "has no section"),
        ("## [Unreleased]\n\n## [0.1.0] - 2026-01-01\n\n- A window\n", "0.2.0", "no entries"),
    ],
)
def test_set_version_refuses(changelog: str, version: str, problem: str) -> None:
    with pytest.raises(ValueError, match=problem):
        set_version(changelog, version, "2026-02-03")


def test_notes_of_an_unknown_version() -> None:
    # The dots are no wildcards.
    with pytest.raises(ValueError, match="has no section"):
        release_notes(CHANGELOG, "[0x1.0]")
