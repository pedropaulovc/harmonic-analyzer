"""Plan readers, constants and hand-written G-code blocks the flat-bar CAM
recipes share (``cad/process/{ch_amplitude_bar,ch_channel_lever,
ch_connecting_rod,ch_rocker_strap}/cam.py``, #3277), so one fix reaches them
all.

Stdlib only: a recipe imports it at module level, on the host and inside
``freecadcmd`` (whose runtime puts this directory on ``sys.path``). It is an
input of each ``cam:<stem>`` task whose recipe imports it
(``_cam_programs.cam_inputs``, ``helpers/_cam_flatbar.py``), and of no other.

The G-code blocks are millimetre lines with a ``{feed}`` placeholder; the
recipe formats the feed and the runtime writes them in inches.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterator
from typing import Any

IN = 25.4
# ANSI #1 combined drill and countersink, 60° included (McMaster 2925A11,
# "for 3/64 in drill bit"): the shop record names the tool, not its geometry.
CENTRE_DRILL = {
    "pilot_mm": 3 / 64 * IN,
    "pilot_length_mm": 3 / 64 * IN,
    "body_mm": 1 / 8 * IN,
    "point_deg": 60.0,
}
# Jobber drills' point (the shop records give the diameter only).
DRILL_POINT_DEG = 118.0
# Plunges and drill R planes start this far above the stock top: real G0
# brings the tool down to it.
SAFE_MM = 1.0
# Moves between cuts run this far above the stock top.
CLEAR_MM = 5.0
# Rapid re-entry into a pecked hole stops this far above the last peck.
PECK_REENTRY_MM = 0.5
# A plan number the recipe recomputes must agree to this (its rounding).
PLAN_TOL_MM = 0.01


def plan_operations(plan: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """Every operation of every setup, in plan order."""
    for setup in plan["setups"]:
        yield from setup.get("operations", ())


def op_with_cut(plan: dict[str, Any], name: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """The operation holding the milling cut ``name``, and the cut."""
    for op in plan_operations(plan):
        for cut_record in op.get("milling_cuts", ()):
            if cut_record["name"] == name:
                return op, cut_record
    raise KeyError(f"plan has no milling cut {name!r}")


def resolve(plan: dict[str, Any], value: Any, what: str) -> float:
    """A number, or a ``{{process.<parameter>}}`` binding read from
    [parameters]. A ``{{cad.…}}`` binding is the prechips adapter's, which a
    recipe cannot evaluate, so it is refused."""
    if isinstance(value, str):
        match = re.fullmatch(r"\{\{process\.(\w+)\}\}", value.strip())
        if not match:
            raise ValueError(
                f"{what} = {value!r}: only numbers and {{{{process.…}}}} bindings are read"
            )
        value = plan["parameters"][match.group(1)]
    return float(value)


def cut(plan: dict[str, Any], name: str, key: str) -> float:
    """Field ``key`` of the plan's milling cut ``name``."""
    return resolve(plan, op_with_cut(plan, name)[1][key], f"'{name}' {key}")


def setting(plan: dict[str, Any], shop: dict[str, Any], name: str) -> tuple[float, float]:
    """(rpm, mm/min) of the operation holding the cut ``name``: the shop
    setting it names (chip load × flutes × rpm), or, with no setting, the
    rpm and feed the cut itself authors. A cut that authors an rpm or feed
    besides its setting must state the setting's."""
    op, record_cut = op_with_cut(plan, name)
    if "settings" not in op:
        return cut(plan, name, "rpm"), cut(plan, name, "feed_mm_min")
    record = shop["settings"][op["settings"]]
    rpm = float(record["rpm"])
    feed = record["chip_load_mm_per_tooth"] * record["flutes"] * rpm
    for key, expected in (("rpm", rpm), ("feed_mm_min", feed)):
        if key in record_cut and not math.isclose(cut(plan, name, key), expected, abs_tol=1e-3):
            raise ValueError(
                f"'{name}' {key} {cut(plan, name, key):g} is not its setting's {expected:g}"
            )
    return rpm, feed


def shop_tool(plan: dict[str, Any], shop: dict[str, Any], tool: str) -> dict[str, Any]:
    """The shop record of the plan tool ``tool``."""
    ref = next(t["ref"] for t in plan["tools"] if t["id"] == tool)
    return shop["tools"][ref]


def levels(top: float, bottom: float, max_step: float) -> list[float]:
    """Equal steps no larger than ``max_step`` from ``top`` to ``bottom``,
    ``bottom`` last."""
    n = math.ceil((top - bottom) / max_step - 1e-9)
    return [top - (top - bottom) * (k + 1) / n for k in range(n - 1)] + [bottom]


def r(value: float) -> float:
    """A coordinate as the post prints it (3 places)."""
    return round(value + 0.0, 3)


def agree(plan: dict[str, Any], key: str, value: float, tol: float = PLAN_TOL_MM) -> None:
    """A plan parameter the recipe recomputes from the export and the shop."""
    stated = plan["parameters"][key]
    if not math.isclose(stated, value, abs_tol=tol):
        raise ValueError(f"process.{key} {stated:g}, the recipe computes {value:.4f}")


def spot_depth(dia: float) -> float:
    """Depth below the surface at which the #1 centre drill's 60° countersink
    reaches ``dia``; refused unless it is between the pilot and the body."""
    pilot, body = CENTRE_DRILL["pilot_mm"], CENTRE_DRILL["body_mm"]
    if not pilot < dia <= body:
        raise ValueError(
            f"spot Ø{dia:.3f} is not between the pilot Ø{pilot:.3f} and the body Ø{body:.3f}"
        )
    half = math.radians(CENTRE_DRILL["point_deg"] / 2)
    return CENTRE_DRILL["pilot_length_mm"] + (dia - pilot) / 2 / math.tan(half)


def point(dia: float) -> float:
    """A twist drill's point length."""
    return dia / 2 / math.tan(math.radians(DRILL_POINT_DEG / 2))


def xy(x: float, y: float) -> str:
    """An X Y pair as the post prints it."""
    return f"X{r(x):.3f} Y{r(y):.3f}"


def arc(motion: str, start: tuple[float, float], end: tuple[float, float], centre: tuple[float, float]) -> str:
    """G2/G3 to ``end`` about ``centre``, I/J relative to ``start``."""
    i, j = centre[0] - start[0], centre[1] - start[1]
    return f"{motion} {xy(*end)} I{r(i):.3f} J{r(j):.3f}"


def spot(at: tuple[float, float], top: float, z: float, clear: float) -> list[str]:
    """Spot ``at`` from the R plane over ``top`` to ``z`` and back, moving to
    and from the hole at ``clear``."""
    clear, r_plane = r(clear), r(top + SAFE_MM)
    return [
        f"G0 Z{clear:.3f}",
        f"G0 {xy(*at)}",
        f"G0 Z{r_plane:.3f}",
        f"G1 Z{r(z):.3f} F{{feed}}",
        f"G0 Z{r_plane:.3f}",
        f"G0 Z{clear:.3f}",
    ]


def pecked(at: tuple[float, float], top: float, tip: float, peck: float, clear: float) -> list[str]:
    """Drill from ``top`` to ``tip`` in pecks of ``peck``, each with a full
    retract to the R plane and a rapid back to just above the last peck.
    Moves to and from the hole run at ``clear``."""
    clear, r_plane = r(clear), r(top + SAFE_MM)
    depths = []
    depth = top
    while depth - peck > tip + 1e-6:
        depth -= peck
        depths.append(r(depth))
    depths.append(r(tip))
    lines = [f"G0 Z{clear:.3f}", f"G0 {xy(*at)}", f"G0 Z{r_plane:.3f}"]
    previous = None
    for z in depths:
        if previous is not None:
            lines += [f"G0 Z{r_plane:.3f}", f"G0 Z{r(previous + PECK_REENTRY_MM):.3f}"]
        lines.append(f"G1 Z{z:.3f} F{{feed}}")
        previous = z
    return lines + [f"G0 Z{r_plane:.3f}", f"G0 Z{clear:.3f}"]


def reamed(at: tuple[float, float], top: float, tip: float, clear: float) -> list[str]:
    """Ream from the R plane to ``tip`` and back out, both at feed."""
    clear, r_plane = r(clear), r(top + SAFE_MM)
    return [
        f"G0 Z{clear:.3f}",
        f"G0 {xy(*at)}",
        f"G0 Z{r_plane:.3f}",
        f"G1 Z{r(tip):.3f} F{{feed}}",
        f"G1 Z{r_plane:.3f} F{{feed}}",
        f"G0 Z{clear:.3f}",
    ]


def side(
    xs: list[float],
    zs: list[float],
    y: tuple[float, float],
    top: float,
    clear: float | None = None,
) -> list[str]:
    """Side passes at each Z in ``zs`` and, at each, each cutter-centre X in
    ``xs`` in order, every pass from ``y[0]`` to ``y[1]`` (one direction):
    down to the level at feed beside the load, along Y at feed, up and back
    in rapids at ``clear`` (default the stock top plus ``CLEAR_MM``)."""
    clear = r(top + CLEAR_MM if clear is None else clear)
    safe = r(top + SAFE_MM)
    y0, y1 = r(y[0]), r(y[1])
    lines = [f"G0 Z{clear:.3f}"]
    for z in zs:
        for x in xs:
            lines += [
                f"G0 X{r(x):.3f} Y{y0:.3f}",
                f"G0 Z{safe:.3f}",
                f"G1 Z{r(z):.3f} F{{feed}}",
                f"G1 Y{y1:.3f} F{{feed}}",
                f"G0 Z{clear:.3f}",
            ]
    return lines
