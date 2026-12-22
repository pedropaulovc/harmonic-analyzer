"""FreeCAD CAM recipe for MHA-FR-02, the top frame: a welded 1018 frame of
nine bar pieces (#3891, owner ruling Q18 A).

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. Every size comes from
the feature export (the rails' sections, the copes' bosses, the hub, the
crossbar, the sockets and recesses, the holes); the blanks, allowances,
levels, stepovers and holding heights from ``plan.toml`` ``[parameters]``;
cutter diameters, speeds and feeds from the shop (``shop/``) and the plan's
authored drill settings. Every path is written here (``rt.custom``). Typed
here, because no record carries them: the #2 centre drill's catalogue
geometry, the twist drills' 118° point, the approach, safe and clearance
heights and the sampling steps of the paths.

Route (plan text in ``plan.toml``). Before welding, in the PM 6 in vise
(files 01-13), then on the table, the vise off (14, 15):
- 01: the two 1-1/2 x 2 rails and the 2 x 2-1/2 crossbar upright side by
  side, their tops faced to the pre-weld height (the finished 1.437, the top
  allowance and the underside allowance).
- 02, 03: the two rails on their sides, mirrored so their undersides meet
  on the vise's middle line: the rebates under each flange, outer sides then
  inner sides (the inner ones stopping at the crossbar land, with the slot
  the crossbar's tongue tucks into), each root rounded by the 1/4 ball end
  mill.
- 04: one rail upright, one end out of the jaws: the cope to its corner
  boss's barrel (run four times, each end of each rail).
- 05-10: the west rail and the 2 x 2 east rail side by side: tops faced
  (05); inner sides, the
  east rail's faced to width (06); both rails upright again, the copes (07);
  the east rail alone underside up, its hub layer milled down to the rail
  underside round the hub barrel and the plate with its ramps (08); outer
  sides, the west rail's faced to width, the east rail's to its set-screw
  boss and rail face, the spot face and the #7 tap drill to the gooseneck's
  axis (09; the gooseneck itself is drilled after welding, in 20);
  the 1/4-20 tapped by hand under the tap guide (10, a tap stop).
- 11: the crossbar on its side: the side waste between the gussets and the
  web pocket, the pocket's root by the ball (run twice, end for end).
- 12, 13 (owner ruling 2026-12-07, Q64 A for MHA-FR-02): each boss lying in
  the vise, its cross-screw counterbore (12), then its #4 clearance and #21
  far-wall hole (13), each run once per boss.
- 14: the crossbar on the table on a block and jacks under two step clamps:
  both ends' waste round the gussets and the tongues.
- 15 (Q64 A): each side rail on end on the table, clamped to its upright on
  the angle plate turned a quarter (its face toward +X), the #21 pin hole in
  each cope on the bosses' cross-screw axis (run once per cope). At fit-up
  the #21's shank through the boss into its rail's hole sets the boss.
After welding, on the table (files 16-23): every face and seat roughed
leaving .02 (16-19), the frame unclamped to rest overnight (owner ruling
Q54), then finished (20-23), each side in two clampings, the frame on
1-2-3 blocks on two outrigger bars and turned end for end about its socket
pattern's centre between them (owner ruling 2026-12-07, C2): the 8.82
socket pitch is past the 180 mm the spindle reaches over the table (owner
measurement 2026-12-08), and the half being cut always lies toward the
column, so the frame's other half and the bars stay clear of it. 16 and 17
each drill their half's E hole in the crossbar, the mark every later
clamping of that half re-picks (G54) by 3D probe. The sockets are bored in
two halves, down from the boss tops and up from the boss bottoms, meeting
at mid-height; 20 and 21 each ream their half's dowel hole, and 20 also
drills the gooseneck from the sockets' G54, in from the hub's face.

Work frames (G54; X, Y, Z right-handed, Z up):
- 01-11, 14: X along the bar(s) (+X the jaws' right), Y across them (+Y
  toward the fixed jaw), Z0 the bars' bottom on the parallels (or blocks).
- 12, 13: X0 the boss's top end, +X along its axis toward its bottom; Y0 Z0
  its axis.
- 15: X0 the rail's top face, +X away from the angle plate; Y0 its inner
  side (the upright's face), +Y toward the upright; Z0 the cope's deepest
  point (the plate turned a quarter: written as before the turn, X0 the
  inner side and Y0 the top face, then turned by ``_quartered_line``).
- 16-23: X0 Y0 the socket pattern's centre, Z up; the half being cut at
  +Y. As written, X model +X (west, away from the hub); top up (18, 19, 22,
  23): Y model -Z, Z0 the face resting on the blocks; underside up (16, 17,
  20, 21): the frame turned over about X: Y model +Z, Z model -Y. The files
  whose half lies at -Y so (17, 18, 21, 22) are turned end for end with the
  frame: X and Y negated.

Toolpath rules (owner rulings 2026-11-16): faces and rough levels zigzag,
real G0 only above the stock, plunges beside the stock or into waste a level
deep; bores and copes climb.
"""

from __future__ import annotations

import math
import re
from typing import Any

STEM = "fr_top_frame"
COMMENT = "MHA-FR-02 top frame"
# A literal: _cam_programs.program_names reads it statically (task loading).
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("fr-top-frame-01-bars-top", (("bars_face",),)),
    ("fr-top-frame-02-rails-outer", (("rails_outer",), ("rails_outer_root",))),
    ("fr-top-frame-03-rails-inner", (("rails_inner",), ("rails_inner_root",))),
    ("fr-top-frame-04-rail-cope", (("rail_cope",),)),
    ("fr-top-frame-05-side-rails-top", (("side_face",),)),
    ("fr-top-frame-06-side-rails-inner", (("side_inner",), ("side_inner_root",))),
    ("fr-top-frame-07-side-rails-copes", (("side_copes",),)),
    ("fr-top-frame-08-east-hub", (("hub",),)),
    (
        "fr-top-frame-09-side-rails-outer",
        (("side_outer",), ("side_outer_root",), ("set_spot_face",), ("set_spot",), ("set_drill",)),
    ),
    ("fr-top-frame-10-east-set-tap", ("set_tap",)),
    ("fr-top-frame-11-crossbar-side", (("crossbar_side",), ("crossbar_root",))),
    # The counterbore is probed (console `M6 T99`) before the #4 goes in: its
    # own file, so the controller is idle, not held at a tool stop.
    ("fr-top-frame-12-boss-counterbore", (("boss_cbore",),)),
    ("fr-top-frame-13-boss-cross", (("boss_clear",), ("boss_tapdrill",))),
    ("fr-top-frame-14-crossbar-ends", (("crossbar_ends",),)),
    ("fr-top-frame-15-side-rail-pin", (("pin_spot",), ("pin_drill",))),
    ("fr-top-frame-16-rough-under-rear", (("rough_under_rear",), ("e_spot_rear",), ("e_drill_rear",))),
    ("fr-top-frame-17-rough-under-front", (("rough_under_front",), ("e_spot_front",), ("e_drill_front",))),
    ("fr-top-frame-18-rough-top-rear", (("rough_top_rear",),)),
    ("fr-top-frame-19-rough-top-front", (("rough_top_front",),)),
    (
        "fr-top-frame-20-under-rear",
        (
            ("under_rear",), ("ream_spot_rear", "gooseneck_spot"), ("ream_drill_rear",), ("ream_rear",), ("knockout_rear",),
            ("gooseneck_drill",),
        ),
    ),
    (
        "fr-top-frame-21-under-front",
        (("under_front",), ("ream_spot_front",), ("ream_drill_front",), ("ream_front",), ("knockout_front",)),
    ),
    (
        "fr-top-frame-22-top-rear",
        (("top_rear",), ("chamfer_rear",), ("ko_spot_rear",), ("ko_top_rear",)),
    ),
    ("fr-top-frame-23-top-front", (("top_front",), ("chamfer_front",), ("ko_spot_front",), ("ko_top_front",))),
)
# Every file runs after a new clamping or a re-run: each loads its tool.
LOAD_FIRST_TOOL = tuple(name for name, _ops in PROGRAMS)
# Rule T-grip (cad/config/shop-equipment/cnc.toml cnc.vise-grip): cam_nc
# fails the task on a vise setup whose parallels break it.
ENFORCE_GRIP = True
# The plan's tools the mill runs, numbered by their places in the plan's
# tool list among these.
CAM_TOOLS = (
    "em-half",
    "ball",
    "em-3-8",
    "spot",
    "drill-33-64",
    "em-quarter",
    "drill-7",
    "tap-guide",
    "drill-e",
    "drill-31",
    "reamer",
    "drill-51",
    "chamfer",
    "em-5-16",
    "drill-4",
    "drill-21",
)
IN = 25.4
# A probe touch starts the ball's centre this far off the face (the standing
# page's Zeroing row, .20-.25 in): the reach checks take the far end.
PROBE_START_MM = 0.25 * IN
# ANSI #2 combined drill and countersink, 60° included: the shop record names
# the tool, not its geometry.
CENTRE_DRILL = {
    "body_mm": 3 / 16 * IN,
    "pilot_mm": 5 / 64 * IN,
    "pilot_length_mm": 5 / 64 * IN,
    "point_deg": 60.0,
}
DRILL_POINT_DEG = 118.0
# The knockout's spot from the top: the centre drill's pilot point only, a
# dimple about .040 across under the #51's .067.
KO_SPOT_MM = 0.3
# Passes start and finish this far clear of the stock's or the part's edge.
APPROACH_MM = 2.54
# Plunges and drill R planes start this far above the stock top.
SAFE_MM = 1.0
# Rapids between cuts run this far above the stock top in the vise, and on
# the table (where the files' rapids stay off the step clamps, or cross them
# above plan clamp_top_mm: the fixture check holds both).
CLEAR_MM = 12.7
TABLE_CLEAR_MM = 31.75
# Rapid re-entry into a pecked hole stops this far above the last peck.
PECK_REENTRY_MM = 0.5
# Path sampling along a row (mm), and the bisection tolerance of a row's
# edges where the cutter meets a raised shape.
SAMPLE_MM = 0.5
EDGE_TOL_MM = 0.002
# The tap stop retracts to the machine top (machine Z0 after homing).
MACHINE_Z_TOP_MM = 0.0
# A plan number the recipe recomputes must agree to this.
PLAN_TOL_MM = 0.01

# --- workholding, as the fixture checks see it -----------------------------------
# Each end mill stands out of its collet by the plan's projection for it; a
# drill, reamer or spot drill in the chuck by at least its section's depth
# (the chuck cannot enter the hole), which places its holder lowest; a drill
# in the ER16 collet by the plan's projection for it there.
PROJECTION = {
    "em-half": "em_half_projection_mm",
    "ball": "ball_projection_mm",
    "em-3-8": "em_projection_mm",
    "em-quarter": "quarter_projection_mm",
    "chamfer": "chamfer_projection_mm",
    "em-5-16": "cbore_projection_mm",
}
# Below the spindle nose's face every tool's holder is taken as Ø3 in
# (PM-30MV "approximately 3-inch quill diameter", machinehub listing 378920,
# read 2026-12-07), wider than the R8 collet's nose, the ER16 nut and the
# JT33 chuck. Over the nose stands the quill's clamp collar, Ø4.2415, its
# underside 1.0005 over the nose's face (machines.toml machines.pm-30mv
# quill_collar_od_in and quill_collar_underside_over_nose_in, the owner's
# caliper, 2026-11-26); test_fr_top_frame_process holds both to the record.
# A tool in the ER16 chuck stands its chuck's gauge lower than one in the
# R8 collet. The 1/2 in end mill (Haas 03-0060) sits in the Weldon holder
# instead (holders.end-mill-holder-r8-1-2): over its face, the holder's
# nose (weldon_holder_nose_od_mm) up to the spindle nose
# (weldon_holder_gauge_mm above it), and from there up the quill's collar
# taken whole (its Ø4.2415 covers the Ø3 quill below its underside).
QUILL_RADIUS_MM = 38.1
QUILL_COLLAR_RADIUS_MM = 4.2415 * IN / 2
QUILL_COLLAR_OVER_NOSE_MM = 1.0005 * IN
# The column: the bellows' lower bracket stands just above table height,
# the column cover's 7.50 behind the spindle's axis (PM-30MV manual,
# macclab PM-30MV-v3-2020-10 p. 6; machines.toml
# column_cover_behind_spindle_in) less the Y bellows fully compressed (.50;
# owner ruling (Pedro) 2026-12-09, confirming the .50 bellows allowance in
# the column check (Y bellows is the way cover, no fold step); #2144): 7.00
# (cnc.toml cnc.pm-30mv column_reach_mm). The table passes under it (owner
# 2026-12-08: "the column bellows lower bracket is just above the table
# height"); everything standing on the table stays COLUMN_FLOOR_MM short of
# it (cnc.toml column_floor_mm).
COLUMN_COVER_IN = 7.5
Y_BELLOWS_PROUD_IN = 0.5
COLUMN_REACH_MM = (COLUMN_COVER_IN - Y_BELLOWS_PROUD_IN) * IN
COLUMN_FLOOR_MM = 10.0
TABLE_HALF_WIDTH_MM = 8.25 * IN / 2
# The parallels (LittleMachineShop 1232), 6 in long, 1/8 thick.
PARALLEL_LENGTH_MM = 6 * IN
PARALLEL_THICKNESS_MM = 3.175
# How far the work stop's rod is kept out to the left of X0 (Setup 12's
# boss left end): past every reach of files 12 and 13.
STOP_REACH_MM = 4 * IN
# A step clamp (LMS 1268 kit) as the pictures draw it: a 5/8 strap, its toe
# biting 8 mm onto the face, its heel an inch past the stud on its step
# block; a 3/4 strap thickness and the 3/8-16 flange nut's .87 flange
# (typed: the kit's record has no sizes).
STRAP_WIDTH_MM = 15.875
STRAP_THICK_MM = 19.05
TOE_ON_MM = 8.0
STEP_HEEL_MM = 25.4
STUD_NUT_RADIUS_MM = 11.1
# The jacks' and jack screws' pads as the pictures draw them (Ø.55).
SCREW_JACK_RADIUS_MM = 7.0
# Setups 17-20 (the holding text; owner ruling 2026-12-07, C2): the half
# being cut always toward the column (+Y), the frame's middle
# frame_table_offset_mm toward you from the table's; the frame turned end
# for end between halves, never slid. Two 1 x 2 outrigger bars along Y at
# X ±6, their back ends outrigger_bar_back_mm in front of the table's back
# edge, overhanging toward you; on each a 1-2-3 block lying on its 1 x 3
# face (2 in up, 3 in along Y) under each rail, each flush with its rail's
# outer edge. The crossbar's machinist's jack 2.6 into the cut half; its
# fifth block (on end, 1 in along Y) in the other, its front face
# FIFTH_BLOCK_INSIDE_MM inside the table's front edge (so in front of the
# risers on the front T-slot, which stand in the cut half).
# The side rails' jack screws 1.6 from the middle,
# EAST's 1.1 for Setup 19's rear half; the cut rail's jack screws 3.3
# either side of the middle.
FRAME_BLOCK_X_MM = 152.4
CB_SUPPORT_MM = 66.04
FIFTH_BLOCK_INSIDE_MM = 1.5875
SIDE_JACK_MM = 40.64
EAST_REAR_JACK_MM = 27.94
RAIL_JACK_X_MM = 83.82
# A boss's jack screw under its rim, outboard along X: midway between the
# socket's Ø.964 bore and the boss's Ø1.750 (the pictures draw its pad Ø.35).
BOSS_JACK_OUT_MM = 17.24
BAR_SECTION_MM = (2 * IN, IN)
BLOCK_LYING_MM = (IN, 3 * IN, 2 * IN)
# The table's T-slots, 2.50 apart (PM-30MV manual p. 6), the middle one on
# the table's middle.
T_SLOT_PITCH_MM = 2.5 * IN
# Setups 18 and 20 (owner ruling 2026-12-07): the crossbar's web held from
# the side on the T-slot nearest you, between two risers (2 in along X, 1 in
# along Y, 2.990 tall: .010 under the fifth block's top, so neither carries
# the web), each on a kit stud and T-nut, its 3/8-16 hole .30 from its
# inner end: on +X a Mitee-Bite MB-6 cam clamp (10206: its brass hex .812
# across, .250 high, its screw .400 from the work), on -X a 3/8-16 socket
# head cap screw's head (Ø.5625, .375 high) the fixed stop; each stud 1.20
# past its hole, its flange nut and stud end taken as 1 in over the riser.
RISER_MM = (2 * IN, IN, 2.99 * IN)
RISER_HOLE_IN_MM = 0.3 * IN
RISER_STUD_MM = 1.2 * IN
RISER_NUT_TOP_MM = IN
EDGE_CLAMP = {"radius": 0.812 * IN / 2, "height": 0.25 * IN, "from_work": 0.4 * IN}
STOP_HEAD = {"radius": 0.5625 * IN / 2, "height": 0.375 * IN}
# Least bearing at either half of a support a later run stands on.
MIN_CONTACT_MM = 6.35
# The engagement check's height-field cell (within a cell of the true
# width, fast enough for every file). Each pass's radial width is averaged
# over one cutter diameter of its travel (_gcode.engagements' rate): a
# row's steady width; the moment a blind row's end meets the scallop the
# row before left at the wall is shorter than that.
ENGAGEMENT_CELL_MM = 0.25
# The check passes a level or a width up to one cell over what its cut
# declares: file 11's old .0944 levels stood .24 over (#4750), inside the
# cell above. The pieces before welding are small enough for this one.
LEVEL_CELL_MM = 0.1
# Where the 1/2 in end mill slows for a wide move, its width is read every
# this much travel: file 11's links are 5 mm long, and averaged over a whole
# cutter's width of travel their full-width part disappears.
WIDE_TRAVEL_MM = 2.0


def _stack(p: dict[str, Any], s: dict[str, Any]) -> dict[str, Any]:
    """Section ``s``'s tool for _gcode.check_fixtures and check_supports."""
    if s.get("holder") == "er16":
        reach = p["pin_drill_projection_mm"]
    elif s["tool"] in PROJECTION:
        reach = p[PROJECTION[s["tool"]]]
    else:
        lowest = min(float(m.group(1)) for op in s["ops"] for line in op[2] for m in re.finditer(r"Z(-?\d+\.\d+)", line))
        reach = (s["over"] if s["over"] is not None else s["top"]) - lowest + SAFE_MM
    if s["tool"] == "em-half":
        gauge = p["weldon_holder_gauge_mm"]
        return {"radius": s["dia"] / 2, "reach": _r(reach), "holder_radius": p["weldon_holder_nose_od_mm"] / 2,
                "collar": [_r(QUILL_COLLAR_RADIUS_MM), _r(reach + gauge)],
                "shape": "ball" if s["shape"] == "ballend" else "flat"}
    gauge = p["er16_projection_mm"] if s.get("holder") == "er16" else p["r8_collet_gauge_mm"]
    return {"radius": s["dia"] / 2, "reach": _r(reach), "holder_radius": QUILL_RADIUS_MM,
            "collar": [_r(QUILL_COLLAR_RADIUS_MM), _r(reach + gauge + QUILL_COLLAR_OVER_NOSE_MM)],
            "shape": "ball" if s["shape"] == "ballend" else "flat"}


# --- plan and shop -----------------------------------------------------------


def _plan_operations(plan: dict[str, Any]):
    for setup in plan["setups"]:
        yield from setup.get("operations", ())


def _op_with_cut(plan: dict[str, Any], name: str) -> tuple[dict[str, Any], dict[str, Any]]:
    for op in _plan_operations(plan):
        for cut in op.get("milling_cuts", ()):
            if cut["name"] == name:
                return op, cut
    raise KeyError(f"plan has no milling cut {name!r}")


def _resolve(plan: dict[str, Any], value: Any, what: str) -> float:
    """A number, or a ``{{process.<parameter>}}`` binding read from [parameters]."""
    if isinstance(value, str):
        match = re.fullmatch(r"\{\{process\.(\w+)\}\}", value.strip())
        if not match:
            raise ValueError(f"{what} = {value!r}: only numbers and {{{{process.…}}}} bindings are read")
        value = plan["parameters"][match.group(1)]
    return float(value)


def _cut(plan: dict[str, Any], name: str, key: str) -> float:
    return _resolve(plan, _op_with_cut(plan, name)[1][key], f"'{name}' {key}")


def _declared(plan: dict[str, Any], cut: str) -> list[list[float]]:
    """The (depth, width) of every milling cut declared in ``cut``'s operation."""
    return [[_resolve(plan, c[key], c["name"]) for key in ("axial_doc_mm", "radial_woc_mm")]
            for c in _op_with_cut(plan, cut)[0]["milling_cuts"]]


def _setting(plan: dict[str, Any], shop: dict[str, Any], cut: str) -> tuple[float, float]:
    """(rpm, mm/min) of the operation holding ``cut``: the shop setting it
    names, or, with no setting, the rpm and feed the cut itself authors."""
    op, record_cut = _op_with_cut(plan, cut)
    if "settings" not in op:
        rpm = _cut(plan, cut, "rpm")
        if float(op["rpm"]) != rpm:
            raise ValueError(f"'{cut}' rpm {rpm:g} is not its operation's {op['rpm']}")
        return rpm, _cut(plan, cut, "feed_mm_min")
    record = shop["settings"][op["settings"]]
    rpm = float(record["rpm"])
    feed = record["chip_load_mm_per_tooth"] * record["flutes"] * rpm
    for key, expected in (("rpm", rpm), ("feed_mm_min", feed)):
        if key in record_cut and not math.isclose(_cut(plan, cut, key), expected, abs_tol=1e-3):
            raise ValueError(f"'{cut}' {key} {_cut(plan, cut, key):g} is not its setting's {expected:g}")
    return rpm, feed


def _shop_tool(plan: dict[str, Any], shop: dict[str, Any], tool: str) -> dict[str, Any]:
    ref = next(t["ref"] for t in plan["tools"] if t["id"] == tool)
    return shop["tools"][ref]


def _moves(lines: list[str]) -> list[tuple[int, Any]]:
    """The ``_gcode`` moves of a section's own lines (mm, ``G0``-``G3``, arcs
    in XY), each with its line's index."""
    import _gcode

    at, found = (0.0, 0.0, 1000.0), []
    for index, line in enumerate(lines):
        code = re.match(r"G([0-3])\b", line)
        if code is None:
            raise ValueError(f"not a move: {line!r}")
        words = {k: float(v) for k, v in re.findall(r"([XYZIJ])(-?\d+(?:\.\d+)?)", line)}
        end = tuple(words.get(k, v) for k, v in zip("XYZ", at))
        centre = (at[0] + words.get("I", 0.0), at[1] + words.get("J", 0.0), at[2]) if code[1] in "23" else None
        motion = (_gcode.Motion.RAPID, _gcode.Motion.LINEAR, _gcode.Motion.ARC_CW, _gcode.Motion.ARC_CCW)[int(code[1])]
        found.append((index, _gcode.Move(motion, at, end, centre=centre, spindle=1)))
        at = end
    return found


def _slow_wide(lines: list[str], stock, tops, radius: float, width: float, cell: float) -> list[str]:
    """``lines`` with every move that meets more than ``width`` of ``stock``
    (its ``tops``) at ``{wide}``, the cutter's full-width feed, and the feed
    back up after it: a level's first row, and the links between rows along
    a wall. Plunges keep theirs."""
    from types import SimpleNamespace

    import _gcode

    moves = _moves(lines)
    met = _gcode.engagements(SimpleNamespace(moves=[m for _i, m in moves]), stock, radius, cell, tops, WIDE_TRAVEL_MM)
    wide = {moves[e.index][0] for e in met if e.radial > width + cell / 2}
    out, asked, posted = [], "", ""
    for index, line in enumerate(lines):
        if line.startswith("G0 "):
            out.append(line)
            continue
        word = re.search(r" F\{(\w+)\}", line)
        if word:
            asked = word[1]
            line = line.replace(word[0], "")
        want = "wide" if asked == "feed" and index in wide else asked
        out.append(line + (f" F{{{want}}}" if word or want != posted else ""))
        posted = want
    return out


def _disc(x: float, y: float, r: float, z: float) -> list[dict[str, Any]]:
    """A round of stock (or a hole) as ``_gcode.engagements`` tops: strips
    half a millimetre wide."""
    n = math.ceil(4 * r)
    strips = []
    for k in range(n):
        a, b = -r + 2 * r * k / n, -r + 2 * r * (k + 1) / n
        half = math.sqrt(r * r - ((a + b) / 2) ** 2)
        strips.append({"x": (x + a, x + b), "y": (y - half, y + half), "z_top": z})
    return strips


def _agree(plan: dict[str, Any], key: str, value: float) -> None:
    """A plan parameter the recipe recomputes from the export and the shop."""
    stated = plan["parameters"][key]
    if not math.isclose(stated, value, abs_tol=PLAN_TOL_MM):
        raise ValueError(f"process.{key} {stated:g}, the recipe computes {value:.4f}")


# --- numbers and drills --------------------------------------------------------


def _r(value: float) -> float:
    """A coordinate as the post prints it (3 places)."""
    return round(value + 0.0, 3)


def _f(value: float) -> str:
    return f"{_r(value):.3f}"


def _turned_line(line: str) -> str:
    """A G-code line with the work turned end for end about Z: X and Y (and
    an arc's I and J) negated; an arc keeps its direction."""
    return re.sub(r"(?<=[XYIJ])-?\d+(?:\.\d+)?", lambda m: _f(-float(m[0])), line)


def _turned_shape(shape: dict[str, Any]) -> dict[str, Any]:
    """A check's box, circle or support turned end for end about Z."""
    out = dict(shape)
    for axis in ("x", "y"):
        if axis in out:
            lo, hi = out[axis]
            out[axis] = (_r(-hi), _r(-lo))
    if "centre" in out:
        out["centre"] = [_r(-c) for c in out["centre"]]
    if "clip" in out:
        clip = out["clip"]
        out["clip"] = {**clip, "value": _r(-clip["value"]), "keep": "above" if clip["keep"] == "below" else "below"}
    return out


_QUARTER = {"X": ("Y", -1.0), "Y": ("X", 1.0), "I": ("J", -1.0), "J": ("I", 1.0)}


def _quartered_line(line: str) -> str:
    """A G-code line with the work turned a quarter clockwise seen from above
    (Setup 14's angle plate, its face turned from +Y to +X): the new X is
    the old Y, the new Y the old -X (an arc's I and J alike); an arc keeps
    its direction. Words keep their order, renamed."""

    def turn(m: re.Match) -> str:
        axis, sign = _QUARTER[m[1]]
        return f"{axis}{_f(sign * float(m[2]))}"

    out = re.sub(r"\b([XYIJ])(-?\d+(?:\.\d+)?)", turn, line)
    # X before Y, I before J, as the poster writes them.
    for a, b in (("Y", "X"), ("J", "I")):
        out = re.sub(rf"\b({a}-?[\d.]+) ({b}-?[\d.]+)", r"\2 \1", out)
    return out


def _quartered_shape(shape: dict[str, Any]) -> dict[str, Any]:
    """A check's box or circle turned as :func:`_quartered_line` turns a line."""
    out = dict(shape)
    if "x" in shape or "y" in shape:
        out.pop("x", None)
        out.pop("y", None)
        if "y" in shape:
            out["x"] = tuple(shape["y"])
        if "x" in shape:
            lo, hi = shape["x"]
            out["y"] = (_r(-hi), _r(-lo))
    if "centre" in out:
        x, y = out["centre"]
        out["centre"] = [_r(y), _r(-x)]
    return out


def _levels(top: float, bottom: float, max_step: float) -> list[float]:
    """Equal step-down levels no deeper than ``max_step`` from ``top`` to
    ``bottom``, ``bottom`` last."""
    n = max(1, math.ceil((top - bottom) / max_step - 1e-9))
    return [top - (top - bottom) * (k + 1) / n for k in range(n - 1)] + [bottom]


def _stations(lo: float, hi: float, max_step: float) -> list[float]:
    """Equal stations from ``lo`` to ``hi``, both included, no further apart
    than ``max_step``."""
    if hi < lo + 1e-9:
        return [lo]
    n = max(1, math.ceil((hi - lo) / max_step - 1e-9))
    return [lo + (hi - lo) * k / n for k in range(n + 1)]


def _spot_depth(dia: float) -> float:
    """Depth at which the #2 centre drill's 60° countersink reaches ``dia``."""
    pilot, body = CENTRE_DRILL["pilot_mm"], CENTRE_DRILL["body_mm"]
    if not pilot < dia <= body:
        raise ValueError(f"spot Ø{dia:.3f} is not between the pilot Ø{pilot:.3f} and the body Ø{body:.3f}")
    half = math.radians(CENTRE_DRILL["point_deg"] / 2)
    return CENTRE_DRILL["pilot_length_mm"] + (dia - pilot) / 2 / math.tan(half)


def _point(dia: float) -> float:
    """A twist drill's point length."""
    return dia / 2 / math.tan(math.radians(DRILL_POINT_DEG / 2))


def _spot(points: list[tuple[float, float]], top: float, z: float, clear: float) -> list[str]:
    lines = [f"G0 Z{_f(clear)}"]
    for x, y in points:
        lines += [
            f"G0 X{_f(x)} Y{_f(y)}",
            f"G0 Z{_f(top + SAFE_MM)}",
            f"G1 Z{_f(z)} F{{feed}}",
            f"G0 Z{_f(top + SAFE_MM)}",
        ]
    return lines + [f"G0 Z{_f(clear)}"]


def _pecked(
    points: list[tuple[float, float]],
    top: float,
    tip: float,
    peck: float | None,
    clear: float,
    start: float | None = None,
) -> list[str]:
    """Drill each point to ``tip`` in pecks of ``peck`` (``None``: one
    plunge), each with a full retract to the R plane above ``top``. With
    ``start``, the drill first feeds straight down to it (the hole above it is
    open already) and pecks from there."""
    r_plane = top + SAFE_MM
    depth = top if start is None else start
    depths: list[float] = [] if start is None else [start]
    while peck is not None and depth - peck > tip + 1e-6:
        depth -= peck
        depths.append(depth)
    depths.append(tip)
    lines = [f"G0 Z{_f(clear)}"]
    for x, y in points:
        lines += [f"G0 X{_f(x)} Y{_f(y)}", f"G0 Z{_f(r_plane)}"]
        previous = None
        for z in depths:
            if previous is not None:
                lines += [f"G0 Z{_f(r_plane)}", f"G0 Z{_f(previous + PECK_REENTRY_MM)}"]
            lines.append(f"G1 Z{_f(z)} F{{feed}}")
            previous = z
        lines.append(f"G0 Z{_f(r_plane)}")
    return lines + [f"G0 Z{_f(clear)}"]


def _reamed(points: list[tuple[float, float]], top: float, bottom: float, clear: float) -> list[str]:
    """The reamer fed down to ``bottom`` and back out at the plunge feed: a
    rapid retract scores the reamed wall."""
    r_plane = top + SAFE_MM
    lines = [f"G0 Z{_f(clear)}"]
    for x, y in points:
        lines += [
            f"G0 X{_f(x)} Y{_f(y)}",
            f"G0 Z{_f(r_plane)}",
            f"G1 Z{_f(bottom)} F{{plunge}}",
            f"G1 Z{_f(r_plane)} F{{plunge}}",
        ]
    return lines + [f"G0 Z{_f(clear)}"]


# --- milling paths ---------------------------------------------------------------


def _line_x(
    x0: float, x1: float, y: float, z: float, top: float, clear: float, plunge: bool = False
) -> list[str]:
    """One pass along X at ``y``, ``z``: entered beside the stock at ``x0``,
    or (``plunge``) plunged there into the waste at the plunge feed."""
    return [
        f"G0 Z{_f(clear)}",
        f"G0 X{_f(x0)} Y{_f(y)}",
        f"G0 Z{_f(top + SAFE_MM)}",
        *([f"G1 Z{_f(z)} F{{plunge}}"] if plunge else [f"G1 Z{_f(z)} F{{feed}}"]),
        f"G1 X{_f(x1)} F{{feed}}",
        f"G0 Z{_f(clear)}",
    ]


def _corner(
    stop: float, side: float, y: float, levels: list[float], top: float, clear: float, r_mill: float, r_ball: float
) -> list[str]:
    """The corner the end mill (radius ``r_mill``) leaves where a rebate
    meets a wall across it at X ``stop``, which a ball's root pass at ``y``
    runs into from ``side`` (-1: from -X): taken down in ``levels`` first,
    each a short pass plunged where the end mill's arc begins (cleared above
    the root) and run to the ball's stop. The root pass then meets the
    corner only from the last of them down."""
    lines: list[str] = []
    for z in levels:
        lines += _line_x(stop + side * (r_mill + APPROACH_MM), stop + side * r_ball, y, z, top, clear, plunge=True)
    return lines


def _cope(
    centre: tuple[float, float], radii: list[float], levels: list[float], top: float, clear: float
) -> list[str]:
    """Concave cope arcs round ``centre`` (the boss's axis, past the bar's
    end in +X or -X): each a half circle through the bar's end, smallest
    radius first at each level, climbing on the wall outside the circle. Each
    starts and ends beside the bar, beyond its end."""
    cx, cy = centre
    # Past +X the arc runs from +Y round through -X (counterclockwise); past
    # -X, from -Y round through +X (counterclockwise too).
    side = 1.0 if cx > 0 else -1.0
    lines = [f"G0 Z{_f(clear)}"]
    for z in levels:
        for rho in radii:
            lines += [
                f"G0 X{_f(cx)} Y{_f(cy + side * rho)}",
                f"G0 Z{_f(top + SAFE_MM)}",
                f"G1 Z{_f(z)} F{{feed}}",
                f"G3 X{_f(cx)} Y{_f(cy - side * rho)} I0.000 J{_f(-side * rho)}",
                f"G0 Z{_f(top + SAFE_MM)}",
            ]
    return lines + [f"G0 Z{_f(clear)}"]


def _bores(
    centres: list[tuple[float, float]],
    radii: list[float],
    levels: list[float],
    top: float,
    clear: float,
    plunge: bool = False,
    lead: float | None = None,
) -> list[str]:
    """Interpolated bores: at each centre, each level, each path radius in
    turn, a counterclockwise full circle (climb inside the bore), out from
    and back to the centre. ``plunge``: the centre is solid (or a pre-bore
    the welding may have moved off it), each level is plunged a level deep
    at the plunge feed; otherwise the cutter feeds down in a hole. ``lead``:
    a point posted on the way out at this path radius, where the floor a
    rougher bore left ends and its wall begins, so the engagement check
    reads the two apart."""
    lines = [f"G0 Z{_f(clear)}"]
    for cx, cy in centres:
        lines += [f"G0 X{_f(cx)} Y{_f(cy)}", f"G0 Z{_f(top + SAFE_MM)}"]
        previous = top
        for z in levels:
            if plunge:
                lines += [f"G1 Z{_f(previous)} F{{feed}}", f"G1 Z{_f(z)} F{{plunge}}"]
            else:
                lines.append(f"G1 Z{_f(z)} F{{feed}}")
            for rho in radii:
                lines += [
                    *([f"G1 X{_f(cx + lead)} Y{_f(cy)} F{{feed}}"] if lead is not None else []),
                    f"G1 X{_f(cx + rho)} Y{_f(cy)} F{{feed}}",
                    f"G3 X{_f(cx + rho)} Y{_f(cy)} I{_f(-rho)} J0.000",
                    f"G1 X{_f(cx)} Y{_f(cy)}",
                ]
            previous = z
        lines.append(f"G0 Z{_f(top + SAFE_MM)}")
    return lines + [f"G0 Z{_f(clear)}"]


def _circles(
    centres: list[tuple[float, float]], radius: float, z: float, top: float, clear: float
) -> list[str]:
    """A chamfer mill round each centre at one depth: down in the hole, out
    to the radius, one counterclockwise circle, back to the centre."""
    lines = [f"G0 Z{_f(clear)}"]
    for cx, cy in centres:
        lines += [
            f"G0 X{_f(cx)} Y{_f(cy)}",
            f"G0 Z{_f(top + SAFE_MM)}",
            f"G1 Z{_f(z)} F{{feed}}",
            f"G1 X{_f(cx + radius)} Y{_f(cy)}",
            f"G3 X{_f(cx + radius)} Y{_f(cy)} I{_f(-radius)} J0.000",
            f"G1 X{_f(cx)} Y{_f(cy)}",
            f"G0 Z{_f(top + SAFE_MM)}",
        ]
    return lines + [f"G0 Z{_f(clear)}"]


# --- raised shapes and drop-cutter rows ----------------------------------------
#
# A shape is work standing above a raster's level: ("circle", cx, cy, radius,
# height); ("box", x0, x1, y0, y1, height); ("poly", points, height), a
# convex polygon, counterclockwise; ("ramp", x0, x1, y0, y1, axis, a, b, ha,
# hb), a box whose height runs linearly along X (axis 0) or Y (axis 1) from
# ha at a to hb at b, level beyond them. A cutter of radius r at (x, y)
# stands on the highest shape its footprint covers; a shape at the section's
# stock top is uncut stock, hopped over in the air.


def _poly(points: list[tuple[float, float]], height: float) -> tuple:
    area = sum(
        points[k][0] * points[(k + 1) % len(points)][1] - points[(k + 1) % len(points)][0] * points[k][1]
        for k in range(len(points))
    )
    return ("poly", tuple(points if area > 0 else points[::-1]), height)


def _clip(points: list[tuple[float, float]], axis: int, value: float, keep_below: bool) -> list[tuple[float, float]]:
    """``points`` (a convex polygon) cut by the line coordinate ``axis`` =
    ``value``, the side below it (or above) kept."""

    def inside(p):
        return p[axis] <= value if keep_below else p[axis] >= value

    out: list[tuple[float, float]] = []
    for k, p in enumerate(points):
        q = points[(k + 1) % len(points)]
        if inside(p):
            out.append(p)
        if inside(p) != inside(q):
            t = (value - p[axis]) / (q[axis] - p[axis])
            out.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
    return out


def _poly_distance(points: tuple, x: float, y: float) -> float:
    inside = True
    best = math.inf
    for k, (ax, ay) in enumerate(points):
        bx, by = points[(k + 1) % len(points)]
        ex, ey = bx - ax, by - ay
        if ex * (y - ay) - ey * (x - ax) < 0:
            inside = False
        t = max(0.0, min(1.0, ((x - ax) * ex + (y - ay) * ey) / (ex * ex + ey * ey)))
        best = min(best, math.hypot(x - ax - t * ex, y - ay - t * ey))
    return 0.0 if inside else best


def _covers(shape: tuple, x: float, y: float, r: float) -> float | None:
    """The highest point of ``shape`` under a cutter of radius ``r`` at
    (``x``, ``y``), or None where the footprint misses it."""
    kind = shape[0]
    if kind == "circle":
        _k, cx, cy, radius, height = shape
        return height if math.hypot(x - cx, y - cy) < radius + r - 1e-9 else None
    if kind == "box":
        _k, bx0, bx1, by0, by1, height = shape
        return height if math.hypot(max(bx0 - x, 0.0, x - bx1), max(by0 - y, 0.0, y - by1)) < r - 1e-9 else None
    if kind == "poly":
        _k, points, height = shape
        return height if _poly_distance(points, x, y) < r - 1e-9 else None
    _k, bx0, bx1, by0, by1, axis, a, b, ha, hb = shape
    if axis == 0:
        across, along, lo_b, hi_b = max(by0 - y, 0.0, y - by1), x, bx0, bx1
    else:
        across, along, lo_b, hi_b = max(bx0 - x, 0.0, x - bx1), y, by0, by1
    if across >= r - 1e-9:
        return None
    half = math.sqrt(r * r - across * across)
    lo, hi = max(lo_b, along - half), min(hi_b, along + half)
    if lo > hi:
        return None

    def h(at: float) -> float:
        return ha + (hb - ha) * min(1.0, max(0.0, (at - a) / (b - a)))

    return max(h(lo), h(hi))


def _ride(shapes: list[tuple], x: float, y: float, r: float, level: float) -> float:
    z = level
    for shape in shapes:
        top = _covers(shape, x, y, r)
        if top is not None:
            z = max(z, top)
    return z


def _walls(shapes: list[tuple], r: float, axis: int) -> list[float]:
    """Row stations along coordinate ``axis`` that run a cutter tangent to a
    shape's straight edge parallel to the rows."""
    out: list[float] = []
    for shape in shapes:
        if shape[0] in ("box", "ramp"):
            lo, hi = (shape[1], shape[2]) if axis == 0 else (shape[3], shape[4])
            out += [lo - r, hi + r]
        elif shape[0] == "poly":
            for point in shape[1]:
                out += [point[axis] - r, point[axis] + r]
    return out


def _rows(lo: float, hi: float, step: float, must: list[float] = ()) -> list[float]:
    """Row stations from ``lo`` to ``hi`` no further apart than ``step``,
    through every ``must`` station inside the span."""
    if hi < lo - 1e-9:
        raise ValueError(f"rows from {lo:.3f} to {hi:.3f}: the region is narrower than the cutter")
    fixed = sorted({round(v, 4) for v in (lo, hi, *must) if lo - 1e-9 <= v <= hi + 1e-9})
    out = [fixed[0]]
    for a, b in zip(fixed, fixed[1:]):
        out += _stations(a, b, step)[1:]
    return out


# A ride change over this between two samples is a wall (bisected); under
# it, a slope (followed).
STEP_MM = 0.25


def _drop_row(
    shapes: list[tuple], a: float, b: float, s: float, r: float, level: float, along: int
) -> list[tuple[float, float]]:
    """(u, z) nodes of a row along coordinate ``along`` from ``a`` to ``b``
    at the other coordinate ``s``: the cutter at ``level`` except where a
    shape holds it up; each wall located to EDGE_TOL_MM by bisection."""

    def ride(u: float) -> float:
        return _ride(shapes, *((u, s) if along == 0 else (s, u)), r, level)

    n = max(1, math.ceil(abs(b - a) / SAMPLE_MM))
    us = [a + (b - a) * k / n for k in range(n + 1)]
    zs = [ride(u) for u in us]
    nodes = [(us[0], zs[0])]
    for k in range(1, len(us)):
        za, zb = zs[k - 1], zs[k]
        if abs(za - zb) > STEP_MM:
            lo, hi = us[k - 1], us[k]
            while abs(hi - lo) > EDGE_TOL_MM:
                mid = (lo + hi) / 2
                if abs(ride(mid) - za) < 1e-6:
                    lo = mid
                else:
                    hi = mid
            if zb > za:  # rising: along at the low height to the wall, then up
                nodes += [(lo, za), (lo, zb)]
            else:  # falling: along at the high height past the wall, then down
                nodes += [(hi, za), (hi, zb)]
        nodes.append((us[k], zb))
    merged = [nodes[0]]
    for node in nodes[1:]:
        if len(merged) >= 2:
            (pu, pz), (qu, qz) = merged[-2], merged[-1]
            if abs((qu - pu) * (node[1] - pz) - (qz - pz) * (node[0] - pu)) < 1e-6:
                merged[-1] = node
                continue
        merged.append(node)
    return merged


def _drop_raster(
    shapes: list[tuple],
    a0: float,
    a1: float,
    stations: Any,
    levels: list[float],
    r: float,
    top: float,
    clear: float,
    along: str = "X",
    hop_to: float | None = None,
) -> list[str]:
    """Zigzag rows along ``along`` from ``a0`` (beside the stock) to ``a1``
    and back, one row per station (a list, or a function of the level), at
    each level, the cutter riding over the raised shapes. Uncut stock (a
    shape at ``top``, or a kept feature given at ``top``) is hopped over: G0
    up (to ``hop_to``, if something standing over the stock top lies in the
    rows: a clamp's stud), across, G0 back down to the stock top and G1 down
    a level deep. Every move straight down runs at the plunge feed, every
    other cut at the feed."""
    axis = 0 if along == "X" else 1
    u, v = ("X", "Y") if axis == 0 else ("Y", "X")
    hop = top - 0.01
    lines = [f"G0 Z{_f(clear)}"]
    rate = ["feed"]

    def cut(words: str, down: bool = False) -> None:
        want = "plunge" if down else "feed"
        lines.append(f"G1 {words}" + (f" F{{{want}}}" if rate[0] != want else ""))
        rate[0] = want

    for level in levels:
        rows = stations(level) if callable(stations) else stations
        forward = True
        z_now = 0.0
        for k, s in enumerate(rows):
            a, b = (a0, a1) if forward else (a1, a0)
            nodes = _drop_row(shapes, a, b, s, r, level, axis)
            z0 = nodes[0][1]
            if k == 0:
                lines += [f"G0 {u}{_f(a)} {v}{_f(s)}", f"G0 Z{_f(top + SAFE_MM)}"]
                rate[0] = ""
                cut(f"Z{_f(z0)}", down=True)
            else:
                if z0 > z_now:
                    cut(f"Z{_f(z0)}")
                cut(f"{v}{_f(s)}")
                if z0 < z_now:
                    cut(f"Z{_f(z0)}", down=True)
            hopping = False
            pu_now, z_last = a, z0
            for pu, pz in nodes[1:]:
                if pz >= hop:
                    if not hopping:
                        lines.append(f"G0 Z{_f(top + SAFE_MM if hop_to is None else hop_to)}")
                        hopping = True
                    pu_now = pu
                    continue
                if hopping:
                    lines.append(f"G0 {u}{_f(pu)}")
                    if hop_to is not None:
                        lines.append(f"G0 Z{_f(top + SAFE_MM)}")
                    cut(f"Z{_f(pz)}", down=True)
                    hopping = False
                else:
                    cut(f"{u}{_f(pu)} Z{_f(pz)}", down=abs(pu - pu_now) < 1e-9 and pz < z_last)
                pu_now, z_last = pu, pz
            if hopping:
                raise ValueError(f"a row at {v}{s:.3f} ends on uncut stock")
            z_now = nodes[-1][1]
            forward = not forward
        lines.append(f"G0 Z{_f(top + SAFE_MM)}")
    return lines + [f"G0 Z{_f(clear)}"]


def _edge_rows(
    shapes: list[tuple],
    run: float,
    stations: list[float],
    levels: list[float],
    r: float,
    top: float,
    clear: float,
    along: str = "Y",
) -> list[str]:
    """Rows along ``along`` from -``run`` to ``run`` (beside the stock on
    either side), one per station in the order given, at each level, none
    entering stock from above: a row the raised shapes leave free is cut
    whole, zigzag, the step to the next made at its end in the air; a run of
    rows a shape stands in is cut from one side, each row in from the free
    edge to where the cutter meets the shape (or to the middle) and fed back
    out along it, then the same rows from the other side, G0 over the top
    and down in the air beside the stock between the two. No row hops a
    shape or plunges into stock; each meets only the strip its station steps
    into when no row of a side reaches nearer the middle than the row before
    it on that side (the caller orders the stations so). Every move straight
    down runs at the plunge feed, every other cut at the feed."""
    axis = 0 if along == "X" else 1
    u, v = ("X", "Y") if axis == 0 else ("Y", "X")
    up = top + SAFE_MM
    lines = [f"G0 Z{_f(clear)}"]
    rate = [""]
    at = [math.nan]

    def cut(words: str, down: bool = False) -> None:
        want = "plunge" if down else "feed"
        lines.append(f"G1 {words}" + (f" F{{{want}}}" if rate[0] != want else ""))
        rate[0] = want

    def step(s: float) -> None:
        """Along the free edge (in the air) to station ``s``."""
        if _f(s) != _f(at[0]):
            cut(f"{v}{_f(s)}")
        at[0] = s

    def free(s: float, level: float) -> bool:
        return all(abs(pz - level) < 1e-9 for _pu, pz in _drop_row(shapes, -run, run, s, r, level, axis))

    def reach(s: float, edge: float, level: float) -> float:
        """Where a row in from ``edge`` at station ``s`` stops: the cutter's
        last point at ``level`` before a shape lifts it, else the middle."""
        nodes = _drop_row(shapes, edge, 0.0, s, r, level, axis)
        if nodes[0][1] > level + 1e-9:
            raise ValueError(f"a row at {v}{s:.3f} starts on a shape at its free edge")
        stop = nodes[0][0]
        for pu, pz in nodes[1:]:
            if pz > level + 1e-9:
                break
            stop = pu
        return stop

    for level in levels:
        side = -1.0
        lines += [f"G0 {v}{_f(stations[0])} {u}{_f(side * run)}", f"G0 Z{_f(up)}"]
        rate[0], at[0] = "", stations[0]
        cut(f"Z{_f(level)}", down=True)
        k = 0
        while k < len(stations):
            if free(stations[k], level):
                step(stations[k])
                cut(f"{u}{_f(-side * run)}")
                side = -side
                k += 1
                continue
            block = [stations[k]]
            while k + len(block) < len(stations) and not free(stations[k + len(block)], level):
                block.append(stations[k + len(block)])
            for n, edge in enumerate((side * run, -side * run)):
                if n:
                    lines += [f"G0 Z{_f(up)}", f"G0 {v}{_f(block[0])} {u}{_f(edge)}"]
                    at[0] = block[0]
                    cut(f"Z{_f(level)}", down=True)
                for b in block:
                    step(b)
                    cut(f"{u}{_f(reach(b, edge, level))}")
                    cut(f"{u}{_f(edge)}")
            side = -side
            k += len(block)
        lines.append(f"G0 Z{_f(up)}")
    return lines + [f"G0 Z{_f(clear)}"]


# --- frames --------------------------------------------------------------------
#
# Every program runs in its own setup's frame (the module docstring); the
# recipe maps model points into them itself. The Job's model is the welded
# frame as the model places it: the as-machined report does not cover a
# weldment (AS_MACHINED_NOT_COVERED), and no operation selects geometry.


def context(
    features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str
) -> dict[str, Any]:
    p = plan["parameters"]
    fe = features["features"]

    # --- the part (model mm: X long, Y up, Z front-to-back, +Z rear) ---
    top_y = fe["top"]["plane"]["value"]
    height = fe["underside"]["grip_nominal"]
    under_y = top_y - height
    rails, west, crossbar, hub = fe["rails"], fe["west_rail"], fe["crossbar"], fe["hub"]
    pocket = rails["pocket_nominal"]
    web = rails["web_nominal"]
    rail_w = rails["flange_width_nominal"]
    side_w = west["flange_width_nominal"]
    if not math.isclose(west["web_nominal"], web, abs_tol=1e-6):
        raise ValueError("the side rails' web is not the front and rear rails'")
    sockets = fe["sockets"]
    col_x, col_z = sockets["at"][0], sockets["at"][2]
    boss_r = fe["boss_pieces"]["bar_dia"] / 2
    boss_top_y = fe["boss_tops"]["plane"]["value"]
    boss_bottom_y = boss_top_y - fe["boss_tops"]["overall_ref"]
    socket_r = sockets["dia_ref"] / 2
    mouth = sockets["mouth_chamfer_nominal"]
    recess = fe["cap_recesses"]
    recess_r = recess["dia_nominal"] / 2
    # The drawing's depth is .642 +.010/-0, its nominal the lower limit; the
    # file cuts to the band's middle so the Z axis's error stays inside it.
    recess_floor_y = boss_top_y - sum(recess["depth"]) / 2
    relief_z = col_z - fe["keeper_reliefs"]["from_socket_nominal"]
    land = rails["land_x_ref"]
    bar_x = fe["hanger_holes"]["x_ref"]
    bar_half = crossbar["width_nominal"] / 2
    crossbar_web_half = crossbar["web_nominal"] / 2
    pocket_end_z = crossbar["pocket_length_nominal"] / 2
    rail_inner_z = col_z - rail_w / 2
    gusset = crossbar["gusset_nominal"]
    gusset_z0 = rail_inner_z - gusset
    tongue_end_z = rail_inner_z + crossbar["tongue_ref"]
    if not math.isclose(crossbar["plan_width_ref"] / 2, bar_half + gusset, abs_tol=0.01):
        raise ValueError("the gussets' tips are not the crossbar's plan width")
    east = fe["east_rail"]
    east_inner_x, east_boss_x = east["extent_x"][1], east["extent_x"][0]
    east_w = east_inner_x - east_boss_x
    hub_bottom_y = east["extent_y"][0]
    goose = fe["gooseneck"]
    goose_x, goose_z = goose["at"][0], goose["at"][2]
    if not math.isclose(goose_x, -col_x, abs_tol=1e-6):
        raise ValueError("the gooseneck is off the east column")
    from_inner = east_inner_x - goose_x  # the bore's axis in from the inner face
    rib_half = hub["rib_width_nominal"] / 2
    boss_band_half = fe["set_boss"]["width_nominal"] / 2
    hub_r = hub["dia_nominal"] / 2
    plate_half = hub["gusset_t_nominal"] / 2
    plate_full = hub["gusset_full_half_ref"]
    plate_end = hub["gusset_span_nominal"] / 2
    spot_face = fe["set_spot"]
    spot_face_r = spot_face["dia_nominal"] / 2
    spot_face_depth = east_inner_x - spot_face["at"][0]  # its floor from the inner face
    set_y = fe["set_tap"]["at"][1]
    hanger, reams, knockouts = fe["hanger_holes"], fe["dowel_reams"], fe["knockouts"]
    # Each pair's E hole (and its ream) at its own station from the front
    # socket row: the knife stations are not symmetric (rear +3.5491,
    # front -3.5560 about the pattern's centre).
    hole_zs = {"rear": -col_z + hanger["rear_station_ref"], "front": -col_z + hanger["front_station_ref"]}
    if not math.isclose(hole_zs["rear"], hanger["at"][2], abs_tol=1e-3):
        raise ValueError("the rear E hole's station is not the model's")
    ream_x = reams["at"][0]
    cbore = fe["cross_counterbores"]
    cbore_r = cbore["dia_nominal"] / 2
    cbore_floor = cbore["floor_from_axis_nominal"]
    cross_y = cbore["at"][1]

    # --- blanks, allowances ---
    bar_h = p["bar_height_mm"]
    at, au, fa = p["top_allowance_mm"], p["underside_allowance_mm"], p["finish_allowance_mm"]
    hpw = height + at + au  # rails, west rail and crossbar before welding
    _agree(plan, "preweld_height_mm", hpw)
    top_pw_y = top_y + at  # the pre-weld top, model y
    under_pw_y = under_y - au
    east_pw = top_pw_y - hub_bottom_y  # the east rail before welding, hub to top
    _agree(plan, "east_preweld_height_mm", east_pw)
    flange_under = au + pocket  # the flange's underside above the pre-weld underside
    flange_pw = hpw - flange_under  # the flange's height before welding
    rail_len, side_len, cb_len = p["rail_blank_length_mm"], p["side_blank_length_mm"], p["crossbar_blank_length_mm"]
    cb_blank_w, east_blank_w = p["crossbar_blank_width_mm"], p["east_blank_width_mm"]
    west_blank_w = p["west_blank_width_mm"]
    east_trim = (east_blank_w - east_w) / 2
    _agree(plan, "east_trim_mm", east_trim)
    rebate_side = (side_w - web) / 2
    rebate_rail = (rail_w - web) / 2
    lift, margin = p["keep_lift_mm"], p["boss_margin_mm"]
    ovh = p["face_overhang_mm"]
    through = p["through_mm"]
    face_step, face_level = p["face_stepover_mm"], p["face_level_max_mm"]
    rebate_level, bore_level = p["rebate_level_max_mm"], p["bore_level_max_mm"]

    # --- tools ---
    names = {tool["id"]: tool["name"] for tool in plan["tools"]}
    numbers = {t["id"]: n for n, t in enumerate((x for x in plan["tools"] if x["id"] in CAM_TOOLS), 1)}
    if missing := sorted(set(CAM_TOOLS) - set(numbers)):
        raise ValueError(f"plan tools lack {missing}")

    def dia(key: str) -> float:
        return _shop_tool(plan, shop, key)["diameter_mm"]

    r12, r38, r14, rb = dia("em-half") / 2, dia("em-3-8") / 2, dia("em-quarter") / 2, dia("ball") / 2
    root_band = rails["root_r"]
    if not root_band[0] <= rb <= root_band[1]:
        raise ValueError(f"the ball's radius {rb:.3f} is outside the root's band {root_band}")
    if not fe["sockets"]["mouth_chamfer"][0] <= mouth <= fe["sockets"]["mouth_chamfer"][1]:
        raise ValueError("the mouth chamfer is outside its band")
    _agree(plan, "slot_depth_mm", crossbar["tongue_ref"] + p["slot_clear_mm"])
    shapes_of = {
        "em-half": ("endmill", 4),
        "ball": ("ballend", 2),
        "em-3-8": ("endmill", 3),
        "em-quarter": ("endmill", 3),
        "em-5-16": ("endmill", 2),
        "chamfer": ("chamfer", 2),
        "reamer": ("reamer", None),
    }
    fraction = p["plunge_feed_fraction"]

    def tool(key: str, cut: str) -> dict[str, Any]:
        rpm, feed = _setting(plan, shop, cut)
        if key == "spot":
            d, shape, extra = CENTRE_DRILL["body_mm"], "drill", {"tip_angle": CENTRE_DRILL["point_deg"]}
        elif key in shapes_of:
            d, (shape, flutes) = dia(key), shapes_of[key]
            extra = {} if flutes is None else {"flutes": flutes}
            stated = _cut(plan, cut, "cutter_dia_mm")
            if not math.isclose(stated, d, abs_tol=1e-6):
                raise ValueError(f"'{cut}' cutter Ø{stated}, the {key} is Ø{d}")
        else:
            d, shape, extra = dia(key), "drill", {"tip_angle": DRILL_POINT_DEG}
        plunge = feed * fraction if shape in ("endmill", "ballend", "chamfer") else feed
        return {"tool": key, "rpm": rpm, "feed": feed, "plunge": plunge, "dia": d, "shape": shape, **extra}

    spot_dia = p["spot_dia_mm"]
    spot_depth = _spot_depth(spot_dia)

    programs: dict[str, list[dict[str, Any]]] = {}
    # The 1/2 in end mill's feed where it cuts full width: file 09's setting.
    full_width_feed = _setting(plan, shop, "side rails outer")[1]

    def section(program: str, key: str, cut: str, top: float, ops: list, stock, holes=None, keep=None, pecks=None,
                engage=None, holder=None, over=None) -> None:
        """``keep``: the features the part keeps within this section's reach
        (``_gcode.check_keep_out`` shapes), each named, declared from the
        export apart from the shapes the rasters ride. ``pecks``: a pecked
        drill's ``_gcode.check_pecks`` arguments. ``engage``: for an end
        mill whose ``stock`` (with these ``tops``, what earlier files took
        off it) is the stock it meets, ``_gcode.check_engagement``'s further
        arguments: every pass after a level's opening one meets at most the
        plan's declared radial width for ``cut``. ``holder``: "er16" for a
        drill in the ER16 collet, else its usual holder. ``over``: for a
        drill whose ``top`` is the floor it starts from (a counterbore's, a
        cope's), the stock its chuck stays above (default ``top``). A section
        of the 1/2 in end mill at its side-milling feed runs every move wider
        than ``cut`` declares at the feed of the files that cut full width
        (the plan declares those moves as their own cut)."""
        cutter = tool(key, cut)
        wide = None
        if engage is not None:
            engage = {"cell": LEVEL_CELL_MM, "cuts": _declared(plan, cut), **engage}
        if key == "em-half" and cutter["feed"] > full_width_feed:
            wide = full_width_feed
            engage = {**engage, "opening_radial": None, "wide_feed": wide, "rate": WIDE_TRAVEL_MM}
        programs.setdefault(program, []).append(
            {**cutter, "wide": wide, "label": cut, "top": top, "ops": ops, "stock": stock, "holes": holes, "keep": keep, "pecks": pecks,
             "engage": engage, "holder": holder, "over": over}
        )

    def face_rows(lo: float, hi: float, r: float, must=()) -> list[float]:
        """Facing rows over [lo, hi], the cutter overhanging both edges."""
        return _rows(lo + r - ovh, hi - r + ovh, face_step, must)

    BIG = 1000.0

    # --- 01: rails and crossbar tops (upright in the vise, Y0 the fixed jaw) ---
    name = "fr-top-frame-01-bars-top"
    run_x = rail_len / 2 + r12 + APPROACH_MM
    width_01 = 2 * rail_w + cb_blank_w
    top = bar_h
    section(name, "em-half", "bars top", top, [[
        "bars_face", "face the rails and crossbar to the pre-weld height",
        _drop_raster([], -run_x, run_x, face_rows(-width_01, 0.0, r12), _levels(bar_h, hpw, face_level), r12, top, top + CLEAR_MM),
    ]], ((-rail_len / 2, rail_len / 2), (-width_01, 0.0), (0.0, bar_h)), engage={})

    # --- 02, 03: the rails on their sides, undersides meeting at Y = -hpw ---
    wall_b = -flange_pw  # rail B's flange underside (its top on the fixed jaw)
    wall_a = -hpw - flange_under  # rail A's
    floor_r = rail_w - rebate_rail
    rail_rows_must = [wall_a + rb + r12, wall_b - rb - r12]
    stock_rails = ((-rail_len / 2, rail_len / 2), (-2 * hpw, 0.0), (0.0, rail_w))
    root_a = ("box", -BIG, BIG, wall_a, wall_a + rb, floor_r + rb)
    root_b = ("box", -BIG, BIG, wall_b - rb, wall_b, floor_r + rb)
    rows_r = _rows(wall_a + r12, wall_b - r12, face_step, rail_rows_must)
    levels_r = _levels(rail_w, floor_r, rebate_level)
    run_b = rail_len / 2 + rb + APPROACH_MM
    name = "fr-top-frame-02-rails-outer"
    section(name, "em-half", "rails outer", rail_w, [[
        "rails_outer", "rebate both rails' outer sides",
        _drop_raster([root_a, root_b], -run_x, run_x, rows_r, levels_r, r12, rail_w, rail_w + CLEAR_MM),
    ]], stock_rails, engage={})
    section(name, "ball", "rails outer root", rail_w, [[
        "rails_outer_root", "round the rebates' roots",
        _line_x(-run_b, run_b, wall_a + rb, floor_r, rail_w, rail_w + CLEAR_MM)
        + _line_x(run_b, -run_b, wall_b - rb, floor_r, rail_w, rail_w + CLEAR_MM),
    ]], stock_rails)

    # Inner sides: X is model -X for both rails; the crossbar's land stays
    # whole but for the slot its tongue tucks into.
    land_x = (-land[1], -land[0])
    slot_x = (-(bar_x + bar_half) - p["slot_clear_mm"], -(bar_x - bar_half) + p["slot_clear_mm"])
    slot_floor = rail_w - p["slot_depth_mm"]
    inner_shapes = [
        ("box", land_x[0], slot_x[0], wall_a, wall_b, rail_w),
        ("box", slot_x[1], land_x[1], wall_a, wall_b, rail_w),
        ("box", slot_x[0], slot_x[1], wall_a, wall_b, slot_floor),
        *[("box", lo, hi, *band, floor_r + rb)
          for lo, hi in ((-BIG, land_x[0]), (land_x[1], BIG))
          for band in ((wall_a, wall_a + rb), (wall_b - rb, wall_b))],
    ]
    keep_03 = {"boxes": [
        {"name": "the crossbar land", "x": (land_x[0], slot_x[0]), "y": (wall_a, wall_b), "z_top": _r(rail_w)},
        {"name": "the crossbar land", "x": (slot_x[1], land_x[1]), "y": (wall_a, wall_b), "z_top": _r(rail_w)},
        {"name": "the tongue's slot floor", "x": slot_x, "y": (wall_a, wall_b), "z_top": _r(slot_floor)},
    ]}
    name = "fr-top-frame-03-rails-inner"
    section(name, "em-half", "rails inner", rail_w, [[
        "rails_inner", "rebate both rails' inner sides, the land whole but for the tongue's slot",
        _drop_raster(inner_shapes, -run_x, run_x, rows_r, levels_r, r12, rail_w, rail_w + CLEAR_MM),
    ]], stock_rails, keep=keep_03, engage={})
    # The end mill leaves its R.25 at the land's faces, full depth: the
    # ball takes it down in levels no deeper than its cut before each root.
    corner_levels_r = _levels(rail_w, floor_r + rb, _cut(plan, "rails inner root", "axial_doc_mm"))
    root_lines: list[str] = []
    for y in (wall_a + rb, wall_b - rb):
        for stop, side in ((land_x[0], -1.0), (land_x[1], 1.0)):
            root_lines += _corner(stop, side, y, corner_levels_r, rail_w, rail_w + CLEAR_MM, r12, rb)
        root_lines += _line_x(-run_b, land_x[0] - rb, y, floor_r, rail_w, rail_w + CLEAR_MM)
        root_lines += _line_x(run_b, land_x[1] + rb, y, floor_r, rail_w, rail_w + CLEAR_MM)
    section(name, "ball", "rails inner root", rail_w, [["rails_inner_root", "round the inner rebates' roots", root_lines]], stock_rails,
            keep=keep_03)

    # --- 04: one rail upright, one end out: the cope to its corner boss ---
    cope_final = boss_r - r38
    cope_radii = [cope_final - p["cope_step_mm"], cope_final]

    def cope_reach(end_gap: float) -> None:
        if cope_radii[0] - r38 > end_gap or cope_radii[0] <= r38:
            raise ValueError("the cope's first arc leaves waste at the bar's end or crosses its centre")

    cope_reach(col_x - rail_len / 2)
    name = "fr-top-frame-04-rail-cope"
    # The 3/8 stands 6 diameters out: nowhere does it drop into stock.
    section(name, "em-3-8", "rail cope", hpw, [[
        "rail_cope", "cope the rail's end to the boss",
        _cope((col_x, -rail_w / 2), cope_radii, _levels(hpw, -through, p["cope_level_max_mm"]), hpw, hpw + CLEAR_MM),
    ]], ((-rail_len / 2, rail_len / 2), (-rail_w, 0.0), (0.0, hpw)), engage={"max_plunge": 0.0})

    # --- 05: the side rails upright, the east rail's inner face on the fixed jaw ---
    name = "fr-top-frame-05-side-rails-top"
    run_s = side_len / 2 + r12 + APPROACH_MM
    width_05 = east_blank_w + west_blank_w
    east_box = ("box", -BIG, BIG, -east_blank_w, 0.0, east_pw)
    stock_05 = ((-side_len / 2, side_len / 2), (-width_05, 0.0), (0.0, bar_h))
    section(name, "em-half", "side rails top", bar_h, [[
        "side_face", "face both side rails to their pre-weld heights",
        _drop_raster([east_box], -run_s, run_s, face_rows(-width_05, 0.0, r12, _walls([east_box], r12, 1)),
                     _levels(bar_h, hpw, face_level), r12, bar_h, bar_h + CLEAR_MM),
    ]], stock_05, engage={})

    # --- 06: both on their sides, inner faces up. West top on the fixed jaw,
    # the east's hub layer against the west's underside. X model Z. ---
    east_top_y = -hpw - east_pw  # the east's top, on the moving jaw
    east_under_y = -hpw - (east_pw - hpw)  # the east's rail underside
    east_wall = east_top_y + flange_pw
    west_wall = -flange_pw
    east_face = east_blank_w - east_trim
    _agree(plan, "east_faced_width_mm", east_face)
    floor_we = west_blank_w - rebate_side  # the west's web face above its outer side
    floor_ee = east_face - rebate_side
    rib = (goose_z - rib_half, goose_z + rib_half)
    west_rows = _rows(-hpw + r12 + p["west_rebate_margin_mm"], west_wall - r12, face_step, [west_wall - rb - r12])
    east_rows = _rows(east_wall + r12, east_under_y - r12, face_step, [east_wall + rb + r12])
    stock_06 = ((-side_len / 2, side_len / 2), (east_top_y, 0.0), (0.0, bar_h))
    name = "fr-top-frame-06-side-rails-inner"
    inner_lines = _drop_raster([], -run_s, run_s, face_rows(east_top_y, -hpw, r12), _levels(east_blank_w, east_face, face_level),
                               r12, east_blank_w, east_blank_w + CLEAR_MM)
    # The rib keeps the face the first raster cut: the rebate hops it.
    inner_lines += _drop_raster(
        [("box", rib[0], rib[1], -BIG, BIG, east_blank_w), ("box", -BIG, BIG, east_wall, east_wall + rb, floor_ee + rb)],
        -run_s, run_s, east_rows, _levels(east_face, floor_ee, rebate_level), r12, east_blank_w, east_blank_w + CLEAR_MM)
    inner_lines += _drop_raster(
        [("box", -BIG, BIG, west_wall - rb, west_wall, floor_we + rb)],
        -run_s, run_s, west_rows, _levels(west_blank_w, floor_we, rebate_level), r12, east_blank_w, east_blank_w + CLEAR_MM)
    keep_06 = {"boxes": [{"name": "the hub rib", "x": rib, "y": (east_top_y, -hpw), "z_top": _r(east_face)}]}
    section(name, "em-half", "side rails inner", east_blank_w, [
        ["side_inner", "face the east rail's inner side, rebate both inner sides", inner_lines]], stock_06, keep=keep_06,
        engage={"tops": [{"x": (-side_len / 2, side_len / 2), "y": (-hpw, 0.0), "z_top": west_blank_w}]})
    run_bs = side_len / 2 + rb + APPROACH_MM
    side_root = _line_x(-run_bs, run_bs, west_wall - rb, floor_we, east_face, east_face + CLEAR_MM)
    # The rib's faces keep the end mill's R.25, full depth (as file 03's land).
    for stop, side in ((rib[0], -1.0), (rib[1], 1.0)):
        side_root += _corner(stop, side, east_wall + rb, _levels(east_face, floor_ee + rb, _cut(plan, "side rails inner root", "axial_doc_mm")),
                             east_face, east_face + CLEAR_MM, r12, rb)
    side_root += _line_x(-run_bs, rib[0] - rb, east_wall + rb, floor_ee, east_face, east_face + CLEAR_MM)
    side_root += _line_x(run_bs, rib[1] + rb, east_wall + rb, floor_ee, east_face, east_face + CLEAR_MM)
    section(name, "ball", "side rails inner root", east_face, [["side_inner_root", "round the inner rebates' roots", side_root]], stock_06,
            keep=keep_06)

    # --- 07: both upright again, the east's faced inner side on the fixed
    # jaw, the west's inner side against the east: both rails' copes ---
    cope_reach(col_z - side_len / 2)
    west_axis_y = -east_face - from_inner
    east_axis_y = -from_inner
    cope_lines: list[str] = []
    cope_levels = _levels(east_pw, -through, p["cope_level_max_mm"])
    for cy in (east_axis_y, west_axis_y):
        for cx in (col_z, -col_z):
            cope_lines += _cope((cx, cy), cope_radii, cope_levels, east_pw, east_pw + CLEAR_MM)
    name = "fr-top-frame-07-side-rails-copes"
    section(name, "em-3-8", "side rails copes", east_pw, [["side_copes", "cope both side rails' ends", cope_lines]],
            ((-side_len / 2, side_len / 2), (-east_face - west_blank_w, 0.0), (0.0, east_pw)), engage={"max_plunge": 0.0})

    # --- 08: the east rail alone, underside up, its inner face on the fixed
    # jaw: the hub layer down to the rail's underside, round the barrel and
    # the plate. X model -Z, Y model X less the inner face's. ---
    hub_z = east_pw
    under_z = top_pw_y - under_y  # the finished underside, above the top face
    gx, gy = -goose_z, -from_inner
    hub_shapes = [
        ("circle", gx, gy, hub_r, hub_z),
        ("box", gx - plate_full, gx + plate_full, gy - plate_half, gy + plate_half, hub_z),
        ("ramp", gx + plate_full, gx + plate_end, gy - plate_half, gy + plate_half, 0, gx + plate_full, gx + plate_end, hub_z, under_z),
        ("ramp", gx - plate_end, gx - plate_full, gy - plate_half, gy + plate_half, 0, gx - plate_full, gx - plate_end, hub_z, under_z),
    ]
    name = "fr-top-frame-08-east-hub"
    section(name, "em-half", "east hub", hub_z, [[
        "hub", "mill the hub layer round the barrel and the plate",
        _drop_raster(hub_shapes, -run_s, run_s, face_rows(-east_face, 0.0, r12, _walls(hub_shapes, r12, 1)),
                     _levels(hub_z, hpw, p["hub_level_max_mm"]), r12, hub_z, hub_z + CLEAR_MM),
    ]], ((-side_len / 2, side_len / 2), (-east_face, 0.0), (0.0, hub_z)), keep={
        "circles": [{"name": "the hub barrel", "centre": [gx, gy], "radius": hub_r, "z_top": _r(hub_z)}],
        "boxes": [{"name": "the hub plate", "x": (gx - plate_full, gx + plate_full), "y": (gy - plate_half, gy + plate_half),
                   "z_top": _r(hub_z)}],
    }, engage={})

    # --- 09: both on their sides, outer faces up (as 06, turned over about
    # the bars' length: X model -Z) ---
    boss_face = east_w  # the set-screw boss's face above the east's inner side
    rail_face = side_w
    floor_out = side_w - rebate_side
    band = (-goose_z - boss_band_half, -goose_z + boss_band_half)
    rib9 = (-goose_z - rib_half, -goose_z + rib_half)
    stock_09 = ((-side_len / 2, side_len / 2), (east_top_y, 0.0), (0.0, east_face))
    east_all = face_rows(east_top_y, -hpw, r12)
    boss_box = ("box", band[0], band[1], east_top_y, east_under_y, boss_face)
    outer_lines = _drop_raster([], -run_s, run_s, east_all, _levels(east_face, boss_face, face_level), r12, east_face, east_face + CLEAR_MM)
    outer_lines += _drop_raster([boss_box], -run_s, run_s, face_rows(east_top_y, -hpw, r12, _walls([boss_box], r12, 1)),
                                _levels(boss_face, rail_face, face_level), r12, east_face, east_face + CLEAR_MM)
    outer_lines += _drop_raster([], -run_s, run_s, face_rows(-hpw, 0.0, r12), _levels(west_blank_w, rail_face, face_level),
                                r12, east_face, east_face + CLEAR_MM)
    # The rib and the set-screw boss on it keep the faces the rasters above
    # cut (the boss stands proud of the rail face): the rebate hops both.
    outer_lines += _drop_raster(
        [("box", rib9[0], rib9[1], -BIG, BIG, east_face), ("box", band[0], band[1], east_top_y, east_under_y, east_face),
         ("box", -BIG, BIG, east_wall, east_wall + rb, floor_out + rb)],
        -run_s, run_s, east_rows, _levels(rail_face, floor_out, rebate_level), r12, east_face, east_face + CLEAR_MM)
    outer_lines += _drop_raster(
        [("box", -BIG, BIG, west_wall - rb, west_wall, floor_out + rb)],
        -run_s, run_s, west_rows, _levels(rail_face, floor_out, rebate_level), r12, east_face, east_face + CLEAR_MM)
    name = "fr-top-frame-09-side-rails-outer"
    keep_09 = {"boxes": [
        {"name": "the hub rib", "x": rib9, "y": (east_top_y, -hpw), "z_top": _r(rail_face)},
        {"name": "the set-screw boss", "x": band, "y": (east_top_y, east_under_y), "z_top": _r(boss_face)},
    ]}
    section(name, "em-half", "side rails outer", east_face, [[
        "side_outer", "face both outer sides, the set-screw boss proud; rebate both", outer_lines]], stock_09, keep=keep_09, engage={"tops": [
            {"x": (-side_len / 2, side_len / 2), "y": (-hpw, 0.0), "z_top": west_blank_w},
            # File 08 left the hub layer no higher than the barrel.
            {"x": (-side_len / 2, side_len / 2), "y": (east_under_y, -hpw), "z_top": from_inner + hub_r}]})
    out_root = _line_x(-run_bs, run_bs, west_wall - rb, floor_out, east_face, east_face + CLEAR_MM)
    for stop, side in ((rib9[0], -1.0), (rib9[1], 1.0)):
        out_root += _corner(stop, side, east_wall + rb, _levels(rail_face, floor_out + rb, _cut(plan, "side rails outer root", "axial_doc_mm")),
                            east_face, east_face + CLEAR_MM, r12, rb)
    out_root += _line_x(-run_bs, rib9[0] - rb, east_wall + rb, floor_out, east_face, east_face + CLEAR_MM)
    out_root += _line_x(run_bs, rib9[1] + rb, east_wall + rb, floor_out, east_face, east_face + CLEAR_MM)
    section(name, "ball", "side rails outer root", east_face, [["side_outer_root", "round the outer rebates' roots", out_root]], stock_09,
            keep=keep_09)
    set_at = [(_r(-goose_z), _r(east_top_y + (top_pw_y - set_y)))]
    _agree(plan, "set_axis_from_pre_weld_top_mm", top_pw_y - set_y)
    section(name, "em-quarter", "set spot face", boss_face, [[
        "set_spot_face", "the spot face for the set screw",
        _bores(set_at, [spot_face_r - r14], _levels(boss_face, spot_face_depth, p["spot_face_level_mm"]),
               boss_face, east_face + CLEAR_MM, plunge=True),
    ]], stock_09)
    set_holes = {"centres": [list(c) for c in set_at]}
    section(name, "spot", "set spot", spot_face_depth, [[
        "set_spot", "spot the set-screw tap drill",
        _spot(set_at, spot_face_depth, spot_face_depth - spot_depth, east_face + CLEAR_MM),
    ]], stock_09, {**set_holes, "z_bottom": _r(spot_face_depth - spot_depth)})
    d7 = dia("drill-7")
    if not math.isclose(d7, _shop_tool(plan, shop, "tap-1-4-20")["tap_drill_mm"], abs_tol=1e-6):
        raise ValueError("the #7 is not the 1/4-20 tap's drill")
    # No bore yet (the gooseneck is drilled after welding, from the
    # sockets): the #7 goes full diameter to the bore's axis, all inside the
    # 33/64 that later crosses it.
    set_tip = from_inner - _point(d7)
    section(name, "drill-7", "set tap drill", spot_face_depth, [[
        "set_drill", "drill #7 to the gooseneck's axis",
        _pecked(set_at, spot_face_depth, set_tip, p["set_peck_mm"], east_face + CLEAR_MM),
    ]], stock_09, {**set_holes, "z_bottom": _r(set_tip)})

    import _cam_fixtures

    # The tap guide and the tap in its wrench stand under the collet face
    # over the set boss's face, E on its side on Setup 10's parallels: the
    # plan's stack.
    _agree(plan, "tap_stack_max_mm", _cam_fixtures.tap_stack_max_mm(
        shop, p["vise_bed_height_mm"] + p["outer_parallel_height_mm"] + boss_face, p["r8_collet_gauge_mm"]))

    manual = {
        "set_tap": {
            "tool": numbers["tap-guide"],
            "label": names["tap-guide"],
            "setting": "SPINDLE STAYS OFF. NEXT: 1/4-20 TAP .80 DEEP IN THE #7",
            "gcode": [
                f"G53 G0 Z{MACHINE_Z_TOP_MM:.3f}",
                f"G0 X{set_at[0][0]:.3f} Y{set_at[0][1]:.3f}",
                "(1/4-20 TAP IN THE #7 HOLE. JOG Z DOWN TO PUSH THE GUIDE POINT HOME IN THE WRENCH."
                " TAP BY HAND TO .80 BELOW THE SPOT FACE, SHORT OF THE #7'S BOTTOM. JOG Z UP CLEAR)",
                "M30",
            ],
            "at": list(set_at[0]),
        }
    }

    # --- 11: the crossbar on its side (run twice, end for end): the side
    # waste and the web pocket between the pocket's ends, no further: the
    # 6 in parallels reach past them, so after the turn CB seats on the
    # uncut side beyond them and Z0 holds (file 14 takes the waste from
    # there out, round the gussets). X model Z, Y model Y less the pre-weld
    # top, Z0 the side on the parallels. ---
    side_z = cb_blank_w / 2 + bar_half
    web_z = cb_blank_w / 2 + crossbar_web_half
    cb_wall = -flange_pw
    cb_stations = _stations(-(pocket_end_z - r12), pocket_end_z - r12, face_step)

    # Every level at the plan's declared depth or under it; the engagement
    # check holds the posted passes to it.
    cb_level = _cut(plan, "crossbar side", "axial_doc_mm")
    cb_lines = _drop_raster([], r12 + APPROACH_MM, -hpw - r12 - APPROACH_MM, cb_stations,
                            _levels(cb_blank_w, side_z, cb_level), r12, cb_blank_w, cb_blank_w + CLEAR_MM, along="Y")
    cb_lines += _drop_raster(
        [("box", -BIG, BIG, cb_wall - rb, cb_wall, web_z + rb)],
        -hpw - r12 - APPROACH_MM, cb_wall - r12, cb_stations,
        _levels(side_z, web_z, cb_level), r12, cb_blank_w, cb_blank_w + CLEAR_MM, along="Y")
    # The rows run into the flange's underside across it, leaving cusps up
    # to .02 between them: one pass along it at each level (riding the root
    # as the rows do), so the ball meets only the root.
    cb_lines += _drop_raster(
        [("box", -BIG, BIG, cb_wall - rb, cb_wall, web_z + rb)], -(pocket_end_z - r12), pocket_end_z - r12, [cb_wall - r12],
        _levels(side_z, web_z, cb_level), r12, cb_blank_w, cb_blank_w + CLEAR_MM)
    stock_11 = ((-cb_len / 2, cb_len / 2), (-hpw, 0.0), (0.0, cb_blank_w))
    name = "fr-top-frame-11-crossbar-side"
    section(name, "em-half", "crossbar side", cb_blank_w, [["crossbar_side", "the side waste and the web pocket", cb_lines]], stock_11,
            engage={})
    # The pocket's ends keep the end mill's R.25: taken down to the root's
    # top first, the root pass then plunges a root deep at the near end.
    cb_corners: list[str] = []
    for stop, side in ((-pocket_end_z, 1.0), (pocket_end_z, -1.0)):
        cb_corners += _corner(stop, side, cb_wall - rb, _levels(side_z, web_z + rb, _cut(plan, "crossbar root", "axial_doc_mm")),
                              cb_blank_w, cb_blank_w + CLEAR_MM, r12, rb)
    section(name, "ball", "crossbar root", cb_blank_w, [[
        "crossbar_root", "round the pocket's root",
        cb_corners
        + _line_x(-(pocket_end_z - rb), pocket_end_z - rb, cb_wall - rb, web_z, cb_blank_w, cb_blank_w + CLEAR_MM, plunge=True),
    ]], stock_11)

    # --- 14: the crossbar upright on the table: both ends round the
    # gussets and the tongues. X model Z, Y model X less the bar's middle. ---
    end_shapes: list[tuple] = [("box", -rail_inner_z, rail_inner_z, -bar_half, bar_half, hpw)]
    for s in (1.0, -1.0):
        end_shapes.append(("box", *sorted((s * rail_inner_z, s * tongue_end_z)), -bar_half, bar_half, flange_under))
        for t in (1.0, -1.0):
            end_shapes.append(_poly([(s * gusset_z0, t * bar_half), (s * rail_inner_z, t * bar_half),
                                     (s * rail_inner_z, t * (bar_half + gusset))], hpw))
    end_run = cb_blank_w / 2 + r38 + APPROACH_MM
    end_lines: list[str] = []
    # File 11 leaves the side waste beyond the pocket's ends. Each end's
    # rows enter only from the free sides (no row hops the crossbar or
    # plunges into waste) and each meets one stepover of new waste: from
    # the end in to the row tangent to the gussets' and the crossbar's end
    # faces (beyond them nothing reaches nearer the middle than the row
    # before), then from the pocket's end out along the gussets, where each
    # row stops farther out than the one before (a gusset widens outward).
    # The first of those meets one stepover past file 11's cut. The step
    # clamps stand on CB's middle, up to clamp_top_mm over its top: the
    # file's moves from one end to the other cross them above that.
    clamp_clear = hpw + p["clamp_top_mm"] + CLEAR_MM
    end_step = p["end_stepover_mm"]
    if not 0.0 < end_step <= _cut(plan, "crossbar ends", "radial_woc_mm") < 2 * r38:
        raise ValueError("file 14's stepover is not within the declared width, inside the end mill's diameter")
    split = rail_inner_z + r38
    walls = _walls(end_shapes, r38, 0)
    inward = _rows(split, cb_len / 2 + r38 - ovh, end_step, walls)[::-1]
    outward = [x for x in _rows(pocket_end_z + end_step - r38, split, end_step, walls) if x < split - 1e-6]
    for s in (1.0, -1.0):
        end_lines += _edge_rows(end_shapes, end_run, [s * x for x in inward + outward],
                                _levels(hpw, -through, p["end_level_max_mm"]), r38, hpw, clamp_clear)
    name = "fr-top-frame-14-crossbar-ends"
    # What the rows really meet (file 11 took the side waste off between the
    # pocket's ends, through): one stepover after each level's first row,
    # and no descent into waste, the 3/8 standing 6 diameters out.
    gone_11 = [{"x": (_r(-pocket_end_z), _r(pocket_end_z)), "y": tuple(sorted((_r(t * bar_half), _r(t * cb_blank_w / 2)))),
                "z_top": _r(-through)} for t in (1.0, -1.0)]
    section(name, "em-3-8", "crossbar ends", hpw, [["crossbar_ends", "both ends round the gussets and the tongues", end_lines]],
            ((-cb_len / 2, cb_len / 2), (-cb_blank_w / 2, cb_blank_w / 2), (0.0, hpw)), engage={"tops": gone_11, "max_plunge": 0.0}, keep={
                "boxes": [{"name": "the crossbar", "x": (-rail_inner_z, rail_inner_z), "y": (-bar_half, bar_half), "z_top": _r(hpw)}]
                + [{"name": "a tongue", "x": tuple(sorted((s * rail_inner_z, s * tongue_end_z))), "y": (-bar_half, bar_half),
                    "z_top": _r(flange_under)} for s in (1.0, -1.0)],
                "polys": [{"name": "a gusset", "points": [(s * gusset_z0, t * bar_half), (s * rail_inner_z, t * bar_half),
                                                          (s * rail_inner_z, t * (bar_half + gusset))], "z_top": _r(hpw)}
                          for s in (1.0, -1.0) for t in (1.0, -1.0)],
            })

    # --- 16-23: the welded frame on the table, in two clampings along Y ---
    rows_x = (east_boss_x - r12 - APPROACH_MM, col_x + boss_r + r12 + APPROACH_MM)
    far_y = col_z + boss_r  # the bosses' outer edges
    pair = {"rear": 1.0, "front": -1.0}  # model Z's sign of each pair

    def under_shapes(z_of) -> list[tuple]:
        """Keep-outs on the underside (Y model Z): the boss bottoms and the
        hub, ridden over ``lift`` above, ``margin`` wider for where the
        welding put them."""
        hz, az = z_of(hub_bottom_y) + lift, z_of(under_y) + lift
        bz = z_of(boss_bottom_y) + lift
        out = [("circle", sx * col_x, sz * col_z, boss_r + margin, bz) for sx in (1, -1) for sz in (1, -1)]
        hx = goose_x
        out += [
            ("circle", hx, goose_z, hub_r + margin, hz),
            ("box", hx - plate_half - margin, hx + plate_half + margin, goose_z - plate_full - margin, goose_z + plate_full + margin, hz),
            ("ramp", hx - plate_half - margin, hx + plate_half + margin, goose_z + plate_full, goose_z + plate_end + margin,
             1, goose_z + plate_full + margin, goose_z + plate_end + margin, hz, az),
            ("ramp", hx - plate_half - margin, hx + plate_half + margin, goose_z - plate_end - margin, goose_z - plate_full,
             1, goose_z - plate_full - margin, goose_z - plate_end - margin, hz, az),
        ]
        return out

    def top_shapes(boss_z: float, sign: float) -> list[tuple]:
        """The bosses' tops (Y model -Z), the west bosses cut back to the
        keeper reliefs' steps."""
        out = []
        for sx in (1, -1):
            cx, cy = sx * col_x, -sign * col_z
            ring = [(cx + (boss_r + margin) * math.cos(2 * math.pi * k / 72), cy + (boss_r + margin) * math.sin(2 * math.pi * k / 72))
                    for k in range(72)]
            if sx > 0:
                ring = _clip(ring, 1, -sign * relief_z, keep_below=sign > 0)
            out.append(_poly(ring, boss_z))
        return out

    def half_rows(y_side: float, must: list[float]) -> list[float]:
        """One clamping's rows: from its pair's outer edge to just past the
        middle (``y_side`` the pair's side in this frame)."""
        lo, hi = (-far_y + r12 - ovh, r12) if y_side < 0 else (-r12, far_y - r12 + ovh)
        return _rows(lo, hi, face_step, must)

    socket_path_rough = socket_r - fa - r12
    socket_path = socket_r - r12
    recess_path_rough = recess_r - fa - r12
    recess_path = recess_r - r12
    mid_y = (boss_top_y + boss_bottom_y) / 2
    top_half_end_y = mid_y - p["half_overlap_mm"]
    under_half_end_y = mid_y + p["half_overlap_mm"]
    e_holes = {where: (hanger["x_ref"], hole_zs[where]) for where in pair}
    ream_holes = {where: (ream_x, hole_zs[where]) for where in pair}
    # C2 (Setups 17-20): the frame's middle this far toward you from the
    # table's, the half being cut toward the column. The files are written
    # with the half cut at its own side (y_side); a file whose half lies at
    # -Y is turned end for end (X and Y negated) at the end, as the frame is.
    # The table's middle T-slot lies table_offset into the cut half; the cut
    # rail's step clamp studs (underside up) stand in the bars' tapped holes
    # stud_y into it.
    table_offset = p["frame_table_offset_mm"]
    stud_y = p["frame_stud_from_middle_mm"]
    turned: set[str] = set()
    # The knockouts meet halfway along the metal between the ream's bottom
    # and the top face: this far below the top face.
    ko_meet = (height - p["ream_depth_mm"] - p["ream_lead_mm"]) / 2
    ko_overlap = p["half_overlap_mm"]
    frame_stock = ((rows_x[0], rows_x[1]), (-far_y, far_y))
    chamfer_e = p["chamfer_clear_mm"]

    def frame_tops(kind: str, z_of, xy, face: float) -> list[dict[str, Any]]:
        """The welded frame's stock tops as ``kind``'s files meet it (the
        beads ground near the faces, left out): nothing in the window, the
        rails and the crossbar at ``face``, the bosses and the hub proud of
        them, the sockets as the files before left them."""
        under, rough = kind.endswith("under"), kind.startswith("rough")

        def rect(x0: float, x1: float, z0: float, z1: float, height: float) -> dict[str, Any]:
            (xa, ya), (xb, yb) = xy(x0, z0), xy(x1, z1)
            return {"x": tuple(sorted((xa, xb))), "y": tuple(sorted((ya, yb))), "z_top": height}

        tops = [rect(-BIG, BIG, -BIG, BIG, 0.0)]
        for s in (1, -1):
            tops.append(rect(-col_x, col_x, s * col_z - rail_w / 2, s * col_z + rail_w / 2, face))
        west_inner = -east_inner_x
        for x0 in (east_inner_x - side_w, west_inner):
            tops.append(rect(x0, x0 + side_w, -rail_inner_z, rail_inner_z, face))
        tops.append(rect(bar_x - bar_half, bar_x + bar_half, -rail_inner_z, rail_inner_z, face))
        if under:
            hub_top, steps = z_of(hub_bottom_y), 24
            for s in (1, -1):
                for k in range(steps):  # the plate's ramps, down to the face
                    a = plate_full + (plate_end - plate_full) * k / steps
                    b = plate_full + (plate_end - plate_full) * (k + 1) / steps
                    tops.append(rect(goose_x - plate_half, goose_x + plate_half, goose_z + s * a, goose_z + s * b,
                                     hub_top + (face - hub_top) * k / steps))
            tops.append(rect(goose_x - plate_half, goose_x + plate_half, goose_z - plate_full, goose_z + plate_full, hub_top))
            tops += _disc(*xy(goose_x, goose_z), hub_r, hub_top)
        boss = z_of(boss_bottom_y) if under else z_of(boss_top_y + (at if rough else fa))
        for sx in (1, -1):
            for sz in (1, -1):
                centre = xy(sx * col_x, sz * col_z)
                tops += _disc(*centre, boss_r, boss)
                if kind == "top":
                    if sx > 0:  # the keeper relief, roughed
                        tops.append(rect(col_x - boss_r, col_x + boss_r, sz * (col_z - boss_r), sz * relief_z, face))
                    tops += _disc(*centre, recess_r - fa, z_of(recess_floor_y + fa))
                tops += _disc(*centre, dia("drill-33-64") / 2 if rough else socket_r - fa, 0.0)
        return tops

    def frame_programs(kind: str, y_rest: float, number: int) -> None:
        """Two clampings (rear pair, front pair) of one side of the frame.
        ``kind``: rough_under, rough_top, under, top. ``y_rest``: model Y of
        the face on the blocks."""
        under = kind.endswith("under")
        rough = kind.startswith("rough")

        def z_of(y: float) -> float:
            return y_rest - y if under else y - y_rest

        def xy(x: float, z: float) -> tuple[float, float]:
            return (_r(x), _r(z if under else -z))

        for k, (where, sign) in enumerate(pair.items()):
            name = f"fr-top-frame-{number + k:02d}-{kind.replace('_', '-')}-{where}"
            key = f"{kind}_{where}"
            y_side = sign if under else -sign
            if y_side < 0:
                turned.add(name)
            socket_centres = [xy(sx * col_x, sign * col_z) for sx in (1, -1)]
            if under:
                level = z_of(under_y - (fa if rough else 0.0))
                current = z_of(under_y - (au if rough else fa))
                shapes = under_shapes(z_of)
                top = max(z_of(hub_bottom_y), z_of(boss_bottom_y))
                # The cut rail's two step clamps stand in the window between
                # the rails, their studs in the bars' tapped holes, .88 over
                # A: the rows hop them.
                stud_top = z_of(under_y + pocket) + p["clamp_top_mm"]
                studs = [("circle", sx * FRAME_BLOCK_X_MM, y_side * stud_y, STUD_NUT_RADIUS_MM + 2 * SAFE_MM, top)
                         for sx in (1, -1)]
                lines = _drop_raster(shapes + studs, rows_x[0], rows_x[1], half_rows(y_side, _walls(shapes, r12, 1)),
                                     _levels(current, level, face_level), r12, top, top + TABLE_CLEAR_MM,
                                     hop_to=stud_top + SAFE_MM)
                lines += _bores(socket_centres, [socket_path_rough if rough else socket_path],
                                _levels(z_of(boss_bottom_y), z_of(under_half_end_y), bore_level if rough else p["bore_finish_level_mm"]),
                                top, top + TABLE_CLEAR_MM, plunge=rough)
            else:
                level = z_of(top_y + (fa if rough else 0.0))
                current = z_of(top_y + (at if rough else fa))
                boss_z = z_of(boss_top_y + (fa if rough else 0.0))
                shapes = top_shapes(boss_z, sign)
                top = z_of(boss_top_y + (at if rough else fa))
                lines: list[str] = []
                # The keeper relief on this pair's west boss: its proud metal
                # inboard of the step comes down in levels before the face
                # pass (only the rough has more than one level there).
                step_y = -sign * relief_z
                inner_edge = -sign * (col_z - boss_r - margin)
                relief_current = top if rough else current
                rel_rows = _rows(min(step_y, inner_edge) - r12, max(step_y, inner_edge) + r12, face_step,
                                 [step_y + sign * r12])
                lines += _drop_raster(shapes, col_x - boss_r - r12 - APPROACH_MM, col_x + boss_r + r12 + APPROACH_MM,
                                      rel_rows, _levels(relief_current, level, face_level)[:-1], r12, top, top + TABLE_CLEAR_MM)
                lines += _drop_raster(shapes, rows_x[0], rows_x[1], half_rows(y_side, [step_y + sign * r12]),
                                      [level], r12, top, top + TABLE_CLEAR_MM)
                recess_floor = z_of(recess_floor_y + (fa if rough else 0.0))
                lines += _bores(socket_centres, [recess_path_rough if rough else recess_path],
                                _levels(boss_z, recess_floor, bore_level if rough else p["bore_finish_level_mm"]),
                                top, top + TABLE_CLEAR_MM, plunge=rough, lead=None if rough else recess_path_rough)
                lines += _bores(socket_centres, [socket_path_rough if rough else socket_path],
                                _levels(recess_floor, z_of(top_half_end_y), bore_level if rough else p["bore_finish_level_mm"]),
                                top, top + TABLE_CLEAR_MM, plunge=rough)
            stock = (*frame_stock, (0.0, top))
            label = {"rough_under": "rough underside", "rough_top": "rough top", "under": "underside", "top": "top"}[kind]
            # The bosses and the hub keep their faces: each boss a ring round
            # the bore this section cuts in it (from the top, the cap
            # recess's ring above its floor), the west bosses' rings from the
            # top only outboard of the keeper relief's step.
            allowance = fa if rough else 0.0
            rings = []
            for sx in (1, -1):
                for sz in (1, -1):
                    centre = list(xy(sx * col_x, sz * col_z))
                    if under:
                        rings.append({"name": "a corner boss", "centre": centre, "radius": boss_r, "inner": socket_r,
                                      "z_top": _r(z_of(boss_bottom_y))})
                        continue
                    clip = {"clip": {"axis": 1, "value": -sz * relief_z, "keep": "below" if sz > 0 else "above"}} if sx > 0 else {}
                    rings += [
                        {"name": "a corner boss", "centre": centre, "radius": boss_r, "inner": recess_r,
                         "z_top": _r(z_of(boss_top_y + allowance)), **clip},
                        {"name": "a corner boss", "centre": centre, "radius": recess_r, "inner": socket_r,
                         "z_top": _r(z_of(recess_floor_y + allowance)), **clip},
                    ]
            if under:
                rings.append({"name": "the hub barrel", "centre": list(xy(goose_x, goose_z)), "radius": hub_r,
                              "z_top": _r(z_of(hub_bottom_y))})
            section(name, "em-half", f"{label} {where}", top, [[key, f"{label}, {where} pair", lines]], stock,
                    keep={"circles": rings}, engage={
                        "cell": ENGAGEMENT_CELL_MM, "tops": frame_tops(kind, z_of, xy, current),
                        # The finished recess's lead-ins, from its floor's edge
                        # into its wall by the roughing allowance.
                        "lead_ins": [(x + recess_path, y, fa) for x, y in socket_centres] if kind == "top" else []})
            a_face = level if under else None
            # Each half's E hole, and its ream and knockout, in its own
            # clamping: the other half's lies past the table's front edge,
            # where the spindle cannot go without the table's back edge
            # meeting the column.
            if kind == "rough_under":
                centres = [xy(*e_holes[where])]
                holes = {"centres": [list(c) for c in centres]}
                section(name, "spot", f"E spot {where}", level, [[f"e_spot_{where}", "spot the E hole",
                        _spot(centres, level, level - spot_depth, top + TABLE_CLEAR_MM)]], stock,
                        {**holes, "z_bottom": _r(level - spot_depth)})
                e_tip = -(_point(dia("drill-e")) + through)
                section(name, "drill-e", f"E hole {where}", level, [[f"e_drill_{where}", "drill the E hole through",
                        _pecked(centres, level, e_tip, p["e_peck_mm"], top + TABLE_CLEAR_MM)]], stock,
                        {**holes, "z_bottom": _r(e_tip)})
            if kind == "under":
                centres = [xy(*ream_holes[where])]
                holes = {"centres": [list(c) for c in centres]}
                ream_full = p["ream_depth_mm"]
                pilot_tip = a_face - ream_full - p["ream_lead_mm"] - _point(dia("drill-31"))
                spot_bottom = _r(a_face - spot_depth)
                spot_top, spot_holes = a_face, {**holes, "z_bottom": spot_bottom}
                if where == "rear":
                    # The gooseneck, drilled through E's hub after welding in
                    # the sockets' G54 (its 4.532 from the socket row): in
                    # from the hub's face, out through E's top beside its jack
                    # screw. Spotted in the ream's T4 load, so file 20 loads
                    # T4 once. The hub's face stands proud of A: it is this
                    # load's stock top, the ream's spot feeding down from over
                    # it; the spot drill's reach is still A's.
                    goose_at = [xy(goose_x, goose_z)]
                    goose_holes = {"centres": [list(c) for c in goose_at]}
                    face = z_of(hub_bottom_y)
                    spot_top = face
                    spot_holes = {"centres": [[*c, spot_bottom] for c in holes["centres"]]
                                  + [[*c, _r(face - spot_depth)] for c in goose_holes["centres"]],
                                  "z_bottom": spot_bottom}
                spots = [[f"ream_spot_{where}", "spot the dowel ream",
                          _spot(centres, spot_top, a_face - spot_depth, top + TABLE_CLEAR_MM)]]
                if where == "rear":
                    # One T4 load runs both spots at the ream's setting.
                    if _setting(plan, shop, "gooseneck spot") != _setting(plan, shop, f"ream spot {where}"):
                        raise ValueError("the gooseneck spot's speed and feed are not the rear ream spot's")
                    spots.append(["gooseneck_spot", "spot the gooseneck",
                                  _spot(goose_at, face, face - spot_depth, top + TABLE_CLEAR_MM)])
                section(name, "spot", f"ream spot {where}", spot_top, spots, stock, spot_holes, over=a_face)
                section(name, "drill-31", f"ream pilot {where}", a_face, [[f"ream_drill_{where}", "drill #31 for the reamer",
                        _pecked(centres, a_face, pilot_tip, p["ream_peck_mm"], top + TABLE_CLEAR_MM)]], stock,
                        {**holes, "z_bottom": _r(pilot_tip)})
                ream_bottom = a_face - ream_full - p["ream_lead_mm"]
                section(name, "reamer", f"dowel ream {where}", a_face, [[f"ream_{where}", "ream .1240",
                        _reamed(centres, a_face, ream_bottom, top + TABLE_CLEAR_MM)]], stock,
                        {**holes, "z_bottom": _r(ream_bottom)})
                # A #51 through the metal under the ream is past twist
                # drilling (L/D over 10): the knockout is drilled from both
                # faces, from the ream point here and from the top in files
                # 22 and 23, each half past the meeting plane.
                ko_tip = z_of(top_y) + ko_meet - ko_overlap - _point(dia("drill-51"))
                section(name, "drill-51", f"knockout {where}", a_face, [[f"knockout_{where}", "drill the #51 knockout from the ream point",
                        _pecked(centres, a_face, ko_tip, p["knockout_peck_mm"], top + TABLE_CLEAR_MM, start=ream_bottom)]], stock,
                        {**holes, "z_bottom": _r(ko_tip)})
            if kind == "under" and where == "rear":
                # Through the top as it stands here: rough, .02 over finished.
                goose_tip = z_of(top_y + fa) - _point(goose["nominal_dia"]) - through
                section(name, "drill-33-64", "gooseneck bore", face, [["gooseneck_drill", "drill the gooseneck 33/64 through the hub",
                        _pecked(goose_at, face, goose_tip, p["gooseneck_peck_mm"], top + TABLE_CLEAR_MM)]], stock,
                        {**goose_holes, "z_bottom": _r(goose_tip)})
            if kind == "top":
                # The drawing chamfers the recess mouths only; the socket's
                # edge at the recess floor and the gooseneck's mouth take the
                # bench's .010 break.
                boss_z = z_of(boss_top_y)
                ch = _circles(socket_centres, recess_r - chamfer_e, boss_z - mouth - chamfer_e, top, top + TABLE_CLEAR_MM)
                if mouth + chamfer_e > _shop_tool(plan, shop, "chamfer")["flute_length_mm"]:
                    raise ValueError("the chamfer mill cannot reach a mouth")
                section(name, "chamfer", f"mouth chamfers {where}", top, [[f"chamfer_{where}", "chamfer the mouths .02", ch]], stock)
                # This pair's knockout from the top face, to meet file 20's.
                face = z_of(top_y)
                ko = [xy(ream_x, hole_zs[where])]
                ko_holes = {"centres": [list(c) for c in ko]}
                section(name, "spot", f"knockout spot {where}", face, [[f"ko_spot_{where}", "spot the knockout",
                        _spot(ko, face, face - KO_SPOT_MM, top + TABLE_CLEAR_MM)]], stock,
                        {**ko_holes, "z_bottom": _r(face - KO_SPOT_MM)})
                ko_top_tip = face - ko_meet - ko_overlap - _point(dia("drill-51"))
                section(name, "drill-51", f"knockout top {where}", face, [[f"ko_top_{where}", "drill the #51 knockout from the top",
                        _pecked(ko, face, ko_top_tip, p["knockout_peck_mm"], top + TABLE_CLEAR_MM)]], stock,
                        {**ko_holes, "z_bottom": _r(ko_top_tip)})

    frame_programs("rough_under", top_pw_y, 16)
    frame_programs("rough_top", under_y - fa, 18)
    frame_programs("under", top_y + fa, 20)
    frame_programs("top", under_y, 22)

    # --- 12, 13: one boss lying along the jaws on the 3/4 parallels, before
    # welding (owner ruling 2026-12-07, Q64 A for MHA-FR-02): X0 its top end
    # (+X toward its bottom), Y0 Z0 its axis. The counterbore's floor stands
    # its own axis's distance off (the drawing's), the hole's axis the
    # drawing's below the finished top plus the top's facing allowance; the
    # #4 clearance through the near wall into the 33/64 pre-bore, the #21 on
    # across the pre-bore and through the far wall (the side rail's pin hole
    # carries it on after welding). Each run once per boss. ---
    boss_axis_from_top = boss_top_y - cross_y + at
    boss_len = p["boss_faced_length_mm"]
    pre_bore_r = dia("drill-33-64") / 2
    name = "fr-top-frame-12-boss-counterbore"
    centre = [(_r(boss_axis_from_top), 0.0)]
    hole = {"centres": [list(c) for c in centre]}
    crest = boss_r
    clear = crest + CLEAR_MM
    boss_stock = ((0.0, boss_len), (-boss_r, boss_r), (-boss_r, boss_r))
    # The work stop's rod (owner ruling 2026-11-24: "Yes, use the work stop
    # for X0"; process.stop_*), set on B1's left end after its touch-offs
    # for B2-B4: between the 3/4 parallels under the axis, its top the
    # plan's band over the parallels' top (sqrt(R^2 - (R - t)^2) under the
    # axis, the boss resting on their inner edges). Its tip must bear on
    # the end face: its top under the 33/64 bore, its underside inside the
    # Ø. Every cutter keeps process.stop_clear_min_mm over it.
    par_top = -math.sqrt(boss_r**2 - (boss_r - PARALLEL_THICKNESS_MM) ** 2)
    rod_dia = p["stop_rod_dia_mm"]
    rod_low, rod_high = par_top + p["stop_rod_top_min_mm"], par_top + p["stop_rod_top_max_mm"]
    if not (rod_low < rod_high <= -pre_bore_r and rod_low - rod_dia >= -boss_r):
        raise ValueError(
            "the stop rod's top band over the parallels leaves its tip off the boss's end face "
            f"(its top {rod_low:.3f} to {rod_high:.3f} mm from the axis; the bore's radius {pre_bore_r:.3f}, "
            f"the boss's {boss_r:.3f}, the rod Ø{rod_dia:.3f})"
        )
    rod_y = (-(boss_r - PARALLEL_THICKNESS_MM), boss_r - PARALLEL_THICKNESS_MM)
    stop_rod = {"name": "the work stop's rod", "x": (-STOP_REACH_MM, 0.0), "y": tuple(map(_r, rod_y)),
                "z_top": _r(rod_high + p["stop_clear_min_mm"])}
    rod_keep = {"boxes": [stop_rod]}
    section(name, "em-5-16", "boss counterbore", crest, [[
        "boss_cbore", "counterbore the crest",
        _bores(centre, [cbore_r - dia("em-5-16") / 2], _levels(crest, cbore_floor, p["cbore_level_mm"]), crest, clear, plunge=True),
    ]], boss_stock, keep=rod_keep)
    # The drills start from the counterbore's floor (file 12 cut it), their
    # chuck staying over the crest.
    name = "fr-top-frame-13-boss-cross"
    clear_tip = pre_bore_r - _point(dia("drill-4")) - through
    section(name, "drill-4", "boss clearance", cbore_floor, [[
        "boss_clear", "drill #4 through the near wall into the pre-bore",
        _pecked(centre, cbore_floor, clear_tip, None, clear),
    ]], boss_stock, {**hole, "z_bottom": _r(clear_tip)}, keep=rod_keep, over=crest)
    d21 = dia("drill-21")
    if p["tap21_peck_mm"] > d21 + 1e-6:
        raise ValueError("the #21 pecks more than one diameter")
    far_tip = -boss_r - _point(d21) - through
    tap21_pecks = {"peck": p["tap21_peck_mm"], "feed": p["tap21_feed_mm"]}
    section(name, "drill-21", "boss far wall", cbore_floor, [[
        "boss_tapdrill", "drill #21 across the pre-bore and through the far wall",
        _pecked(centre, cbore_floor, far_tip, p["tap21_peck_mm"], clear, start=-pre_bore_r + PECK_REENTRY_MM),
    ]], boss_stock, {**hole, "z_bottom": _r(far_tip)}, keep=rod_keep, pecks={"z_top": _r(-pre_bore_r), **tap21_pecks}, over=crest)

    # --- 15: one side rail standing on end on the table, its inner side
    # clamped to the rail upright, after its copes (07): the pin hole in the cope's deepest
    # point on the boss's cross-screw axis, from the inner side as the cope
    # is, below the pre-weld top as the boss's hole stands below the boss's
    # pre-weld top. Written with X0 the inner side (the upright's face), Y0
    # the top face, Z0 the cope's deepest point, then turned a quarter with
    # the angle plate (below). Run once per rail end. The #21 stands in the
    # ER16 collet: from the drill chuck it would not clear the rail's top
    # under the spindle. ---
    name = "fr-top-frame-15-side-rail-pin"
    pin_xy = [(_r(from_inner), _r(-(top_y - cross_y + at)))]
    pin = {"centres": [list(c) for c in pin_xy]}
    # File 07's copes run across the whole 1.350 width at the ends (file 09),
    # so the rail stands on its lower cope's corners: each where the cope
    # meets a side face, this far from the middle, and past the deepest
    # point (Z0) by rail_top.
    rail_half = col_z - math.sqrt(boss_r ** 2 - max(from_inner, side_w - from_inner) ** 2)
    rail_top = rail_half - (col_z - boss_r)
    rail_clear = rail_top + CLEAR_MM
    rail_stock = ((0.0, east_w), (-hpw, 0.0), (rail_top - 2 * rail_half, rail_top))
    # Both start from the cope's deepest point (Z0), under the hole; the
    # chuck stays over the corners.
    section(name, "spot", "pin spot", 0.0, [["pin_spot", "spot the pin hole",
            _spot(pin_xy, 0.0, -spot_depth, rail_clear)]], rail_stock, {**pin, "z_bottom": _r(-spot_depth)}, over=rail_top)
    pin_tip = -p["pin_hole_depth_mm"] - _point(d21)
    section(name, "drill-21", "pin hole", 0.0, [["pin_drill", "drill the #21 pin hole",
            _pecked(pin_xy, 0.0, pin_tip, p["tap21_peck_mm"], rail_clear)]], rail_stock, {**pin, "z_bottom": _r(pin_tip)},
            pecks={"z_top": 0.0, **tap21_pecks}, holder="er16")
    if p["pin_drill_projection_mm"] < _shop_tool(plan, shop, "drill-21")["flute_length_mm"]:
        raise ValueError("the #21 stands out less than its flutes: the ER16 collet would grip them")
    # The holding text prints both positions.
    _agree(plan, "boss_cross_from_top_mm", boss_axis_from_top)
    _agree(plan, "pin_from_pre_weld_top_mm", top_y - cross_y + at)
    _agree(plan, "pin_from_inner_mm", from_inner)

    # --- workholding: every setup's fixtures as the plan and its pictures
    # place them, in each file's frame (_gcode.check_fixtures), and where a
    # later run's supports stand on what a file leaves (_gcode.check_supports).
    stacks = {program: [_stack(p, s) for s in sections] for program, sections in programs.items()}
    setup_of: dict[str, dict[str, Any]] = {}
    for setup in plan["setups"]:
        for op in setup.get("operations", ()):
            for program, _ops in PROGRAMS:
                if f"Run {program}" in op.get("instruction", ""):
                    setup_of.setdefault(program, setup)
    if missing := sorted(set(programs) - set(setup_of)):
        raise ValueError(f"no setup runs {missing}")
    vise_rec = shop["workholding"]["vise-pm-6"]
    fixtures: dict[str, dict[str, Any]] = {}
    for program in programs:
        setup = setup_of[program]
        hold = setup.get("vise_hold")
        if not isinstance(hold, dict):
            continue
        x_centre = 0.0
        beam = setup.get("beam")
        if isinstance(beam, dict) and beam["hold"] == "cantilever":
            clamp_x = [_resolve(plan, v, "beam") for v in beam["clamp_mm"]]
            extent = [_resolve(plan, v, "beam") for v in beam["extent_mm"]]
            x_centre = (sum(clamp_x) - sum(extent)) / 2
        fixtures[program] = {"vise": {
            "jaw_width": vise_rec["jaw_width_mm"],
            "jaw_height": vise_rec["jaw_height_mm"],
            "across": _resolve(plan, hold["across_jaws_mm"], "vise_hold"),
            "parallel_height": _resolve(plan, hold["parallel_height_mm"], "vise_hold"),
            "parallel_length": PARALLEL_LENGTH_MM,
            "parallel_thickness": PARALLEL_THICKNESS_MM,
            "x_centre": _r(x_centre),
        }, "solids": []}

    def table(z_top: float) -> dict[str, Any]:
        return {"name": "the table", "x": (-BIG, BIG), "y": (-BIG, BIG), "z": (None, _r(z_top))}

    def box(name: str, xs, ys, z) -> dict[str, Any]:
        return {"name": name, "x": tuple(sorted(map(_r, xs))), "y": tuple(sorted(map(_r, ys))),
                "z": tuple(None if v is None else _r(v) for v in z)}

    def clamp_box(along: int, at: float, span, seat: float) -> dict[str, Any]:
        """A step clamp whose stud the plan places nowhere in particular
        along it: its whole reach ``span`` (toe to heel, along coordinate
        ``along``: 0 X, 1 Y), at ``at`` across as wide as its flange nut (the
        widest part of it), as tall as its stud and nut."""
        width = (at - STUD_NUT_RADIUS_MM, at + STUD_NUT_RADIUS_MM)
        return box("a step clamp", *((span, width) if along == 0 else (width, span)), (seat, seat + p["clamp_top_mm"]))

    def step_clamp(along: int, toe: float, edge: float, out: float, at: float, seat: float) -> list[dict[str, Any]]:
        """A step clamp whose toe bites ``TOE_ON_MM`` inside a part's edge
        (coordinate ``along``: 0 X, 1 Y; ``out`` the sign outward), the strap
        on to its heel past the stud, the stud and nut ``toe`` beyond the
        edge, at ``at`` across; its toe on the face at ``seat``. The stud and
        nut stand ``clamp_top_mm`` over that face."""
        inner, stud = edge - out * TOE_ON_MM, edge + out * toe
        heel = stud + out * STEP_HEEL_MM
        span, width = (inner, heel), (at - STRAP_WIDTH_MM / 2, at + STRAP_WIDTH_MM / 2)
        strap = box("a step clamp's strap", *((span, width) if along == 0 else (width, span)), (seat, seat + STRAP_THICK_MM))
        centre = (stud, at) if along == 0 else (at, stud)
        nut = {"name": "a step clamp's stud and nut", "centre": [_r(c) for c in centre], "radius": STUD_NUT_RADIUS_MM,
               "z": (None, _r(seat + p["clamp_top_mm"]))}
        return [strap, nut]

    # 14: CB on two blocks lying flat, jacks under its ends, two step clamps
    # on its top over the blocks (Setup 13; diagrams/p14.svg).
    blk = p["block_height_mm"]
    jack_x = cb_len / 2 - p["cb_jack_from_end_mm"]
    fixtures["fr-top-frame-14-crossbar-ends"] = {"solids": [
        table(-blk),
        *(box("a 1-2-3 block", (s * p["cb_block_inner_mm"], s * (p["cb_block_inner_mm"] + 2 * IN)), (-1.5 * IN, 1.5 * IN), (-blk, 0.0))
          for s in (1.0, -1.0)),
        *({"name": "a screw jack", "centre": [_r(s * jack_x), 0.0], "radius": SCREW_JACK_RADIUS_MM, "z": (_r(-blk), 0.0)}
          for s in (1.0, -1.0)),
        # The two straps at CB's middle over the blocks' joint (owner ruling
        # 2026-12-07: clear of the collar at the ends), one from each side,
        # each toe on its own edge of CB, each stud past the blocks' side in
        # a T-slot.
        *(clamp_box(1, p["cb_clamp_x_mm"], (s * (bar_half - TOE_ON_MM), s * (1.5 * IN + 2 * STUD_NUT_RADIUS_MM)), hpw)
          for s in (1.0, -1.0)),
    ]}

    # 16-23: the frame on its blocks (Setups 17-20, C2; diagrams/under.svg,
    # finish-under.svg, top.svg, finish-top-plan.svg). Model z to each
    # file's Y: +z underside up, -z top up; the rear pair at model +z. In
    # each file's frame as written (before a turned file is turned), the half
    # being cut at s, the column beyond it.
    fblk = p["frame_block_height_mm"]
    rail_edge = col_z + rail_w / 2
    rail_inner = col_z - rail_w / 2
    side_edge = col_x + side_w / 2
    out_w, out_h = BAR_SECTION_MM
    lie_x, lie_y, lie_h = BLOCK_LYING_MM
    if not math.isclose(out_h + lie_h, fblk, abs_tol=1e-6):
        raise ValueError("a block lying on its bar does not stand the frame at the blocks' height")
    # The fifth block's middle in the other half, its front face
    # FIFTH_BLOCK_INSIDE_MM inside the table's front edge; its back face in
    # front of the risers on the front T-slot.
    cb_block = TABLE_HALF_WIDTH_MM - table_offset - FIFTH_BLOCK_INSIDE_MM - IN / 2
    if -(cb_block - IN / 2) >= (table_offset - T_SLOT_PITCH_MM) - RISER_MM[1] / 2:
        raise ValueError("the fifth block stands into the risers on the front T-slot")
    runs = {16: ("rough_under", top_pw_y), 18: ("rough_top", under_y - fa), 20: ("under", top_y + fa), 22: ("top", under_y)}
    for number, (kind, y_rest) in runs.items():
        under, rough = kind.endswith("under"), kind.startswith("rough")
        for k, (where, sign) in enumerate(pair.items()):
            program = f"fr-top-frame-{number + k:02d}-{kind.replace('_', '-')}-{where}"
            flip = 1.0 if under else -1.0  # model z to this file's Y
            s = sign * flip  # the half being cut, in Y

            def z_of(y: float, under=under, y_rest=y_rest) -> float:
                return y_rest - y if under else y - y_rest

            # The bars' back ends, outrigger_bar_back_mm in front of the
            # table's back edge.
            back = s * (table_offset + TABLE_HALF_WIDTH_MM - p["outrigger_bar_back_mm"])
            solids: list[dict[str, Any]] = [table(-fblk)]
            for x in (FRAME_BLOCK_X_MM, -FRAME_BLOCK_X_MM):
                xs = (x - out_w / 2, x + out_w / 2)
                solids += [
                    box("an outrigger bar", xs, (back, back - s * p["outrigger_bar_length_mm"]), (-fblk, -fblk + out_h)),
                    *(box("a 1-2-3 block lying on its bar", (x - lie_x / 2, x + lie_x / 2), (r * rail_edge, r * (rail_edge - lie_y)),
                          (-lie_h, 0.0)) for r in (s, -s)),
                ]
            solids.append({"name": "the machinist's jack", "centre": [_r(bar_x), _r(s * CB_SUPPORT_MM)],
                           "radius": SCREW_JACK_RADIUS_MM, "z": (_r(-fblk), 0.0)})
            solids.append(box("the fifth block", (bar_x - IN, bar_x + IN), (-s * cb_block - IN / 2, -s * cb_block + IN / 2),
                              (-fblk, 0.0)))
            east_jack = EAST_REAR_JACK_MM if kind == "under" and where == "rear" else SIDE_JACK_MM
            jacks = [(x, s * col_z) for x in (col_x + BOSS_JACK_OUT_MM, -col_x - BOSS_JACK_OUT_MM, RAIL_JACK_X_MM, -RAIL_JACK_X_MM)]
            jacks += [(col_x, s * SIDE_JACK_MM), (-col_x, s * (east_jack if under else SIDE_JACK_MM))]
            solids += [{"name": "a jack screw", "centre": [_r(x), _r(y)], "radius": SCREW_JACK_RADIUS_MM, "z": (_r(-fblk), 0.0)}
                       for x, y in jacks]
            if under:
                # On the half being cut: the cut rail's two toes on its inner
                # ledge over its blocks, their studs in the bars' tapped
                # holes; the side rails' on their outer ledges, their studs
                # in the middle T-slot outside the frame.
                ledge = z_of(under_y + pocket)
                for x in (FRAME_BLOCK_X_MM, -FRAME_BLOCK_X_MM):
                    solids += step_clamp(1, rail_inner - stud_y, s * rail_inner, -s, x, ledge)
                solids += step_clamp(0, p["frame_clamp_stud_out_mm"], side_edge, 1.0, s * table_offset, ledge)
                solids += step_clamp(0, p["frame_clamp_stud_out_mm"], -side_edge, -1.0, s * table_offset, ledge)
            else:
                # On the other half: two on its rail's top over its blocks,
                # their studs tapped into the bars; its crossbar's web held
                # from the side on the risers on the T-slot nearest the
                # middle (no strap over it: under the holder while the rows
                # finish .50 past the middle).
                face = z_of(top_y + (at if rough else fa))
                for x in (FRAME_BLOCK_X_MM, -FRAME_BLOCK_X_MM):
                    solids.append(clamp_box(1, x, (-s * rail_inner, -s * (rail_edge + p["frame_top_clamp_stud_out_mm"] + STEP_HEEL_MM)),
                                            face))
                slot_y = -s * (T_SLOT_PITCH_MM - table_offset)
                riser_x, riser_y, riser_h = RISER_MM
                riser_top = -fblk + riser_h
                for side, (name, head, axis_off) in ((1.0, ("the edge clamp", EDGE_CLAMP, EDGE_CLAMP["from_work"])),
                                                      (-1.0, ("the stop's screw head", STOP_HEAD, STOP_HEAD["radius"]))):
                    hole_x = bar_x + side * (crossbar_web_half + axis_off)
                    inner = hole_x - side * RISER_HOLE_IN_MM
                    solids += [
                        box("a riser", tuple(sorted((inner, inner + side * riser_x))), (slot_y - riser_y / 2, slot_y + riser_y / 2),
                            (-fblk, riser_top)),
                        {"name": name, "centre": [_r(hole_x), _r(slot_y)], "radius": _r(head["radius"]),
                         "z": (_r(riser_top), _r(riser_top + head["height"]))},
                        {"name": "a riser's stud and nut", "centre": [_r(hole_x + side * RISER_STUD_MM), _r(slot_y)],
                         "radius": STUD_NUT_RADIUS_MM, "z": (_r(riser_top), _r(riser_top + RISER_NUT_TOP_MM))},
                    ]
            fixtures[program] = {"solids": solids}

    # 12, 13, 15 (Setups 12, 14), each in its file's own frame. 12, 13: the boss
    # lying along the jaws, centred, on the 3/4 parallels (one against each
    # jaw), gripped across its axis, Y0 Z0 that axis; it rests on the
    # parallels' inner edges.
    jaw_half, jaw_h, jaw_d = vise_rec["jaw_width_mm"] / 2, vise_rec["jaw_height_mm"], 50.8
    par, par_t, par_half = p["boss_parallel_height_mm"], PARALLEL_THICKNESS_MM, PARALLEL_LENGTH_MM / 2
    bed = -math.sqrt(boss_r**2 - (boss_r - par_t) ** 2) - par
    xc = boss_len / 2
    boss_vise = [
        box("the fixed jaw", (xc - jaw_half, xc + jaw_half), (boss_r, boss_r + jaw_d), (bed, bed + jaw_h)),
        box("the moving jaw", (xc - jaw_half, xc + jaw_half), (-boss_r - jaw_d, -boss_r), (bed, bed + jaw_h)),
        box("the vise bed", (xc - jaw_half, xc + jaw_half), (-boss_r, boss_r), (None, bed)),
        box("the fixed-jaw parallel", (xc - par_half, xc + par_half), (boss_r - par_t, boss_r), (bed, bed + par)),
        box("the moving-jaw parallel", (xc - par_half, xc + par_half), (-boss_r, -boss_r + par_t), (bed, bed + par)),
        box("the work stop's rod", stop_rod["x"], rod_y, (rod_high - rod_dia, rod_high)),
    ]
    for program in ("fr-top-frame-12-boss-counterbore", "fr-top-frame-13-boss-cross"):
        fixtures[program] = {"solids": boss_vise}
    # 15 (written in the plate's frame before its quarter turn, which turns
    # it all with the file's paths further down: there "away from you" is
    # +X, "toward you" -X): the rail on end on the table, its inner side
    # (X0) C-clamped flat to
    # the rail upright standing on edge behind it (1 in along X, 2 in along
    # Y, its edge away from you flush with the rail's top face, Y0), the
    # upright's 1 in face toward you bolted to the angle plate's drilled leg
    # standing in front of it (its thickness unrecorded: drawn 5/8; the
    # C-clamps go on above its 4 in). Each C-clamp as a box round its frame,
    # pads and screw. The upright's top stays under the probe's touches .25
    # below the cope, and the upper clamp holds the rail within 1 in of the
    # cope (rule T9). EAST's hub (to east_pw below its top face) stays clear
    # of the plate's face, and the lower clamp clear above the hub, its plate
    # and set-screw boss, either end up.
    rail_bed = rail_top - 2 * rail_half
    up_top = rail_bed + p["rail_upright_length_mm"]
    if up_top > -(0.25 * IN + _shop_tool(plan, shop, "probe")["diameter_mm"] / 2 + 1.0):
        raise ValueError("the rail upright stands into the probe's touches below the cope")
    upper_clamp = up_top - p["rail_clamp_below_upright_top_mm"]
    if -upper_clamp > IN:
        raise ValueError("the rail's upper C-clamp is more than 1 in below the cope")
    yc, plate_t = -hpw / 2, 15.875
    plate_y = -2 * IN  # the plate's face: the upright's edge toward you
    if east_pw > -plate_y - 0.1 * IN:  # .10 at least
        raise ValueError("EAST's hub stands into the angle plate's face")
    lower_clamp = rail_bed + p["rail_lower_clamp_height_mm"]
    hub_along = max(hub_r, rib_half, boss_band_half, plate_full)  # the barrel, rib, set boss, full-height plate
    hub_top = rail_bed + rail_half + abs(goose_z) + hub_along
    # The second cope (the rail turned about X, its underside on the
    # upright's edge): EAST's hub and gusset ramps toward the squaring block,
    # which lies on a 1 x 3 face, 2 in up, under them; and its top face at
    # G54 Y-2 x pin_from_pre_weld_top_mm puts the rail (and so its fixtures)
    # where the first cope's stand to within 2 x .780 - hpw.
    if rail_half - abs(goose_z) - plate_end < 2 * IN + 1.0:
        raise ValueError("EAST's gusset ramps reach down to the squaring block at the second cope")
    if abs(2 * p["pin_from_pre_weld_top_mm"] - hpw) > 0.1:
        raise ValueError("the second cope's Y zero leaves the rail off the first cope's place")
    if lower_clamp - 15.0 < hub_top or lower_clamp + 15.0 > upper_clamp - 15.0:
        raise ValueError("the rail's lower C-clamp is not between EAST's hub and the upper clamp")

    def c_clamp(z: float) -> list[dict[str, Any]]:
        """A C-clamp across rail and upright at ``z``: its screw and pad
        out past the rail's outer side, its fixed pad on the upright's back,
        its frame round them beyond the upright's edge (-Y)."""
        zs = (z - 15.0, z + 15.0)
        return [box("a C-clamp's screw", (east_w, east_w + 4 * IN), (yc - 15.0, yc + 15.0), zs),
                box("a C-clamp's pad", (-IN - 20.0, -IN), (yc - 15.0, yc + 15.0), zs),
                box("a C-clamp's frame", (-IN - 20.0, east_w + 20.0), (plate_y - 2 * IN, plate_y), zs)]

    fixtures["fr-top-frame-15-side-rail-pin"] = {"solids": [
        table(rail_bed),
        box("the rail upright", (-IN, 0.0), (plate_y, 0.0), (rail_bed, up_top)),
        box("the angle plate's leg", (-IN / 2 - 2 * IN, -IN / 2 + 2 * IN), (plate_y - plate_t, plate_y), (rail_bed, rail_bed + 4 * IN)),
        box("the angle plate's foot", (-IN / 2 - 2 * IN, -IN / 2 + 2 * IN), (plate_y - 4 * IN, plate_y), (rail_bed, rail_bed + plate_t)),
        *c_clamp(upper_clamp),
        *c_clamp(lower_clamp),
    ]}
    column_solids: dict[str, list[dict[str, Any]]] = {}

    # Where a later run stands on a face this file cuts: (program, supports
    # in its frame). 11: after the turn end for end the 6 in parallels (their
    # set is symmetric about X0 and Y's middle) bear on side 1 where Z0
    # stays. 02: file 03's parallels on the outer side's flanges. 05:
    # file 08's parallels on EAST's faced top (its inner side trimmed by
    # file 06 first). 06: file 09's on the inner sides, WEST raw, EAST faced.
    # 16-21: the next side's blocks and crossbar supports on the face cut.
    par = PARALLEL_THICKNESS_MM

    def parallel(name: str, ys: tuple[float, float], top: float, plane: float) -> dict[str, Any]:
        """The later program's parallel ``name`` at ``ys`` (this file's
        frame) on the face at ``top``, taken at ``plane``."""
        return {"name": name, "x": (_r(-PARALLEL_LENGTH_MM / 2), _r(PARALLEL_LENGTH_MM / 2)), "y": tuple(sorted((_r(ys[0]), _r(ys[1])))),
                "top": _r(top), "plane": _r(plane), "along": 0, "min_contact_mm": MIN_CONTACT_MM}

    fixed, moving = "the fixed-jaw parallel", "the moving-jaw parallel"
    support_of: dict[str, list[dict[str, Any]]] = {
        "fr-top-frame-11-crossbar-side": [parallel(fixed, (-par, 0.0), cb_blank_w, cb_blank_w),
                                          parallel(moving, (-hpw, -hpw + par), cb_blank_w, cb_blank_w)],
        "fr-top-frame-02-rails-outer": [parallel(fixed, (-par, 0.0), rail_w, rail_w),
                                        parallel(moving, (-2 * hpw, -2 * hpw + par), rail_w, rail_w)],
        "fr-top-frame-05-side-rails-top": [parallel(fixed, (-east_trim - par, -east_trim), bar_h, east_pw),
                                           parallel(moving, (-east_blank_w, -east_blank_w + par), bar_h, east_pw)],
        "fr-top-frame-06-side-rails-inner": [parallel(fixed, (-par, 0.0), west_blank_w, west_blank_w),
                                             parallel(moving, (east_top_y, east_top_y + par), east_blank_w, east_face)],
    }
    for number, (kind, y_rest) in runs.items():
        if kind == "top":
            continue  # the frame goes on edge next, set by probing
        under, rough = kind.endswith("under"), kind.startswith("rough")
        for k, (where, sign) in enumerate(pair.items()):
            program = f"fr-top-frame-{number + k:02d}-{kind.replace('_', '-')}-{where}"
            flip = 1.0 if under else -1.0
            s = sign * flip
            if under:
                level = y_rest - (under_y - (fa if rough else 0.0))
                current = y_rest - (under_y - (au if rough else fa))
            else:
                level = (top_y + (fa if rough else 0.0)) - y_rest
                current = (top_y + (at if rough else fa)) - y_rest
            seat = {"top": _r(current), "plane": _r(level), "min_contact_mm": MIN_CONTACT_MM}
            # The next run stands on the face this file cuts: the underside
            # is the webs' bottoms, the top the flanges'.
            rail_band, cb_band = (web / 2, crossbar_web_half) if under else (rail_w / 2, bar_half)
            supports = [{"name": "a 1-2-3 block lying on its bar", "x": (_r(x - IN / 2), _r(x + IN / 2)),
                         "y": tuple(sorted((_r(s * col_z - rail_band), _r(s * col_z + rail_band)))), "along": 1, **seat}
                        for x in (-FRAME_BLOCK_X_MM, FRAME_BLOCK_X_MM)]
            # The next side stands this half on the machinist's jack while
            # it is cut, on the fifth block while the other half is.
            jack_y, block_y = s * CB_SUPPORT_MM, s * cb_block
            half = min(SCREW_JACK_RADIUS_MM, cb_band)
            supports += [
                {"name": "the machinist's jack", "x": (_r(bar_x - half), _r(bar_x + half)),
                 "y": (_r(jack_y - SCREW_JACK_RADIUS_MM), _r(jack_y + SCREW_JACK_RADIUS_MM)), "along": 1, **seat},
                {"name": "the fifth block", "x": (_r(bar_x - cb_band), _r(bar_x + cb_band)),
                 "y": tuple(sorted((_r(block_y - IN / 2), _r(block_y + IN / 2)))), "along": 1, **seat},
            ]
            support_of[program] = supports

    # The files whose half lies at -Y as written, turned end for end with
    # the frame (C2): their paths, their checks' shapes and their fixtures.
    for program in sorted(turned):
        for s in programs[program]:
            s["ops"] = [[key, label, [_turned_line(line) for line in lines]] for key, label, lines in s["ops"]]
            s["stock"] = tuple((_r(-hi), _r(-lo)) for lo, hi in s["stock"][:2]) + tuple(s["stock"][2:])
            if s["holes"]:
                s["holes"] = {**s["holes"], "centres": [[_r(-x), _r(-y)] for x, y in s["holes"]["centres"]]}
            if s["keep"]:
                s["keep"] = {"circles": [_turned_shape(c) for c in s["keep"]["circles"]]}
            if s["engage"] is not None:
                s["engage"] = {**s["engage"], "tops": [
                    {**t, **{k: (-t[k][1], -t[k][0]) for k in ("x", "y")}} for t in s["engage"]["tops"]],
                    "lead_ins": [(-x, -y, most) for x, y, most in s["engage"]["lead_ins"]]}
        fixtures[program] = {**fixtures[program], "solids": [_turned_shape(solid) for solid in fixtures[program]["solids"]]}
        if program in support_of:
            support_of[program] = [_turned_shape(support) for support in support_of[program]]
    # 15: the angle plate turned a quarter (its face toward +X, its foot
    # toward -X), so the rail and its upright stand along X, not Y: its
    # paths, its checks' shapes and its fixtures, written in the plate's old
    # frame above, turned with it.
    quartered = "fr-top-frame-15-side-rail-pin"
    for s in programs[quartered]:
        s["ops"] = [[key, label, [_quartered_line(line) for line in lines]] for key, label, lines in s["ops"]]
        (xlo, xhi), (ylo, yhi), *rest = s["stock"]
        s["stock"] = ((ylo, yhi), (_r(-xhi), _r(-xlo)), *rest)
        s["holes"] = {**s["holes"], "centres": [[_r(y), _r(-x)] for x, y in s["holes"]["centres"]]}
    fixtures[quartered] = {**fixtures[quartered], "solids": [_quartered_shape(solid) for solid in fixtures[quartered]["solids"]]}
    # 16-23: the frame and everything standing on the table, each at its own
    # program Y: the rear-most of them, at every Y the files take the
    # spindle to, stays clear of the column's bracket (the table passes
    # under it).
    for number in runs:
        for program in programs:
            if program.startswith((f"fr-top-frame-{number:02d}-", f"fr-top-frame-{number + 1:02d}-")):
                column_solids[program] = [
                    {"name": "the frame", "y": (_r(-rail_edge), _r(rail_edge))},
                    *(s for s in fixtures[program]["solids"] if s["name"] != "the table"),
                ]

    # The clampings on the table (cam_nc holds each to the mill's travel and
    # to the spindle's reach on the table, cnc.toml cnc.pm-30mv): the files
    # each runs, the probe touches the plan makes there (G54 Y: the ball's
    # centre at the face plus its radius and the start's PROBE_START_MM clear), where
    # G54 Y0 stands back from the table's front edge (the table's middle and
    # its middle T-slot TABLE_HALF_WIDTH_MM behind it, the slots
    # T_SLOT_PITCH_MM apart) and the rear-most Y of what stands on the table.
    probe_r = _shop_tool(plan, shop, "probe")["diameter_mm"] / 2
    touch = probe_r + PROBE_START_MM

    def rear_of(program: str, *extra: float) -> float:
        return _r(max([s["y"][1] if "y" in s else s["centre"][1] + s["radius"]
                       for s in fixtures[program]["solids"] if s["name"] != "the table"] + list(extra)))

    frame_y0 = TABLE_HALF_WIDTH_MM - table_offset
    frame_rear = col_z + boss_r  # the bosses stand past the rails' edges
    socket_reach = col_z + socket_r - probe_r
    web_reach = col_z + web / 2 + touch
    # Ops 570 and 610 zero Y on the crossbar pocket's far end wall, touched
    # toward +Y: its near wall stands in front of the table.
    _agree(plan, "frame_pocket_half_mm", pocket_end_z)
    pocket_touch = pocket_end_z - probe_r
    # The gooseneck's four touches (Ops 920, 940), either half's zero.
    goose_reach = abs(goose_z) + goose["nominal_dia"] / 2 - probe_r
    frame_stations = {
        # Setup 17: the web's sides 1.00 short of the pocket's far end, that
        # wall and each cut half's bosses on their outboard side, the ball
        # started .20 off the boss (the plan prints it: from .25 the rear
        # boss's touch passes the spindle's Y reach).
        16: [pocket_touch - IN, pocket_touch, col_z + boss_r + probe_r + 0.20 * IN],
        # Setup 18 touches only inside the E hole, which files 16 and 17
        # drilled from this place.
        18: [],
        # Setup 19: the sockets' touches, the cut rail's web's outer face
        # and the side rails' webs at Y2.0000.
        20: [socket_reach, web_reach, 2 * IN],
        # Setup 20: the sockets' and recesses' touches and the gooseneck's.
        22: [socket_reach, col_z + recess_r - probe_r, goose_reach, -goose_reach],
    }
    clampings = [
        {"name": "14 crossbar ends", "programs": ["fr-top-frame-14-crossbar-ends"],
         # CB's middle over the middle T-slot, the clamps' studs in the
         # front and rear T-slots beside its blocks.
         "table_y0_mm": _r(TABLE_HALF_WIDTH_MM), "rear_mm": rear_of("fr-top-frame-14-crossbar-ends")},
        # The plate's foot centred on the middle T-slot, the upright centred
        # on the plate: Y0 (the upright's face toward you) 1/2 in in front.
        {"name": "15 side rail pin", "programs": [quartered], "reach": {"y": [touch]},
         "table_y0_mm": _r(TABLE_HALF_WIDTH_MM - IN / 2), "rear_mm": rear_of(quartered)},
    ]
    for number, stations in frame_stations.items():
        for k, where in enumerate(pair):
            program = next(name for name in programs if name.startswith(f"fr-top-frame-{number + k:02d}-"))
            clampings.append({"name": f"{number + k} {where} half", "programs": [program], "reach": {"y": stations},
                              "table_y0_mm": _r(frame_y0), "rear_mm": rear_of(program, frame_rear)})
    # Setup 17's jog check, printed once (the bars and the frame's place do
    # not change after it): the lowest and highest G54 Y files 16-23 and
    # their touches take the spindle to.
    frame_ys = [y for stations in frame_stations.values() for y in stations]
    frame_ys += [float(m[1]) for number in runs for program in programs
                 if program.startswith((f"fr-top-frame-{number:02d}-", f"fr-top-frame-{number + 1:02d}-"))
                 for s in programs[program] for op in s["ops"] for line in op[2] for m in [re.search(r"\bY(-?[\d.]+)", line)] if m]
    _agree(plan, "frame_jog_lo_mm", -min(frame_ys))
    _agree(plan, "frame_jog_hi_mm", max(frame_ys))

    # --- jobs and expectations ---
    jobs: list[dict[str, Any]] = []
    slowed: list[tuple[dict[str, Any], dict[str, Any]]] = []
    expect: list[list[Any]] = []
    for program, ops in PROGRAMS:
        if program not in programs:
            if not (len(ops) == 1 and isinstance(ops[0], str) and ops[0] in manual):
                raise ValueError(f"{program}: no sections")
            # The stop parks over the part with no cut: the hole's stock top
            # (file 09's, the same clamping) bounds its air.
            outer_top = max(s["top"] for s in programs["fr-top-frame-09-side-rails-outer"])
            expect += [
                [program, "tap_stop", {"tool": numbers["tap-guide"], "at": manual[ops[0]]["at"], "machine_top": MACHINE_Z_TOP_MM}],
                [program, "air_feed", {"z_top": _r(outer_top)}],
            ]
            continue
        sections = programs[program]
        keys = [tuple(op[0] for op in s["ops"]) for s in sections]
        if tuple(keys) != tuple(tuple(o) for o in ops):
            raise ValueError(f"{program}: sections {keys} are not PROGRAMS' {ops}")
        top = max(s["top"] for s in sections)
        z_min = min(
            min((float(m.group(1)) for line in op[2] for m in re.finditer(r"Z(-?\d+\.\d+)", line)), default=math.inf)
            for s in sections for op in s["ops"]
        )
        expect += [
            [program, "tool_changes", {"z_top": _r(top), "tools": [numbers[s["tool"]] for s in sections], "loads_first": True}],
            [program, "spindle", {"rpm": [[s["rpm"]] for s in sections]}],
            [program, "pauses", {"z_top": _r(top), "count": 0}],
            [program, "depth", {"z_min": _r(z_min)}],
            [program, "fixtures", {"tools": stacks[program], **fixtures[program]}],
        ]
        if program in support_of:
            expect.append([program, "supports", {"tools": stacks[program], "supports": support_of[program]}])
        if program in column_solids:
            expect.append([program, "column", {"solids": column_solids[program], "reach": _r(COLUMN_REACH_MM), "floor": COLUMN_FLOOR_MM}])
        for k, s in enumerate(sections):
            checks: list[list[Any]] = [["air_feed", {"z_top": _r(s["top"])}]]
            if s["holes"]:
                checks += [
                    ["holes", {"centres": s["holes"]["centres"], "z_bottom": s["holes"]["z_bottom"]}],
                    ["rapids_clear", {"z_top": _r(s["top"]), "open_holes": [c[:2] for c in s["holes"]["centres"]]}],
                ]
            else:
                checks.append(["rapids_clear", {"z_top": _r(s["top"])}])
            if s["keep"]:
                checks.append(["keep_out", {"radius": s["dia"] / 2, **s["keep"]}])
            if s["pecks"]:
                checks.append(["pecks", s["pecks"]])
            if s["engage"] is not None:
                checks.append(["engagement", {
                    "stock": s["stock"], "radius": s["dia"] / 2, "max_radial": _cut(plan, s["label"], "radial_woc_mm"),
                    "opening_radial": s["dia"], "plunge_feed": s["plunge"], "cell": ENGAGEMENT_CELL_MM, "rate": s["dia"],
                    **s["engage"],
                }])
            expect += [[f"{program}@{k}", check, kwargs] for check, kwargs in checks]
            jobs.append({**{key: s[key] for key in ("tool", "rpm", "feed", "plunge", "wide", "dia", "shape", "label", "stock", "ops")},
                         **{key: s[key] for key in ("flutes", "tip_angle") if key in s}})
            if s["wide"] is not None:
                slowed.append((jobs[-1], s["engage"]))
    # Last: it replays each program over its stock, after every cheaper check.
    for job, engage in slowed:
        job["ops"] = [[key, label, _slow_wide(lines, job["stock"], engage.get("tops", ()), job["dia"] / 2,
                                              _cut(plan, job["label"], "radial_woc_mm"), engage["cell"])]
                      for key, label, lines in job["ops"]]
    return {
        "stem": STEM,
        "step": step_path,
        "comment": COMMENT,
        "frames": {"model": {"origin": [0.0, 0.0, 0.0], "axes": [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]}},
        "names": names,
        "numbers": numbers,
        "jobs": jobs,
        "manual": manual,
        "expect": expect,
        "clampings": clampings,
    }


def expectations(ctx: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    """(program, ``_gcode.check_<name>``, kwargs) for every posted file."""
    return [(program, check, kwargs) for program, check, kwargs in ctx["expect"]]


def build(ctx: dict[str, Any], rt: Any) -> dict[str, Any]:
    """Runs inside freecadcmd with ``rt`` = ``_freecad_cam_runtime``. One Job per
    section; returns {"ops": {operation key: operation or manual section}}."""
    doc = rt.document()
    frame = ctx["frames"]["model"]
    model = rt.import_step(doc, "Top frame", ctx["step"], frame["origin"], frame["axes"])
    ops: dict[str, Any] = {}
    for section in ctx["jobs"]:
        target = rt.job(doc, section["label"], [model], section["stock"])
        tc = rt.tool_controller(
            doc,
            ctx["names"][section["tool"]],
            ctx["numbers"][section["tool"]],
            section["shape"],
            section["dia"],
            section["rpm"],
            section["feed"],
            section["plunge"],
            flutes=section.get("flutes"),
            tip_angle=section.get("tip_angle"),
        )
        for key, label, lines in section["ops"]:
            if section["wide"] is not None:  # mm/s, as rt.custom fills {feed}
                lines = [line.replace("{wide}", f"{section['wide'] / 60:.6f}") for line in lines]
            ops[key] = rt.custom(target, tc, label, lines)
    ops.update(ctx["manual"])
    rt.generate(doc)
    return {"ops": ops}


# A weldment of nine bar pieces, machined before and after welding in two
# dozen frames; the as-machined report models one blank in one machine frame.
AS_MACHINED_NOT_COVERED = (
    "a weldment of nine bar pieces machined before and after welding;"
    " the as-machined report has no welded blank to start from"
)
