"""Zigzag face passes across a stock's Y extent, laid out for the end mill's
flat end (:func:`stations`), and the lanes of a step beside a wall
(:func:`wall_lanes`).

An end mill's end is flat only inside its corner: a .020 in × 45° chamfer
(the 1/2 in Haas 03-0060 most recipes face with) stops it .508 mm in from
the periphery. A face whose last pass reaches only 0.5 mm past an edge with
that cutter leaves the chamfer's ramp standing on the edge, a lip up to
.020 high wherever the blank, the touch-off or the jaw sits a little off.
So the passes are laid out from the flat end's reach past both edges,
not the cutter's periphery.

The corner is a fact of the tool, recorded in the shop inventory
(``cad/config/shop-equipment/tools-cutting.toml``, keyed like the prechips
shop's tool records); ``_cam_programs.cam_inputs`` lists that file, so a
corner edit re-posts the programs. Host side only: recipes import this
inside ``context``, never at module level, because FreeCAD loads the recipe
too.
"""

from __future__ import annotations

import enum
import math

import _shop_equipment

TOOLS_PATH = _shop_equipment.DIRECTORY / "tools-cutting.toml"
_IN = 25.4


class Beyond(enum.Enum):
    """What lies past a face's low edge at the face's level: air, which a
    pass may reach into as far as it likes, or stock a later operation cuts
    (a fence top faced above the plate it stands on), which every pass's
    cutter bites wherever it reaches."""

    AIR = "air"
    STOCK = "stock"


def corner_mm(tool: str) -> float:
    """How far in from its periphery the end mill ``tool``'s end stops being
    flat: its corner chamfer's leg or its corner radius, from the inventory's
    tools-cutting record of that key. A record with neither is square (0)."""
    record = _shop_equipment.merge([TOOLS_PATH])["tools"][tool]
    corners = [record[k] * _IN for k in ("corner_chamfer_in", "corner_radius_in") if k in record]
    if len(corners) > 1:
        raise ValueError(f"tools.{tool} records both a corner chamfer and a corner radius")
    return corners[0] if corners else 0.0


def _fits(
    cs: list[float], y: tuple[float, float], radius: float, spacing: float, max_step: float, beyond: Beyond
) -> bool:
    """Every pass of ``cs`` (high to low) bites at most ``max_step`` of stock
    no earlier pass cut, and stands at most ``spacing`` from the one before."""
    floor = y[0] if beyond is Beyond.AIR else -math.inf
    cut_to = y[1]  # the stock is cut from here up
    for k, c in enumerate(cs):
        if k and not 0 < cs[k - 1] - c <= spacing + 1e-9:
            return False
        low = max(floor, c - radius)
        if cut_to - low > max_step + 1e-9:
            return False
        cut_to = min(cut_to, low)
    return True


def stations(
    y: tuple[float, float],
    radius: float,
    corner: float,
    max_step: float,
    overhang: float,
    beyond: Beyond = Beyond.AIR,
) -> list[float]:
    """Cutter-centre Ys of a zigzag face across ``y`` (low, high), from its
    high side, in the fewest passes that bite at most ``max_step`` of stock
    no earlier pass cut (the first included) and whose flat ends (``radius``
    less ``corner``) overlap by ``overhang`` and reach past both edges by at
    least ``overhang``. The first pass's cutter stands out past ``y[1]`` as
    far as its bite needs (its flat end then reaching ``radius`` + flat -
    ``max_step``, or ``overhang`` if more). Past ``y[0]`` the last pass
    reaches, with air ``beyond``, as far as that pass count allows, up to the
    same distance, never a pass more for it; with stock ``beyond``, just
    ``overhang``, its cutter's bite there counted. Between the end passes
    the stations are evenly spaced when that keeps every bite in the limit,
    else each pass takes the most it may and the last the rest. A face whose
    flat end spans it with ``overhang`` to spare in one pass within the bite
    takes one centred pass."""
    width = y[1] - y[0]
    flat = radius - corner
    if width <= 0 or flat <= 0 or max_step <= 0:
        raise ValueError(f"no face layout for Y{list(y)}, radius {radius}, corner {corner}, step {max_step}")
    spacing = 2 * flat - overhang
    if spacing <= 0:
        raise ValueError(f"no face layout for Y{list(y)}: flat end {2 * flat:.3f} under the overhang")
    centre = (y[0] + y[1]) / 2
    if flat - width / 2 >= overhang and _fits([centre], y, radius, spacing, max_step, beyond):
        return [round(centre, 3) + 0.0]
    reach = max(overhang, radius + flat - max_step)
    first = y[1] + reach - flat
    shallowest = y[0] + flat - overhang
    deepest = y[0] - reach + flat if beyond is Beyond.AIR else shallowest
    if first <= shallowest:
        raise ValueError(f"no face layout for Y{list(y)}: one pass is too wide, two cross")
    advance = min(max_step, spacing)

    def layout(n: int, last: float) -> list[float] | None:
        even = [first - (first - last) * k / (n - 1) for k in range(n)]
        greedy = [first]
        for _ in range(n - 2):
            greedy.append(max(greedy[-1] - advance, last))
        greedy.append(last)
        return next((cs for cs in (even, greedy) if _fits(cs, y, radius, spacing, max_step, beyond)), None)

    for n in range(2, math.ceil((first - shallowest) / advance) + 3):
        if layout(n, shallowest) is None:
            continue
        cs = layout(n, deepest)
        if cs is None:
            low, high = deepest, shallowest  # the deepest last station that fits
            for _ in range(50):
                mid = (low + high) / 2
                low, high = (low, mid) if layout(n, mid) else (mid, high)
            cs = layout(n, high)
        return [round(c, 3) + 0.0 for c in cs]
    raise ValueError(f"no face layout for Y{list(y)}, radius {radius}, corner {corner}, step {max_step}")


def wall_lanes(raw: float, wall: float, radius: float, leave: float, max_step: float) -> list[float]:
    """Cutter-centre Xs of a step's zigzag passes along Y, from the stock's
    raw end ``raw`` to the lane that leaves ``leave`` on the ``wall``, evenly
    spaced, no bite over ``max_step``. Passes parallel to the wall turn off both ends of
    it, in air; passes run up to the wall step over along it, the cutter
    turning in the corner. Their number is even, so a level ends on the side
    it began and the first and last passes run opposite ways."""
    span = abs(wall - raw) - leave
    if span <= 0:
        raise ValueError(f"no step to rough from X{raw} to {leave} off the wall at X{wall}")
    toward = math.copysign(1.0, wall - raw)
    start = raw - toward * radius
    count = math.ceil(span / max_step - 1e-9)
    count += count % 2
    return [round(start + toward * span * k / count, 3) + 0.0 for k in range(1, count + 1)]
