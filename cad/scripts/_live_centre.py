"""The lathe tailstock live centre's reach, from its shop record.

A traveler that turns between the chuck and the live centre checks each
tail-end cut against this envelope. The sizes live only in the record
(cad/config/shop-equipment/fixtures.toml, ``fixtures.live-centre-mt3``), never
in a plan, so another centre changes one record and every check follows.

The envelope, measured along the axis from the work's tail-end face toward
the tailstock: the 60 degree point, seated in the centre hole, grows from the
hole's mouth to its base diameter; from there the nose is taken at its largest
diameter (the maker does not publish the taper between), up to the bearing
body's front face, ``point_projection_in`` from the tip; the body runs at its
diameter beyond.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import _shop_equipment

KEY = "live-centre-mt3"


@dataclass(frozen=True)
class LiveCentre:
    point_angle_deg: float
    point_dia_in: float
    point_projection_in: float
    nose_dia_in: float
    body_dia_in: float

    def radius_at(self, z_in: float, mouth_dia_in: float) -> float:
        """The centre's outer radius ``z_in`` beyond the work's end face, its
        point seated in a centre hole ``mouth_dia_in`` across at that face."""
        tan_half = math.tan(math.radians(self.point_angle_deg / 2))
        from_tip = z_in + mouth_dia_in / 2 / tan_half
        if from_tip >= self.point_projection_in:
            return self.body_dia_in / 2
        cone = max(from_tip, 0.0) * tan_half
        return cone if cone < self.point_dia_in / 2 else self.nose_dia_in / 2

    def clearance_in(
        self, far_in: float, tool_radius_in: float, mouth_dia_in: float
    ) -> float:
        """Radial room between the centre and a tool whose nearest edge to the
        axis works at ``tool_radius_in`` and whose tailstock-side edge reaches
        ``far_in`` beyond the work's end face (negative: still over the work).
        Below zero, the tool fouls the centre. The envelope only grows toward
        the tailstock, so the tool's tailstock-side edge decides."""
        return tool_radius_in - self.radius_at(max(far_in, 0.0), mouth_dia_in)


def load(equipment: dict | None = None) -> LiveCentre:
    """The live centre of record, from the shop inventory."""
    source = _shop_equipment.load() if equipment is None else equipment
    record = source["fixtures"][KEY]
    return LiveCentre(
        point_angle_deg=float(record["point_angle_deg"]),
        point_dia_in=float(record["point_dia_in"]),
        point_projection_in=float(record["point_projection_in"]),
        nose_dia_in=float(record["nose_dia_in"]),
        body_dia_in=float(record["body_dia_in"]),
    )
