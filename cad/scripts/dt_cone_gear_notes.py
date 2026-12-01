"""Model-stamped cutting and inspection data from the finite cutter authority,
and the part's print maps (which feature's dimension each sheet prints).

Every value comes from dt_cone_gear_spec; the backlash reference is the
closed-form standard check of the drum mesh (dt_mesh_checks).
"""

from __future__ import annotations

import math

import cone_set_stack
import cone_tip_cluster
import dt_cone_gear_spec as spec
import dt_mesh_checks
from paper_drive_stock_inspection import toothspace_gauge_contact_mm

CYLINDER_MATE_NUMBER = "MHA-DT-12"
# The teeth's do-not-cut (rule 7): flagged to the teeth in sheet note 2, not
# an unflagged line in the general block (repeat review of 218c85b6).
TOOTH_EDGE_NOTE = "NO EDGE BREAK ON TEETH."

# The keyway-to-tooth clock of a keyed gear, T030-T120, on note 1's keyway
# line (owner ruling 2026-11-30, Pedro, option B; rule 7's four lines): the
# keyed arbor kit MHA-DT-03-TL-05 sets it, its whole stack summed at the
# worst reaches 1.11 deg with the keyseat centred by the shop's two-touch
# centre-find at .0005 (dt_cone_gear_tl_arbor_clock_stack), past the title
# block's +/-1 deg; the error budget closes at 1.15 deg (error_budget.yaml
# cone_flat_clock, which test_error_budget pins to this value).
KEYWAY_CLOCK_DEG = 1.15
KEYWAY_CLOCK_TEXT = f"A TOOTH ON ITS CENTERLINE \u00b1{KEYWAY_CLOCK_DEG:.2f}\u00b0"

# T012's bore bears on MHA-DT-37's leaves over the spigot's root (owner
# audit 2026-11-29, inside-corner seats; cone_tip_cluster): both its bore
# edges are broken at least .001 over that root's R MAX, so either face may
# go on first.  The sheet adds the break to T012's note 1.
ROOT_SEAT_TEETH = 12
if ROOT_SEAT_TEETH not in spec.SPIGOT_TEETH:
    raise AssertionError("the gear over MHA-DT-37's spigot root rides its spigot")
_BREAK_LOW, _BREAK_HIGH = cone_tip_cluster.STEM_BORE_EDGE_BREAK_MM
ROOT_SEAT_BREAK_TEXT = (
    f"BREAK BOTH BORE EDGES {spec.inch_text(_BREAK_LOW, 3)}-{spec.inch_text(_BREAK_HIGH, 3)}"
)

# The tip diameter prints across the side view, beside the face width (rule
# 11, turned parts read like the lathe; repeat review of 218c85b6). Its owner
# there is a hidden Right-plane witness, dt_alignment_pinion's
# OutsideDiaReference: a diametric BlankDia driven by the blank's own 2 * "Ra"
# and banded like it. dt_cone_gear_spec lists the model owner, BlankProfile's
# driving circle; this part prints the witness instead, so its print maps are
# the spec's with that one dimension moved.
BLANK_DIA_REFERENCE_SKETCH = "BlankDiaReference"
_BLANK_DIA_MODEL_OWNER = "BlankProfile"
if "BlankDia" not in spec.DRAWING_DIMENSIONS[_BLANK_DIA_MODEL_OWNER]:
    raise AssertionError("dt_cone_gear_spec no longer marks BlankDia on BlankProfile")


def _print_owner(feature: str, name: str) -> str:
    if (feature, name) == (_BLANK_DIA_MODEL_OWNER, "BlankDia"):
        return BLANK_DIA_REFERENCE_SKETCH
    return feature


DRAWING_DIMENSIONS: dict[str, set[str]] = {}
for _feature, _names in spec.DRAWING_DIMENSIONS.items():
    for _name in sorted(_names):
        DRAWING_DIMENSIONS.setdefault(_print_owner(_feature, _name), set()).add(_name)
DRAWING_PRECISION: dict[str, dict[str, int]] = {}
for _feature, _places in spec.DRAWING_PRECISION.items():
    for _name, _decimals in _places.items():
        DRAWING_PRECISION.setdefault(_print_owner(_feature, _name), {})[_name] = _decimals
REFERENCE_SKETCHES = (*spec.REFERENCE_SKETCHES, BLANK_DIA_REFERENCE_SKETCH)


def root_to_bore_web_min_mm(teeth: int) -> float:
    """Print-worst radial ligament: to the keyway's top corner on a keyed
    gear, to the largest printed round bore on T012..T024."""
    return spec.web_min_mm(teeth)


def cutter_description(teeth: int) -> str:
    # A numbered stock cutter is ground for the lowest count of its range,
    # so its number and range say all a handbook reader needs; "TEMPLATE nT"
    # was a private phrase (rule 26, screen of f21dfcdd2ba7).
    template = spec.stock_form_profile(teeth).template
    minimum, maximum = template.teeth_range
    teeth_range = f"{minimum}T AND UP" if maximum is None else f"{minimum}-{maximum}T"
    return f"#{template.cutter_number} INVOLUTE GEAR CUTTER, {teeth_range}"


# Standard words only (rule 26): the stock cutter's own form is what it cuts,
# so "FINITE", "RADIAL BELOW BASE" and "ABOVE-BASE ROOT ARC" told the builder
# nothing a handbook defines.
TOOTH_FORM = "INVOLUTE, AS CUT BY THE CUTTER"

# T012/T018's Ø.0615 bore cannot carry a cutting load on an arbor, so their
# teeth are cut on the bar (owner ruling 2026-11-20, Pedro, #2356 option A)
# and the part is accepted on the quantity cone_set_stack books for them:
# tooth-space runout to the bore, one pin read in every space, worded as
# MHA-PD-06's row (owner ruling 2026-11-21, Pedro, #3219 option D). The pin is
# the sheet's over-pins pin for the 48 DP space; seated alone in one space it
# must bear on both flanks, clear of root and tip (MHA-PD-06's check), and
# stand proud of the tips for the indicator. Every other gear is cut on an
# arbor through its bore; its row is the finished-part tooth runout to the
# bore, worded as the 64T's, 16T's, 120T's and MHA-DT-37's rows (machinist
# review of #3324 r1, 2 of 3 runs: ACCEPT AT SETUP is an in-process check).
for _teeth in spec.SPIGOT_TEETH:
    _pin = spec.over_pins_pin_dia_mm(_teeth)
    for _profile in spec.manufacturing_corner_profiles(_teeth):
        _contact = toothspace_gauge_contact_mm(_profile, _pin)
        if _contact.center_radius_mm + _pin / 2.0 <= _profile.blank_radius_mm:
            raise AssertionError(f"T{_teeth:03d}'s tooth-space pin sits below its tips")


def _tooth_runout_row(teeth: int, pin_dia_mm: float) -> tuple[str, str]:
    tir = cone_set_stack.cone_tooth_runout_tir_mm(teeth)
    if teeth in spec.SPIGOT_TEETH:
        tir_text = spec.inch_text(spec.inch_grid_mm(tir, 4, math.floor), 4)
        return (
            "TOOTH SPACE RUNOUT TO BORE",
            f"{tir_text} TIR MAX, \u00d8{spec.inch_text(pin_dia_mm, 3)} PIN, ALL {teeth} SPACES",
        )
    return ("TOOTH RUNOUT TO BORE", f"{spec.inch_text(tir, 3)} TIR MAX")


def gear_data(teeth: int) -> str:
    """One physical recipe with its reference sizes, in decimal inch."""
    spec.material_specification(teeth)  # MHA-DT-03 configurations only
    profile = spec.stock_form_profile(teeth)
    mesh = dt_mesh_checks.cone_check(teeth)
    inch = spec.inch_text
    # Conservative reference reporting: round the backlash range and web
    # outward. These rows do not replace native toleranced sizes. Backlash
    # runs from the feel set's floor (no bind) to the loosest running centre
    # (dt_mesh_checks, owner direction 2026-11-11).
    minimum = spec.inch_grid_mm(max(0.0, mesh.backlash_floor_mm), 3, math.floor)
    maximum = spec.inch_grid_mm(mesh.backlash_max_mm, 3, math.ceil)
    web = spec.inch_grid_mm(root_to_bore_web_min_mm(teeth), 4, math.floor)
    whole_depth_max = spec.inch_grid_mm(max(
        corner.blank_radius_mm - corner.root_radius_min_mm
        for corner in spec.manufacturing_corner_profiles(teeth)
    ), 4, math.ceil)
    low, high = spec.over_pins_limits_mm(teeth)
    pin = spec.over_pins_pin_dia_mm(teeth)
    rows = (
        ("CONFIGURATION / TEETH", f"T{teeth:03d} / {teeth}"),
        ("DIAMETRAL PITCH / PRESSURE ANGLE", f"{spec.DIAMETRAL_PITCH:.2f} / {spec.PRESSURE_ANGLE_DEG:.1f}\u00b0"),
        # The circle the circular tooth thickness is measured on (its callout
        # no longer names it: rule 7 allows two lines of words).
        ("PITCH DIAMETER (REF)", inch(teeth * spec.MODULE_MM, 4)),
        ("CUTTER", cutter_description(teeth)),
        # The cutter's own radial offset is a setup quantity, not something
        # the shop needs: the plunge from the blank OD is (ENFORCE round 1 of
        # #971: "TOOL T" was undefined).
        ("CUTTER PLUNGE FROM BLANK OD (REF)", inch(profile.plunge_mm, 4)),
        # The arc is the cutter template's, which is the gear's own only on
        # the custom-cutter sheets (ENFORCE round 3 of #971).
        ("WHOLE DEPTH MAX / CUTTER ROOT ARC R (REF)",
         f"{inch(whole_depth_max, 4)} / {inch(profile.template.root_radius_mm, 4)}"),
        ("TOOTH FORM", TOOTH_FORM),
        ("MATE", f"{CYLINDER_MATE_NUMBER}, 120T"),
        # The fit route of the tip, thickness and root bands (drawing-
        # guidelines "What the shop holds"): the cone mesh is set at assembly
        # (MHA-DT-00 checks 4-5), which measure no backlash, so the range is
        # reference only, from no binding to the loosest running centre
        # (#2586). "FEEL SET" read as a private phrase (machinist review of
        # #3324 r1, 2 of 3 runs) and "SET AT ASSEMBLY" as a backlash to set
        # (Codjiflo review of #3324); note 2 names the assembly acceptance.
        ("BACKLASH WITH MATE (REF)",
         f"{inch(minimum, 3)} TO {inch(maximum, 3)}"),
        # The bore's worst ligament (RV-03 on T012, RV-07 on T030).
        ("WEB MIN (REF)", inch(web, 4)),
        _tooth_runout_row(teeth, pin),
        # The measurable acceptance of the circular tooth thickness band
        # (spec.over_pins_limits_mm): every sheet (ENFORCE round 1 of #971).
        (
            f"OVER 2 PINS \u00d8{inch(pin, 3)}, OPPOSITE GAPS",
            f"{inch(low, spec.OVER_PINS_PLACES)} TO {inch(high, spec.OVER_PINS_PLACES)}",
        ),
    )
    return "\n".join(("GEAR DATA", *(f"{label}:  {value}" for label, value in rows)))


DRAWING_NOTES = "QTY 1 PER DRAWING NUMBER."


def drawing_notes(teeth: int) -> str:
    if teeth not in spec.CONFIGURATION_TEETH:
        raise ValueError(f"unsupported cone-gear tooth count {teeth}")
    return DRAWING_NOTES
