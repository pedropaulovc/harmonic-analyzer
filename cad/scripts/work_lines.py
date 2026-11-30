"""Printed lines of each operation's Work cell on a rendered hobby traveler.

Rule T12 (cad/docs/traveler-guidelines.md) holds an operation to at most
``LIMIT`` printed lines in its Work cell, not counting the op's separate
**Check:** paragraph. A count from the plan's text can only estimate the wrap:
it misses each step of a ``steps`` list starting its own line, the narrower
cell beside a Tool/settings entry, bold stop steps, code spans and the browser's
own break opportunities. So the lines are counted where they are laid out: the
sheet is opened in the same Edge or Chrome that prints the PDF, and a script
counts the distinct line boxes of the Work cell's text.

The sheet's CSS has no print-only rule that changes widths (only ``@media
screen`` padding above and below the body), and its body is ``max-width:
7.5in``, the Letter page's width inside its 0.5in margins. A window wider than
that lays the cell out at the width it prints at.

Counted: every text line of the cell after the op number, including each step
of a steps list and the step checks and stops inside it. Not counted: the op's
own Check paragraph (a ``div.text`` opening with ``<strong>Check:</strong>``)
and the floated feed (``hand``) that shares the first line.

``prechips_traveler.py`` runs :func:`check` on the hobby sheet it has just
rendered and fails the render (exit 2) on an operation over ``LIMIT``.

usage: uv run --frozen python cad/scripts/work_lines.py <traveler-hobby.html>...
"""

from __future__ import annotations

import html
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

LIMIT = 6
# Line boxes whose bottoms differ by less than this (px) are one printed line:
# a code span or a bold run shifts its box's bottom by a pixel or two.
_SAME_LINE_PX = 6
# A sheet lays out in ~1 s; this bounds a browser that never exits.
MEASURE_TIMEOUT_S = 120
_RESULT = re.compile(r'<pre id="work-lines">(.*?)</pre>', re.S)
# Wider than the sheet's 7.5in (720 px) body, so the body lays out at its
# printed width.
_WINDOW = "--window-size=1000,1400"
_PROBE = (
    "<script>(() => {"
    "  const rows = [];"
    "  for (const row of document.querySelectorAll('table.operations tr')) {"
    "    const num = row.querySelector(':scope > td.op-number');"
    "    if (!num) continue;"
    "    const cell = num.nextElementSibling;"
    "    const bottoms = [];"
    "    const walker = document.createTreeWalker(cell, NodeFilter.SHOW_TEXT);"
    "    let node;"
    "    while ((node = walker.nextNode())) {"
    "      if (!node.textContent.trim()) continue;"
    "      const parent = node.parentElement;"
    "      if (parent.closest('.op-feed')) continue;"
    "      const host = parent.closest('div.text');"
    "      if (host && host.parentElement === cell && host.firstElementChild"
    "          && host.firstElementChild.tagName === 'STRONG'"
    "          && host.firstElementChild.textContent.trim() === 'Check:') continue;"
    "      const range = document.createRange();"
    "      range.selectNodeContents(node);"
    "      for (const r of range.getClientRects()) if (r.width > 0) bottoms.push(r.bottom);"
    "    }"
    "    bottoms.sort((a, b) => a - b);"
    "    let lines = 0, last = -Infinity;"
    f"    for (const b of bottoms) {{ if (b - last >= {_SAME_LINE_PX}) lines++; last = b; }}"
    "    rows.push([num.textContent.trim(), lines]);"
    "  }"
    "  document.body.innerHTML = '<pre id=\"work-lines\"></pre>';"
    "  document.getElementById('work-lines').textContent = JSON.stringify(rows);"
    "})();</script>"
)


def probe_html(sheet_html: str) -> str:
    """The sheet with the counting script run last, after the body has parsed."""
    end = sheet_html.rfind("</body>")
    if end < 0:
        return sheet_html + _PROBE
    return sheet_html[:end] + _PROBE + sheet_html[end:]


def parse(dom: str) -> list[tuple[str, int]]:
    """The (op number, lines) pairs the probe left in the dumped DOM. None
    found is an error, not a pass: prechips is unpinned, and a release that
    renames the operations table must not switch the gate off unseen."""
    found = _RESULT.search(dom)
    if found is None:
        raise RuntimeError("the browser's DOM dump carries no work-lines result")
    rows = [(str(op), int(lines)) for op, lines in json.loads(html.unescape(found[1]))]
    if not rows:
        raise RuntimeError(
            "no operation rows found (table.operations > tr > td.op-number): "
            "has prechips changed the sheet's markup?"
        )
    return rows


def measure(browser_path: str, sheet: Path) -> list[tuple[str, int]]:
    """Each operation's printed Work-cell lines on ``sheet``, in sheet order."""
    with tempfile.TemporaryDirectory(prefix="ha-work-lines-", ignore_cleanup_errors=True) as tmp:
        page = Path(tmp) / "probe.html"
        page.write_text(probe_html(sheet.read_text(encoding="utf-8")), encoding="utf-8")
        cmd = [
            browser_path, "--headless", "--disable-gpu", "--no-first-run",
            f"--user-data-dir={Path(tmp) / 'profile'}", _WINDOW, "--dump-dom", page.resolve().as_uri(),
        ]
        try:
            result = subprocess.run(
                cmd, capture_output=True, encoding="utf-8", errors="replace",
                timeout=MEASURE_TIMEOUT_S, check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(
                f"{Path(browser_path).name} did not lay out {sheet.name} within {MEASURE_TIMEOUT_S} s"
            ) from exc
    if result.returncode != 0:
        output = (result.stderr or "").strip() or "no output"
        raise RuntimeError(
            f"{Path(browser_path).name} could not lay out {sheet.name} (exit {result.returncode}): {output}"
        )
    return parse(result.stdout)


def over(lines: list[tuple[str, int]]) -> list[str]:
    """One finding per operation over ``LIMIT`` printed lines."""
    return [
        f"Op {op}: {count} printed lines in its Work cell (at most {LIMIT}, Rule T12)"
        for op, count in lines
        if count > LIMIT
    ]


def check(browser_path: str, sheet: Path) -> list[str]:
    """The operations on ``sheet`` whose Work cell prints over ``LIMIT`` lines."""
    return over(measure(browser_path, sheet))


def main(argv: list[str] | None = None) -> int:
    import prechips_traveler

    sheets = [Path(arg) for arg in (sys.argv[1:] if argv is None else argv)]
    if not sheets:
        print(__doc__.rsplit("usage: ", 1)[1].strip(), file=sys.stderr)
        return 2
    printer = prechips_traveler.browser()
    worst = 0
    for sheet in sheets:
        for op, count in measure(printer, sheet):
            worst = max(worst, count)
            flag = "  OVER" if count > LIMIT else ""
            print(f"{sheet}: Op {op}: {count}{flag}")
    return 1 if worst > LIMIT else 0


if __name__ == "__main__":
    raise SystemExit(main())
