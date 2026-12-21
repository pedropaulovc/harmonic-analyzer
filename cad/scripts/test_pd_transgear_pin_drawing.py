"""Offline contracts for the transgear pin (MHA-PD-23) and its drawing."""

from __future__ import annotations

import ast
import math
import re
from pathlib import Path

import pytest

import _config
import build_pd_transgear_pin as part
import draw_pd_transgear_pin as drawing
import pd_transgear_arm_geometry as arm
import pd_transgear_pin_callouts as callouts
import pd_transgear_pin_spec as spec
from _drawing_contract import PRECISION_MIGRATED_DRAWINGS, model_toleranced_dimensions
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_types import DrawingLayout
from _inch_wall_limits import WALL_TARGET_MM
from _printed_tolerance import (
    edge_break_chamfer_mm,
    edge_break_radius_mm,
    printed_band_mm,
)
from _surface_finish import MACHINED_UM


def test_required_drawing_paths() -> None:
    assert drawing.SLDDRW.as_posix().endswith("/slddrw/pd-transgear-pin.SLDDRW")
    assert drawing.PDF.as_posix().endswith("/pdf/pd-transgear-pin.pdf")
    assert drawing.PNG.as_posix().endswith("/png/pd-transgear-pin_drawing.png")
    row = DRAWINGS_BY_NAME["pd_transgear_pin"]
    assert row.script == Path(drawing.__file__).resolve()
    assert row.layout is DrawingLayout.LANDSCAPE
    assert Path(drawing.__file__).name in PRECISION_MIGRATED_DRAWINGS


def test_every_marked_dimension_prints_once_with_model_places() -> None:
    marked = set().union(*spec.DRAWING_DIMENSIONS.values())
    assert set(drawing.SIDE_KEEP) == marked
    assert {
        (feature, name)
        for feature, names in spec.DRAWING_PRECISION.items()
        for name in names
    } == {
        (feature, name)
        for feature, names in spec.DRAWING_DIMENSIONS.items()
        for name in names
    }


def test_no_dimension_carries_a_model_band() -> None:
    """With the ring groove retired (owner ruling 2026-11-30, #3902), no
    dimension carries a native band: the shank prints a reference Ø (made
    to fit, fit audit 2026-11-23), the tail a reference Ø under its thread,
    and the stations and the head land their places under the title
    block."""
    assert model_toleranced_dimensions(part) == {}
    assert spec.DRAWING_PRECISION_BY_NAME["ShankDia"] == 3
    assert spec.DRAWING_PRECISION_BY_NAME["TailDia"] == 3
    assert spec.DRAWING_PRECISION_BY_NAME["TailShoulderStation"] == 2
    assert spec.DRAWING_PRECISION_BY_NAME["TipDomeZ"] == 2
    assert spec.DRAWING_PRECISION_BY_NAME["HeadLand"] == 2


def test_the_tail_is_a_die_cut_4_40_under_the_shank() -> None:
    """Owner ruling 2026-11-30, #3902, design F: the tail is turned to the
    #4-40 die's major from the shoulder to the tip, under the shank's least
    Ø so the cluster slides on over it; the shoulder stands outside the
    arm; the full thread starts one runout ahead of the shoulder and leaves
    at least one runout's length before the tip dome."""
    assert spec.TAIL_THREAD == "#4-40" and spec.TAIL_THREAD_CLASS == "UNC-2A"
    assert spec.TAIL_DIA == pytest.approx(0.112 * 25.4)
    assert spec.TAIL_DIA < spec.DIA_MIN
    assert spec.TAIL_SHOULDER_STATION == pytest.approx(1.52 * 25.4)
    assert spec.TIP_STATION == pytest.approx(1.85 * 25.4)
    assert spec.TIP_DOME_R == pytest.approx(5.0 / 64.0 * 25.4)
    assert [x / 25.4 for x in spec.TIP_DOME_R_LIMITS] == pytest.approx([0.0625, 0.0938])
    assert spec.TAIL_THREAD_RUNOUT >= 1.5 * spec.TAIL_THREAD_PITCH - 1e-9
    low, high = spec.TAIL_FULL_THREAD_RANGE
    assert high - low >= spec.TAIL_THREAD_RUNOUT
    assert spec.TAIL_SHOULDER_STATION - spec.TAIL_SHOULDER_STATION_BAND > (
        arm.THICKNESS + arm.THICKNESS_BAND
    )
    # The die's major band: the requirement the traveler binds.
    step = _requirements()["step"]
    lo, hi = step.fields["dia"][0]
    assert lo / 25.4 == pytest.approx(0.1061) and hi / 25.4 == pytest.approx(0.1112)
    assert step.fields["thread"][0] == "#4-40 UNC"
    assert step.fields["thread_process"][0] == "die"
    # The thread runs the tail's length, banded by the two .XX stations
    # that bound it; the callout states the full thread to within the
    # spec's runout of the shoulder, the most the die leaves incomplete.
    assert {"thread_length", "thread_incomplete_max"} <= set(step.requirements)
    length = spec.TIP_STATION - spec.TIP_DOME_SAG - spec.TAIL_SHOULDER_STATION
    band = spec.TIP_STATION_BAND + spec.TAIL_SHOULDER_STATION_BAND
    assert step.fields["thread_length_nominal"][0] == pytest.approx(length)
    assert step.fields["thread_length"][0] == pytest.approx([length - band, length + band])
    assert step.fields["thread_incomplete_max"][0] == spec.TAIL_THREAD_RUNOUT
    assert step.precision["thread_incomplete_max"] == spec.TAIL_THREAD_RUNOUT_PLACES
    assert "FULL THREAD" in step.fields["callout"][0]
    assert "THREAD TO SHOULDER" not in step.fields["callout"][0]
    # The model's cosmetic thread runs from the tip dome back to the runout.
    assert part.TIP_ROOT_STATION == pytest.approx(spec.TIP_STATION - spec.TIP_DOME_SAG)
    assert part.V_PROFILE == pytest.approx(
        math.pi
        * (
            (spec.HEAD_DIA / 2.0) ** 2 * spec.HEAD_LAND
            + (spec.DIA / 2.0) ** 2 * spec.TAIL_SHOULDER_STATION
            + (spec.TAIL_DIA / 2.0) ** 2
            * (part.TIP_ROOT_STATION - spec.TAIL_SHOULDER_STATION)
        )
    )


def test_the_nut_engages_1_5d_of_full_thread_past_the_stated_runout() -> None:
    """The stated runout costs the MHA-PD-29 nut no engagement it needs
    (rule 18): the tail's full thread starts the runout ahead of the
    shoulder at its forward limit, the nut's rear face can stand on that
    runout at the tightest set gap, and the nut still engages 1.5D of full
    thread at every combination of its station and its length (no cut
    relief: the stated full-thread length adds no machining)."""
    import pd_transgear_front_nut_spec as nut
    import transgear_cluster_fit as fit

    full_start = (
        spec.TAIL_SHOULDER_STATION
        + spec.TAIL_SHOULDER_STATION_BAND
        + spec.TAIL_THREAD_RUNOUT
    )
    assert spec.TAIL_FULL_THREAD_RANGE[0] == pytest.approx(full_start)
    assert min(fit.NUT_REAR_STATION_RANGE) + nut.EDGE_BREAK_MAX < full_start
    assert nut.ENGAGEMENT_WORST >= nut.ENGAGEMENT_FLOOR_D * nut.THREAD_MAJOR - 1e-9


def _requirements():
    from _feature_requirements import requirements_for

    return requirements_for(drawing)


def test_the_head_land_holds_the_wall_target_at_its_printed_lower_limit() -> None:
    """Review of e0ac6477e (blocker): 1.20 at .XX let the retaining head go
    to 0.69.  At its printed lower limit the land holds the .080 target and
    still keeps a cylindrical rim past the largest edge break on both its
    edges, under the dome on top."""
    places = spec.DRAWING_PRECISION_BY_NAME["HeadLand"]
    lower = spec.HEAD_LAND - printed_band_mm(places, unit=spec.UNIT)
    assert spec.HEAD_LAND_MIN == pytest.approx(lower)
    assert lower >= WALL_TARGET_MM - 1e-9
    edge_break = max(
        edge_break_radius_mm(unit=spec.UNIT), edge_break_chamfer_mm(unit=spec.UNIT)
    )
    assert lower - 2.0 * edge_break > 0.0


def test_the_seat_root_radius_leaves_the_head_a_flat_seat() -> None:
    """Machinist review round 4: the head's seat gets its own root radius,
    well inside the .0375 step, so the head still bears on the arm's rear
    face past the ream mouth's break and its own rim break."""
    step = (spec.HEAD_DIA - spec.DIA_MAX) / 2.0
    assert 0.0 < spec.SEAT_FILLET_R < step / 4.0
    contact = (
        (spec.HEAD_DIA - printed_band_mm(2, unit=spec.UNIT)) / 2.0
        - edge_break_chamfer_mm(unit=spec.UNIT)
        - max(
            arm.PIN_BORE_DIA_MAX / 2.0 + arm.PIN_MOUTH_CHAMFER_LIMITS[1],
            spec.DIA_MAX / 2.0 + spec.SEAT_FILLET_R,
        )
    )
    assert spec.SEAT_CONTACT_WIDTH_MIN == pytest.approx(contact)
    assert contact > 0.0


def test_the_arm_rear_mouth_clears_the_seat_root_at_every_limit() -> None:
    # Codjiflo (#2124): a 45-degree mouth with a leg of at least R contains
    # the fillet's whole spandrel (it reaches R up the shank and R out on the
    # seat), so the head lands on the face; the title block's break has no
    # minimum, so the arm models and prints one.
    low, high = arm.PIN_MOUTH_CHAMFER_LIMITS
    assert low >= spec.SEAT_FILLET_R
    assert low == arm.PIN_MOUTH_CHAMFER < high
    assert high == pytest.approx(edge_break_chamfer_mm(unit=spec.UNIT))


def _below(name: str) -> str:
    return callouts.callouts_by_lane(callouts.CALLOUT_BELOW)[name]


def test_the_tail_prints_its_thread_under_a_reference_diameter() -> None:
    """The tail's Ø is the thread's blank: a reference under the #4-40
    UNC-2A callout (the knob shaft's THREAD TO RELIEF precedent); no groove,
    ring or shim survives on the sheet. The callout states the full thread
    to within the die's runout of the shoulder (machinist review, farm run
    4: a die cannot cut full thread to a dead shoulder .0065 over the
    major), so the sheet asks for nothing the die cannot make."""
    assert _below("TailDia") == (
        "#4-40 UNC-2A FULL THREAD\nTO WITHIN .04 OF SHOULDER"
    )
    # Rule 7: the thread and its extent, two rows under the reference Ø.
    assert len(callouts.callout_rows(_below("TailDia"))) == 2
    assert callouts.REFERENCE_TEXT[("PinProfile", "TailDia")] == {
        callouts.TEXT_PREFIX: "(<MOD-DIAM>",
        callouts.TEXT_SUFFIX: ")",
    }
    text = "\n".join(
        Path(module.__file__).read_text(encoding="utf-8")
        for module in (part, drawing, callouts)
    )
    for retired in ("GROOVE", "Groove", "RING_NUMBER", "SHIM_NUMBER"):
        assert retired not in text, retired
    assert "RING" not in callouts.DRAWING_NOTES
    assert "SHIM" not in callouts.DRAWING_NOTES


def test_the_part_authors_every_callout_on_a_marked_dimension() -> None:
    """The builder writes each lane on its source dimension and the drawing
    only reads it back (#1942): every authored dimension is one the part
    marks for the drawing and the sheet places."""
    marked = {
        (feature, name)
        for feature, names in spec.DRAWING_DIMENSIONS.items()
        for name in names
    }
    authored = {
        (feature, name)
        for feature, by_name in callouts.authored_text().items()
        for name in by_name
    }
    assert authored <= marked
    assert set(callouts.authored_by_name()) <= set(drawing.SIDE_KEEP)
    calls = _calls(drawing.__file__)
    assert "set_dimension_callouts" not in calls
    assert "set_dimension_text" not in calls
    assert "author_dimension_callouts" in _calls(part.__file__)


def test_the_tail_diameter_clears_the_shank_diameter_callout() -> None:
    """The shank's and the tail's reference Ø each stand over their own
    length, far enough apart that their callouts do not meet."""
    shank_x, shank_y = drawing.SIDE_KEEP["ShankDia"]
    tail_x, tail_y = drawing.SIDE_KEEP["TailDia"]
    assert drawing.TIP_X < tail_x < drawing.SHOULDER_X < shank_x < drawing.SEAT_X
    assert shank_x - tail_x > 0.060
    assert tail_y == pytest.approx(shank_y)


def test_the_part_notes_carry_no_assembly_step() -> None:
    """The press into the arm is the assembly's pin-pressed step (rule 24)."""
    assert "PRESSED" not in callouts.DRAWING_NOTES


@pytest.mark.parametrize(
    ("station", "machine_z"),
    [
        (0.0, -114.888),
        (spec.TAIL_SHOULDER_STATION, -153.496),
        (spec.LENGTH, -161.878),
    ],
)
def test_the_pin_sits_at_its_machine_stations(station: float, machine_z: float) -> None:
    assert spec.HEAD_SEAT_MACHINE_Z - station == pytest.approx(machine_z, abs=1e-9)
    assert spec.TAIL_SHOULDER_MACHINE_Z == pytest.approx(-153.496, abs=1e-9)


def test_the_shoulder_station_runs_from_the_head_seat() -> None:
    """The shoulder's station prints from the seat, value only (rule 7), and
    no necessity register is left: every band under the title block that
    needed one was the retired groove's."""
    import machinist_necessity

    x, _ = drawing.SIDE_KEEP["TailShoulderStation"]
    assert x == pytest.approx((drawing.SEAT_X + drawing.SHOULDER_X) / 2.0)
    assert "TailShoulderStation" not in callouts.authored_by_name()
    assert (
        machinist_necessity.load_necessity(
            Path(_config.__file__).resolve().parents[1] / "config", "pd_transgear_pin"
        )
        == ()
    )


def test_the_dome_heights_and_the_overall_print_as_references() -> None:
    """Rule 10: the overall and both dome heights read off the sheet, as
    references the radii already set."""
    assert callouts.REFERENCE_TEXT == {
        **{
            (feature, name): {callouts.TEXT_PREFIX: "(", callouts.TEXT_SUFFIX: ")"}
            for feature, name in (
                ("HeadDomeProfile", "HeadDomeSagDim"),
                ("TipDomeProfile", "TipDomeSagDim"),
            )
        },
        # Fit audit 2026-11-23: the shank is made to fit its mates' reamed
        # bores (note 1); its Ø is a reference.  The tail's Ø is its
        # thread's blank.
        **{
            ("PinProfile", name): {
                callouts.TEXT_PREFIX: "(<MOD-DIAM>",
                callouts.TEXT_SUFFIX: ")",
            }
            for name in ("ShankDia", "TailDia")
        },
    }
    assert spec.DRAWING_PRECISION["HeadDomeProfile"]["HeadDomeSagDim"] == 2
    assert spec.DRAWING_PRECISION["TipDomeProfile"]["TipDomeSagDim"] == 2
    assert spec.DRAWING_REFERENCE_PRECISION == 2
    # The overall's row stands under the stations' rows.
    assert (
        drawing.OVERALL_TEXT_XY[1]
        < drawing.SIDE_KEEP["TailShoulderStation"][1] - 0.020
    )


def test_the_shank_carries_the_one_machined_finish() -> None:
    (shank,) = spec.SURFACE_FINISHES
    assert shank.key == "journal"
    assert shank.roughness_um == MACHINED_UM
    assert shank.face.diameter_mm == spec.DIA
    assert 0.0 < shank.face.contains_z_mm < spec.TAIL_SHOULDER_STATION


def test_notes_fit_the_sheet_limits() -> None:
    lines = callouts.DRAWING_NOTES.splitlines()
    starts = [index for index, line in enumerate(lines) if not line.startswith(" ")]
    for start, end in zip(starts, [*starts[1:], len(lines)]):
        assert end - start <= 4
    assert all(len(line) <= 70 for line in lines)


def test_note_1_names_each_mate_by_part_name_and_number() -> None:
    """Machinist review of farm run 20261130T215040293Z (rule 4): note 1
    named the shank's three mates by number only.  Each mate prints its
    paper-drive BOM name beside the spec's number, which is the registry's."""
    import draw_pd_paper_drive_assembly as paper_drive

    for stem, name in callouts.MATE_NAMES.items():
        assert name == paper_drive.BOM_DESCRIPTIONS[stem].split(",")[0], stem
    stems = (*callouts.RUNNING_MATE_STEMS, callouts.ARM_STEM)
    assert set(stems) == set(callouts.MATE_NAMES)
    numbers = (*spec.RUNNING_MATES, spec.ARM_NUMBER)
    assert [_config.parts(stem)["number"] for stem in stems] == list(numbers)
    notes = " ".join(line.strip() for line in callouts.DRAWING_NOTES.splitlines())
    for stem, number in zip(stems, numbers, strict=True):
        assert f"{callouts.MATE_NAMES[stem]} {number}" in notes, stem
    assert callouts.DRAWING_NOTES.splitlines() == [
        "1. SHANK: TURN LAST TO BORES OF FEED SLEEVE MHA-PD-10,",
        "    TRANSGEAR REAR BUSHING MHA-PD-24: EACH TURNS FREE, NO SHAKE.",
        f"    BONDED IN TRANSGEAR ARM MHA-PD-18, {spec.RETAINING_COMPOUND},",
        "    CLEARANCE .0010-.0025: SLIDES IN BY HAND.",
    ]
    # Rules 4, 7, 25: the head is turned to Ø.20 ±.01, so no "1/4 IN BAR STOCK
    # OK." allowance may appear in the sheet notes.
    assert "STOCK OK" not in callouts.DRAWING_NOTES
    assert "1/4" not in callouts.DRAWING_NOTES


def test_head_dome_height_clears_head_dia_arrow_and_head_land() -> None:
    """Rule 14: HeadDomeSagDim sits clear below HeadDia's lower outside arrow
    stem (below HEAD_DIA/2) and cleanly above the HeadLand row."""
    _sag_x, sag_y = drawing.SIDE_KEEP["HeadDomeSagDim"]
    _land_x, land_y = drawing.SIDE_KEEP["HeadLand"]
    head_bottom_y = drawing._sheet_y(-spec.HEAD_DIA / 2.0)
    # HeadDia's outside lower arrowhead + tail runs ~6.5 mm below the head;
    # keep >= 17 mm below the head bottom and >= 10 mm above HeadLand.
    assert head_bottom_y - sag_y >= 0.017
    assert sag_y - land_y >= 0.010


def test_the_one_diameter_shank_is_bonded_in_the_arm_and_runs_in_its_mates() -> None:
    """Owner ruling 2026-11-24, fit audit question 4: the pin has one
    diameter under its head, a slip fit bonded in the arm's ream with the
    retaining compound the note names; nothing presses.  The gap sits inside
    the compound's fill, the bond's derated capacity covers the 60 lbf
    handling push and twice the drag the sleeve's nose passes the loose
    washer at the boss's largest radius (owner ruling 2026-11-30, #3902,
    design F), and the literals are the repository's."""
    import dt_pinion_arbor_geometry as arbor
    import sm_gooseneck_spring_joint as gooseneck

    for name in ("PRESS_INTERFERENCE", "PRESS_LAND_DIA", "PRESS_LAND_LENGTH"):
        assert not hasattr(spec, name), name
    assert "LandDia" not in callouts.authored_by_name()
    least, greatest = spec.BOND_GAP
    assert (least, greatest) == pytest.approx(
        (arm.PIN_BORE_DIA_MIN - spec.DIA_MAX, arm.PIN_BORE_DIA_MAX - spec.DIA_MIN)
    )
    assert 0.0 < least < greatest < spec.LOCTITE_638_GAP_MAX
    assert spec.BOND_LENGTH_MIN == pytest.approx(
        arm.THICKNESS
        - arm.THICKNESS_BAND
        - arm.PIN_MOUTH_CHAMFER_LIMITS[1]
        - edge_break_chamfer_mm(unit=spec.UNIT)
    )
    assert (
        spec.LOCTITE_638_SHEAR_MPA
        == arbor.LOCTITE_638_SHEAR_MPA
        == gooseneck.LOCTITE_638_SHEAR_MPA
    )
    assert (
        spec.BOND_TORQUE_MARGIN_MIN
        == arbor.BOND_TORQUE_MARGIN_MIN
        == gooseneck.BOND_TORQUE_MARGIN_MIN
    )
    # The gooseneck's steel and clearance factors, with a long land's 0.5.
    assert spec.BOND_FACTOR == pytest.approx(gooseneck.BOND_FACTOR * 0.5)
    assert spec.BOND_AXIAL_CAPACITY_N == pytest.approx(
        spec.LOCTITE_638_SHEAR_MPA
        * spec.BOND_FACTOR
        * math.pi
        * spec.DIA_MIN
        * spec.BOND_LENGTH_MIN
    )
    assert spec.BOND_AXIAL_CAPACITY_N > spec.BOND_AXIAL_DEMAND_N
    assert spec.BOND_TORQUE_DEMAND_NMM == pytest.approx(
        spec.BOND_FACE_FRICTION * spec.BOND_AXIAL_DEMAND_N * spec.BOND_DRAG_RADIUS
    )
    assert (
        spec.BOND_TORQUE_CAPACITY_NMM
        >= spec.BOND_TORQUE_MARGIN_MIN * spec.BOND_TORQUE_DEMAND_NMM
    )
    assert _below("ShankDia") == callouts.SHANK_CALLOUT
    assert (
        callouts.SHANK_CALLOUT.split("\n")[0] == f"SEE NOTE {callouts.SHANK_FIT_NOTE}"
    )
    assert callouts.DRAWING_NOTES.startswith(f"{callouts.SHANK_FIT_NOTE}. ")
    notes = " ".join(line.strip() for line in callouts.DRAWING_NOTES.splitlines())
    # Rule 23, on the member made last (fit batch review r2): the bond's
    # diametral clearance, inside the compound's gap, with the trial.
    assert (
        f"BONDED IN TRANSGEAR ARM {spec.ARM_NUMBER}, {spec.RETAINING_COMPOUND}, "
        "CLEARANCE .0010-.0025: SLIDES IN BY HAND."
    ) in notes
    assert 0.0025 * 25.4 < spec.LOCTITE_638_GAP_MAX
    assert all(number in callouts.DRAWING_NOTES for number in spec.RUNNING_MATES)
    assert "PRESS" not in callouts.DRAWING_NOTES
    assert "GROUND" not in callouts.DRAWING_NOTES


def test_the_shank_is_made_to_fit_and_prints_no_limits() -> None:
    """Fit audit 2026-11-23 (rule 4, made to fit): the shank's sentence in
    note 1 names the two mates and the acceptance by feel, and carries no
    size and no reason (machinist review r1 of the fit batch, rule 7: the
    reference size has no band to answer for; the bores' REAM callouts
    carry the necessity answers); the modelled clearance is an analysis
    result the stacks read and prints nowhere (machinist review of farm run
    6, #3902: under the note's link it repeated the bond's range as a
    running band), never as limits of size."""
    import pd_transgear_feed_pinion_spec as sleeve

    notes = " ".join(line.strip() for line in callouts.DRAWING_NOTES.splitlines())
    shank = notes[notes.index("SHANK:") : notes.index(" BONDED IN")]
    assert shank == (
        "SHANK: TURN LAST TO BORES OF FEED SLEEVE MHA-PD-10, "
        "TRANSGEAR REAR BUSHING MHA-PD-24: EACH TURNS FREE, NO SHAKE."
    )
    assert not re.search(r"\d*\.\d", shank)
    assert "KEEPS" not in callouts.DRAWING_NOTES
    assert not hasattr(callouts, "SHANK_NECESSITY")
    # Owner ruling 2026-11-24, fit audit question 5: the modelled shank in the
    # reamer's modelled bore, a range .0015 wide, read by the stacks.  The
    # shank's callout is the link alone (rule 7: note 1 states each fit).
    least, greatest = sleeve.BORE_DIAMETRAL_CLEARANCE
    assert (least, greatest) == spec.RUNNING_CLEARANCE
    assert (least, greatest) == pytest.approx((0.0010 * 25.4, 0.0025 * 25.4))
    assert callouts.SHANK_CALLOUT == "SEE NOTE 1"
    assert not hasattr(callouts, "RUNNING_CLEARANCE_TEXT")
    assert "RUNNING CLEARANCE" not in callouts.DRAWING_NOTES
    # Codjiflo on #3506 and its round 2: neither the callout's module nor
    # the drawing script imports a mate's spec, so a sleeve edit does not
    # re-key this part; the requirement reads the pin's own clearance.
    assert not hasattr(callouts, "SLEEVE")
    assert not hasattr(drawing, "SLEEVE")
    for module in (callouts, drawing):
        assert "pd_transgear_feed_pinion_spec" not in Path(module.__file__).read_text(
            encoding="utf-8"
        )
    # Printed on the pin only: neither bore's mate repeats the range.
    import pd_transgear_feed_pinion_callouts as sleeve_callouts
    import pd_transgear_rear_bushing_spec as rear_bushing

    for text in (
        rear_bushing.BORE_CALLOUT,
        *(value for value in vars(sleeve_callouts).values() if isinstance(value, str)),
    ):
        assert "CLEARANCE" not in text, text
    # Its top is the top of the shank's modelled band (owner ruling
    # 2026-11-24, fit audit question 5: "pin +0/-.0005").
    assert spec.DIA_MAX == pytest.approx(0.1250 * 25.4)


def test_registry_row_is_the_turned_steel_mha_179() -> None:
    row = _config.parts(part.PART_NAME)
    assert row["number"] == spec.PIN_NUMBER
    assert int(row["quantity"]) == 1
    assert row["material"] == part.MATERIAL
    assert row["tolerance_class"] == "machined_block"
    # No grinding is assumed (rule 4): the shank is turned to its band.
    assert row["finish"] == "oiled"
    assert "grind" not in row["process"]


def _calls(path: str) -> dict[str, ast.Call]:
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    return {
        node.func.id: node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }

