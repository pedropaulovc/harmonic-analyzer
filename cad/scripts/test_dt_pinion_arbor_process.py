"""The pinion arbor's traveler and hole programs agree with its model.

Both cross holes are drilled while the blank is still 5/8 bar, each in its
own clamping's overhang past the vise jaws, stationed from the faced head end
(the head crown's apex): the stations land on the drawing's, the drills end
under the bar in air, the length and the matched journal fit sit inside the
drawing's bands, and the bench's pin gauges and caliper readings too.
"""

from __future__ import annotations

import math
import re
import tomllib

import pytest

import _cam_programs
import _live_centre
import _process_plans
import export_features

STEM = "dt_pinion_arbor"
IN = 25.4


def _plan() -> dict:
    return tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))


def _features() -> dict:
    return export_features.requirement_manifest(STEM)


def _apex_to_rear(features: dict) -> float:
    f = features["features"]
    crown = f["head_crown"]
    return f["head_rear"]["plane"]["value"] - (
        crown["center"][2] - crown["radius_nominal"]
    )


def test_the_programs_drill_each_station_in_its_overhang_into_air():
    plan = _plan()
    p = plan["parameters"]
    features = _features()
    ctx = _cam_programs.load_recipe(STEM).context(
        features, plan, _process_plans.load_shop(), "arbor.step"
    )
    offset = _apex_to_rear(features)
    f = features["features"]
    cross = round(offset - f["cross_hole"]["station_nominal"], 3)
    pin = round(offset + f["pin_hole"]["station_nominal"], 3)
    centres = {
        program.split("@")[0]: k["centres"]
        for program, check, k in ctx["expect"]
        if check == "holes"
    }
    assert centres == {"dt-pinion-arbor-01-cross-hole": [[cross, 0.0]], "dt-pinion-arbor-02-pin-hole": [[pin, 0.0]]}
    bottoms = [k["z_bottom"] for _p, check, k in ctx["expect"] if check == "holes"]
    assert min(bottoms) < -p["bar_dia_mm"]
    assert offset - f["cross_hole"]["station"][0] < p["cross_jaw_left_mm"]
    assert offset + f["pin_hole"]["station"][1] < p["jaw_left_x_mm"]


def test_the_lathe_stations_match_the_model():
    p = _plan()["parameters"]
    features = _features()
    f = features["features"]
    assert p["head_rear_z_in"] * IN == pytest.approx(_apex_to_rear(features), abs=0.01)
    assert p["neck_end_z_in"] - p["head_rear_z_in"] == pytest.approx(
        f["neck"]["length_nominal"] / IN, abs=1e-4
    )
    crown = f["head_crown"]["radius_nominal"] / IN
    half = f["head"]["nominal_dia"] / IN / 2
    assert p["crown_height_in"] == pytest.approx(
        crown - math.sqrt(crown**2 - half**2), abs=1e-4
    )
    back = f["back_crown"]
    rim = back["rim_station_nominal"] / IN
    r = back["radius_nominal"] / IN
    shaft = f["shaft"]["nominal_dia"] / IN / 2
    assert p["back_crown_height_in"] == pytest.approx(
        r - math.sqrt(r**2 - shaft**2), abs=1e-4
    )
    assert p["overall_in"] == pytest.approx(
        p["head_rear_z_in"] + rim + p["back_crown_height_in"], abs=1e-4
    )
    assert p["overall_min_mm"] == pytest.approx(p["overall_min_in"] * IN, abs=1e-3)
    assert p["overall_max_mm"] == pytest.approx(p["overall_max_in"] * IN, abs=1e-3)


def test_the_journal_aim_gives_the_drawings_clearance_on_the_strap():
    # Owner ruling 2026-11-24, fit audit question 12: the journals are turned
    # to the measured strap bores, each aim its own strap's bore less the
    # clearance aim, never over journal_aim_in (the drum and collar pass it).
    p = _plan()["parameters"]
    f = _features()["features"]
    # The journals print no band (REF Ø, made to fit): the aim's cap stays
    # inside the spans' band, which the drum and collar pass.
    low, high = (v / IN for v in f["shaft"]["dia"])
    assert low <= p["journal_aim_in"] <= high
    clearance = [v / IN for v in f["front_journal"]["diametral_clearance"]]
    assert clearance[0] < p["journal_clearance_aim_in"] < clearance[1]
    # The largest strap bore for which Setup 7's whole acceptance window, A
    # down to .0004 under it, stays inside the loosest clearance at the
    # capped aim (Codjiflo 3547-7: at .3147 the window's foot ran .0034).
    window = 0.0004
    assert p["strap_bore_max_fit_in"] == pytest.approx(
        p["journal_aim_in"] + clearance[1] - window, abs=1e-4
    )
    plan_text = _process_plans.plan_path(STEM).read_text(encoding="utf-8")
    assert "Journals: each .001–.003 under its strap's SF or SB" in plan_text


def test_the_drum_slides_over_both_journals_or_its_front_end_is_opened():
    # Owner ruling 2026-11-25 (pinion arbor): "A: drum slides over both
    # journals; if no journal size fits both bores, open the drum's front end
    # to the journal +.001".
    import dt_alignment_pinion_spec as drum
    import dt_pinion_arbor_geometry as geometry
    import dt_pinion_arbor_spec as spec
    from _inch_wall_limits import WALL_TARGET_MM

    p = _plan()["parameters"]
    f = _features()["features"]
    clearance = [v / IN for v in f["front_journal"]["diametral_clearance"]]
    window = 0.0004
    slide = p["journal_drum_clearance_in"]
    # The journal's slide under the drum bore is the spans' under 5/16.
    assert slide == pytest.approx(-spec.SHAFT_DIA_BAND[0] / IN, abs=1e-6)
    # A journal fits both while its strap is at most this over the drum bore.
    assert p["strap_over_drum_max_in"] == pytest.approx(
        clearance[1] - window - slide, abs=1e-6
    )
    # The ream runs past the deepest seat and no deeper than the front land
    # can take: the reamed bore at the capped journal + .001.
    assert p["drum_front_ream_depth_in"] > spec.DRUM_FRONT_END_ON_JOURNAL_MAX / IN
    reamed = (p["journal_aim_in"] + p["drum_front_ream_over_in"]) * IN
    assert p["drum_front_ream_over_in"] == pytest.approx(0.001)
    wall = drum.STOCK_FORM.root_radius_min_mm - reamed / 2.0
    assert wall >= WALL_TARGET_MM
    land_min = geometry.SHAFT_DIA + geometry.BOND_LAND_DIA_BAND[1]
    assert reamed - land_min <= geometry.BOND_FIT_CLEARANCE[1]
    # The inspection's .3165 cap is the drilled top the bond already reads.
    assert geometry.DRUM_BORE_MAX / IN == pytest.approx(0.3165)
    # An O drill (.316, cutting to .320) would overrun LOCTITE 638's gap.
    assert (0.316 + 0.004) * IN - land_min > geometry.RETAINING_COMPOUND_MAX_GAP_MM
    plan_text = _process_plans.plan_path(STEM).read_text(encoding="utf-8")
    # Owner ruling 2026-11-30 (traveler review Q5 = A): the arbor's traveler
    # only measures its mates; the drum's own traveler opens it.
    assert "MHA-DT-01's traveler opens the drum's front end" in plan_text
    assert "the drum's front end is opened on its own traveler (MHA-DT-01)" in plan_text


def test_a_mate_opened_to_a_strap_stays_inside_its_own_drilled_band():
    # A strap past strap_bore_max_fit_in, or a back strap too large for the
    # drum, opens the MHA-DT-33 collar or the MHA-DT-01 drum with the
    # adjustable set to the strap's reading less mate_ream_under_strap_in:
    # that journal then takes its ideal aim (the reading less the clearance
    # aim) and still slides in the mate, never past the drilled top.
    import dt_alignment_pinion_spec as drum
    import dt_pinion_arbor_geometry as geometry

    p = _plan()["parameters"]
    assert p["drilled_bore_max_in"] == pytest.approx(geometry.DRUM_BORE_MAX / IN)
    assert p["mate_ream_under_strap_in"] == pytest.approx(
        p["journal_clearance_aim_in"] - p["journal_drum_clearance_in"], abs=1e-6
    )
    # A tight drum is opened inside its own 5/16 drilled band, over the
    # arbor's least drum bore, from each end to the middle.
    assert 0.3125 < p["drum_tight_ream_in"] < p["drilled_bore_max_in"]
    assert p["drum_tight_ream_in"] > p["drum_bore_min_fit_in"]
    assert p["drum_ream_reach_in"] * IN >= drum.FACE_WIDTH / 2
    # The cross hole's opened bore stays inside the callout's bond gap.
    low = geometry.CROSSROD_MIN_CLEARANCE / IN
    high = geometry.CROSSROD_MAX_CLEARANCE / IN
    assert low < p["cross_ream_over_rod_in"] < high


def test_the_bench_gauges_read_inside_the_drawings_bands():
    plan = _plan()
    p = plan["parameters"]
    f = _features()["features"]
    # Fit audit F15: the MHA-DT-VN-63 pin is the pin hole's gauge (it must
    # drive, not enter by hand); no gauge pin is bought for it.
    refs = {t["ref"] for t in plan["tools"]}
    assert not refs & {"gauge-pin-0625", "pin-gauges"}
    # The station reads over the 1/16 drill's shank.
    low, _high = (v / IN for v in f["pin_hole"]["dia"])
    assert p["pin_shank_in"] == pytest.approx(low, abs=1e-4)
    station = [v / IN for v in f["pin_hole"]["station"]]
    half = p["pin_shank_in"] / 2
    assert p["pin_far_side_min_in"] == pytest.approx(station[0] + half, abs=1e-4)
    assert p["pin_far_side_max_in"] == pytest.approx(station[1] + half, abs=1e-4)


def _crown_steps(plan: dict) -> list[tuple[float, float]]:
    """Setup 7's back-crown step table, (station Z, Ø) from the op's text."""
    text = next(
        op["instruction"]
        for setup in plan["setups"]
        for op in setup.get("operations", [])
        if "Step the SR.28 back crown" in op.get("instruction", "")
    )
    return [(float(z), float(d)) for z, d in re.findall(r"Z\+(\d*\.\d+) (?:from )?Ø(\d*\.\d+)", text)]


# The AR's 3/8 holder under a 60° TCMT (insert-tcmt-21-51-hfp): its body runs
# 3/8 toward the tailstock past the point, its trailing edge rising 30°.
AR_WIDTH_IN, AR_RISE_DEG = 3 / 8, 30.0


def test_the_back_end_passes_swap_to_the_dead_centre():
    """Setup 7's passes from the back end (Ops 520-540) against the live
    centre of record (fixtures.live-centre-mt3), its point in the back end's
    centre hole: the AR tool's body, rising behind its point at the shaft's
    least finished Ø, reaches the centre's nose, so Op 510 swaps to the dead
    centre. A smaller centre that clears it fails here: the swap is then no
    longer needed."""
    p = _plan()["parameters"]
    shaft_min = _features()["features"]["shaft"]["dia"][0] / IN
    room = _live_centre.load().tool_clearance_in(
        0.0, shaft_min / 2, AR_WIDTH_IN, AR_RISE_DEG, p["centre_mouth_in"]
    )
    assert room < 0.03


def test_the_back_crowns_last_step_needs_the_dead_centre():
    """The crown's steps (Op 690) close in on the centre hole: at the last,
    Ø.12, the AR tool's point stands beside the centre's point, and the live
    centre of record would leave it under .03, so the dead centre stays in to
    the end of Setup 7."""
    plan = _plan()
    p = plan["parameters"]
    steps = _crown_steps(plan)
    assert len(steps) == 5
    back_end = p["overall_in"] - p["head_rear_z_in"]  # the crown's apex from Z0
    z, dia = max(steps)
    room = _live_centre.load().tool_clearance_in(
        z - back_end, dia / 2, AR_WIDTH_IN, AR_RISE_DEG, p["centre_mouth_in"]
    )
    assert room < 0.03


def test_setup_7_steady_rest_and_follow_rest_geometry():
    """Setup 7 turns the Z+.41..1.00 stub with the steady rest at Z+4.0, turns
    the full-length shaft (Z+9.40..1.00) with a trailing follow rest (T <= .40
    behind the AR edge, never dropping off Z+1.00), and uses a leading follow
    rest (L <= .50) on mid-shaft skims and the Ø.28 relief once the shaft is
    uniform A; every lathe turning and facing op is screened by
    turning_deflection."""
    plan = _plan()
    p = plan["parameters"]
    f = _features()["features"]

    # Setup 7 stickout and centre_z bound worst-case blank length + .25 rear-face stickout.
    setup7 = plan["setups"][6]
    assert set(setup7["uses"]) >= {"steady-rest", "follow-rest", "live-centre", "dead-centre"}
    tool_refs = {t["id"]: t["ref"] for t in plan["tools"]}
    assert tool_refs["steady-rest"] == "steady-rest-pm-1127"
    assert tool_refs["follow-rest"] == "follow-rest-pm-1127"

    max_back_apex_mm = (p["overall_max_in"] - p["head_rear_min_in"]) * IN
    min_back_apex_mm = (p["overall_min_in"] - p["head_rear_max_in"]) * IN
    rear_face_stickout_mm = 0.25 * IN
    assert setup7["lathe_hold"]["stickout_mm"] >= max_back_apex_mm + rear_face_stickout_mm - 0.05

    # Stage 7a joint keeps the entire front journal inside Stage 7b (on the follow rest)
    # and leaves >= 2.5 in carriage clearance to the steady rest at Z+4.0.
    joint_mm = p["rest_joint_in"] * IN
    steady_mm = p["steady_rest_z_in"] * IN
    assert joint_mm < f["front_journal"]["station_nominal"]
    assert steady_mm - joint_mm >= 2.5 * IN

    # Stage 7b default trailing follower (Ops 520-540): far pad edge T <= .40 in behind tool,
    # engages inside even the shortest accepted blank's back end, and at Z+1.00 stays on the cut bar.
    sup7 = setup7["turning_support"]
    assert sup7["kind"] == "follower"
    assert sup7["side"] == "trailing"
    assert sup7["chuck_z_mm"] == pytest.approx(-rear_face_stickout_mm, abs=1e-3)
    assert sup7["centre_z_mm"] >= max_back_apex_mm - 1e-3
    trail_mm = sup7["offset_mm"] + sup7["pad_width_mm"] / 2
    assert trail_mm == pytest.approx(p["rest_trail_max_in"] * IN, abs=1e-3)
    assert sup7["engage_z_mm"] + trail_mm <= min_back_apex_mm

    # Walk all lathe ops: verify Stage 7a steady-rest overrides + shoulder alignment,
    # Stage 7b trailing minimum_diameter_mm, leading-mode clearance, Op 690 shallowest-first order,
    # and complete turning_deflection coverage across Setups 2, 3, 6 and 7.
    op_num = 0
    screened_ops: dict[int, dict] = {}
    unscreened_spindle_ops: dict[int, str] = {}
    for setup in plan["setups"]:
        for op in setup["operations"]:
            op_num += 10
            if setup.get("machine_kind") != "lathe":
                continue
            if op["cut_kind"] in {"longitudinal_turning", "facing"}:
                assert op.get("turning_cuts"), f"Op {op_num} missing turning_cuts"
                screened_ops[op_num] = op
            elif op.get("speed_kind") == "spindle":
                unscreened_spindle_ops[op_num] = op.get("tool", "")

    for stage7a_op in (430, 480, 490, 500):
        sup = screened_ops[stage7a_op]["turning_support"]
        assert sup["kind"] == "tailstock"
        assert sup["centre_z_mm"] == pytest.approx(steady_mm, abs=1e-3)

    # Stage 7a shoulder alignment: Op 430 clears above-neck Ø.420 to Z+.410; sub-Ø.420 cuts
    # (Ops 430, 480, 490) stop .010 short at Z+.420, matching Op 500's .010 facing step.
    neck_mm = f["neck"]["length_nominal"]
    assert screened_ops[430]["turning_cuts"][0]["end_z_mm"] == pytest.approx(neck_mm, abs=1e-3)
    for sub_neck_cut in (
        screened_ops[430]["turning_cuts"][1],
        screened_ops[480]["turning_cuts"][0],
        screened_ops[490]["turning_cuts"][0],
    ):
        assert sub_neck_cut["end_z_mm"] == pytest.approx(neck_mm + 0.01 * IN, abs=1e-3)
    assert screened_ops[500]["turning_cuts"][0]["max_axial_doc_mm"] == pytest.approx(
        0.01 * IN, abs=1e-3
    )

    # Ops 520-540 inherit trailing support and include the finished Stage 7a stub in minimum_diameter_mm.
    shaft_min_mm = f["shaft"]["dia"][0]
    for op_id in (520, 530, 540):
        assert "turning_support" not in screened_ops[op_id]
        for cut in screened_ops[op_id]["turning_cuts"]:
            assert cut["minimum_diameter_mm"] <= shaft_min_mm + 1e-4

    # Mid-shaft & back-crown leading-follower ops (570, 590, 620, 640, 650, 670, 690):
    # L <= .50 in, never crossing Z+1.00.
    lead_mm = p["rest_lead_max_in"] * IN
    for op_id in (570, 590, 620, 640, 650, 670, 690):
        sup = screened_ops[op_id]["turning_support"]
        assert sup["kind"] == "follower" and sup["side"] == "leading"
        assert sup["offset_mm"] + sup["pad_width_mm"] / 2 == pytest.approx(lead_mm, abs=1e-3)
        assert sup["disengage_z_mm"] - lead_mm >= joint_mm - 1e-3

    # Op 670 relief rework disengages its leading follower strictly clear of the Z+4.20 step-up.
    sup670 = screened_ops[670]["turning_support"]
    assert sup670["disengage_z_mm"] - lead_mm > f["bond_relief"]["station_nominal"] + 1.0

    # Op 690 back crown steps run shallowest-first (descending Z) and screen worst-case first-step depth.
    steps = _crown_steps(plan)
    assert [z for z, _ in steps] == sorted((z for z, _ in steps), reverse=True)
    first_step_max_mm = max_back_apex_mm - steps[0][0] * IN
    assert screened_ops[690]["turning_cuts"][0]["max_axial_doc_mm"] >= first_step_max_mm - 1e-3

    # Zero turning or facing spindle ops remain at cut_kind = "other": only centre-drilling
    # (Op 60) and lathe-file ops (Ops 360, 410, 700, 710, 740).
    assert unscreened_spindle_ops == {
        60: "centre-1",
        360: "lathe-file",
        410: "lathe-file",
        700: "lathe-file",
        710: "lathe-file",
        740: "lathe-file",
    }

