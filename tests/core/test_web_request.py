from http.client import HTTPMessage
from io import BytesIO
from socket import gaierror
from urllib.error import URLError
from urllib.request import Request

import pytest

from cutout.core.web_request import _SafeRedirects, problem_reason


def test_no_internet_connection() -> None:
    # Not a real request, because the guard in conftest refuses every look for a server.
    reason = problem_reason(URLError(gaierror(8, "not known")))
    assert reason == "The server was not found. Is there an internet connection?"


def test_no_redirect_to_an_address_without_encryption() -> None:
    request = Request("https://127.0.0.1/a")
    with pytest.raises(URLError, match="without encryption"):
        _SafeRedirects().redirect_request(
            request, BytesIO(), 302, "Found", HTTPMessage(), "http://127.0.0.1/b"
        )
