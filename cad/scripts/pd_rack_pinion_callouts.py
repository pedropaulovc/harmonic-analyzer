"""Sheet text for the MHA-PD-06 reducer disc drawing.

Drawing-only: imported by ``draw_pd_rack_pinion`` (and its test), never by
the part builder, so rewording the sheet re-keys only the drawing.
``pd_rack_pinion_spec``, which the part, the feed pinion, the disc hub and
the paper-drive assembly import, keeps the geometry and limits; every value
printed here is read from it.

drawing-guidelines.md rule 7: a callout carries its size and process lines
plus at most two lines of words; anything longer is a numbered note its
callout links by ``SEE NOTE n``.  Rule 4: the reamed bore prints no band;
its note names the mate, says that mate is turned to this bore (the
acceptance, a clearance, prints once, on MHA-PD-17, made last) and what the
ream protects (the
necessity answer); the teeth's tip names its mate once, in the GEAR DATA
block it links, which prints the depth of cut and the span as a reference.
"""

from __future__ import annotations


from pd_rack_pinion_spec import (
    BORE_FRONT_CHAMFER,
    CUTTER_NUMBER,
    CUTTER_TOOTH_RANGE,
    DEPTH_LIMITS,
    DEPTH_PLACES,
    DIAMETRAL_PITCH,
    HUB_NUMBER,
    MESH_PINION_TEETH,
    MOUTH_BREAK_MAX,
    OUTSIDE_DIA,
    OUTSIDE_DIA_PLACES,
    PITCH_DIA,
    PRESSURE_ANGLE_DEG,
    SPAN_LIMITS,
    SPAN_PLACES,
    SPAN_TEETH,
    TAP_WALL_TEXT,
    TEETH,
    WHOLE_DEPTH,
    inch_text,
)

KNOB_NUMBER = "MHA-PD-08"
SCREW_NUMBER = "MHA-SH-VN-59"
BORE_NOTE = 1
TAP_NOTE = 2

# The reamed bore: process then depth under its native size (rule 26:
# size, process, depth), and its fit in its note.
BORE_CALLOUT = f"REAM THRU\nSEE NOTE {BORE_NOTE}"
# The bore's front-edge chamfer is a feature, not the title block's edge
# break: its least must pass the spigot root's R.004 (the disc can ride on
# the spigot's side while it is centred).  Detail B of section A-A shows it;
# this leadered note sizes it at .XXX (the title block's row gives
# .005-.015) and names the root it clears, on three rows so it stays narrow
# beside the detail.
CHAMFER_NOTE = "\n".join(
    (
        f"{inch_text(BORE_FRONT_CHAMFER, 3)} X 45\u00b0",
        f"CLEARS {HUB_NUMBER}",
        "SPIGOT ROOT",
    )
)
# The #0-80 taps: under the native drill and thread lines, the mouth breaks
# (tighter than the title block's .010 because the screw's engagement spends
# them, so the screw is named) and the link to the transfer note.
TAP_CALLOUT_LINES = (
    f"BREAK EDGES {inch_text(MOUTH_BREAK_MAX, 3)} MAX FOR {SCREW_NUMBER}",
    f"SEE NOTE {TAP_NOTE}",
)
TAP_CALLOUT_QUALIFIER = "\n".join(TAP_CALLOUT_LINES)
# The tip serves the mesh: it links the GEAR DATA block, which names the mate
# once.
MESH_CALLOUT = "SEE GEAR DATA"
# The .XXX thickness is the screw engagement's: its least is the tapped
# length (pd_transgear_disc_screw_spec), and .XX would cut that below
# 1.5D.
FACE_WIDTH_CALLOUT = f"SETS {SCREW_NUMBER}\nENGAGEMENT"

# Rule 4, form 2: the bore's mate is made to this bore (the MHA-PD-17
# spigot prints REF and the clearance,
# the pair's one acceptance).  What the ream protects is the register's
# (cad/config/necessity/pd-rack-pinion.yaml; owner ruling 2026-11-24: the
# reason is not printed on the sheet).
# Rule 20: the tap-to-bore web's stated shortfall (RV-03) ends the tap note.
DRAWING_NOTES = "\n".join(
    (
        f"{BORE_NOTE}. {HUB_NUMBER} SPIGOT IS TURNED TO THIS BORE.",
        f"{TAP_NOTE}. MATCH-DRILL AT ASSEMBLY WITH {HUB_NUMBER}: SPOT THRU ITS FLANGE",
        f"   HOLES, THEN DRILL AND TAP; MATCH-MARK BOTH. {TAP_WALL_TEXT}.",
    )
)

# What a machinist needs to cut and check the teeth (Main ruling 2026-10-10):
# the cutting rows, the controlled depth of cut and the mate. Owner ruling
# 2026-12-02 (Pedro), Q51 C2: this disc is cut to number, its depth of cut
# .0448-.0468 below the nominal tip circle (pd_rack_pinion_spec.DEPTH_LIMITS,
# the table's milled row), and the MHA-PD-08 pinion is cut to mesh with the
# made disc. Rule 4 form 2: the member made last (MHA-PD-08) prints the
# acceptance; this sheet names that mate and says it is cut to this gear, so
# the disc is made first. Q45 c: the span over SPAN_TEETH teeth prints as a
# reference in parentheses (the dt crank pinion's form). No backlash number
# prints: MHA-PD-00 reads the mesh's shake on a dial indicator (owner ruling
# 2026-11-24, audit part 2 question C2).
_DEPTH_TEXT = (
    f"{inch_text(DEPTH_LIMITS[0], DEPTH_PLACES)} TO "
    f"{inch_text(DEPTH_LIMITS[1], DEPTH_PLACES)}\n"
    f"   BELOW THE \u00d8{inch_text(OUTSIDE_DIA, OUTSIDE_DIA_PLACES)} TIP"
)
_SPAN_REF_TEXT = (
    f"({inch_text(SPAN_LIMITS[0], SPAN_PLACES)} TO {inch_text(SPAN_LIMITS[1], SPAN_PLACES)})"
)
_GEAR_DATA_ROWS = (
    ("NUMBER OF TEETH", f"{TEETH}"),
    ("DIAMETRAL PITCH", f"{DIAMETRAL_PITCH:.2f}"),
    ("PRESSURE ANGLE", f"{PRESSURE_ANGLE_DEG:.1f} DEG"),
    ("PITCH DIAMETER (REF)", inch_text(PITCH_DIA, 4)),
    ("WHOLE DEPTH (REF)", inch_text(WHOLE_DEPTH, 4)),
    (
        "CUTTER",
        # #1 is open-ended (135T to rack): print the catalogue's range.
        f"#{CUTTER_NUMBER}, {CUTTER_TOOTH_RANGE[0]}T-RACK"
        if CUTTER_TOOTH_RANGE[1] is None
        else f"#{CUTTER_NUMBER}, {CUTTER_TOOTH_RANGE[0]}-{CUTTER_TOOTH_RANGE[1]}T",
    ),
    ("DEPTH OF CUT", _DEPTH_TEXT),
    (f"SPAN OVER {SPAN_TEETH} TEETH", _SPAN_REF_TEXT),
    (
        "MATES WITH",
        f"KNOB SHAFT {KNOB_NUMBER}, {MESH_PINION_TEETH}T;\n"
        f"   {KNOB_NUMBER} IS CUT TO MESH WITH THIS GEAR",
    ),
)
GEAR_DATA_NOTE = "\n".join(
    ("GEAR DATA", *(f"{label}:  {value}" for label, value in _GEAR_DATA_ROWS))
)
