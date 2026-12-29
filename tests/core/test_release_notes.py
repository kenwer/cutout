import re
import time
from html.parser import HTMLParser
from pathlib import Path

import pytest

from cutout.core.release_notes import MAX_CHARACTERS, is_safe_link, notes_html

LIST = '<ul style="margin-left: 16px; -qt-list-indent: 0">'


class Tags(HTMLParser):
    """Collects all tags and their attributes."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.found: set[tuple[str, str]] = set()
        self.links: list[str | None] = []
        self.text = ""
        self.feed(html)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.found.add((tag, " ".join(name for name, _ in attrs)))
        self.links += [value for name, value in attrs if name == "href"]

    def handle_data(self, data: str) -> None:
        self.text += data


def body(markdown: str) -> str:
    """Return the HTML below the heading of the version."""
    heading, _, rest = notes_html([("1.0.0", markdown)]).partition("\n")
    assert heading == "<h3>Version 1.0.0</h3>"
    return rest


def test_a_section_of_the_changelog() -> None:
    markdown = "### Added\r\n\r\n- One\r\n- Two\r\n  more\r\n\r\n### Fixed\r\n\r\n- Three\r\n"
    assert body(markdown).splitlines() == [
        "<h4>Added</h4>",
        LIST,
        "<li>One</li>",
        "<li>Two more</li>",
        "</ul>",
        "<h4>Fixed</h4>",
        LIST,
        "<li>Three</li>",
        "</ul>",
    ]


def test_text_in_a_line() -> None:
    assert body("A `<b>` and **bold & wide**, 2 * 3 * 4") == (
        "<p>A <code>&lt;b&gt;</code> and <b>bold &amp; wide</b>, 2 * 3 * 4</p>"
    )
    assert body("See [the guide](https://a.org/x?a=1&b=2) or https://b.org/y.") == (
        '<p>See <a href="https://a.org/x?a=1&amp;b=2">the guide</a> or '
        '<a href="https://b.org/y">https://b.org/y</a>.</p>'
    )


def test_all_versions_with_and_without_notes() -> None:
    html = notes_html([("0.4.0", "- New"), ("0.3.0", " \n"), ("0.2.1", "Text")])
    assert re.findall(r"<h3>(.*)</h3>", html) == ["Version 0.4.0", "Version 0.3.0", "Version 0.2.1"]
    assert "<h3>Version 0.3.0</h3>\n<p>No notes</p>" in html


HOSTILE = """\
<img src="https://example.org/a.png"> ![picture](https://example.org/b.png)
<script>alert(1)</script><style>* { font-size: 900px }</style>
<table width=9000><tr><td background="https://example.org/c.png">x</td></tr></table>
[file](file:///etc/passwd) [script](javascript:alert(1)) [http](http://example.org)
[data](data:text/html,x)
[quote](https://example.org/"onclick="x) [name](https://github.com@example.org/) <a href="file:///x">y</a>
<https://example.org/d> [ref]: https://example.org/e
&lt;img src=x&gt; </p></body></html> <!-- - **a <b>b** `c <i>` -->
### <h1>Heading</h1>
- <iframe src="https://example.org"></iframe>
"""


def test_only_known_tags_come_out() -> None:
    tags = Tags(notes_html([("1.0.0", HOSTILE)]))

    allowed = {(tag, "") for tag in ("h3", "h4", "p", "li", "b", "code")}
    assert tags.found <= allowed | {("ul", "style"), ("a", "href")}
    assert tags.links and all(link and link.startswith("https://") for link in tags.links)
    assert not any("@" in str(link) or '"' in str(link) for link in tags.links)
    # Nothing is lost, it is only text.
    for text in ("<img src=", "<script>", "javascript:alert", "file:///etc/passwd", "&lt;img"):
        assert text in tags.text


def test_invisible_characters_are_removed() -> None:
    assert body("a\u202eb\u200bc\x00d\ud800e\x1bf\u00a0g\u2028h") == "<p>abcdef g h</p>"


@pytest.mark.parametrize(
    ("address", "safe"),
    [
        ("https://github.com/kenwer/cutout", True),
        ("HTTPS://github.com", True),
        ("http://github.com", False),
        ("file:///etc/passwd", False),
        ("https:///x", False),
        ("https://user@github.com", False),
        ("https://[", False),
        ("//github.com", False),
        ("", False),
    ],
)
def test_links_that_can_be_opened(address: str, safe: bool) -> None:
    assert is_safe_link(address) is safe


def test_long_notes_end_with_a_hint() -> None:
    versions = [("0.4.0", "- a\n" * 10), ("0.3.0", "b" * MAX_CHARACTERS), ("0.2.1", "c")]
    html = notes_html(versions)

    assert len(html) < MAX_CHARACTERS + 1000
    assert html.endswith("<p>The rest is on the download page.</p>")
    assert "0.2.1" not in html


@pytest.mark.parametrize("part", ["[", "**", "`", "[a](", "https://", "- ", "#", "<", "*a", " "])
def test_strange_notes_do_not_take_long(part: str) -> None:
    start = time.monotonic()
    notes_html([("1.0.0", part * MAX_CHARACTERS)])
    assert time.monotonic() - start < 2


def test_the_changelog_of_the_app() -> None:
    changelog = Path(__file__).parents[2] / "CHANGELOG.md"
    tags = Tags(body(changelog.read_text(encoding="utf-8")))
    assert "- " not in tags.text.replace(" - ", "") and "**" not in tags.text
