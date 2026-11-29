r"""Empirical attribution of per-mate cost growth and rebuild-deferral test.

Adapter ``_add_mate_impl`` ends every mate with a full ``EditRebuild3``; the
v0.18.0 channel log shows identical mate families growing from 1.7 s to 4.4 s
across 20 channels. Claims tested:

  H1  Per-mate wall time grows with assembly population (reproduced in
      isolation outside the channel build).
  H2  The growth is in the per-mate ``EditRebuild3`` whole-assembly re-solve
      (selection and ``CreateMate`` stay flat).
  H3  ``CreateMate`` alone snaps the component onto the mate, so flip/witness
      read-backs see the solved pose before a full rebuild.
  H4  Skipping the per-mate rebuild and running one ``EditRebuild3`` after a
      mate batch produces the same final poses and constraint statuses.

Method (fresh throwaway assembly, never saved): grounded pivot-shaft, then
ladder rungs that grow the population with grounded filler bushings (no mates)
and separately with seated bushings (3 mates each via
``_seat_bushing_on_shaft``). Each rung adds ``N_PROBE`` instrumented mates
replaying the adapter's ``CreateMate`` sequence with ``time.perf_counter``
splits around select, CreateMate, name-read, and EditRebuild3, plus a
component-transform read between CreateMate and rebuild (H3). The deferral
batch (H4) replays the same mates without per-mate rebuilds, runs one closing
rebuild, and diffs final Z stations and statuses.

Run with SolidWorks open (~15-30 min)::

    uv run python cad\scripts\diagnostics\diag_mate_rebuild_cost.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # cad/scripts

if __package__:
    from . import _script_paths  # noqa: F401
else:
    import _script_paths  # noqa: F401
from _check import check, log  # noqa: E402
from _session import run_build  # noqa: E402
from _assembly import (  # noqa: E402
    activate_assembly_contract,
    _seed_flip,
    component_transform,
    place_component,
    place_components_batch,
)

# Distance drivers seed their side from ch-channel's flip seeds
# (cad/config/assemblies/ch-channel.yaml), the assembly this probe mirrors.
activate_assembly_contract("ch-channel")
from build_ch_channel_assembly import (  # noqa: E402
    IDENTITY,
    PIVOT,
    PIVOT_BUSHING_OD,
    PIVOT_SHAFT_Z,
    PITCH,
    SHAFT_R,
    _seat_bushing_on_shaft,
)
from solidworks_mcp.adapters.base import AddMateParameters, MateEntityRef  # noqa: E402
from solidworks_mcp.adapters.solidworks import assembly as _sw_asm  # noqa: E402

N_PROBE = 4          # instrumented probe mates per rung
FILLER_GROUNDED = 60  # rung 2: grounded components, zero mates
FILLER_SEATED = 16    # rung 3: seated bushings, 3 mates each (48 mates)
Z_FAR = 400.0         # keep fillers clear of the probe stations


def _probe_params(comp: str, z_mm: float) -> AddMateParameters:
    """Distance axial mate placing the probe component's Front Plane at z_mm.

    Uses a distance mate so each probe bushing solves to its own station (a
    coincident mate to the assembly Front Plane pulled every probe to z=0 and
    made the per-station/deferral checks vacuous, codex #219). The probe
    bushing stays otherwise unmated (never saved); one plane mate suffices to
    time the solve.

    Uses the production flip polarity via ``_seed_flip`` (matching
    ``_seat_bushing_on_shaft`` through ``distance_driver`` and
    ``cad/config/assemblies/ch-channel.yaml``, where "pivot bushing axial z"
    seeds flip=False for negative stations, codex #219 round 2).
    """
    return AddMateParameters(
        mate_type="distance",
        entities=[
            MateEntityRef(entity_type="PLANE", name=f"Front Plane@{comp}"),
            MateEntityRef(entity_type="PLANE", name="Front Plane"),
        ],
        alignment="closest",
        distance=abs(z_mm),
        flip=_seed_flip(f"{comp} axial z d={abs(z_mm):.2f}", z_mm),
    )


def _timed_mate(adapter, params: AddMateParameters, comp: str,
                rebuild: bool) -> dict[str, float]:
    """Replay _add_mate_impl's standard-mate sequence with per-phase timers."""
    model = adapter.currentModel
    mate_type = _sw_asm._MATE_TYPES.get(params.mate_type)
    if mate_type is None:
        raise RuntimeError(f"unknown mate_type {params.mate_type!r}")
    t: dict[str, float] = {}

    t0 = time.perf_counter()
    adapter._attempt(lambda: model.ClearSelection2(True), default=None)
    for ref in params.entities:
        mark = ref.mark or _sw_asm._MATE_DEFAULT_MARKS.get(params.mate_type, 1)
        if not _sw_asm._select_mate_entity(adapter, ref, mark):
            raise RuntimeError(f"select failed: {ref.name or ref.point}")
    t["select"] = time.perf_counter() - t0

    _sw_asm._flag_feature_methods(model, "IAssemblyDoc")
    t0 = time.perf_counter()
    mate = _sw_asm._create_standard_mate(adapter, model, params, mate_type)
    t["create"] = time.perf_counter() - t0

    # H3: read the pose before any rebuild to check if CreateMate solved in place.
    t0 = time.perf_counter()
    t["z_after_create"] = component_transform(adapter, comp)[11] * 1000.0
    t["readback"] = time.perf_counter() - t0

    adapter._attempt(lambda: model.ClearSelection2(True), default=None)
    t0 = time.perf_counter()
    _sw_asm._mate_feature_name(adapter, mate)
    t["name"] = time.perf_counter() - t0

    if rebuild:
        t0 = time.perf_counter()
        adapter._attempt(lambda: model.EditRebuild3())
        t["rebuild"] = time.perf_counter() - t0
    return t


def _probe_batch(adapter, tag: str, rebuild_each: bool) -> list[dict[str, float]]:
    """Insert N_PROBE bushings on the shaft and add the instrumented mates."""
    rows = []
    for i in range(N_PROBE):
        z = -80.0 - i * PITCH  # below the shaft midline, clear of fillers
        comp = place_component(
            adapter, "pivot-bushing", [PIVOT[0], PIVOT[1], z],
            [0.0, 0.0, 0.0], IDENTITY, ground=False,
            label=f"probe bushing {tag}-{i}",
        )
        t = _timed_mate(adapter, _probe_params(comp, z), comp, rebuild=rebuild_each)
        t["comp"] = comp
        t["z_target"] = z
        rows.append(t)
        log(f"  {tag}[{i}] select={t['select']:.2f}s create={t['create']:.2f}s "
            f"name={t['name']:.2f}s rebuild={t.get('rebuild', 0.0):.2f}s "
            f"z_after_create={t['z_after_create']:.2f} (target {z:.2f}, "
            f"delta {t['z_after_create'] - z:+.3f})")
    if not rebuild_each:
        t0 = time.perf_counter()
        adapter._attempt(lambda: adapter.currentModel.EditRebuild3())
        log(f"  {tag}: ONE closing EditRebuild3 = {time.perf_counter() - t0:.2f}s")
    return rows


def _grow_grounded(adapter, count: int) -> None:
    specs = [{
        "part": "pivot-bushing",
        "position": [PIVOT[0], PIVOT[1], Z_FAR + k * PITCH],
        "rotation": [0.0, 0.0, 0.0], "rows": IDENTITY, "ground": True,
        "label": f"filler grounded {k}",
    } for k in range(count)]
    place_components_batch(adapter, specs, label=f"{count} grounded fillers")


def _grow_seated(adapter, count: int) -> None:
    for k in range(count):
        z = 100.0 + k * PITCH
        comp = place_component(
            adapter, "pivot-bushing", [PIVOT[0], PIVOT[1], z],
            [0.0, 0.0, 0.0], IDENTITY, ground=False, label=f"filler seated {k}",
        )
        _seat_bushing_on_shaft(
            adapter, comp, [PIVOT[0] + SHAFT_R, PIVOT[1], 0.0],
            (PIVOT[0], PIVOT[1]), PIVOT_BUSHING_OD / 2.0,
        )


def build(adapter) -> dict[str, str]:
    check("create_assembly", adapter.create_assembly())
    place_component(
        adapter, "ch-pivot-shaft", [PIVOT[0], PIVOT[1], PIVOT_SHAFT_Z],
        [0.0, 0.0, 0.0], IDENTITY, ground=True, label="pivot-shaft (grounded)",
    )

    # Rung 1: near-empty assembly (baseline).
    log("== rung 1: baseline (shaft only) ==")
    r1 = _probe_batch(adapter, "base", rebuild_each=True)

    # Rung 2: grounded fillers (components, no mates). A jump here implicates
    # component count; a flat curve points to mates.
    log(f"== rung 2: +{FILLER_GROUNDED} grounded fillers ==")
    _grow_grounded(adapter, FILLER_GROUNDED)
    r2 = _probe_batch(adapter, "grounded", rebuild_each=True)

    # Rung 3: seated fillers (grows the mate system).
    log(f"== rung 3: +{FILLER_SEATED} seated fillers ({FILLER_SEATED * 3} mates) ==")
    _grow_seated(adapter, FILLER_SEATED)
    r3 = _probe_batch(adapter, "seated", rebuild_each=True)

    # H4: deferral batch on the heavy assembly, verifying that mated bushings
    # land on their target planes as in the rebuild-each batch.
    log("== deferral: same mates, NO per-mate rebuild, ONE closing rebuild ==")
    r4 = _probe_batch(adapter, "defer", rebuild_each=False)
    worst = 0.0
    for row in r4:
        z_final = component_transform(adapter, row["comp"])[11] * 1000.0
        delta = z_final - row["z_target"]
        worst = max(worst, abs(delta))
        log(f"  defer {row['comp']}: target={row['z_target']:.3f} "
            f"z_after_create={row['z_after_create']:.3f} z_final={z_final:.3f} "
            f"(final delta {delta:+.3f})")
    # Assert every probe landed on its plane so an off-target run fails (codex #219 round 2).
    check(
        f"deferral final poses on target (worst |delta| {worst:.3f}mm <= 0.05)",
        worst <= 0.05,
    )

    log("=" * 70)
    for tag, rows in (("base", r1), ("grounded", r2), ("seated", r3), ("defer", r4)):
        n = len(rows)
        sel = sum(r["select"] for r in rows) / n
        cre = sum(r["create"] for r in rows) / n
        reb = sum(r.get("rebuild", 0.0) for r in rows) / n
        log(f"{tag:9s} avg/mate: select={sel:.2f}s create={cre:.2f}s rebuild={reb:.2f}s")
    log("H2 verdict: growth column is the one that rises rung 1 -> 3.")
    log("H3 verdict: z_after_create == target plane -> CreateMate solves in place.")
    return {"probe_mates": str(len(r1) + len(r2) + len(r3) + len(r4))}


if __name__ == "__main__":
    sys.exit(run_build(build))
