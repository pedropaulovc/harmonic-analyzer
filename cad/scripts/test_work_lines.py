"""work_lines: what it counts in an operation's Work cell and Check paragraph,
and how the render reads the browser's answer."""

from __future__ import annotations

import pytest

import prechips_traveler
import work_lines

# Prechips' operations table, cut to what the count reads: the op number, the
# Work cell (a floated feed, text, a steps list, the op's Check paragraph) and
# a Tool/settings cell. ``white-space: pre-wrap`` makes each newline a line.
_SHEET = """<!doctype html><html><head><style>
body { font: 14px/1.2 Arial, sans-serif; max-width: 7.5in; margin: 0 auto; }
.operations { table-layout: fixed; width: 100%; }
.text, .steps { white-space: pre-wrap; margin: 0; }
.op-feed { float: right; }
</style></head><body><table class="operations">
<tr><td class="op-number">10</td><td colspan="2"><div class="text setting-value op-feed">hand</div>\
<div class="text">one\ntwo\nthree</div>\
<div class="text"><strong>Check:</strong> four\nfive\nsix\nseven</div></td></tr>
<tr><td class="op-number">20</td><td><ol class="steps"><li>one\ntwo</li>\
<li class="step-check"><strong>Check:</strong> three</li><li>four\nfive\nsix\nseven</li></ol></td>\
<td><div class="text tool">A tool\nover two lines</div></td></tr>
</table></body></html>"""


def test_the_probe_runs_after_the_body_has_parsed():
    probed = work_lines.probe_html("<html><body><p>sheet</p></body></html>")
    assert probed.index("<p>sheet</p>") < probed.index("<script>") < probed.index("</body>")


def test_the_dumped_result_is_read_back_in_sheet_order():
    dom = '<html><body><pre id="work-lines">[["10",3,4],["20",7,0]]</pre></body></html>'
    assert work_lines.parse(dom) == [("10", 3, 4), ("20", 7, 0)]
    with pytest.raises(RuntimeError, match="no work-lines result"):
        work_lines.parse("<html><body></body></html>")
    # A sheet whose markup the probe no longer finds fails loud, never passes.
    with pytest.raises(RuntimeError, match="no operation rows found"):
        work_lines.parse('<html><body><pre id="work-lines">[]</pre></body></html>')


def test_a_work_cell_over_six_or_a_check_over_four_is_a_finding():
    rows = [work_lines.OpLines("10", 6, 4), work_lines.OpLines("20", 7, 5)]
    assert work_lines.over(rows) == [
        "Op 20: 7 printed lines in its Work cell (at most 6, Rule T12)",
        "Op 20: 5 printed lines in its Check paragraph (at most 4, Rule T12)",
    ]


def test_the_printing_browser_counts_work_and_check_apart(tmp_path):
    try:
        printer = prechips_traveler.browser()
    except RuntimeError:
        pytest.skip("no Edge or Chrome on this host")
    sheet = tmp_path / "traveler-hobby.html"
    sheet.write_text(_SHEET, encoding="utf-8")
    # Op 10: three Work lines and a four-line Check paragraph; the floated feed
    # is neither. Op 20: every step line, its step check included (seven), is
    # Work; the Tool/settings cell is not counted.
    assert work_lines.measure(printer, sheet) == [("10", 3, 4), ("20", 7, 0)]
