"""Sheet-only dimension set for the pinion arbor (MHA-DT-22).

Every plain Ø5/16 span's size is on the view (fan-out dt-fab-3 round 3: a size
given only in note prose was not on the view).  The front bond land's flank
diameter is the spec's; the back bond land carries its own (#1038 r8 machinist
review: a 2X callout that reaches one land left the other to elimination).
The collar's span, by the head, carries its own too: the back stub that used
to share a 2X diameter with it went when the back end was cut to fit at the
back strap (#4713).  Only build_dt_pinion_arbor and draw_dt_pinion_arbor
import this module, so dt_pinion_arbor_spec (which the collar, pin, rig
fit-up and other sheets read) stays as it is.  The sheet's maps are the
spec's plus these entries.
"""

from __future__ import annotations

import dt_pinion_arbor_spec as spec

# Each diameter is measured at a short construction witness run along its
# flank, from its station toward the back end (mm from the head rear face).
BOND_ZONE_WITNESS_LEN = 4.0
SPAN_WITNESS_LEN = 4.0
# The collar span's witness starts 2 mm head side of the collar pin hole's
# centre, so its block, hung below the shaft toward the head, sits between
# the pin hole and the neck-end witness (draw_dt_pinion_arbor).
COLLAR_SPAN_DIA_FROM_HEAD_REAR = 36.1
COLLAR_SPAN_DIA_Z = spec.HEAD_REAR_Z + COLLAR_SPAN_DIA_FROM_HEAD_REAR
if not (
    spec.NECK_LEN
    < COLLAR_SPAN_DIA_FROM_HEAD_REAR
    < COLLAR_SPAN_DIA_FROM_HEAD_REAR + SPAN_WITNESS_LEN
    < spec.FRONT_JOURNAL_FROM_HEAD_REAR
):
    raise AssertionError("the collar span's witness must lie on that span")
# #4713: the back end is supplied long, cut to fit and domed at assembly, as
# MHA-DT-13's ends (dt_cylinder_gear_shaft_notes).  Note 4 carries the supply
# length and where the dome root goes; the dome root's (8.82) REF and the
# SR.27 link it (machinist review r1 of #4713, [dwg.spec.notes]: a location
# carries no fit-up words).
SUPPLY_NOTE_NUMBER = 4
SUPPLY_NOTE_LINK = f"SEE NOTE {SUPPLY_NOTE_NUMBER}"
SUPPLY_NOTE = (
    f"{SUPPLY_NOTE_NUMBER}. SUPPLY {spec.SUPPLY_LEN / 25.4:.2f} MIN LONG; "
    "CUT TO FIT AND DOME AT ASSEMBLY,\n"
    f"   DOME ROOT AT BACK {spec.STRAP_NUMBER} OUTER FACE."
)
# The size is a REFERENCE, "(Ø.3125)": the span is made to fit the MHA-DT-33
# collar's drilled bore, note 2 the acceptance (machinist review r1, farm run
# 20261124T110807008Z; drawing-guidelines rule 4, form 2).
COLLAR_SPAN_DIA_PREFIX = "(<MOD-DIAM>"
COLLAR_SPAN_DIA_SUFFIX = ")"
# The back bond land's witness starts 2.28 past the relief's back shoulder,
# where its block, hung left of its line under the shaft, sits between the
# 6.80 and 8.25 station witnesses (draw_dt_pinion_arbor).
BACK_BOND_DIA_FROM_HEAD_REAR = 175.0
BACK_BOND_DIA_Z = spec.HEAD_REAR_Z + BACK_BOND_DIA_FROM_HEAD_REAR
if not (
    spec.BOND_RELIEF_BACK_FROM_HEAD_REAR
    < BACK_BOND_DIA_FROM_HEAD_REAR
    < BACK_BOND_DIA_FROM_HEAD_REAR + BOND_ZONE_WITNESS_LEN
    < spec.BACK_JOURNAL_FROM_HEAD_REAR
):
    raise AssertionError("the back bond land's witness must lie on that land")
# One size for both journal lands, on the back land (#1038 sheet decision,
# not a ruling: under the shaft the front land's block had no open space
# between its 2.61 and 1.82 station witnesses).  Note 1 names them.  The
# size is a REFERENCE, "2X (Ø.3125)": the journals are made to fit the
# MHA-DT-14 bores (owner ruling 2026-11-24, fit audit question 12).
JOURNAL_DIA_PREFIX = "2X (<MOD-DIAM>"
JOURNAL_DIA_SUFFIX = ")"
# Each bond land's size is a REFERENCE too, "(Ø.3125)": the lands are turned
# last to the 5/16 drilled MHA-DT-01 bore (owner ruling 2026-11-24, fit audit
# question 13; made to fit: drawing-guidelines rule 4, form 2); note 3
# prints the acceptance.
BOND_LAND_DIA_PREFIX = "(<MOD-DIAM>"
BOND_LAND_DIA_SUFFIX = ")"
_NEW_SPANS = (
    (
        "BackBondReference",
        "BackBondDia",
        BACK_BOND_DIA_FROM_HEAD_REAR,
        BOND_ZONE_WITNESS_LEN,
    ),
    (
        "CollarSpanReference",
        "CollarSpanDia",
        COLLAR_SPAN_DIA_FROM_HEAD_REAR,
        SPAN_WITNESS_LEN,
    ),
)
SPAN_REFERENCES = (
    (
        "BondZoneReference",
        "BondZoneDia",
        spec.BOND_ZONE_DIA_FROM_HEAD_REAR,
        BOND_ZONE_WITNESS_LEN,
    ),
    *_NEW_SPANS,
)
# Four places, as the bond lands' (.3125).
_SPAN_PLACES = spec.DRAWING_PRECISION["BondZoneReference"]["BondZoneDia"]

DRAWING_DIMENSIONS: dict[str, set[str]] = {
    **spec.DRAWING_DIMENSIONS,
    **{feature: {name} for feature, name, _station, _length in _NEW_SPANS},
}
REFERENCE_SKETCHES = (
    *spec.REFERENCE_SKETCHES,
    *(feature for feature, _name, _station, _length in _NEW_SPANS),
)
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    **spec.DRAWING_PRECISION,
    **{feature: {name: _SPAN_PLACES} for feature, name, _station, _length in _NEW_SPANS},
}
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places
    for dimensions in DRAWING_PRECISION.values()
    for name, places in dimensions.items()
}
if any(feature in spec.DRAWING_DIMENSIONS for feature, *_ in _NEW_SPANS):
    raise AssertionError("dt_pinion_arbor_spec now owns a span reference this module adds")
if set(DRAWING_PRECISION_BY_NAME) != set().union(*DRAWING_DIMENSIONS.values()):
    raise AssertionError("every marked integral-arbor dimension needs authored places")
