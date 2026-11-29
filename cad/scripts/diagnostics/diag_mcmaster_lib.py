r"""Shared helpers for McMaster reverse-engineering replicas.

Extracted from ``diag_build_91829A560.py`` so every part replica (see
``diag_build_mcmaster.py``) shares the same session helpers, vendor gates,
and report/render pipeline.

Ground truth comes from each part's harvest JSON
(``cad/out/reports/mcmaster-<part>-dump.json``, written by
``diag_dump_part.py``): mass properties, COM, and the per-face area multiset.

Gate tolerances (relative with absolute floors, since parts span 65 mm^3 to
9628 mm^3):

- volume:   |delta| <= max(0.02 mm^3, 0.02 %)
- surface:  |delta| <= max(0.10 mm^2, 0.05 %)
- COM:      each axis within 0.02 mm of vendor
- faces:    vendor count <= FACE_MULTISET_LIMIT -> exact sorted-area multiset
            (per-face |delta| <= max(0.06 mm^2, 0.1 %)); above the limit
            (knurled parts, 1382/3974 faces) -> exact face count plus the
            sorted top-K largest areas (structural, non-knurl faces).

McMaster ``.SLDPRT`` files are (c) McMaster-Carr and reference-only: never
saved or modified. Replica outputs go under the gitignored
``cad/out/reference/``.
"""

from __future__ import annotations

import json
import math
import sys
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import _telemetry  # noqa: E402
if __package__:
    from . import _script_paths  # noqa: F401
else:
    import _script_paths  # noqa: F401
from _check import check  # noqa: E402
from _com import _early_bound, _read_member  # noqa: E402
from _paths import CAD_ROOT, REFERENCES_DIR  # noqa: E402
from _sketch_closure import (  # noqa: E402
    log_profile_geometry,
    record_sketch_closure,
)
from diagnostics.sketch_profile import (  # noqa: E402
    Line,
    Segment,
    closed_loops,
    endpoint_merges,
)

OUT_DIR = CAD_ROOT / "out" / "reference"
REPORTS_DIR = CAD_ROOT / "out" / "reports"
MCMASTER_DIR = REFERENCES_DIR / "mcmaster"

SW_BODY_ADD = 15903  # swBodyOperationType_e.SWBODYADD

FACE_MULTISET_LIMIT = 60  # above this, gate count + top-K instead of multiset
FACE_TOP_K = 30


def _rev_frustum(h: float, r1: float, r2: float) -> float:
    """Volume of a revolved cone frustum (full cone when one radius is 0)."""
    return math.pi / 3.0 * h * (r1 * r1 + r1 * r2 + r2 * r2)


def _spherical_cap_volume(r_rim: float, h: float) -> float:
    """Volume of a spherical cap of rim radius r_rim and height h."""
    return math.pi * h * (3.0 * r_rim * r_rim + h * h) / 6.0


def vendor_truth(part_no: str) -> dict:
    """Load the harvest JSON for ``part_no`` (gate ground truth)."""
    path = REPORTS_DIR / f"mcmaster-{part_no}-dump.json"
    if not path.exists():
        raise FileNotFoundError(
            f"no harvest for {part_no}: run diag_dump_part.py first ({path})"
        )
    return json.loads(path.read_text(encoding="utf-8"))


def vendor_face_areas(truth: dict) -> list[float]:
    areas = []
    for body in truth.get("bodies") or []:
        for face in body.get("faces") or []:
            areas.append(round(float(face["area_mm2"]), 4))
    return sorted(areas)


def mass_properties(adapter) -> dict:
    model = _early_bound(adapter.currentModel, "IModelDoc2")
    ext = _early_bound(_read_member(model, "Extension"), "IModelDocExtension")
    mp = ext.CreateMassProperty()
    return {
        "volume_mm3": round(float(_read_member(mp, "Volume")) * 1e9, 4),
        "surface_mm2": round(float(_read_member(mp, "SurfaceArea")) * 1e6, 4),
        "com_mm": [
            round(float(v) * 1000.0, 6)
            for v in (_read_member(mp, "CenterOfMass") or [])
        ],
    }


def bodies(adapter) -> list:
    part = _early_bound(adapter.currentModel, "IPartDoc")
    return list(part.GetBodies2(0, False) or [])


def face_areas(adapter) -> list[float]:
    # Multi-body parts are legitimate (91247A720 ships raised grade marks
    # as separate bodies); the face-count gate catches unmerged splits.
    areas = []
    for b in bodies(adapter):
        body = _early_bound(b, "IBody2")
        for f in body.GetFaces() or []:
            f = _early_bound(f, "IFace2")
            areas.append(round(float(_read_member(f, "GetArea")) * 1e6, 4))
    return sorted(areas)


def export_views(adapter, stem: str) -> dict[str, str]:
    out = {}
    for view in ("front", "isometric"):
        img = (OUT_DIR / f"{stem}_{view}.png").resolve()
        check(
            f"export_image {stem} {view}",
            adapter.export_image(
                {
                    "file_path": str(img),
                    "format_type": "png",
                    "width": 1600,
                    "height": 1000,
                    "view_orientation": view,
                }
            ),
        )
        out[view] = str(img)
    return out


# swUserPreferenceToggle_e ids, confirmed by a live swconst.tlb walk on an
# R2026x seat (see ``memory/solidworks-center-rectangle-determinism.md``).
_SW_SKETCH_AUTOMATIC_RELATIONS = 9
_SW_SKETCH_INFER_FROM_MODEL = 95
_SW_SKETCH_INFERENCE = 249

# Required sketch preferences while a recipe draws (all three off).
#
# SolidWorks inference snapping is pixel-based and view-dependent: it has
# snapped scripted arc centers to centerline midpoints, flattened a 0.6 deg
# taper into a horizontal cylinder, and (via swSketchInferFromModel, which
# id 249 does not cover) pulled a circle 0.0508 mm inside a shank silhouette
# onto the silhouette radius (seen in diag_build_93075A194.py). Profiles close
# by authoring exact-coordinate endpoints into the sketch database
# (see draw_closed_profile).
SKETCH_DRAWING_STATE: dict[str, tuple[int, bool]] = {
    "swSketchAutomaticRelations": (_SW_SKETCH_AUTOMATIC_RELATIONS, False),
    "swSketchInferFromModel": (_SW_SKETCH_INFER_FROM_MODEL, False),
    "swSketchInference": (_SW_SKETCH_INFERENCE, False),
}

# Expected seat state between leaves (opposite of SKETCH_DRAWING_STATE).
#
# These are application-level preferences that persist after a crashed leaf
# (SolidWorks crash, COM drop, watchdog os._exit, or killed process). Keeping
# the between-leaves baseline True lets the pool's leaf-admission audit spot
# and repair a crashed seat; recipes set SKETCH_DRAWING_STATE on entry anyway.
#
# Must match REQUIRED_TOGGLES in the pool repo's agent/seat_settings.py.
SEAT_SKETCH_BASELINE: dict[str, tuple[int, bool]] = {
    "swSketchAutomaticRelations": (_SW_SKETCH_AUTOMATIC_RELATIONS, True),
    "swSketchInferFromModel": (_SW_SKETCH_INFER_FROM_MODEL, True),
    "swSketchInference": (_SW_SKETCH_INFERENCE, True),
}

# Snap toggles recorded for diagnostics only (never written or asserted).
# IDs come from swconst.tlb on SOLIDWORKS 3DEXPERIENCE R2026x
# (swUserPreferenceToggle_e). They default to on, and turning off
# swSketchInference ("Enable snapping") disables the whole family anyway, while
# draw_closed_profile writes straight to the sketch DB with no snap stage.
#
# Logged because the failing 2026-09-17 leaf had no record of them, and two
# explain the logo-ring failure: swSketchSnapsCenterPoints (inner triangle
# vertices sit on the outer corner arcs' centers, 0.400 mm from each arc
# endpoint) and swSketchSnapsNearest (unbounded screen-space snap radius).
SKETCH_SNAP_AUDIT: dict[str, int] = {
    "swSketchSnapsPoints": 266,
    "swSketchSnapsCenterPoints": 267,
    "swSketchSnapsMidPoints": 268,
    "swSketchSnapsQuadrantPoints": 269,
    "swSketchSnapsIntersections": 270,
    "swSketchSnapsNearest": 271,
    "swSketchSnapsTangent": 272,
    "swSketchSnapsPerpendicular": 273,
    "swSketchSnapsParallel": 274,
    "swSketchSnapsHVLines": 275,
    "swSketchSnapsHVPoints": 276,
    "swSketchSnapsLength": 277,
    "swSketchSnapsGrid": 278,
    "swSketchSnapsAngle": 280,
}


def audit_sketch_snaps(adapter, label: str) -> dict[str, bool | None]:
    """Read and log the seat's snap toggles without modifying them or raising.

    Returns ``None`` for any toggle unsupported on this SolidWorks build.
    """
    app = adapter.swApp
    state: dict[str, bool | None] = {}
    for name, toggle in SKETCH_SNAP_AUDIT.items():
        raw = adapter._attempt(
            lambda toggle=toggle: app.GetUserPreferenceToggle(toggle), default=None
        )
        state[name] = None if raw is None else bool(raw)
    _telemetry.info(
        f"{label}: sketch snaps "
        + ", ".join(f"{n[len('swSketchSnaps'):]}={v}" for n, v in state.items())
    )
    return state


def apply_sketch_preferences(
    adapter, state: dict[str, tuple[int, bool]]
) -> list[str]:
    """Set the sketch preferences in ``state`` and return the changed names.

    Writes explicit constants instead of saving and restoring ambient state,
    so a previously poisoned seat cannot latch bad values.

    Verification uses read-back because ``ISldWorks.SetUserPreferenceToggle``
    is ``VT_VOID`` (dispid 45, retval ``(24, 0)`` in makepy) and returns
    ``None`` on success. (The ``VT_BOOL`` overloads live on ``IModelDoc`` /
    ``IModelDoc2`` dispid 65844 and ``IModelDocExtension`` dispid 159; the same
    void-mutator quirk affected ``IDisplayDimension.SetText`` and is handled
    the same way in ``_preferences._write_preferences``.) Unlike
    ``_write_preferences``, a refused write raises here so
    :func:`no_sketch_inference` can restore the baseline before propagating.
    """
    app = adapter.swApp
    changed: list[str] = []
    for name, (toggle, required) in state.items():
        if bool(app.GetUserPreferenceToggle(toggle)) != required:
            changed.append(name)
        app.SetUserPreferenceToggle(toggle, required)
        settled = bool(app.GetUserPreferenceToggle(toggle))
        if settled != required:
            raise RuntimeError(
                f"the seat refused to set {name} (toggle {toggle}) to "
                f"{required}: it still reads back {settled} after the write"
            )
    return changed


def assert_seat_sketch_baseline(adapter, label: str) -> list[str]:
    """Reset the seat to :data:`SEAT_SKETCH_BASELINE` and log snap toggles.

    Called at recipe startup (replicas and production stock fasteners) so a
    crashed leaf cannot poison subsequent runs. Any drift is logged as a
    warning, and :func:`audit_sketch_snaps` captures the snap family for
    post-mortem logs.
    """
    drifted = apply_sketch_preferences(adapter, SEAT_SKETCH_BASELINE)
    if drifted:
        _telemetry.warn(
            f"{label}: seat sketch preferences were off-baseline and have been "
            f"reset: {', '.join(drifted)} (a previous leaf on this seat did not "
            "unwind its suppression block)"
        )
    audit_sketch_snaps(adapter, label)
    return drifted


@contextmanager
def no_sketch_inference(adapter):
    """Apply :data:`SKETCH_DRAWING_STATE` for a sketch block, then restore baseline.

    Restores the constant :data:`SEAT_SKETCH_BASELINE` on exit rather than
    the prior ambient value so poisoned state cannot persist across runs.

    Reentrant via ``adapter._sketch_drawing_depth``: only the outermost exit
    restores the baseline. The counter increments only after suppression
    succeeds, and a failed entry resets to baseline before re-raising so a
    partial write cannot leave the seat poisoned or strand the depth counter
    nonzero.
    """
    depth = getattr(adapter, "_sketch_drawing_depth", 0)
    if depth == 0:
        try:
            apply_sketch_preferences(adapter, SKETCH_DRAWING_STATE)
        except Exception:
            apply_sketch_preferences(adapter, SEAT_SKETCH_BASELINE)
            raise
    adapter._sketch_drawing_depth = depth + 1
    try:
        yield
    finally:
        adapter._sketch_drawing_depth = depth
        if depth == 0:
            apply_sketch_preferences(adapter, SEAT_SKETCH_BASELINE)


def assert_profile_closed(
    adapter, label: str, *, loops: int, feature: str
) -> dict:
    """Verify sketch closure from a single ``record_sketch_closure`` read.

    Call right after ``exit_sketch`` with the ``feature`` name assigned by
    ``name_last_feature``. ``feature`` is required because fallback lookup
    picks the last ``ProfileFeature``, which targets the wrong sketch if two
    sketches were authored before checking.

    Tri-state ``closure`` handling:
    * ``"closed"``: contours exist; accepted.
    * ``"open"``: zero contours reported; raises.
    * ``"unknown"``: COM read failed; does not raise, avoiding false geometry
      failures on transient RPC errors.

    Contour-count mismatches against ``loops`` warn only (it is unmeasured
    whether a revolve centerline in the same sketch, as in 99607A213, counts
    as a contour). ``coincident_point_pairs`` catches unwelded endpoints
    (2N points in N coincident pairs instead of N welded points) when
    ``_point_census`` succeeds, without requiring ``expected_points`` (which
    would miscount extra centerline points in 99607A213).

    Returns the verdict dict for downstream context (e.g.
    :func:`capture_com_failure`).
    """
    verdict = record_sketch_closure(
        adapter, label, feature, expect_contours=loops
    )
    unwelded = verdict.get("coincident_point_pairs")
    if verdict.get("closure") == "open":
        raise RuntimeError(
            f"{label}: profile did not close -- the seat reports "
            f"{verdict.get('contour_count')} contours over "
            f"{verdict.get('segment_count')} segments "
            f"({verdict.get('point_count')} sketch points over "
            f"{verdict.get('distinct_point_positions')} distinct places, "
            f"coincident_point_pairs={unwelded})."
            "  The coordinates closed offline, so this is a geometry defect "
            "in the profile, not a seat setting."
        )
    if unwelded:
        raise RuntimeError(
            f"{label}: {unwelded} endpoint pair(s) did not weld -- the seat "
            f"kept {verdict.get('point_count')} sketch points over "
            f"{verdict.get('distinct_point_positions')} distinct places. "
            "Exact-coordinate endpoints authored straight into the sketch "
            "database are coalesced there at creation; two points left "
            "sitting at one place mean that did not happen, so the loop is "
            "held together by coordinates alone and any edit will open it."
        )
    return verdict



def draw_closed_profile(
    adapter, segments: tuple[Segment, ...], *, label: str, loops: int
) -> list[str]:
    """Author ``segments`` as closed loops straight into the sketch database.

    Writes with ``AddToDB = True`` (as in ``diagnostics/exp_inference_zoom.py``)
    under :func:`no_sketch_inference`, avoiding screen-space inference snapping
    and making geometry independent of viewport zoom or window size
    (``ViewZoomtofit2``/``ShowNamedView2`` only run later in ``export_image``).

    Adjacent segments share bit-identical endpoint coordinates, which the
    sketch DB welds at creation (the same mechanism ``_sketch.add_line_chain``
    uses). No ``merge`` relations are added: ``swConstraintType_MERGEPOINTS``
    expects two distinct points (proved in ``probe_point_anchoring`` case 7a)
    and returns ``None`` on already-welded endpoints, which failed both
    profiles on 2026-09-18 across three workers.

    :func:`endpoint_merges` and :func:`closed_loops` verify offline before any
    COM call that ``segments`` form ``loops`` closed loops (e.g. 2 for a ring,
    1 for a single region). :func:`log_profile_geometry` records the expected
    vertices before drawing; the caller runs :func:`assert_profile_closed`
    after ``exit_sketch`` to verify the weld on the closed sketch.

    Returns the created entity IDs in ``segments`` order.
    """
    merges = endpoint_merges(segments)
    found = len(closed_loops(segments))
    if found != loops:
        raise ValueError(
            f"{label}: profile forms {found} closed loop(s), expected {loops}"
        )
    # Log authored vertices before COM calls so assert_profile_closed can
    # compare expected vs realized geometry.
    log_profile_geometry(
        label,
        [end for segment in segments for end in (segment.start, segment.end)],
    )
    ids: list[str] = []
    with no_sketch_inference(adapter):
        sketch_mgr = adapter.currentSketchManager
        prev_add_to_db = bool(sketch_mgr.AddToDB)
        sketch_mgr.AddToDB = True
        try:
            for index, segment in enumerate(segments):
                if isinstance(segment, Line):
                    result = adapter.add_line(
                        segment.start[0], segment.start[1],
                        segment.end[0], segment.end[1],
                    )
                else:
                    result = adapter.add_arc(
                        segment.center[0], segment.center[1],
                        segment.start[0], segment.start[1],
                        segment.end[0], segment.end[1],
                    )
                kind = "line" if isinstance(segment, Line) else "arc"
                ids.append(check(f"{label}: add_{kind} {index}", result))
        finally:
            sketch_mgr.AddToDB = prev_add_to_db
    # AddToDB welds bit-identical endpoints at creation, so MERGEPOINTS would
    # return None; assert_profile_closed verifies the weld after exit_sketch.
    _telemetry.info(
        f"{label}: {len(segments)} segments, {len(merges)} endpoint "
        f"coincidence(s) for the sketch DB to weld, {loops} loops authored"
    )
    return ids


def offset_plane(adapter, name: str, offset_mm: float, base: str = "Top Plane"):
    """Reference plane parallel to ``base`` at (signed) offset_mm."""
    from solidworks_mcp.adapters.pywin32_adapter import null_callout

    model = adapter.currentModel
    model.ClearSelection2(True)
    if not model.Extension.SelectByID2(
        base, "PLANE", 0, 0, 0, False, 0, null_callout(), 0
    ):
        raise RuntimeError(f"cannot select {base}")
    flags = 8 | (256 if offset_mm < 0 else 0)  # Distance | OptionFlip
    plane = model.FeatureManager.InsertRefPlane(
        flags, abs(offset_mm) / 1000.0, 0, 0, 0, 0
    )
    if plane is None:
        raise RuntimeError(f"InsertRefPlane failed for {name}")
    plane.Name = name
    model.ClearSelection2(True)
    return name


def split_at_plane(adapter, plane_name: str, feature_name: str) -> list[dict]:
    """Vendor-style Split2: split the body at ``plane_name``, keep every
    piece, and return [{name, box_mm}] per resulting body."""
    import pythoncom
    from win32com.client import VARIANT
    from solidworks_mcp.adapters.pywin32_adapter import null_callout
    from _feature_tree import name_last_feature

    model = adapter.currentModel
    fm = model.FeatureManager
    model.ClearSelection2(True)
    if not model.Extension.SelectByID2(
        plane_name, "PLANE", 0, 0, 0, True, 0, null_callout(), 0
    ):
        raise RuntimeError(f"cannot select {plane_name} for the split")
    pre = fm.PreSplitBody2
    if callable(pre):
        pre = pre()
    if not pre or len(pre) < 2:
        raise RuntimeError(f"PreSplitBody2 returned {pre!r}, expected >=2")
    split = fm.PostSplitBody2(
        VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, list(pre)),
        False,  # keep every body in the part
        VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, [None] * len(pre)),
        VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BSTR, [""] * len(pre)),
        "",
    )
    if split is None:
        raise RuntimeError("PostSplitBody2 failed")
    model.ClearSelection2(True)
    name_last_feature(adapter, feature_name)
    out = []
    for b in bodies(adapter):
        b2 = _early_bound(b, "IBody2")
        box = [float(x) * 1000.0 for x in (b2.GetBodyBox() or [])]
        out.append({"name": str(_read_member(b2, "Name")), "box_mm": box})
    return out


def thread_sweep_cut(
    adapter,
    profile: str,
    path: str,
    body_name: str | None,
    feature_name: str,
    tangency: tuple[int, int] = (1, 1),
):
    """Decoded vendor Cut-Sweep via ``InsertCutSwept5`` (profile mark 1, helix
    mark 4, optional SOLIDBODY scope).

    Used for body-scoped cuts where ``CreateDefinition`` fails (see the
    91829A560 postmortem).
    """
    from solidworks_mcp.adapters.pywin32_adapter import null_callout
    from solidworks_mcp.adapters.solidworks.features import (
        _flag_feature_methods,
        _select_named_feature,
    )
    from _feature_tree import name_last_feature

    model = adapter.currentModel
    model.ClearSelection2(True)
    if not _select_named_feature(adapter, profile, 1, False):
        raise RuntimeError(f"cannot select sweep profile {profile!r} (mark 1)")
    if not _select_named_feature(adapter, path, 4, True):
        raise RuntimeError(f"cannot select sweep path {path!r} (mark 4)")
    scoped = body_name is not None
    if scoped and not model.Extension.SelectByID2(
        body_name, "SOLIDBODY", 0, 0, 0, True, 0, null_callout(), 0
    ):
        raise RuntimeError(f"cannot select body {body_name!r} for scope")
    feature_manager = _flag_feature_methods(
        model.FeatureManager, "IFeatureManager", "InsertCutSwept5"
    )
    with _telemetry.span("feature.thread_sweep_cut", label=feature_name):
        swept = feature_manager.InsertCutSwept5(
            False,  # Propagate
            True,  # Alignment (vendor AlignWithEndFaces=True)
            0,  # TwistCtrlOption: swTwistControlFollowPath
            False,  # KeepTangency
            False,  # BAdvancedSmoothing
            *tangency,  # Start/EndMatchingType (per-part vendor value)
            False,
            0.0,
            0.0,
            0,  # thin body
            10,  # PathAlign: swMinimumTwist (vendor PathAlignmentType)
            scoped,  # UseFeatScope
            not scoped,  # UseAutoSelect
            0.0,  # TwistAngle
            True,  # BMergeSmoothFaces
            False,
            False,
            False,  # assembly scope
            False,
            0.0,  # CircularProfile
            -1,  # Direction (vendor)
        )
    model.ClearSelection2(True)
    if swept is None:
        raise RuntimeError(f"InsertCutSwept5 returned None for {feature_name}")
    name_last_feature(adapter, feature_name)
    return swept


def thread_sweep_cut_modern(adapter, profile: str, path: str, feature_name: str):
    """Author a sweep cut via ``CreateDefinition(swFmSweepCut)`` and ``CreateFeature``.

    Matches the vendor authoring route and avoids the ~0.4% groove volume
    under-removal seen with ``InsertCutSwept5`` on 91829A560 and 94025A150.
    For single-body parts only (body-scoped cuts failed on 91829A560).
    """
    from solidworks_mcp.adapters.solidworks.features import (
        _select_named_feature,
    )
    from _feature_tree import name_last_feature

    SW_FM_SWEEP_CUT = 18  # swFeatureNameID_e.swFmSweepCut
    model = adapter.currentModel
    fm = model.FeatureManager
    data = _early_bound(fm.CreateDefinition(SW_FM_SWEEP_CUT), "ISweepFeatureData")
    model.ClearSelection2(True)
    if not _select_named_feature(adapter, profile, 1, False):
        raise RuntimeError(f"cannot select sweep profile {profile!r} (mark 1)")
    if not _select_named_feature(adapter, path, 4, True):
        raise RuntimeError(f"cannot select sweep path {path!r} (mark 4)")
    # Vendor Cut-Sweep option set (read off their feature data).
    data.AlignWithEndFaces = True
    data.TwistControlType = 0  # swTwistControlFollowPath
    data.PathAlignmentType = 10  # swMinimumTwist
    data.Direction = -1
    data.MergeSmoothFaces = True
    data.MaintainTangency = False
    data.AdvancedSmoothing = False
    data.StartTangencyType = 1
    data.EndTangencyType = 1
    data.AutoSelect = True
    with _telemetry.span("feature.thread_sweep_cut_modern", label=feature_name):
        swept = fm.CreateFeature(data)
    model.ClearSelection2(True)
    if swept is None:
        raise RuntimeError(
            f"CreateFeature (sweep cut) returned None for {feature_name}"
        )
    name_last_feature(adapter, feature_name)
    return swept


def combine_union(adapter, feature_name: str = "BodyUnion"):
    """Vendor Combine: union every body back into one."""
    import pythoncom
    from win32com.client import VARIANT
    from _feature_tree import name_last_feature

    model = adapter.currentModel
    bl = bodies(adapter)
    if len(bl) < 2:
        raise RuntimeError(f"combine needs >=2 bodies, got {len(bl)}")
    model.ClearSelection2(True)
    comb = model.FeatureManager.InsertCombineFeature(
        SW_BODY_ADD,
        None,
        VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, bl),
    )
    if comb is None:
        raise RuntimeError("InsertCombineFeature (union) failed")
    name_last_feature(adapter, feature_name)
    return comb


def insert_helix(
    adapter,
    pitch_mm: float,
    revolutions: float,
    *,
    clockwise: bool = True,
    reversed_dir: bool = False,
    start_angle_rad: float,
    feature_name: str,
):
    """Run ``InsertHelix`` on the active sketch (consumes the sketch)."""
    from _feature_tree import name_last_feature

    adapter.currentModel.InsertHelix(
        reversed_dir,
        clockwise,
        False,
        False,  # Tapered / Outward
        0,  # swHelixDefinedByPitchAndRevolution
        0.0,  # Height (derived)
        pitch_mm / 1000.0,
        revolutions,
        0.0,  # TaperAngle
        start_angle_rad,
    )
    name_last_feature(adapter, feature_name)


def _sketch_manager(adapter):
    """Return ``ISketchManager`` from the model for raw sketch-entity calls.

    The adapter only caches its own wrapper while a sketch it opened is active,
    so raw ``CreatePoint``/``CreateCenterLine`` calls go through the model.
    """
    return _early_bound(adapter.currentModel.SketchManager, "ISketchManager")


@_telemetry.traced("stock.shank.trim")
def trim_factory_shank(adapter, a, cut) -> None:
    """Trim the shank end of a complete stock anchor and restore the 45 deg deburr.

    Used for both routing eyebolts (``StockAnchor`` ``a`` and its
    :func:`stock_anchor_geom.trim` result ``cut``). Builds on the full stock
    ``Shank Lg.`` solid so the factory helix, cutter, and surviving thread
    surfaces stay unchanged. Runs under ``no_sketch_inference`` so the trim
    profile cannot snap to a nearby thread edge.
    """
    from _dimensions import drive_dimension
    from _feature_tree import name_last_feature
    from _rebuild import force_rebuild
    from _sketch import (
        SketchDims,
        add_line_chain,
        anchor_point_to_origin,
        dimension_between,
    )
    from solidworks_mcp.adapters.base import ExtrusionParameters, RevolveParameters

    radius, chamfer = a.thread_major_radius_mm, a.end_chamfer_mm
    y = cut.shank_end_y_mm
    with no_sketch_inference(adapter):
        check("create trim sketch", adapter.create_sketch("Front"))
        lines = add_line_chain(
            adapter,
            [
                [-2 * radius, a.shank_end_y_mm - a.thread_major_dia_mm],
                [2 * radius, a.shank_end_y_mm - a.thread_major_dia_mm],
                [2 * radius, y],
                [-2 * radius, y],
            ],
        )
        dims = SketchDims()
        for line, direction in zip(
            lines, ("horizontal", "vertical", "horizontal", "vertical"), strict=True
        ):
            check(
                "trim profile relation",
                adapter.add_sketch_constraint(line, None, direction),
            )
        anchor_point_to_origin(
            adapter,
            f"{lines[0]}.start",
            -2 * radius,
            a.shank_end_y_mm - a.thread_major_dia_mm,
            "trim cutter margin",
        )
        dims.record("CutterLeft")
        dims.record("CutterBottom")
        dimension_between(
            adapter,
            f"{lines[0]}.start",
            f"{lines[0]}.end",
            "horizontal_distance",
            4 * radius,
            "trim cutter width",
        )
        dims.record("CutterWidth")
        # This point is the exterior eye-top datum in the supplier frame, not
        # another cut control. It adds no profile or solid geometry.
        eye_top = _sketch_manager(adapter).CreatePoint(0, a.eye_od_mm / 2000, 0)
        if eye_top is None:
            raise RuntimeError("cannot create stock eye-top datum point")
        datum = adapter._register_sketch_entity("Point", eye_top)
        anchor_point_to_origin(
            adapter, datum, 0, a.eye_od_mm / 2, "stock eye top"
        )
        dims.record("StockEyeTop")
        dimension_between(
            adapter,
            datum,
            f"{lines[2]}.start",
            "vertical_distance",
            a.eye_od_mm / 2 - y,
            "finished overall",
        )
        dims.record("FinishedOverall")
        check("close trim sketch", adapter.exit_sketch())
        name_last_feature(adapter, "StockTrimProfile")
        dims.apply(adapter, "StockTrimProfile")
        check(
            "trim stock shank",
            adapter.create_cut_extrude(
                ExtrusionParameters(
                    depth=4 * a.thread_major_dia_mm, both_directions=True
                )
            ),
        )
        name_last_feature(adapter, "StockTrim")
        check("create deburr sketch", adapter.create_sketch("Front"))
        lines = add_line_chain(
            adapter,
            [
                [radius - chamfer, y],
                [radius + chamfer, y],
                [radius + chamfer, y + chamfer],
                [radius, y + chamfer],
            ],
        )
        dims = SketchDims()
        for line, direction in zip(
            lines[:3], ("horizontal", "vertical", "horizontal"), strict=True
        ):
            check(
                "deburr profile relation",
                adapter.add_sketch_constraint(line, None, direction),
            )
        anchor_point_to_origin(
            adapter,
            f"{lines[1]}.start",
            radius + chamfer,
            y,
            "deburr cutter outer corner",
        )
        dims.record("CutterRadius")
        dims.record("CutEnd")
        dimension_between(
            adapter,
            f"{lines[3]}.start",
            "origin",
            "horizontal_distance",
            radius,
            "stock major radius",
        )
        dims.record("StockMajorRadius")
        dimension_between(
            adapter,
            f"{lines[3]}.start",
            f"{lines[3]}.end",
            "horizontal_distance",
            chamfer,
            "end chamfer width",
        )
        dims.record("ChamferWidth")
        # Select both actual segments. Smart Dimension on one segment plus its
        # vertex did not yield a driving angular control in this profile.
        from solidworks_mcp.adapters.solidworks.sketch import _select_sketch_entities

        model = adapter.currentModel
        model.ClearSelection2(True)
        _select_sketch_entities(adapter, [lines[0], lines[3]], 0)
        display, status = _early_bound(
            model.Extension, "IModelDocExtension"
        ).AddSpecificDimension(
            (radius + 2 * chamfer) / 1000, (y + chamfer / 2) / 1000, 0, 3, 0
        )
        model.ClearSelection2(True)
        if display is None:
            raise RuntimeError(f"cannot create native chamfer angle: {status}")
        display = _early_bound(display, "IDisplayDimension")
        angle = _early_bound(display.GetDimension2(0), "IDimension")
        expected_angle = math.pi / 4
        actual_angle = abs(float(angle.SystemValue))
        if abs(actual_angle - expected_angle) > 1e-8:
            if (
                abs(math.pi - actual_angle - expected_angle) > 1e-8
                or not display.SupplementaryAngle()
            ):
                raise RuntimeError(
                    f"chamfer angle measured {math.degrees(actual_angle)} degrees"
                )
        angle.DrivenState = 2  # swDimensionDriving
        if (
            int(angle.DrivenState) != 2
            or abs(abs(float(angle.SystemValue)) - expected_angle) > 1e-8
        ):
            raise RuntimeError(
                "native chamfer angle is not a driving 45-degree control"
            )
        dims.record("ChamferAngle")
        axis = _sketch_manager(adapter).CreateCenterLine(
            0, (y - chamfer) / 1000, 0, 0, (y + 2 * chamfer) / 1000, 0
        )
        if axis is None:
            raise RuntimeError("stock deburr axis failed")
        axis_id = adapter._register_sketch_entity("Line", axis)
        check(
            "fix supplier shank axis",
            adapter.add_sketch_constraint(axis_id, None, "fix"),
        )
        check("close deburr sketch", adapter.exit_sketch())
        name_last_feature(adapter, "StockDeburrProfile")
        dims.apply(adapter, "StockDeburrProfile")
        check(
            "deburr trimmed stock",
            adapter.create_revolve(RevolveParameters(angle=360, is_cut=True)),
        )
        name_last_feature(adapter, "StockDeburr")
        drive_dimension(
            adapter,
            "CutEnd@StockDeburrProfile",
            '"FinishedOverall@StockTrimProfile" - "StockEyeTop@StockTrimProfile"',
        )
    force_rebuild(adapter)
    solid_bodies = bodies(adapter)
    if len(solid_bodies) != 1:
        raise RuntimeError("stock trim must leave one solid anchor")
    body = _early_bound(solid_bodies[0], "IBody2")
    extent = body.GetExtremePoint(0, -1, 0)
    if not extent[0] or abs(extent[2] * 1000 - y) > 1e-6:
        raise RuntimeError(f"trimmed shank end {extent} does not match Y={y} mm")
    _telemetry.event(
        "stock.trimmed",
        length_mm=cut.shank_length_mm,
        removed_mm=cut.removed_length_mm,
        end_y_mm=y,
    )


def gate_and_save(adapter, part_no: str, truth: dict) -> dict:
    """Run the vendor ground-truth gates, save the replica + report + renders,
    then render the vendor part beside it.  Raises on any gate failure
    (after saving, so the failed model is on disk to inspect)."""
    v_mass = truth["mass"]
    v_vol = float(v_mass["volume_mm3"])
    v_surf = float(v_mass["surface_area_mm2"])
    v_com = [float(x) for x in v_mass["com_mm"]]
    v_faces = vendor_face_areas(truth)

    props = mass_properties(adapter)
    areas = face_areas(adapter)
    replica = OUT_DIR / f"{part_no}-replica.SLDPRT"
    report_path = OUT_DIR / f"{part_no}-replica-report.json"

    vol_tol = max(0.02, v_vol * 2e-4)
    surf_tol = max(0.10, v_surf * 5e-4)
    exact_multiset = len(v_faces) <= FACE_MULTISET_LIMIT

    # Map vendor-frame COM into the replica frame using the builder's
    # adapter._mcm_com_map callback when provided.
    com_map = getattr(adapter, "_mcm_com_map", None)
    exp_com = com_map(v_com) if com_map else v_com

    deltas = (
        [round(a - b, 4) for a, b in zip(areas, v_faces)]
        if len(areas) == len(v_faces)
        else None
    )
    top_k = sorted(areas)[-FACE_TOP_K:]
    v_top_k = sorted(v_faces)[-FACE_TOP_K:]
    report = {
        "part_no": part_no,
        "replica": str(replica),
        "vendor": str(MCMASTER_DIR / f"{part_no}.SLDPRT"),
        "volume_mm3": props["volume_mm3"],
        "vendor_volume_mm3": v_vol,
        "volume_delta": round(props["volume_mm3"] - v_vol, 4),
        "surface_mm2": props["surface_mm2"],
        "vendor_surface_mm2": v_surf,
        "surface_delta": round(props["surface_mm2"] - v_surf, 4),
        "com_mm": props["com_mm"],
        "vendor_com_mm": v_com,
        "expected_com_mm": exp_com,
        "face_count": len(areas),
        "vendor_face_count": len(v_faces),
        "face_gate": "multiset" if exact_multiset else f"count+top{FACE_TOP_K}",
        "face_areas": areas if exact_multiset else top_k,
        "vendor_face_areas": v_faces if exact_multiset else v_top_k,
        "face_area_deltas": deltas if exact_multiset else None,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    _telemetry.info(f"report -> {report_path}")

    problems = []
    mass_problems = []
    if abs(report["volume_delta"]) > vol_tol:
        mass_problems.append(
            f"volume delta {report['volume_delta']:+.4f} mm^3 (tol {vol_tol:.4f})"
        )
    if abs(report["surface_delta"]) > surf_tol:
        mass_problems.append(
            f"surface delta {report['surface_delta']:+.4f} mm^2 (tol {surf_tol:.4f})"
        )
    problems.extend(mass_problems)
    if len(areas) != len(v_faces):
        problems.append(f"face count {len(areas)} != vendor {len(v_faces)}")
    elif exact_multiset:
        face_tol = max(0.06, max(v_faces) * 1e-3)
        worst = max(abs(d) for d in deltas)
        if worst > face_tol:
            problems.append(f"face area max delta {worst:.4f} (tol {face_tol:.4f})")
    else:
        face_tol = max(0.06, max(v_faces) * 1e-3)
        worst = max(abs(a - b) for a, b in zip(top_k, v_top_k, strict=True))
        if worst > face_tol:
            problems.append(
                f"top-{FACE_TOP_K} face area max delta {worst:.4f} (tol {face_tol:.4f})"
            )
    com = props["com_mm"]
    if com and exp_com and any(abs(a - b) > 0.02 for a, b in zip(com, exp_com)):
        problems.append(f"COM {com} != expected {exp_com}")

    # Save before failing so the model remains on disk for inspection.
    check(f"save -> {replica}", adapter.save_file(str(replica.resolve())))
    artefacts = {"part": str(replica), "report": str(report_path)}
    artefacts.update(export_views(adapter, f"{part_no}-replica"))

    # Some vendor bodies have an IMassProperty integration artifact where
    # stored mass properties disagree with their own face-area sum (92865A585:
    # mpsurf 1680.39 vs facesum 1679.83 and a +0.58 mm^3 offset that survives
    # full rebuild on SW2026). When only volume/surface fail and vendor truth
    # is self-inconsistent past surface tolerance, arbitrate via STL + trimesh
    # (92865A585 agrees to 1e-4 mm^3).
    vendor_selfincons = abs(sum(v_faces) - v_surf)
    if (
        mass_problems
        and len(mass_problems) == len(problems)
        and vendor_selfincons > max(0.10, v_surf * 1e-4)
    ):
        _telemetry.warn(
            f"{part_no}: vendor mass block self-inconsistent by "
            f"{vendor_selfincons:.4f} mm^2 -- arbitrating via STL"
        )
        import trimesh

        rep_stl = OUT_DIR / f"{part_no}-replica.stl"
        ven_stl = OUT_DIR / f"{part_no}-vendor.stl"
        # Re-open each part cleanly before STL export; exporting the live
        # session doc produced a truncated mesh from stale selection state.
        close_all(adapter)
        for src, dst in (
            (replica, rep_stl),
            (MCMASTER_DIR / f"{part_no}.SLDPRT", ven_stl),
        ):
            check(f"open for STL {src.name}", adapter.open_model(str(src)))
            m = _early_bound(adapter.currentModel, "IModelDoc2")
            m.ClearSelection2(True)
            if m.SaveAs3(str(dst), 0, 2) not in (0, True):
                _telemetry.warn(f"STL export returned non-zero for {src.name}")
            close_all(adapter)
        mr = trimesh.load(str(rep_stl))
        mv = trimesh.load(str(ven_stl))
        stl_dv = float(mr.volume - mv.volume)
        stl_da = float(mr.area - mv.area)
        report["stl_volume_mm3"] = round(float(mr.volume), 4)
        report["stl_vendor_volume_mm3"] = round(float(mv.volume), 4)
        report["stl_volume_delta"] = round(stl_dv, 4)
        report["stl_area_delta"] = round(stl_da, 4)
        report["vendor_mass_selfinconsistency_mm2"] = round(vendor_selfincons, 4)
        if abs(stl_dv) <= vol_tol and abs(stl_da) <= surf_tol:
            report["face_gate"] += "+stl-arbitrated"
            _telemetry.warn(
                f"{part_no}: STL arbitration PASSED "
                f"(dv {stl_dv:+.4f} mm^3, da {stl_da:+.4f} mm^2) -- "
                f"vendor mass block overruled"
            )
            problems = [p for p in problems if p not in mass_problems]
        else:
            problems.append(
                f"STL arbitration failed too: dv {stl_dv:+.4f}, da {stl_da:+.4f}"
            )
        report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    if problems:
        raise RuntimeError(
            f"{part_no} replica differs from vendor: " + "; ".join(problems)
        )
    _telemetry.success(
        f"{part_no} replica matches vendor: volume {props['volume_mm3']:.4f} "
        f"mm^3 (vendor {v_vol}), {len(areas)} faces "
        f"[{report['face_gate']} gate]"
    )
    return artefacts


def close_all(adapter):
    """Discard every open document without saving."""
    closed = adapter._attempt(
        lambda: adapter.swApp.CloseAllDocuments(True), default=False
    )
    if not closed:
        raise RuntimeError("CloseAllDocuments failed")
    adapter.currentModel = None


def render_vendor(adapter, part_no: str) -> dict[str, str]:
    """Open the vendor part read-only for the eyeball pair, render, close."""
    vendor = MCMASTER_DIR / f"{part_no}.SLDPRT"
    check(f"open vendor {part_no}", adapter.open_model(str(vendor)))
    out = {
        f"vendor_{k}": p
        for k, p in (export_views(adapter, f"{part_no}-vendor")).items()
    }
    close_all(adapter)
    return out


def run_replica(adapter, part_no: str, builder) -> dict[str, str]:
    """One part end to end: create -> build -> gate/save -> render pair."""
    truth = vendor_truth(part_no)
    artefacts: dict[str, str] = {}
    with _telemetry.span("replica.build", label=part_no):
        check(f"create_part {part_no}", adapter.create_part())
        assert_seat_sketch_baseline(adapter, part_no)
        builder(adapter, truth)
        artefacts.update(gate_and_save(adapter, part_no, truth))
        close_all(adapter)
        artefacts.update(render_vendor(adapter, part_no))
    return artefacts


def replica_main(part_no: str, builder) -> int:
    """`__main__` body for a single-part replica script."""
    from _session import run_build

    def build(adapter) -> dict[str, str]:
        return run_replica(adapter, part_no, builder)

    return run_build(build)
