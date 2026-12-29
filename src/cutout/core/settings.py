"""What the user has chosen and the app remembers, in a small JSON file."""

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import cast

# packaging/cutout.iss deletes both files.
SETTINGS_NAME = "settings.json"
_PART_NAME = f".{SETTINGS_NAME}.part"


@dataclass(frozen=True)
class Settings:
    """All settings with their defaults."""

    check_for_updates: bool = True


# The file only exists after the user has changed something, and so far this can only have been
# switching off the check. So a file that cannot be read must not switch it on again.
_DAMAGED = Settings(check_for_updates=False)


def load_settings(folder: Path) -> Settings:
    """Read the settings. Never fails."""
    try:
        content = json.loads((folder / SETTINGS_NAME).read_bytes())
    except FileNotFoundError:
        return Settings()
    except OSError, ValueError, RecursionError:
        return _DAMAGED
    if not isinstance(content, dict):
        return _DAMAGED
    match cast(dict[str, object], content).get("check_for_updates", True):
        case bool(check_for_updates):
            return Settings(check_for_updates)
        case _:
            return _DAMAGED


def save_settings(folder: Path, settings: Settings) -> None:
    """Write the settings. Raises an OSError, and then the old ones are still there."""
    folder.mkdir(parents=True, exist_ok=True)
    part = folder / _PART_NAME
    part.write_text(json.dumps(asdict(settings), indent=2) + "\n", encoding="utf-8")
    part.replace(folder / SETTINGS_NAME)
