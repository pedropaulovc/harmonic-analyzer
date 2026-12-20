"""FreeCAD CAM recipe for MHA-DT-12, the cylinder gear: one tooth space
through a gang of ten, and the notch.

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. The gear's tooth
count and plunge band come from the feature export (the tips' requirement),
the notch's depth band from the notch's; the stations, the gang's length,
the rough plunge, the clear positions and the first run's allowance from
``plan.toml`` ``[parameters]``; the cutter's and the saw's speeds and feeds
from the shop (``shop/dt.toml``: the gang's own cutter setting and the notch
saw's). The paths are written
here (``rt.custom``): straight lines.

Route (``plan.toml``, owner ruling 2026-12-02, Q24 b): ten turned blanks on
the gang arbor MHA-DT-12-TL-04, its grip in the BS-0 dividing head's 3-jaw
at the table's left end and its tail centre on the BS-0 tailstock's centre;
the 48DP #2 involute cutter on the 7/8 stub arbor, horizontal on the
operator's side. dt-cylinder-gear-01-teeth cuts one tooth space through the
ten rims and ends; the operator indexes the head one space and runs it
again. dt-cylinder-gear-02-notch saws the notch through the last space with
the .014 screw-slotting saw on the stepped saw arbor.

Work frame (G55), each axis set by the traveler's touch-offs: X0 blank 1's
back face (on the arbor's shoulder), +X toward the tail; Z0 the gang's axis,
the tool's central plane there; Y0 the tool's tip on the tips' circle (the
cutter's less the first run's allowance), +Y into the gang. The tools never
leave Z0.

Toolpath rules (gears.toml conventions): under ``M3`` the teeth run +X at the
gang, so each pass is fed +X (conventional), thrusting the gang toward the
collar and nut. The cutter enters by Y in the air behind blank 1's back face
(its edge at full depth short of the rim) and feeds along X until its centre
is past blank 10's rim: the space is full depth across every rim. The saw
cannot: the arbor's standoff from the jaws (1.48) is set by its reach, so it
enters by Y with its centre just behind blank 1's back face, through the
space already cut, at half its feed. That entry is a peripheral (radial)
feed of the slotting saw's teeth, not an end plunge.
"""

from __future__ import annotations

from typing import Any

STEM = "dt_cylinder_gear"
COMMENT = "MHA-DT-12 cylinder gear"
# A literal: _cam_programs.program_names reads it statically (task loading).
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("dt-cylinder-gear-01-teeth", ("space",)),
    ("dt-cylinder-gear-02-notch", ("notch",)),
)
# Each file runs on its tool already mounted and touched off on the gang:
# the tool setter cannot measure a horizontal disc.
LOAD_FIRST_TOOL: tuple[str, ...] = ()
# Setup 5's zeros are off the vise (standing "A zero off the vise", owner
# 2026-12-19): both files run in G55, their first line selects it.
WORK_OFFSETS = {"space": "G55", "notch": "G55"}
# Rule T-grip (owner ruling 2026-12-12, cnc.toml cnc.vise-grip): a vise
# setup off the rule's parallel fails the post (cam_nc.grip_report).
ENFORCE_GRIP = True
# The plan's tools the mill runs.
CAM_TOOLS = ("cutter", "notch-saw")
IN = 25.4
# A plan number the recipe recomputes must agree to this (its rounding).
PLAN_TOL_IN = 0.0001
# The stock box FreeCAD's Job wants round the model: this far past it.
STOCK_MARGIN_MM = 5.0


def _r(value: float) -> float:
    return round(value, 4)


def _mm(inches: float) -> float:
    """A plan inch number on the posted file's four-place inch grid, in mm."""
    return round(inches, 4) * IN


def _pass(x_start: float, x_end: float, plunges: list[float], y_near: float, y_clear: float) -> list[str]:
    """One space (mm): from the clear position, for each plunge a rapid to
    ``y_near`` (short of the gang), in by Y at the entry feed with the tool's
    centre at ``x_start``, along X at the cutting feed to ``x_end``, back out
    to ``y_clear`` in a rapid."""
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


def _check_reach(p: dict[str, Any], dia_in: float, x_start_in: float, depth_in: float, tips_r_in: float, *, enters_in_air: bool) -> None:
    """The disc's reach at its pass ends, at full depth: toward the jaws it
    stays ``jaw_air_in`` inside the standoff; entering in the air, its edge
    stands ``entry_air_in`` short of blank 1's back face; at the end its
    centre is past blank 10's rim, and where it passes the arbor's tail end
    (the tailstock's centre) it stands ``tailstock_air_in`` clear of the
    tailstock's assumed half-width."""
    radius = dia_in / 2
    if not x_start_in < 0.0:
        raise ValueError("the tool's centre must enter behind blank 1's back face")
    reach_jaws = radius - x_start_in
    if reach_jaws + p["jaw_air_in"] > p["standoff_min_in"] + 1e-9:
        raise ValueError(f"the {dia_in:g} in disc reaches {reach_jaws:.3f} toward the jaws: under {p['jaw_air_in']:g} air to the {p['standoff_min_in']:g} standoff")
    if enters_in_air:
        half_chord = (radius**2 - (radius - depth_in) ** 2) ** 0.5
        if half_chord + p["entry_air_in"] > -x_start_in + 1e-9:
            raise ValueError(f"the {dia_in:g} in disc at {depth_in:g} deep spans {half_chord:.4f} about its centre: under {p['entry_air_in']:g} air to blank 1's back face at the entry")
    x_end = p["x_end_in"]
    if not x_end > p["rim_end_in"]:
        raise ValueError("the tool's centre must end past blank 10's rim")
    centre_y = tips_r_in - depth_in + radius
    # The disc's nearest point to the axis over the tail end: its edge at the
    # arbor's end, or its lowest point once the centre is past that end.
    past = max(0.0, p["arbor_end_in"] - x_end)
    if past < radius:
        nearest = centre_y - (radius**2 - past**2) ** 0.5
        if nearest < p["tailstock_half_in"] + p["tailstock_air_in"]:
            raise ValueError(f"the {dia_in:g} in disc passes {nearest:.3f} from the axis at the tail end: inside the tailstock")


def context(features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str) -> dict[str, Any]:
    p = plan["parameters"]
    tips = features["features"]["tips"]
    notch = features["features"]["notch"]
    width = features["features"]["web_face"]["width_nominal"] / IN
    thickness = features["features"]["cam_face"]["thickness_nominal"] / IN
    teeth = int(tips["teeth"])
    plunge_lo, plunge_hi = (v / IN for v in tips["plunge"])
    notch_lo, notch_hi = (v / IN for v in notch["depth"])
    tips_r = tips["nominal_dia"] / IN / 2

    # The plan's numbers against the drawing's.
    if not plunge_lo < p["plunge_in"] < plunge_hi:
        raise ValueError(f"plan plunge_in {p['plunge_in']} lies off the drawing's {plunge_lo:.4f}-{plunge_hi:.4f}")
    if abs(p["plunge_in"] - (plunge_lo + plunge_hi) / 2) > PLAN_TOL_IN:
        raise ValueError("plan plunge_in is not the middle of the drawing's band")
    if not notch_lo < p["notch_in"] < notch_hi:
        raise ValueError(f"plan notch_in {p['notch_in']} lies off the drawing's {notch_lo:.3f}-{notch_hi:.3f}")
    rim_end = (p["gang"] - 1) * thickness + width
    if abs(p["rim_end_in"] - rim_end) > PLAN_TOL_IN:
        raise ValueError(f"plan rim_end_in {p['rim_end_in']}: blank 10's rim ends at {rim_end:.4f}")
    if abs(p["rough_plunge_in"] - (p["plunge_in"] - 0.020)) > PLAN_TOL_IN:
        raise ValueError("the rough pass stands .020 short of the plunge")
    if not p["first_run_shallow_in"] < p["rough_plunge_in"] < p["plunge_in"]:
        raise ValueError("the rough plunge must lie between the touch and the finish plunge")
    if not p["y_index_in"] < p["y_clear_in"] < 0.0:
        raise ValueError("y_clear_in must stand short of the gang, y_index_in farther out")
    _check_reach(p, p["cutter_dia_in"], p["x_start_in"], p["plunge_in"], tips_r, enters_in_air=True)
    _check_reach(p, p["saw_dia_in"], p["saw_x_start_in"], p["notch_in"], tips_r, enters_in_air=False)

    cutter_tool = next(t for t in plan["tools"] if t["id"] == "cutter")
    saw_tool = next(t for t in plan["tools"] if t["id"] == "notch-saw")
    cutter_setting = shop["settings"]["gear-cutter-48dp-c360-gang"]
    saw_setting = shop["settings"]["cylinder-notch-saw-c360"]
    rpm = float(cutter_setting["rpm"])
    saw_rpm = float(saw_setting["rpm"])
    if rpm != float(p["cutter_rpm"]):
        raise ValueError(f"plan cutter_rpm {p['cutter_rpm']} is not the shop setting's {rpm:g}")
    if saw_rpm != float(p["saw_rpm"]):
        raise ValueError(f"plan saw_rpm {p['saw_rpm']} is not the shop setting's {saw_rpm:g}")
    for setting, key in ((cutter_setting, "cutter_feed_in_min"), (saw_setting, "saw_feed_in_min")):
        if float(setting["feed"].split()[0]) != float(p[key]):
            raise ValueError(f"plan {key} {p[key]} is not the shop setting's {setting['feed']}")

    x_start, x_end = _mm(p["x_start_in"]), _mm(p["x_end_in"])
    y_index = _mm(p["y_index_in"])
    y_clear = _mm(p["y_clear_in"])
    plunges = [_mm(p["rough_plunge_in"]), _mm(p["plunge_in"])]
    space_lines = _pass(x_start, x_end, plunges, y_clear, y_index)
    saw_start = _mm(p["saw_x_start_in"])
    notch_lines = _pass(saw_start, x_end, [_mm(p["notch_in"])], y_clear, y_index)

    # Model to work: X along the gear's axis from the back face, Y the gear's
    # -y (the notch's side toward the operator), Z the gear's x.
    frame = {"origin": [0.0, 0.0, 0.0], "axes": [[0.0, 0.0, 1.0], [0.0, -1.0, 0.0], [1.0, 0.0, 0.0]]}
    r = tips["nominal_dia"] / 2 + STOCK_MARGIN_MM
    stock = ((-STOCK_MARGIN_MM, thickness * IN + STOCK_MARGIN_MM), (-r, r), (-r, r))
    space_name, notch_name = (name for name, _keys in PROGRAMS)
    expect: list[list[Any]] = [
        [space_name, "tool_changes", {"z_top": 0.0, "tools": [], "loads_first": False}],
        [space_name, "spindle", {"rpm": [[rpm]]}],
        [space_name, "pauses", {"z_top": 0.0, "count": 0}],
        # The cutter stays in its touched-off plane: no move leaves Z0.
        [space_name, "depth", {"z_min": 0.0}],
        [space_name, "air_feed", {"z_top": _r(float(p["space_width_mm"]) / 2)}],
        # Two passes along +X, the gang toward +Y on the cutter's left under
        # M3: conventional; the finish pass takes the rough's allowance.
        [
            space_name,
            "side_passes",
            {
                "axis": "Y",
                "final": _r(plunges[-1]),
                "raw": _r(_mm(p["first_run_shallow_in"])),
                "max_step": _r(plunges[0] - _mm(p["first_run_shallow_in"])),
                "finish": _r(plunges[1] - plunges[0]),
                "direction": 1.0,
                "span": _r((x_end - x_start) / 2),
                "below_z": 1.0,
                "cut": "conventional",
            },
        ],
        [notch_name, "tool_changes", {"z_top": 0.0, "tools": [], "loads_first": False}],
        [notch_name, "spindle", {"rpm": [[saw_rpm]]}],
        [notch_name, "pauses", {"z_top": 0.0, "count": 0}],
        [notch_name, "depth", {"z_min": 0.0}],
        [notch_name, "air_feed", {"z_top": _r(float(p["saw_width_mm"]) / 2)}],
        # One pass +X to the notch's depth from the tips' circle.
        [
            notch_name,
            "side_passes",
            {
                "axis": "Y",
                "final": _r(_mm(p["notch_in"])),
                "raw": 0.0,
                "max_step": _r(_mm(p["notch_in"])),
                "direction": 1.0,
                "span": _r((x_end - saw_start) / 2),
                "below_z": 1.0,
                "cut": "conventional",
            },
        ],
    ]
    import _cam_fixtures

    _r1 = p["cutter_dia_mm"] / 2
    _r2 = float(p["saw_dia_in"]) * IN / 2
    _od = features["features"]["tips"]["dia"][1] if "tips" in features["features"] else 60.0
    _jaw_x = -p["standoff_min_in"] * IN
    _tail_x = p["arbor_end_in"] * IN
    expect += [
        [
            "dt-cylinder-gear-01-teeth",
            "fixtures",
            {
                "tools": [_cam_fixtures.tool_stack(_r1, p["arbor_nose_to_cutter_mm"], holder=_cam_fixtures.HolderKind.ARBOR)],
                "solids": _cam_fixtures.dividing_head_solids(
                    p["head_centre_height_mm"], _jaw_x, _r1 + _od / 2, tailstock_x=_tail_x
                ),
            },
        ],
        [
            "dt-cylinder-gear-02-notch",
            "fixtures",
            {
                "tools": [_cam_fixtures.tool_stack(_r2, p["saw_arbor_nose_mm"], holder=_cam_fixtures.HolderKind.ARBOR)],
                "solids": _cam_fixtures.dividing_head_solids(
                    p["head_centre_height_mm"], _jaw_x, _r2 + _od / 2, tailstock_x=_tail_x
                ),
            },
        ],
    ]
    return {
        "stem": STEM,
        "step": step_path,
        "comment": COMMENT,
        "frame": frame,
        "stock": stock,
        "teeth": teeth,
        "tools": {
            space_name: {
                "name": cutter_tool["name"], "number": 1, "dia": float(p["cutter_dia_in"]) * IN, "rpm": rpm,
                "feed": float(p["cutter_feed_in_min"]) * IN, "plunge": float(p["plunge_feed_in_min"]) * IN,
            },
            notch_name: {
                "name": saw_tool["name"], "number": 2, "dia": float(p["saw_dia_in"]) * IN, "rpm": saw_rpm,
                "feed": float(p["saw_feed_in_min"]) * IN, "plunge": float(p["saw_plunge_feed_in_min"]) * IN,
            },
        },
        "lines": {
            space_name: [WORK_OFFSETS["space"], *space_lines],
            notch_name: [WORK_OFFSETS["notch"], *notch_lines],
        },
        "expect": expect,
    }


def expectations(ctx: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    """(program, ``_gcode.check_<name>``, kwargs) for the posted files."""
    return [(program, check, kwargs) for program, check, kwargs in ctx["expect"]]


def build(ctx: dict[str, Any], rt: Any) -> dict[str, Any]:
    """Runs inside freecadcmd with ``rt`` = ``_freecad_cam_runtime``. One Job a
    program; returns {"ops": {operation key: operation}}."""
    doc = rt.document()
    ops = {}
    for (name, (key,)), label in zip(PROGRAMS, ("tooth space", "notch"), strict=True):
        model = rt.import_step(doc, f"Gear {key}", ctx["step"], ctx["frame"]["origin"], ctx["frame"]["axes"])
        target = rt.job(doc, f"cylinder gear {label}", [model], ctx["stock"])
        tool = ctx["tools"][name]
        tc = rt.tool_controller(
            doc, tool["name"], tool["number"], "endmill", tool["dia"], tool["rpm"], tool["feed"], tool["plunge"]
        )
        ops[key] = rt.custom(target, tc, label, ctx["lines"][name])
    rt.generate(doc)
    return {"ops": ops}


# The teeth and the notch are cut on a dividing head into a turned gang;
# the as-machined report models a 3-axis job on a box.
AS_MACHINED_NOT_COVERED = (
    "the teeth and the notch are form-cut one space at a time on a dividing"
    " head through a gang of ten; the as-machined report has no indexed,"
    " turned blank to start from"
)
