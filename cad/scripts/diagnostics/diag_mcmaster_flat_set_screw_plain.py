r"""Plain-shank McMaster hex socket flat-point set screws for new purchased SKUs (#2886).

The socket end follows the cup-point family helper
(``diag_mcmaster_set_screw_plain``): a 45 deg x 0.75P socket-end chamfer, a
hex socket 1.4 x the drive size deep and a 50 deg drill point under its
floor from the hex's inscribed circle.  The point end is ASME B18.3's flat
point: a 45 deg chamfer from the shank down to the flat point's maximum
diameter, ending on a flat face square to the axis.  The shank is a plain
cylinder at the thread major: no helix and no ``ThreadGroove``, so a recipe
built on this helper declares ``threaded=False``.  It is a separate file so
the cup-point recipes keep their cache keys (AGENTS.md, "File-granular
recipe helpers").  The chamfers, socket depth and drill point are family
assumptions, not verified vendor geometry.

Frame: axis +Y, origin mid-length, socket face at y = +L/2 and flat point at
y = -L/2; a production builder lifts the point onto y = 0.
"""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

if __package__:
    from . import _script_paths  # noqa: F401
else:
    import _script_paths  # noqa: F401
from _check import check  # noqa: E402
from _feature_tree import name_last_feature  # noqa: E402
from _part_checks import volume_check  # noqa: E402
from _sketch import add_line_chain  # noqa: E402
from diagnostics.diag_mcmaster_lib import (  # noqa: E402
    _rev_frustum,
    no_sketch_inference,
    offset_plane,
)

DRILL_HALF_ANGLE_DEG = 50.0


@dataclass(frozen=True, slots=True)
class FlatSetScrew:
    """Catalogue sizes (mm) of one flat-point hex socket set screw."""

    major_dia: float
    length: float
    pitch: float
    hex_af: float
    point_dia: float

    @property
    def half(self) -> float:
        return self.length / 2.0

    @property
    def socket_depth(self) -> float:
        return 1.4 * self.hex_af

    @property
    def socket_chamfer(self) -> float:
        return 0.75 * self.pitch

    @property
    def point_chamfer(self) -> float:
        """The 45 deg point chamfer's axial length, shank to flat."""
        return (self.major_dia - self.point_dia) / 2.0

    @property
    def hex_corner_r(self) -> float:
        return self.hex_af / math.sqrt(3.0)

    @property
    def drill_point_depth(self) -> float:
        return self.hex_af / 2.0 / math.tan(math.radians(DRILL_HALF_ANGLE_DEG))

    def web_under_drill_point(self) -> float:
        """Solid on the axis between the drill point's apex and the flat."""
        return self.length - self.socket_depth - self.drill_point_depth

    def revolved_volume(self) -> float:
        major_r = self.major_dia / 2.0
        return (
            _rev_frustum(self.socket_chamfer, major_r, major_r - self.socket_chamfer)
            + math.pi
            * major_r**2
            * (self.length - self.socket_chamfer - self.point_chamfer)
            + _rev_frustum(self.point_chamfer, major_r, self.point_dia / 2.0)
        )

    def socket_volume(self) -> float:
        return math.sqrt(3.0) / 2.0 * self.hex_af**2 * self.socket_depth

    def drill_point_volume(self) -> float:
        return _rev_frustum(self.drill_point_depth, self.hex_af / 2.0, 0.0)

    def volume(self) -> float:
        return self.revolved_volume() - self.socket_volume() - self.drill_point_volume()

    def check_sound(self, label: str) -> None:
        if self.hex_corner_r >= self.major_dia / 2.0 - self.socket_chamfer:
            raise ValueError(f"{label} hex corners break into the socket-end chamfer")
        if not 0.0 < self.point_dia < self.major_dia:
            raise ValueError(f"{label} flat point is not inside the shank")
        if self.socket_chamfer + self.point_chamfer >= self.length:
            raise ValueError(f"{label} chamfers leave no shank")
        if self.web_under_drill_point() <= self.point_chamfer:
            raise ValueError(f"{label} socket drill point breaks into the point chamfer")


def build_plain_flat_set_screw(adapter, size: FlatSetScrew, label: str) -> None:
    from _com import _early_bound, _read_member
    from _feature_tree import _feature_by_name
    from solidworks_mcp.adapters.base import RevolveParameters

    size.check_sound(label)
    half = size.half
    major_r = size.major_dia / 2.0
    face_r = major_r - size.socket_chamfer
    corner = size.hex_corner_r
    flat = size.hex_af / 2.0

    # --- revolve profile: plain shank at the major, socket end, flat point ---
    check("create_sketch profile", adapter.create_sketch("Front"))
    sk_mgr = adapter.currentSketchManager
    with no_sketch_inference(adapter):
        if (
            sk_mgr.CreateCenterLine(0.0, half / 1000.0, 0.0, 0.0, -half / 1000.0, 0.0)
            is None
        ):
            raise RuntimeError(f"{label} profile: CreateCenterLine failed")
        add_line_chain(
            adapter,
            [
                (0.0, half),  # socket face on the axis
                (face_r, half),
                (major_r, half - size.socket_chamfer),
                (major_r, -half + size.point_chamfer),
                (size.point_dia / 2.0, -half),
                (0.0, -half),  # flat point on the axis
            ],
        )
    check("exit_sketch profile", adapter.exit_sketch())
    name_last_feature(adapter, "BodyProfile")
    check(
        "revolve body",
        adapter.create_revolve(RevolveParameters(angle=360.0, is_cut=False)),
    )
    name_last_feature(adapter, "Body")
    v = size.revolved_volume()
    v = volume_check(adapter, "revolved body", v, 0.005 * v)

    # --- hex socket: blind cut down from the socket face ---------------------
    offset_plane(adapter, "SocketFacePlane", half)
    check("create_sketch socket", adapter.create_sketch("SocketFacePlane"))
    with no_sketch_inference(adapter):
        add_line_chain(
            adapter,
            [
                (0.0, corner),
                (-flat, corner / 2.0),
                (-flat, -corner / 2.0),
                (0.0, -corner),
                (flat, -corner / 2.0),
                (flat, corner / 2.0),
            ],
        )
    check("exit_sketch socket", adapter.exit_sketch())
    name_last_feature(adapter, "SocketProfile")
    model = _early_bound(adapter.currentModel, "IModelDoc2")
    fm = _early_bound(_read_member(model, "FeatureManager"), "IFeatureManager")
    model.ClearSelection2(True)
    _feature_by_name(adapter, "SocketProfile").Select2(False, 0)
    feat = fm.FeatureCut4(
        True, False, False,  # single, no flip, default dir
        0, 0, size.socket_depth / 1000.0, 0.0,  # blind to the floor
        False, False, False, False, 0.0, 0.0,
        False, False, False, False,
        False, False, True, False, False, False,
        0, 0.0, False, False,
    )  # fmt: skip
    if feat is None:
        raise RuntimeError(f"{label} hex socket cut failed")
    name_last_feature(adapter, "HexSocket")
    socket = size.socket_volume()
    v = volume_check(adapter, "hex socket", v - socket, 0.01 * socket)

    # --- drill point under the floor, from the hex's inscribed circle -------
    # The family's double cone: its widest circle is the floor's inscribed
    # circle, the upper cone shrinks inside the socket's air, the lower one is
    # the point, so no cut face lands on the floor plane or the hex walls.
    depth = size.drill_point_depth
    floor_y = half - size.socket_depth
    apex_y = floor_y - depth
    check("create_sketch drill point", adapter.create_sketch("Front"))
    sk2 = adapter.currentSketchManager
    with no_sketch_inference(adapter):
        if (
            sk2.CreateCenterLine(
                0.0, (floor_y + depth) / 1000.0, 0.0, 0.0, apex_y / 1000.0, 0.0
            )
            is None
        ):
            raise RuntimeError(f"{label} drill point: CreateCenterLine failed")
        add_line_chain(
            adapter,
            [
                (0.0, floor_y + depth),
                (flat, floor_y),
                (0.0, apex_y),
            ],
        )
    check("exit_sketch drill point", adapter.exit_sketch())
    name_last_feature(adapter, "DrillPointProfile")
    check(
        "drill point",
        adapter.create_revolve(RevolveParameters(angle=360.0, is_cut=True)),
    )
    name_last_feature(adapter, "SocketDrillPoint")
    point = size.drill_point_volume()
    volume_check(adapter, "socket drill point", v - point, 0.05 * point)
