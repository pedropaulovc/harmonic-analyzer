"""What a traveler prints for the machinist: the patterns it never prints.

Owner feedback (Pedro, 2026-11-29 and 2026-11-30): the machinist at the
machine is the owner, so a sheet prints no provenance (who ruled or accepted
what and when, where a fact came from, "not from a data sheet", "on record",
an issue number) and no hand-off to "the owner"; and no tool, feed or setting
cell is the unqualified word "hand": the cell names what is used ("by hand,
T-handle tap wrench", "cross-slide handwheel", "saw arm lowered by hand") or
is left empty.

``test_traveler_printed_text.py`` holds every plan's and the shop's printed
text to these patterns; :func:`check` holds the rendered sheet to them too, so
text prechips itself prints from a plan's data (a bond's ``accepted_by`` once
printed "strength accepted by the shop, not from a data sheet") is caught where
no plan string carries it. ``prechips_traveler.py`` runs it on both profiles'
sheets and fails the render (exit 2) on a finding.

usage: uv run --frozen python cad/scripts/printed_text.py <traveler.html>...
"""

from __future__ import annotations

import html
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

PROVENANCE = re.compile(
    r"\bruling 20\d\d"
    r"|\bdelegated ruling\b"
    r"|\blogbook 20\d\d"
    r"|(?<!not )\bon hand\b"
    r"|\bmaker's (?:sheet|steps?)\b"
    r"|\bdata[- ]?sheets?\b"
    r"|\baccepted by the shop\b|\bthe shop accepts\b"
    r"|\bon record\b"
    r"|#\d{4}\b",  # an issue number; drill and screw sizes stop at #80
    re.IGNORECASE,
)
OWNER = re.compile(r"\bowners?\b", re.IGNORECASE)
# The words a bare "hand" cell may add without naming what is used (the
# lubricant is not what feeds the cut).
_HAND_ONLY = frozenset(
    {"by", "hand", "light", "lightly", "steady", "slow", "slowly", "dry", "gently", "feed", "and", "firm",
     "cutting", "oil"}
)


def bare_hand(value: str) -> bool:
    """True for a tool, feed or setting cell, or one ``;`` part of it, that
    says "hand" and names nothing used: "hand", "by hand", "hand, light",
    "by hand, steady, cutting oil; back out to clear chips"."""
    for part in value.split(";"):
        words = re.findall(r"[a-z]+", part.lower())
        if "hand" in words and set(words) <= _HAND_ONLY:
            return True
    return False


class _Sheet(HTMLParser):
    """The sheet's printed text and its setting cells' texts. Style, script and
    picture content (SVGs are inline images: their ``alt`` is not printed) are
    skipped."""

    _SKIP = frozenset({"style", "script", "svg", "title"})
    _VOID = frozenset({"br", "img", "meta", "link", "hr", "input", "col", "wbr"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.text: list[str] = []
        self.settings: list[str] = []
        self._stack: list[tuple[str, bool, bool]] = []  # (tag, skipped, setting cell)

    def _flags(self) -> tuple[bool, bool]:
        return (
            any(skip for _, skip, _ in self._stack),
            any(cell for _, _, cell in self._stack),
        )

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._VOID:
            if tag == "br":
                self.text.append("\n")
            return
        classes = (dict(attrs).get("class") or "").split()
        cell = "setting-value" in classes or "tool" in classes
        if cell:
            self.settings.append("")
        self._stack.append((tag, tag in self._SKIP, cell))

    def handle_endtag(self, tag: str) -> None:
        for i in range(len(self._stack) - 1, -1, -1):
            if self._stack[i][0] == tag:
                del self._stack[i:]
                break
        if tag in {"div", "p", "td", "th", "li", "dd", "dt", "tr", "h1", "h2", "h3", "figcaption"}:
            self.text.append("\n")

    def handle_data(self, data: str) -> None:
        skipped, cell = self._flags()
        if skipped:
            return
        self.text.append(data)
        if cell:
            self.settings[-1] += data


def findings(sheet: str) -> list[str]:
    """Each printed line with provenance or "owner", and each bare "hand" cell."""
    parser = _Sheet()
    parser.feed(sheet)
    found = []
    for line in "".join(parser.text).splitlines():
        line = " ".join(html.unescape(line).split())
        for pattern, what in ((PROVENANCE, "provenance"), (OWNER, "owner")):
            if match := pattern.search(line):
                found.append(f"{what} ({match[0]!r}): {line}")
    for cell in parser.settings:
        for part in re.split(r"[;\n]", " ".join(cell.split())):
            if bare_hand(part):
                found.append(f"unqualified 'hand' in a tool/settings cell: {cell.strip()!r}")
                break
    return found


def check(sheet: Path) -> list[str]:
    return findings(sheet.read_text(encoding="utf-8"))


def main(argv: list[str]) -> int:
    bad = 0
    for name in argv:
        for line in check(Path(name)):
            print(f"{name}: {line}")
            bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
