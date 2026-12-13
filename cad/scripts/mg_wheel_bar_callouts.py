"""Dimension text the MHA-MG-08 part authors on its marked dimensions.

The part builder writes every lane below on its source dimension; the
drawing imports them verbatim and only reads them back.  Setting dimension
text from the drawing writes through to the imported source dimension, and
the drawing's native save then saves the dirtied part outside its own recipe
(``cad/docs/pipeline/evidence/vm2-datum-placement/source-hash-cause.md``,
fleet issue #1942).

The mating numbers are literals so the wheel group, axle and pen hanger stay
out of this part's recipe; ``test_mg_wheel_bar_drawing`` pins them to their
config rows.
"""

from __future__ import annotations

from _title_block_units import render_number
from mg_wheel_bar_spec import WALL_CALLOUT_MIN_IN

CALLOUT_PREFIX = 1  # swDimensionTextPrefix
CALLOUT_BELOW = 4  # swDimensionTextCalloutBelow


def _wall_row(bore: str) -> str:
    """The hole's least wall at the full worst case, an owner-ruled minor
    (mg_wheel_bar_spec.BORE_ROW_WALLS)."""
    return f"WALL {render_number(WALL_CALLOUT_MIN_IN[bore], 'in', 3)} MIN"


# The axle bore prints its LIMIT (mg_wheel_bar_spec.AXLE_BORE_LIMITS, owner
# ruling 2026-12-01, traveler campaign Q8) over the process that makes it,
# the 3/16 drill (drawing-guidelines.md rule 12: a hole callout says what to
# do), and names its bonded fit on the axle by number with the clearance
# those limits leave over the drill rod's band (test_mg_wheel_bar_drawing
# pins it to mg_wheel_group.BAR_BOND_GAP).
AXLE_BORE_CALLOUT = (
    "3/16 DRILL THRU\nBONDED ON MHA-MG-07 (CLEARANCE .0037 MAX)\n"
    + _wall_row("axle bore")
)
# The depth's .XXX sets the stack that places the bonded axle's end under
# the back face.
BAR_DEPTH_CALLOUT = "SETS MHA-MG-07\nAXLE END STACK"
# Under the drawing's own native hole callouts (drawing annotations, not
# imported model dimensions, so the sheet writes them):
# - 2X 1/16 x .25 blind alignment pin holes (owner ruling 2026-11-29, operation
#   video 4/4 at 9:30): native Hole Wizard callout owns Ø.0625 and ↧ .25; below
#   rows point to Note 2 and state the least pin wall.
# - 2X #4-40 UNC THRU hanger taps: names the mating pen hanger for the .XXX
#   baseline stations (.185, .585); all tap walls meet the .080 target.
# - 2X #8 clamp clearance holes: names the taps it clears, Note 1, and wall.
# mg-wheel-bar RV-09, RV-10, RV-11 (hanger pin walls below .080 target).
HANGER_PIN_CALLOUT = "SEE NOTE 2\n" + _wall_row("hanger pins")
HANGER_TAP_CALLOUT = "MATES MHA-PN-02"
CLAMP_HOLE_CALLOUT = "CLEARS MHA-SH-02 TAPS, SEE NOTE 1\n" + _wall_row("clamp holes")

SCREW_LINE_NOTE = (
    "1. EACH .196 HOLE TO ITS MHA-SH-02 TAP:\n"
    "   OFFSET UP TO .003 OVER MHA-SH-VN-53 CLEARANCE."
)
# Note 2: every pin-hole location prints REF, so the note names who owns
# them (drawing-guidelines.md rule 4, form 2): MHA-PN-02's CNC-drilled 1/16
# pilots (pn_pen_hanger_spec.PIN_PILOT_DRILL) guide the drill, at the strap
# position MHA-PN-00 step 7D sets (pn_pen_assembly_sheet.ASSEMBLY_STEPS).
PIN_HOLE_NOTE = (
    "2. MATCH-DRILL THROUGH MHA-PN-02 1/16 PILOTS\n"
    "   PER MHA-PN-00 STEP 7D; BOND MHA-PN-08\n"
    "   (LOCTITE 638, CLEARANCE .0045 MAX)."
)
DRAWING_NOTES = f"{SCREW_LINE_NOTE}\n{PIN_HOLE_NOTE}"

# lane -> (feature, dimension) -> text.
CALLOUTS: dict[int, dict[tuple[str, str], str]] = {
    CALLOUT_BELOW: {
        ("AxleBoreProfile", "AxleBoreDia"): AXLE_BORE_CALLOUT,
        ("Bar", "BarDepth"): BAR_DEPTH_CALLOUT,
    },
}


def authored_text() -> dict[str, dict[str, dict[int, str]]]:
    """feature -> dimension -> lane -> text: everything the part writes."""
    authored: dict[str, dict[str, dict[int, str]]] = {}
    for lane, rows in CALLOUTS.items():
        for (feature, name), text in rows.items():
            authored.setdefault(feature, {}).setdefault(name, {})[lane] = text
    return authored


def authored_by_name() -> dict[str, dict[int, str]]:
    """dimension name -> lane -> text (the drawing's identity is the name)."""
    return {
        name: lanes
        for by_name in authored_text().values()
        for name, lanes in by_name.items()
    }


def callout_rows(text: str) -> tuple[str, ...]:
    """A callout's rows, independent of CRLF."""
    return tuple(row.strip() for row in text.replace("\r", "").split("\n"))
