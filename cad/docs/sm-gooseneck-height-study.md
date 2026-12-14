# Gooseneck height reconstruction study

> **Owner ruling 2026-12-13 (Pedro), Option C (Closes #4539):** Keep the
> released `1354.9 mm` (`1354.861 mm` neutral / `1355.432 mm` square)
> `MHA-SM-01` (`sm-gooseneck`) geometry and the qualified `MHA-SM-VN-51`
> (`McMaster 1330K524`) counter-spring unchanged. Do not lengthen the
> gooseneck leg, do not replace or shim the counter-spring, and preserve the
> owner-approved `41 in` `MHA-FR-03` frame-tube stock ruling. Zero SolidWorks
> rebuilds are required.

## Background

Issue #4539 compared the released model's overall height (`1354.9 mm` at
neutral, `1044.8 mm` frame-cap top) against the chapter-text callouts of
`1470 mm` overall height and `1070 mm` frame height — a `115.1 mm` nominal
gap at the gooseneck top. Before changing any released CAD geometry, this
study verified the assembly datums, counter-spring static-equilibrium limits,
primary reference photographs, tube-stock yield, and cantilever stiffness
against `origin/main` specs.

## Released geometry and assembly datums

All values below are read directly from the CAD source of truth on `main`:

| Quantity | Value | Source |
|---|---|---|
| Frame cap top (`CAP_TOP_Y`) | `1044.804 mm` (`41.134 in`) | `cad/scripts/fr_frame_attachment_spec.py` |
| Frame tube cut length (`TUBE_CUT_LENGTH`) | `1018.769 mm` (`40.109 in`, within `41 in` stock ruling) | `cad/scripts/fr_frame_attachment_spec.py` |
| `MHA-FR-02` hub bore (`HUB_BORE_BOTTOM_Y..TOP_Y`) | `991.819..1036.193 mm` (`44.374 mm` span) | `cad/scripts/top_frame_plane.py`, `fr_top_frame_spec.py`, `build_sm_summing_assembly.py` |
| Tube stock (`OnlineMetals 7322`, 4130-N seamless) | `12.700 mm` OD × `1.651 mm` wall (`1/2 in × 0.065 in`), `9.398 mm` bore | `cad/scripts/sm_gooseneck_geom.py` |
| Bend centreline radius (`BEND_R`) | `76.200 mm` (`3.000 in` CLR, `90°`) | `cad/scripts/sm_gooseneck_geom.py` |
| Straight leg length (`LEG_LENGTH`) | `416.560 mm` (`16.40 in`; `LEG_BOTTOM = -329.460 mm`, `LEG_TOP = 87.100 mm`) | `cad/scripts/sm_gooseneck_geom.py` |
| Straight arm (`TUBE_STRAIGHT` / `ARM_STRAIGHT`) | `11.920 mm` tube (`0.469 in`) / `27.160 mm` incl. `MHA-SM-05` plug head (`15.240 mm`) | `cad/scripts/sm_gooseneck_geom.py` |
| Spring eye eccentricity (`|SPRING_EYE_X|`) | `105.800 mm` from leg centreline | `cad/scripts/sm_gooseneck_geom.py` |
| Printed tube overall height / reach | `499.110 mm` (`19.65 in ±.10`) / `94.470 mm` (`3.72 in`, `.XX`) | `cad/scripts/sm_gooseneck_geom.py`, `sm_gooseneck_spec.py` |
| Neutral gooseneck origin / arm top | `1185.211 mm` / **`1354.861 mm`** (`1348.511 mm` arm axis) | `cad/config/machine/springs.yaml` |
| Square gooseneck origin / arm top | `1185.782 mm` / **`1355.432 mm`** (`1349.082 mm` arm axis) | `cad/config/machine/springs.yaml` |
| Leg engagement at neutral | `855.751..1272.311 mm` (`136.068 mm` below hub bore, `236.118 mm` straight leg above) | `cad/scripts/build_sm_summing_assembly.py` |

Raising the neutral arm top from `1354.861 mm` to `1470.000 mm` requires a
vertical shift of **`+115.139 mm` (`+4.533 in`)**. Note also that on the
preserved `1044.804 mm` frame (which is `25.2 mm` below `1070 mm` because of
the `41 in` tube-stock ruling), pushing the mast top to `1470.0 mm` yields a
mast-rise-to-frame ratio of `(1470.0 - 1044.8) / 1044.8 = 0.407`, overshooting
the `1470 / 1070` book ratio (`0.374`) rather than matching it (released
model: `0.297`).

## Counter-spring hard blocker (`MHA-SM-VN-51`, McMaster `1330K524`)

In the harmonic analyzer, the gooseneck's vertical position is **not** a free
cosmetic setting: the straight leg slides in the `MHA-FR-02` hub bore until
the counter-spring balances the 20-channel summing-bank moment, and the set
screw locks it at that equilibrium height (`cad/scripts/spring_mount_geom.py`).

From `cad/scripts/sm_vn_counter_spring_stock_geom.py`,
`cad/scripts/sm_vn_counter_spring_spec.py`, and
`cad/config/parts/sm-vn-counter-spring.yaml`:

- **Catalogue bounds (`McMaster 1330K524`):** `FREE_LENGTH_MM = 254.000 mm`
  (`10.00 in`), `MAX_LENGTH_MM = 421.615 mm` (`16.599 in`), spring rate
  `0.311726 N/mm` (`1.78 lbf/in`), initial tension `17.081 N` (`3.84 lbf`),
  `MAXIMUM_LOAD_N = 69.303 N` (`15.58 lbf`).
- **Released equilibrium (`1354.861 mm` neutral / `1355.432 mm` square):**
  - Neutral: installed inside-loop length **`346.104 mm`** at **`45.792 N`**
    (`75.510 mm` length headroom and `23.511 N` load headroom below catalogue
    maximum).
  - Square: installed inside-loop length **`346.676 mm`** at **`45.971 N`**.
- **At `1470.000 mm` (`+115.139 mm` extension):**
  - Required inside-loop length: `346.104 + 115.139 =` **`461.244 mm`**,
    exceeding `MAX_LENGTH_MM = 421.615 mm` by **`39.629 mm`** (rejected by
    `sm_vn_counter_spring_stock_geom.validate_length_mm`).
  - Linear extrapolated tension: **`81.684 N`** vs `MAXIMUM_LOAD_N = 69.303 N`
    (`+12.381 N` above maximum load), yielding the spring and breaking static
    equilibrium against the `45.79 N` channel-bank moment.

Because `1330K524` cannot physically reach `461.24 mm` or balance the bank
there, raising the gooseneck to `1470.0 mm` would force either (a) replacing
`MHA-SM-VN-51` with a non-catalogue / custom longer, softer spring, or (b)
inserting a `~115 mm` rigid hanger link in series with the spring.

## Primary reference photo check

Inspection of the book's upper-frame elevation
(`references/albert-michelsons-harmonic-analyzer/ch19_images/page001_img01.jpeg`)
and gooseneck-tip macro (`ch19_images/page001_img02.jpeg`) shows the dark
helical counter-spring coils spanning the **entire** vertical gap directly
from the summing-lever lower hook straight up to the double-loop eye riding on
the gooseneck shoulder screw (`MHA-SM-VN-56`). There is no rigid hanger link,
extension rod, or spacer in series with the spring, ruling out a `~115 mm`
hanger-link spacer.

## Stock yield and cantilever stiffness tradeoffs

1. **4130-N tube stock (`cad/scripts/test_sm_gooseneck_drawing.py`):**
   - Released developed length: `416.560 + (π/2) × 76.200 + 11.920 = 548.174 mm`
     (`21.582 in`), plus `3.000 in` trim allowance (`~2 in` bend tail + `~1 in`
     foot facing) = `624.374 mm` (`24.582 in`).
   - Cut from the bought `48.0 in` `OnlineMetals 7322` length, this leaves
     **`23.42 in` nominal (`23.29 in` worst-case at `-1/8 in` cut tolerance)**
     for a hand-pulled trial bend, clearing the owner's `>= 22.0 in`
     trial-piece ruling (`2026-11-22`, #2401).
   - Adding `+115.14 mm` (`+4.533 in`) increases the blank to `29.115 in` and
     cuts the leftover trial piece to **`18.89 in` nominal (`18.76 in`
     worst-case)** — failing the `>= 22.0 in` ruling by `3.24 in` and
     forcing a switch to `60 in` or `72 in` stock (`>= 51.24 in` required).
2. **Cantilever stiffness (`I = 894.06 mm⁴`, `E = 205 GPa`, `e = 105.80 mm`, `M = 4844.8 N·mm` at neutral `45.79 N`):**
   - The free straight leg above `HUB_BORE_TOP_Y` (`1036.193 mm` to bend entry
     tangent) grows from `236.118 mm` to `351.257 mm` (`1.488×`). The
     straight-leg bending pull-in `M·h² / (2·E·I)` grows **`2.21×`**, from
     **`0.74 mm`** to **`1.63 mm`** at neutral.
   - Including the `90°` bend (`R = 76.2 mm`, full arm-axis cantilever
     `312.32 → 427.46 mm`) via Castigliano's theorem, total horizontal tip
     pull-in at the spring eye grows **`1.87×`** (`1.29 → 2.42 mm`), pulling
     the counter-spring further off plumb, and vertical tip drop grows
     **`1.37×`** (`0.86 → 1.18 mm`).

## Options evaluated and final decision

| Option | Description | Counter-spring (`1330K524`) | Reference photo (`ch19/p001`) | Stock (`48 in` 4130-N) | Straight-leg pull-in (neutral) | Verdict |
|---|---|---|---|---|---|---|
| **A** | Lengthen leg `+115.14 mm` to `1470.0 mm` + re-source longer/softer spring | Fails `1330K524` (`461.24 > 421.61 mm`, `81.68 > 69.30 N`); requires new spring SKU + full recalibration | Full-height coils preserved only with non-stock spring | Fails (`18.8 in < 22.0 in` trial); needs `60"/72"` stock | `1.63 mm` (`2.21×`) | Rejected |
| **B** | Lengthen leg `+115.14 mm` to `1470.0 mm` + add `~115 mm` rigid hanger link | Keeps `1330K524` at `346.10 mm` | Contradicted: coils span full gap directly to shoulder screw | Fails (`18.8 in < 22.0 in` trial); needs `60"/72"` stock | `1.63 mm` (`2.21×`) | Rejected |
| **C** | **Keep released `1354.9 mm` geometry and `1330K524` spring** | **In-envelope (`346.10 mm`, `45.79 N`, `75.51 mm` headroom)** | **Full-height coils directly on shoulder screw** | **Passes (`23.4 in` nom. / `23.3 in` min. `>= 22.0 in`)** | **`0.74 mm` (`1.00×`)** | **Adopted (2026-12-13)** |

Visual before/after comparisons (full-machine front and side silhouettes
comparing the book reference, kept `1354.9 mm` assembly, and simulated
`+115.14 mm` overlay, plus an upper-frame comparison matching
`ch19_images/page001_img01.jpeg`) are attached to PR #4548. No part,
assembly, drawing, BOM, spring calibration, or traveler changes are required.
