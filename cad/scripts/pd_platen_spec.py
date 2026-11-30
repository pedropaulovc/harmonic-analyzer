r"""Platen plate nominals (book ch. 22, pp. 54-55).

PURE DATA, no SolidWorks/COM calls and no ``build_*`` module in its import
closure: the plate envelope, the clip-screw receivers and the guide-screw
counterbored through-holes. ``build_pd_platen`` authors the part from these; the
clip, the guide rails and the paper-drive assembly read them here instead of
importing the builder, whose sketch recipe would otherwise ride their cache
keys (#880).

Issue #290: the sheet prints decimal inch (``drawing_unit: in``). Lengths stay
physical millimetres, each the exact decimal of its printed inch value, except
the envelope (width, height, thickness) that _recording_geometry and the pen
hanger read: those keep their millimetre nominals and print rounded, so every
check below is judged at the printed limits (``printed_deviations``).
"""

from __future__ import annotations

import math

import _config
from _external_thread_limits import shank_float_max_mm
from _fit_deviations import deviations
from _hole_spec import CLEARANCE_MM, THREAD_MAJOR_MM, HoleSpec
from _package_units import drawing_unit
from _printed_tolerance import (
    drilled_oversize_mm,
    edge_break_chamfer_mm,
    edge_break_radius_mm,
    printed_deviations,
)
from _wizard_pocket_band import WIZARD_POCKET_BAND_MM
from sh_vn_brass_fillister_screw_spec import HEAD_DIA as FILLISTER_HEAD_DIA
from sh_vn_brass_fillister_screw_spec import HEAD_H as FILLISTER_HEAD_H
from sh_vn_brass_fillister_screw_spec import THREAD as FILLISTER_THREAD

UNIT = drawing_unit("parts/pd-platen", _config.parts("pd-platen"))

PLATE_WIDTH = 269.64  # ch30-p002 Pose Studio: 300 * 0.8988 (user fit); prints 10.62
PLATE_HEIGHT = PLATE_WIDTH / 2.0  # user-confirmed front-face H:W = 1:2; prints 5.31
# DIMENSIONS.md ch22: p.55 edge-on photo (low) read ~4; thinned to 3.85
# (R9-68) with the back face, which carries the rack, held on the bar front:
# the front face moves 0.15 rearward to open the disc-to-platen air.
PLATE_THICKNESS = 3.85  # prints .152

# Clip-screw receivers: the stock 92446A077 brass #2-56 slotted pan head
# (pd-vn-platen-clip-screw) sits directly on the clip's flat .032 brass sheet
# (ch22 img03: no raised seat, small heads), and its shank runs through a
# #2-56 tap through the plate alone (#2411: no back-face boss, so the back
# face stays one flat skim). The 1/4-in shank is longer than clip plus plate,
# so its tip stands proud of the back face, above the top guide rail's band,
# where nothing else rides the back; build_pd_platen_clip bounds that
# protrusion and proves the tip's incomplete thread stays outside the plate,
# so the whole plate less both mouth breaks is full thread (rule 18). These
# must be through taps: no blind receiver here can accept the exact 1/4-in
# under-head length without bottoming.
SOCKET_SPEC = HoleSpec("tapped", "#2-56")
# Each socket's distance in from its side edge, on both sides: the clip's
# hole row (.145 from its outer edge, build_pd_platen_clip) plus .025, so the
# clip's outer edge stays on the plate at the printed worst case and its
# inboard edge (.51 clip width, #3740) stays 1.0 off the recording paper's 14.6
# left inset and clear of the swept paper at the printed worst case
# (test_pd_platen_refit asserts both and the tap's edge ligament).
SOCKET_X = 4.318  # .170
# The two rows are the clip's hole stations with its top end flush with the
# plate's top edge: PLATE_HEIGHT - CLIP_LENGTH + HOLE_INSET and
# PLATE_HEIGHT - HOLE_INSET (3.29 clip, .283 inset). The kept plate height
# makes them closures, printed .XXX rounded (2.301, 5.025).
SOCKET_XY = (
    (SOCKET_X, 58.4422),
    (SOCKET_X, 127.6318),
    (PLATE_WIDTH - SOCKET_X, 58.4422),
    (PLATE_WIDTH - SOCKET_X, 127.6318),
)

# Guide-screw through-holes: 2 rows of 5 (heads on the front face, shanks
# into the guide rails on the back). ONE counterbored #4 fillister Hole
# Wizard feature; the artefact counterbore dims are preserved as overrides.
# #4 LOOSE through (user ruling 2026-10-14, rule-21 float stack): the screws
# are fixed in the guides' taps, so each hole's float over the shank must hold
# the guide's tap position and this plate's own .XXX hole coordinates
# (test_pd_platen_refit); the artefact Ø3.0 floated 0.155 against 0.20.
GUIDE_HOLE_FIT = "loose"
GUIDE_HOLE_DIA = CLEARANCE_MM[("#4", GUIDE_HOLE_FIT)]  # 3.658 (.144)
# A tenth, three tenths ... of the width, on the .001 grid; the guide rails
# (pd_platen_guide) read the same stations.
GUIDE_HOLE_X = (
    26.9748,  # 1.062
    80.899,  # 3.185
    134.8232,  # 5.308
    188.7474,  # 7.431
    242.6716,  # 9.554
)
# Bottom / top rail tap rows: the assembly's fixed rail seats (machine 283.734
# / 317.734) plus the rails' .140 tap row (pd_platen_guide_spec.TAP_Y, owner
# ruling 2026-11-01, B2), less the platen bottom (273.234); they keep those
# millimetres and print .553 / 1.892.
GUIDE_HOLE_Y = (14.056, 48.056)
GUIDE_HOLE_XY = tuple((x, y) for y in GUIDE_HOLE_Y for x in GUIDE_HOLE_X)

# Front-face counterbores recess the stock .183 x .107 fillister heads
# exactly .008 below the front face so the recording paper lies flat.
HEAD_RECESS = 0.2032  # .008
CBORE_DIA = 6.604  # .26
CBORE_DEPTH = FILLISTER_HEAD_H + HEAD_RECESS  # .115
# The counterbore's printed bands, (upper, lower) in mm. Its Ø prints no band
# of its own, so it is a Hole Wizard pocket at the .XX grade, ±.01 (rule 3,
# _wizard_pocket_band). Its depth prints its own band and the function it
# holds, rule 3's exception form: owner ruling 2026-11-25 (#3619), "b: depth
# .115 ±.005, HOLDS HEAD BELOW FACE". At the wizard's ±.01 the shallowest
# pocket (.105) leaves the .107 head .002 proud of the paper face, so the
# paper does not lie flat, and the deepest (.125) in the thinnest plate leaves
# a .022 floor, under RV-02's accepted .027 (HEAD_RECESS_MIN, CBORE_FLOOR_MIN
# below compute both). The drawing puts this band on the native callout's own
# depth variable (draw_pd_platen._print_counterbore_depth_band), not on the
# part's GuideHoles feature, which the sheet's hole table also reads.
CBORE_DIA_BAND = (WIZARD_POCKET_BAND_MM, -WIZARD_POCKET_BAND_MM)
CBORE_DEPTH_BAND = (0.127, -0.127)  # .115 +.005/-.005

# Counterbore floor: the plate left under each guide-screw head.  USER-ACCEPTED
# rule-17 exception (2026-10-14, pd-platen RV-02): .037 nominal and
# CBORE_FLOOR_MIN (.027) at the printed worst case, under the .060 floor.  The
# plate is brass and the #4 guide screws are hand-tight: the floor's shear
# ring under the head (pi x .144 x .027, about 7.9 mm^2) carries only that
# clamp.  The sheet prints
# the floor as a reference dimension in section A-A, a partial section through
# the top row's middle hole (r4 asked for a cut, not hidden lines): the hidden
# CboreFloorReference sketch lies in the cutting plane (CBORE_SECTION_PLANE,
# x = CBORE_SECTION_X), mid-annulus below that hole.  The value stands left
# of its extension lines, so they run clear of its text (r5).
# The worst case may never fall below the accepted 0.67 mm.
CBORE_FLOOR = PLATE_THICKNESS - CBORE_DEPTH
CBORE_FLOOR_ACCEPTED_MIN = 0.67
CBORE_SECTION_X = GUIDE_HOLE_X[2]
CBORE_SECTION_HOLE_Y = GUIDE_HOLE_Y[1]
CBORE_SECTION_PLANE = "CboreSectionPlane"
CBORE_FLOOR_REFERENCE_Y = CBORE_SECTION_HOLE_Y - (GUIDE_HOLE_DIA + CBORE_DIA) / 4.0

# --- Drawing contract.  ``build_pd_platen`` marks exactly these dimensions and
# authors their places; ``draw_pd_platen`` keeps exactly their union across its
# views.  Hole sizes ship as native Hole Wizard callouts.  The socket and the
# guide-hole coordinates print once per shared station (the other instances'
# coordinates are sketch relations to these), from the plate's bottom-left
# corner. ---
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "PlateProfile": {"Width", "Height"},
    "Plate": {"Depth"},
    "Sockets": {"Socket1X", "Socket1Y", "Socket2Y", "Socket3X"},
    "GuideHoles": {
        "Guide1X",
        "Guide2X",
        "Guide3X",
        "Guide4X",
        "Guide5X",
        "Guide1Y",
        "Guide6Y",
    },
    "CboreFloorReference": {"CboreFloor"},
}
# Places.  The outline prints .XX: the right-hand sockets locate from the left
# edge, so the width's band reaches their edge ligament.  The thickness prints
# .XXX: it is spent by the paper-drive assembly's disc-to-platen air budget
# (the back face rides the bar, so the thickness sets the front face).  No
# flatness frame (#2411): the thickness is a feature of size, so its Rule #1
# envelope (ASME Y14.5, perfect form at the .157 maximum) already holds each
# face flat within the .010 size band; the two steel guides pull it flat
# along X besides.
# Every hole coordinate is spent by the fixed-screw float over the clip's and
# the guides' patterns (test_pd_platen_refit): all .XXX.  The counterbore
# floor is a reference dimension.
POSITION_PLACES = 3
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "PlateProfile": {"Width": 2, "Height": 2},
    "Plate": {"Depth": 3},
    "Sockets": {name: POSITION_PLACES for name in DRAWING_DIMENSIONS["Sockets"]},
    "GuideHoles": {name: POSITION_PLACES for name in DRAWING_DIMENSIONS["GuideHoles"]},
    "CboreFloorReference": {"CboreFloor": 3},
}
DRAWING_PRECISION_BY_NAME: dict[str, int] = {
    name: places
    for dimensions in DRAWING_PRECISION.values()
    for name, places in dimensions.items()
}
if DRAWING_PRECISION.keys() != DRAWING_DIMENSIONS.keys() or any(
    set(DRAWING_PRECISION[feature]) != names
    for feature, names in DRAWING_DIMENSIONS.items()
):
    raise AssertionError("every marked platen dimension needs authored places")

# The counterbored guide-hole callout's native variables: the loose through
# hole DRILLED at a three-place inch size, the counterbore Ø at .XX and its
# depth at .XXX with its own band (CBORE_DEPTH_BAND), whose deviations print
# at the same three places.
GUIDE_CALLOUT_PRECISION = {"hw-thruholedia": 3, "hw-cbdia": 2, "hw-cbdepth": 3}
_CBORE_DEPTH_LOWER, _CBORE_DEPTH_UPPER = printed_deviations(
    CBORE_DEPTH,
    GUIDE_CALLOUT_PRECISION["hw-cbdepth"],
    deviations(CBORE_DEPTH_BAND),
    unit=UNIT,
)
_CBORE_DIA_LOWER, _CBORE_DIA_UPPER = printed_deviations(
    CBORE_DIA,
    GUIDE_CALLOUT_PRECISION["hw-cbdia"],
    deviations(CBORE_DIA_BAND),
    unit=UNIT,
)
_THICKNESS_LOWER, _THICKNESS_UPPER = printed_deviations(
    PLATE_THICKNESS, DRAWING_PRECISION_BY_NAME["Depth"], unit=UNIT
)
# The printed thickness's limits: the clip screw's tip protrusion
# (build_pd_platen_clip) and the paper-drive assembly's sweep read them.
PLATE_THICKNESS_MIN = PLATE_THICKNESS + _THICKNESS_LOWER
PLATE_THICKNESS_MAX = PLATE_THICKNESS + _THICKNESS_UPPER
# The least a margin can be and still be read: the shop's .001 in on a size
# (tolerance-policy.md, "Checks in spec modules and tests").
_SHOP_READS = 0.0254
# The shallowest printed counterbore still sinks the stock fillister head
# below the paper face (.003).
HEAD_RECESS_MIN = CBORE_DEPTH + _CBORE_DEPTH_LOWER - FILLISTER_HEAD_H
if HEAD_RECESS_MIN < _SHOP_READS - 1e-9:
    raise AssertionError(
        f"guide-screw heads stand proud at the shallowest counterbore: {HEAD_RECESS_MIN}"
    )
# The head enters the narrowest printed counterbore (the wizard's ±.01) with
# the shank anywhere in its loose hole at the hole's DRILLED HOLES largest:
# the screws are fixed in the guides' taps and the plate floats over them.
# The shank floats at its class 2A minimum major (owner ruling 2026-11-29
# (Pedro), counterbore floors with the head pushed to the wall).
GUIDE_SCREW_FLOAT_MAX = shank_float_max_mm(
    GUIDE_HOLE_DIA + drilled_oversize_mm(unit=UNIT), FILLISTER_THREAD
)
HEAD_RADIAL_CLEARANCE_MIN = (
    CBORE_DIA + _CBORE_DIA_LOWER - FILLISTER_HEAD_DIA
) / 2.0 - GUIDE_SCREW_FLOAT_MAX
if HEAD_RADIAL_CLEARANCE_MIN < _SHOP_READS - 1e-9:
    raise AssertionError(
        f"a guide-screw head can foul the narrowest counterbore: {HEAD_RADIAL_CLEARANCE_MIN}"
    )
# The counterbores' floor corner (owner audit 2026-11-29, inside-corner
# seats). Left to the title block's INSIDE CORNERS R.040 MAX, its fillet
# would reach under the stock head's rim, which has no catalogue edge break
# to clear it (worst case 0): the head would ride the fillet, tilt and stand
# proud of the paper face. A head pushed its full float toward the narrowest
# pocket's wall still stands HEAD_RADIAL_CLEARANCE_MIN off it, so a fillet no
# larger than that, by the .001 the shop reads, ends on the floor short of
# the rim (edge break + radial gap >= corner radius + .001). The counterbore's end mill leaves its own square
# corner (cad/process/pd_platen/plan.toml). The callout prints the limit on
# the line under the counterbore's.
CBORE_CORNER_R_MAX = 0.254  # .010
if CBORE_CORNER_R_MAX + _SHOP_READS > HEAD_RADIAL_CLEARANCE_MIN + 1e-9:
    raise AssertionError(
        "a guide-screw head rides its counterbore's floor corner: "
        f"R{CBORE_CORNER_R_MAX} + .001 over {HEAD_RADIAL_CLEARANCE_MIN}"
    )
# And a flat floor is left for the head to bear on: from the loose hole's
# mouth (its DRILLED HOLES largest and the title block's .010 break) out to
# where the largest corner leaves the narrowest pocket's floor.
CBORE_FLOOR_LAND_MIN = (CBORE_DIA + _CBORE_DIA_LOWER) / 2.0 - CBORE_CORNER_R_MAX - (
    (GUIDE_HOLE_DIA + drilled_oversize_mm(unit=UNIT)) / 2.0
    + max(edge_break_radius_mm(unit=UNIT), edge_break_chamfer_mm(unit=UNIT))
)
if CBORE_FLOOR_LAND_MIN < _SHOP_READS - 1e-9:
    raise AssertionError(
        f"no flat counterbore floor is left under a guide-screw head: {CBORE_FLOOR_LAND_MIN}"
    )
CBORE_CORNER_CALLOUT = f"FLOOR CORNERS R{CBORE_CORNER_R_MAX / 25.4:.3f} MAX".replace(
    "R0.", "R."
)
# The thinnest printed plate under the deepest printed counterbore.
CBORE_FLOOR_MIN = (
    PLATE_THICKNESS + _THICKNESS_LOWER - (CBORE_DEPTH + _CBORE_DEPTH_UPPER)
)
if CBORE_FLOOR_MIN < CBORE_FLOOR_ACCEPTED_MIN:
    raise AssertionError(
        f"counterbore floor {CBORE_FLOOR_MIN:.3f} is thinner than the user-accepted "
        f"{CBORE_FLOOR_ACCEPTED_MIN}"
    )
# The floor's reference dimension states that worst case, at the depth's own
# printed band, as plain fact at the callout (Main's ruling, option A), floored
# to .XXX so it never overstates it.
_FLOOR_MIN_IN = math.floor(CBORE_FLOOR_MIN / 25.4 * 1000.0 + 1e-9) / 1000.0
CBORE_FLOOR_CALLOUT = (
    f"C'BORE FLOOR\n{f'{_FLOOR_MIN_IN:.3f}'.lstrip('0')} MIN WORST CASE"
)
# Socket thread engagement (rule 18).  The clip screw's tip stands out of the
# back face with its incomplete lead beyond the plate (build_pd_platen_clip
# asserts it at the worst case), so the thinnest printed plate less both tap
# mouths' title-block breaks is all full thread: .127, 1.47D (1.53D
# nominal), under rule 18's 1.5D with no geometry escape short of the deleted
# bosses.  pd-platen RV-03 (minor) accepts it and the socket callout states
# it (rule 20, pd_platen_callouts); it may never fall below the fleet's
# owner-accepted floor (fr-nameplate RV-03, owner ruling 2026-11-01, 1.19D).
SOCKET_MOUTH_BREAK = max(edge_break_radius_mm(unit=UNIT), edge_break_chamfer_mm(unit=UNIT))
SOCKET_THREAD_ENGAGEMENT_MIN = PLATE_THICKNESS_MIN - 2.0 * SOCKET_MOUTH_BREAK
SOCKET_ENGAGEMENT_MIN_D = SOCKET_THREAD_ENGAGEMENT_MIN / THREAD_MAJOR_MM[SOCKET_SPEC.size]
ENGAGEMENT_ACCEPTED_FLOOR_D = 1.19
if SOCKET_ENGAGEMENT_MIN_D < ENGAGEMENT_ACCEPTED_FLOOR_D:
    raise AssertionError(
        f"clip-screw socket engagement {SOCKET_ENGAGEMENT_MIN_D:.3f}D under the "
        f"owner-accepted {ENGAGEMENT_ACCEPTED_FLOOR_D}D floor "
        "(drawing-guidelines.md rule 18 (thread engagement))"
    )
# The callout prints it floored to .XX diameters, so it never overstates it.
SOCKET_ENGAGEMENT_PRINTED_D = math.floor(SOCKET_ENGAGEMENT_MIN_D * 100.0 + 1e-9) / 100.0
if SOCKET_ENGAGEMENT_PRINTED_D > SOCKET_ENGAGEMENT_MIN_D:
    raise AssertionError("the printed clip-screw engagement overstates the worst case")

ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW SCALE 1:4"
# The right view shows no hidden lines (r4): section A-A draws the counterbore
# the floor reference measures.
RIGHT_VIEW_NOTE = "ENLARGED RIGHT VIEW SCALE 1:1"
