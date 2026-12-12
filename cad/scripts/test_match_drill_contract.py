"""Offline cross-part contract tests for #3900 (double-REF match-drilled holes)."""

from __future__ import annotations

from pathlib import Path

import _match_drill_contract as contract


def _summary(
    stem: str,
    number: str,
    feature: str,
    *,
    kind: str = "hole",
    made_at: tuple[str, ...] = ("assembly",),
    ref_locating: tuple[str, ...] = (),
    toleranced_locating: tuple[str, ...] = (),
    mate_numbers: tuple[str, ...] = (),
    assembly_numbers: tuple[str, ...] = (),
) -> contract.FeatureSummary:
    return contract.FeatureSummary(
        stem=stem,
        number=number,
        feature=feature,
        kind=kind,
        made_at=made_at,
        ref_locating=ref_locating,
        toleranced_locating=toleranced_locating,
        mate_numbers=mate_numbers,
        assembly_numbers=assembly_numbers,
    )


def test_real_codebase_has_no_double_ref_match_drilled_pairs() -> None:
    """Every REF-only assembly-finished feature in the repo resolves to a toleranced owner."""
    _, number_to_stem = contract.part_number_map()
    summaries = contract.collect_declared_summaries()
    violations, verified = contract.audit_match_drill_locating(
        summaries, number_to_stem=number_to_stem
    )
    assert violations == [], "\n".join(v.detail for v in violations)

    # Non-vacuity: confirm the real known match-drill / transfer pairs were audited.
    checked = {(stem, feature, owner) for stem, feature, owner in verified}
    expected_pairs = {
        ("mg_wheel_bar", "hanger_pin_1", "pn_pen_hanger"),
        ("mg_wheel_bar", "hanger_pin_2", "pn_pen_hanger"),
        ("dt_cone_tip_block", "dowel_hole", "dt_cone_swing_platform"),
        ("dt_crankshaft", "cross_hole", "dt_crank_hub"),
        ("fr_rocker_arm_support", "seat_west", "ch_pivot_bracket"),
        ("ms_stop_block", "plate_tap_1", "ms_stop_plate"),
        ("pd_support_bar", "hook_tap_1", "pd_latch_hook"),
        ("pd_transgear_arm", "plate_taps", "pd_transgear_arm_plate"),
    }
    missing = expected_pairs - checked
    assert not missing, f"expected real pairs were not audited: {sorted(missing)}"


def test_synthetic_double_ref_match_drill_pair_is_caught() -> None:
    """Reproduces PR #3871 / #3900: both pn_pen_hanger and mg_wheel_bar REF-only."""
    summaries = {
        "pn_pen_hanger": (
            _summary(
                "pn_pen_hanger",
                "MHA-PN-02",
                "pin_hole_1",
                ref_locating=("x_from_corner_ref", "drop_ref"),
                mate_numbers=("MHA-MG-08",),
                assembly_numbers=("MHA-PN-00",),
            ),
        ),
        "mg_wheel_bar": (
            _summary(
                "mg_wheel_bar",
                "MHA-MG-08",
                "hanger_pin_1",
                ref_locating=("station_ref", "height_ref"),
                mate_numbers=("MHA-PN-02",),
                assembly_numbers=("MHA-PN-00",),
            ),
        ),
    }
    violations, verified = contract.audit_match_drill_locating(
        summaries,
        number_to_stem={"MHA-PN-02": "pn_pen_hanger", "MHA-MG-08": "mg_wheel_bar"},
    )
    assert verified == []
    assert len(violations) == 2
    assert all(v.kind is contract.ViolationKind.DOUBLE_REF_MATCH_DRILL for v in violations)
    assert {(v.stem, v.mate_stem) for v in violations} == {
        ("mg_wheel_bar", "pn_pen_hanger"),
        ("pn_pen_hanger", "mg_wheel_bar"),
    }


def test_synthetic_double_ref_pair_passes_when_owning_assembly_locates_it() -> None:
    """If the owning assembly supplies toleranced locating dims, the pair passes."""
    summaries = {
        "pn_pen_hanger": (
            _summary(
                "pn_pen_hanger",
                "MHA-PN-02",
                "pin_hole_1",
                ref_locating=("x_from_corner_ref", "drop_ref"),
                mate_numbers=("MHA-MG-08",),
                assembly_numbers=("MHA-PN-00",),
            ),
        ),
        "mg_wheel_bar": (
            _summary(
                "mg_wheel_bar",
                "MHA-MG-08",
                "hanger_pin_1",
                ref_locating=("station_ref", "height_ref"),
                mate_numbers=("MHA-PN-02",),
                assembly_numbers=("MHA-PN-00",),
            ),
        ),
    }
    assembly_owned = frozenset(
        {
            frozenset(
                {("pn_pen_hanger", "pin_hole_1"), ("mg_wheel_bar", "hanger_pin_1")}
            )
        }
    )
    violations, verified = contract.audit_match_drill_locating(
        summaries,
        number_to_stem={"MHA-PN-02": "pn_pen_hanger", "MHA-MG-08": "mg_wheel_bar"},
        assembly_located_pairs=assembly_owned,
    )
    assert violations == []
    assert len(verified) == 2
    assert all(owner == "assembly" for _stem, _feat, owner in verified)


def test_synthetic_unowned_ref_location_without_named_mate_is_caught() -> None:
    summaries = {
        "orphan_part": (
            _summary(
                "orphan_part",
                "MHA-XX-01",
                "pin_hole",
                ref_locating=("station_ref",),
                mate_numbers=(),
            ),
        ),
    }
    violations, _ = contract.audit_match_drill_locating(
        summaries, number_to_stem={"MHA-XX-01": "orphan_part"}
    )
    assert len(violations) == 1
    assert violations[0].kind is contract.ViolationKind.UNOWNED_REF_LOCATION


def test_machinist_review_prompts_cover_issue_3900_gaps() -> None:
    """Prompt guards from #3900 stay wired in part and assembly review templates."""
    prompts = Path(__file__).resolve().parent / "prompts"
    part_prompt = (prompts / "machinist_review_part.md").read_text(encoding="utf-8")
    assembly_prompt = (prompts / "machinist_review_assembly.md").read_text(encoding="utf-8")

    assert "pilot/template" in part_prompt
    assert "WALL .XXX MIN" in part_prompt
    assert "REF" in part_prompt
    assert "bonded" in assembly_prompt and "pin" in assembly_prompt
    assert "Rule 4 / Rule 23" in assembly_prompt
    assert "squareness/pitch cure fixture" in assembly_prompt
