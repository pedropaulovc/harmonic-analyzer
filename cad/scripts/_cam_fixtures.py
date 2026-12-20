"""Shared workholding-solid and tool-holder builders for CAM recipes.

Every CAM-enrolled recipe (``cad/process/<stem>/cam.py``) checks its posted NC
through ``_gcode.check_fixtures`` (and ``_gcode.check_supports`` whenever a
later setup reseats the part on a face an earlier program machined).  This
module owns the PM-30MV spindle/quill/holder constants, LMS 1232 parallel and
LMS 1268 step-clamp dimensions, and pure builders so recipes do not duplicate
that geometry.

Pure functions only: this module reads no files (shop or plan TOML is passed in
by the caller) and is never imported by any SolidWorks COM leaf.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from enum import Enum
from typing import Any, Iterable, Mapping, Sequence

IN = 25.4

# PM-30MV spindle quill and clamp collar (cad/config/shop-equipment/machines.toml
# machines.pm-30mv; test_cam_nc pins these constants to the shop records).
QUILL_RADIUS_MM = 38.1  # ~3 in quill OD, wider than R8 collet, ER16 nut, JT33 chuck
SPINDLE_NOSE_RADIUS_MM = 1.7360 * IN / 2  # machines.pm-30mv spindle_nose_od_in / 2
QUILL_COLLAR_RADIUS_MM = 4.2415 * IN / 2  # quill_collar_od_in / 2
QUILL_COLLAR_OVER_NOSE_MM = 1.0005 * IN  # quill_collar_underside_over_nose_in

# Tool holders (cad/config/shop-equipment/holders.toml).
WELDON_GAUGE_MM = 1.25 * IN  # holders.end-mill-holder-r8-1-2 gauge_len_in
WELDON_NOSE_RADIUS_MM = 1.374 * IN / 2  # holders.end-mill-holder-r8-1-2 nose_od_in / 2
ER16_GAUGE_MM = 1.49 * IN  # holders.er16-collet-chuck-r8 projection_in
R8_COLLET_GAUGE_MM = 6.3
DRILL_CHUCK_GAUGE_MM = 95.0

# Thin parallels (fixtures.parallels-lms-1232): 6 in long, 1/8 in thick.
PARALLEL_LENGTH_MM = 6 * IN
PARALLEL_THICKNESS_MM = 0.125 * IN
JAW_DEPTH_MM = 2 * IN

# Step-clamp kit (LMS 1268) geometry matching fr_top_frame/cam.py.
STRAP_WIDTH_MM = 15.875
STRAP_THICK_MM = 19.05
TOE_ON_MM = 8.0
STEP_HEEL_MM = IN
STUD_NUT_RADIUS_MM = 11.1

# Default safe plane above stock top and least support bearing on each half.
SAFE_MM = 1.0
MIN_CONTACT_MM = 0.25 * IN

# BS-0 dividing head (125 mm / 5 in 3-jaw chuck, 100 mm centre height).
BS0_CHUCK_RADIUS_MM = 62.5
BS0_JAW_PROTRUSION_MM = IN
BS0_JAW_RADIUS_MM = 30.0
BS0_CHUCK_LENGTH_MM = 6.0 * IN
BS0_TAILSTOCK_HALF_MM = 1.0 * IN
BS0_TAILSTOCK_LENGTH_MM = 4.0 * IN

# Shop tool refs for the Haas Weldon-flat 1/2 in carbide end mills (common.toml):
# 03-0060 (3 in OAL, 1.43 in projection) and 03-0074 (4 in OAL, 2.27 in projection).
_WELDON_SHORT_REFS = frozenset({"endmill-ferrous-1-2-var-4fl"})
_WELDON_LONG_REFS = frozenset({"endmill-ferrous-1-2-var-5fl-long"})
_WELDON_REFS = _WELDON_SHORT_REFS | _WELDON_LONG_REFS

_Z_WORD = re.compile(r"Z(-?\d+(?:\.\d+)?)")
_BINDING = re.compile(r"\{\{process\.(\w+)\}\}")

# Names in keep_out that describe real workholding fixtures rather than part
# stock or sacrificial spoil surfaces intentionally cut by the tool.
_FIXTURE_KEYWORDS = (
    "jaw", "parallel", "vise", "bed", "clamp", "strap", "block", "jack",
    "riser", "angle plate", "v-block", "pin", "fence", "notch", "end stop",
    "bushing", "screw", "stud", "nut", "head", "dividing head", "tailstock",
    "work stop", "mandrel", "middle support", "packing", "table", "pad",
)
_NOT_FIXTURE_EXACT = frozenset({
    "foot", "roof", "rebate floor", "rebate back", "boss", "spigot", "neck",
    "flange", "pilot", "shoulder and neck", "grip beyond the flat", "offcut",
    "the faced blank", "the finished deck", "the finished flange", "the finished pad",
    "the bars between the jaws", "the blanks", "the blanks over the plate",
    "the blanks past the plate", "plate", "rod", "spoil plate", "spoil board",
})


class HolderKind(str, Enum):
    """Spindle holder mounting style for a tool section."""

    R8 = "r8"
    WELDON = "weldon"
    ER16 = "er16"
    CHUCK = "chuck"
    ARBOR = "arbor"


class ParallelLayout(str, Enum):
    """How parallels sit between the PM-6 vise jaws."""

    PAIR = "pair"
    CENTER = "center"
    NONE = "none"


@dataclass(frozen=True)
class ParallelChoice:
    """What rule T-grip (:func:`choose_parallel`) picks: the owned parallel
    ``height`` and the cut's ``stickout`` over the jaw tops on it, or no
    height and the ``reason`` none will do."""

    height: float | None
    stickout: float | None
    reason: str = ""


def choose_parallel(
    heights: Iterable[float],
    now: float,
    stickout: float,
    *,
    stickout_min: float,
    jaw_height: float,
    bed_air: float | None = None,
    floor: float = 0.0,
    grip_needed: float = 0.0,
) -> ParallelChoice:
    """Rule T-grip (cad/config/shop-equipment/cnc.toml cnc.vise-grip): of
    the owned parallel ``heights``, and whatever the setup stands on now
    (``now``: the bed, a riser, a stack), the shortest that stands the
    setup's lowest cut at the jaws at least ``stickout_min`` over the jaw
    tops.

    On ``now`` the cut is ``stickout`` over the jaw tops and the lowest
    point anything reaches between the jaws ``bed_air`` over the vise bed;
    a support taller by d raises both by d. The pick must also keep
    ``floor`` over the bed and leave the part ``grip_needed`` in jaws
    ``jaw_height`` tall; a part standing on its support is gripped
    ``jaw_height`` minus its height. Shorter than the pick would leave the
    cut under ``stickout_min``; taller, more air than the rule's least."""
    need = stickout_min - stickout
    if bed_air is not None:
        need = max(need, floor - bed_air)
    owned = sorted({*(float(h) for h in heights), float(now)})
    fit = [h for h in owned if h - now >= need - 1e-6]
    if not fit:
        tallest = owned[-1]
        return ParallelChoice(None, None, (
            f"the tallest owned parallels ({tallest / IN:.4f} in) leave the cut "
            f"{stickout + tallest - now:.3f} mm over the jaws (rule {stickout_min:g})"
            + ("" if bed_air is None else f" and {bed_air + tallest - now:.3f} mm over the bed (floor {floor:g})")))
    height = fit[0]
    if jaw_height - height < grip_needed - 1e-6:
        return ParallelChoice(None, None, (
            f"the {height / IN:.4f} in parallels the rule needs grip the part {jaw_height - height:.3f} mm, "
            f"under the {grip_needed:.3f} mm the vise limits need"))
    return ParallelChoice(height, stickout + height - now)


# A tap stack ceiling floors to this (.01 in): travelers print it in inches.
TAP_STACK_FLOOR_MM = 0.254


def tap_stack_max_mm(shop: Mapping[str, Any], work_top_mm: float, collet_gauge_mm: float) -> float:
    """The tallest tap guide with the tap in its wrench that fits under the
    collet face over a hand-tap setup (#3285): the PM-30MV's spindle-to-table
    maximum (``shop`` machines.pm-30mv) less the shop's tool-change
    clearance (limits.tool_change_clearance_mm), the work's top over the
    table (``work_top_mm``: the vise bed, the supports and the part, or
    whatever the setup stands on) and the collet's gauge length, floored to
    .01 in."""
    stack = (
        shop["machines"]["pm-30mv"]["spindle_to_table_mm"][1]
        - shop["limits"]["tool_change_clearance_mm"]
        - work_top_mm
        - collet_gauge_mm
    )
    return math.floor(stack / TAP_STACK_FLOOR_MM + 1e-9) * TAP_STACK_FLOOR_MM


def _r(value: float) -> float:
    return round(float(value) + 0.0, 3)


def resolve_param(plan: dict[str, Any], value: Any, what: str = "parameter") -> float:
    """Resolve a literal number or ``{{process.<key>}}`` binding from ``plan``."""
    if isinstance(value, str):
        match = _BINDING.fullmatch(value.strip())
        if not match:
            raise ValueError(f"{what} = {value!r}: expected number or {{{{process.…}}}}")
        value = plan["parameters"][match.group(1)]
    return float(value)


def is_fixture_shape(name: str) -> bool:
    """Whether a ``keep_out`` shape name represents a workholding fixture."""
    low = name.lower()
    if low in _NOT_FIXTURE_EXACT:
        return False
    if low.startswith(("o.d. kept", "plate top", "locating-side tab", "far-side tab", "land ")):
        return False
    if "(the arbor's" in low or "(the cap's" in low or "(the spindle" in low:
        return False
    return any(key in low for key in _FIXTURE_KEYWORDS)


def box(
    name: str,
    x: tuple[float, float],
    y: tuple[float, float],
    z: tuple[float | None, float | None],
    *,
    side_clearance: float | None = None,
    top_clearance: float | None = None,
) -> dict[str, Any]:
    """Axis-aligned workholding box solid for ``_gcode.check_fixtures``."""
    out: dict[str, Any] = {
        "name": name,
        "x": tuple(sorted((_r(x[0]), _r(x[1])))),
        "y": tuple(sorted((_r(y[0]), _r(y[1])))),
        "z": (None if z[0] is None else _r(z[0]), None if z[1] is None else _r(z[1])),
    }
    if side_clearance is not None:
        out["side_clearance"] = _r(side_clearance)
    if top_clearance is not None:
        out["top_clearance"] = _r(top_clearance)
    return out


def cylinder(
    name: str,
    centre: Sequence[float],
    radius: float,
    z: tuple[float | None, float | None],
    *,
    side_clearance: float | None = None,
    top_clearance: float | None = None,
) -> dict[str, Any]:
    """Upright cylindrical workholding solid for ``_gcode.check_fixtures``."""
    out: dict[str, Any] = {
        "name": name,
        "centre": [_r(centre[0]), _r(centre[1])],
        "radius": _r(radius),
        "z": (None if z[0] is None else _r(z[0]), None if z[1] is None else _r(z[1])),
    }
    if side_clearance is not None:
        out["side_clearance"] = _r(side_clearance)
    if top_clearance is not None:
        out["top_clearance"] = _r(top_clearance)
    return out


def poly(
    name: str,
    points: Sequence[Sequence[float]],
    z: tuple[float | None, float | None],
    *,
    side_clearance: float | None = None,
    top_clearance: float | None = None,
) -> dict[str, Any]:
    """Convex-polygon workholding solid for ``_gcode.check_fixtures``."""
    out: dict[str, Any] = {
        "name": name,
        "points": [[_r(p[0]), _r(p[1])] for p in points],
        "z": (None if z[0] is None else _r(z[0]), None if z[1] is None else _r(z[1])),
    }
    if side_clearance is not None:
        out["side_clearance"] = _r(side_clearance)
    if top_clearance is not None:
        out["top_clearance"] = _r(top_clearance)
    return out


def table(z_top: float, span: float = 1000.0) -> dict[str, Any]:
    """Mill table plane solid extending downward from ``z_top``."""
    return box("the table", (-span, span), (-span, span), (None, z_top))


def dividing_head_solids(
    head_centre_height: float,
    jaw_x: float,
    axis_y: float,
    *,
    tailstock_x: float | None = None,
    chuck_radius: float = BS0_CHUCK_RADIUS_MM,
    jaw_radius: float = BS0_JAW_RADIUS_MM,
    jaw_protrusion: float = BS0_JAW_PROTRUSION_MM,
) -> list[dict[str, Any]]:
    """Build mill table, BS-0 3-jaw chuck jaws + body, and optional tailstock solids."""
    body_face = jaw_x - jaw_protrusion
    solids = [
        table(-head_centre_height),
        box(
            "the dividing head chuck jaws",
            (body_face, jaw_x),
            (axis_y - jaw_radius, axis_y + jaw_radius),
            (-head_centre_height, jaw_radius),
        ),
        box(
            "the dividing head 3-jaw chuck body",
            (body_face - BS0_CHUCK_LENGTH_MM, body_face),
            (axis_y - chuck_radius, axis_y + chuck_radius),
            (-head_centre_height, chuck_radius),
        ),
    ]
    if tailstock_x is not None:
        solids.append(
            box(
                "the dividing head tailstock",
                (tailstock_x, tailstock_x + BS0_TAILSTOCK_LENGTH_MM),
                (axis_y - BS0_TAILSTOCK_HALF_MM, axis_y + BS0_TAILSTOCK_HALF_MM),
                (-head_centre_height, BS0_TAILSTOCK_HALF_MM),
            )
        )
    return solids


def clamp_box(
    along: int,
    at: float,
    span: tuple[float, float],
    seat: float,
    top_over_seat: float,
    name: str = "a step clamp",
) -> dict[str, Any]:
    """Conservative full-height step clamp box when no stud position is fixed."""
    width = (at - STUD_NUT_RADIUS_MM, at + STUD_NUT_RADIUS_MM)
    xs, ys = (span, width) if along == 0 else (width, span)
    return box(name, xs, ys, (seat, seat + top_over_seat))


def step_clamp(
    along: int,
    toe: float,
    edge: float,
    out: float,
    at: float,
    seat: float,
    top_over_seat: float,
    *,
    toe_on: float = TOE_ON_MM,
) -> list[dict[str, Any]]:
    """Step clamp strap plus upright stud-and-nut cylinder."""
    inner, stud = edge - out * toe_on, edge + out * toe
    heel = stud + out * STEP_HEEL_MM
    span = (inner, heel)
    width = (at - STRAP_WIDTH_MM / 2, at + STRAP_WIDTH_MM / 2)
    xs, ys = (span, width) if along == 0 else (width, span)
    strap = box("a step clamp's strap", xs, ys, (seat, seat + STRAP_THICK_MM))
    centre = (stud, at) if along == 0 else (at, stud)
    nut = cylinder(
        "a step clamp's stud and nut",
        centre,
        STUD_NUT_RADIUS_MM,
        (None, seat + top_over_seat),
    )
    return [strap, nut]


def vise_solids(
    vise_rec: dict[str, Any],
    across: float,
    parallel_height: float,
    *,
    x_centre: float = 0.0,
    y_fixed: float = 0.0,
    z_base: float = 0.0,
    parallel_length: float = PARALLEL_LENGTH_MM,
    parallel_thickness: float = PARALLEL_THICKNESS_MM,
    parallel_x: tuple[float, float] | None = None,
    jaw_width: float | None = None,
    jaw_depth: float = JAW_DEPTH_MM,
    parallels: ParallelLayout = ParallelLayout.PAIR,
    along: str = "x",
    fixed_side: int = 1,
    jaw_side_clearance: float | None = None,
    parallel_side_clearance: float | None = None,
) -> list[dict[str, Any]]:
    """Build PM-6 vise jaws, bed, and parallels in an arbitrary setup frame."""
    jaw_w = float(vise_rec["jaw_width_mm"]) if jaw_width is None else float(jaw_width)
    jaw_h = float(vise_rec["jaw_height_mm"])
    half, pl = jaw_w / 2, parallel_length / 2
    bed = z_base - parallel_height
    jaw_top = bed + jaw_h
    along_span = (x_centre - half, x_centre + half)
    par_span = parallel_x if parallel_x is not None else (x_centre - pl, x_centre + pl)
    s = 1.0 if fixed_side >= 0 else -1.0
    fixed_band = (y_fixed, y_fixed + s * jaw_depth)
    moving_face = y_fixed - s * across
    moving_band = (moving_face - s * jaw_depth, moving_face)
    bed_band = (moving_face, y_fixed)

    def make(
        name: str,
        a_span: tuple[float, float],
        c_span: tuple[float, float],
        z: tuple[float | None, float | None],
        sc: float | None = None,
    ) -> dict[str, Any]:
        return (
            box(name, a_span, c_span, z, side_clearance=sc)
            if along == "x"
            else box(name, c_span, a_span, z, side_clearance=sc)
        )

    solids = [
        make("the fixed jaw", along_span, fixed_band, (bed, jaw_top), jaw_side_clearance),
        make("the moving jaw", along_span, moving_band, (bed, jaw_top), jaw_side_clearance),
        make("the vise bed", along_span, bed_band, (None, bed)),
    ]
    if parallel_height > 0.0 and parallels is ParallelLayout.PAIR:
        solids += [
            make("the fixed-jaw parallel", par_span, (y_fixed - s * parallel_thickness, y_fixed), (bed, z_base), parallel_side_clearance),
            make("the moving-jaw parallel", par_span, (moving_face, moving_face + s * parallel_thickness), (bed, z_base), parallel_side_clearance),
        ]
    elif parallel_height > 0.0 and parallels is ParallelLayout.CENTER:
        mid = (y_fixed + moving_face) / 2
        solids.append(
            make("the parallel", par_span, (mid - parallel_thickness / 2, mid + parallel_thickness / 2), (bed, z_base), parallel_side_clearance)
        )
    return solids


def vise_solids_from_jaws(
    fixed_jaw: dict[str, Any],
    moving_jaw: dict[str, Any],
    vise_rec: dict[str, Any],
    parallel_height: float,
    *,
    parallels: ParallelLayout = ParallelLayout.PAIR,
    parallel_length: float = PARALLEL_LENGTH_MM,
    parallel_thickness: float = PARALLEL_THICKNESS_MM,
    parallel_x: tuple[float, float] | None = None,
    jaw_side_clearance: float | None = None,
    parallel_side_clearance: float | None = None,
) -> list[dict[str, Any]]:
    """Expand a recipe's fixed/moving jaw keep-out boxes into full vise solids."""
    fx0, fx1 = sorted(map(float, fixed_jaw["x"]))
    fy0, fy1 = sorted(map(float, fixed_jaw["y"]))
    mx0, mx1 = sorted(map(float, moving_jaw["x"]))
    my0, my1 = sorted(map(float, moving_jaw["y"]))
    jaw_top = max(float(fixed_jaw["z_top"]), float(moving_jaw["z_top"]))
    jaw_h = float(vise_rec["jaw_height_mm"])
    z_base = jaw_top - jaw_h + parallel_height

    jaw_w_nom = float(vise_rec["jaw_width_mm"])
    if abs(fx0 - mx0) < 1.0 and abs(fx1 - mx1) < 1.0:
        along = "x"
        along_lo, along_hi = min(fx0, mx0), max(fx1, mx1)
        x_centre = (along_lo + along_hi) / 2
        jaw_width = max(along_hi - along_lo, jaw_w_nom)
        if fy0 >= my1 - 1e-6:
            y_fixed, across, fixed_side = fy0, fy0 - my1, 1
        else:
            y_fixed, across, fixed_side = fy1, my0 - fy1, -1
        jaw_depth = max(fy1 - fy0, my1 - my0, JAW_DEPTH_MM)
    else:
        along = "y"
        along_lo, along_hi = min(fy0, my0), max(fy1, my1)
        x_centre = (along_lo + along_hi) / 2
        jaw_width = max(along_hi - along_lo, jaw_w_nom)
        if fx0 >= mx1 - 1e-6:
            y_fixed, across, fixed_side = fx0, fx0 - mx1, 1
        else:
            y_fixed, across, fixed_side = fx1, mx0 - fx1, -1
        jaw_depth = max(fx1 - fx0, mx1 - mx0, JAW_DEPTH_MM)

    return vise_solids(
        vise_rec,
        across,
        parallel_height,
        x_centre=x_centre,
        y_fixed=y_fixed,
        z_base=z_base,
        parallel_length=parallel_length,
        parallel_thickness=parallel_thickness,
        parallel_x=parallel_x,
        jaw_width=jaw_width,
        jaw_depth=jaw_depth,
        parallels=parallels,
        along=along,
        fixed_side=fixed_side,
        jaw_side_clearance=jaw_side_clearance,
        parallel_side_clearance=parallel_side_clearance,
    )


def parallel_support(
    name: str,
    x: tuple[float, float],
    y: tuple[float, float],
    top: float,
    plane: float,
    *,
    along: int = 0,
    min_contact_mm: float = MIN_CONTACT_MM,
) -> dict[str, Any]:
    """Build one support descriptor for ``_gcode.check_supports``."""
    return {
        "name": name,
        "x": tuple(sorted((_r(x[0]), _r(x[1])))),
        "y": tuple(sorted((_r(y[0]), _r(y[1])))),
        "top": _r(top),
        "plane": _r(plane),
        "along": along,
        "min_contact_mm": _r(min_contact_mm),
    }


def tool_stack(
    radius: float,
    reach: float,
    *,
    holder: HolderKind = HolderKind.R8,
    shape: str = "flat",
    gauge: float | None = None,
    holder_radius: float | None = None,
    weldon_nose_radius: float = WELDON_NOSE_RADIUS_MM,
    include_collar: bool = True,
) -> dict[str, Any]:
    """Build one tool-section descriptor for ``_gcode.check_fixtures`` / ``check_supports``."""
    tool_shape = "ball" if shape in ("ball", "ballend") else "flat"
    if holder is HolderKind.ARBOR:
        return {
            "radius": _r(radius),
            "reach": _r(reach),
            "holder_radius": _r(QUILL_RADIUS_MM if holder_radius is None else holder_radius),
            "shape": tool_shape,
        }
    if holder is HolderKind.WELDON:
        g = WELDON_GAUGE_MM if gauge is None else float(gauge)
        out: dict[str, Any] = {
            "radius": _r(radius),
            "reach": _r(reach),
            "holder_radius": _r(weldon_nose_radius if holder_radius is None else holder_radius),
            "shape": tool_shape,
        }
        if include_collar:
            out["collar"] = [_r(QUILL_COLLAR_RADIUS_MM), _r(reach + g)]
        return out
    if holder is HolderKind.ER16:
        g = ER16_GAUGE_MM if gauge is None else float(gauge)
    elif holder is HolderKind.CHUCK:
        g = DRILL_CHUCK_GAUGE_MM if gauge is None else float(gauge)
    else:
        g = R8_COLLET_GAUGE_MM if gauge is None else float(gauge)
    out = {
        "radius": _r(radius),
        "reach": _r(reach),
        "holder_radius": _r(QUILL_RADIUS_MM if holder_radius is None else holder_radius),
        "shape": tool_shape,
    }
    if include_collar:
        out["collar"] = [_r(QUILL_COLLAR_RADIUS_MM), _r(reach + g + QUILL_COLLAR_OVER_NOSE_MM)]
    return out


def lowest_z(lines: Iterable[str]) -> float | None:
    """Lowest numeric Z coordinate appearing in a sequence of G-code lines."""
    zs = [float(m.group(1)) for line in lines for m in _Z_WORD.finditer(line)]
    return min(zs) if zs else None


def _setup_op_texts(setup: dict[str, Any]) -> list[str]:
    """Collect all prose strings from a setup's operations (instruction, detailed, inspection, steps)."""
    out: list[str] = []
    for op in setup.get("operations", ()):
        for field in ("instruction", "instruction_detailed", "inspection"):
            val = op.get(field)
            if isinstance(val, str) and val:
                out.append(val)
        steps = op.get("steps")
        if isinstance(steps, list):
            for step in steps:
                if isinstance(step, dict):
                    txt = step.get("text")
                    if isinstance(txt, str) and txt:
                        out.append(txt)
                elif isinstance(step, str) and step:
                    out.append(step)
    return out


def _program_short_tokens(name: str, stem_prefix: str) -> tuple[str, ...]:
    """Candidate full and stem-stripped suffix tokens for a program name."""
    if stem_prefix and name.startswith(stem_prefix):
        suffix = name[len(stem_prefix):]
        if suffix:
            return (name, suffix)
    return (name,)


def setup_by_program(plan: dict[str, Any], program_names: Sequence[str]) -> dict[str, dict[str, Any]]:
    """Map each program name to the plan setup that runs it.

    Pass 1 prefers explicit ``programs`` lists and ``Run <name>`` instructions
    (across ``instruction``, ``instruction_detailed``, ``inspection``, and
    ``steps``) over passing prose mentions in earlier setups.
    Pass 2 resolves range references (e.g. ``03-walls-0605 to 08-walls-0630`` or
    ``...-01-flat to -08-walls-0630``) in ``datum`` and operation texts.
    Pass 3 falls back to exact word-boundary mentions in ``datum`` and op texts.
    Pass 4 maps any remaining program when the plan has a single CNC setup.
    """
    setups = list(plan.get("setups", ()))
    names = list(program_names)
    found: dict[str, dict[str, Any]] = {}
    op_texts = [_setup_op_texts(su) for su in setups]

    # Pass 1: explicit setup.programs list or "Run <name>" in operation text.
    run_pats = {
        name: re.compile(rf"\brun\s+`?{re.escape(name)}`?\b", re.IGNORECASE)
        for name in names
    }
    for su, texts in zip(setups, op_texts):
        su_progs = set(su.get("programs", ())) if isinstance(su.get("programs"), (list, tuple)) else set()
        for name in names:
            if name in found:
                continue
            if name in su_progs or any(run_pats[name].search(t) for t in texts):
                found[name] = su

    # Pass 2: range references in datum or operation texts (e.g. "01-flat to -08-walls-0630").
    if len(found) < len(names) and len(names) >= 2:
        # Derive common "<stem>-" prefix across programs (up to the dash before the 2-digit index).
        stem_prefix = ""
        m0 = re.match(r"^(.+-)\d{2}(?:-|$)", names[0])
        if m0 and all(n.startswith(m0.group(1)) for n in names):
            stem_prefix = m0.group(1)
        for su, texts in zip(setups, op_texts):
            datum = su.get("datum")
            blobs = ([datum] if isinstance(datum, str) and datum else []) + texts
            if not blobs:
                continue
            for i in range(len(names)):
                toks_a = _program_short_tokens(names[i], stem_prefix)
                for j in range(i + 1, len(names)):
                    if all(names[k] in found for k in range(i, j + 1)):
                        continue
                    toks_b = _program_short_tokens(names[j], stem_prefix)
                    matched = False
                    for ta in toks_a:
                        for tb in toks_b:
                            pat = re.compile(
                                rf"(?<![A-Za-z0-9_])-?{re.escape(ta)}\s+(?:to|–|—|\.\.)\s+-?{re.escape(tb)}\b",
                                re.IGNORECASE,
                            )
                            if any(pat.search(b) for b in blobs):
                                matched = True
                                break
                        if matched:
                            break
                    if matched:
                        for k in range(i, j + 1):
                            found.setdefault(names[k], su)

    # Pass 3: exact word-boundary mention in datum or operation texts.
    if len(found) < len(names):
        mention_pats = {name: re.compile(rf"\b{re.escape(name)}\b") for name in names if name not in found}
        for su, texts in zip(setups, op_texts):
            datum = su.get("datum")
            blobs = ([datum] if isinstance(datum, str) and datum else []) + texts
            for name, pat in list(mention_pats.items()):
                if any(pat.search(b) for b in blobs):
                    found[name] = su
                    mention_pats.pop(name)

    # Pass 4: single CNC setup fallback (e.g. family/wheel plans whose program list sits in [[notes]]).
    if len(found) < len(names):
        cnc_setups = [
            su
            for su in setups
            if su.get("machine_ref") == "pm-30mv" or isinstance(su.get("vise_hold"), (dict, list))
        ]
        if len(cnc_setups) == 1:
            for name in names:
                found.setdefault(name, cnc_setups[0])

    return found


def vise_parallel_height(plan: dict[str, Any], vh: Any) -> float | None:
    """Resolve ``parallel_height_mm`` from a dict or list-of-dicts ``vise_hold``."""
    if isinstance(vh, dict):
        if "parallel_height_mm" not in vh:
            return None
        return resolve_param(plan, vh["parallel_height_mm"], "vise_hold.parallel_height_mm")
    if isinstance(vh, list) and vh:
        entries = [e for e in vh if isinstance(e, dict) and "parallel_height_mm" in e]
        if not entries:
            return None
        heights = [
            resolve_param(plan, e["parallel_height_mm"], "vise_hold[].parallel_height_mm")
            for e in entries
        ]
        if max(heights) - min(heights) > 1e-6:
            raise ValueError(
                f"vise_hold list has varying parallel_height_mm {heights}; pass an explicit parallel_height override"
            )
        return heights[0]
    return None


def _plan_projection(
    params: dict[str, Any],
    tool_id: str,
    ref: str,
    rec: dict[str, Any],
    dia: float,
    top: float,
    z_min: float,
    holder: HolderKind,
) -> float:
    """Resolve a tool's stick-out below its holder from plan parameters or shop flute length."""
    low = f"{tool_id} {ref}".lower()
    depth = max(top - z_min + SAFE_MM, SAFE_MM)
    flute = rec.get("flute_length_mm")
    if holder is HolderKind.WELDON:
        if ref in _WELDON_LONG_REFS or "03-0074" in ref or "long" in low:
            for key in ("half_mill_long_projection_mm", "neck_mill_projection_mm"):
                if key in params:
                    return float(params[key])
            return 2.27 * IN
        for key in ("half_mill_projection_mm", "em_half_projection_mm", "half_mill_projection_min_mm"):
            if key in params:
                return float(params[key])
        return 1.43 * IN
    if "spot" in low or "centre" in low:
        for key in ("spot_projection_mm", "spot_projection_min_mm"):
            if key in params:
                return float(params[key])
        return max(20.0, depth)
    if "chamfer" in low:
        for key in ("chamfer_projection_mm", "chamfer_projection_min_mm"):
            if key in params:
                return float(params[key])
        # Chamfer-mill flute_length_mm in shop records is only the 45-deg bevel
        # height (dia/2), never the collet stick-out; floor at 3/4 in (19.05 mm).
        return max(float(flute) if flute is not None else 19.05, 19.05, depth)
    if "ball" in low:
        for key in ("ball_projection_mm", "ball_insert_projection_mm"):
            if key in params:
                return float(params[key])
        return max(float(flute) if flute is not None else 19.05, depth)
    if "ream" in low:
        for key in ("ream_projection_mm", "reamer_projection_mm", "reamer_4385_projection_mm"):
            if key in params:
                return float(params[key])
        return max(float(flute) if flute is not None else 25.4, depth)
    if "drill" in low:
        num = tool_id.replace("drill-", "").replace("-", "_")
        for key in (
            f"drill_{num}_projection_min_mm",
            f"drill_{num}_projection_mm",
            "drill_projection_mm",
            "drill_projection_min_mm",
        ):
            if key in params:
                return float(params[key])
        return max(float(flute) if flute is not None else 25.4, depth)
    candidates: list[str] = []
    if math.isclose(dia, 1.0, abs_tol=0.15):
        candidates += ["em_one_projection_mm"]
    elif math.isclose(dia, 1.5875, abs_tol=0.1):
        candidates += ["em_sixteenth_projection_min_mm", "engraver_projection_mm"]
    elif math.isclose(dia, 3.175, abs_tol=0.1):
        candidates += [
            "em_eighth_projection_min_mm", "eighth_mill_projection_min_mm",
            "eighth_projection_min_mm", "small_mill_projection_min_mm",
            "slot_projection_min_mm", "root_projection_min_mm",
        ]
    elif math.isclose(dia, 6.35, abs_tol=0.1):
        candidates += [
            "em_quarter_projection_mm", "em_quarter_projection_min_mm",
            "quarter_mill_projection_mm", "quarter_mill_projection_min_mm",
            "quarter_projection_mm", "quarter_projection_min_mm",
        ]
    elif math.isclose(dia, 9.525, abs_tol=0.1):
        candidates += ["em_projection_mm", "em_projection_min_mm", "mill_projection_min_mm"]
    elif math.isclose(dia, 12.7, abs_tol=0.1):
        candidates += [
            "hss_half_projection_mm", "slot_mill_projection_mm", "half_mill_projection_mm",
            "em_half_projection_mm", "half_mill_projection_min_mm",
        ]
    candidates += ["em_projection_mm", "em_projection_min_mm", "tool_projection_min_mm"]
    for key in candidates:
        if key in params:
            return float(params[key])
    return max(float(flute) if flute is not None else 19.05, depth)


def infer_tool_stack(
    plan: dict[str, Any],
    shop: dict[str, Any],
    tool_id: str,
    dia: float,
    *,
    top: float,
    z_min: float,
    shape: str = "endmill",
    projection: float | None = None,
    holder: HolderKind | None = None,
    gauge: float | None = None,
    holder_radius: float | None = None,
) -> dict[str, Any]:
    """Build a tool stack from plan/shop tool records and section Z extents."""
    params = plan.get("parameters", {})
    ref = next((t.get("ref", "") for t in plan.get("tools", ()) if t.get("id") == tool_id), "")
    rec = shop.get("tools", {}).get(ref, {})
    lower_id = f"{tool_id} {ref}".lower()
    desc = str(rec.get("description", "")).lower()

    if holder is None:
        if any(k in lower_id for k in ("slitting", "saw", "gear-cutter", "involute")):
            holder = HolderKind.ARBOR
        elif ref in _WELDON_REFS or "03-0060" in ref or "03-0074" in ref or (
            "weldon_holder_gauge_mm" in params
            and math.isclose(dia, 12.7, abs_tol=0.1)
            and shape == "endmill"
            and "hss" not in lower_id
            and "hss" not in desc
            and "drill" not in lower_id
        ):
            holder = HolderKind.WELDON
        elif shape == "drill" or any(k in lower_id for k in ("drill", "spot", "centre", "ream", "tap")):
            holder = HolderKind.CHUCK
        else:
            holder = HolderKind.R8

    if projection is None:
        projection = _plan_projection(params, tool_id, ref, rec, dia, top, z_min, holder)

    if gauge is None:
        if holder is HolderKind.WELDON and "weldon_holder_gauge_mm" in params:
            gauge = float(params["weldon_holder_gauge_mm"])
        elif holder is HolderKind.R8 and "r8_collet_gauge_mm" in params:
            gauge = float(params["r8_collet_gauge_mm"])
        elif holder is HolderKind.CHUCK and "drill_chuck_gauge_mm" in params:
            gauge = float(params["drill_chuck_gauge_mm"])

    weldon_nose_r = (
        float(params["weldon_holder_nose_od_mm"]) / 2
        if "weldon_holder_nose_od_mm" in params
        else WELDON_NOSE_RADIUS_MM
    )
    return tool_stack(
        dia / 2,
        projection,
        holder=holder,
        shape=shape,
        gauge=gauge,
        holder_radius=holder_radius,
        weldon_nose_radius=weldon_nose_r,
    )


def _keep_out_solids(
    checks: list[tuple[str, str, dict[str, Any]]],
    *,
    skip_jaws: bool = False,
    side_clearances: Mapping[str, float] | None = None,
    z_shifts: Mapping[str, float] | None = None,
) -> list[dict[str, Any]]:
    """Extract unique non-part fixture solids from a program's ``keep_out`` checks."""
    solids: list[dict[str, Any]] = []
    seen: set[tuple] = set()
    sc_map = {k.lower(): v for k, v in (side_clearances or {}).items()}
    zs_map = {k.lower(): float(v) for k, v in (z_shifts or {}).items()}
    for _prog, check, kw in checks:
        if check != "keep_out":
            continue
        for b in kw.get("boxes", ()):
            name = b["name"]
            low = name.lower()
            if skip_jaws and low in ("fixed jaw", "moving jaw"):
                continue
            if not is_fixture_shape(name):
                continue
            z_top = float(b["z_top"]) + zs_map.get(low, 0.0)
            key = ("b", name, tuple(b["x"]), tuple(b["y"]), z_top, b.get("z_bottom"))
            if key in seen:
                continue
            seen.add(key)
            solids.append(
                box(name, b["x"], b["y"], (b.get("z_bottom"), z_top), side_clearance=sc_map.get(low))
            )
        for ci in kw.get("circles", ()):
            name = ci["name"]
            low = name.lower()
            if not is_fixture_shape(name):
                continue
            z_top = float(ci["z_top"]) + zs_map.get(low, 0.0)
            key = ("c", name, tuple(ci["centre"]), ci["radius"], z_top, ci.get("z_bottom"))
            if key in seen:
                continue
            seen.add(key)
            solids.append(
                cylinder(name, ci["centre"], ci["radius"], (ci.get("z_bottom"), z_top), side_clearance=sc_map.get(low))
            )
        for pl in kw.get("polys", ()):
            name = pl["name"]
            low = name.lower()
            if not is_fixture_shape(name):
                continue
            z_top = float(pl["z_top"]) + zs_map.get(low, 0.0)
            pts = tuple(tuple(p) for p in pl["points"])
            key = ("p", name, pts, z_top, pl.get("z_bottom"))
            if key in seen:
                continue
            seen.add(key)
            solids.append(
                poly(name, pl["points"], (pl.get("z_bottom"), z_top), side_clearance=sc_map.get(low))
            )
    return solids


def append_fixtures(
    expect: list[list[Any]],
    *,
    programs: Sequence[tuple[str, Sequence[Any]]],
    plan: dict[str, Any],
    shop: dict[str, Any],
    numbers: Mapping[str, int],
    jobs: Sequence[dict[str, Any]] | Mapping[str, Sequence[dict[str, Any]]] = (),
    overrides: Mapping[str, dict[str, Any]] | None = None,
    supports: Mapping[str, list[dict[str, Any]]] | None = None,
) -> None:
    """Append ``fixtures`` (and optional ``supports``) expectations for every
    cutting program in ``programs``.

    For each cutting program (every program without a ``tap_stop`` check),
    derives tool-section stacks from ``plan``/``shop``/``jobs``/``expect`` and
    workholding solids from ``overrides[name]`` or from the program's
    ``keep_out`` fixture shapes expanded with PM-6 vise bed and parallels from
    its setup's ``vise_hold``.
    """
    vise_rec = shop["workholding"]["vise-pm-6"]
    names = [name for name, _ops in programs]
    setup_map = setup_by_program(plan, names)
    num_to_id = {num: tid for tid, num in numbers.items()}
    by_prog: dict[str, list[tuple[str, str, dict[str, Any]]]] = {}
    for prog, check, kw in expect:
        by_prog.setdefault(prog.partition("@")[0], []).append((prog, check, kw))
    op_to_job: dict[str, dict[str, Any]] = {}
    job_iter = (
        (j for group in jobs.values() for j in group)
        if isinstance(jobs, Mapping)
        else jobs
    )
    for job in job_iter:
        if not isinstance(job, Mapping):
            continue
        if "ops" in job:
            for op in job["ops"]:
                op_to_job[op[0]] = job
        elif "key" in job:
            op_to_job[job["key"]] = job

    ovr_map = overrides or {}
    sup_map = supports or {}

    for name, ops in programs:
        checks = by_prog.get(name, [])
        if any(c == "tap_stop" for _p, c, _kw in checks):
            continue
        ovr = ovr_map.get(name, {})

        # Determine tool sections for this program.
        tc_kw = next((kw for _p, c, kw in checks if c == "tool_changes"), None)
        sp_kw = next((kw for _p, c, kw in checks if c == "spindle"), None)
        if "tools" in ovr:
            tools = ovr["tools"]
        else:
            # Count sections from spindle sequence or tool_changes.
            if sp_kw and isinstance(sp_kw.get("rpm"), list):
                n_sec = len(sp_kw["rpm"])
            elif tc_kw:
                n_sec = len(tc_kw.get("tools", ())) + (0 if tc_kw.get("loads_first", True) else 1)
            else:
                n_sec = 1
            n_sec = max(n_sec, 1)

            # Collect per-section air_feed top, depth/holes z_min, keep_out radius.
            tops: dict[int, float] = {}
            z_mins: dict[int, float] = {}
            ko_radii: dict[int, float] = {}
            prog_z_min: float | None = None
            for prog, check, kw in checks:
                sec = int(prog.partition("@")[2]) if "@" in prog else None
                if check == "air_feed":
                    if sec is not None:
                        tops[sec] = float(kw["z_top"])
                    else:
                        for k in range(n_sec):
                            tops.setdefault(k, float(kw["z_top"]))
                elif check == "depth":
                    if sec is not None:
                        z_mins[sec] = min(z_mins.get(sec, math.inf), float(kw["z_min"]))
                    else:
                        prog_z_min = float(kw["z_min"])
                elif check == "holes" and "z_bottom" in kw:
                    if sec is not None:
                        z_mins[sec] = min(z_mins.get(sec, math.inf), float(kw["z_bottom"]))
                    else:
                        prog_z_min = min(prog_z_min if prog_z_min is not None else math.inf, float(kw["z_bottom"]))
                elif check == "keep_out" and "radius" in kw:
                    if sec is not None:
                        ko_radii.setdefault(sec, float(kw["radius"]))
                    else:
                        for k in range(n_sec):
                            ko_radii.setdefault(k, float(kw["radius"]))

            # Resolve per-section job info from PROGRAMS ops -> jobs.
            sec_jobs: list[dict[str, Any] | None] = []
            if ops and isinstance(ops[0], tuple):
                for group in ops:
                    first_key = group[0] if group else None
                    sec_jobs.append(op_to_job.get(first_key))
            elif ops:
                sec_jobs.append(op_to_job.get(ops[0]))
            while len(sec_jobs) < n_sec:
                sec_jobs.append(None)

            tc_tools = list(tc_kw.get("tools", ())) if tc_kw else []
            loads_first = tc_kw.get("loads_first", True) if tc_kw else True
            tools = []
            for k in range(n_sec):
                job = sec_jobs[k]
                if job is not None and "tool" in job:
                    tid = job["tool"]
                elif loads_first and k < len(tc_tools):
                    tid = num_to_id.get(tc_tools[k], "")
                elif not loads_first and k > 0 and k - 1 < len(tc_tools):
                    tid = num_to_id.get(tc_tools[k - 1], "")
                else:
                    tid = ""
                ref = next((t.get("ref", "") for t in plan.get("tools", ()) if t.get("id") == tid), "")
                rec = shop.get("tools", {}).get(ref, {})
                if k in ovr.get("radii", {}):
                    dia = 2.0 * float(ovr["radii"][k])
                elif job is not None and "dia" in job:
                    dia = float(job["dia"])
                elif k in ko_radii:
                    dia = 2.0 * ko_radii[k]
                elif "diameter_mm" in rec:
                    dia = float(rec["diameter_mm"])
                else:
                    dia = 6.35
                shape = job.get("shape", "endmill") if job is not None else "endmill"
                top = tops.get(k, 0.0)
                if k in z_mins:
                    z_min = z_mins[k]
                elif job is not None and job.get("ops"):
                    lz = lowest_z(line for _ok, _ol, lines in job["ops"] for line in lines)
                    z_min = lz if lz is not None else (prog_z_min if prog_z_min is not None else top)
                elif job is not None and job.get("lines"):
                    lz = lowest_z(job["lines"])
                    z_min = lz if lz is not None else (prog_z_min if prog_z_min is not None else top)
                else:
                    z_min = prog_z_min if prog_z_min is not None else top
                tools.append(
                    infer_tool_stack(
                        plan,
                        shop,
                        tid,
                        dia,
                        top=top,
                        z_min=z_min,
                        shape=shape,
                        projection=ovr.get("projections", {}).get(k),
                        holder=ovr.get("holders", {}).get(k),
                        gauge=ovr.get("gauges", {}).get(k),
                        holder_radius=ovr.get("holder_radii", {}).get(k),
                    )
                )

        # Build workholding solids.
        if "solids" in ovr:
            solids = list(ovr["solids"])
        else:
            ko_boxes = [b for _p, c, kw in checks if c == "keep_out" for b in kw.get("boxes", ())]
            fixed = next((b for b in ko_boxes if b["name"].lower() == "fixed jaw"), None)
            moving = next((b for b in ko_boxes if b["name"].lower() == "moving jaw"), None)
            has_explicit_parallels = any(
                "parallel" in b["name"].lower() for b in ko_boxes
            )
            su = setup_map.get(name)
            vh = su.get("vise_hold") if isinstance(su, dict) else None
            side_clearances = ovr.get("side_clearances")
            z_shifts = ovr.get("z_shifts")
            vh_par_h = None if "parallel_height" in ovr else vise_parallel_height(plan, vh)
            if fixed and moving and ("parallel_height" in ovr or vh_par_h is not None):
                par_h = float(ovr["parallel_height"]) if "parallel_height" in ovr else float(vh_par_h)
                par_layout = ovr.get(
                    "parallels",
                    ParallelLayout.NONE if has_explicit_parallels else ParallelLayout.PAIR,
                )
                solids = vise_solids_from_jaws(
                    fixed,
                    moving,
                    vise_rec,
                    par_h,
                    parallels=par_layout,
                    parallel_x=ovr.get("parallel_x"),
                    jaw_side_clearance=ovr.get("jaw_side_clearance"),
                    parallel_side_clearance=ovr.get("parallel_side_clearance"),
                )
                # Keep any additional non-jaw fixture shapes from keep_out (parallels, pins, jacks, pads, clamps).
                extra_ko = _keep_out_solids(
                    checks, skip_jaws=True, side_clearances=side_clearances, z_shifts=z_shifts
                )
                # Avoid duplicating vise bed if keep_out also listed it.
                solids += [s for s in extra_ko if s["name"].lower() != "vise bed"]
            else:
                solids = _keep_out_solids(
                    checks, skip_jaws=False, side_clearances=side_clearances, z_shifts=z_shifts
                )

        if "extra_solids" in ovr:
            solids += list(ovr["extra_solids"])

        if "sections" in ovr:
            for k, sec_ovr in sorted(ovr["sections"].items()):
                sec_solids = list(sec_ovr["solids"]) if "solids" in sec_ovr else list(solids)
                if "extra_solids" in sec_ovr:
                    sec_solids += list(sec_ovr["extra_solids"])
                sec_kw: dict[str, Any] = {"tools": [tools[k]], "solids": sec_solids}
                if "vise" in sec_ovr:
                    sec_kw["vise"] = sec_ovr["vise"]
                expect.append([f"{name}@{k}", "fixtures", sec_kw])
        else:
            if not solids and "vise" not in ovr:
                raise ValueError(f"{name}: no workholding solids resolved for fixtures check")
            kw_out: dict[str, Any] = {"tools": tools, "solids": solids}
            if "vise" in ovr:
                kw_out["vise"] = ovr["vise"]
            expect.append([name, "fixtures", kw_out])

        if name in sup_map:
            expect.append([name, "supports", {"tools": tools, "supports": sup_map[name]}])
