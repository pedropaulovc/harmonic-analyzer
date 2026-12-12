"""No part or assembly saves construction geometry shown (#880).

A shown sketch, plane, axis, point or reference curve renders in the part's
images and in every assembly that places it: the drive-train isometric carried
grey dots and a line from them.  These tests drive the save-time check through
a fake feature tree, and pin the allowance list that may only shrink.
"""

from __future__ import annotations

import ast
import re
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest

import _bore_axis
import _part_save
import _rebuild
import _visibility
import build
import visibility_debt

SCRIPTS = Path(__file__).resolve().parent
HIDE, SHOWN = 1, 2

# The SolidWorks 2026 type library's dispids and invoke flags (1 method,
# 2 property get) for the members the save check and the shared walk read.
# Written out here, not read from ``_visibility``, so the fake checks the
# invocations recorded off the generated wrapper instead of mirroring them.
_DISPIDS = {
    (66304, 2): "FeatureManager",
    (65801, 1): "FirstFeature",
    (114, 1): "GetFeatures",
    (103, 1): "GetTypeName2",
    (91, 2): "Visible",
    (1, 2): "Name",
    (3, 1): "GetNextFeature",
    (20, 1): "GetFirstSubFeature",
    (22, 1): "GetNextSubFeature",
}
# Every call on a fake dispatch is one COM round trip; tests clear it first.
_ROUND_TRIPS: Counter[str] = Counter()


class _Dispatch:
    """The raw IDispatch surface.  Each call counts as one round trip, so a
    hidden one (pywin32 reading type info, or a QueryInterface) shows up."""

    members: frozenset[str] = frozenset()

    def InvokeTypes(self, dispid, _lcid, flags, _ret, _arg_types, *args):
        _ROUND_TRIPS["InvokeTypes"] += 1
        member = _DISPIDS.get((dispid, flags))
        if member not in self.members:
            raise AssertionError(f"{type(self).__name__}: dispid {dispid} ({flags})")
        value = getattr(self, member)
        return value(*args) if callable(value) else value

    def GetIDsOfNames(self, _lcid, name):
        _ROUND_TRIPS["GetIDsOfNames"] += 1
        return {member: dispid for (dispid, _), member in _DISPIDS.items()}[name]

    def GetTypeInfo(self, *_args):
        _ROUND_TRIPS["GetTypeInfo"] += 1

    def QueryInterface(self, *_args):
        _ROUND_TRIPS["QueryInterface"] += 1
        return self

    def Invoke(self, *_args):
        _ROUND_TRIPS["Invoke"] += 1


class _Feature(_Dispatch):
    """The IFeature surface the check walks; no ``_oleobj_``, so no binding."""

    members = frozenset(
        {
            "GetTypeName2",
            "Visible",
            "Name",
            "GetNextFeature",
            "GetFirstSubFeature",
            "GetNextSubFeature",
        }
    )

    def __init__(
        self,
        name: str,
        kind: str,
        visible: int = HIDE,
        subs=(),
        *,
        select2_works: bool = True,
    ) -> None:
        self.Name = name
        self.kind = kind
        self.Visible = visible
        self.subs = list(subs)
        self.next: _Feature | None = None
        self.next_sub: _Feature | None = None
        self._model: _Model | None = None
        self.select2_works = select2_works
        self.select2_calls: list[tuple[bool, int]] = []
        for first, second in zip(self.subs, self.subs[1:], strict=False):
            first.next_sub = second

    def Select2(self, append: bool, mark: int) -> bool:
        self.select2_calls.append((append, mark))
        if not self.select2_works or self._model is None:
            return False
        if not append:
            self._model.selected = []
        self._model.selected.append(self)
        return True

    def GetTypeName2(self) -> str:
        return self.kind

    def GetFirstSubFeature(self):
        return self.subs[0] if self.subs else None

    def GetNextSubFeature(self):
        return self.next_sub

    def GetNextFeature(self):
        return self.next


class _Extension:
    def __init__(self, model: _Model, *, select_by_id_works: bool = True) -> None:
        self.model = model
        self.select_by_id_works = select_by_id_works
        self.select_by_id_calls: list[tuple[str, str]] = []

    def SelectByID2(self, name, kind, _x, _y, _z, append, *_rest) -> bool:
        self.select_by_id_calls.append((name, kind))
        if not self.select_by_id_works:
            return False
        feature = self.model.by_name.get(name)
        if feature is None or _SELECT_TYPES.get(feature.kind) != kind:
            return False
        if not append:
            self.model.selected = []
        self.model.selected.append(feature)
        return True


class _SketchManager:
    def __init__(self, active_sketch: object | None = None) -> None:
        self.ActiveSketch = active_sketch
        self.insert_sketch_calls: list[bool] = []

    def InsertSketch(self, update_edit_rebuild: bool) -> None:
        self.insert_sketch_calls.append(update_edit_rebuild)
        self.ActiveSketch = None


_SELECT_TYPES = {
    "ProfileFeature": "SKETCH",
    "3DProfileFeature": "SKETCH",
    "RefPlane": "PLANE",
    "RefAxis": "AXIS",
    "RefPoint": "DATUMPOINT",
    "Helix": "REFERENCECURVES",
    "CompositeCurve": "REFERENCECURVES",
}
_SKETCHES = {"ProfileFeature", "3DProfileFeature"}


class _FeatureManager(_Dispatch):
    members = frozenset({"GetFeatures"})

    def __init__(self, model: _Model) -> None:
        self.model = model
        self.get_features_calls = 0

    def GetFeatures(self, top_level_only: bool):
        assert top_level_only is False
        self.get_features_calls += 1
        found: list[_Feature] = []

        def add(feature: _Feature) -> None:
            found.append(feature)
            if feature.kind != "Reference":  # a component's own tree
                for child in feature.subs:
                    add(child)

        for feature in self.model.features:
            add(feature)
        return tuple(found)


class _Model(_Dispatch):
    members = frozenset({"FeatureManager", "FirstFeature"})

    def __init__(
        self,
        *features: _Feature,
        blank_works: bool = True,
        active_sketch: object | None = None,
        select_by_id_works: bool = True,
    ) -> None:
        self.features = list(features)
        for first, second in zip(self.features, self.features[1:], strict=False):
            first.next = second
        self.by_name: dict[str, _Feature] = {}
        stack = list(self.features)
        while stack:
            feature = stack.pop()
            feature._model = self
            self.by_name[feature.Name] = feature
            stack.extend(feature.subs)
        self.selected: list[_Feature] = []
        self.blank_works = blank_works
        self.Extension = _Extension(self, select_by_id_works=select_by_id_works)
        self.FeatureManager = _FeatureManager(self)
        self.SketchManager = _SketchManager(active_sketch=active_sketch)

    def FirstFeature(self):
        return self.features[0] if self.features else None

    def ClearSelection2(self, _all: bool) -> None:
        self.selected = []

    def _blank(self, sketches: bool) -> None:
        if not self.blank_works:
            return
        if sketches and self.SketchManager.ActiveSketch is not None:
            return  # SolidWorks ignores BlankSketch while a sketch is open
        for feature in self.selected:
            if (feature.kind in _SKETCHES) == sketches:
                feature.Visible = HIDE

    def BlankSketch(self) -> None:
        self._blank(sketches=True)

    def BlankRefGeom(self) -> None:
        self._blank(sketches=False)


def _adapter(model: _Model, saves: list[str] | None = None):
    def save_file(path: str):
        saves.append(path)
        return SimpleNamespace(is_success=True, data={}, error=None)

    return SimpleNamespace(currentModel=model, save_file=save_file)


def _part_tree(*extra: _Feature, blank_works: bool = True) -> _Model:
    """A realistic part: default planes hidden, solids shown, absorbed profile."""
    return _Model(
        _Feature("Front Plane", "RefPlane"),
        _Feature("Top Plane", "RefPlane"),
        _Feature("Origin", "OriginProfileFeature", SHOWN),
        _Feature(
            "Boss", "Extrusion", SHOWN, subs=[_Feature("Sketch1", "ProfileFeature")]
        ),
        *extra,
        blank_works=blank_works,
    )


def test_a_clean_part_passes() -> None:
    _visibility.assert_reference_geometry_hidden(_adapter(_part_tree()), "clean")


@pytest.mark.parametrize(
    ("feature", "text"),
    [
        (
            _Feature("StationReference", "ProfileFeature", SHOWN),
            "sketch 'StationReference'",
        ),
        (_Feature("Plane7", "RefPlane", SHOWN), "plane 'Plane7'"),
        (_Feature("BoreAxis", "RefAxis", SHOWN), "axis 'BoreAxis'"),
        (_Feature("Point1", "RefPoint", SHOWN), "point 'Point1'"),
        (_Feature("Helix1", "Helix", SHOWN), "curve 'Helix1'"),
    ],
)
def test_any_shown_construction_entity_fails(feature: _Feature, text: str) -> None:
    with pytest.raises(RuntimeError, match=re.escape(text)):
        _visibility.assert_reference_geometry_hidden(_adapter(_part_tree(feature)), "p")


def test_a_shown_wizard_placement_sketch_under_its_hole_fails() -> None:
    hole = _Feature(
        "PivotHole",
        "HoleWzd",
        SHOWN,
        subs=[
            _Feature("Sketch9", "ProfileFeature"),
            _Feature("3DSketch1", "3DProfileFeature", SHOWN),
        ],
    )
    with pytest.raises(RuntimeError, match=re.escape("3D sketch '3DSketch1'")):
        _visibility.assert_reference_geometry_hidden(
            _adapter(_part_tree(hole)), "block"
        )


def test_an_assembly_does_not_walk_into_its_components() -> None:
    component = _Feature(
        "dt-crank-arm-1",
        "Reference",
        SHOWN,
        subs=[_Feature("Sk", "ProfileFeature", SHOWN)],
    )
    model = _Model(_Feature("Front Plane", "RefPlane"), component)
    _visibility.assert_reference_geometry_hidden(_adapter(model), "asm")


def test_an_assembly_level_shown_sketch_fails() -> None:
    model = _Model(
        _Feature("dt-crank-arm-1", "Reference", SHOWN),
        _Feature("LayoutSketch", "ProfileFeature", SHOWN),
    )
    with pytest.raises(RuntimeError, match="LayoutSketch"):
        _visibility.assert_reference_geometry_hidden(_adapter(model), "asm")


class _ConfiguredModel:
    """Hide/show is per configuration: each one reports its own shown set."""

    def __init__(self, shown: dict[str, list[tuple[str, str]]], active: str) -> None:
        self.shown, self.active, self.shows = shown, active, []

    def GetConfigurationNames(self) -> tuple[str, ...]:
        return tuple(self.shown)

    def ShowConfiguration2(self, name: str) -> bool:
        self.shows.append(name)
        self.active = name
        return True


def test_every_configuration_is_checked_with_itself_active(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """7e88be269: the cone gear's axis, blanked with T120 active, passed the
    active-configuration check and rendered in T006."""
    model = _ConfiguredModel(
        {"T006": [("Axis1", "axis")], "T012": [], "T120": []}, active="T120"
    )
    monkeypatch.setattr(
        _rebuild, "active_configuration_name", lambda _adapter, _model=None: model.active
    )
    monkeypatch.setattr(
        _visibility,
        "visible_reference_geometry",
        lambda m, _label="": list(m.shown[m.active]),
    )
    adapter = SimpleNamespace(currentModel=model)
    with pytest.raises(RuntimeError, match=r"\[T006\].*axis 'Axis1'") as caught:
        _visibility.assert_reference_geometry_hidden_in_every_configuration(adapter, "cone")
    assert "[T012]" not in str(caught.value)
    assert model.shows == ["T006", "T012", "T120"]
    assert model.active == "T120"

    model.shown["T006"] = []
    model.shows.clear()
    _visibility.assert_reference_geometry_hidden_in_every_configuration(adapter, "cone")
    assert model.active == "T120"


def test_an_allowance_admits_its_sketch_and_nothing_else() -> None:
    model = _part_tree(
        _Feature("StationReference", "ProfileFeature", SHOWN),
        _Feature("Plane7", "RefPlane", SHOWN),
    )
    allowed = {"StationReference": "crankhub: reason"}
    with pytest.raises(RuntimeError, match="Plane7") as raised:
        _visibility.assert_reference_geometry_hidden(_adapter(model), "p", allowed)
    assert "StationReference" not in str(raised.value)
    model.by_name["Plane7"].Visible = HIDE
    _visibility.assert_reference_geometry_hidden(_adapter(model), "p", allowed)


def test_a_stale_allowance_fails_so_the_list_shrinks() -> None:
    with pytest.raises(RuntimeError, match="matches nothing shown"):
        _visibility.assert_reference_geometry_hidden(
            _adapter(_part_tree()), "p", {"StationReference": "crankhub: reason"}
        )


def test_part_save_checks_before_the_first_save() -> None:
    saves: list[str] = []
    adapter = _adapter(
        _part_tree(_Feature("StationReference", "ProfileFeature", SHOWN)), saves
    )
    with pytest.raises(RuntimeError, match="StationReference"):
        _part_save.save_part_and_images(adapter, "dt-crank-arm")
    assert saves == []


def test_a_shown_plane_reaching_the_save_fails_it() -> None:
    """The creating helpers own hiding; nothing hides at save, so the check is
    the fail-loud backstop for a plane, axis, point or curve left shown."""
    saves: list[str] = []
    model = _part_tree(_Feature("Axis1", "RefAxis", SHOWN))
    with pytest.raises(RuntimeError, match="axis 'Axis1'"):
        _part_save.save_part_and_images(_adapter(model, saves), "dt-crank-arm")
    assert model.by_name["Axis1"].Visible == SHOWN
    assert saves == []


def test_blank_sketch_feature_hides_and_proves_it() -> None:
    sketch = _Feature("3DSketch1", "3DProfileFeature", SHOWN)
    model = _Model(_Feature("Hole", "HoleWzd", SHOWN, subs=[sketch]))
    _visibility.blank_sketch_feature(model, sketch, "hole")
    assert sketch.Visible == HIDE
    assert sketch.select2_calls == [(False, 0)]
    assert model.Extension.select_by_id_calls == []
    _visibility.blank_sketch_feature(model, sketch, "hole")  # already hidden: no-op
    assert sketch.select2_calls == [(False, 0)]


def test_blank_sketch_feature_closes_stale_active_sketch_before_blanking() -> None:
    """#1444: BlankSketch is ignored while a sketch edit session is still open;
    blank_sketch_feature closes ActiveSketch via InsertSketch(True) first."""
    sketch = _Feature("Sketch2", "ProfileFeature", SHOWN)
    model = _Model(
        _Feature("Hole", "HoleWzd", SHOWN, subs=[sketch]),
        active_sketch=object(),
    )
    _visibility.blank_sketch_feature(model, sketch, "hole")
    assert model.SketchManager.insert_sketch_calls == [True]
    assert model.SketchManager.ActiveSketch is None
    assert sketch.Visible == HIDE


def test_blank_sketch_feature_falls_back_to_select_by_id2_when_select2_returns_false() -> (
    None
):
    """#1444: if IFeature.Select2 returns False, fall back to SelectByID2;
    fail loud only when both return False."""
    sketch = _Feature("3DSketch1", "3DProfileFeature", SHOWN, select2_works=False)
    model = _Model(_Feature("Hole", "HoleWzd", SHOWN, subs=[sketch]))
    _visibility.blank_sketch_feature(model, sketch, "hole")
    assert sketch.select2_calls == [(False, 0)]
    assert model.Extension.select_by_id_calls == [("3DSketch1", "SKETCH")]
    assert sketch.Visible == HIDE

    unselectable = _Feature("3DSketch2", "3DProfileFeature", SHOWN, select2_works=False)
    model_fail = _Model(
        _Feature("Hole", "HoleWzd", SHOWN, subs=[unselectable]),
        select_by_id_works=False,
    )
    with pytest.raises(
        RuntimeError, match="Select2 and SelectByID2 both returned False"
    ):
        _visibility.blank_sketch_feature(model_fail, unselectable, "hole")


def test_blank_sketch_feature_fails_when_the_blank_does_not_take() -> None:
    sketch = _Feature("3DSketch1", "3DProfileFeature", SHOWN)
    model = _Model(_Feature("Hole", "HoleWzd", SHOWN, subs=[sketch]), blank_works=False)
    with pytest.raises(
        RuntimeError,
        match=(
            r"still visible \(state=2, expected=1, selected_via=Select2, "
            r"closed_stale_sketch=False, active_sketch_after=False\)"
        ),
    ):
        _visibility.blank_sketch_feature(model, sketch, "hole")


def test_both_hole_wizard_helpers_hide_their_placement_sketch() -> None:
    tree = ast.parse((SCRIPTS / "_holes.py").read_text(encoding="utf-8"))
    callers = {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef)
        for call in ast.walk(node)
        if isinstance(call, ast.Call)
        and getattr(call.func, "id", None) == "blank_sketch_feature"
    }
    assert {"wizard_holes", "wizard_hole_on_cylinder"} <= callers


def test_every_standalone_save_path_runs_the_check() -> None:
    """Part saves go through save_part_and_images; the exceptions check too."""
    own_savers = {"build_dt_cone_gear.py"}
    for path in sorted(SCRIPTS.glob("build_*.py")):
        text = path.read_text(encoding="utf-8")
        if "adapter.save_file(" not in text:
            continue
        assert path.name in own_savers, f"{path.name} saves itself; add the check"
        assert "assert_reference_geometry_hidden(adapter" in text
    assembly = (SCRIPTS / "_assembly.py").read_text(encoding="utf-8")
    assert "assert_reference_geometry_hidden(adapter, asm_name)" in assembly


# The debt at the time the check landed, shrunk as owners converted their
# parts; cone-pivot-post's two were the last (v37).  Nobody adds one.
_SNAPSHOT: dict[str, set[str]] = {}
_OWNERS = {"pinioncluster", "crankhub", "pivot"}


def _allowances() -> dict[str, dict[str, str]]:
    return visibility_debt.shown_sketch_allowances()


def test_the_allowance_list_only_shrinks() -> None:
    for part, entries in _allowances().items():
        grown = set(entries) - _SNAPSHOT.get(part, set())
        assert not grown, (
            f"{part}: new visibility allowance {sorted(grown)}; hide it instead"
        )


def test_every_allowance_names_its_owner_and_reason() -> None:
    for part, entries in _allowances().items():
        assert entries, f"{part}: an empty SHOWN_SKETCH_ALLOWANCES; delete it"
        for name, note in entries.items():
            owner, _, reason = note.partition(": ")
            assert owner in _OWNERS and reason.strip(), (part, name, note)


def test_each_listed_part_passes_its_allowance_to_the_save() -> None:
    passing = set()
    for path in SCRIPTS.glob("build_*.py"):
        text = path.read_text(encoding="utf-8")
        # save_part_and_images(..., allowed_shown=...) or, for a part that
        # saves itself, assert_reference_geometry_hidden(..., allowed=...).
        if not re.search(r"allowed(?:_shown)?=SHOWN_SKETCH_ALLOWANCES", text):
            continue
        match = re.search(r'^PART_NAME = "([^"]+)"', text, re.MULTILINE)
        assert match, path.name
        passing.add(match.group(1))
    assert passing == set(_allowances())


def test_only_a_command_that_executes_release_is_refused(monkeypatch) -> None:
    """``info``/``clean``/``forget release`` publish nothing (Codex on #880)."""
    monkeypatch.setattr(build, "_visibility_debt", lambda: "release blocked")
    doit = build.DoitMain()

    def refusal(*argv: str) -> str | None:
        args = list(argv)
        return build._release_refusal(args, build._executing_command(args, doit))

    for argv in (["release"], ["run", "release"], ["release", "--", "v22"]):
        assert refusal(*argv) == "release blocked", argv
    for argv in (
        ["info", "release"],
        ["clean", "release"],
        ["forget", "release"],
        ["list"],
        ["build", "--", "release"],
    ):
        assert refusal(*argv) is None, argv


def test_no_part_saves_a_reference_sketch_shown() -> None:
    """The debt is paid: no builder lists an allowance, so the release starts."""
    assert _allowances() == {}
    assert build._visibility_debt() is None
    visibility_debt.assert_no_visibility_debt()


def test_release_refuses_to_start_while_any_allowance_remains(
    tmp_path, monkeypatch
) -> None:
    assert build._selects_release(["release", "--", "v22"])
    assert build._selects_release(["run", "release"])
    assert not build._selects_release(["build", "--", "release"])
    clean = tmp_path / "clean"
    clean.mkdir()
    (clean / "build_clean_part.py").write_text(
        'PART_NAME = "clean-part"\nSHOWN_SKETCH_ALLOWANCES = {}\n', encoding="utf-8"
    )
    visibility_debt.assert_no_visibility_debt(clean)
    dirty = tmp_path / "dirty"
    dirty.mkdir()
    (dirty / "build_dirty_part.py").write_text(
        'PART_NAME = "dirty-part"\n'
        'SHOWN_SKETCH_ALLOWANCES = {"StationReference": "pivot: reason"}\n',
        encoding="utf-8",
    )
    with pytest.raises(RuntimeError, match="release blocked.*dirty-part"):
        visibility_debt.assert_no_visibility_debt(dirty)
    # A part with debt stops `release` before anything is dispatched.
    gate = visibility_debt.assert_no_visibility_debt
    monkeypatch.setattr(visibility_debt, "assert_no_visibility_debt", lambda: gate(dirty))
    assert "release blocked" in (build._visibility_debt() or "")
    assert build.main(["release"]) == 2


def test_name_bore_axis_hides_the_planes_and_axis_it_creates() -> None:
    model = _Model(
        _Feature("Front Plane", "RefPlane"), _Feature("Top Plane", "RefPlane")
    )

    def _ok(name: str):
        return SimpleNamespace(
            is_success=True, error=None, data=SimpleNamespace(name=name)
        )

    def create_plane(_params):
        feature = _Feature(f"Plane{len(model.features) - 1}", "RefPlane", SHOWN)
        model.features[-1].next = feature
        model.features.append(feature)
        model.by_name[feature.Name] = feature
        return _ok(feature.Name)

    def create_axis(_params):
        feature = _Feature("Axis1", "RefAxis", SHOWN)
        model.features[-1].next = feature
        model.features.append(feature)
        model.by_name[feature.Name] = feature
        return _ok(feature.Name)

    adapter = SimpleNamespace(
        currentModel=model, create_plane=create_plane, create_axis=create_axis
    )
    axis = _bore_axis.name_bore_axis(adapter, "Front Plane", 4.0, "Top Plane", 0.0, "bore")
    assert axis == "Axis1"
    assert [f.Name for f in model.features if f.Visible == SHOWN] == []
    assert _visibility.visible_reference_geometry(model) == []


def _scan(model: _Model, monkeypatch, allowed=None) -> tuple[str, dict]:
    """Run the save check once; its one scan log line and the round trips."""
    lines: list[tuple[str, dict]] = []
    monkeypatch.setattr(
        _visibility._telemetry, "info", lambda msg, **attrs: lines.append((msg, attrs))
    )
    _ROUND_TRIPS.clear()
    _visibility.assert_reference_geometry_hidden(_adapter(model), "dt-crank-arm", allowed)
    scans = [
        (msg, attrs) for msg, attrs in lines if attrs.get("walk_purpose") == "check"
    ]
    assert len(scans) == 1
    return scans[0]


def test_the_check_costs_one_round_trip_per_feature_and_logs_it(monkeypatch) -> None:
    """#880's save bar: FeatureManager, one GetFeatures, one GetIDsOfNames
    proving the elements are IFeature, then GetTypeName2 per feature, Visible
    only on reference types and Name only on a shown one.  Nothing else
    crosses: no type-info read or QueryInterface per element.  The size and
    cost reach the task.log, the only telemetry a farm leaf uploads."""
    model = _Model(
        _Feature("Front Plane", "RefPlane"),
        _Feature(
            "Boss", "Extrusion", SHOWN, subs=[_Feature("Sketch1", "ProfileFeature")]
        ),
        _Feature("Fillet1", "Fillet", SHOWN),
        _Feature("StationReference", "ProfileFeature", SHOWN),
    )
    allowed = {"StationReference": "crankhub: reason"}
    _msg, attrs = _scan(model, monkeypatch, allowed)
    assert model.FeatureManager.get_features_calls == 1
    # 3 per check + 5 types + 3 Visible (two sketches, a plane) + 1 Name
    assert _ROUND_TRIPS == {"InvokeTypes": 11, "GetIDsOfNames": 1}
    assert attrs["features_visited"] == 5 and attrs["com_calls"] == 12
    assert 0.0 <= attrs["fetch_s"] <= attrs["walk_s"]


def test_a_tree_without_reference_features_costs_one_round_trip_each(
    monkeypatch,
) -> None:
    solids = [_Feature(f"Boss{i}", "Extrusion", SHOWN) for i in range(40)]
    _msg, attrs = _scan(_Model(*solids), monkeypatch)
    assert sum(_ROUND_TRIPS.values()) == attrs["com_calls"] == 40 + 3


def test_elements_answering_another_interface_fail_the_check(monkeypatch) -> None:
    """GetFeatures' array is untyped.  Read by IFeature's dispids, a foreign
    dispatch would report no reference type at all, so the check would pass
    without having looked; the dispid probe makes that loud."""
    model = _part_tree()
    first = model.features[0]
    monkeypatch.setattr(first, "GetIDsOfNames", lambda _lcid, _name: 7)
    with pytest.raises(RuntimeError, match="GetTypeName2 is dispid 7, not IFeature"):
        _visibility.assert_reference_geometry_hidden(_adapter(model), "p")


@pytest.mark.parametrize("returned", [None, ()])
def test_an_empty_feature_tree_fails_the_check(monkeypatch, returned) -> None:
    """Every saved document has at least its origin and default planes, so
    GetFeatures answering None or nothing is a failed read, not a clean part
    (Codex on #950)."""
    model = _part_tree()
    monkeypatch.setattr(model.FeatureManager, "GetFeatures", lambda _top: returned)
    with pytest.raises(RuntimeError, match="crank-arm: GetFeatures.* no features"):
        _visibility.assert_reference_geometry_hidden(_adapter(model), "dt-crank-arm")


def test_shared_reference_creators_hide_what_they_create() -> None:
    for module in ("_gear.py", "_chain_link.py", "_features.py", "_assembly.py"):
        text = (SCRIPTS / module).read_text(encoding="utf-8")
        creates = text.count("adapter.create_plane(") + text.count(
            "adapter.create_axis("
        )
        assert creates and "blank_reference_geometry(" in text, module


_REFERENCE_CREATE = re.compile(
    r"\b(?:create_plane|create_axis|create_reference_point|InsertRefPlane"
    r"|InsertAxis2?|InsertReferencePoint|InsertHelix|InsertCompositeCurve)\("
)
_REFERENCE_HIDES = (
    "blank_reference_geometry(",
    ".BlankRefGeom(",
    "_blank_recipe_references(",
)


def _creates_without_hiding(text: str) -> bool:
    """A module that authors reference geometry must hide some of it itself."""
    code = [line for line in text.splitlines() if not line.lstrip().startswith("#")]
    if not any(_REFERENCE_CREATE.search(line) for line in code):
        return False
    return not any(hide in line for line in code for hide in _REFERENCE_HIDES)


def test_the_creator_sweep_flags_a_create_without_a_hide() -> None:
    assert _creates_without_hiding(
        "plane = check('p', adapter.create_plane(params)).name\n"
    )
    assert _creates_without_hiding(
        "model.FeatureManager.InsertReferencePoint(7, 0, 0.0, 1)\n"
    )
    assert not _creates_without_hiding(
        "name = check('p', adapter.create_plane(params)).name\n"
        "blank_reference_geometry(adapter, ((name, 'PLANE'),))\n"
    )
    assert not _creates_without_hiding("# adapter.create_axis(params)\n")
    assert not _creates_without_hiding("CreateAxisParameters(mode='two_planes')\n")


def test_every_reference_creator_hides_what_it_creates() -> None:
    """Nothing hides at save any more, so each builder hides its own planes,
    axes, points and curves.  ``diagnostics/`` is out of scope: its purchased-part
    recipes are blanked by their caller (``_stock_fastener._blank_recipe_references``)
    and the rest are hand-run probes that never ship an artefact.  The vendored
    adapter (``solidworks_mcp/``) implements the creators; its callers hide."""
    offenders = sorted(
        path.name
        for path in SCRIPTS.rglob("*.py")
        if not {"diagnostics", "solidworks_mcp"} & set(path.relative_to(SCRIPTS).parts)
        and not path.name.startswith("test_")
        and _creates_without_hiding(path.read_text(encoding="utf-8"))
    )
    assert offenders == []


# Per NAME, not per module (#916, cg-916): build_cone_gear_shaft already blanked
# its Sec planes, so the module-level sweep above passed while two new named
# mate-reference planes (CollarFace, CollarEndPlane) saved shown and failed
# #950's save gate on the seat.  A reference feature named by a string literal
# must be hidden by that name, or by a type-based hider right after the
# naming (_stock_fastener._blank_recipe_references takes no names).  Computed
# names (f-strings, variables collected into a list) stay with the module-level
# sweep and #950's save-time gate.
_NAMED_AFTER_CREATE = re.compile(r"name_last_feature\(\s*\w+\s*,\s*(['\"])([^'\"]+)\1\s*\)")
_HIDE_CALL = re.compile(r"\b\w*[Bb]lank\w*\(")
_NAMING_WINDOW = 14  # lines from a create to its name_last_feature
_HIDE_NEAR = 3  # lines from a naming to a type-based hide


def _hide_calls(code: str) -> list[tuple[int, str]]:
    """(line index, argument text) of every hide call, parentheses balanced."""
    calls = []
    for match in _HIDE_CALL.finditer(code):
        if code[: match.start()].rstrip().endswith("def"):
            continue
        depth, start = 1, match.end()
        for offset, char in enumerate(code[start:]):
            depth += char == "("
            depth -= char == ")"
            if depth == 0:
                calls.append((code.count("\n", 0, match.start()), code[start : start + offset]))
                break
    return calls


def _named_references_left_shown(text: str) -> list[str]:
    """Literal names a module gives reference features it never hides."""
    lines = [
        "" if line.lstrip().startswith("#") else line for line in text.splitlines()
    ]
    calls = _hide_calls("\n".join(lines))
    hidden = "\n".join(arguments for _line, arguments in calls)
    # A hide that names nothing hides by type, so it covers what was just named.
    by_type = [line for line, arguments in calls if not re.search(r"['\"]", arguments)]
    shown = []
    for index, line in enumerate(lines):
        if not _REFERENCE_CREATE.search(line):
            continue
        for at in range(index, min(index + _NAMING_WINDOW, len(lines))):
            named = _NAMED_AFTER_CREATE.search(lines[at])
            if named is None:
                continue
            name = named.group(2)
            near = any(at < hide <= at + _HIDE_NEAR for hide in by_type)
            by_name = re.search(rf"['\"]{re.escape(name)}['\"]", hidden)
            if not by_name and not near:
                shown.append(name)
            break
    return shown


def test_the_per_name_sweep_flags_a_named_plane_left_shown() -> None:
    """The cg-916 shape: one plane hidden by name, a second named and never
    hidden, in a module that does hide something."""
    source = (
        "check('p', adapter.create_plane(params))\n"
        "name_last_feature(adapter, 'CollarFace')\n"
        "check('p', adapter.create_plane(params))\n"
        "name_last_feature(adapter, 'Sec1EndPlane')\n"
        "blank_reference_geometry(adapter, (('Sec1EndPlane', 'PLANE'),))\n"
    )
    assert not _creates_without_hiding(source)
    assert _named_references_left_shown(source) == ["CollarFace"]
    both = source.replace("(('Sec1EndPlane'", "(('CollarFace', 'PLANE'), ('Sec1EndPlane'")
    assert _named_references_left_shown(both) == []
    # A type-based hider right after the naming covers it (_stock_fastener).
    assert (
        _named_references_left_shown(
            "check('a', adapter.create_axis(params))\n"
            "name_last_feature(adapter, 'ScrewAxis')\n"
            "_blank_recipe_references(adapter)\n"
        )
        == []
    )
    # A commented-out hide does not count.
    assert _named_references_left_shown(
        "check('p', adapter.create_plane(params))\n"
        "name_last_feature(adapter, 'YokePlane')\n"
        "# blank_reference_geometry(adapter, (('YokePlane', 'PLANE'),))\n"
    ) == ["YokePlane"]


def test_every_literal_named_reference_is_hidden_by_name() -> None:
    offenders = sorted(
        f"{path.name}: {name}"
        for path in SCRIPTS.rglob("*.py")
        if "diagnostics" not in path.relative_to(SCRIPTS).parts
        and not path.name.startswith("test_")
        for name in _named_references_left_shown(path.read_text(encoding="utf-8"))
    )
    assert offenders == []


def test_one_error_names_both_unexpected_and_stale_entries() -> None:
    model = _part_tree(_Feature("Plane7", "RefPlane", SHOWN))
    with pytest.raises(RuntimeError) as raised:
        _visibility.assert_reference_geometry_hidden(
            _adapter(model), "p", {"StationReference": "crankhub: reason"}
        )
    assert "Plane7" in str(raised.value)
    assert "StationReference" in str(raised.value)


def _without_allowances(text: str) -> str:
    """The builder source minus its SHOWN_SKETCH_ALLOWANCES literal."""
    lines = text.splitlines()
    for node in ast.parse(text).body:
        targets = getattr(node, "targets", [])
        if any(getattr(t, "id", "") == "SHOWN_SKETCH_ALLOWANCES" for t in targets):
            del lines[node.lineno - 1 : node.end_lineno]
            break
    return "\n".join(lines)


def test_every_allowance_names_a_sketch_its_builder_authors() -> None:
    """A name the builder never authors could only be stale.  Names are literal,
    or ``f"{prefix}Reference"`` with a literal prefix (the arbor's journals)."""
    for path in SCRIPTS.glob("build_*.py"):
        text = path.read_text(encoding="utf-8")
        match = re.search(r'^PART_NAME = "([^"]+)"', text, re.MULTILINE)
        if not match or match.group(1) not in _allowances():
            continue
        text = _without_allowances(text)
        for name in _allowances()[match.group(1)]:
            prefix = name.removesuffix("Reference")
            authored = f'"{name}"' in text or (
                'f"{prefix}Reference"' in text and f'prefix="{prefix}"' in text
            )
            assert authored, f"{path.name} authors no sketch named {name!r}"


_REFERENCE_KINDS = frozenset({"PLANE", "AXIS", "POINT", "DATUMPOINT", "SKETCH"})
# SolidWorks' own sequential names for features the builder never renames.
_AUTO_NAME = re.compile(r"^(?:Plane|Axis|Point)\d+$")


def _loop_authored_reference_names(tree: ast.Module) -> set[str]:
    """Expand literal loop tags only where they reach a real reference creator.

    A local helper qualifies by creating reference geometry and passing its
    name parameter to name_last_feature. An unrelated formatted label, a
    removed helper call, or a bare prefix elsewhere in the file is not proof.
    """

    def called(node: ast.Call) -> str:
        return getattr(node.func, "id", "") or getattr(node.func, "attr", "")

    name_arguments = {"name_last_feature": 1}
    for helper in ast.walk(tree):
        if not isinstance(helper, (ast.FunctionDef,)):
            continue
        calls = [node for node in ast.walk(helper) if isinstance(node, ast.Call)]
        if not any(_REFERENCE_CREATE.fullmatch(f"{called(node)}(") for node in calls):
            continue
        parameters = [arg.arg for arg in helper.args.posonlyargs + helper.args.args]
        for node in calls:
            if called(node) != "name_last_feature" or len(node.args) < 2:
                continue
            name = node.args[1]
            if isinstance(name, ast.Name) and name.id in parameters:
                name_arguments[helper.name] = parameters.index(name.id)

    authored: set[str] = set()
    for loop in ast.walk(tree):
        if not isinstance(loop, ast.For) or not isinstance(
            loop.iter, (ast.Tuple, ast.List)
        ):
            continue
        targets = (
            loop.target.elts
            if isinstance(loop.target, (ast.Tuple, ast.List))
            else [loop.target]
        )
        templates = {
            target.id: node.value
            for node in ast.walk(loop)
            if isinstance(node, ast.Assign)
            for target in node.targets
            if isinstance(target, ast.Name) and isinstance(node.value, ast.JoinedStr)
        }
        for row in loop.iter.elts:
            values = (
                row.elts
                if isinstance(loop.target, (ast.Tuple, ast.List))
                and isinstance(row, (ast.Tuple, ast.List))
                else [row]
            )
            if len(targets) != len(values):
                continue  # non-literal/star-unpacked rows are not authorship proof
            bindings = {
                target.id: value.value
                for target, value in zip(targets, values, strict=True)
                if isinstance(target, ast.Name)
                and isinstance(value, ast.Constant)
                and isinstance(value.value, str)
            }
            for node in ast.walk(loop):
                if not isinstance(node, ast.Call):
                    continue
                index = name_arguments.get(called(node))
                if index is None or len(node.args) <= index:
                    continue
                expression = node.args[index]
                if isinstance(expression, ast.Name):
                    expression = templates.get(expression.id)
                if not isinstance(expression, ast.JoinedStr):
                    continue
                parts = []
                for part in expression.values:
                    if isinstance(part, ast.Constant) and isinstance(part.value, str):
                        parts.append(part.value)
                    elif (
                        isinstance(part, ast.FormattedValue)
                        and isinstance(part.value, ast.Name)
                        and part.value.id in bindings
                        and part.conversion == -1
                        and part.format_spec is None
                    ):
                        parts.append(bindings[part.value.id])
                    else:
                        break
                else:
                    authored.add("".join(parts))
    return authored


def _blanked_names_never_authored(text: str) -> list[str]:
    """Names passed to blank_reference_geometry that nothing else in the source
    authors. Literal loop tags count when their formatted name is passed to a
    proven reference-creating helper. The crankshaft's ``<X>StartPlane`` naming
    convention also accepts a literal ``<X>`` outside the blank call."""
    tree = ast.parse(text)
    in_blank: set[int] = set()
    blanked: list[str] = []
    for node in ast.walk(tree):
        func = getattr(node, "func", None)
        called = getattr(func, "id", None) or getattr(func, "attr", None)
        if isinstance(node, ast.Call) and called == "blank_reference_geometry":
            for sub in ast.walk(node):
                in_blank.add(id(sub))
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                    blanked.append(sub.value)
    authored = {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in in_blank
    }
    authored.update(_loop_authored_reference_names(tree))
    return [
        name
        for name in blanked
        if name not in _REFERENCE_KINDS
        and not _AUTO_NAME.match(name)
        and name not in authored
        and name.removesuffix("StartPlane") not in authored
    ]


def test_the_blank_sweep_flags_a_name_nothing_authors() -> None:
    stale = (
        'cut("PinionSeat")\n'
        'blank_reference_geometry(adapter, (("JournalStartPlane", "PLANE"),))\n'
    )
    assert _blanked_names_never_authored(stale) == ["JournalStartPlane"]
    fixed = stale.replace("JournalStartPlane", "PinionSeatStartPlane")
    assert _blanked_names_never_authored(fixed) == []
    assert _blanked_names_never_authored(
        'blank_reference_geometry(adapter, (("Plane7", "PLANE"),))\n'
    ) == []


def test_the_blank_sweep_tracks_loop_names_through_reference_creators() -> None:
    source = (
        "def _offset_plane(adapter, name, base, offset):\n"
        "    adapter.create_plane(params)\n"
        "    name_last_feature(adapter, name)\n"
        "for which, y in (('Body', BODY_Y), ('Tail', TAIL_Y)):\n"
        "    plane = f'{which}SeatPlane'\n"
        "    _offset_plane(adapter, plane, 'Top Plane', y)\n"
        "blank_reference_geometry(adapter, (('BodySeatPlane', 'PLANE'), "
        "('TailSeatPlane', 'PLANE')))\n"
    )
    assert _blanked_names_never_authored(source) == []
    assert _blanked_names_never_authored(
        source.replace("_offset_plane(adapter, plane, 'Top Plane', y)", "pass")
    ) == ["BodySeatPlane", "TailSeatPlane"]
    assert _blanked_names_never_authored(
        source.replace("adapter.create_plane(params)", "pass")
    ) == ["BodySeatPlane", "TailSeatPlane"]
    assert _blanked_names_never_authored(
        source.replace("f'{which}SeatPlane'", "f'{which}SeatProfile'")
    ) == ["BodySeatPlane", "TailSeatPlane"]


def test_every_blanked_name_is_one_its_builder_authors() -> None:
    """A blank of a feature the build no longer creates fails the build at
    selection (R1's crankshaft dropped its journal but still blanked
    'JournalStartPlane': leaf 20260926T211617385Z-2783256a, part:dt_crankshaft)."""
    offenders = {
        path.name: missing
        for path in sorted(SCRIPTS.glob("build_*.py"))
        if (missing := _blanked_names_never_authored(path.read_text(encoding="utf-8")))
    }
    assert offenders == {}


def test_the_shared_walk_counts_every_feature_but_skips_components() -> None:
    component = _Feature(
        "dt-crank-arm-1", "Reference", SHOWN, subs=[_Feature("Sk", "ProfileFeature")]
    )
    hole = _Feature(
        "Hole", "HoleWzd", SHOWN, subs=[_Feature("3DSketch1", "3DProfileFeature")]
    )
    walk = _visibility.FeatureWalk(
        _Model(_Feature("Front Plane", "RefPlane"), hole, component)
    )
    _ROUND_TRIPS.clear()
    assert [feature.Name for feature in walk] == [
        "Front Plane",
        "Hole",
        "3DSketch1",
        "dt-crank-arm-1",
    ]
    assert walk.visited == 4
    # Only raw dispid calls: FirstFeature, then per feature its type, its first
    # child (skipped for the component) and its next sibling.  A wrapper bound
    # per stepped-over feature would add type-info reads and QueryInterfaces.
    assert _ROUND_TRIPS == Counter({"InvokeTypes": 1 + 4 + 3 + 4})


# paper-drive's chain pattern and Belt/Chain feature author their own
# construction; a plane either generates carries a SolidWorks name ('PLANE2' on
# integ e12b78a2a), so the builder hides what each step newly shows.


class _PaperDriveAdapter:
    currentModel = object()

    @staticmethod
    def _attempt(operation, default=None):
        try:
            return operation()
        except Exception:
            return default


def _paper_drive_scans(monkeypatch, shown: list[set[str]], blanked: list[tuple]):
    """Each visibility scan reads the next set; the blank records its request."""
    import build_pd_paper_drive_assembly as paper_drive

    scans = iter(shown)

    def visible(model, label=""):
        assert label == paper_drive.ASM_NAME
        return [(name, "plane") for name in next(scans)] + [("Sketch9", "sketch")]

    monkeypatch.setattr(paper_drive, "visible_reference_geometry", visible)
    monkeypatch.setattr(
        paper_drive, "blank_reference_geometry", lambda adapter, refs: blanked.append(refs)
    )
    return paper_drive


def test_paper_drive_hides_only_the_planes_a_step_generated(monkeypatch) -> None:
    blanked: list[tuple] = []
    paper_drive = _paper_drive_scans(
        monkeypatch, [{"Front Plane", "PLANE2"}, {"Front Plane"}], blanked
    )

    hidden = paper_drive.hide_generated_planes(
        _PaperDriveAdapter(), {"Front Plane"}, "belt/chain coupling"
    )

    assert hidden == ["PLANE2"]
    # A plane shown before the step is not the step's to hide.
    assert blanked == [(("PLANE2", "PLANE"),)]


def test_paper_drive_step_that_generates_no_plane_blanks_nothing(monkeypatch) -> None:
    blanked: list[tuple] = []
    paper_drive = _paper_drive_scans(monkeypatch, [{"Front Plane"}], blanked)

    assert (
        paper_drive.hide_generated_planes(
            _PaperDriveAdapter(), {"Front Plane"}, "roller chain pattern"
        )
        == []
    )
    assert blanked == []


def test_paper_drive_plane_that_stays_shown_fails_loud(monkeypatch) -> None:
    blanked: list[tuple] = []
    paper_drive = _paper_drive_scans(monkeypatch, [{"PLANE2"}, {"PLANE2"}], blanked)

    with pytest.raises(RuntimeError, match=r"\['PLANE2'\] still shown after BlankRefGeom"):
        paper_drive.hide_generated_planes(
            _PaperDriveAdapter(), set(), "belt/chain coupling"
        )
