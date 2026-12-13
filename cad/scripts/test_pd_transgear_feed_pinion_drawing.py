"""Offline contracts for the feed-pinion sleeve (MHA-PD-10) and its drawing."""

from __future__ import annotations

import itertools
import math
import re
from pathlib import Path

import pytest

import _config
import build_pd_transgear_feed_pinion as part
import draw_pd_transgear_feed_pinion as drawing
import pd_transgear_disc_hub_spec as _hub
import pd_transgear_feed_pinion_callouts as callouts
import pd_transgear_feed_pinion_spec as spec
import paper_drive_stock_native as stock_native
import paper_drive_stock_drawing as stock_drawing
from _drawing_contract import (
    PRECISION_MIGRATED_DRAWINGS,
    model_toleranced_dimensions,
)
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_types import DRAWING_TEMPLATES
from _layout_audit import TEXT_CLEARANCE_HEIGHTS
from _layout_geometry import ARROW_TEXT_CLEARANCE_M, Box, estimate_text_box
from _gear_quality import (
    toothspace_runout_tir_mm,
)
from _printed_tolerance import (
    edge_break_chamfer_mm,
    inside_corner_radius_mm,
    printed_band_mm,
)
from pd_cluster_stack_band import FIT_LENGTH_BAND_IN, STACK_NAME
from paper_drive_stock_inspection import (
    span_contact_points_mm,
    toothspace_gauge_contact_mm,
)


def test_required_drawing_paths() -> None:
    assert drawing.SLDDRW.as_posix().endswith("/slddrw/pd-transgear-feed-pinion.SLDDRW")
    assert drawing.PDF.as_posix().endswith("/pdf/pd-transgear-feed-pinion.pdf")
    assert drawing.PNG.as_posix().endswith("/png/pd-transgear-feed-pinion_drawing.png")
    assert (
        DRAWINGS_BY_NAME["pd_transgear_feed_pinion"].script
        == Path(drawing.__file__).resolve()
    )


def test_every_marked_dimension_is_placed_and_has_places() -> None:
    assert part.DRAWING_DIMENSIONS is callouts.DRAWING_DIMENSIONS
    assert part.DRAWING_PRECISION is callouts.DRAWING_PRECISION
    for feature, names in spec.DRAWING_DIMENSIONS.items():
        assert names <= callouts.DRAWING_DIMENSIONS[feature], feature
    assert (
        callouts.DRAWING_DIMENSIONS["SleeveProfile"]
        - spec.DRAWING_DIMENSIONS["SleeveProfile"]
        == {"OilHoleStation"}
    )
    marked = set().union(*callouts.DRAWING_DIMENSIONS.values())
    keeps = (
        drawing.FRONT_KEEP,
        drawing.RIGHT_KEEP,
        drawing.LEFT_KEEP,
        drawing.REAR_KEEP,
        drawing.NOSE_KEEP,
    )
    assert sum(len(keep) for keep in keeps) == len(marked)
    assert set().union(*keeps) == marked
    assert set(callouts.DRAWING_PRECISION_BY_NAME) == marked


def test_part_authors_every_callout_on_a_marked_dimension() -> None:
    """#1942: the sheet only reads text lanes back; the part writes them on
    the dimensions it marks, and every band tighter than its row names its
    mate and fit at its own callout (rule 4), the teeth's once in the gear
    data block both tooth dimensions link (2026-11-07 screen)."""
    assert part.callouts is callouts
    source = Path(drawing.__file__).read_text(encoding="utf-8")
    assert "set_dimension_callouts" not in source and ".SetText(" not in source
    for feature, by_name in callouts.authored_text().items():
        assert set(by_name) <= callouts.DRAWING_DIMENSIONS[feature], feature
    below = {
        name: text
        for (_feature, name), text in callouts.CALLOUTS[callouts.CALLOUT_BELOW].items()
    }
    assert below["BoreDia"] == callouts.BORE_CALLOUT
    assert callouts.BORE_CALLOUT.startswith(callouts.BORE_PROCESS_CALLOUT)
    assert callouts.BORE_CALLOUT.endswith(callouts.BORE_FIT_CALLOUT)
    for name in ("BossDia", "FaceWidth", "OverallLength"):
        assert spec.HUB_NUMBER in below[name], name
    # The flat names the hub's set screw whose cup lands on it (#3902); its
    # end location prints its limits alone, the mate already named on the
    # flat (r4).
    assert callouts.HUB.SET_SCREW_NUMBER in below["FlatToAxis"]
    assert "FlatEnd" not in below
    assert below["OutsideDia"] == callouts.MESH_CALLOUT == "SEE GEAR DATA"
    # The span prints as a reference in GEAR DATA (owner ruling Q45 c): no
    # span dimension, no span callout.
    assert "ToothSpan" not in below
    assert not hasattr(callouts, "SPAN_CALLOUT")
    assert spec.PIN_NUMBER not in below["OverallLength"]
    assert spec.HUB_NUMBER in below["OverallLength"]
    # The disc cluster stack is named once, on the overall (r8 review, rule
    # 7): the tooth length names only the spigot it seats.
    assert STACK_NAME in below["OverallLength"]
    assert STACK_NAME not in below["FaceWidth"]
    for name in ("FaceWidth", "OverallLength"):
        assert "FACED" not in below[name], name
    # Rule 7: size and process rows, then at most two lines of words below the
    # size (including SEE NOTE links so no callout carries 3 lines below size).
    for name, text in below.items():
        words = [
            row
            for row in text.split("\n")
            if row != callouts.BORE_PROCESS_CALLOUT
        ]
        assert len(words) <= 2, name
    # The boss (made to fit) and the oil hole's axial station (match-drilled
    # at assembly) print REF, parenthesised by prefix/suffix lanes the part
    # authors; a location carries no text below (rule 7).
    assert callouts.CALLOUTS[callouts.TEXT_PREFIX] == {
        ("RootProfile", "RootDia"): "ROOT DIAMETER <MOD-DIAM>",
        ("SleeveProfile", "BossDia"): "(<MOD-DIAM>",
        ("SleeveProfile", "OilHoleStation"): "(",
    }
    assert callouts.CALLOUTS[callouts.TEXT_SUFFIX] == {
        ("SleeveProfile", "BossDia"): ")",
        ("SleeveProfile", "OilHoleStation"): ")",
    }
    assert "OilHoleStation" not in below


def test_fits_take_standard_names_and_name_their_mates() -> None:
    """2026-11-07 screens (rule 4): each fit takes a standard fit name, its
    mate and its clearance as REF, or a bench acceptance where a plane-to-
    plane clearance would read ambiguously; no private DIA CLR / CLR; the
    matched boss names its mate by name and number, and the rack's number
    prints where its function is stated."""
    import pd_transgear_disc_hub_spec as hub

    standard = ("RUNNING FIT", "SLIDING FIT", "LOCATIONAL CLEARANCE FIT")
    # Fit audit 2026-11-23: the reamed bore prints no band and no
    # clearance; the pair's acceptance prints once, on the pin's sheet
    # (review-fix r1: not on both members).
    text = callouts.BORE_CALLOUT
    assert not any(name in text for name in standard), text
    assert spec.PIN_NUMBER in text, text
    assert callouts.BORE_PROCESS_CALLOUT == "REAM THRU"
    assert callouts.BORE_FIT_CALLOUT == f"{spec.PIN_NUMBER} IS TURNED TO THIS BORE"
    assert "NO SHAKE" not in text
    assert not re.search(r"\d*\.\d", callouts.BORE_CALLOUT)
    # Owner ruling 2026-11-24: the reasons are in the part's necessity file,
    # not on the sheet; no callout carries a KEEPS line.
    assert not hasattr(callouts, "BORE_NECESSITY")
    assert not hasattr(callouts, "BOSS_NECESSITY")
    # Fit audit 2026-11-23 (rule 4, made to fit): the boss is turned last to
    # the hub's reamed bore and accepted by feel; it prints no limits and no
    # clearance range.
    assert callouts.BOSS_CALLOUT == (
        f"TURN TO {callouts.HUB_NAME} {spec.HUB_NUMBER}: SLIDES ON, NO ROCK"
    )
    for text in (callouts.BORE_CALLOUT, callouts.BOSS_CALLOUT, callouts.FLAT_CALLOUT,
                 callouts.FACE_WIDTH_CALLOUT):
        assert "KEEPS" not in text, text
    assert not re.search(r"\.\d", callouts.BOSS_CALLOUT)
    assert hub.BOSS_CLEARANCE_LIMITS == pytest.approx((0.0, 0.001 * 25.4))
    # The flat is no fit; the hub's set screw lands on it, named (#3902).
    assert hub.SET_SCREW_NUMBER in callouts.FLAT_CALLOUT
    assert not any(name in callouts.FLAT_CALLOUT for name in standard)
    # The matched (turned-to-bore) boss names the hub as the shop reads it.
    assert _config.parts("pd-transgear-disc-hub")["title"].upper().endswith(
        callouts.HUB_NAME
    )
    assert f"{callouts.HUB_NAME} {spec.HUB_NUMBER}" in callouts.BOSS_CALLOUT
    texts = [
        *callouts.CALLOUTS[callouts.CALLOUT_BELOW].values(),
        drawing.GEAR_DATA_NOTE,
        callouts.TOOTH_SPACE_CALLOUT,
        drawing.OIL_HOLE_NOTE,
        spec.DRAWING_NOTES,
    ]
    sheet = "\n".join(texts)
    assert "DIA CLR" not in sheet and not re.search(r"\bCLR\b", sheet)
    assert f"MATES WITH:  FEED RACK {callouts.RACK_NUMBER}" in drawing.GEAR_DATA_NOTE


def test_sheet_authors_no_manufacturing_value() -> None:
    # drawing-simplicity-policy.md `How the repository implements the guidelines`: places and bands come from the part; the sheet reads them back.
    assert Path(drawing.__file__).name in PRECISION_MIGRATED_DRAWINGS


def test_bands_come_from_named_spec_constants() -> None:
    assert model_toleranced_dimensions(part) == {
        ("SleeveProfile", "OverallLength"): "OVERALL_LENGTH_BAND",
        ("GearBlank", "FaceWidth"): "FACE_WIDTH_BAND",
        ("SleeveProfile", "OutsideDia"): "*OUTSIDE_DIA_DEVIATIONS",
    }
    # A band tighter than its printed row needs a functional reason (drawing-guidelines.md rule 4):
    # the disc cluster stack's +/-.001 lengths at three places and the tip
    # class at four, where the inch title block has no row, so each carries
    # its own explicit band.  The flat prints .141 bare under the title
    # block's .XXX row, its .136 least that of the former .138 ±.002: nothing
    # fails at ±.005 (rules 4 and 17; Main, 2026-12-06; precedent D8
    # (2026-11-24); see #2144).  The boss is made to fit the hub's bore: REF
    # at three places, no band.
    assert spec.OVERALL_LENGTH_BAND == spec.FACE_WIDTH_BAND == FIT_LENGTH_BAND_IN
    by_name = spec.DRAWING_PRECISION_BY_NAME
    assert spec.STATION_PLACES == spec.FACE_WIDTH_PLACES == 3
    assert by_name["FlatToAxis"] == 3
    assert spec.FLAT_TO_AXIS_BAND == pytest.approx((0.005 * 25.4, -0.005 * 25.4))
    assert spec.FLAT_TO_AXIS + spec.FLAT_TO_AXIS_BAND[1] == pytest.approx(0.136 * 25.4)
    assert by_name["OutsideDia"] == 4
    assert by_name["BossDia"] == 3
    assert not hasattr(spec, "BOSS_DIA_DEVIATIONS")


def test_root_prints_as_the_cutter_depth_floor() -> None:
    # swTolType_e.swTolMIN (offline API docs) prints the nominal then "MIN".
    assert spec.ROOT_DIA_TOL_TYPE == 5
    places = spec.DRAWING_PRECISION_BY_NAME["RootDia"]
    expected_root = 2.0 * spec.STOCK_PROFILE.root_radius_min_mm
    corners = spec.manufactured_profiles()
    minimum = min(2.0 * profile.root_radius_min_mm for profile in corners)
    # The MIN is floored on the printed inch grid, never rounded up.
    expected_floor = math.floor(minimum / 25.4 * 10**places) / 10**places * 25.4
    assert spec.ROOT_DIA == pytest.approx(expected_root)
    assert spec.ROOT_DIA_MIN == pytest.approx(expected_floor)
    assert spec.ROOT_DIA_MIN <= minimum <= spec.ROOT_DIA
    assert spec.ROOT_DIA_DEVIATIONS == (0.0, 0.0)
    assert spec.ROOT_DEPTH_X_MIN == pytest.approx(
        min(profile.root_point(profile.root_half_angle_rad)[0] for profile in corners)
    )


def test_disc_front_stands_a_spigot_length_ahead_of_the_step() -> None:
    """The hub's spigot seats on the 12T's step and carries the disc on its
    flange, so the disc's front face is the step plus the spigot; the disc's
    bore stands radially outside the 12T's tips, so its rear face never
    meets the teeth, and stands ahead of the step at every printed limit."""
    import pd_rack_pinion_spec as disc
    import pd_transgear_disc_hub_spec as hub

    assert spec.DISC_FRONT_STATION == pytest.approx(spec.FACE_WIDTH + hub.SPIGOT_LENGTH)
    assert spec.DISC_FRONT_STATION == pytest.approx((0.535 + 0.144) * 25.4)
    assert spec.DISC_FRONT_STATION_BAND == pytest.approx(
        spec.FACE_WIDTH_BAND + hub.SPIGOT_LENGTH_BAND
    )
    assert disc.BORE_DIA_MIN > spec.OUTSIDE_DIA + spec.OUTSIDE_DIA_BAND[0]
    assert hub.DISC_STEP_GAP_WORST > 0.0


def test_boss_takes_the_hub_bore_and_flat_the_hub_set_screw() -> None:
    """One round size for the hub's plain bore; the flat takes the cup of
    the hub's MHA-PD-VN-73 radial set screw (owner ruling 2026-11-29,
    #3902): at every limit of the flat's .141 at the title block's ±.005 the
    flat's least chord, on the boss's least round, holds the whole cup."""
    import pd_transgear_disc_hub_spec as hub
    import pd_vn_transgear_hub_set_screw_spec as set_screw

    inch = 25.4
    # The boss is turned to the hub's reamed bore: the reamer's size is the
    # boss's modelled largest.
    assert hub.BORE_DIA == pytest.approx(spec.BOSS_DIA + max(spec.BOSS_DIA_BAND))
    assert hub.BORE_DIA == pytest.approx(0.3135 * inch)
    assert hub.BOSS_CLEARANCE_LIMITS[0] >= 0.0
    assert hub.SET_SCREW_NUMBER == _config.parts("pd-vn-transgear-hub-set-screw")["number"]
    boss_r_min = (spec.BOSS_DIA + min(spec.BOSS_DIA_BAND)) / 2.0
    flat_max = spec.FLAT_TO_AXIS + spec.FLAT_TO_AXIS_BAND[0]
    chord = 2.0 * math.sqrt(boss_r_min**2 - flat_max**2)
    assert hub.SET_SCREW_FLAT_CHORD_MIN == pytest.approx(chord)
    assert chord == pytest.approx(0.1127 * inch, abs=0.0001 * inch)
    assert chord > set_screw.CUP_DIA


def test_step_face_is_square_to_the_bore() -> None:
    """The hub's spigot seats on the step, so the step face is held square
    to the bore (datum A) over the tip circle at the shop's .001 row; the
    frame prints the spec's value."""
    assert spec.BORE_DATUM == "A"
    assert spec.STEP_FACE_PERPENDICULARITY == pytest.approx(0.001 * 25.4)
    assert spec.STEP_FACE_PERPENDICULARITY_ZONE_DIA == spec.OUTSIDE_DIA
    assert spec.GEOMETRIC_TOLERANCES_IN == {
        "step face perpendicularity to bore": ".001"
    }


def test_step_face_air_is_accepted_at_assembly_at_the_floor() -> None:
    """Delegated ruling 2026-11-07 (Main, #2144): the collar-to-disc air the
    step face's squareness closes is felt at MHA-PD-00, at the same floor the
    collar stack keeps for every other source; the platen stack still charges
    the face."""
    import build_pd_paper_drive_assembly as assembly
    import pd_cluster_air as air
    import pd_transgear_drive_collar_spec as collar

    label = "sleeve step face perpendicularity"
    # MHA-PD-00's feeler accepts other sources too (hub spigot end, pin S).
    assert label in air.ASSEMBLY_ACCEPTED_COLLAR_SOURCES
    assert label not in air.COLLAR_AIR.terms
    assert air.COLLAR_AIR.statistical_mm >= air.COLLAR_AIR_MIN
    assert air.COLLAR_AIR_MIN == collar.COLLAR_DISC_AIR_MIN
    assert "ONE FULL TURN" in collar.COLLAR_DISC_AIR_PHRASE
    assert assembly.PLATEN_AIR.terms[label] > 0.0


def test_step_frame_lands_on_the_step_face() -> None:
    # The frame's leader lands on the step face's edge-on line in the
    # section, between the boss and the tip on the +Y tooth.
    s = drawing.VIEW_SCALE[0] / 1000.0
    x, y = drawing.STEP_FACE_EDGE
    assert x == pytest.approx(drawing._side_x(spec.FACE_WIDTH))
    axis_y = drawing.RIGHT_CENTER[1]
    assert axis_y + spec.BOSS_DIA / 2.0 * s < y < axis_y + spec.OUTSIDE_DIA / 2.0 * s
    assert drawing.STEP_FRAME[1] > drawing._SIDE_TOP


def test_full_depth_covers_the_racks_worst_reach() -> None:
    """R9-67: the 12T cuts full depth from the rear face over the rack's whole
    width at the printed worst case of the stack behind the platen."""
    import build_pd_paper_drive_assembly as assembly
    import pd_rack_pinion_spec as disc

    reach = assembly.RACK_FRONT_FROM_SLEEVE_REAR_WORST
    assert spec.FULL_DEPTH_MIN >= reach
    assert spec.FULL_DEPTH_MIN < spec.FACE_WIDTH - spec.FACE_WIDTH_BAND
    # The platen stands between the rack's front face and the disc's rear
    # face, so the rack never reaches within the platen's thickness of it in
    # the limit that sets its reach: the disc at its furthest forward on the
    # sleeve (the step and spigot at their longest, the disc thickest).
    disc_rear = (
        spec.DISC_FRONT_STATION + spec.DISC_FRONT_STATION_BAND - disc.FACE_WIDTH_MAX
    )
    assert reach + assembly.PLATE_THICKNESS < disc_rear


def test_cutter_run_out_ends_inside_its_limit_clear_of_the_disc() -> None:
    """The run-out at its worst, and the printed limit, stand at least
    RUNOUT_DISC_CLEARANCE behind the disc's nearest rear face: the slots end
    under the hub's spigot, which the disc stands outside radially."""
    import pd_rack_pinion_spec as disc

    assert spec.DISC_REAR_MIN == pytest.approx(
        spec.DISC_FRONT_STATION - spec.DISC_FRONT_STATION_BAND - disc.FACE_WIDTH_MAX
    )
    assert spec.RUNOUT_DISC_CLEARANCE == pytest.approx(0.002 * 25.4)
    limit = spec.DISC_REAR_MIN - spec.RUNOUT_DISC_CLEARANCE
    assert spec.CUTTER_RUNOUT_END_WORST <= spec.CUTTER_RUNOUT_MAX <= limit
    # The physical cutter radius is located by deepest ground X, not the
    # nonconcentric root norm used to inspect the material's minimum wall.
    assert spec.RUNOUT_RISE_WORST == pytest.approx(
        (spec.BOSS_DIA + spec.BOSS_DIA_BAND[0]) / 2.0 - spec.ROOT_DEPTH_X_MIN
    )
    # The largest cutter at the full-depth MIN still runs out inside the MAX.
    rise = spec.RUNOUT_RISE_WORST
    assert (
        spec.FULL_DEPTH_MIN + spec.cutter_runout(spec.CUTTER_DIA_MAX, rise)
        <= spec.CUTTER_RUNOUT_MAX
    )
    # Negative control derives an oversized cutter from the actual station
    # limit instead of pinning a formerly acceptable catalog diameter.
    length = spec.CUTTER_RUNOUT_MAX - spec.FULL_DEPTH_MIN
    big = 1.01 * (length * length + rise * rise) / rise
    assert spec.FULL_DEPTH_MIN + spec.cutter_runout(big, rise) > spec.CUTTER_RUNOUT_MAX


def test_cutter_stations_are_native_banded_model_dimensions() -> None:
    """Codex P2 on R9-67: the full-depth window and the run-out limit print as
    the model's own dimensions, band and places on the part, not as numbers
    frozen into note text (drawing-simplicity-policy.md `How the repository implements the guidelines` and drawing-guidelines.md rule 12 (hole and slot callouts say what to do))."""
    assert {"FullDepth", "CutterRunout"} <= spec.DRAWING_DIMENSIONS["SleeveProfile"]
    places = spec.DRAWING_PRECISION_BY_NAME
    assert places["FullDepth"] == spec.FULL_DEPTH_PLACES == 3
    assert places["CutterRunout"] == spec.CUTTER_RUNOUT_PLACES == 3
    # The full depth covers the rack, a one-sided need, so it prints as a
    # MIN at the modelled station (2026-10-27 review, r1, r3); the run-out
    # MAX (swTolType_e.swTolMAX) caps it.  Each nominal is the limit it
    # prints.
    assert spec.FULL_DEPTH_TOL_TYPE == 5  # swTolType_e.swTolMIN
    assert spec.FULL_DEPTH_MIN == spec.FULL_DEPTH
    assert round(spec.FULL_DEPTH / 25.4, spec.FULL_DEPTH_PLACES) * 25.4 == pytest.approx(
        spec.FULL_DEPTH
    )
    # codjiflo P2 (0247213): a smaller cutter or shallower profile runs out
    # sooner, so over every accepted part only the run-out MAX bounds the
    # full depth and the cutter's end.
    assert spec.FULL_DEPTH_MAX == spec.CUTTER_RUNOUT_MAX
    assert spec.CUTTER_RUNOUT_END_WORST == spec.CUTTER_RUNOUT_MAX
    assert spec.CUTTER_RUNOUT_TOL_TYPE == 6
    lower, upper = spec.CUTTER_RUNOUT_DEVIATIONS
    assert upper == 0.0
    assert spec.CUTTER_RUNOUT_MAX + lower == pytest.approx(spec.FULL_DEPTH_MIN)
    # No number the model owns is retyped into the notes.
    lines = spec.DRAWING_NOTES.splitlines()
    for value in (
        f"{spec.FULL_DEPTH / 25.4:.3f}".lstrip("0"),
        f"{spec.CUTTER_RUNOUT_MAX / 25.4:.3f}".lstrip("0"),
    ):
        assert value not in spec.DRAWING_NOTES, value
    # A shop note states requirements only: the cutter is method.  The
    # tooth-edge exception is flagged at the teeth by a leader (rule 7), so
    # the block keeps only the wall, numbered; the flat's callout links it.
    assert lines == [f"1. {spec.FLAT_WALL_NOTE}"]
    assert callouts.FLAT_CALLOUT.splitlines()[-1] == "SEE NOTE 1"
    assert max(len(line) for line in lines) <= 70
    # Short names, printed under the value, so the text stands left of VIEW
    # C's rear face; the rack's number prints where its width is covered.
    assert callouts.RACK_NUMBER in callouts.FULL_DEPTH_CALLOUT
    # #2423 (owner ruling 2026-11-20): the run-out limit names the product,
    # gaps running out on the boss, not the cutter, and no method word.
    runout = callouts.CUTTER_RUNOUT_CALLOUT
    assert "BOSS" in runout and "PARTIAL DEPTH" in runout
    assert "CUTTER" not in runout and "STOP" not in runout and "STONE" not in runout
    # Their witnesses run along the floor of the gap facing the outside
    # view: model 195°, a gap centre (gap centres at 15° + k·30°).
    assert spec.GAP_FLOOR_WITNESS_Y == pytest.approx(
        spec.ROOT_DIA_MIN / 2.0 * math.sin(math.radians(195.0))
    )
    assert (195.0 - 180.0 / spec.TEETH) % (360.0 / spec.TEETH) == pytest.approx(0.0)


def test_flat_end_mill_reaches_the_end_wall_clear_of_the_hub() -> None:
    """The flat is cut by an end mill parallel to the sleeve axis, plunged
    from the nose: its flutes cover the longest flat with 0.5 to spare.  The
    wall stops nothing: the hub's set screw's tap lies wholly ahead of it
    and of its inside corner at every printed limit (#3902)."""
    import pd_transgear_disc_hub_spec as hub

    # The end mill reaches the MAX station on the longest sleeve; a longer
    # flat toward the MIN is the shop's choice of cutter.
    assert spec.FLAT_REACH == pytest.approx(
        spec.OVERALL_LENGTH + spec.STATION_TOL - spec.FLAT_END_STATION
    )
    assert spec.FLAT_CUTTER_FLUTE_MIN >= spec.FLAT_REACH + 0.5
    # codjiflo P1 on 65a022125: the printed MIN keeps the wall off the step
    # the spigot seats on (longest tooth length plus the title block's edge
    # break) and off the cutter's run-out.
    edge_break = edge_break_chamfer_mm(unit="in")
    assert spec._TITLE_BLOCK_EDGE_BREAK == edge_break
    assert spec.FLAT_END_MIN >= (
        spec.FACE_WIDTH + spec.FACE_WIDTH_BAND + edge_break
    )
    assert spec.FLAT_END_MIN >= spec.CUTTER_RUNOUT_MAX
    assert spec.FLAT_END_TOL_TYPE == 3  # swTolType_e.swTolLIMIT
    assert spec.FLAT_END_DEVIATIONS == (
        pytest.approx(spec.FLAT_END_MIN - spec.FLAT_END_STATION), 0.0
    )
    # Looser than the title block's row at the limits' places.
    assert spec.FLAT_END_STATION - spec.FLAT_END_MIN > 2.0 * printed_band_mm(
        spec.FLAT_END_PLACES, unit="in"
    )
    # The tap's axis in the sleeve's frame at the shortest stack: least
    # tooth length, shortest spigot, the station's least.
    corner = inside_corner_radius_mm(unit="in")
    worst = (
        spec.FACE_WIDTH
        - spec.FACE_WIDTH_BAND
        + hub.SPIGOT_LENGTH_MIN
        + min(hub.SET_SCREW_STATION_RANGE)
        - (hub.SET_SCREW_TAP_MAJOR + hub.SET_SCREW_TAP_MAJOR_ALLOWANCE) / 2.0
        - (spec.FLAT_END_STATION + spec.STATION_TOL + corner)
    )
    # codjiflo P2 on edb402b/482fbdc (#2006): the title block lets the
    # flat's floor meet the wall in an inside corner up to its ceiling; the
    # tap's thread major stays ahead of that blend, over the flat.
    assert hub.SET_SCREW_FLAT_END_CLEARANCE_WORST == pytest.approx(worst)
    assert worst == pytest.approx(0.100 * 25.4, abs=0.0005 * 25.4)


def test_flat_volume_is_the_boss_segment() -> None:
    radius = spec.BOSS_DIA / 2.0
    half_angle = math.acos(spec.FLAT_TO_AXIS / radius)
    segment = radius**2 * (half_angle - math.sin(half_angle) * math.cos(half_angle))
    assert part.V_FLAT == pytest.approx(
        segment * (spec.OVERALL_LENGTH - spec.FLAT_END_STATION)
    )
    # The bore stays under the flat: it never breaks through.
    assert spec.BORE_DIA / 2.0 < spec.FLAT_TO_AXIS


def test_bore_runs_on_the_pin() -> None:
    """Fit audit 2026-11-23: the bore is the set reamer's, printed with no
    band; the pin's shank is turned last to it by feel.  The bands here are
    ANALYSIS numbers (what the reamer's bore models), and
    the clearance they give is the stack's input, not a printed limit."""
    import pd_transgear_pin_spec as pin

    assert spec.BORE_DIA == pytest.approx(0.1260 * 25.4)
    assert spec.BORE_PLACES == 3
    assert not hasattr(spec, "BORE_DEVIATIONS")
    b_upper, b_lower = spec.BORE_DIA_BAND
    clearance = (spec.BORE_DIA + b_lower - pin.DIA_MAX, spec.BORE_DIA + b_upper - pin.DIA_MIN)
    assert clearance == pytest.approx(spec.BORE_DIAMETRAL_CLEARANCE)
    # Owner ruling 2026-11-24, fit audit question 5: pin +0/-.0005 in the
    # reamer's +.0010/0, the one band the three running bores share
    # (pd_transgear_pin_spec owns it).
    assert (b_upper, b_lower) == pytest.approx((0.0010 * 25.4, 0.0))
    assert spec.BORE_DIA_BAND is pin.RUNNING_BORE_DIA_BAND
    assert spec.BORE_DIAMETRAL_CLEARANCE is pin.RUNNING_CLEARANCE
    assert clearance == pytest.approx((0.0010 * 25.4, 0.0025 * 25.4))


def test_oil_hole_lands_on_a_tooth_centre() -> None:
    # Finite master gaps are centred at +X; the native seed rotates half a
    # physical pitch so +X, and every integer pitch from it, is a tooth.
    gap_centre = 180.0 / spec.TEETH
    pitch = 360.0 / spec.TEETH
    offset = (spec.OIL_HOLE_AZIMUTH_DEG - gap_centre) % pitch
    assert offset == pytest.approx(pitch / 2.0)  # +Y is a tooth centre


def test_walls_meet_the_target_worst_case() -> None:
    for name, nominal, worst in spec.WALLS:
        assert worst >= spec.WALL_TARGET, name
        assert nominal >= worst, name
    # The wall under the flat is the one held to the floor, not the target,
    # and the sheet prints its worst case floored on the .001 in grid.
    assert spec.WALL_FLOOR <= spec.FLAT_WALL_WORST < spec.WALL_TARGET
    assert spec.FLAT_WALL_WORST <= spec.FLAT_WALL
    # .141 -.005 flat over the modelled Ø.1270 bore's radius: .0725, over the
    # printed .072 MIN (RV-03 as ruled; the least kept by the nominal).
    assert spec.FLAT_WALL_WORST == pytest.approx((0.136 - 0.1270 / 2.0) * 25.4)
    # RV-04 (owner ruling 2026-11-24: "Yes: restate RV-04 to .0730 and build
    # the full form."): the boss wall at the nose between the two .010 breaks.
    boss_wall = dict((name, worst) for name, _nominal, worst in spec.WALLS)["boss"]
    assert boss_wall - 2 * 0.010 * 25.4 == pytest.approx(0.0730 * 25.4)
    from machinist_exceptions import load_exceptions

    reason = next(
        entry.reason
        for entry in load_exceptions(_config.CONFIG_DIR, "pd-transgear-feed-pinion", "part")
        if entry.id == "RV-04"
    )
    assert "the worst wall is .0730" in reason
    assert "1. D-FLAT WALL TO BORE .072 MIN." in spec.DRAWING_NOTES.splitlines()
    assert spec.FLAT_WALL_PRINTED <= spec.FLAT_WALL_WORST
    assert spec.FLAT_WALL_WORST - spec.FLAT_WALL_PRINTED < 0.001 * 25.4
    printed = re.search(r"(\d*\.\d+) MIN", spec.FLAT_WALL_NOTE)
    assert printed is not None
    assert float(printed.group(1)) * 25.4 == pytest.approx(spec.FLAT_WALL_PRINTED)
    assert f"{spec.FLAT_WALL_NOTE_NUMBER}. {spec.FLAT_WALL_NOTE}" in spec.DRAWING_NOTES.splitlines()


def test_sheet_text_names_the_right_parts() -> None:
    import pd_transgear_disc_hub_spec as hub

    numbers = {
        "pd-transgear-feed-pinion": spec.SLEEVE_NUMBER,
        "pd-transgear-pin": spec.PIN_NUMBER,
        "pd-transgear-disc-hub": spec.HUB_NUMBER,
        "pd-rack-pinion": spec.DISC_NUMBER,
        "pd-feed-rack": callouts.RACK_NUMBER,
    }
    for stem, number in numbers.items():
        assert _config.parts(stem)["number"] == number, stem
    note = drawing.OIL_HOLE_NOTE
    hole, wall, drill = note.split("\n")
    printed = re.match(r"\u00d8(\d*\.\d+) INTO BORE$", hole)
    assert printed is not None
    assert float(printed.group(1)) * 25.4 == pytest.approx(hub.OIL_HOLE_DIA)
    # Rule 7: size/depth row plus at most two word lines; no prose location.
    assert "FROM GEAR END" not in note and "OPPOSITE FLAT" not in note
    # The leader leaves the last row's end, so that row is the longest.
    assert max(len(hole), len(wall)) < len(drill) <= 70
    # Rule 20: the hole states its least ligament to the nose, the
    # owner-accepted RV-10 (delegated ruling 2026-11-30 (Main), #3902).
    assert wall == "WALL .042 MIN TO NOSE"
    assert hub.OIL_HOLE_TO_NOSE_WORST >= 0.042 * 25.4
    # Rules 4 form 2, 7 & 26: the station prints as a native associative REF
    # dimension on section B-B driven by the model's OilHoleZ global, at the
    # hub's set-screw station precision (no prose location in the callout).
    assert callouts.DRAWING_PRECISION_BY_NAME["OilHoleStation"] == hub.SET_SCREW_STATION_PLACES == 3
    assert _printed_text("OilHoleStation").strip() == "(.814)"
    assert hub.OIL_HOLE_SLEEVE_Z == hub.SET_SCREW_SLEEVE_Z
    assert hub.OIL_HOLE_SLEEVE_Z == pytest.approx(0.814 * 25.4)
    assert (spec.OIL_HOLE_AZIMUTH_DEG - hub.SET_SCREW_AZIMUTH_DEG) % 360.0 == 180.0
    # The match drill names the hub once (2026-11-07 screen: a second
    # mention was narration) and the step that owns the location: the one
    # that drills hub and sleeve together at the station the hub's sheet
    # prints (release v57 review: MATCH-DRILL WITH named no owner).
    assert note.count(spec.HUB_NUMBER) == 1
    assert drill.startswith(f"MATCH-DRILL THRU {spec.HUB_NUMBER},")
    assert drill.endswith(f"LOCATE PER {drawing.assembly_steps.step_ref('oil-hole-drilled')}")
    assert "SetScrewStation" in hub.DRAWING_PRECISION_BY_NAME
    assert f"{spec.PIN_NUMBER} IS TURNED TO THIS BORE" in callouts.BORE_FIT_CALLOUT


def test_the_nose_ligament_is_a_filed_exception_no_station_can_clear() -> None:
    # Machinist review, farm run 20261130T193011330Z (three runs of three):
    # WALL .042 MIN TO NOSE is under rule 17's .060 floor. Moving the
    # match-drilled pair back from the nose moves it toward the hub's flange
    # by as much, so the hub's ligament to its step root and this one keep
    # their sum: no station holds the hub's owner-accepted RV-08 and this
    # sheet's floor together, so the ligament is filed as minor RV-08 here
    # (delegated ruling 2026-11-30 (Main), precedent the hub's RV-10).
    import pd_transgear_disc_hub_spec as hub

    hub_root = hub.OIL_HOLE_TO_STEP_FACES_WORST[1]
    nose = hub.OIL_HOLE_TO_NOSE_WORST
    _rv08_id, _worst, hub_accepted = hub.OWNER_ACCEPTED_SHORTFALLS[
        "#57 oil hole to the base step's faces"
    ]
    assert _rv08_id == "RV-08"
    assert nose < spec.WALL_FLOOR
    assert hub_root + nose < hub_accepted + spec.WALL_FLOOR
    from machinist_exceptions import load_exceptions

    entry = next(
        entry
        for entry in load_exceptions(_config.CONFIG_DIR, "pd-transgear-feed-pinion", "part")
        if entry.id == "RV-08"
    )
    assert entry.kind == "minor"
    assert drawing.OIL_HOLE_NOTE.split("\n")[1] in entry.where
    assert f"{nose / 25.4:.4f}".lstrip("0") in entry.finding
    for cite in ("Delegated ruling 2026-11-30 (Main", "RV-10", "#2144"):
        assert cite in entry.reason
    hub_entry = next(
        entry
        for entry in load_exceptions(_config.CONFIG_DIR, "pd-transgear-disc-hub", "part")
        if entry.id == "RV-10"
    )
    assert hub_entry.kind == "minor"
    assert hub.OWNER_ACCEPTED_SHORTFALLS["#57 oil hole to the MHA-PD-10 nose"][0] == "RV-10"


def test_part_record_and_finish() -> None:
    config = _config.parts("pd-transgear-feed-pinion")
    assert config["material_specification"] == "SAE 1018 CF bar, ASTM A108-24"
    assert int(config["quantity"]) == 1
    (control,) = spec.SURFACE_FINISHES
    assert control.key == "bore"
    assert control.face.diameter_mm == spec.BORE_DIA


# Dimension text as the fleet's sheets print it: 3.5 mm caps, the advance and
# line pitch measured on the arbor-pedestal sheet (test_arbor_pedestal_drawing).
_CAP_M = 0.0035
_ADVANCE = 109.7 / (42 * 3.5)
_LINE_SPACING = 16.8 * 25.4 / 72.0 / 3.5
# The oil hole note's leader: r2 (commit 9c46859a21) measured the 56-char last
# row 143.0 mm wide with leader from (267.04, 251.12) to OIL_HOLE_EDGE; nudged
# 2.0 mm left here, it drops from (265.04, 251.12) down the corridor between
# OilHoleStation's extension line (258.0 mm) and VIEW E's outline (270.5 mm).
_OIL_HOLE_LEADER = (
    (drawing.OIL_HOLE_EDGE[0] + 0.00536, 0.2511),
    drawing.OIL_HOLE_EDGE,
)
# Section B-B's native view outline as r10's overlap audit (head ea0ca5ab77)
# measured it.
_SECTION_OUTLINE = Box(0.1832, 0.1365, 0.2768, 0.1835)
_NOMINAL = {
    "OutsideDia": spec.OUTSIDE_DIA,
    "RootDia": spec.ROOT_DIA_MIN,
    "BoreDia": spec.BORE_DIA,
    "BossDia": spec.BOSS_DIA,
    "BossRootRadius": spec.BOSS_ROOT_RADIUS_MAX,
    "OilHoleStation": _hub.OIL_HOLE_SLEEVE_Z,
    "FlatToAxis": spec.FLAT_TO_AXIS,
    "FaceWidth": spec.FACE_WIDTH,
    "FlatEnd": spec.FLAT_END_STATION,
    "OverallLength": spec.OVERALL_LENGTH,
    "FullDepth": spec.FULL_DEPTH,
    "CutterRunout": spec.CUTTER_RUNOUT_MAX,
}
_DEVIATIONS = {
    "OutsideDia": spec.OUTSIDE_DIA_DEVIATIONS,
}
# The places SolidWorks printed each stacked band's deviations in (run
# 20261001T110844152Z): the upper above the lower, the lower beside the value.
_DEVIATION_PLACES = {
    "OutsideDia": spec.OUTSIDE_DIA_PLACES,
}
# The symmetric bands and the places their ± prints in: the disc-cluster
# stack terms at four; the other lengths and the flat print bare under the
# title block's rows.
_STATIONS = {
    "OverallLength": (spec.OVERALL_LENGTH_BAND, 4),
    "FaceWidth": (spec.FACE_WIDTH_BAND, 4),
}


def _inch(value_mm: float, places: int, *, sign: bool = False) -> str:
    """``value_mm`` as the inch sheet prints it (no leading zero)."""
    text = f"{value_mm / 25.4:{'+' if sign else ''}.{places}f}"
    return text.replace("0.", ".", 1) if abs(value_mm) < 25.4 else text


def _printed_text(name: str) -> str:
    """A kept dimension's whole text as the sheet prints it, padded with the
    space SolidWorks prints either side: its part-authored prefix and value,
    then the root's MIN, a station's band, or a stacked band, then the
    part-authored callout below."""
    value = _inch(_NOMINAL[name], callouts.DRAWING_PRECISION_BY_NAME[name])
    lanes = callouts.authored_by_name().get(name, {})
    if callouts.TEXT_PREFIX in lanes:
        # An authored prefix replaces SolidWorks' own diameter symbol.
        value = lanes[callouts.TEXT_PREFIX].replace("<MOD-DIAM>", "\u00d8") + value
    elif name.endswith("Dia"):
        value = f"\u00d8{value}"
    if name in ("RootDia", "FullDepth"):
        rows = [f"{value} min."]
    elif name == "FlatEnd":
        rows = [value, _inch(spec.FLAT_END_MIN, spec.FLAT_END_PLACES)]
    elif name == "CutterRunout":
        rows = [f"{value} max."]
    elif name == "BossRootRadius":
        rows = [f"R{value} max."]
    elif name in _DEVIATIONS:
        lower, upper = _DEVIATIONS[name]
        places = _DEVIATION_PLACES[name]
        rows = [
            _inch(upper, places, sign=True),
            f"{value} {_inch(lower, places, sign=True)}",
        ]
    elif name in _STATIONS:
        band, places = _STATIONS[name]
        rows = [f"{value} \u00b1{_inch(band, places)}"]
    else:
        rows = [value + lanes.get(callouts.TEXT_SUFFIX, "")]
    if callouts.CALLOUT_BELOW in lanes:
        rows += lanes[callouts.CALLOUT_BELOW].split("\n")
    return "\n".join(f" {row} " for row in rows)


def _inline(anchor: tuple[float, float]) -> bool:
    return anchor[1] == drawing.RIGHT_CENTER[1]


def _printed_box(name: str, anchor: tuple[float, float]) -> Box:
    """The estimated box of a kept dimension's whole text.

    Text placed on the axis prints centred on its point, the dimension line
    breaking round it (the crank hub's sheet).  A section shelf diameter's
    text hangs off one side of its dimension line, and SolidWorks picks the
    side (the 20261001T110844152Z shelf printed both), so its box covers
    both."""
    box = estimate_text_box(
        _printed_text(name),
        anchor=anchor,
        height=_CAP_M,
        reference=2,
        advance_ratio=_ADVANCE,
        line_spacing=_LINE_SPACING,
    )
    assert box is not None
    if name == "FlatToAxis":
        # A vertical distance's text prints on the far side of its dimension
        # line from the measured points: right of B-B's line (run
        # 20261027T032128736Z), left of r9's VIEW E line, which stood left
        # of the view.  VIEW E's line stands right of its points.
        width = box.xmax - box.xmin
        return Box(anchor[0], box.ymin, anchor[0] + width, box.ymax)
    if name.endswith("Dia") and name in drawing.RIGHT_KEEP and not _inline(anchor):
        width = box.xmax - box.xmin
        return Box(anchor[0] - width, box.ymin, anchor[0] + width, box.ymax)
    return box


def _note_box(text: str, anchor: tuple[float, float], *, height: float = _CAP_M) -> Box:
    """A note's estimated box: SolidWorks places a note by its upper left."""
    box = estimate_text_box(
        text,
        anchor=anchor,
        height=height,
        advance_ratio=_ADVANCE,
        line_spacing=_LINE_SPACING,
    )
    assert box is not None
    return box


def _view_box(centre: tuple[float, float], length_mm: float | None = None) -> Box:
    """A view's tip-circle box; ``length_mm`` gives a side view's length."""
    half_x = drawing.HALF_OD if length_mm is None else length_mm * drawing.VIEW_SCALE[0] / 2000.0
    return Box(
        centre[0] - half_x,
        centre[1] - drawing.HALF_OD,
        centre[0] + half_x,
        centre[1] + drawing.HALF_OD,
    )


def test_section_values_and_bands_print_clear_of_each_other() -> None:
    """Machinist review of run 20261001T110844152Z: the tip, spigot and shank
    stood on one shelf above the section and their stacked bands printed over
    each other.  Every value with its band and callout keeps the layout
    audit's text air from every other text, clears every view, and stays
    inside the border; the inline diameters print between their own
    extension lines and off the part, and the flat's value and its set screw
    hang under VIEW E, the nose view, over its caption, right of the oil
    hole note's leader."""
    s = drawing.VIEW_SCALE[0] / 1000.0
    axis_y = drawing.RIGHT_CENTER[1]
    rear_x = drawing._side_x(0.0)
    nose_x = drawing._side_x(spec.OVERALL_LENGTH)
    section = Box(rear_x, axis_y - drawing.HALF_OD, nose_x, axis_y + drawing.HALF_OD)
    views = {
        "end": _view_box(drawing.FRONT_CENTER),
        "nose": _view_box(drawing.NOSE_CENTER),
        "rear": _view_box(drawing.REAR_CENTER),
        "section": section,
        # Cropped, without an outline: its geometry ends at the fence.
        "outside": Box(
            drawing._LEFT_REAR_X,
            drawing.LEFT_CENTER[1] - drawing.HALF_OD,
            drawing.OUTSIDE_CROP_FENCE[2],
            drawing.LEFT_CENTER[1] + drawing.HALF_OD,
        ),
        # codjiflo P3 on 65a022125: the isometric's ink as run
        # 20261027T032128736Z's sheet measured it, the BossDia's extension
        # line excluded: (0.326, 0.185)-(0.409, 0.247) about ISO_CENTER
        # (0.367, 0.214) at 3:1, so in model mm from its centre (codjiflo P3
        # on 0772285: it follows the view's placement and scale).
        "isometric": Box(
            drawing.ISO_CENTER[0] - 41.0 / 3.0 * s,
            drawing.ISO_CENTER[1] - 29.0 / 3.0 * s,
            drawing.ISO_CENTER[0] + 42.0 / 3.0 * s,
            drawing.ISO_CENTER[1] + 33.0 / 3.0 * s,
        ),
    }
    keeps = {
        **drawing.FRONT_KEEP,
        **drawing.RIGHT_KEEP,
        **drawing.LEFT_KEEP,
        **drawing.REAR_KEEP,
        **drawing.NOSE_KEEP,
    }
    boxes = {name: _printed_box(name, xy) for name, xy in keeps.items()}
    # add_leader_note renders at the 3.5 mm document default (_CAP_M).
    boxes["oil hole note"] = _note_box(
        drawing.OIL_HOLE_NOTE, drawing.OIL_HOLE_CALLOUT, height=_CAP_M
    )
    boxes["toothspace callout"] = _note_box(
        callouts.TOOTH_SPACE_CALLOUT, drawing.TOOTH_SPACE_CALLOUT_XY,
        height=drawing.TOOTH_SPACE_CALLOUT_CHAR_HEIGHT,
    )
    boxes["outside caption"] = _note_box(drawing.LEFT_CAPTION, drawing.LEFT_CAPTION_XY)
    boxes["nose caption"] = _note_box(drawing.NOSE_CAPTION, drawing.NOSE_CAPTION_XY)
    for letter, (text_xy, _tip) in (
        (drawing.OUTSIDE_VIEW_LETTER, drawing.VIEW_C_ARROW),
        (drawing.REAR_VIEW_LETTER, drawing.VIEW_D_ARROW),
        (drawing.NOSE_VIEW_LETTER, drawing.VIEW_E_ARROW),
    ):
        boxes[f"view {letter} letter"] = _note_box(
            letter, text_xy, height=drawing.VIEW_LETTER_HEIGHT
        )
    boxes["tooth edge note"] = _note_box(
        drawing.TOOTH_EDGE_LEADER_NOTE, drawing.TOOTH_EDGE_NOTE_XY, height=0.0025
    )
    boxes["manufacturing notes"] = _note_box(
        spec.DRAWING_NOTES, drawing.NOTES_XY, height=0.0025
    )
    data_box = estimate_text_box(
        drawing.GEAR_DATA_NOTE,
        anchor=drawing.GEAR_DATA_XY,
        height=drawing.GEAR_DATA_CHAR_HEIGHT,
        advance_ratio=_ADVANCE,
        line_spacing=_LINE_SPACING,
    )
    assert data_box is not None
    boxes["gear data"] = data_box
    air = TEXT_CLEARANCE_HEIGHTS * _CAP_M
    clashes = [
        (a, b, round(boxes[a].gap(boxes[b]) * 1000.0, 2))
        for a, b in itertools.combinations(sorted(boxes), 2)
        if boxes[a].gap(boxes[b]) < air
    ]
    assert clashes == []
    x0, y0, x1, y1 = drawing.SHEET_INNER_BORDER
    for name, box in boxes.items():
        assert x0 <= box.xmin and box.xmax <= x1, name
        assert y0 <= box.ymin and box.ymax <= y1, name
        for view, outline in views.items():
            assert box.gap(outline) >= ARROW_TEXT_CLEARANCE_M, (name, view)
    for (a, box_a), (b, box_b) in itertools.combinations(views.items(), 2):
        assert box_a.gap(box_b) >= 0.010, (a, b)
    inline = {
        name: anchor for name, anchor in drawing.RIGHT_KEEP.items() if _inline(anchor)
    }
    assert set(inline) == {"OutsideDia", "BossDia"}
    for name in inline:
        half = _NOMINAL[name] / 2.0 * s
        assert axis_y - half < boxes[name].ymin, name
        assert boxes[name].ymax < axis_y + half, name
    assert inline["OutsideDia"][0] < rear_x
    assert inline["BossDia"][0] > nose_x
    # The flat's value and two-row callout hang right of the nose view, its
    # dimension line pulled 8 mm outside the tooth tips so both extension lines
    # and arrowheads sit cleanly off the gear silhouette, under the isometric
    # and well above the boss's upper extension line and upper arrow tail; the
    # caption centred under the view.
    nose = views["nose"]
    flat = boxes["FlatToAxis"]
    flat_x = drawing.NOSE_KEEP["FlatToAxis"][0]
    assert flat_x == flat.xmin
    assert nose.xmax + 0.008 - 1e-9 <= flat_x
    assert len(callouts.FLAT_CALLOUT.split("\n")) == 2
    assert part.FLAT_WITNESS_STATION > 0.0
    boss_line_y = axis_y + spec.BOSS_DIA / 2.0 * s
    # BossDia's upper arrow tail rises 6.35 mm above its upper extension line
    # (measured 178.28 mm on r2); FlatToAxis's shelf stays cleanly above it.
    assert boss_line_y + 0.010 <= flat.ymin
    assert flat.ymax + ARROW_TEXT_CLEARANCE_M <= views["isometric"].ymin
    caption = boxes["nose caption"]
    assert caption.ymax + ARROW_TEXT_CLEARANCE_M <= nose.ymin
    assert (caption.xmin + caption.xmax) / 2.0 == pytest.approx(
        drawing.NOSE_CENTER[0], abs=0.001
    )
    # OilHoleStation sits centred between the rear face and the oil hole's
    # axis, above BoreDia and below OIL_HOLE_NOTE; the note's leader stays
    # wholly right of OilHoleStation's extension line and wholly left of VIEW E.
    oil_station_x = drawing._side_x(_hub.OIL_HOLE_SLEEVE_Z)
    oil_box = boxes["OilHoleStation"]
    assert rear_x + ARROW_TEXT_CLEARANCE_M < oil_box.xmin
    assert oil_box.xmax + ARROW_TEXT_CLEARANCE_M < oil_station_x
    assert boxes["BoreDia"].ymax + air <= oil_box.ymin
    assert oil_box.ymax + air <= boxes["oil hole note"].ymin
    (lx0, ly0), (lx1, ly1) = _OIL_HOLE_LEADER
    assert (lx1, ly1) == pytest.approx(drawing.OIL_HOLE_EDGE, abs=0.0002)
    assert lx0 > oil_station_x + ARROW_TEXT_CLEARANCE_M
    assert lx1 > oil_station_x
    for box in (nose, flat, caption, boxes[f"view {drawing.NOSE_VIEW_LETTER} letter"]):
        lo, hi = max(box.ymin, ly1), min(box.ymax, ly0)
        if lo > hi:
            continue
        leader_x = max(lx0 + (lx1 - lx0) * (y - ly0) / (ly1 - ly0) for y in (lo, hi))
        assert box.xmin - leader_x >= 0.004, box
    # r10 overlap audit: SolidWorks' native view outlines pad the tips by
    # 6.25 mm (View6, VIEW E, measured 47 mm square), and B-B's outline,
    # measured, topped at 183.5 mm; VIEW E's then dipped 2.5 mm into it.
    pad = 0.00625
    nose_outline = Box(nose.xmin - pad, nose.ymin - pad, nose.xmax + pad, nose.ymax + pad)
    assert nose_outline.xmax - nose_outline.xmin == pytest.approx(0.047, abs=0.0002)
    assert nose_outline.gap(_SECTION_OUTLINE) >= 0.003
    assert _SECTION_OUTLINE.ymax == pytest.approx(drawing._SIDE_TOP + pad, abs=0.0002)


# The native section caption, placed by its top centre, stood 16.5 mm tall
# with its scale row; without it (rule 9) the bound stays conservative.  The
# B sheet's title block stands up to 64.9 mm (test_crank_drive_gear_drawing,
# test_rocker_arm_support_drawing).
_CAPTION_HEIGHT = 0.0165
_TITLE_BLOCK_TOP = 0.0649


def _assert_rows_stack(
    rows: dict[str, tuple[float, float]], station_x, rear_x: float, left_of_rear: set[str]
) -> list[str]:
    """Each row stands farther out than every shorter one, its text crosses
    no outer row's extension line and stands clear under the row above, and
    the named texts stand left of the rear face."""
    by_row = sorted(rows, key=lambda n: -rows[n][1])
    assert [_NOMINAL[n] for n in by_row] == sorted(_NOMINAL[n] for n in by_row)
    boxes = [_printed_box(name, rows[name]) for name in by_row]
    for i, name in enumerate(by_row):
        for outer in by_row[i + 1 :]:
            for x in (rear_x, station_x(_NOMINAL[outer])):
                clear = (
                    x <= boxes[i].xmin - ARROW_TEXT_CLEARANCE_M
                    or x >= boxes[i].xmax + ARROW_TEXT_CLEARANCE_M
                )
                assert clear, (name, outer)
        if name not in left_of_rear:
            own = (rear_x, station_x(_NOMINAL[name]))
            assert own[0] + ARROW_TEXT_CLEARANCE_M < boxes[i].xmin, name
            assert boxes[i].xmax + ARROW_TEXT_CLEARANCE_M < own[1], name
    for upper, lower in zip(boxes, boxes[1:]):
        assert lower.ymax + TEXT_CLEARANCE_HEIGHTS * _CAP_M < upper.ymin
    for name in left_of_rear:
        assert _printed_box(name, rows[name]).xmax + ARROW_TEXT_CLEARANCE_M < rear_x
    return by_row


def test_baseline_lengths_stack_without_crossing_extension_lines() -> None:
    """The section's lengths stack below it (the tooth length's and the flat
    end's texts, with their mates, left of the rear face); the caption hangs
    below them, clear of the title block."""
    rear_x = drawing._side_x(0.0)
    bottom = drawing.RIGHT_CENTER[1] - drawing.HALF_OD
    rows = {
        name: xy
        for name, xy in drawing.RIGHT_KEEP.items()
        if xy[1] < bottom and not name.endswith("Dia")
    }
    assert set(rows) == {"FaceWidth", "FlatEnd", "OverallLength"}
    by_row = _assert_rows_stack(rows, drawing._side_x, rear_x, {"FaceWidth", "FlatEnd"})
    assert _printed_box(by_row[0], rows[by_row[0]]).ymax < bottom - 0.002
    _, cap_top = drawing.SECTION_CAPTION
    lowest = _printed_box(by_row[-1], rows[by_row[-1]])
    assert cap_top < lowest.ymin - TEXT_CLEARANCE_HEIGHTS * _CAP_M
    assert cap_top - _CAPTION_HEIGHT > _TITLE_BLOCK_TOP + 0.002


def test_cutter_rows_stack_below_the_outside_view() -> None:
    """2026-10-24 ENFORCE review: the section plane passes through teeth, so
    the full-depth station and the run-out limit had no edge there.  They
    print on the outside view, which looks along the section's direction
    (*Left: rear face left), their texts left of its rear face, the lower row
    clear of the title block."""
    scale = drawing.VIEW_SCALE[0] / 1000.0
    rear_x = drawing.LEFT_CENTER[0] - spec.OVERALL_LENGTH / 2.0 * scale
    rows = dict(drawing.LEFT_KEEP)
    assert set(rows) == {"FullDepth", "CutterRunout"}
    by_row = _assert_rows_stack(
        rows, lambda z: rear_x + z * scale, rear_x, {"FullDepth", "CutterRunout"}
    )
    bottom = drawing.LEFT_CENTER[1] - drawing.HALF_OD
    assert _printed_box(by_row[0], rows[by_row[0]]).ymax < bottom - 0.002
    # The lowest row's dimension line runs 8.34 mm below its anchor (measured
    # on r2: 66.91 mm for anchor 75.25 mm) and extension overrun 1.0 mm below
    # that; both stay clear of the 66.0 mm title-block top border with >= 4 mm
    # visible air.
    lowest = _printed_box(by_row[-1], rows[by_row[-1]])
    assert lowest.ymin - 0.002 > _TITLE_BLOCK_TOP
    runout_dim_line_y = rows["CutterRunout"][1] - 0.00834
    assert runout_dim_line_y - 0.001 >= 0.066 + 0.004
    title_left = DRAWING_TEMPLATES[DRAWINGS_BY_NAME["pd_transgear_feed_pinion"].layout].title_block_left_m
    assert rear_x > title_left
    assert drawing.TANGENT_EDGES_HIDDEN == 0  # swTangentEdgesHidden


def test_root_reads_across_two_gap_floors_on_the_rear_view() -> None:
    """The rear-face view shows the full-depth gaps; the root's text stands
    on a gap bisector, so its diameter's arrows land on two gap floors."""
    cx, cy = drawing.REAR_CENTER
    x, y = drawing.REAR_KEEP["RootDia"]
    angle = math.degrees(math.atan2(y - cy, x - cx)) % 360.0
    # *Back mirrors model x: model gaps at 15° + k·30° print at 165° - k·30°.
    pitch = 360.0 / spec.TEETH
    offset = (angle - pitch / 2.0) % pitch
    assert min(offset, pitch - offset) < 1e-9
    assert math.hypot(x - cx, y - cy) > drawing.HALF_OD + 0.015
    assert _printed_text("RootDia").strip() == (
        f"ROOT DIAMETER \u00d8{_inch(spec.ROOT_DIA_MIN, spec.ROOT_DIA_PLACES)} min."
    )


# The finish symbol's ink from its insertion point, measured with 2.5 mm text
# on run 20261001T110844152Z: the leader leaves the shoulder's right end (the
# bent leader's fixed 6.35 mm shelf), the "Ra" text's lower right corner
# stands up and right of the root, the V's left arm reaches left of it and
# the bar over the text tops the ink.  All but the shelf scale with the text:
# run 20261002T153039266Z's 6.35 mm text printed 2.54 times as far out.
_FINISH_MEASURED_HEIGHT = 0.0025
_FINISH_SHOULDER_DX = 0.0064
_FINISH_TEXT_CORNER = (0.0147, 0.0042)
_FINISH_LEFT_DX = -0.0021
_FINISH_TOP_DY = 0.0072


def _finish_ink() -> tuple[float, float, float, float]:
    """The finish's text right, text bottom, ink left and ink top."""
    sx, sy = drawing.FINISH_SYMBOL
    k = drawing.FINISH_CHAR_HEIGHT / _FINISH_MEASURED_HEIGHT
    return (
        sx + _FINISH_TEXT_CORNER[0] * k,
        sy + _FINISH_TEXT_CORNER[1] * k,
        sx + _FINISH_LEFT_DX * k,
        sy + _FINISH_TOP_DY * k,
    )


def test_finish_leader_climbs_clear_of_its_own_text() -> None:
    """Run 20261001T110844152Z's finish leader climbed through its own "Ra
    1.6" (leader-through-own-text); it now passes right of the text, and the
    symbol stands clear of the end view and inside the border."""
    sx, sy = drawing.FINISH_SYMBOL
    text_right, text_bottom, ink_left, _ = _finish_ink()
    start = (sx + _FINISH_SHOULDER_DX, sy)
    end = drawing.FINISH_ATTACH
    assert end[0] > start[0] and end[1] > text_bottom
    rise = (text_bottom - start[1]) / (end[1] - start[1])
    leader_x = start[0] + (end[0] - start[0]) * rise
    assert leader_x - text_right >= ARROW_TEXT_CLEARANCE_M
    end_view_left = drawing.FRONT_CENTER[0] - drawing.HALF_OD
    assert end_view_left - text_right >= ARROW_TEXT_CLEARANCE_M
    assert ink_left > drawing.SHEET_INNER_BORDER[0]


def test_finite_gear_data_and_model_consume_one_tooth_system() -> None:
    from _gear_fit_limits import gear_tip_band_mm

    assert spec.TEETH == spec.CUTTER_TEMPLATE.reference_teeth == 12
    assert spec.OUTSIDE_DIA_BAND == gear_tip_band_mm("standard")
    assert part.STOCK_PROFILE is spec.STOCK_PROFILE
    assert (part.TEETH, part.DP, part.PRESSURE_ANGLE_DEG) == (
        spec.TEETH, spec.DIAMETRAL_PITCH, spec.PRESSURE_ANGLE_DEG
    )
    assert spec.PITCH_DIA == pytest.approx(spec.TEETH * spec.MODULE_MM)
    assert spec.WHOLE_DEPTH == pytest.approx(
        spec.OUTSIDE_DIA / 2.0 - spec.STOCK_PROFILE.root_radius_min_mm
    )
    for profile in spec.manufactured_profiles():
        assert profile.blank_radius_mm <= profile.support_radius_max_mm
        assert profile.tip_land_mm >= 0.25 * spec.MODULE_MM
        assert 2.0 * profile.root_radius_min_mm >= spec.ROOT_DIA_MIN
    for label, value in (
        ("NUMBER OF TEETH", f"{spec.TEETH}"),
        ("DIAMETRAL PITCH", f"{spec.DIAMETRAL_PITCH:.2f}"),
        ("PRESSURE ANGLE", f"{spec.PRESSURE_ANGLE_DEG:.1f} DEG"),
        ("PITCH DIAMETER (REF)", _inch(spec.PITCH_DIA, 4)),
        ("WHOLE DEPTH (REF)", _inch(spec.WHOLE_DEPTH, 4)),
        (
            "CUTTER",
            f"#{spec.CUTTER_NUMBER}, "
            f"{spec.CUTTER_TOOTH_RANGE[0]}-{spec.CUTTER_TOOTH_RANGE[1]}T",
        ),
        ("MATES WITH", f"FEED RACK {callouts.RACK_NUMBER}"),
    ):
        assert f"{label}:  {value}" in drawing.GEAR_DATA_NOTE
    # The depth of cut is the controlled tooth size (owner ruling 2026-12-02,
    # Q51 B: .0680-.0700 below the nominal tip, the table's milled row); the
    # span prints as a reference in parentheses (Q45 c).
    assert spec.DEPTH_LIMITS == pytest.approx((0.0680 * 25.4, 0.0700 * 25.4))
    assert spec.DEPTH_LIMITS[1] - spec.DEPTH_LIMITS[0] == pytest.approx(0.002 * 25.4)
    rows = drawing.GEAR_DATA_NOTE.splitlines()
    assert "DEPTH OF CUT:  .0680 TO .0700" in rows
    assert "   BELOW THE \u00d8.4528 TIP" in rows
    assert "SPAN OVER 2 TEETH:  " in rows
    assert (
        f"   ({_inch(spec.SPAN_LIMITS[0], spec.SPAN_PLACES)} TO "
        f"{_inch(spec.SPAN_LIMITS[1], spec.SPAN_PLACES)})" in rows
    )
    assert "LIMITS SHOWN" not in drawing.GEAR_DATA_NOTE
    assert "MATCHED" not in drawing.GEAR_DATA_NOTE
    # The mesh's acceptance (rule 4): MHA-PD-00 sets the mesh depth to the
    # actual teeth at the step the row cites and accepts it on function, so
    # neither sheet prints a backlash window for it (#2416, owner direction
    # 2026-11-11); the mesh check's band stays the builder's design proof.
    import pd_paper_drive_assembly_steps as steps

    label, value = drawing.GEAR_DATA_ROWS[-1]
    assert label == "MESH"
    assert "SET AT ASSY" in value
    assert drawing.MESH_SET_STEP == steps.step_ref("hanger-meshed")
    assert value.endswith(drawing.MESH_SET_STEP)
    assert "DIAL" not in value
    assert not re.search(r"\.\d{4}", value)
    assert "PROFILE SHIFT" not in drawing.GEAR_DATA_NOTE
    # A form-cut tooth is a translated involute: its pitch thickness does
    # not follow the generated-involute span relation, so only the span
    # (the inspected quantity) is printed.
    assert "CIRCULAR THICKNESS" not in drawing.GEAR_DATA_NOTE


def test_tangent_span_is_real_supported_flank_inspection() -> None:
    lower, upper = spec.SPAN_LIMITS
    for profile in spec.manufactured_profiles():
        a, b = span_contact_points_mm(profile, spec.SPAN_TEETH)
        measured = math.dist(a, b)
        actual = profile.tangent_span_mm(spec.SPAN_TEETH)
        assert measured == pytest.approx(actual)
        allowance = 4.0 * profile.geometry_error_bound_mm
        assert lower - allowance <= actual <= upper + allowance
        assert max(math.hypot(*a), math.hypot(*b)) <= profile.blank_radius_mm
    assert spec.SPAN_NOMINAL == spec.STOCK_PROFILE.tangent_span_mm(spec.SPAN_TEETH)
    assert spec.SPAN_NOMINAL + spec.SPAN_BAND[1] == pytest.approx(lower)
    assert spec.SPAN_NOMINAL + spec.SPAN_BAND[0] == pytest.approx(upper)
    # The model keeps the reference window as the native span's limits; the
    # sheet does not import it (owner ruling Q45 c).
    assert spec.SPAN_TOL_TYPE == 3
    assert "SpanProfile" not in spec.DRAWING_DIMENSIONS
    assert "BISECTOR" not in spec.DRAWING_NOTES  # method, not requirement
    assert part.author_span is stock_native.author_span
    assert part.apply_span_limits is stock_native.apply_span_limits


def test_rack_datum_setup_uses_actual_translated_stock_form() -> None:
    alpha = math.radians(spec.PRESSURE_ANGLE_DEG)
    datum = (
        2.0 * (spec.RACK_AXIS_DISTANCE - spec.PITCH_DIA / 2.0) * math.tan(alpha)
        - 2.0 * spec.RADIAL_SETTING * math.sin(alpha + math.pi / spec.TEETH)
        / math.cos(alpha)
    )
    assert datum == pytest.approx(spec.RACK_BACKLASH)
    assert spec.RACK_BACKLASH_RANGE[0] <= datum <= spec.RACK_BACKLASH_RANGE[1]


def test_actual_partial_endcut_has_resolved_volume_and_step_material() -> None:
    import pd_transgear_feed_pinion_stock_checks as stock_checks

    lower, upper = stock_checks.endcut_volume_bounds_mm3()
    assert 0.0 < lower <= upper
    assert upper - lower <= stock_checks.ENDCUT_VOLUME_ERROR_MM3 + 8 * math.ulp(upper)
    assert upper < spec.STOCK_PROFILE.gap_area_mm2 * (spec.FACE_WIDTH - spec.FULL_DEPTH)
    inner = spec.BOSS_DIA / 2.0
    outer = spec.OUTSIDE_DIA / 2.0
    annulus = math.pi * (outer * outer - inner * inner)
    area_lo, area_hi = stock_checks.step_seat_area_bounds_mm2(inner, outer)
    assert 0.0 < area_lo <= area_hi < annulus
    assert area_hi - area_lo <= stock_checks.STEP_SEAT_AREA_ERROR_MM2 + 8 * math.ulp(area_hi)
    with pytest.raises(ValueError, match="station"):
        stock_checks.step_seat_area_bounds_mm2(inner, outer, station_mm=spec.FULL_DEPTH - 1.0)


def test_certified_single_pin_contacts_real_finite_flanks() -> None:
    for profile in spec.manufactured_profiles():
        contact = toothspace_gauge_contact_mm(profile, spec.TOOTHSPACE_GAUGE_DIA_MM)
        assert profile.flank_parameter_min < contact.parameter < profile.flank_parameter_max
        assert contact.root_air_mm > 0.0
        assert contact.tip_air_mm > 0.0
        assert contact.center_radius_error_bound_mm >= profile.geometry_error_bound_mm
        x, y = contact.flank_point_mm
        radius = spec.TOOTHSPACE_GAUGE_DIA_MM / 2.0
        assert math.hypot(contact.center_radius_mm - x, y) == pytest.approx(radius)
        assert contact.center_radius_mm - radius > profile.root_radius_max_mm
    for invalid_diameter in (0.0, -spec.TOOTHSPACE_GAUGE_DIA_MM, math.inf, math.nan):
        with pytest.raises(ValueError):
            toothspace_gauge_contact_mm(spec.STOCK_PROFILE, invalid_diameter)
    assert "CERTIFIED" not in drawing.GEAR_DATA_NOTE
    assert "STATION" not in drawing.GEAR_DATA_NOTE


def test_toothspace_control_is_source_owned_and_feature_local() -> None:
    grade = toothspace_runout_tir_mm()
    assert spec.TOOTH_SPACE_RUNOUT_TIR_MM == grade
    assert math.isfinite(grade) and grade > 0.0
    assert part.TOOTH_SPACE_CALLOUT_PROPERTY == spec.TOOTH_SPACE_CALLOUT_PROPERTY
    assert drawing.TOOTH_SPACE_CALLOUT_PROPERTY == spec.TOOTH_SPACE_CALLOUT_PROPERTY
    assert callouts.TOOTH_SPACE_CALLOUT.splitlines() == [
        f"TOOTH SPACE RUNOUT {callouts.TOOTH_SPACE_RUNOUT_TIR_TEXT} TIR TO {spec.BORE_DATUM}",
        f"\u00d8{_inch(spec.TOOTHSPACE_GAUGE_DIA_MM, 4)} PIN, ALL {spec.TEETH} SPACES",
    ]
    # The printed TIR is the shared grade at three places, floored: never
    # over the booked grade, and not a converted millimetre value.
    printed = float(callouts.TOOTH_SPACE_RUNOUT_TIR_TEXT)
    assert printed == pytest.approx(round(printed, 3))
    assert -1e-9 <= grade - printed * 25.4 < 0.001 * 25.4
    # Indexing is held by the dividing head; no index inspection is printed.
    assert max(map(len, callouts.TOOTH_SPACE_CALLOUT.splitlines())) <= 70
    assert "CANDIDATE" not in callouts.TOOTH_SPACE_CALLOUT
    assert "TIR" not in spec.DRAWING_NOTES
    assert len(spec.DRAWING_NOTES.splitlines()) <= 4
    assert drawing.add_toothspace_callout is stock_drawing.add_toothspace_callout
    assert drawing.STOCK_PROFILE is spec.STOCK_PROFILE
    assert drawing.TOOTHSPACE_GAUGE_DIA_MM == spec.TOOTHSPACE_GAUGE_DIA_MM
    assert drawing.TOOTH_SPACE_INSPECTION_PHASE_RAD == spec.TOOTH_SPACE_INSPECTION_PHASE_RAD
    assert part.TOOTH_SPACE_INSPECTION_PHASE_RAD == spec.TOOTH_SPACE_INSPECTION_PHASE_RAD
    assert drawing.TOOTH_SPACE_INSPECTION_END_MM == spec.TOOTH_SPACE_INSPECTION_END_MM


def test_toothspace_callout_lands_on_the_rear_face_full_depth_flank() -> None:
    """Run 11: the end view looks at the step face, whose run-out gaps are
    partial depth, and the pick found a flank 0.23 mm off the contact. The
    straight pass is full depth at the rear face, so the callout lands on a
    *Back view of it, in free sheet below the section."""
    assert spec.TOOTH_SPACE_INSPECTION_END_MM == 0.0
    assert spec.FULL_DEPTH > spec.TOOTH_SPACE_INSPECTION_END_MM
    s = drawing.VIEW_SCALE[0] / 1000.0
    cx, cy = drawing.REAR_CENTER
    rear = Box(cx - drawing.HALF_OD, cy - drawing.HALF_OD, cx + drawing.HALF_OD, cy + drawing.HALF_OD)
    left, bottom, right, top = drawing.SHEET_INNER_BORDER
    assert rear.xmin > left and rear.ymin > bottom
    title_left = DRAWING_TEMPLATES[DRAWINGS_BY_NAME["pd_transgear_feed_pinion"].layout].title_block_left_m
    assert rear.xmax + 0.010 < title_left
    caption_bottom = drawing.SECTION_CAPTION[1] - _CAPTION_HEIGHT
    assert rear.ymax + 0.010 < caption_bottom
    # The rear-face extension lines stand right of the view and its leader.
    assert rear.xmax < drawing._side_x(0.0)
    # Run 12: the outline runs ~6 mm past the tip circle, so the caption is
    # hung below the measured outline, not at a fixed point.
    assert drawing.CAPTION_SETTLE_M >= 0.0006
    outline_bottom = cy - drawing.HALF_OD - 0.0065  # run 12's measured margin
    caption_height = 0.0047
    assert outline_bottom - drawing.REAR_CAPTION_GAP_M - caption_height - drawing.CAPTION_SETTLE_M > bottom
    # *Back mirrors model x. The chosen gap's contact sits on the view's upper
    # side, its flank facing up-left into its own gap, toward the callout.
    assert 0 <= drawing.TOOTH_SPACE_GAP_INDEX < spec.TEETH
    angle = spec.TOOTH_SPACE_INSPECTION_PHASE_RAD + drawing.TOOTH_SPACE_GAP_INDEX * 2.0 * math.pi / spec.TEETH
    contact = toothspace_gauge_contact_mm(spec.STOCK_PROFILE, spec.TOOTHSPACE_GAUGE_DIA_MM)
    x, y = stock_drawing._rotate(contact.flank_point_mm, angle)
    landing = (cx - x * s, cy + y * s)
    gap_centre = math.pi - angle
    contact_angle = math.atan2(landing[1] - cy, landing[0] - cx)
    assert contact_angle < gap_centre  # the gap opens counter-clockwise of the contact
    note = _note_box(callouts.TOOTH_SPACE_CALLOUT, drawing.TOOTH_SPACE_CALLOUT_XY,
                     height=drawing.TOOTH_SPACE_CALLOUT_CHAR_HEIGHT)
    toward_note = math.atan2(note.ymin - landing[1], note.xmax - landing[0])
    assert contact_angle < toward_note < contact_angle + math.pi / 2.0


def test_nose_caption_hangs_below_its_views_outline() -> None:
    """#2708, leaf 20261113T084309Z on a 1010x678 px window: hung 2.5 mm
    under the tips, VIEW E's caption stood inside its view's outline (the
    tips plus 6.25 mm) and passed the layout gate only as a tag under 15 mm
    wide, 14.8 mm read on a 598 px window, 15.5 mm on 678 px.  Hung under the
    outline it needs no exemption: the settle and the gate read the same box,
    so it clears by the gap less the settle slack on any window."""
    assert drawing.REAR_CAPTION_GAP_M > drawing.CAPTION_SETTLE_M
    outline_bottom = (
        drawing.NOSE_CENTER[1] - drawing.HALF_OD - drawing.NOSE_OUTLINE_MARGIN
    )
    caption = _note_box(drawing.NOSE_CAPTION, drawing.NOSE_CAPTION_XY)
    assert caption.ymax < outline_bottom
    # Beside section B-B, whose outline ends the same margin past its nose.
    assert drawing._NOSE_X + drawing.NOSE_OUTLINE_MARGIN + ARROW_TEXT_CLEARANCE_M < caption.xmin


def test_viewing_arrows_point_along_their_views_sight() -> None:
    """Rule 9: VIEW C (*Left, looking along model +X) is named by an arrow on
    the end view pointing left, B-B's sight in the mirrored *Back view; VIEW
    D (*Back, looking at the rear face along +Z) by an arrow on VIEW C
    pointing right at its rear face; VIEW E (*Front, looking at the nose
    along -Z) by an arrow on B-B pointing left at the nose.  Each letter
    stands level with its tip, clear of the face it looks at."""
    assert drawing.LEFT_CAPTION == f"VIEW {drawing.OUTSIDE_VIEW_LETTER}\nPARTIAL"
    assert drawing.REAR_CAPTION == f"VIEW {drawing.REAR_VIEW_LETTER}"
    assert drawing.NOSE_CAPTION == f"VIEW {drawing.NOSE_VIEW_LETTER}"
    for (text_xy, tip), face_x, sign in (
        (drawing.VIEW_C_ARROW, drawing.FRONT_CENTER[0] + drawing.HALF_OD, 1.0),
        (drawing.VIEW_D_ARROW, drawing._LEFT_REAR_X, -1.0),
        (drawing.VIEW_E_ARROW, drawing._side_x(spec.OVERALL_LENGTH), 1.0),
    ):
        letter = _note_box("C", text_xy, height=drawing.VIEW_LETTER_HEIGHT)
        assert sign * (tip[0] - face_x) > 0.0
        assert letter.ymin < tip[1] < letter.ymax
        near = letter.xmin if sign > 0 else letter.xmax
        assert sign * (near - tip[0]) >= 0.005
    # D's tip lands on the rear face's extent, clear of the axis.
    tip_y = drawing.VIEW_D_ARROW[1][1]
    assert drawing.LEFT_CENTER[1] - drawing.HALF_OD < tip_y < drawing.LEFT_CENTER[1]


def test_outside_view_crops_past_the_run_out_limit() -> None:
    """VIEW C is a partial view cropped across the plain Ø.313 boss stub
    visibly past the .543 max. run-out limit (at least 6 mm on paper) and
    before the .63 D-flat end wall, terminated by a conventional break line."""
    left, foot, right, head = drawing.OUTSIDE_CROP_FENCE
    s = drawing.VIEW_SCALE[0] / 1000.0
    rear = drawing._LEFT_REAR_X
    assert left < rear
    for station in (spec.FULL_DEPTH, spec.CUTTER_RUNOUT_MAX):
        assert rear + station * s < right
    assert drawing.OUTSIDE_CROP_Z >= spec.CUTTER_RUNOUT_MAX + 1.5
    assert drawing.OUTSIDE_CROP_Z < spec.FLAT_END_STATION
    assert right == pytest.approx(rear + drawing.OUTSIDE_CROP_Z * s)
    assert foot < drawing.LEFT_CENTER[1] - drawing.HALF_OD
    assert head > drawing.LEFT_CENTER[1] + drawing.HALF_OD


def test_the_cropped_view_c_has_a_break_on_the_boss() -> None:
    """VIEW C shows a visible Ø.313 boss stub terminated by a prominent
    conventional long-break line well right of .543 max.'s extension line,
    and labels itself VIEW C PARTIAL (rules 9 and 25)."""
    assert drawing.LEFT_CAPTION == f"VIEW {drawing.OUTSIDE_VIEW_LETTER}\nPARTIAL"
    caption = _note_box(drawing.LEFT_CAPTION, (0.0, 0.0))
    assert caption.xmax - caption.xmin <= drawing._LEFT_CAPTION_WIDTH
    s = drawing.VIEW_SCALE[0] / 1000.0
    ys = [y for y, _z in drawing.OUTSIDE_BREAK]
    zs = [z for _y, z in drawing.OUTSIDE_BREAK]
    # Straight ends on the crop, extending prominently past both boss outlines.
    for y, z in (drawing.OUTSIDE_BREAK[0], drawing.OUTSIDE_BREAK[-1]):
        assert z == drawing.OUTSIDE_CROP_Z
        assert abs(y) >= spec.BOSS_DIA / 2.0 + 0.8
    assert drawing._outside_sheet_xy(0.0, drawing.OUTSIDE_CROP_Z)[0] == pytest.approx(
        drawing.OUTSIDE_CROP_FENCE[2]
    )
    # Prominent Z-jag wholly right of .543 max.'s extension line.
    assert min(zs) > spec.CUTTER_RUNOUT_MAX + 1.0 > spec.FACE_WIDTH
    assert max(zs) - min(zs) >= 1.0
    z_ys = [y for y, z in drawing.OUTSIDE_BREAK if z != drawing.OUTSIDE_CROP_Z]
    assert max(z_ys) - min(z_ys) >= 0.8
    assert max(abs(y) for y in z_ys) < spec.BOSS_DIA / 2.0
    assert sorted(ys) == ys
    # Visible boss stub past .543 max. on the sheet (>= 5 mm).
    assert (drawing.OUTSIDE_CROP_Z - spec.CUTTER_RUNOUT_MAX) * s >= 0.005


# Round 3 (run 20261107T163331267Z) as the log measured it: the crop fence,
# VIEW C's native box after the crop, and the caption's native extent with
# the anchor it was placed at (sheet m).
_R3_FENCE = (0.3429663, 0.09474832, 0.3889429, 0.13725168)
_R3_VIEW_BOX = (0.33718068, 0.08970559, 0.39872856, 0.14228562)
# VIEW C's centre when round 3 logged them.
_R3_LEFT_CENTER = (0.388, 0.116)
_R3_CAPTION_EXTENT = (0.39699605, 0.11348873, 0.41319938, 0.11777785)
_R3_CAPTION_ANCHOR = (0.3970429, 0.11775)
# The final-head PNG (run 20261108T014931710Z, 431.8 mm over 5100 px): the
# extension lines under VIEW C (rear face, full depth, run-out).
_FINAL_WITNESS_X = (0.3470, 0.3774, 0.3883)
# B-B's overall's nose extension line ends 1 mm under its dimension line
# (run 20261120T234009484Z: x 271.0 mm, foot 88.2 mm).
_OVERALL_WITNESS_OVERRUN = 0.001


def test_view_c_caption_stands_under_its_view_clear_of_everything() -> None:
    """Round 2 (run 20261107T121559938Z): over the view, the caption read as
    one of B-B's callouts.  Round 3 (run 20261107T163331267Z): beside it, the
    caption stood 1.7 mm inside the view's native box, whose right side runs
    9.8 mm past the crop fence, and failed the layout audit.  The final head
    (run 20261108T014931710Z): right of the view it ended ~1 mm from the
    border.  It stands under the view: its native extent, from round 3's
    measured margins and caption, starts 4 mm right of the rightmost
    extension line, its top 3 mm under the native box, its right end 4 mm
    inside the border, above the title block and clear of the cutter rows."""
    margins = drawing.VIEW_C_NATIVE_MARGINS
    measured = (
        _R3_FENCE[0] - _R3_VIEW_BOX[0],
        _R3_FENCE[1] - _R3_VIEW_BOX[1],
        _R3_VIEW_BOX[2] - _R3_FENCE[2],
        _R3_VIEW_BOX[3] - _R3_FENCE[3],
    )
    for margin, seen in zip(margins, measured, strict=True):
        assert seen <= margin < seen + 0.0002, (margin, seen)
    # The fence the drawing crops at is the one round 3 logged, moved with
    # the view's rear face since (#2423: 4 mm up, for the run-out's second
    # callout row, and 6 mm right, so the rack row clears the overall's
    # extension line); the rear face held its place when the overall
    # shortened to .892 (design F).
    shift_x = drawing._LEFT_REAR_X - (_R3_FENCE[0] + 0.004)
    raise_y = drawing.LEFT_CENTER[1] - _R3_LEFT_CENTER[1]
    assert raise_y == pytest.approx(0.009, abs=1e-9)
    scale = drawing.VIEW_SCALE[0] / 1000.0
    stub_extra = (drawing.OUTSIDE_CROP_Z - (spec.CUTTER_RUNOUT_MAX + 0.2)) * scale
    fence = (
        _R3_FENCE[0] + shift_x,
        _R3_FENCE[1] + raise_y,
        _R3_FENCE[2] + shift_x + stub_extra,
        _R3_FENCE[3] + raise_y,
    )
    assert drawing.OUTSIDE_CROP_FENCE == pytest.approx(fence, abs=1e-6)
    width, height = drawing.LEFT_CAPTION_EXTENT
    assert _R3_CAPTION_EXTENT[2] - _R3_CAPTION_EXTENT[0] <= width
    assert _R3_CAPTION_EXTENT[3] - _R3_CAPTION_EXTENT[1] <= height
    # Round 3's extent stood within 0.05 mm of its anchor's upper left.
    slack = 0.00005
    assert abs(_R3_CAPTION_EXTENT[0] - _R3_CAPTION_ANCHOR[0]) <= slack
    assert abs(_R3_CAPTION_EXTENT[3] - _R3_CAPTION_ANCHOR[1]) <= slack
    x, y = drawing.LEFT_CAPTION_XY
    caption = Box(x - slack, y - height - slack, x + width + slack, y + slack)
    view = drawing.VIEW_C_NATIVE_BOX
    # The extension lines the module derives are the ones the sheet drew.
    witnesses = [
        drawing._LEFT_REAR_X + z * scale
        for z in (0.0, spec.FULL_DEPTH_MIN, spec.CUTTER_RUNOUT_MAX)
    ]
    assert witnesses == pytest.approx(
        [x + shift_x for x in _FINAL_WITNESS_X], abs=0.0003
    )
    assert drawing.VIEW_C_LAST_WITNESS_X == pytest.approx(max(witnesses))
    assert caption.xmin - max(witnesses) >= 0.0035 - 1e-9
    assert view[1] - caption.ymax >= 0.003 - 1e-9
    # Under the view, not beside it.
    assert view[0] < caption.xmin < view[2]
    assert caption.xmax <= drawing.SHEET_INNER_BORDER[2] - 0.004
    assert caption.ymin > _TITLE_BLOCK_TOP + 0.015
    for name, xy in drawing.LEFT_KEEP.items():
        assert caption.gap(_printed_box(name, xy)) >= TEXT_CLEARANCE_HEIGHTS * _CAP_M, name


def test_view_c_rows_clear_the_overalls_nose_extension_line() -> None:
    """Run 20261120T234009484Z (text-on-line, gating): raised 4 mm for the
    run-out's second callout row, the full depth's rack row stood level with
    the foot of B-B's overall nose extension line, which it crossed.  A row
    of VIEW C's texts above that foot starts right of the line by the
    audit's text air."""
    nose_x = drawing._side_x(spec.OVERALL_LENGTH)
    overall = _printed_box("OverallLength", drawing.RIGHT_KEEP["OverallLength"])
    foot = overall.ymin - _OVERALL_WITNESS_OVERRUN
    air = TEXT_CLEARANCE_HEIGHTS * _CAP_M
    for name, xy in drawing.LEFT_KEEP.items():
        box = _printed_box(name, xy)
        assert box.ymax < foot - air or box.xmin > nose_x + air, name


def test_tooth_edge_exception_is_flagged_at_the_teeth() -> None:
    """2026-10-27 ENFORCE review (r2, r3), rule 7: the 'do not break' exception
    to the title block's edge break reaches the teeth on a leader, not as a
    loose note.  The leader leaves its longer last row and lands on the tip
    land of the gear-end view's upper-left tooth, a tooth in the mirrored
    *Back view (model 30°), outside the root's dimension."""
    rows = drawing.TOOTH_EDGE_LEADER_NOTE.split("\n")
    assert " ".join(rows) == spec.TOOTH_EDGE_NOTE
    assert len(rows) == 2 and len(rows[0]) < len(rows[1])
    assert spec.TOOTH_EDGE_NOTE not in spec.DRAWING_NOTES
    scale = drawing.VIEW_SCALE[0] / 1000.0
    dx = drawing.TOOTH_EDGE_ATTACH[0] - drawing.REAR_CENTER[0]
    dy = drawing.TOOTH_EDGE_ATTACH[1] - drawing.REAR_CENTER[1]
    radius = math.hypot(dx, dy) / scale
    assert spec.ROOT_DIA_MIN / 2.0 < spec.OUTSIDE_DIA / 2.0 - 0.1 < radius
    assert radius < spec.OUTSIDE_DIA / 2.0
    model_angle = (180.0 - math.degrees(math.atan2(dy, dx))) % 360.0
    assert model_angle % (360.0 / spec.TEETH) == pytest.approx(0.0, abs=1e-9)
    # The notes block hangs below the leader's note; the leader runs right,
    # to a tip beyond the note's end.
    note = _note_box(drawing.TOOTH_EDGE_LEADER_NOTE, drawing.TOOTH_EDGE_NOTE_XY, height=0.0025)
    assert note.xmax < drawing.TOOTH_EDGE_ATTACH[0]
    notes = _note_box(spec.DRAWING_NOTES, drawing.NOTES_XY, height=0.0025)
    assert notes.ymax < note.ymin


def test_boss_root_prints_a_maximum_the_hub_mouths_clear() -> None:
    # Owner audit 2026-11-29 (inside-corner seats): the MHA-PD-17 hub's
    # spigot seats on the step over the boss's root, so the root prints
    # R.004 max. (the sharp-nose tool, as the run-out prints its max.) and
    # the hub's least bore-mouth chamfer covers it.
    import pd_transgear_disc_hub_spec as hub

    assert spec.BOSS_ROOT_RADIUS_MAX == pytest.approx(0.004 * 25.4)
    assert spec.BOSS_ROOT_RADIUS_TOL_TYPE == spec.CUTTER_RUNOUT_TOL_TYPE == 6
    assert spec.BOSS_ROOT_RADIUS_DEVIATIONS == (-spec.BOSS_ROOT_RADIUS_MAX, 0.0)
    assert spec.DRAWING_PRECISION_BY_NAME["BossRootRadius"] == 3
    assert "BossRootRadius" in drawing.RIGHT_KEEP
    assert min(hub.BORE_MOUTH_CHAMFER_LIMITS) >= spec.BOSS_ROOT_RADIUS_MAX
    r = spec.BOSS_DIA / 2.0
    c = spec.BOSS_ROOT_RADIUS_MAX
    assert part.V_BOSS == pytest.approx(
        math.pi * r * r * (spec.OVERALL_LENGTH - spec.FACE_WIDTH)
        + 2.0 * math.pi * ((1 - math.pi / 4) * r * c * c + (5 / 6 - math.pi / 4) * c**3)
    )


def test_section_cutting_plane_sets_connected_line_style_before_creation() -> None:
    """Rule 9: cutting plane B-B runs continuously arrow-to-arrow via
    swDetailingSectionViewLineStyleDisplay (542) = StandardWithConnector (0),
    configured with readback before create_section_view."""
    import inspect
    from types import SimpleNamespace

    assert drawing._SECTION_LINE_STYLE_DISPLAY == 542
    assert drawing._SECTION_LINE_STYLE_CONNECTED == 0

    class _FakeExtension:
        def __init__(self, *, accept: bool = True, readback: int = 0) -> None:
            self.accept = accept
            self.readback = readback
            self.calls: list[tuple[int, int, int]] = []

        def SetUserPreferenceInteger(self, pref: int, opt: int, value: int) -> bool:
            self.calls.append((pref, opt, value))
            return self.accept

        def GetUserPreferenceInteger(self, pref: int, opt: int) -> int:
            assert (pref, opt) == (542, 0)
            return self.readback

    ok_ext = _FakeExtension(accept=True, readback=0)
    drawing._set_connected_section_lines(SimpleNamespace(Extension=ok_ext))
    assert ok_ext.calls == [(542, 0, 0)]

    with pytest.raises(RuntimeError, match="failed to set"):
        drawing._set_connected_section_lines(
            SimpleNamespace(Extension=_FakeExtension(accept=False, readback=0))
        )
    with pytest.raises(RuntimeError, match="did not persist"):
        drawing._set_connected_section_lines(
            SimpleNamespace(Extension=_FakeExtension(accept=True, readback=1))
        )

    build_src = inspect.getsource(drawing.build)
    set_pos = build_src.index("_set_connected_section_lines(drawing_model)")
    create_pos = build_src.index("create_section_view(")
    assert set_pos < create_pos
