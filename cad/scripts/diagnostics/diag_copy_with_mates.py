r"""Probe: replicate a mated component per channel station with ``CopyWithMates2``.

Tests whether ``IAssemblyDoc::CopyWithMates2`` can replace per-mate authoring
in the 20-channel assembly (~450 mates, ~9 per channel), where neutral-preset
channels differ only in their Front-plane Z station.

Questions tested (verified via component transforms and mate count):
  Q1  Does ``CopyWithMates2`` work under pywin32 late binding (VT_DISPATCH and
      per-mate bool/double array marshaling)?
  Q2  Do copies land at the substituted Z stations with real new mates?
  Q3  How does per-copy wall time compare with ``_seat_bushing_on_shaft``, and
      does it grow with population?
  Q4  Do copies report the same constraint status as hand-mated bushings?

Builds a throwaway assembly (never saved): grounded pivot-shaft, two baseline
bushings (gaps 0 and 1), then ``CopyWithMates2`` from bushing #0 to gaps 2..9
with ``Repeat=[True]*3`` and per-gap ``Values``. Tries native VARIANT arrays,
plain lists, and variant arrays.

Run (SolidWorks open, seat free; ~5-10 min)::

    uv run python cad\scripts\diagnostics\diag_copy_with_mates.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # cad/scripts

import pythoncom  # noqa: E402
from win32com.client import VARIANT  # noqa: E402

import _telemetry  # noqa: E402
if __package__:
    from . import _script_paths  # noqa: F401
else:
    import _script_paths  # noqa: F401
from _check import check, log  # noqa: E402
from _session import run_build  # noqa: E402
from _assembly import (  # noqa: E402
    _mate_hard_error,
    component_names,
    component_transform,
    place_component,
)
from build_ch_channel_assembly import (  # noqa: E402
    ARM_MID_DZ,
    IDENTITY,
    PITCH,
    PIVOT,
    PIVOT_BUSHING_OD,
    PIVOT_SHAFT_Z,
    SHAFT_R,
    _seat_bushing_on_shaft,
    z_station,
)

N_COPIES = 8
GAP_Z = [z_station(j) + ARM_MID_DZ - PITCH / 2.0 for j in range(1, 12)]
PIVOT_OD_PT = [PIVOT[0] + SHAFT_R, PIVOT[1], 0.0]
SEED_MATES = 3  # concentric + Front-plane distance + Top-plane parallel
DIST_IDX = 1  # the distance mate's position in the seed's mate order


def _mate_count(adapter) -> int:
    res = adapter.list_mates()
    return len(res.data or []) if res.is_success else -1


def _seat_baseline(adapter, gap: int) -> tuple[str, float]:
    """Production path: place + 3 mates. Returns (name, seconds)."""
    z = GAP_Z[gap]
    t0 = time.perf_counter()
    comp = place_component(
        adapter, "pivot-bushing", [PIVOT[0], PIVOT[1], z],
        [0.0, 0.0, 0.0], IDENTITY, ground=False, label=f"baseline bushing gap{gap}",
    )
    _seat_bushing_on_shaft(
        adapter, comp, PIVOT_OD_PT, (PIVOT[0], PIVOT[1]), PIVOT_BUSHING_OD / 2.0,
    )
    return comp, time.perf_counter() - t0


def _copy_with_mates(adapter, comp_name: str, new_z_mm: float,
                     variant: str, flip_override: bool | None = None) -> bool:
    """Call ``CopyWithMates2`` repeating all 3 mates with a new Z distance.

    Arrays map positionally to the seed's mates in tree order: concentric (0),
    Front-plane distance (1), Top-plane parallel (2). Entries under
    dimension-less mates are ignored, so Z rides at ``DIST_IDX = 1`` (measured
    2026-07-09: putting Z at index 0 left index 1 at 0.0 and landed copies at
    Z=0). ``variant`` selects marshaling: ``'native'`` (typed VARIANT arrays
    with raw ``_oleobj_`` pointers) vs ``'list'`` and ``'variant'`` (broken
    encodings kept as regression probes). Returns the resulting bushing count;
    ignore the bool return value.
    """
    model = adapter.currentModel
    comp = model.GetComponentByName(comp_name)
    if comp is None:
        raise RuntimeError(f"seed component not found: {comp_name!r}")
    repeat = [True] * SEED_MATES
    # Values take positive magnitude; copies inherit the seed's side because
    # FlipDimension is ignored under Repeat=True (Q5 exercises flip_override).
    values = [0.0] * SEED_MATES
    values[DIST_IDX] = abs(new_z_mm) / 1000.0
    flip_align = [False] * SEED_MATES
    flip_dim = [False] * SEED_MATES
    flip_dim[DIST_IDX] = (new_z_mm >= 0.0 if flip_override is None
                          else flip_override)
    lock_rot = [False] * SEED_MATES
    orient = [0] * SEED_MATES

    if variant == "native":
        # Native VT arrays with raw _oleobj_ pointers (matching VBA wire shape;
        # session 8640c77b). Plain Python lists marshal as VT_VARIANT arrays
        # and cause SolidWorks to copy the component while dropping its mates.
        args = (
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH,
                    [comp._oleobj_]),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BOOL, repeat),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH,
                    [None] * SEED_MATES),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, values),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BOOL, flip_align),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BOOL, flip_dim),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BOOL, lock_rot),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_I4, orient),
        )
    elif variant == "list":
        args = ([comp], repeat, [None] * SEED_MATES, values, flip_align,
                flip_dim, lock_rot, orient)
    else:
        args = (
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, [comp]),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BOOL, repeat),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_VARIANT,
                    [None] * SEED_MATES),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, values),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BOOL, flip_align),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BOOL, flip_dim),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BOOL, lock_rot),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_I4, orient),
        )
    # CopyWithMates2 returns False even on success; judge from bushing count
    # and transforms. Wrap in a span for telemetry (codex #220).
    with _telemetry.span("assembly.copy_with_mates", variant=variant,
                         mates=SEED_MATES):
        adapter._attempt(lambda: model.CopyWithMates2(*args), default=None)
    n_bushings = sum(
        1 for n in component_names(adapter)
        if n.rsplit("-", 1)[0] == "pivot-bushing"
    )
    return n_bushings


def _bushing_zs(adapter) -> list[float]:
    return sorted(
        component_transform(adapter, n)[11] * 1000.0
        for n in component_names(adapter)
        if n.rsplit("-", 1)[0] == "pivot-bushing"
    )


def build(adapter) -> dict[str, str]:
    check("create_assembly", adapter.create_assembly())
    place_component(
        adapter, "ch-pivot-shaft", [PIVOT[0], PIVOT[1], PIVOT_SHAFT_Z],
        [0.0, 0.0, 0.0], IDENTITY, ground=True, label="pivot-shaft (grounded)",
    )

    seed, t_seed = _seat_baseline(adapter, 0)
    _, t_base2 = _seat_baseline(adapter, 1)
    log(f"baseline production seat: {t_seed:.2f}s / {t_base2:.2f}s per bushing")
    mates_before = _mate_count(adapter)
    pre_copy_names = {m["name"]
                      for m in ((adapter.list_mates()).data or [])}

    # Q1: marshaling. Try native first, then list/variant regression shapes.
    # Success means bushing count grew; a failure here indicates a marshaling
    # bug (UI and VBA positive controls exist; see
    # memory/negative-result-positive-control.md).
    n_before = len(_bushing_zs(adapter))
    variant = None
    for shape in ("native", "list", "variant"):
        try:
            n_now = _copy_with_mates(adapter, seed, GAP_Z[2], shape)
        except Exception as exc:  # noqa: BLE001 (probe reports all errors)
            log(f"!! {shape} marshaling raised: {exc}")
            continue
        copied = n_now > n_before
        log(f"CopyWithMates2 ({shape}): bushings {n_before} -> {n_now} "
            f"({'copy created' if copied else 'no copy'})")
        if copied:
            variant = shape
            break
    if variant is None:
        # Raise so automation exits non-zero (codex #220).
        raise RuntimeError(
            "no copy under the shapes tried (native/list/variant) -- a "
            "marshaling regression; re-derive the wire shape against the "
            "VBA positive control")

    # Q3: timed copies across gaps 3..N as population grows.
    times = []
    for k in range(3, 3 + N_COPIES - 1):
        t0 = time.perf_counter()
        n_now = _copy_with_mates(adapter, seed, GAP_Z[k], variant)
        dt = time.perf_counter() - t0
        times.append(dt)
        log(f"copy -> gap {k}: bushings={n_now} {dt:.2f}s")

    # Q2 (pre-rebuild preview): copies inherit the seed's negative side of
    # Front Plane (Q5: FlipDimension is ignored under Repeat=True), so targets
    # crossing zero (+0.737) land at -abs(target). Production avoids zero
    # crossings by anchoring to a neighbor bushing (PITCH/2 + k*PITCH).
    mates_after = _mate_count(adapter)
    zs = _bushing_zs(adapter)
    expected = sorted([GAP_Z[0], GAP_Z[1]]
                      + [-abs(GAP_Z[k]) for k in range(2, 2 + N_COPIES)])
    log("=" * 70)
    log(f"mate count: {mates_before} -> {mates_after} "
        f"(expected +{SEED_MATES * N_COPIES} if copies carry REAL mates)")
    log(f"stations (pre-rebuild): {zs}")
    log(f"timing: production seat ~{(t_seed + t_base2) / 2:.2f}s vs "
        f"CopyWithMates2 avg {sum(times) / len(times):.2f}s "
        f"(first {times[0]:.2f}s, last {times[-1]:.2f}s -- growth says "
        f"whether the copy also pays the population tax)")

    # Q5: verify FlipDimension is ignored under Repeat=True (2026-07-09). Copy
    # seed (Z=-62.77) to +20 mm with both flip bits; both should land at -20.
    q5_names: list[str] = []
    for flip in (False, True):
        before = set(component_names(adapter))
        _copy_with_mates(adapter, seed, 20.0, variant, flip_override=flip)
        new = [n for n in component_names(adapter) if n not in before]
        q5_names.extend(new)
        log(f"Q5 flip={flip}: target +20.0 -> landed "
            f"{[round(component_transform(adapter, n)[11] * 1000.0, 3) for n in new]}")

    # Post-rebuild end-state validation (codex #220 r3-r5): run one closing
    # rebuild after all ladder and Q5 copies, then verify mate count, stations,
    # and copied-mate health.
    model = adapter.currentModel
    if not bool(adapter._attempt(lambda: model.EditRebuild3(), default=False)):
        raise RuntimeError(
            "closing EditRebuild3 failed -- end state unproven")
    # 1. Mate count (ladder + two Q5 copies).
    mates_final = _mate_count(adapter)
    want_final = mates_before + SEED_MATES * (N_COPIES + 2)
    if mates_final != want_final:
        raise RuntimeError(
            f"end-state mates {mates_final} != {want_final} "
            f"(baselines {mates_before} + {SEED_MATES}x{N_COPIES} ladder "
            f"+ {SEED_MATES}x2 Q5) -- a copied mate dropped or never landed")
    # 2. Stations (ladder + both Q5 copies on the seed side at -20).
    zs_final = _bushing_zs(adapter)
    expected_final = sorted(expected + [-20.0, -20.0])
    if (len(zs_final) != len(expected_final)
            or any(abs(g - w) > 0.05
                   for g, w in zip(zs_final, expected_final))):
        raise RuntimeError(
            f"end-state stations off: {zs_final} != {expected_final} "
            f"(ladder drift, Q5 contract break, or rebuild snap-back)")
    # 3. Copied-mate health (no suppressed or hard-errored mates).
    unhealthy = []
    for m in ((adapter.list_mates()).data or []):
        if m["name"] in pre_copy_names:
            continue
        code = _mate_hard_error(adapter, m["name"])
        if m.get("suppressed") or code:
            unhealthy.append(
                f"{m['name']} (suppressed={m.get('suppressed')}, err={code})")
    if unhealthy:
        raise RuntimeError(
            f"end-state copied mates unhealthy: {'; '.join(unhealthy)}")
    log(f"end-state validation: mates {mates_final} == {want_final}, "
        f"stations on-plane incl. Q5 seed-side, copied-mate health clean")
    return {"verdict": "pass"}


if __name__ == "__main__":
    sys.exit(run_build(build))
