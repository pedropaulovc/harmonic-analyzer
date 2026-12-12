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
            ),
        ),
        "mg_wheel_bar": (
            _summary(
                "mg_wheel_bar",
                "MHA-MG-08",
                "hanger_pin_1",
                ref_locating=("station_ref", "height_ref"),
                mate_numbers=("MHA-PN-02",),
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
            ),
        ),
        "mg_wheel_bar": (
            _summary(
                "mg_wheel_bar",
                "MHA-MG-08",
                "hanger_pin_1",
                ref_locating=("station_ref", "height_ref"),
                mate_numbers=("MHA-PN-02",),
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


def test_polar_angle_locating_fields_are_classified() -> None:
    """angle_deg, angle_deg_ref, and angle_ref_deg are locating fields, not
    shadowed by the 'angle' non-locating prefix (while run_deg/angle stay non-locating)."""
    ref, tol = contract.classify_locating_fields(
        {
            "angle_deg": (45.0, ()),
            "angle_deg_ref": (90.0, ()),
            "angle_ref_deg": (135.0, ()),
            "angle": (30.0, ()),
            "run_deg": (10.0, ()),
            "run_ref_deg": (10.0, ()),
        }
    )
    assert tol == ("angle_deg",)
    assert ref == ("angle_deg_ref", "angle_ref_deg")


def test_second_cited_part_cannot_overwrite_confirmed_mutual_ref_violation() -> None:
    """When mate #1 forms a confirmed mutual double-REF pair, a second cited
    part with an unrelated toleranced hole must not wipe out the violation."""
    summaries = {
        "part_a": (
            _summary(
                "part_a",
                "MHA-AA-01",
                "pin_hole",
                ref_locating=("station_ref",),
                mate_numbers=("MHA-BB-01", "MHA-CC-01"),
            ),
        ),
        "part_b": (
            _summary(
                "part_b",
                "MHA-BB-01",
                "mate_pin_hole",
                ref_locating=("station_ref",),
                mate_numbers=("MHA-AA-01",),
            ),
        ),
        "part_c": (
            _summary(
                "part_c",
                "MHA-CC-01",
                "unrelated_hole",
                made_at=(),
                toleranced_locating=("station",),
            ),
        ),
    }
    violations, _ = contract.audit_match_drill_locating(
        summaries,
        number_to_stem={
            "MHA-AA-01": "part_a",
            "MHA-BB-01": "part_b",
            "MHA-CC-01": "part_c",
        },
    )
    assert {(v.stem, v.kind) for v in violations} == {
        ("part_a", contract.ViolationKind.DOUBLE_REF_MATCH_DRILL),
        ("part_b", contract.ViolationKind.DOUBLE_REF_MATCH_DRILL),
    }


def test_unrelated_toleranced_hole_does_not_mask_unlinked_double_ref() -> None:
    """If mate has an unlinked REF-only assembly hole plus an unrelated
    toleranced mounting hole, the mounting hole must not mask the double-REF."""
    summaries = {
        "part_a": (
            _summary(
                "part_a",
                "MHA-AA-01",
                "pin_hole",
                ref_locating=("station_ref",),
                mate_numbers=("MHA-BB-01",),
            ),
        ),
        "part_b": (
            _summary(
                "part_b",
                "MHA-BB-01",
                "mounting_hole",
                made_at=(),
                toleranced_locating=("station",),
                mate_numbers=(),
            ),
            _summary(
                "part_b",
                "MHA-BB-01",
                "pin_hole_b",
                ref_locating=("station_ref",),
                mate_numbers=(),
            ),
        ),
    }
    violations, _ = contract.audit_match_drill_locating(
        summaries,
        number_to_stem={"MHA-AA-01": "part_a", "MHA-BB-01": "part_b"},
    )
    by_stem = {v.stem: v.kind for v in violations}
    assert by_stem["part_a"] is contract.ViolationKind.DOUBLE_REF_MATCH_DRILL
    assert by_stem["part_b"] is contract.ViolationKind.UNOWNED_REF_LOCATION


def test_unrelated_other_part_hole_does_not_resolve_mate() -> None:
    """A toleranced hole on mate explicitly citing a third part must not count
    as locating authority for summary."""
    summaries = {
        "part_a": (
            _summary(
                "part_a",
                "MHA-AA-01",
                "pin_hole",
                ref_locating=("station_ref",),
                mate_numbers=("MHA-BB-01",),
            ),
        ),
        "part_b": (
            _summary(
                "part_b",
                "MHA-BB-01",
                "third_part_hole",
                made_at=(),
                toleranced_locating=("station",),
                mate_numbers=("MHA-ZZ-99",),
            ),
        ),
    }
    violations, verified = contract.audit_match_drill_locating(
        summaries,
        number_to_stem={"MHA-AA-01": "part_a", "MHA-BB-01": "part_b"},
    )
    assert verified == []
    assert len(violations) == 1
    assert violations[0].kind is contract.ViolationKind.MISSING_MATE_LOCATING_OWNER


def test_multi_feature_mate_checks_all_mutual_ref_elements_and_exact_pairing() -> None:
    """Every element of mutual_ref (including index >= 1) is checked against
    assembly_located_pairs, and an exact-name toleranced pilot hole on a
    multi-feature mate is not falsely shadowed by a second REF-only feature."""
    summaries = {
        "part_a": (
            _summary(
                "part_a",
                "MHA-AA-01",
                "joint_1",
                ref_locating=("station_ref",),
                mate_numbers=("MHA-BB-01",),
            ),
            _summary(
                "part_a",
                "MHA-AA-01",
                "joint_2",
                ref_locating=("station_ref",),
                mate_numbers=("MHA-BB-01",),
            ),
        ),
        "part_b": (
            _summary(
                "part_b",
                "MHA-BB-01",
                "joint_1",
                made_at=(),
                toleranced_locating=("station",),
                mate_numbers=("MHA-AA-01",),
            ),
            _summary(
                "part_b",
                "MHA-BB-01",
                "other_ref",
                ref_locating=("station_ref",),
                mate_numbers=("MHA-AA-01",),
            ),
            _summary(
                "part_b",
                "MHA-BB-01",
                "mate_joint_2",
                ref_locating=("station_ref",),
                mate_numbers=("MHA-AA-01",),
            ),
        ),
    }
    assembly_owned = frozenset(
        {
            frozenset({("part_a", "joint_2"), ("part_b", "mate_joint_2")}),
        }
    )
    violations, verified = contract.audit_match_drill_locating(
        summaries,
        number_to_stem={"MHA-AA-01": "part_a", "MHA-BB-01": "part_b"},
        assembly_located_pairs=assembly_owned,
    )
    # part_a.joint_1 resolves via part_b.joint_1 (toleranced),
    # part_a.joint_2 resolves via assembly_owned (matching mutual_ref[1] = mate_joint_2),
    # part_b.mate_joint_2 resolves via assembly_owned,
    # only part_b.other_ref remains an unowned double-REF violation!
    assert {("part_a", "joint_1", "part_b"), ("part_a", "joint_2", "assembly"), ("part_b", "mate_joint_2", "assembly")} <= set(verified)
    assert [(v.stem, v.feature, v.kind) for v in violations] == [
        ("part_b", "other_ref", contract.ViolationKind.DOUBLE_REF_MATCH_DRILL)
    ]


def test_machinist_review_prompts_cover_issue_3900_gaps() -> None:
    """Prompt, severity-contract, and guidelines guards from #3900 stay aligned."""
    scripts_dir = Path(__file__).resolve().parent
    prompts = scripts_dir / "prompts"
    guidelines = (scripts_dir.parent / "docs" / "drawing-guidelines.md").read_text(encoding="utf-8")
    part_prompt = (prompts / "machinist_review_part.md").read_text(encoding="utf-8")
    part_severity = (prompts / "machinist_review_part_severity.md").read_text(encoding="utf-8")
    assembly_prompt = (prompts / "machinist_review_assembly.md").read_text(encoding="utf-8")
    assembly_severity = (prompts / "machinist_review_assembly_severity.md").read_text(encoding="utf-8")

    # Part: shared contract across guidelines, Pass 1 detection prompt, and Pass 2 severity contract.
    for text in (guidelines, part_prompt, part_severity):
        assert "pilot/template" in text
        assert "REF" in text
    # Pass 1 must remain detection-only and must not ask for locating tolerances on REF sheets.
    assert "is a `missing` blocker" not in part_prompt
    assert "locating tolerance that protects that wall" not in part_prompt

    # Assembly: shared contract across guidelines, Pass 1 detection prompt, and Pass 2 severity contract.
    for text in (guidelines, assembly_prompt, assembly_severity):
        assert "bonded" in text
        assert "square" in text
        assert "cure" in text
    assert "squareness/pitch cure fixture" not in assembly_prompt
