r"""McMaster 1330K524: music-wire double-loop extension spring, 12.7 mm OD.

Native recipe decoded from ``cad/out/reports/mcmaster-1330K524-dump.json``.
``truth`` is accepted for the fleet builder signature and unused; the script
re-authors the feature tree directly without importing vendor CAD.

Vendor solid-producing features (Sketch1/2/4/5/6/12/27 are configurator layout
scaffolding; decoded constants live in :mod:`counter_spring_stock_geom`)::

    Plane5   z = -1.640205      (|| Front)        loop helix base
    Plane1   x = -116.7003      (|| Right)        coil helix base
    Plane3   x = +116.7003      (|| Right)        +X half-turn base
    Helix/Spiral1  coil segment  R 5.5499, 32 rev, rise 58.150125,
                                 ccw, start 180 deg
    Helix/Spiral3  -X loop       R 5.5499 @ x -122.2502, 1.75 rev,
                                 rise 3.28041, cw, start 0 deg
    3DSketch1/Spline5            loop -> coil transition, arc 9.665831
    CompCurve1 = Helix3 + Spline5
    Helix/Spiral2  +X half-turn  0.5 rev, rise 0.8001, cw, reversed
    3DSketch2/Spline6            arc 9.574238
    Helix/Spiral4  +X loop       1.75 rev, rise 3.28041, cw, start 90 deg
    CompCurve2 = Helix2 + Spline6 + Helix4
    Sweep1  profile r 0.8001 @ (-116.7003, 0, 5.5499) along CompCurve1
    Sweep2  same profile along Helix1            (the coil seed body)
    LPattern1  4 instances @ 58.150125 along +X  (128 turns total)
    Sweep3  profile r 0.8001 @ (116.7003, 0, 1.640205) along CompCurve2
    Combine1  ADD, 5 bodies (everything except Sweep3)

Sweeps use ``InsertProtrusionSwept4`` (profile mark 1, path mark 4) with the
vendor options: ``swTwistControlFollowPath``, ``swMinimumTwist`` (10),
merge-smooth-faces on, merge off (each sweep stays a separate body), and the
per-sweep ``AlignWithEndFaces`` / ``EndTangencyType`` flags that determine end
capping. That produces the vendor's 13 faces (4 coil laterals + 2 + 2 caps on
Combine1, 3 laterals + 2 caps on Sweep3) with the two bodies touching on the
coincident wire-section disc centered at (115.9002, 0, 5.5499) in y = 0.

Authored in the vendor frame (spring axis +X, eye axes +Z, origin at
mid-length), so no ``_mcm_com_map`` is needed. Plane and sketch transforms are
read back and asserted (``IRefPlane::Transform`` and
``ISketch::ModelToSketchTransform``) because helix start angles depend on
those frames and ``create_sketch`` falls back to standard planes if a named
plane fails to select.

COM interface notes: ``IFeatureManager::InsertRefPlane`` returns ``IRefPlane``
(read its transform directly and claim the feature from the tree), and
``FeatureByName`` belongs to ``IPartDoc`` rather than ``IModelDoc2`` (so named
lookups walk the feature tree). Calling ``IFeature::GetSpecificFeature2`` on
an ``IRefPlane`` fails downstream.

Transition splines: native ``ICurve::GetBCurveParams5`` read-back shows each
3D spline is a single cubic Bezier (order 4, non-periodic, 4 control points,
knots ``[0,0,0,0,1,1,1,1]``), re-authored via
``ISketchManager::CreateSplineParamData`` + ``CreateSplinesByEqnParams2``.
Both interior control points are axis-aligned (loop end along X, coil end
along +Y), matching the vendor's ~3 deg junction kink. Asymmetric handle
lengths (2.5536/3.3844 mm at ``-X``, 3.3804/2.1235 mm at ``+X``) reproduce the
measured arc lengths (9.665831 / 9.574238 mm) to 1.5e-7 mm; each created
spline's ``ISketchSegment::GetLength`` is checked to 1e-3 mm.

``length_mm`` (catalogue inside-loop length in mm; ``None`` = vendor free
geometry) stretches only the coil (span, pitch, pattern spacing) while wire
diameter, turn count, and rigid end loops stay fixed, translating each end by
``(L - 254)/2``. Valid extension range is 254..421.6146 mm (enforced by
:func:`sm_vn_counter_spring_stock_geom.validate_length_mm`).

Run standalone (SolidWorks open)::

    uv run python cad\scripts\diagnostics\diag_build_1330K524.py

Part of the McMaster replica fleet (see ``diag_build_mcmaster.py``).
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import _telemetry  # noqa: E402
import sm_vn_counter_spring_stock_geom as geom  # noqa: E402
if __package__:
    from . import _script_paths  # noqa: F401
else:
    import _script_paths  # noqa: F401
from _check import check  # noqa: E402
from _com import _early_bound  # noqa: E402
from _feature_tree import _feature_by_name, _last_feature, name_last_feature  # noqa: E402
from _part_checks import volume_check  # noqa: E402
from diagnostics.diag_mcmaster_lib import (  # noqa: E402
    SW_BODY_ADD,
    bodies,
    no_sketch_inference,
    replica_main,
)

PART_NO = "1330K524"

#: Remaining vendor-part reads to confirm once ``references/mcmaster/1330K524.SLDPRT``
#: is staged (transition B-curves have already been read natively):
#:
#: 1. ``LPattern1`` -> ``ILinearPatternFeatureData::DirectionReference`` (vendor
#:    Sketch1 X construction line; this build uses a Front/Top axis and checks
#:    marching sense from the body box).
#: 2. ``Plane1``/``Plane3``/``Plane5`` -> ``IRefPlaneFeatureData::Reference``
#:    and ``ReverseDirection`` (this build asserts plane normal/origin and
#:    retries flipped if needed).
#: 3. ``Sweep1``/``Sweep2``/``Sweep3`` -> ``ISweepFeatureData`` start/end
#:    tangency read-back (plain disc in profile plane at coil end, normal-to-path
#:    at loop tip).
LIVE_READS_NEEDED = (
    "LPattern1 direction reference entity",
    "Plane1/Plane3/Plane5 reference + ReverseDirection",
    "Sweep1/2/3 start+end tangency read-back on the replica",
)

# swHelixDefinedBy_e.swHelixDefinedByHeightAndRevolution (defined_by = 1) keeps
# segment rise exact without rounding pitch through 6 decimals.
SW_HELIX_HEIGHT_AND_REVOLUTION = 1

# Vendor helix start angles, in each base plane's frame (asserted below).
COIL_START_ANGLE_DEG = 180.0  # -> (coil_start_x, 0, +R)
LOOP_NEG_START_ANGLE_DEG = 0.0  # -> (coil_start_x, 0, -1.640205) = wire tip
LOOP_POS_START_ANGLE_DEG = 90.0  # -> (+122.2502, +R, -1.640205)
HALF_TURN_START_ANGLE_DEG = 0.0  # -> (+116.7003, 0, -R)
HALF_TURN_TURNS = 0.5

# Vendor 3D transition splines read from ISketchSpline -> ICurve::GetBCurveParams5:
# single cubic Beziers (dim 3, order 4, non-periodic, 4 control points, knots
# [0,0,0,0,1,1,1,1]), re-authored via CreateSplinesByEqnParams2.
#
# Both interior control points are axis-aligned (loop handle along X, coil
# handle along +Y), leaving ~3 deg kinks against the helices (3.08 deg at loop,
# 2.98 deg at coil). Keep those kinks verbatim so Sweep3 caps match the vendor
# (2.1341 / 1.9683 mm2 vs 2.0111 mm2 for a plain disc). Handle lengths equal
# read-back derivative magnitudes / 3 (3 * |P1 - P0| for a cubic) and match
# the vendor arc lengths to 1.5e-7 mm.
TRANSITION_ORDER = 4
TRANSITION_KNOTS = (0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0)
TRANSITION_NEG_HANDLE_LOOP_MM = 2.553571092655277
TRANSITION_NEG_HANDLE_COIL_MM = 3.384357528593550
TRANSITION_POS_HANDLE_LOOP_MM = 3.380410828816682
TRANSITION_POS_HANDLE_COIL_MM = 2.123539631142306

# ISketchSegment::GetLength off the vendor splines for free-length cross-check.
TRANSITION_ARC_NEG_MM = 9.665831
TRANSITION_ARC_POS_MM = 9.574238
TRANSITION_ARC_TOL_MM = 0.001

# Expected plane normals (3rd column of IRefPlane::Transform.ArrayData[0:9]).
_NORMAL_RIGHT = (1.0, 0.0, 0.0)
_NORMAL_FRONT = (0.0, 0.0, 1.0)

# Sketch frames (columns of ISketch::ModelToSketchTransform.ArrayData[0:9]:
# images of model X/Y/Z in sketch space for Sketch28 Top, Sketch3 || Right,
# and Sketch24 || Front).
_SKETCH_TOP = ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, -1.0, 0.0))
_SKETCH_RIGHT = ((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (-1.0, 0.0, 0.0))
_SKETCH_FRONT = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))

_FRAME_TOL = 1e-6
_BOX_SLACK_MM = 1.5  # SolidWorks body boxes run up to one wire radius proud

# Native per-body mass properties of the vendor part at free length, used to
# size the stage guards below and for one end-to-end sanity assert (the real
# gate is the fleet's SolidWorks-against-SolidWorks comparison).
VENDOR_COMBINE1_VOLUME_MM3 = 9117.468163768517
VENDOR_SWEEP3_VOLUME_MM3 = 174.52879455712852
VENDOR_FREE_VOLUME_MM3 = VENDOR_COMBINE1_VOLUME_MM3 + VENDOR_SWEEP3_VOLUME_MM3
VOLUME_STAGE_TOL = 0.025
VENDOR_FREE_VOLUME_TOL = 0.01


# --------------------------------------------------------------- geometry
def _bezier_speed(ctrl: tuple[tuple[float, float, float], ...], t: float) -> float:
    """Speed |dP/dt| of a cubic Bezier, for the arc-length cross-check."""
    p0, p1, p2, p3 = ctrl
    u = 1.0 - t
    a, b, c = 3.0 * u * u, 6.0 * u * t, 3.0 * t * t
    d = [
        a * (p1[i] - p0[i]) + b * (p2[i] - p1[i]) + c * (p3[i] - p2[i])
        for i in range(3)
    ]
    return math.sqrt(d[0] * d[0] + d[1] * d[1] + d[2] * d[2])


def _bezier_length(
    ctrl: tuple[tuple[float, float, float], ...], panels: int = 2000
) -> float:
    """Composite-Simpson arc length (exact to ~1e-12 mm for a cubic)."""
    h = 1.0 / (2 * panels)
    total = _bezier_speed(ctrl, 0.0) + _bezier_speed(ctrl, 1.0)
    for i in range(1, 2 * panels):
        total += (4.0 if i % 2 else 2.0) * _bezier_speed(ctrl, i * h)
    return total * h / 3.0


def _transition_ctrl(
    length_mm: float, positive_x: bool
) -> tuple[tuple[float, float, float], ...]:
    """The vendor's four B-curve control points for one transition, in mm.

    The curve is rigid: its endpoints are the loop helix's inboard end and the
    coil-side helix's outboard end, and both interior points are axis-aligned
    offsets from those, so a length change only translates the whole end
    assembly along X.  Ordered loop end -> coil end, matching the vendor's own
    ``3DSketch1``/``3DSketch2`` point order.
    """
    r = geom.COIL_MEAN_RADIUS_MM
    eye_x = geom.end_centers_mm(length_mm)[1 if positive_x else 0][0]
    coil_x = geom.coil_start_x_mm(length_mm)
    z_loop = geom.LOOP_HALF_RISE_MM
    if positive_x:
        # A' -> loop4 tangent side, B' -> the reversed half-turn.
        loop_end = (eye_x, r, -z_loop)  # +122.2502, +5.5499, -1.640205
        coil_end = (-coil_x, 0.0, -r)  # +116.7003, 0, -5.5499
        handle_loop = -TRANSITION_POS_HANDLE_LOOP_MM
        handle_coil = TRANSITION_POS_HANDLE_COIL_MM
    else:
        loop_end = (eye_x, r, z_loop)  # -122.2502, +5.5499, +1.640205
        coil_end = (coil_x, 0.0, r)  # -116.7003, 0, +5.5499
        handle_loop = TRANSITION_NEG_HANDLE_LOOP_MM
        handle_coil = TRANSITION_NEG_HANDLE_COIL_MM
    return (
        loop_end,
        (loop_end[0] + handle_loop, loop_end[1], loop_end[2]),
        (coil_end[0], coil_end[1] + handle_coil, coil_end[2]),
        coil_end,
    )


def _helix_arc_mm(radius: float, turns: float, rise_mm: float) -> float:
    circ = 2.0 * math.pi * radius * turns
    return math.sqrt(circ * circ + rise_mm * rise_mm)


def _tube_volume_mm3(path_mm: float) -> float:
    """Ideal swept-wire volume for ``path_mm`` of centreline."""
    return math.pi * geom.WIRE_RADIUS_MM**2 * path_mm


def _check_volume(adapter, label: str, path_mm: float) -> float:
    """Check cumulative part volume against ideal swept-wire volume (2.5% tol).

    SolidWorks integrates tightly curved swept tubes slightly light (vendor
    Combine1: 9117.4682 vs 9131.1559 mm3 ideal, -0.15%; Sweep3: 174.5288 vs
    177.2614, -1.57%, with half that shortfall in surface area). This catches
    gross build errors; precise validation lives in ``diag_mcmaster_lib``.
    """
    expected = _tube_volume_mm3(path_mm)
    return volume_check(adapter, label, expected, VOLUME_STAGE_TOL * expected)


# ------------------------------------------------------------ COM helpers
def _frame_dev(got: tuple, want: tuple) -> float:
    return max(abs(g - w) for gc, wc in zip(got, want) for g, w in zip(gc, wc))


def _plane_frame(ref_plane) -> tuple[tuple, tuple[float, float, float]]:
    """Return ``(columns, origin_mm)`` from ``IRefPlane::Transform``.

    ``IFeatureManager::InsertRefPlane`` returns an ``IRefPlane`` rather than
    an ``IFeature``, so the transform is read here and the feature is fetched
    separately from the tree.
    """
    plane = _early_bound(ref_plane, "IRefPlane")
    xform = _early_bound(plane.Transform, "IMathTransform")
    arr = [float(v) for v in (xform.ArrayData or ())]
    if len(arr) != 16:
        raise RuntimeError(f"IRefPlane::Transform gave {len(arr)} doubles, expected 16")
    if abs(arr[12] - 1.0) > 1e-12:
        raise RuntimeError(f"plane transform is scaled by {arr[12]}, expected 1.0")
    cols = (tuple(arr[0:3]), tuple(arr[3:6]), tuple(arr[6:9]))
    origin = (arr[9] * 1000.0, arr[10] * 1000.0, arr[11] * 1000.0)
    return cols, origin


def _delete_feature(adapter, feat) -> None:
    model = _early_bound(adapter.currentModel, "IModelDoc2")
    extension = _early_bound(model.Extension, "IModelDocExtension")
    model.ClearSelection2(True)
    if not _early_bound(feat, "IFeature").Select2(False, 0):
        raise RuntimeError("cannot select feature for delete")
    if not adapter._attempt(lambda: extension.DeleteSelection2(0), default=False):
        adapter._attempt(lambda: model.EditDelete(), default=None)
    model.ClearSelection2(True)


def _delete_named_feature(adapter, name: str) -> None:
    # Tree walk rather than ``FeatureByName``: that member is declared on
    # IPartDoc/IAssemblyDoc/IDrawingDoc, not IModelDoc2, and the walk
    # early-binds IFeature per node so no document rebind is needed.
    _delete_feature(adapter, _feature_by_name(adapter, name))


def _parallel_plane(
    adapter,
    name: str,
    base: str,
    offset_mm: float,
    expect_normal: tuple[float, float, float],
    expect_origin_mm: tuple[float, float, float],
) -> str:
    """Create a reference plane parallel to ``base`` and verify its transform.

    Retries with flipped ``OptionFlip`` if the offset lands on the wrong side
    of ``base``. Asserts only the plane normal here; in-plane sketch axes are
    checked in :func:`_sketch_on`.
    """
    from solidworks_mcp.adapters.pywin32_adapter import null_callout

    model = _early_bound(adapter.currentModel, "IModelDoc2")
    extension = _early_bound(model.Extension, "IModelDocExtension")
    manager = _early_bound(model.FeatureManager, "IFeatureManager")
    attempts = []
    for flip in (offset_mm < 0.0, offset_mm >= 0.0):
        model.ClearSelection2(True)
        if not extension.SelectByID2(
            base, "PLANE", 0, 0, 0, False, 0, null_callout(), 0
        ):
            raise RuntimeError(f"{name}: cannot select base plane {base!r}")
        ref_plane = manager.InsertRefPlane(
            8 | (256 if flip else 0), abs(offset_mm) / 1000.0, 0, 0, 0, 0
        )
        model.ClearSelection2(True)
        if ref_plane is None:
            raise RuntimeError(f"{name}: InsertRefPlane off {base!r} returned None")
        cols, origin = _plane_frame(ref_plane)
        if max(abs(a - b) for a, b in zip(cols[2], expect_normal)) > _FRAME_TOL:
            raise RuntimeError(
                f"{name}: plane off {base!r} resolved with normal {cols[2]}, "
                f"expected {expect_normal}"
            )
        if max(abs(a - b) for a, b in zip(origin, expect_origin_mm)) <= 1e-6:
            return name_last_feature(adapter, name)
        attempts.append((flip, origin))
        _delete_feature(adapter, _last_feature(adapter))
    raise RuntimeError(
        f"{name}: no InsertRefPlane flip put the plane at {expect_origin_mm} mm "
        f"(tried {attempts})"
    )


def _sketch_on(
    adapter,
    plane: str,
    label: str,
    expect_frame: tuple,
    expect_origin_mm: tuple[float, float, float],
) -> None:
    """Open a sketch and assert the plane orientation and origin.

    ``create_sketch`` falls back to Top/Front/Right if a named plane fails to
    select. ``ModelToSketchTransform`` maps model points into sketch space, so
    its translation is ``-frame * plane_origin`` (e.g. ``(0, 0, -x0)`` in
    sketch ``(u, v, normal)`` coordinates for a plane parallel to Right at
    ``x0``).
    """
    check(f"create_sketch {label}", adapter.create_sketch(plane))
    model = _early_bound(adapter.currentModel, "IModelDoc2")
    sketch = adapter.currentSketch or model.GetActiveSketch2()
    if sketch is None:
        raise RuntimeError(f"{label}: no active sketch after create_sketch")
    xform = _early_bound(
        _early_bound(sketch, "ISketch").ModelToSketchTransform, "IMathTransform"
    )
    arr = [float(v) for v in (xform.ArrayData or ())]
    if len(arr) != 16:
        raise RuntimeError(
            f"{label}: ModelToSketchTransform gave {len(arr)} doubles, expected 16"
        )
    cols = (tuple(arr[0:3]), tuple(arr[3:6]), tuple(arr[6:9]))
    translation = (arr[9] * 1000.0, arr[10] * 1000.0, arr[11] * 1000.0)
    want_t = tuple(
        -sum(expect_origin_mm[i] * expect_frame[i][k] for i in range(3))
        for k in range(3)
    )
    if _frame_dev(cols, expect_frame) > _FRAME_TOL:
        raise RuntimeError(
            f"{label}: sketch opened on a plane oriented {cols}, "
            f"expected {expect_frame}"
        )
    if max(abs(a - b) for a, b in zip(translation, want_t)) > 1e-6:
        raise RuntimeError(
            f"{label}: sketch opened at offset {translation} mm, expected {want_t}"
        )


def _circle(adapter, u_mm: float, v_mm: float, radius_mm: float, label: str) -> None:
    model = _early_bound(adapter.currentModel, "IModelDoc2")
    manager = _early_bound(model.SketchManager, "ISketchManager")
    with no_sketch_inference(adapter):
        circle = manager.CreateCircleByRadius(
            u_mm / 1000.0, v_mm / 1000.0, 0.0, radius_mm / 1000.0
        )
        if circle is None:
            raise RuntimeError(f"{label}: CreateCircleByRadius failed")


def _helix(
    adapter,
    *,
    rise_mm: float,
    turns: float,
    clockwise: bool,
    reverse: bool,
    start_angle_deg: float,
    feature_name: str,
) -> str:
    """Run ``InsertHelix`` on the active sketch (consumes it) in height+revolution mode."""
    # Void method on IModelDoc2; claim the created feature from the tree.
    _early_bound(adapter.currentModel, "IModelDoc2").InsertHelix(
        reverse,
        clockwise,
        False,
        False,  # Tapered / Outward
        SW_HELIX_HEIGHT_AND_REVOLUTION,
        rise_mm / 1000.0,
        (rise_mm / turns) / 1000.0,
        turns,
        0.0,  # TaperAngle
        math.radians(start_angle_deg),
    )
    return name_last_feature(adapter, feature_name)


def _sketch_arc_mm(adapter, feature_name: str) -> float:
    """Arc length of the one segment of a named sketch, read from the model.

    ``IFeature::GetSpecificFeature2`` on a sketch feature hands back the
    ``ISketch``; ``ISketch::GetSketchSegments`` then gives the segments and
    ``ISketchSegment::GetLength`` their length in metres.  Read through the
    tree, not through the creation return, so it reflects what the rebuilt
    model actually holds.
    """
    feat = _early_bound(_feature_by_name(adapter, feature_name), "IFeature")
    sketch = feat.GetSpecificFeature2()
    if sketch is None:
        raise RuntimeError(f"{feature_name}: no ISketch behind the sketch feature")
    segments = list(_early_bound(sketch, "ISketch").GetSketchSegments() or ())
    if len(segments) != 1:
        raise RuntimeError(
            f"{feature_name}: the rebuilt sketch holds {len(segments)} "
            f"segments, expected 1"
        )
    return float(_early_bound(segments[0], "ISketchSegment").GetLength()) * 1000.0


def _transition_sketch(
    adapter,
    ctrl_mm: tuple[tuple[float, float, float], ...],
    feature_name: str,
) -> str:
    """Create a 3D sketch holding one transition cubic Bezier.

    Uses ``CreateSplineParamData`` + ``CreateSplinesByEqnParams2`` to author
    control points and knots directly (``CreateSpline2``/``CreateSpline3``
    only interpolate; ``CreateSplineByEqnParams`` is 2D-only). Closes the 3D
    sketch with a second ``Insert3DSketch`` call (as on 9432K31), force-rebuilds
    since equation splines write directly to the DB, and checks the rebuilt
    arc length against the analytic curve length.
    """
    from solidworks_mcp.adapters.com_variant import double_array

    expect_mm = _bezier_length(ctrl_mm)
    model = _early_bound(adapter.currentModel, "IModelDoc2")
    manager = _early_bound(model.SketchManager, "ISketchManager")
    manager.Insert3DSketch(True)
    data = _early_bound(manager.CreateSplineParamData(), "ISplineParamData")
    data.Dimension = 3
    data.Order = TRANSITION_ORDER
    data.Periodic = 0
    data.ControlPointsCount = len(ctrl_mm)
    flat = [c / 1000.0 for point in ctrl_mm for c in point]
    if not data.SetControlPoints(double_array(flat)):
        raise RuntimeError(f"{feature_name}: SetControlPoints rejected {ctrl_mm}")
    if not data.SetKnotPoints(double_array(list(TRANSITION_KNOTS))):
        raise RuntimeError(f"{feature_name}: SetKnotPoints rejected {TRANSITION_KNOTS}")
    created = manager.CreateSplinesByEqnParams2(data)
    segments = list(created) if isinstance(created, (list, tuple)) else [created]
    if not created or segments[0] is None:
        raise RuntimeError(
            f"{feature_name}: CreateSplinesByEqnParams2 created no segment "
            f"from the vendor cubic"
        )
    if len(segments) != 1:
        raise RuntimeError(
            f"{feature_name}: CreateSplinesByEqnParams2 made {len(segments)} "
            f"segments, expected 1 cubic Bezier"
        )
    model.ClearSelection2(True)
    manager.Insert3DSketch(True)
    model.ForceRebuild3(True)
    adapter.currentSketch = None
    adapter.currentSketchManager = None
    name_last_feature(adapter, feature_name)
    got = _sketch_arc_mm(adapter, feature_name)
    if abs(got - expect_mm) > TRANSITION_ARC_TOL_MM:
        raise RuntimeError(
            f"{feature_name}: spline arc {got:.6f} mm, control points give "
            f"{expect_mm:.6f} mm (tol {TRANSITION_ARC_TOL_MM})"
        )
    _telemetry.info(f"{feature_name}: spline arc {got:.6f} mm matches the vendor")
    return feature_name


def _composite_curve(adapter, members: tuple[str, ...], feature_name: str) -> str:
    """Vendor CompCurve: every member selected under mark 1, then
    ``IModelDoc2::InsertCompositeCurve``.  One member = one swept face, which
    is what pins the vendor's 2-face / 3-face lateral split."""
    from solidworks_mcp.adapters.solidworks.features import _select_named_feature

    model = _early_bound(adapter.currentModel, "IModelDoc2")
    model.ClearSelection2(True)
    for index, member in enumerate(members):
        if not _select_named_feature(adapter, member, 1, index > 0):
            raise RuntimeError(f"{feature_name}: cannot select member {member!r}")
    if not model.InsertCompositeCurve():
        raise RuntimeError(f"{feature_name}: InsertCompositeCurve failed")
    model.ClearSelection2(True)
    return name_last_feature(adapter, feature_name)


def _boss_sweep(
    adapter,
    profile: str,
    path: str,
    feature_name: str,
    *,
    align_end_faces: bool,
    end_tangency: int,
) -> str:
    """The vendor's Sweep option set, verbatim, via ``InsertProtrusionSwept4``."""
    from solidworks_mcp.adapters.solidworks.features import _select_named_feature

    model = _early_bound(adapter.currentModel, "IModelDoc2")
    manager = _early_bound(model.FeatureManager, "IFeatureManager")
    model.ClearSelection2(True)
    if not _select_named_feature(adapter, profile, 1, False):
        raise RuntimeError(
            f"{feature_name}: cannot select profile {profile!r} (mark 1)"
        )
    if not _select_named_feature(adapter, path, 4, True):
        raise RuntimeError(f"{feature_name}: cannot select path {path!r} (mark 4)")
    with _telemetry.span("feature.boss_sweep", label=feature_name):
        swept = manager.InsertProtrusionSwept4(
            False,  # Propagate (vendor TangentPropagation)
            align_end_faces,  # Alignment (vendor AlignWithEndFaces)
            0,  # TwistCtrlOption: swTwistControlFollowPath
            False,  # KeepTangency (vendor MaintainTangency)
            False,  # BAdvancedSmoothing
            0,  # StartMatchingType (vendor StartTangencyType)
            end_tangency,  # EndMatchingType (vendor EndTangencyType)
            False,  # IsThinBody
            0.0,
            0.0,
            0,  # thin wall type
            10,  # PathAlign: swMinimumTwist (vendor PathAlignmentType)
            False,  # Merge (each vendor sweep stays a separate body)
            False,  # UseFeatScope
            True,  # UseAutoSelect
            0.0,  # TwistAngle
            True,  # BMergeSmoothFaces (vendor MergeSmoothFaces)
            False,  # CircularProfile (vendor: sketched profile)
            0.0,
            -1,  # Direction (vendor read-back)
        )
    model.ClearSelection2(True)
    if swept is None:
        raise RuntimeError(f"{feature_name}: InsertProtrusionSwept4 returned None")
    return name_last_feature(adapter, feature_name)


def _spring_axis(adapter, name: str) -> str:
    """Reference axis on Front x Top = the global X axis (the pattern
    direction; the vendor used an X construction line in their layout
    sketch)."""
    from solidworks_mcp.adapters.pywin32_adapter import null_callout

    model = _early_bound(adapter.currentModel, "IModelDoc2")
    extension = _early_bound(model.Extension, "IModelDocExtension")
    model.ClearSelection2(True)
    for index, plane in enumerate(("Front Plane", "Top Plane")):
        if not extension.SelectByID2(
            plane, "PLANE", 0, 0, 0, index > 0, 0, null_callout(), 0
        ):
            raise RuntimeError(f"{name}: cannot select {plane!r}")
    if not model.InsertAxis2(True):
        raise RuntimeError(f"{name}: InsertAxis2 rejected Front x Top")
    model.ClearSelection2(True)
    # Claim from the tree: a "PLANE" selection leaves a plane object that does
    # not implement IFeature.
    created = _early_bound(_last_feature(adapter), "IFeature")
    kind = str(created.GetTypeName2())
    if kind != "RefAxis":
        raise RuntimeError(f"{name}: InsertAxis2 made a {kind!r}")
    return name_last_feature(adapter, name)


def _overall_box_mm(adapter) -> list[float]:
    lo = [float("inf")] * 3
    hi = [float("-inf")] * 3
    for body in bodies(adapter):
        box = [
            float(v) * 1000.0 for v in (_early_bound(body, "IBody2").GetBodyBox() or [])
        ]
        if len(box) != 6:
            raise RuntimeError("GetBodyBox did not return 6 values")
        for axis in range(3):
            lo[axis] = min(lo[axis], box[axis])
            hi[axis] = max(hi[axis], box[axis + 3])
    return [*lo, *hi]


def _check_box(adapter, label: str, expect: list[float], count: int) -> None:
    found = bodies(adapter)
    if len(found) != count:
        raise RuntimeError(f"{label}: {len(found)} bodies, expected {count}")
    got = _overall_box_mm(adapter)
    worst = max(abs(a - b) for a, b in zip(got, expect))
    if worst > _BOX_SLACK_MM:
        raise RuntimeError(
            f"{label}: body box {[round(v, 4) for v in got]} vs expected "
            f"{[round(v, 4) for v in expect]} (worst {worst:.4f} mm)"
        )


def _coil_pattern(
    adapter, seed: str, axis: str, spacing_mm: float, feature_name: str
) -> str:
    """Vendor LPattern1: 4 instances (seed included) at the segment rise.

    The pattern's marching sense along a reference axis is not contractual, so
    it is verified from the body box (a +X pattern must put material past the
    origin) and re-run flipped if it went the wrong way."""
    from solidworks_mcp.adapters.pywin32_adapter import null_callout
    from solidworks_mcp.adapters.solidworks.features import _select_named_feature

    model = _early_bound(adapter.currentModel, "IModelDoc2")
    extension = _early_bound(model.Extension, "IModelDocExtension")
    manager = _early_bound(model.FeatureManager, "IFeatureManager")
    for flip in (False, True):
        model.ClearSelection2(True)
        if not extension.SelectByID2(
            axis, "AXIS", 0, 0, 0, False, 1, null_callout(), 0
        ) and not _select_named_feature(adapter, axis, 1, False):
            raise RuntimeError(f"{feature_name}: cannot select axis {axis!r} (mark 1)")
        if not _select_named_feature(adapter, seed, 4, True):
            raise RuntimeError(f"{feature_name}: cannot select seed {seed!r} (mark 4)")
        pattern = manager.FeatureLinearPattern5(
            geom.COIL_SEGMENTS,  # Num1 (includes the seed)
            spacing_mm / 1000.0,  # Spacing1
            1,
            0.0,
            flip,  # FlipDir1
            False,
            "",
            "",
            False,  # GeometryPattern
            False,
            False,
            False,
            True,  # CtrlByNum1
            True,
            False,
            False,
            False,
            False,
            0.0,
            0.0,
            False,
            False,
        )
        model.ClearSelection2(True)
        # A rejected pattern can come back as None with the tree untouched;
        # renaming blind would rename Sweep2 and the retry would delete it.
        last = _early_bound(_last_feature(adapter), "IFeature")
        kind = str(last.GetTypeName2())
        if pattern is None and kind != "LPattern":
            raise RuntimeError(
                f"{feature_name}: FeatureLinearPattern5 made no pattern "
                f"(tree still ends in {kind!r})"
            )
        name_last_feature(adapter, feature_name)
        if _overall_box_mm(adapter)[3] > 0.0:
            return feature_name
        _telemetry.warn(f"{feature_name}: pattern marched -X, retrying flipped")
        _delete_named_feature(adapter, feature_name)
    raise RuntimeError(f"{feature_name}: neither pattern sense marched +X")


def _combine_coil(adapter, length_mm: float, feature_name: str) -> None:
    """Union every body except the +X loop sweep (5 of 6), matching vendor Combine1.

    Identifies the +X loop geometrically as the sole body lying outboard of
    the coil's last turn.
    """
    import pythoncom
    from win32com.client import VARIANT

    threshold = geom.coil_end_x_mm(length_mm) - 2.0
    combine, separate = [], []
    for body in bodies(adapter):
        box = [
            float(v) * 1000.0 for v in (_early_bound(body, "IBody2").GetBodyBox() or [])
        ]
        (separate if box[0] > threshold else combine).append(body)
    if len(combine) != 5 or len(separate) != 1:
        raise RuntimeError(
            f"{feature_name}: expected 5 bodies to combine and 1 (+X loop) to "
            f"stay separate, got {len(combine)}/{len(separate)}"
        )
    model = _early_bound(adapter.currentModel, "IModelDoc2")
    manager = _early_bound(model.FeatureManager, "IFeatureManager")
    model.ClearSelection2(True)
    combined = manager.InsertCombineFeature(
        SW_BODY_ADD,
        None,
        VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, combine),
    )
    if combined is None:
        raise RuntimeError(f"{feature_name}: InsertCombineFeature (ADD) failed")
    name_last_feature(adapter, feature_name)


# ------------------------------------------------------------------ build
def build_1330K524(adapter, truth=None, *, length_mm: float | None = None):
    """Re-author the vendor 1330K524 feature tree in the empty active part.

    Args:
        adapter: Connected adapter whose ``currentModel`` is an empty part
            (not created, saved, or closed here).
        truth: Unused harvest dict kept for the fleet builder signature.
        length_mm: Catalogue inside-loop length in mm; ``None`` (default)
            rebuilds the vendor free geometry in its own frame.

    Raises:
        ValueError: If ``length_mm`` is outside the buildable range.
        RuntimeError: If any feature, frame read-back, or geometry check fails.
    """
    del truth  # unused; harvest is gate ground truth
    length = geom.validate_length_mm(length_mm)
    radius = geom.COIL_MEAN_RADIUS_MM
    wire_r = geom.WIRE_RADIUS_MM
    coil_x = geom.coil_start_x_mm(length)  # -116.7003 free
    coil_end_x = geom.coil_end_x_mm(length)  # +115.9002 free
    segment_rise = geom.coil_segment_rise_mm(length)
    eye_neg, eye_pos = geom.end_centers_mm(length)
    loop_z = geom.LOOP_HALF_RISE_MM
    envelope = radius + wire_r  # 6.35 mm tube outer radius

    loop_arc = _helix_arc_mm(radius, geom.LOOP_TURNS, geom.LOOP_RISE_MM)
    coil_arc = _helix_arc_mm(radius, geom.COIL_SEGMENT_TURNS, segment_rise)
    half_arc = _helix_arc_mm(radius, HALF_TURN_TURNS, wire_r)
    neg_ctrl = _transition_ctrl(length, positive_x=False)
    pos_ctrl = _transition_ctrl(length, positive_x=True)
    neg_arc = _bezier_length(neg_ctrl)
    pos_arc = _bezier_length(pos_ctrl)
    if length_mm is None:
        # The B-curve control points and the vendor's measured spline lengths
        # are two independent native reads; they must agree at free length.
        for label, got, want in (
            ("TransitionNeg", neg_arc, TRANSITION_ARC_NEG_MM),
            ("TransitionPos", pos_arc, TRANSITION_ARC_POS_MM),
        ):
            if abs(got - want) > TRANSITION_ARC_TOL_MM:
                raise RuntimeError(
                    f"{label}: control points give arc {got:.9f} mm but the "
                    f"vendor spline measures {want:.6f} mm"
                )
    _telemetry.info(
        f"{PART_NO}: L {length} mm, coil {coil_x:.4f}..{coil_end_x:.4f}, "
        f"pitch {geom.coil_pitch_mm(length):.9f}, transitions "
        f"{neg_arc:.6f}/{pos_arc:.6f} mm"
    )

    with no_sketch_inference(adapter):
        # --- base planes (vendor Plane5 / Plane1 / Plane3) ----------------
        loop_plane = _parallel_plane(
            adapter,
            "LoopBasePlane",
            "Front Plane",
            -loop_z,
            _NORMAL_FRONT,
            (0.0, 0.0, -loop_z),
        )
        coil_plane = _parallel_plane(
            adapter,
            "CoilStartPlane",
            "Right Plane",
            coil_x,
            _NORMAL_RIGHT,
            (coil_x, 0.0, 0.0),
        )
        half_plane = _parallel_plane(
            adapter,
            "HalfTurnPlane",
            "Right Plane",
            -coil_x,
            _NORMAL_RIGHT,
            (-coil_x, 0.0, 0.0),
        )

        # --- coil helix: one patterned segment (vendor Helix/Spiral1) -----
        # On a || Right plane the sketch axes are (u, v) = (-z, y), so the
        # 180 deg start angle lands the wire at (coil_x, 0, +R).
        _sketch_on(
            adapter, coil_plane, "coil helix base", _SKETCH_RIGHT, (coil_x, 0.0, 0.0)
        )
        _circle(adapter, 0.0, 0.0, radius, "coil helix base")
        coil_helix = _helix(
            adapter,
            rise_mm=segment_rise,
            turns=geom.COIL_SEGMENT_TURNS,
            clockwise=False,
            reverse=False,
            start_angle_deg=COIL_START_ANGLE_DEG,
            feature_name="CoilHelix",
        )

        # --- -X double loop (vendor Helix/Spiral3) ------------------------
        # || Front plane: sketch axes are model (x, y); start angle 0 puts the
        # wire tip at (coil_x, 0, -loop_z), and 1.75 cw turns end at +90 deg.
        _sketch_on(
            adapter, loop_plane, "-X loop base", _SKETCH_FRONT, (0.0, 0.0, -loop_z)
        )
        _circle(adapter, eye_neg[0], 0.0, radius, "-X loop base")
        loop_neg = _helix(
            adapter,
            rise_mm=geom.LOOP_RISE_MM,
            turns=geom.LOOP_TURNS,
            clockwise=True,
            reverse=False,
            start_angle_deg=LOOP_NEG_START_ANGLE_DEG,
            feature_name="LoopHelixNeg",
        )
        transition_neg = _transition_sketch(adapter, neg_ctrl, "TransitionNeg")
        path_neg = _composite_curve(adapter, (loop_neg, transition_neg), "PathLoopNeg")

        # --- +X end: half-turn, transition, loop (vendor Helix2/4) --------
        _sketch_on(
            adapter, half_plane, "+X half-turn base", _SKETCH_RIGHT, (-coil_x, 0.0, 0.0)
        )
        _circle(adapter, 0.0, 0.0, radius, "+X half-turn base")
        half_turn = _helix(
            adapter,
            rise_mm=wire_r,
            turns=HALF_TURN_TURNS,
            clockwise=True,
            reverse=True,  # advances -X, back onto the coil's last turn
            start_angle_deg=HALF_TURN_START_ANGLE_DEG,
            feature_name="HalfTurnPos",
        )
        transition_pos = _transition_sketch(adapter, pos_ctrl, "TransitionPos")
        _sketch_on(
            adapter, loop_plane, "+X loop base", _SKETCH_FRONT, (0.0, 0.0, -loop_z)
        )
        _circle(adapter, eye_pos[0], 0.0, radius, "+X loop base")
        loop_pos = _helix(
            adapter,
            rise_mm=geom.LOOP_RISE_MM,
            turns=geom.LOOP_TURNS,
            clockwise=True,
            reverse=False,
            start_angle_deg=LOOP_POS_START_ANGLE_DEG,
            feature_name="LoopHelixPos",
        )
        path_pos = _composite_curve(
            adapter, (half_turn, transition_pos, loop_pos), "PathLoopPos"
        )

        # --- wire sweeps --------------------------------------------------
        # Every profile is the wire section on the Top plane (y = 0), where
        # (u, v) = (x, -z): vendor Sketch28/32 at the coil start, Sketch38 at
        # the +X loop's wire tip.
        _sketch_on(
            adapter, "Top", "-X loop profile", _SKETCH_TOP, (0.0, 0.0, 0.0)
        )
        _circle(adapter, coil_x, -radius, wire_r, "-X loop profile")
        check("exit_sketch -X loop profile", adapter.exit_sketch())
        name_last_feature(adapter, "ProfileLoopNeg")
        _boss_sweep(
            adapter,
            "ProfileLoopNeg",
            path_neg,
            "LoopNeg",
            align_end_faces=False,
            end_tangency=1,
        )
        _check_volume(adapter, "-X loop sweep", loop_arc + neg_arc)
        _check_box(
            adapter,
            "-X loop sweep",
            [
                eye_neg[0] - envelope,
                -envelope,
                -(loop_z + wire_r),
                coil_x + wire_r,
                envelope,
                envelope,
            ],
            1,
        )

        # The coil seed shares that same wire section (vendor Sketch32): the
        # two sweeps meet on a coincident disc, which is why the vendor's
        # bodies touch without merging.
        _sketch_on(adapter, "Top", "coil profile", _SKETCH_TOP, (0.0, 0.0, 0.0))
        _circle(adapter, coil_x, -radius, wire_r, "coil profile")
        check("exit_sketch coil profile", adapter.exit_sketch())
        name_last_feature(adapter, "ProfileCoil")
        _boss_sweep(
            adapter,
            "ProfileCoil",
            coil_helix,
            "CoilSegment",
            align_end_faces=False,
            end_tangency=0,
        )
        wire_so_far = loop_arc + neg_arc + coil_arc
        _check_volume(adapter, "coil seed sweep", wire_so_far)
        _check_box(
            adapter,
            "coil seed sweep",
            [
                eye_neg[0] - envelope,
                -envelope,
                -envelope,
                coil_x + segment_rise + wire_r,
                envelope,
                envelope,
            ],
            2,
        )

        # --- 4 coil segments = 128 turns (vendor LPattern1) ---------------
        axis = _spring_axis(adapter, "SpringAxis")
        _coil_pattern(adapter, "CoilSegment", axis, segment_rise, "CoilPattern")
        wire_so_far = loop_arc + neg_arc + geom.COIL_SEGMENTS * coil_arc
        _check_volume(adapter, "coil pattern", wire_so_far)
        _check_box(
            adapter,
            "coil pattern",
            [
                eye_neg[0] - envelope,
                -envelope,
                -envelope,
                coil_end_x + wire_r,
                envelope,
                envelope,
            ],
            1 + geom.COIL_SEGMENTS,
        )

        # --- +X end sweep (vendor Sweep3, left uncombined) ----------------
        # Profile sits at the +X loop's wire tip, the far end of PathLoopPos.
        _sketch_on(
            adapter, "Top", "+X loop profile", _SKETCH_TOP, (0.0, 0.0, 0.0)
        )
        _circle(adapter, -coil_x, -loop_z, wire_r, "+X loop profile")
        check("exit_sketch +X loop profile", adapter.exit_sketch())
        name_last_feature(adapter, "ProfileLoopPos")
        _boss_sweep(
            adapter,
            "ProfileLoopPos",
            path_pos,
            "LoopPos",
            align_end_faces=True,
            end_tangency=0,
        )
        wire_total = wire_so_far + half_arc + pos_arc + loop_arc
        _check_volume(adapter, "+X loop sweep", wire_total)
        _check_box(
            adapter,
            "+X loop sweep",
            [
                eye_neg[0] - envelope,
                -envelope,
                -envelope,
                eye_pos[0] + envelope,
                envelope,
                envelope,
            ],
            2 + geom.COIL_SEGMENTS,
        )

        # --- vendor Combine1: everything but the +X loop ------------------
        _combine_coil(adapter, length, "Combine1")
        volume = _check_volume(adapter, "combined spring", wire_total)
        _check_box(
            adapter,
            "combined spring",
            [
                eye_neg[0] - envelope,
                -envelope,
                -envelope,
                eye_pos[0] + envelope,
                envelope,
                envelope,
            ],
            2,
        )
        if length_mm is None:
            # Coarse 1% sanity check against vendor volume; the fleet gate
            # enforces 0.02% on volume, surface, face areas, and COM.
            deviation = abs(volume - VENDOR_FREE_VOLUME_MM3)
            if deviation > VENDOR_FREE_VOLUME_TOL * VENDOR_FREE_VOLUME_MM3:
                raise RuntimeError(
                    f"free-length volume {volume:.4f} mm3 vs vendor "
                    f"{VENDOR_FREE_VOLUME_MM3:.4f} mm3 (off by {deviation:.4f})"
                )

    _telemetry.success(
        f"{PART_NO}: 2 bodies, wire path {wire_total:.4f} mm, eyes at "
        f"{eye_neg[0]:.4f} / {eye_pos[0]:.4f} mm"
    )
    return {
        "part_no": PART_NO,
        "length_mm": length,
        "wire_path_mm": wire_total,
        "volume_mm3": volume,
        "end_centers_mm": (eye_neg, eye_pos),
        "end_tip_points_mm": geom.end_tip_points_mm(length),
        "coil_pitch_mm": geom.coil_pitch_mm(length),
    }


if __name__ == "__main__":
    raise SystemExit(replica_main(PART_NO, build_1330K524))
