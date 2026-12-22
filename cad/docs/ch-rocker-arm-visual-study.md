# Rocker-arm historical appearance study

Tracks #4540 (owner ruling 2026-12-13, PR #4549 **Option A**).

Reference imagery (`ch14_images/page002_img01.jpeg` and `page002_img02.png`)
shows bright ground/machined steel rocker arms contrasting sharply against the
matte-black connecting rods and pivot brackets, with two small round through
holes flanking the pivot hub roughly one inch to either side and ~29% up from
the bottom arc (`~4.6 mm` on the `16 mm` strap depth).

## Adopted design (Option A — owner ruling 2026-12-13)

Supersedes the 2026-11-28 Oxpho-Blue finish ruling for `ch-rocker-arm`,
`ch-rocker-strap`, and `ch-rocker-hub`:

- **Bright machined, oiled steel finish (`POLISHED_STEEL`)**:
  - `cad/config/parts/ch-rocker-arm.yaml` (`finish: bright machined, oiled`),
    `ch-rocker-strap.yaml` (`finish: bright, oil after joining MHA-CH-12`), and
    `ch-rocker-hub.yaml` (`finish: bright, oil after joining`).
  - `build_ch_rocker_arm.py`, `build_ch_rocker_strap.py`, and
    `build_ch_rocker_hub.py` apply `POLISHED_STEEL` (`(0.65, 0.64, 0.63)`) after
    `apply_material`.
  - `cad/process/ch_rocker_arm/plan.toml` replaces the Oxpho-Blue blackening
    setup with lengthwise brightening and rust-preventative oil sealing
    (`oil-bright-finish`).
- **Two photo-matched low through reference holes (`#47`, Ø.0785 in = 1.9939 mm)**:
  - Same `#47` drill already used for the rod-pin hole (`ROD_HOLE_SPEC`),
    modeled as a 2-point Hole Wizard feature (`RefHoles`) on `ch-rocker-arm`.
  - Placed symmetrically on the two-place inch grid (`±.01` title-block
    tolerance, no tight band or GD&T frame needed):
    - `X = ±1.00 in` (`±25.400 mm`) from the pivot bore axis,
    - `Y = .11 in` (`2.794 mm`) below the pivot bore axis (`y = 5.206 mm` in
      part frame), giving `4.554 mm` (`0.1793 in`, 28.5% of the `16 mm` depth)
      radially above `R_BOTTOM = 815.746 mm`.
  - Clearances:
    - Nominal bottom wall `3.56 mm` (`.140 in`); worst-case at printed `.XX`,
      profile, and DRILLED HOLES limits `3.00 mm` (`.118 in`), well above the
      `.080 in` (`2.032 mm`) wall target.
    - Hub + root fillet clearance `19.27 mm` (`.759 in`).
    - Amplitude-bar foot-notch cheek clearance `> 8.0 mm` (notch height
      `2.38 mm` from top edge vs. `11.45 mm` hole depth below top edge).
    - Rod-pin hole distance `> 107 mm`; zero interference across the 20-channel
      bank.
  - Manufactured in the strap `MHA-CH-13`, in the hub hole's own clamping
    (`cad/process/ch_rocker_strap/plan.toml`, program
    `ch-rocker-strap-05-hub`), over two blind reliefs in the sub-plate
    `MHA-CH-13-TL-01` (owner ruling 2026-12-21, #4725).
