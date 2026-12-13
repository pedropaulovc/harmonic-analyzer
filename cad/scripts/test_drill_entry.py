"""The drill-entry gate (drill_entry.py, traveler rule T21).

The geometry is MHA-PD-22's as it was on main before #3902 (frozen below:
the knurled press retired the flat pin, so the live spec no longer has it):
the .0615 flat-pin hole at .118 from the #11 bore's axis breaks into the bore
along its length, and the plan drilled it after the bore (owner 2026-11-29:
"this should have been caught by machinist review"). Each test moves one
thing and shows the gate follow it.
"""

from __future__ import annotations

import copy
import math
import tomllib
from types import SimpleNamespace

import pytest

import _process_plans
import drill_entry
from drill_entry import Cylinder, Hazard

COLLAR = "pd_transgear_drive_collar"
_Z = (0.0, 0.0, 1.0)
# pd_transgear_drive_collar_spec at b9b6e3c016 (mm).
collar = SimpleNamespace(
    OD=17.5,
    LENGTH=6.1722,
    PILOT_LENGTH=2.9016,
    BORE_DIA=4.8514,  # .191, the #11 drill
    FLAT_PIN_CENTRE=2.9972,  # .118 from the bore axis, along local -Y
    FLAT_PIN_HOLE_DIA=1.5621,  # .0615
    FLAT_PIN_FLOOR=2.032,  # .08 behind the front face
)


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


def _collar_plan() -> dict:
    """That collar plan's tool order (b9b6e3c016, after #3897): turned with no
    hole, then on the mill the dowel holes, the flat-pin hole in solid and
    the #11 bore last, then the bench."""
    def ops(*tools: tuple[str, str]) -> list[dict]:
        return [{"tool": tool, "drilling": drilling} for tool, drilling in tools]

    return {"setups": [
        {"operations": ops(("ar", "none"), ("cutoff", "none"))},
        {"operations": ops(
            ("spot", "none"), ("drill-43", "twist_drill"), ("reamer-0930", "none"),
            ("drill-53", "twist_drill"), ("reamer-0615", "none"), ("drill-11", "twist_drill"),
        )},
        {"operations": ops(("files", "none"), ("reamer-0615", "none"), ("arbor-press", "none"))},
    ]}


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


def test_a_hole_beside_a_slot_narrower_than_it_is_closed_by_the_far_wall():
    # A 1 mm slot (X 1 to 2) and, in solid beside it, a Ø3 hole at X−1 (0.5 mm
    # of wall to the slot): the far wall's face is within one diameter of the
    # hole, but past the near wall the metal starts again.
    near = drill_entry.Plane("HAF_F0001", (1.0, 0, 0), (1.0, 0, 0), (1.0, -10, 0), (1.0, 10, 10))
    far = drill_entry.Plane("HAF_F0002", (-1.0, 0, 0), (2.0, 0, 0), (2.0, -10, 0), (2.0, 10, 10))
    hole = Cylinder("hole", "hole", (-1.0, 0, 0), _Z, 1.5, 0.0, 10.0)
    assert drill_entry.hazards("p", [hole], [near, far]) == []
    # Moved to break into the slot, it is open to it, one-sided.
    into = Cylinder("hole", "hole", (0.0, 0, 0), _Z, 1.5, 0.0, 10.0)
    hazard = _only(drill_entry.hazards("p", [into], [near, far], {"HAF_F0001": "slot", "HAF_F0002": "slot"}))
    assert (hazard.condition, hazard.into) == ("side", ("slot",))


def test_a_step_wall_alongside_the_hole_is_a_side_not_an_entry():
    # A Ø3 hole whose top 5 mm runs beside a step's wall (56% open, constant),
    # then into the wider base: an open side, which no spot or flat answers.
    step = drill_entry.Plane("HAF_F0001", (1.0, 0, 0), (0.0, 0, 0), (0.0, -10, 5.0), (0.0, 10, 10))
    hole = Cylinder("hole", "hole", (0.3, 0, 0), _Z, 1.5, 0.0, 10.0)
    hazard = _only(drill_entry.hazards("p", [hole], [step], {"HAF_F0001": "step"}))
    assert (hazard.condition, hazard.into) == ("side", ("step",))


def test_a_hole_drilled_at_assembly_is_not_the_traveler_s():
    cylinders = _collar()
    cylinders[2] = Cylinder(**{**cylinders[2].__dict__, "made_at": "assembly"})
    assert drill_entry.hazards(COLLAR, cylinders, []) == []


def test_a_hole_made_elsewhere_neither_hazards_nor_opens_another():
    # A match-drilled (pair_drill) hole is drilled with the other part, and an
    # assembly hole after the traveler: neither is cut when the collar's
    # flat-pin hole is, so the flat-pin hole is no longer open to them.
    for made_at in ("pair_drill", "assembly"):
        cylinders = _collar()
        cylinders[1] = Cylinder(**{**cylinders[1].__dict__, "made_at": made_at})
        assert drill_entry.hazards(COLLAR, cylinders, []) == []


def test_an_inclined_entry_is_an_entry_hazard_however_shallow():
    # A Ø3 hole drilled into a face sloped 15° off square: the point meets
    # the slope over 3·tan 15° = 0.8 mm, one-sided.
    slope = math.radians(15)
    normal = (0.0, -math.sin(slope), math.cos(slope))
    face = drill_entry.Plane("HAF_F0001", normal, (0, 0, 0), (-10, -10, -3), (10, 10, 3))
    hole = Cylinder("hole", "hole", (0, 0, -10.0), _Z, 1.5, 0.0, 10.0 + 1.5 * math.tan(slope))
    hazard = _only(drill_entry.hazards("p", [hole], [face], {"HAF_F0001": "slope"}))
    assert (hazard.condition, hazard.into) == ("entry", ("slope",))
    assert hazard.length_mm == pytest.approx(3 * math.tan(slope), rel=0.1)


def test_a_boss_elsewhere_on_the_part_does_not_blind_a_hole_beside_a_bore():
    # A rocker-arm-like part: a hub boss at the origin and, 20 mm away, a hole
    # breaking into a bore beside it. The hub bounds nothing out there.
    hub = Cylinder("hub_od", "boss", (0, 0, 0), _Z, 6.0, 0.0, 10.0)
    bore = Cylinder("rod_bore", "hole", (20.0, 0, 0), _Z, 2.0, 0.0, 10.0)
    hole = Cylinder("rod_hole", "hole", (22.5, 0, 0), _Z, 1.0, 0.0, 10.0)
    found = drill_entry.hazards("p", [hub, bore, hole], [])
    hazard = _only([h for h in found if h.hole == "rod_hole"])
    assert (hazard.condition, hazard.into) == ("side", ("rod_bore",))


def test_a_hole_both_entering_a_slope_and_breaking_into_a_bore_has_both_hazards():
    # pd_transgear_disc_hub's pin knockout: a sloped entry, then open to the
    # reamed bore mid-run.
    slope = math.radians(40)
    normal = (0.0, -math.sin(slope), math.cos(slope))
    face = drill_entry.Plane("HAF_F0001", normal, (0, 0, 0), (-10, -10, -10), (10, 10, 10))
    bore = Cylinder("bore", "hole", (1.8, 0, -5.0), (0, 1.0, 0), 1.6, -20.0, 20.0)
    hole = Cylinder("knockout", "hole", (0, 0, -12.0), _Z, 0.6, 0.0, 12.0 + 0.6 * math.tan(slope))
    found = drill_entry.hazards("p", [bore, hole], [face], {"HAF_F0001": "slope"})
    assert sorted((h.condition, h.into) for h in found if h.hole == "knockout") == [
        ("entry", ("slope",)), ("side", ("bore",)),
    ]


def test_a_pattern_feature_is_one_cylinder_per_axis_line():
    cylinder = lambda x: (  # noqa: E731
        drill_entry.SURFACE_CYLINDER, (x, 0, 0, 0, 0, 1, 0.0005), None,
        (x - 0.0005, -0.0005, 0, x + 0.0005, 0.0005, 0.002),
    )
    features = {"screw_holes": {"kind": "hole", "axis": [0, 0, 1], "faces": ["#1/F/HAF_F0001", "#2/F/HAF_F0002"]}}
    holes, _planes, _owner = drill_entry.geometry(features, {"HAF_F0001": cylinder(0.0), "HAF_F0002": cylinder(0.01)})
    assert [(h.name, h.origin[0]) for h in holes] == [("screw_holes[1]", 0.0), ("screw_holes[2]", 10.0)]


def test_a_feature_in_a_named_frame_has_its_axis_carried_to_the_model_frame():
    # dt_cone_pivot_post's body: axis +z in body_axis, whose z is the model's +y.
    wall = (
        drill_entry.SURFACE_CYLINDER, (0, 0, 0, 0, 1, 0, 0.02), None,
        (-0.02, 0, -0.02, 0.02, 0.09, 0.02),
    )
    frames = {"body_axis": {"origin": [0, 0, 0], "x": [1, 0, 0], "y": [0, 0, -1], "z": [0, 1, 0]}}
    features = {"body": {"kind": "outside_cylinder", "frame": "body_axis", "axis": [0, 0, 1], "faces": ["#1/F/HAF_F0001"]}}
    (body,), _planes, _owner = drill_entry.geometry(features, {"HAF_F0001": wall}, frames)
    assert body.axis == pytest.approx((0, 1, 0)) and body.end - body.start == pytest.approx(90.0)
    with pytest.raises(ValueError, match="not in the bundle's"):
        drill_entry.geometry(features, {"HAF_F0001": wall})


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


def test_drilled_first_refuses_the_bore_drilled_before_the_flat_pin_hole():
    # The pre-#3897 order: the #11 bore drilled before the #53 beside it.
    plan = copy.deepcopy(_collar_plan())
    plan["setups"][0]["operations"].insert(0, {"tool": "drill-11", "drilling": "twist_drill"})
    problems = drill_entry.verify(_drilled_first(), plan)
    assert problems and all("comes before" in p and "'drill-11'" in p for p in problems)


def test_drilled_first_refuses_a_drill_named_before_itself():
    plan = {"setups": [{"operations": [{"tool": "drill-53", "drilling": "twist_drill"}]}]}
    problems = drill_entry.verify({**_drilled_first(), "before": ["drill-53"]}, plan)
    assert problems and "comes before" in problems[0]


def test_a_setup_must_be_a_setup_id_string_not_an_int_or_flag():
    for bad in (True, 1, ""):
        declared = {**_drilled_first(), "setup": bad}
        assert "is not a setup id string" in drill_entry.verify(declared, _collar_plan())[0]


def test_drilled_first_needs_a_non_empty_before():
    for before in ([], "drill-11", [11]):
        declared = {**_drilled_first(), "before": before}
        assert "non-empty list" in drill_entry.verify(declared, _collar_plan())[0]


def test_every_twist_drill_op_loading_the_drill_must_carry_the_mitigation():
    plan = {
        "setups": [
            {"id": "spotted-setup", "operations": [{"tool": "spot"}, {"tool": "drill-1", "drilling": "twist_drill"}]},
            {"id": "other-setup", "operations": [{"tool": "drill-1", "drilling": "twist_drill"}]},
        ]
    }
    declared = {
        "plan": "p", "hole": "h", "condition": "entry", "mitigation": "spotted",
        "drill": "drill-1", "spot": "spot", "reason": "spotted",
    }
    # The second op, in Setup 2, has no spot before it.
    assert drill_entry.verify(declared, plan) == ["p/p:h: no op before Op 30 in its setup loads 'spot'"]
    # Naming the setup id the hole is drilled in scopes the check to it.
    assert drill_entry.verify({**declared, "setup": "spotted-setup"}, plan) == []
    assert "is not one of the plan's setups" in drill_entry.verify({**declared, "setup": "missing-setup"}, plan)[0]


def test_a_family_part_is_checked_against_its_own_operations():
    plan = {
        "parts": [
            {"id": "front", "file": "../../out/features/x_front/features.toml"},
            {"id": "back", "file": "../../out/features/x_back/features.toml"},
        ],
        "setups": [
            {"part": "back", "operations": [{"tool": "drill-1", "drilling": "twist_drill"}]},
            {"part": "front", "operations": [{"tool": "spot"}, {"tool": "drill-1", "drilling": "twist_drill"}]},
        ],
    }
    declared = {
        "plan": "x", "part": "x_front", "hole": "h", "condition": "entry", "mitigation": "spotted",
        "drill": "drill-1", "spot": "spot", "reason": "spotted",
    }
    assert drill_entry.verify(declared, plan) == []
    # The back's unspotted drilling is the back's, not the front's.
    assert drill_entry.verify({**declared, "part": "x_back"}, plan) == [
        "x/x_back:h: no op before Op 10 in its setup loads 'spot'"
    ]


def test_drilled_first_holds_when_the_bore_is_drilled_after():
    plan = copy.deepcopy(_collar_plan())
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
    assert any(message in problem for problem in drill_entry.verify(declared, _collar_plan()))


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
