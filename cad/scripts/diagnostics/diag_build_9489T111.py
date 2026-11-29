r"""McMaster 9489T111: #6-32 routing eyebolt with hex nut (channel-spring anchor).

Native rebuild from ``cad/out/reports/mcmaster-9489T111-dump.json`` without
importing vendor CAD.

Vendor feature tree::

    Sketch1         master layout (Wire OD 3.175, Eye Dia 6.35, OD 12.7,
                    Shank Lg. 19.05, Thread OD 3.5052, Thread Lg. 15.875)
    Boss-Extrude1   shank OD 3.5052, threaded length (-25.4 .. -9.525)
    Sketch8         wire centerline: eye arc R4.7625 -> bend arc R3.81
                    ("D1@Sketch8" = Shank Lg. * 0.2) -> straight neck
    Sweep1          circular profile 3.175 along Sketch8, merged
    Fillet1         wire tip round, "Thread OD / 4" = 0.8763
    Chamfer1        shank end 45 deg x "Thread OD * 0.13" = 0.455676
    Sketch9 ->      hex nut: across flats "Thread OD * 1.5" = 5.2578,
    Boss-Extrude2   height "Thread OD * 0.875" = 3.06705, seated
                    "Thread Lg. * 0.44" = 6.985 above shank end
    Sketch10 ->     nut corner chamfers (60 deg from axis) and bore
    Cut-Revolve1    chamfers ("Pitch / 8" = 0.099219 x 45 deg)
    Helix/Spiral1   pitch 0.79375, 21 revs, start 90 deg (height
                    "Pitch + Thread Lg." = 16.66875)
    Sketch4         UN cutter: 60 deg V, P/8 root flat, 15P/16 cap
    Cut-Sweep1      thread groove, scoped to bolt body
    SketchX         cosmetic thread callout (no solid geometry)

Dimensions come from :mod:`stock_anchor_geom`, reproducing Sketch4's four
corners ((1.795563, -25.375195), (1.237044, -25.697656),
(1.237044, -25.796875), (1.795563, -26.119336)) and Sketch10's six corners
(0.234804 mm cone depth). Authored in the vendor frame (``_mcm_com_map = None``):
eye centered on the origin in model XY, shank along -Y, wire tip at +X.

Two feature-order deviations from the vendor tree (identical final solids,
required because adapter sweep/revolve cuts use ``AutoSelect = True`` and
cannot scope to a single body):

1. Build the hex nut last, after cutting the thread groove. The cutter's top
   radius (1.795563) exceeds the nut's 1.7526 bore by 0.043 mm and would cut
   ~1.3 mm^3 of helical slivers into the nut if unscoped.
2. Cut the nut's two bore chamfers with a Chamfer feature (45 deg x 0.099219)
   instead of Cut-Revolve1's inner contour, which extends 0.0992 mm inside the
   bore and would ring-cut the shank unscoped. Corner chamfers keep Sketch10's
   outer contour (radius >= 2.6289, clear of the bolt).

Analytic volume cross-check: shank 153.1896 + wire tube 255.0248 (Weyl, path
32.211063) - tip fillet 1.4411 (Pappus) - end chamfer 1.0442 - groove
(41.0861 - 0.6939 overlap via :func:`stock_anchor_geom.end_chamfer_groove_overlap_mm3`)
= 365.3369 vs vendor 365.7780 mm^3 (-0.12 %, from runout into the 3.175 neck and
~0.12 mm^3 tip/bend overlap; 24M-sample Monte-Carlo wire union reads 254.90 vs
Weyl's 255.02). Nut: 43.83141 - 0.315560 - 0.110450 = 43.405397 vs vendor
43.405400 mm^3 (5e-8 relative).

Production installs use ``nut='omitted'`` and a shorter ``shank_length_mm``
(``spring_hook_spec``). Stock gates run on the complete bolt (365.7780 mm^3,
13 faces) before :func:`diag_mcmaster_lib.trim_factory_shank` trims the free
end so ``Shank Lg.`` and the bend radius stay stock; trimming with the nut
included is rejected. ``truth`` is accepted for
:func:`diag_mcmaster_lib.run_replica` and unused during building.

Run standalone (SolidWorks open)::

    uv run python cad\scripts\diagnostics\diag_build_9489T111.py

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
    ANCHOR_9489T111,
    PathArc,
    end_chamfer_groove_overlap_mm3,
    eye_path_mm,
    nut_corner_chamfer_contour_mm,
    nut_hex_profile_mm,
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

A = ANCHOR_9489T111

# swconst values read off this install's swconst.tlb (SW 3DEXPERIENCE R2026x).
SW_FM_SWEEP = 17  # swFeatureNameID_e.swFmSweep
SW_FM_SWEEP_CUT = 18  # swFeatureNameID_e.swFmSweepCut
SW_TWIST_FOLLOW_PATH = 0  # swTwistControlType_e.swTwistControlFollowPath
SW_TANGENCY_NONE = 0  # swTangencyType_e.swTangencyNone
SW_PATH_ALIGN_NONE = 0  # 9489T111 PathAlignmentType read-back (not 10)

NUT_CHOICES = ("included", "omitted")

BOLT_FACES = 13  # land, root, 2 flanks, groove wash, chamfer cone, end disc,
# neck annulus, wire cylinder, bend torus, eye torus, tip fillet, tip cap
NUT_FACES = 23  # 6 flats, 2 end rings, 12 corner cones, bore, 2 bore cones


# --------------------------------------------------------------------------
# COM helpers (part-specific read-back option sets)
# --------------------------------------------------------------------------
def _sweep_wire(adapter, path: str, feature_name: str) -> None:
    """Vendor Sweep1: circular wire sweep along ``path``.

    Matches 9489T111 Sweep1 read-back options, using ``CircularProfile=True``
    (avoids a normal plane) and ``Merge=True`` (vendor ships one merged bolt).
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
    """Vendor Cut-Sweep1 with 9489T111 options (PathAlignmentType 0, tangency 0/0).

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


# --------------------------------------------------------------------------
# features
# --------------------------------------------------------------------------
def _wire_path(adapter, feature_name: str) -> None:
    """Vendor Sketch8: eye arc, bend arc, and straight neck on Front.

    Front-plane sketch coordinates match model (x, y). ``CreateArc`` takes ten
    arguments (center, start, end in meters, plus +1 CCW / -1 CW) and runs
    under ``AddToDB = True``.
    """
    check("create_sketch wire path", adapter.create_sketch("Front"))
    sk = _sketch_manager(adapter)
    prev_db = bool(sk.AddToDB)
    sk.AddToDB = True
    try:
        for segment in eye_path_mm(A):
            if isinstance(segment, PathArc):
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
            else:
                add_line_chain(
                    adapter, [segment.start_mm, segment.end_mm], close=False
                )
    finally:
        sk.AddToDB = prev_db
    check("exit_sketch wire path", adapter.exit_sketch())
    name_last_feature(adapter, feature_name)


def _thread(adapter) -> None:
    """Vendor Helix/Spiral1 + Sketch4 + Cut-Sweep1."""
    offset_plane(adapter, "ThreadDatum", A.shank_end_y_mm)
    check("create_sketch helix seed", adapter.create_sketch("ThreadDatum"))
    with no_sketch_inference(adapter):
        seed = _sketch_manager(adapter).CreateCircleByRadius(
            0.0, 0.0, 0.0, A.thread_major_radius_mm / 1000.0
        )
        if seed is None:
            raise RuntimeError("helix seed circle failed")
    # InsertHelix consumes the active sketch. Because ThreadDatum is a negative
    # Top offset, its normal is flipped: clockwise=False produces a right-hand
    # thread and start_angle_rad=pi/2 starts on +X (verified on 91829A560 and
    # 93075A194).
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


def _hex_nut(adapter, bolt_volume: float) -> float:
    """Vendor Sketch9 + Boss-Extrude2 + Sketch10 + Cut-Revolve1 (built last, unmerged).

    ``merge_result=False`` keeps the captive nut a separate body where its bore
    meets the thread crest. ``bolt_volume`` isolates the nut's volume delta for
    checking.
    """
    from solidworks_mcp.adapters.base import RevolveParameters

    nut = A.nut
    check("create_sketch nut", adapter.create_sketch("Top"))
    add_line_chain(adapter, [list(p) for p in nut_hex_profile_mm(nut)])
    define_circle(adapter, 0.0, 0.0, nut.bore_radius_mm, "nut bore")
    check("exit_sketch nut", adapter.exit_sketch())
    name_last_feature(adapter, "NutProfile")
    extrude_at_offset(adapter, nut.height_mm, nut.seat_y_mm, merge_result=False)
    name_last_feature(adapter, "NutRing")
    if len(bodies(adapter)) != 2:
        raise RuntimeError(
            f"nut ring left {len(bodies(adapter))} bodies, expected 2 (bolt + nut)"
        )
    ring = (
        1.5 * math.sqrt(3.0) * nut.corner_radius_mm**2 - math.pi * nut.bore_radius_mm**2
    ) * nut.height_mm
    volume_check(adapter, "nut ring", bolt_volume + ring, 0.002 * ring)

    # Corner chamfers: Sketch10's outer contour verbatim (radius >= 2.6289,
    # where the bolt does not exist), revolved 360 deg about the shank axis.
    check("create_sketch nut corners", adapter.create_sketch("Front"))
    sk = _sketch_manager(adapter)
    with no_sketch_inference(adapter):
        axis = sk.CreateCenterLine(
            0.0, nut.seat_y_mm / 1000.0, 0.0, 0.0, nut.top_y_mm / 1000.0, 0.0
        )
        if axis is None:
            raise RuntimeError("nut corners: CreateCenterLine failed")
    add_line_chain(adapter, [list(p) for p in nut_corner_chamfer_contour_mm(nut)])
    check("exit_sketch nut corners", adapter.exit_sketch())
    name_last_feature(adapter, "NutCornerProfile")
    check(
        "revolve-cut nut corners",
        adapter.create_revolve(RevolveParameters(angle=360.0, is_cut=True)),
    )
    name_last_feature(adapter, "NutCornerChamfers")

    check(
        "chamfer nut bore",
        adapter.add_chamfer(
            nut.bore_chamfer_mm,
            [
                [nut.bore_radius_mm, nut.seat_y_mm, 0.0],
                [nut.bore_radius_mm, nut.top_y_mm, 0.0],
            ],
        ),
    )
    name_last_feature(adapter, "NutBoreChamfers")

    # The nut's own delta at the fleet gate's tolerance (0.02 %): hex ring
    # 43.83141 less the two 60 deg corner cones (0.315560) less the two 45 deg
    # bore chamfers (0.110450) = 43.405397 against the vendor's 43.405400.
    return volume_check(
        adapter,
        "nut (vendor body)",
        bolt_volume + nut.truth.volume_mm3,
        0.0002 * nut.truth.volume_mm3,
    )


# --------------------------------------------------------------------------
# builder
# --------------------------------------------------------------------------
@stock_recipe("9489T111", threaded=True)
def build_9489T111(
    adapter,
    truth=None,
    *,
    nut: str = "included",
    shank_length_mm: float | None = None,
):
    """Build 9489T111 into the current empty part without opening or saving.

    ``nut='included'`` builds bolt + captive hex nut; ``nut='omitted'`` builds
    the bolt only (as installed in the summing lever). ``shank_length_mm=None``
    keeps the 19.05 mm stock shank; a shorter length trims the stock solid and
    restores the end deburr without changing ``Shank Lg.`` or bend radius
    (requires ``nut='omitted'`` because the cut passes the nut seat).
    """
    if nut not in NUT_CHOICES:
        raise ValueError(f"nut must be one of {NUT_CHOICES}, got {nut!r}")
    requested_cut = trim(A, shank_length_mm)
    if requested_cut.removed_length_mm and nut != "omitted":
        raise ValueError(
            "9489T111 cannot be trimmed with the captive nut built: its seat "
            f"at y={A.nut.seat_y_mm} is past the cut at "
            f"y={requested_cut.shank_end_y_mm}"
        )
    _telemetry.info(
        f"9489T111: {A.thread_size} shank {A.shank_length_mm} mm "
        f"(OD {A.thread_major_dia_mm} x thread {A.thread_length_mm} from "
        f"y={A.shank_end_y_mm}), wire {A.wire_dia_mm} on eye R"
        f"{A.eye_mean_radius_mm}, helix {A.thread_helix_height_mm:.5f} mm x "
        f"{A.thread_helix_revolutions:g} revs at pitch {A.thread_pitch_mm}, "
        f"nut {nut}, finished shank {requested_cut.shank_length_mm} mm"
    )

    with no_sketch_inference(adapter):
        # --- shank (vendor Boss-Extrude1) ----------------------------------
        check("create_sketch shank", adapter.create_sketch("Top"))
        define_circle(adapter, 0.0, 0.0, A.thread_major_radius_mm, "shank")
        check("exit_sketch shank", adapter.exit_sketch())
        name_last_feature(adapter, "ShankProfile")
        extrude_at_offset(adapter, A.thread_length_mm, A.shank_end_y_mm)
        name_last_feature(adapter, "Shank")
        shank_v = math.pi * A.thread_major_radius_mm**2 * A.thread_length_mm
        volume = volume_check(adapter, "shank", shank_v, 0.002 * shank_v)

        # --- wire (vendor Sketch8 + Sweep1) --------------------------------
        _wire_path(adapter, "WirePath")

    _sweep_wire(adapter, "WirePath", "Wire")
    if len(bodies(adapter)) != 1:
        raise RuntimeError(
            f"wire sweep left {len(bodies(adapter))} bodies, expected 1 merged bolt"
        )
    # Weyl: tube volume = pi*r^2*L; wire abuts the shank top with no overlap.
    path_len = sum(
        segment.radius_mm * math.radians(segment.sweep_deg)
        if isinstance(segment, PathArc)
        else segment.length_mm
        for segment in eye_path_mm(A)
    )
    wire_v = math.pi * A.wire_radius_mm**2 * path_len
    volume = volume_check(adapter, "wire", volume + wire_v, 0.003 * wire_v)

    # --- tip round + end chamfer (vendor Fillet1, Chamfer1) ----------------
    # The tip cap is normal to the path, so its rim runs through the cap
    # centre offset by the wire radius along the eye axis (+Z).
    check(
        "fillet wire tip",
        adapter.add_fillet(
            A.tip_fillet_mm,
            [[A.eye_open_tip_mm[0], A.eye_open_tip_mm[1], A.wire_radius_mm]],
        ),
    )
    name_last_feature(adapter, "TipFillet")
    # Pappus about the wire axis: area R^2 (1 - pi/4) at the corner's centroid.
    r_w, r_f = A.wire_radius_mm, A.tip_fillet_mm
    fillet_v = (
        2.0
        * math.pi
        * (
            r_f * (2.0 * r_w * r_f - r_f * r_f) / 2.0
            - (math.pi * r_f * r_f / 4.0) * ((r_w - r_f) + 4.0 * r_f / (3.0 * math.pi))
        )
    )
    volume = volume_check(
        adapter, "tip fillet", volume - fillet_v, 0.05 * fillet_v
    )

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
    # Groove spans the threaded shank (y < -9.525) and runs out into the thinner
    # neck; subtract 0.6939 mm^3 already removed by the end chamfer. Per-mm
    # approximation over-removes ~1% at the runout; exact check follows below.
    groove_v = (
        A.thread_length_mm * thread_groove_volume_per_mm_mm3(A)
        + (A.thread_runout_y_mm - A.thread_start_y_mm)
        * thread_groove_volume_per_mm_mm3(A, clip_radius_mm=A.wire_radius_mm)
        - end_chamfer_groove_overlap_mm3(A)
    )
    volume = volume_check(
        adapter, "thread groove", volume - groove_v, 0.03 * groove_v
    )

    # The vendor's own bolt body, at the fleet gate's tolerance (0.02 %).
    bolt_truth = A.body_truth[0][1]
    volume = volume_check(
        adapter,
        "bolt (vendor body)",
        bolt_truth.volume_mm3,
        0.0002 * bolt_truth.volume_mm3,
    )
    if _face_counts(adapter) != [BOLT_FACES]:
        raise RuntimeError(
            f"bolt bodies/faces {_face_counts(adapter)}, expected [{BOLT_FACES}] "
            "(thread land, root, 2 flanks, groove wash, chamfer cone, end "
            "disc, neck annulus, wire, bend, eye, tip fillet, tip cap)"
        )

    # --- captive hex nut (vendor Sketch9..Cut-Revolve1, built last) --------
    if nut == "included":
        with no_sketch_inference(adapter):
            _hex_nut(adapter, volume)
        counts = sorted(_face_counts(adapter))
        if counts != sorted((BOLT_FACES, NUT_FACES)):
            raise RuntimeError(
                f"finished part has bodies/faces {counts}, expected "
                f"{sorted((BOLT_FACES, NUT_FACES))} (bolt + 6 flats, 2 end "
                "rings, 12 corner cones, bore, 2 bore cones)"
            )
        volume_check(
            adapter,
            "9489T111 (vendor part)",
            A.truth.volume_mm3,
            0.0002 * A.truth.volume_mm3,
        )
    else:
        _telemetry.info(
            "9489T111: nut omitted -- the anchor threads into the summing "
            f"lever, so only the bolt body ships ({bolt_truth.volume_mm3:.4f} "
            "mm^3, 13 faces)"
        )

    # Apply production trim after stock checks pass. trim_factory_shank checks
    # single-body status and extreme -Y; stock 13-face count does not apply
    # after trimming (same as 9490T1).
    if requested_cut.removed_length_mm:
        trim_factory_shank(adapter, A, requested_cut)

    # The replica is authored in the vendor's own frame: no COM remap.
    adapter._mcm_com_map = None


if __name__ == "__main__":
    sys.exit(replica_main("9489T111", build_9489T111))
