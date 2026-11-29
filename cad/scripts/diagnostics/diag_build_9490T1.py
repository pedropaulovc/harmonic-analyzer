r"""McMaster 9490T1: #10-24 routing eyebolt (counter-spring lower anchor).

Native rebuild from ``cad/out/reports/mcmaster-9490T1-dump.json`` without
importing vendor CAD.

Vendor feature tree::

    Sketch1         master layout (Wire OD / Thread OD 4.826, Eye Dia
                    7.9375, Thread Lg. 58.7375, bend 4.7625)
    Sketch2 ->      shank OD 4.826 over threaded length
    Boss-Extrude1   (-67.53225 .. -8.79475)
    Sketch3 ->      pitch 1.0583333, 56.5 revs, start 90 deg, height
    Helix/Spiral1   "Pitch + Thread Lg." = 59.795833
    Sketch4         UN cutter: 60 deg V, P/8 root flat, 15P/16 cap, centered
                    7P/16 below end face
    Cut-Sweep1      thread groove
    Sketch5 ->      45 deg deburr off shank free end: circle r 1.611024,
    Cut-Extrude1    draft 45 deg, through all, side flipped
    Sketch6         wire profile: circle OD 4.826 at shank top
    Sketch7         wire centerline: bend arc R2.869189 -> eye arc R6.38175
    Sweep1          wire as second body
    Combine1        add (2 bodies -> 1)
    Dome1           wire tip, height "Thread OD / 2" = 2.413
    SketchX         cosmetic thread callout (no solid geometry)

Dimensions come from :mod:`stock_anchor_geom`, reproducing Sketch4's four
corners ((2.470284, -67.499177), (1.725592, -67.929125),
(1.725592, -68.061417), (2.470284, -68.491365)) and Sketch7's two arcs.
Authored in the vendor frame (``_mcm_com_map = None``): eye centered on the
origin in model XY (Front plane), shank along -Y, wire tip at +X.

Three feature-order deviations from the vendor tree (identical final solid):

1. Deburr via a Chamfer feature before the thread groove instead of after, so
   the shank end edge is one full circle rather than three arcs. Overlap is
   2.601966 mm^3 (:func:`stock_anchor_geom.end_chamfer_groove_overlap_mm3`).
2. Sweep1 uses ``CircularProfile = True`` and ``Merge = True`` instead of
   Sketch6 + separate body + Combine1.
3. Boss-Extrude1 uses ``swStartOffset`` + blind depth between the two vendor
   stations instead of a layout-driven end condition.

Analytic volume cross-check: shank 1074.4346 - end chamfer 4.3355 - groove
(273.3831 - 2.6020 overlap) + wire tube 586.1823 (Weyl, path 32.045586) + dome
29.4260 (r 2.413 hemisphere) = 1414.9262 vs vendor 1414.8951 mm^3 (+0.0022 %).
The ten dump faces sum to 1871.2849 mm^2, matching vendor surface area.

Production shortening runs after the full stock solid is built: an axial trim
and revolved 45-deg deburr preserve the factory thread phase (both trim
sketches run under ``no_sketch_inference`` so they cannot snap to nearby
thread edges). ``truth`` is accepted for :func:`diag_mcmaster_lib.run_replica`
and unused during building.

Run standalone (SolidWorks open)::

    uv run python cad/scripts/diagnostics/diag_build_9490T1.py

Part of the McMaster replica fleet (see ``diag_build_mcmaster.py``).
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from _stock_recipe import stock_recipe  # noqa: E402

import _telemetry  # noqa: E402
if __package__:
    from . import _script_paths  # noqa: F401
else:
    import _script_paths  # noqa: F401
from _check import check  # noqa: E402
from _com import _early_bound  # noqa: E402
from _extrude import extrude_at_offset  # noqa: E402
from _feature_tree import name_last_feature  # noqa: E402
from _part_checks import volume_check  # noqa: E402
from _sketch import add_line_chain  # noqa: E402
from _sketch_circle import define_circle  # noqa: E402
from stock_anchor_geom import (  # noqa: E402
    ANCHOR_9490T1,
    PathArc,
    end_chamfer_groove_overlap_mm3,
    eye_path_mm,
    thread_cutter_profile_mm,
    thread_groove_volume_per_mm_mm3,
    trim,
)
from diagnostics.diag_mcmaster_lib import (  # noqa: E402
    bodies,
    insert_helix,
    no_sketch_inference,
    offset_plane,
    replica_main,
    trim_factory_shank,
)

A = ANCHOR_9490T1

# swconst values read off this install's swconst.tlb (SW 3DEXPERIENCE R2026x).
SW_FM_SWEEP = 17  # swFeatureNameID_e.swFmSweep
SW_FM_SWEEP_CUT = 18  # swFeatureNameID_e.swFmSweepCut
SW_TWIST_FOLLOW_PATH = 0  # swTwistControlType_e.swTwistControlFollowPath
SW_TANGENCY_NONE = 0  # swTangencyType_e.swTangencyNone
SW_PATH_ALIGN_NONE = 0  # 9490T1 PathAlignmentType read-back (not 10)

PART_FACES = 10  # thread land, root, 2 flanks, chamfer cone, end disc,
# shank-top seam (groove bite at y=-8.79475), eye torus, bend torus, and wire
# tip cap (replaced 1-for-1 by Dome1).


# --------------------------------------------------------------------------
# COM helpers (part-specific read-back option sets)
# --------------------------------------------------------------------------
def _sweep_wire(adapter, path: str, feature_name: str) -> None:
    """Vendor Sweep1 + Combine1: circular wire sweep along ``path``.

    Matches 9490T1 Sweep1 read-back options, using ``CircularProfile=True``
    (replaces Sketch6) and ``Merge=True`` (replaces Combine1).
    """
    from solidworks_mcp.adapters.solidworks.features import _select_named_feature

    model = adapter.currentModel
    fm = _early_bound(model.FeatureManager, "IFeatureManager")
    data = _early_bound(fm.CreateDefinition(SW_FM_SWEEP), "ISweepFeatureData")
    model.ClearSelection2(True)
    if not _select_named_feature(adapter, path, 4, False):
        raise RuntimeError(f"cannot select sweep path {path!r} (mark 4)")
    data.TangentPropagation = False
    data.AlignWithEndFaces = False
    data.TwistControlType = SW_TWIST_FOLLOW_PATH
    data.MaintainTangency = False
    data.AdvancedSmoothing = False
    data.StartTangencyType = SW_TANGENCY_NONE
    data.EndTangencyType = SW_TANGENCY_NONE
    data.PathAlignmentType = SW_PATH_ALIGN_NONE
    data.Direction = -1
    data.ThinFeature = False
    data.Merge = True
    data.FeatureScope = True
    data.AutoSelect = True
    data.MergeSmoothFaces = True
    data.CircularProfile = True
    data.CircularProfileDiameter = A.wire_dia_mm / 1000.0
    with _telemetry.span("feature.sweep_wire", label=feature_name):
        swept = fm.CreateFeature(data)
    model.ClearSelection2(True)
    if swept is None:
        raise RuntimeError(f"CreateFeature (sweep) returned None for {feature_name}")
    name_last_feature(adapter, feature_name)


def _thread_sweep_cut(adapter, profile: str, path: str, feature_name: str) -> None:
    """Vendor Cut-Sweep1 with 9490T1 options (PathAlignmentType 0, tangency 0/0).

    Uses ``CreateDefinition(swFmSweepCut)`` instead of ``InsertCutSwept5``
    (which under-removes ~0.4% groove volume, failing the 0.02% gate) and
    cannot reuse ``thread_sweep_cut_modern`` (which hardcodes 94025A150's
    PathAlignmentType 10 / tangency 1/1).
    """
    from solidworks_mcp.adapters.solidworks.features import _select_named_feature

    model = adapter.currentModel
    fm = _early_bound(model.FeatureManager, "IFeatureManager")
    data = _early_bound(fm.CreateDefinition(SW_FM_SWEEP_CUT), "ISweepFeatureData")
    model.ClearSelection2(True)
    if not _select_named_feature(adapter, profile, 1, False):
        raise RuntimeError(f"cannot select sweep profile {profile!r} (mark 1)")
    if not _select_named_feature(adapter, path, 4, True):
        raise RuntimeError(f"cannot select sweep path {path!r} (mark 4)")
    data.AlignWithEndFaces = True
    data.TwistControlType = SW_TWIST_FOLLOW_PATH
    data.PathAlignmentType = SW_PATH_ALIGN_NONE
    data.Direction = -1
    data.MergeSmoothFaces = True
    data.MaintainTangency = False
    data.AdvancedSmoothing = False
    data.StartTangencyType = SW_TANGENCY_NONE
    data.EndTangencyType = SW_TANGENCY_NONE
    data.AutoSelect = True
    with _telemetry.span("feature.thread_sweep_cut", label=feature_name):
        swept = fm.CreateFeature(data)
    model.ClearSelection2(True)
    if swept is None:
        raise RuntimeError(
            f"CreateFeature (sweep cut) returned None for {feature_name}"
        )
    name_last_feature(adapter, feature_name)


def _sketch_manager(adapter):
    """The generated ``ISketchManager`` wrapper for raw sketch calls.

    ``CreateArc``'s ten arguments end in a COM ``short`` (Direction); the
    generated wrapper invokes the DISPID with the type library's own signature
    instead of guessing a variant for it, which is the route
    ``diag_build_9432K31`` proved.  ``_early_bound`` raises rather than handing
    back a raw dispatch, so a wrapper that needs regenerating fails here and
    not inside SolidWorks.
    """
    return _early_bound(adapter.currentModel.SketchManager, "ISketchManager")


def _select_face_mark1(adapter, point_mm: list[float], tol_mm: float = 0.05) -> None:
    """Select the face closest to ``point_mm`` with selection mark 1 (for ``InsertDome``).

    Matches ``_select_faces_geometric`` using ``IFace2.GetClosestPointOn``,
    except selecting with mark 1 instead of mark 0.
    """
    import _com
    from solidworks_mcp.adapters.solidworks.features import _all_body_faces

    px, py, pz = (c / 1000.0 for c in point_mm)
    tol_m = tol_mm / 1000.0
    best, best_d = None, tol_m
    for face in _all_body_faces(adapter):
        near = adapter._attempt(
            lambda f=face: list(
                _com._com_invoke(f, "IFace2", "GetClosestPointOn", px, py, pz)
            ),
            default=None,
        )
        if not near or len(near) < 3:
            continue
        d = math.dist(near[:3], (px, py, pz))
        if d < best_d:
            best, best_d = face, d
    if best is None:
        raise RuntimeError(
            f"no face within {tol_mm} mm of {point_mm} to put the dome on"
        )
    adapter.currentModel.ClearSelection2(True)
    entity = _com._bind(best, "IEntity")
    if not adapter._attempt(lambda e=entity: e.Select2(False, 1), default=False):
        raise RuntimeError(f"cannot select dome face at {point_mm} (mark 1)")


# --------------------------------------------------------------------------
# features
# --------------------------------------------------------------------------
def _wire_path(adapter, feature_name: str) -> None:
    """Vendor Sketch7: eye arc R6.38175 and bend arc R2.869189 on Front.

    Front-plane sketch coordinates match model (x, y). Drawn tip-first per
    :func:`stock_anchor_geom.eye_path_mm` using 10-arg ``CreateArc`` under
    ``AddToDB = True``.
    """
    check("create_sketch wire path", adapter.create_sketch("Front"))
    sk = _sketch_manager(adapter)
    prev_db = bool(sk.AddToDB)
    sk.AddToDB = True
    try:
        for segment in eye_path_mm(A):
            if not isinstance(segment, PathArc):
                raise RuntimeError(f"9490T1 wire path is all arcs, got {segment!r}")
            arc = sk.CreateArc(
                segment.centre_mm[0] / 1000.0,
                segment.centre_mm[1] / 1000.0,
                0.0,
                segment.start_mm[0] / 1000.0,
                segment.start_mm[1] / 1000.0,
                0.0,
                segment.end_mm[0] / 1000.0,
                segment.end_mm[1] / 1000.0,
                0.0,
                1 if segment.ccw else -1,
            )
            if arc is None:
                raise RuntimeError(
                    f"wire path: CreateArc failed for {segment.start_mm} -> "
                    f"{segment.end_mm}"
                )
    finally:
        sk.AddToDB = prev_db
    check("exit_sketch wire path", adapter.exit_sketch())
    name_last_feature(adapter, feature_name)


def _thread(adapter) -> None:
    """Build the factory Sketch3 + Helix/Spiral1 + Sketch4 + Cut-Sweep1.

    The datum, helix and cutter use only the stock anchor's dimensions.
    Production shortening happens later as a physical cut of this solid.
    """
    offset_plane(adapter, "ThreadDatum", A.shank_end_y_mm)
    check("create_sketch helix seed", adapter.create_sketch("ThreadDatum"))
    with no_sketch_inference(adapter):
        seed = _sketch_manager(adapter).CreateCircleByRadius(
            0.0, 0.0, 0.0, A.thread_major_radius_mm / 1000.0
        )
        if seed is None:
            raise RuntimeError("helix seed circle failed")
    # InsertHelix consumes the active sketch. In this Top-offset frame,
    # clockwise=False and reversed_dir=False match the supplier helix (pi/2
    # starts on +X; helix samples and cutter corners match within 1e-12 mm).
    insert_helix(
        adapter,
        A.thread_pitch_mm,
        A.thread_helix_revolutions,
        clockwise=False,
        reversed_dir=False,
        start_angle_rad=math.pi / 2.0,
        feature_name="ThreadHelix",
    )

    check("create_sketch cutter", adapter.create_sketch("Front"))
    add_line_chain(adapter, [list(p) for p in thread_cutter_profile_mm(A)])
    check("exit_sketch cutter", adapter.exit_sketch())
    name_last_feature(adapter, "ThreadCutter")
    _thread_sweep_cut(adapter, "ThreadCutter", "ThreadHelix", "ThreadGroove")


def _face_counts(adapter) -> list[int]:
    """Face count of every solid body, in body order."""
    return [
        len(list(_early_bound(body, "IBody2").GetFaces() or []))
        for body in bodies(adapter)
    ]


# --------------------------------------------------------------------------
# builder
# --------------------------------------------------------------------------
@stock_recipe("9490T1", threaded=True)
def build_9490T1(adapter, truth=None, *, shank_length_mm: float | None = None):
    """Build 9490T1 into the current (empty) part.  Never opens or saves.

    ``shank_length_mm=None`` reproduces the vendor part exactly (58.7375 mm).
    A shorter length physically trims that complete solid and restores its
    end deburr; it never re-seeds or rotates the factory thread.
    """
    requested_cut = trim(A, shank_length_mm)
    _telemetry.info(
        f"9490T1: {A.thread_size} shank {A.shank_length_mm} mm "
        f"(OD {A.thread_major_dia_mm} from y={A.shank_end_y_mm}), wire "
        f"{A.wire_dia_mm} on eye R{A.eye_mean_radius_mm}, helix "
        f"{A.thread_helix_height_mm:.5f} mm x {A.thread_helix_revolutions:g} "
        f"revs at pitch {A.thread_pitch_mm}, dome {A.dome_height_mm}"
    )

    with no_sketch_inference(adapter):
        # --- shank (vendor Sketch2 + Boss-Extrude1) ------------------------
        check("create_sketch shank", adapter.create_sketch("Top"))
        define_circle(adapter, 0.0, 0.0, A.thread_major_radius_mm, "shank")
        check("exit_sketch shank", adapter.exit_sketch())
        name_last_feature(adapter, "ShankProfile")
        extrude_at_offset(adapter, A.shank_length_mm, A.shank_end_y_mm)
        name_last_feature(adapter, "Shank")
        shank_v = math.pi * A.thread_major_radius_mm**2 * A.shank_length_mm
        volume = volume_check(adapter, "shank", shank_v, 0.002 * shank_v)

    # --- deburr (vendor Sketch5 + Cut-Extrude1, brought forward) -----------
    check(
        "chamfer shank end",
        adapter.add_chamfer(
            A.end_chamfer_mm,
            [[A.thread_major_radius_mm, A.shank_end_y_mm, 0.0]],
        ),
    )
    name_last_feature(adapter, "EndChamfer")
    chamfer_v = (
        math.pi
        * A.end_chamfer_mm**2
        * (A.thread_major_radius_mm - A.end_chamfer_mm / 3.0)
    )
    volume = volume_check(
        adapter, "end chamfer", volume - chamfer_v, 0.02 * chamfer_v
    )

    # --- thread (vendor Helix/Spiral1 + Sketch4 + Cut-Sweep1) --------------
    with no_sketch_inference(adapter):
        _thread(adapter)
    # Analytic check of the factory groove, net of the chamfer overlap.
    # The final stock gate below uses supplier truth; this estimate does not
    # supply mass properties for a physically trimmed production anchor.
    groove_v = A.shank_length_mm * thread_groove_volume_per_mm_mm3(
        A
    ) - end_chamfer_groove_overlap_mm3(A)
    volume = volume_check(
        adapter, "thread groove", volume - groove_v, 0.005 * groove_v
    )

    # --- wire (vendor Sketch7 + Sweep1 + Combine1) -------------------------
    with no_sketch_inference(adapter):
        _wire_path(adapter, "WirePath")
    _sweep_wire(adapter, "WirePath", "Wire")
    if len(bodies(adapter)) != 1:
        raise RuntimeError(
            f"wire sweep left {len(bodies(adapter))} bodies, expected 1 merged "
            "eyebolt (Merge=True stands in for the vendor's Combine1)"
        )
    # Weyl: tube volume = pi*r^2*L (both arcs have curvature 1/R = 0.157, 0.348
    # < 1/r = 0.414, so no self-overlap). The tube abuts the shank top at
    # y=-8.79475, leaving only the 4.6559 mm^2 groove bite.
    path_len = sum(
        segment.radius_mm * math.radians(segment.sweep_deg)
        for segment in eye_path_mm(A)
    )
    wire_v = math.pi * A.wire_radius_mm**2 * path_len
    volume = volume_check(adapter, "wire", volume + wire_v, 0.003 * wire_v)
    if _face_counts(adapter) != [PART_FACES]:
        raise RuntimeError(
            f"pre-dome bodies/faces {_face_counts(adapter)}, expected "
            f"[{PART_FACES}] (thread land, root, 2 flanks, chamfer cone, end "
            "disc, shank-top seam, eye, bend, tip cap)"
        )

    # --- dome (vendor Dome1) -----------------------------------------------
    # Height = wire radius on a circular cap: the vendor's own face list shows
    # the result is a sphere (36.5843 mm^2 = 2 pi r^2), so it adds a clean
    # hemisphere.  The cap's centre is the eye arc's own start point.
    _select_face_mark1(adapter, [A.eye_open_tip_mm[0], A.eye_open_tip_mm[1], 0.0])
    with _telemetry.span("feature.dome", label="Dome1"):
        adapter.currentModel.InsertDome(
            A.dome_height_mm / 1000.0,  # metres
            False,  # ReverseDir (cap normal already points outward)
            False,  # DoEllipticSurface (vendor read-back)
        )
    adapter.currentModel.ClearSelection2(True)
    name_last_feature(adapter, "Dome1")
    dome_v = (2.0 / 3.0) * math.pi * A.dome_height_mm**3
    volume_check(adapter, "dome", volume + dome_v, 0.01 * dome_v)

    # Prove the complete stock solid before applying a production modification.
    volume_check(
        adapter, "9490T1 (vendor part)", A.truth.volume_mm3, 0.0002 * A.truth.volume_mm3
    )
    if _face_counts(adapter) != [PART_FACES]:
        raise RuntimeError(
            f"finished bodies/faces {_face_counts(adapter)}, expected "
            f"[{PART_FACES}] (thread land, root, 2 flanks, chamfer cone, end "
            "disc, shank-top seam, eye, bend, dome)"
        )
    if requested_cut.removed_length_mm:
        trim_factory_shank(adapter, A, requested_cut)

    # The replica is authored in the vendor's own frame: no COM remap.
    adapter._mcm_com_map = None


if __name__ == "__main__":
    sys.exit(replica_main("9490T1", build_9490T1))
