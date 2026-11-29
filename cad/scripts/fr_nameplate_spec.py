r"""Shared geometry contract for the nameplate, its base seats, and the frame.

Pure data with no SolidWorks/COM imports. Read by three scripts that stay
decoupled from one another:

* ``build_fr_nameplate``: plate envelope and four corner screw stations
  (``SCREW_XY``, plate-local mm).
* ``build_fr_harmonic_base``: the same stations in the machine frame
  (``MOUNT_HOLE_XZ``) for the four #4-40 through-taps. Importing
  ``build_fr_nameplate`` would cause ``_buildgraph.module_deps_of`` to rebuild
  the base (root of every assembly) on every engraving edit.
* ``build_fr_frame_assembly``: mount transform (``MOUNT_POS``, ``MOUNT_EULER``,
  ``MOUNT_ROWS``) and screw stations for the four
  ``sh-vn-brass-fillister-screw`` components.

Mount transform (user ruling 2026-10-09; ch. 26 p.71 and ch. 30 p002/p003/p006):
the traced DXF outer outline scales to 3.95 x 1.79 in (#290 inch rebake) and
lies flat on the west (+X) end of the black base deck, engraved side up,
oriented for an operator standing west of the machine.

The decorated face is local +Z (``build_fr_nameplate`` extrudes in -Z so
engraving reads unmirrored). ``MOUNT_ROWS`` (euler [-90, 90, 0]) maps local +Z
-> +Y (engraving up), local +Y -> -X (text top toward interior), local +X
(3.95 length) -> -Z (front-to-back), and the .063 body (local -Z) onto the
deck. ``MOUNT_POS`` places the decorated-face origin corner (x=0, y=0): Y 2.063
seats the .063 body on the 2.000 deck, Z 1.975 centres the 3.95 span at z = 0,
and X 6.42 sets the west edge .16 inside the deck edge at x = 6.58 (spanning
x 4.63..6.42, clear of the rocker-arm-support foot).

Row convention (``_transforms.rows_from_euler`` / ``assert_component_placed``):
``MOUNT_ROWS[i]`` is the machine image of local axis ``i``, so local point
``p`` maps to ``MOUNT_POS + sum(p[i] * MOUNT_ROWS[i])``.
``build_fr_frame_assembly`` verifies the literal rows against
``rows_from_euler(MOUNT_EULER)`` at import.
"""

from __future__ import annotations

import _config
import sh_vn_brass_fillister_screw_spec as _screw
from _package_units import drawing_unit
from _printed_tolerance import printed_deviations

# The sheet prints decimal inch (issue #290, ``drawing_unit: in``).
UNIT = drawing_unit("parts/fr-nameplate", _config.parts("fr-nameplate"))

# Photo-traced DXF measurements prior to the 2026-10-09 rebake (mm).
# Keep full measured outer-loop height (the brief rounded to 39.892); stored as
# literals to avoid DXF/CAD dependencies at import.
DXF_OUTER_ORIGIN = (5.999999999999993, 7.5538435420827525)
DXF_OUTER_WIDTH = 88.0
DXF_OUTER_HEIGHT = 39.8923129158345
DXF_SCREW_XY = (
    (9.566587580494442, 11.120346180985667),
    (90.43341063179248, 11.120530788933703),
    (9.566585942787817, 43.87947345273603),
    (90.43340909641734, 43.879661102671),
)

# Plate envelope (build_fr_nameplate owns the remaining plate geometry).
# #290 rebake scales traced artwork to the nearest .01 grid pair (3.95 x 1.79;
# X and Y scale factors differ by 0.035%). Outline DXF defines the profile, so
# overall sizes print .XX.
PLATE_WIDTH = 100.33  # 3.95
PLATE_HEIGHT = 45.466  # 1.79
DXF_SCALE_X = PLATE_WIDTH / DXF_OUTER_WIDTH
DXF_SCALE_Y = PLATE_HEIGHT / DXF_OUTER_HEIGHT
PLATE_THICKNESS = 1.6002  # .063 C260 sheet (OnlineMetals 23624)
PLATE_THICKNESS_PRECISION = 3

# Shared mechanical installation limits. RV-03 in the nameplate registry keeps
# the cosmetic-joint shortfall: these bounds model the stock screw projecting
# through the plate.
SCREW_LENGTH_SHORT_ALLOWANCE = 0.02 * 25.4
SCREW_TIP_INCOMPLETE = 0.75 * _screw.BF_PITCH
SCREW_ENGAGEMENT_TARGET = 1.5 * _screw.SHANK_DIA
# The screw's external full-form projection past the plate. RV-03 states the
# installed overlap with the base receiver's full female thread instead
# (fr_harmonic_base_fasteners.NAMEPLATE_INSTALLED_FULL_THREAD_MIN, .133 MIN).
SCREW_FULL_THREAD_MIN = (
    _screw.SHANK_LEN
    - SCREW_LENGTH_SHORT_ALLOWANCE
    - (
        PLATE_THICKNESS
        + printed_deviations(PLATE_THICKNESS, PLATE_THICKNESS_PRECISION, unit=UNIT)[1]
    )
    - SCREW_TIP_INCOMPLETE
)

# Four slotted screw-head marks in the traced DXF, measured at each mark's
# combined contour bbox centre. The raised border's notches keep the heads
# off the recessed field.
HEAD_MARK_XY = tuple(
    ((x - DXF_OUTER_ORIGIN[0]) * DXF_SCALE_X, (y - DXF_OUTER_ORIGIN[1]) * DXF_SCALE_Y)
    for x, y in DXF_SCREW_XY
)
# Owner ruling 2026-10-15: nameplate holes and frame taps sit on the engraved
# head marks' corners for corner ligament (PR #1468 r3 review), each hole
# concentric with the outline's rounded corner. Every station prints .16 from
# its two edges, on the traced marks to within .0003: drilled at both printed
# station minima (.15) the hole keeps rule 17's .080 wall to the corner arc
# (fr_nameplate_drawing_spec.HOLE_LIGAMENT_WORST measures it on the DXF), and
# the heads cover the engraved marks. The base's through seats are spotted
# through the plate at assembly and derive from these stations through
# MOUNT_HOLE_XZ, so no receiver reads the stations closer than .XX.
SCREW_STATION = 4.064  # .16
SCREW_XY = (
    (SCREW_STATION, SCREW_STATION),
    (PLATE_WIDTH - SCREW_STATION, SCREW_STATION),
    (SCREW_STATION, PLATE_HEIGHT - SCREW_STATION),
    (PLATE_WIDTH - SCREW_STATION, PLATE_HEIGHT - SCREW_STATION),
)

# Mount transform in the machine frame (see module docstring).
MOUNT_POS = [163.068, 52.4002, 50.165]  # 6.42, 2.063, 1.975
MOUNT_EULER = [-90.0, 90.0, 0.0]
MOUNT_ROWS = [[0.0, 0.0, -1.0], [-1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]


def mount_point(local_xyz: tuple[float, float, float]) -> tuple[float, float, float]:
    """Machine coordinates of a plate-local point under the mount transform."""
    return tuple(
        MOUNT_POS[k] + sum(local_xyz[i] * MOUNT_ROWS[i][k] for i in range(3))
        for k in range(3)
    )


# Decorated (front) face outward normal (local +Z) in machine frame is +Y
# (face up); back face faces -Y onto the deck.
MOUNT_NORMAL = tuple(MOUNT_ROWS[2])
# Machine y of decorated front face (screw-head seat) and back face (deck
# seat); both lie horizontal since MOUNT_NORMAL is +Y.
MOUNT_FRONT_Y = MOUNT_POS[1]
MOUNT_BACK_Y = mount_point((0.0, 0.0, -PLATE_THICKNESS))[1]  # 50.8
# Machine-frame screw axes mapped through MOUNT_ROWS (x = MOUNT_POS[0] - y_local,
# z = MOUNT_POS[2] - x_local); tapped into the base deck along -Y.
MOUNT_HOLE_XZ = tuple(
    (pt[0], pt[2]) for pt in (mount_point((x, y, 0.0)) for x, y in SCREW_XY)
)

if MOUNT_NORMAL != (0.0, 1.0, 0.0):
    raise AssertionError(f"nameplate does not lie flat face-up: normal {MOUNT_NORMAL}")
if any(abs(mount_point((x, y, 0.0))[1] - MOUNT_FRONT_Y) > 1e-12 for x, y in SCREW_XY):
    raise AssertionError(
        "nameplate screw stations are not coplanar with the front face"
    )
