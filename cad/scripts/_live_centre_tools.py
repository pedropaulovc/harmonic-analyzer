"""The lathe tools' reach toward the tailstock, for ``_live_centre``'s
``tool_clearance_in``: each tool's width from its point to its tailstock-side
edge (the shop records' sizes) and that edge's rise off the axis (its form).
"""

from __future__ import annotations

from dataclasses import dataclass

import _live_centre
import _shop_equipment

# The radial room an op kept on the live centre must leave (owner ruling
# 2026-12-05).
ROOM_IN = 0.03


@dataclass(frozen=True)
class Tool:
    width_in: float  # from the point to the tool's tailstock-side edge, along Z
    rise_deg: float  # that edge's angle off the axis (0: a square side)


# Each tool is its bit, shank or blade alone: the holder clamping it sits
# radially behind it, out of the centre's reach, and is not modelled.
_TOOLS = _shop_equipment.load()["tools"]

# tools.lathe-ar: the A R Warner AR holder's 3/8 shank, square to the axis; its
# 60° TCMT insert's trailing edge stands 30° off the axis.
AR = Tool(width_in=3 / 8, rise_deg=30)
# tools.lathe-tool-sharp-nose: the 1/4 HSS bit, one flank square to the axis
# (it faces F and R), the other ground to the record's trailing flank.
SHARP_NOSE = Tool(
    width_in=1 / 4,
    rise_deg=float(_TOOLS["lathe-tool-sharp-nose"]["trailing_flank_deg"]),
)
# tools.threading-bits-lms-6685: the 5/16 bit, its 60° point mid-width, each
# flank 60° off the axis.
THREADING_BIT = Tool(width_in=5 / 32, rise_deg=60)
# tools.cutoff-blade-p1: square sides.
BLADE = Tool(width_in=float(_TOOLS["cutoff-blade-p1"]["width_in"]), rise_deg=0)

CENTRE = _live_centre.load()


def room_in(
    tool: Tool, point_in: float, point_radius_in: float, mouth_dia_in: float
) -> float:
    """The live centre's least radial room for ``tool``, its point
    ``point_in`` past the work's end face (negative: over the work) at
    ``point_radius_in``; unbounded when the tool is wholly over the work."""
    return CENTRE.tool_clearance_in(
        point_in, point_radius_in, tool.width_in, tool.rise_deg, mouth_dia_in
    )
