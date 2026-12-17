"""The rocker strap's CAM recipe agrees with its model, plan and sliver guards."""

from __future__ import annotations

import copy
import tomllib

import pytest

import _cam_programs
import _process_plans
import export_features

STEM = "ch_rocker_strap"
SHOP = _process_plans.load_shop()
PLAN = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))
RECIPE = _cam_programs.load_recipe(STEM)
FEATURES = export_features.requirement_manifest(STEM)


def test_release_program_contract_keeps_each_face_pass_in_its_own_file() -> None:
    """#4537: a flip is a file boundary, never an M0 inside a face program."""
    expected = (
        "ch-rocker-strap-01-face-1-rough",
        "ch-rocker-strap-02-face-2-rough",
        "ch-rocker-strap-03-face-1-finish",
        "ch-rocker-strap-04-face-2-finish",
        "ch-rocker-strap-05-hub",
        "ch-rocker-strap-06-outline",
    )
    assert tuple(name for name, _ops in RECIPE.PROGRAMS) == expected
    assert _cam_programs.program_names(STEM) == expected
    assert _cam_programs.program_name_findings(STEM, PLAN, expected) == []
    assert RECIPE.FACE_PASSES == (
        "face_1_rough",
        "face_2_rough",
        "face_1_finish",
        "face_2_finish",
    )
    assert all(len(sections) == 1 and len(sections[0]) == 1 for _name, sections in RECIPE.PROGRAMS[:4])


def _context(plan: dict | None = None) -> dict:
    return RECIPE.context(FEATURES, plan or PLAN, SHOP, "strap.step")


def test_front_sliver_splits_the_front_ligament_before_outline_rough() -> None:
    """#3938: under the hub outline_rough narrows the front waste to 1.58 mm
    (1.48 mm on a 1.496 bar), below sliver_width_min_mm (2.5 mm). front_sliver
    clears that span before outline_rough in conventional G3 passes (-X to +X),
    leaving two front-waste halves each >= 2.5 mm wide; Setup 3 brings the CA
    bead to 1/8 in inside the front edge and checks each half's bond area."""
    ctx = _context()
    ol = ctx["outline"]
    outline_prog = dict(RECIPE.PROGRAMS)["ch-rocker-strap-06-outline"]
    cut_ops = outline_prog[1]
    assert cut_ops.index("fence_sliver") < cut_ops.index("front_sliver") < cut_ops.index("outline_rough")

    front_lines = ol["sliver"]["front_gcode"]
    g3_lines = [line for line in front_lines if line.startswith("G3 ")]
    assert len(g3_lines) == len(ol["sliver"]["clearing"][-1]["levels"]) == 3
    # Clearing covers both fence notches plus the front sliver window.
    assert len(ol["sliver"]["clearing"]) == 3
    hub_x = PLAN["parameters"]["hub_x_mm"]
    front_clear = ol["sliver"]["clearing"][-1]
    assert front_clear["x"][0] < hub_x < front_clear["x"][1]
    # Cleared points include the front-waste ligament directly under the hub.
    assert any(abs(x - hub_x) < 1.0 and y < -36.5 for x, y in ol["sliver"]["cleared"])

    # Setup 3 CA bead reaches 1/8 inside the front edge, and the bond check
    # uses each remaining front-waste half rather than the unsplit strip.
    setup3 = next(s for s in PLAN["setups"] if s["id"] == "bond-plate-outline")
    ca_op = next(op for op in setup3["operations"] if op["id"] == "apply-ca-bead")
    ca_step = ca_op["steps"][0]["text"]
    assert "1/8 inside the front edge" in ca_step
    pieces = setup3["operations"][-1]["beam"]["bond"]["pieces"]
    front_piece = next(p for p in pieces if "front waste" in p["name"])
    assert front_piece["area_mm2"] == "{{process.front_waste_half_area_mm2}}"


@pytest.mark.parametrize(
    ("changes", "detail"),
    [
        ({"front_sliver_half_mm": 35.0}, "sliver_width_min_mm"),
        ({"front_waste_half_area_mm2": 900.0}, "front_waste_half_area_mm2"),
        (
            {"blank_length_min_in": 11.97, "blank_length_min_mm": 304.038},
            "sliver_width_min_mm",
        ),
        (
            {"blank_length_max_in": 12.15, "blank_length_max_mm": 308.61},
            "Tri Fly plunge",
        ),
    ],
)
def test_front_sliver_guards_refuse_thin_strip_or_stale_bond_area(
    changes: dict[str, float], detail: str
) -> None:
    plan = copy.deepcopy(PLAN)
    plan["parameters"].update(changes)
    with pytest.raises(ValueError, match=detail):
        _context(plan)


def test_setup_1_specifies_blank_length_band_above_sliver_floor() -> None:
    """#3936: Setup 1 enforces 11.99-12.06 in (12.00 +.06/-.01) so the right-end
    waste strip stays above sliver_width_min_mm (2.5 mm)."""
    p = PLAN["parameters"]
    assert p["blank_length_min_in"] == 11.99
    assert p["blank_length_max_in"] == 12.06
    saw_op = PLAN["setups"][0]["operations"][0]
    assert saw_op["gauge_checks"] == [
        {
            "gauge": "steel-rule-48",
            "band_mm": [
                "{{process.blank_length_min_mm}}",
                "{{process.blank_length_max_mm}}",
            ],
        }
    ]
