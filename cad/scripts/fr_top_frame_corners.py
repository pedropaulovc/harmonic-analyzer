r"""MHA-FR-02's local inside-corner limits: the radii the cutters leave on the
bar pieces' tool-axis corners, and the two corners another piece meets.

Delegated ruling (Main) 2026-12-05, #3891 Q68 a; precedent Q19b (owner
ruling 2026-12-02: MHA-FR-01's pocket corners print R.26 MAX); #2144: each kind of inside corner a cutter forms
along its own axis prints its own limit, the cutter's actual radius, in
place of the title block's INSIDE CORNERS R.040 MAX: R.25 MAX where the
1/2 in end mill cuts the rail land ends and land slot walls under the flange
(file 03), the east rail's pad ends under both flanges (files 06, 09), the
hub gussets' sides at the barrel (file 08) and the crossbar's pocket ends
under its flange (file 11); R.19 MAX where the 3/8 in end mill cuts the
crossbar's gusset roots at its sides and its tongue roots at the gusset end
face (file 12).  The owner's reason, "NOTHING SEATS IN THESE CORNERS",
prints nowhere: on five callouts over three sheets the drawing review of
farm run 20261206T072441969Z read it as narration (rule 7), and as weld-sheet
note 3 the v4 review of farm run 20261220T075957386Z read it as a reason
with dimensions in it that adds no requirement ([dwg.spec.notes]).  The
callouts' MAX limits carry the requirement.  Nothing seats in any of the
seven kinds: two meet the other piece of joint J2 and are checked below.
The model stays sharp
(a sharp corner meets a MAX, as the lever's "END CORNERS R.19 MAX"), so no
part geometry changes.

Imported only by ``draw_fr_top_frame``: a change here re-keys the sheet
alone.  Check register: cad/config/checks/fr-top-frame-corners.yaml.
"""

from __future__ import annotations

import math

from _milled_corner_limit import corner_prefix

IN = 25.4
# The cutters' corner radii, printed at two places: the title block's .XX
# band does not apply to a single MAX limit (rule 16).
END_MILL_HALF_R = 0.25 * IN  # 6.35, the 1/2 in end mill
END_MILL_3_8_R = 0.19 * IN  # 4.826, the 3/8 in end mill (.1875 printed .19)
CORNER_PLACES = 2
COUNT = 4


def _limit(radius: float, where: str = "") -> str:
    """``4X R.25 MAX`` and, when given, where the corner stands."""
    value = f"{radius / IN:.{CORNER_PLACES}f}".lstrip("0")
    return " ".join(filter(None, (f"{corner_prefix(COUNT)}{value} MAX", where)))


# Each kind: its callout's row.  A corner along X or Z under a flange is
# seen edge-on from below, so its row names the flange it stands under; the
# corners along Y (from below) and the pad's ends (from the east side, VIEW
# G, two of the four hidden behind the web) are seen end-on and need no
# words.
LAND_END_CALLOUT = _limit(END_MILL_HALF_R, "UNDER FLANGE")
SLOT_WALL_CALLOUT = _limit(END_MILL_HALF_R, "UNDER FLANGE")
POCKET_END_CALLOUT = _limit(END_MILL_HALF_R, "UNDER FLANGE")
GUSSET_ROOT_CALLOUT = _limit(END_MILL_3_8_R)
TONGUE_ROOT_CALLOUT = _limit(END_MILL_3_8_R)
PAD_END_CALLOUT = _limit(END_MILL_HALF_R)
HUB_GUSSET_CALLOUT = _limit(END_MILL_HALF_R)
# The reason prints nowhere (module docstring); the weld notes stand alone.

# Joint J2's two meeting corners (owner wording: nothing bears on either).
# Op 410 of the traveler breaks the tongue's top edges .20 x 45 and the land
# slots' mouths .17 x 45 and checks each leg at least that; the slot is cut
# .010 to .030 over the tongue (Op 160), so at worst the tongue lies against
# one wall with no side air.
TONGUE_TOP_CHAMFER_MIN = 0.20 * IN
SLOT_MOUTH_CHAMFER_MIN = 0.17 * IN
SLOT_SIDE_AIR_MIN = 0.0
# What takes each stand-off: the crossbar's top is faced with the whole top
# plane after welding from .060 over (the traveler's top allowance), and the
# gusset feet land on the land face within the fit-up's as-welded ±.03
# (fr_top_frame_spec.AS_WELDED_BAND) in the J2 groove's square middle.
TOP_FACING_ALLOWANCE = 0.060 * IN
FITUP_BAND = 0.03 * IN


def corner_standoff(radius: float, chamfer: float, side_air: float) -> float:
    """How far a fillet of ``radius`` in an inside corner holds a mating
    corner, broken by a 45 degree ``chamfer``, off the face it approaches.
    The mate slides along the corner's other face with ``side_air`` between
    them; the fillet's arc rises from the approached face, ``radius`` out,
    to its tangent point on the slid-along face.  Both ends of the chamfer
    must clear the arc: the one on the mate's side face, ``side_air`` out
    and ``chamfer`` up, and the one on its end face, ``side_air + chamfer``
    out.  The chamfer between them stays clear (the arc's disc is convex,
    and its line cannot pass below the arc's 45 degree tangent with both
    ends outside the corner's ``radius`` square)."""

    def arc_height(x: float) -> float:
        if x >= radius:
            return 0.0
        return radius - math.sqrt(radius**2 - (radius - x) ** 2)

    return max(0.0, arc_height(side_air) - chamfer, arc_height(side_air + chamfer))


# Slot walls R.25 MAX against the tongue's top corners: the tongue's top
# stands this far proud of the rails' top at fit-up (tops down on the
# blocks), inside the top's facing allowance.  Its side face on the wall,
# the chamfer's end there meets the arc .05 short of the tangent point.  At
# the slot's nominal .010 a side it is .003.
TONGUE_TOP_STANDOFF = corner_standoff(
    END_MILL_HALF_R, TONGUE_TOP_CHAMFER_MIN, SLOT_SIDE_AIR_MIN
)  # 1.270 (.0500)
if not TONGUE_TOP_STANDOFF < TOP_FACING_ALLOWANCE:
    raise AssertionError("slot wall corner holds the crossbar top past its facing allowance")
# Tongue roots R.19 MAX against the slot mouths: each gusset foot stands
# this far off its land face, inside the fit-up band the J2 groove fills.
# At the slot's nominal .010 a side it is .0003.
GUSSET_FOOT_STANDOFF = corner_standoff(
    END_MILL_3_8_R, SLOT_MOUTH_CHAMFER_MIN, SLOT_SIDE_AIR_MIN
)  # 0.508 (.0200)
if not GUSSET_FOOT_STANDOFF < FITUP_BAND:
    raise AssertionError("tongue root corner holds the gusset feet past the fit-up band")
