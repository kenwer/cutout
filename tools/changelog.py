"""Read and change CHANGELOG.md for a release."""

import re

UNRELEASED = "[Unreleased]"
DEV = "- [Dev] "


def _section(text: str, name: str) -> tuple[int, int] | None:
    """Return the start and end of the content below the heading of a version."""
    heading = re.search(rf"^## {re.escape(name)}(?: .*)?\n", text, re.MULTILINE)
    if not heading:
        return None
    following = re.compile(r"^## ", re.MULTILINE).search(text, heading.end())
    return heading.end(), following.start() if following else len(text)


def has_version(text: str, version: str) -> bool:
    """Return whether the changelog has a section for the version."""
    return _section(text, f"[{version}]") is not None


def set_version(text: str, version: str, date: str) -> str:
    """Turn the unreleased changes into those of a version, with an empty section above them."""
    section = _section(text, UNRELEASED)
    if section is None:
        raise ValueError(f"CHANGELOG.md has no section {UNRELEASED}")
    if has_version(text, version):
        raise ValueError(f"CHANGELOG.md already has a section [{version}]")
    start, end = section
    if not re.search(r"^- ", text[start:end], re.MULTILINE):
        raise ValueError(f"The section {UNRELEASED} of CHANGELOG.md has no entries")
    return f"{text[:start]}\n## [{version}] - {date}\n{text[start:]}"


def release_notes(text: str, name: str) -> str:
    """Return the section of a version without the [Dev] entries and without empty groups."""
    section = _section(text, name)
    if section is None:
        raise ValueError(f"CHANGELOG.md has no section {name}")
    groups: list[tuple[str, list[str]]] = [("", [])]
    skipping = False
    for line in text[slice(*section)].splitlines():
        if line.startswith("### "):
            groups.append((line, []))
            skipping = False
            continue
        # An indented line belongs to the entry above it.
        if not line.startswith(" "):
            skipping = line.startswith(DEV)
        if line.strip() and not skipping:
            groups[-1][1].append(line)
    parts = [
        "\n\n".join(filter(None, [heading, "\n".join(lines)])) for heading, lines in groups if lines
    ]
    return "\n\n".join(parts) + "\n" if parts else "Only internal changes.\n"
