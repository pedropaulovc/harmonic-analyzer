"""Sheet text for the cylinder-gear arbor (MHA-DT-13), above its spec.

``dt_cylinder_gear_shaft_spec`` is imported across the fleet for the arbor's
size, so the words the sheet and the part's Manufacturing Notes print live
here: editing them re-keys only this part and its drawing.
"""

from __future__ import annotations

from _inch_fraction import inch_fraction
from _surface_finish import SurfaceFinishControl
from dt_cylinder_gear_shaft_spec import (
    DOME_CALLOUT as _BASE_DOME_CALLOUT,
    LENGTH_CALLOUT as _BASE_LENGTH_CALLOUT,
    SHAFT_DIA,
)

# The cup-point set screws that make the spots, and the pedestal whose taps
# they are drilled through, by drawing number (rule 4; fan-out screen
# 20261107T081227004Z: "SET-SCREW SPOTS" named no mate).  Hard-coded, not
# read from ``_config.parts``: a registry read would make two more part rows
# rebuild inputs; test_dt_cylinder_gear_shaft_drawing checks them offline.
SET_SCREW_NUMBER = "MHA-SH-VN-54"
PEDESTAL_NUMBER = "MHA-DT-02"

# No roughness symbol: the O.D. is bought 3/8 ground stock, never cut
# (drawing-guidelines.md rules 4, 6 and 25; matches ch_fulcrum_shaft_spec and
# ch_pivot_shaft_spec).  Kept here instead of editing
# dt_cylinder_gear_shaft_spec, which 65 tasks import for SHAFT_DIA.
SURFACE_FINISHES: tuple[SurfaceFinishControl, ...] = ()

# drawing-guidelines.md rule 4: the O.D. is bought to size and never cut, so
# it prints REF beside the stock it is, not limits of size; the 20 MHA-DT-12
# gear bores are reamed to it (form 3: the bought rod is their gauge), so the
# callout names them and says so (the MHA-DT-02 strap bores' fit is printed
# on MHA-DT-02).  The stock's fraction comes from the spec's diameter.  Two
# short rows placed BELOW the REF value (SOLIDWORKS prints multi-line BELOW
# callouts cleanly; draw_dt_pinion_lift_rod) so the callout stays over the
# front view and well clear of the isometric view (rule 15).
SHAFT_DIA_CALLOUT = "\n".join(
    (
        f"{inch_fraction(SHAFT_DIA, what='arbor stock')} GROUND STOCK, AS SUPPLIED",
        "MHA-DT-12 BORES ARE REAMED TO IT",
    )
)

# Part-specific facts a machinist cannot read off the views (rule 7).  The
# length is cut to fit and both ends domed at assembly, so the shop supplies
# the bar long (7.50 MIN covers the nominal span, both domes and facing stock:
# test_dt_cylinder_gear_shaft_drawing).  Numbered flag note 1 links the supply
# and assembly-finishing requirement to both the length and dome callouts
# (rule 7).  A 7:.375 slender bar is turned between centres, which may stay.
SUPPLY_NOTE_NUMBER = 1
SUPPLY_LENGTH_IN = 7.5
SUPPLY_NOTE_LINK = f"SEE NOTE {SUPPLY_NOTE_NUMBER}"
LENGTH_CALLOUT = f"{_BASE_LENGTH_CALLOUT}\n{SUPPLY_NOTE_LINK}"
DOME_HEIGHT_CALLOUT = f"{_BASE_DOME_CALLOUT}\n{SUPPLY_NOTE_LINK}"

DRAWING_NOTES = "\n".join(
    (
        f"{SUPPLY_NOTE_NUMBER}. SUPPLY {SUPPLY_LENGTH_IN:.2f} MIN LONG, UNCUT; CUT AND DOME BOTH ENDS AT ASSEMBLY.",
        "CENTRES OK.",
    )
)
# The set screws' cup points bear in spots drilled through the pedestal taps
# at assembly (#743), so the bar is never flatted: a match-drill at assembly
# with its mates, a requirement (rule 7).  It prints at a leader on the bar's
# end under the pedestal strap, not in the unflagged block: the fan-out local
# repeat of e308920ca9 (3 of 3 runs) found nothing tied it to the shaft.  The
# spot is cut by the drill that passes the tap, its #43 tap drill
# (dt_arbor_pedestal_spec, "cup bears in a spot drilled ... with the #43 tap
# drill"), to its point only: farm r5 36077d60b3 (3 of 3 runs) found no size
# or depth.  Hard-coded like the numbers above; the drawing test checks the
# size against the pedestal tap's drill offline.
SPOT_DRILL = "Ø.089 (#43)"
SPOT_NOTE = "\n".join(
    (
        f"NO FLATS; {SET_SCREW_NUMBER} SPOTS: {SPOT_DRILL} DRILL",
        f"POINT ONLY, AT ASSEMBLY THROUGH {PEDESTAL_NUMBER} TAPS",
    )
)
