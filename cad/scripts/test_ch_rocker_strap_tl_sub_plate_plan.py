"""The sub-plate's spec mirrors agree with the strap plan and the shop record.

``ch_rocker_strap_tl_sub_plate_spec`` never reads a TOML (it is a COM-leaf
input); every plan or shop value it mirrors is held to its source here.
"""

from __future__ import annotations

import tomllib

import pytest

import _shop_equipment
import ch_rocker_strap_tl_sub_plate_spec as spec
from _paths import CAD_ROOT

PLAN = tomllib.loads(
    (CAD_ROOT / "process" / "ch_rocker_strap" / "plan.toml").read_text(encoding="utf-8")
)["parameters"]
SHOP = _shop_equipment.load()


def test_hub_and_clamp_stations_are_the_plans() -> None:
    assert spec.HUB_X == PLAN["hub_x_mm"] == spec.PLAN_HUB_X
    # The plan states the hub's distance toward the operator from Y0.
    assert -spec.HUB_Y == PLAN["hub_y_mm"] == spec.PLAN_HUB_Y
    assert spec.CLAMP_STATIONS == tuple(PLAN[f"clamp_{i}_x_mm"] for i in range(1, 5))


def test_notch_mirrors_are_the_plans_fence_notch() -> None:
    assert spec.PLAN_FENCE_NOTCH_INNER == PLAN["fence_notch_inner_mm"]
    assert spec.PLAN_FENCE_NOTCH_OUTER == PLAN["fence_notch_outer_mm"]
    assert spec.PLAN_FENCE_NOTCH_DEPTH == PLAN["fence_notch_depth_mm"]
    assert spec.NOTCH_FLOOR_Z == PLAN["fence_notch_floor_z_mm"]


def test_envelope_is_the_plans_plate() -> None:
    assert spec.LEFT_END_X == PLAN["plate_start_x_mm"]
    assert spec.PLATE_LENGTH == PLAN["plate_length_mm"]
    assert spec.PLATE_WIDTH == PLAN["plate_width_mm"]
    # The strap plan stacks Z on the plate's top height (.416 under Z0) and
    # holds the fence and end-stop tops to this plate's .074 +.005 limit.
    assert -spec.UNDERSIDE_Z == pytest.approx(PLAN["plate_top_height_mm"])
    assert spec.FENCE_HEIGHT_MAX == pytest.approx(PLAN["fence_height_mm"])
    assert spec.FENCE_HEIGHT_MAX == pytest.approx(PLAN["end_stop_height_mm"])
    assert spec.FENCE_WIDTH == PLAN["fence_width_mm"]


def test_counterbore_is_the_plans_hub_relief() -> None:
    assert PLAN["hub_relief_dia_mm"] <= spec.HUB_CBORE_DIA
    assert spec.HUB_CBORE_DEPTH == pytest.approx(PLAN["hub_relief_depth_mm"], abs=0.01)
    assert spec.PLAN_DRILL_TIP_Z == PLAN["drill_tip_z_mm"]
    assert spec.PLAN_REAM_TIP_Z == PLAN["ream_tip_z_mm"]
    assert spec.PLAN_RELIEF_FLOOR_CLEARANCE == PLAN["relief_floor_clearance_mm"]


def test_reference_reliefs_are_the_strap_plans() -> None:
    assert spec.PLAN_REF_DRILL_TIP_Z == PLAN["ref_drill_tip_z_mm"]
    assert spec.PLAN_X_STOP_TOLERANCE == PLAN["x_stop_tolerance_mm"]
    assert spec.PLAN_REF_HOLE_DIA_MAX == pytest.approx(
        PLAN["ref_drill_dia_mm"] + spec.REF_RELIEF_DIA_BAND[0]
    )
    # The plan charges the bond check with the relief at its largest and
    # shallowest: the most tape lost, the least depth under the drill.
    assert PLAN["ref_relief_dia_mm"] == pytest.approx(
        spec.REF_RELIEF_DIA + spec.REF_RELIEF_DIA_BAND[0]
    )
    assert PLAN["ref_relief_depth_mm"] == pytest.approx(spec.REF_RELIEF_DEPTH - spec.XXX)


def test_blank_chamfer_mirrors_are_the_plans() -> None:
    """Owner audit 2026-11-29 (inside-corner seats): the blank's chamfer and
    the deepest face cut that shortens it are the strap plan's."""
    assert spec.PLAN_BLANK_EDGE_CHAMFER_MIN == pytest.approx(
        PLAN["blank_edge_chamfer_min_in"] * 25.4
    )
    assert spec.PLAN_FACE_CUT_MAX == pytest.approx(
        PLAN["face_rough_doc_mm"] + PLAN["face_finish_doc_mm"]
    )
    assert spec.BLANK_EDGE_CHAMFER_LEFT_MIN - spec.FENCE_ROOT_R_MAX == pytest.approx(
        0.0105 * 25.4
    )


def test_shop_record_names_this_plate_and_its_clamps_pocket() -> None:
    fixtures = SHOP["fixtures"]
    plate = fixtures["strap-sub-plate"]
    assert plate["kind"] == "fixture_plate"
    # The record's name and sizes are corrected in the strap traveler's PR.
    clamp = fixtures["edge-clamps-low-profile"]
    assert clamp["slot_depth_mm"] == spec.POCKET_DEPTH == spec.CLAMP_B
    assert clamp["slot_width_mm"] == spec.CLAMP_C
    assert clamp["screw_from_work_edge_mm"] == spec.CLAMP_A
    # Owner ruling 2026-11-30 (#3730, option B): the pocket .002 over the
    # catalogue's C and the tap at 1.66, .010 past its A; the clamp's slot
    # takes the difference (asserted in the spec).
    assert spec.POCKET_NEAR_WALL_Y - spec.POCKET_BACK_WALL_Y == pytest.approx(
        clamp["slot_width_mm"] + 0.0508
    )
    assert spec.BLANK_EDGE_Y - spec.CLAMP_SCREW_Y == pytest.approx(
        clamp["screw_from_work_edge_mm"] + 0.254
    )
    assert clamp["min_clamp_height_mm"] == PLAN["clamp_height_mm"]


# Worst-case radial air between the strap's reamed hub hole (and its Setup-2
# reamer) and the sub-plate's relief counterbore wall (#3332): smallest
# counterbore (HUB_CBORE_DIA + HUB_CBORE_BAND[1]) less largest accepted strap
# hub hole (STRAP_HOLE_DIA_MAX), both radial, less TL-01's printed hub-hole
# position band (HUB_LOCATION_TOL * sqrt(2)) and the plan's x_stop_tolerance_mm.
# Check register: cad/config/checks/test-ch-rocker-strap-tl-sub-plate-plan.yaml.
HUB_CBORE_WALL_CLEARANCE_MIN = (
    (spec.HUB_CBORE_DIA + spec.HUB_CBORE_BAND[1]) / 2.0
    - (10.1854 / 2.0)  # ch_rocker_strap_tl_vn_hub_washer_spec.STRAP_HOLE_DIA_MAX
    - spec.HUB_LOCATION_TOL * (2.0**0.5)
    - PLAN["x_stop_tolerance_mm"]
)


def test_retired_tl02_and_tl01_hub_location_clear_counterbore_and_washer() -> None:
    """#3332 item 2: MHA-CH-13-TL-02 was retired (owner ruling 2026-11-30) and
    MHA-CH-13 prints ±.010 in edge bands from its hub hole (no .004 position
    zone). TL-01's .XXX (±.005) hub-hole location chains into (a) the outline
    washer clearance (ch_rocker_strap_tl_vn_hub_washer_spec.WORST_CLEARANCE)
    and (b) the Setup-2 relief counterbore radial clearance below."""
    import ch_rocker_strap_spec as strap
    import ch_rocker_strap_tl_vn_hub_washer_spec as washer

    assert not list((CAD_ROOT / "scripts").glob("*ch_rocker_strap_tl_hub_plug*"))
    assert not (CAD_ROOT / "config" / "parts" / "ch-rocker-strap-tl-hub-plug.yaml").exists()
    assert strap.TOP_EDGE_BAND == pytest.approx((0.254, -0.254))
    assert strap.BOTTOM_EDGE_BAND == pytest.approx((0.254, -0.254))
    assert washer.HUB_LOCATION_TOL == spec.HUB_LOCATION_TOL
    assert washer.WORST_CLEARANCE >= washer.ACCEPTED_WORST_CLEARANCE
    radial_air = (
        (spec.HUB_CBORE_DIA + spec.HUB_CBORE_BAND[1]) / 2.0
        - washer.STRAP_HOLE_DIA_MAX / 2.0
        - spec.HUB_LOCATION_TOL * (2.0**0.5)
        - PLAN["x_stop_tolerance_mm"]
    )
    assert radial_air == pytest.approx(HUB_CBORE_WALL_CLEARANCE_MIN, abs=1e-9)
    assert HUB_CBORE_WALL_CLEARANCE_MIN == pytest.approx(0.4507, abs=1e-4)
    assert HUB_CBORE_WALL_CLEARANCE_MIN > 0.0
