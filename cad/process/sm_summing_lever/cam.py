"""FreeCAD CAM recipe for MHA-SM-03, the summing lever, and its two knife
inserts.

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. Every size of the
lever comes from the feature export (the body's ends, the plate, the web's
side arcs, the pivot cylinder, the ribs' stations, crest, reach, counter
angle and corner radius, the boss, the tapped holes' places, the knife
slots, the knife inserts' stubs); the stock, the hold and the facing
thicknesses from ``plan.toml`` ``[parameters]``; the cutters' diameters and
the cutting settings from the shop (``shop/``) or, for the drills and the
4140 inserts, the plan's own operations. Every path is written here
(``rt.custom``); the body's surfacing paths from a height map of the body:
the lever is the same either side of its mid-plane, so one set of paths,
computed once, is posted for side A and mirrored for side B. Typed here,
because no record carries them: the #2 centre drill's catalogue geometry,
the twist drills' 118° point, the safe and clear heights, the fixtures'
places (the plan's Holding text prints the same), the height-map and
sampling steps.

Route (plan text in ``plan.toml``):

- sm-summing-lever-01-face-a / -02-face-b: the as-cast rectangle in the vise
  on 5/8 in, then 3/4 in parallels (rule T-grip, the plan's Grip note), the
  1/2 in end mill in zigzag passes along the bar: A to
  ``face_a_thickness_mm``, then B to the ribs' crest height.
- Side A up on the table, the end blocks (the blank beyond each end of the
  body) on 1-2-3 blocks under step clamps, a jack under the middle:
  -03-side-a-rough (the 1/2 in end mill level by level, the allowance left
  on every surface), -04-side-a-finish (the 1/4 in end mill: plate and web
  faces, rib walls, boss, the outline's walls to just past the mid-plane),
  -05-side-a-round (the 1/4 in ball: the cylinder, the rib tops, the R.13
  rings), -06-side-a-holes (spot, the twenty #35, the #24 through the boss),
  -07-side-a-slots (the 3/8 in end mill: the plate edge P full depth, the
  X reference on E's end block full depth (each level's way in at its own
  slower feed), each end face's slit from the top
  to just under the knife slot's floor, then each knife slot from its slit).
- Side A up again after the inserts (Setup 10): -39/-40 each slot's floor
  made to its insert; -11 to -30 put the tap guide over each spring hole
  (one file per hole, the operator taps by hand to a tape flag, side B's
  stock still solid under the plate).
- Side B up, set from P and the X reference: -08/-09/-10 mirror -03/-04/-05;
  -31 puts the tap guide over the boss; -32-side-b-ends cuts each end face's
  slit from B down to ``END_SKIN_MM`` short of side A's, the skin that holds
  the body to its end blocks until the bench saws it.
- The inserts (4140, in the vise): -33 to -36 the four flats of both shanks,
  -37-stub-top each stub's sides and upper flanks, -38-stub-bottom its lower
  flanks, the insert turned end for end.

Work frames (G54) on the table: X along the pivot axis (model +Z), X0 the
middle rib's centre; Y0 the pivot axis; Z0 the faced top. Side A: Y = model
+X, Z = model +Y. Side B: the same turned over about X.

Toolpath rules (owner rulings 2026-11-16): plunges at the cutting feed and
only in air, real G0 above the stock.
"""

from __future__ import annotations

import math
import re
from typing import Any

import numpy as np
from scipy import ndimage

STEM = "sm_summing_lever"
COMMENT = "MHA-SM-03 summing lever"
# Rule T-grip (cnc.toml cnc.vise-grip; the plan's Grip note): cam_nc fails
# the task on any vise setup off the rule's parallel.
ENFORCE_GRIP = True
# The tapped holes in tapping order: the twenty spring holes from E, then
# the boss. A literal list, for _cam_programs.program_names (read statically).
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("sm-summing-lever-01-face-a", (("face_a",),)),
    ("sm-summing-lever-02-face-b", (("face_b",),)),
    ("sm-summing-lever-03-side-a-rough", (("a_rough",),)),
    ("sm-summing-lever-04-side-a-finish", (("a_finish",),)),
    ("sm-summing-lever-05-side-a-round", (("a_round",),)),
    (
        "sm-summing-lever-06-side-a-holes",
        (("a_spot",), ("a_drill_36",), ("a_drill_25",)),
    ),
    ("sm-summing-lever-07-side-a-slots", (("a_slots",),)),
    ("sm-summing-lever-08-side-b-rough", (("b_rough",),)),
    ("sm-summing-lever-09-side-b-finish", (("b_finish",),)),
    ("sm-summing-lever-10-side-b-round", (("b_round",),)),
    ("sm-summing-lever-11-tap-01", ("tap_01",)),
    ("sm-summing-lever-12-tap-02", ("tap_02",)),
    ("sm-summing-lever-13-tap-03", ("tap_03",)),
    ("sm-summing-lever-14-tap-04", ("tap_04",)),
    ("sm-summing-lever-15-tap-05", ("tap_05",)),
    ("sm-summing-lever-16-tap-06", ("tap_06",)),
    ("sm-summing-lever-17-tap-07", ("tap_07",)),
    ("sm-summing-lever-18-tap-08", ("tap_08",)),
    ("sm-summing-lever-19-tap-09", ("tap_09",)),
    ("sm-summing-lever-20-tap-10", ("tap_10",)),
    ("sm-summing-lever-21-tap-11", ("tap_11",)),
    ("sm-summing-lever-22-tap-12", ("tap_12",)),
    ("sm-summing-lever-23-tap-13", ("tap_13",)),
    ("sm-summing-lever-24-tap-14", ("tap_14",)),
    ("sm-summing-lever-25-tap-15", ("tap_15",)),
    ("sm-summing-lever-26-tap-16", ("tap_16",)),
    ("sm-summing-lever-27-tap-17", ("tap_17",)),
    ("sm-summing-lever-28-tap-18", ("tap_18",)),
    ("sm-summing-lever-29-tap-19", ("tap_19",)),
    ("sm-summing-lever-30-tap-20", ("tap_20",)),
    ("sm-summing-lever-31-tap-21", ("tap_21",)),
    ("sm-summing-lever-32-side-b-ends", (("b_ends",),)),
    ("sm-summing-lever-33-shank-flat-1", (("flat_1",),)),
    ("sm-summing-lever-34-shank-flat-2", (("flat_2",),)),
    ("sm-summing-lever-35-shank-flat-3", (("flat_3",),)),
    ("sm-summing-lever-36-shank-flat-4", (("flat_4",),)),
    ("sm-summing-lever-37-stub-top", (("stub_sides",), ("stub_top",))),
    ("sm-summing-lever-38-stub-bottom", (("stub_bottom",),)),
    ("sm-summing-lever-39-floor-e", (("floor_e",),)),
    ("sm-summing-lever-40-floor-f", (("floor_f",),)),
)
# Every program loads its own first tool (M6, the tool setter): each setup
# starts on whatever the mill last held, and each tap file on the guide.
LOAD_FIRST_TOOL = tuple(name for name, _ops in PROGRAMS)
# The plan's tools the mill runs, numbered by their places in the plan's
# tool list among these (the taps, the saw and the files are not).
CAM_TOOLS = (
    "em-half",
    "em-quarter",
    "ball-quarter",
    "spot",
    "drill-35",
    "drill-24",
    "em-3-8",
    "tap-guide",
)
# The surfacing programs are tens of thousands of short moves, more than the
# as-machined report's solid cuts can hold; test_sm_summing_lever_process.py
# checks the posted paths against the height map instead.
AS_MACHINED_NOT_COVERED = (
    "3D surfacing in tens of thousands of short moves; the process test checks "
    "every posted path against the body's height map"
)
IN = 25.4
# McMaster 2915A12, #2 plain 60° combined drill and countersink (catalogue
# geometry; the shop record carries its part number only).
CENTRE_DRILL = {
    "pilot_mm": 5 / 64 * IN,
    "pilot_length_mm": 5 / 64 * IN,
    "pilot_point_deg": 118.0,
    "body_mm": 3 / 16 * IN,
    "point_deg": 60.0,
}
DRILL_POINT_DEG = 118.0
# A spot is this much over its drill, the tap's start.
SPOT_OVER_MM = 0.4
# Rapid approach stops this far over the stock; feed from there.
SAFE_MM = 1.0
# Rapids between cuts run this far over the highest clamp.
CLEAR_OVER_MM = 5.0
# Machine Z the tap files retract to (G53), the top of travel.
MACHINE_Z_TOP_MM = 0.0
# The plan's lengths agree with the recipe's to this.
PLAN_TOL_MM = 0.01
# Height-map cell for the roughing and floor masks, and the path steps.
MASK_MM = 0.125
# The stock the surfacing files meet: read on squares this size, averaged over
# this much travel. Depths under LIGHT_MM are the squares' own noise.
CELL_MM = 0.25
TRAVEL_MM = 2.0
LIGHT_MM = 0.05
# Most times a stretch is cut into levels before the recipe gives up.
LEVELLINGS = 6
# Haas Tooling's chart, 4-flute variable pitch: full-width cuts at 80 % of the
# side-milling chip load (shop/common.toml, the 03-0060's slotting setting).
FULL_WIDTH_FEED = 0.8
# The 1/4 in cutters slow to .001 in a tooth where they meet more, no lighter:
# prechips' feed-factor table starts there (shop/common.toml).
LIGHTEST_TOOTH_MM = 0.001 * IN
PATH_MM = 0.25
# A polyline keeps a point wherever dropping it would move the path by more.
CHORD_MM = 0.003
# Height the map gives to air beside the body.
AIR = -1.0e3
# The body's surfacing runs this far into each end block, so no cutter's
# corner is left on the body; the end-face slits cut it off later.
END_RELIEF_MM = 4.064
# The blank's clean-up beyond the body on each long side (as bought 5.25
# wide, the body 5.125 from the boss's tip to P).
STOCK_MARGIN_MM = 1.5875
# Surfacing, read against the plan's milling cuts (axial step, stepover):
# the levels the 1/2 in end mill roughs at (height over the mid-plane), the
# finer levels along the cylinder and over the ribs, the 1/4 in end mill's
# levels at the cylinder's foot and down the outline's walls, the ball's
# steps. Sampled to the body: the crest 15.24, the plate 3.50.
ROUGH_LEVELS_MM = (13.208, 10.668, 8.128, 5.588, 4.008, 1.5, -1.0, -3.43)
FINE_LEVELS_MM = (12.36, 11.51, 9.82, 8.97, 7.28, 6.43, 4.74)
FOOT_LEVELS_MM = tuple(round(3.5 + 0.15 * k, 3) for k in range(14))
OUTLINE_LEVELS_MM = (2.75, 2.0, 1.25, 0.5, -0.254)
ROUGH_ALLOWANCE_MM = 0.508
END_OVERRUN_MM = 0.5
BALL_OVERRUN_MM = 0.4
BALL_STOP_MM = 0.7
# The table's fixtures (plan Holding, Setups 4-5), side A's frame; side B's
# mirrored in Y. Two 1-2-3 blocks, 1 in along X and 2 in along Y, 3 in up,
# each outer face .20 in from the blank's end, spanning Y -1.80 to +.20 in.
BLOCK_INSET_MM = 0.2 * IN
BLOCK_Y_MM = (-1.8 * IN, 0.2 * IN)
# A step clamp's toe on each end block over its block: its inner edge
# 3.70 in from X0 at E, 3.90 in at the far end (set back so the 1/2 in Weldon
# holder's Ø1.374 nose clears the strap at Z = -18.67 mm while still biting
# > 7 mm over each 1-2-3 block); centred 1.30 in to the far side of the axis
# from P, inside the block's span, the toe and the strap .75 in wide, the
# strap running out past the end.
CLAMP_TOE_IN_MM = (3.7 * IN, 3.9 * IN)
CLAMP_Y_MM = (-1.3 * IN - 0.375 * IN, -1.3 * IN + 0.375 * IN)
CLAMP_REACH_MM = 60.0
# The plan's highest clamp top over the faced top.
CLAMP_TOP_MM = 1.5 * IN
# The slits: down this far under the knife slot's floor (side A), and side
# B's stops this short of side A's, the skin left at each end.
SLIT_UNDER_FLOOR_MM = 0.254
# Side A's slots program leaves each knife slot's floor this far high;
# Setup 10 makes each floor to its insert (note 2), the finished floor kept
# this far over the slit's bottom.
FLOOR_LEFT_MM = 0.254
FLOOR_OVER_SLIT_MM = 0.05
# Op 90's least C depth leaves an insert made this far under the sharp
# ridge's h inside the floor window (Op 270).
H_MARGIN_MM = 0.1016
END_SKIN_MM = 0.762
# Side A's X reference on E's end block: a face this far inside the
# shortest blank's end, from Y +.20 to +1.20 in (side A), clear of the
# clamp's strap.
XREF_INSIDE_MM = 0.05 * IN
XREF_Y_MM = (0.2 * IN, 1.2 * IN)
# Full-depth cuts (P, the X reference) go this far under the blank.
UNDER_BLANK_MM = 0.254
# Facing in the vise: the jaws' top over the parallels, the fixed jaw's
# thickness (for its keep-out).
JAW_THICK_MM = 25.0
# The face end mill's flat end (inside its corner chamfer) reaches at least
# this far past both of the blank's gripped faces (_cam_face.stations).
FACE_OVERHANG_MM = 0.5
# The insert blanks in the vise for their flats: on the vise bed, the two
# end to end along the fixed jaw, the first .25 in from the jaws' left end,
# .50 in apart; the 1/4 in end mill in two passes .50 mm either side of
# each round's top. The stubs: each shank on a pair of 1/2 in parallels.
STUB_PARALLEL_MM = 0.5 * IN
INSERT_FIRST_X_MM = 0.25 * IN
INSERT_GAP_MM = 0.5 * IN
FLAT_OFFSET_MM = 0.5
# Each stub cut with its shoulder 1/16 in past the jaws' left end; the 1/4
# in end mill's centre stops its radius short of the shoulder (the root
# left round, R.125 in plan view); the sides cut .02 in under the stub.
STUB_JAW_GAP_MM = 1 / 16 * IN
STUB_UNDER_MM = 0.02 * IN
# The ball's stepover down each flank.
FLANK_STEP_MM = 0.25


def _plan_operations(plan: dict[str, Any]):
    for setup in plan["setups"]:
        yield from setup.get("operations", ())


def _op_with_cut(
    plan: dict[str, Any], name: str
) -> tuple[dict[str, Any], dict[str, Any]]:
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
            raise ValueError(
                f"{what} = {value!r}: only numbers and {{{{process.…}}}} bindings are read"
            )
        value = plan["parameters"][match.group(1)]
    return float(value)


def _cut(plan: dict[str, Any], name: str, key: str) -> float:
    """Field ``key`` of the plan's milling cut ``name``."""
    return _resolve(plan, _op_with_cut(plan, name)[1][key], f"'{name}' {key}")


def _chip_load(plan: dict[str, Any], shop: dict[str, Any], name: str) -> float:
    """Millimetres a tooth, from the shop setting ``name``'s operation names."""
    return float(shop["settings"][_op_with_cut(plan, name)[0]["settings"]]["chip_load_mm_per_tooth"])


def _section(plan: dict[str, Any], name: str) -> float:
    """The section (mm²) the plan's milling cut ``name`` declares."""
    return _cut(plan, name, "axial_doc_mm") * _cut(plan, name, "radial_woc_mm")


def _setting(
    plan: dict[str, Any], shop: dict[str, Any], name: str
) -> tuple[float, float]:
    """(rpm, mm/min) of the shop cutting setting the operation holding cut
    ``name`` names: feed = chip load × flutes × rpm."""
    record = shop["settings"][_op_with_cut(plan, name)[0]["settings"]]
    rpm = float(record["rpm"])
    return rpm, record["chip_load_mm_per_tooth"] * record["flutes"] * rpm


def _shop_tool(plan: dict[str, Any], shop: dict[str, Any], tool: str) -> dict[str, Any]:
    ref = next(t["ref"] for t in plan["tools"] if t["id"] == tool)
    return shop["tools"][ref]


def _r(value: float) -> float:
    """A coordinate as the post prints it (3 places)."""
    return round(float(value) + 0.0, 3)


def _box(
    name: str, x: tuple[float, float], y: tuple[float, float], z_top: float
) -> dict[str, Any]:
    return {"name": name, "x": [x[0], x[1]], "y": [y[0], y[1]], "z_top": z_top}


def _agree(plan: dict[str, Any], key: str, value: float) -> None:
    """A plan parameter the recipe recomputes from the export and the shop."""
    stated = plan["parameters"][key]
    if not math.isclose(stated, value, abs_tol=PLAN_TOL_MM):
        raise ValueError(f"process.{key} {stated:g}, the recipe computes {value:.4f}")


def _spot_depth(dia: float) -> float:
    """Depth below the surface at which the #2 centre drill reaches ``dia``."""
    pilot, body = CENTRE_DRILL["pilot_mm"], CENTRE_DRILL["body_mm"]
    if not 0 < dia <= body or math.isclose(dia, pilot, abs_tol=1e-6):
        raise ValueError(
            f"spot Ø{dia:.3f} is not under the pilot Ø{pilot:.3f} nor between it and the body Ø{body:.3f}"
        )
    if dia < pilot:
        return dia / 2 / math.tan(math.radians(CENTRE_DRILL["pilot_point_deg"] / 2))
    half = math.radians(CENTRE_DRILL["point_deg"] / 2)
    return CENTRE_DRILL["pilot_length_mm"] + (dia - pilot) / 2 / math.tan(half)


def _point(dia: float) -> float:
    """A twist drill's point length."""
    return dia / 2 / math.tan(math.radians(DRILL_POINT_DEG / 2))


def _geometry(features: dict[str, Any]) -> dict[str, Any]:
    """The lever's sizes from the export (mm, model frame: Z along the pivot
    axis, X across, Y through the thickness)."""
    f = features["features"]
    for name in ("plate_top", "plate_underside"):
        if f[name]["plane"]["axis"] != "y":
            raise ValueError(f"{name} is not a Y plane")
    half_t = f["plate_top"]["plane"]["value"]
    if not math.isclose(f["plate_underside"]["plane"]["value"], -half_t, abs_tol=1e-6):
        raise ValueError("the plate is not centred on the pivot axis")
    if not math.isclose(f["web"]["thickness_nominal"], 2 * half_t, abs_tol=1e-6):
        raise ValueError("the web is not the plate's thickness")
    cyl, ribs, boss, web = f["pivot_cylinder"], f["ribs"], f["boss"], f["web"]
    if any(abs(v) > 1e-9 for v in cyl["at"][:2]) or [abs(v) for v in cyl["axis"]] != [
        0.0,
        0.0,
        1.0,
    ]:
        raise ValueError("the pivot cylinder is not on the model's Z axis")
    stations = [*ribs["minus_end_z"], *ribs["middle_z"], *ribs["plus_end_z"]]
    z_minus, z_plus = f["end_far"]["plane"]["value"], f["end_b"]["plane"]["value"]
    if (
        stations != sorted(stations)
        or not math.isclose(stations[0], z_minus)
        or not math.isclose(stations[-1], z_plus)
    ):
        raise ValueError("three ribs, the outer two at the body's ends, are expected")
    if not math.isclose(stations[2], -stations[3]):
        raise ValueError("the middle rib is not centred on Z0")
    crest = ribs["crest_radius_nominal"]
    if not math.isclose(-ribs["extent_y"][0], crest) or not math.isclose(
        ribs["extent_y"][1], crest
    ):
        raise ValueError("the ribs' crests are not the body's highest surfaces")
    tip_x, _, tip_z = boss["at"]
    if abs(tip_z) > 1e-9 or [abs(v) for v in boss["axis"]] != [0.0, 1.0, 0.0]:
        raise ValueError("the boss is not on Z0, along Y")
    taps = f["spring_taps"]
    start = taps["at"]
    slots, stubs = f["knife_slots"], f["knife_stubs"]
    if slots["count"] != 2 or [abs(v) for v in slots["axis"]] != [0.0, 1.0, 0.0]:
        raise ValueError("two knife slots, cut along Y, are expected")
    if not math.isclose(
        slots["plus_inner_z"] + slots["length_nominal"], z_plus, abs_tol=1e-6
    ) or not math.isclose(
        slots["minus_inner_z"] - slots["length_nominal"], z_minus, abs_tol=1e-6
    ):
        raise ValueError("each knife slot runs out through its end face")
    if abs(stubs["ridge_at"][0]) > 1e-9:
        raise ValueError("the knife ridges are not over the pivot axis")
    shank = (
        slots["width_nominal"]
        - (slots["shank_clearance"][0] + slots["shank_clearance"][1]) / 2
    )
    # The insert seated on the slot's floor: the stub's mid-height from the
    # shank's top, and the ridge's place across from the plate-side wall.
    stub_mid = stubs["ridge_at"][1] - stubs["height_nominal"] / 2
    return {
        "z_minus": z_minus,
        "z_plus": z_plus,
        "half_t": half_t,
        "plate_w": f["plate_edge"]["plane"]["value"],
        "cyl_r": cyl["dia_nominal"] / 2,
        "rib_stations": stations,
        "crest_r": crest,
        "rib_reach": ribs["reach_nominal"],
        "counter_deg": ribs["counter_angle_nominal_deg"],
        "corner_r": ribs["corner_r_nominal"],
        "corner_band": tuple(ribs["corner_r"]),
        "tip_x": tip_x,
        "boss_r": boss["dia_nominal"] / 2,
        "boss_h": boss["height_nominal"] / 2,
        "arc_r": web["side_radius_nominal"],
        "arc_plus": (web["side_plus_centre"][0], web["side_plus_centre"][2]),
        "arc_minus": (web["side_minus_centre"][0], web["side_minus_centre"][2]),
        "spring_holes": [
            (start[0], start[2] - k * taps["pitch_basic"]) for k in range(taps["count"])
        ],
        "spring_dia": taps["nominal_dia"],
        "boss_tap_dia": f["boss_tap"]["nominal_dia"],
        "slot_width": slots["width_nominal"],
        "slot_floor": slots["floor_y"],
        "floor_depth_range": tuple(slots["floor_depth_range"]),
        "ridge_above_c": stubs["ridge_above_c_nominal"],
        "slot_inner": (slots["minus_inner_z"], slots["plus_inner_z"]),
        "slot_end_r_max": slots["end_r_max"],
        "shank": shank,
        "shank_length": slots["shank_length_nominal"],
        "ridge_from_wall": slots["ridge_from_wall_nominal"],
        "stub_length": stubs["length_nominal"],
        "stub_half": stubs["ridge_from_side_nominal"],
        "stub_height": stubs["height_nominal"],
        "flank_deg": stubs["flank_to_side_deg"] - 90.0,
        "stub_mid_below_shank_top": slots["floor_y"] + shank - stub_mid,
    }


class _Surface:
    """The body's surface as a height over the mid-plane, h(x, z): the same
    on both sides. The body runs ``end_relief`` long at each end (the end
    ribs, the plate and the cylinder carried through), the end blocks beyond
    stand at +inf, air beside the body at AIR."""

    def __init__(self, g: dict[str, Any]) -> None:
        self.g = g
        relief = g["end_relief"]
        self.z0, self.z1 = g["z_minus"] - relief, g["z_plus"] + relief
        r, reach, t2, rm = g["crest_r"], g["rib_reach"], g["half_t"], g["corner_r"]
        # Where the +X flank leaves the crest and runs into the R.13 blend arc
        # tangent to the plate at X = reach (matching RibProfile).
        cx, cy = reach, t2 + rm
        l2 = cx * cx + cy * cy
        offset = r + rm
        tangent = math.sqrt(l2 - offset * offset)
        nx = (offset * cx - tangent * cy) / l2
        ny = (offset * cy + tangent * cx) / l2
        self.flank = (r * nx, r * ny)
        self.flank_end = (cx - rm * nx, cy - rm * ny)
        self.flank_normal = (nx, ny)
        self.flank_blend_center = (cx, cy)
        tip = g["tip_x"]
        # The middle rib's -X flank: tangent to the crest, from the mid-plane
        # at the boss axis.
        self.counter_x = r * r / tip
        self.counter_slope = r * math.sqrt(1 - (r / tip) ** 2) / (self.counter_x - tip)
        if not math.isclose(
            math.degrees(math.atan(self.counter_slope)), g["counter_deg"], abs_tol=0.01
        ):
            raise ValueError(
                "the middle rib's counter flank is not tangent from the boss axis"
            )
        walls = g["rib_stations"]
        self.ribs = ((self.z0, walls[1]), (walls[2], walls[3]), (walls[4], self.z1))
        self.bays = ((walls[1], walls[2]), (walls[3], walls[4]))

    def rib(self, x: Any, middle: bool) -> Any:
        g = self.g
        r, reach, rm = g["crest_r"], g["rib_reach"], g["corner_r"]
        fx, _ = self.flank
        ex, _ = self.flank_end
        nx, ny = self.flank_normal
        cx, cy = self.flank_blend_center
        # Each X takes the one branch its place selects (crest, flank,
        # blend), evaluated there alone.
        x = np.asarray(x, float)
        h = np.empty(x.shape)
        crest = x <= fx
        flank = ~crest & (x <= ex)
        blend = ~crest & ~flank
        h[crest] = np.sqrt(np.clip(r * r - x[crest] * x[crest], 0.0, None))
        h[flank] = (r - nx * x[flank]) / ny
        h[blend] = cy - np.sqrt(np.clip(rm * rm - (x[blend] - cx) ** 2, 0.0, None))
        h[x > reach] = AIR
        if middle:
            counter = x < self.counter_x
            h[counter] = (x[counter] - g["tip_x"]) * self.counter_slope
            h[x < g["tip_x"]] = AIR
            return h
        h[x < -r] = AIR
        return h

    def cyl_radius(self, z: Any) -> Any:
        """The pivot cylinder's radius at ``z``: the corner radius swells it
        to the crest against each rib wall."""
        g = self.g
        rm = g["corner_r"]
        rho = np.full(np.shape(z), g["cyl_r"])
        for a, b in self.bays:
            for d in (z - a, b - z):
                ring = (
                    g["cyl_r"]
                    + rm
                    - np.sqrt(np.clip(rm * rm - (rm - d) ** 2, 0.0, None))
                )
                rho = np.where(
                    (d >= 0.0) & (d < rm), np.minimum(ring, g["crest_r"]), rho
                )
        return rho

    def side_x(self, z: Any) -> Any:
        """X of the web's -X edge at ``z`` (the side arcs, the boss axis
        between them); +inf beyond the arcs' ends."""
        g = self.g
        out = np.full(np.shape(z), np.inf)
        for (cx, cz), sign in ((g["arc_plus"], 1.0), (g["arc_minus"], -1.0)):
            dz = z - cz
            x = cx + np.sqrt(np.clip(g["arc_r"] ** 2 - dz * dz, 0.0, None))
            out = np.where(
                (np.abs(dz) <= g["arc_r"]) & (sign * z >= g["boss_r"]) & (x <= 0.0),
                x,
                out,
            )
        return np.where(np.abs(z) <= g["boss_r"], g["tip_x"], out)

    def cyl_edge_x(self, z: Any, level: float) -> Any:
        """Unsigned |x| of the pivot cylinder plus its R.13 plate/web root
        fillet at height ``level`` over the mid-plane."""
        g = self.g
        rho = self.cyl_radius(z)
        t2, rm = g["half_t"], g["corner_r"]
        bare = np.sqrt(np.clip(rho * rho - level * level, 0.0, None))
        if level < t2 or level >= t2 + rm:
            return bare
        cy = t2 + rm
        cx = np.sqrt(np.clip((rho + rm) ** 2 - cy * cy, 0.0, None))
        ty = cy * rho / (rho + rm)
        fillet = cx - np.sqrt(np.clip(rm * rm - (cy - level) ** 2, 0.0, None))
        return np.where(level < ty, np.maximum(bare, fillet), bare)

    def __call__(self, x: Any, z: Any) -> Any:
        g = self.g
        x, z = np.broadcast_arrays(np.asarray(x, float), np.asarray(z, float))
        given = x.shape
        x, z = np.atleast_1d(x, z)
        shape = x.shape
        # Each term reads x alone, z alone, or both elementwise. The x-only
        # and z-only parts run over the coordinates' distinct rows or columns
        # (a probe disc slides along one of them); each raising term runs only
        # where it can raise h (h never stands under AIR, so elsewhere its
        # max(h, AIR) leaves h): the same arithmetic on fewer elements, so
        # every height is unchanged.
        x, z = _collapsed(x), _collapsed(z)
        t2, rm = g["half_t"], g["corner_r"]
        on_plate = (x >= 0.0) & (x <= g["plate_w"])
        on_web = (x <= 0.0) & (x >= self.side_x(z))
        on_face = on_plate | on_web
        h = np.where(on_face, t2, AIR)
        if h.shape != shape:
            h = np.array(np.broadcast_to(h, shape))

        def lift(mask: Any, height, *operands: Any) -> None:
            """h = max(h, height(*operands)) where ``mask`` holds (a mask
            that varies along one axis picks whole rows or columns); NaN
            from ``height`` leaves h."""
            varying = [k for k, n in enumerate(mask.shape) if n > 1]
            if len(varying) <= 1:
                picks = np.flatnonzero(mask)
                if not picks.size:
                    return
                index = tuple(picks if k in varying else slice(None) for k in range(len(shape)))
            else:
                index = np.nonzero(np.broadcast_to(mask, shape))
                if not index[0].size:
                    return
            value = height(*(np.broadcast_to(o, shape)[index] for o in operands))
            h[index] = np.fmax(h[index], value)

        rho = self.cyl_radius(z)
        ax = np.abs(x)
        lift(ax <= rho, lambda r, a: np.sqrt(np.clip(r * r - a * a, 0.0, None)), rho, ax)
        # Pivot cylinder to plate/web longitudinal R.13 root fillets.
        cy = t2 + rm
        cx = np.sqrt(np.clip((rho + rm) ** 2 - cy * cy, 0.0, None))
        tx = cx * rho / (rho + rm)
        lift(
            on_face & (ax >= tx) & (ax <= cx),
            lambda c, a: cy - np.sqrt(np.clip(rm * rm - (c - a) ** 2, 0.0, None)),
            cx, ax,
        )
        # Three transverse ribs and their R.13 root fillets into plate/web.
        # A fillet reaches about rm off its wall (d_max <= rm but for rounding).
        for index, (a, b) in enumerate(self.ribs):
            middle = index == 1
            lift((z >= a) & (z <= b), lambda xs, m=middle: self.rib(xs, m), x)
            dists = (z - b,) if index == 0 else (a - z,) if index == 2 else (z - b, a - z)
            for d in dists:

                def rib_root(xs: Any, ds: Any, face: Any, m: bool = middle) -> Any:
                    w = np.clip(self.rib(xs, m) - t2, 0.0, None)
                    d_max = np.where(
                        w >= rm, rm, np.sqrt(np.clip(2.0 * rm * w - w * w, 0.0, None))
                    )
                    root = t2 + rm - np.sqrt(np.clip(rm * rm - (d_max - ds) ** 2, 0.0, None))
                    return np.where(face & (ds < d_max), root, np.nan)

                lift((d >= 0.0) & (d <= rm + 1e-6), rib_root, x, d, on_face)
        # Counter-spring anchor boss and its R.13 base fillet into the -X web
        # (both within boss_r + rm of its axis).
        def boss(xs: Any, zs: Any, web: Any) -> Any:
            r_boss = np.hypot(xs - g["tip_x"], zs)
            d_boss = r_boss - g["boss_r"]
            root = t2 + rm - np.sqrt(np.clip(rm * rm - (rm - d_boss) ** 2, 0.0, None))
            top = np.where(r_boss <= g["boss_r"], g["boss_h"], AIR)
            return np.maximum(top, np.where(web & (d_boss >= 0.0) & (d_boss < rm), root, AIR))

        lift(np.abs(z) <= g["boss_r"] + rm + 1e-6, boss, x, z, on_web)
        return np.where((z >= self.z0) & (z <= self.z1), h, np.inf).reshape(given)

    def outline_x(self, z: Any, level: float) -> Any:
        """X of the body's -X outline at height ``level`` under the faces:
        the web's edge, else the cylinder (the crest at the end ribs)."""
        g = self.g
        rho = self.cyl_radius(z)
        for index in (0, 2):
            a, b = self.ribs[index]
            rho = np.where((z >= a) & (z <= b), g["crest_r"], rho)
        high = max(level, 0.0)
        boss = g["tip_x"] - np.sqrt(np.clip(g["boss_r"] ** 2 - z * z, 0.0, None))
        web = np.where(np.abs(z) <= g["boss_r"], boss, self.side_x(z))
        return np.minimum(web, -np.sqrt(np.clip(rho * rho - high * high, 0.0, None)))


def _collapsed(a: Any) -> Any:
    """``a`` with each axis along which it does not vary cut to length one."""
    for axis in range(a.ndim):
        if a.shape[axis] > 1:
            first = a[(slice(None),) * axis + (slice(0, 1),)]
            if a.strides[axis] == 0 or (a == first).all():
                a = first
    return a


class _Path:
    """Moves of one operation in the side's own coordinates (x across, z
    along the pivot, h over the mid-plane): ``("R", x, z, h)`` rapid,
    ``("F", x, z, h)`` feed, ``("W", x, z, h)`` the slower feed (a wide or heavy cut)."""

    def __init__(self, top: float, clear: float) -> None:
        self.top, self.clear = top, clear
        self.moves: list[tuple[str, float, float, float]] = []
        self.at: tuple[float, float, float] | None = None
        self.entries: list[tuple[float, float, float]] = []

    def enter(self, x: float, z: float, h: float) -> None:
        """Rapid over (x, z), feed straight down to ``h``."""
        self.retract()
        self.moves += [
            ("R", x, z, self.clear),
            ("R", x, z, self.top + SAFE_MM),
            ("F", x, z, h),
        ]
        self.entries.append((x, z, h))
        self.at = (x, z, h)

    def cut(self, x: float, z: float, h: float | None = None) -> None:
        assert self.at is not None
        h = self.at[2] if h is None else h
        if (x, z, h) != self.at:
            self.moves.append(("F", x, z, h))
            self.at = (x, z, h)

    def follow(self, points: Any, h: float | None = None) -> None:
        for point in points:
            self.cut(
                float(point[0]),
                float(point[1]),
                h if len(point) < 3 else float(point[2]),
            )

    def retract(self) -> None:
        if self.at is not None:
            self.moves.append(("R", self.at[0], self.at[1], self.clear))
            self.at = None

    def gcode(self, sign: float) -> list[str]:
        """G-code in the side's work frame: X = z, Y = ``sign`` × x, Z = h
        under the top."""
        lines, fed = [f"G0 Z{_r(self.clear - self.top):.3f}"], None
        last: tuple[Any, Any, Any] = (None, None, _r(self.clear - self.top))
        for kind, x, z, h in self.moves:
            here = (_r(z), _r(sign * x), _r(h - self.top))
            if here == last:
                continue
            words = "".join(
                f" {axis}{value:.3f}"
                for axis, value, old in zip(
                    "XYZ", here, last or (None, None, None), strict=True
                )
                if value != old
            )
            if kind == "R":
                lines.append(f"G0{words}")
                fed = None
            else:
                feed = "{plunge}" if kind == "W" else "{feed}"
                lines.append(f"G1{words}" + ("" if fed == feed else f" F{feed}"))
                fed = feed
            last = here
        return lines


class _Met:
    """What a cutter meets as it runs a path over the blank, on a height
    field of ``CELL_MM`` squares it cuts as it goes."""

    def __init__(self, x: tuple[float, float], z: tuple[float, float], top: float) -> None:
        self.top = float(top)
        self.xs = np.arange(x[0] + CELL_MM / 2, x[1], CELL_MM)
        self.zs = np.arange(z[0] + CELL_MM / 2, z[1], CELL_MM)
        self.h = np.full((len(self.xs), len(self.zs)), self.top)

    def under(self, points: Any, radius: float) -> tuple[slice, slice]:
        """The squares a cutter can reach along ``points``."""
        points = np.asarray([point[:2] for point in points], float)
        low, high = points.min(axis=0) - radius, points.max(axis=0) + radius
        return (
            slice(*np.searchsorted(self.xs, (low[0], high[0]))),
            slice(*np.searchsorted(self.zs, (low[1], high[1]))),
        )

    def run(
        self, moves: list[tuple[str, float, float, float]], radius: float, ball: bool = False
    ) -> list[tuple[int, Any, float, float, float, float]]:
        """Run ``moves``, one row per millimetre of feed (and per straight
        descent): its move, where it ends, its length, the deepest stock it
        meets, and the section (mm²) and width (mm) of the stock it takes off,
        averaged over the TRAVEL_MM up to there."""
        rows: list[tuple[int, Any, float, float, float, float]] = []
        # Length, volume and area of the steps of this feed run still in reach.
        back: list[tuple[float, float, float]] = []
        at: Any = None
        for index, (kind, *end) in enumerate(moves):
            start, at = at, np.array(end)
            if kind == "R" or start is None:
                back = []
                continue
            if math.dist(start[:2], at[:2]) < 1e-6:
                back = []
                rows.append((index, at, 0.0, self._take(start, at, radius, ball)[2], 0.0, 0.0))
                continue
            # Along the path, down a wall too: the feed is.
            count = max(1, math.ceil(math.dist(start, at)))
            length = math.dist(start, at) / count
            for k in range(count):
                a = start + (at - start) * k / count
                b = start + (at - start) * (k + 1) / count
                volume, area, deep = self._take(a, b, radius, ball)
                back.append((length, volume, area))
                while sum(step[0] for step in back[1:]) >= TRAVEL_MM - 1e-6:
                    back.pop(0)
                reach = max(sum(step[0] for step in back), 1.0)
                rows.append((
                    index, b, length, deep,
                    sum(step[1] for step in back) / reach,
                    min(sum(step[2] for step in back) / reach, 2 * radius),
                ))
        return rows

    def _take(self, a: Any, b: Any, radius: float, ball: bool) -> tuple[float, float, float]:
        i, j = self.under((a, b), radius)
        here = self.h[i, j]
        if not here.size or min(a[2], b[2]) >= here.max() - 1e-3:
            return 0.0, 0.0, 0.0
        x, z = self.xs[i, None], self.zs[None, j]
        dx, dz, dh = b - a
        square = dx * dx + dz * dz
        along = np.clip(((x - a[0]) * dx + (z - a[1]) * dz) / square, 0.0, 1.0) if square else 1.0
        floor = np.full(here.shape, np.inf)
        # The cutter where it passes nearest, and on a slope at both ends too.
        for t in (along, 0.0, 1.0) if square and dh else (along,):
            off = (x - a[0] - t * dx) ** 2 + (z - a[1] - t * dz) ** 2
            low = a[2] + t * dh + (radius - np.sqrt(np.clip(radius**2 - off, 0.0, None)) if ball else 0.0)
            floor = np.where(off < radius**2, np.minimum(floor, low), floor)
        cut = here > floor + 1e-3
        if not cut.any():
            return 0.0, 0.0, 0.0
        depth = (here - floor)[cut]
        here[cut] = floor[cut]
        cell = CELL_MM**2
        return float(depth.sum()) * cell, float(cut.sum()) * cell, float(depth.max())


def _to_the_stock(
    path: _Path, met: _Met, radius: float, over: Any, most: float = math.inf, ball: bool = False
) -> None:
    """Fit ``path`` to the stock it meets. Where that is more than ``most``
    (mm²) of section, the stretch runs in levels first. Where it is ``over``
    (of the section and width), or straight down, it runs at the slower feed
    (kind "W")."""
    out: list[tuple[str, float, float, float]] = []
    k = 0
    while k < len(path.moves):
        if path.moves[k][0] == "R":
            out.append(path.moves[k])
            k += 1
            continue
        last = k
        while last + 1 < len(path.moves) and path.moves[last + 1][0] != "R":
            last += 1
        # One feed run, from the rapid it leaves.
        run = [out[-1], *path.moves[k : last + 1]]
        reach = met.under([move[1:] for move in run], radius)
        before = met.h[reach].copy()
        for _again in range(LEVELLINGS):
            rows = met.run(run, radius, ball)
            if not any(row[4] > most for row in rows):
                break
            met.h[reach] = before
            run = [run[0], *_levelled(run[0][1:], rows, most, met.top)]
        else:
            raise ValueError(f"a cut still meets more than {most:.2f} mm² after {LEVELLINGS} levellings")
        heavy = [row[3] > LIGHT_MM and (row[2] == 0.0 or over(row[4], row[5])) for row in rows]
        # A millimetre early and a millimetre long.
        out += [
            ("W" if any(heavy[max(n - 1, 0) : n + 2]) else "F", *map(float, row[1]))
            for n, row in enumerate(rows)
        ]
        k = last + 1
    path.moves = _straight(out)


def _levelled(
    start: tuple[float, float, float], steps: list[Any], most: float, top: float
) -> list[tuple[str, float, float, float]]:
    """The feed run ``steps`` read from ``start``, each stretch over ``most``
    in levels first: up over where it starts (the cutter stands there), along
    it that much higher, back the same way, down to the next level, and last
    the stretch itself. Over the same line the cutter only ever stands
    higher, so nothing it leaves is touched."""
    spans: list[list[int]] = []
    for n, row in enumerate(steps):
        if row[4] <= most:
            continue
        # The section is read over the travel before it, so start there.
        first, travel = n, steps[n][2]
        while first > 0 and travel < TRAVEL_MM + 1.0 and steps[first - 1][2] > 0.0:
            first -= 1
            travel += steps[first][2]
        if spans and first <= spans[-1][1] + 2:
            spans[-1][1] = n
        else:
            spans.append([first, n])
    out: list[tuple[str, float, float, float]] = []
    done = 0
    for first, end in spans:
        out += [("F", *step[1]) for step in steps[done:first]]
        line = [steps[first - 1][1] if first else start, *(step[1] for step in steps[first : end + 1])]
        worst = max(range(first, end + 1), key=lambda n: steps[n][4])
        # The deepest stock its section was read over.
        window = range(max(first, worst - math.ceil(TRAVEL_MM) - 1), worst + 1)
        deep = max(steps[n][3] for n in window)
        count = math.ceil(steps[worst][4] / most)
        for level in range(count - 1, 0, -1):
            raised = [("F", q[0], q[1], max(q[2], min(q[2] + deep * level / count, top))) for q in line]
            out += raised + raised[-2::-1]
        out += [("F", *q) for q in line]
        done = end + 1
    return _straight(out + [("F", *step[1]) for step in steps[done:]])


def _surfacing(surface: _Surface, s: dict[str, Any]) -> tuple[_Path, _Path, _Path]:
    """The rough, finish and round paths of a side, in order on ``blank``:
    the rough's wide moves at the full-width feed, the finish and the round
    slowed where they meet more than their declared section, in levels where
    slowing is not enough."""
    rough, finish, round_ = _rough(surface, s), _finish(surface, s), _round(surface, s)
    met = _Met(*s["blank"], surface.g["top"])
    _to_the_stock(rough, met, s["rough_dia"] / 2, lambda _section, width: width > s["rough_woc"] + CELL_MM)
    for path, dia, most, slower, ball in (
        (finish, s["finish_dia"], s["finish_section"], s["finish_slower"], False),
        (round_, s["ball_dia"], s["round_section"], s["round_slower"], True),
    ):
        # At the slower feed the same load takes that much more section.
        _to_the_stock(
            path, met, dia / 2, lambda section, _width, most=most: section > most, most / slower, ball
        )
    return rough, finish, round_


def _straight(moves: list[tuple[str, float, float, float]]) -> list[tuple[str, float, float, float]]:
    """``moves`` without the feed points standing on the line between their
    neighbours (a stretch cut into millimetres put back together)."""
    out: list[tuple[str, float, float, float]] = []
    for move in moves:
        while len(out) >= 2 and out[-1][0] == move[0] != "R":
            a, b, c = (np.array(m[1:]) for m in (out[-2], out[-1], move))
            chord, part = c - a, b - a
            length = float(np.linalg.norm(chord))
            along = float(part @ chord) / length if length > 1e-9 else -1.0
            if not 0.0 <= along <= length or float(np.linalg.norm(part - along * chord / length)) > 1e-6:
                break
            out.pop()
        if not out or out[-1][1:] != move[1:] or out[-1][0] == "R" or move[0] == "R":
            out.append(move)
    return out


def _thin(points: Any) -> Any:
    """``points`` (n × k) without those within CHORD_MM of the chord between
    the kept neighbours (Douglas-Peucker)."""
    points = np.asarray(points, float)
    keep = np.zeros(len(points), bool)
    keep[[0, -1]] = True
    stack = [(0, len(points) - 1)]
    while stack:
        a, b = stack.pop()
        if b <= a + 1:
            continue
        chord = points[b] - points[a]
        rel = points[a + 1 : b] - points[a]
        length = float(np.linalg.norm(chord))
        if length < 1e-12:
            dist = np.linalg.norm(rel, axis=1)
        else:
            along = np.clip(rel @ chord / length**2, 0.0, 1.0)
            dist = np.linalg.norm(rel - along[:, None] * chord, axis=1)
        worst = int(np.argmax(dist))
        if dist[worst] > CHORD_MM:
            keep[a + 1 + worst] = True
            stack += [(a, a + 1 + worst), (a + 1 + worst, b)]
    return points[keep]


def _grid(surface: _Surface, margin: float) -> tuple[Any, Any, Any]:
    g = surface.g
    xs = np.arange(
        g["stock_x"][0] - margin, g["stock_x"][1] + margin + MASK_MM / 2, MASK_MM
    )
    zs = np.arange(surface.z0 - margin, surface.z1 + margin + MASK_MM / 2, MASK_MM)
    return xs, zs, surface(xs[:, None], zs[None, :])


def _allowed(height: Any, level: float, radius: float, allowance: float) -> Any:
    """Cells a flat cutter's centre may take at ``level``: ``radius`` +
    ``allowance`` (and a cell) clear of every surface standing higher than
    ``level`` less the allowance, ``radius`` clear of the end blocks."""
    block = np.isinf(height)
    part = ~block & (height + allowance > level + 1e-9)
    ok = ndimage.distance_transform_edt(~part) * MASK_MM > radius + allowance + MASK_MM
    return ok & (
        ndimage.distance_transform_edt(~block) * MASK_MM >= radius + MASK_MM / 2
    )


def _runs(column: Any) -> list[tuple[int, int]]:
    padded = np.concatenate(([False], column, [False]))
    change = np.flatnonzero(padded[1:] != padded[:-1])
    return [
        (int(a), int(b) - 1) for a, b in zip(change[::2], change[1::2], strict=True)
    ]


def _stations(
    surface: _Surface, radius: float, allowance: float, woc: float, inset: float = 0.0
) -> list[float]:
    """Z of the lines across the bar: each bay from wall to wall (``inset``
    more off each wall) no more than ``woc`` apart, each rib's width covered."""
    out: list[float] = []
    for index, (a, b) in enumerate(surface.ribs):
        lo = a + radius + inset if index == 0 else a - radius + min(2 * radius, b - a)
        hi = b - radius - inset if index == 2 else b + radius - min(2 * radius, b - a)
        if index == 1:
            lo = hi = (a + b) / 2
        lo, hi = min(lo, hi), max(lo, hi)
        n = math.ceil((hi - lo) / woc - 1e-9)
        out += [lo + (hi - lo) * k / n for k in range(n + 1)] if n else [(lo + hi) / 2]
    for a, b in surface.bays:
        lo, hi = a + radius + allowance + inset, b - radius - allowance - inset
        n = max(1, math.ceil((hi - lo) / woc - 1e-9))
        out += [lo + (hi - lo) * k / n for k in range(n + 1)]
    out = sorted(out)
    # Between a rib's lines and a bay's: no gap wider than ``woc`` either,
    # so the corners beside a rib's end are reached.
    filled = out[:1]
    for z in out[1:]:
        n = math.ceil((z - filled[-1]) / woc - 1e-9)
        filled += (
            [filled[-1] + (z - filled[-1]) * k / n for k in range(1, n + 1)]
            if n > 1
            else [z]
        )
    return filled


def _clear_segment(
    ok: Any, xs: Any, zs: Any, a: tuple[float, float], b: tuple[float, float]
) -> bool:
    n = max(2, int(math.hypot(b[0] - a[0], b[1] - a[1]) / (MASK_MM / 2)) + 1)
    i = np.rint((np.linspace(a[0], b[0], n) - xs[0]) / MASK_MM).astype(int)
    k = np.rint((np.linspace(a[1], b[1], n) - zs[0]) / MASK_MM).astype(int)
    if i.min() < 0 or k.min() < 0 or i.max() >= len(xs) or k.max() >= len(zs):
        return False
    return bool(ok[i, k].all())


def _lines(
    surface: _Surface,
    grid: tuple[Any, Any, Any],
    level: float,
    radius: float,
    allowance: float,
    stations: list[float],
    need: Any = None,
) -> tuple[Any, list[tuple[int, float, float, bool, bool]]]:
    """The lines along x a flat cutter takes at ``level``: (station index,
    x0, x1, open at x0, open at x1); an end is open where the whole cutter
    is off the stock. ``need`` keeps only the cells worth cutting."""
    xs, zs, height = grid
    g = surface.g
    ok = _allowed(height, level, radius, allowance)
    lines = []
    for index, z in enumerate(stations):
        k = int(round((z - zs[0]) / MASK_MM))
        column = ok[:, k]
        if need is not None:
            column = column & need[:, k]
        for i0, i1 in _runs(column):
            if (i1 - i0) * MASK_MM < 1.0:
                continue
            x0, x1 = float(xs[i0]), float(xs[i1])
            lines.append(
                (
                    index,
                    x0,
                    x1,
                    x0 <= g["stock_x"][0] - radius,
                    x1 >= g["stock_x"][1] + radius,
                )
            )
    return ok, lines


def _link_lines(
    path: _Path,
    grid: tuple[Any, Any, Any],
    ok: Any,
    level: float,
    stations: list[float],
    lines: list[tuple[int, float, float, bool, bool]],
    skip_under: float,
) -> None:
    """Cut ``lines`` at ``level``: enter each chain at an open end, in air,
    and link to a line of the next station wherever the straight move
    between their ends is clear; never plunge."""
    xs, zs, _ = grid
    todo = list(lines)
    done: list[tuple[int, float, float, bool, bool]] = []

    def ends(
        line: tuple[int, float, float, bool, bool],
    ) -> tuple[tuple[float, float], tuple[float, float]]:
        return (line[1], stations[line[0]]), (line[2], stations[line[0]])

    def run(line: tuple[int, float, float, bool, bool], start: int) -> None:
        todo.remove(line)
        done.append(line)
        far = ends(line)[1 - start]
        path.cut(far[0], far[1])

    def linked(
        here: tuple[float, float], index: int, pool: Any
    ) -> tuple[Any, int] | None:
        best = None
        for line in pool:
            if abs(line[0] - index) != 1:
                continue
            for start, end in enumerate(ends(line)):
                if _clear_segment(ok, xs, zs, here, end):
                    d = math.hypot(end[0] - here[0], end[1] - here[1])
                    if best is None or d < best[0]:
                        best = (d, line, start)
        return None if best is None else (best[1], best[2])

    while todo:
        line = next((ln for ln in todo if ln[3] or ln[4]), None)
        if line is not None:
            start = 0 if line[3] else 1
            first = ends(line)[start]
            path.enter(first[0], first[1], level)
        else:
            # A closed pocket: back along lines already cut, from an open
            # end, to the nearest line that links to it.
            route = None
            trails = [
                [ends(old)[0 if old[3] else 1], ends(old)[1 if old[3] else 0], old]
                for old in done
                if old[3] or old[4]
            ]
            seen = {id(trail[-1]) for trail in trails}
            while trails and route is None:
                trail = trails.pop(0)
                old = trail[-1]
                for turn in ends(old):
                    points = trail[:-1] + ([turn] if turn != trail[-2] else [])
                    hit = linked(turn, old[0], todo)
                    if hit is not None:
                        route = (points, hit)
                        break
                    for other in done:
                        if id(other) in seen or abs(other[0] - old[0]) != 1:
                            continue
                        for k, end in enumerate(ends(other)):
                            if _clear_segment(ok, xs, zs, turn, end):
                                seen.add(id(other))
                                trails.append(points + [end, ends(other)[1 - k], other])
                                break
            if route is None:
                # A pocket shorter than the cutter's radius that nothing
                # reaches is left to the finishing cutter.
                short = [ln for ln in todo if ln[2] - ln[1] < skip_under]
                if not short:
                    raise ValueError(
                        f"level {level:.3f}: {len(todo)} lines cannot be reached without a plunge"
                    )
                for ln in short:
                    todo.remove(ln)
                continue
            path.enter(route[0][0][0], route[0][0][1], level)
            for point in route[0][1:]:
                path.cut(point[0], point[1])
            line, start = route[1]
            first = ends(line)[start]
            path.cut(first[0], first[1])
        while True:
            run(line, start)
            assert path.at is not None
            hit = linked((path.at[0], path.at[1]), line[0], todo)
            if hit is None:
                break
            line, start = hit
            first = ends(line)[start]
            path.cut(first[0], first[1])
    path.retract()


def _hug(
    surface: _Surface,
    bay: tuple[float, float],
    side: float,
    level: float,
    radius: float,
    allowance: float,
) -> Any:
    """The line along a bay at ``level`` beside the cylinder (and its R.13
    root fillet), ``side`` = ±1 its X side: [(x, z)], the cutter ``allowance``
    off the cylinder/fillet and the rib walls (and their R.13 root fillets) at
    each end."""
    g = surface.g
    t2, rm = g["half_t"], g["corner_r"]
    d_rib = (
        rm - math.sqrt(max(0.0, rm * rm - (t2 + rm - level) ** 2))
        if t2 <= level < t2 + rm
        else 0.0
    )
    reach = radius + allowance
    z_lo, z_hi = bay[0] + reach + d_rib, bay[1] - reach - d_rib
    z = np.arange(z_lo, z_hi + PATH_MM / 2, PATH_MM)
    z = np.append(z[z < z_hi - 1e-6], z_hi)
    dz = np.linspace(-reach, reach, 241)
    near = np.clip(z[:, None] + dz[None, :], bay[0] + 1e-9, bay[1] - 1e-9)
    edge = surface.cyl_edge_x(near, level)
    x = np.max(
        edge + np.sqrt(np.clip(reach * reach - (near - z[:, None]) ** 2, 0.0, None)),
        axis=1,
    )
    return _thin(np.column_stack((side * x, z)))


def _rough(surface: _Surface, s: dict[str, Any]) -> _Path:
    """The 1/2 in end mill: lines across the bar level by level down to the
    faces, then down past the mid-plane outside the outline; then the finer
    levels along the cylinder and over the ribs."""
    g = surface.g
    radius, allowance = s["rough_dia"] / 2, s["allowance"]
    grid = _grid(surface, radius + 2.0)
    # The mask reads a line's clearance to within a cell and a half.
    stations = _stations(surface, radius, allowance, s["rough_woc"], 1.6 * MASK_MM)
    path = _Path(g["top"], s["clear"])
    floor = g["half_t"] + allowance
    for level in s["rough_levels"]:
        ok, lines = _lines(surface, grid, level, radius, allowance, stations)
        _link_lines(path, grid, ok, level, stations, lines, radius)
        if level < g["half_t"]:
            # Along the web's edge, so the lines' ends leave an even allowance.
            reach = radius + allowance
            z = np.arange(
                surface.bays[0][0] + reach,
                surface.bays[1][1] - reach + PATH_MM / 2,
                PATH_MM,
            )
            dz = np.linspace(-reach, reach, 241)
            x = np.min(
                surface.outline_x(z[:, None] + dz[None, :], g["half_t"])
                - np.sqrt(np.clip(reach**2 - dz[None, :] ** 2, 0.0, None)),
                axis=1,
            )
            line = _thin(np.column_stack((x, z)))
            off = g["stock_x"][0] - radius - 1.0
            path.enter(off, float(line[0][1]), level)
            path.follow(line)
            path.cut(off, float(line[-1][1]))
    path.retract()
    # Finer levels: one line along each side of the cylinder in each bay,
    # entered sideways from over the face, and one line over each rib.
    rib_stations = [
        k for k, z in enumerate(stations) if any(a <= z <= b for a, b in surface.ribs)
    ]
    # Lines a full cutter and allowance off every rib: cut at every level.
    bay_stations = [
        z
        for z in stations
        if any(
            a + radius + allowance <= z <= b - radius - allowance
            for a, b in surface.bays
        )
    ]
    for level in s["fine_levels"]:
        for bay in surface.bays:
            for side in (1.0, -1.0):
                line = _hug(
                    surface,
                    bay,
                    side,
                    level - allowance,
                    radius,
                    allowance + 1.6 * MASK_MM,
                )
                lead = side * (
                    math.sqrt(g["crest_r"] ** 2 - floor**2) + radius + allowance + 1.0
                )
                if abs(lead) <= abs(line[0][0]):
                    raise ValueError(
                        "the fine levels' entry is not clear of the cylinder"
                    )
                # Down on the bay's second line, then sideways into the strip
                # the coarse levels' lines leave along the rib's wall.
                second = min(z for z in bay_stations if z > float(line[0][1]) + s["rough_woc"] / 2)
                path.enter(lead, second, level)
                path.cut(lead, float(line[0][1]))
                path.follow(line)
                path.cut(lead, float(line[-1][1]))
        ok, lines = _lines(surface, grid, level, radius, allowance, stations)
        xs, zs, _ = grid
        for index, x0, x1, open0, open1 in lines:
            if index not in rib_stations:
                continue
            z = stations[index]
            if open0 or open1:
                path.enter(x0 if open0 else x1, z, level)
                path.cut(x1 if open0 else x0, z)
                continue
            # Closed at both ends: in sideways from the bay beside the rib,
            # already cut below this level.
            middle = (x0 + x1) / 2
            beside = next(
                (
                    zb
                    for zb in sorted(bay_stations, key=lambda zb: abs(zb - z))[:2]
                    if _clear_segment(ok, xs, zs, (middle, zb), (middle, z))
                ),
                None,
            )
            if beside is None:
                if x1 - x0 < radius:
                    continue
                raise ValueError(
                    f"level {level:.3f}: the line over the rib at Z{z:.3f} cannot be reached"
                )
            path.enter(middle, beside, level)
            path.cut(middle, z)
            path.cut(x0, z)
            path.cut(x1, z)
    path.retract()
    return path


def _disc(radius: float, rings: int = 16, spokes: int = 96) -> tuple[Any, Any]:
    rr = radius * np.sqrt((np.arange(rings) + 1.0) / rings)
    aa = np.arange(spokes) * math.tau / spokes
    dx = np.concatenate(([0.0], (rr[:, None] * np.cos(aa)[None, :]).ravel()))
    dz = np.concatenate(([0.0], (rr[:, None] * np.sin(aa)[None, :]).ravel()))
    return dx, dz


def _flat_height(surface: _Surface, x: Any, z: Any, radius: float) -> Any:
    """The lowest a flat cutter of ``radius`` may stand with its centre at
    each (x, z): the highest surface under it (the end blocks ignored)."""
    dx, dz = _disc(radius)
    h = surface(
        np.asarray(x)[:, None] + dx[None, :], np.asarray(z)[:, None] + dz[None, :]
    )
    return np.max(np.where(np.isinf(h), AIR, h), axis=1)


def _finish(surface: _Surface, s: dict[str, Any]) -> _Path:
    """The 1/4 in end mill: the plate and web faces in lines across the bar
    (the rib walls on the way), the cylinder's foot in steps along each bay,
    round the boss, the boss's top, then the outline's walls level by level
    to just past the mid-plane."""
    g = surface.g
    radius, t2 = s["finish_dia"] / 2, g["half_t"]
    path = _Path(g["top"], s["clear"])
    # Faces: lines across the bar wherever the cutter stands on a face and
    # clears every wall, read from the surface itself (a wall end to .005).
    stations = _stations(surface, radius, 0.0, s["finish_woc"])
    dx, dz = _disc(radius * (1 - 1e-6))
    probe = np.arange(g["stock_x"][0] - radius, g["stock_x"][1] + radius, 0.1)
    exact = []
    for index, z in enumerate(stations):
        h = surface(probe[:, None] + dx[None, :], z + dz[None, :])
        h = np.where(np.isinf(h), AIR, h)
        clear = h.max(axis=1) <= t2 + 1e-6
        for i0, i1 in _runs(clear & (h == t2).any(axis=1)):
            if (i1 - i0) * 0.1 < 0.5:
                continue
            ends = []
            for i, step in ((i0, -1), (i1, 1)):
                if 0 <= i + step < len(probe) and not clear[i + step]:
                    fine = probe[i] + step * np.arange(0.0, 0.1, 0.005)
                    good = (
                        _flat_height(
                            surface, fine, np.full(fine.shape, z), radius * (1 - 1e-6)
                        )
                        <= t2 + 1e-6
                    )
                    ends.append((float(fine[np.flatnonzero(good)[-1]]), False))
                else:
                    # Not a wall: run on past the roughing allowance, into air.
                    ends.append((float(probe[i]) + step * (s["allowance"] + 1.5), True))
            exact.append((index, ends[0][0], ends[1][0], ends[0][1], ends[1][1]))
    _link_faces(path, surface, exact, stations, t2, radius)
    # The cylinder's foot, in steps up to where the ball takes over.
    for bay in surface.bays:
        for side in (1.0, -1.0):
            for level in s["foot_levels"]:
                line = _hug(surface, bay, side, level, radius, 0.0)
                lead = float(line[0][0]) + side * 2.0
                # In from the bay's side of the rib wall's allowance.
                path.enter(lead, float(line[0][1]) + s["allowance"] + 1.0, level)
                path.cut(lead, float(line[0][1]))
                path.follow(line)
                path.cut(float(line[-1][0]) + side * 2.0, float(line[-1][1]))
    # Bay-facing vertical rib walls above the R.13 root fillet, plus stepped
    # rough-down of each R.13 rib-root fillet from t2 + rm down to t2 within
    # axial_doc_mm so _round's ball end mill sees only small finishing cusps.
    rm = g["corner_r"]
    rib_steps: list[tuple[float, float]] = [
        (level, 0.0) for level in _levels(g["crest_r"], t2 + rm, s["finish_doc"])
    ] + [
        (
            level,
            rm - math.sqrt(max(0.0, rm * rm - (t2 + rm - level) ** 2)),
        )
        for level in _levels(t2 + rm, t2, s["ball_doc"])[:-1]
    ]
    for bay in surface.bays:
        for wall_z, into_bay in ((bay[0], 1.0), (bay[1], -1.0)):
            rib_sample_z = np.full(probe.shape, wall_z - into_bay * 0.5)
            rib_profile = surface(probe, rib_sample_z)
            for level, d_off in rib_steps:
                rib_here = rib_profile > level - s["finish_doc"] - 1e-6
                if not rib_here.any():
                    continue
                idx_rib = np.flatnonzero(rib_here)
                rx0 = float(probe[idx_rib[0]]) - radius - 0.5
                rx1 = float(probe[idx_rib[-1]]) + radius + 0.5
                z_pass = wall_z + into_bay * (d_off + radius)
                h_pass = _flat_height(
                    surface, probe, np.full(probe.shape, z_pass), radius * (1 - 1e-6)
                )
                clear_w = (h_pass <= level + 1e-6) & (probe >= rx0) & (probe <= rx1)
                for i0, i1 in _runs(clear_w):
                    if (i1 - i0) * 0.1 < 0.2:
                        continue
                    ends_w = []
                    for i, step in ((i0, -1), (i1, 1)):
                        if 0 <= i + step < len(probe) and h_pass[i + step] > level + 1e-6:
                            fine = probe[i] + step * np.arange(0.0, 0.1, 0.005)
                            good = (
                                _flat_height(
                                    surface,
                                    fine,
                                    np.full(fine.shape, z_pass),
                                    radius * (1 - 1e-6),
                                )
                                <= level + 1e-6
                            )
                            ends_w.append((float(fine[np.flatnonzero(good)[-1]]), False))
                        else:
                            ends_w.append(
                                (float(probe[i]) + step * (s["allowance"] + 1.5), True)
                            )
                    # Start from the outer end (farthest from cylinder) so lead-in
                    # is always in open air or the cleared bay.
                    (x0, air0), (x1, air1) = ends_w
                    if abs(x1) > abs(x0):
                        (x0, air0), (x1, air1) = (x1, air1), (x0, air0)
                    z_lead = z_pass + into_bay * (s["allowance"] + 1.5)
                    if (
                        bay[0] + radius < z_lead < bay[1] - radius
                        and _flat_height(
                            surface,
                            np.array([x0]),
                            np.array([z_lead]),
                            radius * (1 - 1e-6),
                        )[0]
                        <= level + 1e-6
                    ):
                        path.enter(x0, z_lead, level)
                        path.cut(x0, z_pass)
                    else:
                        path.enter(x0, z_pass, level)
                    path.cut(x1, z_pass)
                    path.retract()
    # Round the boss: full 360° above the R.13 base fillet, stepped rough-down
    # of the R.13 boss base fillet from t2 + rm down to t2 within axial_doc_mm,
    # and the free -X outer arc down to the web level; then the boss's top.
    # The 1/4 in ball end mill (_round) finishes the R.13 base fillet on the
    # web side.
    around_upper = g["boss_r"] + radius
    circle_upper = [
        (g["tip_x"] + around_upper * math.cos(t), around_upper * math.sin(t))
        for t in np.linspace(math.pi, -math.pi, 181)
    ]
    path.enter(circle_upper[0][0] - 2.0, circle_upper[0][1], t2 + rm)
    path.follow(circle_upper)
    path.retract()
    # Free -X outer boss arc (strictly clear of the web's R.13 base fillet on
    # x >= tip_x) stepped down to the web level.
    t_clear = math.acos(-radius / around_upper) + 0.04
    free_arc = [
        (g["tip_x"] + around_upper * math.cos(t), around_upper * math.sin(t))
        for t in np.linspace(t_clear, math.tau - t_clear, 73)
    ]
    for level in _levels(t2 + rm, t2, s["finish_doc"]):
        path.enter(free_arc[0][0] - 2.0, free_arc[0][1], level)
        path.follow(free_arc)
        path.cut(free_arc[-1][0] - 2.0, free_arc[-1][1])
    path.retract()
    # Stair-step the R.13 boss base fillet from t2 + rm down to t2 within
    # axial_doc_mm (final level meets the web-face tangency circle, trimmed
    # clear of the middle rib's -X flank toe).
    t_web = np.linspace(math.pi, -math.pi, 181)
    for level in _levels(t2 + rm, t2, s["ball_doc"]):
        d_off = rm - math.sqrt(max(0.0, rm * rm - (t2 + rm - level) ** 2))
        around_step = g["boss_r"] + d_off + radius
        wx = g["tip_x"] + around_step * np.cos(t_web)
        wz = around_step * np.sin(t_web)
        web_clear = _flat_height(surface, wx, wz, radius * (1 - 1e-6)) <= level + 1e-6
        for i0, i1 in _runs(web_clear):
            if i1 - i0 < 2:
                continue
            seg = list(zip(wx[i0 : i1 + 1], wz[i0 : i1 + 1], strict=True))
            # Enter from the open -X end (closest to t = ±pi, air outside boss).
            if abs(seg[-1][0] - (g["tip_x"] - around_step)) < abs(
                seg[0][0] - (g["tip_x"] - around_step)
            ):
                seg = seg[::-1]
            path.enter(float(seg[0][0]) - 2.0, float(seg[0][1]), level)
            path.follow(seg)
    path.retract()
    rings = [g["boss_r"] - radius * 0.2 - k * radius * 1.2 for k in range(3)]
    rings = [r for r in rings if r > 0.3]
    path.enter(g["tip_x"] - g["boss_r"] - radius - 1.0, 0.0, g["boss_h"])
    for ring in rings:
        path.follow(
            [
                (g["tip_x"] + ring * math.cos(t), ring * math.sin(t))
                for t in np.linspace(math.pi, -math.pi, 73)
            ]
        )
    path.cut(g["tip_x"], 0.0)
    path.retract()
    # The outline: each half from the middle out to the end relief.
    stop = (g["z_minus"] - s["end_overrun"], g["z_plus"] + s["end_overrun"])
    for level in s["outline_levels"]:
        z = np.arange(stop[0], stop[1] + PATH_MM / 2, PATH_MM)
        dz = np.linspace(-radius, radius, 241)
        near = np.clip(z[:, None] + dz[None, :], surface.z0 + 1e-9, surface.z1 - 1e-9)
        x = np.min(
            surface.outline_x(near, level)
            - np.sqrt(np.clip(radius**2 - dz[None, :] ** 2, 0.0, None)),
            axis=1,
        )
        middle = int(np.argmin(np.abs(z)))
        for part in (
            np.column_stack((x, z))[middle:],
            np.column_stack((x, z))[middle::-1],
        ):
            line = _thin(part)
            path.enter(float(line[0][0]) - 2.0, float(line[0][1]), level)
            path.follow(line)
        edge = g["plate_w"] + radius
        for end in stop[::-1]:
            path.enter(edge + 2.0, 0.0, level)
            path.cut(edge, 0.0)
            path.cut(edge, end)
    path.retract()
    return path


def _link_faces(
    path: _Path,
    surface: _Surface,
    lines: list[tuple[int, float, float, bool, bool]],
    stations: list[float],
    level: float,
    radius: float,
) -> None:
    """Face lines, station by station on each X side: enter at an end that
    is in air (past the web's edge or the plate's), zigzag while the next
    station's line starts within reach; never plunge."""
    for side in (1.0, -1.0):
        side_lines = [ln for ln in lines if side * (ln[1] + ln[2]) > 0]
        # Walk each half of the bar from its open outer end inward toward Z0
        # so any short web pocket between the middle rib's crease and the boss
        # fillet is entered sideways from the open bay beside it.
        halves = (
            sorted(
                (ln for ln in side_lines if stations[ln[0]] <= 0.0),
                key=lambda ln: (ln[0], ln[1]),
            ),
            sorted(
                (ln for ln in side_lines if stations[ln[0]] > 0.0),
                key=lambda ln: (-ln[0], ln[1]),
            ),
        )
        for chain in halves:
            last: tuple[int, tuple[float, float]] | None = None
            for index, x0, x1, air0, air1 in chain:
                z = stations[index]
                ends = ((x0, air0), (x1, air1))
                start = None
                if last is not None and abs(index - last[0]) == 1:
                    # Along the line just cut to over an end of this one, then
                    # straight across to it, where no wall stands between.
                    low, high = sorted(last[1])
                    z_old = stations[last[0]]
                    hop = np.linspace(0.0, 1.0, 41)
                    for near in sorted(
                        (end[0] for end in ends), key=lambda x: abs(x - last[1][0])
                    ):
                        over = _flat_height(
                            surface,
                            np.full(hop.shape, near),
                            z_old + (z - z_old) * hop,
                            radius * (1 - 1e-6),
                        )
                        if low - 1e-9 <= near <= high + 1e-9 and over.max() <= level + 1e-6:
                            path.cut(near, z_old)
                            start = near
                            path.cut(start, z)
                            break
                    if start is None:
                        # Or straight across from an end of the line just cut
                        # into the middle of this one.
                        for old in last[1]:
                            over = _flat_height(
                                surface,
                                np.full(hop.shape, old),
                                z_old + (z - z_old) * hop,
                                radius * (1 - 1e-6),
                            )
                            if x0 <= old <= x1 and over.max() <= level + 1e-6:
                                path.cut(old, z_old)
                                path.cut(old, z)
                                path.cut(x0, z)
                                start = x0
                                break
                if start is None:
                    start = next((x for x, air in ends if air), None)
                    if start is None:
                        raise ValueError(
                            f"face line at Z{z:.3f} cannot be reached without a plunge"
                        )
                    path.enter(start, z, level)
                end = x1 if start == x0 else x0
                path.cut(end, z)
                last = (index, (end, start))
            path.retract()


def _ball_height(
    surface: _Surface,
    x: Any,
    z: float,
    radius: float,
    span: tuple[float, float],
    fine: bool = False,
) -> Any:
    """Height of a ball's centre resting on the surface at each (x, ``z``),
    reading the surface between ``span``'s Z limits only (the walls there
    are the ball's to touch)."""
    dx, dz = _disc(radius, 48, 288) if fine else _disc(radius, 24, 72)
    cap = np.sqrt(np.clip(radius**2 - dx * dx - dz * dz, 0.0, None))
    zz = np.clip(z + dz, span[0] + 1e-9, span[1] - 1e-9)
    h = surface(np.asarray(x)[:, None] + dx[None, :], zz[None, :])
    return np.max(np.where(np.isinf(h), AIR, h) + cap[None, :], axis=1)


def _round(surface: _Surface, s: dict[str, Any]) -> _Path:
    """The 1/4 in ball end mill, in passes across the pivot axis: each bay's
    cylinder from foot to foot, the corner radius against each rib wall, and
    each rib's top. A pass stops where the ball meets a face, or, where the
    cylinder or a rib end stands free, ``ball_stop`` over the mid-plane."""
    g = surface.g
    radius, t2 = s["ball_dia"] / 2, g["half_t"]
    path = _Path(g["top"], s["clear"])
    reach = max(g["rib_reach"], g["crest_r"], -g["tip_x"]) + 2 * radius
    x = np.arange(-reach, reach + PATH_MM / 2, PATH_MM)
    zero = int(np.argmin(np.abs(x)))
    spans: list[tuple[tuple[float, float], float, float]] = []
    for a, b in surface.bays:
        spans.append(((a, b), a + radius, b - radius))
    for index, (a, b) in enumerate(surface.ribs):
        lo = a if index else g["z_minus"] - s["ball_overrun"]
        hi = b if index < 2 else g["z_plus"] + s["ball_overrun"]
        spans.append(((surface.z0, surface.z1), lo, hi))
    for span, lo, hi in sorted(spans, key=lambda item: item[1]):
        n = max(1, math.ceil((hi - lo) / s["ball_step"] - 1e-9))
        zs = [lo + (hi - lo) * k / n for k in range(n + 1)]
        if span in surface.bays and g["corner_r"] > radius:
            # Explicit passes across each R.13 rib-root fillet from wall touch
            # (d = ball_r) to flat-face tangency (d = corner_r).
            a_bay, b_bay = span
            mid_d = (radius + g["corner_r"]) / 2.0
            extra = [
                a_bay + mid_d,
                a_bay + g["corner_r"],
                b_bay - g["corner_r"],
                b_bay - mid_d,
            ]
            zs = sorted(set(zs + [z for z in extra if lo <= z <= hi]))
        for z in zs:
            # Near where a side arc runs into the cylinder the web's edge
            # passes under the ball: read the surface finer there.
            near = np.clip(
                z + np.linspace(-radius, radius, 9),
                surface.bays[0][0],
                surface.bays[1][1],
            )
            edge = surface.side_x(near)
            fine = bool(
                np.any(np.isfinite(edge) & (edge > -(g["cyl_r"] + 2 * s["ball_dia"])))
            )
            centre = _ball_height(surface, x, z, radius, span)
            if fine:
                beside = (x < 0.0) & (x > -(g["cyl_r"] + 2 * s["ball_dia"]))
                centre[beside] = _ball_height(surface, x[beside], z, radius, span, True)
            under = surface(
                x, np.full(x.shape, min(max(z, span[0] + 1e-9), span[1] - 1e-9))
            )
            done = ((centre <= t2 + radius + 1e-4) & np.isclose(under, t2)) | (
                centre <= s["ball_stop"] + radius
            )
            first = zero - int(np.argmax(done[zero::-1])) if done[zero::-1].any() else 0
            last = (
                zero + int(np.argmax(done[zero:])) if done[zero:].any() else len(x) - 1
            )
            # Not the sample past a free end, where nothing holds the ball.
            while first < zero and centre[first] < s["ball_stop"] + radius - 0.5:
                first += 1
            while last > zero and centre[last] < s["ball_stop"] + radius - 0.5:
                last -= 1
            if centre[zero] - radius < t2 + 1e-6 or last - first < 3:
                continue
            line = _thin(
                np.column_stack(
                    (
                        x[first : last + 1],
                        np.full(last + 1 - first, z),
                        centre[first : last + 1] - radius,
                    )
                )
            )
            # Every pass from its +X end, over the finished plate face.
            line = line[::-1]
            # In from a ball's radius out, clear of the stock on a rib's end.
            path.enter(float(line[0][0]) + radius + 0.3, z, float(line[0][2]) + 0.5)
            path.follow(line)
            path.cut(float(line[-1][0]) - 0.5, z, float(line[-1][2]) + 0.5)
    # R.13 boss-to-web base fillet: concentric arcs on the +X web side around
    # the boss, stepping down within plan.toml's axial_doc_mm before finishing
    # from web tangency inward to the boss wall.
    rm = g["corner_r"]
    t_boss = np.linspace(-0.52 * math.pi, 0.52 * math.pi, 91)
    boss_r_lo = g["boss_r"] + radius
    boss_r_hi = g["boss_r"] + rm
    boss_r_mid = 0.5 * (boss_r_lo + boss_r_hi)
    boss_passes: list[tuple[float, float | None]] = [
        (boss_r_mid, level) for level in _levels(t2 + rm, t2, s["ball_doc"])[:-1]
    ]
    for r_arc in np.linspace(boss_r_hi, boss_r_lo, 5):
        boss_passes.append((float(r_arc), None))
    # Shrink the probe disc by 1 - 1e-6 (matching _flat_height callers) so the
    # inner pass at r_arc = boss_r + radius stays clear of floating-point
    # boundary flapping onto the boss top.
    dx_b, dz_b = _disc(radius * (1.0 - 1e-6), 24, 72)
    cap_b = np.sqrt(np.clip(radius**2 - dx_b * dx_b - dz_b * dz_b, 0.0, None))
    for r_arc, h_floor in boss_passes:
        bx = g["tip_x"] + r_arc * np.cos(t_boss)
        bz = r_arc * np.sin(t_boss)
        # Evaluate exact ball centre height against the full body surface,
        # never dropping below the web face t2 at the open -X ends.
        h_mat = surface(bx[:, None] + dx_b[None, :], bz[:, None] + dz_b[None, :])
        centre_b = np.max(np.where(np.isinf(h_mat), AIR, h_mat) + cap_b[None, :], axis=1)
        tip_b = np.maximum(centre_b - radius, t2)
        if h_floor is not None:
            tip_b = np.maximum(tip_b, h_floor)
        arc_line = _thin(np.column_stack((bx, bz, tip_b)))
        # Enter and exit radially outward over the finished web/air.
        r_lead = g["boss_r"] + rm + radius + 1.0
        x_in = g["tip_x"] + r_lead * math.cos(float(t_boss[0]))
        z_in = r_lead * math.sin(float(t_boss[0]))
        x_out = g["tip_x"] + r_lead * math.cos(float(t_boss[-1]))
        z_out = r_lead * math.sin(float(t_boss[-1]))
        path.enter(x_in, z_in, float(arc_line[0][2]) + 0.5)
        path.follow(arc_line)
        path.cut(x_out, z_out, float(arc_line[-1][2]) + 0.5)
    path.retract()
    return path


def _f(value: float) -> str:
    return f"{_r(value):.3f}"


def _levels(top: float, bottom: float, step: float) -> list[float]:
    """Equal levels from under ``top`` down to ``bottom``, none deeper than ``step``."""
    n = max(1, math.ceil((top - bottom) / step - 1e-9))
    return [_r(top - (top - bottom) * k / n) for k in range(1, n + 1)]


def _min_z(lines: list[str]) -> float:
    return min(
        float(m)
        for line in lines
        for m in re.findall(r"Z(-?\d+\.\d+)", line)
        if not line.startswith("G53")
    )


def _face(
    levels: list[float],
    top: float,
    clear: float,
    x: tuple[float, float],
    ys: list[float],
) -> list[str]:
    """Zigzag X passes at the Y ``ys``, level by level; every descent beside
    the stock at ``x[0]``, each level brought back there through the air
    beside the blank."""
    lines = [
        f"G0 Z{_f(clear)}",
        f"G0 X{_f(x[0])} Y{_f(ys[0])}",
        f"G0 Z{_f(top + SAFE_MM)}",
    ]
    for z in levels:
        lines.append(f"G1 Z{_f(z)} F{{feed}}")
        for k, y in enumerate(ys):
            if k:
                lines.append(f"G1 Y{_f(y)} F{{feed}}")
            lines.append(f"G1 X{_f(x[1] if k % 2 == 0 else x[0])} F{{feed}}")
        if len(ys) % 2:
            lines.append(f"G1 X{_f(x[0])} F{{feed}}")
        if z != levels[-1]:
            lines.append(f"G1 Y{_f(ys[0])} F{{feed}}")
    return lines + [f"G0 Z{_f(clear)}"]


def _spot(
    xys: list[tuple[float, float]],
    top: float,
    depth: float,
    clear: float,
    over: float,
) -> list[str]:
    """Spots ``depth`` under ``top``; the rapids stop ``SAFE_MM`` over
    ``over`` (the highest hole top the section spots), the feed runs on."""
    lines = [f"G0 Z{_f(clear)}"]
    for x, y in xys:
        lines += [
            f"G0 X{_f(x)} Y{_f(y)}",
            f"G0 Z{_f(over + SAFE_MM)}",
            f"G1 Z{_f(top - depth)} F{{feed}}",
            f"G0 Z{_f(over + SAFE_MM)}",
        ]
    return lines + [f"G0 Z{_f(clear)}"]


def _pecked(
    xys: list[tuple[float, float]], top: float, tip: float, peck: float, clear: float
) -> list[str]:
    depths, depth = [], top
    while depth - peck > tip + 1e-6:
        depth -= peck
        depths.append(_r(depth))
    depths.append(_r(tip))
    lines = [f"G0 Z{_f(clear)}"]
    for x, y in xys:
        lines += [f"G0 X{_f(x)} Y{_f(y)}", f"G0 Z{_f(top + SAFE_MM)}"]
        previous = None
        for z in depths:
            if previous is not None:
                lines += [f"G0 Z{_f(top + SAFE_MM)}", f"G0 Z{_f(previous + 0.5)}"]
            lines.append(f"G1 Z{_f(z)} F{{feed}}")
            previous = z
        lines.append(f"G0 Z{_f(top + SAFE_MM)}")
    return lines + [f"G0 Z{_f(clear)}"]


def _p_edge(
    y: float, x: tuple[float, float], levels: list[float], clear: float
) -> list[str]:
    """P full depth: X passes at ``y``, zigzag, every descent beyond an end."""
    lines = [f"G0 Z{_f(clear)}", f"G0 X{_f(x[0])} Y{_f(y)}", f"G0 Z{_f(SAFE_MM)}"]
    for k, z in enumerate(levels):
        lines += [
            f"G1 Z{_f(z)} F{{feed}}",
            f"G1 X{_f(x[1] if k % 2 == 0 else x[0])} F{{feed}}",
        ]
    return lines + [f"G0 Z{_f(clear)}"]


def _xref(
    x_cut: float,
    x_out: float,
    y: tuple[float, float],
    levels: list[float],
    clear: float,
) -> list[str]:
    """The X reference face: at each level in from beyond the end to
    ``x_cut`` at the section's plunge feed (the cutter's front meets nearly
    its whole diameter, a level deep), along it from ``y[1]`` to ``y[0]`` at the side
    feed, out, back through the air."""
    lines = [f"G0 Z{_f(clear)}", f"G0 X{_f(x_out)} Y{_f(y[1])}", f"G0 Z{_f(SAFE_MM)}"]
    for z in levels:
        lines += [
            f"G1 Z{_f(z)} F{{feed}}",
            f"G1 X{_f(x_cut)} F{{plunge}}",
            f"G1 Y{_f(y[0])} F{{feed}}",
            f"G1 X{_f(x_out)} F{{feed}}",
            f"G1 Y{_f(y[1])} F{{feed}}",
        ]
    return lines + [f"G0 Z{_f(clear)}"]


def _slit(
    x: float, y_in: float, y_far: float, levels: list[float], clear: float
) -> list[str]:
    """An end face's slit: from beyond P (``y_in``, air) along Y to ``y_far``
    at each level and back along the cut; every descent beyond P."""
    lines = [f"G0 Z{_f(clear)}", f"G0 X{_f(x)} Y{_f(y_in)}", f"G0 Z{_f(SAFE_MM)}"]
    for z in levels:
        lines += [
            f"G1 Z{_f(z)} F{{feed}}",
            f"G1 Y{_f(y_far)} F{{feed}}",
            f"G1 Y{_f(y_in)} F{{feed}}",
        ]
    return lines + [f"G0 Z{_f(clear)}"]


def _knife_slot(
    x_slit: float,
    x_end: float,
    ys: tuple[float, float],
    levels: list[float],
    clear: float,
) -> list[str]:
    """A knife slot from its slit: at each level down in the slit, in along X
    to the slot's inner end at ``ys[0]``, across to ``ys[1]``, back out."""
    lines = [f"G0 Z{_f(clear)}", f"G0 X{_f(x_slit)} Y{_f(ys[0])}", f"G0 Z{_f(SAFE_MM)}"]
    for z in levels:
        lines += [
            f"G1 Z{_f(z)} F{{feed}}",
            f"G1 X{_f(x_end)} F{{feed}}",
            f"G1 Y{_f(ys[1])} F{{feed}}",
            f"G1 X{_f(x_slit)} F{{feed}}",
            f"G1 Y{_f(ys[0])} F{{feed}}",
        ]
    return lines + [f"G0 Z{_f(clear)}"]


def _passes(
    ys: list[float],
    x: tuple[float, float],
    levels: list[float],
    top: float,
    clear: float,
) -> list[str]:
    """At each level, an X pass out and back at each Y in ``ys``; the
    descents and the moves between passes at ``x[0]``, beyond the stub's end."""
    lines = [
        f"G0 Z{_f(clear)}",
        f"G0 X{_f(x[0])} Y{_f(ys[0])}",
        f"G0 Z{_f(top + SAFE_MM)}",
    ]
    for z in levels:
        lines.append(f"G1 Z{_f(z)} F{{feed}}")
        for y in ys:
            lines += [
                f"G1 Y{_f(y)} F{{feed}}",
                f"G1 X{_f(x[1])} F{{feed}}",
                f"G1 X{_f(x[0])} F{{feed}}",
            ]
        lines.append(f"G1 Y{_f(ys[0])} F{{feed}}")
    return lines + [f"G0 Z{_f(clear)}"]


def _flanks(
    g: dict[str, Any],
    ridge_y: float,
    ridge_z: float,
    radius: float,
    x: tuple[float, float],
    clear: float,
) -> list[str]:
    """The ball's passes along the stub over both flanks that meet at the
    ridge (``ridge_y``, ``ridge_z``): each flank from the ridge out to its
    side, the ball's tip programmed (its centre ``radius`` off the flank,
    along the flank's normal). Every descent beyond the stub's end."""
    theta = math.radians(g["flank_deg"])
    run = g["stub_half"] / math.cos(theta)
    n = max(1, math.ceil(run / FLANK_STEP_MM - 1e-9))
    lines = [f"G0 Z{_f(clear)}", f"G0 X{_f(x[0])} Y{_f(ridge_y)}", f"G0 Z{_f(SAFE_MM)}"]
    for sign in (1.0, -1.0):
        for k in range(n + 1):
            s = run * k / n
            py, pz = ridge_y + sign * s * math.cos(theta), ridge_z - s * math.sin(theta)
            cy, cz = py + sign * radius * math.sin(theta), pz + radius * math.cos(theta)
            lines += [
                f"G1 Y{_f(cy)} Z{_f(cz - radius)} F{{feed}}",
                f"G1 X{_f(x[1])} F{{feed}}",
                f"G1 X{_f(x[0])} F{{feed}}",
                f"G1 Z{_f(SAFE_MM)} F{{feed}}",
            ]
    return lines + [f"G0 Z{_f(clear)}"]


def _tap_stop(xy: tuple[float, float], what: str, how: str) -> list[str]:
    return [
        f"G53 G0 Z{MACHINE_Z_TOP_MM:.3f}",
        f"G0 X{_f(xy[0])} Y{_f(xy[1])}",
        f"({what}. JOG Z DOWN TO PUSH THE GUIDE POINT HOME IN THE WRENCH. {how}. JOG Z UP CLEAR)",
        "M30",
    ]


def context(
    features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str
) -> dict[str, Any]:
    p = plan["parameters"]
    g = _geometry(features)
    top = g["crest_r"]
    _agree(plan, "axis_below_top_mm", top)
    _agree(plan, "faced_thickness_mm", 2 * top)
    # Op 50's band on the faced thickness t. Each side's plate and web face
    # is cut C's depth under its own face, so they come out t less twice
    # that; each half of the cylinder and the boss is cut about an axis
    # ``top`` under its own face, so they come out t less twice their
    # distance under it. The least t holding the plate and the web, rounded
    # up to .001 in, and the most holding the cylinder and the boss, rounded
    # down.
    f = features["features"]
    c_depth = top - g["half_t"]
    low = max(f[name]["thickness"][0] for name in ("plate_underside", "web")) + 2 * c_depth
    high = min(
        f["pivot_cylinder"]["dia"][1] + 2 * (top - g["cyl_r"]),
        f["boss"]["height"][1] + 2 * (top - g["boss_h"]),
        min(f[name]["thickness"][1] for name in ("plate_underside", "web")) + 2 * c_depth,
    )
    _agree(plan, "faced_thickness_min_mm", math.ceil(low / 0.0254 - 1e-6) * 0.0254)
    _agree(plan, "faced_thickness_max_mm", math.floor(high / 0.0254 + 1e-6) * 0.0254)
    slot_floor = -(top - g["slot_floor"])
    _agree(plan, "slot_floor_below_top_mm", -slot_floor)
    _agree(plan, "slot_rough_floor_below_top_mm", -slot_floor - FLOOR_LEFT_MM)
    # Op 90's, Op 300's and Op 310's probe touches: datum C (the plate's top) beside each slot, on
    # the plate between the cylinder's ring fillet and the spring holes, and
    # each slot's floor at its middle.
    _agree(plan, "slot_e_middle_x_mm", (g["slot_inner"][1] + g["z_plus"]) / 2)
    _agree(plan, "slot_f_middle_x_mm", (g["slot_inner"][0] + g["z_minus"]) / 2)
    c_y = p["c_touch_y_mm"]
    if not (
        g["cyl_r"] + g["corner_r"] + SAFE_MM
        < c_y
        < g["spring_holes"][0][0] - g["spring_dia"] / 2 - SAFE_MM
    ):
        raise ValueError("c_touch_y_mm is not on the plate's top clear of the holes")
    # Op 270's gauge-block stack, to .0001 in: the stub's upper side over W;
    # and the sharp ridge over S (-37's Z0 the nominal shank over it), the
    # term of Op 270's remedy for h.
    _agree(
        plan, "w_stack_mm", round((g["ridge_from_wall"] + g["stub_half"]) / IN, 4) * IN
    )
    h_sharp = round(
        (g["shank"] - g["stub_mid_below_shank_top"] + g["stub_height"] / 2) / IN, 4
    )
    _agree(plan, "h_sharp_mm", h_sharp * IN)
    # Setup 10 makes each floor to its insert: touching C, `G10 L20 P1 Z<h −
    # set>` (set: the floor under Z0 plus the ridge's height over C) puts the
    # floor h less that height under C. h's band keeps that floor under the
    # slots program's, over the slit's bottom and in the drawing's range.
    _agree(
        plan,
        "floor_set_mm",
        round((-slot_floor + g["ridge_above_c"]) / IN, 4) * IN,
    )
    # The floor made to an insert lies c + h less the ridge's height under A
    # (c, C's depth under A read in Op 90): between the slots program's floor
    # and the slit's bottom less its margin, and in the drawing's range. Op
    # 270 prints h's window from the measured c; Op 90 holds c at least
    # c_min, so an insert made H_MARGIN_MM under the sharp ridge's h still
    # fits; h_min and h_max are the window's ends over c_min to the
    # drawing's deepest C (the gauge's band).
    window = (
        -slot_floor + g["ridge_above_c"] - FLOOR_LEFT_MM,
        -slot_floor + g["ridge_above_c"] + SLIT_UNDER_FLOOR_MM - FLOOR_OVER_SLIT_MM,
    )
    _agree(plan, "h_plus_c_min_mm", window[0])
    _agree(plan, "h_plus_c_max_mm", window[1])
    c_min = math.ceil((window[0] - h_sharp * IN + H_MARGIN_MM) / 0.0254 - 1e-6) * 0.0254
    c_max = f["plate_top"]["crest_above_c"][1]
    _agree(plan, "c_min_mm", c_min)
    _agree(plan, "h_min_mm", window[0] - c_max)
    _agree(plan, "h_max_mm", window[1] - c_min)
    # Op 90's window on c from Op 50's t, `<t − c_min_from_t>` to `<t −
    # c_max_from_t>`: side B's plate face is cut C's depth under B, so the
    # plate and the web come out t − c − that depth, and the boss (its side A
    # top cut with C, its side B top from B) t − c + boss_over.
    bands = [f[name]["thickness"] for name in ("plate_underside", "web")]
    boss_over = 2 * g["boss_h"] - g["half_t"] - top
    _agree(
        plan,
        "c_max_from_t_mm",
        max(max(b[0] for b in bands) + c_depth, f["boss"]["height"][0] - boss_over),
    )
    _agree(
        plan,
        "c_min_from_t_mm",
        min(min(b[1] for b in bands) + c_depth, f["boss"]["height"][1] - boss_over),
    )
    # Op 360's band on the plate and the web: the drawing's, its ceiling held
    # so the boss (its tops cut 2 × (boss_h − half_t) over the plate's faces)
    # stays in its band.
    boss_over_plate = 2 * (g["boss_h"] - g["half_t"])
    _agree(
        plan,
        "plate_min_mm",
        max(max(b[0] for b in bands), f["boss"]["height"][0] - boss_over_plate),
    )
    _agree(
        plan,
        "plate_max_mm",
        min(min(b[1] for b in bands), f["boss"]["height"][1] - boss_over_plate),
    )
    for end in window:
        if not (
            g["floor_depth_range"][0]
            <= end - g["ridge_above_c"] - top
            <= g["floor_depth_range"][1]
        ):
            raise ValueError("the floor window leaves the drawing's range")
    if h_sharp * IN > window[1] - c_max:
        raise ValueError("the sharp ridge's h overflows the floor window at C's deepest")
    insert_length = g["shank_length"] + g["stub_length"]
    import _cam_fixtures

    # The tap stack's ceiling under the guide (Setups 10, 11), over the
    # blocks and the faced bar.
    _agree(plan, "tap_stack_max_mm", _cam_fixtures.tap_stack_max_mm(
        shop, p["block_height_mm"] + 2 * g["crest_r"], p["r8_collet_gauge_mm"]))
    _agree(plan, "insert_length_mm", insert_length)
    g["top"] = top
    g["end_relief"] = END_RELIEF_MM
    g["stock_x"] = (
        g["tip_x"] - g["boss_r"] - STOCK_MARGIN_MM,
        g["plate_w"] + STOCK_MARGIN_MM,
    )

    tools = {t["id"]: t for t in plan["tools"]}
    numbers = {
        tid: k
        for k, tid in enumerate(
            (t["id"] for t in plan["tools"] if t["id"] in CAM_TOOLS), 1
        )
    }
    if set(numbers) != set(CAM_TOOLS):
        raise ValueError(
            f"the plan lacks the mill's tools {sorted(set(CAM_TOOLS) - set(numbers))}"
        )
    names = {tid: tools[tid]["name"] for tid in CAM_TOOLS}
    # The centre drill's record names it only: its body from the catalogue.
    dia = {
        tid: float(_shop_tool(plan, shop, tid)["diameter_mm"])
        for tid in CAM_TOOLS
        if tid not in ("tap-guide", "spot")
    }
    dia["spot"] = CENTRE_DRILL["body_mm"]

    # Cut tables: steps and speeds.
    rough_dia, finish_dia, ball_dia, slot_dia = (
        dia["em-half"],
        dia["em-quarter"],
        dia["ball-quarter"],
        dia["em-3-8"],
    )
    rough_step = _cut(plan, "side a rough", "axial_doc_mm")
    if (
        max(a - b for a, b in zip(ROUGH_LEVELS_MM, ROUGH_LEVELS_MM[1:]))
        > rough_step + 1e-9
    ):
        raise ValueError("a roughing level is deeper than the plan's axial step")
    s = {
        "rough_dia": rough_dia,
        "allowance": ROUGH_ALLOWANCE_MM,
        "rough_woc": _cut(plan, "side a rough", "radial_woc_mm"),
        "clear": top + CLAMP_TOP_MM + CLEAR_OVER_MM,
        "rough_levels": list(ROUGH_LEVELS_MM),
        "fine_levels": list(FINE_LEVELS_MM),
        "finish_dia": finish_dia,
        "finish_doc": _cut(plan, "side a finish", "axial_doc_mm"),
        "finish_woc": _cut(plan, "side a finish", "radial_woc_mm"),
        "foot_levels": list(FOOT_LEVELS_MM),
        "end_overrun": END_OVERRUN_MM,
        "outline_levels": list(OUTLINE_LEVELS_MM),
        "ball_dia": ball_dia,
        "ball_doc": _cut(plan, "side a round", "axial_doc_mm"),
        "ball_step": _cut(plan, "side a round", "radial_woc_mm"),
        "ball_overrun": BALL_OVERRUN_MM,
        "ball_stop": BALL_STOP_MM,
    }

    clear = CLAMP_TOP_MM + CLEAR_OVER_MM
    speeds = {
        "face": _setting(plan, shop, "face a"),
        "rough": _setting(plan, shop, "side a rough"),
        "finish": _setting(plan, shop, "side a finish"),
        "round": _setting(plan, shop, "side a round"),
        "slots": _setting(plan, shop, "slots"),
        "spot": _setting(plan, shop, "spots"),
        "drill-35": _setting(plan, shop, "spring holes"),
        "drill-24": _setting(plan, shop, "boss hole"),
        "flats": _setting(plan, shop, "flats"),
        "stub sides": _setting(plan, shop, "stub sides"),
        "stub flanks": _setting(plan, shop, "stub flanks"),
    }
    if not math.isclose(speeds["face"][0], speeds["rough"][0]):
        raise ValueError(
            "the facing and roughing settings differ: one 1/2 in end mill section each"
        )

    # The blank: its length band, E's end from X0, the far end.
    length = (p["blank_length_mm"], p["blank_length_max_mm"])
    body = g["z_plus"] - g["z_minus"]
    e_end = [g["z_plus"] + (v - body) / 2 for v in length]
    far_end = [e - v for e, v in zip(e_end, length)]
    width_max = p["gate_width_max_mm"]
    # The longest and widest blank the gate passes, as the three files meet it.
    # (the body in the middle of its width, as Setup 4 zeroes it).
    p_side = (width_max + g["plate_w"] + g["tip_x"] - g["boss_r"]) / 2
    s["blank"] = ((p_side - width_max, p_side), (far_end[1], e_end[1]))
    s["finish_section"] = _section(plan, "side a finish full width")
    s["finish_slower"] = LIGHTEST_TOOTH_MM / _chip_load(plan, shop, "side a finish")
    s["round_slower"] = LIGHTEST_TOOTH_MM / _chip_load(plan, shop, "side a round")
    s["round_section"] = _section(plan, "side a round full width")
    wide_feed = FULL_WIDTH_FEED * _setting(plan, shop, "side a rough")[1]
    _agree(plan, "rough_full_width_feed_per_min_mm", wide_feed)
    rough, finish, round_ = _surfacing(_Surface(g), s)

    # Fixtures (side A); side B mirrors Y.
    def table_boxes(sign: float) -> list[dict[str, Any]]:
        def ys(y: tuple[float, float]) -> tuple[float, float]:
            return (y[0], y[1]) if sign > 0 else (-y[1], -y[0])

        under = -2 * top
        return [
            _box(
                "E block",
                (e_end[0] - BLOCK_INSET_MM - IN, e_end[1] - BLOCK_INSET_MM),
                ys(BLOCK_Y_MM),
                under,
            ),
            _box(
                "far block",
                (far_end[1] + BLOCK_INSET_MM, far_end[0] + BLOCK_INSET_MM + IN),
                ys(BLOCK_Y_MM),
                under,
            ),
            _box(
                "E step clamp",
                (CLAMP_TOE_IN_MM[0], e_end[1] + CLAMP_REACH_MM),
                ys(CLAMP_Y_MM),
                CLAMP_TOP_MM,
            ),
            _box(
                "far step clamp",
                (far_end[1] - CLAMP_REACH_MM, -CLAMP_TOE_IN_MM[1]),
                ys(CLAMP_Y_MM),
                CLAMP_TOP_MM,
            ),
        ]

    boxes_a, boxes_b = table_boxes(1.0), table_boxes(-1.0)

    # Facing in the vise: X0 the blank's left end, Y0 the fixed jaw (the
    # blank toward -Y), Z0 the parallels' top.
    face_r = rough_dia / 2
    face_step = _cut(plan, "face a", "radial_woc_mm")
    face_doc = _cut(plan, "face a", "axial_doc_mm")
    import _cam_face

    face_corner = _cam_face.corner_mm(next(t["ref"] for t in plan["tools"] if t["id"] == "em-half"))
    face_ys = _cam_face.stations((-width_max, 0.0), face_r, face_corner, face_step, FACE_OVERHANG_MM)
    face_x = (-face_r - SAFE_MM, length[1] + face_r + SAFE_MM)
    face_a_levels = _levels(
        p["gate_thickness_max_mm"], p["face_a_thickness_mm"], face_doc
    )
    face_b_levels = _levels(p["face_a_thickness_mm"], p["faced_thickness_mm"], face_doc)
    # Each facing setup on its own parallels by rule T-grip (the plan's Grip
    # note): the fixed jaw's top over them, which the sheet's Z0 adds to a
    # touch on it.
    face_a_jaw_top = p["vise_jaw_height_mm"] - p["face_a_parallel_height_mm"]
    face_b_jaw_top = p["vise_jaw_height_mm"] - p["face_b_parallel_height_mm"]
    _agree(plan, "face_a_jaw_top_mm", face_a_jaw_top)
    _agree(plan, "face_b_jaw_top_mm", face_b_jaw_top)
    jaw_x = (
        p["face_left_overhang_mm"],
        p["face_left_overhang_mm"] + p["vise_jaw_width_mm"],
    )

    def vise_boxes(jaw_top: float) -> list[dict[str, Any]]:
        return [
            _box("fixed jaw", jaw_x, (0.0, JAW_THICK_MM), jaw_top),
            _box(
                "moving jaw",
                jaw_x,
                (-width_max - JAW_THICK_MM, -p["gate_width_min_mm"]),
                jaw_top,
            ),
        ]

    # Holes (side A): the spring row on the plate's top, the boss's top.
    plate_top = g["half_t"] - top
    boss_top = g["boss_h"] - top
    spring_xy = [(_r(z), _r(x)) for x, z in g["spring_holes"]]
    boss_xy = (0.0, _r(g["tip_x"]))
    spot_spring = _spot_depth(g["spring_dia"] + SPOT_OVER_MM)
    spot_boss = _spot_depth(g["boss_tap_dia"] + SPOT_OVER_MM)
    spring_op = _op_with_cut(plan, "spring holes")[0]
    boss_op = _op_with_cut(plan, "boss hole")[0]
    spring_tip = plate_top - float(spring_op["hole_depth_mm"])
    boss_tip = boss_top - float(boss_op["hole_depth_mm"])
    for what, tip, under in (
        ("spring holes", spring_tip, -g["half_t"] - top - _point(g["spring_dia"])),
        ("boss hole", boss_tip, -g["boss_h"] - top - _point(g["boss_tap_dia"])),
    ):
        if tip > under:
            raise ValueError(f"the {what}' drill does not reach full diameter through")
        if tip < -2 * top + SAFE_MM:
            raise ValueError(f"the {what}' drill runs out of the blank's bottom")

    # Side A's slots program (3/8 in end mill).
    slot_r = slot_dia / 2
    if slot_r > g["slot_end_r_max"]:
        raise ValueError(
            "the 3/8 in end mill leaves the slots' inner corners over their R max"
        )
    under_blank = -2 * top - UNDER_BLANK_MM
    p_y = g["plate_w"] + slot_r
    p_x = (far_end[1] - slot_r - SAFE_MM, e_end[1] + slot_r + SAFE_MM)
    p_levels = _levels(0.0, under_blank, _cut(plan, "plate edge", "axial_doc_mm"))
    xref_face = e_end[0] - XREF_INSIDE_MM
    xref_cut = xref_face + slot_r
    xref_out = e_end[1] + slot_r + SAFE_MM
    xref_levels = _levels(0.0, under_blank, _cut(plan, "x reference", "axial_doc_mm"))
    entry_feed = (
        p["x_reference_entry_feed_per_tooth_mm"]
        * _cut(plan, "x reference entry", "flutes")
        * speeds["slots"][0]
    )
    _agree(plan, "x_reference_entry_feed_per_min_mm", entry_feed)
    slit_bottom = slot_floor - SLIT_UNDER_FLOOR_MM
    slit_step = _cut(plan, "slits", "axial_doc_mm")
    slit_levels = _levels(0.0, slit_bottom, slit_step)
    slit_x = (g["z_minus"] - slot_r, g["z_plus"] + slot_r)
    slit_in = g["plate_w"] + slot_r + SAFE_MM
    slit_far = -g["crest_r"] - slot_r - SAFE_MM
    slot_levels = _levels(
        0.0, slot_floor + FLOOR_LEFT_MM, _cut(plan, "slots", "axial_doc_mm")
    )
    slot_off = (g["slot_width"] - slot_dia) / 2
    if not 0.0 < slot_off < slot_r:
        raise ValueError("the knife slot is not two passes of the 3/8 in end mill")
    slot_ys = (-slot_off, slot_off)
    slots_lines = [
        *_p_edge(p_y, p_x, p_levels, clear),
        *_xref(xref_cut, xref_out, XREF_Y_MM, xref_levels, clear)[1:],
        *_slit(slit_x[1], slit_in, slit_far, slit_levels, clear)[1:],
        *_knife_slot(
            slit_x[1], g["slot_inner"][1] + slot_r, slot_ys, slot_levels, clear
        )[1:],
        *_slit(slit_x[0], slit_in, slit_far, slit_levels, clear)[1:],
        *_knife_slot(
            slit_x[0], g["slot_inner"][0] - slot_r, slot_ys, slot_levels, clear
        )[1:],
    ]
    # Setup 10: each floor to its insert, one pass at the floor's depth.
    floor_lines = {
        "floor_e": _knife_slot(
            slit_x[1], g["slot_inner"][1] + slot_r, slot_ys, [slot_floor], clear
        ),
        "floor_f": _knife_slot(
            slit_x[0], g["slot_inner"][0] - slot_r, slot_ys, [slot_floor], clear
        ),
    }
    # Side B's end slits: down to the skin over side A's.
    b_slit_bottom = -2 * top - slit_bottom + END_SKIN_MM
    b_slit_levels = _levels(0.0, b_slit_bottom, slit_step)
    b_ends_lines = [
        *_slit(slit_x[1], -slit_in, -slit_far, b_slit_levels, clear),
        *_slit(slit_x[0], -slit_in, -slit_far, b_slit_levels, clear)[1:],
    ]

    # Tap stops: the spring holes on side A (Setup 10, Y = model X), side B's
    # stock under the plate; the boss on side B (Y = -model X).
    taps = [
        (xy, f"#6-32 TAP IN SPRING HOLE {k}", "TAP BY HAND TO THE TAPE FLAG")
        for k, xy in enumerate(spring_xy, 1)
    ]
    taps.append(
        ((0.0, _r(-g["tip_x"])), "#10-24 TAP IN THE BOSS", "TAP BY HAND THROUGH")
    )
    manual = {
        f"tap_{k:02d}": {
            "tool": numbers["tap-guide"],
            "label": names["tap-guide"],
            "setting": f"SPINDLE STAYS OFF. NEXT: {what}",
            "gcode": _tap_stop(xy, what, how),
            "at": xy,
        }
        for k, (xy, what, how) in enumerate(taps, 1)
    }

    # The inserts. Flats: X0 the jaws' left end, Y0 the fixed jaw, Z0 the
    # vise bed; the round on the bed, then on a flat.
    bar = features["features"]["knife_slots"]["insert_bar_dia"]
    flat_r = finish_dia / 2
    flat_depth = (bar - g["shank"]) / 2
    first = (INSERT_FIRST_X_MM, INSERT_FIRST_X_MM + insert_length)
    second = (first[1] + INSERT_GAP_MM, first[1] + INSERT_GAP_MM + insert_length)
    flat_x = (-flat_r - SAFE_MM, second[1] + flat_r + SAFE_MM)
    flats = []
    for k, (centre, height, width) in enumerate(
        (
            (-bar / 2, bar - flat_depth, bar),
            (-bar / 2, g["shank"], bar),
            (-g["shank"] / 2, bar - flat_depth, g["shank"]),
            (-g["shank"] / 2, g["shank"], g["shank"]),
        ),
        1,
    ):
        ys = [_r(centre - FLAT_OFFSET_MM), _r(centre + FLAT_OFFSET_MM)]
        stock_top = bar if k % 2 else bar - flat_depth
        insert_jaw_top = p["vise_jaw_height_mm"]
        lines = _face(
            [_r(height)],
            stock_top,
            max(insert_jaw_top, stock_top) + CLEAR_OVER_MM,
            flat_x,
            ys,
        )
        boxes = [
            _box(
                "fixed jaw",
                (0.0, p["vise_jaw_width_mm"]),
                (0.0, JAW_THICK_MM),
                insert_jaw_top,
            ),
            _box(
                "moving jaw",
                (0.0, p["vise_jaw_width_mm"]),
                (-width - JAW_THICK_MM, -width),
                insert_jaw_top,
            ),
        ]
        flats.append(
            {
                "key": f"flat_{k}",
                "lines": lines,
                "top": stock_top,
                "z": _r(height),
                "boxes": boxes,
                "ys": ys,
                "width": width,
            }
        )

    # Stubs: X0 the stub's end (-37: the shoulder toward +X, the jaws past
    # it; -38: turned end for end, toward -X), Y0 W on the fixed jaw, Z0 the
    # shank's top. The ridge at the ridge's distance from W; the stub's
    # middle under the shank's top as seated on the slot's floor.
    ridge_y = -g["ridge_from_wall"]
    mid = -g["stub_mid_below_shank_top"]
    ridge_z = mid + g["stub_height"] / 2
    side_y = (ridge_y + g["stub_half"] + flat_r, ridge_y - g["stub_half"] - flat_r)
    stub_x = (-flat_r - SAFE_MM, g["stub_length"] - flat_r)
    stub_bottom = -g["shank"] - STUB_UNDER_MM
    stub_levels = _levels(0.0, stub_bottom, _cut(plan, "stub sides", "axial_doc_mm"))
    jaw_from = g["stub_length"] + STUB_JAW_GAP_MM
    stub_jaw_top = p["vise_jaw_height_mm"] - STUB_PARALLEL_MM - g["shank"]
    stub_clear = max(stub_jaw_top, 0.0) + CLEAR_OVER_MM
    side_lines = _passes(
        [_r(side_y[0]), _r(side_y[1])], stub_x, stub_levels, 0.0, stub_clear
    )
    ball_r = ball_dia / 2
    ball_x = (-ball_r - SAFE_MM, g["stub_length"] - ball_r)
    top_lines = _flanks(g, ridge_y, ridge_z, ball_r, ball_x, stub_clear)
    # -38: turned end for end (X mirrored), S up and Z0 on S, so the lower
    # ridge stands the nominal shank plus the stub's middle less half its
    # height under Z0.
    ridge_z_bottom = -(g["shank"] + mid - g["stub_height"] / 2)
    bottom_lines = [
        re.sub(r"X(-?\d+\.\d+)", lambda m: f"X{_f(-float(m.group(1)))}", line)
        for line in _flanks(g, ridge_y, ridge_z_bottom, ball_r, ball_x, stub_clear)
    ]
    stub_boxes = [
        _box(
            "fixed jaw",
            (jaw_from, jaw_from + p["vise_jaw_width_mm"]),
            (0.0, JAW_THICK_MM),
            stub_jaw_top,
        ),
        _box(
            "moving jaw",
            (jaw_from, jaw_from + p["vise_jaw_width_mm"]),
            (-g["shank"] - JAW_THICK_MM, -g["shank"]),
            stub_jaw_top,
        ),
    ]
    stub_boxes_b = [
        _box(b["name"], (-b["x"][1], -b["x"][0]), tuple(b["y"]), b["z_top"])
        for b in stub_boxes
    ]

    # Frames for FreeCAD's jobs (model placement only: every path is custom).
    blank_t = p["blank_thickness_mm"]
    p_model = g["plate_w"] + STOCK_MARGIN_MM
    frames = {
        "a": {"origin": [0.0, top, 0.0], "axes": [[0, 0, 1], [1, 0, 0], [0, 1, 0]]},
        "b": {"origin": [0.0, -top, 0.0], "axes": [[0, 0, 1], [-1, 0, 0], [0, -1, 0]]},
        "vise_a": {
            "origin": [p_model, -blank_t / 2, far_end[0]],
            "axes": [[0, 0, 1], [1, 0, 0], [0, 1, 0]],
        },
        "vise_b": {
            "origin": [p_model, top, e_end[0]],
            "axes": [[0, 0, -1], [1, 0, 0], [0, -1, 0]],
        },
    }
    long = (far_end[1] - 2.0, e_end[1] + 2.0)
    wide = (g["stock_x"][0] - 2.0, g["stock_x"][1] + 2.0)
    stocks = {
        "a": (long, wide, (-2 * top, 0.0)),
        "b": (long, (-wide[1], -wide[0]), (-2 * top, 0.0)),
        "vise_a": (
            (0.0, length[1]),
            (-width_max, 0.0),
            (0.0, p["gate_thickness_max_mm"]),
        ),
        "vise_b": (
            (0.0, length[1]),
            (-width_max, 0.0),
            (0.0, p["face_a_thickness_mm"]),
        ),
    }

    def section(
        tool: str,
        speed: tuple[float, float],
        shape: str,
        frame: str,
        label: str,
        ops: list[list[Any]],
    ) -> dict[str, Any]:
        tip = (
            {"tip_angle": DRILL_POINT_DEG}
            if shape == "drill" and tool != "spot"
            else {}
        )
        if tool == "spot":
            tip = {"tip_angle": CENTRE_DRILL["point_deg"]}
        return {
            "tool": tool,
            "shape": shape,
            "dia": dia[tool],
            "rpm": speed[0],
            "feed": speed[1],
            "plunge": speed[1],
            "frame": frame,
            "label": label,
            "stock": stocks[frame],
            "ops": ops,
            **tip,
        }

    jobs = [
        section(
            "em-half",
            speeds["face"],
            "endmill",
            "vise_a",
            "face A",
            [
                [
                    "face_a",
                    "face A",
                    _face(
                        face_a_levels,
                        p["gate_thickness_max_mm"],
                        p["gate_thickness_max_mm"] + CLEAR_OVER_MM,
                        face_x,
                        face_ys,
                    ),
                ]
            ],
        ),
        section(
            "em-half",
            speeds["face"],
            "endmill",
            "vise_b",
            "face B",
            [
                [
                    "face_b",
                    "face B",
                    _face(
                        face_b_levels,
                        p["face_a_thickness_mm"],
                        p["face_a_thickness_mm"] + CLEAR_OVER_MM,
                        face_x,
                        face_ys,
                    ),
                ]
            ],
        ),
    ]
    for side, sign, frame in (("a", 1.0, "a"), ("b", -1.0, "b")):
        jobs += [
            section(
                "em-half",
                speeds["rough"],
                "endmill",
                frame,
                f"side {side} rough",
                [[f"{side}_rough", f"side {side.upper()} rough", rough.gcode(sign)]],
            )
            | {"plunge": wide_feed},
            section(
                "em-quarter",
                speeds["finish"],
                "endmill",
                frame,
                f"side {side} finish",
                [[f"{side}_finish", f"side {side.upper()} finish", finish.gcode(sign)]],
            )
            | {"plunge": speeds["finish"][1] * s["finish_slower"]},
            section(
                "ball-quarter",
                speeds["round"],
                "ballend",
                frame,
                f"side {side} round",
                [[f"{side}_round", f"side {side.upper()} round", round_.gcode(sign)]],
            )
            | {"plunge": speeds["round"][1] * s["round_slower"]},
        ]
    jobs += [
        section(
            "spot",
            speeds["spot"],
            "drill",
            "a",
            "spots",
            [
                [
                    "a_spot",
                    "spot the holes",
                    _spot(spring_xy, plate_top, spot_spring, clear, boss_top)
                    + _spot([boss_xy], boss_top, spot_boss, clear, boss_top)[1:],
                ]
            ],
        ),
        section(
            "drill-35",
            speeds["drill-35"],
            "drill",
            "a",
            "spring holes",
            [
                [
                    "a_drill_36",
                    "#35 the spring holes",
                    _pecked(
                        spring_xy,
                        plate_top,
                        spring_tip,
                        float(spring_op["peck"]["step_mm"]),
                        clear,
                    ),
                ]
            ],
        ),
        section(
            "drill-24",
            speeds["drill-24"],
            "drill",
            "a",
            "boss hole",
            [
                [
                    "a_drill_25",
                    "#24 the boss",
                    _pecked(
                        [boss_xy],
                        boss_top,
                        boss_tip,
                        float(boss_op["peck"]["step_mm"]),
                        clear,
                    ),
                ]
            ],
        ),
        section(
            "em-3-8",
            speeds["slots"],
            "endmill",
            "a",
            "slots",
            [["a_slots", "P, X reference, slits, knife slots", slots_lines]],
        )
        # Its descents are all in air at the side feed; the plunge feed is the
        # X reference's way in.
        | {"plunge": entry_feed},
        section(
            "em-3-8",
            speeds["slots"],
            "endmill",
            "b",
            "ends",
            [["b_ends", "end-face slits", b_ends_lines]],
        ),
        *(
            section(
                "em-3-8",
                speeds["slots"],
                "endmill",
                "a",
                f"floor {end}",
                [[key, f"slot floor at {end}", floor_lines[key]]],
            )
            for key, end in (("floor_e", "E"), ("floor_f", "the far end"))
        ),
    ]
    jobs += [
        section(
            "em-quarter",
            speeds["flats"],
            "endmill",
            "a",
            f"shank flat {k}",
            [[f["key"], f"shank flat {k}", f["lines"]]],
        )
        for k, f in enumerate(flats, 1)
    ]
    jobs += [
        section(
            "em-quarter",
            speeds["stub sides"],
            "endmill",
            "a",
            "stub sides",
            [["stub_sides", "stub sides", side_lines]],
        ),
        section(
            "ball-quarter",
            speeds["stub flanks"],
            "ballend",
            "a",
            "stub top",
            [["stub_top", "upper flanks", top_lines]],
        ),
        section(
            "ball-quarter",
            speeds["stub flanks"],
            "ballend",
            "a",
            "stub bottom",
            [["stub_bottom", "lower flanks", bottom_lines]],
        ),
    ]
    lines_of = {key: lines for job in jobs for key, _label, lines in job["ops"]}

    # Expectations.
    t = numbers
    expect: list[list[Any]] = []

    def program(index: int, tools_: list[str], rpms: list[float], z_top: float) -> str:
        name = PROGRAMS[index][0]
        keys = [key for group in PROGRAMS[index][1] for key in group]
        expect.extend(
            [
                [
                    name,
                    "tool_changes",
                    {
                        "z_top": z_top,
                        "tools": [t[x] for x in tools_],
                        "loads_first": True,
                    },
                ],
                [name, "spindle", {"rpm": [[r] for r in rpms]}],
                [name, "pauses", {"z_top": z_top, "count": 0}],
                [name, "depth", {"z_min": min(_min_z(lines_of[k]) for k in keys)}],
            ]
        )
        return name

    def checks(
        name: str,
        k: int,
        radius: float,
        boxes: list[dict[str, Any]],
        z_top: float,
        holes: list[tuple[float, float]] = (),
    ) -> None:
        expect.extend(
            [
                [
                    f"{name}@{k}",
                    "rapids_clear",
                    {"z_top": z_top, "open_holes": [list(h) for h in holes]},
                ],
                [f"{name}@{k}", "air_feed", {"z_top": z_top}],
                [f"{name}@{k}", "keep_out", {"radius": radius, "boxes": boxes}],
            ]
        )

    for index, (levels, top_, frame_boxes) in enumerate(
        (
            (face_a_levels, p["gate_thickness_max_mm"], vise_boxes(face_a_jaw_top)),
            (face_b_levels, p["face_a_thickness_mm"], vise_boxes(face_b_jaw_top)),
        )
    ):
        name = program(index, ["em-half"], [speeds["face"][0]], top_)
        checks(name, 0, face_r, frame_boxes, top_)
        expect.append(
            [
                f"{name}@0",
                "face_passes",
                {
                    "z": levels[-1],
                    "y": [-width_max, 0.0],
                    "max_engagement": face_step,
                    "radius": face_r,
                    "span": length[1],
                    "corner": face_corner,
                    "overhang": FACE_OVERHANG_MM,
                },
            ]
        )
    for base, boxes in ((2, boxes_a), (7, boxes_b)):
        for offset, (tool, speed, radius) in enumerate(
            (
                ("em-half", "rough", rough_dia / 2),
                ("em-quarter", "finish", finish_dia / 2),
                ("ball-quarter", "round", ball_dia / 2),
            )
        ):
            name = program(base + offset, [tool], [speeds[speed][0]], 0.0)
            checks(name, 0, radius, boxes, 0.0)
    name = program(
        5,
        ["spot", "drill-35", "drill-24"],
        [speeds["spot"][0], speeds["drill-35"][0], speeds["drill-24"][0]],
        0.0,
    )
    holes = [*spring_xy, boss_xy]
    checks(name, 0, CENTRE_DRILL["body_mm"] / 2, boxes_a, boss_top, holes)
    checks(name, 1, g["spring_dia"] / 2, boxes_a, plate_top, holes)
    checks(name, 2, g["boss_tap_dia"] / 2, boxes_a, boss_top, holes)
    expect += [
        [
            f"{name}@1",
            "holes",
            {"centres": [list(h) for h in spring_xy], "z_bottom": _r(spring_tip)},
        ],
        [f"{name}@2", "holes", {"centres": [list(boss_xy)], "z_bottom": _r(boss_tip)}],
    ]
    name = program(6, ["em-3-8"], [speeds["slots"][0]], 0.0)
    checks(name, 0, slot_r, boxes_a, 0.0)
    for k, (xy, _what, _how) in enumerate(taps):
        name = PROGRAMS[10 + k][0]
        expect += [
            [
                name,
                "tap_stop",
                {
                    "tool": t["tap-guide"],
                    "at": list(xy),
                    "machine_top": MACHINE_Z_TOP_MM,
                },
            ],
            [name, "air_feed", {"z_top": 0.0}],
        ]
    name = program(31, ["em-3-8"], [speeds["slots"][0]], 0.0)
    checks(name, 0, slot_r, boxes_b, 0.0)
    for k, f in enumerate(flats):
        name = program(
            32 + k,
            ["em-quarter"],
            [speeds["flats"][0]],
            f["boxes"][0]["z_top"],
        )
        checks(name, 0, flat_r, f["boxes"], f["top"])
    name = program(
        36,
        ["em-quarter", "ball-quarter"],
        [speeds["stub sides"][0], speeds["stub flanks"][0]],
        stub_jaw_top,
    )
    checks(name, 0, flat_r, stub_boxes, 0.0)
    checks(name, 1, ball_r, stub_boxes, 0.0)
    name = program(37, ["ball-quarter"], [speeds["stub flanks"][0]], stub_jaw_top)
    checks(name, 0, ball_r, stub_boxes_b, 0.0)
    for index in (38, 39):
        name = program(index, ["em-3-8"], [speeds["slots"][0]], 0.0)
        checks(name, 0, slot_r, boxes_a, 0.0)

    # Table setups (side A & side B): 1-2-3 blocks (block_height_mm = 3 in) on
    # the table with LMS 1268 straps (19.05 mm over A/B) over the end blocks
    # and studs/nuts outside the blank ends (at most CLAMP_TOP_MM = 1.5 in over
    # A/B). Insert setups (33-38) use PM-6 vise jaws; facing (01-02) uses PM-6
    # vise jaws + 5/8 in (01) and 3/4 in (02) parallels, with 02 reseating
    # face A down on its parallels.
    def _table_fixture_solids(sign: float, boxes_src: list[dict[str, Any]]) -> list[dict[str, Any]]:
        under = -2 * top
        blk_h = p["block_height_mm"]
        stud_past = p["clamp_stud_past_toe_min_mm"]
        y_c = -1.3 * IN * sign
        sols = [_cam_fixtures.table(under - blk_h)]
        for b in boxes_src:
            if "block" in b["name"]:
                sols.append(_cam_fixtures.box(b["name"], tuple(b["x"]), tuple(b["y"]), (under - blk_h, under)))
            elif b["name"] == "E step clamp":
                sols.append(_cam_fixtures.box("E step clamp strap", tuple(b["x"]), tuple(b["y"]), (0.0, _cam_fixtures.STRAP_THICK_MM)))
                sols.append(
                    _cam_fixtures.cylinder(
                        "E step clamp stud and nut",
                        (CLAMP_TOE_IN_MM[0] + stud_past, y_c),
                        _cam_fixtures.STUD_NUT_RADIUS_MM,
                        (None, CLAMP_TOP_MM),
                    )
                )
            elif b["name"] == "far step clamp":
                sols.append(_cam_fixtures.box("far step clamp strap", tuple(b["x"]), tuple(b["y"]), (0.0, _cam_fixtures.STRAP_THICK_MM)))
                sols.append(
                    _cam_fixtures.cylinder(
                        "far step clamp stud and nut",
                        (-CLAMP_TOE_IN_MM[1] - stud_past, y_c),
                        _cam_fixtures.STUD_NUT_RADIUS_MM,
                        (None, CLAMP_TOP_MM),
                    )
                )
        return sols

    sol_a = _table_fixture_solids(1.0, boxes_a)
    sol_b = _table_fixture_solids(-1.0, boxes_b)
    fixture_overrides: dict[str, dict[str, Any]] = {}
    for prog_name, _ops in PROGRAMS:
        if any(k in prog_name for k in ("side-a", "floor-e", "floor-f")):
            ovr: dict[str, Any] = {"solids": sol_a}
            if "finish" in prog_name:
                # 1/4 in end mill set quarter_mill_table_projection_mm (1.50 in) out per plan.
                ovr["projections"] = {0: p["quarter_mill_table_projection_mm"]}
            elif "round" in prog_name:
                # 1/4 in ball end mill set ball_insert_projection_mm (1.25 in) out per plan;
                # narrow R8 collet clears the straps horizontally (> 6.6 mm), so measure the
                # wider spindle nose from the nose face (gauge=0.0 avoids double-counting on collar).
                ovr["projections"] = {0: p["ball_insert_projection_mm"] + p["r8_collet_gauge_mm"]}
                ovr["gauges"] = {0: 0.0}
            elif "slots" in prog_name or "floor-" in prog_name:
                # 3/8 in end mill set em_3_8_projection_mm (2.25 in) out per plan.
                ovr["projections"] = {0: p["em_3_8_projection_mm"]}
            fixture_overrides[prog_name] = ovr
        elif "side-b" in prog_name:
            ovr = {"solids": sol_b}
            if "finish" in prog_name:
                ovr["projections"] = {0: p["quarter_mill_table_projection_mm"]}
            elif "round" in prog_name:
                ovr["projections"] = {0: p["ball_insert_projection_mm"] + p["r8_collet_gauge_mm"]}
                ovr["gauges"] = {0: 0.0}
            elif "ends" in prog_name:
                ovr["projections"] = {0: p["em_3_8_projection_mm"]}
            fixture_overrides[prog_name] = ovr
        elif "shank-flat" in prog_name or prog_name.endswith("stub-top"):
            # Setups 7-8 (vise): 1/4 in end mill set quarter_mill_insert_projection_mm (1.75 in) out.
            fixture_overrides[prog_name] = {"projections": {0: p["quarter_mill_insert_projection_mm"]}}
    par_t = _cam_fixtures.PARALLEL_THICKNESS_MM
    par_x = (
        max(0.0, jaw_x[0]),
        min(length[0], jaw_x[1]),
    )
    _cam_fixtures.append_fixtures(
        expect,
        programs=PROGRAMS,
        plan=plan,
        shop=shop,
        numbers=numbers,
        jobs=jobs,
        overrides=fixture_overrides,
        supports={
            "sm-summing-lever-01-face-a": [
                _cam_fixtures.parallel_support(
                    "02-face-b fixed-jaw parallel",
                    par_x,
                    (-par_t, 0.0),
                    p["gate_thickness_max_mm"],
                    p["face_a_thickness_mm"],
                    along=0,
                ),
                _cam_fixtures.parallel_support(
                    "02-face-b moving-jaw parallel",
                    par_x,
                    (-p["gate_width_min_mm"], -p["gate_width_min_mm"] + par_t),
                    p["gate_thickness_max_mm"],
                    p["face_a_thickness_mm"],
                    along=0,
                ),
            ],
        },
    )

    return {
        "stem": STEM,
        "step": step_path,
        "comment": COMMENT,
        "frames": frames,
        "names": names,
        "numbers": numbers,
        "jobs": jobs,
        "manual": manual,
        "expect": expect,
        # For the process test: the surface and the paths it checks.
        "geometry": {k: v for k, v in g.items() if k not in ("spring_holes",)},
        "s": s,
    }


def expectations(ctx: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    """(program, ``_gcode.check_<name>``, kwargs) for every posted file."""
    return [(program, check, kwargs) for program, check, kwargs in ctx["expect"]]


def build(ctx: dict[str, Any], rt: Any) -> dict[str, Any]:
    """Runs inside freecadcmd with ``rt`` = ``_freecad_cam_runtime``. One Job per
    section; returns {"ops": {operation key: operation or manual section}}."""
    doc = rt.document()
    models = {
        key: rt.import_step(
            doc, f"Summing lever {key}", ctx["step"], frame["origin"], frame["axes"]
        )
        for key, frame in ctx["frames"].items()
    }
    ops: dict[str, Any] = {}
    for section in ctx["jobs"]:
        target = rt.job(
            doc, section["label"], [models[section["frame"]]], section["stock"]
        )
        tc = rt.tool_controller(
            doc,
            ctx["names"][section["tool"]],
            ctx["numbers"][section["tool"]],
            section["shape"],
            section["dia"],
            section["rpm"],
            section["feed"],
            section["plunge"],
            tip_angle=section.get("tip_angle"),
        )
        for key, label, lines in section["ops"]:
            ops[key] = rt.custom(target, tc, label, lines)
    ops.update(ctx["manual"])
    rt.generate(doc)
    return {"ops": ops}
