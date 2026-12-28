"""Shared test setup."""

import os
import sys
from collections.abc import Iterator

import pytest
from fake_engine import PausedEngine

# Must be set before pytest-qt creates the application, so that tests neither
# open windows nor depend on a GPU.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
if sys.platform == "win32":
    # The default style draws with parts of Windows that need a display. FluentWinUI3, which the app
    # uses, writes warnings whenever a window is deleted. Some tests use it in their own process.
    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Fusion")
    # Without a display, Qt does not look for the fonts of Windows itself.
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.expandvars(r"%WINDIR%\Fonts"))
# Otherwise the proxy of the computer would get the requests to the test server.
os.environ["NO_PROXY"] = "127.0.0.1"


@pytest.fixture(autouse=True)
def release_engines() -> Iterator[None]:
    """Release the threads of a test that failed, so that the test run can end."""
    yield
    PausedEngine.release_all()


def refuse_the_internet(event: str, arguments: tuple[object, ...]) -> None:
    """Stop every connection of Python that leaves this computer."""
    match event, arguments:
        case "socket.getaddrinfo", (host, *_):
            pass
        case "socket.connect", (_, (host, *_)):
            pass
        case _:
            return
    if host not in ("127.0.0.1", "localhost"):
        raise RuntimeError(f"A test wants to connect to {host}")


# Cannot be removed again, so no test can switch it off.
sys.addaudithook(refuse_the_internet)
