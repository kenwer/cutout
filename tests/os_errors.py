"""The words of the operating system for errors."""

from pathlib import Path


def missing_file_reason() -> str:
    """Return how the system says that a file does not exist.

    Windows has its own texts, which os.strerror does not know.
    """
    try:
        Path("this file does not exist").stat()
    except FileNotFoundError as error:
        return error.strerror or ""
    raise AssertionError
