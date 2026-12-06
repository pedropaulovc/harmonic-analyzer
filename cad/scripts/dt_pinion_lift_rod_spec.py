r"""Pure-data dimensional contract shared by the pinion lift rod and drawing."""

from __future__ import annotations

import math

import _config
import pinion_rig_layout as _rig
from _fit_shaft_h import SHAFT_H
from _gtol_cylinder import CylinderFace
from _package_units import drawing_unit
from _printed_tolerance import printed_band_mm
from _surface_finish import MACHINED_UM, SurfaceFinishControl
from dt_pinion_cam_geometry import CAM_LEN as _CAM_LEN
from dt_pinion_cam_geometry import SET_SCREW_Z as _CAM_SET_SCREW_Z
from pinion_rig_layout import LIFT_ROD_LEN

UNIT = drawing_unit("parts/dt-pinion-lift-rod", _config.parts("dt-pinion-lift-rod"))
ROD_DIA = 6.35
# Back end sits flush with the back block; front end carries the lever hub past
# the front block. Sized by pinion_rig_layout.LIFT_ROD_LEN so the lever throw
# plane clears the torque shaft front end with the back collar on leaf F (user
# ruling P1-1; see pinion_rig_layout.lift_rod_seat_stack).
ROD_LEN = LIFT_ROD_LEN
# Crown sphere radius snapped to .19 in (#290); sagitta follows on 1/4 in rod.
CAP_R = 4.826  # .19
CAP_SAG = CAP_R - math.sqrt(CAP_R**2 - ROD_DIA**2 / 4.0)
# Analysis-only band of as-supplied 1/4 ground rod (stock-to-order.toml
# 1018-ground-round-1-4, within +.0000/-.0008; printed REF). Used by the cam
# bore's rod clearance (an F drill: owner question timed out 2026-12-06;
# default A (rule-clean); supersedes F19/U27 for this bore; owner may reverse;
# #2144), lever hub bore clearance, and flat-depth checks.
ROD_DIA_BAND = SHAFT_H

LEVER_NUMBER = "MHA-DT-16"
PIVOT_BLOCK_NUMBER = "MHA-DT-18"
CAM_NUMBER = "MHA-DT-23"

# Set-screw flats (rule 23 retention, owner ruling 2026-11-07, PR #2248, owner
# question 2 option A): each MHA-DT-23 cam locks onto a flat with a staked
# #2-56 flat-point set screw so it cannot walk under reversing drive torque.
# Derived from pinion_rig_layout (owner_q2_rule23_sketch.py panel 2).
# Flat depth .012 matches the MHA-CH-04 fulcrum shaft precedent.
FLAT_DEPTH = 0.3048  # .012
FLAT_HEIGHT = ROD_DIA / 2.0 - FLAT_DEPTH  # the flat above the rod axis
ACROSS_FLAT = ROD_DIA - FLAT_DEPTH  # 6.0452 (.238): the printed size
FLAT_LENGTH_PLACES = 2
# R8 review #2: the stations print to two places.  The edges are picked so
# the .XX bands still hold the screw point on its flat (below).
FLAT_STATION_PLACES = 2
ACROSS_FLAT_PLACES = 3
_IN = 25.4

# The cam's printed grades and its screw, restated: dt_pinion_cam_spec reads
# this module (the rod diameter), so this module cannot import it back.  The
# drawing script, which may import both, proves every value at import time.
# One pitch off the major each side is the screw's 45 deg point (the
# ch_pivot_bracket_spec.SET_SCREW_POINT_DIA convention): the face that seats.
CAM_UNIT = drawing_unit("parts/dt-pinion-cam", _config.parts("dt-pinion-cam"))
CAM_LENGTH_PLACES = 2
CAM_SET_SCREW_Z_PLACES = 2
CAM_SET_SCREW_MAJOR_MAX = 0.086 * _IN
CAM_SET_SCREW_PITCH = _IN / 56.0
SET_SCREW_POINT_DIA = CAM_SET_SCREW_MAJOR_MAX - 2.0 * CAM_SET_SCREW_PITCH

# Each cam's screw station, from the rod's back rim (the crown rim, ROD_LEN
# from the flat front end), which the rig sets flush with the back block's
# outer face: the front cam's front face stands its leaf (pinion_rig_fitup
# FRONT_COLLAR_LEAF, the front block feeler) off the front block's inner
# face, the back cam's back face leaf F off the back block's.
_RIM_Z = _rig.BACK_BLOCK_OUTER_Z
if abs(_rig.LIFT_ROD_Z0 + ROD_LEN - _RIM_Z) > 1e-9:
    raise AssertionError("the lift rod's back rim is not flush with the back block")
_CAM_FRONT_FACE_Z = {
    "front": _rig.FRONT_BLOCK_Z0 + _rig.BLOCK_DEPTH + _rig.FRONT_BLOCK_FEELER,
    "back": _rig.BACK_BLOCK_Z0 - _rig.BACK_COLLAR_LEAF_F - _CAM_LEN,
}
SCREW_FROM_RIM = {
    key: _RIM_Z - (face + _CAM_SET_SCREW_Z) for key, face in _CAM_FRONT_FACE_Z.items()
}
# Where each screw can land about that station: every band and set error in
# the chain from the rim-flush rod to the cam's tap (the sketch's terms).
_BLOCK_XX = printed_band_mm(_rig.BLOCK_DEPTH_PLACES, unit=_rig.BLOCK_UNIT)
_STRAP_XX = printed_band_mm(_rig.STRAP_T_PLACES, unit=_rig.STRAP_UNIT)
_CAM_LEN_XX = printed_band_mm(CAM_LENGTH_PLACES, unit=CAM_UNIT)
_CAM_STATION_XX = printed_band_mm(CAM_SET_SCREW_Z_PLACES, unit=CAM_UNIT)


def _range_deviation(gap: tuple[float, float], nominal: float) -> float:
    """A setting's larger deviation from the model's leaf over the owner's
    range (fit audit part 2 C7, pinion_rig_layout)."""
    return max(gap[1] - nominal, nominal - gap[0])


_FRONT_CAM_DEVIATION = _range_deviation(_rig.FRONT_CAM_GAP, _rig.FRONT_BLOCK_FEELER)
_BACK_CAM_DEVIATION = _range_deviation(_rig.BACK_COLLAR_GAP, _rig.BACK_COLLAR_LEAF_F)
SCREW_STATION_TERMS: dict[str, dict[str, float]] = {
    "front": {
        "back MHA-DT-18 depth": _BLOCK_XX,
        "2X MHA-DT-14 thickness": 2.0 * _STRAP_XX,
        "MHA-DT-01 drum length": _rig.DRUM_LEN_BAND,
        "drum end gap, its range": _range_deviation(
            _rig.DRUM_END_GAP, _rig.DRUM_END_SHIM
        ),
        "front block gap, its range": _range_deviation(
            _rig.FRONT_BLOCK_GAP, _rig.FRONT_BLOCK_FEELER
        ),
        "front cam leaf, its range": _FRONT_CAM_DEVIATION,
        "MHA-DT-23 tap station": _CAM_STATION_XX,
        "rod rim flush set": _rig.FLUSH_SET_ERROR,
    },
    "back": {
        "back MHA-DT-18 depth": _BLOCK_XX,
        "back cam leaf F, its range": _BACK_CAM_DEVIATION,
        "MHA-DT-23 length": _CAM_LEN_XX,
        "MHA-DT-23 tap station": _CAM_STATION_XX,
        "rod rim flush set": _rig.FLUSH_SET_ERROR,
    },
}
SCREW_HALF_RANGE = {key: sum(terms.values()) for key, terms in SCREW_STATION_TERMS.items()}
# Owner ruling C7 (fit audit part 2, 2026-11-24: "Yes: ranges, longer flats,
# no leaf miking."): both flats are .30 long.  The least length that covers
# a flat's whole range plus the screw's major, up to the .XX grid, stays as
# the guard: .30 must hold it.  Each flat's rim-side edge, the printed
# station, is the .XX grid point closest to centring the flat on the nominal
# tap station, among those that keep the screw's point on the flat at both
# bands' worst case (R8 review #2: rounding to nearest once let the back
# point run off).  Centres follow from the edge and the length.
_LENGTH_GRID = _IN / 10**FLAT_LENGTH_PLACES
_STATION_GRID = _IN / 10**FLAT_STATION_PLACES
FLAT_LEN_RULED = 0.30 * _IN
FLAT_LEN_NEEDED = {
    key: round(
        math.ceil((2.0 * half + CAM_SET_SCREW_MAJOR_MAX) / _LENGTH_GRID - 1e-9)
        * _LENGTH_GRID,
        9,
    )
    for key, half in SCREW_HALF_RANGE.items()
}
if max(FLAT_LEN_NEEDED.values()) > FLAT_LEN_RULED + 1e-9:
    raise AssertionError(
        f"a set-screw range outgrows the ruled .30 flat: {FLAT_LEN_NEEDED}"
    )
FLAT_LEN = dict.fromkeys(SCREW_HALF_RANGE, FLAT_LEN_RULED)
# Worst case of the printed bands (inch title block) and the rig's set
# errors together: the screw's point lies wholly on its flat.
_LENGTH_BAND = printed_band_mm(FLAT_LENGTH_PLACES, unit=UNIT)
_STATION_BAND = printed_band_mm(FLAT_STATION_PLACES, unit=UNIT)
_ACROSS_FLAT_BAND = printed_band_mm(ACROSS_FLAT_PLACES, unit=UNIT)
_POINT_R = SET_SCREW_POINT_DIA / 2.0


def _flat_edge_from_rim(key: str) -> float:
    """The printed rim-side edge of ``key``'s flat (see FLAT_LEN above)."""
    screw, half, length = SCREW_FROM_RIM[key], SCREW_HALF_RANGE[key], FLAT_LEN[key]
    lowest = screw + half + _POINT_R + _STATION_BAND + _LENGTH_BAND - length
    highest = screw - half - _POINT_R - _STATION_BAND
    first = math.ceil(lowest / _STATION_GRID - 1e-9)
    last = math.floor(highest / _STATION_GRID + 1e-9)
    if last < first:
        raise AssertionError(f"no .XX station holds the {key} screw point on its flat")
    centred = screw - length / 2.0
    best = min(range(first, last + 1), key=lambda n: abs(n * _STATION_GRID - centred))
    return round(best * _STATION_GRID, 9)


FLAT_EDGE_FROM_RIM = {key: _flat_edge_from_rim(key) for key in FLAT_LEN}
FLAT_FROM_RIM = {key: FLAT_EDGE_FROM_RIM[key] + FLAT_LEN[key] / 2.0 for key in FLAT_LEN}
FRONT_FLAT_LEN = FLAT_LEN["front"]  # 7.62 (.30)
BACK_FLAT_LEN = FLAT_LEN["back"]  # 7.62 (.30)
FRONT_FLAT_EDGE_FROM_RIM = FLAT_EDGE_FROM_RIM["front"]  # 176.022 (6.93), printed
BACK_FLAT_EDGE_FROM_RIM = FLAT_EDGE_FROM_RIM["back"]  # 13.208 (.52), printed
FRONT_FLAT_FROM_RIM = FLAT_FROM_RIM["front"]  # 179.832 (7.080), centre
BACK_FLAT_FROM_RIM = FLAT_FROM_RIM["back"]  # 17.018 (.670), centre

SCREW_POINT_ON_FLAT_MARGIN_MM = min(
    min(
        SCREW_FROM_RIM[key] - SCREW_HALF_RANGE[key] - _POINT_R
        - (FLAT_EDGE_FROM_RIM[key] + _STATION_BAND),
        FLAT_EDGE_FROM_RIM[key] - _STATION_BAND + FLAT_LEN[key] - _LENGTH_BAND
        - (SCREW_FROM_RIM[key] + SCREW_HALF_RANGE[key] + _POINT_R),
    )
    for key in FLAT_LEN
)
if SCREW_POINT_ON_FLAT_MARGIN_MM <= 0.0:
    raise AssertionError(
        f"a cam's set-screw point can run off its flat ({SCREW_POINT_ON_FLAT_MARGIN_MM:.3f})"
    )
# The shallowest flat (least rod, largest AcrossFlat) still seats the point.
_ROD_R_MIN = (ROD_DIA + ROD_DIA_BAND[1]) / 2.0
_FLAT_DEPTH_MIN = 2.0 * _ROD_R_MIN - (ACROSS_FLAT + _ACROSS_FLAT_BAND)
FLAT_CHORD_MIN = 2.0 * math.sqrt(2.0 * _ROD_R_MIN * _FLAT_DEPTH_MIN - _FLAT_DEPTH_MIN**2)
if FLAT_CHORD_MIN <= SET_SCREW_POINT_DIA:
    raise AssertionError(
        f"shallowest flat is {FLAT_CHORD_MIN:.3f} wide, under the screw's "
        f"{SET_SCREW_POINT_DIA:.3f} point"
    )
if not 0.0 < BACK_FLAT_EDGE_FROM_RIM - _STATION_BAND:
    raise AssertionError("the back set-screw flat runs onto the crown")
# For the record, not gated (the owner sketch's option A accepts both): at
# the worst case, how far each flat stays inside its cam's hub (negative: its
# end shows past the hub face) and clear of the nearer MHA-DT-18 bore face
# (negative: it runs under that bore's mouth).  The hub faces move with the
# blocks' chain plus the cam's leaf and length; the screw sits SET_SCREW_Z
# behind the cam's front face.
_BLOCK_FACE_SHIFT = {
    "front": sum(
        value
        for name, value in SCREW_STATION_TERMS["front"].items()
        if "leaf" not in name and "station" not in name
    ),
    "back": _BLOCK_XX + _rig.FLUSH_SET_ERROR,
}
_HUB_FACE_SHIFT = {  # (front face, back face)
    "front": (
        _BLOCK_FACE_SHIFT["front"] + _FRONT_CAM_DEVIATION,
        _BLOCK_FACE_SHIFT["front"] + _FRONT_CAM_DEVIATION + _CAM_LEN_XX,
    ),
    "back": (
        _BLOCK_FACE_SHIFT["back"] + _BACK_CAM_DEVIATION + _CAM_LEN_XX,
        _BLOCK_FACE_SHIFT["back"] + _BACK_CAM_DEVIATION,
    ),
}
FLAT_HUB_COVER_MM = {
    key: min(
        SCREW_FROM_RIM[key] + _CAM_SET_SCREW_Z - _HUB_FACE_SHIFT[key][0]
        - (FLAT_EDGE_FROM_RIM[key] + _STATION_BAND + FLAT_LEN[key] + _LENGTH_BAND),
        FLAT_EDGE_FROM_RIM[key] - _STATION_BAND
        - (SCREW_FROM_RIM[key] - (_CAM_LEN - _CAM_SET_SCREW_Z) + _HUB_FACE_SHIFT[key][1]),
    )
    for key in FLAT_LEN
}
FLAT_TO_BLOCK_MM = {
    "front": _RIM_Z - (_rig.FRONT_BLOCK_Z0 + _rig.BLOCK_DEPTH) - _BLOCK_FACE_SHIFT["front"]
    - (FRONT_FLAT_EDGE_FROM_RIM + _STATION_BAND + FRONT_FLAT_LEN + _LENGTH_BAND),
    "back": BACK_FLAT_EDGE_FROM_RIM - _STATION_BAND
    - (_RIM_Z - _rig.BACK_BLOCK_Z0) - _BLOCK_FACE_SHIFT["back"],
}

# Clocking: cams are set and staked on the flats (MHA-DT-00 cam-collars-set)
# before match-drilling the MHA-DT-30 lever pin hole (lever-pin-set), so no
# clocking prints on this sheet. Model keeps the assembly orientation
# (LIFT_ROD_ROWS = rot_z_rows(LEVER_TILT_DEG), PINION_CAM_ROWS = identity, tap
# at cam-local -Y) so screws seat square on the flats in MHA-DT-00. Tests pin
# ROD_PHASE_DEG and axes to the assembly and cam recipes.
ROD_PHASE_DEG = 10.0  # build_dt_drive_train_assembly.LEVER_TILT_DEG
CAM_SET_SCREW_AXIS_LOCAL = (0.0, -1.0, 0.0)
_PHASE = math.radians(ROD_PHASE_DEG)
_ROD_ROWS = (
    (math.cos(_PHASE), math.sin(_PHASE), 0.0),
    (-math.sin(_PHASE), math.cos(_PHASE), 0.0),
    (0.0, 0.0, 1.0),
)
FLAT_NORMAL_LOCAL = tuple(
    round(sum(r * w for r, w in zip(row, CAM_SET_SCREW_AXIS_LOCAL, strict=True)), 12)
    for row in _ROD_ROWS
)  # (-sin 10, -cos 10, 0)
# Signed about the rod's +Z from local +X, the modelled pin hole's axis.
FLAT_NORMAL_FROM_PIN_AXIS_DEG = math.degrees(
    math.atan2(FLAT_NORMAL_LOCAL[1], FLAT_NORMAL_LOCAL[0])
)  # -100.0
# The flats' sketch plane holds the rod axis and the normal; the named view
# looks square at it, flats up, crown end left as on the side view.
FLAT_PLANE = "FlatPlane"
FLATS_VIEW = "SET SCREW FLATS"

# Running surface in the pivot blocks' west bores (rule 6).
SURFACE_FINISHES = (
    SurfaceFinishControl(
        "bearing", MACHINED_UM, CylinderFace(ROD_DIA), display_unit=UNIT
    ),
)

# One revolved half-profile owns RodDia, RodBody, CapR, and RodOverall on the
# side view (rule 11).
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "RodProfile": {"RodDia", "RodBody", "CapR", "RodOverall"},
    # U36: MHA-DT-30 pin hole located from the flat front end (origin, rule 10).
    "PinHoleProfile": {"PinHoleDia", "PinHoleZ"},
    # FlatProfile (FLAT_PLANE) carries both flat lengths, rim-side edges from
    # the crown rim (flushed to the back block in rig fit-up), and AcrossFlat.
    "FlatProfile": {
        "FrontFlatLen",
        "BackFlatLen",
        "FrontFlatFromRim",
        "BackFlatFromRim",
        "AcrossFlat",
    },
}
# RodOverall prints as reference; RodBody controls the rig stack (machinist
# review r1, rule 10).
DRAWING_REFERENCE_DIMENSIONS = frozenset({"RodOverall"})

# Model-owned decimal places (drawing-simplicity-policy.md):
# - 4 places: RodDia (REF stock .2500).
# - 3 places: PinHoleDia (.064 drilled, DRILLED HOLES +.004/0), AcrossFlat (.XX
#   could reach full OD and leave no flat).
# - 2 places: RodBody, CapR, RodOverall (REF), PinHoleZ, flat lengths and
#   stations (R8 review #2; SCREW_POINT_ON_FLAT_MARGIN_MM checked at .XX).
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "RodProfile": {"RodDia": 4, "RodBody": 2, "CapR": 2, "RodOverall": 2},
    "PinHoleProfile": {"PinHoleDia": 3, "PinHoleZ": 2},
    "FlatProfile": {
        "FrontFlatLen": FLAT_LENGTH_PLACES,
        "BackFlatLen": FLAT_LENGTH_PLACES,
        "FrontFlatFromRim": FLAT_STATION_PLACES,
        "BackFlatFromRim": FLAT_STATION_PLACES,
        "AcrossFlat": ACROSS_FLAT_PLACES,
    },
}
_PRECISION_NAMES = [
    (feature, name) for feature, names in DRAWING_PRECISION.items() for name in names
]
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: DRAWING_PRECISION[feature][name] for feature, name in _PRECISION_NAMES
}
if len(DRAWING_PRECISION_BY_NAME) != len(_PRECISION_NAMES):
    raise AssertionError("DRAWING_PRECISION repeats a dimension name across features")
if set(DRAWING_PRECISION_BY_NAME) != set().union(*DRAWING_DIMENSIONS.values()):
    raise AssertionError("every marked dimension must state its decimal places")

# Unturned 1/4 ground stock prints as "(Ø.2500)" reference (rule 4 form 4;
# Codjiflo #3550 r1); ROD_DIA_BAND stays as the analysis band for the cams'
# rod clearance. Callout names the 2X MHA-DT-23 cams; they, MHA-DT-18 (F26)
# and MHA-DT-16 (F23) are F-drilled clearance bores (the cams: owner question
# timed out 2026-12-06; default A (rule-clean); supersedes F19/U27 for this
# bore; owner may reverse; #2144).
STOCK_DIMENSIONS = frozenset({"RodDia"})
ROD_DIA_CALLOUT = "\n".join(
    (
        "1/4 GROUND ROD, AS SUPPLIED",
        f"SLIDES IN 2X {CAM_NUMBER}",
    )
)

# Rule 7: pin hole carries the match-drill callout only (drive/peen live in
# dt_pinion_lever_pin_spec.ASSEMBLY_STEP); no general notes (machinist review r1).
PIN_HOLE_CALLOUT = "\n".join(
    (
        "MATCH-DRILL THRU AT ASSEMBLY",
        f"IN {LEVER_NUMBER} HUB",
    )
)
# Rule 4/7 (round-6 review #2, R8 review #0): AcrossFlat governs both flats in
# VIEW B; wrapped to two short lines to stay clear of the border.
ACROSS_FLAT_CALLOUT = f"SET SCREW FLATS\nFOR 2X {CAM_NUMBER}"
ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW SCALE 1:2"
# The front end's 45 deg chamfer (owner audit 2026-11-29, inside-corner
# seats): that end bottoms on MHA-DT-16's bore floor, whose corner prints
# R.008 MAX; dt_pinion_lever_seat_spec checks the chamfer's least leg against
# it.  Only that least leg has a function, so the leg prints .XX: .02 X 45
# holds .010-.030, and .010 clears R.008 by .002 (a .015 at .XXX printed an
# upper limit nothing needs: machinist review of #3841, farm run
# 20261129T183935745Z, on MHA-DT-25's twin chamfer).  Modelled at its nominal
# leg and printed as a leader note on detail A.
FRONT_CHAMFER = 0.508  # .02
FRONT_CHAMFER_PLACES = 2
FRONT_CHAMFER_MIN = FRONT_CHAMFER - printed_band_mm(FRONT_CHAMFER_PLACES, unit=UNIT)
FRONT_CHAMFER_NOTE = f".{round(FRONT_CHAMFER / _IN * 100):02d} X 45\u00b0"
