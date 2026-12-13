r"""Crankshaft drawing prose: callouts and numbered sheet notes.

Imported only by ``draw_crankshaft`` and its offline test (codex #361; see
``crank_hub_notes``), so wording edits re-key the drawing without rebuilding
the part.
"""

from __future__ import annotations

import _config
from _surface_finish import surface_finish_by_key
import dt_crank_hub_geometry as hub
from dt_crank_hub_notes import CROSS_HOLE_TAPER
import dt_crank_pinion_spec as pinion
from dt_crank_drive_gear_spec import inch_text
from dt_crankshaft_spec import (
    DRIVE_PIN_SPIGOT_RIM_WORST,
    JOURNAL_BORE_BAND,
    JOURNAL_BORE_DIA,
    JOURNAL_DIA,
    JOURNAL_DIA_BAND,
    PINION_SEAT_DIA,
    PINION_SEAT_DIA_BAND,
    SHAFT_DIA,
    SURFACE_FINISHES,
)

# Native roughness readback uses the same part-owned control as symbol authoring.
# Keep manufacturing text derivation out of the presentation-only recipe.
COLLAR_REAR_FINISH_TEXT = (
    f"Ra {surface_finish_by_key(SURFACE_FINISHES, 'collar_rear_face').roughness_ra}"
)


def see_note(number: int) -> str:
    """The callout text that links a feature to numbered sheet note ``number``."""
    return f"SEE NOTE {number}"


# Note 1: the MHA-DT-09 cross-hole (#1678).  The shaft is NOT drilled alone:
# at assembly, with crank hub MHA-DT-31 flush on the dome root, #14 is
# match-drilled through MHA-DT-31's pre-drilled #14 pilot into this shaft and
# both are taper-reamed 1:48 together (MHA-DT-31 note 1, MHA-DT-00 step 6).
# The native callout prints the #14 drill and AT ASSEMBLY, SEE NOTE 1 (one
# row <= 31 characters; rule 7: size and process lines plus at most two lines
# of words).  Note 1 states the match-drill, taper ream (shared taper string),
# mate, pin, fit by standard name (rule 26: DRIVE), and acceptance (keeper
# ring MHA-DT-27 clears hub; dt_crank_pin_ring_spec.PIN_PROUD).  Two lines
# <= 73 characters keep SHEET_NOTES at 11 rows, clear of OverallLength.
CROSS_HOLE_NOTE_NUMBER = 1
CROSS_HOLE_CALLOUT = f"AT ASSEMBLY, {see_note(CROSS_HOLE_NOTE_NUMBER)}"
CROSS_HOLE_NOTE = "\n".join(
    (
        f"{CROSS_HOLE_NOTE_NUMBER}. AT ASSEMBLY, MATCH-DRILL THRU MHA-DT-31 PILOT AND TAPER-REAM {CROSS_HOLE_TAPER} FOR",
        "   PIN MHA-DT-09, DRIVE FIT; STOP WHILE KEEPER RING MHA-DT-27 CLEARS HUB.",
    )
)

# Note 2: the seat spigot.  Its diameter is held under nominal for one
# reason: the #25 chain wrapping the sprocket passes over the spigot
# (dt_crankshaft_spec).  Rule 4: a tight dimension names its mate on a
# numbered note linked to it; rule 26: never AIR for clearance.  The same
# note names what the spigot's two faces meet, for the two three-place
# stations that locate them (one feature, one linked note).
SPIGOT_NOTE_NUMBER = 2
SPIGOT_CALLOUT = see_note(SPIGOT_NOTE_NUMBER)
# The chain by its drawing number, its catalogue size after it (rule 4).
# Two rows: on one, the row ran into the title block (machinist review of
# 76e4489d85).
SPIGOT_NOTE = "\n".join(
    (
        f"{SPIGOT_NOTE_NUMBER}. SPIGOT CLEARS CHAIN MHA-SH-VN-50 (#25); ITS FACES SEAT SPROCKET",
        "   MHA-PD-09 AND BEAR ON MHA-DT-05.",
    )
)


def _clearance(
    bore: float,
    bore_band: tuple[float, float],
    shaft: float,
    shaft_band: tuple[float, float],
) -> tuple[float, float]:
    """``(least, most)`` diametral clearance of a shaft in a bore, from both
    parts' printed limits (each band is ``(upper, lower)`` deviations)."""
    return (
        bore + min(bore_band) - (shaft + max(shaft_band)),
        bore + max(bore_band) - (shaft + min(shaft_band)),
    )


# Note 3: the three fit diameters. The crankshaft is made last: each diameter
# is turned to its mate's bore (reamed bores with no band, and MHA-DT-31's 3/8
# drilled bore per D27, delegated ruling 2026-11-25 Main under owner fit policy
# 2026-11-24, owner review #2144), so each prints as REF with acceptance here
# (fit audit 2026-11-23, MHA-DT-31.bore__MHA-DT-11.hub_shaft,
# MHA-DT-11.journals, MHA-DT-10.bore__MHA-DT-11.pinion_seat; rule 4 v2). Each
# callout keeps fit name above value and SEE NOTE 3 below; putting the full
# route under each diameter ran ~116 mm wide through adjacent leaders and the
# border (farm round 1 layout audit).
FIT_NOTE_NUMBER = 3
FIT_CALLOUT = see_note(FIT_NOTE_NUMBER)
SLIDING_FIT = "SLIDING FIT"
JOURNAL_FIT = "2X RUNNING FIT"
# Each mate by part name and number (machinist review of farm run
# 20261130T123926464Z: MHA-DT-05 and MHA-DT-10 had no name on the sheet).
# The names are the drive-train BOM's (draw_dt_drive_train_assembly
# .BOM_DESCRIPTIONS, up to any comma), which the offline test holds these to:
# importing that script would put its whole import closure in this drawing's
# key (dodo.module_deps_of).  The numbers are the registry's, read by literal
# stem so the config read-set stays these three rows (_buildgraph).
FIT_MATE_NAMES = {
    "dt-crank-hub": "CRANK HUB",
    "dt-cone-pivot-post": "CONE PIVOT POST AND CRANK COLUMN",
    "dt-crank-pinion": "CRANK PINION",
}
_HUB_NUMBER = _config.parts("dt-crank-hub")["number"]
_POST_NUMBER = _config.parts("dt-cone-pivot-post")["number"]
_PINION_NUMBER = _config.parts("dt-crank-pinion")["number"]
_ANALYSIS_FIT_CLEARANCES = {
    # The drilled hub bore is measured (its smallest reading) and the stub
    # turned to it, so the clearance is the turning's own (D27).
    _HUB_NUMBER: (hub.SHAFT_CLEARANCE_MIN, hub.SHAFT_CLEARANCE_MAX),
    _POST_NUMBER: _clearance(
        JOURNAL_BORE_DIA, JOURNAL_BORE_BAND, JOURNAL_DIA, JOURNAL_DIA_BAND
    ),
    _PINION_NUMBER: _clearance(
        pinion.BORE_DIA, pinion.BORE_DIA_BAND, PINION_SEAT_DIA, PINION_SEAT_DIA_BAND
    ),
}
if len({tuple(round(v, 6) for v in pair) for pair in _ANALYSIS_FIT_CLEARANCES.values()}) != 1:
    raise AssertionError(
        f"note 3 states one clearance for three fits: {_ANALYSIS_FIT_CLEARANCES}"
    )
# Plain inch clearance range for Note 3 (drawing-guidelines.md rule 4: plain
# inch steps at least .001 wide, not the converted-mm .0010-.0023 upper bound
# of shaft_in_bushing). Strictly inside each mate's analysis window so every
# cross-part stack stays conservative without changing any part model or mate.
FIT_CLEARANCE_MIN = 0.001 * 25.4  # .001 in
FIT_CLEARANCE_MAX = 0.002 * 25.4  # .002 in
for _mate, (_analysis_lo, _analysis_hi) in _ANALYSIS_FIT_CLEARANCES.items():
    if not (
        _analysis_lo - 1e-9
        <= FIT_CLEARANCE_MIN
        < FIT_CLEARANCE_MAX
        <= _analysis_hi + 1e-9
    ):
        raise AssertionError(
            f"note 3 clearance {(FIT_CLEARANCE_MIN, FIT_CLEARANCE_MAX)} leaves "
            f"{_mate} analysis window {(_analysis_lo, _analysis_hi)}"
        )
FIT_CLEARANCES = {
    mate: (FIT_CLEARANCE_MIN, FIT_CLEARANCE_MAX) for mate in _ANALYSIS_FIT_CLEARANCES
}
_FIT_LEAST, _FIT_MOST = FIT_CLEARANCE_MIN, FIT_CLEARANCE_MAX
# One fit to a row under the lead-in: with the names, the three on one row
# ran past the 73-character row the sheet has proven.
FIT_NOTE = "\n".join(
    (
        f"{FIT_NOTE_NUMBER}. TURN EACH FIT TO ITS MATE'S BORE LESS "
        f"{inch_text(_FIT_LEAST, 3)}-{inch_text(_FIT_MOST, 3)}:",
        f"   <MOD-DIAM>{inch_text(SHAFT_DIA, 4)} IN {_HUB_NUMBER} "
        f"({FIT_MATE_NAMES['dt-crank-hub']});",
        f"   2X <MOD-DIAM>{inch_text(JOURNAL_DIA, 4)} IN {_POST_NUMBER} "
        f"({FIT_MATE_NAMES['dt-cone-pivot-post']}, CRANK BORE);",
        f"   <MOD-DIAM>{inch_text(PINION_SEAT_DIA, 4)} IN {_PINION_NUMBER} "
        f"({FIT_MATE_NAMES['dt-crank-pinion']}).",
    )
)

# Note 4: the dome end's centre.  Owner ruling 2026-11-20 (#2369, "Follow
# recommendations unless noted otherwise"; the recommendation: "Add the
# sacrificial-stub permission; it costs one note and protects the crank mesh
# runout"): the shaft may be turned between centres, the dome end's centre in
# extra stock past the dome.  The note states the finished part (no centre
# in the dome) and the stock allowance (rule 7's `n STOCK OK`); the machinist
# review of 3d3ad23a09 gated the earlier wording's cut-off and forming order
# as a method.  The plain end's leadered note links it.
CENTRE_STUB_NOTE_NUMBER = 4
CENTRE_STUB_CALLOUT = see_note(CENTRE_STUB_NOTE_NUMBER)
CENTRE_STUB_NOTE = "\n".join(
    (
        f"{CENTRE_STUB_NOTE_NUMBER}. NO CENTRE HOLE IN THE FINISHED DOME; A CENTRE IN EXTRA STOCK",
        "   PAST THE DOME OK.",
    )
)

# Note 5: the thinnest wall round the drive-pin holes, to the seat spigot's
# rim, at the printed worst case (crankshaft_spec rounds it down): stated as
# the fact the shop holds (rule 20), on a flag note the holes' callout links
# (rule 7: a callout carries at most two lines of words; machinist review of
# farm run 20261130T103659311Z counted three under it).
# Emits approved declaration dt-crankshaft RV-02 (owner rulings 2026-10-18,
# #991, and 2026-11-13, #1679: accepted for good, as on the original).
DRIVE_PIN_RIM_NOTE_NUMBER = 5
DRIVE_PIN_RIM_NOTE = (
    f"{DRIVE_PIN_RIM_NOTE_NUMBER}. DRIVE-PIN HOLE TO SPIGOT RIM "
    f"{inch_text(DRIVE_PIN_SPIGOT_RIM_WORST, 3)} MIN."
)

# The sheet's numbered notes, in one block under the general note.
SHEET_NOTES = "\n".join(
    (CROSS_HOLE_NOTE, SPIGOT_NOTE, FIT_NOTE, CENTRE_STUB_NOTE, DRIVE_PIN_RIM_NOTE)
)

# The Depth names its stack on its own row: a callout below would lift the
# value into the row above.  No AIR (rule 26).  The two three-place far-end
# collar stations link note 2 the same way, which names the mate of each
# face: words on a location dimension gated the machinist review of
# d40d806387 (rule 7: a location carries its value and band; the mate sits
# on a linked flag note).
COLLAR_REAR_MATE = f" {SPIGOT_CALLOUT}"
COLLAR_SEAT_MATE = f" {SPIGOT_CALLOUT}"
SHAFT_LENGTH_MATE = " SETS CLEARANCE MHA-DT-31 TO MHA-PD-09"
# The one Ø.375 ±.010 covers both bare necks by its count alone: a location
# phrase (BEHIND COLLAR AND AT SEAT STEP) is a prose locator (round-3
# machinist review), and nX names identical features (ASME Y14.5).
NECKS = "2X"

# Under the native 2X Ø.0930 REAM THRU callout on the seat spigot's two holes
# (.0930 reamer, no band, the pin is the gauge; fit audit 2026-11-23,
# MHA-DT-11.drive_pin_holes), two lines of words (rule 7): the dowel's press
# fit, its acceptance by feel and the driven sprocket (named once here, since
# location dimensions carry value and band only), then the link to note 5's
# rim wall.  The press direction and its proud stop are assembly
# instructions (rules 7 and 23: print it where it is made): MHA-DT-00 step 4
# and its sheet 16 row carry them, at the shared
# sh_vn_sprocket_drive_pin_spec.PROUD_RANGE.
DRIVE_PIN_NUMBER = _config.parts("sh-vn-sprocket-drive-pin")["number"]
DRIVE_PIN_CALLOUT = "\n".join(
    (
        f"{DRIVE_PIN_NUMBER} PRESS FIT, NOT BY HAND; DRIVES MHA-PD-09",
        see_note(DRIVE_PIN_RIM_NOTE_NUMBER),
    )
)

# Punched witness on the dome, flagged with a leader (drawing-guidelines.md
# rule 7). Any spot on the dome works since MHA-DT-00 aligns it with the hub's
# mark before taper-reaming. Naming ON DOME removes any end-face ambiguity in
# the left end view. Rule 26 avoids "BY EYE"; two rows avoids a five-line
# stacked callout (rule 7).
FIDUCIAL_NOTE = "PUNCH MARK ON DOME,\nLOCATION NOT CRITICAL"

# 16T retention-pin hole is match-reamed at assembly through the seated
# pinion's radial hole (dimensioned on MHA-DT-10 from its boss face, rules 4
# and 26). Size line prints REF pin diameter so no dimension attaches to hidden
# edges (rule 9). Two lines total (rule 7; round 3 counts the REF size line as
# words), matching MHA-DT-10's wording (DRIVE FIT ON PIN MHA-DT-29; NOT
# REMOVABLE BY HAND). Flush pin ends belong to MHA-DT-00 step 4 (rule 7).
# Keeping the fit row last and longest makes SolidWorks start the leader from
# its right end, clearing the Ø.3125 block (farm round 1).
PINION_PIN_CALLOUT = "\n".join(
    (
        f"(<MOD-DIAM>{inch_text(pinion.PIN_DIA, pinion.PIN_HOLE_DIA_PLACES)})"
        f" MATCH-REAM THRU {pinion.PINION_NUMBER} PIN HOLE,",
        f"DRIVE FIT ON PIN {pinion.PIN_NUMBER}, NOT REMOVABLE BY HAND",
    )
)

# Lathe centre permission (drawing-guidelines.md rule 11): plain far end
# flagged here by leader to its rim in the Front view, dome end covered by general
# note 4 (owner ruling 2026-11-20, #2369: extra stock past dome OK, no centre
# in finished dome). No "SEE NOTE 4" here (Codjiflo on #3158: pointed from the
# plain end to the dome). The dome's punch mark (FIDUCIAL_NOTE) is separate.
# At most two rows (rule 7).
CENTRES_NOTE = "LATHE CENTRE OK\nAT THIS END"
