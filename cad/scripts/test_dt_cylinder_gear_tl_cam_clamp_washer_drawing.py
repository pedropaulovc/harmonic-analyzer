"""Offline contracts for the cam fixture's clamp washer (MHA-DT-12-TL-03)."""

from __future__ import annotations

import ast
import math
import sys
import tomllib
from pathlib import Path

import pytest

import _buildgraph as bg
import _config
import build_dt_cylinder_gear_tl_cam_clamp_washer as part
import draw_dt_cylinder_gear_tl_cam_clamp_washer as drawing
import dt_cylinder_gear_tl_cam_clamp_washer_notes as notes
import dt_cylinder_gear_tl_cam_clamp_washer_spec as spec
from _drawing_contract import PRECISION_MIGRATED_DRAWINGS, model_toleranced_dimensions
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_types import DrawingLayout
from _hole_spec import NUMBER_DRILL_MM
from _inch_wall_limits import WALL_TARGET_MM
from _machinist_review_mode import MachinistReviewMode
from _printed_tolerance import edge_break_chamfer_mm
from test_pd_transgear_adapter_contract import (
    _adapter_calls,
    _adapter_methods,
    _missing,
    _signature,
    _tree,
)

INCH = 25.4
SCRIPTS = Path(__file__).resolve().parent
STOCK = SCRIPTS.parent / "config" / "shop-equipment" / "stock-bought.toml"
STEM = "dt_cylinder_gear_tl_cam_clamp_washer"
OWN_FILES = (
    SCRIPTS / "dt_cylinder_gear_tl_cam_clamp_washer_spec.py",
    SCRIPTS / "dt_cylinder_gear_tl_cam_clamp_washer_notes.py",
    SCRIPTS / "build_dt_cylinder_gear_tl_cam_clamp_washer.py",
    SCRIPTS / "draw_dt_cylinder_gear_tl_cam_clamp_washer.py",
    SCRIPTS.parent / "config" / "parts" / "dt-cylinder-gear-tl-cam-clamp-washer.yaml",
)


def test_registry_row_is_made_inch_shop_tooling_with_an_enforced_sheet() -> None:
    """Owner ruling 2026-11-30: the bought washer becomes a made part."""
    row = _config.parts(spec.PART_NAME)
    assert row["number"] == spec.NUMBER == "MHA-DT-12-TL-03"
    assert row["drawing_unit"] == spec.UNIT == "in"
    assert row["tolerance_class"] == "machined_block"
    assert int(row["quantity"]) == 1
    assert row["finish"] == "as machined"
    # One material, the owned bar's stated condition (machinist review r1),
    # short enough for one line of the MATERIAL cell (r3).
    assert row["material"] == "4140 HT STEEL, 28-32 HRC"
    assert "pre-hardened 28-32 HRC, as supplied" in row["material_specification"]
    assert part.MATERIAL == "Alloy Steel"
    assert str(row["process"]).startswith("manual lathe:")
    for bought in ("supplier", "supplier_skus", "stock_name", "fit_class"):
        assert bought not in row
    entry = DRAWINGS_BY_NAME[STEM]
    assert entry.artifact_stem == spec.PART_NAME == part.PART_NAME
    assert entry.layout is DrawingLayout.LANDSCAPE
    assert entry.source_kind == "part"
    assert entry.script == Path(drawing.__file__).resolve()
    assert drawing.MACHINIST_REVIEW is MachinistReviewMode.ENFORCE
    assert "draw_dt_cylinder_gear_tl_cam_clamp_washer.py" in PRECISION_MIGRATED_DRAWINGS
    assert bg.is_shop_fixture(STEM)
    for machine in bg.MACHINE_ASSEMBLIES:
        assert STEM not in bg.references_of(machine)
    assert notes.DRAWING_NOTES == ""


def test_the_washer_turns_from_the_owned_4140_bar() -> None:
    stock = tomllib.loads(STOCK.read_text(encoding="utf-8"))["stock"]["4140-round-1-2"]
    assert stock["status"] == "on_hand"
    assert stock["material"] == "4140 cold-drawn alloy steel, heat treated"
    assert spec.OD_MAX < stock["dia_in"][0] * INCH


def test_the_contract_names_the_fixture_imports() -> None:
    assert spec.PART_NAME == "dt-cylinder-gear-tl-cam-clamp-washer"
    assert spec.OD == pytest.approx(0.47 * INCH)
    assert spec.OD_BAND == pytest.approx((0.01 * INCH, -0.01 * INCH))
    assert (spec.OD_MIN, spec.OD_MAX) == pytest.approx((0.46 * INCH, 0.48 * INCH))
    assert spec.BORE_DIA == pytest.approx(0.1960 * INCH)
    assert spec.BORE_DIA == pytest.approx(NUMBER_DRILL_MM["#9"], abs=0.001)
    assert spec.BORE_MAX == pytest.approx(0.200 * INCH)
    assert spec.THICKNESS == spec.MODEL_THICKNESS == pytest.approx(0.045 * INCH)
    assert (spec.THICKNESS_MIN, spec.THICKNESS_MAX) == pytest.approx(
        (0.040 * INCH, 0.050 * INCH)
    )
    assert (
        spec.EDGE_BREAK
        == edge_break_chamfer_mm(unit="in")
        == pytest.approx(0.010 * INCH)
    )


def test_mirrored_numbers_match_their_rows() -> None:
    assert _config.parts("dt-cylinder-gear")["number"] == spec.GEAR_NUMBER
    assert (
        _config.parts("dt-cylinder-gear-tl-vn-cam-clamp-screw")["number"]
        == spec.SCREW_NUMBER
    )
    # Machinist review r1: the screw by its same-parent short form.
    assert spec.SCREW_SHORT == "TL-VN-52"


def test_the_necessity_register_covers_the_grade_and_the_thickness() -> None:
    """Rules 2-4: the 4140 grade holds the washer flat; the three-place
    thickness keeps the screw's full thread. The OD prints at the title
    block's .XX with its clearance on the callout, and needs no entry."""
    from machinist_necessity import load_necessity

    entries = load_necessity(SCRIPTS.parent / "config", STEM)
    assert [(e.id, e.kind) for e in entries] == [("N-01", "joint"), ("N-02", "gap")]
    assert "4140 HT STEEL, 28-32 HRC" in entries[0].feature
    assert entries[0].source == "dt_cylinder_gear_tl_cam_fixture_spec.WASHER_BEND_PSI"
    assert "thickness .045" in entries[1].feature


def test_the_bore_clears_the_screw_and_its_wall_meets_the_target() -> None:
    assert spec.BORE_DIA > spec.SCREW_MAJOR_DIA == pytest.approx(0.190 * INCH)
    assert spec.WALL_MIN == pytest.approx((0.46 - 0.200) / 2.0 * INCH)
    assert spec.WALL_MIN >= WALL_TARGET_MM


def test_printed_places_and_callouts() -> None:
    assert spec.DRAWING_PRECISION_BY_NAME == {
        "WasherOD": 2,
        "WasherBore": 3,
        "WasherThick": 3,
    }
    printed = {
        "WasherOD": spec.OD,
        "WasherBore": spec.BORE_DIA,
        "WasherThick": spec.THICKNESS,
    }
    text = {
        name: f"{value / INCH:.{spec.DRAWING_PRECISION_BY_NAME[name]}f}".removeprefix(
            "0"
        )
        for name, value in printed.items()
    }
    assert text == {"WasherOD": ".47", "WasherBore": ".196", "WasherThick": ".045"}
    callouts = spec.DIMENSION_CALLOUTS_BY_NAME
    assert callouts["WasherBore"] == "#9 DRILL THRU"
    assert callouts["WasherOD"] == "STAYS INSIDE THE CAM OF\nMHA-DT-12 CYLINDER GEAR"
    assert callouts["WasherThick"] == "SETS TL-VN-52 SCREW\nENGAGEMENT"
    # Every size takes its title-block row: no explicit band, no reference.
    assert model_toleranced_dimensions(part) == {}
    called = {
        getattr(node.func, "id", None)
        for node in ast.walk(_tree(Path(part.__file__)))
        if isinstance(node, ast.Call)
    }
    assert "set_limits" not in called


def test_the_part_drives_its_globals_and_marks_them() -> None:
    source = Path(part.__file__).read_text(encoding="utf-8")
    for name in ("WasherOD", "WasherBore", "WasherThick"):
        assert f'("{name}", spec.' in source
        assert f"'\"{name}\"'" in source
    assert spec.DRAWING_DIMENSIONS == {
        "WasherProfile": {"WasherOD", "WasherBore"},
        "Washer": {"WasherThick"},
    }


def test_volume_is_the_annulus() -> None:
    expected = math.pi / 4.0 * (spec.OD**2 - spec.BORE_DIA**2) * spec.THICKNESS
    assert spec.V_WASHER == pytest.approx(expected)


def test_no_file_keeps_the_bought_washer() -> None:
    for path in OWN_FILES:
        text = path.read_text(encoding="utf-8")
        for old in (
            "tl-vn-cam-clamp-washer",
            "tl_vn_cam_clamp_washer",
            "VN-53",
            "92141",
        ):
            assert old not in text, (path.name, old)
        assert "import _mcmaster_" not in text and "from _mcmaster_" not in text, (
            path.name
        )


def test_every_marked_dimension_ends_on_one_view() -> None:
    marked = set().union(*spec.DRAWING_DIMENSIONS.values())
    assert set(drawing.FACE_KEEP) | set(drawing.PROFILE_KEEP) == marked
    assert not set(drawing.FACE_KEEP) & set(drawing.PROFILE_KEEP)
    assert set(drawing.MOVED) == {"WasherOD"} < set(drawing.FACE_KEEP)


def test_the_isometric_is_in_the_hidden_line_loop() -> None:
    tree = _tree(Path(drawing.__file__))
    loops = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.For)
        and isinstance(node.iter, ast.Tuple)
        and any(
            isinstance(call, ast.Call)
            and getattr(call.func, "id", None) == "set_hidden_lines_removed"
            for call in ast.walk(node)
        )
    ]
    assert len(loops) == 1
    assert {ast.unparse(e) for e in loops[0].iter.elts} == {"face", "profile", "iso"}
    # At the sheet scale, so it prints no scale note.
    assert tuple(drawing.ISO_SCALE) == tuple(drawing.VIEW_SCALE)


def test_the_profile_lies_as_in_the_lathe_and_the_face_view_projects_from_its_left() -> (
    None
):
    """Rule 11: the axis horizontal, model +Y (the screw-head face) left; rule
    15, third angle: the view of that end stands left, level with the axis."""
    assert drawing.PROFILE_ANGLE == pytest.approx(math.pi / 2.0)
    assert drawing.HEAD_X < drawing.BEARING_X
    assert drawing.BEARING_X - drawing.HEAD_X == pytest.approx(
        spec.THICKNESS * drawing._S
    )
    assert drawing.FACE_CENTER[1] == drawing.PROFILE_CENTER[1]
    assert drawing.FACE_CENTER[0] + drawing.OD_HALF < drawing.HEAD_X


Box = tuple[float, float, float, float]  # x0, x1, y0, y1 (sheet metres)


def _overlap(a: Box, b: Box) -> bool:
    return a[0] < b[1] and b[0] < a[1] and a[2] < b[3] and b[2] < a[3]


def _block(xy: tuple[float, float], half_width: float) -> Box:
    return (
        xy[0] - half_width,
        xy[0] + half_width,
        xy[1] - drawing.BLOCK_BELOW,
        xy[1] + drawing.BLOCK_ABOVE,
    )


def _sheet_boxes() -> dict[str, Box]:
    half = drawing.OD_HALF
    face, iso = drawing.FACE_CENTER, drawing.ISO_CENTER
    iso_half = half * 1.25
    return {
        "face view": (face[0] - half, face[0] + half, face[1] - half, face[1] + half),
        "profile": (
            drawing.HEAD_X,
            drawing.BEARING_X,
            drawing.PROFILE_BOTTOM,
            drawing.PROFILE_TOP,
        ),
        "isometric": (
            iso[0] - iso_half,
            iso[0] + iso_half,
            iso[1] - iso_half,
            iso[1] + iso_half,
        ),
        "bore": _block(drawing.FACE_KEEP["WasherBore"], drawing.BORE_BLOCK_HALF_WIDTH),
        "od": _block(drawing.OD_ON_PROFILE, drawing.OD_BLOCK_HALF_WIDTH),
        "thickness": _block(
            drawing.PROFILE_KEEP["WasherThick"], drawing.LENGTH_BLOCK_HALF_WIDTH
        ),
    }


def test_no_two_blocks_or_views_overlap_and_all_stand_on_the_sheet() -> None:
    """B landscape 0.4318 x 0.2794, border 0.0127; title block x >= 0.216
    below y 0.066."""
    boxes = _sheet_boxes()
    names = sorted(boxes)
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            assert not _overlap(boxes[a], boxes[b]), (a, b)
    title = (0.216, 0.4191, 0.0127, 0.066)
    for name, box in boxes.items():
        assert 0.0127 < box[0] and box[1] < 0.4191, name
        assert 0.0127 < box[2] and box[3] < 0.2667, name
        assert not _overlap(box, title), name


def test_each_dimension_line_reaches_its_block_without_crossing_another() -> None:
    """The OD's line runs between its extension lines right of the profile;
    the thickness's block stands outside its extension lines, under the OD's
    lower extension line."""
    boxes = _sheet_boxes()
    od_x = drawing.OD_ON_PROFILE[0]
    assert od_x > drawing.BEARING_X
    assert drawing.PROFILE_BOTTOM < drawing.OD_ON_PROFILE[1] < drawing.PROFILE_TOP
    for name, box in boxes.items():
        if name in ("od", "profile"):
            continue
        assert not (
            box[0] <= od_x <= box[1]
            and box[2] < drawing.PROFILE_TOP
            and drawing.PROFILE_BOTTOM < box[3]
        ), name
    thickness = boxes["thickness"]
    assert thickness[0] > drawing.BEARING_X
    assert thickness[3] < drawing.PROFILE_BOTTOM
    assert boxes["od"][2] > thickness[3]


@pytest.mark.parametrize(
    "recipe",
    [
        "build_dt_cylinder_gear_tl_cam_clamp_washer.py",
        "draw_dt_cylinder_gear_tl_cam_clamp_washer.py",
    ],
)
def test_every_direct_adapter_call_exists_and_binds(recipe: str) -> None:
    tree = _tree(SCRIPTS / recipe)
    calls = _adapter_calls(tree)
    assert calls, recipe
    assert not _missing(tree), sorted(_missing(tree))
    for call in calls:
        path, method = _adapter_methods()[call.func.attr]
        try:
            _signature(method).bind(
                call.func.value,
                *call.args,
                **{k.arg: k.value for k in call.keywords},
            )
        except TypeError as error:
            pytest.fail(f"{recipe}:{call.lineno}: {call.func.attr}: {error}")


def test_the_cli_takes_its_own_stem(monkeypatch) -> None:
    monkeypatch.setattr(sys, "argv", ["draw", spec.PART_NAME])
    assert drawing._parse_args().part == spec.PART_NAME
