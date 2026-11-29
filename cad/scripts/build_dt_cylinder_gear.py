r"""Reproduction script: cylinder gear with integral eccentric cam (book ch. 13).

All 20 cylinder gears are identical (DIMENSIONS.md ch. 13: 120 teeth each,
derived from the k/80 gear law), so this is a single non-configured part (no
configurations). Its finite stock #2 tooth-space is the 55T reference,
translated radially to the physical 120T pitch radius at standard cutter
depth, not a conjugate N120 involute. ``build_stock_form_gear`` authors the
core's exact supported flank/root equations and volume oracle. The real
blank diameter and face width carry named native dimensions and neutral
drive equations; cam, alignment notch and bore are parametric too.

Features, in order:

1. Gear blank: disc at the finite-support-derived tip radius, face width .118
   in (2.9972 mm), extruded from the Front plane. The face width comes from
   the M6 axial-budget resolution (Appendix C #6): face/pitch = 0.38 measured
   on the p.22 stack macro x the 7.5 mm axial pitch (#290: snapped to .118).
2. One finite stock tooth gap, with translated reference involute flanks
   and an off-centre root arc, cut through and circular-patterned at the
   PHYSICAL 120 teeth. No unsupported upper-flank continuation.
3. Integral eccentric cam (book ch. 13, pp. 22-25): one of the 20 cams that
   convert each gear's rotation into the near-sinusoidal reciprocation of its
   connecting rod (displacement = ECCENTRICITY x sin(theta)). Disc OD 1.205 in,
   centre offset by the 8.64 mm eccentricity along the lobe axis, boss-extruded
   from the Front
   plane through the blank to the OVERALL thickness z = 0..7.62 (#743: the
   overall thickness is the station pitch, .300 in since the #1038 re-pitch,
   so the bank stacks cam face on back face and the cam fills the
   connecting-rod slot; the cam's own thickness, 4.6228, is a reference).
   The lobe stands up, on the notch side: the ch14 end views prove the rocker
   tips sit at the TOP of their stroke at notch-up/0-cranks, so lobe-up is the
   cos-mode home pose (the pre-ROM-fit build authored it -Y, 180 deg off). It
   is cut on the tooth space half a pitch clockwise of the +Y crest, away
   from the notch, so the drive train's half-pitch tooth-in-gap lock turns it
   vertical (owner ruling 2026-11-20 on #749, "B";
   ``dt_cylinder_gear_phase_band.CAM_LOBE_OFFSET_DEG``). The throw is
   MEASURED from the ch14 end-view ROM fit (tip half-amplitude 9.458 mm x
   127.37/139.5); the real machine drives the rod with a CUT TEMPLATE cam (the
   p.25 teardrop outline; Michelson 1898 closing note), modeled here as the
   kinematically-equivalent circular eccentric-and-strap -- the ring centre
   follows the same simple-harmonic orbit the template was cut to produce.
   (This is the former standalone ``build_eccentric_cam.py`` / ``eccentric-cam``
   part, MHA-029, now folded into the gear -- the cam was always integral.)
   Its root into the web face is modelled at R.004 MAX, which the MHA-CH-03
   ring's strap-bore chamfers clear (dt_cylinder_gear_cam_root_spec).
4. Alignment notch: .12 in deep saw KERF cut between two teeth (the p.23
   "notch" photo shows a thin kerf -- the real gears keep all 120 teeth, NOT
   a missing tooth). +Y (90 deg = 30*gamma) is a tooth crest at 120 T, so the
   kerf is seated in the adjacent root valley (90 deg + gamma/2); the flanking
   crests stay intact. "Notches aligned to top = cosine mode" (pp. 66-67).
   Gear face only, after the pattern so it is not replicated.
5. Plain reamed shaft bore .3760 in through gear + cam, on the gear axis. No keyway:
   gear k turns k/80 rev per crank turn (ch. 29 gear law), so the 20 gears
   all spin at DIFFERENT speeds and cannot be keyed to a common shaft --
   they run free on a stationary arbor (DIMENSIONS.md ch. 13, "M6.2 keyway
   refutation"). The legacy keyway was fiction and was removed in M6.2.

Every feature's volume delta is asserted against its actual geometry oracle,
except the notch kerf, whose ~2.2 mm^3 is below the mass-property noise of the
spline-toothed body: its floor and wall faces are read back against material
classified by that same finite repeated-tooth profile.

Dimensions: cad/DIMENSIONS.md "Chapter 13".

Layout: gear axis = Z through the origin, gear z = 0..FACE_WIDTH, cam
z = FACE_WIDTH..7.62, +Y a tooth crest, cam lobe half a pitch clockwise of it,
notch half a pitch counter-clockwise of it.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_dt_cylinder_gear.py
"""

from __future__ import annotations

import math
import sys

from _appearance import apply_material
from _document_units import apply_package_model_units
from _bore_axis import name_bore_axis
from _check import check
from _com import _flag, _early_bound, _read_member
from _dimensions import dump_dimensions, drive_dimension, name_dimensions, set_global
from _feature_tree import _feature_by_name, feature_name_by_type, name_last_feature
from _part_checks import report_mass_properties
from _part_properties import part_drawing_unit
from _rebuild import force_rebuild
from _session import run_build
from _sketch import (
    SketchDims,
    add_line_chain,
    anchor_point_to_origin,
    dimension_between,
    ensure_fully_defined,
    set_sketch_direct_db,
)
from _sketch_circle import define_circle
from _drawing_dimension_insert import add_angular_reference_dimension
from _drawing_precision import _named_dimension, apply_drawing_precision
from _drawing_marks import (
    apply_drawing_properties,
    clear_dimensions_for_drawing,
    mark_dimensions_for_drawing,
)
from _drawing_tolerances import (
    set_dimension_bilateral_tolerance,
    set_dimension_symmetric_angular_tolerance,
    set_dimension_symmetric_tolerance,
)
from _simplified_part import save_simplified_part
from _fit_deviations import deviations
from _gear import build_stock_form_gear, volume_check
from _part_pmi import author_part_pmi
from _single_limit_tolerance import set_single_limit
from dt_cylinder_gear_cam_root_spec import (
    CAM_ROOT_R_BAND,
    CAM_ROOT_R_MAX,
    CAM_ROOT_TOL_TYPE,
    CAM_ROOT_VOLUME_MM3,
    GEAR_DRAWING_DIMENSIONS,
    GEAR_DRAWING_PRECISION,
)
from dt_cylinder_gear_notes import GEAR_DATA
from dt_cylinder_gear_phase_band import (
    CAM_CENTER_XY,
    CAM_LOBE_OFFSET_DEG,
    CAM_NOTCH_PHASE_DEG,
    NOTCH_PHASE_TOLERANCE_DEG,
)
from dt_cylinder_gear_spec import (
    BORE_DIA as BORE_DIAMETER,
    CAM_DIA as CAM_DIAMETER,
    CAM_DIA_BAND,
    CAM_THICKNESS,
    CAM_ROOT_WEB_MIN_MM,
    ECCENTRICITY,
    ECCENTRICITY_TOLERANCE_MM,
    FACE_WIDTH,
    FACE_WIDTH_TOLERANCE_MM,
    NOTCH_CENTER_X,
    NOTCH_DEPTH,
    NOTCH_FLOOR_RADIUS,
    NOTCH_MEAN_RADIUS,
    NOTCH_PHASE_DEG,
    NOTCH_WIDTH,
    NOTCH_WIDTH_BAND,
    NOTCH_WIDTH_TOL_TYPE,
    PATTERN_NOTCH_REF_ANGLE_DEG,
    OUTSIDE_DIA,
    OUTSIDE_DIA_BAND,
    OVERALL_THICKNESS,
    OVERALL_THICKNESS_BAND,
    STOCK_FORM,
    SURFACE_FINISHES,
    TEETH,
    TOOTH_PATTERN_GAP_RAD,
    UNIT,
)

import _telemetry

PART_NAME = "dt-cylinder-gear"
MATERIAL = "Brass"  # ch. 13 text p.22: polished brass

# Shared geometry lives in dt_cylinder_gear_spec; assemblies consume it directly.
NOTCH_CLEARANCE = 1.5  # kerf overshoot past the OD so the cut always opens (geom)

BORE_RADIUS = BORE_DIAMETER / 2.0

RA_MM = OUTSIDE_DIA / 2.0
NOTCH_FLOOR = NOTCH_FLOOR_RADIUS
NOTCH_OUTER = RA_MM + NOTCH_CLEARANCE  # clearance past the OD so the cut always opens
# +Y is a tooth crest.  The spec owns the first-root-CCW kerf centre so the
# part and the drawing's phase/depth picks cannot drift.
NOTCH_X = NOTCH_CENTER_X

THROUGH_ALL = OVERALL_THICKNESS + 2.0  # bore cut depth


def is_solid(x: float, y: float) -> bool:
    """Material in the same finite stock-form profile the native gap uses."""
    return STOCK_FORM.contains_material(x, y, rotate_rad=math.pi / TEETH)


def notch_solid_area(step: float = 0.004) -> float:
    """Solid area (mm^2) of the toothed disc inside the kerf window.

    The kerf is the vertical slot ``x in [NOTCH_X +- W/2], y in [floor, outer]``
    seated in the +Y valley.  Count only material in the actual repeated
    stock-form profile; no ideal-root or fixed removed-area shortcut is used.
    """
    nx = max(2, round(NOTCH_WIDTH / step))
    ny = max(2, round((NOTCH_OUTER - NOTCH_FLOOR) / step))
    dx = NOTCH_WIDTH / nx
    dy = (NOTCH_OUTER - NOTCH_FLOOR) / ny
    hits = 0
    for i in range(nx):
        x = NOTCH_X - NOTCH_WIDTH / 2.0 + (i + 0.5) * dx
        for j in range(ny):
            y = NOTCH_FLOOR + (j + 0.5) * dy
            if is_solid(x, y):  # kerf in the +Y valley: window coords are global
                hits += 1
    return hits * dx * dy


def notch_wall_area(x: float, step: float = 0.001) -> float:
    """Solid area (mm^2) of one kerf wall: the material height at ``x`` from
    the floor up through the kerf window, times the face width."""
    ny = max(2, round((NOTCH_OUTER - NOTCH_FLOOR) / step))
    dy = (NOTCH_OUTER - NOTCH_FLOOR) / ny
    hits = sum(is_solid(x, NOTCH_FLOOR + (j + 0.5) * dy) for j in range(ny))
    return hits * dy * FACE_WIDTH


_KERF_PLANE_TOL_MM = 1e-4


def _notch_kerf_readback(adapter) -> dict[str, float]:
    """Read NotchKerf's own planar faces: floor and wall positions and areas.

    Probe 4 (7a12fb7f1): the cut is real (faces 484 -> 487, error (0, False),
    default-accuracy volume down 2.41) but a Higher-accuracy IMassProperty2
    read after it returned the pre-notch volume, and the default reading
    carries ~2.4 mm^3 of quadrature noise on the spline-toothed body, the
    kerf's own size. So the kerf is verified by B-rep geometry: one floor
    plane at y = NOTCH_FLOOR and one wall plane at each x = NOTCH_X -+ W/2.
    """
    model = _early_bound(adapter.currentModel, "IModelDoc2")
    raw = _early_bound(model, "IPartDoc").FeatureByName("NotchKerf")
    if raw is None:
        raise RuntimeError("notch: NotchKerf feature is missing")
    feature = _early_bound(raw, "IFeature")
    error = feature.GetErrorCode2()
    if not isinstance(error, (list, tuple)) or len(error) < 2 or int(error[0] or 0):
        raise RuntimeError(f"notch: NotchKerf error state {error!r}")
    sides = {
        "floor": (1, NOTCH_FLOOR),
        "west wall": (0, NOTCH_X - NOTCH_WIDTH / 2.0),
        "east wall": (0, NOTCH_X + NOTCH_WIDTH / 2.0),
    }
    areas = dict.fromkeys(sides, 0.0)
    for raw_face in feature.GetFaces() or ():
        face = _early_bound(raw_face, "IFace2")
        surface = _early_bound(face.GetSurface(), "ISurface")
        if surface is None or not surface.IsPlane():
            raise RuntimeError("notch: NotchKerf has a non-planar face")
        values = tuple(float(value) for value in surface.PlaneParams)
        if len(values) != 6 or not all(math.isfinite(value) for value in values):
            raise RuntimeError(f"notch: invalid NotchKerf plane parameters {values}")
        normal, root = values[:3], [value * 1000.0 for value in values[3:]]
        for side, (axis, position) in sides.items():
            if abs(abs(normal[axis]) - 1.0) < 1e-9 and abs(root[axis] - position) < _KERF_PLANE_TOL_MM:
                areas[side] += float(face.GetArea()) * 1e6
                break
        else:
            raise RuntimeError(f"notch: unexpected NotchKerf plane {values}")
    return areas


def _body_state(adapter, feature_name: str | None = None) -> str:
    """Body/face count and, if named, the feature's swFeatureError_e state."""
    model = _early_bound(adapter.currentModel, "IModelDoc2")
    part = _early_bound(model, "IPartDoc")
    bodies = tuple(part.GetBodies2(0, False) or ())
    faces = sum(int(_early_bound(b, "IBody2").GetFaceCount()) for b in bodies)
    state = f"bodies {len(bodies)}, faces {faces}"
    if feature_name is not None:
        raw = part.FeatureByName(feature_name)
        if raw is None:
            return f"{state}, {feature_name} missing"
        error = _early_bound(raw, "IFeature").GetErrorCode2()
        state += f", {feature_name} error {error!r}"
    return state


def _notch_width_max_limit(adapter) -> None:
    """NotchWidth as the single limit ".016 MAX" (dt_cylinder_gear_spec.
    NOTCH_WIDTH): swTolMAX prints the nominal then MAX, so the modelled kerf
    IS the limit; the deviations stay on the native tolerance as the model's
    record of the band (build_ch_fulcrum_keeper._single_limit's recipe)."""
    label = "NotchWidth@NotchProfile"
    _, dimension = _named_dimension(adapter, "NotchProfile", "NotchWidth")
    value = float(dimension.SystemValue)
    if not math.isclose(value, NOTCH_WIDTH / 1000.0, abs_tol=1e-9):
        raise RuntimeError(
            f"{label}: nominal {value * 1000.0:.7f} is not the limit {NOTCH_WIDTH}"
        )
    lower, upper = deviations(NOTCH_WIDTH_BAND)
    tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
    tolerance.Type = NOTCH_WIDTH_TOL_TYPE
    if not tolerance.SetValues(lower / 1000.0, upper / 1000.0):
        raise RuntimeError(f"{label}: SetValues rejected {lower:+g}/{upper:+g} mm")
    if (
        int(tolerance.Type) != NOTCH_WIDTH_TOL_TYPE
        or not math.isclose(
            float(tolerance.GetMinValue()), lower / 1000.0, abs_tol=1e-12
        )
        or not math.isclose(
            float(tolerance.GetMaxValue()), upper / 1000.0, abs_tol=1e-12
        )
    ):
        raise RuntimeError(f"{label}: single-limit tolerance readback changed")
    _telemetry.success(f"{label}: single limit {NOTCH_WIDTH:g} MAX")


def _ref_axis_start_mm(adapter, axis_name: str) -> list[float] | None:
    """Start point (mm) of a named reference axis via IRefAxis.GetRefAxisParams."""
    model = adapter.currentModel
    feat = _read_member(model, "FirstFeature")
    for _ in range(50000):
        if feat is None:
            return None
        _flag(feat, "IFeature")
        if str(_read_member(feat, "Name")) == axis_name:
            axis = adapter._attempt(
                lambda f=feat: f.GetSpecificFeature2(), default=None
            )
            if axis is None:
                return None
            _flag(axis, "IRefAxis")
            p = adapter._attempt(lambda a=axis: a.GetRefAxisParams(), default=None)
            if p is None:
                return None
            return [float(p[0]) * 1000.0, float(p[1]) * 1000.0, float(p[2]) * 1000.0]
        feat = _read_member(feat, "GetNextFeature")
    return None


def _name_lobe_axis(adapter) -> str:
    """Named reference axis through the eccentric cam-lobe centre
    (``CAM_CENTER_XY``), along Z, for the motion study's cam->rod coupling.

    The Henrici cam coupling (artifact B) makes each connecting-rod ring
    (Axis1@connecting-rod) coaxial with its drive-train cylinder-gear lobe. A
    face-based concentric on this geared part is catastrophic (walking ~thousands
    of tooth faces) and the lobe face will not select through the nested,
    flexible sub. A *named* axis is fast, mirror-agnostic and selects by name --
    the same pattern the bore axis already uses. The offset-plane signs for
    "Right Plane + x" and "Top Plane + y" are verified against
    GetRefAxisParams (the axis must land on the cam centre, clockwise of +Y),
    so a flipped SW offset convention fails loudly here rather than silently
    building a wrong-side cam axis.
    """
    cam_x, cam_y = CAM_CENTER_XY
    axis_name = name_bore_axis(
        adapter, "Right Plane", cam_x, "Top Plane", cam_y, "cam lobe axis"
    )
    start = _ref_axis_start_mm(adapter, axis_name)
    if start is None:
        raise RuntimeError(f"could not read lobe axis {axis_name} params")
    if abs(start[0] - cam_x) > 0.01 or abs(start[1] - cam_y) > 0.01:
        raise RuntimeError(
            f"lobe axis misplaced at (x={start[0]:.3f}, y={start[1]:.3f}); "
            f"expected ({cam_x:.3f}, {cam_y:.3f}) -- plane offset sign flipped"
        )
    _telemetry.success(f"lobe axis {axis_name} at (x {start[0]:.3f}, y {start[1]:.3f})")
    return axis_name


def build(adapter) -> dict[str, str]:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    check("create_part", adapter.create_part())
    # #290: the row's inch calculation units, before the first global.
    apply_package_model_units(adapter, part_drawing_unit(PART_NAME), label=PART_NAME)

    # Editable blank diameter/width and auxiliary features; the tooth-gap
    # curves remain literal and use the actual finite stock-form gap volume.
    # Each deferred equation is neutral at the as-built value.  The mm suffix
    # is load-bearing in this INCH document.
    set_global(adapter, "FaceWidth", f"{FACE_WIDTH}mm")
    set_global(adapter, "OutsideDia", f"{OUTSIDE_DIA}mm")
    set_global(adapter, "CamDiameter", f"{CAM_DIAMETER}mm")
    set_global(adapter, "OverallThickness", f"{OVERALL_THICKNESS}mm")
    set_global(adapter, "Eccentricity", f"{ECCENTRICITY}mm")
    set_global(adapter, "BoreDiameter", f"{BORE_DIAMETER}mm")
    set_global(adapter, "NotchDepth", f"{NOTCH_DEPTH}mm")
    set_global(adapter, "NotchWidth", f"{NOTCH_WIDTH}mm")
    set_global(adapter, "NotchClearance", f"{NOTCH_CLEARANCE}mm")
    set_global(adapter, "CamRootR", f"{CAM_ROOT_R_MAX}mm")

    # Drive equations for the auxiliary sketches are collected here and applied in
    # one deferred batch at the end (every target must resolve against the
    # finished model, after a rebuild).
    drive_jobs: list[tuple[str, str]] = []

    # The native equations and volume oracle both come from the actual finite
    # translated 55-reference stock profile, patterned at the physical 120T.
    disc = build_stock_form_gear(adapter, STOCK_FORM, FACE_WIDTH)
    v_teeth = disc.volume
    blank_name = feature_name_by_type(adapter, "Extrusion")
    if not blank_name:
        raise RuntimeError("cylinder-gear blank extrusion is missing")
    blank = _early_bound(_feature_by_name(adapter, blank_name), "IFeature")
    raw_profile = _read_member(blank, "GetFirstSubFeature")
    if raw_profile is None:
        raise RuntimeError("cylinder-gear blank profile is missing")
    profile = _early_bound(raw_profile, "IFeature")
    blank.Name = "GearBlank"
    profile.Name = "GearBlankProfile"
    if str(blank.Name) != "GearBlank" or str(profile.Name) != "GearBlankProfile":
        raise RuntimeError("cylinder-gear blank feature names did not persist")
    gear_depth = name_dimensions(adapter, "GearBlank", ["FaceWidth"])
    gear_diameter = name_dimensions(adapter, "GearBlankProfile", ["OutsideDia"])
    drive_jobs += [
        (gear_depth[0], '"FaceWidth"'),
        (gear_diameter[0], '"OutsideDia"'),
    ]
    volume = v_teeth

    # ------------------------------------------------------------------
    # Integral cam on the far gear face (z = 3..OVERALL), its lobe on the
    # tooth space half a pitch clockwise of the +Y crest (#749).
    # It is extruded from the Front plane THROUGH the blank so its one depth
    # dimension is the overall thickness -- the station pitch the solid bank
    # stacks on (#743), carrying the print band.  The cam lies wholly inside
    # the core's actual minimum root web, proved before creating its profile.
    # Its material inside z = 0..FACE_WIDTH merges into the uncut web.
    # ------------------------------------------------------------------
    # Cam disc: its centre is the throw from the bore centre along the lobe
    # axis (an aligned distance, the printed throw; it keeps the name CamCy
    # that dt_cylinder_gear_spec.DRAWING_DIMENSIONS marks) and the lobe axis's
    # turn off +Y, held by the centre's horizontal offset (CamLobeX, not
    # printed: the sheet states the lobe's turn as NotchPhase, lobe to notch).
    if CAM_ROOT_WEB_MIN_MM <= 0.0:
        raise ValueError("eccentric cam must remain inside the stock-form root web")
    cam_x, cam_y = CAM_CENTER_XY
    cam = SketchDims()
    check("create_sketch cam on Front", adapter.create_sketch("Front"))
    set_sketch_direct_db(adapter, True)
    cam_circle = check(
        "add_circle cam disc", adapter.add_circle(cam_x, cam_y, CAM_DIAMETER / 2.0)
    )
    set_sketch_direct_db(adapter, False)
    dimension_between(
        adapter,
        f"{cam_circle}.center",
        "origin",
        "horizontal_distance",
        cam_x,
        f"cam lobe {CAM_LOBE_OFFSET_DEG:g} deg clockwise of the crest",
    )
    cam.record("CamLobeX", None)
    dimension_between(
        adapter, "origin", f"{cam_circle}.center", "distance", ECCENTRICITY, "cam throw"
    )
    cam.record("CamCy", '"Eccentricity"')
    check(
        "dimension cam disc diameter",
        adapter.add_sketch_dimension(cam_circle, None, "diameter", CAM_DIAMETER),
    )
    cam.record("CamDia", '"CamDiameter"')
    ensure_fully_defined(adapter, "cam sketch")
    check("exit_sketch cam", adapter.exit_sketch())
    name_last_feature(adapter, "CamProfile")
    drive_jobs += cam.apply(adapter, "CamProfile")
    check(
        "extrude cam",
        adapter.create_extrusion(ExtrusionParameters(depth=OVERALL_THICKNESS)),
    )
    name_last_feature(adapter, "CamBoss")
    cam_depth = name_dimensions(adapter, "CamBoss", ["OverallThickness"])
    drive_jobs += [(cam_depth[0], '"OverallThickness"')]
    # Only the part beyond the blank adds material.
    v_cam = math.pi * (CAM_DIAMETER / 2.0) ** 2 * CAM_THICKNESS
    volume = volume_check(adapter, "cam boss", volume + v_cam, 0.005 * v_cam)

    # The extrude direction has an ambiguous sign: assert the cam actually
    # landed at z > FACE_WIDTH, on the lobe side.
    mass = adapter.get_mass_properties()
    if not mass.is_success:
        raise RuntimeError(f"cam COM check failed: {mass.error}")
    com = [float(c) for c in mass.data.center_of_mass]
    com_z = (
        v_teeth * FACE_WIDTH / 2.0 + v_cam * (FACE_WIDTH + CAM_THICKNESS / 2.0)
    ) / volume
    com_y = v_cam * cam_y / volume
    if abs(com[2] - com_z) > 0.1 or abs(com[1] - com_y) > 0.1:
        raise RuntimeError(
            f"cam misplaced: COM {com}, expected y {com_y:.3f} z {com_z:.3f} "
            "-- extrude direction flipped"
        )
    _telemetry.success(f"cam placement: COM y {com[1]:.3f} z {com[2]:.3f}")

    # The cam's root into the web face (z = FACE_WIDTH): the cam circle's
    # whole edge there (the cam lies wholly inside the root web, so the edge
    # is one closed circle), picked at the cam's -Y side, under the bore.
    # The pick does not steer the side view's radial onto either silhouette
    # arc (it landed on the upper one, farm run 20261129T171200512Z), so
    # draw_dt_cylinder_gear prints it in detail B, a crop of that corner.
    check(
        "fillet cam root",
        adapter.add_fillet(
            CAM_ROOT_R_MAX,
            [[cam_x, cam_y - CAM_DIAMETER / 2.0, FACE_WIDTH]],
            propagate=False,
        ),
    )
    name_last_feature(adapter, "CamRootFillet")
    root_dimension = name_dimensions(adapter, "CamRootFillet", ["CamRootR"])
    drive_jobs += [(root_dimension[0], '"CamRootR"')]
    # A fraction of a mm^3, under the toothed body's mass-property noise:
    # this checks that the round ate nothing, not that it moved the number.
    volume = volume_check(
        adapter, "cam root fillet", volume + CAM_ROOT_VOLUME_MM3, 0.005 * v_cam
    )
    before_state = _body_state(adapter)

    # ------------------------------------------------------------------
    # Alignment notch at +Y (top = cosine mode): a thin saw KERF seated in
    # the tooth valley nearest +Y (between two teeth, no tooth removed --
    # p.23 "notch" photo), gear face only. The slot is axis-aligned at
    # x = NOTCH_X (the valley centreline projected onto X).
    # ------------------------------------------------------------------
    notch_dims = SketchDims()
    check("create_sketch notch", adapter.create_sketch("Front"))
    # Inference OFF: with it on, the bottom corners snap coincident onto the
    # flank-start vertices at the base circle ~0.5 mm away (live-caught: the
    # rectangle came back 3.32 mm wide with its floor at r = Rb and the width
    # dimension silently driven).
    set_sketch_direct_db(adapter, True)
    notch = add_line_chain(
        adapter,
        [
            (NOTCH_X - NOTCH_WIDTH / 2.0, NOTCH_FLOOR),
            (NOTCH_X + NOTCH_WIDTH / 2.0, NOTCH_FLOOR),
            (NOTCH_X + NOTCH_WIDTH / 2.0, NOTCH_OUTER),
            (NOTCH_X - NOTCH_WIDTH / 2.0, NOTCH_OUTER),
        ],
    )
    depth_witness = check(
        "notch depth construction witness",
        adapter.add_centerline(
            NOTCH_X,
            NOTCH_FLOOR,
            0.0,
            RA_MM,
        ),
    )
    set_sketch_direct_db(adapter, False)
    bottom, right, top, left = notch
    for ent, relation in (
        (bottom, "horizontal"),
        (top, "horizontal"),
        (right, "vertical"),
        (left, "vertical"),
    ):
        check(
            f"notch {relation}",
            adapter.add_sketch_constraint(ent, None, relation),
        )
    check(
        "dimension notch width",
        adapter.add_sketch_dimension(bottom, None, "linear", NOTCH_WIDTH),
    )
    notch_dims.record("NotchWidth", '"NotchWidth"')
    check(
        "dimension notch height",
        adapter.add_sketch_dimension(
            right, None, "linear", NOTCH_OUTER - NOTCH_FLOOR
        ),
    )
    notch_dims.record("NotchHeight", '"NotchDepth" + "NotchClearance"')
    # The construction witness makes the depth a real, source-driven model
    # dimension.  Its start is the floor midpoint and its end is the actual
    # +Y tooth crest, so the imported drawing dimension has deterministic
    # extension origins and reads 3.0 rather than selecting a nearby involute.
    check(
        "notch witness floor midpoint",
        adapter.add_sketch_constraint(
            f"{depth_witness}.start", bottom, "midpoint"
        ),
    )
    anchor_point_to_origin(
        adapter, f"{depth_witness}.end", 0.0, RA_MM, "notch tooth crest"
    )
    notch_dims.record("NotchTipRadius", None)
    dimension_between(
        adapter,
        f"{depth_witness}.end",
        f"{depth_witness}.start",
        "horizontal_distance",
        abs(NOTCH_X),
        "notch root phase",
    )
    notch_dims.record("NotchCenterX", None)
    dimension_between(
        adapter,
        f"{depth_witness}.start",
        f"{depth_witness}.end",
        "vertical_distance",
        NOTCH_DEPTH,
        "notch depth",
    )
    notch_dims.record("NotchDepth", '"NotchDepth"')
    # The cam-phase datum, natively: the lobe axis (origin -> the direction
    # CamCy throws the cam, CAM_LOBE_OFFSET_DEG clockwise of the +Y crest) and
    # the notch radial (origin -> the kerf centreline x = NOTCH_X at the mean
    # notch radius) meet at CAM_NOTCH_PHASE_DEG, a whole circular pitch. A
    # DRIVEN angular dimension between them carries
    # the printed phase band, the budget's gear-to-gear cam_phase plus the cam
    # fixture's common phase (dt_cylinder_gear_phase_band; drawing-guidelines.md
    # rule 3 (decimal places carry the tolerance): the
    # band goes on the dimension, not in a note); the kerf stays located by
    # NotchCenterX, so its geometry is unchanged and the sketch fully defined.
    lobe_tip = (
        RA_MM * math.sin(math.radians(CAM_LOBE_OFFSET_DEG)),
        RA_MM * math.cos(math.radians(CAM_LOBE_OFFSET_DEG)),
    )
    set_sketch_direct_db(adapter, True)
    lobe_axis = check(
        "notch lobe-axis construction line",
        adapter.add_centerline(0.0, 0.0, *lobe_tip),
    )
    notch_radial = check(
        "notch radial construction line",
        adapter.add_centerline(
            0.0,
            0.0,
            NOTCH_X,
            NOTCH_MEAN_RADIUS * math.cos(math.radians(NOTCH_PHASE_DEG)),
        ),
    )
    # Reference only: the seed ray is the ACTUAL finite stock pattern's pi/N
    # gap datum. It does not rotate a tooth, cam or kerf, or drive their sketch.
    pattern_ray = check(
        "actual seed-tooth-gap reference ray",
        adapter.add_centerline(
            0.0, 0.0,
            NOTCH_MEAN_RADIUS * math.cos(TOOTH_PATTERN_GAP_RAD),
            NOTCH_MEAN_RADIUS * math.sin(TOOTH_PATTERN_GAP_RAD),
        ),
    )
    set_sketch_direct_db(adapter, False)
    anchor_point_to_origin(adapter, f"{lobe_axis}.start", 0.0, 0.0, "lobe axis")
    # The lobe axis's tip at the tip radius on the cam's own direction: the
    # same turn off the crest the cam sketch's CamLobeX holds.
    anchor_point_to_origin(adapter, f"{lobe_axis}.end", *lobe_tip, "lobe axis tip")
    notch_dims.record("LobeAxisX", None)
    notch_dims.record("LobeAxisY", None)
    anchor_point_to_origin(
        adapter, f"{notch_radial}.start", 0.0, 0.0, "notch radial"
    )
    # the radial's tip rides the kerf centreline: same x as the floor midpoint
    check(
        "notch radial ends on the kerf centreline",
        adapter.add_sketch_constraint(
            f"{notch_radial}.end", f"{depth_witness}.start", "vertical_points"
        ),
    )
    check(
        "dimension notch mean radius",
        adapter.add_sketch_dimension(
            notch_radial, None, "linear", NOTCH_MEAN_RADIUS
        ),
    )
    notch_dims.record("NotchMeanRadius", None)
    check(
        "fix canonical stock-pattern reference ray",
        adapter.add_sketch_constraint(pattern_ray, None, "fix"),
    )
    # Text point INSIDE the lobe-to-notch sector (SolidWorks picks which of
    # the four angles the text sits in; 0.4 deg counter-clockwise of +Y, well
    # clear of the lobe axis and the radial 1.5 deg either side of it) -- a
    # point outside it reads the supplement.
    add_angular_reference_dimension(
        adapter,
        lobe_axis,
        notch_radial,
        (-0.3, RA_MM + 12.0),
        "notch phase",
        expected_degrees=CAM_NOTCH_PHASE_DEG,
    )
    notch_dims.record("NotchPhase")
    add_angular_reference_dimension(
        adapter, pattern_ray, notch_radial,
        (NOTCH_MEAN_RADIUS * .65, NOTCH_MEAN_RADIUS * .70),
        "tooth-pattern to CAM-notch reference angle",
        expected_degrees=PATTERN_NOTCH_REF_ANGLE_DEG,
    )
    notch_dims.record("PatternNotchPhase")
    ensure_fully_defined(adapter, "notch sketch")
    check("exit_sketch notch", adapter.exit_sketch())
    name_last_feature(adapter, "NotchProfile")
    drive_jobs += notch_dims.apply(adapter, "NotchProfile")
    check(
        "cut notch",
        adapter.create_cut_extrude(ExtrusionParameters(depth=FACE_WIDTH + 1.0)),
    )
    name_last_feature(adapter, "NotchKerf")
    v_notch = notch_solid_area() * FACE_WIDTH
    after_state = _body_state(adapter, "NotchKerf")
    _telemetry.info(f"notch: before {before_state}; after {after_state}")
    # The kerf's own B-rep faces against the same stock-form profile, each at
    # the band the former volume delta used (6%); see _notch_kerf_readback.
    measured = _notch_kerf_readback(adapter)
    expected = {
        "floor": NOTCH_WIDTH * FACE_WIDTH,
        "west wall": notch_wall_area(NOTCH_X - NOTCH_WIDTH / 2.0),
        "east wall": notch_wall_area(NOTCH_X + NOTCH_WIDTH / 2.0),
    }
    faces = "; ".join(
        f"{side} {measured[side]:.4f} mm^2 (expected {expected[side]:.4f})"
        for side in expected
    )
    if any(abs(measured[side] - area) > 0.06 * area for side, area in expected.items()):
        raise RuntimeError(f"notch: kerf faces off by more than 6%: {faces}; after {after_state}")
    kerf = NOTCH_WIDTH * (measured["west wall"] + measured["east wall"]) / 2.0
    _telemetry.success(
        f"notch: {faces}; kerf from walls {kerf:.4f} mm^3 (analytic {v_notch:.4f})"
    )
    mass = adapter.get_mass_properties()
    if not mass.is_success:
        raise RuntimeError(f"notch: get_mass_properties failed: {mass.error}")
    volume = float(mass.data.volume)

    # ------------------------------------------------------------------
    # Shaft bore through gear + cam (the bore circle is fully inside the
    # eccentric cam disc: ecc 8.64 + bore_r 4.78 = 13.42 < cam_r 15.30,
    # a .072 in printed-worst wall at the thin side).
    # ------------------------------------------------------------------
    # Shaft bore: ordinary on-axis circle (origin centre -> no centre dims, just
    # the diameter), driven by the BoreDiameter knob.
    bore = SketchDims()
    check("create_sketch bore", adapter.create_sketch("Front"))
    define_circle(
        adapter,
        0.0,
        0.0,
        BORE_RADIUS,
        "bore",
        dims=bore,
        names=("BoreCx", "BoreCz", "BoreDia"),
        drives=(None, None, '"BoreDiameter"'),
    )
    ensure_fully_defined(adapter, "bore sketch")
    check("exit_sketch bore", adapter.exit_sketch())
    name_last_feature(adapter, "BoreProfile")
    drive_jobs += bore.apply(adapter, "BoreProfile")
    check(
        "cut bore",
        adapter.create_cut_extrude(ExtrusionParameters(depth=THROUGH_ALL)),
    )
    name_last_feature(adapter, "Bore")
    v_bore = math.pi * BORE_RADIUS**2 * OVERALL_THICKNESS
    volume = volume_check(adapter, "bore", volume - v_bore, 0.01 * v_bore)

    # Named bore axis (gear axis = Z through the origin) for view-independent
    # assembly mate selection: the gear rides the arbor coincident axis-to-axis
    # and meshes its cone gear via a gear mate (M6 mated-DOF drive train).
    name_bore_axis(adapter, "Top Plane", 0.0, "Right Plane", 0.0, "bore axis")

    # Axis3: the eccentric cam-lobe centre axis (motion-study cam->rod coupling).
    _name_lobe_axis(adapter)

    # Apply the deferred drive equations now -- after the whole model + a rebuild
    # exists, so every target resolves. Each equation evaluates to the value just
    # built, so the geometry must not move; the re-check is the proof. The
    # blank-width and auxiliary cam/notch/bore dimensions are driven; the tooth
    # profile itself stays literal (volume_check here is the same one used above).
    force_rebuild(adapter)
    for dim_name, expr in drive_jobs:
        drive_dimension(adapter, dim_name, expr)
    force_rebuild(adapter)
    notch_readback = {
        str(row["full_name"]).split("@", 1)[0]: float(row["value_mm"])
        for row in dump_dimensions(adapter, "NotchProfile")
    }
    for name, expected in (
        ("NotchTipRadius", RA_MM),
        ("NotchCenterX", abs(NOTCH_X)),
        ("NotchDepth", NOTCH_DEPTH),
    ):
        actual = notch_readback.get(name)
        if actual is None or not math.isclose(actual, expected, abs_tol=1e-6):
            raise RuntimeError(
                f"{name}@NotchProfile readback {actual!r}, expected {expected:g} mm"
            )
    # Every band prints at its nominal's inch places (rule 3; machinist
    # review r1 read "0.0/-0.1" under 64.44).  The bands are millimetres;
    # UNIT prints them in inches.
    set_dimension_bilateral_tolerance(
        adapter,
        "GearBlankProfile",
        "OutsideDia",
        *deviations(OUTSIDE_DIA_BAND),
        places=GEAR_DRAWING_PRECISION["GearBlankProfile"]["OutsideDia"],
        display_unit=UNIT,
    )
    # The bore prints the .3760 reamer's size and no band (fit audit
    # 2026-11-23, MHA-DT-12.bore; drawing-guidelines rule 4, form 3): the
    # bought MHA-DT-13 shaft is its gauge.  BORE_DIA_BAND stays the spec's
    # analysis band for the stacks, never a printed limit.
    set_dimension_symmetric_tolerance(
        adapter,
        "GearBlank",
        "FaceWidth",
        FACE_WIDTH_TOLERANCE_MM,
        places=GEAR_DRAWING_PRECISION["GearBlank"]["FaceWidth"],
        display_unit=UNIT,
    )
    set_dimension_bilateral_tolerance(
        adapter,
        "CamProfile",
        "CamDia",
        *deviations(CAM_DIA_BAND),
        places=GEAR_DRAWING_PRECISION["CamProfile"]["CamDia"],
        display_unit=UNIT,
    )
    # Centred (cylinder_bank_layout asserts it), so it prints +/-.
    set_dimension_symmetric_tolerance(
        adapter,
        "CamBoss",
        "OverallThickness",
        OVERALL_THICKNESS_BAND[0],
        places=GEAR_DRAWING_PRECISION["CamBoss"]["OverallThickness"],
        display_unit=UNIT,
    )
    set_dimension_symmetric_tolerance(
        adapter,
        "CamProfile",
        "CamCy",
        ECCENTRICITY_TOLERANCE_MM,
        places=GEAR_DRAWING_PRECISION["CamProfile"]["CamCy"],
        display_unit=UNIT,
    )
    _notch_width_max_limit(adapter)
    # The cam root's single limit R.004 MAX (dt_cylinder_gear_cam_root_spec).
    set_single_limit(
        adapter,
        "CamRootFillet",
        "CamRootR",
        limit=CAM_ROOT_R_MAX,
        band=CAM_ROOT_R_BAND,
        tol_type=CAM_ROOT_TOL_TYPE,
    )
    # NotchDepth carries no model band: the sighted kerf prints to the
    # title-block .XX row (dt_cylinder_gear_spec.NOTCH_DEPTH).
    set_dimension_symmetric_angular_tolerance(
        adapter,
        "NotchProfile",
        "NotchPhase",
        NOTCH_PHASE_TOLERANCE_DEG,
        require_driven=True,
    )
    volume = volume_check(
        adapter, "driven cylinder gear (equations neutral)", volume, 0.01 * v_bore
    )

    apply_material(adapter, MATERIAL)
    report_mass_properties(adapter)

    # Mark exactly the blank, fitted bore, functional cam, stacking thickness
    # and phase-kerf dimensions and author their decimal places on the part
    # (drawing-guidelines.md rule 3 (decimal places carry the tolerance): the places are the tolerance, so the sheet reads them
    # back instead of rewriting them).  The drawing adds only a checked
    # reference cam thickness.
    clear_dimensions_for_drawing(adapter)
    for feature_name, dimension_names in GEAR_DRAWING_DIMENSIONS.items():
        mark_dimensions_for_drawing(adapter, feature_name, dimension_names)
    apply_drawing_precision(adapter, GEAR_DRAWING_PRECISION)
    author_part_pmi(adapter, surface_finishes=SURFACE_FINISHES)
    apply_drawing_properties(
        adapter,
        PART_NAME,
        {"Gear Data": GEAR_DATA},
    )
    return save_simplified_part(adapter, PART_NAME, disc.tooth_features)


if __name__ == "__main__":
    sys.exit(run_build(build))
