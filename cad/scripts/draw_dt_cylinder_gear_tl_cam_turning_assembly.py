r"""Create the cylinder gears' cam turning fixture kit's fitter sheets (MHA-DT-12-TL-00).

The kit is the fixture body (item 1, MHA-DT-12-TL-01) with its pressed stub
(item 2) and clock pin (item 3), and the clamp washer (item 4) and screw
(item 5) that hold each MHA-DT-12 gear while its cam is turned in the lathe
(issue #2361). The gear is the workpiece: never placed in the model, drawn
in phantom on the exploded sheet only.

Sheet 1: the top view and the front view projected under it, both 1:1 with
items 4 and 5 off, items 1 and 2 ballooned in the front view, the shaded
isometric with items 3-5 ballooned, the BOM and the first block of one
numbered sequence: the kit's press and bond, each with its check and remedy,
and its grip and register in the 4-jaw.
Sheet 2: the setting table across the top, the throw's set-up steps and the
per-gear fitting steps in two clear columns underneath (the gear is turned
CLOCKWISE in the top view onto item 3 before item 5 is tightened: the cut
then pushes it harder onto the pin), and a bottom-left reference isometric.
Sheet 3: the 2:1 exploded right view with its caption directly under the
view and items 4, 5 and the phantom gear drawn off the stub's axis in
fitting order, labelled to the right. Numbers come from
``dt_cylinder_gear_tl_cam_fixture_spec``; this recipe never edits the source
assembly.

Run only through the supervised farm launcher:
``drawing:dt_cylinder_gear_tl_cam_turning_assembly``.
"""

from __future__ import annotations

import argparse
import math
import sys
import textwrap
from collections.abc import Callable
from typing import Any

import _config
import _telemetry
import dt_cylinder_gear_spec as gear
import dt_cylinder_gear_tl_cam_fixture_spec as fixture
from _assembly_contract import assembly_contract
from _check import check
from _com import _early_bound
from _drawing_balloon_display import rendered_balloon_circle
from _drawing_balloons import (
    BalloonAnchor,
    add_component_bom_balloons,
    assert_balloon_landings,
    isolate_drawing_view_components,
)
from _drawing_common import (
    DrawingOutputs,
    finalize_drawing,
    new_project_drawing,
    read_required_properties,
    rebuild_drawing,
    set_high_quality_shaded_with_edges,
)
from _drawing_leader_notes import add_leader_note
from _drawing_projection import model_points_in_view
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_sheets import create_blank_drawing_sheets
from _drawing_tables import insert_bom_table
from _drawing_types import DRAWING_TEMPLATES, DrawingLayout
from _drawing_view_configuration import (
    ViewRole,
    apply_view_configuration,
    assert_full_detail_view,
)
from _drawing_view_display import set_hidden_lines_removed
from _general_table import (
    TABLE_TITLE_DROP,
    insert_general_table,
    table_column_widths,
)
from _machinist_review_mode import MachinistReviewMode
from _mcmaster_91251a337 import DIMS as SCREW
from _session import run_build
from _transgear_zone_line import require_placed, sketch_lines
from solidworks_mcp.adapters.com_variant import double_array
from solidworks_mcp.adapters.solidworks.drawing import add_note, place_view

# Cached machinist review leaf: a FIX or ERROR verdict fails the build.
MACHINIST_REVIEW = MachinistReviewMode.ENFORCE
SPEC = DRAWINGS_BY_NAME["dt_cylinder_gear_tl_cam_turning_assembly"]
ARTIFACT_STEM = SPEC.artifact_stem
SOURCE = SPEC.source
OUTPUTS = DrawingOutputs(
    slddrw=SPEC.outputs["slddrw"],
    pdf=SPEC.outputs["pdf"],
    png=SPEC.outputs["png"],
)
if SPEC.layout is not DrawingLayout.LANDSCAPE:
    raise AssertionError("the cam turning kit sheets must remain landscape")

CONTRACT = assembly_contract("dt-cylinder-gear-tl-cam-turning")
DRAWING_NUMBER = CONTRACT.number
SHEET_SCALE = (1.0, 1.0)
DETAIL_SCALE = (2.0, 1.0)
ISO_SCALE = (1.0, 2.0)
SHEET_NAMES = ("ASSEMBLY", "SETTINGS AND FITTING STEPS", "EXPLODED VIEW")
SHEET_LAYOUTS = {name: DrawingLayout.LANDSCAPE for name in SHEET_NAMES}
SHEET_SCALES = {
    SHEET_NAMES[0]: SHEET_SCALE,
    SHEET_NAMES[1]: ISO_SCALE,
    SHEET_NAMES[2]: DETAIL_SCALE,
}
_TEMPLATE = DRAWING_TEMPLATES[DrawingLayout.LANDSCAPE]
SHEET_INNER_BORDER = (
    0.0127,
    0.0127,
    _TEMPLATE.width_m - 0.0127,
    _TEMPLATE.height_m - 0.0127,
)

BODY = fixture.PART_NAME
STUB = "dt-cylinder-gear-tl-vn-cam-stub"
CLOCK_PIN = "dt-cylinder-gear-tl-cam-clock-pin"
WASHER = "dt-cylinder-gear-tl-cam-clamp-washer"
SCREW_STEM = "dt-cylinder-gear-tl-vn-cam-clamp-screw"
# The kit's insertion order, which the BOM numbers its items by.
BOM_COMPONENTS = (BODY, STUB, CLOCK_PIN, WASHER, SCREW_STEM)
BOM_ITEMS = {stem: str(index + 1) for index, stem in enumerate(BOM_COMPONENTS)}
# Each item's drawing Number, the BOM's PART NUMBER cell.
BOM_PART_NUMBERS = {
    BODY: fixture.PART_NUMBER,
    STUB: fixture.STUB_NUMBER,
    CLOCK_PIN: fixture.CLOCK_PIN_NUMBER,
    WASHER: fixture.WASHER_NUMBER,
    SCREW_STEM: str(_config.parts("dt-cylinder-gear-tl-vn-cam-clamp-screw")["number"]),
}
BOM_DESCRIPTIONS = {
    BODY: "CAM TURNING FIXTURE BODY",
    STUB: "STUB, 3/8 X 3/4 PULL-OUT DOWEL, 10-32 TAPPED",
    CLOCK_PIN: "CLOCK PIN",
    WASHER: "CLAMP WASHER",
    SCREW_STEM: "10-32 X 5/16 SHCS",
}
BOM_COMPONENT_IDENTITIES: dict[str, tuple[str, str | None]] = {
    stem: (stem, None) for stem in BOM_COMPONENTS
}
# Items 1 and 2 balloon in the front view (walked on body geometry); items 3-5
# balloon in the shaded isometric, where circular rims project as ellipses
# instead of short edge-on lines where computed anchors fail. Items 4 and 5 are
# hidden in front/top so item 2's top end is exposed; item 2's circle moves to
# STUB_BALLOON_XY (keeping its walked leader) to clear the top view outline.
BALLOON_ANCHORS = {stem: BalloonAnchor() for stem in BOM_COMPONENTS}
FRONT_ITEMS = (BODY, STUB)
ISO_ITEMS = (CLOCK_PIN, WASHER, SCREW_STEM)
if FRONT_ITEMS + ISO_ITEMS != BOM_COMPONENTS:
    raise AssertionError("every BOM row is ballooned once")
BALLOON_MARGIN = 0.012


def _kit(body_xyz: tuple[float, float, float]) -> tuple[float, float, float]:
    """A body-frame point (mm) in the kit frame, metres for the projection."""
    return tuple(value / 1000.0 for value in fixture.kit_point(body_xyz))


# Sheet 1 layout (sheet m). Top and front form a 1:1 third-angle pair aligned
# on the register face center X; the clock pin sits behind the stub here and is
# shown on sheet 3's exploded right view. Isometric sits below with its balloon
# ring inside the left border and clear of the title block (x >= 0.216,
# y <= 0.066). BOM and numbered steps fill the right half above the title block.
TOP_CENTER = (0.090, 0.200)
FRONT_CENTER = (TOP_CENTER[0], 0.135)
ISO_CENTER = (0.074, 0.047)
TOP_CAPTION_XY = (0.140, 0.255)
FRONT_CAPTION_XY = (0.095, 0.106)
# Item 2's balloon circle: right of the stub, above item 1's face (.135) and
# under the top view's Ø3.25 outline (y .178 at x .125), clear of both by
# more than its 5 mm radius.
STUB_BALLOON_XY = (0.125, 0.150)
ISO_NOTE_XY = (0.119, 0.035)
BOM_ANCHOR = (0.219, 0.262)
STEPS_XY = (0.219, 0.184)
# The view placing point: the register axis on the body's front face.
REGISTER_FACE_MM = (0.0, 0.0, fixture.THICKNESS)
TOP_CAPTION = "TOP VIEW\nITEMS 4 AND 5 OFF"
FRONT_CAPTION = "FRONT VIEW\nITEMS 4 AND 5 OFF"
ISO_NOTE = f"ISOMETRIC VIEW SCALE {ISO_SCALE[0]:g}:{ISO_SCALE[1]:g}"

# Kit-frame radii and heights for the exploded view and labels. Top view carries
# no dimensions: throw and pin station live on item 1's sheet, and throw is
# dial-indicated on item 2 during setup.
_R = fixture.BODY_DIA / 2.0
_STUB_R = fixture.DOWEL_DIA / 2.0
_STUB_TOP = fixture.THICKNESS + fixture.STUB_STAND
_PIN_TOP = fixture.THICKNESS + fixture.PIN_STAND

# One numbered sequence: the kit's press and bond at the bench, its set-up in
# the 4-jaw, then the steps for each gear. Each step does one thing; each
# check stands immediately after its operation and before its remedy
# (rule 22). The stub's slip branch rejects item 1 (missed press ream) and
# restarts the kit; the clock pin is bonded (owner ruling 2026-11-30, A; its
# slip fit is TL-02's own acceptance) and its bond is checked by hand after
# the cure (rule 23). Throw is set by chuck jaws on item 2 before mounting any
# gear; turning direction matches CUT_TURNS_GEAR_CLOCKWISE.
_KIT: tuple[str, ...] = (
    "WARM ITEM 1 WITH THE HEAT GUN.",
    "OIL ITEM 2.",
    "PRESS ITEM 2 IN FROM THE TOP VIEW'S FACE, TAPPED END OUT, THE RAM DOWN ON "
    f"{fixture.STUB_SPACER_TEXT} EACH SIDE: IT STANDS {fixture.STUB_STAND_TEXT} "
    "(SETTING TABLE, SHEET 2).",
)
STUB_PRESS_STEP = len(_KIT)
_KIT += (
    "CHECK: ITEM 2 DOES NOT MOVE BY HAND.",
    "IF ITEM 2 SLID IN OR MOVES BY HAND, ITEM 1 FAILS ITS PRESS FIT ON "
    f"{fixture.kit_short_form(fixture.STUB_NUMBER)}: MAKE A NEW ITEM 1 AND REPEAT "
    "FROM STEP 1.",
)
PIN_BOND_STEP = len(_KIT) + 1
_KIT += (
    "DEGREASE ITEM 3'S SHANK AND ITS HOLE.",
    "COAT ITEM 3'S SHANK WITH LOCTITE 638.",
    "PUSH ITEM 3 TO THE FLOOR OF ITS HOLE; WIPE SQUEEZE-OUT OFF ITEM 1'S "
    "GEAR-SEATING FACE AND ITEM 3'S TIP.",
    f"CHECK: ITEM 3'S TIP STANDS {fixture.PIN_STAND_TEXT} (SETTING TABLE, SHEET 2).",
)
PIN_STAND_STEP = len(_KIT)
_KIT += (
    "HOLD ITEM 3 SEATED ON THE HOLE FLOOR, SQUARE AND ALIGNED IN ITS REAM, "
    "THROUGH FIXTURE TIME; WIPE ITEM 1'S FACE AND ITEM 3'S TIP CLEAN, THEN "
    "LET THE BOND CURE 24 H BEFORE LOAD.",
    "CHECK: ITEM 3 DOES NOT TURN OR LIFT BY HAND.",
    "IF ITEM 3 MOVES, PULL IT, CLEAN IT AND ITS HOLE AND REPEAT FROM STEP "
    f"{PIN_BOND_STEP}.",
    "SET ITEM 1 IN THE 4-JAW, ITEM 2 OUT IN LINE WITH ONE JAW PAIR.",
    f"GRIP ITEM 1 BY ITS BACK, ITS FACE {fixture.JAW_CLEARANCE_TEXT} OR MORE CLEAR "
    "OF THE JAWS' FRONT FACES (SETTING TABLE, SHEET 2), FOR ALL 20 GEARS.",
)
GRIP_STEP = len(_KIT)
_KIT += (
    f"INDICATE ITEM 1'S Ø{fixture.BODY_DIA_TEXT} OD TO {fixture.REGISTER_TIR_TEXT} "
    "TIR WITH A DIAL TEST INDICATOR (SETTING TABLE, SHEET 2).",
)
REGISTER_STEP = len(_KIT)
_KIT += (
    "SET A DIAL TEST INDICATOR ON ITEM 2'S SIDE AT CENTRE HEIGHT, ITEM 2 TURNED "
    "TOWARD IT; ROCK THE CHUCK AND ZERO IT WHERE THE READING TURNS BACK.",
)
THROW_ZERO_STEP = len(_KIT)
_KIT += (
    "TURN THE CHUCK HALF A TURN.",
    f"HOLD WRUNG GAUGE BLOCKS {fixture.THROW_STACK_TEXT} "
    f"({fixture.THROW_STACK_TOTAL_TEXT}) BETWEEN ITEM 2 AND THE INDICATOR'S STYLUS, "
    "THEIR SIDE FLAT ON ITEM 1'S FACE.",
    "CHECK: ROCKING THE CHUCK AND THE BLOCKS, THE READING TURNS BACK WITHIN "
    f"{fixture.THROW_READING_BAND_TEXT} OF ZERO (SETTING TABLE, SHEET 2).",
)
THROW_CHECK_STEP = len(_KIT)
# Moving the jaw pair leaves all four jaws tight so the check measures the final
# fixture state; repeat starts turning item 2 back toward the indicator (#2712).
_KIT += (
    f"IF STEP {THROW_CHECK_STEP} FAILS, LOOSEN ONE JAW OF THE PAIR IN LINE WITH "
    f"ITEM 2, TIGHTEN THE OTHER, AND REPEAT FROM STEP {THROW_ZERO_STEP}.",
)
CROSS_CHECK_STEP = len(_KIT) + 1
_KIT += (
    f"CHECK: ITEM 1'S OD READS ALIKE WITHIN {fixture.REGISTER_TIR_TEXT} AT THE JAWS "
    "SQUARE TO ITEM 2 (SETTING TABLE, SHEET 2).",
    f"IF STEP {CROSS_CHECK_STEP} FAILS, LOOSEN ONE JAW OF THAT PAIR, TIGHTEN THE "
    f"OTHER, AND REPEAT FROM STEP {THROW_ZERO_STEP}.",
)
_GEAR: tuple[str, ...] = (
    "BRUSH CHIPS OFF ITEM 1, ITEMS 2 AND 3 AND THE GEAR'S NOTCHED SPACE.",
    "SLIDE THE GEAR ONTO ITEM 2, CAM BOSS OUT, ITS NOTCHED SPACE OVER ITEM 3 "
    "(EXPLODED RIGHT VIEW, SHEET 3).",
    "CHECK: THE GEAR LIES FLAT ON ITEM 1 WITH ITEM 3 IN ITS NOTCHED SPACE.",
    "TURN THE GEAR CLOCKWISE IN THE TOP VIEW (SHEET 1) ONTO ITEM 3; HOLD IT.",
    "FIT ITEM 5 THROUGH ITEM 4: IT ENGAGES ITEM 2'S FULL THREAD "
    f"{fixture.SCREW_ENGAGEMENT_TEXT}.",
    "TIGHTEN ITEM 5 SNUG BY HAND, 5/32 HEX KEY BY ITS SHORT ARM.",
    "CHECK: THE GEAR DOES NOT TURN COUNTER-CLOCKWISE BY HAND.",
    "TURN THE CAM, SPINDLE FORWARD ONLY: REVERSE PUSHES THE GEAR OFF ITEM 3.",
    "LOOSEN ITEM 5, TAKE OFF ITEMS 5, 4 AND THE GEAR; NEXT GEAR FROM STEP "
    f"{len(_KIT) + 1}.",
)
FIRST_GEAR_STEP = len(_KIT) + 1
# The step that prints item 5's engagement, which RV-01 cites.
ENGAGE_STEP = FIRST_GEAR_STEP + 4
STEPS: tuple[str, ...] = (*_KIT, *_GEAR)
# Sheet 1 wraps at 76 chars (~194 mm from x=0.219, clear of the right border);
# Sheet 2 wraps both side-by-side step columns at 72 chars (~184 mm each, with
# >20 mm gutter between them and >9 mm inside the right border).
STEP_WIDTH = 76
SHEET2_STEP_WIDTH = 72


def _numbered(
    steps: tuple[str, ...], *, start: int = 1, width: int = STEP_WIDTH
) -> tuple[str, ...]:
    lines: list[str] = []
    for number, step in enumerate(steps, start=start):
        head = f"{number}. "
        lines += textwrap.wrap(
            step,
            width,
            initial_indent=head,
            subsequent_indent=" " * len(head),
            break_on_hyphens=False,
        )
    return tuple(lines)


# One numbered sequence in three blocks: the bench press and bond, the grip
# and the register under sheet 1's BOM; the throw's set-up on sheet 2 left
# and the steps for each gear on sheet 2 right, both under the setting table.
_ONCE_LINES = _numbered(_KIT[: THROW_ZERO_STEP - 1], start=1, width=STEP_WIDTH)
_SETUP_LINES = _numbered(
    _KIT[THROW_ZERO_STEP - 1 :], start=THROW_ZERO_STEP, width=SHEET2_STEP_WIDTH
)
_GEAR_LINES = _numbered(_GEAR, start=FIRST_GEAR_STEP, width=SHEET2_STEP_WIDTH)
ONCE_HEADING = (
    f"FITTING STEPS 1-{THROW_ZERO_STEP - 1}, DONE ONCE "
    f"(STEPS {THROW_ZERO_STEP}-{len(STEPS)} ON SHEET 2)"
)
SETUP_HEADING = (
    f"FITTING STEPS {THROW_ZERO_STEP}-{len(_KIT)}, DONE ONCE "
    f"(STEPS 1-{THROW_ZERO_STEP - 1} ON SHEET 1)"
)
GEAR_HEADING = (
    f"FITTING STEPS {FIRST_GEAR_STEP}-{len(STEPS)}, FOR EACH GEAR "
    f"(STEPS 1-{len(_KIT)} DONE ONCE)"
)
ONCE_STEPS = "\n".join((ONCE_HEADING, *_ONCE_LINES))
SETUP_STEPS = "\n".join((SETUP_HEADING, *_SETUP_LINES))
GEAR_STEPS = "\n".join((GEAR_HEADING, *_GEAR_LINES))
# The sequence whole, as the package checks read it.
ASSEMBLY_STEPS = "\n".join((ONCE_HEADING, *_ONCE_LINES, *_SETUP_LINES, *_GEAR_LINES))
if not fixture.CUT_TURNS_GEAR_CLOCKWISE or not any(
    "CLOCKWISE IN THE TOP VIEW" in step for step in _GEAR
):
    raise AssertionError("the gear must be turned the way the cut pushes it")

# --- sheet 3: exploded view --------------------------------------------------
# Right view at 2:1 with items 1-3 seated; phantom gear, item 4, and item 5
# stack off item 2's axis in fitting order: the gear and item 4 GAP off their
# mates, item 5 SCREW_GAP off item 4 so its tip clears item 4's top. Kit-frame
# mm: horizontal is kit Z, vertical is kit Y; item 2's axis sits at kit
# z = +STUB_OFFSET.
EXPLODED_CENTER = (0.128, 0.136)
GAP = 4.5
SCREW_GAP = 8.0
AXIS_Z = fixture.STUB_OFFSET
GEAR_Y0 = _STUB_TOP + GAP
GEAR_DISC_TOP = GEAR_Y0 + gear.FACE_WIDTH
GEAR_TOP = GEAR_Y0 + gear.OVERALL_THICKNESS
GEAR_TIP_R = gear.OUTSIDE_DIA / 2.0
CAM_R = gear.CAM_DIA / 2.0
WASHER_Y0 = GEAR_TOP + GAP
WASHER_TOP = WASHER_Y0 + fixture.WASHER_MODEL_THICKNESS
SCREW_SEAT_Y = WASHER_TOP + SCREW_GAP
SCREW_TIP_Y = SCREW_SEAT_Y - SCREW.length
SCREW_TOP_Y = SCREW_SEAT_Y + SCREW.head_h
AXIS_OVERRUN = 3.0
# Line fonts (swLineStyles_e / swLineWeights_e): the gear in thin phantom,
# the loose items as visible outlines, the axis a thin centre line.
PHANTOM_STYLE, PHANTOM_WIDTH = 2, 0
ITEM_STYLE, ITEM_WIDTH = 0, 1
AXIS_STYLE, AXIS_WIDTH = 4, 0

Point3 = tuple[float, float, float]


def _yz(y: float, z: float) -> Point3:
    return (0.0, y, z)


def _box(
    name: str, y0: float, y1: float, z0: float, z1: float
) -> dict[str, tuple[Point3, Point3]]:
    return {
        f"{name} bottom": (_yz(y0, z0), _yz(y0, z1)),
        f"{name} top": (_yz(y1, z0), _yz(y1, z1)),
        f"{name} side 1": (_yz(y0, z0), _yz(y1, z0)),
        f"{name} side 2": (_yz(y0, z1), _yz(y1, z1)),
    }


def exploded_lines() -> dict[str, dict[str, tuple[Point3, Point3]]]:
    """Every line the exploded view adds, by font, kit mm (x, y, z)."""
    # The gear: its disc about item 2's axis (its bore), its cam boss about
    # the lathe axis (kit z = 0), as turned.
    phantom = {
        **_box(
            "gear disc",
            GEAR_Y0,
            GEAR_DISC_TOP,
            AXIS_Z - GEAR_TIP_R,
            AXIS_Z + GEAR_TIP_R,
        ),
        **_box("gear cam", GEAR_DISC_TOP, GEAR_TOP, -CAM_R, CAM_R),
    }
    washer_r = fixture.WASHER_OD / 2.0
    head_r = SCREW.head_dia / 2.0
    major_r = SCREW.major_dia / 2.0
    items = {
        **_box("washer", WASHER_Y0, WASHER_TOP, AXIS_Z - washer_r, AXIS_Z + washer_r),
        **_box(
            "screw head", SCREW_SEAT_Y, SCREW_TOP_Y, AXIS_Z - head_r, AXIS_Z + head_r
        ),
        "screw tip": (
            _yz(SCREW_TIP_Y, AXIS_Z - major_r),
            _yz(SCREW_TIP_Y, AXIS_Z + major_r),
        ),
        "screw shank 1": (
            _yz(SCREW_TIP_Y, AXIS_Z - major_r),
            _yz(SCREW_SEAT_Y, AXIS_Z - major_r),
        ),
        "screw shank 2": (
            _yz(SCREW_TIP_Y, AXIS_Z + major_r),
            _yz(SCREW_SEAT_Y, AXIS_Z + major_r),
        ),
    }
    axes = {
        "stub axis": (
            _yz(fixture.THICKNESS - AXIS_OVERRUN, AXIS_Z),
            _yz(SCREW_TOP_Y + AXIS_OVERRUN, AXIS_Z),
        )
    }
    return {"phantom": phantom, "item": items, "axis": axes}


# Labels: what each leader names and the kit-frame point its tip lands on.
GEAR_LABEL = "MHA-DT-12 GEAR (THE WORKPIECE)\nCAM BOSS AWAY FROM ITEM 1"
SCREW_LABEL = "ITEM 5"
WASHER_LABEL = "ITEM 4"
STUB_LABEL = "ITEM 2, TAPPED END OUT"
PIN_LABEL = "ITEM 3, IN THE GEAR'S\nNOTCHED TOOTH SPACE"
BODY_LABEL = "ITEM 1, IN THE 4-JAW"
EXPLODED_CAPTION = "EXPLODED RIGHT VIEW"
LABEL_TIPS: dict[str, Point3] = {
    SCREW_LABEL: _yz((SCREW_SEAT_Y + SCREW_TOP_Y) / 2.0, AXIS_Z - SCREW.head_dia / 2.0),
    WASHER_LABEL: _yz((WASHER_Y0 + WASHER_TOP) / 2.0, AXIS_Z - fixture.WASHER_OD / 2.0),
    GEAR_LABEL: _yz((GEAR_Y0 + GEAR_DISC_TOP) / 2.0, AXIS_Z - GEAR_TIP_R),
    STUB_LABEL: _yz(fixture.THICKNESS + fixture.STUB_STAND / 2.0, AXIS_Z - _STUB_R),
    PIN_LABEL: _yz(_PIN_TOP, -fixture.PIN_Y),
    BODY_LABEL: _yz(fixture.THICKNESS / 2.0, -_R),
}
# Sheet 3 (m): labels stack in one column right of the 2:1 exploded view in
# top-to-bottom tip order, well above the title block; the caption sits
# directly below the view, centred under item 1, with no prose between them.
LABEL_COLUMN_X = 0.275
CAPTION_XY = (0.104, 0.072)
LABEL_GAP = 0.006
CHAR_WIDTH = 0.00255  # default-format note text, per character
LINE_PITCH = 0.0046
# Conservative width per uppercase step character (measured ~2.55 mm/char on
# wide uppercase lines).
STEP_CHAR_WIDTH = 0.00255
TEXT_CLEARANCE = 0.003
# The title block's top (sheet m) over x >= 0.216 on every sheet.
TITLE_BLOCK_TOP = 0.066

# --- sheet 2: setting table, fitting steps 16-31 and reference isometric ----
# Every measurable kit setting (rule 22) in one table centred across sheet 2's
# top, one row a setting with its value and the instrument(s) that read it.
# Columns size at 2.8 mm/char; rows print ~5.56 mm; read-back bbox is verified.
SETTING_TABLE_XY = (0.100, 0.258)
SETTING_TABLE_CLEARANCE = 0.003
SETTING_TABLE_ROW_HEIGHT = 0.005556
SETTING_TABLE_TITLE = (
    f"SETTINGS FOR FITTING STEPS {STUB_PRESS_STEP}, {PIN_STAND_STEP} AND "
    f"{GRIP_STEP}-{CROSS_CHECK_STEP}"
)
SETTING_TABLE_HEADER = ("STEP", "SETTING", "VALUE", "READ WITH")
_DTI = "DIAL TEST INDICATOR"
_DTI_BLOCKS = "DIAL TEST INDICATOR + GAUGE BLOCKS"
SETTING_TABLE_ROWS = (
    (
        f"{STUB_PRESS_STEP}",
        "ITEM 2 STAND",
        f"{fixture.STUB_STAND_TEXT} ABOVE ITEM 1",
        "CALIPER DEPTH ROD",
    ),
    (
        f"{PIN_STAND_STEP}",
        "ITEM 3 TIP STAND",
        f"{fixture.PIN_STAND_TEXT} ABOVE ITEM 1",
        "CALIPER DEPTH ROD",
    ),
    (
        f"{GRIP_STEP}",
        "JAW CLEARANCE",
        f"{fixture.JAW_CLEARANCE_MIN_TEXT}, FACE TO JAWS",
        "CALIPER DEPTH ROD",
    ),
    (f"{REGISTER_STEP}", "ITEM 1 OD RUNOUT", f"{fixture.REGISTER_TIR_TEXT} TIR", _DTI),
    (
        f"{THROW_ZERO_STEP}-{THROW_CHECK_STEP + 1}",
        "ITEM 2 THROW",
        f"{fixture.inch_text(fixture.STUB_OFFSET, 4)} OFF SPINDLE AXIS",
        _DTI_BLOCKS,
    ),
    (
        f"{THROW_CHECK_STEP}",
        "THROW CHECK",
        f"{fixture.THROW_STACK_TOTAL_TEXT} GAP WITHIN {fixture.THROW_READING_BAND_TEXT}",
        _DTI_BLOCKS,
    ),
    (
        f"{CROSS_CHECK_STEP}",
        "CROSS CENTRING",
        f"OD ALIKE WITHIN {fixture.REGISTER_TIR_TEXT}",
        _DTI,
    ),
)
# The table's bottom as its rows print; the floor leaves generous air above
# both step columns below it.
_SETTING_TABLE_BOTTOM = (
    SETTING_TABLE_XY[1]
    - TABLE_TITLE_DROP
    - (len(SETTING_TABLE_ROWS) + 1) * SETTING_TABLE_ROW_HEIGHT
)
SETTING_TABLE_FLOOR = 0.198
SETUP_STEPS_XY = (0.022, 0.184)
SETUP_STEPS_RIGHT = SETUP_STEPS_XY[0] + SHEET2_STEP_WIDTH * STEP_CHAR_WIDTH
GEAR_STEPS_XY = (0.226, 0.184)
# Sheet 2 carries a bottom-left 1:2 reference isometric (balancing the title
# block on the right and anchoring sheet 2's $PRPSHEET title-block links).
REF_ISO_CENTER = (0.068, 0.047)
REF_ISO_TOP_MAX = 0.080
REF_ISO_NOTE = "ISOMETRIC VIEW (REFERENCE)\nITEMS: SHEET 1"
REF_ISO_NOTE_XY = (0.112, 0.047)
_table_right = SETTING_TABLE_XY[0] + sum(
    table_column_widths(SETTING_TABLE_HEADER, SETTING_TABLE_ROWS)
)
if SETTING_TABLE_XY[0] < SHEET_INNER_BORDER[0] + SETTING_TABLE_CLEARANCE:
    raise AssertionError("the setting table runs past the left border")
if _table_right > SHEET_INNER_BORDER[2] - SETTING_TABLE_CLEARANCE:
    raise AssertionError("the setting table runs past the right border")
if _SETTING_TABLE_BOTTOM < SETTING_TABLE_FLOOR + 0.002:
    raise AssertionError("the setting table leaves no room above its floor")


def _add_note(adapter: Any, text: str, xy: tuple[float, float], *, label: str) -> None:
    note = add_note(adapter, text, *xy)
    if note is None:
        raise RuntimeError(f"failed to place the cam turning kit {label}")
    printed = (
        str(_early_bound(note, "INote").GetText() or "")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
    )
    if printed != text:
        raise RuntimeError(f"cam turning kit {label} printed as {printed!r}")


def _bom_items(adapter: Any, table: Any) -> dict[str, str]:
    """Each part's ITEM NO. as the BOM prints it, read off its PART NUMBER
    row; the steps cite items 1-5 in insertion order."""
    table = _early_bound(table, "ITableAnnotation")

    def cell(row: int, column: int) -> str:
        return str(
            adapter._attempt(lambda: table.DisplayedText2(row, column, True)) or ""
        ).strip()

    header = [cell(0, column).upper() for column in range(int(table.ColumnCount))]
    items = [index for index, text in enumerate(header) if text.startswith("ITEM NO")]
    numbers = [index for index, text in enumerate(header) if text == "PART NUMBER"]
    if (
        int(table.RowCount) != 1 + len(BOM_COMPONENTS)
        or len(items) != 1
        or len(numbers) != 1
    ):
        raise RuntimeError(
            f"cam turning kit BOM is not {len(BOM_COMPONENTS)} item rows: {header!r}"
        )
    stems = {number: stem for stem, number in BOM_PART_NUMBERS.items()}
    printed = {
        stems.get(cell(row, numbers[0]), cell(row, numbers[0])): cell(row, items[0])
        for row in range(1, int(table.RowCount))
    }
    if printed != BOM_ITEMS:
        raise RuntimeError(
            f"cam turning kit BOM numbers its parts {printed!r}, not {BOM_ITEMS!r}"
        )
    return printed


def _move_model_point(
    adapter: Any,
    view: Any,
    point_m: tuple[float, float, float],
    target: tuple[float, float],
    *,
    label: str,
) -> None:
    """Move ``view`` so the kit point lands on ``target`` (sheet m), by the
    register, not by the view's box (draw_dt_cone_gear_tl_indexing_assembly)."""
    view = _early_bound(view, "IView")
    here = model_points_in_view(adapter, view, [point_m], label=label)[0]
    position = tuple(float(value) for value in view.Position)
    moved = [position[i] + target[i] - here[i] for i in range(2)]
    if not view.SetViewPosition(double_array(moved), False):
        raise RuntimeError(f"failed to move the {label}")
    rebuild_drawing(adapter, label=f"place {label}")
    here = model_points_in_view(adapter, view, [point_m], label=label)[0]
    if math.dist(here, target) > 1e-4:
        raise RuntimeError(f"{label}: register sits at {here!r}, not {target!r}")


def _kit_view(
    adapter: Any,
    name: str,
    center: tuple[float, float],
    scale: tuple[float, float],
    stems: frozenset[str],
) -> Any:
    """One view of ``stems``, the register's face centre on ``center``."""
    label = f"cam turning kit {name}"
    view = place_view(adapter, str(SOURCE), name, *center, scale=scale)
    view = isolate_drawing_view_components(
        adapter, view, visible_stems=stems, label=label
    )
    _move_model_point(adapter, view, _kit(REGISTER_FACE_MM), center, label=label)
    return view


def _move_stub_balloon(adapter: Any, landing: Any) -> None:
    """Put item 2's balloon circle at STUB_BALLOON_XY, its leader still on
    its proven landing (draw_mg_magnifier_assembly's wire balloon move)."""
    label = "cam turning kit item 2 balloon"
    note = _early_bound(landing.note, "INote")
    annotation = _early_bound(note.GetAnnotation(), "IAnnotation")
    circle_x, circle_y, _radius = rendered_balloon_circle(note, label=label)
    anchor = annotation.GetPosition()
    if anchor is None or len(anchor) < 2:
        raise RuntimeError(f"{label} has no position")
    offset = (float(anchor[0]) - circle_x, float(anchor[1]) - circle_y)
    target = STUB_BALLOON_XY
    if not annotation.SetPosition(target[0] + offset[0], target[1] + offset[1], 0.0):
        raise RuntimeError(f"failed to move the {label}")
    rebuild_drawing(adapter, label=f"move {label}")
    moved_x, moved_y, _radius = rendered_balloon_circle(note, label=label)
    if math.dist((moved_x, moved_y), target) > 0.0005:
        raise RuntimeError(
            f"{label} centred at ({moved_x * 1000.0:.1f}, {moved_y * 1000.0:.1f}) "
            f"mm, not {tuple(value * 1000.0 for value in target)}"
        )


def _place_sheet(adapter: Any) -> Callable[[], None]:
    fixture_only = frozenset({BODY, STUB, CLOCK_PIN})
    top = _kit_view(adapter, "*Top", TOP_CENTER, SHEET_SCALE, fixture_only)
    front = _kit_view(adapter, "*Front", FRONT_CENTER, SHEET_SCALE, fixture_only)
    for view, name in ((top, "*Top"), (front, "*Front")):
        set_hidden_lines_removed(adapter, view)
        apply_view_configuration(adapter, view, label=f"cam turning kit {name}")
    iso = _kit_view(
        adapter, "*Isometric", ISO_CENTER, ISO_SCALE, frozenset(BOM_COMPONENTS)
    )
    set_high_quality_shaded_with_edges(adapter, iso, label="cam turning kit isometric")
    apply_view_configuration(
        adapter, iso, role=ViewRole.FULL_DETAIL, label="cam turning kit *Isometric"
    )
    assert_full_detail_view(adapter, label="cam turning kit")

    # The isometric shows every item; the top and front views hide 4 and 5.
    table = insert_bom_table(
        adapter,
        iso,
        anchor_xy=BOM_ANCHOR,
        expected_components=BOM_COMPONENTS,
        descriptions=BOM_DESCRIPTIONS,
        component_identities=BOM_COMPONENT_IDENTITIES,
        part_number_property="Number",
        label="cam turning kit",
    )
    items = _bom_items(adapter, table)
    landings = []
    for view, stems, label in (
        (front, FRONT_ITEMS, "cam turning kit front balloons"),
        (iso, ISO_ITEMS, "cam turning kit isometric balloons"),
    ):
        landings += add_component_bom_balloons(
            adapter,
            view,
            items=tuple((stem, items[stem]) for stem in stems),
            anchors=BALLOON_ANCHORS,
            label=label,
            margin=BALLOON_MARGIN,
            explode_offsets={},
        )
    if len(landings) != len(BOM_COMPONENTS):
        raise RuntimeError(
            f"cam turning kit carries {len(landings)} balloons, "
            f"expected {len(BOM_COMPONENTS)}"
        )
    _move_stub_balloon(
        adapter, next(landing for landing in landings if landing.stem == STUB)
    )
    for text, xy, label in (
        (ONCE_STEPS, STEPS_XY, "steps done once"),
        (TOP_CAPTION, TOP_CAPTION_XY, "top view caption"),
        (FRONT_CAPTION, FRONT_CAPTION_XY, "front view caption"),
        (ISO_NOTE, ISO_NOTE_XY, "isometric scale note"),
    ):
        _add_note(adapter, text, xy, label=label)

    return lambda: assert_balloon_landings(adapter, landings)


def _activate_sheet(adapter: Any, name: str) -> None:
    ddoc = _early_bound(adapter.currentModel, "IDrawingDoc")
    if not ddoc.ActivateSheet(name):
        raise RuntimeError(f"failed to activate cam turning kit sheet {name!r}")
    actual = str(_early_bound(ddoc.GetCurrentSheet(), "ISheet").GetName() or "")
    if actual != name:
        raise RuntimeError(f"cam turning kit sheet is {actual!r}, expected {name!r}")


Box = tuple[float, float, float, float]


def _text_size(text: str) -> tuple[float, float]:
    lines = text.splitlines()
    return max(map(len, lines)) * CHAR_WIDTH, len(lines) * LINE_PITCH


def exploded_label_positions(
    tips: dict[str, tuple[float, float]],
) -> dict[str, tuple[float, float]]:
    """Each label's upper-left corner (sheet metres): one column right of the
    view, stacked bottom-to-top from each tip so no leader above item 1's top
    face dips downward across item 1's corner; the caption directly below."""
    positions: dict[str, tuple[float, float]] = {}
    ceiling = -math.inf
    for text in sorted(tips, key=lambda key: tips[key][1]):
        height = _text_size(text)[1]
        top = max(tips[text][1] + LINE_PITCH / 2.0, ceiling + height)
        positions[text] = (LABEL_COLUMN_X, top)
        ceiling = top + LABEL_GAP
    positions[EXPLODED_CAPTION] = CAPTION_XY
    return positions


def label_boxes(positions: dict[str, tuple[float, float]]) -> dict[str, Box]:
    """Each label's estimated box (x0, y0, x1, y1) from its upper-left."""
    boxes = {}
    for text, (x, y) in positions.items():
        width, height = _text_size(text)
        boxes[text] = (x, y - height, x + width, y)
    return boxes


def _sheet_y(kit_y: float) -> float:
    """A kit-frame height (mm) on sheet 3 (m): the register face stands on
    EXPLODED_CENTER at the view's scale."""
    scale = DETAIL_SCALE[0] / DETAIL_SCALE[1]
    return EXPLODED_CENTER[1] + (kit_y - fixture.THICKNESS) * scale / 1000.0


def _bottom(text: str, xy: tuple[float, float]) -> float:
    return xy[1] - len(text.splitlines()) * LINE_PITCH


def _width(text: str) -> float:
    return max(map(len, text.splitlines())) * STEP_CHAR_WIDTH


# The step blocks and exploded view fit their sheets: sheet 1's steps under
# the BOM and above the title block; sheet 2's steps in two generous columns
# under the setting table (above the reference isometric on the left and the
# title block on the right); sheet 3's exploded view with its caption directly
# underneath and its leader labels stacked clear of the title block.
_EXPLODED_LABEL_BOXES = label_boxes(
    exploded_label_positions(
        {
            text: (LABEL_COLUMN_X, _sheet_y(tip[1]))
            for text, tip in LABEL_TIPS.items()
        }
    )
)
_LABEL_BOTTOM = min(
    box[1] for text, box in _EXPLODED_LABEL_BOXES.items() if text != EXPLODED_CAPTION
)
_LABEL_TOP = max(
    box[3] for text, box in _EXPLODED_LABEL_BOXES.items() if text != EXPLODED_CAPTION
)
_EXPLODED_BOTTOM = _sheet_y(0.0)
if _bottom(ONCE_STEPS, STEPS_XY) < TITLE_BLOCK_TOP + TEXT_CLEARANCE:
    raise AssertionError("sheet 1's steps run into the title block")
if STEPS_XY[0] + _width(ONCE_STEPS) > SHEET_INNER_BORDER[2] - TEXT_CLEARANCE:
    raise AssertionError("sheet 1's steps run past the right border")
if SETUP_STEPS_XY[1] > SETTING_TABLE_FLOOR - TEXT_CLEARANCE:
    raise AssertionError("the throw's set-up steps crowd the setting table")
if _bottom(SETUP_STEPS, SETUP_STEPS_XY) < REF_ISO_TOP_MAX + TEXT_CLEARANCE:
    raise AssertionError("the throw's set-up steps crowd the reference isometric")
if SETUP_STEPS_XY[0] + _width(SETUP_STEPS) > GEAR_STEPS_XY[0] - 0.015:
    raise AssertionError("the throw's set-up steps leave too narrow a gutter to gear steps")
if GEAR_STEPS_XY[1] > SETTING_TABLE_FLOOR - TEXT_CLEARANCE:
    raise AssertionError("the steps for each gear crowd the setting table")
if _bottom(GEAR_STEPS, GEAR_STEPS_XY) < TITLE_BLOCK_TOP + TEXT_CLEARANCE:
    raise AssertionError("the steps for each gear run into the title block")
if GEAR_STEPS_XY[0] + _width(GEAR_STEPS) > SHEET_INNER_BORDER[2] - TEXT_CLEARANCE:
    raise AssertionError("the steps for each gear run past the right border")
if _sheet_y(SCREW_TOP_Y + AXIS_OVERRUN) > SHEET_INNER_BORDER[3] - TEXT_CLEARANCE:
    raise AssertionError("sheet 3's exploded view runs past the top border")
if CAPTION_XY[1] > _EXPLODED_BOTTOM - TEXT_CLEARANCE or CAPTION_XY[1] < _EXPLODED_BOTTOM - 0.020:
    raise AssertionError("sheet 3's caption is not adjacent below the exploded view")
if _LABEL_BOTTOM < TITLE_BLOCK_TOP + TEXT_CLEARANCE:
    raise AssertionError("sheet 3's leader labels run into the title block")
if _LABEL_TOP > SHEET_INNER_BORDER[3] - TEXT_CLEARANCE:
    raise AssertionError("sheet 3's leader labels run past the top border")
if _EXPLODED_LABEL_BOXES[PIN_LABEL][3] < _sheet_y(_PIN_TOP):
    raise AssertionError("sheet 3's item 3 label dips below item 3's tip")


def _place_settings_sheet(adapter: Any) -> None:
    """Sheet 2: the setting table across the top, fitting steps 16-31 in two
    columns beneath it, and a bottom-left reference isometric."""
    _activate_sheet(adapter, SHEET_NAMES[1])
    ref_iso = _kit_view(
        adapter,
        "*Isometric",
        REF_ISO_CENTER,
        ISO_SCALE,
        frozenset(BOM_COMPONENTS),
    )
    set_high_quality_shaded_with_edges(
        adapter, ref_iso, label="cam turning kit sheet 2 reference isometric"
    )
    apply_view_configuration(
        adapter,
        ref_iso,
        role=ViewRole.FULL_DETAIL,
        label="cam turning kit sheet 2 *Isometric",
    )
    _activate_sheet(adapter, SHEET_NAMES[1])
    _place_setting_table(adapter)
    _add_note(adapter, SETUP_STEPS, SETUP_STEPS_XY, label="throw set-up steps")
    _add_note(adapter, GEAR_STEPS, GEAR_STEPS_XY, label="steps for each gear")
    _add_note(
        adapter,
        REF_ISO_NOTE,
        REF_ISO_NOTE_XY,
        label="sheet 2 reference isometric caption",
    )


def _place_exploded_sheet(adapter: Any) -> Callable[[], None]:
    """Sheet 3: items 1-3 seated in the right view, the phantom gear and
    items 4 and 5 drawn off item 2's axis in fitting order, labelled
    (rule 22)."""
    label = "cam turning kit exploded view"
    _activate_sheet(adapter, SHEET_NAMES[2])
    view = _kit_view(
        adapter,
        "*Right",
        EXPLODED_CENTER,
        DETAIL_SCALE,
        frozenset({BODY, STUB, CLOCK_PIN}),
    )
    set_hidden_lines_removed(adapter, view)
    apply_view_configuration(adapter, view, label=label)
    groups = exploded_lines()
    fonts = {
        "phantom": (PHANTOM_STYLE, PHANTOM_WIDTH),
        "item": (ITEM_STYLE, ITEM_WIDTH),
        "axis": (AXIS_STYLE, AXIS_WIDTH),
    }
    sketched = {}
    for group, lines in groups.items():
        keys = list(lines)
        sheet = model_points_in_view(
            adapter,
            view,
            [
                tuple(value / 1000.0 for value in point)
                for key in keys
                for point in lines[key]
            ],
            label=f"{label} {group}",
        )
        style, width = fonts[group]
        sketched[group] = sketch_lines(
            adapter,
            view,
            {key: (sheet[2 * i], sheet[2 * i + 1]) for i, key in enumerate(keys)},
            style=style,
            width=width,
            label=f"{label} {group}",
        )
    rebuild_drawing(adapter, label=label)

    def assert_lines(stage: str) -> None:
        for group, lines in sketched.items():
            style, width = fonts[group]
            require_placed(
                adapter,
                lines,
                style=style,
                width=width,
                label=f"{label} {group}",
                stage=stage,
            )

    assert_lines("drawn")
    texts = list(LABEL_TIPS)
    points = model_points_in_view(
        adapter,
        view,
        [tuple(value / 1000.0 for value in LABEL_TIPS[text]) for text in texts],
        label=f"{label} label tips",
    )
    tips = dict(zip(texts, points, strict=True))
    positions = exploded_label_positions(tips)
    for text, (x0, y0, x1, y1) in label_boxes(positions).items():
        if (
            x0 < SHEET_INNER_BORDER[0]
            or x1 > SHEET_INNER_BORDER[2]
            or y0 < SHEET_INNER_BORDER[1]
            or y1 > SHEET_INNER_BORDER[3]
        ):
            raise RuntimeError(f"{label}: {text!r} would leave the border")
    for text in texts:
        add_leader_note(
            adapter,
            text,
            text_xy=positions[text],
            attach_xy=tips[text],
            label=f"{label}: {text.splitlines()[0]}",
            view=view,
        )
    _activate_sheet(adapter, SHEET_NAMES[2])
    _add_note(adapter, EXPLODED_CAPTION, positions[EXPLODED_CAPTION], label="caption")
    return lambda: assert_lines("settled")


def _place_setting_table(adapter: Any) -> None:
    """Sheet 2's setting table, its read-back box inside the border and above
    the two fitting-step columns."""
    label = "cam turning kit setting table"
    _activate_sheet(adapter, SHEET_NAMES[1])
    box = insert_general_table(
        adapter,
        title=SETTING_TABLE_TITLE,
        header=SETTING_TABLE_HEADER,
        rows=SETTING_TABLE_ROWS,
        top_left=SETTING_TABLE_XY,
        label=label,
    )
    if box[0] < SHEET_INNER_BORDER[0] + SETTING_TABLE_CLEARANCE:
        raise RuntimeError(f"{label}: runs past the left border at {box!r}")
    if box[2] > SHEET_INNER_BORDER[2] - SETTING_TABLE_CLEARANCE:
        raise RuntimeError(f"{label}: runs past the right border at {box!r}")
    if box[1] < SETTING_TABLE_FLOOR:
        raise RuntimeError(
            f"{label}: runs down into the fitting steps at {box!r}"
        )


@_telemetry.traced("drawing.dt_cylinder_gear_tl_cam_turning_assembly")
def build(adapter: Any) -> dict[str, str]:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"source assembly is missing: {SOURCE}")

    check("open cam turning kit drawing source", adapter.open_model(str(SOURCE)))
    properties = read_required_properties(
        _early_bound(adapter.currentModel, "IModelDoc2"),
        ("Number", "Revision", "Title", "Material Specification", "Finish", "Quantity"),
        required=("Number", "Revision", "Material Specification", "Finish", "Quantity"),
    )
    if properties["Number"] != DRAWING_NUMBER:
        raise RuntimeError(
            f"cam turning kit source Number {properties['Number']!r} != {DRAWING_NUMBER!r}"
        )
    new_project_drawing(
        adapter, layout=SPEC.layout, scale=SHEET_SCALE, unit=CONTRACT.drawing_unit
    )
    create_blank_drawing_sheets(adapter, SHEET_NAMES, label="cam turning kit package")
    ddoc = _early_bound(adapter.currentModel, "IDrawingDoc")
    for name in SHEET_NAMES:
        _activate_sheet(adapter, name)
        sheet = _early_bound(ddoc.GetCurrentSheet(), "ISheet")
        if not sheet.SetScale(*SHEET_SCALES[name], False, False):
            raise RuntimeError(f"failed to set cam turning kit sheet scale: {name}")
    _activate_sheet(adapter, SHEET_NAMES[0])
    sheet_settled = _place_sheet(adapter)
    _place_settings_sheet(adapter)
    exploded_settled = _place_exploded_sheet(adapter)

    def settled() -> None:
        sheet_settled()
        exploded_settled()

    return finalize_drawing(
        adapter,
        OUTPUTS,
        layout=SPEC.layout,
        pdf_title="Cylinder Gear Cam Turning Fixture Kit Assembly Drawing",
        scale=SHEET_SCALE,
        expected_sheet_names=SHEET_NAMES,
        sheet_layouts=SHEET_LAYOUTS,
        sheet_scales=SHEET_SCALES,
        settled_checks=(settled,),
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[ARTIFACT_STEM])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))
