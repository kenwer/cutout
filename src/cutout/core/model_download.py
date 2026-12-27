"""Download the file of the cutout model. The request contains nothing about the user."""

import socket
import ssl
import sys
from collections.abc import Iterator
from http.client import HTTPException, HTTPMessage
from pathlib import Path
from typing import IO
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

from cutout.core.model_file import ModelError, ModelVersion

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


def download(model: ModelVersion, chunk_size: int) -> Iterator[bytes]:
    """Yield the content of the file, which the caller has to check.

    Raises a ModelError with a reason for the user.
    """
    opener = build_opener(HTTPSHandler(context=tls_context()), _SafeRedirects())
    request = Request(model.url, headers={"User-Agent": _USER_AGENT})
    try:
        response = opener.open(request, timeout=_TIMEOUT_SECONDS)
    except (OSError, HTTPException) as error:
        raise ModelError(_reason(error)) from error
    with response:
        length = response.headers.get("Content-Length")
        if length and length != str(model.size):
            raise ModelError("The server sent another file than expected")
        try:
            while chunk := response.read(chunk_size):
                yield chunk
        except TimeoutError as error:
            raise ModelError("The server does not respond any more") from error
        except (OSError, HTTPException) as error:
            raise ModelError("The connection was interrupted") from error


def tls_context() -> ssl.SSLContext:
    """Return the settings for a connection that checks the certificate of the server."""
    context = ssl.create_default_context()
    if sys.platform == "linux" and not context.cert_store_stats()["x509_ca"]:
        for path in filter(Path.exists, map(Path, _LINUX_CERTIFICATES)):
            context.load_verify_locations(path)
            break
    return context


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


def _reason(error: Exception) -> str:
    """Say why there is no answer from the server."""
    if isinstance(error, HTTPError):
        error.close()
        if error.code in (404, 410):
            return "The model is no longer at its address on the server"
        if error.code == 429 or error.code >= 500:
            return f"The server is overloaded or has a problem (HTTP {error.code})"
        return f"The server refused the download (HTTP {error.code})"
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
