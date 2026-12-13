r"""Pinion-swing-bracket dimensional contract -- the single source of truth shared
by the part build (``build_dt_pinion_bracket.py``) and its manufacturing drawing
(``draw_dt_pinion_bracket.py``).

PURE DATA, no SolidWorks/COM imports: the marked-dimension -> kept-dimension
NAME map, the decimal places the MODEL authors for each of those dimensions,
the bores' analysis bands, the fitted seat's band and the roughness controls.  Keeping this in ONE
module means a rename or a nominal change is a single edit that reaches both
scripts, so the part-side ``mark_dimensions_for_drawing`` set and the
drawing-side ``keep`` maps cannot silently drift apart.

Build-graph consequence (intended): geometry lives in
``dt_pinion_bracket_geometry`` so the drive-train assembly can consume it without
also depending on this module's drawing-only annotation contract.

The offline lockstep test (``test_dt_pinion_bracket_drawing.py``) asserts the part
marks and the drawing keeps EXACTLY ``DRAWING_DIMENSIONS``.
"""

from __future__ import annotations

import math

from _inch_wall_limits import WALL_TARGET_MM
from _printed_tolerance import printed_deviations
from _surface_finish import SurfaceFinishControl
from dt_pinion_bracket_geometry import (
    ARBOR_BORE as ARBOR_BORE,
    C2C as C2C,
    END_RADIUS_PLACES,
    HALF_WIDTH as HALF_WIDTH,
    OVERALL_LENGTH as OVERALL_LENGTH,
    PIN_BORE as PIN_BORE,
    PIN_DROP as PIN_DROP,
    PIN_SEAT as PIN_SEAT,
    PIVOT_BORE as PIVOT_BORE,
    PIVOT_BORE_BAND as PIVOT_BORE_BAND,
    R_END as R_END,
    THICKNESS as THICKNESS,
    THICKNESS_LIMITS as THICKNESS_LIMITS,
    THICKNESS_PLACES,
    UNIT as UNIT,
    WIDTH as WIDTH,
)
import dt_pinion_cam_pin_spec as _cam_pin
import dt_vn_pinion_strap_pin_spec as _strap_pin

# --- Tolerance bands.  Only the follower seat and the cross hole print one:
# the bonded seat the owner's .157 +.003/0 (tool audit Q8, 2026-11-23), the
# cross hole the spring pin's own window; every other feature is
# governed by its decimal places against the title block's general grades.
# The strap's former per-part numbers (a +/-0.10 bore centre distance, +/-0.05
# on the seat axis and through-thickness station, +/-0.05 on the bar thickness
# and a +0.10/0 seat depth) traced to no fit class and to no error-budget row:
# they were habit, not specification, and are gone. ---
# Option E-a: the strap is pinned to the torque shaft, which turns with it in
# the MHA-DT-18 block bores.  The pivot bore is reamed .2510, no band: the
# MHA-DT-19 shaft enters and turns by hand (fit audit F16, recommended form),
# so the strap goes onto the shaft for fit-up and the cross hole can be
# match-drilled through both.  The arbor bores are drilled 5/16 and the
# MHA-DT-22 journals are turned to them (owner ruling 2026-11-24, fit audit
# question 12).  Neither band is printed: each is the ANALYSIS band, what the
# tool is modelled to cut (the reamer's +.0005; the DRILLED HOLES row's
# +.004/0), which every stack reads (PIVOT_BORE_BAND lives in the geometry
# module, beside the bore, for the strap pin's stacks).  (upper, lower)
# deviations.
ARBOR_BORE_BAND = (0.1016, 0.0)  # ANALYSIS, 5/16 drill: .3125-.3165
# The MHA-DT-25 5/32 drill-rod stud slips into this seat and is bonded with
# LOCTITE 638 (U27; dt_pinion_cam_pin_spec proves the bond gap).  Owner
# ruling 2026-11-23, tool audit Q8 (option A): "Re-band to +.003/0, finish
# with the 1/8 end mill, check with .157/.160 pins".  It was +.0005/.0000
# (REAM_H7) with a FLAT-BOTTOM REAM: no flat-bottom .1570 reamer is sold as a
# catalogue item, and the bond needs no reamed band (largest gap .0042 against
# the 638's 0.25 mm).  (upper, lower) deviations.
PIN_SEAT_DIA_BAND = (0.0762, 0.0)  # +.003/.000

# Option E-a set-pin cross hole (dt_vn_pinion_strap_pin_spec).  Its location is a
# functional requirement, not habit: the hole is match-drilled at assembly
# through the strap and the MHA-DT-19 shaft together (owner ruling 2026-11-21,
# Pedro: "Pinion bracket cross hole: match-drill at assembly; fix the
# traveler and the sheet."), and every bit it runs off the bore axis comes
# straight off the shaft wall beside it (SHAFT_LIGAMENT_WORST).  Codex #858
# P2, user ruling (a): no location lives in prose.  Through the thickness the
# hole shares the follower seat's centreline, which the seat's own PinSeatCz
# (.180 from broad face A) locates; a second .18 station on that same line
# printed one location twice (machinist review, fan-out round 1).  Its
# far-face web is STRAP_FACE_WEB_WORST, still charged the looser .XX row.
# Across the bar the hole's centre sits
# ON the pivot-axis line the flank view draws (where the 7.000 starts), so it
# needs no offset: the former 3.18 from the pivot-bore wall (a hidden
# reference sketch) ran to a hidden line, which rule 9 forbids (r1 machinist
# review, #1007).  The diameter carries the spring pin's own functional band
# (dt_vn_pinion_strap_pin_spec), and the hole is drilled (rule 12).  Its
# callout is sheet text (draw_dt_pinion_bracket.CROSS_HOLE_CALLOUT), so
# wording edits never re-key the part.
CROSS_HOLE_DIA = _strap_pin.HOLE_DIA
CROSS_HOLE_BAND = _strap_pin.HOLE_BAND

# drawing-guidelines.md rule 17 (walls and webs) (#842, U27; audit W23) worst-case web from the blind seat to a broad
# face.  Codex #858 P2, user ruling (a) (2026-09-25): the seat's station is
# printed from broad face A as the model's own PinSeatCz, not as "CENTRED ON
# THICKNESS" prose, and the owner approved holding the station alone (the mm
# sheet's +/-0.10; .XXX here) for this web.  The strap's thickness sits on the
# title block's loose .XX grid at .36 (rules 3 and 17: the wall is fixed with
# geometry, not a tighter band; Codjiflo on #2106).  The far face then sees
# the thinnest bar less the station at its upper limit, the seat's
# upper-limit radius and the 0.05 drilled-hole allowance: .083 in, over the
# .080 target.  The near face clears it too.
_SEAT_STATION_LOWER, _SEAT_STATION_UPPER = printed_deviations(
    THICKNESS / 2.0, 3, unit=UNIT
)
_PIN_SEAT_MAX = PIN_BORE + PIN_SEAT_DIA_BAND[0]
PIN_SEAT_WEB_WORST = (
    THICKNESS_LIMITS[0]
    - (THICKNESS / 2.0 + _SEAT_STATION_UPPER)
    - _PIN_SEAT_MAX / 2.0
    - 0.05
)
PIN_SEAT_NEAR_WEB_WORST = (
    THICKNESS / 2.0 + _SEAT_STATION_LOWER - _PIN_SEAT_MAX / 2.0 - 0.05
)
if min(PIN_SEAT_WEB_WORST, PIN_SEAT_NEAR_WEB_WORST) < WALL_TARGET_MM:
    raise AssertionError(
        f"follower-seat web {PIN_SEAT_WEB_WORST:.3f} is under the .080 in target"
    )

# The seat floor is modelled sharp; the corner allowance is what the 1/8 end
# mill's corner leaves (rule 16, r2/r3 machinist review, #1007).  The seat
# callout prints it.  MHA-DT-25's end A bottoms on that floor (owner audit
# 2026-11-29, inside-corner seats): its least chamfer leg clears the largest
# corner by at least the shop's .001 reading (tolerance-policy.md), so the
# stud seats flat on the floor (the stud lies anywhere in the bonded seat's
# clearance, so one side stands on the corner: g = 0).
PIN_SEAT_FLOOR_CORNER_R_MAX = 0.2032  # .008
PIN_SEAT_CORNER_MARGIN = _cam_pin.END_A_CHAMFER_MIN - PIN_SEAT_FLOOR_CORNER_R_MAX
if PIN_SEAT_CORNER_MARGIN < 0.0254 - 1e-9:
    raise AssertionError(
        "the follower seat's floor corner is not .001 under MHA-DT-25's least end A chamfer"
    )
# The seat's size callout: its REF depth and flat floor (rule 26: never
# deferred to a view; Section B-B's .16 controls the floor), its flag to note
# 1, then the floor-corner allowance.  No cutter is named (tool audit Q8
# drops the REAM; MHA-PD-16's pilot precedent: "FLAT BOTTOM END MILL" named a
# tool, not a requirement).  #3693 (#3681 P2-7, Codjiflo on #3675): the
# bonded mate (rule 4), the compound's grade (rule 23) and the bond's
# diametral clearance printed three word lines under the process line,
# where rule 7 allows two, and folding them onto one row ran across both
# views; so they move to note 1, the callout keeping SEE NOTE 1.
# The clearance is the MHA-DT-25 5/32 drill rod's catalogue band in this
# seat's +.003/0 (dt_pinion_cam_pin_spec.BOND_CLEARANCE_MIN/MAX, inside
# LOCTITE 638's gap there); the seat band is the requirement, so the range
# prints as REF.  Machinist review r2 (farm run 20261124T125542720Z, blocker):
# the callout named the bond but not its clearance.
_BOND_CLEARANCE_TEXT = "-".join(
    f"{value / 25.4:.4f}".lstrip("0")
    for value in (_cam_pin.BOND_CLEARANCE_MIN, _cam_pin.BOND_CLEARANCE_MAX)
)
SEAT_NOTE = 1
PIN_SEAT_CALLOUT = "\n".join(
    (
        f"<HOLE-DEPTH> ({PIN_SEAT / 25.4:.2f}) FLAT BOTTOM".replace("(0.", "(."),
        f"SEE NOTE {SEAT_NOTE}",
        f"FLOOR CORNERS R{PIN_SEAT_FLOOR_CORNER_R_MAX / 25.4:.3f} MAX".replace(
            "R0.", "R."
        ),
    )
)

# --- Marked-dimension contract: feature -> the parametric dimension NAMES the
# print shows. ``build_dt_pinion_bracket`` marks exactly these; ``draw_dt_pinion_bracket``
# keeps exactly their union across its per-view ``keep`` maps. The offline test
# enforces ``union(marks) == union(keeps)``. ---
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "StrapProfile": {
        "PivotBoreDia",
        "ArborBoreDia",
        "ArborBoreCz",
        "BottomCapRadius",
        "TopCapRadius",
    },
    "Strap": {"Depth"},
    # drawing-guidelines.md rule 17 (walls and webs) (audit W23) and user ruling (a): the seat's station from broad
    # face A prints as the model's own PinSeatCz -- see PIN_SEAT_WEB_WORST.
    "PinSeatProfile": {"PinSeatDia", "PinSeatCy", "PinSeatCz"},
    "PinSeat": {"PinSeatDepth"},
    # Option E-a: the set-pin cross hole.  Its size; through the thickness it
    # shares the seat's centreline (PinSeatCz), across the bar the pivot-axis
    # line.
    "CrossHoleProfile": {"CrossHoleDia"},
}

# Decimal places ARE the tolerance statement (drawing-simplicity-policy.md `How the repository implements the guidelines`
# ), so the MODEL owns them: build_dt_pinion_bracket applies this map to the
# .SLDPRT and draw_dt_pinion_bracket only reads it back.
#
# #290 inch sheet.  Three places on the pivot bore, the .251 reamer's size
# (rule 4 form 3: a reamed hole prints the reamer and no band).  Four on the
# arbor bore (the 5/16 drill's .3125, named in its callout) and on the cross
# hole, whose +.0025/.0000 band needs them; three on the follower
# seat's +.003/.000 (tool audit Q8).  Three
# (.XXX, +/-.005) where a stack or web reads the row, each naming its function
# at the dimension: PinSeatCy (the follower stud's height above the pivot sets
# how far the drum swings for a given cam lift) and the seat's station (owner
# ruling (a), PIN_SEAT_WEB_WORST).  Two (.XX) on the rest: the bar thickness
# (the rig feeler-sets its span and reads the printed limits), the bore centre
# distance (no check reads its band; at the engaged pose a .010 error moves
# the mesh centre a quarter of that), the unmated end radii and the seat
# depth, which the end mill's flat floor bottoms out.
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "StrapProfile": {
        "PivotBoreDia": 3,
        "ArborBoreDia": 4,
        "ArborBoreCz": 2,
        "BottomCapRadius": END_RADIUS_PLACES,
        "TopCapRadius": END_RADIUS_PLACES,
    },
    "Strap": {"Depth": THICKNESS_PLACES},
    "PinSeatProfile": {"PinSeatDia": 3, "PinSeatCy": 3, "PinSeatCz": 3},
    "PinSeat": {"PinSeatDepth": 2},
    "CrossHoleProfile": {"CrossHoleDia": 4},
}

_PRECISION_NAMES = [
    (feature, name) for feature, names in DRAWING_PRECISION.items() for name in names
]
if any(
    name not in DRAWING_DIMENSIONS.get(feature, frozenset())
    for feature, name in _PRECISION_NAMES
):
    raise AssertionError("DRAWING_PRECISION names a dimension the part never marks")
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: DRAWING_PRECISION[feature][name] for feature, name in _PRECISION_NAMES
}
if len(DRAWING_PRECISION_BY_NAME) != len(_PRECISION_NAMES):
    raise AssertionError("DRAWING_PRECISION repeats a dimension name across features")
if set(DRAWING_PRECISION_BY_NAME) != set().union(*DRAWING_DIMENSIONS.values()):
    raise AssertionError("every marked dimension must state its decimal places")

# The (1.7) overall is a REFERENCE the sheet derives from the outline (C2C
# plus both end radii), not a model dimension, so no part-side map can hand
# its decimal places over: the spec owns the digit and the sheet passes it to
# ``SetPrecision3`` instead of writing a literal (drawing-simplicity-policy.md `How the repository implements the guidelines`).  One
# place: the printed 1.10 + 2 x .30 sums to 1.70, which (1.69) would contradict.
DRAWING_REFERENCE_PRECISION = 1


# Neither bore carries a roughness symbol (rule 6): the pivot bore is pinned to
# MHA-DT-19 (option E-a), so nothing runs in it (r1 machinist review, #1007),
# and the arbor bore is 5/16 DRILL THRU with MHA-DT-22 turned to fit (owner
# ruling 2026-11-24, fit audit question 12) -- a twist drill does not hold
# Ra 63.
SURFACE_FINISHES: tuple[SurfaceFinishControl, ...] = ()

# Worst-case web between the Ø.157 +.003/.000 follower seat and the Ø.251 REAM
# THRU pivot bore at the printed .276 +/-.005 spacing (RV-04: .271 - .080 -
# .12575 - 0.05 mm drill allowance = .0633 in, floored to .063; above the .060
# floor and below the .080 target). Stated as a plain fact in note 1 (rule 20).
_SEAT_HEIGHT_LOWER = printed_deviations(
    abs(PIN_DROP), DRAWING_PRECISION["PinSeatProfile"]["PinSeatCy"], unit=UNIT
)[0]
PIN_SEAT_PIVOT_WEB_WORST = (
    abs(PIN_DROP)
    + _SEAT_HEIGHT_LOWER
    - _PIN_SEAT_MAX / 2.0
    - (PIVOT_BORE + PIVOT_BORE_BAND[0]) / 2.0
    - 0.05
)
PIN_SEAT_PIVOT_WEB_MIN_IN = (
    math.floor(PIN_SEAT_PIVOT_WEB_WORST / 25.4 * 1000.0) / 1000.0
)
_PIVOT_BORE_TEXT = (
    f"Ø{PIVOT_BORE / 25.4:.{DRAWING_PRECISION['StrapProfile']['PivotBoreDia']}f}".replace(
        "Ø0.", "Ø."
    )
)

# Two flagged notes (rule 7): (1) the follower seat's bonded fit, its mate,
# the compound's grade, its clearance as REF (#3693), and its rule-20 web
# shortfall to the pivot bore (RV-04); (2) the matched-pair fit route for both
# straps carrying common shafts MHA-DT-19 and MHA-DT-22 (#2376, Form 2 fit
# route: clamped pair or one setup -- matches CNC cutting both straps from one
# blank in dt_pinion_bracket/plan.toml).
# Everything else this strap needs is a dimension, a hole callout or a
# title-block field.
PAIR_NOTE = 2
DRAWING_NOTES = "\n".join(
    (
        f"{SEAT_NOTE}. FOLLOWER SEAT: BONDED FIT ON MHA-DT-25, {_cam_pin.RETAINING_COMPOUND}",
        f"   (CLEARANCE {_BOND_CLEARANCE_TEXT}); WALL {PIN_SEAT_PIVOT_WEB_MIN_IN:.3f} MIN TO {_PIVOT_BORE_TEXT} BORE.".replace(
            "WALL 0.", "WALL ."
        ),
        f"{PAIR_NOTE}. MATCHED PAIR, 2X MHA-DT-14: MAKE BOTH BORES TOGETHER",
        "   PER THEIR CALLOUTS; KEEP AS A PAIR.",
    )
)

# Brackets carry no datums and no feature-control frames (drawing-guidelines.md rule 5 (avoid excessive GD&T)): the
# end-arc profile frames this sheet used to print were form control on a
# clearance outline, which no +/- on a dimension was failing to express.
GEOMETRIC_TOLERANCES_MM: dict[str, str] = {}
