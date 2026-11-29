r"""Shared fixed-tooth-count involute gear authoring helpers.

Uses six ``CreateEquationSpline2`` curves (two involute flanks, base/root floor,
two radial extensions, outer clearance arc) cut through a disc blank and
circular-patterned about Z (literal inches/radians; configured gears in
``build_dt_cone_gear.py`` and ``build_pd_transgear_removable.py`` use global
variables). Every step is volume-checked against Green's-theorem analytic area.
"""

from __future__ import annotations

import json
import math
from typing import TYPE_CHECKING, Any, NamedTuple

import _telemetry

from _check import check
from _com import _early_bound
from _feature_tree import name_last_feature
from _part_checks import volume_check
from _paths import IN
from _sketch import dimension_between, ensure_fully_defined
from _sketch_circle import define_circle
from _visibility import blank_reference_geometry
from involute_gear import PA_DEG, gear_facts

if TYPE_CHECKING:
    from stock_form_cutter import StockFormProfile

__all__ = [
    "ToothedDisc",
    "assert_stock_screw_sweep_phase",
    "build_fixed_gear",
    "build_stock_form_gear",
    "cut_tooth_gap",
    "gap_area_in_disc_ext",
    "pattern_about_z",
    "volume_check",
]

# Cut clearance radius (inches, document units): beyond the largest tip
# radius in the machine (120T OD/2 = 2.033") so gap profiles always close
# outside the blank.
R_CLEAR_IN = 60.0 / 25.4


class ToothedDisc(NamedTuple):
    """``build_fixed_gear``'s volume-checked disc and the features that form
    its teeth (seed gap cut or tooth sweep, then the pattern), which a
    ``_simplified_part`` configuration suppresses."""

    volume: float
    tooth_features: tuple[str, ...]


def fmt(value: float) -> str:
    """Literal for a curve expression (document units = inches, radians)."""
    return f"{value:.12g}"


def equation_curve(adapter: Any, label: str, x_expr: str, y_expr: str) -> str:
    """Add a parametric equation curve over t in [0, 1]; return its entity ID."""
    from solidworks_mcp.adapters.base import CreateEquationCurveParameters

    res = adapter.create_equation_driven_curve(
        CreateEquationCurveParameters(
            x_expression=x_expr,
            y_expression=y_expr,
            range_start="0",
            range_end="1",
        )
    )
    return check(f"curve {label}", res)


def _root_start_parameter(base_r_in: float, root_r_in: float | None) -> float:
    """Start on the physical root circle only when it lies above the base."""
    if root_r_in is None:
        return 0.0
    if not math.isfinite(root_r_in) or root_r_in <= 0.0:
        raise ValueError("gear root radius must be positive and finite")
    if root_r_in <= base_r_in:
        return 0.0
    return math.sqrt((root_r_in / base_r_in) ** 2 - 1.0)


def cut_tooth_gap(
    adapter: Any,
    facts: dict[str, float],
    depth: float,
    *,
    rotate_rad: float = 0.0,
    widen_rad: float = 0.0,
    root_r_in: float | None = None,
) -> Any:
    """Cut one involute tooth gap along +Z from the Front plane.

    ``rotate_rad`` rotates the gap CCW; ``widen_rad`` backs each flank off by
    that angle (backlash = ``2*widen_rad*R_pitch``); ``root_r_in`` (inches)
    replaces the base-chord floor with a root arc (adding radial extensions
    only below the base circle). Blind cuts from offset planes default toward
    the base plane (see ``memory/solidworks-modeling-pitfalls.md``).
    """
    from solidworks_mcp.adapters.base import ExtrusionParameters

    rho, eps = rotate_rad, widen_rad
    rb, ra = fmt(facts["Rb"]), fmt(facts["Ra"])
    theta_l = facts["ThetaL"] - eps + rho
    theta_u = facts["ThetaU"] + eps + rho
    th_l, th_u = fmt(theta_l), fmt(theta_u)
    rc = fmt(R_CLEAR_IN)
    tmin = _root_start_parameter(facts["Rb"], root_r_in)
    if tmin >= facts["Tmax"]:
        raise ValueError("gear root must leave a nonzero involute below the tip")
    foot_inv = tmin - math.atan(tmin)
    u = f"({fmt(tmin)} + {fmt(facts['Tmax'] - tmin)} * t)"
    # Lower flank is mirrored in y, so azimuth offsets enter with opposite sign.
    ph_low = f"({u} - {fmt(facts['Delta'] - eps + rho)})"
    ph_up = f"({u} + {fmt(facts['Gamma'] - facts['Delta'] + eps + rho)})"
    a1 = facts["Delta"] - foot_inv - eps + rho
    a2 = facts["Gamma"] - facts["Delta"] + foot_inv + eps + rho
    check("create_sketch gap", adapter.create_sketch("Front"))
    gap_curves = [
        equation_curve(
            adapter,
            "lower flank (tooth 0 upper, mirrored involute)",
            f"{rb} * (cos{ph_low} + {u} * sin{ph_low})",
            f"{rb} * ({u} * cos{ph_low} - sin{ph_low})",
        ),
        equation_curve(
            adapter,
            "upper flank (tooth 1 lower involute)",
            f"{rb} * (cos{ph_up} + {u} * sin{ph_up})",
            f"{rb} * (sin{ph_up} - {u} * cos{ph_up})",
        ),
        equation_curve(
            adapter,
            "lower radial extension B1->clearance",
            f"({ra} + t * ({rc} - {ra})) * {fmt(math.cos(theta_l))}",
            f"({ra} + t * ({rc} - {ra})) * {fmt(math.sin(theta_l))}",
        ),
        equation_curve(
            adapter,
            "outer clearance arc",
            f"{rc} * cos({th_l} + t * ({th_u} - {th_l}))",
            f"{rc} * sin({th_l} + t * ({th_u} - {th_l}))",
        ),
        equation_curve(
            adapter,
            "upper radial extension clearance->B2",
            f"({rc} + t * ({ra} - {rc})) * {fmt(math.cos(theta_u))}",
            f"({rc} + t * ({ra} - {rc})) * {fmt(math.sin(theta_u))}",
        ),
    ]
    if root_r_in is None:
        gap_curves.append(equation_curve(
            adapter,
            "base chord A2->A1",
            f"{rb} * ((1 - t) * {fmt(math.cos(a2))} + t * {fmt(math.cos(a1))})",
            f"{rb} * ((1 - t) * {fmt(math.sin(a2))} + t * {fmt(math.sin(a1))})",
        ))
    else:
        rr = fmt(root_r_in)
        if root_r_in < facts["Rb"]:
            gap_curves.append(
                equation_curve(
                    adapter,
                    "upper root extension A2->A2r",
                    f"({rb} + t * ({rr} - {rb})) * {fmt(math.cos(a2))}",
                    f"({rb} + t * ({rr} - {rb})) * {fmt(math.sin(a2))}",
                )
            )
        gap_curves.append(
            equation_curve(
                adapter,
                "root arc A2r->A1r",
                f"{rr} * cos({fmt(a2)} + t * ({fmt(a1)} - {fmt(a2)}))",
                f"{rr} * sin({fmt(a2)} + t * ({fmt(a1)} - {fmt(a2)}))",
            )
        )
        if root_r_in < facts["Rb"]:
            gap_curves.append(
                equation_curve(
                    adapter,
                    "lower root extension A1r->A1",
                    f"({rr} + t * ({rb} - {rr})) * {fmt(math.cos(a1))}",
                    f"({rr} + t * ({rb} - {rr})) * {fmt(math.sin(a1))}",
                )
            )
    # Equation-driven curves are the whitelist class for fix (no free
    # endpoints to dimension); B3 attempts a semantic scheme before keeping
    # this escalation (cad/FIX_MIGRATION.md).
    ensure_fully_defined(
        adapter, "gap sketch", fix_entities=gap_curves, allow_fix_escalation=True
    )
    check("exit_sketch gap", adapter.exit_sketch())
    gap_cut = adapter.create_cut_extrude(ExtrusionParameters(depth=depth))
    check("cut tooth gap", gap_cut)
    return gap_cut


def pattern_about_z(
    adapter: Any, seed_feature: str | list[str], count: int,
    radius_mm: float, z_mm: float
) -> Any:
    """Circular-pattern seed feature(s) about the Z axis through the origin.

    Creates a Top x Right reference axis and selects that reference feature by
    its returned name. Point selection projects through the graphics view and
    is not a reliable way to select a buried reference axis.
    """
    from solidworks_mcp.adapters.base import CircularPatternParameters, CreateAxisParameters

    axis = check(
        "create_axis Z (Top x Right)",
        adapter.create_axis(
            CreateAxisParameters(mode="two_planes", planes=["Top Plane", "Right Plane"])
        ),
    )
    features = [seed_feature] if isinstance(seed_feature, str) else list(seed_feature)
    pattern = check(
        f"circular pattern about {axis.name}",
        adapter.circular_pattern_feature(
            CircularPatternParameters(
                axis_name=axis.name,
                features=features,
                count=count,
                geometry_pattern=True,
            )
        ),
    )
    # Hidden once the pattern owns it, so it does not print in renders.
    blank_reference_geometry(adapter, ((axis.name, "AXIS"),))
    return pattern


def gap_area_in_disc_ext(
    teeth: int,
    dp: float,
    pa_deg: float = PA_DEG,
    widen_rad: float = 0.0,
    root_r_in: float | None = None,
    samples: int = 2000,
    *,
    addendum_extra_in: float = 0.0,
) -> float:
    """In-blank area of one tooth gap (in^2) with widen, root-arc, and addendum extensions.

    Uses the same Green's-theorem boundary walk as :func:`cut_tooth_gap` and
    reduces to ``involute_gear.gap_area_in_disc`` when unextended.
    """
    f = gear_facts(teeth, dp, pa_deg, addendum_extra_in=addendum_extra_in)
    rb, ra = f["Rb"], f["Ra"]
    tmax, delta, gamma = f["Tmax"], f["Delta"], f["Gamma"]
    eps = widen_rad
    th_l, th_u = f["ThetaL"] - eps, f["ThetaU"] + eps
    tmin = _root_start_parameter(rb, root_r_in)
    if tmin >= tmax:
        raise ValueError("gear root must leave a nonzero involute below the tip")
    foot_inv = tmin - math.atan(tmin)
    a1, a2 = delta - foot_inv - eps, gamma - delta + foot_inv + eps
    pts: list[tuple[float, float]] = []
    for i in range(samples + 1):  # lower flank (mirrored involute, -eps)
        t = tmin + (tmax - tmin) * i / samples
        ph = t - delta + eps  # mirror flips the offset sign; azimuth(0) = a1
        pts.append((
            rb * (math.cos(ph) + t * math.sin(ph)),
            rb * (t * math.cos(ph) - math.sin(ph)),
        ))
    for i in range(1, samples + 1):  # rim arc ThetaL' -> ThetaU'
        th = th_l + (th_u - th_l) * i / samples
        pts.append((ra * math.cos(th), ra * math.sin(th)))
    for i in range(1, samples + 1):  # upper flank, reversed (+eps)
        t = tmin + (tmax - tmin) * (samples - i) / samples
        ph = t - delta + gamma + eps
        pts.append((
            rb * (math.cos(ph) + t * math.sin(ph)),
            rb * (math.sin(ph) - t * math.cos(ph)),
        ))
    if root_r_in is None:  # base chord A2 -> A1
        for i in range(1, samples):
            s = i / samples
            pts.append((
                rb * ((1 - s) * math.cos(a2) + s * math.cos(a1)),
                rb * ((1 - s) * math.sin(a2) + s * math.sin(a1)),
            ))
    else:  # root arc, with radial extensions only below the base circle
        rr = root_r_in
        if root_r_in < rb:
            pts.append((rr * math.cos(a2), rr * math.sin(a2)))
        for i in range(1, samples):
            th = a2 + (a1 - a2) * i / samples
            pts.append((rr * math.cos(th), rr * math.sin(th)))
        if root_r_in < rb:
            pts.append((rr * math.cos(a1), rr * math.sin(a1)))
    area = 0.0
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1], strict=False):
        area += x1 * y2 - x2 * y1
    return abs(area) / 2.0


# Import-time tripwire: with no extensions, the two independent area paths
# must agree. These arbitrary tooth-count/pitch samples exercise the generic
# identity, not the configured cone or crank tooth systems.
from involute_gear import gap_area_in_disc as _gap_area_plain  # noqa: E402

for _t, _dp in ((16, 24.74), (64, 24.74), (12, 12.7)):
    _a, _b = gap_area_in_disc_ext(_t, dp=_dp), _gap_area_plain(_t, dp=_dp)
    if abs(_a - _b) > 1e-9:
        raise AssertionError(f"gap_area_in_disc_ext drifted at T{_t}: {_a} vs {_b}")


# Helical sweep constants (live-verified on crank-drive gear):
# Tooth roots embed 0.3 mm into the blank for robust union and loud failure on
# a flipped sweep path; _ROOT_CYLINDER_BOUND_MM caps cylindrical vs. arc root drift.
_TOOTH_EMBED_MM = 0.3
_ROOT_CYLINDER_BOUND_MM = 0.005
# Top-plane sketch -y maps to world +Z; positive InsertProtrusionSwept4 twist is CCW about +Z.
_SWEEP_PATH_Y = -1.0
_TWIST_CCW = 1.0


def boss_tooth_swept(
    adapter: Any,
    facts: dict[str, float],
    face_width: float,
    *,
    twist_deg: float,
    rotate_rad: float,
    widen_rad: float,
    root_r_in: float,
) -> str:
    """Boss-sweep one involute tooth along +Z with constant twist and return its feature name.

    Complements :func:`cut_tooth_gap` with tooth centred on azimuth 0, root
    embedded ``_TOOTH_EMBED_MM`` into the blank, ``rotate_rad`` setting the z=0
    helix phase (-half twist), and ``widen_rad`` thinning each flank for backlash.
    """
    rho, eps = rotate_rad, widen_rad
    rb, ra = fmt(facts["Rb"]), fmt(facts["Ra"])
    tmin = _root_start_parameter(facts["Rb"], root_r_in)
    if tmin >= facts["Tmax"]:
        raise ValueError("gear root must leave a nonzero involute below the tip")
    if root_r_in <= _TOOTH_EMBED_MM / IN:
        raise ValueError("embedded tooth root radius must be positive")
    rr_embed = fmt(root_r_in - _TOOTH_EMBED_MM / IN)
    gamma = facts["Gamma"]
    theta_lo = facts["ThetaU"] + eps + rho          # tip arc start (flank A @ Ra)
    theta_hi = gamma + facts["ThetaL"] - eps + rho  # tip arc end (flank B @ Ra)
    a_lo = facts["Gamma"] - facts["Delta"] + eps + rho  # flank A base azimuth
    a_hi = gamma + facts["Delta"] - eps + rho           # flank B base azimuth
    foot_inv = tmin - math.atan(tmin)
    foot_r = fmt(max(facts["Rb"], root_r_in))
    foot_lo, foot_hi = a_lo + foot_inv, a_hi - foot_inv
    u = f"({fmt(tmin)} + {fmt(facts['Tmax'] - tmin)} * t)"
    ph_a = f"({u} + {fmt(a_lo)})"
    ph_b = f"({u} - {fmt(a_hi)})"
    check("create_sketch tooth", adapter.create_sketch("Front"))
    tooth_curves = [
        equation_curve(
            adapter,
            "tooth lower flank (gap 0 upper involute)",
            f"{rb} * (cos{ph_a} + {u} * sin{ph_a})",
            f"{rb} * (sin{ph_a} - {u} * cos{ph_a})",
        ),
        equation_curve(
            adapter,
            "tip arc at Ra",
            f"{ra} * cos({fmt(theta_lo)} + t * ({fmt(theta_hi)} - {fmt(theta_lo)}))",
            f"{ra} * sin({fmt(theta_lo)} + t * ({fmt(theta_hi)} - {fmt(theta_lo)}))",
        ),
        equation_curve(
            adapter,
            "tooth upper flank (gap 1 lower, mirrored involute)",
            f"{rb} * (cos{ph_b} + {u} * sin{ph_b})",
            f"{rb} * ({u} * cos{ph_b} - sin{ph_b})",
        ),
        equation_curve(
            adapter,
            "upper root extension B->embed",
            f"({foot_r} + t * ({rr_embed} - {foot_r})) * {fmt(math.cos(foot_hi))}",
            f"({foot_r} + t * ({rr_embed} - {foot_r})) * {fmt(math.sin(foot_hi))}",
        ),
        equation_curve(
            adapter,
            "embedded root arc B->A",
            f"{rr_embed} * cos({fmt(foot_hi)} + t * ({fmt(foot_lo)} - {fmt(foot_hi)}))",
            f"{rr_embed} * sin({fmt(foot_hi)} + t * ({fmt(foot_lo)} - {fmt(foot_hi)}))",
        ),
        equation_curve(
            adapter,
            "lower root extension embed->A",
            f"({rr_embed} + t * ({foot_r} - {rr_embed})) * {fmt(math.cos(foot_lo))}",
            f"({rr_embed} + t * ({foot_r} - {rr_embed})) * {fmt(math.sin(foot_lo))}",
        ),
    ]
    ensure_fully_defined(
        adapter, "tooth sketch", fix_entities=tooth_curves, allow_fix_escalation=True
    )
    check("exit_sketch tooth", adapter.exit_sketch())
    return _sweep_tooth_sketch(adapter, face_width, twist_deg=twist_deg)


def _sweep_tooth_sketch(
    adapter: Any, face_width: float, *, twist_deg: float
) -> str:
    """Sweep the current closed tooth sketch along the existing +Z axis path."""
    from solidworks_mcp.adapters.base import SweepParameters


    # Path: a fully-defined line up the gear axis (origin coincidence +
    # vertical + one length dim, the build_sm_vn_boss_hook recipe).
    check("create_sketch tooth path", adapter.create_sketch("Top"))
    line = check(
        "tooth path line",
        adapter.add_line(0.0, 0.0, 0.0, _SWEEP_PATH_Y * face_width),
    )
    check("path vertical", adapter.add_sketch_constraint(line, None, "vertical"))
    check(
        "path start -> origin",
        adapter.add_sketch_constraint(f"{line}.start", "origin", "coincident"),
    )
    dimension_between(
        adapter, f"{line}.start", f"{line}.end", "vertical_distance",
        face_width, "tooth path length",
    )
    ensure_fully_defined(adapter, "tooth path sketch")
    check("exit_sketch tooth path", adapter.exit_sketch())
    name_last_feature(adapter, "ToothPath")

    sweep = check(
        "sweep tooth (twisted)",
        adapter.create_sweep(SweepParameters(
            path="ToothPath",
            twist_along_path=True,
            twist_angle=_TWIST_CCW * twist_deg,
            merge_result=True,
        )),
    )
    return sweep.name


def _blank_ref_plane(adapter: Any, name: str) -> None:
    """Hide a reference plane (shown ref geometry renders in the part PNG and
    every assembly instance; this is the fix_shown_sketches BlankRefGeom idiom,
    applied at build; see build_lever_wire/_output_fixture)."""
    from solidworks_mcp.adapters.pywin32_adapter import null_callout

    model = adapter.currentModel
    model.ClearSelection2(True)
    if not model.Extension.SelectByID2(
        name, "PLANE", 0, 0, 0, False, 0, null_callout(), 0
    ):
        raise RuntimeError(f"blank ref plane: cannot select {name!r}")
    model.BlankRefGeom()
    model.ClearSelection2(True)


def build_fixed_gear(
    adapter: Any,
    teeth: int,
    face_width: float,
    dp: float = 30.0,
    pa_deg: float = PA_DEG,
    *,
    helix_deg: float = 0.0,
    backlash_mm: float = 0.0,
    root_relief: bool = False,
    depth_dp: float | None = None,
    long_addendum_mm: float = 0.0,
    dedendum: float = 1.157,
    profile_shift: float = 0.0,
) -> ToothedDisc:
    """Build a volume-checked toothed disc (axis Z, z = 0..face_width mm).

    Straight gears (``helix_deg=0``) cut and pattern one gap; helical gears
    sweep and pattern one twisted tooth boss on a root-cylinder blank (requires
    ``root_relief=True``). ``backlash_mm`` widens each gap at the pitch circle;
    ``depth_dp`` overrides tooth depth DP (e.g. normal cutter DP with transverse
    ``dp``/``pa_deg``); ``long_addendum_mm`` extends tip radius; ``dedendum``
    sets root depth in units of ``1/depth_dp`` (1.157 for 14.5 deg, 1.25 for
    20 deg); ``profile_shift`` applies rack shift ``x`` to tooth thickness, tip,
    and root.
    """
    depth_dp = dp if depth_dp is None else depth_dp
    shift_in = profile_shift / depth_dp
    addendum_extra_in = 1.0 / depth_dp - 1.0 / dp + long_addendum_mm / IN + shift_in
    facts = gear_facts(teeth, dp, pa_deg, addendum_extra_in=addendum_extra_in)
    ra_mm = facts["Ra"] * IN
    pitch_r_in = teeth / dp / 2.0
    shift_thickness_in = 2.0 * shift_in * math.tan(math.radians(pa_deg))
    widen_rad = (backlash_mm / IN - shift_thickness_in) / (2.0 * pitch_r_in)
    root_r_in = (pitch_r_in - dedendum / depth_dp + shift_in) if root_relief else None
    if helix_deg and root_r_in is None:
        raise ValueError("helix_deg requires root_relief=True (additive tooth "
                         "area algebra assumes the root-arc floor)")

    from solidworks_mcp.adapters.base import ExtrusionParameters

    blank_r_mm = (root_r_in * IN) if helix_deg else ra_mm
    check("create_sketch blank", adapter.create_sketch("Front"))
    define_circle(adapter, 0.0, 0.0, blank_r_mm, "gear blank")
    ensure_fully_defined(adapter, "blank sketch")
    check("exit_sketch blank", adapter.exit_sketch())
    check(
        "extrude blank",
        adapter.create_extrusion(ExtrusionParameters(depth=face_width)),
    )
    v_blank = math.pi * blank_r_mm**2 * face_width
    volume_check(adapter, "blank", v_blank, 0.005 * v_blank)

    gap_area = gap_area_in_disc_ext(
        teeth, dp=dp, pa_deg=pa_deg, widen_rad=widen_rad, root_r_in=root_r_in,
        addendum_extra_in=addendum_extra_in,
    )
    if not helix_deg:
        gap_cut = cut_tooth_gap(
            adapter, facts, face_width + 1.0,
            widen_rad=widen_rad, root_r_in=root_r_in,
        )
        seeds: list[str] = [gap_cut.data.name]
        # Verify the seed cut removed one full gap before patterning.
        v_seeded = v_blank - gap_area * IN**2 * face_width
        v_gear = v_blank - teeth * gap_area * IN**2 * face_width
    else:
        twist_deg = math.degrees(
            face_width * math.tan(math.radians(helix_deg)) / (pitch_r_in * IN))
        seeds = [boss_tooth_swept(
            adapter, facts, face_width,
            twist_deg=twist_deg,
            rotate_rad=-math.radians(twist_deg) / 2.0,  # z=0 phase: mid-face = design azimuth
            widen_rad=widen_rad, root_r_in=root_r_in,
        )]
        # Verify one swept tooth adds the exact gap complement (a flipped path
        # leaves the embedded root sliver disjoint and trips this gate).
        tooth_area = (
            math.pi * (facts["Ra"] ** 2 - root_r_in**2) / teeth - gap_area
        )
        v_seeded = v_blank + tooth_area * IN**2 * face_width
        v_gear = v_blank + teeth * tooth_area * IN**2 * face_width
    volume_check(adapter, "seeded tooth/gap", v_seeded, 1.0)

    pattern = pattern_about_z(adapter, seeds, teeth, ra_mm, face_width / 2.0)
    volume = volume_check(adapter, "toothed disc", v_gear, 0.01 * v_gear)
    return ToothedDisc(volume, (*seeds, str(pattern.name)))


def build_stock_form_gear(
    adapter: Any,
    profile: StockFormProfile,
    face_width: float,
    *,
    rotate_rad: float | None = None,
    screw_sweep_bound_mm: float | None = None,
) -> ToothedDisc:
    """Author a disc from its actual finite translated stock-tool profile.

    Spur profiles cut one gap through the blank. Helical profiles sweep the
    complete material sector, including the translated root-floor lobes.
    Both routes pattern the physical count and consume the core area oracle.
    ``rotate_rad`` locates the gap bisector at mid-face; its default pi/N
    retains a tooth centred on +X. This is the nominal normal-section screw
    sweep, not a claim about the envelope of a finite disc cutter.
    Helical callers must pass ``screw_sweep_bound_mm``, the native flank
    distance their own spec derives from its documented error budget; the
    shared tier owns no tolerance.
    """
    from solidworks_mcp.adapters.base import ExtrusionParameters

    if profile.helix_angle_deg:
        if screw_sweep_bound_mm is None:
            raise ValueError("helical stock-form gear requires screw_sweep_bound_mm")
        return _build_helical_stock_form_gear(
            adapter, profile, face_width, rotate_rad=rotate_rad,
            sweep_bound_mm=screw_sweep_bound_mm,
        )
    if not math.isfinite(face_width) or face_width <= 0.0:
        raise ValueError("stock-form gear face width must be positive and finite")
    rotation = math.pi / profile.teeth if rotate_rad is None else rotate_rad
    cosine, sine = fmt(math.cos(rotation)), fmt(math.sin(rotation))
    radius = profile.blank_radius_mm
    clearance = max(R_CLEAR_IN * IN, radius + 1.0)
    # Main's cut_tooth_gap creation order and fix escalation, role for role.
    segments = profile.cut_order_native_segments(
        unit_scale=1.0 / IN, clearance_radius_mm=clearance
    )
    gap_area = profile.gap_area_mm2
    blank_area = math.pi * radius**2
    if not 0.0 < profile.teeth * gap_area < blank_area:
        raise ValueError("stock-form gaps must leave positive toothed-disc material")

    check("create_sketch stock blank", adapter.create_sketch("Front"))
    define_circle(adapter, 0.0, 0.0, radius, "gear blank")
    ensure_fully_defined(adapter, "blank sketch")
    check("exit_sketch stock blank", adapter.exit_sketch())
    check(
        "extrude stock blank",
        adapter.create_extrusion(ExtrusionParameters(depth=face_width)),
    )
    blank_volume = blank_area * face_width
    volume_check(adapter, "blank", blank_volume, 0.005 * blank_volume)

    check("create_sketch stock gap", adapter.create_sketch("Front"))
    gap_curves = []
    for segment in segments:
        gap_curves.append(
            equation_curve(
                adapter,
                segment.name,
                f"({segment.x}) * {cosine} - ({segment.y}) * {sine}",
                f"({segment.x}) * {sine} + ({segment.y}) * {cosine}",
            )
        )
    ensure_fully_defined(
        adapter, "stock gap sketch", fix_entities=gap_curves, allow_fix_escalation=True
    )
    check("exit_sketch stock gap", adapter.exit_sketch())
    seed = check(
        "cut stock tooth gap",
        adapter.create_cut_extrude(ExtrusionParameters(depth=face_width + 1.0)),
    )
    seeded_volume = blank_volume - gap_area * face_width
    expected_volume = blank_volume - profile.teeth * gap_area * face_width
    volume_check(adapter, "seeded tooth/gap", seeded_volume, 1.0)
    pattern = pattern_about_z(
        adapter, seed.name, profile.teeth, radius, face_width / 2.0
    )
    volume = volume_check(
        adapter, "toothed disc", expected_volume, 0.01 * expected_volume
    )
    return ToothedDisc(volume, (seed.name, str(pattern.name)))


def _build_helical_stock_form_gear(
    adapter: Any,
    profile: StockFormProfile,
    face_width: float,
    *,
    rotate_rad: float | None,
    sweep_bound_mm: float,
) -> ToothedDisc:
    """Sweep one actual finite stock tooth onto a cylinder through its feet.

    Farm run 20261009T214825987Z: the whole-pitch material sector made each
    patterned copy share its twisted seam faces with both neighbours, and
    the circular pattern failed. Main's helical recipe (``boss_tooth_swept``)
    patterns a tooth that never touches its neighbours; this does the same
    with the stock profile. The gap floor between teeth becomes the
    foot-radius cylinder instead of the translated root arc, so refuse when
    the two differ by more than ``_ROOT_CYLINDER_BOUND_MM``.
    """
    from solidworks_mcp.adapters.base import ExtrusionParameters

    if not math.isfinite(face_width) or face_width <= 0.0:
        raise ValueError("stock-form gear face width must be positive and finite")
    root_spread = profile.root_radius_max_mm - profile.root_radius_min_mm
    if root_spread > _ROOT_CYLINDER_BOUND_MM:
        raise ValueError(
            f"stock root arc departs {root_spread:.4f} mm from a cylinder;"
            f" the swept-tooth recipe allows {_ROOT_CYLINDER_BOUND_MM} mm"
        )
    base_radius = profile.foot_radius_mm
    gap_area = profile.gap_area_mm2
    blank_area = math.pi * profile.blank_radius_mm**2
    base_area = math.pi * base_radius**2
    tooth_area = (blank_area - base_area) / profile.teeth - gap_area
    if not math.isfinite(tooth_area) or tooth_area <= 0.0:
        raise ValueError("stock-form tooth must leave positive material")
    twist_rad = (
        face_width * math.tan(math.radians(profile.helix_angle_deg))
        / profile.pitch_radius_mm
    )
    midface_phase = (
        0.0 if rotate_rad is None else rotate_rad - math.pi / profile.teeth
    )
    segments = profile.tooth_body_segments(
        unit_scale=1.0 / IN,
        embed_radius_mm=base_radius - _TOOTH_EMBED_MM,
        rotate_rad=midface_phase - twist_rad / 2.0,
    )
    check("create_sketch stock base", adapter.create_sketch("Front"))
    define_circle(adapter, 0.0, 0.0, base_radius, "gear blank")
    ensure_fully_defined(adapter, "blank sketch")
    check("exit_sketch stock base", adapter.exit_sketch())
    check(
        "extrude stock base",
        adapter.create_extrusion(ExtrusionParameters(depth=face_width)),
    )
    base_volume = base_area * face_width
    volume_check(adapter, "blank", base_volume, 0.005 * base_volume)

    check("create_sketch stock tooth", adapter.create_sketch("Front"))
    curves = [
        equation_curve(adapter, segment.name, segment.x, segment.y)
        for segment in segments
    ]
    ensure_fully_defined(
        adapter, "stock tooth", fix_entities=curves, allow_fix_escalation=True
    )
    check("exit_sketch stock tooth", adapter.exit_sketch())
    name_last_feature(adapter, "StockToothProfile")
    seed = _sweep_tooth_sketch(
        adapter, face_width, twist_deg=math.degrees(twist_rad)
    )
    # gap_area below the foot circle (the root dip) is at most root_spread
    # deep over one gap: < 0.005 mm * 2 mm * face, far inside the 1 mm^3 gate.
    seeded_volume = base_volume + tooth_area * face_width
    volume_check(adapter, "seeded tooth/gap", seeded_volume, 1.0)
    assert_stock_screw_sweep_phase(
        adapter, profile, face_width, midface_tooth_phase_rad=midface_phase,
        tolerance_mm=sweep_bound_mm,
    )
    pattern = pattern_about_z(
        adapter, seed, profile.teeth, profile.blank_radius_mm, face_width / 2.0
    )
    expected_volume = (blank_area - profile.teeth * gap_area) * face_width
    volume = volume_check(
        adapter, "toothed disc", expected_volume, 0.01 * expected_volume
    )
    return ToothedDisc(volume, (seed, str(pattern.name)))


def _stock_flank_samples(profile: Any) -> tuple[tuple[int, float, tuple[float, float]], ...]:
    """Sample the core's actual blank-clipped finite flank, never extrapolate it."""
    low = profile.flank_parameter_min
    high = profile.flank_parameter_max
    if high <= low:
        raise ValueError("stock screw sweep has no active finite flank interval")
    return tuple(
        (side, parameter, profile.flank_point(parameter, side=side))
        for side in (-1, 1)
        for parameter in (
            low + (high - low) / 4.0,
            low + 3.0 * (high - low) / 4.0,
        )
    )


def assert_stock_screw_sweep_phase(
    adapter: Any,
    profile: Any,
    face_width: float,
    *,
    midface_tooth_phase_rad: float = 0.0,
    tolerance_mm: float,
) -> None:
    """Measure actual solid flank points at quarter/mid-face stations.

    Volume cannot distinguish the wrong hand, no twist, or a wrong phase.
    Query trimmed native faces, not the input sketch or sweep's option bag.
    ``tolerance_mm`` is the caller's native sweep-fidelity bound (the twisted
    sweep's surface sag), not a machining band. A wrong hand, missing twist or
    wrong phase displaces the quarter-face flank by tenths of a millimetre.
    """
    if not math.isfinite(tolerance_mm) or tolerance_mm <= 0.0:
        raise ValueError("stock screw-sweep tolerance must be positive and finite")
    if not math.isfinite(face_width) or face_width <= 0.0:
        raise ValueError("stock screw-sweep face width must be positive and finite")
    part = _early_bound(adapter.currentModel, "IPartDoc")
    bodies = tuple(part.GetBodies2(0, False) or ())
    if len(bodies) != 1:
        raise RuntimeError(f"stock screw sweep requires one solid body, found {len(bodies)}")
    body = _early_bound(bodies[0], "IBody2")
    faces = tuple(_early_bound(face, "IFace2") for face in (body.GetFaces() or ()))
    if not faces:
        raise RuntimeError("stock screw sweep has no native faces")
    twist_per_mm = (
        math.tan(math.radians(profile.helix_angle_deg)) / profile.pitch_radius_mm
    )
    samples = _stock_flank_samples(profile)
    records = []
    mismatches = []
    for fraction in (0.25, 0.5, 0.75):
        z = face_width * fraction
        phase = midface_tooth_phase_rad + (z - face_width / 2.0) * twist_per_mm
        for side, parameter, (x, y) in samples:
            # A seed tooth lies between two gaps: its lower flank is the
            # upper flank of gap -pi/N, and conversely for its upper flank.
            angle = phase - side * math.pi / profile.teeth
            cosine, sine = math.cos(angle), math.sin(angle)
            expected = (x * cosine - y * sine, x * sine + y * cosine, z)
            nearest = None
            distance = math.inf
            for face in faces:
                raw = face.GetClosestPointOn(*(value / 1000.0 for value in expected))
                if raw is None or len(raw) != 5:
                    raise RuntimeError("stock screw-sweep native closest-point query failed")
                candidate = tuple(float(value) * 1000.0 for value in raw[:3])
                if not all(math.isfinite(value) for value in candidate):
                    raise RuntimeError("stock screw-sweep native closest point is nonfinite")
                candidate_distance = math.dist(expected, candidate)
                if candidate_distance < distance:
                    distance, nearest = candidate_distance, candidate
            records.append(
                {
                    "face_fraction": fraction,
                    "flank_side": side,
                    "flank_parameter": parameter,
                    "expected_xyz_mm": expected,
                    "native_xyz_mm": nearest,
                    "distance_mm": distance,
                }
            )
            if distance > tolerance_mm:
                mismatches.append(
                    f"z/face={fraction:g}, side={side}, u={parameter:.9g}: "
                    f"native flank distance {distance:.9g} mm"
                )
    _telemetry.info(
        "crank.stock_screw_sweep_phase "
        + json.dumps(
            {
                "physical_teeth": profile.teeth,
                "reference_teeth": profile.template.reference_teeth,
                "helix_angle_deg": profile.helix_angle_deg,
                "tolerance_mm": tolerance_mm,
                "points": records,
            },
            sort_keys=True,
        )
    )
    if mismatches:
        raise RuntimeError("stock screw-sweep phase mismatch: " + "; ".join(mismatches))
