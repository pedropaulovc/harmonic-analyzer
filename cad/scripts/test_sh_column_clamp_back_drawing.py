"""Offline contracts for the column-clamp-back drawing (MHA-SH-02)."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

import _clamp_arc
import _column_clamp_drawing
import _drawing_hidden_sketches
import _config
import build_sh_column_clamp_back as part
import draw_sh_column_clamp_back as drawing
import export_features
import sh_column_clamp_back_geom as geom
import sh_column_clamp_back_notes as notes
import sh_column_clamp_back_spec as spec
import sh_column_clamp_fit as fit
from _column_clamp_interface import ARC_DEPTH
from _gtol_face import FaceGeometry
from _drawing_contract import PRECISION_MIGRATED_DRAWINGS
from _paths import CAD_ROOT
from machinist_exceptions import load_exceptions
from _drawing_registry import DRAWINGS_BY_NAME
from _hole_spec import blind_cut_dia_mm
from fr_tube_frame_spec import OUTER_DIA


def _in(value_in: float) -> float:
    """Millimetres of a printed inch value."""
    return value_in * 25.4


def test_required_drawing_paths() -> None:
    assert drawing.SLDDRW.as_posix().endswith("/slddrw/sh-column-clamp-back.SLDDRW")
    assert drawing.PDF.as_posix().endswith("/pdf/sh-column-clamp-back.pdf")
    assert drawing.PNG.as_posix().endswith("/png/sh-column-clamp-back_drawing.png")
    assert (
        DRAWINGS_BY_NAME["sh_column_clamp_back"].script
        == Path(drawing.__file__).resolve()
    )
    assert "draw_sh_column_clamp_back.py" in PRECISION_MIGRATED_DRAWINGS


def test_marked_dimensions_are_exactly_the_kept_set() -> None:
    marked = set().union(*spec.DRAWING_DIMENSIONS.values())
    kept = set(drawing.TOP_KEEP) | set(drawing.FACE_KEEP)
    assert kept == marked
    assert part.DRAWING_DIMENSIONS is spec.DRAWING_DIMENSIONS
    assert part.DRAWING_PRECISION is spec.DRAWING_PRECISION
    annotated = (
        set(drawing.DIMENSION_CALLOUTS)
        | set(drawing.DIMENSION_PREFIXES)
        | set(drawing.REFERENCE_DIMENSIONS)
    )
    assert annotated <= kept
    assert set(spec.EAR_STATION_DIMENSIONS) >= set(spec.DRAWING_DIMENSIONS["EarHoles"])


def test_both_ears_located_by_one_model_owned_height() -> None:
    # Both ear centres hold the bar's centre plane: each placement y is zero,
    # which wizard_holes ties to the origin by a relation, not a dimension.
    assert _clamp_arc.EAR_HOLE_Y == 0.0
    assert [y for _, y in _clamp_arc.EAR_PLACEMENT] == [(None, None)] * 2
    # The hidden reference line runs from the midplane block's bottom face up
    # to that shared height under ear 1 (Right-plane x is model -z), so its
    # one printed length is the height of both ears.
    (bottom_x, bottom_y), (top_x, top_y) = _clamp_arc.EAR_HEIGHT_LINE
    assert bottom_x == top_x == -spec.EAR_HOLE_Z
    assert bottom_y == -spec.ARC_HEIGHT / 2.0
    assert top_y == _clamp_arc.EAR_HOLE_Y
    assert top_y - bottom_y == spec.EAR_HOLE_HEIGHT
    # The part marks it and authors its places; the sheet imports it in the
    # split-face view (showing the hidden sketch there), reads those places
    # back and prefixes it for the pair, with no sheet-side edge dimension.
    feature = _clamp_arc.EAR_HEIGHT_REFERENCE
    name = _clamp_arc.EAR_HEIGHT_DIMENSION
    assert spec.DRAWING_DIMENSIONS[feature] == {name}
    assert spec.DRAWING_PRECISION[feature] == {name: 3}
    assert drawing.DRAWING_PRECISION_BY_NAME is spec.DRAWING_PRECISION_BY_NAME
    assert not hasattr(spec, "EAR_HOLE_HEIGHT_PLACES")
    assert name in drawing.FACE_KEEP
    assert drawing.DIMENSION_PREFIXES[name] == "2X "
    assert (
        drawing.curate_view_dimensions
        is _drawing_hidden_sketches.curate_view_dimensions
    )
    assert not hasattr(drawing, "add_edge_dimension")
    assert part.build_arc is _clamp_arc.build_arc


def test_split_face_helpers_are_shared_with_the_front_arc() -> None:
    assert (
        drawing.set_dimension_prefixes is _column_clamp_drawing.set_dimension_prefixes
    )
    assert (
        drawing.add_bore_axis_centerline
        is _column_clamp_drawing.add_bore_axis_centerline
    )
    assert not hasattr(drawing, "_set_dimension_prefixes")
    assert not hasattr(drawing, "_add_bore_axis_centerline")


def test_geometry_mirrors_the_shared_builder() -> None:
    assert spec.ARC_WIDTH == _clamp_arc.ARC_WIDTH
    assert spec.ARC_HEIGHT == 2.0 * _clamp_arc.ARC_HALF_H
    assert spec.COLUMN_BORE == _clamp_arc.COLUMN_BORE
    assert spec.EAR_HOLE_Z == _clamp_arc.EAR_HOLE_Z
    # Owner ruling 2026-12-18: the back's depth is the front's (one blank).
    assert part.DEPTH == geom.DEPTH == ARC_DEPTH == 17.399  # .685
    assert part.GRIP_OFFSET == geom.GRIP_OFFSET == 0.508  # .020
    assert geom.BLOCK_DEPTH == geom.DEPTH - geom.GRIP_OFFSET
    assert part.HOLE_SPEC is geom.HOLE_SPEC
    assert (geom.HOLE_SPEC.kind, geom.HOLE_SPEC.size) == ("tapped", "#8-32")
    assert geom.TAP_DRILL_DIA == blind_cut_dia_mm(geom.HOLE_SPEC)


def test_fit_budget_closes_at_the_printed_limits() -> None:
    assert fit.COLUMN_DIA == OUTER_DIA == 25.4
    low, high = fit.BORE_DIAMETRAL_CLEARANCE
    assert low < spec.COLUMN_BORE - OUTER_DIA < high
    # Faces stay apart with both bores at their loosest and the offset least
    # (the title block's .XXX row): (.020 - .005) - .012 = .003.
    assert math.isclose(fit.GRIP_GAP_MIN, _in(0.003))
    assert fit.GRIP_GAP_MIN > 0.0
    # The ear stations' worst mismatch alone never binds the screw.
    assert fit.EAR_STATION_MISMATCH_MAX < fit.SCREW_FLOAT
    # So does the ears' worst mismatch with height and station together: the
    # height takes the stations' band, so each tap's zone is the same both ways.
    assert fit.EAR_HEIGHT_BAND == fit.EAR_STATION_BAND
    assert math.isclose(fit.EAR_HEIGHT_MISMATCH_MAX, 2.0 * fit.EAR_HEIGHT_BAND)
    assert math.isclose(
        fit.EAR_SCREW_MISMATCH_MAX,
        math.hypot(fit.EAR_STATION_MISMATCH_MAX, fit.EAR_HEIGHT_MISMATCH_MAX),
    )
    assert fit.EAR_SCREW_MISMATCH_MAX < fit.SCREW_FLOAT


def test_column_limit_is_the_a513_dom_table_row() -> None:
    # The cited table applies only while MHA-FR-03 is bought as A513 Type 5
    # (DOM) 1 x .120 in tube: OD 0.500-1.699 in carries +0.005 / -0.000 in.
    tube = _config.parts("fr-tube-frame")
    assert tube["number"] == "MHA-FR-03"
    assert tube["material_specification"].startswith("ASTM A513 T5 ")
    assert "DOM 1x.120in" in tube["material_specification"]
    assert math.isclose(fit.COLUMN_OD_MAX, 25.4 + 0.127)
    assert math.isclose(fit.BORE_RADIUS_MAX, (25.527 + 0.3048) / 2.0)


def test_walls_at_the_largest_column_and_drill_wander() -> None:
    # Independent oracle from inch literals: the largest A513 column (1.005)
    # at the loosest .012 clearance, the printed .XXX depth and the +/-.004
    # bands, and 0.3 deg of drill wander over the through tap's deepest
    # printed length (.665 + .005).
    r_bore = _in(1.005 + 0.012) / 2.0
    wander = _in(0.670) * math.tan(math.radians(0.3))
    reach = 4.166 / 2.0 + wander
    back_wall = _in(0.020 - 0.005) + _in(0.665 - 0.005) - r_bore
    assert math.isclose(spec.WALLS_WORST["back wall"], back_wall)  # 4.2291 (.1665)
    assert math.isclose(
        spec.WALLS_WORST["ear to bore"], _in(0.689 - 0.004) - reach - r_bore
    )  # 2.311 (.0910), the least ear wall
    # The .XX width (1.89 +/-.01) about the .945 +/-.010 AnchorZ centre:
    # the bore's one lateral locator carries its own band, which the near
    # side wall charges.
    assert math.isclose(spec.ANCHOR_Z_BAND, _in(0.010))
    assert "AnchorZ" not in spec.REFERENCE_DIMENSIONS
    assert math.isclose(
        spec.WALLS_WORST["ear to far side"],
        _in(1.880) - _in(0.955) - _in(0.693) - reach,
    )
    # Every wall meets the .080 target, so the back wall's old shortfall
    # (sh-column-clamp-back RV-01) is retired and no shortfall is declared;
    # the one entry accepts the ±.004 tap locations (delegated ruling L3).
    assert min(spec.WALLS_WORST.values()) >= _in(0.080)
    entries = load_exceptions(CAD_ROOT / "config", "sh_column_clamp_back", "part")
    assert [(entry.id, entry.kind) for entry in entries] == [("RV-02", "accept")]
    assert "#2144" in entries[0].reason


def test_screw_line_shortfall_is_the_owner_ruled_one() -> None:
    # Independent oracle from inch literals: the printed Ø.196 front hole at
    # its least on the #8 screw major 4.1656, against the printed
    # station/height mismatch hypot(.008, .008) plus 0.3 deg of wander down
    # both through holes (front .685 + .005, back .665 + .005), in any
    # direction.
    float_ = (_in(0.196) - 4.1656) / 2.0  # 0.4064 (.016)
    drift = math.tan(math.radians(0.3))
    mismatch = math.hypot(_in(0.008), _in(0.008))
    demand = mismatch + (_in(0.690) + _in(0.670)) * drift  # 0.4682
    assert math.isclose(fit.SCREW_FLOAT, float_)
    assert math.isclose(fit.SCREW_LINE_DEMAND, demand)
    assert math.isclose(fit.SCREW_LINE_SHORTFALL, demand - float_)  # 0.0618
    # Owner-ruled (sh-column-clamp-front RV-02) as up to 0.053 mm, grown to
    # 0.062 by the back's longer tap (ruling 2026-12-18); the +/-.004 ear
    # bands keep it inside. The printed bands alone still leave the screw
    # float.
    assert fit.SCREW_LINE_SHORTFALL_RULED == 0.062
    assert round(demand - float_, 3) == 0.062
    assert mismatch < float_


def test_tight_bands_name_their_mate() -> None:
    # The bore cites its flag note, which names the column and the clearance.
    assert drawing.DIMENSION_CALLOUTS["BoreDia"] == f"SEE NOTE {drawing.BORE_NOTE}"
    notes = drawing.DRAWING_NOTES.split("\n")
    assert [line.split(". ")[0] for line in notes] == [
        str(drawing.GRIP_NOTE), str(drawing.BORE_NOTE),
    ]
    assert "MHA-FR-03" in notes[1] and spec.BORE_CLEARANCE_TEXT in notes[1]
    low, high = spec.BORE_DIAMETRAL_CLEARANCE
    assert math.isclose(low, _in(0.004)) and math.isclose(high, _in(0.012))
    # Rule 7: locations carry only value and band. The grip offset cites its
    # numbered note; the tap locations' mate is named once, under the tap.
    assert drawing.DIMENSION_CALLOUTS["GripOffset"] == f"SEE NOTE {drawing.GRIP_NOTE}"
    assert drawing.DRAWING_NOTES.startswith(f"{drawing.GRIP_NOTE}. ")
    assert "MHA-SH-01" in drawing.DRAWING_NOTES
    assert not {"EarHole1Z", "EarHoleHeight"} & set(drawing.DIMENSION_CALLOUTS)
    # The .XXX depth (owner ruling 2026-12-18) states its function: it caps
    # the tap's wander, the screw line to the front's ear holes.
    assert "MHA-SH-01" in drawing.DIMENSION_CALLOUTS["Depth"]
    assert spec.DRAWING_PRECISION_BY_NAME["Depth"] == 3
    assert "MHA-SH-01" in drawing.HOLE_CALLOUT_BELOW
    assert spec.EAR_HEIGHT_BAND is fit.EAR_HEIGHT_BAND


def test_sheet_runs_at_2_to_1_with_1_to_1_isometric() -> None:
    assert drawing.SHEET_SCALE == (2.0, 1.0)


def test_split_face_view_projects_beside_the_plan() -> None:
    # Third-angle right-side projection of the plan: level with it, to its
    # right (the split face is the plan's right edge), the 48 running up both.
    assert drawing.FACE_CENTER[1] == drawing.TOP_CENTER[1]
    assert drawing.FACE_CENTER[0] > drawing.TOP_CENTER[0]
    ear_1 = drawing._face_xy(0.0, spec.EAR_HOLE_Z)
    assert ear_1[0] == drawing.FACE_CENTER[0]
    assert ear_1[1] < drawing.FACE_CENTER[1]  # +Z runs down, as in the plan
    assert spec.ISOMETRIC_VIEW_NOTE == "ISOMETRIC VIEW SCALE 1:1"


def test_ear_height_text_stands_outside_its_witnesses() -> None:
    # Farm round 20261015T1724 (audit + machinist review, rule 14): the 16 mm
    # between the ear-height witnesses cannot hold its callout block, so the
    # block stands past the bottom-face witness (shared with the height),
    # away from ear 1's witness and centreline, clear by at least 3 mm.
    # 3.5 mm Century Gothic measured ~2.65 mm per character on that sheet.
    bottom_x = drawing._face_xy(-spec.ARC_HEIGHT / 2.0, spec.EAR_HOLE_Z)[0]
    ear_x = drawing._face_xy(0.0, spec.EAR_HOLE_Z)[0]
    text_x = drawing.FACE_KEEP["EarHoleHeight"][0]
    outward = math.copysign(1.0, bottom_x - ear_x)
    lines = ["2X .315 ±.004"]
    half_block = max(len(line) for line in lines) * 0.00265 / 2.0
    assert outward * (text_x - bottom_x) >= half_block + 0.003


def test_part_stamps_make_critical_drawing_properties() -> None:
    row = _config.parts("sh-column-clamp-back")
    assert row["material_specification"]
    assert "masked" in row["finish"] and "oiled" in row["finish"]
    # One clamp pair per front column on the paper-drive bar, one at the
    # magnifier wheel bar.
    assert int(row["quantity"]) == 3


_FEATURE_KINDS = {
    "mating_face": "face",
    "back_face": "face",
    "bottom_face": "face",
    "top_face": "face",
    "near_side": "face",
    "far_side": "face",
    "bore": "half_bore",
    "ear_tap_1": "threaded_hole",
    "ear_tap_2": "threaded_hole",
}


def _plane(normal: tuple[float, float, float], offset_mm: float) -> FaceGeometry:
    point = tuple(value * offset_mm / 1000 for value in normal)
    return FaceGeometry(None, 4001, (*normal, *point), normal, ())


def _cylinder(
    dia_mm: float, axis: tuple[float, float, float], box_mm: tuple[float, ...]
) -> FaceGeometry:
    box = tuple(value / 1000 for value in box_mm)
    return FaceGeometry(None, 4002, (0.0, 0.0, 0.0, *axis, dia_mm / 2000), None, box)


def test_flag_notes_print_from_the_notes_module_the_export_reads() -> None:
    assert drawing.DRAWING_NOTES is notes.DRAWING_NOTES
    assert notes.DRAWING_NOTES.split("\n") == [
        f"{notes.GRIP_NOTE}. {notes.GRIP_NOTE_TEXT}",
        f"{notes.BORE_NOTE}. {notes.BORE_NOTE_TEXT}",
    ]
    assert notes.COLUMN_NUMBER == _config.parts("fr-tube-frame")["number"]


def test_the_arc_is_a_feature_export_part_with_one_owner_per_face() -> None:
    assert "sh_column_clamp_back" in export_features.SUPPORTED_PARTS
    manifest = export_features.requirement_manifest("sh_column_clamp_back")
    kinds = {name: feature["kind"] for name, feature in manifest["features"].items()}
    assert kinds == _FEATURE_KINDS
    assert manifest["construction"] == "one_piece"
    assert manifest["notes"]["manufacturing"] == drawing.DRAWING_NOTES.split("\n")
    selectors = export_features.feature_selectors("sh_column_clamp_back")
    h, w, r = spec.ARC_HEIGHT / 2, spec.ARC_WIDTH / 2, spec.COLUMN_BORE / 2
    tap_r = geom.TAP_DRILL_DIA / 2
    expected = {
        "mating_face": [_plane((1.0, 0.0, 0.0), -geom.GRIP_OFFSET)],
        "back_face": [_plane((-1.0, 0.0, 0.0), geom.DEPTH)],
        "bottom_face": [_plane((0.0, -1.0, 0.0), h)],
        "top_face": [_plane((0.0, 1.0, 0.0), h)],
        "near_side": [_plane((0.0, 0.0, 1.0), w)],
        "far_side": [_plane((0.0, 0.0, -1.0), w)],
        "bore": [
            _cylinder(
                spec.COLUMN_BORE,
                (0.0, 1.0, 0.0),
                (-r, -h, -r, -geom.GRIP_OFFSET, h, r),
            )
        ],
    }
    for index, sign in ((1, 1.0), (2, -1.0)):
        z = sign * spec.EAR_HOLE_Z
        box = (-geom.DEPTH, -tap_r, z - tap_r, -geom.GRIP_OFFSET, tap_r, z + tap_r)
        expected[f"ear_tap_{index}"] = [
            _cylinder(geom.TAP_DRILL_DIA, (1.0, 0.0, 0.0), box)
        ]
    for name, faces in expected.items():
        for face in faces:
            owners = [
                owner
                for owner, specs in selectors.items()
                if any(selector.matches(face) for selector in specs)
            ]
            assert owners == [name], name


def test_arc_feature_bands_are_the_printed_ones() -> None:
    features = export_features.requirement_manifest("sh_column_clamp_back")["features"]
    mating = features["mating_face"]
    assert mating["grip_offset"] == pytest.approx([_in(0.015), _in(0.025)])
    assert mating["note"] == notes.GRIP_NOTE_TEXT
    assert features["back_face"]["depth"] == pytest.approx([_in(0.66), _in(0.67)])
    for name in ("bottom_face", "top_face"):
        assert features[name]["height"] == pytest.approx([_in(0.62), _in(0.64)])
    assert features["far_side"]["width"] == pytest.approx([_in(1.88), _in(1.90)])
    bore = features["bore"]
    assert bore["dia_ref"] == spec.COLUMN_BORE and bore["dimension_type"] == "reference"
    assert bore["diametral_clearance"] == pytest.approx([_in(0.004), _in(0.012)])
    assert bore["location_from_near_side"] == pytest.approx(
        [_in(0.935), _in(0.955)], abs=1e-3
    )
    assert bore["note"] == notes.BORE_NOTE_TEXT
    for index, sign in ((1, 1.0), (2, -1.0)):
        tap = features[f"ear_tap_{index}"]
        assert tap["thread"] == "#8-32 UNC-2B"
        # The tap drill at the title block's DRILLED HOLES +.004/0.
        assert tap["dia"] == pytest.approx([_in(0.136), _in(0.140)], abs=1e-3)
        assert tap["thru"] is True and tap["axis"] == [1.0, 0.0, 0.0]
        assert tap["thread_length_nominal"] == geom.BLOCK_DEPTH
        assert tap["station"] == pytest.approx(
            sorted([sign * _in(0.685), sign * _in(0.693)]), abs=1e-3
        )
        assert tap["height"] == pytest.approx([_in(0.311), _in(0.319)], abs=1e-3)
        assert tap["mates"] == drawing.HOLE_CALLOUT_BELOW
