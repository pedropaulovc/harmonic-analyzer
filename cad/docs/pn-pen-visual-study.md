# Pen carriage balance, drag & proportion audit

Tracks #4542 (PR #4551).

## Owner ruling (2026-12-13)

**Retain the balanced Option C brass carriage (`MHA-PN-05` + `MHA-PN-01` + full-size Sharpie Fine Point `30051`) without modifying any machined brass part, drawing, or CAM program.**

Rationale:

1. **The Illinois pen assembly in book ch. 24 (pp. 62–65) is itself a modern replacement**, not original 1898 hardware (the University of Illinois machine uses a modern Sharpie Mini mounted in a compact brass block). Matching its proportions offers no historical 1898 fidelity advantage.
2. **Minimizing pen drag on paper and U-guide friction takes priority.** Because the square brass pen rod (`MHA-PN-04`) hangs from a flexible music wire at the magnifying wheel rim (`Y = 575.70 mm`) and slides vertically (`±25 mm`) through two open-front slotted C260 brass U-guide flanges (`MHA-PN-02`, `41.33 mm` pitch, `3.95 mm` back-wall Z clearance, open at `-Z`), any center-of-gravity (CG) offset from the rod axis `(PEN_ROD_X, PEN_Z_MID)` produces two coupled parasitic loads at `45°` yaw:
   - **Paper-normal hanging-pendulum force (`F_nib_on_paper = -M_z / L_arm`):** in the `Y–Z` plane (`+Y` up, `+Z` toward paper, carriage hanging `L_arm = Y_pivot - Y_nib > 0` below the suspension point), gravity produces torque `τ_g,x = +m · g · dZ_machine = +M_z`, while the paper's normal reaction `(0, 0, -F_nib_on_paper)` at `(0, -L_arm, ·)` produces `τ_paper,x = +L_arm · F_nib_on_paper`. Static equilibrium gives `F_nib_on_paper = -M_z / L_arm`: a **tail-heavy** carriage (`dZ_machine < 0`, CG away from the paper, like an unbalanced full-size Sharpie) swings the hanging rod toward `+Z` and **presses the felt nib into the paper** (`F_nib_on_paper > 0`), adding sliding nib drag directly against the small Fourier spring-summation force. Conversely, a paper-ward CG (`dZ_machine > 0`) swings the carriage slightly away from the paper (`F_nib_on_paper < 0`).
   - **Lateral guide couple (`M_x`):** in the `X–Y` plane the lateral moment component is reacted against opposite side walls of the upper and lower U-guide slots (`F_guide = |M_x| / 41.33 mm`), adding sliding brass-on-brass friction (`2 · μ · F_guide`) over the `±25 mm` stroke.
3. **Practical marker availability is preserved:** the Option C V-groove and relief slot fit stock full-size Sharpie Fine Point `30051` markers (and equivalent Brazilian fine-point markers: Oval PY230200, Brasfort), avoiding dependence on scarce Sharpie Mini stock.
4. **Zero churn to released manufacturing artifacts:** keeping Option C leaves `MHA-PN-05`, `MHA-PN-01`, `MHA-PN-04`, `MHA-PN-02`, `MHA-PN-00`, their ENFORCE machinist-reviewed drawings (`#4552`/`#4544`), and all 17 FreeCAD NC programs untouched.

## Empirical 3D STL vs. analytical CG balance audit

Every off-axis and on-axis carriage component was audited directly against its native SolidWorks `.STL` mesh (`trimesh` volume & 3D centroid transformed by `build_pn_pen_assembly.py` placement matrices) and compared with the analytical model in `cad/scripts/pn_pen_carriage_geom.py`.

Pivot rod axis in v-block local coordinates: `x_pivot = 12.446 mm` (`.49 in`), `z_pivot = 8.890 mm` (`.35 in`).
Machine coordinates: `PEN_ROD_X = 3.800 mm`, `PEN_Z_MID = -162.5092 mm`, `PAPER_FRONT_Z = -143.2626 mm` (`+Z` points toward paper), `PEN_BLOCK_YAW_DEG = 45.0°`.

| Component | Part / SKU | Material (`g/cm³`) | Analytical Mass (g) | 3D STL Volume (mm³) | 3D STL Mass (g) | `dx` from Pivot (mm) | `dz` from Pivot (mm) | Analytical `Mx` (g·mm) | 3D STL `Mx` (g·mm) | 3D STL `Mz` (g·mm) |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `MHA-PN-05` V-block | `pn-pen-v-block` | C360 Brass (`8.50`) | `62.585` | `7362.80` | `62.584` | `+0.731` | `+0.032` | `+45.73` | `+45.73` | `+1.99` |
| `MHA-PN-01` Stirrup frame | `pn-pen-frame` | C360 Brass (`8.50`) | `33.024` | `3885.70` | `33.028` | `-8.509` | `0.000` | `-281.00` | `-281.04` | `0.00` |
| `MHA-PN-VN-51` Thumb screw | `99607A213` (`#4-40 x 5/8`) | AISI 304 (`8.00`) | `2.649` | `270.39` | `2.163` | `-8.509` | `0.000` | `-22.54` | `-18.41` | `0.00` |
| `MHA-SH-VN-54` Yaw set screw | `91375A106` (`#4-40 x 1/4`) | Alloy Steel (`7.70`) | `0.199` | `25.83` | `0.199` | `+0.002` | `-4.363` | `0.00` | `0.00` | `-0.87` |
| `MHA-PN-VN-56` Marker | Sharpie `30051` (uncapped) | Published spec | `7.000` | `11345.47`* | `7.000` | `+37.325` | `0.000` | `+261.28` | `+261.28` | `0.00` |
| **Total off-axis carriage** | — | — | **`105.457`** | — | **`104.974`** | **`+0.072`** | **`+0.011`** | **`+3.47`** | **`+7.56`** | **`+1.12`** |
| `MHA-PN-04` + `06` + `VN-52` | On-axis rod, stud & nut | C360 Brass (`8.50`) | — | `3144.74` | `26.730` | `0.000` | `0.000` | `0.00` | `0.00` | `0.00` |
| **Total moving assembly** | — | — | — | — | **`131.705`** | **`+0.057`** | **`+0.009`** | — | **`+7.56`** | **`+1.12`** |

\* `pn-vn-pen-marker` is a solid polypropylene envelope in SolidWorks (`11345.47 mm³` STL vs. `11403.28 mm³` analytical revolve, `-0.51%` chord tessellation; axial centroid `63.7904 mm` agrees to `< 0.0001 mm`); mass uses the published `7.0 g` uncapped Sharpie 30051 spec (`pn_vn_pen_marker_spec.MASS_G`).

### Key audit finding

- **V-block and stirrup match the analytical model to within `0.012%`** (`-0.002%` on `MHA-PN-05`, `+0.012%` on `MHA-PN-01`).
- **Thumb screw (`MHA-PN-VN-51`) accounts for virtually the entire analytical-vs-STL delta (`-0.486 g`):** `pn_pen_carriage_geom.plan_mass_items()` models `99607A213` as three unthreaded cylinders (`331.07 mm³`), whereas the native McMaster replica models the concave flared-collar undercut, 26-revolution helical `#4-40` thread valleys, head rim chamfers, and diamond knurl cuts (`270.39 mm³`).
- **Even with the exact native STL volume, Option C remains balanced well within the `0.100 mm` nominal design gate:**
  - Analytical off-axis CG residual: **`0.0345 mm`** (`0.0014 in`).
  - Empirical native 3D STL off-axis CG residual: **`0.0728 mm`** (`0.0029 in`, `dx = +0.0720 mm`, `dz = +0.0107 mm`).
  - Empirical full moving assembly CG residual (including rod, stud & nut): **`0.0580 mm`** (`0.0023 in`).
  - Net gravitational moment: **`0.0749 mN·m`** (`7.64 g·mm`); paper-normal component **`M_z = -0.0446 mN·m`** (`dZ_machine = -0.0434 mm`, barely tail-heavy), producing a feather-light **`+0.21 mN` (`+0.022 gf`)** nib-on-paper contact bias about the wheel wire tangent (`+0.59 mN` / `+0.060 gf` about the U-guide midpoint) — **40× less paper-pressing force** than an unbalanced compact carriage carrying the same Sharpie (`+8.59 mN` / `+24.0 mN`).

## Insertion tolerance (`±.020 in`) & ink depletion sensitivity

Printed nib preset (`pn_pen_assembly_spec.NIB_PROTRUSION`): **`.552 ± .020 in`** (`14.019 ± 0.508 mm`) beyond the v-block paper-end face. Increasing protrusion (`+0.020 in` → `.572 in`) shifts the marker `-0.508 mm` along block `+X` (nearer the paper); decreasing protrusion (`-0.020 in` → `.532 in`) shifts the marker `+0.508 mm` along block `+X` (deeper into the block).

Lever arms to the marker nib axis (`Y = 364.70 mm`):
- Wheel rim wire tangent (`Y = 575.70 mm`): **`L_wire = 211.00 mm`**
- Adjuster stud eye (`Y = 519.00 mm`): **`L_eye = 154.30 mm`**
- U-guide flange midpoint (`Y = 440.11 mm`, conservative bound): **`L_mid = 75.41 mm`**
- U-guide flange pitch: **`L_pitch = 41.33 mm`** (dry brass-on-brass `μ = 0.20` across both guides: `F_drag = 2 · μ · |M_x| / L_pitch`)

| Operating case (Native 3D STL masses) | Total Off-Axis Mass (g) | CG Residual (mm) | Paper Moment `M_z` (mN·m) | Equiv. Nib Force `F_nib = -M_z / L_wire` (`211 mm`) | Equiv. Nib Force `F_nib = -M_z / L_mid` (`75.4 mm`) | U-Guide Sliding Drag (`μ = 0.20`) |
|---|---:|---:|---:|---:|---:|---:|
| Nominal (fresh `7.00 g`, `.552"` protrusion) | `104.97` | `0.0728` | `-0.0446` | `+0.21 mN` (`+0.022 gf`) | `+0.59 mN` (`+0.060 gf`) | `0.58 mN` (`0.059 gf`) |
| Preset `+0.020 in` (`.572"`, marker `-0.508 mm` toward paper) | `104.97` | `0.0396` | `-0.0200` | `+0.09 mN` (`+0.010 gf`) | `+0.27 mN` (`+0.027 gf`) | `0.34 mN` (`0.035 gf`) |
| Preset `-0.020 in` (`.532"`, marker `+0.508 mm` deeper in block) | `104.97` | `0.1064` | `-0.0693` | `+0.33 mN` (`+0.033 gf`) | `+0.92 mN` (`+0.094 gf`) | `0.82 mN` (`0.084 gf`) |
| 50% ink (`6.25 g` marker, nominal `.552"` preset) | `104.22` | `0.1964` | `+0.1495` | `-0.71 mN` (`-0.072 gf`) | `-1.98 mN` (`-0.202 gf`) | `1.30 mN` (`0.132 gf`) |
| Dry marker (`5.50 g`, `-1.50 g` ink loss) | `103.47` | `0.4682` | `+0.3436` | `-1.63 mN` (`-0.166 gf`) | `-4.56 mN` (`-0.465 gf`) | `3.18 mN` (`0.324 gf`) |
| **Contrast: unbalanced compact brass (`25 g`) + regular Sharpie (`7.0 g`)** | **`32.00`** | **`8.16`** | **`-1.812`** | **`+8.59 mN` (`+0.88 gf`)** | **`+24.0 mN` (`+2.45 gf`)** | **`17.5 mN` (`1.79 gf`)** |

*Note: Positive `F_nib = -M_z / L_arm` presses the nib onto the recording paper (`+Z`); negative `F_nib` corresponds to a slight lean away from the paper (`0.09°` at dry `5.5 g`). Removing the rear brass counterweight on a full-size Sharpie makes the carriage tail-heavy (`M_z = -1.812 mN·m`), increasing net planar gravitational moment by **34×** (`2.56 mN·m` vs. `0.075 mN·m`), nib-on-paper pressing force by **40×** (`+8.59 mN` vs. `+0.21 mN` about the wire), and U-guide sliding friction by **30×** (`17.5 mN` vs. `0.58 mN`).*

## Full-travel paper clearance & datum verification

Verified offline in `cad/scripts/test_pn_pen_carriage_geom.py` (with trace sheet containment registered in `cad/config/checks/test-pn-pen-carriage-geom.yaml`):

- **Nib-to-paper datum frozen:** `PEN_PAPER_CLEARANCE_MM = 0.25 mm`, `PEN_BLOCK_YAW_DEG = 45.0°`, nominal nib preset `.552 ± .020 in` (`14.019 ± 0.508 mm`).
- **Full vertical stroke (`±25.0 mm`):** nib Y sweeps `339.705 .. 389.705 mm` inside the `80.5 mm` recording paper sheet (`mg_wheel_group.PAPER_BOTTOM_Y = 324.554 mm` to `PAPER_TOP_Y = 405.054 mm`), leaving `15.151 mm` bottom margin and `15.349 mm` top margin.
- **Rigid carriage paper clearance:** `>= 1.47 mm` nominal (`0.50 mm` interference-gate limit), and `>= 0.209 mm` even with every `.XX` printed dimension on `MHA-PN-05` and `MHA-PN-01` stacked simultaneously at its paper-ward worst case.
- **U-guide travel clearance:** carriage top clears the lower U-guide flange by `>= 3.0 mm` at top of stroke (`+25 mm`), and the square rod remains engaged above the upper U-guide flange by `>= 3.0 mm` at bottom of stroke (`-25 mm`).
