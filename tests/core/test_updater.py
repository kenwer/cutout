from collections.abc import Iterator

import pytest
from model_server import ModelServer, run_server
from releases import INSTALLED, INSTALLER, SHA256, feed, installer_file, release

from cutout.core import update_feed, web_request
from cutout.core.update_feed import (
    FEED_URL,
    MAX_BYTES,
    Installer,
    Update,
    UpdateError,
    fetch_releases,
    find_update,
)
from cutout.core.updater import CheckJob, UpdatePhase, Updater

NO_LIST = "The server sent something else than the list of versions"


@pytest.fixture
def server() -> Iterator[ModelServer]:
    with run_server() as server:
        server.content = feed()
        yield server


@pytest.fixture
def updater(server: ModelServer) -> Updater:
    return Updater(server.url, INSTALLED, INSTALLER)


def check(updater: Updater) -> UpdatePhase:
    job = updater.start_check()
    assert job
    updater.finish_check(job.run())
    return updater.phase


def found_version(*releases: object) -> str | None:
    update = find_update(list(releases), INSTALLED, INSTALLER)
    return update.version if update else None


def test_the_request_says_nothing_about_the_user_or_the_app(
    server: ModelServer, updater: Updater
) -> None:
    check(updater)

    (headers,) = server.requests
    assert headers == {
        "Host": server.url.split("/")[2],
        "User-Agent": "Python-urllib",
        "Accept-Encoding": "identity",
        "Connection": "close",
    }
    assert server.request_lines == ["GET /model.onnx HTTP/1.1"]


def test_the_address_is_the_same_for_everyone() -> None:
    assert FEED_URL == "https://api.github.com/repos/kenwer/cutout/releases?per_page=100"


def test_the_real_address_cannot_be_reached() -> None:
    with pytest.raises(RuntimeError, match=r"api\.github\.com"):
        fetch_releases(FEED_URL)


def test_no_release_yet(updater: Updater) -> None:
    assert updater.phase is UpdatePhase.IDLE
    assert check(updater) is UpdatePhase.LATEST
    assert updater.update is None


def test_a_newer_version(server: ModelServer, updater: Updater) -> None:
    server.content = feed(release("0.3.0", "- New"), release(INSTALLED))

    assert check(updater) is UpdatePhase.AVAILABLE

    update = updater.update
    assert update and "New" in update.notes
    assert update == Update(
        version="0.3.0",
        page="https://github.com/kenwer/cutout/releases/tag/v0.3.0",
        notes=update.notes,
        installer=Installer(INSTALLER, f"https://127.0.0.1/{INSTALLER}", 230_000_000, SHA256),
    )


def test_a_failed_check_keeps_the_known_version(server: ModelServer, updater: Updater) -> None:
    server.content = feed(release("0.3.0"))
    check(updater)
    server.status = 503

    assert check(updater) is UpdatePhase.FAILED
    assert updater.problem == "The server is overloaded or has a problem (HTTP 503)"
    assert updater.update and updater.update.version == "0.3.0"

    updater.forget_problem()
    assert (updater.phase, updater.problem) == (UpdatePhase.AVAILABLE, "")


def test_a_problem_can_be_forgotten_without_a_known_version(
    server: ModelServer, updater: Updater
) -> None:
    server.status = 503
    check(updater)
    updater.forget_problem()
    assert updater.phase is UpdatePhase.IDLE


def test_only_one_check_runs(updater: Updater) -> None:
    assert updater.start_check()
    assert updater.start_check() is None


def test_versions_are_compared_as_numbers() -> None:
    assert found_version(release("0.9.0"), release("0.10.0"), release("0.2.1")) == "0.10.0"
    assert found_version(release("0.2.0"), release("0.1.9")) is None


@pytest.mark.parametrize(
    "newest",
    [
        release("0.4.0", draft=True),
        release("0.4.0", prerelease=True),
        release("0.4.0", assets=[]),
        release("0.4.0", assets=[installer_file("Cutout-macos-arm64.dmg")]),
        release("0.4.0", assets=[installer_file(digest=None)]),
        release("0.4.0", assets=[installer_file(digest=f"md5:{SHA256}")]),
        release("0.4.0", assets=[installer_file(digest="sha256:ab")]),
        release("0.4.0", assets=[installer_file(size="big")]),
        release("0.4.0", assets=None),
        release("0.4.0", assets=["file"]),
        release("0.4.0-beta.1"),
        release("0.4"),
        release("0.4.\u0664"),
        release("9" * 5000 + ".0.0"),
        {"tag_name": "v0.4.0"},
        {},
        None,
        "v0.4.0",
    ],
)
def test_an_unusable_release_is_not_offered(newest: object) -> None:
    assert found_version(newest) is None
    # An older one can still be newer than the installed one.
    assert found_version(newest, release("0.3.0"), release("0.2.0")) == "0.3.0"


def test_notes_of_all_versions_since_the_installed_one() -> None:
    releases: list[object] = [
        release("0.6.0", "in 6", assets=[]),
        release("0.3.0", None),
        release("0.5.0", "in 5"),
        release("0.4.1", "in 4.1", assets=[]),
        release("0.4.0", "in 4", prerelease=True),
        release("0.3.5", "in a draft", draft=True),
        release("0.2.0", "in 2"),
    ]

    update = find_update(releases, INSTALLED, INSTALLER)

    assert update and update.version == "0.5.0"
    notes = update.notes
    order = [notes.index(text) for text in ("in 5", "in 4.1", "in 4<", "Version 0.3.0", "No notes")]
    assert order == sorted(order)
    assert not any(text in notes for text in ("in 6", "draft", "in 2"))


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"status": 404}, "GitHub does not have the list of versions at its address any more"),
        ({"status": 403}, "The server refused the request (HTTP 403)"),
        ({"status": 500}, "The server is overloaded or has a problem (HTTP 500)"),
        ({"content": b"<html>Log in to the network</html>"}, NO_LIST),
        ({"content": b""}, NO_LIST),
        ({"content": b"\xff"}, NO_LIST),
        ({"content": b"{}"}, NO_LIST),
        ({"content": b"[" * 100_000}, NO_LIST),
        ({"content": b"[" + b"1" * 10_000 + b"]"}, NO_LIST),
        ({"content": b" " * (MAX_BYTES + 1)}, "The answer of the server is too long"),
        ({"content": b" " * 1000, "cut": True}, "The connection was interrupted"),
        (
            {"status": 302, "headers": {"Location": "ftp://127.0.0.1/a"}},
            "The server refers to an address without encryption",
        ),
    ],
)
def test_reasons_of_a_failure(
    server: ModelServer, updater: Updater, changes: dict[str, object], problem: str
) -> None:
    for name, value in changes.items():
        setattr(server, name, value)
    assert check(updater) is UpdatePhase.FAILED
    assert updater.problem == problem


@pytest.mark.parametrize(("status", "headers"), [(429, {}), (403, {"X-RateLimit-Remaining": "0"})])
def test_the_limit_of_github(
    server: ModelServer, updater: Updater, status: int, headers: dict[str, str]
) -> None:
    server.status, server.headers = status, headers
    check(updater)
    assert updater.problem.startswith("GitHub gets too many requests from your internet connection")


def test_a_silent_server(
    server: ModelServer, updater: Updater, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(web_request, "_TIMEOUT_SECONDS", 0.1)
    server.go_on.clear()
    check(updater)
    assert updater.problem == "The server does not respond"


def test_a_slow_server(
    server: ModelServer, updater: Updater, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(update_feed, "_MAX_SECONDS", -1)
    check(updater)
    assert updater.problem == "The server is too slow"


def test_no_server() -> None:
    assert check(Updater("http://127.0.0.1:1/", INSTALLED, INSTALLER)) is UpdatePhase.FAILED


def test_a_computer_without_an_installer_asks_nobody(server: ModelServer) -> None:
    updater = Updater(server.url, INSTALLED, None)
    assert check(updater) is UpdatePhase.FAILED
    assert updater.problem == "There are no installers of Cutout for this kind of computer"
    assert not server.requests


def test_unexpected_errors_are_returned(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def fail(url: str) -> list[object]:
        raise RuntimeError(url)

    monkeypatch.setattr("cutout.core.updater.fetch_releases", fail)
    result = CheckJob("https://127.0.0.1", INSTALLED, INSTALLER).run()
    assert isinstance(result, UpdateError) and str(result) == "An unexpected error occurred"
    assert "Could not check for updates" in caplog.text


def test_a_copy_without_a_released_version() -> None:
    with pytest.raises(UpdateError, match="not a released one"):
        find_update([], "0.2.0.dev1", INSTALLER)


def test_the_limit_leaves_room_for_100_releases() -> None:
    # More than GitHub sends for a release with 4 files, and notes of 10,000 characters
    release_size = 4 * 2_000 + 4_000 + 10_000
    assert 100 * release_size < MAX_BYTES / 2
