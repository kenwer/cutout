"""Releases as GitHub describes them, and view models that never ask for the real ones."""

import json
from pathlib import Path
from typing import Any

from cutout.core.updater import Updater
from cutout.viewmodels import UpdateViewModel

INSTALLER = "Cutout-linux-x86_64.AppImage"
INSTALLED = "0.2.0"
SHA256 = "ab" * 32


def installer_file(name: str = INSTALLER, **changes: object) -> dict[str, Any]:
    """Describe a file of a release that is complete."""
    return {
        "name": name,
        "state": "uploaded",
        "size": 230_000_000,
        "digest": f"sha256:{SHA256}",
        "browser_download_url": f"https://127.0.0.1/{name}",
    } | changes


def release(version: str, notes: str | None = "- A change", **changes: object) -> dict[str, Any]:
    """Describe a release with one installer."""
    return {
        "tag_name": f"v{version}",
        "name": version,
        "draft": False,
        "prerelease": False,
        "published_at": "2027-01-20T10:00:00Z",
        "html_url": f"https://127.0.0.1/{version}",
        "assets": [installer_file()],
        "body": notes,
    } | changes


def feed(*releases: object) -> bytes:
    """Return the answer of the server."""
    return json.dumps(releases).encode()


def updates_from(url: str, folder: Path) -> UpdateViewModel:
    """Look for updates on a server on this computer, and keep the settings in a folder."""
    return UpdateViewModel(Updater(url, INSTALLED, INSTALLER), folder)


def no_updates() -> UpdateViewModel:
    """Return a view model for tests that do not look for updates."""
    return updates_from("http://127.0.0.1:1/", Path("/does not exist"))
