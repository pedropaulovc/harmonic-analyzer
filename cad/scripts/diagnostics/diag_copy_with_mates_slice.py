r"""Probe: replicate a channel's 4-part moving chain in one ``CopyWithMates2`` call.

Follow-up to ``diag_copy_with_mates.py`` (single-part ladder, passed
2026-07-09: native-typed arrays, positional per-mate ``Values``, ~0.65s/copy
vs ~4.4s production seat) and the toy F2 slice probe (2 parts / 4 mates:
internal mates re-bound between copies, external mates repeated). Tests
whether channels 2..19 can each be copied in one call instead of authoring
~12 mates per channel one ``CreateMate`` + ``EditRebuild3`` at a time.

Contracts under test (see memory/v018-perf-review.md):
  C1  Arrays are sized to the distinct mates of the slice (4 comps / 12 mates).
      Slot order for a multi-component slice does not follow plain tree order
      (measured 2026-07-09: 5 of 6 dims followed tree order, while foot-X used
      the J2-spin slot), so ``--calibrate`` can verify the rule-based mapping
      with a sentinel copy.
  C2  ``Values`` entries map positionally per slot; entries for dimension-less
      mates are ignored, and every dimension mate must carry its real value
      (passing 0.0 zeroes the dimension, which landed parts at Z=0 on the first
      ladder run and the rod ring on Right Plane on the first slice run).
  C3  Only the rocker's axial distance to the anchor bushing's Front plane
      changes per station: ``PITCH/2 + k*PITCH`` (always positive, keeping
      every station on the seed's side because ``FlipDimension`` is ignored
      under ``Repeat=True``; anchoring on Front datum would cross zero).

Evaluated from model transforms and mate count rather than the bool return
value. Runs in a fresh throwaway assembly and never saves.

Run (SolidWorks open, seat free; ~2-4 min)::

    uv run python cad\scripts\diagnostics\diag_copy_with_mates_slice.py
"""

from __future__ import annotations

import math
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # cad/scripts

import pythoncom  # noqa: E402
from win32com.client import VARIANT  # noqa: E402

if __package__:
    from . import _script_paths  # noqa: F401
else:
    import _script_paths  # noqa: F401
from _check import check, log  # noqa: E402
from _session import run_build  # noqa: E402
from _assembly import (  # noqa: E402
    activate_assembly_contract,
    _mate_hard_error,
    coincident_mate,
    component_names,
    component_transform,
    distance_driver,
    named_ref,
    place_component,
    spin_driver,
    world_point,
)

# Distance drivers seed their side from ch-channel's flip seeds
# (cad/config/assemblies/ch-channel.yaml), the assembly this probe mirrors.
activate_assembly_contract("ch-channel")
from _transforms import ROT_Y_180, compose_rows, euler_from_rows, rows_from_euler  # noqa: E402
import _telemetry  # noqa: E402
import channel_kinematics  # noqa: E402
from solidworks_mcp.adapters.base import (  # noqa: E402
    ComponentRefParameters,
    MateRefParameters,
)
from solidworks_mcp.adapters.solidworks.assembly import (  # noqa: E402
    _mate_group_subfeatures,
    _read_member,
)
from build_ch_channel_assembly import (  # noqa: E402
    ARM_ARC_CENTER_LOCAL_Y,
    ARM_MID_DZ,
    ARM_PIVOT_LOCAL_Y,
    BAR_FOOT_LOCAL,
    BAR_WIDTH,
    CAM_DZ,
    FULCRUM,
    IDENTITY,
    LEVER_BAR_PIN_BORE_LOCAL,
    PITCH,
    PIVOT,
    PIVOT_BUSHING_OD,
    PIVOT_SHAFT_Z,
    RING_CENTER,
    ROCKER_ROD_BORE_LOCAL,
    ROD_PIN_BORE_LOCAL,
    ROD_STRAP_BORE_LOCAL,
    SHAFT_R,
    _org,
    _revolute,
    _seat_bushing_on_shaft,
    bore_axis_ref,
    rot_z_rows,
    z_station,
)

SEED_J = 1  # seed channel: its rocker anchors to the gap-1 bushing at PITCH/2
N_COPY_STATIONS = 4  # copies land at channels SEED_J+1 .. SEED_J+N
SLICE_MATES = 12  # J1(3) + J2(3) + J4(2) + J3(3) + J5(1), creation order
PIVOT_OD_PT = [PIVOT[0] + SHAFT_R, PIVOT[1], 0.0]
FULC_OD_PT = [FULCRUM[0] + SHAFT_R, FULCRUM[1], 0.0]
CHAIN_PARTS = ("ch-rocker-arm", "ch-connecting-rod", "ch-amplitude-bar", "ch-channel-lever")


# Semantic identity of each dimension mate in the slice, classified by the
# part prefixes of its two mated components ("ROOT" = an assembly plane;
# measured: the ReferenceComponent of a root plane is the assembly document
# itself, e.g. "Assem50", so any prefix that is not a known part maps to
# ROOT). Unique for this chain, so a copied dim is identifiable no matter
# what order the copy created it in.
_SEM_BY_OWNERS = {
    frozenset({"ch-rocker-arm", "pivot-bushing"}): "J1a",
    frozenset({"ch-rocker-arm", "ROOT"}): "J1s",
    frozenset({"ch-connecting-rod", "ch-rocker-arm"}): "J2a",
    frozenset({"ch-connecting-rod", "ROOT"}): "J2s",
    frozenset({"ch-amplitude-bar", "ROOT"}): "footX",
    frozenset({"ch-amplitude-bar", "ch-rocker-arm"}): "J5",
}
_KNOWN_PART_PREFIXES = set(CHAIN_PARTS) | {
    "pivot-bushing",
    "ch-pivot-shaft",
    "ch-fulcrum-shaft",
}
# Position of each semantic dim in _seed_chain's creation-order dims list.
_DIMS_IDX_BY_SEM = {"J1a": 1, "J1s": 2, "J2a": 4, "J2s": 5, "footX": 10, "J5": 11}
# External dims (referencing an entity outside the copied slice) are the only
# mates that receive Values slots, in tree order among themselves (measured
# 2026-07-09: J1c=0, J1a=1, J1s=2, J2s=3, J4c=4, footX=5). Internal mates
# (J2a, J5) re-bind between copies and inherit their seed dimensions.
_EXTERNAL_SEMS = {"J1a", "J1s", "J2s", "footX"}


def _mates_with_owners(adapter) -> list[dict]:
    """Return every mate in tree order with owners, instances, D1 (mm), and FlipDimension."""
    model = adapter.currentModel
    out: list[dict] = []
    for feat in _mate_group_subfeatures(adapter):
        tname = str(_read_member(feat, "GetTypeName2"))
        name = str(_read_member(feat, "Name"))
        mm = flip = None
        if tname == "MateDistanceDim":
            param = adapter._attempt(
                lambda n=name: model.Parameter(f"D1@{n}"), default=None
            )
            val = _read_member(param, "SystemValue") if param is not None else None
            mm = (val or 0.0) * 1000.0
            data = _read_member(feat, "GetDefinition")
            flip = bool(_read_member(data, "FlipDimension")) if data else None
        mate = _read_member(feat, "GetSpecificFeature2")
        owners = set()
        instances = set()
        for i in range(2):
            ent = adapter._attempt(lambda m=mate, k=i: m.MateEntity(k), default=None)
            owner = _read_member(ent, "ReferenceComponent") if ent else None
            nm = str(_read_member(owner, "Name2") or "") if owner else ""
            part = nm.rsplit("-", 1)[0] if nm else ""
            if part in _KNOWN_PART_PREFIXES:
                owners.add(part)
                instances.add(nm)
            else:
                owners.add("ROOT")
        out.append(
            {
                "name": name,
                "type": tname,
                "mm": mm,
                "owners": frozenset(owners),
                "instances": instances,
                "flip": flip,
            }
        )
    return out


def _dim_mates_with_owners(adapter) -> list[dict]:
    """Every MateDistanceDim in tree order (see :func:`_mates_with_owners`)."""
    return [r for r in _mates_with_owners(adapter) if r["type"] == "MateDistanceDim"]


def _spin_dim_value(
    pivot_xy: tuple[float, float], target_xy: tuple[float, float]
) -> float:
    """The dimension value spin_driver authors: the better-conditioned
    in-plane coordinate of the off-pivot bore (see _assembly.spin_driver)."""
    dx = target_xy[0] - pivot_xy[0]
    dy = target_xy[1] - pivot_xy[1]
    return abs(target_xy[1]) if abs(dx) >= abs(dy) else abs(target_xy[0])


def _seed_chain(
    adapter, j: int, bushing: str
) -> tuple[dict[str, str], list[float], float]:
    """Author channel ``j``'s 4-part chain fully constrained (all 12 mates).

    Returns ``(component names by part, per-mate dimension values in creation
    order, wall seconds)``. Dimension-less mates carry 0.0 in the values list.
    """
    t0 = time.perf_counter()
    st = channel_kinematics.solve_state(0.0)  # neutral amplitude for every station
    zj = z_station(j)
    z_mid = zj + ARM_MID_DZ
    arm_rows = compose_rows(rot_z_rows(st["arm_tilt"]), ROT_Y_180)
    rod_rows = compose_rows(rot_z_rows(st["rod_tilt"]), ROT_Y_180)
    t = math.radians(st["arm_tilt"])
    arm_origin_dx = ARM_PIVOT_LOCAL_Y * math.sin(t)
    arm_origin_dy = ARM_PIVOT_LOCAL_Y * math.cos(t)
    bar_rows = rows_from_euler([st["bar_tilt"], -90.0, 0.0])
    lever_rows = compose_rows(rot_z_rows(st["lever_tilt"]), ROT_Y_180)

    rocker = place_component(
        adapter,
        "ch-rocker-arm",
        [PIVOT[0] - arm_origin_dx, PIVOT[1] - arm_origin_dy, z_mid],
        euler_from_rows(arm_rows),
        arm_rows,
        ground=False,
        label=f"rocker-arm ch{j:02d} (slice seed)",
    )
    rod = place_component(
        adapter,
        "ch-connecting-rod",
        [RING_CENTER[0], RING_CENTER[1], zj + CAM_DZ],
        euler_from_rows(rod_rows),
        rod_rows,
        ground=False,
        label=f"connecting-rod ch{j:02d} (slice seed)",
    )
    bar = place_component(
        adapter,
        "ch-amplitude-bar",
        [st["bar_origin_x"], st["bar_origin_y"], z_mid - BAR_WIDTH / 2.0],
        [st["bar_tilt"], -90.0, 0.0],
        bar_rows,
        ground=False,
        label=f"amplitude-bar ch{j:02d} (slice seed)",
    )
    lever = place_component(
        adapter,
        "ch-channel-lever",
        [FULCRUM[0], FULCRUM[1], z_mid],
        euler_from_rows(lever_rows),
        lever_rows,
        ground=False,
        label=f"channel-lever ch{j:02d} (slice seed)",
    )

    pivot_w = (PIVOT[0], PIVOT[1])
    fulc_w = (FULCRUM[0], FULCRUM[1])
    dims: list[float] = []

    # J1 rocker revolute: concentric + axial distance (substituted per copy) +
    # spin pin (free_spin=None hard-pins the spin).
    rocker_rod_pin = world_point(adapter, rocker, ROCKER_ROD_BORE_LOCAL)
    _revolute(
        adapter,
        rocker,
        bore_axis_ref(PIVOT_OD_PT),
        named_ref(f"Axis1@{rocker}", "AXIS"),
        concentric=True,
        off_axis_name="Axis2",
        off_axis_local=ROCKER_ROD_BORE_LOCAL,
        pivot_xy=pivot_w,
        label=f"J1 rocker ch{j:02d}",
        axial=("distance", bushing, PITCH / 2.0),
        free_spin=None,
    )
    dims += [
        0.0,
        PITCH / 2.0,
        _spin_dim_value(pivot_w, (rocker_rod_pin[0], rocker_rod_pin[1])),
    ]

    # J2 rod: coaxial(dead) + axial distance + spin pin (production body,
    # free_dof_key omitted -> hard).
    rod_tgt = _org(adapter, rod)
    rod_ring = world_point(adapter, rod, ROD_STRAP_BORE_LOCAL)
    rod_pin = world_point(adapter, rod, ROD_PIN_BORE_LOCAL)
    coincident_mate(
        adapter,
        named_ref(f"Axis2@{rocker}", "AXIS"),
        named_ref(f"Axis2@{rod}", "AXIS"),
        label=f"J2 rod ch{j:02d} coaxial pin <- {rocker}",
        verify=(rod, rod_tgt),
    )
    distance_driver(
        adapter,
        named_ref(f"Front Plane@{rod}", "PLANE"),
        named_ref(f"Front Plane@{rocker}", "PLANE"),
        rod_tgt[2] - z_mid,
        label=f"J2 rod ch{j:02d} axial d={abs(rod_tgt[2] - z_mid):.2f} <- {rocker}",
        verify=(rod, rod_tgt),
    )
    # Author the rod-swing pin so the upright branch uses FlipDimension=False:
    # CopyWithMates2 resets re-valued dims to False under Repeat=True, and the
    # mirrored branch must never appear even transiently (Pedro 2026-07-09).
    # Try candidate (entity order x reference plane) formulations and keep the
    # first whose upright solve stores FlipDimension=False.
    axis_ref = named_ref(f"Axis1@{rod}", "AXIS")
    spin_val = None
    for tag, ra, rb, target in (
        ("axis~Right", axis_ref, named_ref("Right Plane", "PLANE"), rod_ring[0]),
        ("Right~axis", named_ref("Right Plane", "PLANE"), axis_ref, rod_ring[0]),
        ("axis~Top", axis_ref, named_ref("Top Plane", "PLANE"), rod_ring[1]),
        ("Top~axis", named_ref("Top Plane", "PLANE"), axis_ref, rod_ring[1]),
    ):
        distance_driver(
            adapter,
            ra,
            rb,
            target,
            label=f"J2 rod ch{j:02d} swing [{tag}] -> "
            f"ring {rod_ring[0]:.1f},{rod_ring[1]:.1f}",
            verify=(rod, rod_tgt),
        )
        row = [
            d
            for d in _dim_mates_with_owners(adapter)
            if d["owners"] == frozenset({"ch-connecting-rod", "ROOT"})
        ][-1]
        log(f"rod spin [{tag}]: authored FlipDimension={row['flip']}")
        if row["flip"] is False:
            spin_val = abs(target)
            break
        check(
            f"delete rod spin [{tag}] (flip=True, try next formulation)",
            adapter.delete_mate(MateRefParameters(name=row["name"])),
        )
    if spin_val is None:
        # No False-side formulation found; fall back to spin_driver and let
        # copies use the FlipDimension repair pass below.
        spin_driver(
            adapter,
            axis_ref,
            (rod_pin[0], rod_pin[1]),
            (rod_ring[0], rod_ring[1]),
            label=f"J2 rod ch{j:02d} swing -> ring {rod_ring[0]:.1f},{rod_ring[1]:.1f}",
            verify=(rod, rod_tgt),
        )
        spin_val = _spin_dim_value((rod_pin[0], rod_pin[1]), (rod_ring[0], rod_ring[1]))
        log(
            "rod spin: NO False-side formulation found -- copies will lean "
            "on the FlipDimension repair"
        )
    dims += [0.0, abs(rod_tgt[2] - z_mid), spin_val]

    # J4 lever revolute: concentric(dead) + coincident mid-plane(dead), no
    # spin (closed by J5).
    _revolute(
        adapter,
        lever,
        bore_axis_ref(FULC_OD_PT),
        named_ref(f"Axis1@{lever}", "AXIS"),
        concentric=True,
        off_axis_name="Axis2",
        off_axis_local=LEVER_BAR_PIN_BORE_LOCAL,
        pivot_xy=fulc_w,
        label=f"J4 lever ch{j:02d}",
        axial=("coincident", rocker),
        pin_spin=False,
    )
    dims += [0.0, 0.0]

    # J3 bar: top-pin hinge(dead) + mid-plane(dead) + foot-X distance (the
    # amplitude driver, hard-pinned here).
    bar_tgt = _org(adapter, bar)
    foot = world_point(adapter, bar, BAR_FOOT_LOCAL)
    coincident_mate(
        adapter,
        named_ref(f"Axis2@{lever}", "AXIS"),
        named_ref(f"Axis1@{bar}", "AXIS"),
        label=f"J3 bar ch{j:02d} radial (top-pin hinge)",
        verify=(bar, bar_tgt),
    )
    coincident_mate(
        adapter,
        named_ref(f"MidWidth@{bar}", "PLANE"),
        named_ref(f"Front Plane@{rocker}", "PLANE"),
        label=f"J3 bar ch{j:02d} axial coincident mid-plane <- {rocker}",
        verify=(bar, bar_tgt),
    )
    distance_driver(
        adapter,
        named_ref(f"Axis2@{bar}", "AXIS"),
        named_ref("Right Plane", "PLANE"),
        foot[0],
        label=f"J3 bar ch{j:02d} foot-X={foot[0]:.2f} (hard pin)",
        verify=(bar, bar_tgt),
    )
    dims += [0.0, 0.0, abs(foot[0])]

    # J5 foot-on-arc coupling: axis-axis distance at the as-solved radius.
    arc_c = world_point(adapter, rocker, [0.0, ARM_ARC_CENTER_LOCAL_Y, 0.0])
    foot_r = math.hypot(foot[0] - arc_c[0], foot[1] - arc_c[1])
    distance_driver(
        adapter,
        named_ref(f"Axis2@{bar}", "AXIS"),
        named_ref(f"Axis3@{rocker}", "AXIS"),
        foot_r,
        label=f"J5 bar-foot on rocker arc ch{j:02d} r={foot_r:.2f}",
        verify=(bar, bar_tgt),
    )
    dims += [foot_r]

    comps = {
        "ch-rocker-arm": rocker,
        "ch-connecting-rod": rod,
        "ch-amplitude-bar": bar,
        "ch-channel-lever": lever,
    }
    return comps, dims, time.perf_counter() - t0


def _mate_count(adapter) -> int:
    res = adapter.list_mates()
    return len(res.data or []) if res.is_success else -1


def _copy_slice(
    adapter,
    comps: dict[str, str],
    values_m: list[float],
    flip_dim: list[bool] | None = None,
) -> None:
    """Run one native-typed ``CopyWithMates2`` call for the 4-part slice.

    ``flip_dim`` passes each slot's ``FlipDimension`` alongside ``values_m``
    (passing all-False mirrored the rod spin when the seed authored
    ``FlipDimension=True``).
    """
    model = adapter.currentModel
    raw = []
    for part in CHAIN_PARTS:
        c = model.GetComponentByName(comps[part])
        if c is None:
            raise RuntimeError(f"slice component not found: {comps[part]!r}")
        raw.append(c._oleobj_)
    n = SLICE_MATES
    args = (
        VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, raw),
        VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BOOL, [True] * n),
        VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, [None] * n),
        VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, values_m),
        VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BOOL, [False] * n),
        VARIANT(
            pythoncom.VT_ARRAY | pythoncom.VT_BOOL,
            list(flip_dim) if flip_dim is not None else [False] * n,
        ),
        VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BOOL, [False] * n),
        VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_I4, [0] * n),
    )
    # CopyWithMates2 returns False even on success; caller checks the model.
    # Wrap in a span so the multi-second copy+solve shows up in traces (codex #220).
    with _telemetry.span("assembly.copy_with_mates", components=len(raw), mates=n):
        adapter._attempt(lambda: model.CopyWithMates2(*args), default=None)


def _slice_transforms(
    adapter,
    exclude: set[str],
) -> dict[str, list[tuple[str, list[float]]]]:
    """Return ``(name, transform)`` for every chain-part instance outside ``exclude``."""
    out: dict[str, list[tuple[str, list[float]]]] = {p: [] for p in CHAIN_PARTS}
    for name in component_names(adapter):
        part = name.rsplit("-", 1)[0]
        if part in out and name not in exclude:
            out[part].append((name, component_transform(adapter, name)))
    return out


def build(adapter) -> dict[str, str]:
    check("create_assembly", adapter.create_assembly())
    place_component(
        adapter,
        "ch-pivot-shaft",
        [PIVOT[0], PIVOT[1], PIVOT_SHAFT_Z],
        [0.0, 0.0, 0.0],
        IDENTITY,
        ground=True,
        label="pivot-shaft (grounded)",
    )
    place_component(
        adapter,
        "ch-fulcrum-shaft",
        [FULCRUM[0], FULCRUM[1], 0.0],
        [0.0, 0.0, 0.0],
        IDENTITY,
        ground=True,
        label="fulcrum-shaft (grounded)",
    )
    # The anchor bushing in the gap below the seed channel, seated the
    # production way (concentric + Front-datum distance + anti-spin).
    z_gap = z_station(SEED_J) + ARM_MID_DZ - PITCH / 2.0
    bushing = place_component(
        adapter,
        "pivot-bushing",
        [PIVOT[0], PIVOT[1], z_gap],
        [0.0, 0.0, 0.0],
        IDENTITY,
        ground=False,
        label=f"pivot-bushing gap {SEED_J - 1:02d}/{SEED_J:02d} (anchor)",
    )
    _seat_bushing_on_shaft(
        adapter,
        bushing,
        PIVOT_OD_PT,
        (PIVOT[0], PIVOT[1]),
        PIVOT_BUSHING_OD / 2.0,
    )

    comps, dims, t_seed = _seed_chain(adapter, SEED_J, bushing)
    log(
        f"seed chain ch{SEED_J:02d}: {SLICE_MATES} mates in {t_seed:.1f}s; "
        f"dims (mm) = {[round(d, 3) for d in dims]}"
    )
    mates_before = _mate_count(adapter)
    res = adapter.list_mates()
    order = [(m["name"], m["type"]) for m in (res.data or [])]
    log(f"mate tree order ({len(order)}): {order}")

    seed_tf = {p: component_transform(adapter, comps[p]) for p in CHAIN_PARTS}
    seed_names = set(comps.values())

    seed_dim_rows = _dim_mates_with_owners(adapter)
    # Record each seed dim's FlipDimension (logged and passed even though
    # Repeat=True resets copies to False).
    seed_flip_by_sem = {
        _SEM_BY_OWNERS[d["owners"]]: bool(d["flip"])
        for d in seed_dim_rows
        if d["owners"] in _SEM_BY_OWNERS
    }
    log(f"seed FlipDimension by dim: {seed_flip_by_sem}")

    # Rule-based Values-slot mapping (found by 2026-07-09 calibration): slots
    # follow the slice's external mates in tree order; internal mates re-bind
    # between copies and inherit their dims. Pass --calibrate to run an
    # opt-in sentinel copy (1000+ mm dims, which briefly flashes No-Solution
    # in the UI) and assert it matches.
    slice_instances = set(comps.values())
    external_rows = [
        r
        for r in _mates_with_owners(adapter)
        if (r["instances"] & slice_instances)
        and ("ROOT" in r["owners"] or (r["instances"] - slice_instances))
    ]
    slot_by_sem: dict[str, int] = {}
    for k, r in enumerate(external_rows):
        sem = _SEM_BY_OWNERS.get(r["owners"])
        if sem is not None:
            slot_by_sem[sem] = k
    log(
        f"rule-based slots: externals in tree order = "
        f"{[(r['name'], r['type']) for r in external_rows]} -> {slot_by_sem}"
    )
    missing = _EXTERNAL_SEMS - set(slot_by_sem)
    if missing:
        # Raise (not return): run_build only maps exceptions to a non-zero
        # exit, and automation must not read a failed mapping as a passing
        # run (codex #220).
        raise RuntimeError(
            f"rule-based mapping missing external dims {sorted(missing)} -- "
            f"got {slot_by_sem}; cannot value the real copies"
        )

    if "--calibrate" in sys.argv:
        # Cross-check the rule with a temporary copy using distinct sentinel
        # values per slot, then delete the copy and verify the mapping matches.
        sentinels = [1000.0 + 10.0 * k for k in range(SLICE_MATES)]
        dims_before = {d["name"] for d in seed_dim_rows}
        comps_before = set(component_names(adapter))
        _copy_slice(adapter, comps, [s / 1000.0 for s in sentinels])
        cal: dict[str, int] = {}
        for dm in _dim_mates_with_owners(adapter):
            if dm["name"] in dims_before:
                continue
            sem = _SEM_BY_OWNERS.get(dm["owners"])
            k = round((dm["mm"] - 1000.0) / 10.0)
            ok = 0 <= k < SLICE_MATES and abs(dm["mm"] - sentinels[k]) < 0.01
            log(
                f"calibration: {dm['name']} owners={sorted(dm['owners'])} "
                f"={dm['mm']:.2f}mm -> sem={sem} slot={k if ok else '??'}"
            )
            if sem is not None and ok:
                cal[sem] = k
        for name in sorted(set(component_names(adapter)) - comps_before):
            check(
                f"remove calibration copy {name}",
                adapter.remove_component(ComponentRefParameters(name=name)),
            )
        if cal != slot_by_sem:
            raise RuntimeError(
                f"sentinel calibration disagrees with the rule-based "
                f"mapping: {cal} != {slot_by_sem}"
            )
        log("sentinel calibration agrees with the rule-based mapping")

    pre_copy_mates = {r["name"] for r in _mates_with_owners(adapter)}

    # Copy stations k = SEED_J + i: keep seed dims at their mapped slots,
    # stepping only the rocker axial dim to PITCH/2 + i*PITCH (C3), and pass
    # each slot's seed FlipDimension.
    flips = [False] * SLICE_MATES
    for sem, k in slot_by_sem.items():
        flips[k] = seed_flip_by_sem.get(sem, False)
    log(
        f"per-slot FlipDimension for copies: "
        f"{ {k: flips[k] for _, k in slot_by_sem.items()} }"
    )
    times = []
    for i in range(1, N_COPY_STATIONS + 1):
        values = [0.0] * SLICE_MATES
        for sem, k in slot_by_sem.items():
            values[k] = (
                PITCH / 2.0 + i * PITCH if sem == "J1a" else dims[_DIMS_IDX_BY_SEM[sem]]
            ) / 1000.0
        t0 = time.perf_counter()
        _copy_slice(adapter, comps, values, flip_dim=flips)
        times.append(time.perf_counter() - t0)
        log(f"slice copy -> ch{SEED_J + i:02d}: {times[-1]:.2f}s")

    want_mates = mates_before + SLICE_MATES * N_COPY_STATIONS

    # Dump every distance mate's realized dimension and owners in tree order.
    dist_dump = [
        f"{d['name']}[{'+'.join(sorted(d['owners']))}]={d['mm']:.3f}mm"
        for d in _dim_mates_with_owners(adapter)
    ]
    log(f"distance dims in tree order: {'; '.join(dist_dump)}")
    log(
        f"seed dims for reference (mm): {[round(d, 3) for d in dims]} "
        f"(per-copy axial -> {[round(PITCH / 2.0 + i * PITCH, 3) for i in range(1, N_COPY_STATIONS + 1)]})"
    )

    def _measure(tag: str) -> tuple[list[str], set[str]]:
        """Check that every copy matches seed rotation/XY and sits at seed Z + i*PITCH."""
        tfs = _slice_transforms(adapter, seed_names)
        fails: list[str] = []
        bad: set[str] = set()
        for part in CHAIN_PARTS:
            got = sorted(tfs[part], key=lambda nm: nm[1][11])
            want_zs = sorted(
                seed_tf[part][11] * 1000.0 + i * PITCH
                for i in range(1, N_COPY_STATIONS + 1)
            )
            if len(got) != N_COPY_STATIONS:
                fails.append(f"{part}: {len(got)} copies != {N_COPY_STATIONS}")
                continue
            worst_rot = worst_xy = worst_z = 0.0
            for (name, m), want_z in zip(got, want_zs):
                rot_d = max(abs(m[k] - seed_tf[part][k]) for k in range(9))
                xy_d = max(
                    abs((m[9 + a] - seed_tf[part][9 + a]) * 1000.0) for a in range(2)
                )
                z_d = abs(m[11] * 1000.0 - want_z)
                worst_rot = max(worst_rot, rot_d)
                worst_xy = max(worst_xy, xy_d)
                worst_z = max(worst_z, z_d)
                # Allow minor solver residual; fail on branch flips or bad dims
                # (1e-4 direction cosine ~ 0.006 deg).
                if rot_d > 1e-4 or xy_d > 0.05 or z_d > 0.05:
                    bad.add(name)
                    fails.append(
                        f"{name}@{m[11] * 1000.0:.3f}: rot_d={rot_d:.2e} "
                        f"xy_d={xy_d:.4f}mm z_d={z_d:.4f}mm (want z {want_z:.3f})"
                    )
            log(
                f"pose deltas {tag} {part}: rot {worst_rot:.2e}, "
                f"xy {worst_xy:.5f}mm, z {worst_z:.5f}mm"
            )
        return fails, bad

    pose_fail, bad_instances = _measure("raw")

    # Flip-repair pass: a copied distance dim can solve on the mirrored side of
    # its reference (e.g. rod ring at +54.474 instead of -54.474, a 108.95 mm
    # flip). SetTransformAndSolve3 snaps back because the mate stores
    # FlipDimension itself, so toggle IDistanceMateFeatureData.FlipDimension
    # via ModifyDefinition on each drifted copy's external dims until healed.
    t_fix = 0.0
    model = adapter.currentModel
    if pose_fail:
        log(
            f"raw poses off ({len(pose_fail)} checks; instances "
            f"{sorted(bad_instances)}) -- running the FlipDimension repair"
        )
        t0 = time.perf_counter()
        for inst in sorted(bad_instances):
            cands = [
                d
                for d in _dim_mates_with_owners(adapter)
                if inst in d["instances"]
                and (
                    "ROOT" in d["owners"]
                    or d["owners"] == frozenset({"ch-rocker-arm", "pivot-bushing"})
                )
            ]
            for d in cands:
                feat = next(
                    (
                        f
                        for f in _mate_group_subfeatures(adapter)
                        if str(_read_member(f, "Name")) == d["name"]
                    ),
                    None,
                )
                if feat is None:
                    continue
                data = _read_member(feat, "GetDefinition")
                if data is None:
                    log(f"!! {d['name']}: GetDefinition returned None")
                    continue
                cur = bool(_read_member(data, "FlipDimension"))
                adapter._attempt(
                    lambda dd=data, c=cur: setattr(dd, "FlipDimension", not c)
                )
                # The Component arg must be a typed dispatch-null: a bare
                # Python None marshals as VT_NULL and the call is rejected
                # (the documented OpenDoc6/CopyWithMates2 trap; measured
                # here as ModifyDefinition=False with no effect).
                null_comp = VARIANT(pythoncom.VT_DISPATCH, None)
                ok = adapter._attempt(
                    lambda f=feat, dd=data, nc=null_comp: f.ModifyDefinition(
                        dd, model, nc
                    ),
                    default=False,
                )
                adapter._attempt(lambda: model.EditRebuild3(), default=None)
                m = component_transform(adapter, inst)
                p = inst.rsplit("-", 1)[0]
                # Require rotation/XY match and Z on a valid station so an
                # axial-only drift doesn't stop on the first candidate (codex #220 r3).
                want_zs_inst = [
                    seed_tf[p][11] * 1000.0 + i * PITCH
                    for i in range(1, N_COPY_STATIONS + 1)
                ]
                healed = (
                    all(abs(m[k] - seed_tf[p][k]) < 1e-4 for k in range(9))
                    and all(
                        abs((m[9 + a] - seed_tf[p][9 + a]) * 1000.0) < 0.05
                        for a in range(2)
                    )
                    and min(abs(m[11] * 1000.0 - w) for w in want_zs_inst) < 0.05
                )
                log(
                    f"flip-repair {inst}: {d['name']} FlipDimension "
                    f"{cur} -> {not cur} (ModifyDefinition={ok}) -> "
                    f"{'HEALED' if healed else 'no change'}"
                )
                if healed:
                    break
                # revert the unhelpful toggle
                adapter._attempt(lambda dd=data, c=cur: setattr(dd, "FlipDimension", c))
                adapter._attempt(
                    lambda f=feat, dd=data, nc=null_comp: f.ModifyDefinition(
                        dd, model, nc
                    ),
                    default=False,
                )
        t_fix = time.perf_counter() - t0
        pose_fail, bad_instances = _measure("repaired")

    # Post-rebuild end-state validation (codex #220 r2-r5): run one closing
    # rebuild after all mutations, then check mate count, poses, seed
    # immutability, and copied-mate health.
    if not bool(adapter._attempt(lambda: model.EditRebuild3(), default=False)):
        raise RuntimeError("closing EditRebuild3 failed -- end state unproven")
    # 1. Mate count post-rebuild (catches mates dropped during solve).
    mates_final = _mate_count(adapter)
    # 2. Absolute copy poses post-rebuild.
    pose_fail, _ = _measure("final")
    # 3. Seed slice immutability (other checks exclude seed_names).
    seed_drift = []
    for part, name in comps.items():
        m = component_transform(adapter, name)
        rot_d = max(abs(m[k] - seed_tf[part][k]) for k in range(9))
        xyz_d = max(abs((m[9 + a] - seed_tf[part][9 + a]) * 1000.0) for a in range(3))
        if rot_d > 1e-6 or xyz_d > 1e-3:
            seed_drift.append(f"{name}: rot_d={rot_d:.2e} xyz_d={xyz_d:.4f}mm")
    log(
        f"seed slice: {'unmoved' if not seed_drift else 'MOVED -- ' + '; '.join(seed_drift)}"
    )
    # 4. Copied-mate health (suppressed or hard-error mates can coexist with valid poses).
    res = adapter.list_mates()
    unhealthy = []
    for m in res.data or []:
        if m["name"] in pre_copy_mates:
            continue
        code = _mate_hard_error(adapter, m["name"])
        if m.get("suppressed") or code:
            unhealthy.append(
                f"{m['name']} (suppressed={m.get('suppressed')}, err={code})"
            )
    log(
        f"copied-mate health: "
        f"{'all clean' if not unhealthy else 'UNHEALTHY -- ' + '; '.join(unhealthy)}"
    )

    log("=" * 70)
    log(
        f"mates (post-rebuild): {mates_before} -> {mates_final} (want "
        f"{want_mates}: +{SLICE_MATES}/copy x {N_COPY_STATIONS})"
    )
    log(
        f"poses: {'ALL ON-STATION' if not pose_fail else 'FAIL -- ' + '; '.join(pose_fail)}"
    )
    log(
        f"timing: seed chain {t_seed:.1f}s vs slice copy avg "
        f"{sum(times) / len(times):.2f}s (first {times[0]:.2f}s, last "
        f"{times[-1]:.2f}s) + repair pass {t_fix:.1f}s total"
    )
    ok = (
        (mates_final == want_mates)
        and not pose_fail
        and not unhealthy
        and not seed_drift
    )
    if not ok:
        # Raise so the process exits non-zero (codex #220).
        raise RuntimeError(
            f"slice validation FAILED: mates {mates_final}/{want_mates}, "
            f"{len(pose_fail)} pose failures, "
            f"{len(unhealthy)} unhealthy copied mates, "
            f"{len(seed_drift)} seed drifts (see log)"
        )
    log("VERDICT: PASS -- one call + flip repair replicates the whole chain")
    return {"verdict": "pass"}


if __name__ == "__main__":
    sys.exit(run_build(build))
