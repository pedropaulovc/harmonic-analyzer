"""FreeCAD CAM recipe for MHA-PD-17, the transgear disc hub.

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. The hub's sizes come
from the feature export (the flange, the base step, the
spigot, the faces' planes, the flange holes' centres, the set-screw tap's
station, azimuth and reach); the parallels, the flange mandrel and its
clamp, the spots, the runs past the faces, the pecks and the feeds from
``plan.toml`` ``[parameters]`` and
``milling_cuts``; the drills' diameters and the speeds from the shop
(``shop/``). Every path is written here (``rt.custom``): straight lines a
recipe can state exactly. Typed here, because no record carries them: the
#2 and #1 centre drills' catalogue geometry (they set the spot depths), the
twist drills' 118° point, the machine's Z top for the tap file's retract,
the approach, safe and clearance heights and the vise jaws' depth
(keep-out shapes only).

Route (plan text in ``plan.toml``): the hub is turned, faced and its bore
reamed on the lathe (no NC). Since design F its base step is .150 long,
less than the shop's least vise grip, so Setup 3 grips the shop-made flange
mandrel instead (shop-equipment fixtures.pd-transgear-disc-hub-flange-
mandrel): the hub stands on its front face on the mandrel's seat, its bore
on the pilot, clamped down on the spigot's end by an #8-32 screw and a
brass washer into the pilot's tap; the mandrel stands on 1 in parallels,
gripped across the jaws, its seat just above the jaw tops.
pd-transgear-disc-hub-01-flange-holes spots and drills the three #51 holes
through the flange into the air over the jaw tops. Setup 4 lays the hub
along the jaws, gripped across the base step on two parallels' inner top
edges, the flange and the spigot out past the jaws' left face, turned until
a pin in the flange hole 30° off the top reads its place:
pd-transgear-disc-hub-02-set-screw spots with the #1 centre drill and drills
3/64 down through the step into the bore;
pd-transgear-disc-hub-03-set-screw-tap brings the tap guide over it for
tapping #0-80 by hand.

Work frames (G54):
- pd-transgear-disc-hub-01-flange-holes: X0 Y0 the mandrel's pilot, swept
  before the hub goes on it (the bore's axis within half the pilot's
  clearance in it), Z0 the flange's rear face, +Z up the spigot, the holes
  where the hub happens to sit (their clocking is free until Setup 4 clocks
  the tap from them).
- pd-transgear-disc-hub-02-set-screw/-03-set-screw-tap: X0 the flange's rear
  face, +X along the hub toward its front face; Y0 the axis; Z0 the step's
  top line, the tap's side (the model's -Y) up.

Toolpath rules (owner rulings 2026-11-16): plunges at the cutting feed, real
G0 above the stock. The hole is tapped by hand (FluidNC cannot rigid-tap;
owner, Pedro, 2026-11-17), the T-handle wrench's centre hole on the spring
point of the Fisher tap guide in the 1/2 in R8 collet (owner, Pedro,
2026-11-21), spindle off, the operator jogging Z down to push the point
home. FluidNC refuses jogs while an M0 holds the program (FluidNC wiki,
"Single Block Mode",
http://wiki.fluidnc.com/en/features/single_block_mode), so the tap stop is
a file of its own that ends with M30 over its hole.
"""

from __future__ import annotations

import math
import re
from typing import Any

STEM = "pd_transgear_disc_hub"
COMMENT = "MHA-PD-17 transgear disc hub"
# Programs in order, each listing its operation keys. A program whose keys
# are grouped in tuples is one section per group (a FreeCAD Job), joined at
# M6 tool changes; the tap stop is a manual section, a file of its own.
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("pd-transgear-disc-hub-01-flange-holes", (("flange_spot",), ("flange_drill",))),
    ("pd-transgear-disc-hub-02-set-screw", (("tap_spot",), ("tap_drill",))),
    ("pd-transgear-disc-hub-03-set-screw-tap", ("tap_stop",)),
)
# Every program loads its own first tool (M6, the tool setter).
LOAD_FIRST_TOOL = tuple(name for name, _ops in PROGRAMS)
# Rule T-grip (cad/config/shop-equipment cnc.toml cnc.vise-grip):
# cam:pd_transgear_disc_hub fails on a vise setup off the parallels the rule
# picks.
ENFORCE_GRIP = True
# The plan's tools the mill runs, numbered by their places in the plan's tool
# list among these (the lathe tools, the tap, the gauges and the files are
# not).
CAM_TOOLS = ("spot", "drill-51", "spot-1", "drill-3-64", "tap-guide")
IN = 25.4
# ANSI #2 and #1 combined drills and countersinks, 60° included, their
# pilots ground with a 118° point: the shop records name the tools, not
# their geometry.
CENTRE_DRILLS = {
    "spot": {
        "body_mm": 3 / 16 * IN,
        "pilot_mm": 5 / 64 * IN,
        "pilot_length_mm": 5 / 64 * IN,
        "point_deg": 60.0,
        "pilot_point_deg": 118.0,
    },
    "spot-1": {
        "body_mm": 1 / 8 * IN,
        "pilot_mm": 3 / 64 * IN,
        "pilot_length_mm": 3 / 64 * IN,
        "point_deg": 60.0,
        "pilot_point_deg": 118.0,
    },
}
# Jobber drills' point (the shop records give the diameter only).
DRILL_POINT_DEG = 118.0
# The tap file's first motion: G53 G0 to machine Z0, the homed top (owner,
# Pedro, answered in person 2026-11-21: machine Z = 0 is the top of travel
# after homing).
MACHINE_Z_TOP_MM = 0.0
# Plunges and drill R planes start this far above the stock top: real G0
# brings the tool down to it.
SAFE_MM = 1.0
# Moves between cuts run this far above the stock top (or the jaw tops).
CLEAR_MM = 5.0
# Rapid re-entry into a pecked hole stops this far above the last peck.
PECK_REENTRY_MM = 0.5
# Keep-outs: each vise jaw's depth outward from the gripped part; the
# parallels' length (6 in, shop-equipment fixtures.parallels-lms-1232).
JAW_DEPTH_MM = IN
PARALLEL_LENGTH_MM = 6 * IN
# The least air the recipe leaves between a drill and a shoulder it runs
# beside, and the least seat of the hub's front face on the mandrel.
AIR_MIN_MM = 0.2
SEAT_MIN_MM = 0.5
# Setup 1 (lathe): the blade's chuck-side face at least this far from the
# jaw fronts when it parts the hub off.
BLADE_ROOM_MM = 3.0
# A plan number the recipe recomputes must agree to this (its rounding).
PLAN_TOL_MM = 0.01
# A drill against its hole's printed band: the shop records the 3/64's
# nominal (1.190625), the band's floor is that size rounded to 1.191.
SIZE_TOL_MM = 0.001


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
        match = re.fullmatch(r"\{\{process\.(\w+)\}\}", value)
        if not match:
            raise ValueError(f"{what}: expected a number or {{{{process.<name>}}}}")
        return float(plan["parameters"][match.group(1)])
    return float(value)


def _cut(plan: dict[str, Any], name: str, key: str) -> float:
    """Field ``key`` of the plan's milling cut ``name``."""
    return _resolve(plan, _op_with_cut(plan, name)[1][key], f"'{name}' {key}")


def _setting(
    plan: dict[str, Any], shop: dict[str, Any], cut: str
) -> tuple[float, float]:
    """(rpm, mm/min) of the shop setting the operation holding ``cut`` names
    (its literal ``in/min`` feed); the cut's own rpm and feed must agree."""
    op, _record_cut = _op_with_cut(plan, cut)
    record = shop["settings"][op["settings"]]
    rpm = float(record["rpm"])
    match = re.fullmatch(r"([\d.]+) in/min", record["feed"])
    if not match:
        raise ValueError(f"setting {op['settings']}: feed {record['feed']!r}")
    feed = float(match.group(1)) * IN
    for key, expected in (("rpm", rpm), ("feed_mm_min", feed)):
        if not math.isclose(_cut(plan, cut, key), expected, abs_tol=1e-3):
            raise ValueError(
                f"'{cut}' {key} {_cut(plan, cut, key):g} is not its setting's {expected:g}"
            )
    return rpm, feed


def _shop_tool(plan: dict[str, Any], shop: dict[str, Any], tool: str) -> dict[str, Any]:
    ref = next(t["ref"] for t in plan["tools"] if t["id"] == tool)
    return shop["tools"][ref]


def _r(value: float) -> float:
    """A coordinate as the post prints it (3 places)."""
    return round(value + 0.0, 3)


def _box(
    name: str, x: tuple[float, float], y: tuple[float, float], z_top: float
) -> dict[str, Any]:
    return {"name": name, "x": [x[0], x[1]], "y": [y[0], y[1]], "z_top": z_top}


def _agree(plan: dict[str, Any], key: str, value: float) -> None:
    """A plan parameter the recipe recomputes from the export and the shop."""
    stated = float(plan["parameters"][key])
    if not math.isclose(stated, value, abs_tol=PLAN_TOL_MM):
        raise ValueError(f"process.{key} {stated:g}, the recipe computes {value:.4f}")


def _spot_depth(tool: str, dia: float) -> float:
    """Depth below the surface at which centre drill ``tool`` reaches
    ``dia``: on its pilot's 118° point under the pilot's diameter, on its 60°
    countersink between the pilot and the body."""
    drill = CENTRE_DRILLS[tool]
    pilot, body = drill["pilot_mm"], drill["body_mm"]
    if not 0 < dia <= body or math.isclose(dia, pilot, abs_tol=1e-6):
        raise ValueError(
            f"spot Ø{dia:.3f} is not a point spot under the pilot Ø{pilot:.3f} "
            f"nor between the pilot and the body Ø{body:.3f}"
        )
    if dia < pilot:
        return dia / 2 / math.tan(math.radians(drill["pilot_point_deg"] / 2))
    half = math.radians(drill["point_deg"] / 2)
    return drill["pilot_length_mm"] + (dia - pilot) / 2 / math.tan(half)


def _point(dia: float) -> float:
    """A twist drill's point length."""
    return dia / 2 / math.tan(math.radians(DRILL_POINT_DEG / 2))


def _plunge(xy: tuple[float, float], top: float, z: float, clear: float) -> list[str]:
    """One feed from the R plane over ``top`` to ``z``, a rapid back out."""
    clear, r_plane = _r(clear), _r(top + SAFE_MM)
    return [
        f"G0 Z{clear:.3f}",
        f"G0 X{xy[0]:.3f} Y{xy[1]:.3f}",
        f"G0 Z{r_plane:.3f}",
        f"G1 Z{_r(z):.3f} F{{feed}}",
        f"G0 Z{r_plane:.3f}",
        f"G0 Z{clear:.3f}",
    ]


def _pecked(
    xy: tuple[float, float], top: float, tip: float, peck: float, clear: float
) -> list[str]:
    """Feed from ``top`` to ``tip`` in pecks of ``peck`` with a full retract
    to the R plane and a rapid back to just above the last peck. Moves to
    and from the hole run at ``clear``."""
    clear, r_plane = _r(clear), _r(top + SAFE_MM)
    depths = []
    depth = top
    while depth - peck > tip + 1e-6:
        depth -= peck
        depths.append(_r(depth))
    depths.append(_r(tip))
    lines = [f"G0 Z{clear:.3f}", f"G0 X{xy[0]:.3f} Y{xy[1]:.3f}", f"G0 Z{r_plane:.3f}"]
    previous = None
    for z in depths:
        if previous is not None:
            lines += [f"G0 Z{r_plane:.3f}", f"G0 Z{_r(previous + PECK_REENTRY_MM):.3f}"]
        lines.append(f"G1 Z{z:.3f} F{{feed}}")
        previous = z
    return lines + [f"G0 Z{r_plane:.3f}", f"G0 Z{clear:.3f}"]


def _geometry(features: dict[str, Any]) -> dict[str, Any]:
    """The hub as the route assumes it: on the model Z axis, the flange's
    rear face at z = 0, the spigot toward +Z, the base step to
    the hub front face toward -Z; the flange holes through along Z on one
    circle; the set-screw tap radial from the step's O.D. into the bore on
    the model's -Y, stationed from the flange's rear face."""
    f = features["features"]

    def plane(name: str) -> float:
        return f[name]["plane"]["value"]

    if plane("flange_rear_face") != 0.0:
        raise ValueError("flange_rear_face: expected the model's z = 0 plane")
    front, flange_front, spigot_end = (
        plane("front_face"),
        plane("flange_front_face"),
        plane("spigot_end"),
    )
    step, tap = f["step"], f["set_screw_tap"]
    step_front = step["at"][2]
    if not math.isclose(step_front, front, abs_tol=1e-6):
        raise ValueError("step: expected to run to the hub's front face")
    if not front < flange_front < 0.0 < spigot_end:
        raise ValueError("faces: expected front, flange front, rear, spigot end up Z")
    for name in ("flange", "step", "spigot", "bore"):
        feature = f[name]
        if feature["at"][:2] != [0.0, 0.0] or abs(feature["axis"][2]) != 1.0:
            raise ValueError(f"{name}: expected on the model Z axis")
    holes = []
    for k in (1, 2, 3):
        hole = f[f"flange_hole_{k}"]
        if hole["axis"] != [0.0, 0.0, -1.0] or not hole["thru"] or hole["at"][2] != 0.0:
            raise ValueError(
                f"flange_hole_{k}: expected through along -Z from the rear face"
            )
        low, high = hole["bolt_circle_dia"]
        if not low <= 2 * math.hypot(*hole["at"][:2]) <= high:
            raise ValueError(f"flange_hole_{k}: its centre lies off its printed circle")
        holes.append((hole["at"][0], hole["at"][1]))
    step_r = step["nominal_dia"] / 2
    station = tap["station_nominal"]
    if (
        tap["axis"] != [0.0, 1.0, 0.0]
        or tap["at"][0] != 0.0
        or not math.isclose(tap["at"][1], -step_r, abs_tol=1e-6)
        or tap["angle_deg"] != 270.0
        or tap["into"] != "bore"
    ):
        raise ValueError(
            "set_screw_tap: expected radial along +Y from the step's O.D. on -Y, into the bore"
        )
    if tap["station_from"] != "flange_rear_face" or not math.isclose(
        tap["at"][2], -station, abs_tol=1e-6
    ):
        raise ValueError("set_screw_tap: expected its station from the flange's rear face")
    if not flange_front > -station > step_front:
        raise ValueError("set_screw_tap: expected on the step")
    return {
        "front": front,
        "flange_front": flange_front,
        "step_front": step_front,
        "spigot_end": spigot_end,
        "flange_dia": f["flange"]["nominal_dia"],
        "flange_least": f["flange"]["dia"][0],
        "spigot_dia": f["spigot"]["dia_ref"],
        "step_dia": step["nominal_dia"],
        "step_band": step["dia"],
        "bore_dia": f["bore"]["dia_ref"],
        "overall": f["spigot_end"]["length_nominal"],
        "holes": holes,
        "hole_angles": [f[f"flange_hole_{k}"]["angle_deg"] for k in (1, 2, 3)],
        "bolt_circle": f["flange_hole_1"]["bolt_circle_dia_nominal"],
        "flange_hole_dia": f["flange_hole_1"]["dia"],
        "station": station,
        "tap_dia": tap["dia"],
        "tap_angle": tap["angle_deg"],
    }


def context(
    features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str
) -> dict[str, Any]:
    g = _geometry(features)
    p = plan["parameters"]

    # Lathe claims the traveler states (no NC): Setup 1's stickout holds the
    # facing, the parted hub, its kerf and the blade's and the AR's room, and
    # its step runs to the flange's front face; Setup 2's regrip on the step
    # leaves the flange and the parted end out of the jaws.
    used = p["face_allowance_in"] + p["part_off_in"] + p["part_kerf_in"]
    if p["stickout_mm"] < used * IN + BLADE_ROOM_MM:
        raise ValueError(
            "process.stickout_mm leaves the blade no room clear of the jaws"
        )
    if not math.isclose(
        p["part_off_in"], g["overall"] / IN + p["regrip_allowance_in"], abs_tol=1e-4
    ):
        raise ValueError(
            "process.part_off_in is not the overall plus the regrip allowance"
        )
    _agree(plan, "flange_front_z_mm", g["flange_front"] - g["front"])
    _agree(plan, "regrip_out_mm", p["part_off_in"] * IN - (g["flange_front"] - g["front"]))
    if not math.isclose(p["bar_use_in"], used, abs_tol=0.01):
        raise ValueError("process.bar_use_in is not the faced, parted length and kerf")
    if p["flange_run_in"] < p["part_off_in"] + p["part_kerf_in"]:
        raise ValueError("process.flange_run_in stops short of the parting line")

    # Tools: the spots under their drills; the #51 and the 3/64 inside their
    # bands.
    d51 = _shop_tool(plan, shop, "drill-51")["diameter_mm"]
    d364 = _shop_tool(plan, shop, "drill-3-64")["diameter_mm"]
    for name, dia, band in (
        ("drill-51", d51, g["flange_hole_dia"]),
        ("drill-3-64", d364, g["tap_dia"]),
    ):
        if not band[0] - SIZE_TOL_MM <= dia <= band[1]:
            raise ValueError(f"{name} Ø{dia} is outside its hole band {band}")
    for cut, dia in (("flange drill", d51), ("tap drill", d364)):
        if not math.isclose(_cut(plan, cut, "cutter_dia_mm"), dia, abs_tol=1e-6):
            raise ValueError(f"'{cut}' cutter_dia_mm is not its tool's Ø{dia}")
    for cut, key, drill in (
        ("flange spot", "flange_spot_dia_mm", d51),
        ("tap spot", "tap_spot_dia_mm", d364),
    ):
        if not math.isclose(_cut(plan, cut, "cutter_dia_mm"), p[key], abs_tol=1e-6):
            raise ValueError(f"'{cut}' cutter_dia_mm is not process.{key}")
        if p[key] >= drill:
            raise ValueError(f"the '{cut}' is not under its drill")
    flange_spot = _spot_depth("spot", p["flange_spot_dia_mm"])
    tap_spot = _spot_depth("spot-1", p["tap_spot_dia_mm"])

    cuts = ("flange spot", "flange drill", "tap spot", "tap drill")
    speeds = {name: _setting(plan, shop, name) for name in cuts}
    for names, key in (
        (("flange spot", "tap spot"), "spot_feed_per_min_mm"),
        (("flange drill", "tap drill"), "drill_feed_per_min_mm"),
    ):
        for name in names:
            if not math.isclose(speeds[name][1], p[key], abs_tol=1e-3):
                raise ValueError(f"'{name}' feed is not process.{key}")

    names = {t["id"]: t["name"] for t in plan["tools"]}
    numbers = {
        t["id"]: n
        for n, t in enumerate((t for t in plan["tools"] if t["id"] in CAM_TOOLS), 1)
    }
    missing = sorted(set(CAM_TOOLS) - set(numbers))
    if missing:
        raise ValueError(f"plan tools lack {missing}")
    half_w = p["vise_jaw_width_mm"] / 2
    half_p = PARALLEL_LENGTH_MM / 2
    thickness = p["parallel_thickness_mm"]
    step_r, step_r_max = g["step_dia"] / 2, g["step_band"][1] / 2
    flange_r = g["flange_dia"] / 2
    spigot_r = g["spigot_dia"] / 2

    def section(
        tool: str, dia: float, shape: str, cut: str, tip: float | None, frame: str, stock
    ) -> dict[str, Any]:
        rpm, feed = speeds[cut]
        return {
            "tool": tool,
            "dia": dia,
            "shape": shape,
            "rpm": rpm,
            "feed": feed,
            "plunge": feed,
            "tip_angle": tip,
            "frame": frame,
            "stock": stock,
        }

    # --- pd-transgear-disc-hub-01-flange-holes: upright on the flange
    # mandrel, its bore on the pilot, the hub front face on the seat, an
    # #8-32 screw and washer down on the spigot's end; the mandrel on the
    # 1 in parallels, gripped across the jaws. Z0 the flange's rear face. ---
    mandrel_r = p["mandrel_dia_mm"] / 2
    _agree(plan, "flange_parallel_gap_mm", p["mandrel_dia_mm"] - 2 * thickness)
    _agree(plan, "mandrel_height_mm", p["mandrel_body_mm"] + p["mandrel_pilot_length_mm"])
    # The pilot enters the least bore; its top stays under the spigot's end
    # on the shortest hub, so the washer bears on the spigot, not the pilot.
    # The bore prints its reamer's size and no band: the least bore is the
    # GO the plan accepts it on, that size, and the largest its NO-GO.
    if not math.isclose(p["bore_go_mm"], g["bore_dia"], abs_tol=1e-3):
        raise ValueError("process.bore_go_mm is not the bore's printed size")
    bore_least = p["bore_go_mm"]
    if p["mandrel_pilot_dia_max_mm"] >= bore_least:
        raise ValueError("process.mandrel_pilot_dia_max_mm: the pilot does not enter the bore")
    if not p["mandrel_pilot_dia_min_mm"] < p["mandrel_pilot_dia_max_mm"]:
        raise ValueError("process.mandrel_pilot_dia_min_mm: not under the pilot's maximum")
    overall_least = features["features"]["spigot_end"]["length"][0]
    if p["mandrel_pilot_length_mm"] > overall_least - AIR_MIN_MM:
        raise ValueError(
            "process.mandrel_pilot_length_mm: the pilot stands up to the spigot's end"
        )
    # The hub front face seats on the mandrel's face, between the bore's
    # edge and the least of the mandrel and the step.
    if min(g["step_band"][0] / 2, mandrel_r) - bore_least / 2 < SEAT_MIN_MM:
        raise ValueError("the hub's front face does not seat on the mandrel")
    # The mandrel stands on the 1 in parallels across the jaws: its seat
    # face (the hub front face) above the jaw tops, the grip on the mandrel
    # at least the shop's least.
    grip = p["vise_jaw_height_mm"] - p["parallel_height_mm"]
    if grip < shop["limits"]["vise_grip_min_mm"]:
        raise ValueError("process.parallel_height_mm: the jaws grip the mandrel under the shop's least")
    flange_jaw_top = g["front"] + grip - p["mandrel_body_mm"]
    _agree(plan, "flange_jaw_top_mm", flange_jaw_top)
    if flange_jaw_top > g["front"] - AIR_MIN_MM:
        raise ValueError("process.mandrel_body_mm: the jaw tops reach the hub's front face")
    flange_tip = g["flange_front"] - p["flange_drill_past_mm"] - _point(d51)
    _agree(plan, "flange_drill_tip_mm", flange_tip)
    # The 120° and 240° holes stand over the jaw tops: their points stop the
    # shop's jaw-clearance floor short of them.
    import cam_nc

    if flange_tip < flange_jaw_top + cam_nc.jaw_clearance_min_mm():
        raise ValueError("process.flange_drill_tip_mm: the #51's point reaches the jaw tops")
    stated = _op_with_cut(plan, "flange drill")[0]
    if not math.isclose(
        float(stated["hole_depth_mm"]),
        -g["flange_front"] + p["flange_drill_past_mm"],
        abs_tol=PLAN_TOL_MM,
    ):
        raise ValueError(
            "'flange drill' hole_depth_mm is not the flange and the run past it"
        )
    if stated["peck"] != "none":
        raise ValueError("'flange drill' is one feed: peck = \"none\"")
    # The clamp: the washer pushed fully aside on the screw still bears on
    # the spigot's end outside the largest bore and under the head; its rim
    # then reaches clamp_r. The head's top stands on the thickest washer the
    # traveler accepts.
    washer_float = (p["clamp_washer_id_mm"] - p["clamp_screw_major_mm"]) / 2
    clamp_r = p["clamp_washer_od_mm"] / 2 + washer_float
    bore_most = p["bore_nogo_mm"]
    if not bore_least < bore_most:
        raise ValueError("process.bore_nogo_mm: not over the GO")
    if p["clamp_washer_od_mm"] / 2 - washer_float - bore_most / 2 < SEAT_MIN_MM:
        raise ValueError("the clamp washer does not bear on the spigot's end")
    if p["clamp_head_dia_mm"] / 2 - washer_float <= p["clamp_washer_id_mm"] / 2:
        raise ValueError("the clamp screw's head does not cover the washer's hole")
    clamp_top = g["spigot_end"] + p["clamp_washer_max_mm"] + p["clamp_head_height_mm"]
    _agree(plan, "flange_clamp_top_mm", clamp_top)
    for x, y in g["holes"]:
        r = math.hypot(x, y)
        if r - CENTRE_DRILLS["spot"]["body_mm"] / 2 <= spigot_r:
            raise ValueError("the centre drill's body reaches the spigot")
        if r - CENTRE_DRILLS["spot"]["body_mm"] / 2 < clamp_r + AIR_MIN_MM:
            raise ValueError("the centre drill's body reaches the clamp washer")
        if r - d51 / 2 <= step_r_max + AIR_MIN_MM:
            raise ValueError("a flange hole's drill runs into the step")
    flange_clear = max(flange_jaw_top, clamp_top) + CLEAR_MM
    _agree(plan, "flange_clear_mm", flange_clear)
    if p["flange_tool_out_min_in"] * IN < flange_clear - flange_tip:
        raise ValueError(
            "process.flange_tool_out_min_in: the chuck reaches the clamp screw's head"
        )
    hole_xy = [[_r(x), _r(y)] for x, y in g["holes"]]
    upright_stock = (
        (-flange_r, flange_r),
        (-flange_r, flange_r),
        (g["front"], g["spigot_end"]),
    )
    jobs = [
        {
            **section(
                "spot",
                CENTRE_DRILLS["spot"]["body_mm"],
                "drill",
                "flange spot",
                CENTRE_DRILLS["spot"]["point_deg"],
                "upright",
                upright_stock,
            ),
            "label": "flange spots",
            "ops": [
                [
                    "flange_spot",
                    "spot the three flange holes",
                    [
                        line
                        for xy in hole_xy
                        for line in _plunge(xy, 0.0, -flange_spot, flange_clear)
                    ],
                ]
            ],
        },
        {
            **section(
                "drill-51", d51, "drill", "flange drill", DRILL_POINT_DEG, "upright",
                upright_stock,
            ),
            "label": "flange drill",
            "ops": [
                [
                    "flange_drill",
                    "drill #51 through the flange",
                    [
                        line
                        for xy in hole_xy
                        for line in _plunge(xy, 0.0, flange_tip, flange_clear)
                    ],
                ]
            ],
        },
    ]
    gap_half = mandrel_r - thickness
    mandrel_foot = g["front"] - p["mandrel_body_mm"]
    upright_boxes = [
        _box(
            "moving jaw",
            (-half_w, half_w),
            (-mandrel_r - JAW_DEPTH_MM, -mandrel_r),
            flange_jaw_top,
        ),
        _box(
            "fixed jaw", (-half_w, half_w), (mandrel_r, mandrel_r + JAW_DEPTH_MM), flange_jaw_top
        ),
        _box("moving-jaw parallel", (-half_p, half_p), (-mandrel_r, -gap_half), mandrel_foot),
        _box("fixed-jaw parallel", (-half_p, half_p), (gap_half, mandrel_r), mandrel_foot),
    ]
    upright_circles = [
        {"name": "clamp", "centre": [0.0, 0.0], "radius": clamp_r, "z_top": clamp_top},
        {"name": "spigot", "centre": [0.0, 0.0], "radius": spigot_r, "z_top": g["spigot_end"]},
        {"name": "step", "centre": [0.0, 0.0], "radius": step_r_max, "z_top": g["flange_front"]},
        {"name": "mandrel", "centre": [0.0, 0.0], "radius": mandrel_r, "z_top": g["front"]},
    ]

    # --- pd-transgear-disc-hub-02-set-screw/-03-set-screw-tap: lying along
    # the jaws, gripped across the step on the parallels' inner top edges;
    # Z0 the step's top line. -------------------------------------------------
    gap = g["step_dia"] - 2 * thickness
    drop = math.sqrt(step_r**2 - (gap / 2) ** 2)  # the axis above the parallels' tops
    _agree(plan, "cross_axis_height_mm", drop)
    cross_jaw_top = p["vise_jaw_height_mm"] - p["parallel_height_mm"] - drop - step_r
    _agree(plan, "cross_jaw_top_mm", cross_jaw_top)
    # The flange's front face on the jaws' left face: past it the flange and
    # the spigot overhang.
    _agree(plan, "cross_overhang_mm", g["spigot_end"] - g["flange_front"])
    station = g["station"]
    # The setup's beam runs from the spigot's end (its left end): the hole's
    # station on it.
    _agree(plan, "tap_beam_station_mm", g["spigot_end"] + station)
    # The #1 centre drill's body, above its pilot, stays clear of the
    # flange's front face beside the hole.
    if station - CENTRE_DRILLS["spot-1"]["body_mm"] / 2 < -g["flange_front"] + AIR_MIN_MM:
        raise ValueError("the #1 centre drill's body reaches the flange")
    if station + d364 / 2 > -g["step_front"] - AIR_MIN_MM:
        raise ValueError("the 3/64 runs off the step's front face")
    import _cam_fixtures

    # The tap stack's ceiling (-03-set-screw-tap, the same hold) over the
    # vise bed, the parallels and the step's top above them.
    _agree(plan, "tap_stack_max_mm", _cam_fixtures.tap_stack_max_mm(
        shop, p["vise_bed_height_mm"] + p["parallel_height_mm"] + (drop + step_r), p["r8_collet_gauge_mm"]))
    # The 3/64's full diameter runs to the bore's axis (the tap's point
    # follows it there); its point stays off the bore's far wall.
    tap_tip = -(step_r + _point(d364))
    _agree(plan, "tap_drill_tip_mm", tap_tip)
    if -tap_tip >= step_r + g["bore_dia"] / 2 - AIR_MIN_MM:
        raise ValueError("the 3/64's point reaches the bore's far wall")
    _agree(plan, "tap_tip_below_jaw_top_mm", cross_jaw_top - tap_tip)
    stated = _op_with_cut(plan, "tap drill")[0]
    if stated["hole_depth_mm"] != "{{cad.set_screw_tap_into_axis_mm}}":
        raise ValueError(
            "'tap drill' hole_depth_mm is not {{cad.set_screw_tap_into_axis_mm}}"
        )
    if stated["peck"] != {"step_mm": p["peck_3_64_mm"], "retract": "full"}:
        raise ValueError("'tap drill' peck is not process.peck_3_64_mm with full retract")
    if p["peck_3_64_mm"] > d364 + 1e-6:
        raise ValueError("process.peck_3_64_mm pecks over the 3/64's diameter")
    # Setup 4 turns the hub about its axis until a pin in the flange hole
    # nearest the tap's side reads its Y. The tap's azimuth carries the
    # title block's angular tolerance, so the pin's Y may stray by the
    # bolt circle radius × the cosine's change over that angle, the smaller
    # side. Stated to 0.1 µm: the plan prints it.
    tap_axis = math.radians(g["tap_angle"])
    pin_angle = max(g["hole_angles"], key=lambda a: math.cos(math.radians(a) - tap_axis))
    radius = g["bolt_circle"] / 2
    pin_y = radius * math.cos(math.radians(pin_angle))
    angular = features["general_tolerances"]["angular_deg"]
    orient = min(
        abs(radius * math.cos(math.radians(pin_angle + side * angular)) - pin_y)
        for side in (-1, 1)
    )
    _agree(plan, "orient_pin_y_mm", pin_y)
    if not math.isclose(p["orient_band_mm"], orient, abs_tol=1e-4):
        raise ValueError(
            f"process.orient_band_mm {p['orient_band_mm']:g}, the recipe computes "
            f"{orient:.4f} (bolt circle radius × the cosine's change over {angular:g}°)"
        )
    tap_xy = [_r(station), 0.0]
    flange_top = flange_r - step_r
    cross_clear = max(cross_jaw_top, flange_top) + CLEAR_MM
    if p["tap_tool_out_min_in"] * IN < cross_clear - tap_tip:
        raise ValueError(
            "process.tap_tool_out_min_in: the chuck reaches the jaw tops"
        )
    lying_stock = (
        (-g["spigot_end"], -g["front"]),
        (-flange_r, flange_r),
        (-step_r - flange_r, flange_top),
    )
    jobs += [
        {
            **section(
                "spot-1",
                CENTRE_DRILLS["spot-1"]["body_mm"],
                "drill",
                "tap spot",
                CENTRE_DRILLS["spot-1"]["point_deg"],
                "lying",
                lying_stock,
            ),
            "label": "tap spot",
            "ops": [
                [
                    "tap_spot",
                    "spot the set-screw hole",
                    _plunge(tap_xy, 0.0, -tap_spot, cross_clear),
                ]
            ],
        },
        {
            **section(
                "drill-3-64", d364, "drill", "tap drill", DRILL_POINT_DEG, "lying", lying_stock
            ),
            "label": "tap drill",
            "ops": [
                [
                    "tap_drill",
                    "drill 3/64 into the bore",
                    _pecked(tap_xy, 0.0, tap_tip, p["peck_3_64_mm"], cross_clear),
                ]
            ],
        },
    ]
    # The tap stop: the tap guide loaded by the file's own M6 (its %msg
    # names the hole), Z to the machine's top in machine coordinates before
    # any XY, over the hole, M30: the controller ends Idle, so the operator
    # can jog the guide's point down into the wrench.
    manual = {
        "tap_stop": {
            "tool": numbers["tap-guide"],
            "label": names["tap-guide"],
            "setting": "SPINDLE STAYS OFF. NEXT: 0-80 TAP IN THE SET-SCREW HOLE",
            "gcode": [
                f"G53 G0 Z{MACHINE_Z_TOP_MM:.3f}",
                f"G0 X{tap_xy[0]:.3f} Y{tap_xy[1]:.3f}",
                "(0-80 TAP IN THE SET-SCREW HOLE. JOG Z DOWN TO PUSH THE GUIDE POINT HOME IN THE WRENCH."
                " TAP BY HAND TO THE NOTED DRO Z, READ WITH THE POINT PUSHED HOME. JOG Z UP CLEAR)",
                "M30",
            ],
            "at": tap_xy,
        }
    }
    # Keep-outs: the jaws across the step from the jaws' left face (the
    # flange's front face) rightward, their tops cross_jaw_top above Z0; the
    # parallels under it, their tops at the axis less the drop; the flange
    # and the spigot past the jaws' left face.
    jaws_x = (-g["flange_front"], -g["flange_front"] + p["vise_jaw_width_mm"])
    par_top = -step_r - drop
    lying_boxes = [
        _box("moving jaw", jaws_x, (-step_r - JAW_DEPTH_MM, -step_r), cross_jaw_top),
        _box("fixed jaw", jaws_x, (step_r, step_r + JAW_DEPTH_MM), cross_jaw_top),
        _box("moving-jaw parallel", jaws_x, (-step_r, -gap / 2), par_top),
        _box("fixed-jaw parallel", jaws_x, (gap / 2, step_r), par_top),
        _box("flange", (0.0, -g["flange_front"]), (-flange_r, flange_r), flange_top),
        _box("spigot", (-g["spigot_end"], 0.0), (-spigot_r, spigot_r), spigot_r - step_r),
    ]
    # Model point p -> axes · (p - origin): the flange's rear face X0, +X
    # toward the hub front face (the model's -Z); Y0 the axis (the model's
    # +X); Z0 the step's top line on the model's -Y, up.
    frames = {
        "upright": {
            "origin": [0.0, 0.0, 0.0],
            "axes": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
        },
        "lying": {
            "origin": [0.0, -step_r, 0.0],
            "axes": [[0, 0, -1], [1, 0, 0], [0, -1, 0]],
        },
    }

    def hole_checks(
        centres: list[list[float]], bottom: float, radius_: float, boxes, circles=()
    ) -> list[list[Any]]:
        return [
            ["holes", {"centres": centres, "z_bottom": _r(bottom)}],
            ["rapids_clear", {"z_top": 0.0, "open_holes": centres}],
            ["vertical_below_top", {"z_top": 0.0}],
            ["air_feed", {"z_top": 0.0}],
            ["keep_out", {"radius": radius_, "boxes": boxes, "circles": list(circles)}],
        ]

    t = numbers
    expect: list[list[Any]] = []
    for name, tools, cuts_of, z_min, pauses_top in (
        (
            "pd-transgear-disc-hub-01-flange-holes",
            ("spot", "drill-51"),
            ("flange spot", "flange drill"),
            flange_tip,
            flange_clear - CLEAR_MM,
        ),
        (
            "pd-transgear-disc-hub-02-set-screw",
            ("spot-1", "drill-3-64"),
            ("tap spot", "tap drill"),
            tap_tip,
            cross_clear - CLEAR_MM,
        ),
    ):
        expect += [
            [
                name,
                "tool_changes",
                {"z_top": _r(pauses_top), "tools": [t[k] for k in tools], "loads_first": True},
            ],
            [name, "spindle", {"rpm": [[speeds[cut][0]] for cut in cuts_of]}],
            [name, "pauses", {"z_top": _r(pauses_top), "count": 0}],
            [name, "depth", {"z_min": _r(z_min)}],
        ]
    sections = (
        (
            "pd-transgear-disc-hub-01-flange-holes@0",
            hole_xy,
            -flange_spot,
            CENTRE_DRILLS["spot"]["body_mm"],
            upright_boxes,
            upright_circles,
        ),
        (
            "pd-transgear-disc-hub-01-flange-holes@1",
            hole_xy,
            flange_tip,
            d51,
            upright_boxes,
            upright_circles,
        ),
        (
            "pd-transgear-disc-hub-02-set-screw@0",
            [tap_xy],
            -tap_spot,
            CENTRE_DRILLS["spot-1"]["pilot_mm"],
            lying_boxes,
            (),
        ),
        ("pd-transgear-disc-hub-02-set-screw@1", [tap_xy], tap_tip, d364, lying_boxes, ()),
    )
    for program, centres, bottom, dia, boxes, circles in sections:
        expect += [
            [program, check, kwargs]
            for check, kwargs in hole_checks(centres, bottom, dia / 2, boxes, circles)
        ]
    expect += [
        [
            "pd-transgear-disc-hub-03-set-screw-tap",
            "tap_stop",
            {"tool": t["tap-guide"], "at": tap_xy, "machine_top": MACHINE_Z_TOP_MM},
        ],
        ["pd-transgear-disc-hub-03-set-screw-tap", "air_feed", {"z_top": 0.0}],
    ]

    _cam_fixtures.append_fixtures(
        expect,
        programs=PROGRAMS,
        plan=plan,
        shop=shop,
        numbers=numbers,
        jobs=jobs,
        overrides={
            # #2 centre drill body clears the floating #8-32 clamp washer horizontally by 0.489 mm.
            "pd-transgear-disc-hub-01-flange-holes": {"side_clearances": {"clamp": 0.45}},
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
            doc, f"Hub {key}", ctx["step"], frame["origin"], frame["axes"]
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
