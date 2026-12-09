r"""Dimensional contract shared by ``build_ch_fulcrum_keeper.py``,
``draw_ch_fulcrum_keeper.py``, the channel assembly, and the top frame.

Pure data with no SolidWorks/COM imports: nominal geometry, fulcrum-shaft
station, hole layout for drawing math, drawing-guidelines.md rule 17 wall and
thread terms, and the marked-dimension name map (see ``pd_guide_lock_spec.py``
for the build-graph split).

Black shaft-end L-bracket for the top-lever fulcrum bank (book ch. 17 p. 40
bottom-left closeup, ch. 17 p. 2 img08, ch. 30 top view + p008). The upright
round-topped lug sits against the outermost lever hub and holds the plain
Ø6.35 fulcrum shaft in an F-drilled bore, with the domed shaft end proud of
the outer lug face. A #1-72 cup-point set screw (MHA-CH-VN-55) tapped through
the crown on the lug mid-plane bears on the shaft flat to lock axial position
and rotation. The outboard foot steps down to .227 so a slotted #2-56 fillister
screw (MHA-CH-VN-52) seats flush at .310 (#3744). Quantity 2 (second part
flipped Ry180 in assembly).

Part frame: +X outboard along shaft (away from lever bank), +Y up from seat,
+Z across width. Lug mid-plane (= set-screw axis) is x = 0; lug spans x -4..+4,
foot runs outboard to x = FOOT_TIP_X, underside x -4..+12.5 is the flat seat.
"""

from __future__ import annotations

from math import radians, sqrt, tan

import _config
from _external_thread_limits import THREAD_MAJOR_MIN_2A_MM
from _hole_spec import THREAD_MAJOR_MM, HoleSpec, blind_cut_dia_mm
from _inch_wall_limits import WALL_TARGET_MM
from _package_units import drawing_unit
from _printed_tolerance import (
    drilled_oversize_mm,
    inside_corner_radius_mm,
    printed_band_mm,
)
from _cone_axis_constants import CHANNEL_Z0, FRAME_FRONT_COLUMN_Z

# #290: the keeper sheet prints decimal inch (its row's ``drawing_unit``).
# Lengths stay millimetres, each fabricated one the exact decimal of its
# printed inch value; the shaft-axis height is the fulcrum's closure and stays
# exact. The frame's receiver tap (KEEPER_TAP_SPEC) prints on MHA-FR-02's
# sheet, still millimetres.
UNIT = drawing_unit("parts/ch-fulcrum-keeper", _config.parts("ch-fulcrum-keeper"))

# Machine-Z station shared by build_ch_channel_assembly (shaft, keeper, and
# screw placement) and build_fr_top_frame (keeper taps). Centred on the 20-lever
# bank mid-plane (CHANNEL_Z0 - pitch/2 + 19 * pitch/2) so both lugs see equal
# float to the end hubs. Kept as literals so the frame does not re-key on
# machine/channels.yaml; build_ch_channel_assembly checks equality with
# rocker_bank_layout.STACK_MID_Z.
_STATION_PITCH = 7.62  # machine channels.station_pitch_mm, .300
_BANK_COUNT = 20  # the full lever bank (never follows active_count)
FULCRUM_KEEPER_CENTRE_Z = (
    CHANNEL_Z0 - _STATION_PITCH / 2.0 + _STATION_PITCH * (_BANK_COUNT - 1) / 2.0
)  # -0.504
# Lug mid-plane offset on .005 in grid (3.180 in; inner face 76.708 mm) so
# shaft flat stations (2x this) print .XX. Chosen (#1038 re-pitch) as the least
# grid value giving 20 levers a .010 feeler of end play at ±.001 DRO setting
# (80.645 -> .0080 in, 80.772 -> .0180 in). Since C10 (owner ruling 2026-11-24,
# fit audit part 2), the rear lug pushes up over a .020 leaf, so this nominal
# sets the front face and rear reference (ch_keeper_fitup).
KEEPER_Z_OFF = 80.772  # 3.180 in (#1038 re-pitch; was 2.955 at the 7.0565 pitch)

# Nominal geometry (mm; inch in comments). Shaft axis 25.2 above rail top face
# (y = 1036.2 -> 1061.4, 2026-08-02 top-frame contract).
# Owner ruling Q11-B (2026-10-16): the lug grows outward from 6.0 to 8.0
# about the fixed inner face, so the crown tap keeps its web at title-block
# .XX lug and station bands (SET_SCREW_WEB_MM). #290: .32, so the tap's
# station off the inner face (the half) prints .16 on the same grid.
LUG_HALF_T = 4.064  # .16: lug half-thickness along X (lug .32 thick)
KEEPER_WIDTH = 13.97  # .55 across Z (machine X when placed); extrudes symmetric
SHAFT_AXIS_H = 25.2  # shaft bore centre above the seat (exact: the fulcrum height)
CROWN_R = KEEPER_WIDTH / 2.0  # 6.985 (.275): full-round lug top about the shaft axis
# Owner ruling 2026-11-26 (Pedro, #3744 Panel F): replace the closed Ø.150 x .083
# counterbore with an open .083 step across the outboard foot so the 1/2 in end
# mill cuts the under-head seat directly and the 2-1/4 in long 1/8 in end mill
# is dropped. FOOT_H steps from .310 down to .227, keeping the under-head plane
# and flush #2-56 fillister head top (.227 + .083 = .310) unchanged.
FOOT_UNSTEPPED_H = 7.874  # .310: flush head-top envelope height
FOOT_SCREW_HEAD_H_MM = 2.1082  # .083 (ch_vn_frame_side_screw_spec.HEAD_H)
FOOT_SCREW_HEAD_DIA_MM = 3.556  # .140 (ch_vn_frame_side_screw_spec.HEAD_DIA)
FOOT_SCREW_SHANK_DIA_MM = 2.1844  # .086 (ch_vn_frame_side_screw_spec.SHANK_DIA)
FOOT_SCREW_THREAD = "#2-56"  # ch_vn_frame_side_screw_spec.THREAD
if abs(THREAD_MAJOR_MM[FOOT_SCREW_THREAD] - FOOT_SCREW_SHANK_DIA_MM) > 1e-3:
    raise AssertionError("MHA-CH-VN-52's shank is not the #2-56 basic major")
FOOT_H = 5.7658  # .227 stepped foot height; the bracket seats on y=0
if abs(FOOT_UNSTEPPED_H - FOOT_SCREW_HEAD_H_MM - FOOT_H) > 1e-9:
    raise AssertionError("stepped foot height drifted from .310 less the .083 head")
# Owner ruling Q11-B' (2026-10-16): the foot shortens 10.5 -> 8.5 so the
# thicker lug leaves its tip where it was, clear of MHA-FR-02's corner
# bosses (build_fr_top_frame KEEPER_FOOT_PRINTED_BOSS_MARGINS). Owner ruling
# 2026-10-28 (option D, ENFORCE review eecbf88: the 8.00 + 8.50 chain left
# the overall a reference): the front view baselines the 8.00 lug and the
# overall length off the inner lug face, the overall a real size at .XX
# (OVERALL_LENGTH_PLACES), so the foot length prints nowhere.
FOOT_L = 8.382  # .33 foot length outboard of the lug's outer face
OVERALL_LENGTH_PLACES = 2
FOOT_TIP_X = LUG_HALF_T + FOOT_L  # 12.446 (.49): outboard end of the foot
OVERALL_LENGTH = 2.0 * LUG_HALF_T + FOOT_L  # 16.51 (.65): inner lug face to foot tip
CROWN_TOP_Y = SHAFT_AXIS_H + CROWN_R  # 32.185: the set-screw tap's entry
# Plain F-drilled bore for the .250 (1/4 in ground, SHAFT_H) fulcrum shaft:
# shaft slides through both lugs and is pulled onto the bore wall by the set
# screw. Each keeper is finished standalone (#2338: no at-assembly pair ream),
# so minimum clearance covers BORE_RUNNING_MIN_CLEARANCE_MM plus
# BORE_ALIGNMENT_ALLOWANCE_MM.
# Owner ruling 2026-11-24, fit audit Q1: F drill (.257, title-block DRILLED
# HOLES +.004/0) matching the 42 other bores on the two 1/4 in shafts
# (reversing tool audit Q7 .2560 ream). BORE_DIA_BAND is the analysis band for
# that row. The full-round crown centres on the bore
# (ch_fulcrum_keeper_notes.CROWN_CALLOUT); bore offset is capped at
# BORE_CENTRE_BAND_MM for the crown-thread stack.
BORE_HOLE_SPEC = HoleSpec("drilled_letter", "F")
BORE_DIA = blind_cut_dia_mm(BORE_HOLE_SPEC)  # 6.528, .257
BORE_RUNNING_MIN_CLEARANCE_MM = 0.010
BORE_DIA_BAND = (drilled_oversize_mm(unit=UNIT), 0.0)  # (upper, lower): +.004/0 in
KEEPER_INNER_FACE_SPAN_MM = 2.0 * (KEEPER_Z_OFF - LUG_HALF_T)  # 153.416
# Both foot seats rest on MHA-FR-02's faced top plane (note B, one setup; no
# printed flatness frame, #1659). Budget allows KEEPER_SEAT_FLATNESS_BUDGET_MM
# height/pitch difference across KEEPER_SEAT_LENGTH_MM; MHA-CH-00 slide check
# accepts the pair (owner ruling 2026-11-20, #1659 option B), leaving 0.0598 mm
# aligned clearance over the 0.010 mm running floor
# (ch_fulcrum_shaft_spec.ALIGNED_MIN_CLEARANCE_MM).
KEEPER_SEAT_FLATNESS_BUDGET_MM = 0.04
KEEPER_SEAT_LENGTH_MM = LUG_HALF_T + FOOT_TIP_X  # 16.5: seat along the shaft
# Fit-up on top frame (MHA-CH-00): assemble with shaft through both bores,
# DRO-set lug centres within KEEPER_FITUP_X_BAND_MM and front inner face to
# title-block band, push rear lug up over a feeler leaf (owner ruling
# 2026-11-24, fit audit part 2, C10; ch_keeper_fitup), then transfer frame
# taps from foot holes. MHA-CH-00 prints KeeperLugX (.114 ±.004) at
# KEEPER_FITUP_PLACES; build_fr_top_frame charges that in foot-to-boss stacks
# (delegated ruling 2026-11-24 Main, precedent: owner ruling 2026-11-01
# (thin walls accepted as minor); no owner number changed; #2144 rulings.md D15).
KEEPER_FITUP_PLACES = 3
# Each lug centre stands this far west (+x) of the top-frame rail web centre
# (column socket axis; Main ruling: local X datum on receiving web). Kept as a
# literal so the frame recipe does not import channel kinematics; checked in
# draw_ch_channel_assembly.
KEEPER_FITUP_X_FROM_WEB_MM = 2.8976  # fulcrum 199.9 - column 197.0024
# Lug-centre X band (owner ruling X-A, 2026-10-18, 5d5245a48 machinist review):
# fulcrum gain sensitivity is ~0.04%/mm and common to all channels, so ±.004
# suffices. Read by build_fr_top_frame for X-side stacks.
KEEPER_FITUP_X_BAND_MM = 0.1016  # ±.004 in
KEEPER_INNER_FACE_FROM_FRONT_SOCKET_MM = tuple(
    FULCRUM_KEEPER_CENTRE_Z + side * (KEEPER_Z_OFF - LUG_HALF_T) - FRAME_FRONT_COLUMN_Z
    for side in (-1.0, 1.0)
)  # (34.802, 188.218): front, rear (1.3702, 7.4102 in)

# Foot screw: #2 close-clearance drill through the .227 stepped foot on its
# centreline (SCREW_FROM_TIP from tip) for #2-56 x 7/16 fillister (MHA-CH-VN-52,
# McMaster 91794A080, .140 x .083 head, 18-8 stainless). #2 keeps the rule 17
# ligament on the frame's transferred tap at KEEPER_FITUP_X_FROM_WEB_MM off web
# centre (build_fr_top_frame). Under-head plane is FOOT_H (#3744 Panel F).
FOOT_SCREW_LENGTH_MM = 11.1125  # 7/16 under the head (ch_vn_frame_side_screw_spec)
SCREW_FROM_TIP = 4.572  # .18, printed off the foot tip
SCREW_X = FOOT_TIP_X - SCREW_FROM_TIP  # 7.874 (.31)
SCREW_FROM_SIDE = KEEPER_WIDTH / 2.0  # 6.985 (.275): printed off a side face
BORE_FROM_SIDE = KEEPER_WIDTH / 2.0  # 6.985: the bore's reference station off that face
KEEPER_SCREW_Z_OFF = KEEPER_Z_OFF + SCREW_X  # 88.646: screw off the centre
SCREW_CLEARANCE_SPEC = HoleSpec("clearance", "#2", fit="close")
HOLE_DIA_MM = blind_cut_dia_mm(SCREW_CLEARANCE_SPEC)
SCREW_HOLE_SPEC = SCREW_CLEARANCE_SPEC
# Frame receiver tap (build_fr_top_frame KeeperTaps, transferred at fit-up at
# fulcrum X and FULCRUM_KEEPER_CENTRE_Z +- KEEPER_SCREW_Z_OFF). Depths print .X
# on MHA-FR-02's mm sheet (_FRAME_TAP_BAND); stack verified below.
KEEPER_TAP_THREAD_DEPTH_MM = 7.6
KEEPER_TAP_SPEC = HoleSpec(
    "tapped",
    FOOT_SCREW_THREAD,
    end="blind",
    depth_mm=11.5,
    overrides_mm={"ThreadDepth": KEEPER_TAP_THREAD_DEPTH_MM},
)

# Set-screw tap: #1-72 through crown top on lug mid-plane (x = 0, z = 0),
# stopped at next surface (shaft bore; dt_arbor_pedestal apex-tap idiom).
SET_SCREW_THREAD = "#1-72"
SET_SCREW_HOLE_SPEC = HoleSpec("tapped", SET_SCREW_THREAD, end="through_next")
SET_SCREW_PITCH = 25.4 / 72.0
SET_SCREW_MIN_ENGAGEMENT_D = 1.5  # drawing-guidelines.md rule 18: >= 1.5D full thread

# drawing-guidelines.md rule 17 at printed worst case (inch title block .X
# +-.1, .XX +-.01, .XXX +-.005, DRILLED HOLES +.004/0) vs .080 target.
_BAND_BY_PLACES = {places: printed_band_mm(places, unit=UNIT) for places in (1, 2, 3)}
_FRAME_TAP_BAND = printed_band_mm(1)  # MHA-FR-02's .X tap depths, millimetres
_THREAD_HALF_MAJOR = THREAD_MAJOR_MM[SET_SCREW_THREAD] / 2.0
_BORE_MAX_RADIUS = (BORE_DIA + BORE_DIA_BAND[0]) / 2.0


def _sag(radius: float) -> float:
    return radius - sqrt(radius**2 - _THREAD_HALF_MAJOR**2)


# Full-round crown prints as radial reference "(R.275)" (MR-fleet r5; Main
# ruling B+, 2026-10-15) and follows the .XX width band, keeping it inside
# CROWN_LEAST_R..CROWN_MOST_R (.270-.280) so the crown tap holds 1.5D.
KEEPER_WIDTH_PLACES = 2
_CROWN_R_HALF_BAND = _BAND_BY_PLACES[KEEPER_WIDTH_PLACES] / 2.0
CROWN_LEAST_R = CROWN_R - _CROWN_R_HALF_BAND  # 6.858 (.270)
CROWN_MOST_R = CROWN_R + _CROWN_R_HALF_BAND  # 7.112 (.280)

# The bore's place across the width (owner ruling Q10-B, 2026-10-15). The
# full round is centred on the width's centre plane, so a bore off that plane
# sits under a lower crown that slopes across the tap. A station off a side
# face carries the width's half band on top of its own, so the print holds
# the bore on the width's centre plane, within +-BORE_CENTRE_BAND_MM
# (BORE_CENTRE_CALLOUT on the (.275) reference station, naming the
# MHA-CH-VN-55 set screw whose full thread the band keeps: MR-fleet r10 read a
# bare "crown tap depth" as no mate), and the crown tap's stack below spends
# exactly that offset.
BORE_CENTRE_BAND_MM = 0.3048  # +/-.012
BORE_CENTRE_CALLOUT = (
    f"ON WIDTH CENTER \u00b1{BORE_CENTRE_BAND_MM / 25.4:.3f}".replace("0.", ".")
    + ",\nHOLDS MHA-CH-VN-55\nTHREAD ENGAGEMENT"
)


def _crown_height(crown_r: float, lateral: float) -> float:
    """Height of a full round of ``crown_r`` above its centre's level,
    ``lateral`` off its centre plane."""
    return sqrt(crown_r**2 - lateral**2)


def crown_least_height(lateral: float) -> float:
    """Least crown height above the bore axis (mm), ``lateral`` off the bore
    axis away from the width's centre plane: the least full round with the
    bore BORE_CENTRE_BAND_MM off its centre (ch_fulcrum_shaft_spec's set-screw
    engagement and proud stacks)."""
    return _crown_height(CROWN_LEAST_R, BORE_CENTRE_BAND_MM + lateral)


def set_screw_wall_terms(crown_least_r: float, bore_offset: float) -> dict[str, float]:
    """Named terms of the crown tap's worst-case full-thread length (mm): the
    crown at its least radius over the tap on the bore axis, ``bore_offset``
    off the round's centre plane, less the metal the thread cannot use (the
    dt_arbor_pedestal_spec.set_screw_wall_terms precedent). The thread is full
    only below the crown's lowest point across its major diameter, on the far
    side from the round's centre."""
    over_axis = _crown_height(crown_least_r, bore_offset)
    thread_top = _crown_height(crown_least_r, bore_offset + _THREAD_HALF_MAJOR)
    return {
        "least crown over the bore axis": over_axis,
        "bore radius at its maximum": -_BORE_MAX_RADIUS,
        "crown fall across the thread": thread_top - over_axis,
        "bore sag across the thread": -_sag(_BORE_MAX_RADIUS),
        "one-pitch entry chamfer": -SET_SCREW_PITCH,
    }


SET_SCREW_FULL_THREAD_MM = sum(
    set_screw_wall_terms(CROWN_LEAST_R, BORE_CENTRE_BAND_MM).values()
)
SET_SCREW_ENGAGEMENT_D = SET_SCREW_FULL_THREAD_MM / THREAD_MAJOR_MM[SET_SCREW_THREAD]
if SET_SCREW_ENGAGEMENT_D < SET_SCREW_MIN_ENGAGEMENT_D:
    raise AssertionError(
        f"crown set screw keeps {SET_SCREW_ENGAGEMENT_D:.2f}D of full thread "
        f"at the printed worst case (< {SET_SCREW_MIN_ENGAGEMENT_D}D)"
    )
# Web from the tap's thread major to each lug face. The tap is located off
# the inner lug face (the face KEEPERS_SET_KEY sets, so the station alone puts
# the screw on its shaft flat) and the lug thickness prints separately, both
# at title-block .XX (owner ruling Q11-B: the lug holds the web at .XX), so
# the outer web loses both bands.
_LUG_T_BAND = _BAND_BY_PLACES[2]
_SET_SCREW_LOCATION_BAND = _BAND_BY_PLACES[2]
SET_SCREW_WEB_MM = min(
    LUG_HALF_T - _SET_SCREW_LOCATION_BAND - _THREAD_HALF_MAJOR,
    (2.0 * LUG_HALF_T - _LUG_T_BAND)
    - (LUG_HALF_T + _SET_SCREW_LOCATION_BAND)
    - _THREAD_HALF_MAJOR,
)  # 2.63
if SET_SCREW_WEB_MM < WALL_TARGET_MM:
    raise AssertionError(f"crown tap web {SET_SCREW_WEB_MM:.3f} < {WALL_TARGET_MM}")
# Drilled foot-hole walls (#3744 Panel F). The plain Ø.094 close-clearance hole
# takes the title block's DRILLED HOLES row (+.004/0 -> Ø.098 max) and prints
# .18 off the foot tip at .XX and .275 off the -Z side face at .XXX
# (FootScrewReference / FootScrewSideReference; owner ruling 2026-10-28, RV-03).
# Without the retired Ø.150 counterbore, the tip wall stands at 3.073 mm (.1210 in),
# well above the .080 target even after edge breaks and run-off, so RV-04 is gone.
_HOLE_MAX_RADIUS = (HOLE_DIA_MM + drilled_oversize_mm(unit=UNIT)) / 2.0
FOOT_TIP_WALL_MM = SCREW_FROM_TIP - _BAND_BY_PLACES[2] - _HOLE_MAX_RADIUS
if FOOT_TIP_WALL_MM < WALL_TARGET_MM:
    raise AssertionError(
        f"keeper foot-hole tip wall {FOOT_TIP_WALL_MM:.3f} < {WALL_TARGET_MM}"
    )
# Worst-case clearance from the MHA-CH-VN-52 Ø.140 fillister head to the lug's
# outer face on the open .227 foot step: shortest .65 overall, thickest .32 lug,
# farthest .18 hole station from the tip, and full radial shift toward the lug
# of the shank at its class 2A minimum major (.0813; owner ruling 2026-11-29
# (Pedro), counterbore floors with the head pushed to the wall) in the .098
# max hole.
FOOT_HEAD_LUG_CLEARANCE_MM = (
    (OVERALL_LENGTH - _BAND_BY_PLACES[OVERALL_LENGTH_PLACES])
    - (2.0 * LUG_HALF_T + _LUG_T_BAND)
    - (SCREW_FROM_TIP + _BAND_BY_PLACES[2])
    - FOOT_SCREW_HEAD_DIA_MM / 2.0
    - (_HOLE_MAX_RADIUS - THREAD_MAJOR_MIN_2A_MM[FOOT_SCREW_THREAD] / 2.0)
)  # 1.0577 (.0416)
if FOOT_HEAD_LUG_CLEARANCE_MM <= 0.0:
    raise AssertionError("the foot-screw head runs into the lug's outer face")
# Foot-to-lug inside corner (drawing-guidelines.md rules 2 and 16): the title
# block's INSIDE CORNERS R.040 MAX governs it and the sheet prints nothing of
# its own (owner ruling 2026-12-09, Pedro, #4073: the R.02 MAX of #3744 Panel
# F relaxes to R.04 MAX so the Haas 03-0060's .020x45° corner chamfer, about
# R.034, finishes it; R.04 MAX is the title block's row, so no callout). The
# part models it at that limit, and the Ø.140 fillister head still seats flat
# on the .227 step clear of the fillet root at the worst case.
CORNER_R_MAX = inside_corner_radius_mm(unit=UNIT)  # 1.016 (.040 in)
if not 0.0 < CORNER_R_MAX <= FOOT_HEAD_LUG_CLEARANCE_MM:
    raise AssertionError("the foot-to-lug corner round lifts the foot-screw head")
FOOT_SIDE_WALL_MM = min(
    SCREW_FROM_SIDE - _BAND_BY_PLACES[3] - _HOLE_MAX_RADIUS,
    (KEEPER_WIDTH - _BAND_BY_PLACES[KEEPER_WIDTH_PLACES])
    - (SCREW_FROM_SIDE + _BAND_BY_PLACES[3])
    - _HOLE_MAX_RADIUS,
)
if FOOT_SIDE_WALL_MM < WALL_TARGET_MM:
    raise AssertionError(
        f"keeper foot-hole side wall {FOOT_SIDE_WALL_MM:.3f} < {WALL_TARGET_MM}"
    )
# The foot screw's thread in the frame tap (drawing-guidelines.md rule 18
# (thread engagement): >= 1.5D). The screw enters below the .227 stepped foot
# top (FootRise, printed at FOOT_RISE_PLACES = 3 so the title block's ±.005
# band holds engagement and bottoming). The frame thread's .X least depth must
# reach past the deepest entry, and the drill's .X least depth must clear the
# deepest thread by a plug tap's five-pitch lead.
FOOT_HOLE_PLACES = 3
FOOT_HOLE_CALLOUT_PRECISION = {"hw-diam": FOOT_HOLE_PLACES}
FOOT_RISE_PLACES = 3
_FOOT_SCREW_PITCH = 25.4 / 56.0
_SCREW_ENTRY = FOOT_SCREW_LENGTH_MM - FOOT_H  # 5.3467
_ENTRY_REACH = _BAND_BY_PLACES[FOOT_RISE_PLACES]
FOOT_SCREW_ENGAGEMENT_D = (_SCREW_ENTRY - _ENTRY_REACH) / THREAD_MAJOR_MM[
    FOOT_SCREW_THREAD
]
if FOOT_SCREW_ENGAGEMENT_D < 1.5:
    raise AssertionError(
        f"foot screw engages {FOOT_SCREW_ENGAGEMENT_D:.2f}D of the frame tap (< 1.5D)"
    )
if KEEPER_TAP_THREAD_DEPTH_MM - _FRAME_TAP_BAND <= _SCREW_ENTRY + _ENTRY_REACH:
    raise AssertionError("the foot screw bottoms in the frame tap's thread")
if KEEPER_TAP_SPEC.depth_mm - _FRAME_TAP_BAND < (
    KEEPER_TAP_THREAD_DEPTH_MM + _FRAME_TAP_BAND + 5.0 * _FOOT_SCREW_PITCH
):
    raise AssertionError("the frame tap drill leaves no plug-tap lead")

# Hidden reference sketches (drawing-simplicity-policy.md `How the repository implements the guidelines`, the dt_arbor_pedestal pattern):
# the set-screw tap's station off the inner lug face and the foot screw's
# stations off the foot tip and a side face are manufacturing dimensions no
# feature measures (both holes are placed by point), so a one-line
# construction sketch carries each. Three more: the bore's place across the
# width (BORE_FROM_SIDE, a reference carrying the centre-plane band
# BORE_CENTRE_CALLOUT: MR-fleet r5 asked what lateral error the bore's
# layout may take; owner ruling Q10-B), the finished height seat to crown top
# (a reference: the bore height and crown chain it) and the overall length
# lug face to foot tip (a real size, the front view's baseline beside the lug
# thickness; owner ruling 2026-10-28).
# The part saves them blanked; the drawing shows the tap's and the foot
# screw's stations in the plan, the height and length in the front view and
# the bore's place in the end view.
REFERENCE_SKETCHES = (
    "SetScrewReference",
    "FootScrewReference",
    "FootScrewSideReference",
    "BoreSideReference",
    "OverallHeightReference",
    "OverallLengthReference",
)
REFERENCE_DIMENSIONS = ("OverallHeight", "BoreFromSide")

# Marked-dimension contract: feature -> parametric dimension names shown on
# the print. Wizard screw hole and crown tap print as native hole callouts.
DRAWING_DIMENSIONS: dict[str, set[str]] = {
    "LugProfile": {"LugRise"},
    "LugBody": {"LugThickness"},
    "FootProfile": {"FootRise"},
    "Foot": {"Depth"},
    "LugCrownProfile": {"CrownRadius"},
    "ShaftBoreProfile": {"BoreDia"},
    "SetScrewReference": {"SetScrewLocation"},
    "FootScrewReference": {"ScrewFromTip"},
    "FootScrewSideReference": {"ScrewFromSide"},
    "BoreSideReference": {"BoreFromSide"},
    "OverallHeightReference": {"OverallHeight"},
    "OverallLengthReference": {"OverallLength"},
}
# Model-owned decimal places in inches (drawing-simplicity-policy.md).
# General sizes print .XX (all feed walls, threads, or stacks): Depth (.XX
# sizes crown thread and bore side walls), LugRise (25.2 rounded to .99),
# ScrewFromTip (FOOT_TIP_WALL_MM), LugThickness and SetScrewLocation
# (SET_SCREW_WEB_MM, owner ruling Q11-B; FLAT_STATION_WINDOW_MM), and
# OverallLength (owner rulings Q11-B' and 2026-10-28). .XXX holds stated
# functions (rule 4): BoreDia (DRILLED HOLES row), FootRise (.227, #3744
# Panel F, frame-tap engagement), ScrewFromSide (centres transferred MHA-FR-02
# tap in rail web), plus exact .275 references (CrownRadius, BoreFromSide).
# OverallHeight prints .XX REF; the foot-to-lug corner is the title block's.
DRAWING_PRECISION: dict[str, dict[str, int]] = {
    "LugProfile": {"LugRise": 2},
    "LugBody": {"LugThickness": 2},
    "FootProfile": {"FootRise": FOOT_RISE_PLACES},
    "Foot": {"Depth": KEEPER_WIDTH_PLACES},
    "LugCrownProfile": {"CrownRadius": 3},
    "ShaftBoreProfile": {"BoreDia": 3},
    "SetScrewReference": {"SetScrewLocation": 2},
    "FootScrewReference": {"ScrewFromTip": 2},
    "FootScrewSideReference": {"ScrewFromSide": 3},
    "BoreSideReference": {"BoreFromSide": 3},
    "OverallHeightReference": {"OverallHeight": 2},
    "OverallLengthReference": {"OverallLength": OVERALL_LENGTH_PLACES},
}
if {f: set(names) for f, names in DRAWING_PRECISION.items()} != DRAWING_DIMENSIONS:
    raise AssertionError("DRAWING_PRECISION and DRAWING_DIMENSIONS disagree")
if DRAWING_PRECISION["LugBody"]["LugThickness"] != 2 or (
    DRAWING_PRECISION["SetScrewReference"]["SetScrewLocation"] != 2
):
    raise AssertionError("the crown-tap web is sized at .XX lug and tap station")
if DRAWING_PRECISION["FootScrewReference"]["ScrewFromTip"] != 2:
    raise AssertionError("the foot-hole tip wall is sized at the .XX tip station")
if DRAWING_PRECISION["Foot"]["Depth"] != 2 or (
    DRAWING_PRECISION["FootScrewSideReference"]["ScrewFromSide"] != 3
):
    raise AssertionError(
        "the foot-hole side walls are sized at .XX width, .XXX station"
    )
if DRAWING_PRECISION["FootProfile"]["FootRise"] != FOOT_RISE_PLACES:
    raise AssertionError("the foot screw's engagement is sized at the .XXX foot height")
if DRAWING_PRECISION["Foot"]["Depth"] != KEEPER_WIDTH_PLACES:
    raise AssertionError("the crown thread is sized at half the width's .XX least")
# Walls from the F-drilled bore to each side face (drawing-guidelines.md rule 17
# (walls and webs)): the bore stands within BORE_CENTRE_BAND_MM of the width's
# centre plane, so each wall is half the least width less that band.
_WIDTH_BAND = _BAND_BY_PLACES[DRAWING_PRECISION["Foot"]["Depth"]]
BORE_SIDE_WALL_MM = (
    (KEEPER_WIDTH - _WIDTH_BAND) / 2.0 - BORE_CENTRE_BAND_MM - _BORE_MAX_RADIUS
)  # 3.238
if BORE_SIDE_WALL_MM < WALL_TARGET_MM:
    raise AssertionError(f"keeper bore side wall {BORE_SIDE_WALL_MM:.3f} < {WALL_TARGET_MM}")
# The foot hole's (and so the transferred frame tap's) transverse place off
# the keeper's centre line, for build_fr_top_frame's tap-ligament stack.
KEEPER_SCREW_TRANSVERSE_BAND_MM = _BAND_BY_PLACES[
    DRAWING_PRECISION["FootScrewSideReference"]["ScrewFromSide"]
]
# The two bores, each drilled alone, line up on the straight shaft through
# both: each keeper's bore height may stand anywhere in its printed LugRise
# band and the two seats KEEPER_SEAT_FLATNESS_BUDGET_MM apart, so the bore
# axes stand up to BORE_HEIGHT_MISMATCH_MM apart in height over the
# 2 x KEEPER_Z_OFF lug span, and each seat may pitch its zone over its
# length. The shaft takes the straight line through both lug centres, so
# each lug, at the thick end of its printed LugThickness band, spends its
# thickness x (its seat's pitch + that line's slope) of diametral
# clearance. Each bore, drilled in its own setup, may also tilt to its seat:
# BORE_TILT_MM, the repo's 0.3 deg drill run-off (the F drill follows its
# D pilot; the frame's keeper taps charge the same) over the
# thickest lug, since the print sets no bore-to-seat orientation. Together
# they make
# BORE_ALIGNMENT_ALLOWANCE_MM; ch_fulcrum_shaft_spec checks the bore band's
# least clearance on the largest shaft keeps the slip minimum on top of it
# (ALIGNED_MIN_CLEARANCE_MM).
BORE_HEIGHT_MISMATCH_MM = (
    2.0 * _BAND_BY_PLACES[DRAWING_PRECISION["LugProfile"]["LugRise"]]
    + KEEPER_SEAT_FLATNESS_BUDGET_MM
)  # 0.548
LUG_THICKNESS_MAX_MM = (
    2.0 * LUG_HALF_T + _BAND_BY_PLACES[DRAWING_PRECISION["LugBody"]["LugThickness"]]
)  # 8.382
BORE_TILT_MM = LUG_THICKNESS_MAX_MM * tan(radians(0.3))  # 0.0439
BORE_ALIGNMENT_ALLOWANCE_MM = (
    LUG_THICKNESS_MAX_MM
    * (
        KEEPER_SEAT_FLATNESS_BUDGET_MM / KEEPER_SEAT_LENGTH_MM
        + BORE_HEIGHT_MISMATCH_MM / (2.0 * KEEPER_Z_OFF)
    )
    + BORE_TILT_MM
)  # 0.0926
ISOMETRIC_VIEW_NOTE = "ISOMETRIC VIEW SCALE 1:1"
