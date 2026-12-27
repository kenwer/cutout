"""Facts about the application itself."""


def window_title(name: str, version: str) -> str:
    """Return the main window title, omitting the version when it is unknown."""
    return f"{name} {version}" if version else name
