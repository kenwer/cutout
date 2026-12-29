"""Turn the notes of releases into HTML that is safe to show.

The notes are Markdown from the internet. Markdown can contain HTML and pictures, which Qt would
load. So nothing of the source is passed on as it is: every character is escaped, and all tags come
from this module, which knows only headings, lists, paragraphs, bold text, code and links.
Everything else is shown as the text that it is.
"""

import re
import unicodedata
from collections.abc import Iterable
from html import escape
from urllib.parse import urlsplit

# Much more than anyone reads. Laying out the text would otherwise block the window.
MAX_CHARACTERS = 50_000

# Qt would indent it by 40 pixels.
_LIST = '<ul style="margin-left: 16px; -qt-list-indent: 0">'

_HEADING = re.compile(r" {0,3}#{1,6} +(.*)")
_ENTRY = re.compile(r"\s*[-*+] +(.*)")
# No part can start in the middle of another one, so that a long text does not take long.
_INLINE = re.compile(
    r"`(?P<code>[^`\n]+)`"
    r"|\*\*(?P<bold>[^*\n]+)\*\*"
    r"|\[(?P<text>[^\[\]\n]+)\]\((?P<target>[^\s<>\"()]+)\)"
    r"|(?P<address>https://[^\s<>\"'`*()\[\]]+)"
)


def notes_html(releases: Iterable[tuple[str, str]]) -> str:
    """Return the notes of several versions, each a pair of the version and its Markdown."""
    parts: list[str] = []
    left = MAX_CHARACTERS
    for version, markdown in releases:
        if left > 0:
            parts.append(f"<h3>{escape(f'Version {version}')}</h3>")
            parts.append(_blocks(_clean(markdown[:left])) or "<p>No notes</p>")
        left -= len(markdown)
        if left < 0:
            parts.append("<p>The rest is on the download page.</p>")
            break
    return "\n".join(parts)


def is_safe_link(address: str) -> bool:
    """Return whether an address can be opened in the browser."""
    try:
        parts = urlsplit(address)
        # A name before the host could make the address look like another one.
        return parts.scheme == "https" and bool(parts.hostname) and parts.username is None
    except ValueError:
        return False


def _clean(text: str) -> str:
    """Remove characters that cannot be seen, some of which change the order of the others."""
    kept: list[str] = []
    for character in text.replace("\r\n", "\n").replace("\t", "    "):
        if character == "\n" or character.isprintable():
            kept.append(character)
        elif unicodedata.category(character).startswith("Z"):
            kept.append(" ")
    return "".join(kept)


def _blocks(text: str) -> str:
    """Convert the lines of a text."""
    blocks: list[tuple[str, list[str]]] = []
    ends = True
    for line in text.split("\n"):
        if not line.strip():
            ends = True
        elif heading := _HEADING.fullmatch(line):
            blocks.append(("h4", [heading[1]]))
            ends = True
        elif entry := _ENTRY.fullmatch(line):
            blocks.append(("li", [entry[1]]))
            ends = False
        elif ends:
            blocks.append(("p", [line.strip()]))
            ends = False
        else:
            # A line belongs to the paragraph or the entry above it.
            blocks[-1][1].append(line.strip())
    html: list[str] = []
    in_list = False
    for tag, lines in blocks:
        if (tag == "li") is not in_list:
            in_list = not in_list
            html.append(_LIST if in_list else "</ul>")
        html.append(f"<{tag}>{_inline(' '.join(lines))}</{tag}>")
    if in_list:
        html.append("</ul>")
    return "\n".join(html)


def _inline(text: str) -> str:
    """Convert the content of a block."""
    html: list[str] = []
    end = 0
    for found in _INLINE.finditer(text):
        html += escape(text[end : found.start()]), _part(found)
        end = found.end()
    html.append(escape(text[end:]))
    return "".join(html)


def _part(found: re.Match[str]) -> str:
    if code := found["code"]:
        return f"<code>{escape(code)}</code>"
    if bold := found["bold"]:
        return f"<b>{escape(bold)}</b>"
    # The end of a sentence does not belong to an address.
    target = found["target"] or found["address"].rstrip(".,;:!?")
    if not is_safe_link(target):
        return escape(found[0])
    link = f'<a href="{escape(target)}">{escape(found["text"] or target)}</a>'
    return link if found["text"] else link + escape(found[0][len(target) :])
