"""Dimension text the MHA-PD-23 part authors on its marked dimensions.

The part builder writes every lane below on its source dimension; the
drawing imports them verbatim and only reads them back.  Setting dimension
text from the drawing writes through to the imported source dimension, and
the drawing's native save then saves the dirtied part outside its own recipe
(``cad/docs/pipeline/evidence/vm2-datum-placement/source-hash-cause.md``,
fleet issue #1942).  Kept out of ``pd_transgear_pin_spec``, which the cluster
fit, the bushings and the paper-drive assembly import.
"""

from __future__ import annotations

from pd_rack_pinion_spec import inch_ceil_mm, inch_floor_mm, inch_text
from pd_transgear_pin_spec import (
    ARM_NUMBER,
    BOND_CLEARANCE_PRINTED,
    RETAINING_COMPOUND,
    RUNNING_CLEARANCE,
    RUNNING_MATES,
    SEAT_FILLET_SUFFIX,
    TAIL_THREAD,
    TAIL_THREAD_CLASS,
    TAIL_THREAD_RUNOUT,
    TAIL_THREAD_RUNOUT_PLACES,
)

# The sheet's notes, the part's Manufacturing Notes property.  The bond into
# the arm is the MHA-PD-00 assembly's pin step; the part sheet gives the fit
# (rule 23).  Numbered note 1, linked from the shank's reference Ø by SEE
# NOTE 1, gives the shank's two fits (the bond: owner ruling 2026-11-24, fit
# audit question 4; rule 4, made to fit): it is turned last to its two mates'
# reamed bores (the sleeve's and the rear bushing's) and accepted by feel;
# and it is bonded in the arm, accepted by sliding in by hand.  This sheet
# is the one acceptance of all three pairs, the pin being made last: the
# two running bores and the
# arm's bore print their REAM, that this pin is turned to them and what the
# REAM protects, and no acceptance of their own.  The note gives no reason:
# a reference size made to its mates carries no band to answer for, and
# machinist review r1 of the fit batch read "KEEPS DISC OFF MHA-PD-22"
# here as design rationale (rule 7); the bores' callouts answer rule 4's
# necessity test for their REAMs.  The bond's diametral clearance prints
# here and nowhere else (rule 23; fit batch review r2: the arm's sheet
# carried it, so the member made last printed no range): the least the
# reamer and the shank model to the most the arm traveler's .127 set pin
# accepts (pd_transgear_pin_spec.BOND_CLEARANCE_PRINTED), inside the
# compound's gap.  Kept here, not in the widely imported spec, so the
# wording re-keys only this part.
SHANK_FIT_NOTE = 1
SHANK_ACCEPTANCE = "EACH TURNS FREE, NO SHAKE"
BOND_ACCEPTANCE = "SLIDES IN BY HAND"
BOND_CLEARANCE_TEXT = (
    f"{inch_text(inch_floor_mm(min(BOND_CLEARANCE_PRINTED), 4), 4)}-"
    f"{inch_text(inch_ceil_mm(max(BOND_CLEARANCE_PRINTED), 4), 4)}"
)
# Each mate by part name beside its number (rule 4: a made-to-fit mate is
# named by name and full number; machinist review of farm run
# 20261130T215040293Z: note 1 gave the numbers only).  The names are the
# paper-drive BOM's (draw_pd_paper_drive_assembly.BOM_DESCRIPTIONS, up to
# any comma), which the offline test holds these to: importing that script
# would put its whole import closure in this drawing's key
# (dodo.module_deps_of).  The numbers are the spec's, which the same test
# holds to the registry.
MATE_NAMES = {
    "pd-transgear-feed-pinion": "FEED SLEEVE",
    "pd-transgear-rear-bushing": "TRANSGEAR REAR BUSHING",
    "pd-transgear-arm": "TRANSGEAR ARM",
}
# RUNNING_MATES' order, front to rear on the shank.
RUNNING_MATE_STEMS = ("pd-transgear-feed-pinion", "pd-transgear-rear-bushing")
ARM_STEM = "pd-transgear-arm"
_SLEEVE, _BUSHING = (
    f"{MATE_NAMES[stem]} {number}"
    for stem, number in zip(RUNNING_MATE_STEMS, RUNNING_MATES, strict=True)
)
# With the names each sentence wraps once more, every row within the 70
# characters the notes field holds; the note keeps its four rows.
DRAWING_NOTES = "\n".join((
    f"{SHANK_FIT_NOTE}. SHANK: TURN LAST TO BORES OF {_SLEEVE},",
    f"    {_BUSHING}: {SHANK_ACCEPTANCE}.",
    f"    BONDED IN {MATE_NAMES[ARM_STEM]} {ARM_NUMBER}, {RETAINING_COMPOUND},",
    f"    CLEARANCE {BOND_CLEARANCE_TEXT}: {BOND_ACCEPTANCE}.",
    "1/4 IN BAR STOCK OK.",
))

TEXT_PREFIX = 1  # swDimensionTextPrefix
TEXT_SUFFIX = 2  # swDimensionTextSuffix
CALLOUT_BELOW = 4  # swDimensionTextCalloutBelow

# The tail's reference Ø carries its thread (owner ruling 2026-11-30, #3902,
# design F): #4-40 UNC-2A, die-cut, its FULL thread stated to within the
# runout of the shoulder (pd_transgear_pin_spec.TAIL_THREAD_RUNOUT: the die's
# incomplete turns allowed there; machinist review, farm run 4: a thread
# "to the shoulder" cannot be made with a die).  The class 2A major governs
# the blank, so the Ø prints as a reference (the knob shaft's "THREAD TO
# RELIEF" precedent).
TAIL_CALLOUT = (
    f"{TAIL_THREAD} {TAIL_THREAD_CLASS} FULL THREAD\n"
    f"TO WITHIN {inch_text(TAIL_THREAD_RUNOUT, TAIL_THREAD_RUNOUT_PLACES)} OF SHOULDER"
)
# The shank's reference Ø links its fits in numbered note 1 (rule 7: a
# callout carries at most two lines of words; the fit route is the note's).
# Under the link, the running fit's clearance as a reference (owner ruling
# 2026-11-24, fit audit question 5): with the disc
# cluster .005 back the range is .0015 wide, so rule 4 lets a made-to-fit
# mate print it beside the acceptance by feel.  It is the modelled result
# the stacks read (pd_transgear_pin_spec.RUNNING_CLEARANCE: the one
# reamer's analysis band on the shank's), rounded outward; it prints on
# this sheet only, never on the two bores (limits are not printed on
# both members of a pair).  It is a reference, not an acceptance: the
# acceptance is note 1's, by feel.
RUNNING_CLEARANCE_PLACES = 4
RUNNING_CLEARANCE_TEXT = (
    "(RUNNING CLEARANCE "
    f"{inch_text(inch_floor_mm(min(RUNNING_CLEARANCE), RUNNING_CLEARANCE_PLACES), RUNNING_CLEARANCE_PLACES)}-"
    f"{inch_text(inch_ceil_mm(max(RUNNING_CLEARANCE), RUNNING_CLEARANCE_PLACES), RUNNING_CLEARANCE_PLACES)}"
    " REF)"
)
SHANK_CALLOUT = f"SEE NOTE {SHANK_FIT_NOTE}\n{RUNNING_CLEARANCE_TEXT}"
# The tail's shoulder station prints value only (rule 7: a location
# dimension carries no label): the chains it must suit, the nut's thread on
# full tail thread and the sleeve's bore clear of the tail
# (``transgear_cluster_fit.NUT_REAR_STATION_RANGE`` and
# ``NOSE_STATION_FORWARD_MAX``), are checked in pd_transgear_front_nut_spec.

# lane -> (feature, dimension) -> text.
CALLOUTS: dict[int, dict[tuple[str, str], str]] = {
    CALLOUT_BELOW: {
        ("PinProfile", "ShankDia"): SHANK_CALLOUT,
        ("PinProfile", "TailDia"): TAIL_CALLOUT,
    },
    # The root radius is a single limit, its own one-line "R.005 MAX" (a
    # local MAX under the title block's inside corner needs no reason): the
    # modelled size IS the max, and the part authors the MAX (SolidWorks'
    # native swTolMAX prints "max.").
    TEXT_SUFFIX: {("SeatFillet", "SeatRadius"): SEAT_FILLET_SUFFIX},
}

# The dome heights follow from each radius on its end's Ø: both print as
# REFERENCES, "(.03)" each (rule 10).  The shank's Ø is a reference
# too, "(Ø.125)": it is made to fit its mates' reamed bores (note 1), and
# the fit is the requirement.  The tail's Ø is the thread's blank, a
# reference, "(Ø.112)", under the thread the callout names.
REFERENCE_TEXT: dict[tuple[str, str], dict[int, str]] = {
    ("HeadDomeProfile", "HeadDomeSagDim"): {TEXT_PREFIX: "(", TEXT_SUFFIX: ")"},
    ("TipDomeProfile", "TipDomeSagDim"): {TEXT_PREFIX: "(", TEXT_SUFFIX: ")"},
    ("PinProfile", "ShankDia"): {TEXT_PREFIX: "(<MOD-DIAM>", TEXT_SUFFIX: ")"},
    ("PinProfile", "TailDia"): {TEXT_PREFIX: "(<MOD-DIAM>", TEXT_SUFFIX: ")"},
}


def authored_text() -> dict[str, dict[str, dict[int, str]]]:
    """feature -> dimension -> lane -> text: everything the part writes."""
    authored: dict[str, dict[str, dict[int, str]]] = {}
    for lane, rows in CALLOUTS.items():
        for (feature, name), text in rows.items():
            authored.setdefault(feature, {}).setdefault(name, {})[lane] = text
    for (feature, name), lanes in REFERENCE_TEXT.items():
        authored.setdefault(feature, {}).setdefault(name, {}).update(lanes)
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


def callouts_by_lane(lane: int) -> dict[str, str]:
    """One lane's rows keyed by dimension name (the drawing's identity)."""
    return {name: text for (_feature, name), text in CALLOUTS[lane].items()}
