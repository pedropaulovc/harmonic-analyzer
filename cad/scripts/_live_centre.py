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

    @property
    def _tan_half(self) -> float:
        return math.tan(math.radians(self.point_angle_deg / 2))

    def _seat_in(self, mouth_dia_in: float) -> float:
        """The tip's depth below the end face in a centre hole ``mouth_dia_in``
        across. A mouth as wide as the point's base would seat the nose, not
        the point, and is refused."""
        if not 0 < mouth_dia_in < self.point_dia_in:
            raise ValueError(
                f"centre hole mouth {mouth_dia_in} in is not inside the point's "
                f"base Ø{self.point_dia_in} in"
            )
        return mouth_dia_in / 2 / self._tan_half

    def _radius_from_tip(self, from_tip_in: float) -> float:
        """The envelope's radius ``from_tip_in`` from the tip toward the
        tailstock. The steps compare axial positions, not radii, so a step
        position computed elsewhere from the same fields lands on the step."""
        if from_tip_in >= self.point_projection_in:
            return self.body_dia_in / 2
        if from_tip_in >= self.point_dia_in / 2 / self._tan_half:
            return self.nose_dia_in / 2
        return max(from_tip_in, 0.0) * self._tan_half

    def radius_at(self, z_in: float, mouth_dia_in: float) -> float:
        """The centre's outer radius ``z_in`` beyond the work's end face, its
        point seated in a centre hole ``mouth_dia_in`` across at that face."""
        return self._radius_from_tip(z_in + self._seat_in(mouth_dia_in))

    def clearance_in(
        self, far_in: float, tool_radius_in: float, mouth_dia_in: float
    ) -> float:
        """Radial room between the centre and a tool whose nearest edge to the
        axis works at ``tool_radius_in`` and whose tailstock-side edge reaches
        ``far_in`` beyond the work's end face (negative: still over the work).
        Below zero, the tool fouls the centre. The envelope only grows toward
        the tailstock, so the tool's tailstock-side edge decides."""
        return tool_radius_in - self.radius_at(max(far_in, 0.0), mouth_dia_in)

    def tool_clearance_in(
        self,
        point_in: float,
        point_radius_in: float,
        width_in: float,
        rise_deg: float,
        mouth_dia_in: float,
    ) -> float:
        """Least radial room between the centre and a tool whose point works
        at ``point_radius_in``, ``point_in`` beyond the work's end face
        (negative: over the work), and whose body runs ``width_in`` further
        toward the tailstock, its edge rising from the point at ``rise_deg``
        (0 for a square blade; the trailing edge of a turning insert or bit
        otherwise). Below zero, the tool fouls the centre. Only the tool's
        span past the end face can meet the centre; a tool wholly over the
        work has unbounded room. The envelope steps out at the point's base
        and at the body's face, so the tool is checked at its two ends and at
        every step between them, all measured from the centre's tip."""
        if width_in < 0:
            raise ValueError(f"tool width {width_in} in is negative")
        seat = self._seat_in(mouth_dia_in)
        near = point_in + seat
        far = near + width_in
        steps = (
            seat,
            self.point_dia_in / 2 / self._tan_half,
            self.point_projection_in,
        )
        tan_rise = math.tan(math.radians(rise_deg))
        return min(
            (
                point_radius_in + (t - near) * tan_rise - self._radius_from_tip(t)
                for t in (near, far, *steps)
                if near <= t <= far and t >= seat
            ),
            default=math.inf,
        )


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
