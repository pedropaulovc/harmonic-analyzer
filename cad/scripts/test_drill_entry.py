"""The drill-entry gate (drill_entry.py, traveler rule T21).

The geometry is MHA-PD-22's, from its spec: the .0615 flat-pin hole at .118
from the #11 bore's axis breaks into the bore along its length, and the plan
drilled it after the bore (owner 2026-11-29: "this should have been caught by
machinist review"). Each test moves one thing and shows the gate follow it.
"""

from __future__ import annotations

import copy
import math
import tomllib

import pytest

import _process_plans
import drill_entry
import pd_transgear_drive_collar_spec as collar
from drill_entry import Cylinder, Hazard

COLLAR = "pd_transgear_drive_collar"
_Z = (0.0, 0.0, 1.0)


def _collar(flat_pin_centre: float = collar.FLAT_PIN_CENTRE) -> list[Cylinder]:
    """The collar body, its bore and its flat-pin hole, in the model frame
    (seat face at Z0, the rear face at Z+LENGTH)."""
    return [
        Cylinder("outer", "outside_cylinder", (0, 0, 0), _Z, collar.OD / 2, 0.0, collar.LENGTH),
        Cylinder("bore", "hole", (0, 0, 0), _Z, collar.BORE_DIA / 2, -collar.PILOT_LENGTH, collar.LENGTH),
        Cylinder(
            "flat_pin_hole", "hole", (0, -flat_pin_centre, 0), _Z, collar.FLAT_PIN_HOLE_DIA / 2,
            collar.FLAT_PIN_FLOOR, collar.LENGTH,
        ),
    ]


def _only(found: list[Hazard]) -> Hazard:
    assert len(found) == 1, found
    return found[0]


def test_the_collar_flat_pin_hole_is_open_on_one_side_to_the_bore():
    hazard = _only(drill_entry.hazards(COLLAR, _collar(), []))
    assert (hazard.hole, hazard.condition, hazard.into) == ("flat_pin_hole", "side", ("bore",))
    # The pin's circle meets the bore's: its arc inside the bore spans 2·acos
    # of (d² + r² − R²) / 2dr.
    r, big, d = collar.FLAT_PIN_HOLE_DIA / 2, collar.BORE_DIA / 2, collar.FLAT_PIN_CENTRE
    arc = 2 * math.acos((d * d + r * r - big * big) / (2 * d * r)) / (2 * math.pi)
    assert hazard.open_fraction == pytest.approx(arc, abs=0.01)
    assert hazard.length_mm == pytest.approx(collar.LENGTH - collar.FLAT_PIN_FLOOR, rel=0.02)


def test_moving_the_flat_pin_hole_clear_of_the_bore_clears_the_hazard():
    clear = collar.BORE_DIA / 2 + collar.FLAT_PIN_HOLE_DIA / 2 + 0.05
    assert drill_entry.hazards(COLLAR, _collar(clear), []) == []


def test_a_side_open_under_the_fraction_passes(monkeypatch):
    # The #11 crossing the reamed flat-pin hole loses about 7.5 % of its wall:
    # under SIDE_FRACTION, so drilling the pin hole first leaves no hazard on
    # the bore; raising the fraction past the pin's 21 % clears that too.
    assert [h.hole for h in drill_entry.hazards(COLLAR, _collar(), [])] == ["flat_pin_hole"]
    monkeypatch.setattr(drill_entry, "SIDE_FRACTION", 0.25)
    assert drill_entry.hazards(COLLAR, _collar(), []) == []


def test_a_cross_hole_meeting_a_bore_on_its_axis_is_no_side_hazard():
    # A #43 radial hole from the outside down into a bore through its axis:
    # its exit into the bore is short and balanced.
    body = Cylinder("outer", "outside_cylinder", (0, 0, 0), _Z, 8.0, 0.0, 20.0)
    bore = Cylinder("bore", "hole", (0, 0, 0), _Z, 3.0, 0.0, 20.0)
    radial = Cylinder("tap", "threaded_hole", (0, 0, 10.0), (0.0, -1.0, 0.0), 1.13, -8.0, 0.0)
    found = drill_entry.hazards("p", [body, bore, radial], [])
    assert [h.condition for h in found] == ["entry"]  # the outside, not the bore


def test_a_cross_hole_in_a_round_enters_a_curved_face_and_a_flat_entry_does_not():
    rod = Cylinder("outer", "outside_cylinder", (0, 0, 0), _Z, 3.175, 0.0, 30.0)
    cross = Cylinder("cross", "hole", (0, 0, 15.0), (1.0, 0, 0), 0.8, -3.175, 3.175)
    hazard = _only(drill_entry.hazards("p", [rod, cross], []))
    assert (hazard.condition, hazard.into) == ("entry", ("outer",))
    # Drilled square into a flat end face instead: no slope, no hazard.
    axial = Cylinder("axial", "hole", (0, 0, 30.0), (0, 0, -1.0), 0.8, 0.0, 5.0)
    assert drill_entry.hazards("p", [rod, axial], []) == []


def test_a_hole_breaking_out_of_a_planar_side_wall_is_a_side_hazard():
    # A Ø3 hole whose centre sits 1 mm inside a block's +X face (normal +X at
    # X=1): the wall is open to that side along its whole depth.
    face = drill_entry.Plane("HAF_F0001", (1.0, 0, 0), (1.0, 0, 0), (1.0, -10, 0), (1.0, 10, 10))
    hole = Cylinder("edge_hole", "hole", (0, 0, 0), _Z, 1.5, 0.0, 10.0)
    hazard = _only(drill_entry.hazards("p", [hole], [face], {"HAF_F0001": "side_face"}))
    assert (hazard.condition, hazard.into) == ("side", ("side_face",))


def test_a_hole_drilled_at_assembly_is_not_the_traveler_s():
    cylinders = _collar()
    cylinders[2] = Cylinder(**{**cylinders[2].__dict__, "made_at": "assembly"})
    assert drill_entry.hazards(COLLAR, cylinders, []) == []


def test_geometry_reads_the_face_inventory_in_metres():
    features = {
        "bore": {
            "kind": "hole", "axis": [0, 0, 1], "nominal_dia": 4.8514,
            "faces": ["#1/ADVANCED_FACE[1]/HAF_F0007", "#2/ADVANCED_FACE[2]/HAF_F0007"],
        },
        "rear": {"kind": "face", "faces": ["#3/ADVANCED_FACE[3]/HAF_F0003"]},
    }
    faces = {
        "HAF_F0007": (
            drill_entry.SURFACE_CYLINDER, (0, 0, -0.0101, 0, 0, 1, 0.0024257),
            None, (-0.0024257, -0.0024257, -0.0029016, 0.0024257, 0.0024257, 0.0061722),
        ),
        "HAF_F0003": (
            drill_entry.SURFACE_PLANE, (0, 0, -1, 0, 0, 0.0061722), (0, 0, 1),
            (-0.00875, -0.00875, 0.0061722, 0.00875, 0.00875, 0.0061722),
        ),
    }
    (bore,), (rear,), owner = drill_entry.geometry(features, faces)
    assert bore.radius == pytest.approx(2.4257)
    assert bore.end - bore.start == pytest.approx(6.1722 + 2.9016)
    assert rear.point[2] == pytest.approx(6.1722) and rear.normal == (0, 0, 1)
    assert owner == {"HAF_F0007": "bore", "HAF_F0003": "rear"}


def _plan(stem: str) -> dict:
    return tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))


def _drilled_first(plan: str = COLLAR) -> dict:
    return {
        "plan": plan, "hole": "flat_pin_hole", "condition": "side",
        "mitigation": "drilled_first", "drill": "drill-53", "before": ["drill-11"],
        "reason": "the flat-pin hole in solid, then the bore",
    }


def _ops_loading(plan: dict, tool: str) -> list[tuple[int, int]]:
    return [
        (s, o) for s, setup in enumerate(plan["setups"])
        for o, op in enumerate(setup.get("operations", ())) if op.get("tool") == tool
    ]


def test_the_collar_plan_does_not_bear_out_drilled_first():
    plan = _plan(COLLAR)
    # Unless the plan already drills the #53 first: then this test is moot.
    first_11 = _ops_loading(plan, "drill-11")[0]
    first_53 = _ops_loading(plan, "drill-53")[0]
    if first_53 < first_11:
        pytest.skip("the collar plan already drills the flat-pin hole before the bore")
    problems = drill_entry.verify(_drilled_first(), plan)
    assert len(problems) == 1 and "comes before" in problems[0] and "'drill-11'" in problems[0]


def test_drilled_first_holds_when_the_bore_is_drilled_after():
    plan = copy.deepcopy(_plan(COLLAR))
    for setup in plan["setups"]:
        for op in setup.get("operations", ()):
            if op.get("tool") == "drill-11":
                op["tool"] = "drill-11-moved"
    plan["setups"][-1]["operations"].append({"tool": "drill-11", "drilling": "twist_drill"})
    assert drill_entry.verify(_drilled_first(), plan) == []


def test_spotted_needs_the_spot_before_the_drill_in_its_setup():
    plan = copy.deepcopy(_plan("dt_crank_hub"))
    declared = {
        "plan": "dt_crank_hub", "hole": "pin_hole", "condition": "entry", "mitigation": "spotted",
        "drill": "drill-14", "spot": "spot", "reason": "spotted on the top line",
    }
    assert drill_entry.verify(declared, plan) == []
    for setup in plan["setups"]:
        setup["operations"] = [op for op in setup.get("operations", ()) if op.get("tool") != "spot"]
    assert "no op before" in drill_entry.verify(declared, plan)[0]


@pytest.mark.parametrize(
    "change, message",
    [
        ({"mitigation": "spotted", "spot": "spot"}, "do not belong"),
        ({"condition": "entry"}, "does not answer"),
        ({"reason": " "}, "no reason"),
        ({"drill": "drill-99"}, "no operation loads tool 'drill-99'"),
        ({"mitigation": "open", "issue": "3895", "drill": None, "before": None}, "is not '#<number>'"),
        ({"mitigation": "ruling", "ruling": "the agent says so", "drill": None, "before": None}, "quotes the owner"),
        ({"mitigation": "wishful"}, "is not one of"),
    ],
)
def test_a_malformed_declaration_is_refused(change, message):
    declared = {k: v for k, v in {**_drilled_first(), **change}.items() if v is not None}
    assert any(message in problem for problem in drill_entry.verify(declared, _plan(COLLAR)))


def _with_hazards(monkeypatch, found: list[Hazard]) -> None:
    monkeypatch.setattr(drill_entry, "part_hazards", lambda part, out: [h for h in found if h.part == part])


def test_check_refuses_an_undeclared_hazard_and_a_stale_declaration(monkeypatch, tmp_path):
    (hazard,) = [h for h in drill_entry.hazards(COLLAR, _collar(), [])]
    _with_hazards(monkeypatch, [hazard])
    refused = drill_entry.check(COLLAR, tmp_path, declarations=[])
    assert len(refused) == 1 and "undeclared" in refused[0] and "flat_pin_hole" in refused[0]
    declared = {
        "plan": COLLAR, "hole": "flat_pin_hole", "condition": "side", "mitigation": "open",
        "issue": "#3895", "reason": "tracked",
    }
    assert drill_entry.check(COLLAR, tmp_path, declarations=[declared]) == []
    _with_hazards(monkeypatch, [])
    refused = drill_entry.check(COLLAR, tmp_path, declarations=[declared])
    assert len(refused) == 1 and "no such hazard" in refused[0]


def test_every_declaration_names_an_enrolled_plan_and_holds_against_it():
    declarations = drill_entry.load_declarations()
    assert declarations
    problems = []
    for declared in declarations:
        stem = declared.get("plan")
        if stem not in _process_plans.TRAVELER_STEMS:
            problems.append(f"{stem}: not an enrolled plan")
            continue
        if declared.get("part", stem) not in _process_plans.part_stems(stem):
            problems.append(f"{stem}: {declared.get('part')} is not one of its parts")
        problems += drill_entry.verify(declared, _plan(stem))
    keys = [(d.get("plan"), d.get("part"), d.get("hole"), d.get("condition")) for d in declarations]
    assert len(keys) == len(set(keys)), "a hazard declared twice"
    assert problems == []
