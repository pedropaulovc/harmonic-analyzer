"""Offline tests and positive controls for verify:kinematics magnifier minimum-pose gate (#748)."""

from __future__ import annotations

import math
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import build_mg_magnifier_assembly as mag
import error_budget as eb
import mg_magnifying_lever_geom as lever_geom
import mg_magnifying_wheel_geom as wheel_geom
import mg_output_fixture_geom as fixture_geom
import sh_vn_music_wire_lever_geom as wire_geom
import _telemetry
import verify


class _OkResult:
    def __init__(self, data: Any = None) -> None:
        self.is_success = True
        self.error = ""
        self.data = data


class _FakeMate:
    def __init__(self, name: str, owners: tuple[str, ...]) -> None:
        self.Name = name
        self._owners = owners
        self.suppressed = False

    def GetSpecificFeature2(self) -> "_FakeMate":
        return self

    def GetMateEntityCount(self) -> int:
        return len(self._owners)

    def MateEntity(self, index: int) -> Any:
        owner = self._owners[index]
        return SimpleNamespace(ReferenceComponent=SimpleNamespace(Name2=owner))


class _FakeParam:
    def __init__(self, value_rad: float) -> None:
        self.SystemValue = value_rad


class _FakeMinPoseAdapter:
    """Kinematic double for ``mg-magnifier.SLDASM`` minimum-pose re-posing and sweep."""

    def __init__(
        self,
        *,
        freeze_wheel: bool = False,
        hook_drift_mm: float = 0.0,
        axis_drift_mm: float = 0.0,
        hub_z_drift_mm: float = 0.0,
        clamp_move_scale: float = 1.0,
        fail_interference_at: float | None = None,
        health_fault: bool = False,
        angle_sign: float = 1.0,
    ) -> None:
        self.freeze_wheel = freeze_wheel
        self.hook_drift_mm = hook_drift_mm
        self.axis_drift_mm = axis_drift_mm
        self.hub_z_drift_mm = hub_z_drift_mm
        self.clamp_move_scale = clamp_move_scale
        self.fail_interference_at = fail_interference_at
        self.health_fault = health_fault
        self.angle_sign = angle_sign
        self.discarded = False
        self.checked_rocks: list[float] = []
        self.rebuilt_rocks: list[float] = []
        self.hub_depth_mates: list[dict[str, Any]] = []

        self.geom = verify._magnifier_minimum_pose_geometry()
        self.wire_length_mm = wire_geom.WIRE_LEN
        self.clamp_shift_x = 0.0
        self.wheel_base_deg = 0.0
        self.wire_rotated_deg = 0.0
        self.rock_param = _FakeParam(math.radians(90.0))
        self.rock_mate_added = False
        self.theta_min = wire_geom.tangent_theta(
            self.geom["hook_min_mm"][0], self.geom["hook_min_mm"][1]
        )

        self.mates = [
            _FakeMate("Lock_ClampLever", ("mg-magnifying-clamp-1", "mg-magnifying-lever-1")),
            _FakeMate("Coincident_Hook", ("sh-vn-music-wire-1", "mg-output-fixture-1")),
            _FakeMate("Distance_Drum", ("sh-vn-music-wire-1", "mg-magnifying-wheel-1")),
            _FakeMate("Coincident_Yoke", ("mg-magnifying-wheel-1", "sh-vn-music-wire-1")),
        ]
        self.deleted_mates: set[str] = set()
        self.suppressed_mates: set[str] = set()

        self.wire_part_doc = SimpleNamespace(
            GetPathName=lambda: "C:/fake/sh-vn-music-wire.SLDPRT",
            GetTitle=lambda: "sh-vn-music-wire.SLDPRT",
            ForceRebuild3=lambda _top: True,
            FeatureByName=lambda fname: (
                SimpleNamespace(
                    GetSpecificFeature2=lambda: SimpleNamespace(
                        GetRefPoint=lambda: SimpleNamespace(
                            ArrayData=[0.0, self.wire_length_mm / 1000.0, 0.0]
                        )
                    )
                )
                if fname == "HookPoint"
                else None
            ),
        )
        def _record_rebuild(_top: bool = False) -> bool:
            if self.rock_mate_added:
                self.rebuilt_rocks.append(self.rock_deg)
            return True

        self.asm_doc = SimpleNamespace(
            GetTitle=lambda: "mg-magnifier.SLDASM",
            ForceRebuild3=_record_rebuild,
            EditRebuild3=_record_rebuild,
            Parameter=lambda pname: self.rock_param if pname == "D1@Angle_MinPoseRock" else None,
            GetComponentByName=lambda cname: (
                SimpleNamespace(GetModelDoc2=lambda: self.wire_part_doc)
                if cname == "sh-vn-music-wire-1"
                else SimpleNamespace(Name2=cname)
            ),
            ClosestDistance=lambda _a, _b: (0.005, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
        )
        self.currentModel: Any = self.asm_doc
        self.swApp = SimpleNamespace(
            CloseAllDocuments=lambda _save: None,
            ActivateDoc3=lambda title, _u, _o, _e: (
                (self.asm_doc, 0) if title == "mg-magnifier.SLDASM" else (self.wire_part_doc, 0)
            ),
        )

    def _attempt(self, fn: Any, *, default: Any = None) -> Any:
        return fn()

    def open_model(self, path: str) -> _OkResult:
        self.currentModel = (
            self.wire_part_doc if path.endswith("sh-vn-music-wire.SLDPRT") else self.asm_doc
        )
        return _OkResult()

    def list_configurations(self) -> _OkResult:
        return _OkResult(["Default"])

    def set_active_configuration(self, _name: str) -> _OkResult:
        return _OkResult()

    def delete_mate(self, params: Any) -> _OkResult:
        self.deleted_mates.add(params.name)
        return _OkResult({"name": params.name, "removed": True})

    def suppress_mate(self, params: Any) -> _OkResult:
        if params.suppress:
            self.suppressed_mates.add(params.name)
        else:
            self.suppressed_mates.discard(params.name)
        return _OkResult({"name": params.name, "suppressed": params.suppress})

    def move_component(self, params: Any) -> _OkResult:
        if params.name == "mg-magnifying-clamp-1" and params.relative:
            self.clamp_shift_x += float(params.position[0]) * self.clamp_move_scale
        return _OkResult()

    def rotate_component(self, params: Any) -> _OkResult:
        if params.name == "mg-magnifying-wheel-1":
            self.wheel_base_deg += float(params.angle)
        elif params.name == "sh-vn-music-wire-1":
            self.wire_rotated_deg += float(params.angle)
        return _OkResult()

    def set_global_variable(self, params: Any) -> _OkResult:
        assert params.name == "WireLength"
        assert params.configuration == wire_geom.CONFIGURATION
        self.wire_length_mm = float(params.expression.removesuffix("mm"))
        return _OkResult({"value": self.wire_length_mm})

    @property
    def rock_deg(self) -> float:
        if not self.rock_mate_added:
            return 0.0
        return self.angle_sign * (math.degrees(self.rock_param.SystemValue) - 90.0)

    def _fixture_pose(self) -> tuple[list[list[float]], list[float]]:
        kx, ky = float(mag.KNIFE[0]), float(mag.KNIFE_CONTACT_Y)
        rad = math.radians(self.rock_deg)
        c, s = math.cos(rad), math.sin(rad)
        base_pos = [
            mag.FIXTURE_POSITION[0] + self.clamp_shift_x,
            mag.FIXTURE_POSITION[1],
            mag.FIXTURE_POSITION[2],
        ]
        vx, vy = base_pos[0] - kx, base_pos[1] - ky
        pos = [kx + vx * c - vy * s, ky + vx * s + vy * c, base_pos[2]]
        rows = [
            [r[0] * c - r[1] * s, r[0] * s + r[1] * c, r[2]]
            for r in mag.FIXTURE_ROWS
        ]
        return rows, pos

    def _hook_world(self) -> list[float]:
        rows, pos = self._fixture_pose()
        return [
            pos[k]
            + fixture_geom.HOOK_LOCAL[0] * rows[0][k]
            + fixture_geom.HOOK_LOCAL[1] * rows[1][k]
            + fixture_geom.HOOK_LOCAL[2] * rows[2][k]
            for k in range(3)
        ]

    def component_transform(self, comp: str) -> list[float]:
        if comp == "mg-magnifying-clamp-1":
            pos = [
                mag.CLAMP_POS[0] + self.clamp_shift_x,
                mag.CLAMP_POS[1],
                mag.CLAMP_POS[2],
            ]
            return [1, 0, 0, 0, 1, 0, 0, 0, 1, pos[0] / 1000, pos[1] / 1000, pos[2] / 1000, 1, 0, 0, 0]
        if comp == "mg-output-fixture-1":
            rows, pos = self._fixture_pose()
            return [*rows[0], *rows[1], *rows[2], pos[0] / 1000, pos[1] / 1000, pos[2] / 1000, 1, 0, 0, 0]
        if comp == "mg-magnifying-vertical-rod-1":
            pos = [mag.CLAMP_X + self.clamp_shift_x, mag.VROD_TOP_Y, mag.VROD_Z]
            return [1, 0, 0, 0, 1, 0, 0, 0, 1, pos[0] / 1000, pos[1] / 1000, pos[2] / 1000, 1, 0, 0, 0]
        if comp == "sh-vn-thumb-screw-1":
            pos = [mag.CLAMP_X + self.clamp_shift_x, mag.THUMB_SCREW_OUTER_FACE_Y, mag.LEVER_ROD_Z]
            return [1, 0, 0, 0, 1, 0, 0, 0, 1, pos[0] / 1000, pos[1] / 1000, pos[2] / 1000, 1, 0, 0, 0]
        if comp == "sh-vn-thumb-screw-2":
            pos = [
                mag.FIXTURE_SCREW_POSITION[0] + self.clamp_shift_x,
                mag.FIXTURE_SCREW_POSITION[1],
                mag.FIXTURE_SCREW_POSITION[2],
            ]
            return [1, 0, 0, 0, 1, 0, 0, 0, 1, pos[0] / 1000, pos[1] / 1000, pos[2] / 1000, 1, 0, 0, 0]
        if comp == "mg-magnifying-wheel-1":
            hook = self._hook_world()
            end_now = wire_geom.tangent_end(hook[0], hook[1])
            d_len = math.dist(hook, end_now) - self.geom["wire_len_mm"]
            d_theta_deg = math.degrees(
                wire_geom.tangent_theta(hook[0], hook[1]) - self.theta_min
            )
            yoke_deg = (
                0.0
                if self.freeze_wheel
                else d_theta_deg
                - math.degrees(
                    math.asin(max(-0.99, min(0.99, d_len / wire_geom.YOKE_PITCH_R)))
                )
            )
            ang = math.radians(self.wheel_base_deg + yoke_deg)
            c, s = math.cos(ang), math.sin(ang)
            return [
                c, s, 0, -s, c, 0, 0, 0, 1,
                mag.WHEEL_X / 1000, mag.WHEEL_BAR_Y / 1000, mag.WHEEL_MID_Z / 1000,
                1, 0, 0, 0,
            ]
        if comp == "sh-vn-music-wire-1":
            hook = self._hook_world()
            end_tan = wire_geom.tangent_end(hook[0], hook[1])
            delta = [h - e for h, e in zip(hook, end_tan, strict=True)]
            dist = math.hypot(*delta)
            u = [v / dist for v in delta]
            n = [u[1], -u[0], 0.0]
            # Place wire origin so its HookPoint meets hook (plus optional fault drifts).
            # Hub-end Z drift tilts the wire out of plane while holding d_axis and d_hook.
            z_drift = self.hub_z_drift_mm if abs(self.rock_deg) > 1e-6 else 0.0
            raw_origin = [
                hook[0] - self.wire_length_mm * u[0] + self.axis_drift_mm * n[0] + self.hook_drift_mm,
                hook[1] - self.wire_length_mm * u[1] + self.axis_drift_mm * n[1],
                hook[2] - self.wire_length_mm * u[2] - z_drift,
            ]
            # Re-aim u from tilted origin toward hook so hook residual stays 0 on Z drift.
            if z_drift != 0.0:
                vec = [hook[k] - raw_origin[k] for k in range(3)]
                vlen = math.hypot(*vec)
                u = [v / vlen for v in vec]
                raw_origin = [
                    hook[k] - self.wire_length_mm * u[k] for k in range(3)
                ]
            x = [u[1], -u[0], 0.0]
            xlen = math.hypot(x[0], x[1])
            x = [x[0] / xlen, x[1] / xlen, 0.0]
            z = [
                x[1] * u[2] - x[2] * u[1],
                x[2] * u[0] - x[0] * u[2],
                x[0] * u[1] - x[1] * u[0],
            ]
            return [
                *x, *u, *z,
                raw_origin[0] / 1000, raw_origin[1] / 1000, raw_origin[2] / 1000,
                1, 0, 0, 0,
            ]
        return [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0]


def _wire_min_pose_seat(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, adapter: _FakeMinPoseAdapter
) -> None:
    sldasm = tmp_path / "mg-magnifier.SLDASM"
    sldasm.write_bytes(b"fake")
    monkeypatch.setattr(verify, "OUT_SLDASM", tmp_path)
    monkeypatch.setattr(verify, "active_configuration_name", lambda _a: "Default")
    monkeypatch.setattr(
        verify,
        "bind_component_selectors",
        lambda _model, _sels: {"@LeverWire:1": "sh-vn-music-wire-1"},
    )
    monkeypatch.setattr(
        verify,
        "component_names",
        lambda _a: [
            "mg-magnifying-lever-1",
            "mg-magnifying-bracket-1",
            "mg-magnifying-clamp-1",
            "mg-magnifying-vertical-rod-1",
            "mg-output-fixture-1",
            "mg-magnifying-wheel-1",
            "mg-wheel-drum-1",
            "sh-vn-thumb-screw-1",
            "sh-vn-thumb-screw-2",
            "sh-vn-music-wire-1",
        ],
    )
    monkeypatch.setattr(verify, "_mate_group_subfeatures", lambda a: a.mates)
    monkeypatch.setattr(verify, "component_transform", lambda a, comp: a.component_transform(comp))
    monkeypatch.setattr(
        verify,
        "component_origin",
        lambda a, comp: [v * 1000.0 for v in a.component_transform(comp)[9:12]],
    )
    monkeypatch.setattr(
        verify,
        "world_point",
        lambda a, comp, local: a._hook_world() if comp == "mg-output-fixture-1" else [0.0, 0.0, 0.0],
    )
    monkeypatch.setattr(verify, "lock_mate", lambda *_a, **_k: {"name": "Lock_New"})
    monkeypatch.setattr(
        verify,
        "component_named_ref",
        lambda comp, feature, kind: {"component": comp, "feature": feature, "kind": kind},
    )

    def _add_distance(
        a: _FakeMinPoseAdapter, ref_a: Any, ref_b: Any, distance: float, **kwargs: Any
    ) -> dict[str, str]:
        a.hub_depth_mates.append(
            {"ref_a": ref_a, "ref_b": ref_b, "distance": distance, **kwargs}
        )
        return {"name": "Distance_MinPoseHubZ"}

    monkeypatch.setattr(verify, "distance_driver", _add_distance)

    def _add_angle(a: _FakeMinPoseAdapter, *_args: Any, **_kwargs: Any) -> dict[str, str]:
        a.rock_mate_added = True
        return {"name": "Angle_MinPoseRock"}

    monkeypatch.setattr(verify, "angle_driver", _add_angle)
    monkeypatch.setattr(
        verify,
        "whats_wrong",
        lambda a, _m: [("Lock_New", 48, False)] if a.health_fault else [],
    )

    def _check_interference(a: _FakeMinPoseAdapter, **_kwargs: Any) -> None:
        a.checked_rocks.append(a.rock_deg)
        if a.fail_interference_at is not None and abs(a.rock_deg - a.fail_interference_at) < 0.2:
            raise RuntimeError("interference detected at minimum pose")

    monkeypatch.setattr(verify, "check_no_interference", _check_interference)

    def _discard(a: _FakeMinPoseAdapter) -> None:
        a.discarded = True

    monkeypatch.setattr(verify._seat_session, "discard_open_documents", _discard)


def test_minimum_pose_geometry_matches_error_budget_and_clears_wheel() -> None:
    """Offline geometry matches error_budget, solves exact nonlinear +-25 mm rock,
    and keeps every wheel surface gap clear."""
    geom = verify._magnifier_minimum_pose_geometry()
    nom = eb.nominal()
    r_min, r_built, _ = lever_geom.operating_clamp_radius_band()

    assert geom["r_min_mm"] == pytest.approx(r_min)
    assert geom["r_built_mm"] == pytest.approx(r_built)
    assert geom["r_min_mm"] == pytest.approx(nom.lever_r_min)
    assert geom["wire_arm_min_mm"] == pytest.approx(eb.wire_moment_arm(nom, nom.lever_r_min))
    hook_eb, end_eb = eb.wire_rest_run(nom, nom.lever_r_min)
    assert geom["hook_min_mm"] == pytest.approx(tuple(hook_eb))
    assert geom["end_min_mm"] == pytest.approx(tuple(end_eb))
    assert geom["wire_len_mm"] == pytest.approx(math.dist(hook_eb, end_eb))

    # Nonlinear rock angles are asymmetric (|rock_neg| > rock_pos) and each reaches
    # the exact +-pen_trace_half_mm stroke at the pen.
    kx, ky = float(mag.KNIFE[0]), float(mag.KNIFE_CONTACT_Y)
    hx0, hy0, hz0 = geom["hook_min_mm"]
    for rock_deg, target_pen_mm in (
        (geom["rock_neg_deg"], -geom["pen_half_mm"]),
        (geom["rock_pos_deg"], +geom["pen_half_mm"]),
    ):
        rad = math.radians(rock_deg)
        c, s = math.cos(rad), math.sin(rad)
        hx = kx + (hx0 - kx) * c - (hy0 - ky) * s
        hy = ky + (hx0 - kx) * s + (hy0 - ky) * c
        wire_delta = math.dist((hx, hy, hz0), wire_geom.tangent_end(hx, hy)) - geom["wire_len_mm"]
        assert wire_delta * wheel_geom.WIRE_RATIO == pytest.approx(target_pen_mm, abs=1e-6)
    assert abs(geom["rock_neg_deg"]) > geom["rock_pos_deg"] > 3.5
    assert geom["expected_wheel_span_deg"] == pytest.approx(
        abs(geom["expected_wheel_neg_deg"] - geom["expected_wheel_pos_deg"])
    )
    gaps = wire_geom.run_gaps(geom["hook_min_mm"], geom["end_min_mm"])
    assert min(gaps.values()) >= wire_geom.CLEARANCE


@pytest.mark.parametrize("angle_sign", [1.0, -1.0])
def test_min_pose_happy_path_gates_full_bidirectional_stroke_and_discards(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, angle_sign: float
) -> None:
    """Happy path exercises rest + both exact nonlinear stroke extremes, steps
    smoothly back through half-steps, pins hub Z, emits spans, and discards unsaved."""
    from opentelemetry.sdk.trace import TracerProvider as SdkTracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
        InMemorySpanExporter,
    )
    from typing import cast

    _telemetry.configure()
    span_capture = InMemorySpanExporter()
    cast(SdkTracerProvider, _telemetry.trace.get_tracer_provider()).add_span_processor(
        SimpleSpanProcessor(span_capture)
    )

    adapter = _FakeMinPoseAdapter(angle_sign=angle_sign)
    _wire_min_pose_seat(monkeypatch, tmp_path, adapter)
    report = verify.Report()
    verify._verify_magnifier_minimum_pose(adapter, report)

    assert report.failed == []
    assert set(report.passed) == {
        "min-pose:mg-magnifier:clamp-station",
        "min-pose:mg-magnifier:model-healthy",
        "min-pose:mg-magnifier:interference-free",
        "min-pose:mg-magnifier:wire-rides-hub",
        "min-pose:mg-magnifier:hook-ball-holds",
        "min-pose:mg-magnifier:coupling-alive",
        "min-pose:mg-magnifier:restores-to-rest",
    }
    assert adapter.discarded is True
    assert adapter.suppressed_mates == set()

    # Transient hub-depth mate pinned wire_swing to DRUM_END_Z with explicit flip.
    assert len(adapter.hub_depth_mates) == 1
    assert adapter.hub_depth_mates[0]["ref_a"]["feature"] == "HubPoint"
    assert adapter.hub_depth_mates[0]["distance"] == pytest.approx(wire_geom.DRUM_END_Z)
    assert adapter.hub_depth_mates[0]["flip"] is (wire_geom.DRUM_END_Z < 0.0)

    # Exact nonlinear stroke extremes checked regardless of angle mate sign.
    rock_neg = adapter.geom["rock_neg_deg"]
    rock_pos = adapter.geom["rock_pos_deg"]
    assert sorted(adapter.checked_rocks) == pytest.approx([rock_neg, 0.0, rock_pos], abs=1e-6)

    # Every consecutive rebuild step (outward and return) is a small half-step.
    max_step = max(
        abs(b - a) for a, b in zip(adapter.rebuilt_rocks, adapter.rebuilt_rocks[1:])
    )
    assert max_step <= max(abs(rock_neg), abs(rock_pos)) / 2.0 + 0.35
    assert adapter.rebuilt_rocks[-1] == pytest.approx(0.0, abs=1e-6)

    # Telemetry spans cover open, repose, sweep, and discard (no unspanned COM gap).
    span_names = {s.name for s in span_capture.get_finished_spans()}
    assert {
        "verify.min_pose",
        "verify.open",
        "verify.min_pose.repose",
        "verify.min_pose.sweep",
        "verify.min_pose.discard",
    }.issubset(span_names)


def test_min_pose_interference_at_stroke_extreme_fails_and_discards(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    rock_neg = verify._magnifier_minimum_pose_geometry()["rock_neg_deg"]
    adapter = _FakeMinPoseAdapter(fail_interference_at=rock_neg)
    _wire_min_pose_seat(monkeypatch, tmp_path, adapter)
    report = verify.Report()
    verify._verify_magnifier_minimum_pose(adapter, report)

    failed = {label for label, _ in report.failed}
    assert failed == {"min-pose:mg-magnifier:interference-free"}
    assert adapter.discarded is True


@pytest.mark.parametrize(
    "fault_kwargs, expected_gate",
    [
        ({"freeze_wheel": True}, "min-pose:mg-magnifier:coupling-alive"),
        ({"hook_drift_mm": 0.2}, "min-pose:mg-magnifier:hook-ball-holds"),
        ({"axis_drift_mm": 0.2}, "min-pose:mg-magnifier:wire-rides-hub"),
        ({"hub_z_drift_mm": 0.2}, "min-pose:mg-magnifier:wire-rides-hub"),
        ({"hub_z_drift_mm": 6.0}, "min-pose:mg-magnifier:wire-rides-hub"),
        ({"clamp_move_scale": 0.5}, "min-pose:mg-magnifier:clamp-station"),
        ({"health_fault": True}, "min-pose:mg-magnifier:model-healthy"),
    ],
)
def test_min_pose_positive_controls_catch_each_defect(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    fault_kwargs: dict[str, Any],
    expected_gate: str,
) -> None:
    adapter = _FakeMinPoseAdapter(**fault_kwargs)
    _wire_min_pose_seat(monkeypatch, tmp_path, adapter)
    report = verify.Report()
    verify._verify_magnifier_minimum_pose(adapter, report)

    failed = {label for label, _ in report.failed}
    assert expected_gate in failed
    assert adapter.discarded is True


def test_min_pose_distance_driver_passes_explicit_flip_without_active_contract(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Real ``_assembly.distance_driver`` must not call ``_seed_flip()`` /
    ``_active_contract()`` during ``verify:kinematics`` (Codjiflo r2 P1)."""
    import _assembly

    adapter = _FakeMinPoseAdapter()
    _wire_min_pose_seat(monkeypatch, tmp_path, adapter)
    # Restore the real distance_driver and clear any active assembly contract so
    # an omitted flip would raise RuntimeError inside _seed_flip().
    monkeypatch.setattr(verify, "distance_driver", _assembly.distance_driver)
    monkeypatch.setattr(_assembly, "_ACTIVE_CONTRACT", None)

    captured_mates: list[dict[str, Any]] = []

    def _fake_mate(
        _adapter: Any,
        label: str,
        kind: str,
        entities: list[Any],
        *,
        verify: tuple[str, list[float]] | None = None,
        witness: tuple[list[float], list[float]] | None = None,
        flip: bool = False,
        **kw: Any,
    ) -> dict[str, str]:
        captured_mates.append(
            {
                "label": label,
                "kind": kind,
                "entities": entities,
                "verify": verify,
                "witness": witness,
                "flip": flip,
                **kw,
            }
        )
        return {"name": "Distance_MinPoseHubZ"}

    monkeypatch.setattr(_assembly, "_mate", _fake_mate)

    report = verify.Report()
    verify._verify_magnifier_minimum_pose(adapter, report)

    assert report.failed == []
    assert len(captured_mates) == 1
    mate = captured_mates[0]
    assert mate["kind"] == "distance"
    assert mate["flip"] is (wire_geom.DRUM_END_Z < 0.0)
    assert mate["distance"] == pytest.approx(abs(wire_geom.DRUM_END_Z))
    assert adapter.discarded is True
