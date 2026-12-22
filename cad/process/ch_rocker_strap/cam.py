"""FreeCAD CAM recipe for MHA-CH-13, the rocker strap.

``cam_nc.py`` loads this module on the host, calls :func:`context` with the
part's exported ``features.toml`` and the plan/shop TOML, then runs
:func:`build` inside headless FreeCAD (``freecadcmd``) with that context and
checks the posted G-code against :func:`expectations`. No part dimension is
typed here: the thickness, holes and outline come from the manifest (and
its STEP, which FreeCAD profiles); the blank, the part's place in it, the
face stock split, the tape stack and its seams, skin and depth levels, the
plate's reliefs, fence notches and the bushing from ``plan.toml``
``[parameters]`` and ``milling_cuts``; cutter diameters, speeds and feeds
from the shop (``shop/``).
Typed here, because neither record carries them: the #2 centre drill's
catalogue geometry (it sets the spot depth), the approach clearance, the face
overhang past the blank's edges, the face cutter's least clearance to the
vise jaws, the clamp pockets and the counterbore, the face-1 least skin, the
safe and clearance heights, the face files' lift, the share of a printed band the
posted outline may use, the through cut's margin to the strap and the
plate, and the least spacing of the two tape layers' seams.

Route (owner, 2026-11-17, no tabs; process text in the plan): the 12 x
1-1/2 x 1/8 in 1018 CF flat lies on a shop-made 6061 sub-plate gripped in the
vise, against the plate's fence and end stop. One work frame (G54), set once
per vise setup with no blank in and fixed to the plate: X0 the end stop's
face (the blank's left end), Y0 the fence face with the blank at -Y, Z0 the
faced plate top. The strap lies with its top arc (concave side) toward the
fence and its bottom arc away from it, its hub always at the plan's
``hub_x_mm``, ``-hub_y_mm``: over the centre of the plate's counterbored
relief.

- ch-rocker-strap-01-face-1-rough to ch-rocker-strap-04-face-2-finish
  (edge clamps on), on the 2 in Tri Fly the operator loaded and zeroed on
  its own insert (plan load-fly-cutter; the tool setter cannot measure its
  inserts, so the files load no tool): one file a face pass, one straight
  pass centred on the blank: rough face 1 at a fixed Z, rough face 2,
  finish face 1, finish
  face 2 to the finished thickness. The blank is turned over end for end
  (same edge on the fence) between files, released and reseated before the
  finish passes (stress release). A flip is a file boundary, never an M0:
  FluidNC refuses jogs in the Hold an M0 leaves, so the lifted Tri Fly
  could not be moved out of the operator's way, and the shop's rerun rule
  (Feed Hold: run the file again from its start, cuts made cut air) does
  not hold across a flip. Each file starts and ends with the Tri Fly lifted;
  the controller is Idle at its end, so the operator jogs it clear. Every
  blank of the batch is faced on that one Tri Fly zero before any hub
  (#4596).
- ch-rocker-strap-05-hub (every blank faced, each clamped again face 2 up
  against the fence and end stop on one probe Z0): spot, drill and ream the
  hub hole into the relief, the tips above the relief's floor; in the same
  clamping spot and drill the three #47 holes, the arm's two reference holes
  and its rod-pin hole, into their own blind reliefs (#4725).
- ch-rocker-strap-06-outline (edge clamps off): the blank bonded on blue painter's tape on both
  faces with CA glue between, so Z is the plate top with the tape stack
  under the part; the fence and end stop locate it, a #10-32 screw and
  washer through the reamed hub hold it down. With the 1/8 in end mill:
  stop first, spindle off, the cutter at the plan's length-check gap over
  the bare plate between clamp pockets 1 and 2 (the operator's feeler check
  of the tool setter's length), clear the thin waste strips between the
  outline and the fence under both tips (the fence is notched there) and at
  the front edge under the hub, rough the outline at the finish stock down to
  the onion skin, finish the wall at size down to the skin, then cut through
  the skin at size into the stack. Before each full-width lap and before the
  through cut, a short pass round both tips takes half of its depth there:
  the slanted ends leave less tape under the lift, which the context checks
  at every station along the strap. Every move keeps the cutter off the
  un-notched fence and the bushing.

Toolpath rules (owner rulings 2026-11-16, 2026-12-11): each face one pass
of the Tri Fly fed −X, toward the end stop (the clockwise cut drags the
blank onto the fence and the stop), plunged beside the stock at the cutting
feed; plunges into metal (the outline levels) at the plan's plunge feed,
real G0 above the stock. The outline runs
anticlockwise round the part: conventional with a clockwise spindle; the
waste clearing runs the same way along the top arc. The reamer feeds in and
out (a rapid retract can score the press-fit bore).
"""

from __future__ import annotations

import itertools
import math
from typing import Any

# SAFE_MM: only this much of each plunge is above the stock, and FreeCAD
# measures each G83 peck from that R plane. CLEAR_MM: moves between holes.
from _cam_flatbar import (
    CLEAR_MM,
    SAFE_MM,
    cut as _cut,
    op_with_cut as _op_with_cut,
    setting,
    shop_tool as _shop_tool,
)

STEM = "ch_rocker_strap"
COMMENT = "MHA-CH-13 rocker strap"
# Rule T-grip (cad/config/shop-equipment/cnc.toml cnc.vise-grip): no vise
# setup mills at the jaws, so one that comes to fails cam:ch_rocker_strap.
ENFORCE_GRIP = True
# Programs in order, each listing its operation keys (a literal: graph loading
# reads the names by AST). A program whose keys are grouped in tuples is one
# section per group (a FreeCAD Job, or a manual section: the length check),
# joined at M6 tool changes and M0 stops. The four face files hold one pass
# each.
PROGRAMS: tuple[tuple[str, tuple[Any, ...]], ...] = (
    ("ch-rocker-strap-01-face-1-rough", (("face_1_rough",),)),
    ("ch-rocker-strap-02-face-2-rough", (("face_2_rough",),)),
    ("ch-rocker-strap-03-face-1-finish", (("face_1_finish",),)),
    ("ch-rocker-strap-04-face-2-finish", (("face_2_finish",),)),
    ("ch-rocker-strap-05-hub", (("spot", "ref_spot"), ("drill",), ("ream",), ("ref_drill",))),
    (
        "ch-rocker-strap-06-outline",
        (
            ("length_check",),
            (
                "fence_sliver",
                "front_sliver",
                "outline_tips_1",
                "outline_lap_1",
                "outline_tips_2",
                "outline_lap_2",
                "outline_tips_3",
                "outline_lap_3",
                "outline_finish",
                "outline_tips_through",
                "outline_through",
            ),
        ),
    ),
)
FACE_PROGRAMS = tuple(name for name, _ops in PROGRAMS[:4])
FACE_PASSES = tuple(ops[0][0] for _name, ops in PROGRAMS[:4])
# Every program but the faces loads its own first tool (M6, the tool
# setter): none relies on the tool and length the previous file left. The
# faces run on the Tri Fly already in the spindle and zeroed on its own
# insert (plan load-fly-cutter): the setter cannot measure its inserts.
LOAD_FIRST_TOOL = tuple(name for name, _ops in PROGRAMS if name not in FACE_PROGRAMS)
# The plan's tools the mill runs, numbered by their places in the plan's tool
# list among these (tools off the mill, the saw and the files, are not).
CAM_TOOLS = ("face-mill", "em-eighth", "spot", "hub-drill", "hub-reamer", "drill-47")
IN = 25.4
# prechips' own cutting force for 1018 (its turning.toml, from Machinery's
# Handbook): unit power 0.78 hp·min/in³, feed factor 1.60 at .001 in/tooth
# (Table 4's first row, where a lighter chip is also judged), wear 1.10. The
# outline's lift is that force times the tangent of the cutter's helix.
CUT_POWER_1018 = 0.78
CUT_FEED_FACTOR = 1.60
CUT_WEAR = 1.10
# ANSI #2 combined drill and countersink, 60° included, its pilot ground with
# a 118° point: the shop record names the tool, not its geometry.
CENTRE_DRILL = {
    "body_mm": 3 / 16 * IN,
    "pilot_mm": 5 / 64 * IN,
    "pilot_length_mm": 5 / 64 * IN,
    "point_deg": 60.0,
    "pilot_point_deg": 118.0,
}
# A twist drill's point (the shop records give the diameter only), and what the
# export's drill table and the shop's record round a number drill's Ø apart by.
DRILL_POINT_DEG = 118.0
DRILL_TABLE_ROUNDING_MM = 0.0005
# Face passes start and finish with the cutter this far clear of the blank's
# ends, so every plunge is in the air beside it.
APPROACH_MM = 2.54
# The face cutter's flat end (its radius less its corner, _cam_face.corner_mm)
# reaches at least this far past the blank's fence and clamp edges, over the
# fence, clamps and end stop, which stand below the faced top (the context
# checks).
FACE_OVERHANG_MM = 0.5
# The face cutter's sweep keeps at least this far (1/8 in) inside the vise
# jaws' faces (the plate's back and front faces), whose tops stand over the
# faced top, and, where the Tri Fly's insert sets Z0 on the bare plate, off
# the fence face, the clamp pockets and the counterbore: the author's
# allowance for the plate's centring and the operator's jog.
FACE_CLEAR_MM = 3.175
# Face 1 roughs at a fixed Z; the thinnest blank the plan allows must still
# lose at least this skin (.004 in) there, so the mill-finish face comes off.
FACE_SKIN_MIN_MM = 0.1016
# Each face file starts and ends with the Tri Fly this far above the plate:
# it rises before it moves across, and the operator jogs it clear of the
# blank to turn it over between files.
FACE_LIFT_MM = 50.0
# The tool-length check's point: Setup 3 cuts the plate's tape away in front
# of the clamp pockets' back walls between pockets 1 and 2. A 1/2 in feeler
# blade under the cutter, and the cutter itself, stay this far inside that
# bare window; the cutter stands this far behind the plate's front edge (the
# blade's way in), and the blade this far outside the moving jaw's left side
# (the jaws grip the plate's front face; the plate's .X length and its
# centring by eye move the jaw along it).
LENGTH_CHECK_FEELER_HALF_WIDTH_MM = 6.35
LENGTH_CHECK_TAPE_CLEAR_MM = 2.0
LENGTH_CHECK_BEHIND_PLATE_FRONT_MIN_MM = 6.35
LENGTH_CHECK_JAW_CLEAR_MM = 6.35
# The posted outline's cutter centre may stray from its offset by this share
# of the tightest printed band locating that edge; the rest is the machine's.
BAND_FRACTION = 0.1
# The through cut keeps at least this much (.004 in) to the strap's
# underside and to the plate at both ends of the tape stack's band: the tool
# setter's and the Z0 touch-off's repeatability, the author's allowance.
THROUGH_MARGIN_MM = 0.1
# The two tape layers' seams at least this far (1/2 in) apart across the
# blank: the brief asks about half a strip (1.41 in wide), the author's floor.
SEAM_OFFSET_MIN_MM = 12.7


def _setting(
    plan: dict[str, Any], shop: dict[str, Any], cut: str
) -> tuple[float, float, int]:
    """(rpm, mm/min, flutes) of the shop cutting setting the operation holding
    ``cut`` names (:func:`_cam_flatbar.setting`)."""
    rpm, feed = setting(plan, shop, cut)
    return rpm, feed, shop["settings"][_op_with_cut(plan, cut)[0]["settings"]]["flutes"]


def _cut_feed(plan: dict[str, Any], name: str) -> tuple[float, float]:
    """(rpm, mm/min) of the plan's drill or plunge cut ``name``, which carries
    both; its rpm must be its operation's."""
    op_rpm = float(_op_with_cut(plan, name)[0]["rpm"])
    rpm = _cut(plan, name, "rpm")
    if rpm != op_rpm:
        raise ValueError(f"'{name}' at {rpm:g} rpm, its operation at {op_rpm:g}")
    return rpm, _cut(plan, name, "feed_mm_min")


def _levels(top: float, bottom: float, max_step: float) -> tuple[float, list[float]]:
    """FreeCAD's step-down (equal steps no deeper than ``max_step``, rounded up
    at 1 µm so the last lands on ``bottom`` instead of adding a sliver level)
    and the levels it cuts at; not :func:`_cam_flatbar.levels`, which lays
    the hand-written passes of the other flat-bar recipes."""
    n = math.ceil((top - bottom) / max_step - 1e-9)
    step = math.ceil((top - bottom) / n * 1e6) / 1e6
    return step, [top - step * (k + 1) for k in range(n - 1)] + [bottom]


def _steps(lo: float, hi: float, step: float) -> list[float]:
    """``lo`` to ``hi``, both included, in equal steps no longer than ``step``."""
    n = max(1, math.ceil((hi - lo) / step))
    return [lo + (hi - lo) * k / n for k in range(n + 1)]


def _lift_n_per_mm(
    woc_mm: float, tooth_mm: float, flutes: int, dia_mm: float, helix_deg: float
) -> float:
    """Lift (N) of a side or slot cut on the strap per mm of its depth: prechips'
    own cutting force (milling.milling_force_n) times the helix's tangent."""
    chip_in2 = woc_mm * tooth_mm * flutes / (math.pi * dia_mm) / IN / IN
    tangential_lb = 396000 * CUT_POWER_1018 * CUT_FEED_FACTOR * CUT_WEAR * chip_in2
    return tangential_lb * 4.4482216 * math.tan(math.radians(helix_deg))


def _patch_areas(
    elements: list[dict[str, Any]], relief_mm2: float
) -> tuple[float, list[tuple[float, float]]]:
    """(strap width, [(station, area)]) along the +X half (the strap is
    symmetric about its hub hole). The station is the distance along the
    strap's middle arc from the hub; the area (mm²) is the tape under the
    patch that takes an edge cut's lift there, as long as the strap is wide
    (prechips' lift patch), run up against the end at the tip. The slanted
    end takes its corner off the patch, and each patch is charged one drill
    relief: the reliefs stand more than a patch apart, so none holds two."""
    by_name = {e["name"]: e for e in elements}
    top, bottom = by_name["top_arc"], by_name["bottom_arc"]
    face, land = by_name["end_face_pos_x"], by_name["tip_land_pos_x"]
    cx, cy = top["centre"]
    inner, outer = (math.dist(e["centre"], e["start"]) for e in (top, bottom))
    width, middle = outer - inner, (inner + outer) / 2
    x, y = land["start"]
    end = math.atan2(x - cx, cy - y) * middle
    (x0, y0), (x1, y1) = face["start"], face["end"]
    cell = 0.1
    rows = round(width / cell)

    def taped(station: float) -> float:
        """Tape under one ``cell`` of the strap's length."""
        angle, inside = station / middle, 0
        for j in range(rows):
            rho = inner + (j + 0.5) * width / rows
            px, py = cx + rho * math.sin(angle), cy - rho * math.cos(angle)
            inside += (x1 - x0) * (py - y0) - (y1 - y0) * (px - x0) >= 0
        return inside * width / rows * cell

    columns = [taped((i + 0.5) * cell) for i in range(int(end / cell))]
    half = round(width / 2 / cell)
    full = [width * cell] * half + columns  # the strap runs on past the hub
    areas = []
    for i in range(len(columns) + 1):
        middle_at = min(i, len(columns) - half) + half
        patch = sum(full[middle_at - half : middle_at + half])
        areas.append((i * cell, patch - relief_mm2))
    return width, areas


def _check_tip_bond(
    areas: list[tuple[float, float]],
    clamped_to: float,
    tips_from: float,
    lift_n_per_mm: float,
    accepted_mpa: float,
    cuts: list[tuple[str, float, float]],
) -> list[tuple[str, float, float, float]]:
    """(cut, highest stress in MPa, its station, highest stress inside the tip
    passes) for each of ``cuts`` (name, depth between the tips, depth in
    them); refuses one over ``accepted_mpa`` anywhere. The stress is
    prechips' (milling._bonded_cut), four times the lift over the patch's
    tape, taken at every station instead of on a full-width patch. Out to
    ``clamped_to`` the patch reaches under the hub's screw and washer, which
    hold it."""
    out = []
    for name, body, tip in cuts:
        stress = [
            (4 * lift_n_per_mm * (tip if s >= tips_from else body) / area, s)
            for s, area in areas
            if s >= clamped_to
        ]
        worst, at = max(stress)
        if worst > accepted_mpa:
            raise ValueError(
                f"'{name}' lifts the strap with {worst:.3f} MPa {at:.1f} mm along it from the hub, over the bond's accepted {accepted_mpa:g} MPa"
            )
        out.append((name, worst, at, max(v for v, s in stress if s >= tips_from)))
    return out


def _offset_run(run: list[dict[str, Any]], offset: float) -> list[str]:
    """G-code at the feed along ``run`` (joined outline elements in the
    cutter's running order, the part on its left), the cutter centre
    ``offset`` outside them and rolling round each corner; first its start as
    a bare ``X.. Y..`` for the rapid there."""

    def shifted(element: dict[str, Any], point) -> tuple[float, float]:
        (x0, y0), (x1, y1) = element["start"], element["end"]
        centre = element.get("centre")
        if centre is None:
            length = math.dist((x0, y0), (x1, y1))
            return (
                point[0] + offset * (y1 - y0) / length,
                point[1] - offset * (x1 - x0) / length,
            )
        grow = offset if turns_left(element) else -offset
        scale = 1 + grow / math.dist(centre, point)
        return tuple(c + (q - c) * scale for c, q in zip(centre, point))

    def turns_left(element: dict[str, Any]) -> bool:
        (cx, cy), (x0, y0), (x1, y1) = (element[k] for k in ("centre", "start", "end"))
        return (x0 - cx) * (y1 - cy) - (y0 - cy) * (x1 - cx) > 0

    def arc(code: str, start, end, centre) -> str:
        return (
            f"{code} X{end[0]:.4f} Y{end[1]:.4f} "
            f"I{centre[0] - start[0]:.4f} J{centre[1] - start[1]:.4f} F{{feed}}"
        )

    at = shifted(run[0], run[0]["start"])
    lines = [f"X{at[0]:.4f} Y{at[1]:.4f}"]
    for element in run:
        begin = shifted(element, element["start"])
        if math.dist(at, begin) > 1e-3:
            lines.append(arc("G3", at, begin, element["start"]))
        at = shifted(element, element["end"])
        if element.get("centre") is None:
            lines.append(f"G1 X{at[0]:.4f} Y{at[1]:.4f} F{{feed}}")
        else:
            code = "G3" if turns_left(element) else "G2"
            lines.append(arc(code, begin, at, element["centre"]))
    return lines


def _tip_runs(
    elements: list[dict[str, Any]], hub_x: float, reach: float, offset: float
) -> list[list[dict[str, Any]]]:
    """The outline round each tip, in the cutter's way, where its centre is
    ``reach`` or more along X from the hub: the +X tip, then the -X one."""
    bottom, face_pos, land_pos, top, land_neg, face_neg = elements
    ends = [abs(a[k][0] - hub_x) for a in (bottom, top) for k in ("start", "end")]
    # A cutter radius short of the arcs' ends, so both ends lie on the arcs.
    if not 0 < reach < min(ends) - offset:
        raise ValueError(
            f"the tip passes start {reach:g} from the hub, off the outline's arcs"
        )

    def cut_at(element: dict[str, Any], x: float, grow: float) -> list[float]:
        """The arc's point whose offset cutter centre stands at ``x``."""
        cx, cy = element["centre"]
        rho = math.dist(element["centre"], element["start"])
        part_x = cx + (x - cx) * rho / (rho + grow)
        return [part_x, cy - math.sqrt(rho**2 - (part_x - cx) ** 2)]

    right, left = hub_x + reach, hub_x - reach
    return [
        [
            bottom | {"start": cut_at(bottom, right, offset)},
            face_pos,
            land_pos,
            top | {"end": cut_at(top, right, -offset)},
        ],
        [
            top | {"start": cut_at(top, left, -offset)},
            land_neg,
            face_neg,
            bottom | {"end": cut_at(bottom, left, offset)},
        ],
    ]


def _inside(point: tuple[float, float], poly: list[tuple[float, float]]) -> bool:
    """Whether ``point`` lies inside the closed polygon ``poly`` (even-odd)."""
    x, y = point
    inside = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def _band(feature: dict[str, Any], *names: str) -> float:
    """BAND_FRACTION of the tightest printed band among ``names``."""
    return BAND_FRACTION * min(feature[n][1] - feature[n][0] for n in names)


def context(
    features: dict[str, Any], plan: dict[str, Any], shop: dict[str, Any], step_path: str
) -> dict[str, Any]:
    f = features["features"]
    p = plan["parameters"]
    z_under = f["broad_face_neg_z"]["plane"]["value"]
    thick = f["broad_face_pos_z"]["plane"]["value"] - z_under
    band = f["broad_face_pos_z"]["thickness"]
    if not band[0] <= thick <= band[1]:
        raise ValueError(
            f"model thickness {thick:.4f} is outside the printed band {band}"
        )
    blank = (
        p["blank_length_in"] * IN,
        p["blank_width_in"] * IN,
        p["blank_thickness_in"] * IN,
    )
    bl, bw, bt = blank
    bl_min, bl_max = p["blank_length_min_in"] * IN, p["blank_length_max_in"] * IN
    for key, expected in (
        ("blank_length_min_mm", bl_min),
        ("blank_length_max_mm", bl_max),
    ):
        if not math.isclose(p[key], expected, abs_tol=1e-2):
            raise ValueError(
                f"process.{key} {p[key]:g}, the recipe computes {expected:.3f}"
            )
    if not bl_min <= bl <= bl_max:
        raise ValueError(
            f"blank_length_in {p['blank_length_in']} is outside [{p['blank_length_min_in']}, {p['blank_length_max_in']}]"
        )
    b_min, b_max = p["blank_thickness_min_in"] * IN, p["blank_thickness_max_in"] * IN

    # Faces at fixed Z (Z is thickness): face 1 roughs off half the nominal
    # allowance less the finish stock, face 2 roughs to two finish stocks over
    # the finished thickness, then each face takes one finish stock (passes 3 and 4
    # of the face files, 03 and 04), so a nominal blank loses the same from each face. The plan's face
    # cuts take their depths from the same arithmetic (its prechips adapter,
    # cad.face_*_doc_mm); here the thinnest blank must still clean up.
    stock = p["face_finish_stock_mm"]
    z1 = bt - ((bt - thick) / 2 - stock)
    z2, z3 = thick + 2 * stock, thick + stock
    if b_min - z1 < FACE_SKIN_MIN_MM - 1e-6:
        raise ValueError(
            f"process.blank_thickness_min_in: face 1 roughs at Z {z1:.3f}, so a {b_min:.3f} mm blank "
            f"loses only {b_min - z1:.3f} mm there (< {FACE_SKIN_MIN_MM} mm): it may not clean up"
        )
    # The face cuts' declared depths (process parameters, so the measured
    # setting's envelope can be proved from the plan) are their deepest cuts:
    # rough, the thickest blank's first face or the second face, whichever is
    # deeper; finish, the finish stock on either face.
    for name, deepest in (
        ("face rough", max(b_max - z1, z1 - z2)),
        ("face finish", max(z2 - z3, z3 - thick)),
    ):
        declared = _cut(plan, name, "axial_doc_mm")
        if not math.isclose(declared, deepest, abs_tol=1e-3):
            raise ValueError(
                f"'{name}' axial_doc_mm {declared:g} is not its deepest cut, {deepest:.4f}"
            )
    # The faces overhang the fence, the clamps and the end stop: all must
    # stand below the lowest faced top.
    for name in ("fence_height_mm", "clamp_height_mm", "end_stop_height_mm"):
        if p[name] >= thick:
            raise ValueError(
                f"process.{name} {p[name]:.3f} is not below the faced top {thick:.3f}: the face overhang would cut it"
            )

    hub = f["hub_hole"]
    hub_x, hub_y = p["hub_x_mm"], -p["hub_y_mm"]
    # Model -> work frame: a translation (the hub at its plan place, the
    # underside on the plate).
    origin = [hub["at"][0] - hub_x, hub["at"][1] - hub_y, z_under]

    def xy(point):
        return [point[0] - origin[0], point[1] - origin[1]]

    top, bottom = f["top_arc"], f["bottom_arc"]
    land = {s: f[f"tip_land_{s}_x"] for s in ("neg", "pos")}
    end = {s: f[f"end_face_{s}_x"] for s in ("neg", "pos")}
    if (
        top["ends"][0][0] > top["ends"][1][0]
        or bottom["ends"][0][0] > bottom["ends"][1][0]
    ):
        raise ValueError("top_arc/bottom_arc ends are not listed -X first")
    # The outline anticlockwise: bottom arc -X to +X, +X end face, +X tip land,
    # top arc +X to -X, -X tip land, -X end face.
    elements = [
        {
            "name": "bottom_arc",
            "start": xy(bottom["ends"][0]),
            "end": xy(bottom["ends"][1]),
            "centre": xy(bottom["arc_centre"]),
            "tol": _band(bottom, "height_below_pivot", "radius"),
        },
        {
            "name": "end_face_pos_x",
            "start": xy(end["pos"]["foot"]),
            "end": xy(end["pos"]["corner"]),
            "tol": _band(end["pos"], "foot_station"),
        },
        {
            "name": "tip_land_pos_x",
            "start": xy(land["pos"]["corner"]),
            "end": xy(land["pos"]["inner_end"]),
            "tol": _band(land["pos"], "land_length", "corner_station"),
        },
        {
            "name": "top_arc",
            "start": xy(top["ends"][1]),
            "end": xy(top["ends"][0]),
            "centre": xy(top["arc_centre"]),
            "tol": _band(top, "height_above_pivot", "radius"),
        },
        {
            "name": "tip_land_neg_x",
            "start": xy(land["neg"]["inner_end"]),
            "end": xy(land["neg"]["corner"]),
            "tol": _band(land["neg"], "land_length", "corner_station"),
        },
        {
            "name": "end_face_neg_x",
            "start": xy(end["neg"]["corner"]),
            "end": xy(end["neg"]["foot"]),
            "tol": _band(end["neg"], "foot_station"),
        },
    ]
    for a, b in zip(elements, elements[1:] + elements[:1]):
        if math.dist(a["end"], b["start"]) > 1e-3:
            raise ValueError(
                f"outline not closed: {a['name']} ends {a['end']}, {b['name']} starts {b['start']}"
            )

    face_dia = _shop_tool(plan, shop, "face-mill")["diameter_mm"]
    if not math.isclose(p["face_cutter_dia_mm"], face_dia, abs_tol=1e-6):
        raise ValueError(
            f"process.face_cutter_dia_mm {p['face_cutter_dia_mm']} is not the face mill's Ø{face_dia}"
        )
    em_eighth = _shop_tool(plan, shop, "em-eighth")["diameter_mm"]
    r = em_eighth / 2
    finish_stock = p["outline_finish_stock_mm"]
    if not math.isclose(
        _cut(plan, "outline finish", "radial_woc_mm"), finish_stock, abs_tol=1e-6
    ):
        raise ValueError(
            "'outline finish' radial_woc_mm is not process.outline_finish_stock_mm"
        )
    # ch-rocker-strap-06-outline frame: the part's underside on the bond's stack (blue tape, CA
    # glue, blue tape), so every part Z rises by the stack. The file is posted
    # on the nominal stack; the operator checks blank 1's stack against the
    # record's band. Rough and finish stop at the onion skin; the through
    # pass cuts the skin and into the stack, never the plate.
    stack = p["tape_stack_mm"]
    stack_band = (p["tape_stack_min_mm"], p["tape_stack_max_mm"])
    if p["tape_thickness_mm"] != stack:
        raise ValueError(
            "process.tape_thickness_mm (the adapter's name for the stack) is not process.tape_stack_mm"
        )
    if not stack_band[0] < stack < stack_band[1]:
        raise ValueError(f"tape stack {stack} is outside its band {stack_band}")
    top4 = stack + thick
    skin = stack + p["outline_skin_mm"]
    through = stack - p["outline_breakthrough_mm"]
    if not 0 < through < stack < skin < top4:
        raise ValueError(
            f"stack {stack:.3f}, skin Z {skin:.3f}, through Z {through:.3f}: not plate < through < stack < skin < top {top4:.3f}"
        )
    # The through cut's Z is fixed over the plate; the strap's underside
    # stands at whatever stack the bond has. At both ends of the band the cut
    # must clear the strap's underside (binding at the thinnest stack) and
    # stop short of the plate (its Z does not move with the stack), each by
    # THROUGH_MARGIN_MM.
    for s in stack_band:
        if through > s - THROUGH_MARGIN_MM:
            raise ValueError(
                f"at a {s:.2f} mm stack the through cut at Z {through:.3f} is not {THROUGH_MARGIN_MM} mm below the strap's underside"
            )
        if through < THROUGH_MARGIN_MM:
            raise ValueError(
                f"at a {s:.2f} mm stack the through cut at Z {through:.3f} is not {THROUGH_MARGIN_MM} mm above the plate"
            )
    # The highest the strap's top stands: the thickest stack. Rapids and the
    # bushing's clearance are judged there.
    top4_max = stack_band[1] + thick
    origin4 = [origin[0], origin[1], z_under - stack]

    # The rough slot reaches 2r + finish stock outside the part: it must stay
    # inside the blank at the far edge and the ends (the waste frame stays
    # whole on the tape). On the fence side the notches and the clearing
    # below take over.
    samples = [pt for e in elements for pt in _outline_samples(e)]
    reach = em_eighth + finish_stock
    margins = {
        "far edge": min(y for _x, y in samples) + bw - reach,
        "left end": min(x for x, _y in samples) - reach,
        "right end": bl_min - max(x for x, _y in samples) - reach,
    }
    broken = {k: round(v, 3) for k, v in margins.items() if v <= 0}
    if broken:
        raise ValueError(f"the outline slot breaks out of the blank at {broken} mm")
    if margins["right end"] < p["sliver_width_min_mm"]:
        raise ValueError(
            f"at blank_length_min_in {p['blank_length_min_in']}, the right-end waste strip is "
            f"{margins['right end']:.3f} mm (< sliver_width_min_mm {p['sliver_width_min_mm']})"
        )

    # Tape seams run along X, each layer's at its distance from the fence face
    # (plan tape_seam_*_mm). The two layers' seams sit apart, and at no X do
    # both lie in the slot's band (outside the part, within the rough slot's
    # reach of its edge): no cut rides on a seam of both layers.
    seam_blank, seam_plate = -p["tape_seam_blank_mm"], -p["tape_seam_plate_mm"]
    if abs(seam_blank - seam_plate) < SEAM_OFFSET_MIN_MM:
        raise ValueError(
            f"the blank's and the plate's tape seams are {abs(seam_blank - seam_plate):.2f} mm apart (< {SEAM_OFFSET_MIN_MM})"
        )

    def in_slot(x: float, y: float) -> bool:
        near = [pt for pt in samples if abs(pt[0] - x) < reach]
        return (
            bool(near)
            and min(math.dist((x, y), pt) for pt in near) < reach
            and not _inside((x, y), samples)
        )

    both = [
        x
        for x in _steps(0.0, bl, 0.5)
        if in_slot(x, seam_blank) and in_slot(x, seam_plate)
    ]
    if both:
        raise ValueError(
            f"both tape seams lie in the outline slot at X {both[0]:.1f}-{both[-1]:.1f}"
        )

    outline_rpm, outline_feed, outline_flutes = _setting(plan, shop, "outline rough")
    for name in (
        "outline tips",
        "outline finish",
        "outline through",
        "fence sliver",
        "front sliver",
    ):
        if _setting(plan, shop, name) != (outline_rpm, outline_feed, outline_flutes):
            raise ValueError(
                f"'{name}' runs at another setting than 'outline rough': one job, one speed"
            )
    plunge_rpm, outline_plunge = _cut_feed(plan, "outline plunge")
    if plunge_rpm != outline_rpm:
        raise ValueError(
            f"'outline plunge' at {plunge_rpm:g} rpm, the outline at {outline_rpm:g}"
        )
    # The first lap alone meets the stock where it stands: the thickest stack
    # and strap, the tool as low as the length check passes, take it no deeper
    # than the later laps the bond is judged on.
    rough_max = _cut(plan, "outline rough", "axial_doc_mm")
    first_step = p["outline_first_step_mm"]
    tool_low = p["length_check_gap_mm"] - p["length_check_go_mm"]
    thick_over = f["broad_face_pos_z"]["thickness"][1] - thick
    first_deepest = first_step + (top4_max - top4) + thick_over + tool_low
    if first_deepest > rough_max:
        raise ValueError(
            f"outline_first_step_mm {first_step:.3f}: the first lap may cut {first_deepest:.3f} deep, over the laps' {rough_max:.3f}"
        )
    first_z = top4 - first_step
    rough_step, rough_levels = _levels(first_z, skin, rough_max)
    # The finish takes the whole wall, top to skin, in one level (the plan's
    # cut binds that depth to its prechips adapter, cad.outline_wall_depth_mm).
    finish_step, finish_levels = top4 - skin, [skin]
    through_step, through_levels = _levels(
        skin, through, _cut(plan, "outline through", "axial_doc_mm")
    )
    if len(rough_levels) != 2 or len(through_levels) != 1:
        raise ValueError(
            f"the outline takes {len(rough_levels)} laps after the first and {len(through_levels)} through cuts: PROGRAMS names two and one"
        )
    # Round each tip the strap's slanted end leaves less tape under the lift,
    # so every full-width cut goes down there in two halves: a pass round both
    # tips to half its depth, then the lap itself.
    tips_from = p["outline_tips_from_mm"]
    laps = [
        (top4, first_z, r + finish_stock),
        (first_z, rough_levels[0], r + finish_stock),
        (rough_levels[0], skin, r + finish_stock),
        (skin, through, r),
    ]
    flange_top = top4_max + p["bushing_stack_height_mm"]
    clear4 = flange_top + SAFE_MM
    tips = []
    for start, final, offset in laps:
        z = (start + final) / 2
        gcode = []
        for run in _tip_runs(elements, hub_x, tips_from, offset):
            begin, *feeds = _offset_run(run, offset)
            gcode += [
                f"G0 Z{clear4:.4f}",
                f"G0 {begin}",
                f"G0 Z{top4 + SAFE_MM:.4f}",
                f"G1 Z{z:.4f} F{{plunge}}",
                *feeds,
            ]
        gcode.append(f"G0 Z{clear4:.4f}")
        tips.append({"z": z, "offset": offset, "gcode": gcode})
    tip_max = _cut(plan, "outline tips", "axial_doc_mm")
    deepest_tip = max(
        first_deepest - first_step / 2, *((a - b) / 2 for a, b, _o in laps[1:])
    )
    if deepest_tip > tip_max:
        raise ValueError(
            f"'outline tips' axial_doc_mm {tip_max:g}: a tip pass may cut {deepest_tip:.3f} deep"
        )
    relief_mm2 = math.pi * p["ref_relief_dia_mm"] ** 2 / 4
    strap_width, areas = _patch_areas(elements, relief_mm2)
    middle = math.dist(top["arc_centre"], top["ends"][0]) + strap_width / 2
    inner_centre = middle - strap_width / 2 - r - finish_stock
    lift = _lift_n_per_mm(
        em_eighth,
        outline_feed / outline_rpm / outline_flutes,
        outline_flutes,
        em_eighth,
        _shop_tool(plan, shop, "em-eighth")["helix_deg"],
    )
    tip_bond = _check_tip_bond(
        areas,
        # A patch centred nearer the hub than this reaches under the washer.
        strap_width / 2 + p["hub_relief_dia_mm"] / 2,
        # The top arc's side, where a lap's full depth comes nearest the end.
        math.asin(tips_from / inner_centre) * middle,
        lift,
        p["bond_accepted_tensile_mpa"],
        [
            ("lap 1", first_deepest, first_deepest - first_step / 2),
            *(
                (name, a - b, (a - b) / 2)
                for name, (a, b, _o) in zip(("lap 2", "lap 3", "through cut"), laps[1:])
            ),
            # A side cut: its lift goes with its width as well as its depth.
            ("finish pass", *[finish_step * finish_stock / em_eighth] * 2),
        ],
    )

    # The bushing's flange stands on the part round the hub: the cutter's
    # edge on the finish pass (the part edge) must keep the plan's clearance.
    hub_xy = (hub_x, hub_y)
    keep = p["bushing_flange_dia_mm"] / 2 + p["bushing_clearance_mm"]
    nearest = min(math.dist(hub_xy, pt) for pt in samples)
    if nearest < keep:
        raise ValueError(
            f"the outline passes {nearest:.3f} from the hub, inside the bushing flange's {keep:.3f}"
        )

    # Fence sliver: under each tip the rough slot leaves a strip of blank
    # against the fence narrower than the plan's sliver_width_min_mm. In each
    # notch (hub_x -/+ the plan's inner..outer, the cutter centre a radius
    # inside it) rings concentric with the top arc, each a radial step
    # farther out, clear it from the through slot's edge (2r off the part;
    # the first ring's inner edge one step off it, clear of the finish stock)
    # out past the fence face, every level down to the through depth. The
    # cutter crosses Y0 only inside a notch, which is at least a cutter
    # diameter deep. Fence-side ring first, so each later ring has the waste
    # on its part side only; each runs the top arc's way (+X to -X).
    notch_depth, notch_floor = p["fence_notch_depth_mm"], p["fence_notch_floor_z_mm"]
    if notch_depth < em_eighth or notch_floor >= through:
        raise ValueError(
            f"fence notch {notch_depth:.3f} deep with its floor at Z {notch_floor:.3f}: needs >= {em_eighth:.3f} deep, floor below Z {through:.3f}"
        )
    woc = _cut(plan, "fence sliver", "radial_woc_mm")
    if not finish_stock < woc <= em_eighth:
        raise ValueError(
            f"'fence sliver' radial_woc_mm {woc} is not between the finish stock and the cutter"
        )
    _sliver_step, sliver_levels = _levels(
        top4, through, _cut(plan, "fence sliver", "axial_doc_mm")
    )
    cx, cy = xy(top["arc_centre"])
    top_radius = math.dist((cx, cy), xy(top["ends"][0]))
    if cy <= 0:
        raise ValueError("the top arc's centre is not on the fence side")
    inner, outer = p["fence_notch_inner_mm"], p["fence_notch_outer_mm"]
    notches = [[hub_x - outer, hub_x - inner], [hub_x + inner, hub_x + outer]]
    # Outside the notches the strip the rough slot leaves against the fence
    # stays at least sliver_width_min_mm wide: no thin sliver left in place.
    strip_min = p["sliver_width_min_mm"]
    for x in _steps(0.0, bl, 0.5):
        if any(a <= x <= b for a, b in notches):
            continue
        edge = max(
            (
                y + math.sqrt(reach**2 - (sx - x) ** 2)
                for sx, y in samples
                if abs(sx - x) < reach
            ),
            default=-bw,
        )
        if -edge < strip_min:
            raise ValueError(
                f"at X {x:.2f}, outside the fence notches, the rough slot leaves a {-edge:.3f} mm strip against the fence (< sliver_width_min_mm {strip_min})"
            )
    sliver_gcode: list[str] = []
    clearing, cleared = [], []
    for a, b in notches:
        lo, hi = a + r, b - r
        if not 0 <= a < lo < hi < b <= bl:
            raise ValueError(
                f"fence notch X [{a}, {b}] is not inside the blank, a cutter wide"
            )
        low_x = min(max(cx, lo), hi)  # where the rings lie farthest from the fence
        rings = []
        for k in itertools.count(1):
            rho = top_radius - (r + k * woc)
            if k * woc > bw:
                raise ValueError(f"the rings in notch [{a}, {b}] never reach the fence")
            half = math.sqrt(rho**2 - (cy - r) ** 2)  # the disk leaves the blank
            x0, x1 = max(lo, cx - half), min(hi, cx + half)
            if x0 < x1:
                rings.append((rho, x0, x1))
            if cy - math.sqrt(rho**2 - (low_x - cx) ** 2) + r >= 0:
                break
        for z in sliver_levels:
            for rho, x0, x1 in reversed(rings):
                y0 = cy - math.sqrt(rho**2 - (x0 - cx) ** 2)
                y1 = cy - math.sqrt(rho**2 - (x1 - cx) ** 2)
                sliver_gcode += [
                    f"G0 Z{clear4:.4f}",
                    f"G0 X{x1:.4f} Y{y1:.4f}",
                    f"G0 Z{top4 + SAFE_MM:.4f}",
                    f"G1 Z{z:.4f} F{{plunge}}",
                    f"G2 X{x0:.4f} Y{y0:.4f} I{cx - x1:.4f} J{cy - y1:.4f} F{{feed}}",
                ]
        sliver_gcode.append(f"G0 Z{clear4:.4f}")
        clearing.append({"x": [lo, hi], "levels": sliver_levels})
        # The blank between the through slot (2r off the top arc) and the
        # fence, over the X the cutter centre reaches.
        cleared += [
            [x, y]
            for x in _steps(lo, hi, 0.5)
            for y in _steps(-bw, 0.0, 0.25)
            if math.dist((cx, cy), (x, y)) < top_radius - em_eighth - 0.01
        ]

    # Front sliver (#3938): under the hub the rough slot narrows the front
    # waste below sliver_width_min_mm (1.58 mm on a 1.500 blank, 1.48 mm on a
    # 1.496 bar). Across hub_x +/- front_sliver_half_mm concentric rings about
    # the bottom arc clear it from the through slot's outer edge (2r off the
    # bottom arc) out past the blank's front edge (-bw), down to the through
    # depth, before outline_rough runs. Outermost ring first, running the
    # bottom arc's way (-X to +X, G3, conventional with the part on the left).
    front_woc = _cut(plan, "front sliver", "radial_woc_mm")
    if not finish_stock < front_woc <= em_eighth:
        raise ValueError(
            f"'front sliver' radial_woc_mm {front_woc} is not between the finish stock and the cutter"
        )
    _front_step, front_sliver_levels = _levels(
        top4, through, _cut(plan, "front sliver", "axial_doc_mm")
    )
    bcx, bcy = xy(bottom["arc_centre"])
    bottom_radius = math.dist((bcx, bcy), xy(bottom["ends"][0]))
    if bcy <= 0:
        raise ValueError("the bottom arc's centre is not on the fence side")
    front_half = p["front_sliver_half_mm"]
    fa, fb = hub_x - front_half, hub_x + front_half
    flo, fhi = fa + r, fb - r
    if not 0 <= fa < flo < fhi < fb <= bl:
        raise ValueError(
            f"front sliver X [{fa}, {fb}] is not inside the blank, a cutter wide"
        )
    # Outside the front-sliver span the front waste stays at least
    # sliver_width_min_mm wide (even on a bar .004 under nominal width).
    bw_min = bw - 0.004 * IN
    for x in _steps(0.0, bl, 0.5):
        if flo <= x <= fhi:
            continue
        edge = min(
            (
                y - math.sqrt(reach**2 - (sx - x) ** 2)
                for sx, y in samples
                if abs(sx - x) < reach
            ),
            default=0.0,
        )
        if bw_min + edge < strip_min:
            raise ValueError(
                f"at X {x:.2f}, outside the front-sliver window, the rough slot leaves a {bw_min + edge:.3f} mm strip against the front edge on a narrow bar (< sliver_width_min_mm {strip_min})"
            )
    # Conservative bond area of one front-waste half strictly under bottom_arc,
    # outside the front-sliver window (symmetric left and right halves).
    bot_left_x = xy(bottom["ends"][0])[0]
    if bot_left_x >= fa:
        raise ValueError(
            f"front sliver left edge X {fa:.2f} reaches past bottom_arc end X {bot_left_x:.2f}"
        )
    n_area = 400
    dx_area = (fa - bot_left_x) / n_area
    half_area = sum(
        max(
            0.0,
            bw
            + (
                bcy
                - math.sqrt(
                    (bottom_radius + reach) ** 2
                    - (bot_left_x + (k + 0.5) * dx_area - bcx) ** 2
                )
            ),
        )
        * dx_area
        for k in range(n_area)
    )
    if not math.isclose(p["front_waste_half_area_mm2"], half_area, abs_tol=1.0):
        raise ValueError(
            f"process.front_waste_half_area_mm2 {p['front_waste_half_area_mm2']:g}, recipe computes {half_area:.1f}"
        )
    high_x = flo if abs(flo - bcx) >= abs(fhi - bcx) else fhi
    front_rings = []
    for k in itertools.count(1):
        rho = bottom_radius + (r + k * front_woc)
        if k * front_woc > bw:
            raise ValueError("the front-sliver rings never reach the front edge")
        # Stop when this ring's outer edge clears -bw even at the ends of the span.
        front_rings.append((rho, flo, fhi))
        if bcy - math.sqrt(rho**2 - (high_x - bcx) ** 2) - r <= -bw:
            break
    front_gcode: list[str] = []
    for z in front_sliver_levels:
        for rho, x0, x1 in reversed(front_rings):
            y0 = bcy - math.sqrt(rho**2 - (x0 - bcx) ** 2)
            y1 = bcy - math.sqrt(rho**2 - (x1 - bcx) ** 2)
            front_gcode += [
                f"G0 Z{clear4:.4f}",
                f"G0 X{x0:.4f} Y{y0:.4f}",
                f"G0 Z{top4 + SAFE_MM:.4f}",
                f"G1 Z{z:.4f} F{{plunge}}",
                f"G3 X{x1:.4f} Y{y1:.4f} I{bcx - x0:.4f} J{bcy - y0:.4f} F{{feed}}",
            ]
    front_gcode.append(f"G0 Z{clear4:.4f}")
    clearing.append({"x": [flo - 0.01, fhi + 0.01], "levels": front_sliver_levels})
    cleared += [
        [x, y]
        for x in _steps(flo, fhi, 0.5)
        for y in _steps(-bw, 0.0, 0.25)
        if math.dist((bcx, bcy), (x, y)) > bottom_radius + em_eighth + 0.01
    ]

    # Keep-outs: the fence (Y0 to its width, up to its height) but for the
    # notches, the notches' back walls and floors, and the bushing.
    fence_y, fence_top = [0.0, p["fence_width_mm"]], p["fence_height_mm"]
    plate_x = [p["plate_start_x_mm"], p["plate_start_x_mm"] + p["plate_length_mm"]]
    edges = [plate_x[0], *[x for n in notches for x in n], plate_x[1]]
    fixtures = [
        {"name": "fence", "x": [x0, x1], "y": fence_y, "z_top": fence_top}
        for x0, x1 in zip(edges[::2], edges[1::2])
    ]
    for a, b in notches:
        fixtures.append(
            {
                "name": "notch floor",
                "x": [a, b],
                "y": [0.0, notch_depth],
                "z_top": notch_floor,
            }
        )
        if notch_depth < fence_y[1]:
            fixtures.append(
                {
                    "name": "notch wall",
                    "x": [a, b],
                    "y": [notch_depth, fence_y[1]],
                    "z_top": fence_top,
                }
            )
    bushing = {"name": "bushing", "centre": hub_xy, "radius": keep, "z_top": flange_top}

    # Hub hole: spot (#2 centre drill), drill and ream through into the plate's
    # relief hole.
    if p["spot_point_deg"] != CENTRE_DRILL["point_deg"]:
        raise ValueError(
            f"spot_point_deg {p['spot_point_deg']} is not the #2 centre drill's {CENTRE_DRILL['point_deg']}"
        )
    spot_dia = p["spot_dia_mm"]
    if not CENTRE_DRILL["pilot_mm"] < spot_dia <= CENTRE_DRILL["body_mm"]:
        raise ValueError(
            f"spot_dia_mm {spot_dia:.3f} is not on the #2 centre drill's countersink"
        )
    spot_depth = CENTRE_DRILL["pilot_length_mm"] + (
        spot_dia - CENTRE_DRILL["pilot_mm"]
    ) / 2 / math.tan(math.radians(CENTRE_DRILL["point_deg"] / 2))
    drill_dia = _shop_tool(plan, shop, "hub-drill")["diameter_mm"]
    reamer_dia = _shop_tool(plan, shop, "hub-reamer")["diameter_mm"]
    if not hub["dia"][0] <= reamer_dia <= hub["dia"][1]:
        raise ValueError(
            f"reamer Ø{reamer_dia} is outside the hub hole's band {hub['dia']}"
        )
    if not drill_dia < reamer_dia < p["hub_relief_dia_mm"]:
        raise ValueError(
            f"drill Ø{drill_dia}, reamer Ø{reamer_dia} and the plate's relief Ø{p['hub_relief_dia_mm']} are not in that order"
        )
    drill_tip, ream_tip = p["drill_tip_z_mm"], p["ream_tip_z_mm"]
    if drill_tip > -drill_dia / 2 / math.tan(math.radians(59)) or ream_tip >= 0:
        raise ValueError(
            f"drill tip Z {drill_tip:.3f} / reamer tip Z {ream_tip:.3f}: the full diameter does not pass the strap's underside"
        )
    import cam_nc

    if -ream_tip <= cam_nc.ream_full_diameter_past_min_mm(plan, "hub-reamer"):
        raise ValueError(
            f"reamer tip Z {ream_tip:.3f}: its full diameter does not reach the strap's underside (cnc.ream-full-diameter)"
        )
    # The relief is a counterbore with the bushing screw's tapped hole in its
    # floor: both tips stop the plan's clearance above that floor.
    relief_floor = -p["hub_relief_depth_mm"]
    lowest_tip = relief_floor + p["relief_floor_clearance_mm"]
    # Both ends run out into the relief, wider than either; its floor is the
    # first solid below them.
    cam_nc.ream_end_face_clear(
        "hub-reamer",
        ream_tip,
        drill_tip + drill_dia / 2 / math.tan(math.radians(59)),
        0.0,
        relief_floor,
    )
    if min(drill_tip, ream_tip) < lowest_tip:
        raise ValueError(
            f"drill tip Z {drill_tip:.3f} / reamer tip Z {ream_tip:.3f} below Z {lowest_tip:.3f}, the relief floor {relief_floor:.3f} plus its clearance"
        )
    # The three #47 holes, in the hub hole's clamping: spotted by the same
    # centre drill on its pilot's point, drilled into the plate's blind
    # reliefs under them. The two reference holes, then the rod-pin hole.
    refs = [xy(f[f"ref_hole_{side}_x"]["at"]) for side in ("neg", "pos")]
    rod = xy(f["rod_hole"]["at"])
    holes_47 = [*refs, rod]
    ref_band = f["ref_hole_pos_x"]["dia"]
    ref_dia = _shop_tool(plan, shop, "drill-47")["diameter_mm"]
    if not ref_band[0] - DRILL_TABLE_ROUNDING_MM <= ref_dia <= ref_band[1]:
        raise ValueError(f"#47 Ø{ref_dia} is outside the reference holes' band {ref_band}")
    ref_spot_dia = p["ref_spot_dia_mm"]
    if not ref_spot_dia < min(CENTRE_DRILL["pilot_mm"], ref_dia):
        raise ValueError(
            f"ref_spot_dia_mm {ref_spot_dia:.3f} is not a point spot under the centre drill's pilot and the #47"
        )
    for name, dia in (
        ("ref spot", ref_spot_dia),
        ("rod spot", ref_spot_dia),
        ("ref drill", ref_dia),
        ("rod drill", ref_dia),
    ):
        if not math.isclose(_cut(plan, name, "cutter_dia_mm"), dia, abs_tol=1e-6):
            raise ValueError(f"'{name}' cutter_dia_mm is not its tool's Ø{dia}")
    ref_spot_depth = ref_spot_dia / 2 / math.tan(math.radians(CENTRE_DRILL["pilot_point_deg"] / 2))
    ref_tip = p["ref_drill_tip_z_mm"]
    if ref_tip > -ref_dia / 2 / math.tan(math.radians(DRILL_POINT_DEG / 2)):
        raise ValueError(
            f"ref_drill_tip_z_mm {ref_tip:.3f}: the #47's full diameter does not pass the strap's underside"
        )
    if ref_tip < -p["ref_relief_depth_mm"] + p["relief_floor_clearance_mm"]:
        raise ValueError(
            f"ref_drill_tip_z_mm {ref_tip:.3f} is under the relief's floor plus its clearance"
        )
    # The first blank's reading over a pin in the hub hole and one in a
    # reference hole (plan check-hub-pins): the nominal centres, half of each
    # pin, the drawing's .005.
    over = math.dist(refs[0], (hub_x, hub_y)) / IN + (0.400 + 0.078) / 2
    for key, value in (("min", over - 0.005), ("max", over + 0.005)):
        if not math.isclose(p[f"ref_pins_over_{key}_in"], value, abs_tol=5e-4):
            raise ValueError(
                f"process.ref_pins_over_{key}_in {p[f'ref_pins_over_{key}_in']:.3f}, the recipe computes {value:.4f}"
            )
    # The rod-pin hole's (plan check-rod-pin): its height over the hub hole is
    # read on the surface plate, so the calipers' centre distance carries the
    # rest, the drawing's band along the strap.
    apart = math.dist(rod, (hub_x, hub_y)) / IN
    rod_band = f["rod_hole"]["x_from_pivot"]
    for key, value in (
        ("min", apart - (rod_band[1] - rod_band[0]) / 2 / IN),
        ("max", apart + (rod_band[1] - rod_band[0]) / 2 / IN),
    ):
        if not math.isclose(p[f"rod_centres_{key}_in"], value, abs_tol=1e-4):
            raise ValueError(
                f"process.rod_centres_{key}_in {p[f'rod_centres_{key}_in']:.4f}, the recipe computes {value:.4f}"
            )
    spot_rpm, spot_feed = _cut_feed(plan, "hub spot")
    for name in ("ref spot", "rod spot"):
        if _cut_feed(plan, name) != (spot_rpm, spot_feed):
            raise ValueError(f"{name!r} runs at another speed or feed than 'hub spot': one tool, one section")
    ref_rpm, ref_feed = _cut_feed(plan, "ref drill")
    if _cut_feed(plan, "rod drill") != (ref_rpm, ref_feed):
        raise ValueError("'rod drill' runs at another speed or feed than 'ref drill': one tool, one section")
    drill_rpm, drill_feed = _cut_feed(plan, "hub drill")
    ream_rpm, ream_feed = _cut_feed(plan, "hub ream")
    face_rpm, face_feed, face_flutes = _setting(plan, shop, "face rough")
    if _setting(plan, shop, "face finish") != (face_rpm, face_feed, face_flutes):
        raise ValueError("'face finish' runs at another setting than 'face rough'")
    import _cam_face

    face_corner = _cam_face.corner_mm(next(t["ref"] for t in plan["tools"] if t["id"] == "face-mill"))
    faces = {}
    for key, name in (("rough", "face rough"), ("finish", "face finish")):
        woc = _cut(plan, name, "radial_woc_mm")
        ys = _cam_face.stations((-bw, 0.0), face_dia / 2, face_corner, woc, FACE_OVERHANG_MM)
        # One pass a file: the face files hold one each (FACE_PASSES).
        if len(ys) != 1:
            raise ValueError(
                f"'{name}': the {face_dia:.3f} mm cutter faces the {bw:.3f} mm blank in {len(ys)} passes at "
                f"radial_woc_mm {woc:.3f}; one pass a file takes the blank's whole width"
            )
        faces[key] = {"woc": woc, "y": ys[0]}
    face_r = face_dia / 2
    face_y = faces["rough"]["y"]
    # The jaws grip the plate's back face (behind the fence) and its front
    # face; their tops stand over the faced top, so the sweep stays inside
    # both. Over the fence, the clamps and the end stop it passes above them
    # (checked above).
    plate_back = p["fence_width_mm"]
    plate_front = -(p["plate_width_mm"] - p["fence_width_mm"])
    if face_y + face_r > plate_back - FACE_CLEAR_MM or face_y - face_r < plate_front + FACE_CLEAR_MM:
        raise ValueError(
            f"the face cutter sweeps Y {face_y - face_r:.2f}..{face_y + face_r:.2f}: not {FACE_CLEAR_MM} mm "
            f"inside the jaws' faces at Y {plate_front:.2f} and {plate_back:.2f}"
        )
    # Where the Tri Fly's insert sets Z0 (plan load-fly-cutter, the plate
    # bare): its whole sweep off the fence face (the fence stands over the insert's
    # leaf) and the plate's front edge, off the raised end stop (X < 0) and
    # the plate's right end, and off the clamp pockets; the insert turned to
    # -X on bare plate, off the counterbore and the reference holes' reliefs.
    zx, zy = p["face_zero_x_mm"], -p["face_zero_y_mm"]
    if zy + face_r > -FACE_CLEAR_MM or zy - face_r < plate_front + FACE_CLEAR_MM:
        raise ValueError(
            f"the Tri Fly's zero at Y {zy:.2f} sweeps Y {zy - face_r:.2f}..{zy + face_r:.2f}: not {FACE_CLEAR_MM} mm "
            f"off the fence face and the plate's front edge {plate_front:.2f}"
        )
    plate_end = p["plate_start_x_mm"] + p["plate_length_mm"]
    if zx - face_r < FACE_CLEAR_MM or zx + face_r > plate_end - FACE_CLEAR_MM:
        raise ValueError(
            f"the Tri Fly's zero at X {zx:.2f} sweeps X {zx - face_r:.2f}..{zx + face_r:.2f}: not {FACE_CLEAR_MM} mm "
            f"inside the end stop's face at X 0 and the plate's right end {plate_end:.2f}"
        )
    half_pocket = p["clamp_pocket_length_mm"] / 2
    for k in range(1, 5):
        station = p[f"clamp_{k}_x_mm"]
        if abs(zx - station) < face_r + half_pocket + FACE_CLEAR_MM:
            raise ValueError(
                f"the Tri Fly's zero at X {zx:.2f} sweeps within {FACE_CLEAR_MM} mm of clamp pocket {k} at X {station:.2f}"
            )
    insert = (zx - face_r, zy)
    if math.dist(insert, (hub_x, hub_y)) < p["hub_relief_dia_mm"] / 2 + FACE_CLEAR_MM:
        raise ValueError(
            f"the Tri Fly's insert at X {insert[0]:.2f} Y {insert[1]:.2f} is not {FACE_CLEAR_MM} mm clear of the counterbore"
        )
    if min(math.dist(insert, hole) for hole in holes_47) < p["ref_relief_dia_mm"] / 2 + FACE_CLEAR_MM:
        raise ValueError(
            f"the Tri Fly's insert at X {insert[0]:.2f} Y {insert[1]:.2f} is not {FACE_CLEAR_MM} mm clear of a #47 relief"
        )
    # Each face: one pass, fed -X from beside the blank's right end to past
    # its left, the cutter a radius and the approach clear of both ends.
    face_x = (bl + face_r + APPROACH_MM, -(face_r + APPROACH_MM))
    if bl_max > plate_end:
        raise ValueError(
            f"blank_length_max_in {p['blank_length_max_in']} ({bl_max:.2f} mm) overhangs the sub-plate end {plate_end:.2f} mm"
        )
    if bl_max >= face_x[0] - face_r:
        raise ValueError(
            f"blank_length_max_in {p['blank_length_max_in']} ({bl_max:.2f} mm) reaches the Tri Fly plunge at X {face_x[0] - face_r:.2f} mm"
        )

    def _face_gcode(height: float, stock_top: float) -> list[str]:
        return [
            f"G0 Z{FACE_LIFT_MM:.4f}",
            f"G0 X{face_x[0]:.4f} Y{face_y:.4f}",
            f"G0 Z{stock_top + SAFE_MM:.4f}",
            f"G1 Z{height:.4f} F{{plunge}}",
            f"G1 X{face_x[1]:.4f} F{{feed}}",
            f"G0 Z{FACE_LIFT_MM:.4f}",
        ]

    names = {t["id"]: t["name"] for t in plan["tools"]}
    numbers = {
        t["id"]: n
        for n, t in enumerate((t for t in plan["tools"] if t["id"] in CAM_TOOLS), 1)
    }
    missing = sorted(set(CAM_TOOLS) - set(numbers))
    if missing:
        raise ValueError(f"plan tools lack {missing}")

    # The tool-length check (owner ruling 2026-12-07, Pedro: "Tool-length
    # check"): the through cut stops only the tape stack's height less the
    # breakthrough above the plate top, so a wrong tool-setter length scores
    # the plate the blank seats on. Right after the 1/8 in end mill's M6 the
    # file stops it, spindle off, at the gap over bare plate; the go feeler
    # slides under it and the no-go does not, or the operator aborts.
    cx, cy = p["length_check_x_mm"], p["length_check_y_mm"]
    gap = p["length_check_gap_mm"]
    go, no_go = p["length_check_go_mm"], p["length_check_no_go_mm"]
    if not 0 < go < gap < no_go:
        raise ValueError(f"length check: go {go} < gap {gap} < no-go {no_go} does not hold")
    if through - (gap - go) <= 0:
        raise ValueError(
            f"length check: a cutter {gap - go:.4f} mm long still passes, and the through cut at Z {through:.4f} then reaches the plate"
        )
    r8th = em_eighth / 2
    window_x = (p["clamp_1_x_mm"] + half_pocket, p["clamp_2_x_mm"] - half_pocket)
    reach = max(r8th, LENGTH_CHECK_FEELER_HALF_WIDTH_MM) + LENGTH_CHECK_TAPE_CLEAR_MM
    if not window_x[0] + reach <= cx <= window_x[1] - reach:
        raise ValueError(f"length check X {cx} and its feeler are not {LENGTH_CHECK_TAPE_CLEAR_MM} mm inside the bare window X {window_x}")
    plate_mid = p["plate_start_x_mm"] + p["plate_length_mm"] / 2
    jaw_left = plate_mid - p["vise_jaw_width_mm"] / 2
    if cx + LENGTH_CHECK_FEELER_HALF_WIDTH_MM > jaw_left - LENGTH_CHECK_JAW_CLEAR_MM:
        raise ValueError(f"length check X {cx}: its feeler is not {LENGTH_CHECK_JAW_CLEAR_MM} mm clear of the vise jaw from X {jaw_left:.2f}")
    if (cy + r8th) > p["clamp_pocket_back_wall_y_mm"] - LENGTH_CHECK_TAPE_CLEAR_MM:
        raise ValueError(f"length check Y {cy} is not {LENGTH_CHECK_TAPE_CLEAR_MM} mm in front of the tape cut at the pockets' back walls")
    if (cy - r8th) - plate_front < LENGTH_CHECK_BEHIND_PLATE_FRONT_MIN_MM:
        raise ValueError(f"length check Y {cy} is not {LENGTH_CHECK_BEHIND_PLATE_FRONT_MIN_MM} mm behind the plate's front edge")
    gap_in, go_in, no_go_in = (f"{v / IN:.3f}".lstrip("0") for v in (gap, go, no_go))
    length_check_gcode = [
        f"G0 Z{FACE_LIFT_MM:.3f}",
        f"G0 X{cx:.4f} Y{cy:.4f}",
        f"G0 Z{top4_max + SAFE_MM:.4f}",
        f"G1 Z{gap:.4f} F{outline_plunge:.1f}",
        f"%msg PAUSE: SPINDLE OFF AT ITS SWITCH, STOPPED. LENGTH CHECK, THE CUTTER {gap_in} OVER THE BARE SPOT BETWEEN CLAMP POCKETS 1 AND 2: THE {go_in}"
        f" FEELER SLIDES UNDER IT, THE {no_go_in} DOES NOT. EITHER FAILS: ABORT, CLEAN THE TOOL SETTER, RUN THE FILE AGAIN. BOTH PASS: SPINDLE ON, CYCLE START",
        "M0",
        f"G1 Z{top4_max + SAFE_MM:.4f} F{outline_plunge:.1f}",
        f"G0 Z{FACE_LIFT_MM:.3f}",
    ]
    import _cam_fixtures

    vise_rec = shop["workholding"]["vise-pm-6"]
    plate_x0 = p["plate_start_x_mm"]
    plate_l = p["plate_length_mm"]
    plate_w = p["plate_width_mm"]
    fence_w = p["fence_width_mm"]
    vise_sol = _cam_fixtures.vise_solids(
        vise_rec,
        across=plate_w,
        parallel_height=p["parallel_height_mm"],
        x_centre=plate_x0 + plate_l / 2,
        y_fixed=fence_w,
        z_base=-p["plate_top_height_mm"],
    )
    fence_solid = _cam_fixtures.box(
        "the sub-plate fence", (plate_x0, plate_x0 + plate_l), (0.0, fence_w), (0.0, p["fence_height_mm"])
    )
    end_stop = _cam_fixtures.box(
        "the sub-plate end stop", (plate_x0, 0.0), (fence_w - plate_w, 0.0), (0.0, p["end_stop_height_mm"])
    )
    # Facing passes intentionally sweep over the sub-plate's low fence, end stop,
    # and 4 Pitbull 26000 edge clamps at the designed strap thickness clearance
    # (0.483 mm over fence/stop and 0.584 mm over clamps on 04-face-2-finish,
    # guarded by lines 335-339); top_clearance preserves overlap detection while
    # holding the vertical floor to each fixture's designed clearance.
    face_fence_cl = max(0.1, round(thick - p["fence_height_mm"] - 0.05, 3))
    face_stop_cl = max(0.1, round(thick - p["end_stop_height_mm"] - 0.05, 3))
    face_clamp_cl = max(0.1, round(thick - p["clamp_height_mm"] - 0.05, 3))
    face_fence_solid = _cam_fixtures.box(
        "the sub-plate fence",
        (plate_x0, plate_x0 + plate_l),
        (0.0, fence_w),
        (0.0, p["fence_height_mm"]),
        top_clearance=face_fence_cl,
    )
    face_end_stop = _cam_fixtures.box(
        "the sub-plate end stop",
        (plate_x0, 0.0),
        (fence_w - plate_w, 0.0),
        (0.0, p["end_stop_height_mm"]),
        top_clearance=face_stop_cl,
    )
    edge_clamps = [
        _cam_fixtures.box(
            f"edge clamp {k}",
            (p[f"clamp_{k}_x_mm"] - half_pocket, p[f"clamp_{k}_x_mm"] + half_pocket),
            (p["clamp_pocket_back_wall_y_mm"], -bw),
            (0.0, p["clamp_height_mm"]),
            top_clearance=face_clamp_cl,
        )
        for k in range(1, 5)
    ]
    # Outline (06-outline): edge clamps are removed; include the notched fence
    # segments, notch floors/walls, end stop, and hub bushing. The through pass
    # runs at Z = through (0.115 mm) over the notch floor (Z = 0.0), guarded by
    # the feeler-gauge length check; the top arc passes inside the fence notches
    # (0.029 mm from the fence face, 0.826 mm from the notch back wall), so
    # side_clearance reflects each notch feature's designed clearance while
    # preserving zero-overlap detection for cutter, holder, and collar.
    outline_fixture_solids = [
        _cam_fixtures.box(
            b["name"],
            tuple(b["x"]),
            tuple(b["y"]),
            (None, b["z_top"]),
            side_clearance=(
                0.0 if b["name"] == "fence"
                else 0.8 if b["name"] == "notch wall"
                else None
            ),
            top_clearance=round(through - 0.015, 3) if b["name"] == "notch floor" else None,
        )
        for b in fixtures
    ]
    bushing_solid = _cam_fixtures.cylinder(
        bushing["name"],
        bushing["centre"],
        p["bushing_flange_dia_mm"] / 2,
        (None, bushing["z_top"]),
        # Plan designs bushing_clearance_mm = 0.5 mm horizontal air around the hub bushing flange.
        side_clearance=p["bushing_clearance_mm"],
    )
    face_tool = _cam_fixtures.tool_stack(face_dia / 2, 45.0, holder=_cam_fixtures.HolderKind.R8)
    hub_tools = [
        _cam_fixtures.tool_stack(CENTRE_DRILL["body_mm"] / 2, 30.0, holder=_cam_fixtures.HolderKind.CHUCK),
        _cam_fixtures.tool_stack(drill_dia / 2, 40.0, holder=_cam_fixtures.HolderKind.CHUCK),
        _cam_fixtures.tool_stack(reamer_dia / 2, 50.0, holder=_cam_fixtures.HolderKind.CHUCK),
        _cam_fixtures.tool_stack(ref_dia / 2, 25.0, holder=_cam_fixtures.HolderKind.CHUCK),
    ]
    ol_tool = _cam_fixtures.tool_stack(
        em_eighth / 2, p["eighth_mill_projection_min_mm"], holder=_cam_fixtures.HolderKind.R8
    )
    return {
        "stem": STEM,
        "step": step_path,
        "comment": COMMENT,
        "model": {"origin": origin, "axes": [[1, 0, 0], [0, 1, 0], [0, 0, 1]]},
        "thick": thick,
        "blank": list(blank),
        "hub": [hub_x, hub_y],
        "hub_dia": hub["nominal_dia"],
        "holes_47": holes_47,
        "ref_dia": f["ref_hole_pos_x"]["nominal_dia"],
        "names": names,
        "numbers": numbers,
        "fixtures": {
            "face_tools": [face_tool],
            "face_solids": vise_sol + [face_fence_solid, face_end_stop] + edge_clamps,
            "hub_tools": hub_tools,
            "hub_solids": vise_sol + [fence_solid, end_stop] + edge_clamps,
            "outline_tools": [ol_tool],
            "outline_solids": vise_sol + [end_stop, bushing_solid] + outline_fixture_solids,
            "supports": {
                "ch-rocker-strap-01-face-1-rough": [
                    _cam_fixtures.parallel_support("sub-plate seat after face 1 rough", (0.0, bl), (-bw, 0.0), b_max, z1, along=0),
                ],
                "ch-rocker-strap-02-face-2-rough": [
                    _cam_fixtures.parallel_support("sub-plate seat after face 2 rough", (0.0, bl), (-bw, 0.0), z1, z2, along=0),
                ],
                "ch-rocker-strap-03-face-1-finish": [
                    _cam_fixtures.parallel_support("sub-plate seat after face 1 finish", (0.0, bl), (-bw, 0.0), z2, z3, along=0),
                ],
            },
        },
        "tool_changes": [
            numbers[t] for t in ("spot", "hub-drill", "hub-reamer", "drill-47")
        ],
        "face": {
            "rpm": face_rpm,
            "feed": face_feed,
            "dia": face_dia,
            "corner": face_corner,
            "flutes": face_flutes,
            "y": face_y,
            "woc": {key: layout["woc"] for key, layout in faces.items()},
            # (operation key, plan cut kind, faced Z, stock top before it,
            # its pass)
            "passes": [
                [key, kind, z, top, _face_gcode(z, top)]
                for key, kind, z, top in (
                    ("face_1_rough", "rough", z1, b_max),
                    ("face_2_rough", "rough", z2, z1),
                    ("face_1_finish", "finish", z3, z2),
                    ("face_2_finish", "finish", thick, z3),
                )
            ],
        },
        "outline": {
            "rpm": outline_rpm,
            "feed": outline_feed,
            "plunge": outline_plunge,
            "dia": em_eighth,
            "elements": elements,
            "stock": finish_stock,
            # Away from the hub and its bushing: the -X foot of the bottom arc.
            "start": xy(bottom["ends"][0]),
            "origin": origin4,
            "top": top4,
            "top_max": top4_max,
            "skin": skin,
            "bottom": through,
            "clearance": clear4,
            "lap_1": {"step": first_step, "levels": [first_z]},
            "lap_2": {"step": rough_step, "levels": rough_levels[:1]},
            "lap_3": {"step": rough_step, "levels": rough_levels[1:]},
            "tips": tips,
            "tips_x": [[-math.inf, hub_x - tips_from], [hub_x + tips_from, math.inf]],
            "tip_bond": tip_bond,
            "finish": {"step": finish_step, "levels": finish_levels},
            "through": {"step": through_step, "levels": through_levels},
            "sliver": {"gcode": sliver_gcode, "front_gcode": front_gcode, "clearing": clearing, "cleared": cleared},
            "fixtures": fixtures,
            "bushing": bushing,
            "length_check_at": [cx, cy],
        },
        "spot": {
            "rpm": spot_rpm,
            "feed": spot_feed,
            "dia": CENTRE_DRILL["body_mm"],
            "z": thick - spot_depth,
            "ref_z": thick - ref_spot_depth,
        },
        "drill": {
            "rpm": drill_rpm,
            "feed": drill_feed,
            "dia": drill_dia,
            "z": drill_tip,
        },
        "ream": {"rpm": ream_rpm, "feed": ream_feed, "dia": reamer_dia, "z": ream_tip},
        "ref_drill": {"rpm": ref_rpm, "feed": ref_feed, "dia": ref_dia, "z": ref_tip},
        "length_check": {
            "tool": numbers["em-eighth"],
            "label": names["em-eighth"],
            "setting": "SPINDLE STAYS OFF",
            "gcode": length_check_gcode,
        },
    }


def _outline_samples(
    element: dict[str, Any], step: float = 0.5
) -> list[tuple[float, float]]:
    """Points along an outline element (a line, or the minor arc about its centre)."""
    s, e, c = element["start"], element["end"], element.get("centre")
    if c is None:
        n = max(1, math.ceil(math.dist(s, e) / step))
        return [
            (s[0] + (e[0] - s[0]) * k / n, s[1] + (e[1] - s[1]) * k / n)
            for k in range(n + 1)
        ]
    radius = math.dist(c, s)
    begin = math.atan2(s[1] - c[1], s[0] - c[0])
    sweep = (math.atan2(e[1] - c[1], e[0] - c[0]) - begin + math.pi) % (
        2 * math.pi
    ) - math.pi
    n = max(1, math.ceil(radius * abs(sweep) / step))
    return [
        (
            c[0] + radius * math.cos(begin + sweep * k / n),
            c[1] + radius * math.sin(begin + sweep * k / n),
        )
        for k in range(n + 1)
    ]


def expectations(ctx: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    """(program, ``_gcode.check_<name>``, kwargs) for every posted file."""
    T = ctx["thick"]
    bl, bw, _bt = ctx["blank"]
    face = ctx["face"]
    z = {key: (kind, height) for key, kind, height, _top, _gcode in face["passes"]}

    def faced(key):
        kind, height = z[key]
        return (
            "face_passes",
            {
                "z": height,
                "y": (-bw, 0.0),
                "max_engagement": face["woc"][kind],
                "radius": face["dia"] / 2,
                "corner": face["corner"],
                "span": bl / 2,
                "overhang": FACE_OVERHANG_MM,
            },
        )

    *_faces, rs2, rs3 = (name for name, _ops in PROGRAMS)
    out: list[tuple[str, str, dict[str, Any]]] = []
    # One face pass a file on the Tri Fly already in and zeroed (no M6), no
    # stop: the flips are between files.
    tops = {key: top for key, _kind, _height, top, _gcode in face["passes"]}
    for name, key in zip(FACE_PROGRAMS, FACE_PASSES):
        out += [
            (name, "spindle", {"rpm": face["rpm"]}),
            (name, "tool_changes", {"z_top": tops[key], "tools": [], "loads_first": False}),
            (name, "pauses", {"z_top": tops[key], "count": 0}),
            (name, "depth", {"z_min": z[key][1]}),
            (name, "rapids_clear", {"z_top": tops[key]}),
            (name, "air_feed", {"z_top": tops[key]}),
            (name, *faced(key)),
        ]
    hub = [tuple(ctx["hub"])]

    holes_47 = [tuple(xy) for xy in ctx["holes_47"]]

    def hole(key, centres=hub, feed_out=False):
        return [
            ("holes", {"centres": centres, "z_bottom": ctx[key]["z"]}),
            ("rapids_clear", {"z_top": T, "open_holes": [c[:2] for c in centres]}),
            ("vertical_below_top", {"z_top": T}),
            ("air_feed", {"z_top": T}),
            *([("feed_out", {"z_top": T})] if feed_out else []),
        ]

    sections = [
        ([ctx["spot"]["rpm"]], hole("spot", hub + [(*xy, ctx["spot"]["ref_z"]) for xy in holes_47])),
        ([ctx["drill"]["rpm"]], hole("drill")),
        ([ctx["ream"]["rpm"]], hole("ream", feed_out=True)),
        ([ctx["ref_drill"]["rpm"]], hole("ref_drill", holes_47)),
    ]
    out += [
        (
            rs2,
            "tool_changes",
            {"z_top": T, "tools": ctx["tool_changes"], "loads_first": True},
        ),
        (rs2, "spindle", {"rpm": [speeds for speeds, _checks in sections]}),
        (rs2, "pauses", {"z_top": T, "count": 0}),
    ]
    for k, (_speeds, checks) in enumerate(sections):
        out += [(f"{rs2}@{k}", check, kw) for check, kw in checks]

    # ch-rocker-strap-06-outline: one tool, one speed. The fence-sliver rings first, then rough at
    # the finish stock outside the part and finish at the part edge, both to
    # the skin, then through at the part edge: anticlockwise, in the
    # elements' order, no tabs. The cutter misses the un-notched fence, the
    # notches' walls and floors and the bushing; nothing cuts the plate.
    ol = ctx["outline"]
    r, top4 = ol["dia"] / 2, ol["top"]
    out += [
        (rs3, "spindle", {"rpm": ol["rpm"]}),
        (
            rs3,
            "tool_changes",
            {
                "z_top": top4,
                "tools": [ctx["numbers"]["em-eighth"]],
                "loads_first": True,
            },
        ),
        # One stop: the length check, spindle off, over the bare plate at the
        # gap (not retracted: the feeler goes under the cutter there).
        (rs3, "pauses", {"z_top": 0.0, "count": 1, "at": [tuple(ol["length_check_at"])], "spindle_off": True}),
        (rs3, "depth", {"z_min": ol["bottom"]}),
        (rs3, "rapids_clear", {"z_top": ol["top_max"]}),
        (rs3, "air_feed", {"z_top": top4}),
        (
            rs3,
            "outline",
            {
                "elements": ol["elements"],
                "z_top": top4,
                "passes": [
                    *(
                        one
                        for tip, lap in zip(ol["tips"], ("lap_1", "lap_2", "lap_3"))
                        for one in (
                            {"offset": tip["offset"], "levels": [tip["z"]], "x": ol["tips_x"]},
                            {"offset": r + ol["stock"], "levels": ol[lap]["levels"]},
                        )
                    ),
                    {"offset": r, "levels": ol["finish"]["levels"]},
                    {"offset": r, "levels": [ol["tips"][-1]["z"]], "x": ol["tips_x"]},
                    {"offset": r, "levels": ol["through"]["levels"]},
                ],
                "clearing": ol["sliver"]["clearing"],
                "cut": "conventional",
                "part": "left",
            },
        ),
        (
            rs3,
            "cleared",
            {"points": ol["sliver"]["cleared"], "radius": r, "z": ol["bottom"]},
        ),
        (
            rs3,
            "keep_out",
            {"radius": r, "boxes": ol["fixtures"], "circles": [ol["bushing"]]},
        ),
    ]
    fx = ctx["fixtures"]
    for name in FACE_PROGRAMS:
        out.append((name, "fixtures", {"tools": fx["face_tools"], "solids": fx["face_solids"]}))
        if name in fx["supports"]:
            out.append((name, "supports", {"tools": fx["face_tools"], "supports": fx["supports"][name]}))
    out.append((rs2, "fixtures", {"tools": fx["hub_tools"], "solids": fx["hub_solids"]}))
    out.append((rs3, "fixtures", {"tools": fx["outline_tools"], "solids": fx["outline_solids"]}))
    return out


def build(ctx: dict[str, Any], rt: Any) -> dict[str, Any]:
    """Runs inside freecadcmd with ``rt`` = ``_freecad_cam_runtime``. One Job per
    operation group; returns {"ops": {operation key: operation or manual section}}."""
    T = ctx["thick"]
    bl, bw, _bt = ctx["blank"]
    names, numbers = ctx["names"], ctx["numbers"]
    doc = rt.document()
    strap = rt.import_step(
        doc, "Strap", ctx["step"], ctx["model"]["origin"], ctx["model"]["axes"]
    )

    def tool(key, rpm, feed, plunge, dia, shape="endmill", flutes=None, tip_angle=None):
        return rt.tool_controller(
            doc,
            names[key],
            numbers[key],
            shape,
            dia,
            rpm,
            feed,
            plunge,
            flutes=flutes,
            tip_angle=tip_angle,
        )

    ops: dict[str, Any] = {}
    # Faces: one straight pass each, written by context(): fed -X along the
    # blank's middle from a cutter radius and the approach past its right
    # end to as far past its left, so the plunge is in the air beside the
    # blank (over the plate, below the faced top). Each job's model is the
    # cutter's swept band at the faced Z.
    fc = ctx["face"]
    run = fc["dia"] / 2 + APPROACH_MM
    for key, _kind, height, stock_top, gcode in fc["passes"]:
        label = key.replace("_", " ")
        target = rt.job(
            doc,
            label,
            [
                rt.box(
                    doc,
                    f"{key}_model",
                    (-run, bl + run),
                    (fc["y"] - fc["dia"] / 2, fc["y"] + fc["dia"] / 2),
                    (0, height),
                )
            ],
            ((0, bl), (-bw, 0), (0, stock_top)),
        )
        tc = tool(
            "face-mill", fc["rpm"], fc["feed"], fc["feed"], fc["dia"], flutes=fc["flutes"]
        )
        ops[key] = rt.custom(target, tc, label, gcode)
    # Hub hole, then the three #47 holes, the faced strap in its frame: one
    # job per tool.
    stock = ((0, bl), (-bw, 0), (0, T))
    hub = [tuple(ctx["hub"])]
    sp, dr, re_ = ctx["spot"], ctx["drill"], ctx["ream"]
    spot_job = rt.job(doc, "spot hub", [strap], stock)
    spot_tc = tool(
        "spot",
        sp["rpm"],
        sp["feed"],
        sp["feed"],
        sp["dia"],
        shape="drill",
        tip_angle=CENTRE_DRILL["point_deg"],
    )
    ops["spot"] = rt.drill(
        spot_job,
        spot_tc,
        "spot hub",
        rt.holes(rt.model(spot_job), ctx["hub_dia"], hub),
        T,
        sp["z"],
        T + SAFE_MM,
    )
    holes_47 = [tuple(xy) for xy in ctx["holes_47"]]
    ops["ref_spot"] = rt.drill(
        spot_job,
        spot_tc,
        "spot #47 holes",
        rt.holes(rt.model(spot_job), ctx["ref_dia"], holes_47),
        T,
        sp["ref_z"],
        T + SAFE_MM,
    )
    drill_job = rt.job(doc, "drill hub", [strap], stock)
    drill_tc = tool(
        "hub-drill",
        dr["rpm"],
        dr["feed"],
        dr["feed"],
        dr["dia"],
        shape="drill",
        tip_angle=118,
    )
    ops["drill"] = rt.drill(
        drill_job,
        drill_tc,
        "drill hub",
        rt.holes(rt.model(drill_job), ctx["hub_dia"], hub),
        T,
        dr["z"],
        T + SAFE_MM,
        peck=dr["dia"],
    )
    ream_job = rt.job(doc, "ream hub", [strap], stock)
    ream_tc = tool("hub-reamer", re_["rpm"], re_["feed"], re_["feed"], re_["dia"])
    ops["ream"] = rt.bore(
        ream_job, ream_tc, "ream hub", hub, re_["z"], T + SAFE_MM, T + CLEAR_MM
    )
    rd = ctx["ref_drill"]
    ref_job = rt.job(doc, "drill #47 holes", [strap], stock)
    ref_tc = tool(
        "drill-47",
        rd["rpm"],
        rd["feed"],
        rd["feed"],
        rd["dia"],
        shape="drill",
        tip_angle=DRILL_POINT_DEG,
    )
    ops["ref_drill"] = rt.drill(
        ref_job,
        ref_tc,
        "drill #47 holes",
        rt.holes(rt.model(ref_job), ctx["ref_dia"], holes_47),
        T,
        rd["z"],
        T + SAFE_MM,
    )
    # ch-rocker-strap-06-outline: the strap on the tape stack (its own model, raised by the stack). The
    # fence-sliver rings (written by context()), then the walls' perimeter
    # outside, anticlockwise (conventional), entered at the bottom arc's -X
    # foot, away from the bushing; links clear the bushing's top. The top
    # arc's edges carry their filed chamfers in the model, which pull the
    # top face's perimeter inside the wall there: the job profiles the
    # strap's walls stood straight through its thickness instead.
    ol = ctx["outline"]
    top4 = ol["top"]
    strap4 = rt.import_step(
        doc, "Strap on tape", ctx["step"], ol["origin"], ctx["model"]["axes"]
    )
    walls4 = rt.wall_prism(doc, "Strap walls", strap4)
    stock4 = ((0, bl), (-bw, 0), (top4 - T, top4))  # the tape stack under the part
    outline_job = rt.job(doc, "outline", [walls4], stock4)
    otc = tool("em-eighth", ol["rpm"], ol["feed"], ol["plunge"], ol["dia"], flutes=3)
    ops["fence_sliver"] = rt.custom(
        outline_job, otc, "fence sliver", ol["sliver"]["gcode"]
    )
    ops["front_sliver"] = rt.custom(
        outline_job, otc, "front sliver", ol["sliver"]["front_gcode"]
    )
    perimeter = rt.top_face(rt.model(outline_job), top4)
    heights = {
        "clearance": ol["clearance"],
        "safe": top4 + SAFE_MM,
        "start_point": ol["start"],
    }
    # Created in the order the program lists them: a job posts that way.
    tips = {
        "lap_1": ("tips_1", ol["tips"][0]),
        "lap_2": ("tips_2", ol["tips"][1]),
        "lap_3": ("tips_3", ol["tips"][2]),
        "through": ("tips_through", ol["tips"][3]),
    }
    for key, start, final, offset in (
        ("lap_1", top4, ol["lap_1"]["levels"][0], ol["stock"]),
        ("lap_2", ol["lap_1"]["levels"][0], ol["lap_2"]["levels"][0], ol["stock"]),
        ("lap_3", ol["lap_2"]["levels"][0], ol["skin"], ol["stock"]),
        ("finish", top4, ol["skin"], 0.0),
        ("through", ol["skin"], ol["bottom"], 0.0),
    ):
        if key in tips:
            name, tip = tips[key]
            ops[f"outline_{name}"] = rt.custom(
                outline_job, otc, f"outline {name}", tip["gcode"]
            )
        ops[f"outline_{key}"] = rt.profile(
            outline_job,
            otc,
            f"outline {key}",
            perimeter,
            "Outside",
            "CCW",
            start,
            final,
            ol[key]["step"],
            offset=offset,
            **heights,
        )

    # The manual section, its G-code written by context(): the outline's
    # tool-length check.
    ops["length_check"] = ctx["length_check"]
    rt.generate(doc)
    return {"ops": ops}
