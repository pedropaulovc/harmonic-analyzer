r"""MHA-PD-VN-63 transgear-pivot-spring: McMaster 9715K43 stock curved disc spring.

PURE DATA, no SolidWorks/COM calls and no ``build_*`` module in its import
closure.  One curved disc spring sits on the MHA-PD-VN-57 pivot shoulder screw's
shoulder, between the underside of its head and the floor of the MHA-PD-18
transgear arm's spot face; squeezed there, it preloads the arm forward onto
the MHA-PD-20 pivot spacer.

Catalogue (mcmaster.com/9715K43, read live 2026-10-02): Curved Disc Springs,
for 0.190 in shaft diameter; ID 0.200 in, OD 0.423 in, thickness 0.0113 in,
height 0.047 in (free); compressed height 0.027 in and deflection 0.020 in at
the 9 lb working load; high-carbon steel; disc spring type "Curved"; pack of
10, $10.11.  The page states no flat load and no rate, says the spring has
"only two contact points" and that these springs cannot be stacked to raise
the working load.

Part frame: spring axis local +Z, single-axis cylindrical bow along local Y.
``Default`` models the spring as installed at the nominal room under the screw
head: its two outer-rim contact points sit on z = 0 (the arm's spot-face floor)
at y = +/-OD/2 and its crest sits at z = MODEL_HEIGHT along y = 0 (under the
screw head), between the catalogue working height and the free height.
``SUPPLIER_STOCK_CONFIGURATION`` models the same curved disc spring in its
as-supplied free state at z = FREE_HEIGHT for the purchased-part sheet.
"""

from __future__ import annotations

import math

MM_PER_IN = 25.4
N_PER_LBF = 4.4482216

SKU = "9715K43"
COUNT = 1

ID = 0.200 * MM_PER_IN  # 5.08
OD = 0.423 * MM_PER_IN  # 10.7442
THICKNESS = 0.0113 * MM_PER_IN  # 0.28702
FREE_HEIGHT = 0.047 * MM_PER_IN  # 1.1938
WORKING_HEIGHT = 0.027 * MM_PER_IN  # 0.6858, compressed at the working load
WORKING_DEFLECTION = 0.020 * MM_PER_IN  # 0.508
WORKING_LOAD_N = 9.0 * N_PER_LBF  # 40.03
# [INFERENCE: linear] The page gives one load point, no rate.
RATE_N_PER_MM = WORKING_LOAD_N / WORKING_DEFLECTION  # 78.81
# The installed height at the nominal room under the MHA-PD-VN-57 head (room
# 0.71..0.92 at the printed corners, inside the catalogue deflection);
# transgear_hanger_joints.SPRING_ROOM_NOMINAL asserts it.  0.7912 since the
# MHA-PD-18 spot-face floor went on the .001 grid at .272 (owner direction
# 2026-12-20, #2144 R18; was 0.80 under the 6.9 mm floor).  Load there
# 31.7 N, (FREE_HEIGHT - INSTALLED_HEIGHT) x RATE [INFERENCE: linear].
INSTALLED_HEIGHT = 0.7912
# The Default configuration shows the installed state.
MODEL_HEIGHT = INSTALLED_HEIGHT

# As-supplied free-state configuration used by the purchased-part drawing.
SUPPLIER_STOCK_CONFIGURATION = "AS SUPPLIED STOCK"
# Blank overshoot past OD/2 so the outer cylindrical trim never runs tangent to
# the arch blank's end faces.
ARCH_BLANK_MARGIN = 1.0
OUTER_TRIM_MARGIN = 2.0

# Transformed-frame hidden reference sketches whose native dimensions sit on
# the as-supplied solid's real edges (imported by draw_pd_vn_transgear_pivot_spring).
SUPPLIER_REFERENCE_DIMENSIONS = {
    "SupplierPlanRef": ("SupplierID", "SupplierOD"),
    "SupplierHeightRef": ("SupplierFreeHeight", "SupplierThickness"),
}

# Catalogue prints .200 ID, .423 OD, .047 free height, and .011 thickness
# (rounding native .0113 in strip thickness).
SHAFT_DIA = 0.190 * MM_PER_IN
SUPPLIER_DRAWING_URL = (
    "https://www.mcmaster.com/mvC/Library/CAD2/20260115/90C63C6C/"
    "9715K43_Curved%20Disc%20SpringsX.GIF"
)
SUPPLIER_DRAWING_UNITS = "in"
# Read-only source provenance; no vendor asset is downloaded or loaded by the build.
SUPPLIER_NATIVE_URL = (
    "https://www.mcmaster.com/mvC/Library/CAD2/20260115/0FAE8731/"
    "9715K43_Curved%20Disc%20Springs.SLDPRT"
)
SUPPLIER_NATIVE_SHA256 = "30ffa536a8a0b2531d8f1711fddbd8089ed58caee40448ff34addd8d4a9f8822"
SUPPLIER_DRAWING_PRECISION = {
    "ID": 3, "OD": 3, "FREE_HEIGHT": 3, "THICKNESS": 3,
    "WORKING_HEIGHT": 3, "SHAFT_DIA": 2,
}
SUPPLIER_APPLICATION_DIMENSIONS = ("WORKING_HEIGHT", "SHAFT_DIA")

if not math.isclose(FREE_HEIGHT - WORKING_DEFLECTION, WORKING_HEIGHT):
    raise AssertionError("9715K43 free height, deflection and working height disagree")
if not THICKNESS < WORKING_HEIGHT <= MODEL_HEIGHT < FREE_HEIGHT:
    raise AssertionError("9715K43 modelled height is outside the working range")


def arch_geometry(height_mm: float = MODEL_HEIGHT) -> tuple[float, float, float]:
    """Concentric cylindrical arch parameters (R_inner, R_outer, center_y), mm.

    The inner (concave) arc passes through (+/-OD/2, 0) -- the two outer-rim
    contact points -- and the outer (convex) arc crests at (0, height_mm) with
    uniform radial wall thickness THICKNESS = R_outer - R_inner.
    """
    if not height_mm > THICKNESS:
        raise ValueError(f"curved disc spring height {height_mm} must exceed {THICKNESS}")
    r_outer = OD / 2.0
    sagitta = height_mm - THICKNESS
    inner_radius = (r_outer**2 + sagitta**2) / (2.0 * sagitta)
    outer_radius = inner_radius + THICKNESS
    center_y = sagitta - inner_radius
    return inner_radius, outer_radius, center_y


def spring_volume(height_mm: float = MODEL_HEIGHT) -> float:
    """Exact volume (mm^3) of the cylindrically curved disc spring at ``height_mm``.

    Integrates the local axial thickness sqrt(R_o^2 - u^2) - sqrt(R_i^2 - u^2)
    times the annular chord length along the bow coordinate u in [0, OD/2].
    """
    inner_radius, outer_radius, _center_y = arch_geometry(height_mm)
    r_i, r_o = ID / 2.0, OD / 2.0

    def _simpson(a: float, b: float, steps: int, fn) -> float:
        h = (b - a) / steps
        total = fn(a) + fn(b)
        for index in range(1, steps):
            weight = 4.0 if index % 2 else 2.0
            total += weight * fn(a + index * h)
        return total * h / 3.0

    def _integrand(u: float) -> float:
        dz = math.sqrt(outer_radius**2 - u**2) - math.sqrt(inner_radius**2 - u**2)
        chord = 2.0 * math.sqrt(max(0.0, r_o**2 - u**2))
        if u < r_i:
            chord -= 2.0 * math.sqrt(max(0.0, r_i**2 - u**2))
        return dz * chord

    # Split at r_i where the inner-bore chord derivative is singular so both
    # sub-integrals remain smooth.
    part_inner = _simpson(0.0, r_i, 800, _integrand)
    part_outer = _simpson(r_i, r_o, 800, _integrand)
    return 2.0 * (part_inner + part_outer)
