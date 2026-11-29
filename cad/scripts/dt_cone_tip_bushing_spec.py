r"""Pure-data contract for MHA-DT-38, the cone tip bushing.

Owner decision C1 keyed, 2026-11-09 (PR #1992; ``cone_tip_cluster``): a
brass (C36000) ring on the pivot of T006 (MHA-DT-37) against T006's north
face.  Its north face bears on the end of the MHA-DT-39 end screw, which
sets the shaft's end play (``cone_stack_end_play.SHAFT_END_PLAY``).  Owner
ruling 2026-11-20 (#2469): a LOCTITE 638 bonded slip fit, not a press, the
bore reamed with the stems' .0615 reamer (owner direction 2026-11-28).
Every size is ``cone_tip_cluster``'s: Ø.228 x .160 at the title block's
.XXX, the bore .0615 +.0005/-.0000 on the Ø.0615 -.0003/-.0013 pivot.

The bore's callout names the fit, its compound and its mate
(drawing-guidelines.md rule 4).  The wall over the bore holds rule 17's
.080 target at the worst case (smallest OD, largest bore;
``cone_tip_cluster`` asserts it, restated here at this sheet's bands).

#290: the sheet prints decimal inch; every length is the exact millimetre
value of its inch nominal.

Local frame: one revolve about local +X.  The south face, bonded against
T006's north face, is the origin plane (x = 0, the Right Plane); the north
face, on the end screw, is at x = LENGTH (``NorthFace``).  ``Axis1`` is the
bore axis.

Both O.D. corners carry a .04 x 45 deg chamfer (#2697): the bushing stands
over G19's teeth on the inclined cone axis, so the corner toward T006 is the
tip's nearest point to the drum bank (``dt_cone_tip_air`` books the chamfer
at its smallest), as the original's rounded tip collar (ch12 p.3).  Both
ends, so the ring has no wrong way round on the pivot.

PURE DATA, no SolidWorks/COM imports.
"""

from __future__ import annotations

import math

import _config
import cone_tip_cluster as tip
from _inch_wall_limits import WALL_TARGET_MM
from _package_units import drawing_unit
from _printed_tolerance import printed_band_mm

PART_NAME = "dt-cone-tip-bushing"
UNIT = drawing_unit("parts/dt-cone-tip-bushing", _config.parts("dt-cone-tip-bushing"))
MM_PER_IN = tip.MM_PER_IN

OUTER_DIA = tip.BUSHING_OD_MM  # .228
LENGTH = tip.BUSHING_LENGTH_MM  # .160
SIZE_PLACES = tip.BUSHING_PLACES  # .XXX
BORE_DIA = tip.BUSHING_BORE_DIA_MM  # .0615 reamer
# The reamer's cut, the ANALYSIS band the wall and bond read; the sheet
# prints the reamer's size with no band (fit audit 2026-11-23, F10).
BORE_DIA_BAND = tip.BUSHING_BORE_BAND  # (upper, lower) +.0005/-.0000
BORE_PLACES = 4

# #2697: the 45 deg break on both O.D. corners, .XX.  Its smallest leg is
# what dt_cone_tip_air books; at its largest each face keeps a flat annulus
# round the bore for T006's leaves and the end screw's end, inside the bore
# edges' break at its largest.
END_CHAMFER = 1.016  # .04
END_CHAMFER_PLACES = 2
END_CHAMFER_MIN = END_CHAMFER - printed_band_mm(END_CHAMFER_PLACES, unit=UNIT)
END_CHAMFER_MAX = END_CHAMFER + printed_band_mm(END_CHAMFER_PLACES, unit=UNIT)
END_CHAMFER_CALLOUT = "X 45\u00b0\nBOTH ENDS"
# Both bore edges are broken .005-.008 (owner audit 2026-11-29, inside-corner
# seats): the south one seats over the pivot's root R.004 MAX
# (cone_tip_cluster.STEM_ROOT_SEAT_MARGIN_MM), and both, so the ring still
# has no wrong way round.  A hand break, printed as a leader note on the end
# view's bore circle; the model's bore edges stay sharp.
BORE_EDGE_BREAK_MIN, BORE_EDGE_BREAK_MAX = tip.STEM_BORE_EDGE_BREAK_MM
BORE_EDGE_BREAK_NOTE = (
    f"BREAK .{round(BORE_EDGE_BREAK_MIN / MM_PER_IN * 1000):03d}"
    f"-.{round(BORE_EDGE_BREAK_MAX / MM_PER_IN * 1000):03d}\nBOTH BORE EDGES"
)
FACE_FLAT_MIN = (
    (OUTER_DIA - printed_band_mm(SIZE_PLACES, unit=UNIT)) / 2.0
    - END_CHAMFER_MAX
    - (BORE_DIA + max(BORE_DIA_BAND)) / 2.0
    - BORE_EDGE_BREAK_MAX
)
if FACE_FLAT_MIN < 0.5 or 2.0 * END_CHAMFER_MAX >= LENGTH:
    raise AssertionError(
        f"MHA-DT-38 chamfers leave a {FACE_FLAT_MIN:.3f} flat round the bore"
    )

# The pivot the bushing is bonded on: T006's own part (MHA-DT-37).  Quoted
# only to name the mate (rule 4); the offline test checks it against the
# registry.
PIVOT_NUMBER = "MHA-DT-37"
END_SCREW_NUMBER = "MHA-DT-39"

# (min, max) diametral clearance of the reamed bore on the pivot, inside
# the compound's gap (cone_tip_cluster asserts it).
BOND_CLEARANCE = tip.BUSHING_BOND_CLEARANCE_MM

# Brass wall on radius at the worst case: the smallest OD at its .XXX band
# over the largest reamed bore.
OUTER_DIA_BAND = printed_band_mm(SIZE_PLACES, unit=UNIT)
WALL_WORST = (OUTER_DIA - OUTER_DIA_BAND - (BORE_DIA + max(BORE_DIA_BAND))) / 2.0
if WALL_WORST < WALL_TARGET_MM:
    raise AssertionError(
        f"MHA-DT-38 wall {WALL_WORST / MM_PER_IN:.4f} in under the .080 target"
    )
# Rule 3: the OD keeps its third place because at .XX the same wall falls
# under the target; the OD states the wall it holds, once.
_WALL_AT_XX = (
    OUTER_DIA - printed_band_mm(2, unit=UNIT) - (BORE_DIA + max(BORE_DIA_BAND))
) / 2.0
if _WALL_AT_XX >= WALL_TARGET_MM:
    raise AssertionError("MHA-DT-38 OD holds the wall at .XX: print it at .XX")


def inch_text(value_mm: float, places: int) -> str:
    """An mm length as ASME decimal-inch text (no leading zero)."""
    text = f"{value_mm / MM_PER_IN:.{places}f}"
    return text[1:] if text.startswith("0.") else text


def _floor_text(value_mm: float, places: int) -> str:
    """A stated minimum, never rounded up past the derived limit."""
    scaled = math.floor(round(value_mm / MM_PER_IN * 10**places, 6))
    return inch_text(scaled / 10**places * MM_PER_IN, places)


# REAM with no band (the reamer is the gauge, fit audit 2026-11-23 F10),
# then rule 7's two lines of words: the fit name with its compound (rule 26,
# as MHA-DT-37's spigot prints it) and its mate by drawing number with the
# bond's clearance.  MHA-DT-37 prints its pivot's own band (D50 as amended,
# delegated ruling 2026-11-26 (Main), no precedent; owner review #2144:
# owner form timed out), so the clearance is derived from the reamer and
# that band and prints as REF here too (DT-38 machinist review, farm run
# 20261126T152648224Z: the callout gave no acceptance).  THRU: the section
# shows it.
BORE_CALLOUT = "\n".join(
    (
        "REAM THRU",
        f"BONDED FIT, {tip.RETAINING_COMPOUND}",
        f"ON {PIVOT_NUMBER} PIVOT (CLEARANCE "
        f"{inch_text(BOND_CLEARANCE[0], 4)}-{inch_text(BOND_CLEARANCE[1], 4)})",
    )
)
OUTER_DIA_CALLOUT = f"HOLDS WALL {_floor_text(WALL_WORST, 3)} MIN"
# Rule 3 / rule 4: the length keeps its third place because it sets the
# stack of the MHA-DT-37 pivot's end against the floor of MHA-DT-39's reamed
# hole (dt_cone_tip_end_screw_spec.PIVOT_FLOOR_AIR_MIN, which refuses the
# .XX band); the length names that stack, once.
LENGTH_CALLOUT = f"{PIVOT_NUMBER} PIVOT CLEARS\n{END_SCREW_NUMBER} HOLE FLOOR"

DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "BushingProfile": {"OuterDia", "BoreDia", "Length"},
    # A native chamfer feature on both O.D. edges; its one leg prints with
    # the 45 deg callout.
    "EndChamfer": {"EndChamferSize"},
}
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "BushingProfile": {
        "OuterDia": SIZE_PLACES,
        "BoreDia": BORE_PLACES,
        "Length": SIZE_PLACES,
    },
    "EndChamfer": {"EndChamferSize": END_CHAMFER_PLACES},
}
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places
    for dimensions in DRAWING_PRECISION.values()
    for name, places in dimensions.items()
}
if set(DRAWING_PRECISION_BY_NAME) != set().union(*DRAWING_DIMENSIONS.values()):
    raise AssertionError("every marked MHA-DT-38 dimension needs authored places")

ISOMETRIC_VIEW_SCALE = (8, 1)
ISOMETRIC_VIEW_NOTE = (
    f"ISOMETRIC VIEW SCALE {ISOMETRIC_VIEW_SCALE[0]}:{ISOMETRIC_VIEW_SCALE[1]}"
)
