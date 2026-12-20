"""Authored traveler pictures draw each hole where the part's model puts it.

Owner feedback 2026-11-30: MHA-CH-06's Setup 5 picture drew the strap's arc
as if its left end sat at the view's left edge, so the hub hole landed on the
strap's bottom edge instead of 8.254 mm under its top edge at the middle. The
pictures under ``cad/process/<stem>/diagrams`` are hand-authored SVGs; prechips
binds their text but computes none of their geometry, so nothing else notices
a feature drawn off its place.

Each view below is a frame its SVG's comment states (px per mm, the pixel of
the frame's origin, which way +X and +Y run on the page) and the features the
view draws, every one from the part's spec module (importable offline; never
``cad/out``, which CI lacks). Both ways are checked: every listed feature has
an element of its tag and class within ``TOL_PX`` of its place, and every such
element in the view is claimed by a listed feature, so a stale hole the model
no longer has is caught as well as a hole drawn off its place.
"""

from __future__ import annotations

import math
import re
import tomllib
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

import pytest

import _rocker_interface
import ch_channel_lever_spec
import ch_connecting_rod_spec
import ch_pivot_bracket_sides
import ch_pivot_bracket_spec
import ch_rocker_arm_spec
import ch_rocker_strap_tl_sub_plate_spec as sub_plate
import dt_cone_gear_tl_index_plate_spec as index_plate
import mg_wheel_bar_spec
import pd_feed_rack_spec
import pd_platen_spec
import pd_transgear_drive_collar_spec as drive_collar
import pd_transgear_front_nut_spec as front_nut
import pd_transgear_rear_bushing_spec as rear_bushing
import pn_pen_hanger_spec

PROCESS = Path(__file__).resolve().parents[1] / "process"
SVG = "{http://www.w3.org/2000/svg}"
TOL_PX = 1.0
MM_PER_IN = 25.4


@dataclass(frozen=True)
class Frame:
    """A view's model frame on the page: ``px_per_mm`` and the origin's pixel;
    ``x_right`` / ``y_up`` say which way the frame's +X and +Y run."""

    px_per_mm: float
    origin: tuple[float, float]
    x_right: bool = True
    y_up: bool = True

    def px(self, x_mm: float | None, y_mm: float | None) -> tuple[float | None, float | None]:
        ox, oy = self.origin
        s = self.px_per_mm
        x = None if x_mm is None else ox + (s if self.x_right else -s) * x_mm
        y = None if y_mm is None else oy - (s if self.y_up else -s) * y_mm
        return x, y


@dataclass(frozen=True)
class Feature:
    """``name`` drawn as an SVG ``tag`` of ``cls`` with its ``anchor`` (the
    centre, or a rect's ``left``/``right`` edge at mid-height) at (x_mm, y_mm);
    an axis given as None is not checked (a section's hole: its depth)."""

    name: str
    tag: str
    cls: str
    x_mm: float | None
    y_mm: float | None
    anchor: str = "centre"


@dataclass(frozen=True)
class View:
    svg: str  # under cad/process
    frame: Frame
    features: tuple[Feature, ...]
    # Elements whose centre lies in this box (x0, y0, x1, y1) belong to the view.
    region: tuple[float, float, float, float] = (-math.inf, -math.inf, math.inf, math.inf)
    classes: tuple[tuple[str, str], ...] = field(default=())

    def drawn_kinds(self) -> set[tuple[str, str]]:
        return set(self.classes) or {(f.tag, f.cls) for f in self.features}


def _anchor(el: ET.Element, anchor: str) -> tuple[float, float]:
    tag = el.tag.removeprefix(SVG)
    if tag == "circle":
        return float(el.get("cx")), float(el.get("cy"))
    if tag == "rect":
        x, y = float(el.get("x")), float(el.get("y"))
        w, h = float(el.get("width")), float(el.get("height"))
        cx = {"centre": x + w / 2, "left": x, "right": x + w}[anchor]
        return cx, y + h / 2
    raise ValueError(f"no anchor for <{tag}>")


def _elements(root: ET.Element, view: View, tag: str, cls: str) -> list[ET.Element]:
    x0, y0, x1, y1 = view.region
    out = []
    for el in root.iter(SVG + tag):
        if cls not in (el.get("class") or "").split():
            continue
        cx, cy = _anchor(el, "centre")
        if x0 <= cx <= x1 and y0 <= cy <= y1:
            out.append(el)
    return out


def misplaced(root: ET.Element, view: View) -> list[str]:
    """Each listed feature off its place by more than TOL_PX, and each drawn
    element of the listed kinds that no feature claims."""
    problems: list[str] = []
    claimed: set[int] = set()
    for f in view.features:
        want_x, want_y = view.frame.px(f.x_mm, f.y_mm)
        best: tuple[float, ET.Element] | None = None
        for el in _elements(root, view, f.tag, f.cls):
            ax, ay = _anchor(el, f.anchor)
            dx = 0.0 if want_x is None else ax - want_x
            dy = 0.0 if want_y is None else ay - want_y
            d = math.hypot(dx, dy)
            if best is None or d < best[0]:
                best = (d, el)
        if best is None:
            problems.append(f"{f.name}: no <{f.tag} class={f.cls}> drawn")
            continue
        claimed.add(id(best[1]))
        if best[0] > TOL_PX:
            got = _anchor(best[1], f.anchor)
            problems.append(
                f"{f.name}: drawn at ({got[0]:.2f}, {got[1]:.2f}), the model puts it at "
                f"({'-' if want_x is None else f'{want_x:.2f}'}, "
                f"{'-' if want_y is None else f'{want_y:.2f}'}): {best[0]:.2f} px off"
            )
    for tag, cls in view.drawn_kinds():
        for el in _elements(root, view, tag, cls):
            if id(el) not in claimed:
                x, y = _anchor(el, "centre")
                problems.append(f"<{tag} class={cls}> at ({x:.2f}, {y:.2f}): no such feature in the model")
    return problems


def _load(svg: str) -> ET.Element:
    return ET.parse(PROCESS / svg).getroot()


# --- The views -----------------------------------------------------------------

_ROCKER_PLAN = Frame(55 / MM_PER_IN, (380, 130))  # "1 in = 55 px, X0 Y0 the hub's axis at (380, 130)"
_ROD_HOLE = (
    _rocker_interface.ROD_HOLE_X,
    _rocker_interface.ROD_HOLE_Y - _rocker_interface.PIVOT_MID_Y,
)
_REF_HOLE_LEFT = (-ch_rocker_arm_spec.REF_HOLE_X, -ch_rocker_arm_spec.REF_HOLE_BELOW_PIVOT)
_REF_HOLE_RIGHT = (ch_rocker_arm_spec.REF_HOLE_X, -ch_rocker_arm_spec.REF_HOLE_BELOW_PIVOT)
# The Setup 5 plan: "1 in = 55 px, the bore's axis (X0 Y0, the pivot) at (140, 130)".
_ROCKER_INSPECT = Frame(55 / MM_PER_IN, (140, 130))
# Setup 5 ref-holes front section: "1 in = 70 px, hub axis at x = 380, strap top Z0 at y = 170".
_RA_PLAN = tomllib.loads(
    (PROCESS / "ch_rocker_arm" / "plan.toml").read_text(encoding="utf-8")
)["parameters"]
_ROCKER_REF_SECTION = Frame(70 / MM_PER_IN, (380, 170))
_RA_REF_BLOCK_MID = (_RA_PLAN["ref_block_inner_x_mm"] + _RA_PLAN["ref_block_outer_x_mm"]) / 2

_BRACKET_SIDE = (
    Feature("bore", "rect", "holes", ch_pivot_bracket_spec.EAR_T / 2, ch_pivot_bracket_spec.BORE_H),
    Feature(
        "hold-down hole",
        "rect",
        "holes",
        ch_pivot_bracket_sides.HOLE_STATION,
        ch_pivot_bracket_spec.FOOT_H / 2,
    ),
)
_BRACKET_FRONT = (Feature("bore", "circle", "holes", 0.0, ch_pivot_bracket_spec.BORE_H),)


def _wheel_bar_row(*, axle: bool = True, clamps: tuple[int, ...] = (0, 1)) -> tuple[Feature, ...]:
    """The wheel bar's holes on their row, stations from the left end, the row
    BORE_ROW_FROM_TOP down from T (+Y down the page)."""
    row = mg_wheel_bar_spec.BORE_ROW_FROM_TOP
    out = [
        Feature(f"hanger tap {i + 1}", "circle", "holes", x, row)
        for i, x in enumerate(mg_wheel_bar_spec.HANGER_SCREW_STATIONS)
    ]
    if axle:
        out.append(Feature("axle bore", "circle", "holes", mg_wheel_bar_spec.AXLE_BORE_STATION, row))
    out += [
        Feature(f"clamp hole {i + 1}", "circle", "holes", mg_wheel_bar_spec.CLAMP_STATIONS[i], row)
        for i in clamps
    ]
    return tuple(out)


def _index_plate_holes() -> tuple[Feature, ...]:
    """The index plate's holes about its axis: each circle's first hole on +Y
    and the rest anticlockwise, the three screw holes from MOUNT_SEED_DEG at
    120° steps, and the bore."""
    out = [Feature("bore", "circle", "holes", 0.0, 0.0)]
    for n in index_plate.RING_COUNTS:
        r = index_plate.RING_PCDS[n] / 2
        for k in range(n):
            a = math.radians(90.0 + 360.0 * k / n)
            out.append(Feature(f"{n}-circle hole {k + 1}", "circle", "holes", r * math.cos(a), r * math.sin(a)))
    r = index_plate.MOUNT_PCD / 2
    for k in range(index_plate.MOUNT_COUNT):
        a = math.radians(index_plate.MOUNT_SEED_DEG + 360.0 * k / index_plate.MOUNT_COUNT)
        out.append(Feature(f"screw hole {k + 1}", "circle", "holes", r * math.cos(a), r * math.sin(a)))
    return tuple(out)


# The index plate's plans (setup.svg, outline.svg): "2.5 px/mm: G54 X0 at x 90,
# Y0 at y 80, +Y up the page; the plate's centre at X63.5 Y-63.5 mm", so its
# axis at (248.75, 238.75). Their sections below draw no circles.
_INDEX_PLATE_PLAN = Frame(2.5, (248.75, 238.75))


# The MHA-PD-24 rear bushing's Setup 1 pictures. Comment: 300 px/in along and
# across the axis, from above; Z0 (the faced thrust face, the datum line) at
# x 440 on the axis at y 205, +Z toward the tailstock (page right). Every
# station is the turned_bush adapter's, rebuilt from the spec's length and the
# plan's own parameters: the part-off face at the length (cad.part_off), the
# outside and the drill's full diameter to the kerf's far face (cad.run_end_z,
# cad.run_in), the jaw fronts the jaw clearance behind that (cad.jaw_z); the
# blade parts the length allowance past the part-off face.
_RB_PLAN = tomllib.loads(
    (PROCESS / "pd_transgear_rear_bushing" / "plan.toml").read_text(encoding="utf-8")
)["parameters"]
_RB_FRAME = Frame(300 / MM_PER_IN, (440, 205))
_RB_PART_OFF = rear_bushing.LENGTH
_RB_RUN = _RB_PART_OFF + _RB_PLAN["part_kerf_in"] * MM_PER_IN
_RB_JAW = _RB_RUN + _RB_PLAN["jaw_clearance_in"] * MM_PER_IN
_RB_CUT = _RB_PART_OFF + _RB_PLAN["length_allowance_in"] * MM_PER_IN
_RB_BLADE = _RB_PLAN["blade_width_in"] * MM_PER_IN
# The jaws are schematic, 34 px deep, each centred 17 px off the bar's surface.
_RB_JAW_Y = _RB_PLAN["stock_dia_in"] * MM_PER_IN / 2 + 17 / _RB_FRAME.px_per_mm
_RB_JAWS = (
    Feature("upper jaw front", "rect", "clamp", -_RB_JAW, _RB_JAW_Y, anchor="right"),
    Feature("lower jaw front", "rect", "clamp", -_RB_JAW, -_RB_JAW_Y, anchor="right"),
)


def _rb_span(name: str, cls: str, z_left: float, z_right: float) -> tuple[Feature, Feature]:
    """A rect of ``cls`` on the axis running from Z ``z_left`` to ``z_right``."""
    return (
        Feature(f"{name}, chuck end", "rect", cls, z_left, 0.0, anchor="left"),
        Feature(f"{name}, tailstock end", "rect", cls, z_right, 0.0, anchor="right"),
    )


VIEWS: dict[str, View] = {
    "ch_rocker_arm oil-finish": View(
        "ch_rocker_arm/diagrams/oil-finish.svg",
        _ROCKER_PLAN,
        (
            Feature("pivot bore", "circle", "holes", 0.0, 0.0),
            Feature("#47 rod-pin hole", "circle", "holes", *_ROD_HOLE),
            Feature("#47 left ref hole", "circle", "holes", *_REF_HOLE_LEFT),
            Feature("#47 right ref hole", "circle", "holes", *_REF_HOLE_RIGHT),
            Feature("hub", "circle", "part-kept", 0.0, 0.0),
        ),
    ),
    "ch_rocker_arm first-end plan": View(
        "ch_rocker_arm/diagrams/first-end.svg",
        _ROCKER_PLAN,
        (Feature("hub", "circle", "part-kept", 0.0, 0.0),),
        region=(0, 0, 760, 230),
    ),
    "ch_rocker_arm second-end plan": View(
        "ch_rocker_arm/diagrams/second-end.svg",
        _ROCKER_PLAN,
        (Feature("hub", "circle", "part-kept", 0.0, 0.0),),
        region=(0, 0, 760, 230),
    ),
    "ch_rocker_arm inspect plan": View(
        "ch_rocker_arm/diagrams/inspect.svg",
        _ROCKER_INSPECT,
        (
            Feature("pivot bore", "circle", "holes", 0.0, 0.0),
            Feature("#47 rod-pin hole", "circle", "holes", *_ROD_HOLE),
            Feature("#47 left ref hole", "circle", "holes", *_REF_HOLE_LEFT),
            Feature("#47 right ref hole", "circle", "holes", *_REF_HOLE_RIGHT),
            Feature("hub", "circle", "part-kept", 0.0, 0.0),
        ),
        region=(0, 0, 458, 240),
    ),
    "ch_rocker_arm ref-holes": View(
        "ch_rocker_arm/diagrams/ref-holes.svg",
        _ROCKER_REF_SECTION,
        (
            Feature("pivot bore", "rect", "holes", 0.0, None),
            Feature("#47 left ref hole", "rect", "holes", -ch_rocker_arm_spec.REF_HOLE_X, None),
            Feature("#47 right ref hole", "rect", "holes", ch_rocker_arm_spec.REF_HOLE_X, None),
            Feature("left step clamp", "rect", "clamp", -_RA_PLAN["ref_clamp_x_mm"], None),
            Feature("right step clamp", "rect", "clamp", _RA_PLAN["ref_clamp_x_mm"], None),
            Feature("left 1-2-3 block", "rect", "fixture-support", -_RA_REF_BLOCK_MID, None),
            Feature("right 1-2-3 block", "rect", "fixture-support", _RA_REF_BLOCK_MID, None),
        ),
    ),
    # Comment: 7 px/mm; I at x 470, the seat at y 360 (side); bore at x 150 (front).
    "ch_pivot_bracket inspect side": View(
        "ch_pivot_bracket/diagrams/inspect.svg",
        Frame(7.0, (470, 360)),
        _BRACKET_SIDE,
        region=(450, 0, 760, 400),
    ),
    "ch_pivot_bracket inspect front": View(
        "ch_pivot_bracket/diagrams/inspect.svg",
        Frame(7.0, (150, 360)),
        _BRACKET_FRONT,
        region=(0, 0, 450, 400),
    ),
    "ch_pivot_bracket blacken side": View(
        "ch_pivot_bracket/diagrams/blacken.svg",
        Frame(7.0, (480, 340)),
        _BRACKET_SIDE,
        region=(450, 0, 760, 400),
    ),
    "ch_pivot_bracket blacken front": View(
        "ch_pivot_bracket/diagrams/blacken.svg",
        Frame(7.0, (170, 340)),
        _BRACKET_FRONT,
        region=(0, 0, 450, 400),
    ),
    # Title: 1 in = 78 px; the left end at x 30, T at y 100.
    "mg_wheel_bar inspect": View(
        "mg_wheel_bar/diagrams/inspect.svg",
        Frame(78 / MM_PER_IN, (30, 100), y_up=False),
        _wheel_bar_row(),
    ),
    # Comment: 1 in = 35 px, X0 the milled left end at x 420, T at y 140.
    "mg_wheel_bar right plan": View(
        "mg_wheel_bar/diagrams/right.svg",
        Frame(35 / MM_PER_IN, (420, 140), y_up=False),
        _wheel_bar_row(clamps=()),
        region=(400, 0, 780, 260),
    ),
    # Comment: 1 in = 25 px, X0 the milled left end at x 460, T at y 310.
    "mg_wheel_bar right-drill plan": View(
        "mg_wheel_bar/diagrams/right-drill.svg",
        Frame(25 / MM_PER_IN, (460, 310), y_up=False),
        (
            *_wheel_bar_row(clamps=(1,)),
            Feature(
                "#9 drill in clamp hole 1",
                "circle",
                "cutter",
                mg_wheel_bar_spec.CLAMP_STATIONS[0],
                mg_wheel_bar_spec.BORE_ROW_FROM_TOP,
            ),
        ),
        region=(440, 270, 780, 430),
    ),
    # Comment: 400 px to the inch, the seat face at x 300, the axis at y 180.
    "pd_transgear_drive_collar inspect": View(
        "pd_transgear_drive_collar/diagrams/inspect.svg",
        Frame(400 / MM_PER_IN, (300, 180)),
        (
            Feature("bore", "rect", "holes", None, 0.0),
            Feature("dowel hole A", "rect", "holes", None, drive_collar.PIN_CIRCLE_RADIUS),
            Feature("dowel hole B", "rect", "holes", None, -drive_collar.PIN_CIRCLE_RADIUS),
        ),
    ),
    # Comment: 500 px/in; the section's rear face at x 150, the axis at y 230.
    "pd_transgear_front_nut inspect section": View(
        "pd_transgear_front_nut/diagrams/inspect.svg",
        Frame(500 / MM_PER_IN, (150, 230)),
        (
            Feature("thread", "rect", "holes", None, 0.0),
            Feature("set-screw tap", "rect", "holes", front_nut.SET_SCREW_STATION, None),
        ),
        region=(0, 0, 400, 420),
    ),
    # Comment: 500 px/in; the front face's axis at (560, 230), the tap up.
    "pd_transgear_front_nut inspect front face": View(
        "pd_transgear_front_nut/diagrams/inspect.svg",
        Frame(500 / MM_PER_IN, (560, 230)),
        (
            Feature("thread", "circle", "holes", 0.0, 0.0),
            *(
                Feature(
                    f"spanner hole at {angle:g}°",
                    "circle",
                    "holes",
                    front_nut.SPANNER_CIRCLE_DIA / 2 * math.cos(math.radians(angle)),
                    front_nut.SPANNER_CIRCLE_DIA / 2 * math.sin(math.radians(angle)),
                )
                for angle in front_nut.SPANNER_HOLE_ANGLES_DEG
            ),
        ),
        region=(400, 0, 760, 420),
    ),
    # Comment: from above, 5 px/mm, X0 Y0 the axis at (640, 150).
    "pd_transgear_front_nut mill from above": View(
        "pd_transgear_front_nut/diagrams/mill.svg",
        Frame(5.0, (640, 150)),
        (
            Feature("thread", "circle", "holes", 0.0, 0.0),
            Feature("1/16 drill over spanner hole 1", "circle", "cutter", front_nut.SPANNER_CIRCLE_DIA / 2, 0.0),
        ),
        region=(540, 40, 760, 300),
    ),
    # Comment: 3.2 px/mm, the bore's axis at (40, 80).
    "ch_channel_lever inspect": View(
        "ch_channel_lever/diagrams/inspect.svg",
        Frame(3.2, (40, 80)),
        (
            Feature("fulcrum bore", "circle", "holes", 0.0, 0.0),
            Feature("bar pin hole", "circle", "holes", ch_channel_lever_spec.BAR_PIN_X, 0.0),
            Feature("spring hole", "circle", "holes", ch_channel_lever_spec.LEVER_SPRING_X, 0.0),
        ),
    ),
    # Comment: 3 px/mm, the strap bore's axis at (100.5, 100).
    "ch_connecting_rod inspect": View(
        "ch_connecting_rod/diagrams/inspect.svg",
        Frame(3.0, (100.5, 100)),
        (
            Feature("strap bore", "circle", "holes", 0.0, 0.0),
            Feature("pin hole", "circle", "holes", ch_connecting_rod_spec.CENTER_DISTANCE, 0.0),
        ),
    ),
    # Comment: 50 px/in, the left edge at x 130, the bottom edge at y 360.
    "pd_platen inspect": View(
        "pd_platen/diagrams/inspect.svg",
        Frame(50 / MM_PER_IN, (130, 360)),
        tuple(
            Feature(f"socket {i + 1}", "circle", "holes", x, y)
            for i, (x, y) in enumerate(pd_platen_spec.SOCKET_XY)
        )
        + tuple(
            Feature(f"guide hole {i + 1}", "circle", "holes", x, y)
            for i, (x, y) in enumerate(pd_platen_spec.GUIDE_HOLE_XY)
        ),
    ),
    # Comment: 2.55 px/mm from the left end at x 30.
    "pd_feed_rack inspect": View(
        "pd_feed_rack/diagrams/inspect.svg",
        Frame(2.55, (30, 120)),
        tuple(
            Feature(f"tap {i + 1}", "rect", "hidden", x, None)
            for i, x in enumerate(pd_feed_rack_spec.TAP_X)
        ),
        region=(0, 0, 760, 200),
    ),
    # Comment: 3.6 px/mm, the top end at x 68.8, the screws' midline at y 148.5;
    # the picture's +X runs down the strap (the spec's -Y), its +Y the spec's X.
    "pn_pen_hanger strap plan": View(
        "pn_pen_hanger/diagrams/strap.svg",
        Frame(3.6, (68.8, 148.5)),
        tuple(
            Feature(f"screw hole {i + 1}", "circle", "holes", -y, x - pn_pen_hanger_spec.PIN_X)
            for i, (x, y) in enumerate(pn_pen_hanger_spec.SCREW_HOLES_XY)
        )
        + tuple(
            Feature(f"pin hole {i + 1}", "circle", "holes", -y, x - pn_pen_hanger_spec.PIN_X)
            for i, (x, y) in enumerate(pn_pen_hanger_spec.PIN_HOLES_XY)
        ),
        region=(0, 0, 760, 260),
    ),
    # Comment (as top.svg): 2 px/mm, X0 Y0 the stop and fence faces at (65.4, 85.4).
    "ch_rocker_strap_tl_sub_plate inspect": View(
        "ch_rocker_strap_tl_sub_plate/diagrams/inspect.svg",
        Frame(2.0, (65.4, 85.4)),
        (
            Feature("hub counterbore", "circle", "holes", sub_plate.HUB_X, sub_plate.HUB_Y),
            *(
                Feature(
                    f"clamp pocket {i + 1}",
                    "rect",
                    "holes",
                    x,
                    (sub_plate.POCKET_BACK_WALL_Y + sub_plate.POCKET_NEAR_WALL_Y) / 2,
                )
                for i, x in enumerate(sub_plate.CLAMP_STATIONS)
            ),
        ),
        region=(0, 0, 760, 230),
    ),
    "ch_rocker_strap_tl_sub_plate top-pockets": View(
        "ch_rocker_strap_tl_sub_plate/diagrams/top-pockets.svg",
        Frame(2.0, (65.4, 85.4)),
        (Feature("hub counterbore", "circle", "holes", sub_plate.HUB_X, sub_plate.HUB_Y),),
    ),
    "dt_cone_gear_tl_index_plate setup plan": View(
        "dt_cone_gear_tl_index_plate/diagrams/setup.svg",
        _INDEX_PLATE_PLAN,
        _index_plate_holes(),
        region=(0, 0, 760, 420),
    ),
    "dt_cone_gear_tl_index_plate outline plan": View(
        "dt_cone_gear_tl_index_plate/diagrams/outline.svg",
        _INDEX_PLATE_PLAN,
        _index_plate_holes(),
        region=(0, 0, 760, 420),
    ),
    "pd_transgear_rear_bushing bar": View(
        "pd_transgear_rear_bushing/diagrams/bar.svg",
        _RB_FRAME,
        (
            *_RB_JAWS,
            *_rb_span("the stock", "part-kept", -(_RB_PART_OFF + _RB_BLADE), 0.0),
            *_rb_span(
                "the facing allowance",
                "part-removed",
                0.0,
                _RB_PLAN["face_allowance_in"] * MM_PER_IN,
            ),
        ),
    ),
    "pd_transgear_rear_bushing bar-drill": View(
        "pd_transgear_rear_bushing/diagrams/bar-drill.svg",
        _RB_FRAME,
        (
            *_RB_JAWS,
            *_rb_span("the turned kerf", "part-rest", -_RB_RUN, -_RB_PART_OFF),
            *_rb_span("the bushing", "part-kept", -_RB_PART_OFF, 0.0),
        ),
    ),
    "pd_transgear_rear_bushing bar-ream": View(
        "pd_transgear_rear_bushing/diagrams/bar-ream.svg",
        _RB_FRAME,
        (
            *_RB_JAWS,
            *_rb_span("the turned kerf", "part-rest", -_RB_RUN, -_RB_PART_OFF),
            *_rb_span("the bushing", "part-kept", -_RB_PART_OFF, 0.0),
            # Its full diameter .012 short of the quill reading (lips zeroed on the
            # spot's Ø.08 rim, as bar-drill.svg).
            *_rb_span("the #31 hole", "holes", -(_RB_RUN - 0.012 * MM_PER_IN), 0.0),
        ),
    ),
    "pd_transgear_rear_bushing bar-part": View(
        "pd_transgear_rear_bushing/diagrams/bar-part.svg",
        _RB_FRAME,
        (
            *_RB_JAWS,
            *_rb_span("the turned kerf", "part-rest", -_RB_RUN, -_RB_CUT),
            *_rb_span("the bushing as parted", "part-kept", -_RB_CUT, 0.0),
            *_rb_span("the blade", "part-removed", -(_RB_CUT + _RB_BLADE), -_RB_CUT),
            *_rb_span("the reamed bore", "holes", -_RB_RUN, 0.0),
        ),
    ),
}


@pytest.mark.parametrize("name", sorted(VIEWS))
def test_every_hole_is_drawn_where_the_model_puts_it(name: str) -> None:
    view = VIEWS[name]
    assert misplaced(_load(view.svg), view) == []


# --- The rocker arm's strap arc ------------------------------------------------

_NUM = r"-?\d+(?:\.\d+)?"


def _arcs(d: str) -> list[tuple[tuple[float, float], float, bool, bool, tuple[float, float]]]:
    """(start, r, large_arc, sweep, end) for each ``A`` of an absolute M/L/A/Z path."""
    out = []
    at = (0.0, 0.0)
    for cmd, args in re.findall(r"([MLAZ])([^MLAZ]*)", d):
        nums = [float(n) for n in re.findall(_NUM, args)]
        if cmd in "ML":
            at = (nums[-2], nums[-1])
        elif cmd == "A":
            r, _ry, _rot, large, sweep, x, y = nums
            out.append((at, r, bool(large), bool(sweep), (x, y)))
            at = (x, y)
    return out


def _arc_y_at(arc, x: float) -> float:
    """The page y of the arc's point at page x (SVG's endpoint-to-centre
    conversion, rx = ry, no rotation)."""
    (x1, y1), r, large, sweep, (x2, y2) = arc
    hx, hy = (x1 - x2) / 2, (y1 - y2) / 2
    k = math.sqrt(max(0.0, (r * r - hx * hx - hy * hy) / (hx * hx + hy * hy)))
    k = -k if large == sweep else k
    cx, cy = k * hy + (x1 + x2) / 2, -k * hx + (y1 + y2) / 2
    dy = math.sqrt(r * r - (x - cx) ** 2)
    return min((cy - dy, cy + dy), key=lambda y: abs(y - (y1 + y2) / 2))


def strap_off(root: ET.Element, frame: Frame) -> list[str]:
    """The strap's top and bottom edges at the hub (its middle): the top
    TOP_EDGE_ABOVE_PIVOT above the hub's axis, the bottom
    BOTTOM_EDGE_BELOW_PIVOT below, each arc at its model radius."""
    s = frame.px_per_mm
    hub_x, hub_y = frame.origin
    strap = next(
        el
        for el in root.iter(SVG + "path")
        if "part-kept" in (el.get("class") or "").split() and " A" in el.get("d", "")
    )
    top, bottom = sorted(_arcs(strap.get("d")), key=lambda a: a[0][1])
    problems = []
    for edge, arc, radius, want in (
        ("top", top, ch_rocker_arm_spec.R_TOP, hub_y - ch_rocker_arm_spec.TOP_EDGE_ABOVE_PIVOT * s),
        ("bottom", bottom, _rocker_interface.R_BOTTOM, hub_y + ch_rocker_arm_spec.BOTTOM_EDGE_BELOW_PIVOT * s),
    ):
        if abs(arc[1] - radius * s) > TOL_PX:
            problems.append(f"{edge} edge: R{arc[1]:.1f} px, the model's R{radius * s:.1f}")
        got = _arc_y_at(arc, hub_x)
        if abs(got - want) > TOL_PX:
            problems.append(f"{edge} edge at the hub: y {got:.2f}, the model's {want:.2f}")
    return problems


@pytest.mark.parametrize(
    ("svg", "frame"),
    [
        ("oil-finish.svg", _ROCKER_PLAN),
        ("first-end.svg", _ROCKER_PLAN),
        ("second-end.svg", _ROCKER_PLAN),
        ("inspect.svg", _ROCKER_INSPECT),
    ],
)
def test_the_rocker_arms_strap_runs_at_its_place_over_the_hub(svg: str, frame: Frame) -> None:
    assert strap_off(_load(f"ch_rocker_arm/diagrams/{svg}"), frame) == []


# --- The checks catch what they guard ------------------------------------------


def _oil_finish() -> tuple[ET.Element, View]:
    return _load("ch_rocker_arm/diagrams/oil-finish.svg"), VIEWS["ch_rocker_arm oil-finish"]


def test_a_hole_drawn_off_its_place_is_caught() -> None:
    root, view = _oil_finish()
    rod = next(
        el
        for el in root.iter(SVG + "circle")
        if el.get("class") == "holes" and float(el.get("cx")) > 600
    )
    rod.set("cx", str(float(rod.get("cx")) - 3.0))
    (problem,) = misplaced(root, view)
    assert problem.startswith("#47 rod-pin hole: drawn at (665.10, 111.70), the model puts it at")


def test_a_hole_the_model_does_not_have_is_caught() -> None:
    root, view = _oil_finish()
    ET.SubElement(root, SVG + "circle", {"class": "holes", "cx": "500", "cy": "100", "r": "2"})
    assert misplaced(root, view) == [
        "<circle class=holes> at (500.00, 100.00): no such feature in the model"
    ]


def test_the_hold_down_hole_at_its_old_station_is_caught() -> None:
    """MHA-CH-08's inspect picture drew the hold-down hole .490 from I, the
    station before it went to .500: 1.78 px short at 7 px/mm."""
    root = _load("ch_pivot_bracket/diagrams/inspect.svg")
    view = VIEWS["ch_pivot_bracket inspect side"]
    hold_down = next(el for el in root.iter(SVG + "rect") if el.get("y") == "317.33")
    hold_down.set("x", "541.12")
    (problem,) = misplaced(root, view)
    assert problem.startswith("hold-down hole: drawn at (557.12,")


def test_a_strap_drawn_off_the_hub_is_caught() -> None:
    """The owner's case: the strap's top arc drawn so the hub sits on its
    bottom edge instead of under its top edge."""
    root = _load("ch_rocker_arm/diagrams/oil-finish.svg")
    strap = next(el for el in root.iter(SVG + "path") if el.get("class") == "part-kept")
    shift = ch_rocker_arm_spec.TOP_EDGE_ABOVE_PIVOT * _ROCKER_PLAN.px_per_mm
    head, tail = strap.get("d").split("L", 1)
    nums = head.split()  # M x1 y1 A r r rot large sweep x2 y2
    nums[1] = f"{float(nums[1]) + shift:.1f}"  # the top arc's start y
    nums[-1] = f"{float(nums[-1]) + shift:.1f}"  # and its end y
    strap.set("d", " ".join(nums) + " L" + tail)
    problems = strap_off(root, _ROCKER_PLAN)
    assert any(p.startswith("top edge at the hub") for p in problems)
