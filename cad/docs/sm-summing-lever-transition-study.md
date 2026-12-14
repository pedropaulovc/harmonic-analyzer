# Summing-lever (`MHA-SM-03`) transition study

Tracks #4541. The gray-iron summing lever (`sm-summing-lever`, `MHA-SM-03`)
consists of:

- a solid `Ø1.00` (`R.50`, `12.70 mm`) pivot barrel spanning `Z -3.25..+3.00`
  (`-82.55..+76.20 mm`) with two bonded 4140 HT hex knife-edge inserts seated
  in top end slots;
- a uniform `7.0 mm` (`.28`) `+X` coefficients plate centred on `Y = 0`
  (`Y ±3.50 mm`, `X 0..1.75` / `44.45 mm`) carrying the `20X #6-32`
  channel-spring anchor taps at `X = 39.85 mm`;
- a uniform `7.0 mm` (`.28`) `-X` concave summation web centred on `Y = 0`,
  bounded by two equal-radius side arcs sweeping from the pivot barrel ends to
  the counter-spring anchor boss;
- three `.20` (`5.08 mm`) transverse ribs (`EdgeRibFront`, `MiddleRib`,
  `EdgeRibBack`) wrapping the pivot barrel at `R.60` (`15.24 mm`) and tapering
  tangentially to `X = 1.41` (`35.814 mm`) on `+X`, with `MiddleRib` also
  carrying symmetric `11.5°` counter flanks tapering into the `-X` web at
  `X = -59.054 mm`; and
- a `Ø.75 x .75` (`R9.525 x 19.05 mm`) `-X` counter-spring anchor boss at
  `X = -3.00` (`-76.20 mm`), through-tapped `#10-24`.

## Underside visual mismatch and native revision

In the museum underside photograph (`references/albert-michelsons-harmonic-analyzer/ch18_images/page001_img01.png`)
and the spring-bank oblique (`ch17_images/page002_img06.jpeg`), the original
cast-iron lever shows continuous, generous cast fillets where the pivot barrel
meets both the `-X` summation web and `+X` coefficients plate, where the three
transverse ribs meet the plate and web, and where the `-X` anchor boss rises
from the web. Previously only the four `RibRing` tori, `WebBossCornerFillets`,
and `CounterWebSideRootFillets` carried `R.13` (`3.302 mm`, `MILLED_CORNER_R`),
while the remaining seven concave body-root families used the sharp `R.040`
(`1.016 mm`) title-block ceiling, making the underside read boxy and planar.

This revision preserves all functional datums, axes, knife-insert slots and
stubs (keeping Detail E's explicit `END R.19, FLOOR R.040 MAX`), `20X #6-32`
spring taps, `#10-24` boss top/bottom seats, `#2-56` magnifying-bracket
receiver taps, minimum walls, and `±Y` mirror symmetry, while upgrading all
seven remaining concave body-root fillet families and the six in-sketch `+X`
rib-flank runouts at `X = 1.41` to the existing `R.13` (`3.302 mm`, `.12-.14`
title-block `.XX` band) cast-blend radius (delegated ruling 2026-12-14
following owner precedent `Q28 A / Q28b A`, `#2144`, `#4541`):

- `CounterWebTopRootFillets` and `CounterWebUndersideRootFillets` (pivot
  barrel to `-X` summation web, both sides);
- `CoefficientTopRootFillets` and `CoefficientUndersideRootFillets` (pivot
  barrel to `+X` coefficients plate, both sides);
- `RibCounterRootFillets` (middle rib flanks to `-X` web, both sides);
- `RibRootFillets` (all three ribs' inner walls to `+X` plate, both sides);
- `CounterWebJunctionFillets` (`-X` anchor boss base rim and middle-rib `-X`
  flank creases into the `-X` web, both sides); and
- `EdgeRibFront`/`EdgeRibBack`/`MiddleRib` upper and lower `+X` flank runouts
  into the coefficients plate at `X = 1.41`.

## Interfaces, clearances, and CNC manufacturability

- **Anchor boss seat:** the boss protrudes `6.025 mm` above and below the
  `Y ±3.50 mm` web; `R.13` (`3.302 mm`) leaves `2.723 mm` of cylindrical boss
  wall below each `Y = ±9.525 mm` seat and `3.98 mm` of flat web between the
  boss fillet (`X = -63.373 mm`) and the middle-rib crease fillet
  (`X = -59.388 mm`).
- **Magnifying-bracket receivers (`#2-56`):** the `+X` longitudinal fillet
  cylinder terminates tangentially on the plate at `X = 14.484 mm`, inboard of
  the worst-case receiver pilot inner boundary (`receiver_inner_x = 14.718 mm`),
  and every fillet face remains strictly outside the plate (`|Y| >= 3.50 mm`,
  more than `2.26 mm` vertically clear of the pilot row at `Y = 0.249 mm`).
- **Channel-spring taps (`20X #6-32`):** `RibRootFillets` remains strictly
  inside `X <= 35.814 mm` (`RIB_REACH`), clear of the `X = 39.85 mm` tap row,
  and clear of the `X = 25.4 mm` datum-C 3D-probe touch points.
- **`-X` web side arcs:** `RibCounterRootFillets` maintains at least
  `14.50 mm` margin to both concave web side arcs along its full run.
- **PM-30MV CNC surfacing:** `R.13` (`3.302 mm`) exceeds the owned `1/4 in`
  carbide ball end mill radius (`3.175 mm`). `cad/process/sm_summing_lever/cam.py`
  (`sm-summing-lever-05-side-a-round` and mirrored `-10-side-b-round`) natively
  3D-surfaces all body transitions on both sides with zero new tooling and zero
  hand blending.

The revision is verified by native SolidWorks farm rebuild, assembly soundness,
FreeCAD CAM repost, automated machinist review, and matched-camera
Before/After renders against `ch18_images/page001_img01.png` and
`ch17_images/page002_img06.jpeg`.
