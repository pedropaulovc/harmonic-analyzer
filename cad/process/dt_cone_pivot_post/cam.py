"""FreeCAD CAM recipe for MHA-DT-05, the cone pivot post (built up).

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. The post's sizes come
from the feature export (the head and body, the cross-bore and the sockets
with their floors, the sleeve's and the plugs' lengths, the boss and pad
faces, both bores and the mounting holes with their counterbores); the
aim of the crank-to-journal separation, the helix pitch, the facing step,
the pecks, the runs past the far faces and the feeds from ``plan.toml``
``[parameters]`` and ``milling_cuts``; cutter, drill and reamer diameters,
speeds and feeds from the shop (``shop/``), the vise from its record. Every
path is written here (``rt.custom``): straight lines, full circles and
helices a recipe can state exactly. Typed here, because no record carries
them: the 1/8 in spot drill's 90° point (its record names it, not as a
number), the twist drills' 118° point, how far a facing circle runs past
the end it faces, the safe and clearance heights and the vise jaws' depth
(keep-out shapes only).

Route (plan text in ``plan.toml``): the body is turned on the lathe with a
Ø.50 centre spigot at each end. Hold 1, the body between the BS-0's centres
(the carrier on the foot spigot), each index a worm-plate crank the same
way: dt-cone-pivot-post-01-cross-bore helixes the Ø.862 cross-bore's first
half from above (0°); 12° on, dt-cone-pivot-post-02-socket the first Ø.685
socket to its flat floor; 168° on, 01 again for the cross-bore's second half;
12° on, 02 again for the second socket. The sleeve and both plugs are then
turned to the holes and bonded. Hold 2, between centres again with the
sleeve set upright: dt-cone-pivot-post-03-crank faces the S end, spots,
drills and reams the crank bore through the sleeve (0°); 12° on,
dt-cone-pivot-post-05-pad-face the first pad; 168° on,
dt-cone-pivot-post-04-north-face the N end; 12° on, 05 again for the second
pad and dt-cone-pivot-post-06-journal the journal bore through both pads.
With the spigots off, the post stands upright in the vise:
dt-cone-pivot-post-07-counterbores helixes both counterbores, the jaws on the
body's lowest 1.77; then, the foot lifted onto two thin parallels and each
hole's X0 Y0 picked up on its counterbore, dt-cone-pivot-post-08-mount-holes
(run once for each hole) spots its floor and drills it right through, its
full diameter ``process.m_past_in`` past the foot (11.97 drill diameters in
one hole: pecks of ``process.m_peck_mm`` at the deep-hole speed and feed,
delegated ruling Q77's precedent).

Work frames (G55 on the dividing head, G54 on the vise):
- Dividing head (01-06), G55: X0 the cone axis on the post's axis, +X along
  the post toward the top face (the tailstock); Y0 and Z0 the post's axis,
  +Z up. The index turns the post about X: 0° has the cross-bore's first side
  (the crank boss's S end in hold 2) up, 12° the first socket (pad), 180° the
  cross-bore's second side (the N end), 192° the second socket (pad).
- Vise, upright (07), G54: X0 Y0 the post's axis, +X along the jaws toward the
  crank boss's S end; Z0 the top face.
- Vise, upright on thin parallels (08), G54: X0 Y0 one hole's counterbore centre
  (+Y away from the post's axis), +X along the jaws; Z0 the top face.

The crank axis is cut at the separation's middle above the cone axis
(``process.separation_aim_in``), not at the model's 3.194, which is the
separation's lower limit.

Toolpath rules (owner rulings 2026-11-16): plunges beside the stock or in
air at the cutting feed, real G0 above the stock. Every helix is a G2 inside
its hole (conventional with M3); every facing circle a G3 round the end it
faces, entered from air beside it. Reamers feed in and out, spindle running.
"""

from __future__ import annotations

import math
import re
from typing import Any

STEM = "dt_cone_pivot_post"
COMMENT = "MHA-DT-05 cone pivot post"
# Programs in order, each listing its operation keys, one section per group
# (a FreeCAD Job), joined at M6 tool changes.
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("dt-cone-pivot-post-01-cross-bore", (("cross_bore",),)),
    ("dt-cone-pivot-post-02-socket", (("socket",),)),
    (
        "dt-cone-pivot-post-03-crank",
        (("south_face",), ("crank_spot",), ("crank_drill",), ("crank_ream",)),
    ),
    ("dt-cone-pivot-post-04-north-face", (("north_face",),)),
    ("dt-cone-pivot-post-05-pad-face", (("pad_face",),)),
    (
        "dt-cone-pivot-post-06-journal",
        (("journal_spot",), ("journal_drill",), ("journal_ream",)),
    ),
    (
        "dt-cone-pivot-post-07-counterbores",
        (("counterbores",),),
    ),
    ("dt-cone-pivot-post-08-mount-holes", (("mount_spot",), ("mount_drill",))),
)
# Every program loads its own first tool (M6, the tool setter).
LOAD_FIRST_TOOL = tuple(name for name, _ops in PROGRAMS)
# The dividing-head zeros are off the vise (standing "A zero off the vise",
# owner 2026-12-19): each of those sections cuts in G55, then selects G54
# again for the next M6, whose Measure tool checks G54's setter reference
# (the plan takes it back on G54 before each file runs).
WORK_OFFSETS = dict.fromkeys(
    (
        "cross_bore", "socket", "south_face", "crank_spot", "crank_drill", "crank_ream",
        "north_face", "pad_face", "journal_spot", "journal_drill", "journal_ream",
    ),
    "G55",
)
# Rule T-grip (owner ruling 2026-12-12, cnc.toml cnc.vise-grip): a vise
# setup off the rule's parallel fails the post (cam_nc.grip_report).
ENFORCE_GRIP = True
# The plan's tools the mill runs, numbered by their places in the plan's tool
# list among these (the lathe tools, the gauges and the bench tools are not).
CAM_TOOLS = ("endmill-1-2", "endmill-carbide-3fl-1-4", "spot", "drill-27-64", "reamer-4385", "drill-m-taper-length")
IN = 25.4
# The 1/8 in spot drill's point (shop spot-drill-carbide-1-8: "90°").
SPOT_DEG = 90.0
# Jobber and taper-length drills' point (the shop records give the diameter).
DRILL_POINT_DEG = 118.0
# A facing circle's flat end (the end mill's end inside its corner chamfer,
# _cam_face.corner_mm) runs this far past the end it faces, and still
# covers the end's centre.
FACE_OVER_MM = 0.5
# Plunges and drill R planes start this far above the stock top.
SAFE_MM = 1.0
# Moves between cuts run this far above the work's highest point (or the jaw
# tops).
CLEAR_MM = 5.0
# Rapid re-entry into a pecked hole stops this far above the last peck.
PECK_REENTRY_MM = 0.5
# Keep-outs: each vise jaw's depth outward from the face it grips.
JAW_DEPTH_MM = IN
# A plan number the recipe recomputes must agree to this (its rounding).
PLAN_TOL_MM = 0.01
# A Hole Wizard counterbore's Ø is a clearance pocket on the inch .XX grade,
# ±.01 about its printed size (drawing guidelines rule 3,
# cad/scripts/_wizard_pocket_band.py); the export carries the .XXX band.
WIZARD_POCKET_BAND_MM = 0.01 * IN
# The M drill through 12 diameters (the plan's [parameters] note; delegated
# ruling (Main) 2026-12-09: owner question timed out, default (B) applied,
# owner may reverse; no owner precedent (follows delegated ruling Q77); #2144): the shop setting less the Irwin
# "Metal Drilling" deep-hole table's deepest row, speed 40 % and feed per
# rev 20 % less, the rpm set to the nearest 10; pecks of one diameter at most.
DEEP_SPEED = 0.6
DEEP_FEED_PER_REV = 0.8
# The thin parallels under the foot (fixtures.parallels-lms-1232).
PARALLEL_THICK_MM = IN / 8


def _in_wcs(key: str, lines: list[str]) -> list[str]:
    """Section ``key``'s ``lines``: a dividing-head section in its
    :data:`WORK_OFFSETS` offset, then back to G54 for the M6 after it."""
    if key not in WORK_OFFSETS:
        return lines
    return [WORK_OFFSETS[key], *lines, "G54"]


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
    """Field ``key`` of the plan's milling cut ``name``."""
    return _resolve(plan, _op_with_cut(plan, name)[1][key], f"'{name}' {key}")


def _setting(plan: dict[str, Any], shop: dict[str, Any], cut: str) -> tuple[float, float]:
    """(rpm, mm/min) of the shop setting the operation holding ``cut`` names:
    an end mill's chip load × flutes × rpm, a drill's or reamer's stated feed.
    A cut that states its own rpm and feed must state the setting's."""
    op, record_cut = _op_with_cut(plan, cut)
    record = shop["settings"][op["settings"]]
    rpm = float(record["rpm"])
    if "chip_load_mm_per_tooth" in record:
        feed = record["chip_load_mm_per_tooth"] * record["flutes"] * rpm
    else:
        match = re.fullmatch(r"([\d.]+) in/min", record["feed"])
        if not match:
            raise ValueError(f"setting {op['settings']}: feed {record['feed']!r} is not 'n in/min'")
        feed = float(match.group(1)) * IN
    if "rpm" in record_cut and not math.isclose(_cut(plan, cut, "rpm"), rpm):
        raise ValueError(f"'{cut}' rpm is not its setting's {rpm:g}")
    if "feed_mm_min" in record_cut and not math.isclose(_cut(plan, cut, "feed_mm_min"), feed, abs_tol=0.01):
        raise ValueError(f"'{cut}' feed_mm_min is not its setting's {feed:.2f}")
    return rpm, feed


def _shop_tool(plan: dict[str, Any], shop: dict[str, Any], tool: str) -> dict[str, Any]:
    ref = next(t["ref"] for t in plan["tools"] if t["id"] == tool)
    return shop["tools"][ref]


def _r(value: float) -> float:
    """A coordinate as the post prints it (3 places)."""
    return round(value + 0.0, 3)


def _box(name: str, x: tuple[float, float], y: tuple[float, float], z_top: float) -> dict[str, Any]:
    return {"name": name, "x": [x[0], x[1]], "y": [y[0], y[1]], "z_top": z_top}


def _agree(plan: dict[str, Any], key: str, value: float) -> None:
    """A plan parameter the recipe recomputes from the export and the shop
    (an ``_in`` key is compared in millimetres)."""
    stated = plan["parameters"][key] * (IN if key.endswith("_in") else 1.0)
    if not math.isclose(stated, value, abs_tol=PLAN_TOL_MM):
        raise ValueError(f"process.{key} {plan['parameters'][key]:g}, the recipe computes {value:.4f} mm")


def _point(dia: float, deg: float = DRILL_POINT_DEG) -> float:
    """A drill's point length."""
    return dia / 2 / math.tan(math.radians(deg / 2))


def _mid(band: list[float]) -> float:
    return (band[0] + band[1]) / 2


def _helix(
    centre: tuple[float, float], radius: float, top: float, bottom: float, pitch: float, safe: float, clear: float
) -> list[str]:
    """Down a G2 helix of ``radius`` about ``centre`` from ``top`` to ``bottom``
    in whole turns no deeper than ``pitch``, one level turn there, then to the
    centre and out. The cutter is fed down to ``top`` from the R plane
    ``safe`` beside the hole's axis."""
    cx, cy = centre
    sx = _r(cx + radius)
    turns = math.ceil((top - bottom) / pitch - 1e-9)
    step = (top - bottom) / turns
    lines = [
        f"G0 Z{_r(clear):.3f}",
        f"G0 X{sx:.3f} Y{_r(cy):.3f}",
        f"G0 Z{_r(safe):.3f}",
        f"G1 Z{_r(top):.3f} F{{feed}}",
    ]
    for k in range(1, turns + 1):
        lines.append(f"G2 X{sx:.3f} Y{_r(cy):.3f} I{_r(-radius):.3f} J0.000 Z{_r(top - k * step):.3f}")
    return lines + [
        f"G2 X{sx:.3f} Y{_r(cy):.3f} I{_r(-radius):.3f} J0.000",
        f"G1 X{_r(cx):.3f} Y{_r(cy):.3f}",
        f"G0 Z{_r(clear):.3f}",
    ]


def _face(
    centre: tuple[float, float], radius: float, levels: list[float], entry: float, safe: float, clear: float
) -> list[str]:
    """An end faced in ``levels`` (highest first): at each, fed down in air
    ``entry`` on -Y of the end's centre, in to the circle of ``radius``, one
    G3 circle round it, back out to the entry and up."""
    cx, cy = centre
    ex, ey = _r(cx), _r(cy - entry)
    sx, sy = _r(cx), _r(cy - radius)
    lines = [f"G0 Z{_r(clear):.3f}", f"G0 X{ex:.3f} Y{ey:.3f}"]
    for z in levels:
        lines += [
            f"G0 Z{_r(safe):.3f}",
            f"G1 Z{_r(z):.3f} F{{feed}}",
            f"G1 X{sx:.3f} Y{sy:.3f}",
            f"G3 X{sx:.3f} Y{sy:.3f} I0.000 J{_r(radius):.3f}",
            f"G1 X{ex:.3f} Y{ey:.3f}",
        ]
    return lines + [f"G0 Z{_r(clear):.3f}"]


def _spot(xy: tuple[float, float], z: float, safe: float, clear: float) -> list[str]:
    return [
        f"G0 Z{_r(clear):.3f}",
        f"G0 X{_r(xy[0]):.3f} Y{_r(xy[1]):.3f}",
        f"G0 Z{_r(safe):.3f}",
        f"G1 Z{_r(z):.3f} F{{feed}}",
        f"G0 Z{_r(safe):.3f}",
    ]


def _pecked(xy: tuple[float, float], start: float, tip: float, peck: float, safe: float) -> list[str]:
    """Drill from ``start`` (the face it enters) to ``tip`` in pecks of
    ``peck``, each with a full retract to the R plane ``safe`` and a rapid
    back to just above the last peck."""
    depths = []
    depth = start
    while depth - peck > tip + 1e-6:
        depth -= peck
        depths.append(_r(depth))
    depths.append(_r(tip))
    lines = [f"G0 X{_r(xy[0]):.3f} Y{_r(xy[1]):.3f}", f"G0 Z{_r(safe):.3f}"]
    previous = None
    for z in depths:
        if previous is not None:
            lines += [f"G0 Z{_r(safe):.3f}", f"G0 Z{_r(previous + PECK_REENTRY_MM):.3f}"]
        lines.append(f"G1 Z{z:.3f} F{{feed}}")
        previous = z
    return lines + [f"G0 Z{_r(safe):.3f}"]


def _ream(xy: tuple[float, float], tip: float, safe: float) -> list[str]:
    """Fed in to ``tip`` and fed back out to the R plane, spindle running."""
    return [
        f"G0 X{_r(xy[0]):.3f} Y{_r(xy[1]):.3f}",
        f"G0 Z{_r(safe):.3f}",
        f"G1 Z{_r(tip):.3f} F{{feed}}",
        f"G1 Z{_r(safe):.3f} F{{feed}}",
    ]


def _geometry(features: dict[str, Any]) -> dict[str, Any]:
    """The post as the route assumes it: its axis model Y from the foot face
    at Y0; the crank axis along model Z and the cone axis tilted toward +X by
    the land angle, both on the post's axis; the mounting holes along -Y at
    ±X in the Z0 plane from the top face."""
    f = features["features"]
    body, head, crank, cone = f["body"], f["head"], f["crank_boss"], f["cone_boss"]
    bore, journal = f["crank_bore"], f["journal_bore"]
    faces, pad = f["crank_boss_faces"], f["cone_boss_north_face"]
    frames = features["frames"]
    if f["foot_seat"]["plane"] != {"frame": "model", "axis": "y", "value": 0.0}:
        raise ValueError("foot_seat: expected the model Y0 plane")
    for name, item in (("body", body), ("head", head)):
        if item["frame"] != "body_axis" or item["axis"] != [0.0, 0.0, 1.0]:
            raise ValueError(f"{name}: expected on the post's axis")
    if frames["body_axis"]["z"] != [0.0, 1.0, 0.0] or frames["body_axis"]["origin"] != [0.0, 0.0, 0.0]:
        raise ValueError("body_axis: expected model +Y from the foot")
    height = body["height_nominal"]
    if not math.isclose(head["at"][2] + head["length_nominal"], height, abs_tol=1e-6):
        raise ValueError("head: expected to end at the top face")
    if bore["axis"] != [0.0, 0.0, 1.0] or bore["at"][0] != 0.0 or bore["at"][2] != 0.0 or not bore["thru"]:
        raise ValueError("crank_bore: expected through along model Z on the post's axis")
    crank_y = bore["at"][1]
    if frames["crank_axis"]["origin"] != [0.0, crank_y, 0.0] or frames["crank_axis"]["z"] != [0.0, 0.0, 1.0]:
        raise ValueError("crank_axis: expected the crank bore's axis")
    if journal["at"][0] != 0.0 or journal["at"][2] != 0.0 or not journal["thru"]:
        raise ValueError("journal_bore: expected through, on the post's axis")
    cone_y = journal["at"][1]
    axis = journal["axis"]
    if axis[1] != 0.0 or axis[0] <= 0.0:
        raise ValueError("journal_bore: expected square to the post, tilted toward +X")
    if frames["cone_axis"]["origin"] != [0.0, cone_y, 0.0] or frames["cone_axis"]["z"] != axis:
        raise ValueError("cone_axis: expected the journal bore's axis")
    land = math.degrees(math.atan2(axis[0], axis[2]))
    if not math.isclose(land, bore["land_angle_nominal_deg"], abs_tol=1e-6):
        raise ValueError(f"the journal bore is {land:.4f}° from the crank, not {bore['land_angle_nominal_deg']}°")
    north = -crank["at"][2]
    south = crank["at"][2] + crank["length_nominal"]
    if not math.isclose(north, faces["station_nominal"], abs_tol=1e-6):
        raise ValueError("crank_boss: its N end is not crank_boss_faces' station")
    if not math.isclose(north + south, faces["length_nominal"], abs_tol=1e-6):
        raise ValueError("crank_boss: its length is not crank_boss_faces' length")
    pad_face = pad["station_nominal"]
    if not math.isclose(-cone["at"][2], pad_face, abs_tol=1e-6) or not math.isclose(
        cone["length_nominal"], pad["length_nominal"], abs_tol=1e-6
    ):
        raise ValueError("cone_boss: expected its pads at cone_boss_north_face's station, symmetric")
    mounts = []
    for name in ("mount_west", "mount_east"):
        hole = f[name]
        if hole["axis"] != [0.0, -1.0, 0.0] or hole["at"][1] != height or hole["at"][2] != 0.0 or not hole["thru"]:
            raise ValueError(f"{name}: expected down from the top face, in the model Z0 plane")
        if not math.isclose(hole["at"][0], hole["station_nominal"], abs_tol=1e-6):
            raise ValueError(f"{name}: expected at its station")
        mounts.append(hole["at"][0])
    cbores = [f["mount_west_counterbore"], f["mount_east_counterbore"]]
    if cbores[0]["dia"] != cbores[1]["dia"] or cbores[0]["depth"] != cbores[1]["depth"]:
        raise ValueError("the two counterbores differ")
    if f["mount_west"]["dia"] != f["mount_east"]["dia"]:
        raise ValueError("the two mounting holes differ")
    return {
        "height": height,
        "body_r": body["nominal_dia"] / 2,
        "body_r_max": body["dia"][1] / 2,
        "head_r_min": head["dia"][0] / 2,
        "head_r_max": head["dia"][1] / 2,
        "head_from": head["at"][2],
        "crank_y": crank_y,
        "cone_y": cone_y,
        "land": land,
        "separation": bore["separation"],
        "north": north,
        "south": south,
        "pad_face": pad_face,
        "pad_station": pad["station"],
        "pad_length": pad["length"],
        "cross_bore": crank["cross_bore_dia"],
        "sleeve_r": crank["nominal_dia"] / 2,
        "sleeve_length": crank["sleeve_length"],
        "socket": cone["socket_dia"],
        "socket_floor": cone["socket_floor_nominal"],
        "socket_floor_max": cone["socket_floor"][1],
        "plug_r": cone["nominal_dia"] / 2,
        "plug_length_max": cone["plug_length"][1],
        "bore_dia": bore["dia"],
        "journal_dia": journal["dia"],
        "mounts": mounts,
        "mount_dia": f["mount_east"]["dia"],
        "cbore_dia": cbores[0]["dia"],
        "cbore_depth": cbores[0]["depth"],
    }


def context(features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str) -> dict[str, Any]:
    g = _geometry(features)
    p = plan["parameters"]
    height, cone_y = g["height"], g["cone_y"]

    # The post's stations along the hold's X from the cone axis.
    _agree(plan, "journal_height_in", cone_y)
    top_x = height - cone_y
    foot_x = -cone_y
    _agree(plan, "journal_x_in", top_x)
    crank_x = p["separation_aim_in"] * IN
    if not g["separation"][0] < crank_x < g["separation"][1]:
        raise ValueError(f"process.separation_aim_in is outside the separation band {g['separation']}")
    _agree(plan, "crank_x_in", top_x - crank_x)
    for key, value in (("south_face_in", g["south"]), ("north_face_in", g["north"]), ("pad_face_in", g["pad_face"])):
        _agree(plan, key, value)
    _agree(plan, "crank_bore_depth_in", g["north"] + g["south"])
    _agree(plan, "journal_bore_depth_in", 2 * g["pad_face"])
    # The bonds (note 4): each piece is turned to its hole as measured, inside
    # the window from the hole's largest reading less the band's top to its
    # smallest less the band's bottom. The hole is accepted while that window
    # is process.bond_window_min_in or wider; the aim is the window's middle.
    for name in ("cone_boss", "crank_boss"):
        lo, hi = features["features"][name]["bond_clearance"]
        if not math.isclose(p["bond_aim_in"] * IN, (lo + hi) / 2, abs_tol=0.001):
            raise ValueError(f"process.bond_aim_in is not the middle of {name}'s bond_clearance")
        if p["bond_window_min_in"] * IN > hi - lo:
            raise ValueError(f"process.bond_window_min_in is wider than {name}'s bond_clearance")
    # The 1/2 end mill's fixed stickout in the Weldon holder: the cross-bore's
    # bottom below the head's crown, plus .25 for the holder's nose.
    if p["endmill_out_in"] * IN < g["head_r_max"] - p["cross_bore_bottom_in"] * IN + 0.25 * IN:
        raise ValueError("process.endmill_out_in leaves the holder's nose on the head's crown")
    # Op 770 narrows pad 2's window by pad 1's reading R (Op 690) so the faces
    # stay cone_boss_north_face's length apart: Z from length_min - R to
    # length_max - R, inside the station band. Every R the station band
    # accepts leaves pad 2 a window, and the aim lies in it when R is the aim.
    (s_lo, s_hi), (l_lo, l_hi) = g["pad_station"], g["pad_length"]
    for r in (s_lo, g["pad_face"], s_hi):
        lo, hi = max(s_lo, l_lo - r), min(s_hi, l_hi - r)
        if lo > hi:
            raise ValueError(f"pad 1 at {r:.4f} mm leaves pad 2 no window")
    if not max(s_lo, l_lo - g["pad_face"]) <= g["pad_face"] <= min(s_hi, l_hi - g["pad_face"]):
        raise ValueError("process.pad_face_in is outside pad 2's window when pad 1 is at it")
    # Both holds drive the post by the BS-0's carrier on the foot spigot.
    if p["carrier_grip_min_in"] > p["spigot_dia_in"]:
        raise ValueError(f"the BS-0 carrier does not close on the Ø{p['spigot_dia_in']:g} in foot spigot")
    if p["carrier_width_in"] > p["foot_spigot_in"]:
        raise ValueError(f"the BS-0 carrier is wider than the {p['foot_spigot_in']:g} in foot spigot is long")

    def tool_dia(tool: str) -> float:
        return _shop_tool(plan, shop, tool)["diameter_mm"]

    em, em4, d27, ream, dm = (
        tool_dia(t) for t in ("endmill-1-2", "endmill-carbide-3fl-1-4", "drill-27-64", "reamer-4385", "drill-m-taper-length")
    )
    spot_tool = tool_dia("spot")
    cuts = {
        "cross bore": em, "socket": em, "south face": em, "north face": em, "pad face": em,
        "counterbores": em4, "crank spot": spot_tool, "journal spot": spot_tool, "mount spot": spot_tool,
        "crank drill": d27, "journal drill": d27, "crank ream": ream,
        "journal ream": ream, "mount drill": dm,
    }
    for name, dia in cuts.items():
        if not math.isclose(_cut(plan, name, "cutter_dia_mm"), dia, abs_tol=1e-3):
            raise ValueError(f"'{name}' cutter_dia_mm is not its tool's Ø{dia}")
    speeds = {name: _setting(plan, shop, name) for name in cuts if name != "mount drill"}
    m_op, m_cut = _op_with_cut(plan, "mount drill")
    base = shop["settings"]["dt-post-drill-m-gray-iron"]
    base_rpm = float(base["rpm"])
    base_feed = float(re.fullmatch(r"([\d.]+) in/min", base["feed"]).group(1)) * IN
    m_rpm = round(base_rpm * DEEP_SPEED, -1)
    m_feed = m_rpm * base_feed / base_rpm * DEEP_FEED_PER_REV
    if p["m_rpm"] != m_rpm or m_op["rpm"] != m_rpm or _cut(plan, "mount drill", "rpm") != m_rpm:
        raise ValueError(f"the M drill's deep-hole rpm is {m_rpm:g}")
    _agree(plan, "m_feed_mm", m_feed)
    if not math.isclose(_cut(plan, "mount drill", "feed_mm_min"), m_feed, abs_tol=PLAN_TOL_MM):
        raise ValueError("'mount drill' feed_mm_min is not process.m_feed_mm")
    if p["m_peck_mm"] > dm + 1e-6:
        raise ValueError("process.m_peck_mm is over one M drill diameter")
    speeds["mount drill"] = (m_rpm, m_feed)
    # The 1/2 end mill's flutes, from its setting (every 1/2 end mill cut runs at it).
    em_flutes = shop["settings"][_op_with_cut(plan, "cross bore")[0]["settings"]]["flutes"]
    if not g["bore_dia"][0] <= ream <= g["bore_dia"][1] or not g["journal_dia"][0] <= ream <= g["journal_dia"][1]:
        raise ValueError(f"reamer Ø{ream} is outside a bore's band")
    if not 0 < ream - d27 <= 0.5:
        raise ValueError("the 27/64 drill leaves the reamer no stock or too much")
    if not g["mount_dia"][0] - 0.0005 <= dm <= g["mount_dia"][1]:
        raise ValueError(f"the M drill Ø{dm} is outside the mounting holes' band")
    spot_dia = p["spot_dia_mm"]
    if not spot_dia < spot_tool or not spot_dia < d27 or not spot_dia < dm:
        raise ValueError("process.spot_dia_mm: the spot is not under the spot drill and the drills it starts")
    spot = _point(spot_dia, SPOT_DEG)

    # Helices: the cutter centre on the band's middle less the cutter, in
    # turns no deeper than the cut's axial step, from just over the work.
    pitch = p["helix_pitch_in"] * IN
    for name in ("cross bore", "socket"):
        if not math.isclose(_cut(plan, name, "axial_doc_mm"), pitch, abs_tol=1e-3):
            raise ValueError(f"'{name}' axial_doc_mm is not process.helix_pitch_in")
    cross_r = (_mid(g["cross_bore"]) - em) / 2
    socket_r = (_mid(g["socket"]) - em) / 2
    cbore_r = (_mid(g["cbore_dia"]) - em4) / 2
    for name, radius in (("cross-bore", cross_r), ("socket", socket_r)):
        if not 0 < radius < em / 2:
            raise ValueError(f"the {name} helix leaves a core or is under the cutter")
    if not 0 < cbore_r < em4 / 2:
        raise ValueError("the counterbore helix leaves a core or is under the cutter")
    cross_top = p["cross_bore_top_in"] * IN
    socket_top = p["socket_top_in"] * IN
    if not g["head_r_max"] < cross_top <= g["head_r_max"] + SAFE_MM:
        raise ValueError("process.cross_bore_top_in: the helix does not start just over the head")
    if not g["body_r_max"] < socket_top <= g["body_r_max"] + SAFE_MM:
        raise ValueError("process.socket_top_in: the helix does not start just over the body")
    cross_bottom = p["cross_bore_bottom_in"] * IN
    if not -em / 2 < cross_bottom < 0:
        raise ValueError("process.cross_bore_bottom_in: each half must end just past the axis")
    floor = g["socket_floor"]

    # The faces, in levels no deeper than the facing step, from the end's
    # highest stock: the sleeve stands .012-.046 past the head's rim at its
    # N end (Setup 10), the plugs on their floors.
    step = p["face_step_mm"]
    for name in ("south face", "north face", "pad face"):
        if not math.isclose(_cut(plan, name, "axial_doc_mm"), step, abs_tol=1e-3):
            raise ValueError(f"'{name}' axial_doc_mm is not process.face_step_mm")
    proud = (p["sleeve_proud_min_in"] * IN, p["sleeve_proud_max_in"] * IN)
    north_max = g["head_r_max"] + proud[1]
    south_max = g["sleeve_length"][1] - g["head_r_min"] - proud[0]
    pad_max = g["socket_floor_max"] + g["plug_length_max"]
    if not g["north"] < north_max or not g["south"] < south_max or not g["pad_face"] < pad_max:
        raise ValueError("an end does not stand past the face cut on it")

    def levels(face: float, highest: float) -> list[float]:
        n = math.ceil((highest - face) / step - 1e-9)
        return [_r(face + k * step) for k in range(n - 1, -1, -1)]

    import _cam_face

    flat = em / 2 - _cam_face.corner_mm(next(t["ref"] for t in plan["tools"] if t["id"] == "endmill-1-2"))
    sleeve_circle = g["sleeve_r"] + FACE_OVER_MM - flat
    pad_circle = g["plug_r"] + FACE_OVER_MM - flat
    for name, radius in (("sleeve", sleeve_circle), ("pad", pad_circle)):
        if not 0 < radius < flat:
            raise ValueError(f"the {name} facing circle leaves its centre under the end mill's corner")

    # Drills and reamers through: the drill's full diameter and the reamer's
    # past the far face.
    import cam_nc

    drill_past, ream_past = p["drill_past_mm"], p["ream_past_mm"]
    if ream_past <= cam_nc.ream_full_diameter_past_min_mm(plan, "reamer-4385"):
        raise ValueError("process.ream_past_mm: the reamer's full diameter does not pass the far face")
    peck = p["peck_mm"]
    for name in ("crank drill", "journal drill"):
        if _op_with_cut(plan, name)[0]["peck"] != {"step_mm": "{{process.peck_mm}}", "retract": "full"}:
            raise ValueError(f"'{name}' peck is not process.peck_mm with full retract")
    if peck > d27:
        raise ValueError("process.peck_mm is over the 27/64 drill's diameter")
    crank_tip = -g["north"] - drill_past - _point(d27)
    crank_ream_tip = -g["north"] - ream_past
    journal_tip = -g["pad_face"] - drill_past - _point(d27)
    journal_ream_tip = -g["pad_face"] - ream_past
    # The reamer's flat end runs out into the air under the far face.
    cam_nc.ream_end_face_clear("reamer-4385", crank_ream_tip, crank_tip + _point(d27), -g["north"], -math.inf)
    cam_nc.ream_end_face_clear("reamer-4385", journal_ream_tip, journal_tip + _point(d27), -g["pad_face"], -math.inf)

    # The mounting holes: the counterbores to the middle of their depth band,
    # the M drill right through, its full diameter process.m_past_mm past
    # the foot.
    cbore_floor = -_mid(g["cbore_depth"])
    m_peck = p["m_peck_mm"]
    if m_op["peck"] != {"step_mm": "{{process.m_peck_mm}}", "retract": "full"}:
        raise ValueError("'mount drill' peck is not process.m_peck_mm with full retract")
    _agree(plan, "m_peck_mm", p["m_peck_in"] * IN)
    _agree(plan, "m_past_mm", p["m_past_in"] * IN)
    _agree(plan, "m_hole_mm", height + cbore_floor + p["m_past_mm"])
    _agree(plan, "m_hole_mm", p["m_hole_in"] * IN)
    top_full = cbore_floor - p["m_hole_mm"]
    if not p["m_past_mm"] > 0:
        raise ValueError("the M drill's full diameter does not reach past the foot")
    cbore_nominal = _mid(g["cbore_dia"])
    for key in ("cbore_dia_min_in", "cbore_dia_min_mm"):
        _agree(plan, key, cbore_nominal - WIZARD_POCKET_BAND_MM)
    for key in ("cbore_dia_max_in", "cbore_dia_max_mm"):
        _agree(plan, key, cbore_nominal + WIZARD_POCKET_BAND_MM)
    cb_pitch = _cut(plan, "counterbores", "axial_doc_mm")
    mount_top_tip = top_full - _point(dm)

    # The vise (shop vise-pm-6): the jaws on the body, the foot on the bed
    # (07), then on two thin parallels against the jaws (08); the drill's
    # point comes out between them.
    vise = shop["workholding"]["vise-pm-6"]
    _agree(plan, "vise_jaw_height_mm", vise["jaw_height_mm"])
    _agree(plan, "foot_parallel_mm", p["foot_parallel_in"] * IN)
    if mount_top_tip <= -height - p["foot_parallel_mm"]:
        raise ValueError("the M drill's point reaches the vise bed under the parallels")
    jaw_top = vise["jaw_height_mm"] - height
    jaw_top08 = jaw_top - p["foot_parallel_mm"]
    if jaw_top >= -(height - g["head_from"]):
        raise ValueError("the jaws reach the head: the upright post is gripped on its body")
    jaw_x = (-vise["jaw_width_mm"] / 2, vise["jaw_width_mm"] / 2)

    names = {t["id"]: t["name"] for t in plan["tools"]}
    numbers = {t["id"]: n for n, t in enumerate((t for t in plan["tools"] if t["id"] in CAM_TOOLS), 1)}
    missing = sorted(set(CAM_TOOLS) - set(numbers))
    if missing:
        raise ValueError(f"plan tools lack {missing}")

    # Frames (model point p -> axes · (p - origin)).
    land = math.radians(g["land"])
    angles = {"0": 0.0, "12": land, "180": math.pi, "192": math.pi + land}
    frames: dict[str, dict[str, Any]] = {}
    for key, a in angles.items():
        up = [math.sin(a), 0.0, math.cos(a)]
        frames[f"dh{key}"] = {
            "origin": [0.0, cone_y, 0.0],
            "axes": [[0.0, 1.0, 0.0], [-up[2], 0.0, up[0]], up],
        }
    frames["top"] = {"origin": [0.0, height, 0.0], "axes": [[0, 0, 1], [1, 0, 0], [0, 1, 0]]}
    hole_y = max(g["mounts"])
    frames["hole"] = {"origin": [hole_y, height, 0.0], "axes": [[0, 0, 1], [1, 0, 0], [0, 1, 0]]}

    # The work's highest point at each index: the head, the sleeve's ends and
    # the pads at their angles (hold 2), each end's corner.
    def highest(a: float, hold2: bool) -> float:
        tops = [g["head_r_max"]]
        if hold2:
            for phi, length, radius in (
                (0.0, south_max, g["sleeve_r"]), (math.pi, north_max, g["sleeve_r"]),
                (land, pad_max, g["plug_r"]), (math.pi + land, pad_max, g["plug_r"]),
            ):
                tops.append(length * math.cos(phi - a) + radius * abs(math.sin(phi - a)))
        return max(tops)

    def clear(key: str, hold2: bool) -> float:
        return highest(angles[key], hold2) + CLEAR_MM

    # Keep-outs in the holds: beyond the top face the top spigot, the
    # tailstock centre and quill; beyond the foot face the foot spigot, the
    # carrier and the head; each below the head's top.
    hold_boxes = [
        _box("tailstock end", (top_x, top_x + 300.0), (-300.0, 300.0), g["head_r_max"]),
        _box("dividing head end", (foot_x - 300.0, foot_x), (-300.0, 300.0), g["head_r_max"]),
    ]
    span = (foot_x, top_x)
    radial = max(south_max, north_max) + g["sleeve_r"]
    hold_stock = (span, (-radial, radial), (-radial, radial))
    cross = (_r(crank_x), 0.0)
    centre = (0.0, 0.0)
    jobs: list[dict[str, Any]] = []
    expect: list[list[Any]] = []

    def job(tool: str, shape: str, cut: str, frame: str, key: str, label: str, lines: list[str], **extra: Any) -> None:
        rpm, feed = speeds[cut]
        stock = extra.pop("stock", hold_stock)
        jobs.append({
            "tool": tool, "dia": cuts[cut], "shape": shape, "rpm": rpm, "feed": feed, "plunge": feed,
            "frame": frame, "label": label, "stock": stock, "ops": [[key, label, _in_wcs(key, lines)]], **extra,
        })

    def program(name: str, tools: list[str], cut_names: list[str], top: float, z_min: float) -> None:
        expect.extend([
            [name, "tool_changes", {"z_top": top, "tools": [numbers[t] for t in tools], "loads_first": True}],
            [name, "spindle", {"rpm": [[speeds[c][0]] for c in cut_names]}],
            [name, "pauses", {"z_top": top, "count": 0}],
            [name, "depth", {"z_min": _r(z_min)}],
        ])

    def helix_checks(name: str, top: float, centres: list, radius: float, cutter: float, boxes: list) -> None:
        expect.extend([
            [name, "arcs", {"z_top": top, "centres": centres, "radius": _r(radius), "part": "outside", "cut": "conventional"}],
            [name, "rapids_clear", {"z_top": top}],
            [name, "air_feed", {"z_top": top}],
            [name, "keep_out", {"radius": cutter / 2, "boxes": boxes}],
        ])

    def face_checks(name: str, top: float, face: float, boxes: list) -> None:
        expect.extend([
            [name, "rapids_clear", {"z_top": top}],
            [name, "air_feed", {"z_top": top}],
            [name, "depth", {"z_min": _r(face)}],
            [name, "keep_out", {"radius": em / 2, "boxes": boxes}],
        ])

    def hole_checks(name: str, top: float, centres: list, bottom: float, radius: float, boxes: list, ream_: bool = False) -> None:
        expect.extend([
            [name, "holes", {"centres": centres, "z_bottom": _r(bottom)}],
            [name, "rapids_clear", {"z_top": top, "open_holes": centres}],
            [name, "vertical_below_top", {"z_top": top}],
            [name, "air_feed", {"z_top": top}],
            [name, "keep_out", {"radius": radius, "boxes": boxes}],
        ])
        if ream_:
            expect.append([name, "feed_out", {"z_top": top}])

    # 01: the cross-bore, one side (run at 0° and at 180°).
    name = PROGRAMS[0][0]
    top, safe = g["head_r_max"], g["head_r_max"] + SAFE_MM
    job("endmill-1-2", "endmill", "cross bore", "dh0", "cross_bore", "cross-bore half",
        _helix(cross, cross_r, cross_top, cross_bottom, pitch, safe, clear("0", False)), flutes=em_flutes)
    program(name, ["endmill-1-2"], ["cross bore"], top, cross_bottom)
    helix_checks(f"{name}@0", top, [cross], cross_r, em, hold_boxes)

    # 02: a socket (run at 12° and at 192°).
    name = PROGRAMS[1][0]
    top, safe = g["body_r_max"], g["body_r_max"] + SAFE_MM
    job("endmill-1-2", "endmill", "socket", "dh12", "socket", "socket",
        _helix(centre, socket_r, socket_top, floor, pitch, safe, clear("12", False)), flutes=em_flutes)
    program(name, ["endmill-1-2"], ["socket"], top, floor)
    helix_checks(f"{name}@0", top, [centre], socket_r, em, hold_boxes)

    # 03: the S end faced, the crank bore spotted, drilled and reamed.
    name = PROGRAMS[2][0]
    c03 = clear("0", True)
    s_safe = g["south"] + SAFE_MM
    job("endmill-1-2", "endmill", "south face", "dh0", "south_face", "S end face",
        _face(cross, sleeve_circle, levels(g["south"], south_max), g["sleeve_r"] + em / 2 + SAFE_MM,
              south_max + SAFE_MM, c03), flutes=em_flutes)
    job("spot", "drill", "crank spot", "dh0", "crank_spot", "crank bore spot",
        _spot(cross, g["south"] - spot, s_safe, c03) + [f"G0 Z{_r(c03):.3f}"], tip_angle=SPOT_DEG)
    job("drill-27-64", "drill", "crank drill", "dh0", "crank_drill", "crank bore drill",
        [f"G0 Z{_r(c03):.3f}"] + _pecked(cross, g["south"], crank_tip, peck, s_safe) + [f"G0 Z{_r(c03):.3f}"],
        tip_angle=DRILL_POINT_DEG)
    job("reamer-4385", "drill", "crank ream", "dh0", "crank_ream", "crank bore ream",
        [f"G0 Z{_r(c03):.3f}"] + _ream(cross, crank_ream_tip, s_safe) + [f"G0 Z{_r(c03):.3f}"],
        tip_angle=DRILL_POINT_DEG)
    program(name, ["endmill-1-2", "spot", "drill-27-64", "reamer-4385"],
            ["south face", "crank spot", "crank drill", "crank ream"], south_max, min(crank_tip, crank_ream_tip))
    face_checks(f"{name}@0", south_max, g["south"], hold_boxes)
    hole_checks(f"{name}@1", g["south"], [list(cross)], g["south"] - spot, spot_tool / 2, hold_boxes)
    hole_checks(f"{name}@2", g["south"], [list(cross)], crank_tip, d27 / 2, hold_boxes)
    hole_checks(f"{name}@3", g["south"], [list(cross)], crank_ream_tip, ream / 2, hold_boxes, ream_=True)

    # 04: the N end faced (180°).
    name = PROGRAMS[3][0]
    job("endmill-1-2", "endmill", "north face", "dh180", "north_face", "N end face",
        _face(cross, sleeve_circle, levels(g["north"], north_max), g["sleeve_r"] + em / 2 + SAFE_MM,
              north_max + SAFE_MM, clear("180", True)), flutes=em_flutes)
    program(name, ["endmill-1-2"], ["north face"], north_max, g["north"])
    face_checks(f"{name}@0", north_max, g["north"], hold_boxes)

    # 05: a pad faced (run at 12° and at 192°).
    name = PROGRAMS[4][0]
    job("endmill-1-2", "endmill", "pad face", "dh12", "pad_face", "pad face",
        _face(centre, pad_circle, levels(g["pad_face"], pad_max), g["plug_r"] + em / 2 + SAFE_MM,
              pad_max + SAFE_MM, clear("12", True)), flutes=em_flutes)
    program(name, ["endmill-1-2"], ["pad face"], pad_max, g["pad_face"])
    face_checks(f"{name}@0", pad_max, g["pad_face"], hold_boxes)

    # 06: the journal bore spotted, drilled and reamed through both pads (192°).
    name = PROGRAMS[5][0]
    c06 = clear("192", True)
    p_safe = g["pad_face"] + SAFE_MM
    job("spot", "drill", "journal spot", "dh192", "journal_spot", "journal bore spot",
        _spot(centre, g["pad_face"] - spot, p_safe, c06) + [f"G0 Z{_r(c06):.3f}"], tip_angle=SPOT_DEG)
    job("drill-27-64", "drill", "journal drill", "dh192", "journal_drill", "journal bore drill",
        [f"G0 Z{_r(c06):.3f}"] + _pecked(centre, g["pad_face"], journal_tip, peck, p_safe) + [f"G0 Z{_r(c06):.3f}"],
        tip_angle=DRILL_POINT_DEG)
    job("reamer-4385", "drill", "journal ream", "dh192", "journal_ream", "journal bore ream",
        [f"G0 Z{_r(c06):.3f}"] + _ream(centre, journal_ream_tip, p_safe) + [f"G0 Z{_r(c06):.3f}"],
        tip_angle=DRILL_POINT_DEG)
    program(name, ["spot", "drill-27-64", "reamer-4385"], ["journal spot", "journal drill", "journal ream"],
            g["pad_face"], min(journal_tip, journal_ream_tip))
    hole_checks(f"{name}@0", g["pad_face"], [list(centre)], g["pad_face"] - spot, spot_tool / 2, hold_boxes)
    hole_checks(f"{name}@1", g["pad_face"], [list(centre)], journal_tip, d27 / 2, hold_boxes)
    hole_checks(f"{name}@2", g["pad_face"], [list(centre)], journal_ream_tip, ream / 2, hold_boxes, ream_=True)

    # 07: upright in the vise, the jaws on the body's lowest 1.77, the foot on
    # the bed: the counterbores (the end mill's side push wants the full grip).
    name = PROGRAMS[6][0]
    holes07 = [[0.0, _r(y)] for y in g["mounts"]]
    vise07 = [
        _box("fixed jaw", jaw_x, (-g["body_r"] - JAW_DEPTH_MM, -g["body_r"]), jaw_top),
        _box("moving jaw", jaw_x, (g["body_r"], g["body_r"] + JAW_DEPTH_MM), jaw_top),
    ]
    c07 = CLEAR_MM
    top_stock = ((-g["north"], g["south"]), (-g["head_r_max"], g["head_r_max"]), (-height, 0.0))
    lines: list[str] = []
    for xy in holes07:
        lines += _helix(tuple(xy), cbore_r, SAFE_MM / 2, cbore_floor, cb_pitch, SAFE_MM, c07)
    job("endmill-carbide-3fl-1-4", "endmill", "counterbores", "top", "counterbores", "counterbores",
        lines, flutes=3, stock=top_stock)
    program(name, ["endmill-carbide-3fl-1-4"], ["counterbores"], 0.0, cbore_floor)
    helix_checks(f"{name}@0", 0.0, holes07, cbore_r, em4, vise07)

    # 08: the foot on two thin parallels against the jaws (the jaws on 1.27),
    # X0 Y0 the hole's counterbore centre, run once for each hole: the spot
    # and the M drill right through. The jaws and the parallels are placed
    # from the hole (+Y away from the post's axis).
    name = PROGRAMS[7][0]
    hole08 = [[0.0, 0.0]]
    y0 = -hole_y
    vise08 = [
        _box("fixed jaw", jaw_x, (y0 - g["body_r"] - JAW_DEPTH_MM, y0 - g["body_r"]), jaw_top08),
        _box("moving jaw", jaw_x, (y0 + g["body_r"], y0 + g["body_r"] + JAW_DEPTH_MM), jaw_top08),
        _box("fixed-jaw parallel", jaw_x, (y0 - g["body_r"], y0 - g["body_r"] + PARALLEL_THICK_MM), -height),
        _box("moving-jaw parallel", jaw_x, (y0 + g["body_r"] - PARALLEL_THICK_MM, y0 + g["body_r"]), -height),
    ]
    hole_stock = ((-g["north"], g["south"]), (y0 - g["head_r_max"], y0 + g["head_r_max"]), (-height, 0.0))
    lines = _spot((0.0, 0.0), cbore_floor - spot, SAFE_MM, c07)
    job("spot", "drill", "mount spot", "hole", "mount_spot", "mounting hole spot", lines + [f"G0 Z{c07:.3f}"],
        tip_angle=SPOT_DEG, stock=hole_stock)
    lines = [f"G0 Z{c07:.3f}"] + _pecked((0.0, 0.0), cbore_floor, mount_top_tip, m_peck, SAFE_MM)
    job("drill-m-taper-length", "drill", "mount drill", "hole", "mount_drill", "mounting hole right through",
        lines + [f"G0 Z{c07:.3f}"], tip_angle=DRILL_POINT_DEG, stock=hole_stock)
    program(name, ["spot", "drill-m-taper-length"], ["mount spot", "mount drill"], 0.0, mount_top_tip)
    hole_checks(f"{name}@0", 0.0, hole08, cbore_floor - spot, spot_tool / 2, vise08)
    hole_checks(f"{name}@1", 0.0, hole08, mount_top_tip, dm / 2, vise08)
    # Q77's precedent: every peck at most process.m_peck_mm from the floor,
    # every feed at the deep-hole feed or slower.
    expect.append([f"{name}@1", "pecks", {"z_top": _r(cbore_floor), "peck": p["m_peck_mm"], "feed": _r(m_feed)}])

    import _cam_fixtures

    _cam_fixtures.append_fixtures(
        expect,
        programs=PROGRAMS,
        plan=plan,
        shop=shop,
        numbers=numbers,
        jobs=jobs,
        overrides={
            # Mounting holes on narrow post clear the 1/8 in moving-jaw parallel horizontally by 0.444 mm;
            # section 1 (taper-length M drill) stands m_through_projection_mm out of the drill chuck per plan.
            "dt-cone-pivot-post-08-mount-holes": {
                "side_clearances": {"moving-jaw parallel": 0.4},
                "projections": {1: p["m_through_projection_mm"]},
            },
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
    }


def expectations(ctx: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    """(program, ``_gcode.check_<name>``, kwargs) for every posted file."""
    return [(program, check, kwargs) for program, check, kwargs in ctx["expect"]]


def build(ctx: dict[str, Any], rt: Any) -> dict[str, Any]:
    """Runs inside freecadcmd with ``rt`` = ``_freecad_cam_runtime``. One Job per
    section; returns {"ops": {operation key: operation}}."""
    doc = rt.document()
    models = {
        key: rt.import_step(doc, f"Post {key}", ctx["step"], frame["origin"], frame["axes"])
        for key, frame in ctx["frames"].items()
    }
    ops: dict[str, Any] = {}
    for section in ctx["jobs"]:
        target = rt.job(doc, section["label"], [models[section["frame"]]], section["stock"])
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
            ops[key] = rt.custom(target, tc, label, lines)
    ops.update(ctx["manual"])
    rt.generate(doc)
    return {"ops": ops}


AS_MACHINED_NOT_COVERED = (
    "a built-up part: the STEP is the bonded post (body, crank sleeve and two pad"
    " plugs) while the route cuts the cross-bore and sockets in the body alone"
    " before the bond and the faces, bores and mounting holes after it, in two"
    " dividing-head holds and two vise holds; the report models one blank"
)
