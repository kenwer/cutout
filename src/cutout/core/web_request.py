"""Ask a server for something, without telling it more than the address."""

import socket
import ssl
import sys
from http.client import HTTPException, HTTPMessage, HTTPResponse
from pathlib import Path
from typing import IO
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

# What can go wrong with a request, also while the answer is read
RequestError = (OSError, HTTPException)

# Says neither which app this is nor on which system it runs
_USER_AGENT = "Python-urllib"
# For each step, such as connecting or waiting for the next bytes
_TIMEOUT_SECONDS = 30
# Python brings no certificates. The packaged app only looks at one place, which macOS has and
# Windows does not need, but some Linux distributions have them elsewhere.
_LINUX_CERTIFICATES = (
    "/etc/ssl/certs/ca-certificates.crt",
    "/etc/pki/tls/certs/ca-bundle.crt",
    "/etc/ssl/ca-bundle.pem",
)


def open_url(url: str) -> HTTPResponse:
    """Return the answer of the server, which the caller has to close.

    Raises one of RequestError.
    """
    opener = build_opener(HTTPSHandler(context=tls_context()), _SafeRedirects())
    request = Request(url, headers={"User-Agent": _USER_AGENT})
    return opener.open(request, timeout=_TIMEOUT_SECONDS)


def tls_context() -> ssl.SSLContext:
    """Return the settings for a connection that checks the certificate of the server."""
    context = ssl.create_default_context()
    if sys.platform == "linux" and not context.cert_store_stats()["x509_ca"]:
        for path in filter(Path.exists, map(Path, _LINUX_CERTIFICATES)):
            context.load_verify_locations(path)
            break
    return context


def problem_reason(error: Exception) -> str:
    """Say why there is no answer from the server.

    A caller that knows more about a status than its number has to look at an HTTPError itself.
    """
    if isinstance(error, HTTPError):
        if error.code == 429 or error.code >= 500:
            return f"The server is overloaded or has a problem (HTTP {error.code})"
        return f"The server refused the request (HTTP {error.code})"
    cause = error.reason if isinstance(error, URLError) else error
    match cause:
        case str():
            return cause
        case ssl.SSLCertVerificationError():
            return "The connection is not safe, because the certificate of the server is not valid"
        case TimeoutError():
            return "The server does not respond"
        case socket.gaierror():
            return "The server was not found. Is there an internet connection?"
        case _:
            return "The server cannot be reached"


class _SafeRedirects(HTTPRedirectHandler):
    """Follows the server to its storage, but not from HTTPS to an address without encryption."""

    def redirect_request(
        self, req: Request, fp: IO[bytes], code: int, msg: str, headers: HTTPMessage, newurl: str
    ) -> Request | None:
        """Return the next request."""
        if urlsplit(newurl).scheme not in ("https", req.type):
            fp.close()
            raise URLError("The server refers to an address without encryption")
        return super().redirect_request(req, fp, code, msg, headers, newurl)
