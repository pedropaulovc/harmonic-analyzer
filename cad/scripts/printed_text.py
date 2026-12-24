"""What a traveler prints for the machinist: the patterns it never prints.

Owner feedback (Pedro, 2026-11-29 and 2026-11-30): the machinist at the
machine is the owner, so a sheet prints no provenance (who ruled or accepted
what and when, where a fact came from, "not from a data sheet", "on record",
an issue number) and no hand-off to "the owner"; and no tool, feed or setting
cell is the unqualified word "hand": the cell names what is used ("by hand,
T-handle tap wrench", "cross-slide handwheel", "saw arm lowered by hand") or
is left empty. Nor does a step repeat the shop standing page
(``cad/process/shop/standing.toml``, rule T18) in the words the traveler
reviews found re-worded across many sheets (:data:`STANDING_REPEATS`), nor
print a number to work out inside a line to type as a parenthesis, which the
controller reads as a comment (:data:`COMMENTED_VALUE`, rule T12).

``test_traveler_printed_text.py`` holds every plan's and the shop's printed
text to these patterns; :func:`check` holds the rendered sheet to them too, so
text prechips itself prints from a plan's data (a bond's ``accepted_by`` once
printed "strength accepted by the shop, not from a data sheet") is caught where
no plan string carries it. ``prechips_traveler.py`` runs it on both profiles'
sheets and fails the render (exit 2) on a finding.

usage: uv run --frozen python cad/scripts/printed_text.py <traveler.html>...
"""

from __future__ import annotations

import base64
import html
import re
import sys
import urllib.parse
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
# What a traveler never prints because it belongs to the build graph,
# repository files, inventory ownership, or internal drawing/audit echoes
# (owner direction 2026-12-11): doit task names, config/source filenames,
# ownership tags, raw shop-inventory record keys, release packaging paths,
# defensive "Not gauged" disclaimers, CAM "posted" wording, and redundant
# drawing/title-block label echoes.
BUILD_METADATA = re.compile(
    r"\b(?:cam|part|drawing|assembly|prechips|package|verify|check):[a-z0-9_:-]+"
    r"|\b(?:plan\.toml|cam\.py|dodo\.py|standing\.toml|features\.toml)\b"
    r"|\b(?:doit|prechips)\b"
    r"|\(owned\)|,\s*owned\b|\bthe owned\b|\bnot owned\b"
    r"|\b(?:cnc|gauges|tools|workholding|fixtures|machines|consumables|stock|holders|hardware|dro|measured_cuts|measured_runout)\.[a-z0-9_-]+\b"
    r"|the drawing's MATERIAL|the part's (?:spec|record)"
    r"|\brelease bundle\b"
    r"|\bnot gauged\b"
    r"|\bposted (?:for|at|with|in|from)\b"
    r"|\(drawing:|the drawing's note \d|\(FINISH:"
    r"|\[(?:dwg|trv)\.[a-z0-9_.-]+\]"
    r"|\b(?:dwg|trv)\.[a-z][a-z0-9-]*(?:\.[a-z][a-z0-9-]*)*\b",
    re.IGNORECASE,
)
# Distributor catalog SKUs stay in TOML comments and shop-equipment purchase
# records, never in printed tool descriptions or operations (Rule T1 allows
# supplier/SKU in a plan's arriving `stock`/`material` when stock condition or
# blank geometry depends on it, so VENDOR_SKU is checked by
# test_traveler_printed_text.py outside plan stock/material fields).
VENDOR_SKU = re.compile(
    r"\b(?:McMaster(?:-Carr)?|OnlineMetals|MSC|Shars|LMS|LittleMachineShop)\s+[A-Z0-9-]*\d[A-Z0-9-]*\b"
    r"|\bHaas(?: Tooling)?\s+\d{2}-\d{4}\b",
    re.IGNORECASE,
)
# A fluid or lubricant the sheet does not name (owner 2026-11-30: every
# traveler names the product, from cad/process/shop/fluids.toml by material
# and operation; prechips prints it). The product names themselves pass:
# "ISO VG 32 machine oil" and "Sta-Plex red grease" are not "machine oil" or
# "grease" alone, and "degrease" is a cleaning step.
VAGUE_FLUID = re.compile(
    r"\bcutting (?:oil|fluid)s?\b"
    r"|\btap(?:ping)? fluid\b"
    r"|\blubricants?\b"
    r"|\blight (?:machine[- ])?oil\b"
    r"|(?<!VG 32 )\bmachine[- ]oil\b"
    r"|\bbrush oil\b"
    r"|\b(?:drop|dab|film|coat) of oil\b"
    r"|\boil (?:the|it|its|each|every|them)\b"
    r"|(?<!red )\bgreas(?:e|ed|es)\b",
    re.IGNORECASE,
)
# What the shop standing page (cad/process/shop/standing.toml) already says,
# re-worded in a step: rule T18 findings the traveler review of 2026-11-30
# confirmed on several sheets, each (pattern, the standing row it repeats).
# A step keeps its own value and its departure: the bare shift command
# `G10 L20 P1 Z<the DRO Z + .0100>` with what it is for ("Z0 goes back for
# the next blank"), "do not home from here to ...", the tap guide's "spindle
# off", a spray can's "well-ventilated space" and a probe offset's own
# reason ("the probe's radius .0549 plus the .020 skim") all pass.
_HOMING_EVENT = r"(?:an? )?(?:power cycle|controller (?:reset|restart)|E-stop|alarm|limit switch hit|stall|crash)"
# A shift's argument, the number to work out between `<` and `>`: it ends at
# its own `>`, so on a rendered line (no backticks) it never runs on into the
# next sentence.
_ARGUMENT = r"[^`;<>]*>`?"
_SHIFT = r"G10 L20 P1 ([XYZ])<the DRO \1" + _ARGUMENT  # the stopped-tool shift, code span or rendered
STANDING_REPEATS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"\bgloves(?:,? (?:and )?apron)?,? (?:and )?goggles on\b|(?<!well-)\bventilated\b|\bair moving\b", re.I),
        "Finishing chemicals (protective gear, air)",
    ),
    (
        re.compile(r"\baxes stopped\b(?: again)?[,:]?\s*(?:enter\s+)?`?G10 L20\b|G10 L20 P1 [XYZ]<" + _ARGUMENT + r",? (?:the )?axes stopped\b", re.I),
        "Shifting a zero (axes stopped)",
    ),
    (
        re.compile(_SHIFT + r",?\s*(?:which\s+)?(?:(?:lowers|raises|moves|puts|brings) [XYZ]0\b|\((?:[XYZ]0 )?(?:back )?toward [+−-][XYZ]\))"),
        "Shifting a zero (which way the sign moves it)",
    ),
    (re.compile(r"\bmm\s*=\s*in\b|\bin\s*[×x]\s*25\.4\b"), "Units"),
    (re.compile(rf"{_HOMING_EVENT}(?:,\s*(?:or\s+)?{_HOMING_EVENT})*,?\s+or\s+{_HOMING_EVENT}"), "Home again only after"),
    (re.compile(r"\bradius short\b|\b3D probe(?: in)?, spindle off\b", re.I), "Zeroing"),
    (re.compile(r"\(FluidNC,\s*CNCjs\)", re.I), "PM-30MV CNC mill (controller and sender)"),
    (re.compile(r"\b(?:the|every) file starts with an `?M6`?", re.I), "Tool changes (M6 at the start of each file)"),
)
# A number the builder works out, inside a line to type, written in
# parentheses after its word's letter (`G10 L20 P1 Z(the DRO Z + .0100)`):
# FluidNC reads the parentheses as a comment, so the line sent as printed has
# no Z word. Rule T12 writes it `Z<the DRO Z + .0100>`, which the controller
# refuses as printed, and the standing page says once what `<...>` means.
COMMENTED_VALUE = re.compile(r"(?<![A-Za-z])[A-Z][-−]?\(")
_PLACEHOLDER = re.compile(r"<[^<>]*>")


def commented_value(span: str) -> re.Match[str] | None:
    """A parenthesis straight after a word's letter in a line to type, outside
    any ``<...>`` placeholder (a formula inside one, ``Z<L-(the reading)>``,
    is the builder's arithmetic, not a word)."""
    return COMMENTED_VALUE.search(_PLACEHOLDER.sub("<>", span))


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
    """The sheet's printed text, its setting cells' texts and its code spans'
    texts (``<code>``, what the builder types). Style and script
    are skipped; a picture's text prints, whether the SVG is inline or an
    ``<img>`` embed (``data:image/svg+xml``), each ``<text>`` and each
    placed ``<tspan>`` (x, y or dy) its own line.
    Its ``alt`` and ``<title>`` are not printed."""

    _SKIP = frozenset({"style", "script", "title", "desc"})
    _VOID = frozenset({"br", "img", "meta", "link", "hr", "input", "col", "wbr"})
    _BLOCK = frozenset(
        {"div", "p", "td", "th", "li", "dd", "dt", "tr", "h1", "h2", "h3", "figcaption", "text"}
    )

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.text: list[str] = []
        self.settings: list[str] = []
        self.code: list[str] = []
        self._stack: list[tuple[str, bool, int | None]] = []  # (tag, skipped, setting cell's index)

    def _cell(self) -> int | None:
        """The innermost open setting cell: nested cells keep their own text."""
        return next((cell for _, _, cell in reversed(self._stack) if cell is not None), None)

    def _emit(self, data: str) -> None:
        if any(skip for _, skip, _ in self._stack):
            return
        self.text.append(data)
        if (cell := self._cell()) is not None:
            self.settings[cell] += data
        if any(tag == "code" for tag, _, _ in self._stack):
            self.code[-1] += data

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag in self._VOID:
            if tag == "br":
                self._emit("\n")
            elif tag == "img" and (picture := _embedded_svg(attributes.get("src") or "")) is not None:
                inner = _Sheet()
                inner.feed(picture)
                self._emit("\n" + "".join(inner.text) + "\n")
            return
        # A block, or a <tspan> placed on its own line, starts a new line in
        # the enclosing text (and cell) before its own text.
        if tag in self._BLOCK or (tag == "tspan" and attributes.keys() & {"x", "y", "dy"}):
            self._emit("\n")
        classes = (attributes.get("class") or "").split()
        cell = None
        if "setting-value" in classes or "tool" in classes:
            cell = len(self.settings)
            self.settings.append("")
        if tag == "code":
            self.code.append("")
        self._stack.append((tag, tag in self._SKIP, cell))

    def handle_endtag(self, tag: str) -> None:
        if tag in self._BLOCK:
            self._emit("\n")
        for i in range(len(self._stack) - 1, -1, -1):
            if self._stack[i][0] == tag:
                del self._stack[i:]
                break

    def handle_data(self, data: str) -> None:
        self._emit(data)


def _embedded_svg(src: str) -> str | None:
    """The SVG source of a ``data:image/svg+xml`` URL, else None."""
    if not src.startswith("data:image/svg+xml"):
        return None
    header, _, payload = src.partition(",")
    if header.endswith(";base64"):
        return base64.b64decode(payload).decode("utf-8")
    return urllib.parse.unquote(payload)


def findings(sheet: str, *, check_vendor_sku: bool = False) -> list[str]:
    """Each printed line (picture text included) with provenance, "owner",
    an unnamed fluid, build/repo metadata or a repeat of the standing page
    (and, when ``check_vendor_sku`` is set, a distributor catalog SKU), each
    bare "hand" line of a tool or setting cell and each code span with a
    parenthesised number to work out."""
    parser = _Sheet()
    parser.feed(sheet)
    found = []
    checks = [
        (PROVENANCE, "provenance"),
        (OWNER, "owner"),
        (VAGUE_FLUID, "unnamed fluid"),
        (BUILD_METADATA, "build/repo metadata"),
    ]
    if check_vendor_sku:
        checks.append((VENDOR_SKU, "distributor catalog SKU"))
    for line in "".join(parser.text).splitlines():
        line = " ".join(html.unescape(line).split())
        for pattern, what in checks:
            if match := pattern.search(line):
                found.append(f"{what} ({match[0]!r}): {line}")
        for pattern, row in STANDING_REPEATS:
            if match := pattern.search(line):
                found.append(f"repeats the standing page's {row} row ({match[0]!r}): {line}")
    for cell in parser.settings:
        if any(bare_hand(line) for line in cell.splitlines()):
            found.append(f"unqualified 'hand' in a tool/settings cell: {' '.join(cell.split())!r}")
    for code in parser.code:
        if match := commented_value(code):
            found.append(f"a parenthesis after {match[0][:-1]!r} in a line to type is a controller comment; write <...>: {code!r}")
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
