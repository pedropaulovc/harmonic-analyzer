r"""Plain-shank McMaster hex socket cup-point set screws for new purchased SKUs (#2886).

The body follows the 91375A family laws ``diag_build_91375A942`` restates
from the 91375A106 vendor recipe, less its socket countersink: a
socket-end 45 deg x 0.75P chamfer; a cup-end chamfer one pitch long down to
the ASME B18.3 cup-point maximum; a flat cup rim annulus P/16 wide; a
59 deg cup cone from that rim to its apex; a hex socket 1.4 x the drive
size deep with a 50 deg drill point under its floor from the hex's
inscribed circle.  The shank is a plain cylinder at the
thread major: no helix and no ``ThreadGroove``, so a recipe built on this
helper declares ``threaded=False``.  It is a separate file so the threaded
family's recipes keep their cache keys (AGENTS.md, "File-granular recipe
helpers").

Frame: axis +Y, origin mid-length, socket face at y = +L/2 and cup end at
y = -L/2; a production builder lifts the cup end onto y = 0.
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

CUP_HALF_ANGLE_DEG = 59.0
DRILL_HALF_ANGLE_DEG = 50.0


@dataclass(frozen=True, slots=True)
class CupSetScrew:
    """Catalogue sizes (mm) of one cup-point hex socket set screw."""

    major_dia: float
    length: float
    pitch: float
    hex_af: float
    cup_dia: float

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
        return self.pitch

    @property
    def cup_rim_dia(self) -> float:
        return self.cup_dia - 2.0 * self.pitch / 16.0

    @property
    def cup_depth(self) -> float:
        return self.cup_rim_dia / 2.0 / math.tan(math.radians(CUP_HALF_ANGLE_DEG))

    @property
    def hex_corner_r(self) -> float:
        return self.hex_af / math.sqrt(3.0)

    @property
    def drill_point_depth(self) -> float:
        return self.hex_af / 2.0 / math.tan(math.radians(DRILL_HALF_ANGLE_DEG))

    def web_between_apexes(self) -> float:
        """Solid on the axis between the drill point's apex and the cup's."""
        return self.length - self.socket_depth - self.drill_point_depth - self.cup_depth

    def revolved_volume(self) -> float:
        major_r = self.major_dia / 2.0
        return (
            _rev_frustum(self.socket_chamfer, major_r, major_r - self.socket_chamfer)
            + math.pi
            * major_r**2
            * (self.length - self.socket_chamfer - self.point_chamfer)
            + _rev_frustum(self.point_chamfer, major_r, self.cup_dia / 2.0)
            - _rev_frustum(self.cup_depth, self.cup_rim_dia / 2.0, 0.0)
        )

    def socket_volume(self) -> float:
        return math.sqrt(3.0) / 2.0 * self.hex_af**2 * self.socket_depth

    def drill_point_volume(self) -> float:
        return _rev_frustum(self.drill_point_depth, self.hex_af / 2.0, 0.0)

    def check_sound(self, label: str) -> None:
        if self.hex_corner_r >= self.major_dia / 2.0 - self.socket_chamfer:
            raise ValueError(f"{label} hex corners break into the socket-end chamfer")
        if self.cup_rim_dia <= 0.0:
            raise ValueError(f"{label} cup rim leaves no cup")
        if self.web_between_apexes() <= 0.0:
            raise ValueError(f"{label} socket drill point breaks into the cup")


def build_plain_cup_set_screw(adapter, size: CupSetScrew, label: str) -> None:
    from _com import _early_bound, _read_member
    from _feature_tree import _feature_by_name
    from solidworks_mcp.adapters.base import RevolveParameters

    size.check_sound(label)
    half = size.half
    major_r = size.major_dia / 2.0
    face_r = major_r - size.socket_chamfer
    cup_r = size.cup_rim_dia / 2.0
    corner = size.hex_corner_r
    flat = size.hex_af / 2.0

    # --- revolve profile: plain shank at the major, the family's ends -------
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
                (size.cup_dia / 2.0, -half),
                (cup_r, -half),
                (0.0, -half + size.cup_depth),  # cup apex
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
