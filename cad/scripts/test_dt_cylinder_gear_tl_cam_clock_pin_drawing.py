"""Offline contracts for the cam fixture's clock pin (MHA-DT-12-TL-02)."""

from __future__ import annotations

import ast
import math
import sys
from pathlib import Path

import pytest

import _buildgraph as bg
import _config
import build_dt_cylinder_gear_tl_cam_clock_pin as part
import draw_dt_cylinder_gear_tl_cam_clock_pin as drawing
import dt_cylinder_gear_tl_cam_clock_pin_spec as spec
from _drawing_contract import PRECISION_MIGRATED_DRAWINGS, model_toleranced_dimensions
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_types import DrawingLayout
from _machinist_review_mode import MachinistReviewMode
from _printed_tolerance import printed_band_mm
from test_pd_transgear_adapter_contract import (
    _adapter_calls,
    _adapter_methods,
    _missing,
    _signature,
    _tree,
)

INCH = 25.4
SCRIPTS = Path(__file__).resolve().parent
STEM = "dt_cylinder_gear_tl_cam_clock_pin"
DASHED = "dt-cylinder-gear-tl-cam-clock-pin"
CONFIG = SCRIPTS.parent / "config" / "parts" / f"{DASHED}.yaml"
OWN_FILES = (
    CONFIG,
    SCRIPTS / f"{STEM}_spec.py",
    SCRIPTS / f"build_{STEM}.py",
    SCRIPTS / f"draw_{STEM}.py",
)


def test_registry_row_is_made_inch_shop_tooling() -> None:
    row = _config.parts(DASHED)
    assert row["number"] == spec.NUMBER == "MHA-DT-12-TL-02"
    assert row["drawing_unit"] == spec.UNIT == "in"
    assert row["tolerance_class"] == "machined_block"
    assert int(row["quantity"]) == 1
    assert row["finish"] == "as machined"
    # One material: the MATERIAL cell holds one line.
    assert "\n" not in str(row["material"]) and "O1" in str(row["material"])
    assert "1/16" in str(row["material_specification"])
    # A made part (owner ruling 2026-11-30): no supplier, no fit class.
    for key in ("supplier", "supplier_skus", "stock_name", "fit_class"):
        assert key not in row, key
    assert spec.FIXTURE_NUMBER == "MHA-DT-12-TL-01"
    entry = DRAWINGS_BY_NAME[STEM]
    assert entry.artifact_stem == spec.PART_NAME == part.PART_NAME == DASHED
    assert entry.layout is DrawingLayout.LANDSCAPE
    assert entry.source_kind == "part"
    assert entry.script == Path(drawing.__file__).resolve()
    assert drawing.SLDDRW.as_posix().endswith(f"/slddrw/{DASHED}.SLDDRW")
    assert drawing.MACHINIST_REVIEW is MachinistReviewMode.ENFORCE
    assert f"draw_{STEM}.py" in PRECISION_MIGRATED_DRAWINGS
    assert bg.is_shop_fixture(STEM)
    for machine in bg.MACHINE_ASSEMBLIES:
        assert STEM not in bg.references_of(machine)


def test_no_bought_gauge_pin_remains() -> None:
    for path in OWN_FILES:
        text = path.read_text(encoding="utf-8")
        for stale in (
            "_mcmaster",
            "23065A503",
            "McMaster",
            "TL-VN-51",
            "tl-vn-",
            "tl_vn_",
        ):
            assert stale not in text, (path.name, stale)


def test_sizes_are_the_contract() -> None:
    assert spec.TIP_DIA == pytest.approx(0.0375 * INCH)
    assert spec.TIP_DIA_BAND_IN == (0.0010, -0.0010)
    assert spec.TIP_DIA_MIN == pytest.approx(0.0365 * INCH)
    assert spec.TIP_DIA_MAX == pytest.approx(0.0385 * INCH)
    assert spec.SHANK_LENGTH == pytest.approx(0.190 * INCH)
    assert spec.PIN_LENGTH == pytest.approx(0.280 * INCH)
    # The tip's length is modelled (overall less shoulder), not printed.
    assert spec.TIP_LENGTH == pytest.approx(0.090 * INCH)
    assert not hasattr(spec, "TIP_LENGTH_BAND")
    # Both printed lengths take the title block's .XXX row.
    assert (
        spec.PIN_LENGTH_BAND == spec.SHANK_LENGTH_BAND == printed_band_mm(3, unit="in")
    )
    assert spec.PIN_LENGTH_BAND == pytest.approx(0.005 * INCH)
    # Made to fit the .0615 ream, line to line in the model.
    assert spec.SHANK_DIA == pytest.approx(0.0615 * INCH)
    assert spec.TIP_DIA_MAX < spec.SHANK_DIA < spec.STOCK_DIA_MIN
    assert spec.V_PIN == pytest.approx(
        math.pi
        / 4.0
        * (spec.SHANK_DIA**2 * spec.SHANK_LENGTH + spec.TIP_DIA**2 * spec.TIP_LENGTH)
    )


def test_printed_places_bands_references_and_callouts_are_the_parts() -> None:
    assert spec.DRAWING_PRECISION_BY_NAME == {
        "TipDia": 4,
        "PinLength": 3,
        "ShankDia": 4,
        "ShankLength": 3,
    }
    assert set(spec.DRAWING_DIMENSIONS) == {"PinProfile"}
    # The tip's ±.0010 is the one model band; it rides the dimension.
    assert spec.TIP_DIA_TOLERANCE == pytest.approx(0.0010 * INCH)
    assert spec.MODEL_BANDS_MM == {("PinProfile", "TipDia"): spec.TIP_DIA_TOLERANCE}
    assert model_toleranced_dimensions(part) == {
        ("spec.PROFILE", "TipDia"): "spec.TIP_DIA_TOLERANCE"
    }
    # The shank prints REF with its made-to-fit callout, no band.
    assert spec.REFERENCE_DIMENSIONS == {"PinProfile": frozenset({"ShankDia"})}
    assert (spec.REFERENCE_PREFIX, spec.REFERENCE_SUFFIX) == ("(<MOD-DIAM>", ")")
    # The member made last names its mate (short form and name) and prints
    # the slip fit's acceptance (rule 4); owner ruling 2026-11-30, A: the
    # shank slides in with no shake and is bonded. The tip names the gear
    # whose notched tooth space it locates in, by the gear's own number.
    # Each callout is at most two word lines (rule 7, review r3).
    assert spec.FIXTURE_SHORT_FORM == "TL-01"
    assert (
        spec.GEAR_NUMBER == _config.parts("dt-cylinder-gear")["number"] == "MHA-DT-12"
    )
    assert spec.DIMENSION_CALLOUTS_BY_NAME == {
        "ShankDia": "SLIDES INTO TL-01 CAM\nFIXTURE BODY, NO SHAKE",
        "TipDia": "SETS MHA-DT-12 CAM PHASE\nIN THE NOTCHED TOOTH SPACE",
    }
    for text in spec.DIMENSION_CALLOUTS_BY_NAME.values():
        assert len(text.splitlines()) <= 2
    assert spec.SHANK_UNDER_REAMER == pytest.approx((0.0001 * INCH, 0.0003 * INCH))
    assert spec.DRAWING_NOTES == ""


def test_the_necessity_register_covers_every_tight_feature() -> None:
    """Rules 3, 4 and 5: the tip's band, the runout frame and the two
    three-place lengths each have an entry; the REF shank needs none."""
    from machinist_necessity import load_necessity

    entries = load_necessity(SCRIPTS.parent / "config", STEM)
    assert [(e.id, e.kind) for e in entries] == [
        ("N-01", "trace"),
        ("N-02", "trace"),
        ("N-03", "gap"),
    ]
    assert "Ø.0375 ±.0010" in entries[0].feature
    assert "runout .001" in entries[1].feature
    assert ".280" in entries[2].feature and ".190" in entries[2].feature


def test_the_tip_runs_true_to_the_shank() -> None:
    assert spec.SHANK_DATUM == "A"
    assert spec.GEOMETRIC_TOLERANCES_IN == {"tip circular runout to shank": ".001"}
    assert spec.TIP_RUNOUT_TIR == pytest.approx(0.001 * INCH)
    frames = [
        node
        for node in ast.walk(_tree(Path(drawing.__file__)))
        if isinstance(node, ast.Call)
        and getattr(node.func, "id", None) == "add_feature_control_frame"
    ]
    assert len(frames) == 1
    keywords = {k.arg: ast.unparse(k.value) for k in frames[0].keywords}
    assert keywords["characteristic"] == "'circular_runout'"
    assert keywords["tolerance"] == (
        "spec.GEOMETRIC_TOLERANCES_IN['tip circular runout to shank']"
    )
    assert keywords["datums"] == "(spec.SHANK_DATUM,)"
    datums = [
        node
        for node in ast.walk(_tree(Path(drawing.__file__)))
        if isinstance(node, ast.Call)
        and getattr(node.func, "id", None) == "add_datum_feature"
    ]
    assert len(datums) == 1


Box = tuple[float, float, float, float]  # x0, x1, y0, y1 (sheet metres)


def _overlap(a: Box, b: Box) -> bool:
    return a[0] < b[1] and b[0] < a[1] and a[2] < b[3] and b[2] < a[3]


def _text(xy: tuple[float, float], half_width: float, rows: int = 1) -> Box:
    """A text block centred on its keep point, rows ~5.6 mm apart."""
    return (
        xy[0] - half_width,
        xy[0] + half_width,
        xy[1] - 0.003 - 0.0056 * (rows - 1),
        xy[1] + 0.003,
    )


def _sheet_boxes() -> dict[str, Box]:
    keep = drawing.SIDE_KEEP
    iso_half = spec.PIN_LENGTH / 2.0 * drawing._S
    return {
        "side view": (
            drawing.SHANK_END_X,
            drawing.TIP_END_X,
            drawing.SIDE_CENTER[1] - drawing.SHANK_HALF,
            drawing.SIDE_CENTER[1] + drawing.SHANK_HALF,
        ),
        "isometric": (
            drawing.ISO_CENTER[0] - iso_half,
            drawing.ISO_CENTER[0] + iso_half,
            drawing.ISO_CENTER[1] - iso_half,
            drawing.ISO_CENTER[1] + iso_half,
        ),
        # (Ø.0615) over SLIDES INTO TL-01 CAM / FIXTURE BODY, NO SHAKE,
        # ~56 mm wide.
        "shank dia": _text(keep["ShankDia"], 0.028, rows=3),
        # Ø.0375±.0010 over SETS MHA-DT-12 CAM PHASE / IN THE NOTCHED TOOTH
        # SPACE, ~66 mm wide.
        "tip dia": _text(keep["TipDia"], 0.034, rows=3),
        "shank length": _text(keep["ShankLength"], 0.006),
        "overall length": _text(keep["PinLength"], 0.006),
        "datum A": (
            drawing.DATUM_A_SYMBOL[0] - 0.003,
            drawing.DATUM_A_SYMBOL[0] + 0.003,
            drawing.DATUM_A_SYMBOL[1] - 0.003,
            drawing.DATUM_A_SYMBOL[1] + 0.004,
        ),
        "runout frame": (
            drawing.RUNOUT_FRAME[0],
            drawing.RUNOUT_FRAME[0] + drawing.FRAME_WIDTH,
            drawing.RUNOUT_FRAME[1] - drawing.FRAME_HEIGHT,
            drawing.RUNOUT_FRAME[1],
        ),
    }


def test_the_side_view_reads_like_the_lathe() -> None:
    """Rule 11: the axis horizontal, the tip at the free (right) end."""
    assert drawing.SIDE_ANGLE == pytest.approx(-math.pi / 2.0)
    assert drawing.SHANK_END_X < drawing.SHOULDER_X < drawing.TIP_END_X
    assert drawing.TIP_END_X - drawing.SHANK_END_X == pytest.approx(
        spec.PIN_LENGTH * drawing._S
    )
    assert set(drawing.SIDE_KEEP) == set().union(*spec.DRAWING_DIMENSIONS.values())
    # Both lengths run from the shank's end: the shoulder in the row under
    # the view, the overall below it, each between its own extension lines.
    keep = drawing.SIDE_KEEP
    assert keep["PinLength"][1] < keep["ShankLength"][1]
    assert keep["ShankLength"][1] < drawing.SIDE_CENTER[1] - drawing.SHANK_HALF
    assert drawing.SHANK_END_X < keep["ShankLength"][0] < drawing.SHOULDER_X
    assert drawing.SHANK_END_X < keep["PinLength"][0] < drawing.TIP_END_X
    # Each Ø's callout block stands outside the lengths' extension lines,
    # beyond its own end of the pin.
    boxes = _sheet_boxes()
    assert boxes["shank dia"][1] < drawing.SHANK_END_X
    assert boxes["tip dia"][0] > drawing.TIP_END_X
    # Each Ø's value stands below its lower extension line, so its callout
    # rows hang clear of its dimension line and of every extension line.
    for name, half in (("ShankDia", drawing.SHANK_HALF), ("TipDia", drawing.TIP_HALF)):
        assert keep[name][1] < drawing.SIDE_CENTER[1] - half
    assert keep["ShankDia"][0] < drawing.SHANK_END_X
    assert keep["TipDia"][0] > drawing.TIP_END_X
    # Datum A lands on the shank, the frame's leader on the tip.
    assert drawing.SHANK_END_X < drawing.DATUM_A_PICK[0] < drawing.SHOULDER_X
    assert drawing.SHOULDER_X < drawing.RUNOUT_LANDING[0] < drawing.TIP_END_X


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


@pytest.mark.parametrize("recipe", [f"build_{STEM}.py", f"draw_{STEM}.py"])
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
