"""FreeCAD CAM recipe for MHA-PD-08, the transgear knob shaft: one tooth space.

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. The tooth count, the
plunge and the teeth's length come from the feature export (the tips'
requirement); the cut's X stations, the rough plunge and the clear position
from ``plan.toml`` ``[parameters]``; the cutter's speed from the shop
(``settings.gear-cutter-48dp-1018``). The path is written here
(``rt.custom``): straight lines.

Route (``plan.toml``): the turned piece's rear .375 in the BS-0 dividing
head's 3-jaw, the head level at the table's left end, its fixed tailstock's
centre in the front stub; the 48DP #7 involute cutter on the 7/8 stub arbor
in the spindle, on the operator's side. pd-transgear-knob-shaft-01-teeth
cuts one tooth space and ends; the operator indexes the head one space and
runs it again, 15 times. The teeth are made to fit (owner rulings Q51 C2
and the final bands): Setup 4 runs it to the first pass, just short of the
drawing's fitting window; Setup 9 runs it again on the finished shaft, the
journal in the head's 3-jaw, with Y0 moved in .0001 then .0002 a time until
the pair meshes with no tight spot, never past the drawing's depth MAX.

Work frame (G55), set by the traveler's touch-offs: X0 the teeth's front
face F, +X toward the tailstock; Z0 the cutter's central plane at the
piece's axis; Y0 the cutter's tooth tip on the tips' nominal diameter, +Y
into the piece. The cutter never leaves Z0.

Toolpath rules (shop/gears.toml conventions): the cutter turns M3 on the
operator's side, so the feed is +X, conventional. Each pass enters by Y with
the cutter's centre over the Ø.255 run-out just behind R (the run-out, the
stud, its knurl's plain .247 band, the neck and the stub all stand inside
the root, so the cutter runs out over them; the knurl comes later), then feeds along X
until its centre is past F: the space is full depth along the whole tooth
length. The entry is radial, on the cutter's own teeth. A rough pass, then
the finish pass at the first pass's depth.
"""

from __future__ import annotations

from typing import Any

STEM = "pd_transgear_knob_shaft"
COMMENT = "MHA-PD-08 transgear knob shaft"
# A literal: _cam_programs.program_names reads it statically (task loading).
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("pd-transgear-knob-shaft-01-teeth", ("space",)),
)
# The file runs on the gear cutter already on its arbor and touched off on
# the piece: the tool setter cannot measure it.
LOAD_FIRST_TOOL: tuple[str, ...] = ()
# Setups 4 and 9 have their zeros off the vise (standing "A zero off the
# vise", owner 2026-12-19): the file runs in G55, its first line selects it.
WORK_OFFSETS = {"space": "G55"}
# Rule T-grip (cad/config/shop-equipment cnc.toml cnc.vise-grip):
# cam:pd_transgear_knob_shaft fails on a vise setup off the parallels the rule
# picks.
ENFORCE_GRIP = True
# The plan's tools the mill runs.
CAM_TOOLS = ("cutter",)
IN = 25.4
# A plan number the recipe recomputes must agree to this (its rounding).
PLAN_TOL_IN = 0.0001
# The least radial clearance between the root at the drawing's depth MAX and
# anything the cutter runs out over (the run-out, the stud and its knurl's
# plain band, the neck, the stub).
ROOT_CLEAR_IN = 0.002
# The stock box FreeCAD's Job wants round the model: this far past it.
STOCK_MARGIN_MM = 5.0


def _r(value: float) -> float:
    return round(value, 4)


def _mm(inches: float) -> float:
    """A plan inch number on the posted file's four-place inch grid, in mm."""
    return round(inches, 4) * IN


def _space(x_start: float, x_end: float, plunges: list[float], y_near: float, y_clear: float) -> list[str]:
    """One tooth space (mm): from the clear position, for each plunge a rapid
    to ``y_near`` (short of the piece), in by Y at the entry feed with the
    cutter's centre at ``x_start``, along X at the cutting feed to ``x_end``,
    back out to ``y_clear`` in a rapid."""
    lines = [f"G0 Y{y_clear:.4f}", f"G0 X{x_start:.4f} Z0.0000"]
    for y in plunges:
        lines += [
            f"G0 Y{y_near:.4f}",
            f"G1 Y{y:.4f} F{{plunge}}",
            f"G1 X{x_end:.4f} F{{feed}}",
            f"G0 Y{y_clear:.4f}",
            f"G0 X{x_start:.4f}",
        ]
    return lines[:-1]


def context(features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str) -> dict[str, Any]:
    p = plan["parameters"]
    f = features["features"]
    tips = f["tips"]
    teeth = int(tips["teeth"])
    plunge_ref_in = float(tips["plunge_ref_mm"]) / IN
    plunge_max_in = float(tips["plunge_max"]) / IN
    fit_min_in = float(tips["plunge_fit_min_mm"]) / IN
    teeth_len_in = float(tips["length_nominal"]) / IN
    nominal_in = float(tips["nominal_dia"]) / IN

    # The plan's printed numbers against the drawing's: the first pass just
    # short of the fitting window, the window inside the MAX.
    if abs(p["plunge_in"] - (fit_min_in - p["first_pass_short_in"])) > PLAN_TOL_IN:
        raise ValueError(f"plan parameter plunge_in = {p['plunge_in']}: the first pass stands {p['first_pass_short_in']} short of {fit_min_in:.4f}")
    if not fit_min_in < plunge_ref_in < plunge_max_in:
        raise ValueError("the drawing's fitting window does not hold the nominal depth")
    if abs(p["od_nominal_in"] - nominal_in) > PLAN_TOL_IN:
        raise ValueError("plan od_nominal_in is not the drawing's tip diameter")
    if abs((p["r_z_in"] - p["f_z_in"]) - teeth_len_in) > 0.001:
        raise ValueError(f"plan F to R {p['r_z_in'] - p['f_z_in']:.3f}: the teeth run {teeth_len_in:.3f}")
    # The pass is full depth along the teeth: the cutter's centre starts over
    # the run-out behind R and ends past F.
    if not (p["x_start_in"] < -teeth_len_in and p["x_end_in"] > 0.0):
        raise ValueError("the cutter's centre must start behind R and end past F")
    # Everything the cutter runs out over stands inside the root at the
    # drawing's depth MAX (the deepest Setup 9 may go). The knurl comes after
    # the last deepening (the drawing's process: the cutter runs out over the
    # .247 blank, never over the crests), so the stud's Ø stands for its band.
    root_r_in = nominal_in / 2 - plunge_max_in
    inside = {
        "run-out": p["runout_dia_in"],
        "stud": p["stud_max_in"],
        "neck": float(f["neck"]["dia"][1]) / IN,
        "stub": p["stub_dia_in"],
    }
    for name, dia in inside.items():
        if dia / 2 > root_r_in - ROOT_CLEAR_IN:
            raise ValueError(f"the {name} (Ø{dia:.4f}) stands proud of the root: the cutter would cut it")
    # At full plunge the cutter's rim reaches the .375 piece behind the
    # run-out ``dx`` behind its centre: no nearer F than the run-out's end.
    radius = p["cutter_dia_in"] / 2
    dx = (radius**2 - (radius - (p["blank_x_in"] / 2 - root_r_in)) ** 2) ** 0.5
    if p["x_start_in"] - dx < -(p["runout_z_in"] - p["f_z_in"]):
        raise ValueError(f"the cutter's rim reaches the stock behind the run-out at X{p['x_start_in'] - dx:.4f}")
    if not (0.0 < p["rough_plunge_in"] < p["plunge_in"]):
        raise ValueError("the rough plunge must lie between the touch and the finish plunge")
    if not p["y_index_in"] < p["y_clear_in"] < 0.0:
        raise ValueError("y_clear_in must stand short of the piece, y_index_in farther out")

    cutter_tool = next(t for t in plan["tools"] if t["id"] == "cutter")
    setting = shop["settings"]["gear-cutter-48dp-1018"]
    rpm = float(setting["rpm"])
    if rpm != float(p["cutter_rpm"]):
        raise ValueError(f"plan cutter_rpm {p['cutter_rpm']} is not the shop setting's {rpm:g}")
    feed = float(p["cutter_feed_in_min"]) * IN
    plunge_feed = float(p["plunge_feed_in_min"]) * IN
    dia = float(p["cutter_dia_in"]) * IN

    x_start, x_end = _mm(p["x_start_in"]), _mm(p["x_end_in"])
    y_clear = _mm(p["y_index_in"])
    plunges = [_mm(p["rough_plunge_in"]), _mm(p["plunge_in"])]
    lines = _space(x_start, x_end, plunges, _mm(p["y_clear_in"]), y_clear)

    # Model: axis +Z, z = 0 F, teeth toward +z (rearward). Machine: X0 F,
    # the piece toward -X (the head), +Y into the piece from the operator's
    # side, Z up.
    frame = {"origin": [0.0, 0.0, 0.0], "axes": [[0.0, 0.0, -1.0], [0.0, 1.0, 0.0], [1.0, 0.0, 0.0]]}
    r = float(tips["dia"][1]) / 2 + STOCK_MARGIN_MM
    front_mm = p["f_z_in"] * IN
    rear_mm = (p["faced_length_in"] - p["f_z_in"]) * IN
    stock = ((-rear_mm - STOCK_MARGIN_MM, front_mm + STOCK_MARGIN_MM), (-r, r), (-r, r))
    name = PROGRAMS[0][0]
    expect: list[list[Any]] = [
        [name, "tool_changes", {"z_top": 0.0, "tools": [], "loads_first": False}],
        [name, "spindle", {"rpm": [[rpm]]}],
        [name, "pauses", {"z_top": 0.0, "count": 0}],
        # The cutter stays in its touched-off plane, the piece on both sides
        # of it: no feed move runs above the stock.
        [name, "depth", {"z_min": 0.0}],
        [name, "air_feed", {"z_top": _r(float(p["space_width_mm"]) / 2)}],
        # Two passes along +X, the stock toward +Y on the cutter's left under
        # M3: conventional; the finish pass takes the rough's allowance.
        [
            name,
            "side_passes",
            {
                "axis": "Y",
                "final": _r(plunges[-1]),
                "raw": 0.0,
                "max_step": _r(plunges[0]),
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
    _od = p["od_nominal_in"] * IN
    expect.append([
        PROGRAMS[0][0],
        "fixtures",
        {
            "tools": [_cam_fixtures.tool_stack(_r_cut, p["arbor_nose_to_cutter_mm"], holder=_cam_fixtures.HolderKind.ARBOR)],
            "solids": _cam_fixtures.dividing_head_solids(
                p["head_centre_height_mm"], -p["s4_out_in"] * IN, _r_cut + _od / 2, tailstock_x=30.0
            ),
        },
    ])
    return {
        "stem": STEM,
        "step": step_path,
        "comment": COMMENT,
        "frame": frame,
        "stock": stock,
        "teeth": teeth,
        "tool": {"name": cutter_tool["name"], "number": 1, "dia": dia, "rpm": rpm, "feed": feed, "plunge": plunge_feed},
        "lines": [WORK_OFFSETS["space"], *lines],
        "expect": expect,
    }


def expectations(ctx: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    """(program, ``_gcode.check_<name>``, kwargs) for the posted file."""
    return [(program, check, kwargs) for program, check, kwargs in ctx["expect"]]


def build(ctx: dict[str, Any], rt: Any) -> dict[str, Any]:
    """Runs inside freecadcmd with ``rt`` = ``_freecad_cam_runtime``. One Job;
    returns {"ops": {operation key: operation}}."""
    doc = rt.document()
    model = rt.import_step(doc, "KnobShaft", ctx["step"], ctx["frame"]["origin"], ctx["frame"]["axes"])
    target = rt.job(doc, "knob shaft teeth", [model], ctx["stock"])
    tool = ctx["tool"]
    tc = rt.tool_controller(
        doc, tool["name"], tool["number"], "endmill", tool["dia"], tool["rpm"], tool["feed"], tool["plunge"]
    )
    ops = {"space": rt.custom(target, tc, "tooth space", ctx["lines"])}
    rt.generate(doc)
    return {"ops": ops}


# The teeth are cut with a form cutter on a dividing head into a turned
# piece; the as-machined report models a 3-axis job on a box.
AS_MACHINED_NOT_COVERED = (
    "the teeth are form-cut one space at a time on a dividing head;"
    " the as-machined report has no indexed, turned piece to start from"
)
