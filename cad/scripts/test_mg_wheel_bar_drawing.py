"""Offline contracts for the wheel-bar drawing."""

from __future__ import annotations

from pathlib import Path

import pytest

import build_mg_wheel_bar as part
import draw_mg_wheel_bar as drawing
import mg_wheel_bar_callouts as callouts
import mg_wheel_bar_spec
from _drawing_contract import model_toleranced_dimensions
from _drawing_registry import DRAWINGS_BY_NAME
from _title_block_units import render_number

IN = 25.4


def test_required_drawing_paths() -> None:
    assert drawing.SLDDRW.as_posix().endswith("/slddrw/mg-wheel-bar.SLDDRW")
    assert drawing.PDF.as_posix().endswith("/pdf/mg-wheel-bar.pdf")
    assert drawing.PNG.as_posix().endswith("/png/mg-wheel-bar_drawing.png")
    assert DRAWINGS_BY_NAME["mg_wheel_bar"].script == Path(drawing.__file__).resolve()


def test_spec_is_the_single_source_of_the_marked_dimension_set() -> None:
    assert part.DRAWING_DIMENSIONS is mg_wheel_bar_spec.DRAWING_DIMENSIONS
    marked = set().union(*mg_wheel_bar_spec.DRAWING_DIMENSIONS.values())
    kept = set(drawing.FRONT_KEEP) | set(drawing.DETAIL_KEEP) | set(drawing.RIGHT_KEEP)
    assert kept == marked
    assert not (set(drawing.FRONT_KEEP) & set(drawing.DETAIL_KEEP))
    assert not (set(drawing.FRONT_KEEP) & set(drawing.RIGHT_KEEP))
    assert not (set(drawing.DETAIL_KEEP) & set(drawing.RIGHT_KEEP))
    assert (drawing.BAR_LENGTH, drawing.BAR_SIDE) == (
        mg_wheel_bar_spec.BAR_LENGTH,
        mg_wheel_bar_spec.BAR_SIDE,
    )


def test_drawing_contract_is_split_from_the_assembly_nominals() -> None:
    import mg_wheel_bar_geom as geom

    assert (geom.BAR_SIDE, geom.BAR_LENGTH) == pytest.approx((0.43 * IN, 234.0))
    assert geom.BAR_TOP_ABOVE_ROW == 5.0
    assert geom.BORE_ROW_HEIGHT == geom.BAR_SIDE - geom.BAR_TOP_ABOVE_ROW
    assert geom.CLAMP_HOLE_X == (70.4994, 105.5006)
    assert geom.HANGER_SCREW_STATIONS == pytest.approx((0.185 * IN, 0.585 * IN))
    assert geom.HANGER_SCREW_PITCH == pytest.approx(0.400 * IN)
    assert geom.HANGER_PIN_STATION == pytest.approx(0.385 * IN)
    assert geom.HANGER_PIN_DROPS == pytest.approx((0.125 * IN, 0.295 * IN))


def test_hanger_tap_preserves_a_tolerance_safe_end_ligament() -> None:
    import mg_wheel_bar_geom as geom

    assert part.HANGER_TAP_SPEC is geom.HANGER_TAP_SPEC
    assert part.CLAMP_HOLE_SPEC is geom.CLAMP_HOLE_SPEC
    tap_drill = part.blind_cut_dia_mm(geom.HANGER_TAP_SPEC)
    assert tap_drill == pytest.approx(2.261)
    assert part.PEN_HANGER_END_WALL == pytest.approx(
        0.185 * IN - geom.HANGER_TAP_ROOT_REF_DIA / 2.0
    )
    minimum_wall = part.PEN_HANGER_END_WALL - geom.HANGER_STATION1_TOL
    assert minimum_wall >= geom.PEN_HANGER_MIN_END_WALL

    with pytest.raises(AssertionError):
        geom.require_hanger_end_wall(-114.5, geom.HANGER_TAP_ROOT_REF_DIA)
    with pytest.raises(AssertionError):
        geom.require_hanger_end_wall(-113.5, geom.HANGER_TAP_ROOT_REF_DIA)


def test_screw_hole_stations_are_model_dimensions_from_the_left_end() -> None:
    import mg_wheel_bar_geom as geom

    row = mg_wheel_bar_spec.DRAWING_DIMENSIONS["BoreRowReference"]
    assert row == {
        "ClampRowFromTop",
        "HangerStation1",
        "HangerStation2",
        "HangerPinStation",
        "HangerPinTopDrop1",
        "HangerPinTopDrop2",
        "ClampStation1",
        "ClampStation2",
    }
    assert {"ClampRowFromTop", "ClampStation1", "ClampStation2"} <= set(drawing.FRONT_KEEP)
    assert {
        "HangerStation1",
        "HangerStation2",
        "HangerPinStation",
        "HangerPinTopDrop1",
        "HangerPinTopDrop2",
    } <= set(drawing.DETAIL_KEEP)
    assert "BoreRowFromTop" not in drawing.FRONT_KEEP
    assert "BoreRowFromTop" not in drawing.DETAIL_KEEP
    left_end = -geom.BAR_LENGTH / 2.0
    assert geom.HANGER_SCREW_STATIONS == pytest.approx(
        tuple(x - left_end for x in geom.HANGER_SCREW_X)
    )
    assert geom.CLAMP_STATIONS == pytest.approx(
        tuple(x - left_end for x in geom.CLAMP_HOLE_X)
    )


def test_station_rows_stack_shortest_nearest_under_the_bar() -> None:
    import mg_wheel_bar_geom as geom

    spans = {
        "AxleBoreStation": mg_wheel_bar_spec.AXLE_BORE_STATION,
        "ClampStation1": geom.CLAMP_STATIONS[0],
        "ClampStation2": geom.CLAMP_STATIONS[1],
        "Length": geom.BAR_LENGTH,
    }
    rows = sorted(spans, key=spans.get)
    heights = [drawing.FRONT_KEEP[name][1] for name in rows]
    bar_bottom = drawing.FRONT_CENTER[1] - geom.BAR_SIDE / 2000.0
    bar_top = bar_bottom + geom.BAR_SIDE / 1000.0
    assert all(y < bar_bottom for y in heights)
    assert all(a - b >= 0.008 - 1e-9 for a, b in zip(heights, heights[1:]))
    assert drawing.CLAMP_CALLOUT_XY[1] > bar_top
    # On *Back, LEFT_END (hanger end, model -X) is on the RIGHT, so baseline
    # stations run leftward from LEFT_END.
    for name in ("AxleBoreStation", "ClampStation1", "ClampStation2", "Length"):
        assert drawing.LEFT_END - spans[name] / 1000.0 < drawing.FRONT_KEEP[name][0]
        assert drawing.FRONT_KEEP[name][0] < drawing.LEFT_END
    row_x, row_y = drawing.FRONT_KEEP["ClampRowFromTop"]
    side_x, side_y = drawing.FRONT_KEEP["Side"]
    assert 0.0127 < side_x < row_x < drawing.RIGHT_END - 0.014
    assert side_y < bar_bottom < bar_top < row_y


def test_axle_bore_shelf_clears_the_clamp_callout() -> None:
    import math
    import mg_wheel_bar_geom as geom

    row = 0.00554
    axle_y = drawing.FRONT_KEEP["AxleBoreDia"][1]
    shelf_y = axle_y - 2.0 * row
    clamp_top = drawing.CLAMP_CALLOUT_XY[1] + 0.0088
    assert shelf_y - clamp_top >= 0.003
    assert axle_y + 2.0 * row + 0.005 < 0.2667
    # Detail A circle encloses both free-end corners with >= 0.8 mm model margin
    # (rule 9/10: never clip the datum corner anchoring locating dimensions).
    cx, cy, _ = drawing.DETAIL_MODEL_CENTER_MM
    for corner_y in (geom.BAR_TOP_ABOVE_ROW, geom.BAR_TOP_ABOVE_ROW - geom.BAR_SIDE):
        assert math.hypot(geom.LEFT_END_X - cx, corner_y - cy) <= drawing.DETAIL_RADIUS_MM - 0.8
    # Detail A caption clears the bottom border (0.0127 m) with >= 12 mm room.
    assert drawing.DETAIL_CAPTION_XY[1] >= 0.025


def test_part_authored_callouts_name_each_band_s_mate() -> None:
    import _config
    from mg_wheel_axle_spec import BACK_END_SUNK_MIN

    assert callouts.authored_by_name() == {
        "AxleBoreDia": {callouts.CALLOUT_BELOW: callouts.AXLE_BORE_CALLOUT},
        "BarDepth": {callouts.CALLOUT_BELOW: callouts.BAR_DEPTH_CALLOUT},
    }
    axle = _config.parts("mg-wheel-axle")["number"]
    assert axle in callouts.AXLE_BORE_CALLOUT
    assert axle in callouts.BAR_DEPTH_CALLOUT
    assert len(callouts.BAR_DEPTH_CALLOUT.replace(axle, "").split()) <= 6
    assert BACK_END_SUNK_MIN >= 0.0
    assert mg_wheel_bar_spec.BAR_DEPTH_BAND == pytest.approx((0.005 * IN, -0.005 * IN))
    # Owner ruling 2026-12-01, traveler campaign Q8: the bore's printed
    # limits, .1873 + .0042 floored to the .001 pin step, and the bond
    # clearance the callout states is the wheel group's.
    from mg_wheel_group import BAR_BOND_GAP

    assert [x / IN for x in mg_wheel_bar_spec.AXLE_BORE_LIMITS] == pytest.approx(
        [0.1875, 0.1910]
    )
    assert callouts.callout_rows(callouts.AXLE_BORE_CALLOUT) == (
        "3/16 DRILL THRU",
        f"BONDED ON {axle} (CLEARANCE {render_number(round(BAR_BOND_GAP[1] / IN, 4), 'in', 4)} MAX)",
        "WALL .074 MIN",
    )
    assert callouts.CLAMP_HOLE_CALLOUT == (
        "CLEARS MHA-SH-02 TAPS, SEE NOTE 1\nWALL .070 MIN"
    )
    assert callouts.HANGER_TAP_CALLOUT == "MATES MHA-PN-02"
    assert callouts.HANGER_PIN_CALLOUT == "SEE NOTE 2\nWALL .065 MIN"
    hanger_pin = _config.parts("pn-pen-hanger-pin")["number"]
    hanger = _config.parts("pn-pen-hanger")["number"]
    assert hanger_pin in drawing.PIN_HOLE_NOTE
    assert hanger in drawing.PIN_HOLE_NOTE
    for lanes in callouts.authored_by_name().values():
        for text in lanes.values():
            assert len(text.splitlines()) <= 5
    sheet = Path(drawing.__file__).read_text(encoding="utf-8")
    assert "set_dimension_callouts" not in sheet
    assert "_assert_part_authored_text(adapter, annotations)" in sheet
    source = Path(part.__file__).read_text(encoding="utf-8")
    assert "author_dimension_callouts(adapter)" in source


def test_pin_hole_note_names_the_pilot_and_the_step_that_locates_it() -> None:
    """Note 2's REF pin-hole locations are owned by MHA-PN-02's pilots at the
    strap position the pen assembly's match-drill step sets; the note must
    name both, and the named step must be that match-drill."""
    import re

    import _config
    import pn_pen_assembly_sheet as pen_sheet
    import pn_pen_hanger_spec as hanger_spec
    from _assembly_contract import assembly_contract

    hanger = _config.parts("pn-pen-hanger")["number"]
    bar = _config.parts("mg-wheel-bar")["number"]
    pen = assembly_contract("pn-pen").number
    note = " ".join(callouts.callout_rows(drawing.PIN_HOLE_NOTE))
    pilots = f"MATCH-DRILL THROUGH {hanger} {hanger_spec.PIN_PILOT_DRILL} PILOTS"
    assert pilots in note
    step = re.search(rf"PER {pen} STEP (\w+);", note)
    assert step is not None
    (owning,) = [s for s in pen_sheet.ASSEMBLY_STEPS if s.startswith(f"{step[1]}. ")]
    assert owning.startswith(f"{step[1]}. MATCH-DRILL ")
    assert f"{hanger_spec.PIN_PILOT_DRILL} PILOT HOLES" in owning
    assert f"{bar} NOTE 2" in owning


def test_clamp_position_band_is_the_mha_sh_02_tap_stack() -> None:
    import math

    import mg_wheel_bar_geom as geom
    from sh_column_clamp_fit import EAR_HEIGHT_BAND, EAR_STATION_BAND
    from sh_vn_clamp_screw_spec import SHANK_DIA

    band = mg_wheel_bar_spec.CLAMP_POSITION_BAND
    hole_float = geom.CLAMP_HOLE_DIA - SHANK_DIA
    assert hole_float == pytest.approx(0.812, abs=1e-3)
    tap_zone = 2.0 * math.hypot(EAR_STATION_BAND, EAR_HEIGHT_BAND)

    def bar_zone(b: float) -> float:
        return 2.0 * math.hypot(b, b)

    assert band == pytest.approx(0.005 * IN)
    assert bar_zone(band) + tap_zone <= hole_float
    assert mg_wheel_bar_spec.CLAMP_POSITION_PLACES == 3
    assert round(band / IN, 3) * IN == pytest.approx(band)
    from _printed_tolerance import printed_deviations

    worst = max(
        abs(deviation)
        for nominal in (geom.BAR_TOP_ABOVE_ROW, *geom.CLAMP_STATIONS)
        for deviation in printed_deviations(nominal, 3, (-band, band), unit="in")
    )
    assert bar_zone(worst) + tap_zone <= hole_float


def test_clamp_screw_line_wander_shortfall_stays_the_owner_ruled_value() -> None:
    import math

    import mg_wheel_bar_geom as geom
    from _printed_tolerance import printed_deviations
    from sh_column_clamp_fit import BACK_EAR_WANDER, EAR_HEIGHT_BAND, EAR_STATION_BAND
    from sh_vn_clamp_screw_spec import SHANK_DIA

    band = mg_wheel_bar_spec.CLAMP_POSITION_BAND
    worst = max(
        abs(deviation)
        for nominal in (geom.BAR_TOP_ABOVE_ROW, *geom.CLAMP_STATIONS)
        for deviation in printed_deviations(nominal, 3, (-band, band), unit="in")
    )
    demand = (
        math.hypot(worst, worst)
        + math.hypot(EAR_STATION_BAND, EAR_HEIGHT_BAND)
        + BACK_EAR_WANDER
        + mg_wheel_bar_spec.DRILL_RUNOFF
    )
    shortfall = demand - (geom.CLAMP_HOLE_DIA - SHANK_DIA) / 2.0
    assert shortfall == pytest.approx(0.0527, abs=1e-4)
    assert 0.0 < round(shortfall, 3) <= 0.053
    import _config
    from sh_column_clamp_fit import note_text, stated_max

    stated = note_text(stated_max(shortfall))
    screw = _config.parts("sh-vn-clamp-screw")["number"]
    note = " ".join(drawing.SCREW_LINE_NOTE.split())
    assert note.startswith("1. ")
    assert f"OFFSET UP TO {stated} OVER {screw} CLEARANCE." in note
    assert "#8" not in note
    assert "SEE NOTE 1" in callouts.callout_rows(callouts.CLAMP_HOLE_CALLOUT)[0]
    from machinist_exceptions import load_exceptions

    entries = {
        entry.id: entry
        for entry in load_exceptions(_config.CONFIG_DIR, "mg-wheel-bar", "part")
    }
    assert entries["RV-08"].kind == "minor"
    assert note in entries["RV-08"].where


def test_every_wall_is_stated_at_the_full_worst_case() -> None:
    import math

    import mg_wheel_bar_geom as geom

    assert geom.AXLE_BORE_X == geom.WHEEL_X - geom.WHEEL_BAR_X0
    assert mg_wheel_bar_spec.AXLE_BORE_STATION == pytest.approx(60.9976)
    side_min = (0.43 - 0.01) * IN
    row = ((0.197 - 0.005) * IN, (0.197 + 0.005) * IN)
    runoff = (0.374 + 0.005) * IN * math.tan(math.radians(0.3))
    losses = runoff + 2 * 0.010 * IN
    pin_depth_max = (0.25 + 0.01) * IN
    pin_runoff = pin_depth_max * math.tan(math.radians(0.3))
    pin_losses = pin_runoff + 2 * 0.010 * IN
    pin_r = (0.0625 + 0.004) * IN / 2.0
    tap_r = 0.1191 * IN / 2.0
    bores = {
        "axle bore": (0.1910 * IN / 2.0, row),
        "hanger taps": (tap_r, row),
        "clamp holes": ((geom.CLAMP_HOLE_DIA + 0.004 * IN) / 2.0, row),
    }
    # Both #4-40 taps are baseline-dimensioned (.185 +/-.005, .585 +/-.005) from
    # the free end, symmetric about the .385 +/-.005 pin column (dx_min = .190).
    dx_min = (0.585 - 0.005 - (0.385 + 0.005)) * IN
    dy_min = (0.197 - 0.005 - (0.125 + 0.005)) * IN
    drill_pt = (0.0625 * IN / 2.0) / math.tan(math.radians(59.0))
    walls = {
        **{f"{b} top": low - r - losses for b, (r, (low, _high)) in bores.items()},
        **{
            f"{b} bottom": side_min - high - r - losses
            for b, (r, (_low, high)) in bores.items()
        },
        "hanger taps end": (0.185 - 0.005) * IN - tap_r - losses,
        "hanger pins top": (0.125 - 0.005) * IN - pin_r - pin_losses,
        "hanger pins bottom": side_min - (0.295 + 0.005) * IN - pin_r - pin_losses,
        "hanger pins web": ((0.295 - 0.005) - (0.125 + 0.005)) * IN
        - 2 * pin_r
        - 2 * pin_runoff
        - 2 * 0.010 * IN,
        "hanger tap to pin web": math.hypot(dx_min, dy_min)
        - tap_r
        - pin_r
        - runoff
        - pin_runoff
        - 2 * 0.010 * IN,
        "hanger pins back": (0.374 - 0.005) * IN - pin_depth_max - drill_pt,
    }
    assert walls == pytest.approx(mg_wheel_bar_spec.BORE_ROW_WALLS)
    assert all(wall >= 0.060 * IN for wall in walls.values())
    minors = {name for name, wall in walls.items() if wall < 0.080 * IN}
    assert minors == {
        "axle bore top",
        "clamp holes top",
        "hanger pins top",
        "hanger pins bottom",
        "hanger pins web",
    }
    assert set(mg_wheel_bar_spec.MINOR_WALLS) == minors
    assert mg_wheel_bar_spec.WALL_CALLOUT_MIN_IN == {
        "axle bore": 0.074,
        "clamp holes": 0.070,
        "hanger pins": 0.065,
    }


def test_every_wall_is_an_owner_declared_minor_stated_on_the_sheet() -> None:
    import math

    import _config
    from machinist_exceptions import load_exceptions

    declared = load_exceptions(_config.CONFIG_DIR, "mg_wheel_bar", "part")
    walls = [
        entry for entry in declared if entry.kind == "minor" and entry.id != "RV-08"
    ]
    assert len(walls) == len(mg_wheel_bar_spec.MINOR_WALLS) == 5
    texts = {
        "axle bore": callouts.AXLE_BORE_CALLOUT,
        "clamp holes": callouts.CLAMP_HOLE_CALLOUT,
        "hanger tap": callouts.HANGER_TAP_CALLOUT,
        "hanger pins": callouts.HANGER_PIN_CALLOUT,
    }
    for wall, value in mg_wheel_bar_spec.MINOR_WALLS.items():
        matches = [entry for entry in walls if f"({wall} wall" in entry.where]
        assert len(matches) == 1, wall
        (entry,) = matches
        bore = next(b for b in texts if wall.startswith(b))
        row = callouts.callout_rows(texts[bore])[-1]
        assert entry.kind == "minor"
        assert row in entry.where
        floored = math.floor(value / IN * 1000 + 1e-9) / 1000
        assert render_number(floored, "in", 3) in entry.finding
        assert "rule 17" in entry.finding
        assert entry.reason.startswith("owner ruling ")


def test_marked_precision_and_no_model_bands() -> None:
    assert mg_wheel_bar_spec.DRAWING_DIMENSIONS["AxleBoreProfile"] == {
        "AxleBoreDia",
        "AxleBoreStation",
    }
    assert drawing.DRAWING_PRECISION_BY_NAME == {
        "Length": 1,
        "Side": 2,
        "AxleBoreDia": 4,
        "AxleBoreStation": 2,
        "BarDepth": 3,
        "ClampRowFromTop": 3,
        "HangerStation1": 3,
        "HangerStation2": 3,
        "ClampStation1": 3,
        "ClampStation2": 3,
        "HangerPinStation": 3,
        "HangerPinTopDrop1": 3,
        "HangerPinTopDrop2": 3,
    }
    assert model_toleranced_dimensions(part) == {}
    # The axle bore prints its LIMIT pair (owner ruling 2026-12-01, traveler
    # campaign Q8), the model at the minimum; the drawing's manifest reads
    # the same limits.
    assert part.AXLE_BORE_LIMITS is mg_wheel_bar_spec.AXLE_BORE_LIMITS
    assert mg_wheel_bar_spec.AXLE_BORE_LIMITS[0] == mg_wheel_bar_spec.AXLE_BORE_DIA
    assert "_axle_bore_limits(adapter)" in Path(part.__file__).read_text(encoding="utf-8")


def test_part_stamps_make_critical_properties() -> None:
    import _config

    config = _config.parts("mg-wheel-bar")
    assert config["material"] == config["material_specification"]
    assert config["finish"]
    assert int(config["quantity"]) == 1


def _feature_faces(manifest_features: dict, geometries: dict) -> None:
    import export_features

    selectors = export_features.feature_selectors("mg_wheel_bar")
    for name, faces in geometries.items():
        for face in faces:
            owners = [
                owner
                for owner, specs in selectors.items()
                if any(selector.matches(face) for selector in specs)
            ]
            assert owners == [name], name
    assert set(selectors) == set(manifest_features)


def test_the_bar_is_a_feature_export_part_with_one_owner_per_face() -> None:
    import export_features
    from _gtol_face import FaceGeometry
    from mg_wheel_bar_geom import (
        AXLE_BORE_DIA,
        AXLE_BORE_X,
        BAR_SIDE,
        BAR_TOP_ABOVE_ROW,
        CLAMP_HOLE_DIA,
        CLAMP_HOLE_X,
        HANGER_PIN_HOLE_DEPTH,
        HANGER_PIN_HOLE_DIA,
        HANGER_PIN_X,
        HANGER_PIN_YS,
        HANGER_SCREW_X,
        HANGER_TAP_DRILL_DIA,
        LEFT_END_X,
    )
    from _column_clamp_interface import BAR_DEPTH

    manifest = export_features.requirement_manifest("mg_wheel_bar")
    features = manifest["features"]
    assert {name: feature["kind"] for name, feature in features.items()} == {
        **dict.fromkeys(
            (
                "left_end",
                "right_end",
                "top_face",
                "bottom_face",
                "front_face",
                "back_face",
            ),
            "face",
        ),
        **dict.fromkeys(
            (
                "axle_bore",
                "hanger_pin_1",
                "hanger_pin_2",
                "clamp_hole_1",
                "clamp_hole_2",
            ),
            "hole",
        ),
        **dict.fromkeys(("hanger_tap_1", "hanger_tap_2"), "threaded_hole"),
    }
    assert manifest["notes"]["manufacturing"] == drawing.DRAWING_NOTES.splitlines()

    def plane(normal: tuple[float, float, float], offset: float) -> FaceGeometry:
        point = tuple(value * offset / 1000 for value in normal)
        return FaceGeometry(None, 4001, (*normal, *point), normal, ())

    def bore(dia: float, x: float, y: float = 0.0, z1: float = BAR_DEPTH / 2.0) -> FaceGeometry:
        r, z0 = dia / 2.0, -BAR_DEPTH / 2.0
        box = tuple(v / 1000 for v in (x - r, y - r, z0, x + r, y + r, z1))
        return FaceGeometry(
            None, 4002, (x / 1000, y / 1000, 0.0, 0.0, 0.0, 1.0, dia / 2000), None, box
        )

    pin_z1 = -BAR_DEPTH / 2.0 + HANGER_PIN_HOLE_DEPTH
    _feature_faces(
        features,
        {
            "left_end": [plane((-1.0, 0.0, 0.0), -LEFT_END_X)],
            "right_end": [plane((1.0, 0.0, 0.0), -LEFT_END_X)],
            "top_face": [plane((0.0, 1.0, 0.0), BAR_TOP_ABOVE_ROW)],
            "bottom_face": [plane((0.0, -1.0, 0.0), BAR_SIDE - BAR_TOP_ABOVE_ROW)],
            "front_face": [plane((0.0, 0.0, -1.0), BAR_DEPTH / 2.0)],
            "back_face": [plane((0.0, 0.0, 1.0), BAR_DEPTH / 2.0)],
            "axle_bore": [bore(AXLE_BORE_DIA, AXLE_BORE_X)],
            "hanger_tap_1": [bore(HANGER_TAP_DRILL_DIA, HANGER_SCREW_X[0])],
            "hanger_tap_2": [bore(HANGER_TAP_DRILL_DIA, HANGER_SCREW_X[1])],
            "hanger_pin_1": [bore(HANGER_PIN_HOLE_DIA, HANGER_PIN_X, HANGER_PIN_YS[0], pin_z1)],
            "hanger_pin_2": [bore(HANGER_PIN_HOLE_DIA, HANGER_PIN_X, HANGER_PIN_YS[1], pin_z1)],
            "clamp_hole_1": [bore(CLAMP_HOLE_DIA, CLAMP_HOLE_X[0])],
            "clamp_hole_2": [bore(CLAMP_HOLE_DIA, CLAMP_HOLE_X[1])],
        },
    )


def test_bar_feature_bands_are_the_printed_ones() -> None:
    import export_features

    features = export_features.requirement_manifest("mg_wheel_bar")["features"]
    assert features["right_end"]["length"] == pytest.approx([9.1 * IN, 9.3 * IN])
    assert features["bottom_face"]["height"] == pytest.approx([0.42 * IN, 0.44 * IN])
    assert features["back_face"]["depth"] == pytest.approx(
        [0.369 * IN, 0.379 * IN], abs=1e-3
    )
    bore = features["axle_bore"]
    assert bore["process"] == "drill" and bore["thru"] is True
    assert bore["dia"] == pytest.approx([0.1875 * IN, 0.1910 * IN], abs=1e-6)
    stations = {
        "hanger_tap_1": (0.185, 0.005),
        "hanger_tap_2": (0.585, 0.005),
        "axle_bore": (2.40, 0.01),
        "clamp_hole_1": (7.382, 0.005),
        "clamp_hole_2": (8.760, 0.005),
    }
    for name, (station, band) in stations.items():
        hole = features[name]
        assert hole["station"] == pytest.approx(
            [(station - band) * IN, (station + band) * IN], abs=1e-3
        ), name
        assert hole["station_from"] == "left_end"
        assert hole["height"] == pytest.approx([0.192 * IN, 0.202 * IN], abs=1e-3), name
        assert hole["height_from"] == "top_face"
    assert features["hanger_tap_1"]["thread"] == "#4-40 UNC-2B"
    assert features["hanger_tap_1"]["dia"] == pytest.approx([0.089 * IN, 0.093 * IN], abs=1e-3)
    assert features["hanger_pin_1"]["made_at"] == "assembly"
    assert features["hanger_pin_2"]["made_at"] == "assembly"
    assert features["hanger_pin_1"]["depth"] == pytest.approx([0.24 * IN, 0.26 * IN], abs=1e-3)
    assert features["clamp_hole_1"]["dia"] == pytest.approx(
        [0.196 * IN, 0.200 * IN], abs=1e-3
    )
