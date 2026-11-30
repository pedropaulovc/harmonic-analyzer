"""Offline contracts for the transgear disc hub (MHA-PD-17) and its drawing."""

from __future__ import annotations

import importlib.util
import itertools
import math
from pathlib import Path
import re

import pytest

import _config
from _drawing_contract import PRECISION_MIGRATED_DRAWINGS, model_toleranced_dimensions
import _drawing_edges
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_types import DRAWING_TEMPLATES
from _layout_geometry import Box, estimate_text_box
import _printed_tolerance
import build_pd_transgear_disc_hub as part
import draw_pd_transgear_disc_hub as drawing
from pd_cluster_stack_band import FIT_LENGTH_BAND_IN, STACK_NAME
import pd_transgear_disc_hub_geometry as joint
import pd_transgear_disc_hub_spec as spec
import transgear_cluster_fit as cluster_fit

WALL_FLOOR = 0.060 * 25.4  # the .060 in wall floor
WALL_TARGET = 0.080 * 25.4  # the .080 in wall target
DRILL_PLUS = _printed_tolerance.drilled_oversize_mm(unit="in")
IN = 25.4


def _row(places: int) -> float:
    """The ± the inch title block prints for a dimension shown at ``places``."""
    return _printed_tolerance.printed_band_mm(places, unit="in")


def _places(name: str) -> int:
    return spec.DRAWING_PRECISION_BY_NAME[name]


_VIEWS = (drawing.END_KEEP, drawing.SIDE_KEEP, drawing.VIEW_A_KEEP)


def test_required_drawing_paths() -> None:
    assert drawing.SLDDRW.as_posix().endswith("/slddrw/pd-transgear-disc-hub.SLDDRW")
    assert drawing.PDF.as_posix().endswith("/pdf/pd-transgear-disc-hub.pdf")
    assert (
        DRAWINGS_BY_NAME["pd_transgear_disc_hub"].script
        == Path(drawing.__file__).resolve()
    )
    assert Path(drawing.__file__).name in PRECISION_MIGRATED_DRAWINGS


def test_every_marked_dimension_has_one_view_and_model_places() -> None:
    marked = set().union(*spec.DRAWING_DIMENSIONS.values())
    assert set().union(*map(set, _VIEWS)) == marked
    for a, b in itertools.combinations(_VIEWS, 2):
        assert not set(a) & set(b)
    assert set(spec.DRAWING_PRECISION_BY_NAME) == marked
    # Each callout rides a dimension the sheet keeps.
    assert set(drawing.DIMENSION_CALLOUTS_BELOW) <= marked
    assert set(drawing.DIMENSION_CALLOUTS_ABOVE) <= marked
    # Each view proves only the places of what it keeps, and together they
    # prove every marked dimension's.
    proofs = [drawing._precision_of(keep) for keep in _VIEWS]
    for a, b in itertools.combinations(proofs, 2):
        assert not set(a) & set(b)
    assert {k: v for proof in proofs for k, v in proof.items()} == (
        spec.DRAWING_PRECISION_BY_NAME
    )
    # The radial holes' station lives on the one hidden reference sketch;
    # VIEW A prints the tap's own station, driven by the same global.
    assert spec.REFERENCE_SKETCHES == ("SetScrewReference",)
    assert spec.DRAWING_DIMENSIONS["SetScrewReference"] == {"SetScrewStation"}
    assert spec.DRAWING_DIMENSIONS["SetScrewTapProfile"] == {
        "SetScrewTapDia",
        "SetScrewTapStation",
    }


def test_the_sheet_prints_the_stepped_profile_and_never_the_hub_body() -> None:
    """Owner ruling 2026-11-29 (#3902, H2): the turned hub is a Ø.84 x .060
    flange, a Ø.54 base step to .21 from the flange's rear face and a Ø.44
    body to the hub front face, on a Ø.477 REF spigot .144 long.  The
    overall (spigot end to hub front) is a +/-.001 term of the disc cluster
    stack, .539 at 3 places; the hub body is the remainder and is not
    printed.  The radial holes' station prints at .XXX from the flange's
    rear face, the tap's drill at four places in VIEW A."""
    diameters = {
        "FlangeDia",
        "StepDia",
        "HubDia",
        "SpigotDia",
        "BoreDia",
        "BoltCircleDia",
        "ScrewHoleDia",
        "OilHoleDia",
        "SetScrewTapDia",
    }
    lengths = set(spec.DRAWING_PRECISION_BY_NAME) - diameters
    assert lengths == {
        "HubLength",
        "FlangeThick",
        "StepLength",
        "SpigotLength",
        "SetScrewStation",
        "SetScrewTapStation",
    }
    assert spec.REFERENCE_DIMENSIONS == frozenset({"SpigotDia"})
    assert {"HubLength", "SpigotLength", "StepLength", "SetScrewStation"} < set(
        drawing.SIDE_KEEP
    )
    assert set(drawing.VIEW_A_KEEP) == {"SetScrewTapDia", "SetScrewTapStation"}
    assert spec.HUB_LENGTH == cluster_fit.HUB_LENGTH == pytest.approx(0.539 * IN)
    assert _places("HubLength") == cluster_fit.LENGTH_PLACES == 3
    assert spec.FLANGE_THICK == pytest.approx(0.060 * IN) and _places("FlangeThick") == 3
    assert spec.SPIGOT_LENGTH == pytest.approx(0.144 * IN) and _places("SpigotLength") == 3
    assert spec.STEP_LENGTH == pytest.approx(0.21 * IN) and _places("StepLength") == 2
    assert spec.STEP_FRONT_Z == -spec.STEP_LENGTH
    # The bore prints the .3135 reamer's size; the sleeve's boss is turned to it.
    assert spec.BORE_DIA == pytest.approx(0.3135 * IN) and _places("BoreDia") == 4
    assert spec.DRAWING_DIMENSIONS["BoreProfile"] == {"BoreDia"}
    assert spec.HUB_DIA == pytest.approx(0.44 * IN) and _places("HubDia") == 2
    assert spec.STEP_DIA == pytest.approx(0.54 * IN) and _places("StepDia") == 2
    assert spec.SPIGOT_DIA == pytest.approx(0.477 * IN) and _places("SpigotDia") == 3
    assert spec.FLANGE_DIA == pytest.approx(0.84 * IN) and _places("FlangeDia") == 2
    assert spec.HUB_DIA < spec.STEP_DIA < spec.FLANGE_DIA
    assert joint.BOLT_CIRCLE_DIA == pytest.approx(0.70 * IN)
    assert joint.BOLT_CIRCLE_PLACES == _places("BoltCircleDia") == 2
    assert spec.HUB_BODY_LENGTH == pytest.approx(0.185 * IN)
    assert spec.HUB_FRONT_Z == pytest.approx(-0.395 * IN)
    assert spec.SET_SCREW_STATION == pytest.approx(0.135 * IN)
    assert _places("SetScrewStation") == spec.SET_SCREW_STATION_PLACES == 3
    assert _places("SetScrewTapStation") == spec.SET_SCREW_STATION_PLACES
    assert spec.SET_SCREW_Z == -spec.SET_SCREW_STATION
    assert spec.SET_SCREW_TAP_DRILL_DIA == pytest.approx(3.0 / 64.0 * IN, abs=1e-3)
    assert _places("SetScrewTapDia") == spec.SET_SCREW_TAP_PLACES == 4
    assert _places("OilHoleDia") == 3


def test_the_overall_and_the_spigot_are_terms_of_the_disc_cluster_stack() -> None:
    """#2124: the overall sets the recess, so it prints +/-.001 natively,
    named on the stack.  The spigot's length, the stack's other term on this
    sheet, prints at the title block's .XXX row with no band of its own
    (delegated ruling D21, 2026-11-25), and links the stack's note: its
    third place is the collar air's (rule 3), below."""
    assert spec.HUB_LENGTH_BAND == cluster_fit.LENGTH_BAND == FIT_LENGTH_BAND_IN
    title_block = _row(_places("SpigotLength"))
    assert title_block == pytest.approx(0.005 * IN)
    assert joint.SPIGOT_LENGTH_BAND == spec.SPIGOT_LENGTH_BAND == title_block
    assert cluster_fit.SP == ("MHA-PD-17 spigot length", spec.SPIGOT_LENGTH, title_block)
    assert (spec.HUB_LENGTH_MIN, spec.HUB_LENGTH_MAX) == pytest.approx(
        (spec.HUB_LENGTH - FIT_LENGTH_BAND_IN, spec.HUB_LENGTH + FIT_LENGTH_BAND_IN)
    )
    assert (spec.SPIGOT_LENGTH_MIN, spec.SPIGOT_LENGTH_MAX) == pytest.approx(
        (spec.SPIGOT_LENGTH - title_block, spec.SPIGOT_LENGTH + title_block)
    )
    assert "HubLength" not in spec.REFERENCE_DIMENSIONS
    assert "SpigotLength" not in spec.REFERENCE_DIMENSIONS
    callouts = drawing.DIMENSION_CALLOUTS_BELOW
    assert callouts["HubLength"] == callouts["SpigotLength"] == (
        f"SEE NOTE {spec.STACK_NOTE}"
    )
    assert "SpigotLength" not in drawing.DIMENSION_CALLOUTS_ABOVE
    assert "SpigotLength" not in drawing._PLUS_MINUS
    assert STACK_NAME in spec.STACK_TEXT
    # The note the third place points to names both parts of the air.
    assert spec.COLLAR_NUMBER in spec.STACK_TEXT and spec.DISC_NUMBER in spec.STACK_TEXT


def test_the_spigot_length_third_place_holds_the_collar_air(monkeypatch) -> None:
    """Rule 3: a three-place length with no band needs a function.  At the
    title block's .XXX row the statistical collar air
    (pd_cluster_air.COLLAR_AIR, its 'MHA-PD-17 spigot length' term the band
    itself) clears its floor; at the .XX row it closes under it, and the
    check that guards it (pd_cluster_air.require_air, run by the paper-drive
    assembly's spec) refuses that stack."""
    import build_pd_paper_drive_assembly as assembly
    import pd_cluster_air as air

    label = cluster_fit.SP[0]
    assert air.COLLAR_AIR.terms[label] == pytest.approx(_row(3))
    assert air.COLLAR_AIR.statistical_mm == pytest.approx(0.1391, abs=5e-5)
    assert air.COLLAR_AIR.statistical_mm >= air.COLLAR_AIR_MIN == pytest.approx(0.1016)
    assert assembly.CLUSTER_AIRS["method"] == "statistical"
    assert assembly.CLUSTER_AIRS["collar_air"] == pytest.approx(
        air.COLLAR_AIR.statistical_mm
    )
    two_place = air.AirStack(
        air.COLLAR_AIR.name,
        air.COLLAR_AIR.nominal_mm,
        {**air.COLLAR_AIR.terms, label: _row(2)},
        air.COLLAR_AIR_MIN,
    )
    assert two_place.statistical_mm == pytest.approx(0.0344, abs=5e-5)
    assert two_place.statistical_mm < air.COLLAR_AIR_MIN
    # Negative control: the guard refuses the .XX stack.
    monkeypatch.setattr(air, "COLLAR_AIR", two_place)
    with pytest.raises(AssertionError, match="collar to MHA-PD-06 disc air"):
        air.require_air(assembly.PLATEN_AIR)


def test_only_the_overall_carries_a_model_band() -> None:
    """Every other size is governed by its printed places and the holes by
    the title block's DRILLED HOLES row.  The reamed bore prints its
    reamer's size and no band (rule 4, fit audit 2026-11-23): its mate is
    its gauge.  The spigot, made to the disc's bore, prints REF with no band;
    its length, the step's and the station take the title block's rows."""
    assert model_toleranced_dimensions(part) == {
        ("HubProfile", "HubLength"): "HUB_LENGTH_BAND",
    }
    assert not hasattr(part, "SPIGOT_LENGTH_BAND")
    assert not hasattr(spec, "SPIGOT_DIA_DEVIATIONS")
    assert not hasattr(spec, "BORE_DEVIATIONS") and not hasattr(part, "BORE_DEVIATIONS")


def _printed_limits(build, spec_module, feature: str, name: str, nominal: float):
    """(least, greatest) size the sheet prints: the model band the build
    applies, else the title block's row for the dimension's places."""
    expr = model_toleranced_dimensions(build).get((feature, name))
    if expr is None:
        row = _row(spec_module.DRAWING_PRECISION_BY_NAME[name])
        return nominal - row, nominal + row
    lower, upper = getattr(build, expr.lstrip("*"))
    return nominal + lower, nominal + upper


def test_the_round_bore_is_reamed_and_the_sleeve_boss_made_to_it() -> None:
    """#2409: the bore is plain round and reamed through.  Fit audit
    2026-11-23 (rule 4, made to fit): it prints the .3135 reamer's size and
    no band, and the sleeve's boss prints REF and is turned last to it, so
    neither sheet prints limits; the specs keep analysis bands whose
    clearance (never a bind, .0010 at most) the stacks consume.  The callout
    links the fit's note and ends on the least finished wall over it (rule
    20); the note names the mate, the acceptance by that mate and what the
    fit protects (the necessity answer, six words at most, no dimension in
    it)."""
    import build_pd_transgear_feed_pinion as sleeve_part
    import pd_transgear_feed_pinion_spec as sleeve

    assert spec.BORE_DIA == pytest.approx(sleeve.BOSS_DIA + max(sleeve.BOSS_DIA_BAND))
    assert spec.BORE_BAND == pytest.approx((0.0005 * IN, 0.0))  # analysis: +.0005/0
    assert part.BORE_DIA == drawing.BORE_DIA == spec.BORE_DIA
    assert part.BORE_R == pytest.approx(0.3135 * IN / 2.0)
    # One round cut through the whole part: no flat, no second bore.
    assert part.V_BORE == pytest.approx(math.pi * part.BORE_R**2 * spec.HUB_LENGTH)
    for name in ("FLAT_TO_AXIS", "FLAT_CLEARANCE"):
        assert not hasattr(spec, name)

    # Neither build applies a band to the pair.
    assert ("BoreProfile", "BoreDia") not in model_toleranced_dimensions(part)
    assert ("SleeveProfile", "BossDia") not in model_toleranced_dimensions(sleeve_part)
    bore = (spec.BORE_DIA + spec.BORE_BAND[1], spec.BORE_DIA + spec.BORE_BAND[0])
    boss = (
        sleeve.BOSS_DIA + min(sleeve.BOSS_DIA_BAND),
        sleeve.BOSS_DIA + max(sleeve.BOSS_DIA_BAND),
    )
    assert bore == pytest.approx((0.3135 * IN, 0.3140 * IN))
    round_fit = (bore[0] - boss[1], bore[1] - boss[0])
    assert round_fit[0] >= -1e-9
    assert round_fit == pytest.approx(spec.BOSS_CLEARANCE_LIMITS, abs=1e-6)
    assert round_fit == pytest.approx((0.0, 0.0010 * IN), abs=1e-6)
    assert spec.BOSS_CLEARANCE == spec.BOSS_CLEARANCE_LIMITS[1]
    callout = drawing.DIMENSION_CALLOUTS_BELOW["BoreDia"].splitlines()
    assert callout == [
        "REAM THRU",
        spec.BORE_MOUTH_CHAMFER_TEXT,
        f"SEE NOTE {spec.BORE_NOTE}",
        spec.BORE_WALL_TEXT,
    ]
    # Owner audit 2026-11-29 (inside-corner seats): both mouths' least
    # chamfer covers the MHA-PD-10 boss's root, the hub sliding on with no
    # radial clearance to spare.
    assert spec.BORE_MOUTH_CHAMFER_TEXT == "2X .006 MIN X 45\u00b0"
    assert min(spec.BORE_MOUTH_CHAMFER_LIMITS) >= sleeve.BOSS_ROOT_RADIUS_MAX
    assert max(spec.BORE_MOUTH_CHAMFER_LIMITS) == pytest.approx(spec.EDGE_BREAK_MAX)
    # Owner ruling 2026-11-24: the reason is the registry's, not the sheet's.
    assert spec.BORE_NOTE_TEXT == f"{spec.SLEEVE_NUMBER} IS TURNED TO THIS BORE."
    assert not re.search(r"\.\d", spec.BORE_NOTE_TEXT)
    assert f"{spec.BORE_NOTE}. {spec.BORE_NOTE_TEXT}" in drawing.NOTES_TEXT


def test_a_looser_boss_fit_closes_the_collar_air() -> None:
    """The necessity answer the bore prints, derived: the hub's rock on the
    boss is the collar air's largest clearance term, and .002 more diametral
    clearance (rule 4's test) closes the air under its floor."""
    import pd_cluster_air as air

    terms = dict(air.COLLAR_AIR.terms)
    label = "hub rock on the sleeve boss"
    assert terms[label] == pytest.approx(
        spec.BOSS_CLEARANCE / spec.ROUND_ENGAGEMENT_MIN * air.DISC_TILT_LEVER
    )
    assert air.COLLAR_AIR.air_mm("statistical") >= air.COLLAR_AIR_MIN
    looser = (spec.BOSS_CLEARANCE + 0.002 * IN) / spec.ROUND_ENGAGEMENT_MIN
    terms[label] = looser * air.DISC_TILT_LEVER
    loose = air.AirStack("looser boss", air.COLLAR_AIR.nominal_mm, terms, air.COLLAR_AIR_MIN)
    assert loose.air_mm("statistical") < air.COLLAR_AIR_MIN


def test_boss_round_engagement_follows_the_live_sleeve() -> None:
    """The retained axial stack keeps the finite cutter end behind the
    locating round.  The spigot seats on the step; the engagement still
    allows it to slide forward off the step by up to the whole end float, its
    front face then past the nose."""
    sleeve = spec.SLEEVE
    slide = cluster_fit.END_FLOAT_RANGE[1]
    teeth = (
        sleeve.FACE_WIDTH - sleeve.FACE_WIDTH_BAND,
        sleeve.FACE_WIDTH + sleeve.FACE_WIDTH_BAND,
    )
    sleeve_min = sleeve.OVERALL_LENGTH - sleeve.OVERALL_LENGTH_BAND
    hub_min = spec.HUB_LENGTH - FIT_LENGTH_BAND_IN
    # Seated: hub front face to the boss's first full round; slid forward:
    # the nose to the first full round behind the slid spigot.  Each exposed
    # end of the contact loses the title block's edge break.
    brk = 0.010 * IN
    engagement = min(
        *(
            tooth + hub_min - brk - max(tooth + brk, sleeve.CUTTER_RUNOUT_END_WORST)
            for tooth in teeth
        ),
        sleeve_min - brk - max(teeth[1] + slide + brk, sleeve.CUTTER_RUNOUT_END_WORST),
    )
    assert spec.ROUND_ENGAGEMENT_MIN == pytest.approx(engagement)
    assert engagement > 0.0


def _sag(radius: float, half_width: float) -> float:
    return radius - math.sqrt(radius * radius - half_width * half_width)


def _set_screw_engagement(step_dia: float) -> float:
    """Full-thread engagement (mm) of MHA-PD-VN-73 in a base step of
    ``step_dia``, recomputed: the step's full thread over the bore (each at
    its printed worst, less both rounds' sag across the major and the
    one-pitch entry chamfer) overlapped with the screw's own full thread,
    its cup on the flat at either limit, at either length limit."""
    screw = spec.SET_SCREW
    sleeve = spec.SLEEVE
    half = screw.MAJOR_DIA / 2.0
    step_r = (step_dia - _row(_places("StepDia"))) / 2.0
    bore_r = (spec.BORE_DIA + spec.BORE_BAND[0]) / 2.0
    full = step_r - bore_r - _sag(step_r, half) - _sag(bore_r, half) - screw.PITCH
    inner = bore_r + _sag(bore_r, half)
    outer = inner + full
    flats = (
        sleeve.FLAT_TO_AXIS + sleeve.FLAT_TO_AXIS_BAND[1],
        sleeve.FLAT_TO_AXIS + sleeve.FLAT_TO_AXIS_BAND[0],
    )
    return min(
        min(flat + length - screw.SOCKET_CHAMFER, outer)
        - max(flat + screw.POINT_LENGTH, inner)
        for flat in flats
        for length in screw.LENGTH_LIMITS
    )


def test_the_set_screw_drives_the_hub_on_the_sleeve_flat() -> None:
    """Owner ruling 2026-11-29 (#3902, ruling 5 refined for rules 17/18): one
    MHA-PD-VN-73 #0-80 x 5/32 cup-point set screw (McMaster 91375A053) in a
    radial #0-80 UNF-2B tap through the base step on -Y cups onto the
    MHA-PD-10 D-flat and drives the hub; the oil hole is on +Y at the same
    station.  The tap's 3/64 drill runs through into the bore."""
    import pd_vn_transgear_hub_set_screw_spec as screw

    assert spec.SET_SCREW is screw
    assert spec.SET_SCREW_NUMBER == "MHA-PD-VN-73"
    assert spec.SET_SCREW_NUMBER == _config.parts("pd-vn-transgear-hub-set-screw")["number"]
    assert spec.SET_SCREW_THREAD == screw.THREAD == "#0-80"
    assert spec.SET_SCREW_TAP_TEXT == "#0-80 UNF-2B"
    assert spec.SET_SCREW_TAP_MAJOR == pytest.approx(0.060 * IN)
    assert spec.SET_SCREW_TAP_DRILL_DIA == pytest.approx(1.191)  # 3/64
    assert spec.SET_SCREW_TAP_DRILL_DIA < screw.MAJOR_DIA
    # Clocked on the face view's centrelines: the tap on -Y over the flat,
    # the oil hole opposite it on +Y, at one station.
    assert spec.SET_SCREW_AZIMUTH_DEG == 270.0
    assert spec.OIL_HOLE_AZIMUTH_DEG == 90.0
    assert 0.0 in joint.SCREW_ANGLES_DEG
    # The station, .135 +/-.005 from the flange's rear face, inside the base
    # step: past the thickest flange, short of the shortest step.
    band = _row(_places("SetScrewStation"))
    assert spec.SET_SCREW_STATION_RANGE == pytest.approx(
        (spec.SET_SCREW_STATION - band, spec.SET_SCREW_STATION + band)
    )
    assert spec.SET_SCREW_STATION_RANGE == pytest.approx((0.130 * IN, 0.140 * IN))
    flange_front_max = spec.FLANGE_THICK + _row(_places("FlangeThick"))
    step_min = spec.STEP_LENGTH - _row(_places("StepLength"))
    assert flange_front_max < spec.SET_SCREW_STATION_RANGE[0]
    assert spec.SET_SCREW_STATION_RANGE[1] < step_min


def test_the_set_screw_holds_one_and_a_half_diameters_of_full_thread() -> None:
    """Rule 18: the screw keeps 1.5D of full thread in the Ø.54 step at every
    printed limit (1.515D); Ø.54 is the smallest .XX step that does."""
    engagement = _set_screw_engagement(spec.STEP_DIA)
    assert spec.SET_SCREW_ENGAGEMENT_WORST == pytest.approx(engagement)
    assert spec.SET_SCREW_ENGAGEMENT_D == pytest.approx(
        engagement / spec.SET_SCREW_TAP_MAJOR
    )
    assert spec.SET_SCREW_ENGAGEMENT_D == pytest.approx(1.515, abs=5e-4)
    assert spec.SET_SCREW_ENGAGEMENT_FLOOR_D == 1.5
    assert spec.SET_SCREW_ENGAGEMENT_D >= 1.5
    one_row_less = _set_screw_engagement(spec.STEP_DIA - _row(_places("StepDia")))
    assert one_row_less / spec.SET_SCREW_TAP_MAJOR < 1.5
    assert spec.SET_SCREW_FULL_THREAD == pytest.approx(
        sum(spec.SET_SCREW_WALL_TERMS.values())
    )


def test_the_set_screw_lands_on_the_flat_clear_of_its_end_and_the_nose() -> None:
    """The hub's spigot seated on the step puts the tap's axis .814 along the
    sleeve: the tap's major (+.002 allowance) stays .100 ahead of the flat's
    end wall and its inside corner at the shortest stack, behind the nose at
    the longest; the flat's least chord holds the whole cup."""
    sleeve = spec.SLEEVE
    assert spec.SET_SCREW_SLEEVE_Z == pytest.approx(
        sleeve.FACE_WIDTH + spec.SPIGOT_LENGTH + spec.SET_SCREW_STATION
    )
    assert spec.SET_SCREW_SLEEVE_Z == pytest.approx(0.814 * IN)
    teeth = (
        sleeve.FACE_WIDTH - sleeve.FACE_WIDTH_BAND,
        sleeve.FACE_WIDTH + sleeve.FACE_WIDTH_BAND,
    )
    station = spec.SET_SCREW_STATION_RANGE
    sleeve_z = (
        teeth[0] + spec.SPIGOT_LENGTH_MIN + station[0],
        teeth[1] + spec.SPIGOT_LENGTH_MAX + station[1],
    )
    assert spec.SET_SCREW_SLEEVE_Z_RANGE == pytest.approx(sleeve_z)
    # The tapped major's allowance over basic (contract §8, 0.025 radial).
    assert spec.SET_SCREW_TAP_MAJOR_ALLOWANCE == 0.05
    major_r = (spec.SET_SCREW_TAP_MAJOR + spec.SET_SCREW_TAP_MAJOR_ALLOWANCE) / 2.0
    corner = _printed_tolerance.inside_corner_radius_mm(unit="in")
    clearance = sleeve_z[0] - major_r - (
        sleeve.FLAT_END_STATION + sleeve.STATION_TOL + corner
    )
    assert spec.SET_SCREW_FLAT_END_CLEARANCE_WORST == pytest.approx(clearance)
    assert clearance == pytest.approx(0.100 * IN, abs=0.0005 * IN)
    sleeve_min = sleeve.OVERALL_LENGTH - sleeve.OVERALL_LENGTH_BAND
    assert spec.SET_SCREW_NOSE_CLEARANCE_WORST == pytest.approx(
        sleeve_min - sleeve_z[1] - major_r
    )
    assert spec.SET_SCREW_NOSE_CLEARANCE_WORST > 0.0
    boss_min_r = (sleeve.BOSS_DIA + sleeve.BOSS_DIA_BAND[1]) / 2.0
    flat_max = sleeve.FLAT_TO_AXIS + sleeve.FLAT_TO_AXIS_BAND[0]
    chord = 2.0 * math.sqrt(boss_min_r**2 - flat_max**2)
    assert spec.SET_SCREW_FLAT_CHORD_MIN == pytest.approx(chord)
    assert chord > spec.SET_SCREW.CUP_DIA
    # Its socket may stand .041 proud of the least step, in free air .094
    # from the nearest disc-screw head.
    assert spec.SET_SCREW_PROUD_MAX == pytest.approx(0.041 * IN, abs=0.0005 * IN)
    assert spec.SET_SCREW_TO_HEAD_AIR_WORST == pytest.approx(0.094 * IN, abs=0.0005 * IN)
    assert spec.SET_SCREW_TO_HEAD_AIR_WORST > 0.0


def test_the_set_screw_holds_the_feed_torque_with_margin() -> None:
    """The seated cup's holding power (50 lbf at its 1.0 lbf.in seating
    torque) at the flat's least lever holds the platen's drag at the 12T
    (pd_feed_drag) with the dynamic-load factor's upper end, 8."""
    import pd_feed_drag as feed

    lever = spec.SLEEVE.FLAT_TO_AXIS + spec.SLEEVE.FLAT_TO_AXIS_BAND[1]
    capacity = 50.0 * 4.4482216152605 * lever
    assert spec.SET_SCREW_TORQUE_CAPACITY_NMM == pytest.approx(capacity)
    assert capacity == pytest.approx(768.3, abs=0.1)
    assert spec.SET_SCREW_TORQUE_DEMAND_NMM == feed.FEED_TORQUE_AT_SLEEVE_NMM
    assert spec.SET_SCREW_TORQUE_MARGIN == pytest.approx(
        capacity / feed.FEED_TORQUE_AT_SLEEVE_NMM
    )
    assert spec.SET_SCREW_TORQUE_MARGIN >= spec.SET_SCREW_TORQUE_MARGIN_MIN == 8.0


def _wall_line(text: str) -> str:
    """The callout's WALL row."""
    (line,) = [row for row in text.splitlines() if row.startswith("WALL ")]
    return line


def test_owner_accepted_shortfalls_hold_their_values_and_print_as_walls() -> None:
    """Owner ruling 2026-11-29 (#3902): "video-faithful disc hub, accept thin
    walls".  Each owner-accepted shortfall, recomputed at the printed worst
    case, holds the value its exception quotes; each wall prints on its own
    feature's callout as a WALL line, floored to three places (rule 20)."""
    s = _places
    bore_r = (spec.BORE_DIA + spec.BORE_BAND[0]) / 2.0
    brk = 0.010 * IN
    body = (spec.HUB_DIA - _row(s("HubDia"))) / 2.0 - bore_r - 2.0 * brk
    screw_r = (spec.SCREW_HOLE_DIA + DRILL_PLUS) / 2.0
    rim = (
        (spec.FLANGE_DIA - _row(s("FlangeDia"))) / 2.0
        - (joint.BOLT_CIRCLE_DIA / 2.0 + joint.BOLT_CIRCLE_POSITION_TOL)
        - screw_r
        - 2.0 * brk
    )
    station = spec.SET_SCREW_STATION_RANGE
    step_min = spec.STEP_LENGTH - _row(s("StepLength"))
    flange_max = spec.FLANGE_THICK + _row(s("FlangeThick"))

    def to_faces(radius: float) -> tuple[float, float]:
        return (step_min - station[1] - radius, station[0] - flange_max - radius)

    tap = to_faces((spec.SET_SCREW_TAP_MAJOR + spec.SET_SCREW_TAP_MAJOR_ALLOWANCE) / 2.0)
    oil = to_faces((spec.OIL_HOLE_DIA + DRILL_PLUS) / 2.0)
    head = (
        joint.BOLT_CIRCLE_DIA / 2.0
        - joint.BOLT_CIRCLE_POSITION_TOL
        - (spec.SCREW_HEAD_DIA + spec.SCREW_HEAD_DIA_ALLOWANCE) / 2.0
        - (spec.STEP_DIA + _row(s("StepDia"))) / 2.0
    )
    assert spec.SET_SCREW_TAP_TO_STEP_FACES_WORST == pytest.approx(tap)
    assert spec.OIL_HOLE_TO_STEP_FACES_WORST == pytest.approx(oil)
    assert spec.HOLE_TO_RIM_WORST == pytest.approx(rim)
    assert spec.HEAD_TO_STEP_WORST == pytest.approx(head)
    assert spec.BORE_WALLS_FINISHED["hub wall over the bore"] == pytest.approx(body)
    worst = {
        "RV-05": (body, 0.038, spec.BORE_CALLOUT_BELOW),
        "RV-06": (rim, 0.004, spec.SCREW_HOLE_CALLOUT_BELOW),
        "RV-07": (min(tap), 0.029, spec.SET_SCREW_CALLOUT_BELOW),
        "RV-08": (min(oil), 0.036, spec.OIL_HOLE_CALLOUT_BELOW),
        "RV-09": (head, 0.021, None),
    }
    accepted = {row[0]: row[1:] for row in spec.OWNER_ACCEPTED_SHORTFALLS.values()}
    assert set(accepted) == set(worst)
    assert min(tap) == pytest.approx(0.029 * IN, abs=0.0005 * IN)
    assert min(oil) == pytest.approx(0.0365 * IN, abs=0.0005 * IN)
    assert body == pytest.approx(0.038 * IN, abs=0.0005 * IN)
    assert rim == pytest.approx(0.0045 * IN, abs=0.0005 * IN)
    assert head == pytest.approx(0.021 * IN, abs=0.0005 * IN)
    for rv, (value, printed, callout) in worst.items():
        spec_worst, spec_accepted = accepted[rv]
        assert spec_worst == pytest.approx(value), rv
        assert spec_accepted == pytest.approx(printed * IN), rv
        assert 0.0 < spec_accepted <= value + 1e-9, rv
        if callout is None:
            continue
        assert value < WALL_FLOOR, rv
        line = _wall_line(callout)
        assert line.startswith(f"WALL .{round(printed * 1000):03d} MIN"), (rv, line)
    # Each callout the sheet hangs carries its WALL row last.
    callouts = drawing.DIMENSION_CALLOUTS_BELOW
    assert callouts["BoreDia"].splitlines()[-1] == spec.BORE_WALL_TEXT == "WALL .038 MIN"
    assert callouts["ScrewHoleDia"].splitlines() == [
        "DRILL THRU FLANGE, EQ SP",
        "WALL .004 MIN TO RIM",
    ]
    assert callouts["SetScrewTapDia"].splitlines() == ["THRU INTO BORE", "WALL .029 MIN"]
    assert drawing.DIMENSION_CALLOUTS_ABOVE["SetScrewTapDia"] == spec.SET_SCREW_TAP_TEXT
    assert callouts["OilHoleDia"].splitlines() == [
        f"MATCH-DRILL WITH {spec.SLEEVE_NUMBER}",
        "INTO BORE",
        "WALL .036 MIN",
    ]


def test_the_package_declares_each_owner_accepted_shortfall() -> None:
    """pd-transgear-disc-hub.yaml carries each shortfall as an owner-accepted
    exception quoting the value its callout prints; the retired drive's
    RV-03 and RV-04 are gone (#3896)."""
    exceptions = {
        row["id"]: row
        for row in _config.parts(part.PART_NAME)["machinist_exceptions"]
    }
    for rv, text in (
        ("RV-05", spec.BORE_WALL_TEXT),
        ("RV-06", spec.SCREW_HOLE_RIM_WALL_TEXT),
        ("RV-07", spec.SET_SCREW_TAP_WALL_TEXT),
        ("RV-08", spec.OIL_HOLE_WALL_TEXT),
    ):
        assert exceptions[rv]["kind"] == "minor", rv
        assert text in exceptions[rv]["where"], rv
        assert exceptions[rv]["reason"].startswith("owner ruling 2026-11-29 (#3902)"), rv
    assert ".021" in exceptions["RV-09"]["finding"]
    assert not {"RV-03", "RV-04"} & set(exceptions)


def test_walls_over_the_bore_and_to_the_holes_hold_at_the_worst_case() -> None:
    """drawing-guidelines.md rule 17 (walls and webs), recomputed from the
    title block's rows: the step's and the spigot's walls over the bore, the
    screw holes to the bore and the oil hole to the sleeve's nose hold their
    floors; the #51 holes stay off the base step and the heads wholly on the
    flange."""
    bore_max = spec.BORE_DIA + spec.BORE_BAND[0]
    step_wall = ((spec.STEP_DIA - _row(_places("StepDia"))) - bore_max) / 2.0
    spigot_wall = (spec.SPIGOT_DIA + spec.SPIGOT_DIA_BAND[1] - bore_max) / 2.0
    screw_r = (spec.SCREW_HOLE_DIA + DRILL_PLUS) / 2.0
    bc_r_min = joint.BOLT_CIRCLE_DIA / 2.0 - joint.BOLT_CIRCLE_POSITION_TOL
    hole_to_bore = bc_r_min - screw_r - bore_max / 2.0
    hole_to_step = bc_r_min - screw_r - (spec.STEP_DIA + _row(_places("StepDia"))) / 2.0
    assert spec.STEP_WALL_WORST == pytest.approx(step_wall)
    assert spec.SPIGOT_WALL_WORST == pytest.approx(spigot_wall)
    assert spec.HOLE_TO_BORE_WORST == pytest.approx(hole_to_bore)
    assert spec.HOLE_TO_STEP_WORST == pytest.approx(hole_to_step)
    assert step_wall == pytest.approx(0.108 * IN)
    assert spigot_wall == pytest.approx(0.0805 * IN)
    assert hole_to_step == pytest.approx(0.0345 * IN)
    for wall in (step_wall, spigot_wall, hole_to_bore):
        assert wall >= WALL_TARGET - 1e-9
    assert hole_to_step > 0.0
    assert spec.HEADS_ON_FLANGE_WORST == pytest.approx(0.001 * IN, abs=0.0001 * IN)
    assert spec.HEADS_ON_FLANGE_WORST >= 0.0


def test_finished_walls_over_the_bore_pay_both_end_breaks() -> None:
    """#2168 (Codjiflo on #2124): at the hub front face and at the spigot's
    end the wall over the round bore also loses the OD's and the bore
    mouth's .010 breaks: the Ø.44 body .058 -> .038 (owner-accepted, RV-05),
    the spigot .0805 -> .0605, over the .060 floor.  The bore's callout
    states the least (rule 20)."""
    breaks = 2.0 * 0.010 * IN
    finished = spec.BORE_WALLS_FINISHED
    assert finished == pytest.approx(
        {
            "hub wall over the bore": spec.HUB_WALL_WORST - breaks,
            "spigot wall over the bore": spec.SPIGOT_WALL_WORST - breaks,
        }
    )
    assert finished["hub wall over the bore"] == pytest.approx(0.038 * IN, abs=1e-4)
    spigot = finished["spigot wall over the bore"]
    assert spigot == pytest.approx(0.0605 * IN, abs=1e-4)
    assert WALL_FLOOR - 1e-9 <= spigot < WALL_TARGET
    assert spec.BORE_WALL_FINISHED_MIN == finished["hub wall over the bore"]
    assert spec.BORE_WALL_TEXT == "WALL .038 MIN"
    assert drawing.DIMENSION_CALLOUTS_BELOW["BoreDia"].split("\n")[-1] == (
        spec.BORE_WALL_TEXT
    )


def test_the_flange_and_step_are_the_smallest_xx_sizes_that_hold() -> None:
    """Ø.84 is the smallest .XX flange at the video's Ø.70 circle that keeps
    the heads on the flange and the holes off its rim; Ø.54 the largest .XX
    step whose head air holds the accepted .021 (one row more loses it) and
    the smallest that keeps the set screw's 1.5D (above)."""
    bc = joint.BOLT_CIRCLE_DIA
    row = _row(2)
    assert spec.heads_on_flange_worst(spec.FLANGE_DIA, bc) >= 0.0
    assert spec.hole_to_rim_worst(spec.FLANGE_DIA, bc) > 0.0
    smaller = spec.FLANGE_DIA - row
    assert (
        spec.heads_on_flange_worst(smaller, bc) < 0.0
        or spec.hole_to_rim_worst(smaller, bc) <= 0.0
    )
    accepted_air = 0.021 * IN
    assert spec.head_air_worst(bc, spec.STEP_DIA) >= accepted_air
    assert spec.head_air_worst(bc, spec.STEP_DIA + row) < accepted_air
    assert spec.head_air_worst(bc, spec.STEP_DIA) < spec.HEAD_AIR_MIN


def _spec_fresh():
    fresh_spec = importlib.util.spec_from_file_location("_hub_perturbed", spec.__file__)
    fresh = importlib.util.module_from_spec(fresh_spec)
    fresh_spec.loader.exec_module(fresh)
    return fresh


def test_the_native_bore_is_the_reamer_over_the_feed_boss(
    monkeypatch,
) -> None:
    """The bore is the .3135 reamer's size, the boss's modelled largest: a
    boss moved without the reamer is refused."""
    assert _spec_fresh().BORE_DIA == pytest.approx(0.3135 * IN)
    old_boss = spec.SLEEVE.BOSS_DIA
    monkeypatch.setattr(spec.SLEEVE, "BOSS_DIA", old_boss - 0.1)
    with pytest.raises(AssertionError, match="reamer is not the sleeve boss"):
        _spec_fresh()


def _coarser(monkeypatch, places: int, band_mm: float) -> None:
    real = _printed_tolerance.printed_band_mm
    monkeypatch.setattr(
        _printed_tolerance,
        "printed_band_mm",
        lambda p, **unit: band_mm if p == places else real(p, **unit),
    )


def test_a_coarser_step_row_loses_the_set_screws_thread(monkeypatch) -> None:
    # Positive control: the title block as it is.
    assert _spec_fresh().SET_SCREW_ENGAGEMENT_D == pytest.approx(
        spec.SET_SCREW_ENGAGEMENT_D
    )
    # Negative control: a looser .XX row thins the step under 1.5D.
    _coarser(monkeypatch, 2, 0.3)
    with pytest.raises(AssertionError, match=r"< 1\.5D"):
        _spec_fresh()


def test_a_coarser_station_row_thins_the_tap_past_its_accepted_wall(
    monkeypatch,
) -> None:
    """An accepted shortfall may thin to its quoted value, never past it."""
    assert min(_spec_fresh().SET_SCREW_TAP_TO_STEP_FACES_WORST) == pytest.approx(
        min(spec.SET_SCREW_TAP_TO_STEP_FACES_WORST)
    )
    _coarser(monkeypatch, 3, 0.2)
    with pytest.raises(AssertionError, match=r"owner-accepted 0\.029 \(RV-07\)"):
        _spec_fresh()


def test_the_oil_hole_shares_the_set_screws_station_through_the_step() -> None:
    """R9-8: #57 (.043) on the drilled row, match-drilled through hub and
    sleeve with the hub seated, on +Y opposite the set screw at its .135
    station from the flange's rear face, through the base step into the
    bore.  The sleeve drills it at .814; its ligament to the nose holds the
    sleeve's .080 target."""
    assert spec.OIL_HOLE_DIA == pytest.approx(0.043 * IN)
    assert spec.OIL_HOLE_SLEEVE_Z == spec.SET_SCREW_SLEEVE_Z
    sleeve = cluster_fit.SLEEVE
    assert sleeve.FLAT_END_STATION < spec.OIL_HOLE_SLEEVE_Z < sleeve.OVERALL_LENGTH
    oil_r = (spec.OIL_HOLE_DIA + DRILL_PLUS) / 2.0
    sleeve_min = sleeve.OVERALL_LENGTH - sleeve.OVERALL_LENGTH_BAND
    nose = sleeve_min - spec.SET_SCREW_SLEEVE_Z_RANGE[1] - oil_r
    assert spec.OIL_HOLE_TO_NOSE_WORST == pytest.approx(nose)
    assert nose >= sleeve.WALL_TARGET
    assert spec.OIL_HOLE_TO_NOSE == pytest.approx(
        sleeve.OVERALL_LENGTH - spec.OIL_HOLE_SLEEVE_Z - spec.OIL_HOLE_DIA / 2.0
    )
    # Its whole drill stays inside the step's length, as the tap's does.
    station = spec.SET_SCREW_STATION_RANGE
    assert station[0] - oil_r > spec.FLANGE_THICK + _row(_places("FlangeThick"))
    assert station[1] + oil_r < spec.STEP_LENGTH - _row(_places("StepLength"))


def _sheet_text() -> str:
    return "\n".join(
        (
            *drawing.DIMENSION_CALLOUTS_BELOW.values(),
            *drawing.DIMENSION_CALLOUTS_ABOVE.values(),
            drawing.NOTES_TEXT,
            drawing.VIEW_A_LABEL,
            spec.SPIGOT_ROOT_CALLOUT,
        )
    )


def test_every_mate_the_sheet_cites_is_named_with_its_own_number() -> None:
    """drawing-guidelines.md rule 4 (tighten only for function, and name the
    mate): every part number the sheet cites is a mate's own number: the
    sleeve the bore slides on and the oil hole is match-drilled with, the
    disc and its screws, the collar the stack sets."""
    cited_mates = {
        _config.parts(stem)["number"]
        for stem in (
            "pd-transgear-feed-pinion",
            "sh-vn-fillister-screw-91794a055",
            "pd-rack-pinion",
            "pd-transgear-drive-collar",
        )
    }
    printed = " ".join(_sheet_text().split())
    cited = re.findall(r"MHA-(?!VN-)[A-Z]{2}-(?:[0-9]{2}(?:-TL-(?:[0-9]{2}|VN-[5-9][0-9]))?|VN-[5-9][0-9])(?:-T[0-9]{3})?(?![A-Z0-9-])", printed)
    assert set(cited) == cited_mates


def test_sheet_text_states_facts_not_governance() -> None:
    for word in ("EXCEPTION", "ACCEPTED", "RULING", "POLICY", "BOOK FIDELITY"):
        assert word not in _sheet_text().upper()
    assert not hasattr(spec, "DRAWING_NOTES")


def test_the_spigot_seats_on_the_step_square_and_clear_of_the_disc() -> None:
    """R9-68: the spigot clears the disc's bore and seats on the 12T's step.
    Its end and the flange's rear face are square to the bore (datum A) on
    the sheet; the disc's tilt reads both, the step's and the hub's rock on
    the boss, and its rear face stays in air ahead of the step.  Fit audit
    2026-11-23 (rule 4, made to fit): the spigot is turned to the disc's
    reamed bore, its size REF, and its note prints the clearance, .003-.005,
    with the one reason and the root's limit."""
    import pd_rack_pinion_spec as disc
    import pd_transgear_feed_pinion_spec as sleeve

    # The printed clearance is the requirement; the spigot's analysis band
    # is that clearance under the disc bore's analysis band.
    assert joint.SPIGOT_CLEARANCE == pytest.approx((0.003 * IN, 0.005 * IN))
    assert disc.SPIGOT_DIAMETRAL_CLEARANCE == joint.SPIGOT_CLEARANCE
    spigot = (
        spec.SPIGOT_DIA + spec.SPIGOT_DIA_BAND[1],
        spec.SPIGOT_DIA + spec.SPIGOT_DIA_BAND[0],
    )
    disc_bore = (disc.BORE_DIA + disc.BORE_BAND[1], disc.BORE_DIA + disc.BORE_BAND[0])
    assert spigot == pytest.approx(
        (
            disc_bore[0] - joint.SPIGOT_CLEARANCE[1],
            disc_bore[1] - joint.SPIGOT_CLEARANCE[0],
        )
    )
    assert spigot == pytest.approx((0.475 * IN, 0.479 * IN))
    assert ("HubProfile", "SpigotDia") not in model_toleranced_dimensions(part)
    assert drawing.DIMENSION_CALLOUTS_BELOW["SpigotDia"].splitlines() == [
        f"TURN TO {spec.DISC_NUMBER} BORE",
        f"SEE NOTE {spec.SPIGOT_NOTE}",
    ]
    assert spec.SPIGOT_NOTE_TEXT == f"CLEARANCE .003-.005 IN {spec.DISC_NUMBER} BORE."
    # Rule 16: the root's single limit on a leader to the corner itself, in
    # the air under the spigot and over the flange face's frame.
    assert spec.SPIGOT_ROOT_CALLOUT == "R.004 MAX"
    assert "ROOT" not in drawing.NOTES_TEXT
    # The upper corner: the row stands right of the spigot end's extension
    # line, over the spigot Ø's upper extension line and under the flange
    # Ø's, clear of every edge-view text.
    s = drawing._S
    corner = drawing.SPIGOT_ROOT_XY
    assert corner == pytest.approx(
        (drawing._side_x(0.0), drawing.AXIS_Y + spec.SPIGOT_DIA / 2.0 * s)
    )
    text = drawing.SPIGOT_ROOT_TEXT_XY
    assert text[0] > drawing.SPIGOT_END_X + 0.003
    root = _root_box()
    assert root.ymin >= drawing.AXIS_Y + spec.SPIGOT_DIA / 2.0 * s + 0.003
    assert root.ymax <= drawing.AXIS_Y + spec.FLANGE_DIA / 2.0 * s - 0.003
    for name, anchor in drawing.SIDE_KEEP.items():
        assert root.gap(_printed_box(name, anchor)) >= 0.003, name
    assert f"{spec.SPIGOT_NOTE}. {spec.SPIGOT_NOTE_TEXT}" in drawing.NOTES_TEXT
    # The common seat annulus at the actual partial-depth cutter end, with
    # every printed radial/tip/step/full-depth corner bounded by its owner.
    assert spec.SEAT_CONTACT_R == pytest.approx(
        (sleeve.OUTSIDE_DIA + sleeve.OUTSIDE_DIA_BAND[1]) / 2.0
    )
    assert spec.SEAT_INNER_R == pytest.approx(
        (spec.BORE_DIA + spec.BORE_BAND[0]) / 2.0 + spec.EDGE_BREAK_MAX
    )
    lower, upper = spec.SEAT_CONTACT_AREA_BOUNDS
    assert 0.0 < lower <= upper < spec.SEAT_ANNULUS_AREA
    assert spec.SEAT_CONTACT_AREA == lower
    assert len(spec._SEAT_AREA_BOUNDS) == 4 * len(sleeve.manufactured_profiles())
    assert (lower, upper) == (
        min(bounds[0] for bounds in spec._SEAT_AREA_BOUNDS),
        min(bounds[1] for bounds in spec._SEAT_AREA_BOUNDS),
    )
    # Geometric control: the frames print the spec's values against A.
    assert spec.BORE_DATUM == sleeve.BORE_DATUM == "A"
    assert spec.GEOMETRIC_TOLERANCES_IN == {
        "flange rear face perpendicularity to bore": ".001",
        "spigot end perpendicularity to bore": ".001",
    }
    tilt = (
        sleeve.STEP_FACE_PERPENDICULARITY / sleeve.STEP_FACE_PERPENDICULARITY_ZONE_DIA
        + spec.SPIGOT_END_PERPENDICULARITY / spec.SPIGOT_END_PERPENDICULARITY_ZONE_DIA
        + spec.FLANGE_FACE_PERPENDICULARITY / spec.FLANGE_DIA
        + spec.BOSS_CLEARANCE / spec.ROUND_ENGAGEMENT_MIN
    )
    assert spec.DISC_TILT_MAX == pytest.approx(tilt)
    gap = (
        spec.SPIGOT_LENGTH_MIN
        - disc.FACE_WIDTH_MAX
        - disc.REAR_FACE_PARALLELISM_BOUND_MM
        - tilt * disc.BORE_DIA_MAX / 2.0
    )
    assert spec.DISC_STEP_GAP_WORST == pytest.approx(gap)
    assert spec.DISC_STEP_GAP_WORST > 0.0
    # The disc's bore chamfer clears the spigot's corner radius.
    assert spec.CORNER_RADIUS_MAX < disc.BORE_FRONT_CHAMFER_LIMITS[0]


def _side_view_model_point(sheet_xy: tuple[float, float]) -> tuple[float, float]:
    """Model (x, z) under a sheet point on the edge view: ``*Top`` shows model
    +X right and -Z up, the view turns SIDE_VIEW_ANGLE counter-clockwise, and
    it centres on the part's z span."""
    angle = drawing.SIDE_VIEW_ANGLE
    x_dir = (math.cos(angle), math.sin(angle))
    z_dir = (math.sin(angle), -math.cos(angle))
    z_mid = (spec.HUB_FRONT_Z + spec.SPIGOT_LENGTH) / 2.0
    dx = (sheet_xy[0] - drawing.SIDE_CENTER[0]) / drawing._S
    dy = (sheet_xy[1] - drawing.SIDE_CENTER[1]) / drawing._S
    return dx * x_dir[0] + dy * x_dir[1], z_mid + dx * z_dir[0] + dy * z_dir[1]


# The frames as the farm drew them (run 20261002T180658288Z): the 0.005
# frame's box 29.29 wide on the sheet, the 0.03 frame's 26.75, and a
# leader's arrowhead 3.13 long.
_FRAME_WIDTH = {
    drawing.SPIGOT_END_FRAME.label: 0.02929,
    drawing.FLANGE_FACE_FRAME.label: 0.02675,
}
_ARROWHEAD = 0.00313


def _nominal_landing(frame) -> tuple[float, float]:
    """Where ``frame``'s leader lands on the laid-out edge view: on its face's
    line, at its model x (model +X up)."""
    return (
        drawing._side_x(frame.face_z_mm),
        drawing.AXIS_Y + frame.landing_x_mm * drawing._S,
    )


def _frame_box(frame) -> Box:
    x, top = drawing.frame_position(_nominal_landing(frame))
    return Box(x, top - drawing.FRAME_HEIGHT, x + _FRAME_WIDTH[frame.label], top)


def test_each_frame_lands_square_on_its_face_clear_of_corners_and_text() -> None:
    """MR #1166: the spigot end's leader ran down at a slant onto the end's
    line 3 sheet mm from its corner with the spigot's O.D., and read as
    controlling the cylinder.  Each leader now runs level from its frame's
    middle onto its face's line (square to the face, the way a leader to a
    surface reads), lands on the face's annulus at the view's mid-depth, an
    arrowhead and a millimetre or more from every corner the face shares with
    a turned diameter, off the screw holes' edges (farm run
    20261002T153039266Z missed a sheet pick over the 0-degree hole's edge on
    the rear face) and on the side of the axis no extension line rises from.
    Each frame and leader stays clear of every dimension's text; the spigot
    end's frame inside the spigot's extension lines and left of its
    diameter's dimension line, the flange's between the spigot's and the
    flange's extension lines."""
    s = drawing._S
    flange, spigot = drawing.FLANGE_FACE_FRAME, drawing.SPIGOT_END_FRAME
    spigot_r, flange_r = spec.SPIGOT_DIA / 2.0, spec.FLANGE_DIA / 2.0
    # Each face's annulus, and the radii where its line meets a turned
    # diameter's on the sheet: the spigot's end from its round bore (hidden
    # inside the spigot) out to the spigot's O.D.; the flange's rear face
    # from the spigot's root out to the flange's O.D.
    annulus = {
        flange.label: (spigot_r, flange_r),
        spigot.label: (spec.BORE_DIA / 2.0, spigot_r),
    }
    corners = {flange.label: (spigot_r, flange_r), spigot.label: (spigot_r,)}
    boxes = {
        name: _printed_box(name, anchor) for name, anchor in drawing.SIDE_KEEP.items()
    }
    for frame in (flange, spigot):
        landing = _nominal_landing(frame)
        assert _side_view_model_point(landing) == pytest.approx(
            (frame.landing_x_mm, frame.face_z_mm)
        )
        r = abs(frame.landing_x_mm)
        assert annulus[frame.label][0] < r < annulus[frame.label][1]
        for corner in corners[frame.label]:
            assert abs(corner - r) * s >= _ARROWHEAD + 0.001, (frame.label, corner)
        x, top = drawing.frame_position(landing)
        assert top - drawing.FRAME_HEIGHT / 2.0 == pytest.approx(landing[1], abs=1e-12)
        assert x - landing[0] >= _ARROWHEAD + 0.003
        frame_box = _frame_box(frame)
        leader = Box(landing[0], landing[1], x, landing[1])
        for name, text in boxes.items():
            assert frame_box.gap(text) >= 0.002, (frame.label, name)
            assert leader.gap(text) >= 0.002, (frame.label, name)
    for centre_x, _centre_y in joint.screw_centres():
        gap = abs(flange.landing_x_mm - centre_x) - joint.SCREW_HOLE_DIA / 2.0
        assert gap * s >= 0.001
    # The spigot's length and the overall end at the spigot end's +X corner
    # and print above the part, so their extension lines rise off the spigot
    # end's line; the spigot length's other one rises from the spigot's +X
    # corner at the flange, along the rear face's +X stretch.
    for name in ("SpigotLength", "HubLength"):
        text_x, _text_z = _side_view_model_point(drawing.SIDE_KEEP[name])
        assert text_x > flange_r, name
    assert flange.landing_x_mm < 0.0 < spigot.landing_x_mm
    axis_y = drawing.AXIS_Y
    spigot_box, flange_box = _frame_box(spigot), _frame_box(flange)
    assert spigot_box.xmin > drawing.SPIGOT_END_X
    assert spigot_box.ymin > axis_y
    assert spigot_box.ymax <= axis_y + spigot_r * s - drawing.FRAME_AIR + 1e-12
    assert spigot_box.xmax <= drawing.SIDE_KEEP["SpigotDia"][0] - 0.002
    assert axis_y - flange_r * s + 0.002 <= flange_box.ymin
    assert flange_box.ymax <= axis_y - spigot_r * s - 0.002
    assert flange_box.xmin > drawing.SPIGOT_END_X
    # The spigot root's row stands above the spigot, clear over its end's
    # frame; under the spigot the Ø.84 flange's frame leaves it no room.
    root = _root_box()
    assert root.gap(spigot_box) >= 0.004
    assert root.gap(flange_box) >= 0.004


def _circle(radius: float, z: float, *, x: float = 0.0, axis_z: float = 1.0):
    return _drawing_edges.ViewEdge(
        edge=object(),
        line=None,
        circle=(x, 0.0, z, 0.0, 0.0, axis_z, radius),
        vertices=None,
    )


def test_face_rim_resolves_exactly_one_circle_on_the_hub_axis() -> None:
    """The rim is the one circle at its station and radius on the hub's axis,
    either normal sign; a neighbour at another station, radius or centre
    never stands in for it, and none or two fail listing every circle."""
    frame = drawing.FLANGE_FACE_FRAME
    radius = frame.rim_radius_mm
    rim = _circle(radius, 0.0, axis_z=-1.0)
    neighbours = (
        _circle(radius, -spec.FLANGE_THICK),  # the flange's front rim
        _circle(spec.SPIGOT_DIA / 2.0, 0.0),  # the spigot's root
        _circle(spec.SCREW_HOLE_DIA / 2.0, 0.0, x=spec.BOLT_CIRCLE_DIA / 2.0),
        _circle(radius + 0.001, 0.0),
    )
    edges = _drawing_edges.ViewEdges(label="edge", edges=(*neighbours, rim))
    assert drawing.face_rim(edges, frame) is rim
    lone = _drawing_edges.ViewEdges(label="edge", edges=neighbours)
    with pytest.raises(
        RuntimeError, match=rf"matched 0 of 4 circles: .*r {radius + 0.001:.4f} at"
    ):
        drawing.face_rim(lone, frame)
    split = _drawing_edges.ViewEdges(label="edge", edges=(rim, _circle(radius, 0.0)))
    with pytest.raises(RuntimeError, match="matched 2 of 2"):
        drawing.face_rim(split, frame)
    with pytest.raises(RuntimeError, match="matched 0 of 0 circles: none"):
        drawing.face_rim(_drawing_edges.ViewEdges(label="edge", edges=()), frame)


@pytest.mark.parametrize("turn", [1.0, -1.0])
def test_face_landing_puts_the_leader_at_its_model_x_on_the_projected_line(
    turn: float,
) -> None:
    """The landing sits at the frame's model x between the rim's projected
    -X and +X ends, whichever way the view turns them."""
    for frame in (drawing.FLANGE_FACE_FRAME, drawing.SPIGOT_END_FRAME):
        r = frame.rim_radius_mm * drawing._S
        minus_end = (0.2346, drawing.AXIS_Y - turn * r)
        plus_end = (0.2346, drawing.AXIS_Y + turn * r)
        landing = drawing.face_landing(frame, minus_end, plus_end)
        assert landing == pytest.approx(
            (0.2346, drawing.AXIS_Y + turn * frame.landing_x_mm * drawing._S)
        )




# Dimension text as the fleet's sheets print it: 3.5 mm caps, the advance and
# line pitch measured on the arbor-pedestal sheet (test_arbor_pedestal_drawing).
_CAP_M = 0.0035
_ADVANCE = 109.7 / (42 * 3.5)
_LINE_SPACING = 16.8 * 25.4 / 72.0 / 3.5
_NOMINAL = {
    "FlangeDia": spec.FLANGE_DIA,
    "StepDia": spec.STEP_DIA,
    "HubDia": spec.HUB_DIA,
    "SpigotDia": spec.SPIGOT_DIA,
    "HubLength": spec.HUB_LENGTH,
    "FlangeThick": spec.FLANGE_THICK,
    "StepLength": spec.STEP_LENGTH,
    "SpigotLength": spec.SPIGOT_LENGTH,
    "SetScrewStation": spec.SET_SCREW_STATION,
    "SetScrewTapStation": spec.SET_SCREW_STATION,
    "BoreDia": spec.BORE_DIA,
    "BoltCircleDia": joint.BOLT_CIRCLE_DIA,
    "ScrewHoleDia": spec.SCREW_HOLE_DIA,
    "OilHoleDia": spec.OIL_HOLE_DIA,
    "SetScrewTapDia": spec.SET_SCREW_TAP_DRILL_DIA,
}
# The reamed bore prints its reamer's size and no band; the spigot prints in
# parentheses with none.
_REFERENCE = spec.REFERENCE_DIMENSIONS
# The disc cluster stack's printed overall carries its symmetric band; the
# spigot's length prints plain.
_SYMMETRIC = {"HubLength": spec.HUB_LENGTH_BAND}


def _printed_box(name: str, anchor: tuple[float, float]) -> Box:
    """The estimated box of a kept dimension's whole text, centred on its
    text point: value and callouts."""
    value = f"{_NOMINAL[name] / IN:.{_places(name)}f}".lstrip("0")
    if name.endswith("Dia"):
        value = f"\u00d8{value}"
    if name in _REFERENCE:
        value = f"({value})"
    if name in _SYMMETRIC:
        value += f"\u00b1{_SYMMETRIC[name] / IN:.{_places(name)}f}".replace("0.", ".", 1)
    lines = [
        drawing.DIMENSION_CALLOUTS_ABOVE.get(name),
        value,
        drawing.DIMENSION_CALLOUTS_BELOW.get(name),
    ]
    text = "\n".join(line for line in lines if line)
    box = estimate_text_box(
        text,
        anchor=anchor,
        height=_CAP_M,
        reference=2,
        advance_ratio=_ADVANCE,
        line_spacing=_LINE_SPACING,
    )
    assert box is not None
    return box


def _note_box(text: str, top_left: tuple[float, float]) -> Box:
    box = estimate_text_box(
        text,
        anchor=top_left,
        height=_CAP_M,
        reference=0,
        advance_ratio=_ADVANCE,
        line_spacing=_LINE_SPACING,
    )
    assert box is not None
    return box


def _root_box() -> Box:
    """The spigot root's single-limit row, top-left anchored."""
    return _note_box(spec.SPIGOT_ROOT_CALLOUT, drawing.SPIGOT_ROOT_TEXT_XY)


def _all_boxes() -> dict[str, Box]:
    return {
        name: _printed_box(name, anchor)
        for keep in _VIEWS
        for name, anchor in keep.items()
    }


def _crossing_x(start, end, y: float) -> float:
    """Where the straight leader from ``start`` to ``end`` crosses height ``y``."""
    t = (y - start[1]) / (end[1] - start[1])
    assert 0.0 <= t <= 1.0
    return start[0] + t * (end[0] - start[0])


def test_turned_diameters_print_inline_beside_their_own_step_on_the_edge_view() -> None:
    """drawing-guidelines.md rule 11 (turned parts read like the lathe): the
    turned diameters sit on the edge view, not leader-piled through the face
    view's centre, each inline between its own extension lines and off the
    part, the body's inside the step's; the face view keeps the bore and the
    holes; no two texts on the sheet print over each other."""
    s = drawing._S
    axis_y = drawing.SIDE_CENTER[1]
    edge = Box(
        drawing.HUB_FRONT_X,
        axis_y - spec.FLANGE_DIA / 2.0 * s,
        drawing.SPIGOT_END_X,
        axis_y + spec.FLANGE_DIA / 2.0 * s,
    )
    flange_r = spec.FLANGE_DIA / 2.0 * s

    def face_gap(box: Box) -> float:
        """Clearance from ``box`` to the face view's flange circle."""
        cx, cy = drawing.END_CENTER
        nearest_x = min(max(cx, box.xmin), box.xmax)
        nearest_y = min(max(cy, box.ymin), box.ymax)
        return math.hypot(nearest_x - cx, nearest_y - cy) - flange_r

    assert set(drawing.END_KEEP) == {"BoreDia", "BoltCircleDia", "ScrewHoleDia"}
    boxes = _all_boxes()
    for name, diameter in (
        ("HubDia", spec.HUB_DIA),
        ("StepDia", spec.STEP_DIA),
        ("SpigotDia", spec.SPIGOT_DIA),
        ("FlangeDia", spec.FLANGE_DIA),
    ):
        half = diameter / 2.0 * s
        assert axis_y - half < boxes[name].ymin, name
        assert boxes[name].ymax < axis_y + half, name
    # The body's size nearer the hub, the step's outside it, so the body's
    # extension lines end before the step's dimension line.
    assert boxes["StepDia"].xmax + 0.004 <= boxes["HubDia"].xmin
    assert boxes["HubDia"].xmax <= drawing.HUB_FRONT_X - 0.004
    for name in drawing.SIDE_KEEP:
        assert boxes[name].gap(edge) >= 0.004, name
    for name in drawing.END_KEEP:
        assert face_gap(boxes[name]) >= 0.004, name
    assert boxes["StepDia"].xmin >= drawing.DATUM_A_SYMBOL[0] + 0.010
    # The flange thickness and its function stand below the part wholly
    # right of the flange's extension lines.
    assert boxes["FlangeThick"].xmin > drawing._side_x(0.0) + 0.002
    assert boxes["FlangeThick"].ymax < edge.ymin
    # The spigot's text and callout end clear of the flange's dimension line.
    assert boxes["SpigotDia"].xmax < drawing.SIDE_KEEP["FlangeDia"][0] - 0.004
    clashes = [
        (a, b)
        for a, b in itertools.combinations(sorted(boxes), 2)
        if boxes[a].overlaps(boxes[b], tol=0.0)
    ]
    assert clashes == []


def test_lengths_run_from_the_flange_rear_face_in_rows_above_the_part() -> None:
    """Rule 10 and 11: the station, the step's length and the spigot's run
    from the flange's rear face, the shorter inside: the station and the
    spigot's length on the first row, the step's on the second, the overall
    outermost on the third.  The station's text stands left of the step's
    extension line, between it and the hub front face's, with air to both;
    the step's text between its own extension lines."""
    boxes = _all_boxes()
    keep = drawing.SIDE_KEEP
    rows = drawing._LENGTH_ROWS
    assert keep["SetScrewStation"][1] == keep["SpigotLength"][1] == rows[0]
    assert keep["StepLength"][1] == rows[1]
    assert keep["HubLength"][1] == rows[2]
    assert rows[0] < rows[1] < rows[2]
    assert rows[0] > drawing.AXIS_Y + spec.FLANGE_DIA / 2.0 * drawing._S
    station_x = drawing._side_x(spec.SET_SCREW_Z)
    rear_x = drawing._side_x(0.0)
    assert drawing._STATION_X == pytest.approx(station_x)
    assert drawing.STEP_FRONT_X == pytest.approx(drawing._side_x(-spec.STEP_LENGTH))
    assert drawing.HUB_FRONT_X < drawing.STEP_FRONT_X < station_x < rear_x
    station = boxes["SetScrewStation"]
    assert station.xmin >= drawing.HUB_FRONT_X + 0.0015
    assert station.xmax <= drawing.STEP_FRONT_X - 0.0015
    step = boxes["StepLength"]
    assert drawing.STEP_FRONT_X + 0.002 <= step.xmin
    assert step.xmax <= rear_x - 0.002
    assert step.ymin >= station.ymax + 0.004
    assert boxes["HubLength"].ymin >= step.ymax + 0.004
    assert boxes["HubLength"].xmin > drawing.SPIGOT_END_X
    assert boxes["HubLength"].ymin > boxes["SpigotLength"].ymax
    assert boxes["SpigotLength"].xmin > drawing.SPIGOT_END_X
    notes = _note_box(drawing.NOTES_TEXT, drawing.NOTES_XY)
    for name in ("SetScrewStation", "StepLength", "HubLength"):
        assert notes.gap(boxes[name]) >= 0.003, name


def test_the_oil_hole_leader_rises_through_the_step_crossing_no_dimension() -> None:
    """The oil hole's size stands below-left of the hole, under the part, its
    block ending left of the hole, so its leader rises steeply to the hole
    from the block's lower-right corner, entering through the base step's
    underside, crossing no dimension line (the lengths all print above)."""
    s = drawing._S
    axis_y = drawing.AXIS_Y
    boxes = _all_boxes()
    hole = (drawing._STATION_X, axis_y)
    shoulder = drawing._OIL_HOLE_SHOULDER
    assert boxes["OilHoleDia"].ymax < axis_y - spec.FLANGE_DIA / 2.0 * s
    assert boxes["OilHoleDia"].xmax <= shoulder[0] + 1e-9 < hole[0]
    crossing = _crossing_x(shoulder, hole, axis_y - spec.STEP_DIA / 2.0 * s)
    assert drawing.STEP_FRONT_X + 0.002 < crossing < drawing._side_x(-spec.FLANGE_THICK)
    # Clear of the flange thickness's block and its dimension line's row.
    assert boxes["FlangeThick"].xmin > hole[0]
    below = {
        name
        for name, (_x, y) in drawing.SIDE_KEEP.items()
        if y < axis_y - spec.FLANGE_DIA / 2.0 * s
    }
    assert below == {"OilHoleDia", "FlangeThick"}


def _face_view_angle(point: tuple[float, float]) -> float:
    """Sheet direction (degrees counter-clockwise from +X, 0-360) from the
    face view's centre to ``point``."""
    cx, cy = drawing.END_CENTER
    return math.degrees(math.atan2(point[1] - cy, point[0] - cx)) % 360.0


def _ray_gap(a: float, b: float) -> float:
    """Angle between two rays from one point, degrees."""
    diff = abs(a - b) % 360.0
    return min(diff, 360.0 - diff)


def _line_gap(a: float, b: float) -> float:
    """Angle between two lines through one point, degrees."""
    diff = abs(a - b) % 180.0
    return min(diff, 180.0 - diff)


def test_the_bore_leader_runs_well_off_the_bolt_circle_diameter_line() -> None:
    """Machinist review 2026-11-24 (two runs of three; rule 14): hung
    below-right, the Ø.3135 bore's leader left the bore beside the Ø.70
    diameter's line and the two ran almost on top of each other through the
    face view.  SolidWorks lands the bore's arrow on the ray from the bore's
    centre to the block's shoulder, and the diameter's line runs through
    the centre toward its text, so the two, taken as lines, stand at least
    35 degrees apart.  The leader also keeps off both centrelines, the three
    screw holes and their centre marks, and datum A's leader, and its block
    hangs left of the shoulder, inside the border."""
    leader = _face_view_angle(drawing._BORE_SHOULDER)
    assert leader == pytest.approx(drawing._BORE_LEADER_DEG)
    bolt_circle = _face_view_angle(drawing.END_KEEP["BoltCircleDia"])
    assert _line_gap(leader, bolt_circle) >= 35.0
    # Positive control: the r1 shoulder, below-right at (.1235, axis - .108),
    # put the leader within 11 degrees of the diameter's line.
    old = _face_view_angle((0.1235, drawing.AXIS_Y - 0.108))
    assert _line_gap(old, bolt_circle) < 35.0
    for centreline in (0.0, 90.0):
        assert _line_gap(leader, centreline) >= 12.0
    assert _ray_gap(leader, _face_view_angle(drawing.DATUM_A_SYMBOL)) >= 35.0
    # The face view shows model +X up and +Y right: a pattern angle a lands
    # at 90 - a on the sheet (the holes at 90, 330 and 210 degrees).  Each
    # hole's centre stands off the leader's ray by more than its radius and
    # its centre mark's reach.
    s = drawing._S
    bc_r = joint.BOLT_CIRCLE_DIA / 2.0 * s
    for model_deg in joint.SCREW_ANGLES_DEG:
        hole = (90.0 - model_deg) % 360.0
        miss = min(_ray_gap(leader, hole), 90.0)
        offset = bc_r * math.sin(math.radians(miss))
        assert offset >= joint.SCREW_HOLE_DIA / 2.0 * s + 0.010, hole
    # The block's near end is its lower-right corner, the shoulder.
    box = _printed_box("BoreDia", drawing.END_KEEP["BoreDia"])
    assert box.xmax <= drawing._BORE_SHOULDER[0] + 1e-9
    assert box.xmin >= _INNER_BORDER.xmin + 0.003
    title = DRAWING_TEMPLATES[drawing.SPEC.layout]
    assert box.xmax < title.title_block_left_m and box.ymin > title.title_block_top_m


# The sheet's inner border.
_INNER_BORDER = Box(0.0127, 0.0127, 0.4191, 0.2667)


def _view_a_outline() -> list[Box]:
    """VIEW A's turned silhouette, one box a diameter (model +X up, -Z
    right)."""
    xy = drawing._view_a_xy
    spans = (
        (spec.SPIGOT_DIA, 0.0, spec.SPIGOT_LENGTH),
        (spec.FLANGE_DIA, -spec.FLANGE_THICK, 0.0),
        (spec.STEP_DIA, -spec.STEP_LENGTH, -spec.FLANGE_THICK),
        (spec.HUB_DIA, spec.HUB_FRONT_Z, -spec.STEP_LENGTH),
    )
    boxes = []
    for dia, z0, z1 in spans:
        (xa, ya), (xb, yb) = xy(-dia / 2.0, z0), xy(dia / 2.0, z1)
        boxes.append(Box(min(xa, xb), min(ya, yb), max(xa, xb), max(ya, yb)))
    return boxes


def test_view_a_is_the_projection_along_the_face_views_arrow() -> None:
    """Rule 9: the tap on -Y shows in no principal view (the edge view sees
    the oil hole on +Y at the same station), and a standard tap through into
    the bore is fully defined by its callout, so a removed VIEW A, lettered
    on the face view, sees it end-on; no section is cut.  The arrow lies on
    the face view's horizontal centreline at the -Y side (model +Y right),
    pointing right along the sight; the view stands as that projection
    would, model +X up and the hub front to the right, at the sheet's
    scale."""
    assert drawing.VIEW_A_LABEL == "VIEW A"
    assert drawing.VIEW_SCALE == tuple(int(v) for v in drawing.SHEET_SCALE)
    assert drawing.END_VIEW_ANGLE == pytest.approx(-math.pi / 2.0)
    (letter_x, letter_y), tip = drawing.VIEW_A_ARROW
    flange_r = spec.FLANGE_DIA / 2.0 * drawing._S
    assert tip[1] == drawing.AXIS_Y
    assert tip[0] == pytest.approx(drawing.END_CENTER[0] - flange_r - drawing.VIEW_ARROW_TIP_GAP)
    assert letter_x + drawing.VIEW_LETTER_WIDTH + drawing.VIEW_ARROW_LEADER == pytest.approx(tip[0])
    assert letter_y - drawing.VIEW_LETTER_HEIGHT / 2.0 == pytest.approx(tip[1])
    assert letter_x >= _INNER_BORDER.xmin + 0.003
    letter = Box(
        letter_x, letter_y - drawing.VIEW_LETTER_HEIGHT,
        letter_x + drawing.VIEW_LETTER_WIDTH, letter_y,
    )
    for name, box in _all_boxes().items():
        assert letter.gap(box) >= 0.005, name
    # The tap, end-on on the hub axis at its station, inside the step.
    xy = drawing._view_a_xy
    tap = xy(0.0, spec.SET_SCREW_Z)
    assert tap[1] == drawing.VIEW_A_CENTER[1]
    assert xy(0.0, spec.HUB_FRONT_Z)[0] > tap[0] > xy(0.0, spec.SPIGOT_LENGTH)[0]
    assert xy(0.0, -spec.STEP_LENGTH)[0] > tap[0] > xy(0.0, -spec.FLANGE_THICK)[0]
    assert xy(1.0, 0.0)[1] > xy(0.0, 0.0)[1]


def test_view_a_and_its_tap_callout_stand_in_the_free_field() -> None:
    """VIEW A stands under the face view, between the bore's block and the
    oil hole's, over the bottom border and left of the title block; the
    tap's callout hangs right of it and under it, its leader rising from
    the block's lower-left corner through the base step's underside short
    of the step's front corner (crossing neither the body's line nor the
    flange's) and right of the view's label."""
    s = drawing._S
    outline = _view_a_outline()
    view = Box(
        min(b.xmin for b in outline), min(b.ymin for b in outline),
        max(b.xmax for b in outline), max(b.ymax for b in outline),
    )
    boxes = _all_boxes()
    label = _note_box(drawing.VIEW_A_LABEL, drawing.VIEW_A_LABEL_XY)
    tap_box = boxes["SetScrewTapDia"]
    title = DRAWING_TEMPLATES[drawing.SPEC.layout]
    for box in (view, label, tap_box):
        assert box.xmin >= _INNER_BORDER.xmin + 0.003, box
        assert box.ymin >= _INNER_BORDER.ymin + 0.003, box
        assert box.xmax <= title.title_block_left_m - 0.005, box
    face_bottom = drawing.AXIS_Y - spec.FLANGE_DIA / 2.0 * s
    assert view.ymax <= face_bottom - 0.010
    assert label.ymax <= view.ymin - 0.002
    for name, box in boxes.items():
        if name in drawing.VIEW_A_KEEP:
            continue
        assert view.gap(box) >= 0.010, name
        assert label.gap(box) >= 0.005, name
    for part_box in outline:
        assert tap_box.gap(part_box) >= 0.004, part_box
    assert tap_box.gap(label) >= 0.004
    # The leader, shoulder to tap.
    xy = drawing._view_a_xy
    tap = xy(0.0, spec.SET_SCREW_Z)
    shoulder = drawing._SET_SCREW_TAP_SHOULDER
    assert (tap_box.xmin, tap_box.ymin) == pytest.approx(shoulder, abs=0.002)
    step_bottom = drawing.VIEW_A_CENTER[1] - spec.STEP_DIA / 2.0 * s
    body_bottom = drawing.VIEW_A_CENTER[1] - spec.HUB_DIA / 2.0 * s
    step_front_x = xy(0.0, -spec.STEP_LENGTH)[0]
    flange_front_x = xy(0.0, -spec.FLANGE_THICK)[0]
    enters = _crossing_x(shoulder, tap, step_bottom)
    assert flange_front_x + 0.001 < enters < step_front_x - 0.001
    assert _crossing_x(shoulder, tap, body_bottom) < step_front_x
    assert _crossing_x(shoulder, tap, label.ymax) >= label.xmax + 0.003


def test_view_a_dimensions_the_taps_station_from_the_flange_rear_face() -> None:
    """Machinist review, farm run 20261130T103659311Z (blocker, three runs
    of three): the tap's axial place stood on no dimension.  VIEW A prints
    its station from the flange's rear face at the edge view's .XXX, on a
    row over the flange, the text right of the tap's extension line and
    clear of the view, the face view and every other text."""
    s = drawing._S
    xy = drawing._view_a_xy
    rear, tap = xy(0.0, 0.0), xy(0.0, spec.SET_SCREW_Z)
    assert tap[0] - rear[0] == pytest.approx(spec.SET_SCREW_STATION * s)
    boxes = _all_boxes()
    station = boxes["SetScrewTapStation"]
    outline = _view_a_outline()
    for part_box in outline:
        assert station.gap(part_box) >= 0.004, part_box
    assert station.xmin >= tap[0] + 0.001
    assert station.ymin > drawing.VIEW_A_CENTER[1] + spec.FLANGE_DIA / 2.0 * s
    face_bottom = drawing.AXIS_Y - spec.FLANGE_DIA / 2.0 * s
    assert station.ymax <= face_bottom - 0.005
    for name, box in boxes.items():
        if name != "SetScrewTapStation":
            assert station.gap(box) >= 0.005, name


def test_registry_row_is_the_turned_brass_mha_159() -> None:
    row = _config.parts(part.PART_NAME)
    assert row["number"] == "MHA-PD-17"
    assert int(row["quantity"]) == 1
    assert "C36000" in row["material_specification"]
    assert row["material"] == part.MATERIAL
    assert row["tolerance_class"] == "machined_block"


def test_seat_bound_takes_full_depth_to_the_step() -> None:
    """codjiflo P2 (0247213): the sleeve prints only the full depth's MIN and
    the run-out's MAX, so a smaller cutter may cut full depth to the step.
    The seat's lower bound is then the whole form gap at every step corner."""
    sleeve = spec.SLEEVE
    assert sleeve.FULL_DEPTH_MAX >= sleeve.FACE_WIDTH + sleeve.FACE_WIDTH_BAND
    full_gap = [
        sleeve.step_seat_area_bounds_mm2(
            spec.SEAT_INNER_R,
            spec.SEAT_CONTACT_R,
            profile=profile,
            station_mm=station,
            full_depth_mm=station,
        )[0]
        for profile in sleeve.manufactured_profiles()
        for station in (
            sleeve.FACE_WIDTH - sleeve.FACE_WIDTH_BAND,
            sleeve.FACE_WIDTH + sleeve.FACE_WIDTH_BAND,
        )
    ]
    assert spec.SEAT_CONTACT_AREA == min(full_gap)
    assert spec.SEAT_CONTACT_AREA > 0.0


def _plane_face(normal: tuple[float, float, float], z_mm: float):
    from _gtol_face import FaceGeometry

    return FaceGeometry(None, 4001, (0.0, 0.0, 0.0, 0.0, 0.0, z_mm / 1000), normal, ())


def _cylinder_face(
    dia_mm: float,
    axis: tuple[float, float, float],
    centre_mm: tuple[float, float, float],
    half_length_mm: float,
):
    from _gtol_face import FaceGeometry

    r = dia_mm / 2
    half = [r if not a else half_length_mm for a in axis]
    box = tuple(
        value / 1000
        for value in (
            *(c - h for c, h in zip(centre_mm, half)),
            *(c + h for c, h in zip(centre_mm, half)),
        )
    )
    origin = tuple(c / 1000 for c in centre_mm)
    return FaceGeometry(None, 4002, (*origin, *axis, r / 1000), None, box)


def test_the_hub_declares_one_owner_per_face() -> None:
    """Every face the model carries, synthesised from the spec, has exactly
    the owner its feature names."""
    import export_features

    manifest = export_features.requirement_manifest("pd_transgear_disc_hub")
    names = list(manifest["features"])
    assert names == [
        "front_face",
        "spigot_end",
        "flange_rear_face",
        "flange_front_face",
        "flange",
        "spigot",
        "step",
        "hub_body",
        "bore",
        "bore_mouths",
        "flange_hole_1",
        "flange_hole_2",
        "flange_hole_3",
        "set_screw_tap",
        "oil_hole",
    ]
    step_r = spec.STEP_DIA / 2.0
    wall_mid = (step_r + spec.BORE_DIA / 2.0) / 2.0
    wall_half = (step_r - spec.BORE_DIA / 2.0) / 2.0
    faces = {
        "front_face": _plane_face((0.0, 0.0, -1.0), spec.HUB_FRONT_Z),
        "spigot_end": _plane_face((0.0, 0.0, 1.0), spec.SPIGOT_LENGTH),
        "flange_rear_face": _plane_face((0.0, 0.0, 1.0), 0.0),
        "flange_front_face": _plane_face((0.0, 0.0, -1.0), -spec.FLANGE_THICK),
        "flange": _cylinder_face(
            spec.FLANGE_DIA,
            (0, 0, 1),
            (0, 0, -spec.FLANGE_THICK / 2),
            spec.FLANGE_THICK / 2,
        ),
        "spigot": _cylinder_face(
            spec.SPIGOT_DIA,
            (0, 0, 1),
            (0, 0, spec.SPIGOT_LENGTH / 2),
            spec.SPIGOT_LENGTH / 2,
        ),
        "step": _cylinder_face(
            spec.STEP_DIA,
            (0, 0, 1),
            (0, 0, -(spec.FLANGE_THICK + spec.STEP_LENGTH) / 2),
            (spec.STEP_LENGTH - spec.FLANGE_THICK) / 2,
        ),
        "hub_body": _cylinder_face(
            spec.HUB_DIA,
            (0, 0, 1),
            (0, 0, (spec.HUB_FRONT_Z - spec.STEP_LENGTH) / 2),
            spec.HUB_BODY_LENGTH / 2,
        ),
        "bore": _cylinder_face(
            spec.BORE_DIA,
            (0, 0, 1),
            (0, 0, spec.SPIGOT_LENGTH - spec.HUB_LENGTH / 2),
            spec.HUB_LENGTH / 2,
        ),
        "set_screw_tap": _cylinder_face(
            spec.SET_SCREW_TAP_DRILL_DIA,
            (0, 1, 0),
            (0, -wall_mid, spec.SET_SCREW_Z),
            wall_half,
        ),
        "oil_hole": _cylinder_face(
            spec.OIL_HOLE_DIA, (0, 1, 0), (0, wall_mid, spec.SET_SCREW_Z), wall_half
        ),
    }
    for index, (x, y) in enumerate(joint.screw_centres(), 1):
        faces[f"flange_hole_{index}"] = _cylinder_face(
            joint.SCREW_HOLE_DIA,
            (0, 0, 1),
            (x, y, -spec.FLANGE_THICK / 2),
            spec.FLANGE_THICK / 2,
        )
    selectors = export_features.feature_selectors("pd_transgear_disc_hub")
    from _gtol_face import FaceGeometry

    # Both bore mouths' 45° chamfer cones (half-angle at ConeParams2's [7]).
    for z in (spec.SPIGOT_LENGTH, spec.HUB_FRONT_Z):
        cone = FaceGeometry(
            None,
            4003,
            (0.0, 0.0, z / 1000, 0.0, 0.0, 1.0, spec.BORE_DIA / 2000, math.radians(45.0)),
            None,
            (),
        )
        owners = [
            owner
            for owner, specs in selectors.items()
            if any(selector.matches(cone) for selector in specs)
        ]
        assert owners == ["bore_mouths"], z
    for name, face in faces.items():
        owners = [
            owner
            for owner, specs in selectors.items()
            if any(selector.matches(face) for selector in specs)
        ]
        assert owners == [name], name


def test_hub_feature_bands_are_the_printed_ones() -> None:
    import export_features

    features = export_features.requirement_manifest("pd_transgear_disc_hub")["features"]

    def band(low: float, high: float) -> object:
        return pytest.approx([low * IN, high * IN], abs=1e-6)

    assert features["spigot_end"]["length"] == band(0.538, 0.540)
    assert features["spigot_end"]["length_from"] == "front_face"
    assert features["spigot_end"]["perpendicularity_max"] == pytest.approx(0.001 * IN)
    assert features["flange_rear_face"]["perpendicularity_max"] == pytest.approx(
        0.001 * IN
    )
    assert features["flange_rear_face"]["perpendicularity_datum"] == "A"
    assert features["flange_front_face"]["thickness"] == band(0.055, 0.065)
    assert features["flange"]["dia"] == band(0.83, 0.85)
    assert "dia" not in features["spigot"]
    assert features["spigot"]["dia_ref"] == pytest.approx(0.477 * IN)
    assert features["spigot"]["diametral_clearance"] == pytest.approx(
        [0.003 * IN, 0.005 * IN]
    )
    assert features["spigot"]["fit"] == "clearance"
    assert features["spigot"]["length"] == band(0.139, 0.149)
    assert features["spigot"]["root_radius_max"] == pytest.approx(0.004 * IN)
    step = features["step"]
    assert step["dia"] == band(0.53, 0.55)
    assert step["length"] == band(0.20, 0.22)
    # Its length is its front face's distance from the flange's rear face.
    assert step["at"] == pytest.approx([0.0, 0.0, -spec.STEP_LENGTH])
    assert step["axis"] == [0.0, 0.0, 1.0]
    assert (step["length_from"], step["nominal_dia"]) == (
        "flange_rear_face",
        pytest.approx(spec.STEP_DIA),
    )
    assert features["hub_body"]["dia"] == band(0.43, 0.45)
    assert features["hub_body"]["length_nominal"] == pytest.approx(0.185 * IN)
    bore = features["bore"]
    # The reamed bore prints no band: its band is marked analysis-only.
    assert bore["dia"] == band(0.3135, 0.3140)
    assert bore["dia_basis"] == "analysis"
    assert (bore["process"], bore["thru"], bore["mate"], bore["datum"]) == (
        "ream",
        True,
        "MHA-PD-10",
        "A",
    )
    assert bore["wall_min"] == pytest.approx(0.038 * IN)
    for index in (1, 2, 3):
        hole = features[f"flange_hole_{index}"]
        assert hole["dia"] == band(0.067, 0.071)
        assert hole["bolt_circle_dia"] == band(0.69, 0.71)
        assert hole["rim_wall_min"] == pytest.approx(0.004 * IN)
        assert (hole["process"], hole["thru"], hole["count"]) == ("drill", True, 3)
        x, y, z = hole["at"]
        assert math.hypot(x, y) == pytest.approx(0.35 * IN) and z == 0.0
    tap = features["set_screw_tap"]
    assert tap["thread"] == "#0-80 UNF-2B"
    assert tap["dia"] == pytest.approx(
        [spec.SET_SCREW_TAP_DRILL_DIA, spec.SET_SCREW_TAP_DRILL_DIA + DRILL_PLUS]
    )
    assert tap["station"] == band(0.130, 0.140)
    assert tap["station_from"] == "flange_rear_face"
    assert (tap["process"], tap["into"], tap["angle_deg"]) == ("drill", "bore", 270.0)
    # Into the bore is its whole run (prechips: one of thru, into, drill_depth).
    assert "thru" not in tap
    assert tap["at"] == pytest.approx([0.0, -spec.STEP_DIA / 2.0, spec.SET_SCREW_Z])
    assert tap["axis"] == [0.0, 1.0, 0.0]
    assert tap["wall_min"] == pytest.approx(0.029 * IN)
    assert tap["view"] == "VIEW A"
    oil = features["oil_hole"]
    assert oil["dia"] == band(0.043, 0.047)
    assert (oil["made_at"], oil["into"], oil["mate"], oil["angle_deg"]) == (
        "assembly",
        "bore",
        "MHA-PD-10",
        90.0,
    )
    assert oil["at"] == pytest.approx([0.0, spec.STEP_DIA / 2.0, spec.SET_SCREW_Z])
    assert oil["station_nominal"] == pytest.approx(spec.SET_SCREW_STATION)
    assert oil["wall_min"] == pytest.approx(0.036 * IN)
    assert "process" not in oil


def test_hub_drawing_notes_are_the_three_numbered_notes() -> None:
    """Rule 7: at most four lines of notes, each one line, numbered as the
    callouts link them: the stack, then the bore's and the spigot's fit."""
    import export_features

    manifest = export_features.requirement_manifest("pd_transgear_disc_hub")
    lines = drawing.NOTES_TEXT.splitlines()
    assert manifest["notes"]["manufacturing"] == lines
    assert drawing.DRAWING_NOTES == drawing.NOTES_TEXT
    assert lines == [f"{n}. {text}" for n, text in spec.NOTE_TEXTS.items()]
    assert list(spec.NOTE_TEXTS) == [1, 2, 3]
    assert (spec.STACK_NOTE, spec.BORE_NOTE, spec.SPIGOT_NOTE) == (1, 2, 3)
    for name, note in (
        ("BoreDia", spec.BORE_NOTE),
        ("SpigotDia", spec.SPIGOT_NOTE),
        ("HubLength", spec.STACK_NOTE),
    ):
        assert f"SEE NOTE {note}" in drawing.DIMENSION_CALLOUTS_BELOW[name]
    # The spigot's length links the stack's note: it names the air its
    # third place holds (rule 3).
    assert drawing.DIMENSION_CALLOUTS_BELOW["SpigotLength"] == f"SEE NOTE {spec.STACK_NOTE}"
    # No callout links a note the sheet does not print.
    linked = set(re.findall(r"SEE NOTE (\d+)", _sheet_text()))
    assert linked == {"1", "2", "3"}
