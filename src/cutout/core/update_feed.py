"""Find out from the releases on GitHub if there is a newer version of the app.

The request contains nothing but the address, so GitHub learns no more than the IP address of the
user.
"""

import json
import re
import time
from dataclasses import dataclass
from typing import cast
from urllib.error import HTTPError

from cutout.core.app_info import RELEASES_PAGE, REPOSITORY
from cutout.core.release_notes import notes_html
from cutout.core.web_request import RequestError, open_url, problem_reason

# The first page has 30 releases by default, and 100 at most.
FEED_URL = f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=100"

# 100 releases with 4 files and long notes need about 1 MB.
MAX_BYTES = 5_000_000
_CHUNK_SIZE = 1 << 16
# For the whole answer. A server could otherwise send single bytes forever.
_MAX_SECONDS = 60

# Only these versions are ever released, see tools/release.py.
_VERSION = re.compile(r"([0-9]{1,9})\.([0-9]{1,9})\.([0-9]{1,9})")
_SHA256 = re.compile(r"sha256:([0-9a-f]{64})")

type Version = tuple[int, ...]


class UpdateError(Exception):
    """It is not known if there is a newer version. The message is a reason for the user."""


@dataclass(frozen=True)
class Installer:
    """The file of a version for this computer, and how to check it."""

    name: str
    url: str
    size: int
    sha256: str


@dataclass(frozen=True)
class Update:
    """A newer version."""

    version: str
    # The page of the release, for people
    page: str
    # The notes of all versions since the installed one, as HTML that is safe to show
    notes: str
    installer: Installer


@dataclass(frozen=True)
class _Release:
    version: Version
    is_final: bool
    notes: str
    installer: Installer | None


def fetch_releases(url: str) -> list[object]:
    """Return the list of releases from the server. Raises an UpdateError."""
    deadline = time.monotonic() + _MAX_SECONDS
    content = bytearray()
    try:
        with open_url(url) as response:
            # Unlike read, read1 does not wait until it has the whole chunk.
            while chunk := response.read1(_CHUNK_SIZE):
                content += chunk
                if len(content) > MAX_BYTES:
                    raise UpdateError("The answer of the server is too long")
                if time.monotonic() > deadline:
                    raise UpdateError("The server is too slow")
            if response.length:
                raise UpdateError("The connection was interrupted")
    except HTTPError as error:
        error.close()
        raise UpdateError(_status_reason(error)) from error
    except RequestError as error:
        raise UpdateError(problem_reason(error)) from error
    try:
        releases = json.loads(content)
    except (ValueError, RecursionError) as error:
        raise UpdateError(_NO_LIST) from error
    if not isinstance(releases, list):
        raise UpdateError(_NO_LIST)
    return cast(list[object], releases)


# For example the login page of the network in a hotel
_NO_LIST = "The server sent something else than the list of versions"


def find_update(releases: list[object], installed: str, installer_name: str) -> Update | None:
    """Return the newest version that is newer than the installed one and has its file.

    A release is public before its files are there, and the ones for some computers can come much
    later. Until then, an older one can be the newest that is of use. Drafts and pre-releases are
    never offered, but the notes include those of pre-releases that came before.
    """
    current = _parse_version(installed)
    if current is None:
        raise UpdateError(f"The installed version {installed} is not a released one")
    found = (_parse_release(release, installer_name) for release in releases)
    newer = sorted(
        (release for release in found if release and release.version > current),
        key=lambda release: release.version,
        reverse=True,
    )
    for index, release in enumerate(newer):
        if release.is_final and release.installer:
            version = _text(release.version)
            return Update(
                version=version,
                page=f"{RELEASES_PAGE}/tag/v{version}",
                notes=notes_html((_text(other.version), other.notes) for other in newer[index:]),
                installer=release.installer,
            )
    return None


def _parse_release(release: object, installer_name: str) -> _Release | None:
    """Return a release, or None for a draft and for anything that is not a release of the app."""
    match release:
        case {"tag_name": str(tag), "draft": False, "prerelease": bool(is_pre)}:
            version = _parse_version(tag.removeprefix("v"))
        case _:
            return None
    if version is None:
        return None
    values = cast(dict[str, object], release)
    installer = _find_installer(values.get("assets"), installer_name)
    # It has no text if nobody has written any.
    notes = values.get("body")
    return _Release(version, not is_pre, notes if isinstance(notes, str) else "", installer)


def _find_installer(files: object, name: str) -> Installer | None:
    """Return a file of a release if it is complete. GitHub calculates its SHA-256 at the end."""
    if not isinstance(files, list):
        return None
    for file in cast(list[object], files):
        match file:
            case {
                "name": str(file_name),
                "browser_download_url": str(url),
                "size": int(size),
                "digest": str(digest),
            } if file_name == name and (found := _SHA256.fullmatch(digest)):
                return Installer(name, url, size, found[1])
            case _:
                pass
    return None


def _parse_version(text: str) -> Version | None:
    found = _VERSION.fullmatch(text)
    return tuple(int(number) for number in found.groups()) if found else None


def _text(version: Version) -> str:
    return ".".join(map(str, version))


def _status_reason(error: HTTPError) -> str:
    # GitHub answers 60 requests per hour and IP address, which a whole institute can share.
    if error.code == 429 or error.headers.get("X-RateLimit-Remaining") == "0":
        return (
            "GitHub gets too many requests from your internet connection at the moment. "
            "Try again in an hour"
        )
    if error.code == 404:
        return "GitHub does not have the list of versions at its address any more"
    return problem_reason(error)
