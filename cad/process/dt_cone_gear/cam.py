"""FreeCAD CAM recipe for MHA-DT-03, the cone gears: one tooth space a run.

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` (the default configuration, T120) and the
plan/shop TOML, then runs :func:`build` inside headless FreeCAD
(``freecadcmd``) with that context and checks the posted G-code against
:func:`expectations`. The face width comes from the feature export; each
group's plunge (its gears' deepest) and least tip radius from the plan's
``[parameters]`` (checked against ``dt_cone_gear_spec`` by
``test_dt_cone_gear_process.py``); the X stations, the
clear position and the first run's allowance from ``plan.toml``; the
cutters' speeds and feeds from the shop (``settings.gear-cutter-48dp-c675``
in ``shop/dt.toml``) and the plan (C360). The path is written here
(``rt.custom``): straight lines.

Three programs, one a work-holding (``plan.toml``), each one tooth space:
- dt-cone-gear-01-bar-end: T012 and T018 cut on the C675 bar's end, the bar
  in the BS-0's 3-jaw; the cutter's rim passes over the Ø.18 neck.
- dt-cone-gear-02-round-arbor: T024 on the round arbor MHA-DT-03-TL-07.
- dt-cone-gear-03-keyed: T030-T120 on the keyed arbor MHA-DT-03-TL-03.
The operator indexes the BS-0 one tooth and runs the file again.

Work frame (G55), set by the traveler's touch-offs: X0 the face away from
the head (the free face on the bar, the parted face on an arbor), +X away
from the head (3D probe on a jaw's front face); Z0 the cutter's central
plane on the gear's axis (a tooth's flat side on a feeler blade on a 1-2-3
block whose top the 3D probe reads against a miked round on the axis); Y0 the
tooth tip on the outside less the first run's allowance, +Y into the work.
The cutter never leaves Z0.

Toolpath rules (machining-dfm "Cutter plan"): the cutter turns M3 on the
operator's side, so its edge runs +X at the work and the feed is +X,
conventional, thrusting the blank toward the head. Each pass enters by Y
behind the face toward the head and feeds along X until the cutter's centre
is .05 past the face away from it. The entry is the disc's radial in-feed
into the blank's corner, the way an involute cutter is fed (its periphery
cuts; nothing plunges axially): on the bar's end .010 behind the finished
back face (inside the stock faced off later), its rim then clear of the
neck, the bar's step and the jaws; on the arbors .05 behind the first face,
where the jaws (round) or the keyed arbor's grip under T030's shallow root
leave no more room. A rough pass, then the finish.

The keyed gears' finish entry (#4732): the rough pass has just run the same
cutter, in the same plane, along the same X through the whole face, the head
locked, so at any Y short of the rough's the finish cutter stands inside the
slot it has cut, whatever the blank's outside or the G55 depth correction
(both passes of a run share them). Its entry therefore runs at the cutting
feed as far as ``FINISH_FAST_TO_IN`` and at the entry feed from there. The
floor is ``ROUGH_CLEAR_IN`` or more away there; a tooth's sides stand off the
slot's by less (test_dt_cone_gear_process.py sweeps it on every keyed gear),
so the move is a feed, not a rapid: a side that rubs meets the feed that cut
it.
"""

from __future__ import annotations

import math
from typing import Any

STEM = "dt_cone_gear"
COMMENT = "MHA-DT-03 cone gears"
# A literal: _cam_programs.program_names reads it statically (task loading).
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("dt-cone-gear-01-bar-end", ("bar",)),
    ("dt-cone-gear-02-round-arbor", ("round",)),
    ("dt-cone-gear-03-keyed", ("keyed",)),
)
# The files run on the cutter already on its stub arbor and touched off on
# the work: the tool setter cannot measure a disc cutter.
LOAD_FIRST_TOOL: tuple[str, ...] = ()
# Rule T-grip (owner ruling 2026-12-12, cnc.toml cnc.vise-grip): a vise
# setup off the rule's parallel fails the post (cam_nc.grip_report).
ENFORCE_GRIP = True
# The plan's tools the mill runs.
CAM_TOOLS = ("cutter",)
# The head setups' zeros are off the vise (standing "A zero off the vise",
# owner 2026-12-19): every file runs in G55, its first line selects it.
WORK_OFFSETS = {"bar": "G55", "round": "G55", "keyed": "G55"}
IN = 25.4
# A plan number the recipe recomputes must agree to this (its rounding).
PLAN_TOL_IN = 0.0001
# The stock box FreeCAD's Job wants round the model: this far past it.
STOCK_MARGIN_MM = 5.0
# What the cutter's rim must clear.
CLEAR_MIN_IN = 0.01
# The 48DP cutters' radius (Ø1-3/4).
CUTTER_R_IN = 0.875
# The rough pass stands this far short of the plunge.
ROUGH_SHORT_IN = 0.02
# The Y entry's feed (in/min).
ENTRY_FEED_IN_MIN = 0.5
# The keyed finish entry runs at the cutting feed to this Y.
FINISH_FAST_TO_IN = 0.01
# What it must keep off the rough pass's floor there: the axis's
# repeatability, ±.0008 (cnc.toml cnc.pm-30mv repeatability_mm), in opposite
# senses on the two passes, .0016; the arbor's runout, .0005; the outside's
# band, .002; and two allowances, not measurements: the rough cut's spring,
# .001, and loose brass chips in the slot, .005 (a tooth's chip is .001 thick
# at most).
ROUGH_CLEAR_IN = 0.0101
# Each group: the plan's plunge (its gears' deepest), X start and least
# tooth-tip radius keys.
GROUPS = {
    "bar": {"plunge": "plunge_bar_in", "x_start": "x_start_bar_in", "tip_r": "tip_r_bar_in"},
    "round": {"plunge": "plunge_round_in", "x_start": "x_start_round_in", "tip_r": "tip_r_round_in"},
    "keyed": {"plunge": "plunge_keyed_in", "x_start": "x_start_round_in", "tip_r": "tip_r_keyed_in"},
}


def _r(value: float) -> float:
    return round(value, 4)


def _mm(inches: float) -> float:
    """A plan inch number on the posted file's four-place inch grid, in mm."""
    return round(inches, 4) * IN


def _mid(band: list[float]) -> float:
    return (float(band[0]) + float(band[1])) / 2 / IN


def reach(tip_r_in: float, surface_r_in: float) -> float:
    """Half the chord the cutter's rim cuts at ``surface_r_in`` from the
    gear's axis when its tip stands ``tip_r_in`` from it: how far along X from
    the cutter's centre its rim meets a surface of that radius."""
    inset = surface_r_in - tip_r_in
    return math.sqrt(max(CUTTER_R_IN**2 - (CUTTER_R_IN - inset) ** 2, 0.0))


def rim_r(tip_r_in: float, behind_in: float) -> float:
    """How far from the gear's axis the cutter's rim stands ``behind_in``
    along X from its centre, its tip ``tip_r_in`` from the axis."""
    return tip_r_in + CUTTER_R_IN - math.sqrt(CUTTER_R_IN**2 - behind_in**2)


def _space(
    x_start: float, x_end: float, plunges: list[float], y_near: float, y_clear: float, finish_fast_to: float | None
) -> list[str]:
    """One tooth space (mm): for each plunge a rapid to ``y_near``, in by Y at
    the entry feed with the cutter's centre at ``x_start``, along X at the
    feed to ``x_end``, back out to ``y_clear`` in a rapid. The last plunge
    enters at the cutting feed as far as ``finish_fast_to``, if given."""
    lines = [f"G0 Y{y_clear:.4f}", f"G0 X{x_start:.4f} Z0.0000"]
    for i, y in enumerate(plunges):
        fast = finish_fast_to is not None and i == len(plunges) - 1
        lines += [
            f"G0 Y{y_near:.4f}",
            *([f"G1 Y{finish_fast_to:.4f} F{{feed}}"] if fast else []),
            f"G1 Y{y:.4f} F{{plunge}}",
            f"G1 X{x_end:.4f} F{{feed}}",
            f"G0 Y{y_clear:.4f}",
            f"G0 X{x_start:.4f}",
        ]
    return lines[:-1]


def _check_group(name: str, p: dict[str, Any], width_in: float) -> None:
    """The plan's numbers for one group against the work-holding's
    clearances. The gears' own plunges and tips are checked against
    ``dt_cone_gear_spec`` by ``test_dt_cone_gear_process.py``."""
    g = GROUPS[name]
    plunge = float(p[g["plunge"]])
    tip_r = float(p[g["tip_r"]])
    x_start = float(p[g["x_start"]])
    # At full plunge the rim meets the blank's outside this far along X from
    # the cutter's centre, on every gear of the group (it depends only on the
    # plunge).
    rim_at_face = x_start + math.sqrt(CUTTER_R_IN**2 - (CUTTER_R_IN - plunge) ** 2)
    if not (x_start < -width_in < rim_at_face):
        raise ValueError(f"{name}: the entry must stand behind the face, its rim in the blank's corner")
    if name == "keyed" and plunge - ROUGH_SHORT_IN - FINISH_FAST_TO_IN < ROUGH_CLEAR_IN:
        raise ValueError("keyed: the finish's fast entry ends too near the rough pass's floor")
    if name == "bar":
        # The neck from the gear's turned end, the bar's Ø.625 step at the
        # neck's end, the BS-0's jaw faces. The cutter's lowest point stands
        # over the gear's stock only (the entry is in front of the neck).
        if not x_start > -float(p["bar_turn_in"]):
            raise ValueError("bar: the entry stands over the neck")
        neck_max_r = float(p["neck_max_in"]) / 2
        if rim_r(tip_r, x_start + float(p["bar_turn_in"])) < neck_max_r + CLEAR_MIN_IN:
            raise ValueError("bar: the cutter's rim does not clear the neck")
        if x_start - reach(tip_r, 0.3125) < -float(p["neck_end_in"]) + CLEAR_MIN_IN:
            raise ValueError("bar: at the entry the cutter's rim reaches the bar's step")
        if x_start - CUTTER_R_IN < -float(p["bs0_out_in"]) + CLEAR_MIN_IN:
            raise ValueError("bar: at the entry the cutter's rim reaches the BS-0's jaws")
    elif name == "round":
        # The round arbor's jaws (.98 or more behind its shoulder, the first
        # face); its Ø.40 neck, TL-08's Ø.38 and the #8-32 nut's .397 corners.
        if x_start - CUTTER_R_IN < -(float(p["round_standoff_in"]) + width_in) + CLEAR_MIN_IN:
            raise ValueError("round: at the entry the cutter's rim reaches the jaws")
        if not tip_r > 0.40 / 2 + CLEAR_MIN_IN:
            raise ValueError("round: T024's root does not clear the neck, the collar or the nut")
    else:
        # The keyed arbor's Ø.61 grip .34 behind its shoulder, over T030's
        # shallow root; its jaws; T030's Ø.50 collar and the 1/4-28 nut's
        # .505 corners under T030's root.
        if x_start - reach(tip_r, 0.305) < -width_in - 0.34 + CLEAR_MIN_IN:
            raise ValueError("keyed: at the entry the cutter's rim reaches the arbor's grip")
        if x_start - CUTTER_R_IN < -(float(p["standoff_min_in"]) + width_in) + CLEAR_MIN_IN:
            raise ValueError("keyed: at the entry the cutter's rim reaches the jaws")
        if not tip_r > 0.505 / 2 + CLEAR_MIN_IN:
            raise ValueError("keyed: T030's root does not clear its collar or the nut")


def context(features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str) -> dict[str, Any]:
    p = plan["parameters"]
    f = features["features"]
    width_in = _mid(f["front_face"]["width"])
    if abs(width_in - float(p["width_aim_in"])) > PLAN_TOL_IN:
        raise ValueError(f"plan width_aim_in {p['width_aim_in']}: the drawing gives {width_in:.4f}")
    for name in GROUPS:
        _check_group(name, p, width_in)
    if not p["x_end_in"] > 0.0:
        raise ValueError("the cutter's centre must end past the face away from the head")
    if abs(p["y_touch_set_in"] - (p["first_run_shallow_in"] - p["leaf_in"])) > PLAN_TOL_IN:
        raise ValueError("y_touch_set_in is not the first run's allowance less the feeler blade")

    c675 = shop["settings"]["gear-cutter-48dp-c675"]
    rpm_c675 = float(c675["rpm"])
    feed_c675 = float(c675["feed"].split()[0])
    if rpm_c675 != float(p["cutter_rpm_c675"]) or abs(feed_c675 * IN - float(p["cutter_feed_c675_mm_min"])) > 1e-6:
        raise ValueError("plan cutter_rpm_c675 / cutter_feed_c675_mm_min are not the shop setting's")
    rpm_c360 = float(p["cutter_rpm_c360"])
    feed_c360 = float(p["cutter_feed_c360_mm_min"]) / IN
    # .001 in a tooth of 12 or more (the feed table's floor).
    for rpm, feed in ((rpm_c675, feed_c675), (rpm_c360, feed_c360)):
        if feed / (rpm * 12) < 0.001 - 1e-6:
            raise ValueError(f"{feed:g} in/min at {rpm:g} rpm is under .001 in a tooth")

    cutter_tool = next(t for t in plan["tools"] if t["id"] == "cutter")
    front_mm = float(f["front_face"]["plane"]["value"])
    back_mm = float(f["back_face"]["plane"]["value"])
    # Machine +X is the model's +Z (the first face toward the head, the
    # parted face away), +Y the model's -Y, +Z the model's +X; X0 the face
    # away from the head.
    frame = {"origin": [0.0, 0.0, front_mm], "axes": [[0.0, 0.0, 1.0], [0.0, -1.0, 0.0], [1.0, 0.0, 0.0]]}
    r = float(f["tips"]["dia"][1]) / 2 + STOCK_MARGIN_MM
    stock = ((back_mm - front_mm - STOCK_MARGIN_MM, STOCK_MARGIN_MM), (-r, r), (-r, r))
    y_touch = _mm(p["first_run_shallow_in"])
    y_near = _mm(-0.03)
    y_clear = _mm(p["y_index_in"])
    x_end = _mm(p["x_end_in"])
    programs = []
    expect: list[list[Any]] = []
    for (name, (key,)), rpm, feed_in in zip(
        PROGRAMS,
        (rpm_c675, rpm_c675, rpm_c360),
        (feed_c675, feed_c675, feed_c360),
        strict=True,
    ):
        g = GROUPS[key]
        plunge = float(p[g["plunge"]])
        plunges = [_mm(plunge - ROUGH_SHORT_IN), _mm(plunge)]
        x_start = _mm(p[g["x_start"]])
        lines = _space(
            x_start, x_end, plunges, y_near, y_clear, _mm(FINISH_FAST_TO_IN) if key == "keyed" else None
        )
        programs.append(
            {
                "key": key,
                "tool": {
                    "name": cutter_tool["name"],
                    "number": len(programs) + 1,
                    "dia": 2 * CUTTER_R_IN * IN,
                    "rpm": rpm,
                    "feed": feed_in * IN,
                    "plunge": ENTRY_FEED_IN_MIN * IN,
                },
                "lines": [WORK_OFFSETS[key], *lines],
            }
        )
        expect += [
            [name, "tool_changes", {"z_top": 0.0, "tools": [], "loads_first": False}],
            [name, "spindle", {"rpm": [[rpm]]}],
            [name, "pauses", {"z_top": 0.0, "count": 0}],
            # The cutter stays in its touched-off plane, the work on both sides.
            [name, "depth", {"z_min": 0.0}],
            [name, "air_feed", {"z_top": _r(float(p["space_width_mm"]) / 2)}],
            # Two passes along +X, the work toward +Y on the cutter's left under
            # M3: conventional; the finish pass takes the rough's allowance.
            [
                name,
                "side_passes",
                {
                    "axis": "Y",
                    "final": _r(plunges[-1]),
                    "raw": _r(y_touch),
                    "max_step": _r(plunges[0] - y_touch),
                    "finish": _r(plunges[1] - plunges[0]),
                    "direction": 1.0,
                    "span": _r((x_end - x_start) / 2),
                    "below_z": 1.0,
                    "cut": "conventional",
                },
            ],
        ]
    import _cam_fixtures

    _r_cut = p["cutter_dia_mm"] / 2
    _t_cut = _cam_fixtures.tool_stack(_r_cut, p["stub_arbor_out_mm"], holder=_cam_fixtures.HolderKind.ARBOR)
    _w = p["width_aim_in"] * IN
    for _prog, _key, _jaw_x in (
        ("dt-cone-gear-01-bar-end", "bar", -p["bs0_out_in"] * IN),
        ("dt-cone-gear-02-round-arbor", "round", -(p["round_standoff_in"] * IN + _w)),
        ("dt-cone-gear-03-keyed", "keyed", -(p["standoff_min_in"] * IN + _w)),
    ):
        # Smallest gear in each group sets the closest BS-0 jaw Y to the cutter
        # (outer tip radius = root tip_r + plunge).
        _grp = GROUPS[_key]
        _od_r_min = (float(p[_grp["tip_r"]]) + float(p[_grp["plunge"]])) * IN
        expect.append([
            _prog,
            "fixtures",
            {
                "tools": [_t_cut],
                "solids": _cam_fixtures.dividing_head_solids(
                    p["head_centre_height_mm"], _jaw_x, _r_cut + _od_r_min
                ),
            },
        ])
    return {
        "stem": STEM,
        "step": step_path,
        "comment": COMMENT,
        "frame": frame,
        "stock": stock,
        "programs": programs,
        "expect": expect,
    }


def expectations(ctx: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    """(program, ``_gcode.check_<name>``, kwargs) for the posted files."""
    return [(program, check, kwargs) for program, check, kwargs in ctx["expect"]]


def build(ctx: dict[str, Any], rt: Any) -> dict[str, Any]:
    """Runs inside freecadcmd with ``rt`` = ``_freecad_cam_runtime``. One Job
    a program (a posted program is one Job's operations); returns
    {"ops": {operation key: operation}}."""
    doc = rt.document()
    model = rt.import_step(doc, "Gear", ctx["step"], ctx["frame"]["origin"], ctx["frame"]["axes"])
    ops = {}
    for prog in ctx["programs"]:
        target = rt.job(doc, f"cone gear teeth, {prog['key']}", [model], ctx["stock"])
        tool = prog["tool"]
        tc = rt.tool_controller(
            doc, tool["name"], tool["number"], "endmill", tool["dia"], tool["rpm"], tool["feed"], tool["plunge"]
        )
        ops[prog["key"]] = rt.custom(target, tc, f"tooth space, {prog['key']}", prog["lines"])
    rt.generate(doc)
    return {"ops": ops}


# The teeth are form-cut one space at a time on a dividing head; the
# as-machined report models a 3-axis job on a box.
AS_MACHINED_NOT_COVERED = (
    "the teeth are form-cut one space at a time on a dividing head;"
    " the as-machined report has no indexed, turned blank to start from"
)
