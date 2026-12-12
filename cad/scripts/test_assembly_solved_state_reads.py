r"""SolidWorks-free contract for the solved-state read shortcuts in ``_assembly``.

The free-DOF gate and the geometry digest skip a deep re-solve when SolidWorks
already reports a solved model. That is only sound if the skip can never make
a gate read a STALE value: a mated component's ``GetConstrainedStatus`` must be
read after the re-solve, and a dirty model's mass properties must still go
through the adapter's rebuilding read. The fast mass-property read must also
produce exactly the adapter's units, or every digest silently moves.

Run: ``uv run python -m pytest cad/scripts/test_assembly_solved_state_reads.py -q``
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _assembly  # noqa: E402
from solidworks_mcp.adapters.base import (  # noqa: E402
    AdapterResult,
    AdapterResultStatus,
    MassProperties,
)

FULLY, UNDER = 3, 2


def _attempt(fn, default=None):
    try:
        return fn()
    except Exception:
        return default


class Model:
    """An assembly whose constrained statuses are stale until a re-solve."""

    def __init__(self, components, *, enumerates_after=0):
        self.components = components
        self.rebuilds = 0
        # GetComponents fails (returns None) until this many re-solves happened.
        self.enumerates_after = enumerates_after

    def ForceRebuild3(self, _top_only):
        self.rebuilds += 1
        for comp in self.components:
            comp.solved = True
        return True

    def GetComponents(self, _top_level):
        if self.rebuilds < self.enumerates_after:
            return None
        return list(self.components)


class Component:
    def __init__(self, name, *, fixed=False, pattern=False, stale=UNDER, solved=FULLY):
        self.Name2 = name
        self.IsFixed = fixed
        self._pattern = pattern
        self._stale = stale
        self._solved = solved
        self.solved = False

    def IsPatternInstance(self):
        return self._pattern

    def GetConstrainedStatus(self):
        return self._solved if self.solved else self._stale


def _dof_adapter(components, **model_kw):
    model = Model(components, **model_kw)
    return NS(currentModel=model, _attempt=_attempt), model


def test_mated_component_is_read_after_the_resolve():
    # Stale pre-solve status says UNDER; the solved status is FULLY. Reading
    # before the re-solve would be a false failure (and the converse a false pass).
    adapter, model = _dof_adapter(
        [Component("base", fixed=True), Component("rod"), Component("pat", pattern=True)]
    )
    _assembly.assert_components_fully_defined(adapter)
    assert model.rebuilds == 1


def test_mated_component_still_fails_when_solved_under_constrained():
    adapter, model = _dof_adapter([Component("base", fixed=True), Component("rod", solved=UNDER)])
    with pytest.raises(RuntimeError, match=r"rod \(under\)"):
        _assembly.assert_components_fully_defined(adapter)
    assert model.rebuilds == 1


def test_all_fixed_or_pattern_skips_the_resolve():
    adapter, model = _dof_adapter(
        [Component(f"sub-{i}", fixed=True) for i in range(9)] + [Component("p", pattern=True)]
    )
    _assembly.assert_components_fully_defined(adapter)
    assert model.rebuilds == 0


def test_failed_enumeration_resolves_and_reads_the_solved_status():
    # GetComponents yields nothing before the solve: that must not read as an
    # empty (hence fully defined) assembly.
    adapter, model = _dof_adapter([Component("rod", solved=UNDER)], enumerates_after=1)
    with pytest.raises(RuntimeError, match=r"rod \(under\)"):
        _assembly.assert_components_fully_defined(adapter)
    assert model.rebuilds == 1


@pytest.mark.parametrize("resolve", [True, False])
def test_unavailable_enumeration_fails_closed(resolve):
    adapter, _model = _dof_adapter([Component("rod")], enumerates_after=99)
    with pytest.raises(RuntimeError, match="cannot certify free DOF"):
        _assembly.assert_components_fully_defined(adapter, resolve=resolve)


class Span:
    def __init__(self):
        self.attrs = {}

    def set_attribute(self, key, value):
        self.attrs[key] = value


def _mass_adapter(needs_rebuild, **native_overrides):
    calls = []
    native = NS(
        UseSystemUnits=False,
        Recalculate=lambda: calls.append("recalculate") or True,
        Volume=1.25e-6,
        SurfaceArea=3.5e-3,
        Mass=0.0123,
        CenterOfMass=(0.001, -0.002, 0.003),
        GetMomentOfInertia=lambda _about: tuple(float(i) for i in range(1, 10)),
    )
    for name, value in native_overrides.items():
        setattr(native, name, value)
    model = NS(
        ClearSelection2=lambda _all: calls.append("clear_selection"),
        Extension=NS(
            NeedsRebuild2=needs_rebuild,
            CreateMassProperty2=lambda: calls.append("native") or native,
        ),
    )

    def get_mass_properties():
        calls.append("adapter")
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=MassProperties(
                volume=0, surface_area=0, mass=0, center_of_mass=[0, 0, 0],
                moments_of_inertia={},
            ),
        )

    return NS(currentModel=model, _attempt=_attempt, get_mass_properties=get_mass_properties), calls


def test_solved_model_reads_mass_properties_in_adapter_units():
    adapter, calls = _mass_adapter(needs_rebuild=0)
    data = _assembly._solved_mass_properties(adapter, Span()).data
    assert calls == ["clear_selection", "native", "recalculate"]
    assert data.volume == pytest.approx(1250.0)  # m^3 -> mm^3
    assert data.surface_area == pytest.approx(3500.0)  # m^2 -> mm^2
    assert data.mass == 0.0123
    assert data.center_of_mass == pytest.approx([1.0, -2.0, 3.0])  # m -> mm
    assert data.moments_of_inertia == {
        "Ixx": 1.0, "Iyy": 5.0, "Izz": 9.0, "Ixy": 2.0, "Ixz": 3.0, "Iyz": 6.0,
    }


def test_dirty_model_uses_the_rebuilding_adapter_read():
    adapter, calls = _mass_adapter(needs_rebuild=1)
    _assembly._solved_mass_properties(adapter, Span())
    assert calls == ["adapter"]


def _raises():
    raise RuntimeError("COM read failed")


@pytest.mark.parametrize(
    "override",
    [
        {"Recalculate": lambda: False},
        {"Recalculate": lambda: _raises()},
        {"CenterOfMass": None},  # read raised (_attempt default) or returned nothing
        {"CenterOfMass": (0.001, 0.002)},  # truncated
        {"CenterOfMass": (0.001, float("nan"), 0.0)},
        {"GetMomentOfInertia": lambda _about: _raises()},
        {"GetMomentOfInertia": lambda _about: (1.0,) * 8},  # truncated
        {"GetMomentOfInertia": lambda _about: ("x",) * 9},
        {"Mass": None},
    ],
)
def test_incomplete_fast_read_refuses_rather_than_fingerprinting_zeros(override):
    # A zero-filled read would give two unmeasured models the same digest and
    # let a refresh skip its broad gates. The adapter path zero-fills the same
    # reads, so neither a SUCCESS nor a fallback is acceptable.
    adapter, calls = _mass_adapter(needs_rebuild=0, **override)
    with pytest.raises(RuntimeError, match="incomplete mass-property read"):
        _assembly._solved_mass_properties(adapter, Span())
    assert calls[:2] == ["clear_selection", "native"]


def test_io_get_mass_properties_uses_create_mass_property2():
    from solidworks_mcp.adapters.solidworks.io import SolidWorksIOMixin

    calls = []
    mp = NS(
        UseSystemUnits=False,
        Recalculate=lambda: calls.append("recalculate") or True,
        Volume=2.0e-6,
        SurfaceArea=4.0e-3,
        Mass=0.0156,  # 7800 kg/m^3 steel
        CenterOfMass=(0.01, 0.02, -0.03),
        GetMomentOfInertia=lambda about: (
            calls.append(("moi", about)) or tuple(float(i) for i in range(1, 10))
        ),
    )

    class _FakeAdapter(SolidWorksIOMixin):
        def __init__(self):
            self.currentModel = NS(
                ForceRebuild3=lambda top_only: calls.append(("rebuild", top_only)) or True,
                ClearSelection2=lambda all_sel: calls.append(("clear", all_sel)),
                Extension=NS(CreateMassProperty2=lambda: calls.append("mp2") or mp),
            )

        def _attempt(self, fn, default=None):
            return _attempt(fn, default=default)

        def _handle_com_operation(self, _name, fn):
            try:
                return AdapterResult(status=AdapterResultStatus.SUCCESS, data=fn())
            except Exception as exc:
                return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))

    res = _FakeAdapter().get_mass_properties()
    assert res.is_success
    assert mp.UseSystemUnits is True
    assert calls == [
        ("rebuild", False),
        ("clear", True),
        "mp2",
        "recalculate",
        ("moi", 0),
    ]
    assert res.data.volume == pytest.approx(2000.0)
    assert res.data.surface_area == pytest.approx(4000.0)
    assert res.data.mass == pytest.approx(0.0156)
    assert res.data.center_of_mass == pytest.approx([10.0, 20.0, -30.0])
    assert res.data.moments_of_inertia == {
        "Ixx": 1.0, "Iyy": 5.0, "Izz": 9.0, "Ixy": 2.0, "Ixz": 3.0, "Iyz": 6.0,
    }


def test_io_get_mass_properties_errors_when_recalculate_returns_false():
    from solidworks_mcp.adapters.solidworks.io import SolidWorksIOMixin

    mp = NS(UseSystemUnits=False, Recalculate=lambda: False)

    class _FakeAdapter(SolidWorksIOMixin):
        def __init__(self):
            self.currentModel = NS(
                ForceRebuild3=lambda _top_only: True,
                ClearSelection2=lambda _all_sel: None,
                Extension=NS(CreateMassProperty2=lambda: mp),
            )

        def _attempt(self, fn, default=None):
            return _attempt(fn, default=default)

        def _handle_com_operation(self, _name, fn):
            try:
                return AdapterResult(status=AdapterResultStatus.SUCCESS, data=fn())
            except Exception as exc:
                return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))

    res = _FakeAdapter().get_mass_properties()
    assert not res.is_success
    assert "Recalculate" in (res.error or "")
