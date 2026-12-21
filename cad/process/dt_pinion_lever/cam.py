"""FreeCAD CAM recipe for MHA-DT-16, the pinion engage lever: the barrel's
SR crown, the grip rod's seat and the bore.

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. The hub, the crown,
the grip rod (its seat, its bond clearance and its piece's length) and the
bore come from the feature export; the blank, the parallels, the vise, the
cuts' depths and speeds from ``plan.toml`` ``[parameters]`` and
``milling_cuts``; the cutters' diameters from ``shop/``, the .2510 reamer's
end chamfer from ``cnc.toml`` cnc.ream-full-diameter. Every path is written
here (``rt.custom``). Typed here, because neither record carries them: the #2
centre drill's catalogue geometry (it sets the spot depths), the twist
drills' 118° point, the safe and clearance heights and the vise jaws' depth
(keep-out shapes only).

Route (``plan.toml``; owner ruling 2026-12-20, #4711: the rod is a separate
piece bonded into the barrel). The barrel is the turned end of a 2 in blank
of 5/8 bar, faced (the crown's end, its apex plane) and turned to Ø.51 on
the lathe. On the mill:

- dt-pinion-lever-01-crown: the blank stands on its sawn end in the vise on
  the 1/2 in parallels, gripped on its 5/8 part, the turned end up; the 1/4
  in ball end mill cuts the SR crown in rings from the apex out to the rim,
  each a full conventional circle round the axis, at a roughing offset, the
  semi-finishing stock and on size.
- dt-pinion-lever-02-seat: the blank lies along the jaws on a 1 in parallel
  on edge, the turned end out past the jaws' left side; the #2 centre drill
  spots the seat on the turned O.D.'s crest, the D drill drills it and the
  .2510 reamer reams it to the hub's axis, in solid (no bore yet).
- dt-pinion-lever-03-bore: after the rod is bonded in the seat and cured
  and the barrel parted off, the barrel stands face B up between the jaws,
  the rod lying along the gap between them on a 1-1/2 in parallel on edge;
  the centre drill spots the bore, the F drill drills it short of its floor
  and the 1/4 in HSS end mill flattens the floor and opens the wall below the
  drill's full diameter with one circle at Ø.259. The bore takes away the
  rod's end, which reached the hub's axis.

Work frames (G54): the crown, X0 Y0 the turned O.D.'s axis and Z0 the faced
end (the crown's apex); the seat, X0 the crown's apex, +X along the blank,
Y0 the turned O.D.'s axis and Z0 its crest; the bore, X0 Y0 the hub's axis,
+X along the rod, Z0 face B.
"""

from __future__ import annotations

import math
import re
from typing import Any

STEM = "dt_pinion_lever"
COMMENT = "MHA-DT-16 pinion engage lever"
# Programs in order, each listing its operation keys. A program whose keys
# are grouped in tuples is one section per group (a FreeCAD Job), joined at
# M6 tool changes. A literal: dodo.py reads it with ast.literal_eval.
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("dt-pinion-lever-01-crown", ("crown_rough", "crown_semi", "crown_finish")),
    (
        "dt-pinion-lever-02-seat",
        (("seat_spot",), ("seat_drill",), ("seat_ream",)),
    ),
    (
        "dt-pinion-lever-03-bore",
        (("bore_spot",), ("bore_drill",), ("bore_floor",)),
    ),
)
# Every program loads its own first tool (M6, the tool setter).
LOAD_FIRST_TOOL = tuple(name for name, _ops in PROGRAMS)
# Rule T-grip (owner ruling 2026-12-12, cnc.toml cnc.vise-grip): a vise
# setup off the rule's parallel fails the post (cam_nc.grip_report).
ENFORCE_GRIP = True
# The plan's tools the mill runs, numbered by their places in the plan's tool
# list among these (the saw, the lathe tools, the files and gauges are not).
CAM_TOOLS = ("ball", "spot", "drill-d", "reamer", "drill-f", "em-hss")
IN = 25.4
# ANSI #2 combined drill and countersink, 60° included: the shop record names
# the tool, not its geometry.
CENTRE_DRILL = {
    "pilot_mm": 0.078125 * IN,
    "pilot_length_mm": 0.078125 * IN,
    "body_mm": 0.1875 * IN,
    "point_deg": 60.0,
}
# Jobber drills' point (the shop records give the diameter only).
DRILL_POINT_DEG = 118.0
# A drill or reamer's R plane stands this far above the work's top; moves to
# and from a hole run at CLEAR_MM over the highest thing beside it.
SAFE_MM = 1.0
CLEAR_MM = 5.0
# Keep-outs: each vise jaw's depth outward from the work; the seat setup's
# spacer (an offcut of the bar) on its parallel's right end.
JAW_DEPTH_MM = IN
SPACER_MM = IN
# A plan number the recipe recomputes must agree to this (its rounding).
PLAN_TOL_MM = 0.01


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


def _speed(plan: dict[str, Any], shop: dict[str, Any], cut: str) -> tuple[float, float]:
    """(rpm, mm/min) of the operation holding ``cut``: the shop setting it
    names (chip load × flutes × rpm), or, with no setting, the rpm and feed
    the cut authors, agreeing with the rpm its operation prints."""
    op, _record = _op_with_cut(plan, cut)
    if "settings" in op:
        record = shop["settings"][op["settings"]]
        rpm = float(record["rpm"])
        return rpm, record["chip_load_mm_per_tooth"] * record["flutes"] * rpm
    rpm, feed = _cut(plan, cut, "rpm"), _cut(plan, cut, "feed_mm_min")
    if float(op["rpm"]) != rpm:
        raise ValueError(f"'{cut}': its operation's rpm is not the cut's {rpm:g}")
    return rpm, feed


def _shop_tool(plan: dict[str, Any], shop: dict[str, Any], tool: str) -> dict[str, Any]:
    ref = next(t["ref"] for t in plan["tools"] if t["id"] == tool)
    return shop["tools"][ref]


def _levels(top: float, bottom: float, max_step: float) -> list[float]:
    """Equal steps no larger than ``max_step`` from ``top`` to ``bottom``,
    ``bottom`` last (``top`` itself not included)."""
    n = math.ceil((top - bottom) / max_step - 1e-9)
    return [top - (top - bottom) * (k + 1) / n for k in range(n - 1)] + [bottom]


def _r(value: float) -> float:
    """A coordinate as the post prints it (3 places)."""
    return round(value + 0.0, 3)


def _agree(plan: dict[str, Any], key: str, value: float) -> None:
    """A plan parameter the recipe recomputes from the export and the shop."""
    stated = plan["parameters"][key]
    if not math.isclose(stated, value, abs_tol=PLAN_TOL_MM):
        raise ValueError(f"process.{key} {stated:g}, the recipe computes {value:.4f}")


def _spot_depth(dia: float) -> float:
    """Depth below the surface at which the #2 centre drill's 60° countersink
    reaches ``dia``; refused unless it is between the pilot and the body."""
    pilot, body = CENTRE_DRILL["pilot_mm"], CENTRE_DRILL["body_mm"]
    if not pilot < dia <= body:
        raise ValueError(
            f"spot Ø{dia:.3f} is not between the pilot Ø{pilot:.3f} and the body Ø{body:.3f}"
        )
    half = math.radians(CENTRE_DRILL["point_deg"] / 2)
    return CENTRE_DRILL["pilot_length_mm"] + (dia - pilot) / 2 / math.tan(half)


def _point(dia: float) -> float:
    """A twist drill's point length."""
    return dia / 2 / math.tan(math.radians(DRILL_POINT_DEG / 2))


def ball_cusp(rb: float, radius: float, step: float) -> float:
    """The cusp a ball end mill of radius ``rb`` leaves between two passes
    ``step`` radians apart round a convex circle of ``radius`` (the crown's
    meridian), its centres on the circle of radius ``radius + rb``: where the
    two balls' surfaces cross on the bisector."""
    reach = radius + rb
    half = step / 2
    return (
        reach * math.cos(half)
        - math.sqrt(rb * rb - (reach * math.sin(half)) ** 2)
        - radius
    )


def ball_step(rb: float, radius: float, scallop: float) -> float:
    """The widest step (radians) whose :func:`ball_cusp` is ``scallop``."""
    lo, hi = 0.0, 2.0 * math.asin(rb / (radius + rb))
    for _ in range(60):
        mid = (lo + hi) / 2
        if ball_cusp(rb, radius, mid) > scallop:
            hi = mid
        else:
            lo = mid
    return lo


def _frame(
    origin: list[float], y_axis: list[float], z_axis: list[float]
) -> dict[str, Any]:
    """A right-handed setup frame from its Y and Z model axes: X = Y × Z."""
    y, z = y_axis, z_axis
    x = [
        y[1] * z[2] - y[2] * z[1],
        y[2] * z[0] - y[0] * z[2],
        y[0] * z[1] - y[1] * z[0],
    ]
    return {"origin": origin, "axes": [x, y, z]}


def _to(frame: dict[str, Any], p: list[float]) -> list[float]:
    """Model point ``p`` in the setup frame."""
    d = [p[i] - frame["origin"][i] for i in range(3)]
    return [sum(axis[i] * d[i] for i in range(3)) for axis in frame["axes"]]


def _box(
    name: str, x: tuple[float, float], y: tuple[float, float], z_top: float
) -> dict[str, Any]:
    return {
        "name": name,
        "x": [_r(min(x)), _r(max(x))],
        "y": [_r(min(y)), _r(max(y))],
        "z_top": _r(z_top),
    }


def _hole(xy: list[float], tip: float, clear: float, *, out: str = "G0") -> list[str]:
    """Down from the R plane to ``tip`` in one feed and out: a rapid
    (``G0``) for the centre drill and the drill, the same feed (``G1``) for
    the reamer, which a rapid out of the hole can score."""
    clear, r_plane = _r(clear), _r(SAFE_MM)
    back = f"G0 Z{r_plane:.3f}" if out == "G0" else f"G1 Z{r_plane:.3f} F{{feed}}"
    return [
        f"G0 Z{clear:.3f}",
        f"G0 X{xy[0]:.3f} Y{xy[1]:.3f}",
        f"G0 Z{r_plane:.3f}",
        f"G1 Z{_r(tip):.3f} F{{feed}}",
        back,
        f"G0 Z{clear:.3f}",
    ]


def crown_rings(
    crown_r: float, hub_r: float, rb: float, offset: float, step: float, clear: float
) -> tuple[list[str], list[dict[str, float]]]:
    """Rings of the ball end mill over the crown, its centre ``offset`` + rb
    off the sphere (frame: the apex at Z0, the faced end, the sphere's centre
    ``crown_r`` below it on the axis), out to the rim, no more than ``step``
    radians apart along the meridian, each a full conventional circle round
    the axis (the crown inside it: counter-clockwise under M3). Rings whose
    tip stands over the faced end cut nothing and are left out: the first
    ring cut is reached by a rapid over it and a plunge (on size, the apex
    itself). From one ring to the next: out at the last ring's height, then
    down (a straight chord between the two would dip into the sphere by its
    sagitta)."""
    reach = crown_r + offset + rb
    a_max = math.asin(hub_r / crown_r)
    n = math.ceil(a_max / step - 1e-9)
    lines: list[str] = []
    rings: list[dict[str, float]] = []
    for k in range(n + 1):
        a = a_max * k / n
        rho = reach * math.sin(a)
        tip = reach * math.cos(a) - crown_r - rb
        if tip > 1e-9:
            continue
        circle = [
            f"G3 X{_r(-rho):.3f} Y0.000 I{_r(-rho):.3f} J0.000 F{{feed}}",
            f"G3 X{_r(rho):.3f} Y0.000 I{_r(rho):.3f} J0.000 F{{feed}}",
        ]
        if not rings:
            lines += [
                f"G0 Z{_r(clear):.3f}",
                f"G0 X{_r(rho):.3f} Y0.000",
                f"G0 Z{SAFE_MM:.3f}",
                f"G1 Z{_r(tip):.3f} F{{plunge}}",
            ] + (circle if k else [])
        else:
            lines += [
                f"G1 X{_r(rho):.3f} Y0.000 F{{feed}}",
                f"G1 Z{_r(tip):.3f} F{{plunge}}",
            ] + circle
        rings.append({"a": a, "rho": rho, "tip": tip})
    lines.append(f"G0 Z{_r(clear):.3f}")
    return lines, rings


def _geometry(features: dict[str, Any]) -> dict[str, float]:
    """The lever as this recipe assumes it, from the export, in the model
    frame: the hub's axis +Z through the origin, face B a plane across Z
    above, the crown's apex below; the grip rod +Y from the hub's axis, its
    seat reamed to its floor; the bore down the hub's axis from face B."""
    model = features["frames"]["model"]
    if model["x"] != [1.0, 0.0, 0.0] or model["y"] != [0.0, 1.0, 0.0]:
        raise ValueError("expected the identity model frame")
    f = features["features"]
    hub, crown, rod, bore = f["hub"], f["crown"], f["grip_rod"], f["bore"]
    mouth = f["mouth_face_b"]["plane"]
    if mouth["axis"] != "z":
        raise ValueError("mouth_face_b: expected a plane across Z")
    mouth_z = mouth["value"]
    if hub["axis"] != [0.0, 0.0, 1.0] or hub["at"] != [0.0, 0.0, 0.0]:
        raise ValueError("hub: expected its axis +Z through the origin")
    if rod["axis"] != [0.0, 1.0, 0.0] or rod["at"] != [0.0, 0.0, 0.0]:
        raise ValueError("grip_rod: expected its axis +Y through the origin")
    if bore["axis"] != [0.0, 0.0, -1.0] or bore["at"] != [0.0, 0.0, mouth_z]:
        raise ValueError("bore: expected down the hub's axis from face B")
    if (
        bore["flat_bottom"] is not True
        or bore["process"] != "drill"
        or bore["drill"] != "F"
    ):
        raise ValueError("bore: expected F DRILL, flat-bottomed")
    if rod["length_from"] != "hub" or rod["station_from"] != "mouth_face_b":
        raise ValueError(
            "grip_rod: expected its length from the hub, its station from face B"
        )
    if rod["seat_into_bore"] is not True:
        raise ValueError("grip_rod: expected its seat to run into the bore")
    if crown["overall_from"] != "mouth_face_b":
        raise ValueError("crown: expected its overall from face B")
    made = {"mouth_face_b", "hub", "crown", "grip_rod", "bore"}
    for name, feature in f.items():
        if name not in made and feature.get("made_at") != "assembly":
            raise ValueError(f"{name}: a feature this recipe does not make")

    def nominal(feature: dict[str, Any], key: str) -> float:
        value = feature[f"{key}_nominal"]
        lo, hi = feature[key]
        if not lo - 1e-6 <= value <= hi + 1e-6:
            raise ValueError(f"{key}: nominal {value} outside {feature[key]}")
        return value

    hub_r = nominal(hub, "dia") / 2
    crown_r = nominal(crown, "radius")
    overall = nominal(crown, "overall")
    apex_z = mouth_z - overall
    if not math.isclose(crown["apex_at"][2], apex_z, abs_tol=1e-3):
        raise ValueError("crown: its apex is not the overall length from face B")
    if not math.isclose(nominal(rod, "station"), mouth_z, abs_tol=1e-3):
        raise ValueError("grip_rod: its station is not face B's height over its axis")
    rod_len = nominal(rod, "length")
    if not math.isclose(rod["extent_y"][1], rod_len, abs_tol=1e-3):
        raise ValueError("grip_rod: its tip is not its length from the hub's axis")
    return {
        "hub_r": hub_r,
        "mouth_z": mouth_z,
        "apex_z": apex_z,
        "overall": overall,
        "crown_r": crown_r,
        "rod_len": rod_len,
        # The rod's piece reaches its seat's floor: the floor's place past
        # the hub's axis is the piece less the rod's length from the axis.
        "floor_past": rod["piece_length_ref"] - rod_len,
        "seat_dia": tuple(rod["seat_dia"]),
        "bond_clearance": tuple(rod["bond_clearance"]),
        "bore_dia": tuple(bore["dia"]),
        "bore_depth": nominal(bore, "depth"),
    }


def context(
    features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str
) -> dict[str, Any]:
    import _cam_programs
    import _shop_equipment
    import cam_nc

    g = _geometry(features)
    cure = features["features"]["grip_rod"]["bond_cure_h"]
    if plan["parameters"]["bond_cure_h"] != cure:
        raise ValueError(
            f"process.bond_cure_h {plan['parameters']['bond_cure_h']}, "
            f"drawing note 1 cures {cure} h"
        )
    p = plan["parameters"]
    hub_r, crown_r = g["hub_r"], g["crown_r"]
    bar = p["bar_dia_mm"]
    if not math.isclose(bar, p["bar_dia_in"] * IN, abs_tol=1e-6):
        raise ValueError("process.bar_dia_mm is not process.bar_dia_in")
    if 2 * hub_r >= bar:
        raise ValueError("the hub's Ø is not under the bar's")
    jaw_height = p["vise_jaw_height_mm"]
    grip_min = shop["limits"]["vise_grip_min_mm"]
    turned = p["turn_length_mm"]
    faced = p["blank_length_mm"] - p["face_allowance_mm"]
    _agree(plan, "blank_faced_mm", faced)
    # The turned end holds the barrel and the blade's width past it.
    if turned < g["overall"] + p["blade_width_mm"]:
        raise ValueError("the turned length does not cover the barrel and the blade")

    # Cutters.
    rb = _shop_tool(plan, shop, "ball")["diameter_mm"] / 2
    d_d = _shop_tool(plan, shop, "drill-d")["diameter_mm"]
    d_r = _shop_tool(plan, shop, "reamer")["diameter_mm"]
    d_f = _shop_tool(plan, shop, "drill-f")["diameter_mm"]
    d_hss = _shop_tool(plan, shop, "em-hss")["diameter_mm"]
    for name, dia in (
        ("seat drill", d_d),
        ("seat ream", d_r),
        ("bore drill", d_f),
        ("bore floor", d_hss),
    ):
        if not math.isclose(_cut(plan, name, "cutter_dia_mm"), dia, abs_tol=1e-3):
            raise ValueError(f"'{name}' cutter_dia_mm is not its tool's Ø{dia:g}")
    _agree(plan, "ball_dia_mm", 2 * rb)

    # --- The crown (dt-pinion-lever-01-crown). The blank stands on its sawn
    # end on the parallels, gripped on its 5/8 part; Z0 its faced end, the
    # crown's apex; the sphere's centre crown_r below it on the axis.
    a_max = math.asin(hub_r / crown_r)
    sag = crown_r - math.sqrt(crown_r**2 - hub_r**2)
    stock = p["stock_mm"]
    offsets = _levels(sag, stock, p["rough_step_max_mm"])
    if len(offsets) < 2:
        raise ValueError(
            "the crown needs a roughing offset over the semi-finishing stock"
        )
    semi_step = math.radians(p["semi_step_deg"])
    finish_step = ball_step(rb, crown_r, p["scallop_max_mm"])
    _agree(plan, "dome_step_deg", math.degrees(finish_step))
    crown_par = p["crown_parallel_mm"]
    crown_jaw_top = jaw_height - crown_par - faced
    _agree(plan, "crown_jaw_top_mm", -crown_jaw_top)
    # The jaws grip the bar below the turned end, at least the shop's least
    # grip and a third of the blank's height.
    bar_grip = faced - turned
    if bar_grip < max(grip_min, faced * shop["limits"]["vise_grip_fraction_min"]):
        raise ValueError("the jaws do not grip enough of the blank's 5/8 part")
    if crown_jaw_top > -turned + bar_grip:
        raise ValueError("the jaws stand over the blank's top")
    crown_clear = CLEAR_MM
    lines: dict[str, list[str]] = {}
    rings: dict[str, list[dict[str, float]]] = {}
    passes = [("crown_rough", s, semi_step) for s in offsets[:-1]] + [
        ("crown_semi", offsets[-1], semi_step),
        ("crown_finish", 0.0, finish_step),
    ]
    for key, offset, step in passes:
        out, made = crown_rings(crown_r, hub_r, rb, offset, step, crown_clear)
        lines.setdefault(key, []).extend(out)
        rings.setdefault(key, []).extend(dict(r, offset=offset) for r in made)
    crown_low = rings["crown_finish"][-1]["tip"]
    _agree(plan, "crown_low_z_mm", -crown_low)
    ring_reach = max(r["rho"] for ring in rings.values() for r in ring) + rb
    _agree(plan, "ring_span_mm", 2 * ring_reach)

    # --- The seat (dt-pinion-lever-02-seat). The blank on a parallel on edge,
    # the turned end out past the jaws' left face; X0 the apex, Z0 the turned
    # O.D.'s crest. The seat's floor is on the hub's axis (the rod's piece
    # reaches it); the reamer's full diameter to it, its lead below; the D
    # drill's full diameter past the reamer's end; all of it under the bore's
    # least radius from the hub's axis, so the bore takes it away.
    overhang = p["seat_overhang_mm"]
    seat_jaw_top = jaw_height - p["seat_riser_mm"] - bar / 2 - hub_r
    _agree(plan, "seat_jaw_top_mm", seat_jaw_top)
    if p["parallel_thickness_mm"] >= bar:
        raise ValueError(
            "the parallel is as wide as the bar: the jaws would close on it"
        )
    if faced - overhang < max(grip_min, bar):
        raise ValueError("the jaws grip too little of the blank in the seat setup")
    station = -g["apex_z"]  # the rod's axis from the apex
    if station + d_r / 2 + CENTRE_DRILL["body_mm"] / 2 >= overhang:
        raise ValueError("the seat is not in the overhang: the tools reach the jaws")
    seat_frame = _frame([0.0, hub_r, g["apex_z"]], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0])
    sx, sy, sz = _to(seat_frame, [0.0, hub_r, 0.0])
    if not (
        math.isclose(sx, station, abs_tol=1e-6)
        and math.isclose(sy, 0.0, abs_tol=1e-9)
        and math.isclose(sz, 0.0, abs_tol=1e-9)
    ):
        raise ValueError(
            "the seat frame does not put the seat on the crest at its station"
        )
    seat_xy = [_r(sx), _r(sy)]
    seat_lo, seat_hi = g["seat_dia"]
    if not seat_lo <= d_r <= seat_hi:
        raise ValueError(
            f"the reamer's Ø{d_r} is outside the seat's band {g['seat_dia']}"
        )
    rod_lo, rod_hi = p["rod_stock_min_mm"], p["rod_stock_max_mm"]
    bond_lo, bond_hi = g["bond_clearance"]
    if d_r - rod_hi < bond_lo - 1e-6 or d_r - rod_lo > bond_hi + 1e-6:
        raise ValueError(
            "the reamed seat on the rod as supplied is outside the bond's clearance"
        )
    if d_d >= rod_lo:
        raise ValueError("the D drill's hole would let the rod past the reamer's lead")
    _agree(plan, "rod_piece_mm", g["rod_len"] + g["floor_past"])
    chamfer = float(
        _shop_equipment.merge([_cam_programs.CNC_EQUIPMENT_PATH])["cnc"][
            "ream-full-diameter"
        ]["chamfer_length_mm"][
            next(t["ref"] for t in plan["tools"] if t["id"] == "reamer")
        ]
    )
    ream_z = -(hub_r + g["floor_past"])
    ream_tip = ream_z - chamfer
    drill_corner = ream_tip - p["seat_drill_past_ream_mm"]
    drill_tip = drill_corner - _point(d_d)
    cam_nc.ream_end_face_clear("reamer", ream_tip, drill_corner, -math.inf, -math.inf)
    bore_r = g["bore_dia"][0] / 2
    corner_past = -drill_corner - hub_r
    if math.hypot(d_d / 2, corner_past) > bore_r - p["bore_clear_mm"]:
        raise ValueError("the D drill's corner reaches past the bore's least radius")
    if -drill_tip - hub_r >= bore_r:
        raise ValueError("the D drill's point reaches past the bore's least radius")
    _agree(plan, "seat_ream_z_mm", -ream_z)
    _agree(plan, "seat_ream_tip_mm", -ream_tip)
    _agree(plan, "seat_drill_corner_mm", -drill_corner)
    _agree(plan, "seat_drill_tip_mm", -drill_tip)
    _agree(plan, "seat_station_mm", station)
    seat_spot_z = -_spot_depth(p["seat_spot_dia_mm"])
    if not p["seat_spot_dia_mm"] < d_d:
        raise ValueError("the seat's spot is not under the D drill")
    parallel_top = -(hub_r + bar / 2)
    _agree(plan, "seat_tip_height_mm", drill_tip - parallel_top)
    seat_clear = seat_jaw_top + CLEAR_MM

    # --- The bore (dt-pinion-lever-03-bore). The barrel stands face B up
    # between the jaws, the rod along the gap on a parallel on edge, its
    # bottom on the parallel's top; Z0 face B.
    bore_frame = _frame([0.0, 0.0, g["mouth_z"]], [-1.0, 0.0, 0.0], [0.0, 0.0, 1.0])
    bore_par_top = -(g["mouth_z"] + rod_hi / 2)
    bore_jaw_top = bore_par_top + jaw_height - p["bore_parallel_mm"]
    rim_z = g["apex_z"] + sag - g["mouth_z"]
    if bore_jaw_top >= 0.0:
        raise ValueError("the jaws stand over face B: the holders would reach them")
    if bore_jaw_top - rim_z < grip_min:
        raise ValueError(
            "the jaws grip too little of the barrel's O.D. in the bore setup"
        )
    _agree(plan, "bore_jaw_top_mm", -bore_jaw_top)
    par_from = p["bore_parallel_from_axis_mm"]
    if par_from <= hub_r:
        raise ValueError("the bore setup's parallel reaches under the barrel")
    floor = g["bore_depth"]
    bore_lo, bore_hi = g["bore_dia"]
    if not bore_lo - 1e-6 <= d_f <= bore_hi + 1e-6:
        raise ValueError("drill-f: not inside the bore's band")
    if not d_hss < d_f:
        raise ValueError("bore: expected the floor's end mill under the F drill")
    floor_dia = p["floor_dia_mm"]
    if not bore_lo + 1e-6 < floor_dia < bore_hi - 1e-6:
        raise ValueError("process.floor_dia_mm: not inside the bore's band")
    floor_r = (floor_dia - d_hss) / 2
    bore_tip = -(floor - p["drill_short_mm"])
    if -bore_tip - _point(d_f) <= 0.0:
        raise ValueError("the F drill's full diameter does not enter the bore")
    _agree(plan, "drill_tip_mm", -bore_tip)
    bore_spot_z = -_spot_depth(p["bore_spot_dia_mm"])
    bore_xy = [0.0, 0.0]
    bore_clear = CLEAR_MM

    speeds = {
        name: _speed(plan, shop, name)
        for name in (
            "crown rings",
            "seat spot",
            "seat drill",
            "seat ream",
            "bore spot",
            "bore drill",
            "bore floor",
        )
    }
    seat_lines = {
        "seat_spot": _hole(seat_xy, seat_spot_z, seat_clear),
        "seat_drill": _hole(seat_xy, drill_tip, seat_clear),
        "seat_ream": _hole(seat_xy, ream_tip, seat_clear, out="G1"),
    }
    floor_z = -floor
    bore_lines = {
        "bore_spot": _hole(bore_xy, bore_spot_z, bore_clear),
        "bore_drill": _hole(bore_xy, bore_tip, bore_clear),
        "bore_floor": [
            f"G0 Z{bore_clear:.3f}",
            "G0 X0.000 Y0.000",
            f"G0 Z{SAFE_MM:.3f}",
            f"G1 Z{_r(floor_z):.3f} F{{plunge}}",
            f"G1 X{_r(floor_r):.3f} F{{plunge}}",
            # Clockwise round the bore (the wall outside the cutter):
            # conventional under M3.
            f"G2 X{_r(floor_r):.3f} Y0.000 I{_r(-floor_r):.3f} J0.000 F{{plunge}}",
            "G1 X0.000 F{plunge}",
            f"G1 Z{SAFE_MM:.3f} F{{plunge}}",
            f"G0 Z{bore_clear:.3f}",
        ],
    }
    lines.update(seat_lines)
    lines.update(bore_lines)

    tools = plan["tools"]
    names = {t["id"]: t["name"] for t in tools if t["id"] in CAM_TOOLS}
    order = [t["id"] for t in tools if t["id"] in CAM_TOOLS]
    if sorted(order) != sorted(CAM_TOOLS):
        raise ValueError(f"plan tools {order}, the recipe runs {CAM_TOOLS}")
    tn = {tool: k + 1 for k, tool in enumerate(order)}

    stocks = {
        "crown": ((-bar / 2, bar / 2), (-bar / 2, bar / 2), (-faced, 0.0)),
        "seat": ((0.0, turned), (-hub_r, hub_r), (-2 * hub_r, 0.0)),
        "bore": ((-hub_r, hub_r), (-hub_r, hub_r), (-g["overall"], 0.0)),
    }

    def job(tool, frame, shape, dia, cut, ops, flutes=None, tip=None, plunge=None):
        rpm, feed = speeds[cut]
        return {
            "tool": tool,
            "frame": frame,
            "label": f"{frame} {tool}",
            "stock": stocks[frame],
            "shape": shape,
            "dia": dia,
            "rpm": rpm,
            "feed": feed,
            "plunge": plunge if plunge is not None else feed,
            "flutes": flutes,
            "tip_angle": tip,
            "ops": [[key, label, lines[key]] for key, label in ops],
        }

    jobs = [
        job(
            "ball",
            "crown",
            "ballend",
            2 * rb,
            "crown rings",
            [
                ("crown_rough", "rough the crown"),
                ("crown_semi", "crown semi-finish"),
                ("crown_finish", "crown finish"),
            ],
            flutes=2,
            plunge=p["plunge_feed_per_min_mm"],
        ),
        job(
            "spot",
            "seat",
            "drill",
            CENTRE_DRILL["body_mm"],
            "seat spot",
            [("seat_spot", "spot the seat")],
            tip=CENTRE_DRILL["point_deg"],
        ),
        job(
            "drill-d",
            "seat",
            "drill",
            d_d,
            "seat drill",
            [("seat_drill", "drill the seat D")],
            tip=DRILL_POINT_DEG,
        ),
        job(
            "reamer",
            "seat",
            "endmill",
            d_r,
            "seat ream",
            [("seat_ream", "ream the seat .2510")],
            flutes=6,
        ),
        job(
            "spot",
            "bore",
            "drill",
            CENTRE_DRILL["body_mm"],
            "bore spot",
            [("bore_spot", "spot the bore")],
            tip=CENTRE_DRILL["point_deg"],
        ),
        job(
            "drill-f",
            "bore",
            "drill",
            d_f,
            "bore drill",
            [("bore_drill", "drill the bore F")],
            tip=DRILL_POINT_DEG,
        ),
        job(
            "em-hss",
            "bore",
            "endmill",
            d_hss,
            "bore floor",
            [("bore_floor", "flatten the bore's floor")],
            flutes=2,
        ),
    ]

    # Keep-outs (a flat cutter's point in one is a gouge; the ball's rings
    # are checked against the sphere by test_dt_pinion_lever_process.py).
    jaw_w = p["vise_jaw_width_mm"]
    crown_boxes = [
        _box(
            "fixed jaw",
            (-jaw_w / 2, jaw_w / 2),
            (bar / 2, bar / 2 + JAW_DEPTH_MM),
            crown_jaw_top,
        ),
        _box(
            "moving jaw",
            (-jaw_w / 2, jaw_w / 2),
            (-bar / 2 - JAW_DEPTH_MM, -bar / 2),
            crown_jaw_top,
        ),
    ]
    crown_circles = [
        {
            "name": "the blank's 5/8 part",
            "centre": [0.0, 0.0],
            "radius": _r(bar / 2),
            "z_top": _r(-turned),
            "z_bottom": _r(-faced),
        },
    ]
    jaw_x = (overhang, overhang + jaw_w)
    par_x = (overhang, overhang + p["parallel_length_mm"])
    half_par = p["parallel_thickness_mm"] / 2
    bar_top = bar / 2 - hub_r
    seat_boxes = [
        _box("moving jaw", jaw_x, (-bar / 2 - JAW_DEPTH_MM, -bar / 2), seat_jaw_top),
        _box("fixed jaw", jaw_x, (bar / 2, bar / 2 + JAW_DEPTH_MM), seat_jaw_top),
        _box("parallel", par_x, (-half_par, half_par), parallel_top),
        _box("blank's bar end", (turned, faced), (-bar / 2, bar / 2), bar_top),
        _box("spacer", (par_x[1] - SPACER_MM, par_x[1]), (-bar / 2, bar / 2), bar_top),
    ]
    inset = p["bore_jaw_inset_mm"]
    bjaw_x = (-inset, jaw_w - inset)
    bpar_x = (par_from, par_from + p["parallel_length_mm"])
    rod_r = rod_hi / 2
    bore_boxes = [
        _box("fixed jaw", bjaw_x, (hub_r, hub_r + JAW_DEPTH_MM), bore_jaw_top),
        _box("moving jaw", bjaw_x, (-hub_r - JAW_DEPTH_MM, -hub_r), bore_jaw_top),
        _box("parallel", bpar_x, (-half_par, half_par), bore_par_top),
        _box(
            "the grip rod",
            (hub_r, g["rod_len"]),
            (-rod_r, rod_r),
            -g["mouth_z"] + rod_r,
        ),
    ]

    crown_prog, seat_prog, bore_prog = (name for name, _ops in PROGRAMS)
    expect: list[list[Any]] = [
        [
            crown_prog,
            "tool_changes",
            {"z_top": 0.0, "tools": [tn["ball"]], "loads_first": True},
        ],
        [crown_prog, "spindle", {"rpm": [[speeds["crown rings"][0]]]}],
        [crown_prog, "pauses", {"z_top": 0.0, "count": 0}],
        [crown_prog, "depth", {"z_min": _r(crown_low)}],
        [crown_prog, "rapids_clear", {"z_top": 0.0}],
        [crown_prog, "air_feed", {"z_top": 0.0}],
        [
            crown_prog,
            "keep_out",
            {"radius": rb, "boxes": crown_boxes, "circles": crown_circles},
        ],
        [
            crown_prog,
            "arcs",
            {
                "z_top": 0.0,
                "centres": [[0.0, 0.0]],
                "part": "inside",
                "cut": "conventional",
            },
        ],
        [
            seat_prog,
            "tool_changes",
            {
                "z_top": seat_jaw_top,
                "tools": [tn["spot"], tn["drill-d"], tn["reamer"]],
                "loads_first": True,
            },
        ],
        [
            seat_prog,
            "spindle",
            {
                "rpm": [
                    [speeds["seat spot"][0]],
                    [speeds["seat drill"][0]],
                    [speeds["seat ream"][0]],
                ]
            },
        ],
        [seat_prog, "pauses", {"z_top": seat_jaw_top, "count": 0}],
        [seat_prog, "depth", {"z_min": _r(drill_tip)}],
        [
            bore_prog,
            "tool_changes",
            {
                "z_top": 0.0,
                "tools": [tn["spot"], tn["drill-f"], tn["em-hss"]],
                "loads_first": True,
            },
        ],
        [
            bore_prog,
            "spindle",
            {
                "rpm": [
                    [speeds["bore spot"][0]],
                    [speeds["bore drill"][0]],
                    [speeds["bore floor"][0]],
                ]
            },
        ],
        [bore_prog, "pauses", {"z_top": 0.0, "count": 0}],
        [bore_prog, "depth", {"z_min": _r(floor_z)}],
    ]
    for k, (bottom, cutter) in enumerate(
        ((seat_spot_z, CENTRE_DRILL["body_mm"]), (drill_tip, d_d), (ream_tip, d_r))
    ):
        expect += [
            [
                f"{seat_prog}@{k}",
                "holes",
                {"centres": [seat_xy], "z_bottom": _r(bottom)},
            ],
            [
                f"{seat_prog}@{k}",
                "rapids_clear",
                {"z_top": 0.0, "open_holes": [seat_xy]},
            ],
            [f"{seat_prog}@{k}", "vertical_below_top", {"z_top": 0.0}],
            [f"{seat_prog}@{k}", "air_feed", {"z_top": 0.0}],
            [
                f"{seat_prog}@{k}",
                "keep_out",
                {"radius": cutter / 2, "boxes": seat_boxes},
            ],
        ]
    # The reamer feeds out of the seat (a rapid out scores it).
    expect.append([f"{seat_prog}@2", "feed_out", {"z_top": 0.0}])
    for k, (bottom, cutter) in enumerate(
        ((bore_spot_z, CENTRE_DRILL["body_mm"]), (bore_tip, d_f), (floor_z, d_hss))
    ):
        expect += [
            [
                f"{bore_prog}@{k}",
                "holes",
                {"centres": [bore_xy], "z_bottom": _r(bottom)},
            ],
            [
                f"{bore_prog}@{k}",
                "rapids_clear",
                {"z_top": 0.0, "open_holes": [bore_xy]},
            ],
            [f"{bore_prog}@{k}", "air_feed", {"z_top": 0.0}],
            [
                f"{bore_prog}@{k}",
                "keep_out",
                {"radius": cutter / 2, "boxes": bore_boxes},
            ],
        ]
    for k in range(2):
        expect.append([f"{bore_prog}@{k}", "vertical_below_top", {"z_top": 0.0}])
    expect += [
        [f"{bore_prog}@2", "feed_out", {"z_top": 0.0}],
        [
            f"{bore_prog}@2",
            "arcs",
            {
                "z_top": 0.0,
                "centres": [bore_xy],
                "part": "outside",
                "cut": "conventional",
            },
        ],
    ]

    import _cam_fixtures

    _cam_fixtures.append_fixtures(
        expect,
        programs=PROGRAMS,
        plan=plan,
        shop=shop,
        numbers=tn,
        jobs=jobs,
    )
    return {
        "stem": STEM,
        "step": step_path,
        "comment": COMMENT,
        "frames": {
            "crown": _frame([0.0, 0.0, g["apex_z"]], [1.0, 0.0, 0.0], [0.0, 0.0, -1.0]),
            "seat": seat_frame,
            "bore": bore_frame,
        },
        "names": names,
        "numbers": tn,
        "jobs": jobs,
        "expect": expect,
        "geometry": g,
        "cutters": {
            "rb": rb,
            "drill_d": d_d,
            "reamer": d_r,
            "drill_f": d_f,
            "hss": d_hss,
        },
        "rings": rings,
        "crown": {
            "a_max": a_max,
            "sag": sag,
            "offsets": offsets,
            "low": crown_low,
            "jaw_top": crown_jaw_top,
        },
        "seat": {
            "xy": seat_xy,
            "spot": seat_spot_z,
            "ream_z": ream_z,
            "ream_tip": ream_tip,
            "drill_corner": drill_corner,
            "drill_tip": drill_tip,
            "jaw_top": seat_jaw_top,
        },
        "bore": {
            "spot": bore_spot_z,
            "drill_tip": bore_tip,
            "floor": floor_z,
            "floor_r": floor_r,
            "jaw_top": bore_jaw_top,
            "parallel_top": bore_par_top,
        },
    }


def expectations(ctx: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    """(program, ``_gcode.check_<name>``, kwargs) for every posted file."""
    return [(program, check, kwargs) for program, check, kwargs in ctx["expect"]]


def build(ctx: dict[str, Any], rt: Any) -> dict[str, Any]:
    """Runs inside freecadcmd with ``rt`` = ``_freecad_cam_runtime``. One Job per
    section; returns {"ops": {operation key: operation}}."""
    doc = rt.document()
    models = {
        key: rt.import_step(
            doc,
            f"Pinion engage lever {key}",
            ctx["step"],
            frame["origin"],
            frame["axes"],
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
            flutes=section["flutes"],
            tip_angle=section["tip_angle"],
        )
        for key, label, lines in section["ops"]:
            ops[key] = rt.custom(target, tc, label, lines)
    rt.generate(doc)
    return {"ops": ops}
