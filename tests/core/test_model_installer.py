import errno
import os
import shutil
import ssl
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from io import BytesIO
from pathlib import Path
from threading import Thread

import pytest
from model_server import CONTENT, ModelServer, model_at, run_server
from os_errors import missing_file_reason

from cutout.core import model_download, model_installer
from cutout.core.model_file import MODEL, MODEL_NAME, ModelError
from cutout.core.model_installer import (
    PART_NAME,
    InstallCanceled,
    InstallJob,
    InstallPhase,
    ModelInstaller,
    remove_unfinished,
)

DAMAGED = "The file is damaged or not the right version of the model"


@pytest.fixture
def server() -> Iterator[ModelServer]:
    with run_server() as server:
        yield server


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """The folder for app data, which does not exist yet."""
    return tmp_path / "Application Support" / "Cutout"


@pytest.fixture
def installer(server: ModelServer, folder: Path) -> ModelInstaller:
    installer = ModelInstaller(model_at(server.url), folder)
    installer.accept_license()
    return installer


def install(installer: ModelInstaller, file: Path | None = None) -> bool:
    job = installer.start(file)
    assert job
    return installer.finish(job.run())


def files(folder: Path) -> list[str]:
    """Return the names of all files but the empty one for the lock."""
    return sorted(path.name for path in folder.iterdir() if path.suffix != ".lock")


def wait_until(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 10
    while not condition():
        assert time.monotonic() < deadline
        time.sleep(0.01)


def test_download(server: ModelServer, installer: ModelInstaller, folder: Path) -> None:
    job = installer.start()
    assert job and installer.phase is InstallPhase.DOWNLOADING

    assert installer.finish(job.run())

    assert (folder / MODEL_NAME).read_bytes() == CONTENT
    assert files(folder) == [MODEL_NAME]
    assert job.progress.done == installer.size == len(CONTENT)
    assert not installer.active


def test_the_request_says_nothing_about_the_user(
    server: ModelServer, installer: ModelInstaller
) -> None:
    install(installer)

    (headers,) = server.requests
    host = server.url.split("/")[2]
    assert headers == {
        "Host": host,
        "User-Agent": "Python-urllib",
        "Accept-Encoding": "identity",
        "Connection": "close",
    }


def test_nothing_happens_before_the_license_is_accepted(server: ModelServer, folder: Path) -> None:
    installer = ModelInstaller(model_at(server.url), folder)

    assert installer.start() is None
    assert installer.start(Path(__file__)) is None

    assert not installer.active
    assert not server.requests and not folder.exists()


def test_only_one_job_runs(installer: ModelInstaller) -> None:
    assert installer.start()
    assert installer.start() is None


def test_an_installed_model_is_not_downloaded_again(
    server: ModelServer, installer: ModelInstaller
) -> None:
    assert install(installer)
    assert install(installer)
    assert len(server.requests) == 1


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"content": b"x" * len(CONTENT)}, DAMAGED),
        ({"content": CONTENT[:-1]}, "The server sent another file than expected"),
        ({"content": CONTENT + b"x", "headers": {"Content-Length": ""}}, DAMAGED),
        ({"cut": True}, "The connection was interrupted"),
        ({"cut": True, "headers": {"Content-Length": ""}}, "The connection was interrupted"),
        ({"status": 404}, "The model is no longer at its address on the server"),
        ({"status": 403}, "The server refused the download (HTTP 403)"),
        ({"status": 503}, "The server is overloaded or has a problem (HTTP 503)"),
        (
            {"status": 302, "headers": {"Location": "ftp://127.0.0.1/model.onnx"}},
            "The server refers to an address without encryption",
        ),
    ],
)
def test_a_failed_download_leaves_nothing_and_can_be_repeated(
    server: ModelServer,
    installer: ModelInstaller,
    folder: Path,
    changes: dict[str, object],
    problem: str,
) -> None:
    normal = {name: getattr(server, name) for name in changes}
    for name, value in changes.items():
        setattr(server, name, value)

    assert not install(installer)

    assert installer.problem == problem
    assert files(folder) == []
    for name, value in normal.items():
        setattr(server, name, value)
    assert install(installer)
    assert installer.problem == ""


def test_redirects_are_followed(installer: ModelInstaller, server: ModelServer) -> None:
    with run_server() as storage:
        server.status = 302
        server.headers = {"Location": storage.url}
        assert install(installer)


@pytest.mark.parametrize("hangs_at_start", [True, False])
def test_a_silent_server_is_reported(
    server: ModelServer,
    installer: ModelInstaller,
    folder: Path,
    monkeypatch: pytest.MonkeyPatch,
    hangs_at_start: bool,
) -> None:
    monkeypatch.setattr(model_download, "_TIMEOUT_SECONDS", 0.1)
    server.go_on.clear()
    server.hangs_at_start = hangs_at_start

    assert not install(installer)

    assert installer.problem.startswith("The server does not respond")
    assert files(folder) == []


def test_no_server(folder: Path) -> None:
    # Nothing listens on this port.
    job = InstallJob(model_at("http://127.0.0.1:1/"), folder, None, lambda: 0)
    assert str(job.run()) == "The server cannot be reached"


def test_no_internet_connection(folder: Path) -> None:
    # Not a real request, because the guard in conftest refuses every look for a server.
    error = model_download.URLError(model_download.socket.gaierror(8, "not known"))
    reason = model_download._reason(error)
    assert reason == "The server was not found. Is there an internet connection?"


def test_an_unknown_certificate_is_refused(tmp_path: Path, folder: Path) -> None:
    if not (openssl := shutil.which("openssl")):
        pytest.skip("needs openssl to make a certificate")
    key, certificate = tmp_path / "key.pem", tmp_path / "certificate.pem"
    subprocess.run(
        [
            *(openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1"),
            *("-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1"),
            *("-keyout", key, "-out", certificate),
        ],
        check=True,
        capture_output=True,
    )
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(certificate, key)
    with run_server(tls) as server:
        model = model_at(server.url.replace("http:", "https:"))
        job = InstallJob(model, folder, None, lambda: 0)

        result = job.run()

        assert isinstance(result, ModelError) and "certificate" in str(result)
        assert not server.requests


def test_no_redirect_to_an_address_without_encryption() -> None:
    request = model_download.Request("https://127.0.0.1/a")
    with pytest.raises(model_download.URLError, match="without encryption"):
        model_download._SafeRedirects().redirect_request(
            request,
            BytesIO(),
            302,
            "Found",
            model_download.HTTPMessage(),
            "http://127.0.0.1/b",
        )


@pytest.mark.parametrize("hangs_at_start", [True, False])
def test_canceling_does_not_wait_for_the_server(
    server: ModelServer, installer: ModelInstaller, folder: Path, hangs_at_start: bool
) -> None:
    server.go_on.clear()
    server.hangs_at_start = hangs_at_start
    job = installer.start()
    assert job
    results: list[object] = []
    thread = Thread(target=lambda: results.append(job.run()))
    thread.start()
    if hangs_at_start:
        wait_until(lambda: bool(server.requests))
    else:
        wait_until(lambda: installer.done > 0)
        assert files(folder) == [PART_NAME]
    start = time.monotonic()

    installer.cancel()
    assert installer.phase is InstallPhase.CANCELING
    thread.join()

    assert time.monotonic() - start < 1
    assert isinstance(results[0], InstallCanceled)
    assert not installer.finish(results[0])
    assert (installer.canceled, installer.problem) == (True, "")
    assert files(folder) == []


def test_the_disk_is_checked_before_the_download(
    server: ModelServer, installer: ModelInstaller, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    usage = shutil.disk_usage("/")._replace(free=2_350_000_000)
    monkeypatch.setattr(shutil, "disk_usage", lambda _: usage)
    job = InstallJob(model_at(server.url), folder, None, lambda: 2_349_000_000)

    assert str(job.run()) == (
        "There is not enough space on the disk: 2.4 GB are needed, and 2.3 GB are free"
    )

    assert not server.requests


def test_a_full_disk_leaves_nothing(
    installer: ModelInstaller, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(_: int) -> None:
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    monkeypatch.setattr(model_installer.os, "fsync", full)

    assert not install(installer)

    assert installer.problem == "The model cannot be saved: No space left on device"
    assert files(folder) == []


def test_copy_from_a_file(
    server: ModelServer, installer: ModelInstaller, folder: Path, tmp_path: Path
) -> None:
    file = tmp_path / "model.onnx"
    file.write_bytes(CONTENT)
    job = installer.start(file)
    assert job and installer.phase is InstallPhase.COPYING

    assert installer.finish(job.run())

    assert (folder / MODEL_NAME).read_bytes() == file.read_bytes() == CONTENT
    assert not server.requests


@pytest.mark.parametrize(
    ("content", "problem"),
    [
        (b"x" * len(CONTENT), DAMAGED),
        (b"short", "The file is not the cutout model, or another version of it"),
        (None, f"The file cannot be read: {missing_file_reason()}"),
    ],
)
def test_a_wrong_file_is_refused(
    installer: ModelInstaller, folder: Path, tmp_path: Path, content: bytes | None, problem: str
) -> None:
    file = tmp_path / "model.onnx"
    if content is not None:
        file.write_bytes(content)

    assert not install(installer, file)

    assert installer.problem == problem
    assert files(folder) == []


@pytest.mark.parametrize("link", [False, True])
@pytest.mark.parametrize("intact", [False, True])
def test_the_chosen_file_is_the_target(
    installer: ModelInstaller, folder: Path, tmp_path: Path, link: bool, intact: bool
) -> None:
    folder.mkdir(parents=True)
    target = folder / MODEL_NAME
    content = CONTENT if intact else b"x" * len(CONTENT)
    target.write_bytes(content)
    chosen = target
    if link:
        chosen = tmp_path / "link.onnx"
        chosen.symlink_to(target)

    assert install(installer, chosen) is intact

    assert target.read_bytes() == content
    assert files(folder) == [MODEL_NAME]


def test_a_link_is_replaced_and_its_target_stays(
    installer: ModelInstaller, folder: Path, tmp_path: Path
) -> None:
    other = tmp_path / "other"
    other.write_bytes(b"damaged")
    folder.mkdir(parents=True)
    (folder / MODEL_NAME).symlink_to(other)
    (folder / PART_NAME).symlink_to(other)

    assert install(installer)

    assert other.read_bytes() == b"damaged"
    assert not (folder / MODEL_NAME).is_symlink()
    assert (folder / MODEL_NAME).read_bytes() == CONTENT


def test_an_intact_link_stays(installer: ModelInstaller, folder: Path, tmp_path: Path) -> None:
    other = tmp_path / "other"
    other.write_bytes(CONTENT)
    folder.mkdir(parents=True)
    (folder / MODEL_NAME).symlink_to(other)

    assert install(installer, other)

    assert (folder / MODEL_NAME).is_symlink()


# Another copy of the app that crashes during the download
CRASH_SCRIPT = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from model_server import model_at
from cutout.core.model_installer import InstallJob
InstallJob(model_at(sys.argv[2]), Path(sys.argv[3]), None, lambda: 0).run()
"""


def test_two_copies_of_the_app_and_a_crash(
    server: ModelServer, installer: ModelInstaller, folder: Path
) -> None:
    server.go_on.clear()
    tests = Path(__file__).parent.parent
    with subprocess.Popen([sys.executable, "-c", CRASH_SCRIPT, tests, server.url, folder]) as other:
        part = folder / PART_NAME
        wait_until(lambda: part.exists() and part.stat().st_size > 0)

        # The other copy is not disturbed.
        assert not install(installer)
        assert installer.problem == "Another window of Cutout is already getting the model"
        remove_unfinished(folder)
        assert files(folder) == [PART_NAME]

        other.kill()
    assert files(folder) == [PART_NAME]
    server.go_on.set()

    def is_clean() -> bool:
        remove_unfinished(folder)
        return files(folder) == []

    # Windows can take a moment to remove the lock of a process that was killed.
    wait_until(is_clean)
    assert install(installer)


def test_removing_unfinished_files_creates_nothing(folder: Path) -> None:
    remove_unfinished(folder)
    assert not folder.exists()


def test_the_real_address_cannot_be_reached(folder: Path) -> None:
    with pytest.raises(RuntimeError, match=r"huggingface\.co"):
        next(model_download.download(MODEL, 1))
    assert "aac41a2f9b42a1a43b6b386f938c8dfbad41e91f" in MODEL.url
