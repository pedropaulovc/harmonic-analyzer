"""FreeCAD CAM recipe for MHA-PD-09, the three removable chain sprockets.

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. The plate's
thickness, the bore's band and the pin holes' offset and size come from the
feature export; each bought wheel's hub, supplied bore and gap-pin centre,
the levels, the circles' steps, the through allowance and the feeds from
``plan.toml`` ``[parameters]``; the cutters' diameters, the speeds and the
vise from the shop (``shop/``). Every path is written here (``rt.custom``):
circles and plunges a recipe can state exactly. Typed here, because no
record carries them: the three tooth counts (the drawing's SPROCKET DATA;
``test_pd_transgear_removable_process.py`` holds them and the plan's
gap-pin centres to ``pd_transgear_removable_spec``), the #1 centre drill's
catalogue geometry, the twist drill's 118° point and the approach heights.

Route (plan text in ``plan.toml``): each wheel lies hub up on parallels in
the vise (two 1-1/2 in parallels side by side at each jaw, 1/4 in wide),
gripped by two gap pins standing in the tooth gaps facing the jaws.
``-NN-tNN-hub`` mills the hub off in levels down to the plate's upper face
with the 1/4 in end mill, in circles that stay inside the gap pins and
inside the teeth's root circle; after the work zero is taken again from the
pins, ``-NN-tNN-holes`` mills the bore round about that zero 1/64 under size
with the same end mill, drills it 13/32 (the drawing's callout; the drill
follows the milled hole), then spots and drills the two #40 pin holes.
``-07-bore-open`` runs only when the .406 pin refuses a bore: one milled
circle inside the band.

Work frame (G54): X0 Y0 the wheel's axis (the hub files: the hub's; the
holes files: midway between the gap pins), +Y toward the fixed jaw, the gap
pins on the Y axis; Z0 the plate's upper face. The drawn pattern (a tooth
on the model's +X, the pin holes on its Y axis) is turned about Z so that
the model's first tooth gap at or past +Y lies on the work's +Y: the holes
then stand to the teeth as drawn on every wheel.

Toolpath rules (owner rulings 2026-11-16): real G0 above the stock; the
hub's circles run anticlockwise (G3, the hub inside them) and the bore's
clockwise (G2, the plate outside them), both conventional. No straight
plunge meets metal: the end mill (centre-cutting, inventory record) enters
each hub level by one helical turn round the first circle, the cutter
wholly inside the teeth's root circle, from the level above (the first
from the air over the hub); it steps in to each next circle by a half turn
whose radius closes from one circle to the next, never radially; the bore
is entered by a helix on its finish circle from over the plate, the
cutter's centre over the supplied bore's air. The bore's arcs (inside a
hole) run at the setting's chip load at the cutter's edge: the centre's
feed is the setting's times path radius / (path radius + cutter radius).
"""

from __future__ import annotations

import math
import re
from typing import Any

STEM = "pd_transgear_removable"
COMMENT = "MHA-PD-09 removable chain sprocket"
# The drawing's SPROCKET DATA: configuration and number of teeth.
WHEELS: tuple[tuple[str, int], ...] = (("t12", 12), ("t18", 18), ("t24", 24))
# Programs in order (each wheel's hub file, then its holes file), each
# listing its operation keys, one section per group (a FreeCAD Job), joined
# at M6 tool changes. A literal: _cam_programs reads the names statically.
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("pd-transgear-removable-01-t12-hub", (("t12_hub",),)),
    ("pd-transgear-removable-02-t12-holes", (("t12_bore",), ("t12_bore_drill",), ("t12_spot",), ("t12_drill",))),
    ("pd-transgear-removable-03-t18-hub", (("t18_hub",),)),
    ("pd-transgear-removable-04-t18-holes", (("t18_bore",), ("t18_bore_drill",), ("t18_spot",), ("t18_drill",))),
    ("pd-transgear-removable-05-t24-hub", (("t24_hub",),)),
    ("pd-transgear-removable-06-t24-holes", (("t24_bore",), ("t24_bore_drill",), ("t24_spot",), ("t24_drill",))),
    ("pd-transgear-removable-07-bore-open", (("bore_open",),)),
)
# Every program loads its own first tool (M6, the tool setter).
LOAD_FIRST_TOOL = tuple(name for name, _ops in PROGRAMS)
# Rule T-grip (cad/config/shop-equipment cnc.toml cnc.vise-grip):
# cam:pd_transgear_removable fails on a vise setup off the parallels the rule
# picks.
ENFORCE_GRIP = True
# The plan's tools the mill runs, numbered by their places in the plan's tool
# list among these (the gap pins, the probe and the gauges are not).
CAM_TOOLS = ("endmill", "drill-13-32", "spot-1", "drill-40")
IN = 25.4
# ANSI #1 combined drill and countersink, 60° included, its pilot ground
# with a 118° point: the shop record names the set, not its geometry.
CENTRE_DRILL = {
    "body_mm": 1 / 8 * IN,
    "pilot_mm": 3 / 64 * IN,
    "pilot_length_mm": 3 / 64 * IN,
    "point_deg": 60.0,
    "pilot_point_deg": 118.0,
}
# Jobber drills' point (the shop records give the diameter only).
DRILL_POINT_DEG = 118.0
# Plunges and R planes start this far above the stock's top.
SAFE_MM = 1.0
# Moves between cuts run this far above the gap pins' ends.
CLEAR_MM = 5.0
# Keep-outs: each vise jaw's depth outward from the gap pins.
JAW_DEPTH_MM = IN
# A plan number the recipe recomputes must agree to this (its rounding).
PLAN_TOL_MM = 0.01
# The as-machined report compares one blank with one STEP; this recipe cuts
# three bought wheels, each with its own teeth, from one saved configuration.
AS_MACHINED_NOT_COVERED = (
    "three bought sprockets (T12, T18, T24) are reworked by one recipe and the "
    "exported STEP is the saved T24 alone; each blank is a toothed wheel with "
    "a hub, which the report's box and bar blanks cannot describe"
)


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
    """(rpm, mm/min) of the shop setting the operation holding ``cut`` names:
    a literal ``in/min`` feed (the cut's own rpm and feed must agree with
    it), or a chip load per tooth times the flutes and the speed."""
    op, _record_cut = _op_with_cut(plan, cut)
    record = shop["settings"][op["settings"]]
    rpm = float(record["rpm"])
    if "feed" not in record:
        return rpm, rpm * float(record["flutes"]) * float(record["chip_load_mm_per_tooth"])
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


def _agree(plan: dict[str, Any], key: str, value: float, scale: float = 1.0) -> None:
    """A plan parameter the recipe recomputes from the export and the shop."""
    stated = float(plan["parameters"][key]) * scale
    if not math.isclose(stated, value, abs_tol=PLAN_TOL_MM):
        raise ValueError(f"process.{key} {stated:g}, the recipe computes {value:.4f}")


def _spot_depth(dia: float) -> float:
    """Depth below the surface at which the #1 centre drill reaches ``dia``
    on its pilot's 118° point (a spot under the pilot's diameter)."""
    if not 0 < dia < CENTRE_DRILL["pilot_mm"]:
        raise ValueError(f"spot Ø{dia:.3f} is not under the pilot Ø{CENTRE_DRILL['pilot_mm']:.3f}")
    return dia / 2 / math.tan(math.radians(CENTRE_DRILL["pilot_point_deg"] / 2))


def _point(dia: float) -> float:
    """A twist drill's point length."""
    return dia / 2 / math.tan(math.radians(DRILL_POINT_DEG / 2))


def _plunge(xy: tuple[float, float], z: float, clear: float) -> list[str]:
    """One feed in to ``z`` and a rapid out: a spot or a short through hole."""
    clear, r_plane = _r(clear), _r(SAFE_MM)
    return [
        f"G0 Z{clear:.3f}",
        f"G0 X{xy[0]:.3f} Y{xy[1]:.3f}",
        f"G0 Z{r_plane:.3f}",
        f"G1 Z{_r(z):.3f} F{{feed}}",
        f"G0 Z{r_plane:.3f}",
        f"G0 Z{clear:.3f}",
    ]


def _circle(r: float, code: str, side: float = 1.0) -> list[str]:
    """A full circle about X0 Y0 from (side * r, 0), in two half turns."""
    r = _r(side * r)
    return [
        f"{code} X{-r:.3f} Y0.000 I{-r:.3f} J0.000 F{{feed}}",
        f"{code} X{r:.3f} Y0.000 I{r:.3f} J0.000 F{{feed}}",
    ]


def _hub_radii(first: float, step: float, cutter_r: float, bore_r: float) -> list[float]:
    """Cutter-centre radii from ``first`` inward by ``step`` until the
    cutter's inner edge is inside the supplied bore."""
    radii = [first]
    while radii[-1] - cutter_r > bore_r - 1e-9:
        radii.append(radii[-1] - step)
    if radii[-1] <= 0:
        raise ValueError("the hub's circles step in past the axis")
    return radii


def _hub_lines(
    levels: list[float], radii: list[float], top: float, clear: float
) -> tuple[list[str], list[tuple[float, float]]]:
    """Over the first circle's start, down in the air to ``top``; then level
    by level: one anticlockwise helical turn round the first circle down to
    the level, a full circle there, then in to each next circle by a half
    turn (G3) from one circle's start to the next's on the other side, each
    circle anticlockwise; between levels up ``SAFE_MM`` over the level just
    cleared, back out over it to the first circle's start and down onto it.
    Returns the lines and the half turns' centres."""
    first = _r(radii[0])
    r_plane = _r(top + SAFE_MM)
    lines = [
        f"G0 Z{_r(clear):.3f}",
        f"G0 X{first:.3f} Y0.000",
        f"G0 Z{r_plane:.3f}",
        f"G1 Z{_r(top):.3f} F{{feed}}",
    ]
    centres: set[tuple[float, float]] = set()
    above = top
    for n, z in enumerate(levels):
        if n:
            lines += [
                f"G1 Z{_r(above + SAFE_MM):.3f} F{{feed}}",
                f"G1 X{first:.3f} Y0.000 F{{feed}}",
                f"G1 Z{_r(above):.3f} F{{feed}}",
            ]
        lines += [
            f"G3 X{-first:.3f} Y0.000 Z{_r((above + z) / 2):.3f} I{-first:.3f} J0.000 F{{feed}}",
            f"G3 X{first:.3f} Y0.000 Z{_r(z):.3f} I{first:.3f} J0.000 F{{feed}}",
        ]
        lines += _circle(first, "G3")
        side, current = 1.0, first
        for radius in radii[1:]:
            r = _r(radius)
            lines.append(
                f"G3 X{-side * r:.3f} Y0.000 I{_r(-side * (current + r) / 2):.3f} J0.000 F{{feed}}"
            )
            centres.add((_r(side * (current - r) / 2), 0.0))
            side = -side
            lines += _circle(r, "G3", side)
            current = r
        above = z
    lines += [f"G0 Z{r_plane:.3f}", f"G0 Z{_r(clear):.3f}"]
    return lines, sorted(centres)


def _bore_lines(radius: float, start: float, floor: float, turns: int, clear: float) -> list[str]:
    """Over the finish circle's start, down to ``start`` (over the plate),
    then ``turns`` clockwise (G2) helical turns down to ``floor``, the
    finish circle twice there, in to the axis and up."""
    r = _r(radius)
    lines = [
        f"G0 Z{_r(clear):.3f}",
        f"G0 X{r:.3f} Y0.000",
        f"G0 Z{_r(SAFE_MM):.3f}",
        f"G1 Z{_r(start):.3f} F{{feed}}",
    ]
    for k in range(turns):
        mid = start + (floor - start) * (k + 0.5) / turns
        end = start + (floor - start) * (k + 1) / turns
        lines += [
            f"G2 X{-r:.3f} Y0.000 Z{_r(mid):.3f} I{-r:.3f} J0.000 F{{feed}}",
            f"G2 X{r:.3f} Y0.000 Z{_r(end):.3f} I{r:.3f} J0.000 F{{feed}}",
        ]
    return lines + _circle(radius, "G2") * 2 + [
        "G1 X0.000 Y0.000 F{feed}",
        f"G0 Z{_r(SAFE_MM):.3f}",
        f"G0 Z{_r(clear):.3f}",
    ]


def _open_lines(radius: float, floor: float, clear: float) -> list[str]:
    """Down the drilled bore's air on the axis at the plunge feed, out along
    +X to the circle, clockwise (G2) twice, back to the axis and up."""
    return [
        f"G0 Z{_r(clear):.3f}",
        "G0 X0.000 Y0.000",
        f"G0 Z{_r(SAFE_MM):.3f}",
        f"G1 Z{_r(floor):.3f} F{{plunge}}",
        f"G1 X{_r(radius):.3f} Y0.000 F{{feed}}",
        *(_circle(radius, "G2") * 2),
        "G1 X0.000 Y0.000 F{feed}",
        f"G0 Z{_r(SAFE_MM):.3f}",
        f"G0 Z{_r(clear):.3f}",
    ]


def _inside_feed(feed: float, path_r: float, cutter_r: float) -> float:
    """The centre's feed (mm/min) round a circle of ``path_r`` inside a hole
    that keeps the setting's chip load at the cutter's edge."""
    return feed * path_r / (path_r + cutter_r)


def pattern_turn(teeth: int) -> float:
    """The turn about Z (rad) from the model (a tooth on +X, gaps at
    pi/N + k 2 pi/N) to the work frame, which puts the model's first gap at
    or past +Y on the work's +Y, where gap pin B stands."""
    pitch = 2 * math.pi / teeth
    k = math.ceil((math.pi / 2 - math.pi / teeth) / pitch - 1e-9)
    return math.pi / 2 - (math.pi / teeth + k * pitch)


def hole_angle(teeth: int, offset: float, hole_r: float, stack_in: float, floor: float) -> float:
    """The pin holes' angle in the work frame: the drawn pattern's line
    (pattern_turn), or, where a hole there would come nearer than ``floor``
    to the parallels' inner edge at |Y| = ``stack_in``, that line turned on by
    the whole teeth that keep the holes farthest from them."""
    pitch = 2 * math.pi / teeth
    drawn = math.pi / 2 + pattern_turn(teeth)

    def clear(angle: float) -> float:
        return stack_in - (offset * abs(math.sin(angle)) + hole_r)

    angle = drawn
    if clear(drawn) < floor:
        angle = max((drawn - k * pitch for k in range(teeth // 2)), key=lambda a: (clear(a), -abs(a - drawn)))
    if clear(angle) < floor:
        raise ValueError(f"T{teeth}: no tooth leaves the pin holes {floor:g} mm from the parallels")
    return angle


def _geometry(features: dict[str, Any]) -> dict[str, Any]:
    """The wheel as the route assumes it: the plate between the model's
    z = 0 and its front face, the bore on the Z axis, the pin holes through
    along Z on the Y axis either side of it."""
    f = features["features"]
    if f["plate_back"]["plane"]["value"] != 0.0:
        raise ValueError("plate_back: expected the model's z = 0 plane")
    plate = float(f["plate_front"]["plane"]["value"])
    bore = f["bore"]
    if bore["at"][:2] != [0.0, 0.0] or abs(bore["axis"][2]) != 1.0 or not bore["thru"]:
        raise ValueError("bore: expected through on the model Z axis")
    offsets = []
    for name in ("pin_hole_a", "pin_hole_b"):
        hole = f[name]
        if (
            abs(hole["axis"][2]) != 1.0
            or not hole["thru"]
            or hole["at"][0] != 0.0
            or hole["offset_from"] != "bore"
            or hole["offset_axis"] != "y"
        ):
            raise ValueError(f"{name}: expected through along Z on the Y axis, from the bore")
        low, high = hole["offset"]
        if not low <= abs(hole["at"][1]) <= high:
            raise ValueError(f"{name}: its centre lies outside its exported offset")
        offsets.append(hole["at"][1])
    if offsets[0] * offsets[1] >= 0 or not math.isclose(offsets[0], -offsets[1]):
        raise ValueError("pin holes: expected at equal offsets either side of the axis")
    return {
        "plate": plate,
        "bore_band": tuple(bore["dia"]),
        "offset": abs(offsets[0]),
        "pin_band": tuple(f["pin_hole_a"]["dia"]),
        "offset_band": tuple(f["pin_hole_a"]["offset"]),
    }


def context(
    features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str
) -> dict[str, Any]:
    g = _geometry(features)
    p = plan["parameters"]
    plate = g["plate"]
    # Op 130 accepts each offset as read only inside the drawing's band less
    # the reading's stated uncertainty on each side (the guard band; owner
    # ruling 2026-12-02, Q44 A), to the reading's .0001.
    u = float(p["offset_uncertainty_in"])
    low_in, high_in = (v / IN for v in g["offset_band"])
    if not 0 < u < (high_in - low_in) / 2:
        raise ValueError("process.offset_uncertainty_in leaves no offset to accept")
    # Exactly, not to PLAN_TOL_MM (.0004 in, wider than the .0001 reading).
    for key, want in (("offset_accept_min_in", round(low_in + u, 4)), ("offset_accept_max_in", round(high_in - u, 4))):
        if not math.isclose(float(p[key]), want, abs_tol=1e-9):
            raise ValueError(f"process.{key}: {p[key]} is not the band less the reading's uncertainty, {want:.4f}")

    # Tools: the end mill under the supplied bores' largest; the 13/32 drill
    # inside the bore's band; the #40 inside its hole's band; the spot under
    # the #40.
    cutter = _shop_tool(plan, shop, "endmill")["diameter_mm"]
    cutter_r = cutter / 2
    d1332 = _shop_tool(plan, shop, "drill-13-32")["diameter_mm"]
    if not g["bore_band"][0] <= d1332 <= g["bore_band"][1]:
        raise ValueError(f"drill-13-32 Ø{d1332} is outside the bore's band {g['bore_band']}")
    if not math.isclose(_cut(plan, "bore drill", "cutter_dia_mm"), d1332, abs_tol=1e-6):
        raise ValueError("'bore drill' cutter_dia_mm is not the 13/32's")
    d40 = _shop_tool(plan, shop, "drill-40")["diameter_mm"]
    if not g["pin_band"][0] <= d40 <= g["pin_band"][1]:
        raise ValueError(f"drill-40 Ø{d40} is outside its hole band {g['pin_band']}")
    for cut in ("hub first circle", "hub circles", "bore helix"):
        if not math.isclose(_cut(plan, cut, "cutter_dia_mm"), cutter, abs_tol=1e-6):
            raise ValueError(f"'{cut}' cutter_dia_mm is not the end mill's Ø{cutter}")
    if not math.isclose(_cut(plan, "pin drill", "cutter_dia_mm"), d40, abs_tol=1e-6):
        raise ValueError("'pin drill' cutter_dia_mm is not the #40's")
    if not math.isclose(_cut(plan, "spot", "cutter_dia_mm"), p["spot_dia_mm"], abs_tol=1e-6):
        raise ValueError("'spot' cutter_dia_mm is not process.spot_dia_mm")
    if p["spot_dia_mm"] >= d40:
        raise ValueError("the spot is not under the drill")
    spot = _spot_depth(p["spot_dia_mm"])

    # Holding: the wheel on the parallels' tops, the jaws closed on the two
    # gap pins standing on them; Z0 the plate's upper face. The jaws grip
    # the pins over the jaw height above the parallels: at least the shop's
    # vise_grip_min_mm and its fraction of the pins' length. Each jaw's pair
    # is parallel_stack_width_mm wide from its jaw, so the pins stand wholly on
    # it and the plate's flat face bears on it inside the teeth.
    pin_d = _shop_tool(plan, shop, "gap-pins")["diameter_mm"]
    if not math.isclose(pin_d, p["gap_pin_dia_mm"], abs_tol=1e-6):
        raise ValueError("process.gap_pin_dia_mm is not the gap pins' record")
    pin_length = p["gap_pin_length_in"] * IN
    grip = p["vise_jaw_height_mm"] - p["parallel_stack_mm"]
    _agree(plan, "pin_grip_mm", grip)
    limits = shop["limits"]
    if grip < max(limits["vise_grip_min_mm"], limits["vise_grip_fraction_min"] * pin_length):
        raise ValueError(
            f"the jaws grip the gap pins {grip:.3f} mm over the parallels, under the shop's "
            f"vise_grip_min_mm {limits['vise_grip_min_mm']:g} or "
            f"{limits['vise_grip_fraction_min']:g} of the pins' {pin_length:.1f} mm"
        )
    if grip >= pin_length:
        raise ValueError("the gap pins stand no higher than the jaws: the probe cannot touch them")
    stack_w = p["parallel_stack_width_mm"]
    import cam_nc

    stack_floor = cam_nc.jaw_clearance_min_mm()
    if not math.isclose(stack_w, 2 * p["parallel_thickness_mm"], abs_tol=1e-6) or stack_w < pin_d:
        raise ValueError("process.parallel_stack_width_mm: two parallels side by side, under the whole pin")
    jaw_over_plate = grip - plate
    _agree(plan, "jaw_over_plate_mm", jaw_over_plate)
    pin_top = pin_length - plate
    _agree(plan, "gap_pin_over_plate_in", pin_top, IN)
    # The probe's ball (1.59 mm radius) touches the pins above the jaw tops
    # and below the pins' ends.
    if not 1.59 + jaw_over_plate < p["pin_touch_z_in"] * IN < pin_top - 1.59:
        raise ValueError("process.pin_touch_z_in: the ball is not on the pins between the jaws and their ends")
    clear = pin_top + CLEAR_MM
    # Each tool's holder stays over the gap pins at its deepest point.
    floor = -(plate + p["through_mm"])
    _agree(plan, "bore_floor_mm", floor)
    drill_tip = floor - _point(d40)
    _agree(plan, "drill_tip_mm", drill_tip)
    _agree(plan, "drill_tip_below_plate_in", -drill_tip - plate, IN)
    bore_tip = floor - _point(d1332)
    _agree(plan, "bore_drill_tip_mm", bore_tip)
    for key, deepest in (
        ("endmill_out_min_in", -floor),
        ("bore_drill_out_min_in", -bore_tip),
        ("spot_out_min_in", spot),
        ("drill_out_min_in", -drill_tip),
    ):
        if p[key] * IN < deepest + pin_top + 1.5:
            raise ValueError(f"process.{key} does not keep the holder over the gap pins")
    stated = _op_with_cut(plan, "pin drill")[0]
    if not math.isclose(float(stated["hole_depth_mm"]), -floor, abs_tol=PLAN_TOL_MM):
        raise ValueError(f"'pin drill' hole_depth_mm is not {-floor:.3f}")
    if stated["peck"] != "none":
        raise ValueError("'pin drill' pecks: the plate is under two diameters deep")

    # The bore: milled round about the zero bore_drill_allow_mm under the
    # 13/32 drill, then drilled to size: the drill follows the milled hole.
    # The end mill goes down a helix on the finish circle from over the
    # plate: its centre stays over the supplied bore's air (that bore runs
    # out to the zero by up to bore_runout_allow_mm), so its end meets only
    # the ring outside the supplied bore. Each turn drops at most through_mm,
    # so the last turn has cut the plate through all round; the helix
    # starts a quarter turn's drop over Z0. The open file's circle is inside
    # the band and over the drill.
    lo, hi = g["bore_band"]
    milled = d1332 - p["bore_drill_allow_mm"]
    _agree(plan, "bore_mill_mm", milled)
    if not 0.2 <= p["bore_drill_allow_mm"] <= 0.8:
        raise ValueError("process.bore_drill_allow_mm: the drill takes 0.2-0.8 mm on the diameter")
    finish = (milled - cutter) / 2
    _agree(plan, "bore_finish_mm", finish)
    turns = math.ceil(-floor / p["through_mm"] + 0.25 - 1e-9)
    pitch = -floor / (turns - 0.25)
    _agree(plan, "bore_helix_pitch_mm", pitch)
    helix_start = pitch / 4
    if not math.isclose(_cut(plan, "bore helix", "axial_doc_mm"), pitch, abs_tol=PLAN_TOL_MM):
        raise ValueError(f"'bore helix' axial_doc_mm is not the helix's drop a turn {pitch:.4f}")
    if not max(lo, d1332) < p["bore_open_dia_mm"] < hi:
        raise ValueError("process.bore_open_dia_mm is not over the drill and inside the bore's band")
    opened = (p["bore_open_dia_mm"] - cutter) / 2
    if cutter_r >= lo / 2:
        raise ValueError("the open file's plunge is not in the drilled bore's air")
    # Rule T21: each pin hole is drilled in solid beside the finished bore.
    if g["offset"] - d40 / 2 <= hi / 2:
        raise ValueError("a pin hole breaks into the bore")

    speeds = {
        name: _setting(plan, shop, name)
        for name in ("hub circles", "bore helix", "bore drill", "spot", "pin drill")
    }
    for name, key in (
        ("hub circles", "endmill_feed_per_min_mm"),
        ("bore drill", "bore_drill_feed_per_min_mm"),
        ("spot", "spot_feed_per_min_mm"),
        ("pin drill", "drill_feed_per_min_mm"),
    ):
        if not math.isclose(speeds[name][1], p[key], abs_tol=1e-3):
            raise ValueError(f"'{name}' feed is not process.{key}")
    bore_feed = _inside_feed(speeds["bore helix"][1], finish, cutter_r)
    open_feed = _inside_feed(speeds["bore helix"][1], opened, cutter_r)
    plunge = p["bore_plunge_feed_mm"]
    if not 0 < plunge < open_feed:
        raise ValueError("process.bore_plunge_feed_mm is not under the cutting feed")

    names = {t["id"]: t["name"] for t in plan["tools"]}
    numbers = {
        t["id"]: n
        for n, t in enumerate((t for t in plan["tools"] if t["id"] in CAM_TOOLS), 1)
    }
    missing = sorted(set(CAM_TOOLS) - set(numbers))
    if missing:
        raise ValueError(f"plan tools lack {missing}")

    # Frame (model point q -> axes · (q - origin)): the saved T24's pattern
    # turned about Z, Z0 the plate's front face.
    turn = pattern_turn(dict(WHEELS)["t24"])
    c, s = math.cos(turn), math.sin(turn)
    frames = {"top": {"origin": [0.0, 0.0, plate], "axes": [[c, -s, 0], [s, c, 0], [0, 0, 1]]}}
    half_w = p["vise_jaw_width_mm"] / 2

    def section(
        tool: str, dia: float, shape: str, cut: str, tip: float | None, stock: Any,
        slow: float | None = None, feed: float | None = None,
    ) -> dict[str, Any]:
        rpm, setting_feed = speeds[cut]
        feed = setting_feed if feed is None else feed
        return {
            "tool": tool,
            "dia": dia,
            "shape": shape,
            "rpm": rpm,
            "feed": feed,
            "plunge": feed if slow is None else slow,
            "tip_angle": tip,
            "frame": "top",
            "stock": stock,
        }

    def keep_outs(pin_c: float) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """The jaws over the plate, the parallels under it (the through cuts'
        ends pass between them) and the gap pins, for a wheel whose pins
        stand pin_c from its axis."""
        jaw = pin_c + pin_d / 2
        boxes = [
            _box("moving jaw", (-half_w, half_w), (-jaw - JAW_DEPTH_MM, -jaw), jaw_over_plate),
            _box("fixed jaw", (-half_w, half_w), (jaw, jaw + JAW_DEPTH_MM), jaw_over_plate),
            _box("parallels at the moving jaw", (-half_w, half_w), (-jaw, -jaw + stack_w), -plate),
            _box("parallels at the fixed jaw", (-half_w, half_w), (jaw - stack_w, jaw), -plate),
        ]
        pins = [
            {"name": f"gap pin {letter}", "centre": [0.0, sign * pin_c], "radius": pin_d / 2, "z_top": pin_top}
            for letter, sign in (("A", -1.0), ("B", 1.0))
        ]
        return boxes, pins

    jobs: list[dict[str, Any]] = []
    expect: list[list[Any]] = []
    wheels: dict[str, dict[str, Any]] = {}
    t = numbers
    widest_first = 0.0
    deepest_level = 0.0
    widest_helix = 0.0
    widest_step = p["hub_step_mm"]
    for index, (wheel, teeth) in enumerate(WHEELS):
        hub_r = p[f"{wheel}_hub_dia_mm"] / 2
        hub_h = p[f"{wheel}_hub_height_mm"]
        bore_r = p[f"{wheel}_bore_mm"] / 2
        pin_c = p[f"{wheel}_pin_centre_mm"]
        _agree(plan, f"{wheel}_over_pins_mm", 2 * pin_c + pin_d)
        if bore_r >= finish + cutter_r:
            raise ValueError(f"{wheel}: the supplied bore is not under the finished bore")
        # The bore's helix: the cutter's centre over the supplied bore's air
        # wherever that bore runs out to; its widest cut the ring from the
        # nearest that bore's wall comes to the finish circle's outer edge.
        near_wall = bore_r - p["bore_runout_allow_mm"]
        if finish >= near_wall:
            raise ValueError(f"{wheel}: the bore's helix leaves the supplied bore's air under the cutter's centre")
        widest_helix = max(widest_helix, finish + cutter_r - near_wall)
        boxes, pins = keep_outs(pin_c)
        jaw = pin_c + pin_d / 2
        # The through cuts' ends pass between the parallels under the plate,
        # which are loose: each cut keeps the shop's jaw-clearance
        # floor to the parallels' inner edge, not merely misses it.
        stack_in = jaw - stack_w
        for what, reach in (
            ("bore helix", finish + cutter_r),
            ("13/32 drill", d1332 / 2),
            ("bore-open circle", opened + cutter_r),
        ):
            if stack_in - reach < stack_floor:
                raise ValueError(f"{wheel}: the {what} comes within {stack_floor:g} mm of the parallels")
        # Hub: levels from above its catalogue height down to Z0; circles
        # from inside the gap pins in to the supplied bore.
        top = hub_h + p["hub_top_allow_in"] * IN
        if p["hub_top_allow_in"] <= p["hub_height_tol_in"]:
            raise ValueError("process.hub_top_allow_in: the first helix does not start over the tallest hub Op 10 accepts")
        count = math.ceil(top / (p["hub_level_max_in"] * IN) - 1e-9)
        levels = [_r(top - top * k / count) for k in range(1, count + 1)]
        deepest_level = max(deepest_level, top / count)
        cap = pin_c - pin_d / 2 - p["pin_clear_mm"] - cutter_r
        first = min(cap, hub_r + cutter_r - p["hub_step_mm"])
        if first - cutter_r >= hub_r:
            raise ValueError(f"{wheel}: the first circle misses the hub")
        widest_first = max(widest_first, hub_r - (first - cutter_r))
        radii = _hub_radii(first, p["hub_step_mm"], cutter_r, bore_r)
        # A half turn from one circle to the next runs up to asin(step/2 /
        # radius) across the circles about the axis, so it meets up to the
        # step over that angle's cosine, the most at the innermost circle.
        if len(radii) > 1:
            half = p["hub_step_mm"] / 2
            widest_step = max(widest_step, p["hub_step_mm"] / math.sqrt(1 - (half / radii[-1]) ** 2))
        # Moves over the hub stand CLEAR_MM over the taller of it and the pins.
        hub_top = max(pin_top, top)
        hub_lines, turns_about = _hub_lines(levels, radii, top, hub_top + CLEAR_MM)
        side = jaw + cutter_r
        hub_stock = ((-side, side), (-jaw, jaw), (-plate, top))
        hub_name, holes_name = PROGRAMS[2 * index][0], PROGRAMS[2 * index + 1][0]
        jobs.append(
            {
                **section("endmill", cutter, "endmill", "hub circles", None, hub_stock),
                "label": f"{wheel} hub",
                "ops": [[f"{wheel}_hub", f"mill the {wheel.upper()} hub off", hub_lines]],
            }
        )
        expect += [
            [hub_name, "tool_changes", {"z_top": hub_top, "tools": [t["endmill"]], "loads_first": True}],
            [hub_name, "spindle", {"rpm": [[speeds["hub circles"][0]]]}],
            [hub_name, "pauses", {"z_top": hub_top, "count": 0}],
            [hub_name, "depth", {"z_min": 0.0}],
            [hub_name, "rapids_clear", {"z_top": top}],
            [hub_name, "air_feed", {"z_top": top}],
            [
                hub_name, "arcs",
                {"z_top": top, "centres": [[0.0, 0.0], *map(list, turns_about)], "part": "inside", "cut": "conventional"},
            ],
            [hub_name, "keep_out", {"radius": cutter_r, "boxes": boxes, "circles": pins}],
        ]
        # Holes: the bore about X0 Y0, then the two pin holes on the drawn
        # pattern's line, clocked on by whole teeth (the same holes to the
        # same teeth: the wheel repeats every tooth) where that line leaves
        # the #40 under the floor from the parallels: on T12 the drawn line is
        # 15 deg off Y and its #40 would pass 0.39 mm from a loose parallel.
        angle = hole_angle(teeth, g["offset"], d40 / 2, stack_in, stack_floor)
        holes_xy = [
            [_r(sign * g["offset"] * math.cos(angle)), _r(sign * g["offset"] * math.sin(angle))]
            for sign in (1.0, -1.0)
        ]
        flat = ((-side, side), (-jaw, jaw), (-plate, 0.0))
        jobs += [
            {
                **section("endmill", cutter, "endmill", "bore helix", None, flat, feed=bore_feed),
                "label": f"{wheel} bore",
                "ops": [[f"{wheel}_bore", "mill the bore round", _bore_lines(finish, helix_start, floor, turns, clear)]],
            },
            {
                **section("drill-13-32", d1332, "drill", "bore drill", DRILL_POINT_DEG, flat),
                "label": f"{wheel} bore drill",
                "ops": [[f"{wheel}_bore_drill", "drill the bore 13/32", _plunge([0.0, 0.0], bore_tip, clear)]],
            },
            {
                **section("spot-1", CENTRE_DRILL["body_mm"], "drill", "spot", CENTRE_DRILL["point_deg"], flat),
                "label": f"{wheel} spots",
                "ops": [[f"{wheel}_spot", "spot the two pin holes", [line for xy in holes_xy for line in _plunge(xy, -spot, clear)]]],
            },
            {
                **section("drill-40", d40, "drill", "pin drill", DRILL_POINT_DEG, flat),
                "label": f"{wheel} pin holes",
                "ops": [[f"{wheel}_drill", "drill #40 through", [line for xy in holes_xy for line in _plunge(xy, drill_tip, clear)]]],
            },
        ]
        expect += [
            [holes_name, "tool_changes", {"z_top": pin_top, "tools": [t[k] for k in CAM_TOOLS], "loads_first": True}],
            [holes_name, "spindle", {"rpm": [[speeds[cut][0]] for cut in ("bore helix", "bore drill", "spot", "pin drill")]}],
            [holes_name, "pauses", {"z_top": pin_top, "count": 0}],
            [holes_name, "depth", {"z_min": _r(bore_tip)}],
        ]
        expect += _bore_checks(f"{holes_name}@0", finish, floor, cutter_r, boxes, pins, None)
        for k, (bottom, radius) in enumerate(
            ((bore_tip, d1332 / 2), (-spot, CENTRE_DRILL["body_mm"] / 2), (drill_tip, d40 / 2)), 1
        ):
            centres = [[0.0, 0.0]] if k == 1 else holes_xy
            expect += [
                [f"{holes_name}@{k}", "holes", {"centres": centres, "z_bottom": _r(bottom)}],
                [f"{holes_name}@{k}", "rapids_clear", {"z_top": 0.0}],
                [f"{holes_name}@{k}", "vertical_below_top", {"z_top": 0.0}],
                [f"{holes_name}@{k}", "air_feed", {"z_top": 0.0}],
                [f"{holes_name}@{k}", "keep_out", {"radius": radius, "boxes": boxes, "circles": pins}],
            ]
        wheels[wheel] = {
            "levels": levels, "radii": [_r(r) for r in radii], "holes": holes_xy, "pins": pins,
            "top": top, "turns_about": turns_about,
        }
    _agree(plan, "hub_first_woc_mm", widest_first)
    _agree(plan, "hub_level_mm", deepest_level)
    _agree(plan, "hub_step_woc_mm", widest_step)
    for cut, key, value in (
        ("hub first circle", "radial_woc_mm", widest_first),
        ("hub first circle", "axial_doc_mm", deepest_level),
        ("hub circles", "radial_woc_mm", widest_step),
        ("hub circles", "axial_doc_mm", deepest_level),
        ("bore helix", "radial_woc_mm", widest_helix),
    ):
        if not math.isclose(_cut(plan, cut, key), value, abs_tol=PLAN_TOL_MM):
            raise ValueError(f"'{cut}' {key} is not {value:.4f}")

    # The open file: one circle of Ø bore_open_dia_mm, run twice, on the
    # smallest wheel's keep-outs' place (the cutter stays inside the bore),
    # entered down the drilled bore's air on the axis.
    open_name = PROGRAMS[-1][0]
    open_boxes, small = keep_outs(p["t12_pin_centre_mm"])
    small_jaw = p["t12_pin_centre_mm"] + pin_d / 2
    side = small_jaw + cutter_r
    jobs.append(
        {
            **section(
                "endmill", cutter, "endmill", "bore helix", None,
                ((-side, side), (-small_jaw, small_jaw), (-plate, 0.0)), plunge, open_feed,
            ),
            "label": "bore open",
            "ops": [["bore_open", "open the bore", _open_lines(opened, floor, clear)]],
        }
    )
    expect += [
        [open_name, "tool_changes", {"z_top": pin_top, "tools": [t["endmill"]], "loads_first": True}],
        [open_name, "spindle", {"rpm": [[speeds["bore helix"][0]]]}],
        [open_name, "pauses", {"z_top": pin_top, "count": 0}],
        [open_name, "depth", {"z_min": _r(floor)}],
    ]
    expect += _bore_checks(open_name, opened, floor, cutter_r, open_boxes, small, [0.0, 0.0])

    import _cam_fixtures

    _cam_fixtures.append_fixtures(
        expect,
        programs=PROGRAMS,
        plan=plan,
        shop=shop,
        numbers=numbers,
        jobs=jobs,
        overrides={
            # Hub cutter clears the indexing gap pins horizontally by 0.762-0.771 mm.
            "pd-transgear-removable-01-t12-hub": {"side_clearances": {"gap pin A": 0.75, "gap pin B": 0.75}},
            "pd-transgear-removable-03-t18-hub": {"side_clearances": {"gap pin A": 0.75, "gap pin B": 0.75}},
            "pd-transgear-removable-05-t24-hub": {"side_clearances": {"gap pin A": 0.75, "gap pin B": 0.75}},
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
        "manual": {},
        "expect": expect,
        "wheels": wheels,
        "spot_depth": _r(-spot),
        "bore_radius": _r(finish),
        "bore_turns": turns,
        "bore_feed": bore_feed,
        "bore_open_radius": _r(opened),
        "bore_open_feed": open_feed,
    }


def _bore_checks(
    name: str, radius: float, floor: float, cutter_r: float, boxes: list[dict[str, Any]],
    pins: list[dict[str, Any]], entry: list[float] | None,
) -> list[list[Any]]:
    """A bore's milled circles: their envelope, depth and sense, and with
    ``entry`` the one XY its straight plunge comes down at (a helix has
    none)."""
    reach = _r(radius)
    return [
        [name, "bounds", {
            "window": [[-reach - 1.0, reach + 1.0], [-reach - 1.0, reach + 1.0]],
            "x": [-reach, reach],
            "y": [-reach, reach],
            "z_min": _r(floor),
            "arc": "G2",
            "entry": entry,
        }],
        [name, "arcs", {"z_top": 0.0, "centres": [[0.0, 0.0]], "part": "outside", "cut": "conventional"}],
        [name, "rapids_clear", {"z_top": 0.0, "open_holes": [[0.0, 0.0]]}],
        [name, "air_feed", {"z_top": 0.0}],
        [name, "keep_out", {"radius": cutter_r, "boxes": boxes, "circles": pins}],
    ]


def expectations(ctx: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    """(program, ``_gcode.check_<name>``, kwargs) for every posted file."""
    return [(program, check, kwargs) for program, check, kwargs in ctx["expect"]]


def build(ctx: dict[str, Any], rt: Any) -> dict[str, Any]:
    """Runs inside freecadcmd with ``rt`` = ``_freecad_cam_runtime``. One Job per
    section; returns {"ops": {operation key: operation}}."""
    doc = rt.document()
    models = {
        key: rt.import_step(
            doc, f"Sprocket {key}", ctx["step"], frame["origin"], frame["axes"]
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
