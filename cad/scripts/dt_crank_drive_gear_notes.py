"""Drawing-only crank-drive gear text, above the shared geometry specs.

The cone-swing platform consumes the tip circle without importing these notes.
Exact stock tangent-span limits come from the part spec; the crossed mesh's
standard check lives in crank_mesh_stack.
"""

from __future__ import annotations

import math

import dt_crank_drive_gear_spec as spec
from dt_crank_drive_gear_spec import inch_text


# Owner ruling 2026-11-24, fit audit question 16: the cone-to-cylinder class
# (.002-.007) printed as this mesh's acceptance could not be met by the
# crossed crank mesh; its own transverse backlash at print worst,
# crank_mesh_stack.standard_check(), prints as a REF fact on both gear
# sheets, and MHA-DT-00's turn-by-hand check (never binds) accepts the mesh.
# Copied here in mm rather than imported: the stack is an assembly diagnostic
# outside the part's rebuild closure (test_dt_crank_drive_gear_drawing checks
# the copy against the stack offline).
# The pinion's face at the title block's .XX row (machinist review r1, farm
# run 20261124T110807008Z) moved the stack's range by .00001 in.  D4
# (delegated ruling 2026-11-24 (Main), no precedent; owner review #2144:
# T024 on a .015-.020 leaf, the
# creep term dropped) shrinks the cone set's north float 0.845 -> 0.771 mm,
# so the widest backlash falls to 0.957428 mm: it prints .0035 TO .0376
# (accept_limits_text rounds inward).  MHA-DT-05's journal rims bounded by
# the title block's .010 break, not .004 (machinist review of #3841), take
# .012 off the cone journal's least bearing span and move the range by
# .000002 in: the printed row is unchanged.  MHA-DT-11's shaft length at the
# title block's .XX (#2314: -.010 short, not -.016) raises the crank's
# shortest north support by .006 and shortens its overhang by as much, so
# the float at rest falls and the range moves by under .00001 in: unchanged.
# MHA-DT-04's end play at the title block, .002-.012 (owner direction
# 2026-12-20, #2144 R23), widens the cone set's north float, so the widest
# backlash rises to 0.958619 mm: it prints .0035 TO .0377.
MESH_BACKLASH_REF_MM = (0.087943, 0.958619)
BACKLASH_LABEL = "TRANSVERSE BACKLASH WITH MHA-DT-10 (REF)"


def gear_data_note(rows: list[tuple[str, str]], *, title: str = "GEAR DATA") -> str:
    """Render an aligned gear/sprocket data block for a property-linked note."""
    return "\n".join([title] + [f"{label}:  {value}" for label, value in rows])


def accept_limits_text(limits_mm: tuple[float, float], places: int) -> str:
    """Millimetre acceptance limits printed in inches, rounded INWARD to
    ``places``: an accepted part never leaves the limits the design checks."""
    scale = 10.0**places
    low = math.ceil(round(limits_mm[0] / spec.MM_PER_IN * scale, 6)) / scale
    high = math.floor(round(limits_mm[1] / spec.MM_PER_IN * scale, 6)) / scale
    if not low < high:
        raise AssertionError(
            f"inward inch rounding closes {limits_mm} at {places} places"
        )
    return f"{inch_text(low * spec.MM_PER_IN, places)} TO {inch_text(high * spec.MM_PER_IN, places)}"


# drawing-guidelines.md rule 7 (notes: few, flagged, never a method)'s compact data identifies the standard normal full-depth CUTTER.
# The supported blank's actual cut depth and root envelope are separately REF.
# The primary exact normal span controls the part, not an ideal tooth caliper.
GEAR_DATA = gear_data_note(
    [
        ("NUMBER OF TEETH", f"{spec.TEETH}"),
        (
            "DIAMETRAL PITCH, NORMAL (CUTTER)",
            f"{spec.CUTTER_DIAMETRAL_PITCH:.2f}",
        ),
        (
            "PRESSURE ANGLE, NORMAL (CUTTER)",
            f"{spec.CUTTER_PRESSURE_ANGLE_DEG:.1f} DEG",
        ),
        # The cutter by number and range, and the inclined teeth's virtual
        # tooth count that picks it, in handbook words on one labelled row.  The
        # cutter template's 55-tooth design count read as a private
        # "REFERENCE TEETH" (fan-out local repeat of 36077d60b3, 2 of 3 runs).
        # One row, not two: the block's last rows already stand just above
        # the gear's rim.
        (
            "FORM CUTTER",
            f"#{spec.CUTTER_NUMBER}, {spec.CUTTER_TEETH_RANGE[0]}-"
            f"{spec.CUTTER_TEETH_RANGE[1]}T, FOR "
            f"{spec.VIRTUAL_TEETH:.{spec.GEAR_DATA_REFERENCE_PLACES}f} "
            "VIRTUAL TEETH (REF)",
        ),
        ("DIAMETRAL PITCH, TRANSVERSE (REF)", f"{spec.DIAMETRAL_PITCH:.2f}"),
        ("PRESSURE ANGLE, TRANSVERSE (REF)", f"{spec.PRESSURE_ANGLE_DEG:.2f} DEG"),
        ("PITCH DIAMETER (REF)", inch_text(spec.PITCH_DIA, 3)),
        # One rounded REF root: the envelope's .0001 in spread is not a
        # range a turner can read (machinist review r1 of #1641), and the
        # plunge row below carries the cut depth.
        ("ROOT DIAMETER (REF)", inch_text(spec.ROOT_DIA_MIN, 3)),
        # Straight teeth inclined to the axis (owner ruling 2026-11-10, #2332
        # option A), stated as the helix angle was: no view shows a tooth's
        # line on a drawn edge, so a native angle measured between reference
        # rays in section A-A floated off real geometry (machinist review of
        # farm proof r3 on #2482). The title block's +/-1 deg and .XX rows
        # govern both numbers. The hand is the one fact a mirrored part would
        # get wrong, and the crossed axes are why a straight 16T meshes
        # inclined teeth (machinist review of PR 2 round 4 read the 64T as a
        # spur). The station is where the form cutter's central plane crosses
        # the gear axis, from the face the bore chamfer marks. High in the block: on
        # MATES WITH, the last row, it ran into the tooth tips (layout audit
        # of PR 2 round 5, struck at x 120.8 mm).
        (
            "TOOTH LINE",
            f"STRAIGHT, {spec.TOOTH_INCLINATION_DEG:.{spec.TOOTH_INCLINATION_PLACES}f} DEG "
            f"{spec.TOOTH_HAND} FROM AXIS; AXES CROSSED WITH MHA-DT-10",
        ),
        (
            "FORM CUTTER CENTRAL PLANE CROSSES GEAR AXIS AT",
            f"{inch_text(spec.TOOTH_SPACE_CROSSING, spec.TOOTH_SPACE_CROSSING_PLACES)} "
            "FROM CHAMFERED BORE FACE",
        ),
        (
            f"BASE TANGENT SPAN OVER {spec.BASE_TANGENT_SPAN_TEETH} TEETH, NORMAL, ACCEPT ON THIS PART",
            accept_limits_text(spec.BASE_TANGENT_SPAN_LIMITS_MM, 4),
        ),
        (
            "ACTUAL TRANSVERSE CIRCULAR PITCH THICKNESS (REF)",
            inch_text(spec.TRANSVERSE_CIRCULAR_TOOTH_THICKNESS, 4),
        ),
        ("NORMAL TOOL PLUNGE (REF)", inch_text(spec.TOOL_PLUNGE_MM, 4)),
        (BACKLASH_LABEL, accept_limits_text(MESH_BACKLASH_REF_MM, 4)),
        # A finished-part acceptance, not a setup: how the teeth are held to
        # the bore is the builder's (machinist review of PR #2331 round 9: an
        # arbor and ACCEPT AT SETUP were method). The .002 TIR is under the
        # shop's runout row on this Ø2.8 blank (.001/in), so the row names
        # its mate and reason (rule 4: SETS ... BACKLASH); the backlash row
        # above is that mesh's REF range, the mesh accepted at assembly by
        # turning free (fit audit question 16). No wider than the
        # block's widest row and on one line: a longer row or an extra line
        # runs the block's last rows into the tooth tips.
        (
            "TOOTH RUNOUT TO BORE",
            f"{inch_text(spec.TOOTH_RUNOUT_TIR_MM, 3)} TIR MAX, SETS BACKLASH WITH MHA-DT-10",
        ),
        ("TOOTH FORM", "INVOLUTE, FULL DEPTH, AS CUT BY THE FORM CUTTER"),
        # The title block's general edge break would erase too much of these
        # fine teeth; the requirement is a tooth fact, so it reads with them
        # (machinist review r1 of #1641: a free-floating note).
        ("TOOTH EDGES", "DO NOT BREAK OR CHAMFER FLANKS, TIPS OR ROOTS"),
        # The last row stands just above the rim: no longer than this.
        ("MATES WITH", "CRANK PINION MHA-DT-10, 16T SPUR"),
    ]
)

# The +X keyway, its key and the paired shaft seat are defined by the native
# BoreDia, KeywayWidth and KeywayT dimensions; the assembly's stack locates
# this gear.
# The seat's owner, quoted only to identify the mate (drawing-guidelines.md rule 7 (notes: few, flagged, never a method)). Hard-coded
# rather than read from ``_config.parts``: this module is in the part's
# rebuild closure, and a cross-part config read would make cone-gear-shaft.yaml
# a rebuild dependency of this gear. ``test_crank_drive_gear_drawing`` checks
# it against the registry offline, where a cross-check costs nothing.
SHAFT_MATE_NUMBER = "MHA-DT-04"
# The key the keyway takes, quoted the same way and cross-checked the same way.
KEY_MATE_NUMBER = "MHA-DT-VN-71"
