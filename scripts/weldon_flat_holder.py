# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = ["cadquery"]
# ///
"""Printable holder for grinding a Weldon flat on a 1/2 in shank.

Frame (inches; exported in mm): x along the shank / wheel axis (+ right),
y toward the wheel (+ back), z up, z = 0 on the tool-rest top.
x = 0 is the RIGHT face of the wheel; the wheel spans x = -WHEEL_W .. 0.

The shank lies parallel to the wheel axis, shank end to the left against a
stop, flutes to the right past the rest. The lip hooks the rest's right edge,
which fixes the flat's axial position: the wheel's mid-width lands on the
flat's centre, FLAT_CENTRE from the shank end. That is where the owner's factory
flat sits (scaled from a photo, 2026-12-21); a standard NAS986 flat is centred
.165 in nearer the flutes (V + W/2 = .891 + .331/2 = 1.056).

The 1/4-20 nut sits in a pocket open on the arm's UNDERSIDE (insert it from
below with the shank out), so the plastic roof above it reacts the clamp load.

Shop jig, not a part of the machine: it is in no doit task and no release.
Kept despite AGENTS.md's no-CadQuery rule by owner ruling 2026-12-17 (Pedro);
that rule covers stand-ins for shipped SolidWorks parts.
"""
import sys
from pathlib import Path

import cadquery as cq

IN = 25.4

# Inputs
SHANK_D = 0.500
FLAT_CENTRE = 0.890    # shank end -> centre of flat, matched to the owner's cutter
NAS_X = 0.440          # diameter-to-flat (+0/-.015)
WHEEL_W = 0.500        # Shars 505-3342 D1A1 6 x 1/2 x 1-1/4: rim width = T
REST_EDGE_X = 0.4725   # rest right edge, right of the wheel's right face

# Holder geometry
FLOOR = 0.20           # plastic under the shank
FRONT_Y = -0.90        # front face of the block
BACK_Y = 0.10          # back face; finished flat plane is at y = X - D/2 = .19
WALL_Y = -SHANK_D / 2  # front seat wall touches the shank here
WALL_TOP = 0.80
LIP_T = 0.15
LIP_DROP = 0.30
STOP_T = 0.20
ARM_WHEEL_GAP = 0.09   # arm right end to the wheel's left face
NUT_WALL = 0.09        # plastic between the nut pocket and the arm's right end
ARM_GAP = 0.05
ARM_T = 0.40
ARM_BACK_Y = 0.40      # solid back wall behind the nut pocket
SCREW_Y = 0.03         # just behind top dead centre: biases shank into WALL_Y
SCREW_HOLE = 0.270     # 1/4-20 clearance
NUT_AF = 0.4375 + 0.012
NUT_DEPTH = 0.24
RELIEF_X = 0.25        # right of here the seat clears the flutes
RELIEF = 0.06

AXIS_Z = FLOOR + SHANK_D / 2
SHANK_END_X = -WHEEL_W / 2 - FLAT_CENTRE
X_LEFT = SHANK_END_X - STOP_T
X_RIGHT = REST_EDGE_X + LIP_T
ARM_Z0 = AXIS_Z + SHANK_D / 2 + ARM_GAP
ARM_Z1 = ARM_Z0 + ARM_T
ARM_X0 = X_LEFT        # over the end stop too, for a full wall left of the nut
ARM_X1 = -WHEEL_W - ARM_WHEEL_GAP


def box(x0, x1, y0, y1, z0, z1):
    return (
        cq.Workplane("XY")
        .box(x1 - x0, y1 - y0, z1 - z0, centered=False)
        .translate((x0, y0, z0))
    )


body = (
    box(X_LEFT, X_RIGHT, FRONT_Y, BACK_Y, 0, FLOOR)                     # floor
    .union(box(X_LEFT, X_RIGHT, FRONT_Y, WALL_Y, 0, WALL_TOP))          # front wall
    .union(box(X_LEFT, SHANK_END_X, FRONT_Y, BACK_Y, 0, AXIS_Z + 0.15))  # end stop
    .union(box(REST_EDGE_X, X_RIGHT, FRONT_Y, BACK_Y, -LIP_DROP, 0))     # rest lip
    .union(box(ARM_X0, ARM_X1, FRONT_Y, WALL_Y, 0, ARM_Z1))             # arm post
    .union(box(ARM_X0, ARM_X1, FRONT_Y, ARM_BACK_Y, ARM_Z0, ARM_Z1))     # clamp arm
)

screw_x = ARM_X1 - NUT_WALL - NUT_AF / 2
hole = (
    cq.Workplane("XY")
    .circle(SCREW_HOLE / 2)
    .extrude(ARM_T + 0.2)
    .translate((screw_x, SCREW_Y, ARM_Z0 - 0.1))
)
nut = (
    cq.Workplane("XY")
    .polygon(6, NUT_AF / 0.8660254)
    .extrude(NUT_DEPTH + 0.05)
    .rotate((0, 0, 0), (0, 0, 1), 30)      # flats face the arm's ends
    .translate((screw_x, SCREW_Y, ARM_Z0 - 0.05))
)
body = body.cut(hole).cut(nut)

# The flutes start about 1.54 in from the shank end: keep them off the plastic.
body = body.cut(box(RELIEF_X, X_RIGHT + 0.01, WALL_Y - RELIEF, BACK_Y + 0.01,
                    FLOOR - RELIEF, WALL_TOP + 0.01))

# Wheel-face witness notches on the front-wall top, to sight the setup.
for wx in (-WHEEL_W, 0.0):
    body = body.cut(box(wx - 0.015, wx + 0.015, FRONT_Y - 0.01, WALL_Y + 0.01,
                        WALL_TOP - 0.04, WALL_TOP + 0.01))

part = body.val().scale(IN)
out = Path(sys.argv[1] if len(sys.argv) > 1 else "weldon-flat-holder-half-inch.stl")
cq.exporters.export(cq.Workplane().add(part), str(out), tolerance=0.01,
                    angularTolerance=0.1)
bb = part.BoundingBox()
print(f"wrote {out}")
print(f"bbox mm: {bb.xlen:.2f} x {bb.ylen:.2f} x {bb.zlen:.2f}")
print(f"shank end x = {SHANK_END_X:.4f} in; wheel covers {FLAT_CENTRE - WHEEL_W / 2:.3f}-"
      f"{FLAT_CENTRE + WHEEL_W / 2:.3f} in from shank end")
print(f"back face y = {BACK_Y:.3f} in; finished flat plane y = {NAS_X - SHANK_D / 2:.3f} in")
