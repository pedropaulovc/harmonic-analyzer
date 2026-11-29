"""Native Hole Wizard (``HoleWzd``) helpers for part scripts.

Builds one multi-point placement sketch per feature: selects the placement face
as an ``IFace2`` object (coordinate ``SelectByID2`` can hit touching side faces),
moves the auto point to station 0, transforms remaining stations via
``ModelToSketchTransform``, and applies post-create definition edits and thread
metadata via ``AccessSelections`` / ``ModifyDefinition`` (pre-create thread
settings do not persist).

All wizard taps are ANSI inch (UNC/UNF, ``memory/fastener-policy-us-customary.md``).
Callers receive actual cut dimensions in :class:`WizardHoleResult` and pin
expectations via ``expect_dia_mm``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import _telemetry
from _com import _early_bound
from _hole_spec import (
    CLEARANCE_MM as CLEARANCE_MM,
    DRILL_POINT_H,
    FRACTIONAL_DRILL_MM as FRACTIONAL_DRILL_MM,
    LETTER_DRILL_MM as LETTER_DRILL_MM,
    NUMBER_DRILL_MM as NUMBER_DRILL_MM,
    TAP_DRILL_MM as TAP_DRILL_MM,
    THREAD_MAJOR_MM as THREAD_MAJOR_MM,
    HoleSpec,
    blind_cut_dia_mm,
)
from _visibility import blank_sketch_feature

@dataclass(frozen=True)
class SharedCoordinate:
    """Placement coordinate tied to an earlier point via a sketch relation.

    Both instances then share one dimension on the drawing instead of carrying
    an independent unprinted dimension for the later hole.
    """

    point: int


PlacementDimension = tuple[str | None, str | None] | SharedCoordinate
PlacementDimensions = tuple[PlacementDimension, PlacementDimension]

# swFeatureNameID_e / swWzdGeneralHoleTypes_e / swWzdHoleStandards_e /
# swWzdHoleStandardFastenerTypes_e / swEndConditions_e (values verified
# against the offline API reference in the developing-solidworks bundle and the
# live rocker-arm-support feature).
SW_FM_HOLE_WZD = 25
_STD_ANSI_INCH = 0

# kind -> (swWzdGeneralHoleTypes_e, swWzdHoleStandardFastenerTypes_e)
_KINDS = {
    "tapped": (4, 27),  # straight tap, AnsiInchTappedHole
    "tapped_bottoming": (4, 26),  # AnsiInchBottomingTappedHole
    "clearance": (2, 22),  # plain hole, AnsiInchScrewClearances
    "drilled_number": (2, 24),  # AnsiInchNumberDrillSizes
    "drilled_fractional": (2, 19),  # AnsiInchFractionalDrillSizes
    "drilled_letter": (2, 20),  # AnsiInchLetterDrillSizes
    "counterbore_hex": (0, 3),  # AnsiInchHexBolt
    "counterbore_fillister": (0, 2),  # AnsiInchFillister
    "counterbore_socket": (0, 9),  # AnsiInchSocketCapScrew
    "counterbore_binding": (0, 0),  # AnsiInchBinding
    "counterbore_pan": (0, 8),  # AnsiInchPan
    "dowel": (2, 703),  # AnsiInchDowelHole
}
_ENDS = {"blind": 0, "through_all": 1, "through_next": 2}
_FITS = {"close": 0, "normal": 1, "loose": 2}  # swWzdHoleScrewClearanceTypes_e


# Shared threshold for forcing wizard diameter overrides and asserting cut size
# (PR #422: two separate values created a dead band between 0.005 and 0.05 mm).
# Must stay above CLEARANCE_MM rounding (0.0001 mm) because a redundant write
# turns swHoleThru (25) into swHoleThruCounterSinkBottom (26).
DIAMETER_TOLERANCE_MM = 0.005


def blind_hole_volume_mm3(dia_mm: float, depth_mm: float) -> float:
    """Analytic volume of one blind wizard hole (cylinder + drill point)."""
    import math

    r = dia_mm / 2.0
    return math.pi * r * r * depth_mm + math.pi / 3.0 * r * r * (r * DRILL_POINT_H)


@dataclass
class WizardHoleResult:
    """Created feature name and actual wizard dimensions (mm) for volume math."""

    name: str
    hole_dia_mm: float
    depth_mm: float
    cbore_dia_mm: float = 0.0
    cbore_depth_mm: float = 0.0
    placement_drive_jobs: list[tuple[str, str]] = field(default_factory=list)


def find_planar_face(model, normal, points_mm, tol_mm: float = 1.0):
    """Return the closest eligible planar face with the requested outward normal.

    Ranks by plane proximity first (so a small spotface floor beats a larger
    original face within ``tol_mm``), then largest area, then rounded bounding
    box so ``IBody2.GetFaces`` enumeration order never affects the choice.
    """
    axis = max(range(3), key=lambda k: abs(normal[k]))
    sign = 1.0 if normal[axis] > 0 else -1.0
    plane_mm = points_mm[0][axis]
    others = [k for k in range(3) if k != axis]
    body = (_early_bound(model, "IPartDoc").GetBodies2(0, False) or [None])[0]
    body = _early_bound(body, "IBody2")
    faces = body.GetFaces() or []
    # O(faces) COM calls; callers should add wizard holes before face-heavy cuts
    # (e.g. engraved nameplates with thousands of groove faces).
    _telemetry.debug(f"find_planar_face: scanning {len(faces)} faces")
    if len(faces) > 500:
        _telemetry.warn(
            f"find_planar_face: {len(faces)} faces -- the face walk is "
            "O(faces) in COM roundtrips; create wizard holes before "
            "face-exploding features"
        )
    best = None
    best_key = None
    seed = None  # spans at least the first point (co-planar disjoint fallback)
    seed_key = None
    for f in faces:
        f = _early_bound(f, "IFace2")
        try:
            n = tuple(f.Normal)
        except Exception:  # noqa: BLE001
            continue
        if n[axis] * sign < 0.99 or any(abs(n[k]) > 0.01 for k in others):
            continue
        box = [v * 1000.0 for v in f.GetBox()]
        plane_error = abs(box[axis] - plane_mm)
        if plane_error > tol_mm:
            continue
        area = float(f.GetArea())
        rank = (
            round(plane_error, 6),
            -round(area * 1e6, 6),
            tuple(round(v, 6) for v in box),
        )
        spans = all(
            box[k] - tol_mm <= p[k] <= box[k + 3] + tol_mm
            for p in points_mm
            for k in others
        )
        if spans and (best_key is None or rank < best_key):
            best = f
            best_key = rank
        first = all(
            box[k] - tol_mm <= points_mm[0][k] <= box[k + 3] + tol_mm for k in others
        )
        if first and (seed_key is None or rank < seed_key):
            seed = f
            seed_key = rank
    selection_mode = "spanning"
    if (
        seed is not None
        and len(points_mm) > 1
        and (best is None or seed_key[0] < best_key[0])
    ):
        # The stations occupy disjoint, co-planar faces (one spotface floor per
        # boss). A larger offset face may span every station, but plane
        # proximity is the primary contract. The first-point face supplies the
        # placement-sketch plane; all instances still land at absolute points.
        best = seed
        best_key = seed_key
        selection_mode = "first-point"
    if best is not None:
        _telemetry.event(
            "hole_wizard.placement_face_selected",
            plane_error_mm=round(best_key[0], 6),
            selection_mode=selection_mode,
        )
    return best


def _tolerance_hole_diameter(
    feat: Any, tolerance_mm: tuple[float, float], *, label: str
) -> None:
    """Apply bilateral diameter tolerance ``(minus_mm, plus_mm)`` on the part feature.

    Drawing hole callouts display the part tolerance and ignore
    ``IDimensionTolerance::SetValues`` on the drawing dimension. Exception hook
    for holes needing a tighter band than the title block's drilled-holes row
    (unilateral +TOL_HOLE_PLUS/-0; see ``cad/docs/tolerance-policy.md``).
    """
    minus_mm, plus_mm = tolerance_mm
    matches = []
    display = feat.GetFirstDisplayDimension()
    while display is not None:
        display = _early_bound(display, "IDisplayDimension")
        dimension = display.GetDimension()
        if dimension is not None and "Dia" in str(dimension.FullName):
            matches.append(dimension)
        display = feat.GetNextDisplayDimension(display)
    # Named, never positional: a wizard hole carries several display dimensions
    # ("Thru Hole Dia." + "Thru Hole Depth"), and toleranceing the depth because
    # it happened to come first would be silent and wrong.
    if len(matches) != 1:
        raise RuntimeError(
            f"hole wizard {label}: expected exactly ONE diameter display "
            f"dimension, found {len(matches)} -- refusing to guess which hole "
            "dimension carries the fit"
        )
    tolerance = _early_bound(matches[0], "IDimension").Tolerance
    tolerance = _early_bound(tolerance, "IDimensionTolerance")
    tolerance.Type = 2  # swTolType_e.swTolBILAT
    if not tolerance.SetValues(-minus_mm / 1000.0, plus_mm / 1000.0):  # METERS
        raise RuntimeError(
            f"hole wizard {label}: SetValues rejected -{minus_mm}/+{plus_mm} mm"
        )
    _telemetry.debug(
        f"hole wizard {label}: diameter toleranced -{minus_mm}/+{plus_mm} mm"
    )


def _through_tap_metadata(spec: HoleSpec) -> list[tuple[str, object]]:
    """Thread edits a non-blind tap needs after ``CreateFeature``.

    ``InitializeHole``/``CreateFeature`` discard pre-create thread metadata,
    leaving blind depth 0 and no thread class (``016c990f8``).
    """
    end = ("ThreadEndCondition", _ENDS[spec.end])
    return [("ThreadClass", spec.thread_class), end]


def _commit_definition_edits(
    model: Any, feat: Any, defn: Any, edits: list[tuple[str, object]], label: str
) -> Any:
    """Apply ``edits`` to a created wizard feature and return the re-read definition."""
    from solidworks_mcp.adapters.pywin32_adapter import null_callout

    # Early-bound call: pass plain None for typed dispatch params (null VARIANT
    # wrappers apply only to late-bound calls).
    if not defn.AccessSelections(model, None):
        raise RuntimeError(f"hole wizard {label}: AccessSelections failed")
    try:
        for prop, val in edits:
            try:
                setattr(defn, prop, val)
            except Exception as exc:  # noqa: BLE001
                if prop in ("ThreadClass", "ThreadEndCondition"):
                    raise RuntimeError(f"hole wizard {label}: {prop} rejected") from exc
                # Dimensional properties alias per hole Type. The caller's
                # analytic volume gate verifies the surviving overrides.
                _telemetry.debug(f"hole wizard {label}: property {prop} rejected")
        # ModifyDefinition needs the definition's underlying IDispatch.
        if not feat.ModifyDefinition(defn._oleobj_, model, null_callout()):
            raise RuntimeError(f"hole wizard {label}: ModifyDefinition failed")
    except BaseException:
        try:
            defn.ReleaseSelectionAccess()
        except Exception as cleanup_exc:  # noqa: BLE001
            _telemetry.warn(f"hole wizard {label}: selection cleanup failed: {cleanup_exc}")
        raise
    model.EditRebuild3()
    return _early_bound(feat.GetDefinition(), "IWizardHoleFeatureData2")


def _verify_tap_metadata(defn: Any, spec: HoleSpec, label: str) -> None:
    """Raise unless the committed tap definition matches the requested class and end condition."""
    end = _ENDS[spec.end]
    checks: list[tuple[str, object]] = [
        ("ThreadClass", spec.thread_class),
        ("ThreadEndCondition", end),
        ("EndCondition", end),
    ]
    for prop, expected in checks:
        actual = getattr(defn, prop)
        if actual != expected:
            raise RuntimeError(
                f"hole wizard {label}: {prop} {actual!r} != requested {expected!r}"
            )


@_telemetry.traced("feature.hole_wizard", label_param="label")
def wizard_holes(
    adapter,
    spec: HoleSpec,
    points_mm,
    normal,
    label: str,
    *,
    name: str = "",
    expect_dia_mm: float = 0.0,
    placement_dims: list[PlacementDimensions] | None = None,
    dia_tolerance_mm: tuple[float, float] | None = None,
) -> WizardHoleResult:
    """Create one ``HoleWzd`` feature on the face with outward ``normal`` at ``points_mm``.

    Optionally renames the feature, checks ``expect_dia_mm`` (+/- 0.05 mm), and
    applies ``placement_dims`` (one ``((x_name, x_drive), (y_name, y_drive))``
    per point; zero coordinates use origin relations and :class:`SharedCoordinate`
    shares an earlier point's coordinate). Deferred equations return in
    ``placement_drive_jobs``; returned dimensions feed the caller's volume check.
    """
    import pythoncom
    from win32com.client import VARIANT

    from solidworks_mcp.adapters.pywin32_adapter import null_callout

    if spec.kind not in _KINDS:
        raise ValueError(f"unknown hole kind {spec.kind!r} (of {sorted(_KINDS)})")
    if spec.end not in _ENDS:
        raise ValueError(f"unknown end {spec.end!r} (of {sorted(_ENDS)})")
    if placement_dims is not None and len(placement_dims) != len(points_mm):
        raise ValueError(
            f"hole wizard {label}: placement_dims has {len(placement_dims)} "
            f"entries for {len(points_mm)} points"
        )
    hole_type, fastener = _KINDS[spec.kind]
    end = _ENDS[spec.end]

    model = adapter.currentModel
    model = _early_bound(model, "IModelDoc2")
    fm = model.FeatureManager
    fm = _early_bound(fm, "IFeatureManager")

    face = find_planar_face(model, normal, points_mm)
    if face is None:
        raise RuntimeError(f"hole wizard {label}: placement face not found")
    model.ClearSelection2(True)
    if not _early_bound(face, "IEntity").Select2(False, 0):
        raise RuntimeError(f"hole wizard {label}: face Select failed")
    # Phase logs: the wizard's create/rebuild calls can spin unbounded on a
    # pathological face (the engraved nameplate front measured >20 min at
    # 100% CPU with no dialog), so keep the last-started phase visible.
    _telemetry.debug(f"hole wizard {label}: face selected, creating feature")

    blind_thread_depth_mm: float | None = None
    if spec.end == "blind":
        # Blind holes use HoleWizard5 because InitializeHole(..., blind) cuts
        # a bogus diameter and poisons later wizard calls (probe 2026-07-11),
        # and ModifyDefinition drops depth/end edits. Taps: V1=thread depth,
        # V6=drill angle (rad), V7=cosmetic thread type, V8=thread end;
        # plain holes: V1=screw fit, V2=drill angle.
        d = spec.depth_mm / 1000.0
        dia = blind_cut_dia_mm(spec) / 1000.0
        if not 0.0 < spec.drill_angle_deg <= 180.0:
            raise ValueError(f"hole wizard {label}: invalid bottom drill angle")
        # Preserve the established native V2/V6 input for ordinary 118° holes.
        # Only an explicitly different bottom angle reauthors that geometry.
        ang = (
            2.0594885 if spec.drill_angle_deg == 118.0
            else spec.drill_angle_deg * 3.141592653589793 / 180.0
        )
        if hole_type == 4:
            blind_thread_depth_mm = spec.overrides_mm.get("ThreadDepth", spec.depth_mm)
            if not 0.0 < blind_thread_depth_mm <= spec.depth_mm:
                raise ValueError(
                    f"hole wizard {label}: blind tap thread depth "
                    f"{blind_thread_depth_mm} mm must be positive and no deeper "
                    f"than its {spec.depth_mm} mm hole"
                )
            thread_depth = blind_thread_depth_mm / 1000.0
            vals = [
                thread_depth,
                -1,
                -1,
                -1,
                -1,
                ang,
                1,
                _ENDS["blind"],
                -1,
                -1,
                -1,
                -1,
            ]
            tclass = spec.thread_class
        else:
            fit = _FITS[spec.fit] if spec.kind == "clearance" else -1
            vals = [fit, ang, -1, -1, -1, -1, -1, -1, -1, -1, -1, -1]
            tclass = ""
        feat = fm.HoleWizard5(
            hole_type,
            _STD_ANSI_INCH,
            fastener,
            spec.size,
            _ENDS["blind"],
            dia,
            d,
            -1.0,
            *vals,
            tclass,
            False,
            True,
            True,
            True,
            True,
            False,
        )
        if feat is None:
            raise RuntimeError(
                f"hole wizard {label}: HoleWizard5 (blind) failed -- size "
                f"{spec.size!r} may be invalid for kind {spec.kind!r}"
            )
    else:
        data = fm.CreateDefinition(SW_FM_HOLE_WZD)
        data = _early_bound(data, "IWizardHoleFeatureData2")
        data.InitializeHole(hole_type, _STD_ANSI_INCH, fastener, spec.size, end)
        feat = fm.CreateFeature(data)
        if feat is None:
            raise RuntimeError(
                f"hole wizard {label}: CreateFeature failed -- size {spec.size!r} "
                f"may be invalid for kind {spec.kind!r}"
            )
    feat = _early_bound(feat, "IFeature")
    _telemetry.debug(f"hole wizard {label}: feature created, placing points")

    # Clearance holes inherit the title block's drilled-holes row UOS;
    # dia_tolerance_mm is only for holes needing a tighter band.
    if dia_tolerance_mm is not None:
        _tolerance_hole_diameter(feat, dia_tolerance_mm, label=label)

    # Locate the wizard's 1-point placement sketch.
    place_sk = place_name = None
    sub = feat.GetFirstSubFeature()
    while sub is not None:
        sub = _early_bound(sub, "IFeature")
        if str(sub.GetTypeName2()) == "ProfileFeature":
            sk = sub.GetSpecificFeature2()
            sk = _early_bound(sk, "ISketch")
            if len(sk.GetSketchPoints2() or []) == 1:
                place_sk, place_name = sk, str(sub.Name)
                break
        sub = sub.GetNextSubFeature()
    if place_sk is None:
        raise RuntimeError(f"hole wizard {label}: placement sketch not found")

    math_util = adapter.swApp.GetMathUtility()
    math_util = _early_bound(math_util, "IMathUtility")
    xform = place_sk.ModelToSketchTransform
    xform = _early_bound(xform, "IMathTransform")

    def _sketch_xy(pt_mm):
        arr = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [v / 1000.0 for v in pt_mm])
        mpt = math_util.CreatePoint(arr)
        mpt = _early_bound(mpt, "IMathPoint")
        spt = mpt.MultiplyTransform(xform)
        spt = _early_bound(spt, "IMathPoint")
        return list(spt.ArrayData)[:3]

    model.ClearSelection2(True)
    if not model.Extension.SelectByID2(
        place_name, "SKETCH", 0, 0, 0, False, 0, null_callout(), 0
    ):
        raise RuntimeError(f"hole wizard {label}: cannot edit {place_name}")
    model.EditSketch()
    sm = model.SketchManager
    sm = _early_bound(sm, "ISketchManager")
    # Add placement points with AddToDB=True so near-origin holes do not snap
    # onto the origin and acquire a coincident relation (probe 2026-07-11:
    # support-bar's x=-2 hole snapped to x=0).
    prev_add_to_db = bool(sm.AddToDB)
    sm.AddToDB = True
    placed_points = []
    try:
        auto = (place_sk.GetSketchPoints2() or [None])[0]
        auto = _early_bound(auto, "ISketchPoint")
        sx, sy, sz = _sketch_xy(points_mm[0])
        auto.SetCoords(sx, sy, sz)
        placed_points.append((auto, sx, sy))
        for pt in points_mm[1:]:
            sx, sy, sz = _sketch_xy(pt)
            created = sm.CreatePoint(sx, sy, sz)
            if created is None:
                raise RuntimeError(f"hole wizard {label}: CreatePoint failed")
            created = _early_bound(created, "ISketchPoint")
            placed_points.append((created, sx, sy))
    finally:
        sm.AddToDB = prev_add_to_db

    placement_drive_jobs: list[tuple[str, str]] = []
    if placement_dims is not None:
        from _check import check
        from _sketch import SketchDims
        from solidworks_mcp.adapters.solidworks.sketch import (
            _add_sketch_constraint_impl,
            _add_sketch_dimension_impl,
        )

        dims = SketchDims()
        point_ids: list[str] = []
        # Direct EditSketch skips create_sketch's registry reset; clear the
        # cached origin dispatch so "origin" resolves in this placement sketch.
        adapter._sketch_origin_point = None
        previous_sketch_manager = adapter.currentSketchManager
        adapter.currentSketchManager = sm
        try:
            for index, ((point, sx, sy), point_dims) in enumerate(
                zip(placed_points, placement_dims, strict=True)
            ):
                point_id = adapter._register_sketch_entity("Point", point)
                point_ids.append(point_id)
                zero_x = abs(sx) < 1e-12
                zero_y = abs(sy) < 1e-12
                if zero_x and zero_y:
                    relation = "coincident"
                elif zero_x:
                    relation = "vertical_points"
                elif zero_y:
                    relation = "horizontal_points"
                else:
                    relation = None
                if relation is not None:
                    check(
                        f"constrain hole placement {label} point {index} {relation}",
                        _add_sketch_constraint_impl(
                            adapter, point_id, "origin", relation
                        ),
                    )
                for axis, coord, dim_type, share_relation, point_dim in (
                    ("x", sx, "horizontal_distance", "vertical_points", point_dims[0]),
                    ("y", sy, "vertical_distance", "horizontal_points", point_dims[1]),
                ):
                    if isinstance(point_dim, SharedCoordinate):
                        other = point_dim.point
                        other_coord = placed_points[other][1 if axis == "x" else 2] if 0 <= other < index else None
                        if other_coord is None or abs(coord) < 1e-12 or abs(other_coord - coord) > 1e-9:
                            raise ValueError(
                                f"hole wizard {label}: point {index} {axis} cannot share "
                                f"point {other}'s coordinate"
                            )
                        check(
                            f"share hole placement {label} point {index} {axis} with point {other}",
                            _add_sketch_constraint_impl(
                                adapter, point_id, point_ids[other], share_relation
                            ),
                        )
                        continue
                    dim_name, drive = point_dim
                    if abs(coord) < 1e-12:
                        if dim_name is not None or drive is not None:
                            raise ValueError(
                                f"hole wizard {label}: point {index} {axis} is zero "
                                "and cannot carry a distance dimension"
                            )
                        continue
                    check(
                        f"dimension hole placement {label} point {index} {axis}",
                        _add_sketch_dimension_impl(
                            adapter, point_id, "origin", dim_type, abs(coord) * 1000.0
                        ),
                    )
                    dims.record(dim_name, drive)
        finally:
            adapter.currentSketchManager = previous_sketch_manager
    model.EditSketch()
    _telemetry.debug(f"hole wizard {label}: points placed, rebuilding")
    model.EditRebuild3()

    if placement_dims is not None:
        placement_drive_jobs = dims.apply_feature(adapter, sub, place_name)

    npts = len(place_sk.GetSketchPoints2() or [])
    if npts != len(points_mm):
        raise RuntimeError(
            f"hole wizard {label}: expected {len(points_mm)} placement points, got {npts}"
        )
    # Keep placement sketch hidden so its points do not show in renders.
    blank_sketch_feature(model, sub, f"hole wizard {label}")

    if name:
        try:
            feat.Name = name
        except Exception:  # noqa: BLE001
            _telemetry.warn(f"hole wizard {label}: rename to {name!r} failed")

    # Read populated table values from the created feature's definition.
    defn = _early_bound(feat.GetDefinition(), "IWizardHoleFeatureData2")
    edits: list[tuple[str, object]] = []
    if hole_type == 4 and spec.end != "blind":
        edits.extend(_through_tap_metadata(spec))
    if spec.kind == "clearance" and spec.end != "blind":
        # HoleFit is ignored on plain (type-2) clearance holes (probe 2026-07-11),
        # so override diameter only when the initialized size drifts past
        # DIAMETER_TOLERANCE_MM; writing an unchanged value corrupts swHoleThru
        # (25) into swHoleThruCounterSinkBottom (26).
        pinned_dia_mm = blind_cut_dia_mm(spec)
        initialized_dia_mm = float(defn.ThruHoleDiameter) * 1000.0
        diameter_drift = abs(initialized_dia_mm - pinned_dia_mm) > DIAMETER_TOLERANCE_MM
        if diameter_drift and "HoleDiameter" not in spec.overrides_mm:
            # Plain holes ignore HoleDiameter-only writes (probe 2026-07-11); set both.
            cut_m = pinned_dia_mm / 1000.0
            edits.append(("HoleDiameter", cut_m))
            edits.append(("ThruHoleDiameter", cut_m))
            _telemetry.event(
                "hole_wizard.diameter_override",
                label=label,
                initialized_mm=round(initialized_dia_mm, 4),
                pinned_mm=round(pinned_dia_mm, 4),
            )
    for k, v in spec.overrides_mm.items():
        if k == "ThreadDepth" and blind_thread_depth_mm is not None:
            # HoleWizard5 Value1 is the documented Tap Thread Depth input.
            # Do not retry it through ModifyDefinition: that setter can reject
            # the write, and the readback gate below verifies the create input.
            continue
        edits.append((k, v / 1000.0))
        if k == "HoleDiameter":
            # the through-hole knob of a counterbore is ThruHoleDiameter;
            # HoleDiameter writes are ignored there (probe), so set both
            edits.append(("ThruHoleDiameter", v / 1000.0))
    if edits:
        defn = _commit_definition_edits(model, feat, defn, edits, label)
    if hole_type == 4:
        # Check the committed definition for both legacy blind and through taps.
        _verify_tap_metadata(defn, spec, label)

    def _dim(prop: str) -> float:
        try:
            return float(getattr(defn, prop)) * 1000.0
        except Exception:  # noqa: BLE001
            return 0.0

    stored_size = str(getattr(defn, "FastenerSize", "") or "")
    if stored_size.strip() != spec.size:
        _telemetry.warn(
            f"hole wizard {label}: stored size {stored_size!r} "
            f"!= requested {spec.size!r}"
        )
    # Use the tap-specific drill members selected by the actual termination.
    # Generic HoleDiameter/HoleDepth can read zero for native tapped features.
    if hole_type == 4:
        diameter_member = (
            "TapDrillDiameter" if spec.end == "blind" else "ThruTapDrillDiameter"
        )
        depth_member = "TapDrillDepth" if spec.end == "blind" else "ThruTapDrillDepth"
        cut_diameter = _dim(diameter_member)
        cut_depth = _dim(depth_member)
    else:
        cut_diameter = _dim("HoleDiameter") or _dim("ThruHoleDiameter")
        cut_depth = _dim("HoleDepth")
    result = WizardHoleResult(
        name=str(feat.Name),
        hole_dia_mm=cut_diameter,
        depth_mm=cut_depth,
        cbore_dia_mm=_dim("CounterBoreDiameter"),
        cbore_depth_mm=_dim("CounterBoreDepth"),
        placement_drive_jobs=placement_drive_jobs,
    )
    if blind_thread_depth_mm is not None:
        actual_thread_depth_mm = _dim("ThreadDepth")
        if abs(actual_thread_depth_mm - blind_thread_depth_mm) > 0.005:
            raise RuntimeError(
                f"hole wizard {label}: thread depth "
                f"{actual_thread_depth_mm:.3f} != requested "
                f"{blind_thread_depth_mm:.3f} mm"
            )
    if expect_dia_mm and abs(result.hole_dia_mm - expect_dia_mm) > 0.05:
        raise RuntimeError(
            f"hole wizard {label}: hole diameter {result.hole_dia_mm:.3f} != "
            f"expected {expect_dia_mm:.3f} -- wrong size token {spec.size!r}?"
        )
    _telemetry.event(
        "hole_wizard.created",
        label=label,
        kind=spec.kind,
        size=spec.size,
        points=len(points_mm),
        dia_mm=round(result.hole_dia_mm, 3),
    )
    _telemetry.success(
        f"hole wizard {label}: {len(points_mm)}x {spec.size} {spec.kind} "
        f"(Ø{result.hole_dia_mm:.3f})"
    )
    return result


def cross_hole_volume_mm3(
    hole_dia_mm: float, shaft_dia_mm: float, n: int = 20001
) -> float:
    """Numerical volume of a radial through hole drilled across a cylinder.

    Integrates 4*sqrt(R^2-x^2)*sqrt(r^2-x^2) dx (probe-verified 228.39 vs.
    228.41 analytic for #9 through Ø12, diag_hole_wizard_cyl 2026-07-11).
    """
    import math

    r, big_r = hole_dia_mm / 2.0, shaft_dia_mm / 2.0
    total = 0.0
    dx = 2.0 * r / (n - 1)
    for i in range(n):
        x = -r + i * dx
        w = 0.5 if i in (0, n - 1) else 1.0
        total += (
            w
            * 2.0
            * math.sqrt(max(big_r**2 - x * x, 0.0))
            * 2.0
            * math.sqrt(max(r**2 - x * x, 0.0))
        )
    return total * dx


def wizard_hole_on_cylinder(
    adapter,
    spec: HoleSpec,
    point_mm,
    label: str,
    *,
    name: str = "",
    point_planes: tuple[str, ...],
) -> None:
    """Create one radial ``through_all`` or ``through_next`` wizard hole on a cylindrical face.

    Uses a 3D placement sketch (model coordinates directly, verified in
    ``diag_hole_wizard_cyl`` to 0.01% volume) and constrains its point onto
    ``point_planes``. Matches the face by exact cylinder containment and
    trimmed bounding box so stepped shafts cannot select the wrong land.
    """
    if spec.end not in ("through_all", "through_next"):
        raise ValueError(
            "wizard_hole_on_cylinder supports through_all and through_next only"
        )
    hole_type, fastener = _KINDS[spec.kind]

    model = adapter.currentModel
    model = _early_bound(model, "IModelDoc2")
    fm = model.FeatureManager
    fm = _early_bound(fm, "IFeatureManager")

    body = (_early_bound(model, "IPartDoc").GetBodies2(0, False) or [None])[0]
    body = _early_bound(body, "IBody2")
    point_m = tuple(float(value) / 1000.0 for value in point_mm)
    face_candidates = []
    tolerance_m = 1e-6
    for raw_face in body.GetFaces() or []:
        candidate = _early_bound(raw_face, "IFace2")
        surface = _early_bound(candidate.GetSurface(), "ISurface")
        if not surface.IsCylinder():
            continue
        params = tuple(float(value) for value in surface.CylinderParams)
        origin = params[:3]
        axis = params[3:6]
        radius = params[6]
        relative = tuple(point_m[i] - origin[i] for i in range(3))
        axial = sum(relative[i] * axis[i] for i in range(3))
        radial = tuple(relative[i] - axial * axis[i] for i in range(3))
        radial_distance = sum(value * value for value in radial) ** 0.5
        if abs(radial_distance - radius) > tolerance_m:
            continue
        box = tuple(float(value) for value in candidate.GetBox())
        if any(
            point_m[i] < box[i] - tolerance_m or point_m[i] > box[i + 3] + tolerance_m
            for i in range(3)
        ):
            continue
        face_candidates.append(candidate)
    if len(face_candidates) != 1:
        raise RuntimeError(
            f"hole wizard {label}: expected one cylindrical face containing "
            f"{point_mm}, found {len(face_candidates)}"
        )
    face = face_candidates[0]
    model.ClearSelection2(True)
    if not _early_bound(face, "IEntity").Select2(False, 0):
        raise RuntimeError(f"hole wizard {label}: cylinder Select2 failed")
    _telemetry.debug(f"hole wizard {label}: cylinder selected, creating feature")

    data = fm.CreateDefinition(SW_FM_HOLE_WZD)
    data = _early_bound(data, "IWizardHoleFeatureData2")
    data.InitializeHole(hole_type, _STD_ANSI_INCH, fastener, spec.size, _ENDS[spec.end])
    feat = fm.CreateFeature(data)
    if feat is None:
        raise RuntimeError(
            f"hole wizard {label}: CreateFeature (cylinder) failed -- size "
            f"{spec.size!r} may be invalid for kind {spec.kind!r}"
        )
    feat = _early_bound(feat, "IFeature")
    _telemetry.debug(f"hole wizard {label}: feature created, placing point")

    # The placement is a 3D sketch with one auto point; its coords are model
    # coords, so pin it straight onto the station.
    from solidworks_mcp.adapters.pywin32_adapter import null_callout

    place = None
    sub = feat.GetFirstSubFeature()
    while sub is not None:
        sub = _early_bound(sub, "IFeature")
        if "Profile" in str(sub.GetTypeName2()):
            sk = sub.GetSpecificFeature2()
            sk = _early_bound(sk, "ISketch")
            if bool(sk.Is3D()) and len(sk.GetSketchPoints2() or []) == 1:
                place = (sub, sk)
                break
        sub = sub.GetNextSubFeature()
    if place is None:
        raise RuntimeError(f"hole wizard {label}: 3D placement sketch not found")
    sub, sk = place
    model.ClearSelection2(True)
    if not model.Extension.SelectByID2(
        str(sub.Name), "SKETCH", 0, 0, 0, False, 0, null_callout(), 0
    ):
        raise RuntimeError(f"hole wizard {label}: cannot edit {sub.Name}")
    from _check import check
    from solidworks_mcp.adapters.solidworks.sketch import (
        _add_sketch_constraint_impl,
    )

    sketch_manager = _early_bound(model.SketchManager, "ISketchManager")
    part = _early_bound(adapter.currentModel, "IPartDoc")
    previous_sketch_manager = adapter.currentSketchManager
    adapter.currentSketchManager = sketch_manager
    editing_sketch = False
    active_error: BaseException | None = None
    try:
        model.EditSketch()
        editing_sketch = True
        pt = (sk.GetSketchPoints2() or [None])[0]
        pt = _early_bound(pt, "ISketchPoint")
        pt.SetCoords(
            point_mm[0] / 1000.0,
            point_mm[1] / 1000.0,
            point_mm[2] / 1000.0,
        )
        point_id = adapter._register_sketch_entity("Point", pt)
        for plane_name in point_planes:
            plane = part.FeatureByName(plane_name)
            if plane is None:
                raise RuntimeError(
                    f"hole wizard {label}: point plane {plane_name!r} not found"
                )
            plane_id = adapter._register_sketch_entity(
                "Plane", _early_bound(plane, "IFeature")
            )
            check(
                f"constrain radial hole placement {label} to {plane_name}",
                _add_sketch_constraint_impl(adapter, point_id, plane_id, "coincident"),
            )
    except BaseException as error:
        active_error = error
        raise
    finally:
        adapter.currentSketchManager = previous_sketch_manager
        if editing_sketch:
            try:
                model.EditSketch()
            except BaseException as cleanup_error:
                if active_error is None:
                    raise
                active_error.add_note(
                    f"hole wizard {label}: failed to exit placement sketch: "
                    f"{cleanup_error!r}"
                )
    _telemetry.debug(f"hole wizard {label}: point constrained, rebuilding")
    model.EditRebuild3()
    # Keep 3D placement sketch hidden so its point does not show in renders.
    blank_sketch_feature(model, sub, f"hole wizard {label}")
    if hole_type == 4:
        # Mirrors wizard_holes: only a non-blind tap needs the write-back (the
        # entry guard above refuses blind today), and every tap is read back.
        defn = _early_bound(feat.GetDefinition(), "IWizardHoleFeatureData2")
        if spec.end != "blind":
            defn = _commit_definition_edits(
                model, feat, defn, _through_tap_metadata(spec), label
            )
        _verify_tap_metadata(defn, spec, label)

    if name:
        try:
            feat.Name = name
        except Exception:  # noqa: BLE001
            _telemetry.warn(f"hole wizard {label}: rename to {name!r} failed")
    _telemetry.event(
        "hole_wizard.created",
        label=label,
        kind=spec.kind,
        size=spec.size,
        points=1,
        placement="cylindrical",
    )
    _telemetry.success(
        f"hole wizard {label}: radial {spec.size} {spec.kind} through cylinder"
    )
    return None
