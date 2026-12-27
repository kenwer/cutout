"""Shared test setup."""

import os
import sys

# Must be set before pytest-qt creates the application, so that tests neither
# open windows nor depend on a GPU.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
# Otherwise the proxy of the computer would get the requests to the test server.
os.environ["NO_PROXY"] = "127.0.0.1"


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
