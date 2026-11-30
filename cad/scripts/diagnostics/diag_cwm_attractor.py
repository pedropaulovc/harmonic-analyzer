r"""Repro for the ``CopyWithMates2`` free-DOF solver-state attractor.

During the 2026-07-09 channel rework, ``CopyWithMates2`` copies with freed
operational DOF reverted to a deterministic wrong pose on rebuild. This script
compares three landing strategies on escalating topologies (fresh throwaway
assembly per phase, never saved):

  copy A  put-only            ``Transform2`` put to design pose + ``EditRebuild3``.
  copy B  put + drivers       put, add transient drive mates at design pose,
                              delete them, then rebuild (shipped fix in
                              ``build_channel_assembly``).
  copy C  IDragOperator drag  absolute-transform ``Drag()`` (UI Move Components
                              path) + rebuild.

Phases:
  single  rocker on pivot shaft (concentric + axial dim; 1 free DOF, open).
  chain   + connecting-rod on rocker pin (coaxial + axial dim; 2 free DOF, open).
  loop    + root-plane distance on rod ring X (production J3/J5 loop closer;
          5 mates, closed loop, 1 net free DOF).

Results (2026-07-09, all 3 phases, 3 runs): the ~9 deg initial park wander
reproduced everywhere, while bare ``Transform2`` puts held through
``EditRebuild3`` in all 9 cells. The revert attractor only emerged at full
4-part multi-loop channel scale (~100 components), so production keeps
put+drivers (runs 3-4). ``IDragOperator`` landed copies in ~0.2 s/part (vs
~0.8 s per driver mate) and held here.

Run (SolidWorks open)::

    uv run python cad\scripts\diagnostics\diag_cwm_attractor.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # cad/scripts

from _assembly import (  # noqa: E402
    activate_assembly_contract,
    bore_axis_ref,
    coincident_mate,
    component_names,
    component_transform,
    concentric_mate,
    distance_driver,
    named_ref,
    place_component,
    spin_driver,
)

# Distance drivers seed their side from ch-channel's flip seeds
# (cad/config/assemblies/ch-channel.yaml), the assembly this probe mirrors.
activate_assembly_contract("ch-channel")
from _assembly_postbuild import discard_open_documents  # noqa: E402
if __package__:
    from . import _script_paths  # noqa: F401
else:
    import _script_paths  # noqa: F401
from _check import check, log  # noqa: E402
import _config  # noqa: E402
from _com import _flag_only  # noqa: E402
from _session import run_build  # noqa: E402
from _cwm import (  # noqa: E402
    component_constrained_status,
    component_mate_count,
    copy_with_mates,
    external_mate_rows,
    mates_with_owners,
    put_component_pose,
)
from solidworks_mcp.adapters.solidworks.assembly import (  # noqa: E402
    _create_math_transform,
)
from _rocker_interface import PIVOT_MID_Y, ROD_HOLE_X, ROD_HOLE_Y  # noqa: E402
from build_ch_connecting_rod import CENTER_DISTANCE as ROD_C2C  # noqa: E402

IDENTITY = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
SHAFT_R = 6.35 / 2.0
PIVOT_Y = PIVOT_MID_Y  # 8.0 mm (rocker pivot bore at local (0, 8))
# Distance values stay positive; the flip rule resolves these mates on -Z
# (seeding at +Z0 triggered a 2*Z0 flip-seed miss), so stations step along -Z.
Z0 = 10.0  # seed station depth (shaft spans +/-101.6, stations stay inside)
PITCH = _config.machine("channels", "station_pitch_mm")
ROD_DZ = 2.5  # rod Front plane offset off the rocker's (production J2 axial)
PREFIXES = {"ch-rocker-arm", "ch-connecting-rod", "ch-pivot-shaft"}
TOL_MM = 0.1


def _pose(adapter, name: str) -> list[float]:
    a = component_transform(adapter, name)
    return [a[9] * 1000.0, a[10] * 1000.0, a[11] * 1000.0, a[0], a[1]]


def _report(adapter, tag: str, name: str, target: list[float]) -> bool:
    """Print pose vs target; True when within TOL_MM (and spin unrotated)."""
    p = _pose(adapter, name)
    t = [target[9] * 1000.0, target[10] * 1000.0, target[11] * 1000.0,
         target[0], target[1]]
    hold = (max(abs(a - b) for a, b in zip(p[:3], t[:3])) < TOL_MM
            and abs(p[3] - t[3]) < 1e-3 and abs(p[4] - t[4]) < 1e-3)
    log(f"  {tag:34s} {name}: org=({p[0]:8.3f},{p[1]:8.3f},{p[2]:8.3f})"
        f" xrow=({p[3]:+.3f},{p[4]:+.3f})"
        f"  -> {'HOLD' if hold else 'WANDER'}")
    return hold


def _rebuild(adapter) -> None:
    """Run ``EditRebuild3`` and raise on failure so failed solves cannot look like HOLD."""
    model = adapter.currentModel
    if not adapter._attempt(lambda: model.EditRebuild3(), default=False):
        raise RuntimeError(
            "EditRebuild3 returned False -- no-solution/over-defined state")


def _drag_to(adapter, name: str, array16: list[float]) -> bool:
    """Move ``name`` to ``array16`` via absolute-transform ``IDragOperator``."""
    model = adapter.currentModel
    _flag_only(model, "GetDragOperator")
    op = adapter._attempt(lambda: model.GetDragOperator(), default=None)
    if op is None:
        raise RuntimeError("GetDragOperator returned None")
    _flag_only(op, "AddComponent", "BeginDrag", "Drag", "EndDrag")
    comp = model.GetComponentByName(name)
    if not adapter._attempt(lambda: op.AddComponent(comp, False), default=False):
        raise RuntimeError(f"DragOperator.AddComponent failed for {name!r}")
    op.CollisionDetectionEnabled = False
    op.DynamicClearanceEnabled = False
    op.TransformType = 2       # general (translation + rotation)
    op.DragMode = 0            # maximum move (rigid where possible)
    op.UseAbsoluteTransform = True
    if not adapter._attempt(lambda: op.BeginDrag(), default=False):
        raise RuntimeError("BeginDrag failed")
    xform = _create_math_transform(adapter, list(array16))
    moved = adapter._attempt(lambda: op.Drag(xform), default=False)
    adapter._attempt(lambda: op.EndDrag(), default=None)
    return bool(moved)


def _seed_slice(adapter, mode: str) -> dict[str, str]:
    """Author the seed: rocker on the shaft (spin free); ``chain``/``loop``
    add the rod on the rocker pin (swing free); ``loop`` also closes the
    kinematic loop with a root-plane distance pinning the ring bore's X
    (the production J3 loop-closer idiom). Every part lands on-solution."""
    check("create_assembly", adapter.create_assembly())
    place_component(
        adapter, "ch-pivot-shaft", [0.0, 0.0, 0.0], [0.0, 0.0, 0.0], IDENTITY,
        ground=False, label="pivot-shaft (seed, auto-fixed)")
    rocker = place_component(
        adapter, "ch-rocker-arm", [0.0, -PIVOT_Y, -Z0], [0.0, 0.0, 0.0], IDENTITY,
        ground=False, label="rocker-arm seed")
    tgt = [0.0, -PIVOT_Y, -Z0]
    concentric_mate(
        adapter, bore_axis_ref([SHAFT_R, 0.0, 0.0]),
        named_ref(f"Axis1@{rocker}", "AXIS"),
        label="J1 rocker radial", verify=(rocker, tgt))
    distance_driver(
        adapter, named_ref(f"Front Plane@{rocker}", "PLANE"),
        named_ref("Front Plane", "PLANE"), Z0,
        label=f"J1 rocker axial d={Z0:.2f}", verify=(rocker, tgt))
    comps = {"ch-rocker-arm": rocker}
    if mode in ("chain", "loop"):
        # Rod hanging plumb below the rocker's rod pin (local (127.37, 15.30)
        # -> world (127.37, 7.30)); ring centre = rod origin, pin at local +Y.
        pin = [ROD_HOLE_X, ROD_HOLE_Y - PIVOT_Y]
        rod = place_component(
            adapter, "ch-connecting-rod",
            [pin[0], pin[1] - ROD_C2C, -Z0 - ROD_DZ],
            [0.0, 0.0, 0.0], IDENTITY,
            ground=False, label="connecting-rod seed")
        rod_tgt = [pin[0], pin[1] - ROD_C2C, -Z0 - ROD_DZ]
        coincident_mate(
            adapter, named_ref(f"Axis2@{rocker}", "AXIS"),
            named_ref(f"Axis2@{rod}", "AXIS"),
            label="J2 rod coaxial pin", verify=(rod, rod_tgt))
        distance_driver(
            adapter, named_ref(f"Front Plane@{rod}", "PLANE"),
            named_ref(f"Front Plane@{rocker}", "PLANE"), ROD_DZ,
            label=f"J2 rod axial d={ROD_DZ:.2f}", verify=(rod, rod_tgt))
        comps["ch-connecting-rod"] = rod
        if mode == "loop":
            # Close the ground-rocker-rod-ground loop by fixing ring bore X
            # off Right Plane (production J3 idiom), leaving 1 net free DOF.
            distance_driver(
                adapter, named_ref(f"Axis1@{rod}", "AXIS"),
                named_ref("Right Plane", "PLANE"), pin[0],
                label=f"J6 ring X={pin[0]:.2f} (loop closer)",
                verify=(rod, rod_tgt))
    return comps


def _slice_slots(adapter, seed: dict[str, str]) -> tuple[int, list[float], int]:
    """Return ``(mate_count, external_slot_values_m, z_ladder_slot_index)``.

    Every live dim slot must carry its seed value (0.0 zeroes the copied dim);
    the J1 axial ladder slot is identified by matching ``Z0``.
    """
    instances = set(seed.values())
    rows = [r for r in mates_with_owners(adapter, PREFIXES)
            if r["instances"] & instances]
    ext = external_mate_rows(rows, instances)
    values = [(r["mm"] or 0.0) / 1000.0 if r["type"] == "MateDistanceDim"
              else 0.0 for r in ext]
    ladder = [i for i, r in enumerate(ext)
              if r["type"] == "MateDistanceDim" and abs(r["mm"] - Z0) < 1e-6]
    assert len(ladder) == 1, (ladder, [(r["name"], r["mm"]) for r in ext])
    return len(rows), values, ladder[0]


def _copy(adapter, seed: dict[str, str], n: int, values_m: list[float],
          dim_slot: int, station: int) -> dict[str, str]:
    # Values map to external mates in tree order (phase-H calibration), padded to n.
    values = list(values_m) + [0.0] * (n - len(values_m))
    values[dim_slot] = (Z0 + station * PITCH) / 1000.0
    before = set(component_names(adapter))
    copy_with_mates(adapter, list(seed.values()), n, values)
    comps: dict[str, str] = {}
    for name in sorted(set(component_names(adapter)) - before):
        comps[name.rsplit("-", 1)[0]] = name
    assert set(comps) == set(seed), comps
    return comps


def _targets(seed_arrays: dict[str, list[float]],
             station: int) -> dict[str, list[float]]:
    """Compute station targets from the initial seed snapshot (not live poses,
    which could drift on an under-constrained seed and mask wander)."""
    out = {}
    for part, a in seed_arrays.items():
        a = list(a)
        a[11] -= station * PITCH / 1000.0
        out[part] = a
    return out


def _land_put(adapter, comps, targets) -> None:
    for part, name in comps.items():
        put_component_pose(adapter, name, targets[part])


def _land_drivers(adapter, comps, targets) -> None:
    """The shipped fix: puts + transient drive mates + delete (see
    build_channel_assembly's copy dispatch)."""
    from build_ch_channel_assembly import _delete_feature
    _land_put(adapter, comps, targets)
    rocker = comps["ch-rocker-arm"]
    drives = []
    mate = spin_driver(
        adapter, named_ref(f"Axis2@{rocker}", "AXIS"), (0.0, 0.0),
        (ROD_HOLE_X, ROD_HOLE_Y - PIVOT_Y),
        label=f"repro rocker spin -> {ROD_HOLE_X:.1f},{ROD_HOLE_Y - PIVOT_Y:.1f}",
        verify=(rocker, [v * 1000.0 for v in targets["ch-rocker-arm"][9:12]]))
    drives.append(mate["name"])
    if "ch-connecting-rod" in comps:
        _land_put(adapter, comps, targets)
        rod = comps["ch-connecting-rod"]
        t = targets["ch-connecting-rod"]
        pin = (ROD_HOLE_X, ROD_HOLE_Y - PIVOT_Y)
        ring = (t[9] * 1000.0, t[10] * 1000.0)
        mate = spin_driver(
            adapter, named_ref(f"Axis1@{rod}", "AXIS"), pin, ring,
            label=f"repro rod swing -> ring {ring[0]:.1f},{ring[1]:.1f}",
            verify=(rod, [v * 1000.0 for v in t[9:12]]))
        drives.append(mate["name"])
    for name in reversed(drives):
        _delete_feature(adapter, name)


def _land_drag(adapter, comps, targets) -> None:
    for part, name in comps.items():
        moved = _drag_to(adapter, name, targets[part])
        log(f"  drag {name}: moved={moved}")


_PHASE_LABELS = {
    "single": "single (rocker, 1 free DOF, open)",
    "chain": "chain (rocker+rod, 2 free DOF, open)",
    "loop": "loop (rocker+rod+ring-X closer, 1 net free DOF, CLOSED)",
}


def _phase(adapter, mode: str) -> dict[str, bool]:
    log(f"=== phase: {_PHASE_LABELS[mode]} ===")
    # Discard transient docs without triggering the Save Modified Documents modal.
    discard_open_documents(adapter)
    seed = _seed_slice(adapter, mode)
    n, slot_values, dim_slot = _slice_slots(adapter, seed)
    log(f"seed slice: {n} mates, ext dims {slot_values}, ladder slot {dim_slot}")
    # Snapshot seed transforms, mate counts, and constraint status before copying.
    seed_arrays = {p: list(component_transform(adapter, c))
                   for p, c in seed.items()}
    seed_counts = {p: component_mate_count(adapter, c)
                   for p, c in seed.items()}
    seed_status = {p: component_constrained_status(adapter, c)
                   for p, c in seed.items()}
    verdicts: dict[str, bool] = {}
    strategies = (
        ("A put-only", _land_put),
        ("B put+drivers (shipped fix)", _land_drivers),
        ("C IDragOperator drag (UI path)", _land_drag),
    )
    for station, (tag, land) in enumerate(strategies, start=1):
        comps = _copy(adapter, seed, n, slot_values, dim_slot, station)
        targets = _targets(seed_arrays, station)
        log(f"--- copy {tag} at station {station} ---")
        for part, name in comps.items():
            _report(adapter, "post-copy (parked)", name, targets[part])
        land(adapter, comps, targets)
        for part, name in comps.items():
            _report(adapter, "post-landing", name, targets[part])
        _rebuild(adapter)
        hold = all(
            _report(adapter, "post-EditRebuild3", name, targets[part])
            for part, name in comps.items())
        # Verify copied mate count and constraint status so dropped mates
        # cannot fake a HOLD.
        for part, name in comps.items():
            mates = component_mate_count(adapter, name)
            status = component_constrained_status(adapter, name)
            if mates != seed_counts[part] or status != seed_status[part]:
                log(f"  !! {name}: mates={mates} (seed {seed_counts[part]}),"
                    f" status={status} (seed {seed_status[part]})"
                    " -- copy incomplete, verdict forced WANDER")
                hold = False
        # The seed itself must not have drifted, or the snapshot targets no
        # longer describe the design ladder.
        for part, name in seed.items():
            if not _report(adapter, "seed drift check", name,
                           _targets(seed_arrays, 0)[part]):
                raise RuntimeError(f"seed {name} drifted off its snapshot")
        verdicts[tag] = hold
        log(f"  VERDICT {tag}: {'HOLD' if hold else 'WANDER'}")
    return verdicts


def build(adapter) -> dict[str, str]:
    try:
        out: dict[str, str] = {}
        for mode in ("single", "chain", "loop"):
            verdicts = _phase(adapter, mode)
            out[mode] = ", ".join(
                f"{t}={'HOLD' if v else 'WANDER'}" for t, v in verdicts.items())
        log("=== SUMMARY ===")
        for k, v in out.items():
            log(f"  {k}: {v}")
        return out
    finally:
        discard_open_documents(adapter)


if __name__ == "__main__":
    sys.exit(run_build(build))
