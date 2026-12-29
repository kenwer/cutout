"""Download the file of the cutout model. The request contains nothing about the user."""

from collections.abc import Iterator
from urllib.error import HTTPError

from cutout.core.model_file import ModelError, ModelVersion
from cutout.core.web_request import RequestError, open_url, problem_reason


def download(model: ModelVersion, chunk_size: int) -> Iterator[bytes]:
    """Yield the content of the file, which the caller has to check.

    Raises a ModelError with a reason for the user.
    """
    try:
        response = open_url(model.url)
    except HTTPError as error:
        error.close()
        gone = error.code in (404, 410)
        reason = "The model is no longer at its address on the server"
        raise ModelError(reason if gone else problem_reason(error)) from error
    except RequestError as error:
        raise ModelError(problem_reason(error)) from error
    with response:
        length = response.headers.get("Content-Length")
        if length and length != str(model.size):
            raise ModelError("The server sent another file than expected")
        try:
            while chunk := response.read(chunk_size):
                yield chunk
        except TimeoutError as error:
            raise ModelError("The server does not respond any more") from error
        except RequestError as error:
            raise ModelError("The connection was interrupted") from error
