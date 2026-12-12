r"""Standalone validation harness -- the verify pass IS the test suite.

The build scripts already gate themselves (``_assembly`` raises on free DOF and
interference, ``_rebuild`` on rebuild errors). ``verify.py`` promotes those gates into one
runnable, re-runnable acceptance check that opens an *already-built* assembly
and proves it is sound, plus the assertions a build script cannot make about
itself: that the gear ratios in the live model equal the config, and that the
component count is the expected "N instances -> 1 part" envelope.

Suites (``--suite``). The doit wrapper groups them by SolidWorks-dependence:
the SW suites are ``verify:<suite>`` tasks (on the COM spine); the no-SW ones are
``check:<suite>`` tasks (parallel). There is no aggregate "all" -- ``doit build``
is the single fully-safe entry point that runs every gate.

  soundness (default) NEEDS SOLIDWORKS. Open the Default pose on every built
                      (sub)assembly and run, collecting ALL failures: one shared
                      re-solve, then DOF fully-defined / no over-constrained
                      component / model healthy (deep) / interference-free, plus
                      the channel assembly's 20-way moving-stem instance
                      independence (folded in from the retired `subsystems` suite).
                      gear ratios == config on drive-train and paper-drive.
  kinematics          NEEDS SOLIDWORKS. Kinematic pen-driver fidelity (plan F5):
                      open pn-pen.SLDASM (first author the travel drive mate
                      transiently from the recorded DOF manifest and install
                      the F5 equation -- the shipped model has neither, its
                      travel is a live free DOF; discarded unsaved), sweep the CrankDeg
                      global, and assert the pen-marker tip traces
                      truth_model.pen_y (mapped to the physical half-stroke)
                      with NO force solver -- the computed-not-simulated
                      summation realised through the equation-driven pen-rod
                      mate (pen_driver.py / cad/docs/motion-policy.md).
  math                no-SolidWorks analytic self-check of ``truth_model``: the
                      synthesis math is symmetric / band-limited / correct.
  config              no-SolidWorks cross-checks: build config (machine/channels)
                      vs the cited DIMENSIONS rows, DIMENSIONS.md freshness, and
                      the tolerance/metadata audit (parts.yaml <-> build scripts;
                      emits cad/out/reports/tolerance_audit.csv).

Unlike the build gates (fail-fast), ``soundness`` runs every gate and reports the
full set of failures at the end, so one run tells you everything wrong.

Run through doit (``doit verify_soundness:<stem>``, ``doit verify:kinematics``),
which rebuilds or restores every stale producer first. A bare run (SolidWorks
already open for any suite touching geometry) verifies whatever is on disk::

    uv run python cad\scripts\verify.py [name ...] [--suite soundness|math|...]

``name`` defaults to every built assembly in ``cad/out/sldasm`` (drive-train,
harmonic-analyzer). ``math``/``config`` need no SolidWorks and no assembly.

NOT YET WIRED (tracked, not silently skipped):
  * Stepped-crank interference across the full gear train (turning the real
    crank through the gear train) needs the Basic Motion solver -- the lock mates
    that key the cone cluster are outside the gear-mate graph, so a kinematic
    rotate desyncs the train (see cad/docs/motion-policy.md). The pen-vs-truth_model
    output proof, by contrast, IS wired: ``--suite kinematics`` drives the pen
    kinematically off the CrankDeg global (no train rotation needed).
"""

from __future__ import annotations

import argparse
import csv
import importlib
import math
import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath
from typing import Any, Callable

import _config
import gen_dimensions
import pen_driver
import truth_model
import _seat_session
import _telemetry
from _check import check, log
from _paths import OUT_SLDASM
from _rebuild import active_configuration_name
from _session import run_build
from _assembly import (
    _export_assembly_images,
    _invalidate_massprops_proof,
    _massprops_sidecar,
    allowed_free_stems,
    angle_driver,
    assert_components_fully_defined,
    assert_free_dof_necessity,
    assert_model_healthy,
    assert_saved_rebuild_clean,
    check_no_interference,
    component_named_ref,
    component_names,
    component_origin,
    component_transform,
    distance_driver,
    lock_mate,
    named_ref,
    reconcile_saved_rebuild_state,
    repair_dangling_mates,
    save_assembly_in_place,
    whats_wrong,
    world_point,
)
from _assembly_contract import assembly_contract
from _assembly_postbuild import (
    author_dof_drives,
    load_dof_manifest,
)
from _chain_mounts import mounted_wheels
from _component_references import REFERENCE_IDENTITIES, bind_component_selectors
from _native_spring_contact import assert_assembly_spring_contacts
# component iteration helpers (read-only)
from _com import _early_bound, _read_member
from _component_order import by_name

# solidworks_mcp internals reused read-only: the live gear-mate ratios are not
# exposed by any public tool (list_mates returns name/type/suppressed only), so
# the gear-ratio gate reads them through the same helper the kinematic driver
# uses. Read-only: it walks the MateGroup and returns numerators/denominators.
from solidworks_mcp.adapters.solidworks.assembly import (
    _gear_mate_links,
    _mate_group_subfeatures,
)


def _allowed_pairs(name: str) -> Mapping[frozenset[str], float]:
    """``name``'s own allowed-interference table, never another assembly's
    (its module is a direct file_dep of verify_soundness:<stem>)."""
    from _buildgraph import interference_module  # local: keep top-level import light

    return importlib.import_module(interference_module(name)).ALLOWED_PAIRS


REST = "Default"  # the deterministic, fully-defined, render/photo-gated pose
OVER_CONSTRAINED = 4  # swConstrainedStatus_e
DANGLING_ENTITY_NOT_FOUND = 48  # What's Wrong: mate reference PID not found

# Gear-ratio owners: the crank + channel meshes live in this sub-assembly's
# MateGroup (the top references it flexibly, so its own MateGroup has none), and
# paper-drive carries the 15T:150T feed mesh. Soundness proves both.
GEAR_OWNER = "dt-drive-train"
GEAR_ASSEMBLIES = (GEAR_OWNER, "pd-paper-drive")
# Channel assembly carries CHANNELS independent moving stations (mated
# instances, not pattern slaves); isolation asserts CHANNELS of each so
# channels articulate independently (rod/bar pivot pins lock to their rod/bar).
CHANNEL_OWNER = "ch-channel"
# Physically-built channels. machine.yaml channels.active_count is a
# build-speed knob capping per-channel mechanisms to the first N during
# debugging (20 = full machine); downstream gates scale with N.
CHANNELS = _config.active_count()
# Kinematic pen driver (plan F5): pen-rod travel stays a free DOF in the
# shipped model; the motion suite transiently adds the drive mate from the DOF
# manifest and links it to CrankDeg via the Fourier equation, sweeps CrankDeg
# against truth_model.pen_y (no force solver; cad/docs/motion-policy.md), and
# discards unsaved.
MOTION_OWNER = "pn-pen"
PEN_MARKER_STEM = "pn-vn-pen-marker"  # the carriage tip whose Y traces the curve
# CrankDeg angles to sample; spans a full fundamental period (0..360) so both
# stroke extremes (the square-wave preset peaks at 0 and 180) are exercised.
_MOTION_SWEEP_DEG = [0.0, 30.0, 45.0, 90.0, 135.0, 180.0, 225.0, 270.0, 315.0, 360.0]
# Generous vs the 5.25e-05 mm the de-risk probe achieved: this is a fidelity
# gate on the equation chain + doc-unit handling, not a numeric-precision race.
_MOTION_TOL_MM = 1e-2
# Non-zero transient preset when the shipped amplitude preset is all-zero
# (neutral), plus the minimum expected travel span so the sweep can never pass
# vacuously (#890).
_MOTION_FALLBACK_PRESET = "square"
_MOTION_MIN_SPAN_MM = 1.0
# Independent instances of each moving stem per channel: the purchased pivot
# pin's RodPin and BarPin members share one stem (MHA-SH-VN-58).
_MOVING_CHANNEL_STEMS = {
    "ch-rocker-arm": 1,
    "ch-connecting-rod": 1,
    "ch-amplitude-bar": 1,
    "ch-channel-lever": 1,
    "sh-vn-pivot-pin": 2,
}
_INSTANCE_SUFFIX = re.compile(r"-\d+$")
# Crank-drive gear mate: either side carries one of these in its component name.
_CRANK_GEAR_TOKENS = ("dt-crank-pinion", "dt-crank-drive-gear")
# Paper-feed reduction gear mate (paper-drive): the 15T third gear driving the
# 150T reducer disc (the disc part is named rack-pinion for historical reasons).
_FEED_GEAR_TOKENS = ("pd-rack-pinion",)
_FEED_GEAR_RATIO = (1, 10)  # 15T third gear : 150T reducer disc

# Reference top-level component-count bands (GetComponents(TopLevelOnly)) for
# assembly structure documentation and test_verify_telemetry mocks (not a live
# gate). Channel = 8N + 14 (floating rocker arms, #3114; N=20 -> 174),
# drive-train = 62 + N (20-gear cone stack + crank/structure + ch25 pinion
# swing rig + cone-swing hardware + MHA-DT-VN-68 spring #948 ruling R + N
# cylinder gears; N=20 -> 82), top assembly = 8 child subassemblies.
_N_CH = _config.active_count()
_COMPONENT_BAND = {
    "fr-frame": (16, 21),  # 18 (9 structure + 4 lag + 4 #10-24 + 1 gooseneck set; no column nuts)
    # #948 ruling R (PR #1292): includes MHA-DT-VN-68 bank spring.
    "dt-drive-train": (62 + _N_CH - 4, 62 + _N_CH + 4),  # N=20 -> (78,86), expected 82
    "ch-channel": (
        8 * _N_CH + 14 - 6,
        8 * _N_CH + 14 + 6,
    ),  # N=20 -> (168,180), expected 174 (#1307, #1317, #3114)

    # Output subassemblies split by function (verify:subsystems).
    "sm-summing": (13, 15),  # expected 14 (#2144 11.3/11.4, #2326, #2315; 2026-11-08 Pedro)
    "mg-magnifier": (11, 13),  # expected 12
    "pn-pen": (10, 12),  # expected 11
    "pd-paper-drive": (112, 120),  # expected 116 (54 placed + 62-link chain)
    "ms-measuring-stick": (5, 7),  # expected 6 (ch16)
    "ha-harmonic-analyzer": (
        7,
        9,
    ),  # expected 8: 7 machine subassemblies + ms-measuring-stick
}

# Tolerance audit (Part D / handoff §14.2 Gate E): every built part must carry
# these custom-property-bearing fields, and the named classes must resolve.
SCRIPTS_DIR = Path(__file__).resolve().parent
REPORTS_DIR = SCRIPTS_DIR.parent / "out" / "reports"
_PART_NAME_RE = re.compile(r'^PART_NAME\s*=\s*["\']([a-z0-9-]+)["\']', re.MULTILINE)
_REQUIRED_PART_FIELDS = ("material", "tolerance_class", "process")
_AUDIT_COLUMNS = (
    "part",
    "number",
    "material",
    "tolerance_class",
    "fit_class",
    "process",
    "confidence",
    "status",
    "issues",
)


@dataclass
class Report:
    """Collects gate outcomes so one run reports every failure, not just the first."""

    passed: list[str] = field(default_factory=list)
    failed: list[tuple[str, str]] = field(default_factory=list)

    def gate(self, label: str, fn: Callable[[], None]) -> None:
        """Run ``fn`` inside its own span; record pass or the exception text.

        Never propagates: a gate failure is recorded on the span (ERROR status +
        exception event) and captured as data, so the suite keeps running while
        the trace still attributes the failure to this gate — no silent gap.
        """
        with _telemetry.span("gate", label=label) as sp:
            try:
                fn()
            except Exception as exc:  # noqa: BLE001 (a gate failure is data, not a crash)
                self.failed.append((label, str(exc)))
                sp.record_exception(exc)
                sp.set_status(_telemetry.Status(_telemetry.StatusCode.ERROR, str(exc)))
                _telemetry.error(f"GATE FAILED [{label}]: {exc}")
                return
            self.passed.append(label)
            _telemetry.success(f"GATE PASSED [{label}]")

    def merge(self, other: "Report") -> None:
        self.passed += other.passed
        self.failed += other.failed


def _canon_ratio(num: int, den: int) -> tuple[int, int]:
    """Reduce to lowest terms AND sort the pair.

    A gear mesh ``a:b`` is the same physical coupling as ``b:a`` -- SolidWorks
    records the numerator/denominator in whichever entity order the mate was
    built with (here it stores cylinder:cone, the reciprocal of the config's
    cone:cylinder). Canonicalising to ``(min, max)`` makes the comparison about
    the tooth-count magnitudes, not the storage orientation.
    """
    g = math.gcd(num, den) or 1
    a, b = num // g, den // g
    return (a, b) if a <= b else (b, a)


def _expected_channel_ratios() -> list[tuple[int, int]]:
    """Cone:cylinder canonical ratios for the BUILT channels, sorted (a multiset).

    Only the first ``active_count`` channels get a cylinder gear (hence a
    cone↔cylinder gear mate), so the live model carries that many channel meshes —
    use the active rows, not the full 20-row table (active_count is the
    build-speed knob; 20 = the full machine). Cone gears active_count..19 stay
    keyed to the shaft and mesh nothing, so they contribute no gear mate to
    compare against.
    """
    cyl = int(_config.machine("gear_train", "fundamental_cone_teeth"))
    return sorted(
        _canon_ratio(ch["cone_teeth"], cyl) for ch in _config.active_channels()
    )


def assert_no_over_constrained(adapter: Any, *, resolve: bool = True) -> None:
    """Raise if any top-level component is over-constrained (redundant mates).

    ``assert_components_fully_defined`` already rejects status != 3, but lumps
    over-constrained (4) in with under-defined. This names the redundant-mate
    case explicitly -- the "zero over-defining mates" gate the plan calls for,
    at the assembly level (``get_over_defining_relations`` is sketch-scoped and
    does not apply to mates).
    """
    asm = adapter.currentModel
    # Span the gate as a tree of named sub-steps instead of one opaque ~90 s span
    # (this gate was a single unspanned 88 s gap for `channel`). The deep rebuild
    # and the per-component status scan are the two costs; give each its own
    # child span so the wall-clock is attributable, mirroring gate.dof/gate.health.
    with _telemetry.span("gate.over_constrained") as gsp:
        # ``resolve=False`` means soundness already performed its one shared
        # ``verify.rebuild``. Only emit this child when ForceRebuild3 really runs;
        # a zero-length ``over.rebuild`` otherwise implies work that did not occur.
        if resolve:
            with _telemetry.span("over.rebuild"):
                adapter._attempt(lambda: asm.ForceRebuild3(False), default=None)
        with _telemetry.span("over.scan") as ssp:
            asm_h = _early_bound(
                asm, "IAssemblyDoc"
            )  # IAssemblyDoc for GetComponents; keep `asm` for ForceRebuild3
            components = by_name(
                adapter._attempt(lambda: asm_h.GetComponents(True), default=None)
            )
            over = []
            # Bound as IComponent2 by by_name so GetConstrainedStatus invokes
            # its known DISPID.
            for comp_name, comp in components:
                status = int(
                    adapter._attempt(
                        lambda c=comp: c.GetConstrainedStatus(), default=-1
                    )
                )
                if status == OVER_CONSTRAINED:
                    over.append(comp_name)
            ssp.set_attribute("components", len(components))
            ssp.set_attribute("over_constrained", len(over))
        gsp.set_attribute("components", len(components))
        gsp.set_attribute("over_constrained", len(over))
        if over:
            raise RuntimeError("over-constrained (redundant mates): " + ", ".join(over))
    _telemetry.success("no over-constrained components (no redundant mates)")


def assert_gear_ratios(adapter: Any, name: str) -> None:
    """Assert the live gear-mate ratios equal the config.

    Partitions the unsuppressed gear mates into the single crank drive (a side
    named ``crank-pinion``/``crank-drive-gear``) and the channel cone<->cylinder
    meshes. The crank ratio must reduce to the configured ``crank_drive_ratio``;
    the 20 channel ratios must equal, as a multiset, the configured
    ``[cone_teeth : fundamental]`` reductions. Multiset (not name) matching is
    used for the channels because two channels can share a reduced ratio with
    each other AND with the crank (e.g. 30:120 and 16:64 both reduce to 1:4) --
    the count and the value set are what must hold.
    """
    # Reading the live gear mates walks the MateGroup over the COM bridge and is
    # the whole cost (6.5 s on drive-train, 2026-11); its own child span keeps it
    # attributable.
    with _telemetry.span("gate.gear_ratios") as gsp:
        with _telemetry.span("gear.read_links"):
            links = _gear_mate_links(adapter)
        # SolidWorks returns rack-pinion mates as gear-type mates with a pitch
        # fraction that rounds to 0/0 (paper-drive platen rack-pinion, #189).
        # Filter to rotational gear meshes (both rounded tooth counts > 0) so
        # only crank and channel meshes enter the ratio check.
        rotational = [
            link
            for link in links
            if round(link["numerator"]) > 0 and round(link["denominator"]) > 0
        ]
        gsp.set_attribute("gear_mates", len(rotational))
        if not rotational:
            # A missing/suppressed mesh must fail loud (codex #196).
            raise RuntimeError(f"{name} has no rotational gear mates -- its train is broken")

        crank_links: list[tuple[int, int]] = []
        feed_links: list[tuple[int, int]] = []
        channel_links: list[tuple[int, int]] = []
        for link in rotational:
            ratio = _canon_ratio(round(link["numerator"]), round(link["denominator"]))
            names = " ".join(side["component"] for side in link["sides"])
            if any(t in names for t in _CRANK_GEAR_TOKENS):
                crank_links.append(ratio)
            elif any(t in names for t in _FEED_GEAR_TOKENS):
                feed_links.append(ratio)
            else:
                channel_links.append(ratio)

        problems = []
        crank_num, crank_den = (
            int(v) for v in _config.machine("gear_train", "crank_drive_ratio")
        )
        crank_expected = _canon_ratio(crank_num, crank_den)
        if name == "pd-paper-drive":
            # The single paper-feed reduction mesh (15T third gear : 150T disc);
            # paper-drive carries no crank/channel gear mates.
            if feed_links != [_FEED_GEAR_RATIO]:
                problems.append(
                    f"paper feed mesh: live {feed_links} != expected [{_FEED_GEAR_RATIO}]"
                )
            if crank_links or channel_links:
                problems.append(
                    f"unexpected non-feed gear mates in paper-drive: "
                    f"crank {crank_links}, channel {channel_links}"
                )
        else:
            if crank_links != [crank_expected]:
                problems.append(
                    f"crank drive: live {crank_links} != expected [{crank_expected}]"
                )
            expected = _expected_channel_ratios()
            if sorted(channel_links) != expected:
                problems.append(
                    f"channel meshes: live {sorted(channel_links)} != config {expected}"
                )
            if feed_links:
                problems.append(
                    f"unexpected paper-feed gear mates in {name}: {feed_links}"
                )
        gsp.set_attribute("crank_meshes", len(crank_links))
        gsp.set_attribute("feed_meshes", len(feed_links))
        gsp.set_attribute("channel_meshes", len(channel_links))
        if problems:
            raise RuntimeError("; ".join(problems))
    _telemetry.success(
        f"gear ratios == config ({len(crank_links)} crank, {len(feed_links)} feed,"
        f" {len(channel_links)} channel meshes)"
    )


def assert_channel_independence(adapter: Any) -> None:
    """Assert the channel assembly holds 20 INDEPENDENT instances of each moving stem.

    The decoherence test the docs ask for (each channel runs at its own harmonic)
    is a motion-solver run -- tracked, not wired here. But its structural
    precondition IS statically checkable: the four chain parts must each be
    CHANNELS individually-mated instances, and the pivot pins (one rod and one
    bar member per channel) 2 x CHANNELS, not pattern slaves (a pattern
    instance is a rigid, DOF-less copy and could never articulate
    independently). Counting each stem is the tripwire that a rebuild did not
    drop or duplicate a channel or collapse the channels into a component
    pattern -- the single most important "no pattern for moving parts"
    invariant (spec §5 / handoff §8), checked at the level that owns them.
    """
    stems = [_INSTANCE_SUFFIX.sub("", n) for n in component_names(adapter)]
    expected = {stem: per * CHANNELS for stem, per in _MOVING_CHANNEL_STEMS.items()}
    counts = {stem: stems.count(stem) for stem in expected}
    wrong = {s: c for s, c in counts.items() if c != expected[s]}
    if wrong:
        raise RuntimeError(
            f"channel moving parts are not {expected} independent instances: {wrong} "
            f"(a wrong count means a channel was dropped/duplicated, or the "
            f"moving parts were collapsed into a component pattern)"
        )
    _telemetry.success(
        f"independent instances of each moving stem {expected} (not pattern slaves)"
    )


def _expected_free_dof(name: str) -> int:
    """Free operational DOF expected in ``name``'s AS-SAVED model, from its
    contract (``free_dof`` + ``free_dof_per_active_channel`` x the active
    channel count; cad/config/assemblies/<name>.yaml). Each freed DOF's drive
    spec is recorded in the assembly's DOF manifest, never authored. An
    assembly with nothing freed stays fully defined (0)."""
    contract = assembly_contract(name)
    per_channel = contract.free_dof_per_active_channel
    return contract.free_dof + per_channel * _config.active_count()


def _required_free_stems(name: str) -> tuple[str, ...]:
    """One component family per freed DOF that must ITSELF read
    under-constrained (assert_free_dof_necessity required_stems): the aggregate
    count check alone cannot distinguish which DOF is free. From the contract."""
    return assembly_contract(name).required_free_stems


def _required_free_instances(name: str) -> tuple[str, ...]:
    """Exact component instances that must read under-constrained, sourced from
    the DOF manifest (each freed-DOF drive's ``verify`` target). Used where a
    stem is shared by several instances and only a SPECIFIC one carries the freed
    DOF -- paper-drive's three ``transgear-removable`` siblings, of which only the
    T12 crank is the operational input (codex #189 :679). Empty when there is no
    manifest sidecar."""
    out: list[str] = []
    for spec in load_dof_manifest(name):
        target = spec.get("verify") or []
        if target and isinstance(target[0], str):
            out.append(target[0])
    return tuple(out)


def _fail(msg: str) -> None:
    """Raise inside a ``report.gate`` lambda (which cannot contain a statement)."""
    raise RuntimeError(msg)


def _dangling_faults(adapter: Any) -> list[str]:
    """Return active-assembly mate faults eligible for the opt-in repair.

    What's Wrong code 48 is the observed persistent-reference failure from a
    cache-restored assembly whose mates were authored against another seat's
    part PIDs.  Do not broaden this to arbitrary rebuild errors:
    ``AutoMateRepair`` is an operator-chosen escape hatch for that narrow case,
    not a general-purpose way to make a red model green.
    """
    return [
        f"{label}:{fault_name}"
        for label, _model, fault_name, code in _deep_mate_faults(adapter)
        if code == DANGLING_ENTITY_NOT_FOUND
    ]


def _fault_name(value: Any) -> str:
    """Normalize the real ``whats_wrong`` string contract and test doubles."""
    if isinstance(value, str):
        return value
    return str(_read_member(value, "Name") or "?")


def _deep_mate_faults(adapter: Any) -> list[tuple[str, Any, str, int]]:
    """Return non-warning faults from the active assembly and child assemblies."""
    top = adapter.currentModel
    top_asm = _early_bound(
        top, "IAssemblyDoc"
    )  # IAssemblyDoc for GetComponents; keep `top` for the `model is top` identity compare
    targets: list[tuple[str, Any]] = [("top", top)]
    seen: set[str] = set()
    components = by_name(
        adapter._attempt(lambda: top_asm.GetComponents(False), default=None)
    )
    for instance, component in components:
        if "/" in instance:
            continue
        model = adapter._attempt(lambda c=component: c.GetModelDoc2(), default=None)
        if model is None or model is top:
            continue
        if int(adapter._attempt(lambda m=model: m.GetType(), default=0) or 0) != 2:
            continue  # swDocASSEMBLY only; parts cannot own a MateGroup
        key = str(
            adapter._attempt(lambda m=model: m.GetPathName(), default="") or instance
        )
        if key in seen:
            continue
        seen.add(key)
        targets.append((instance, model))

    faults: list[tuple[str, Any, str, int]] = []
    for label, model in targets:
        for feature, code, warning in whats_wrong(adapter, model):
            if not warning:
                faults.append((label, model, _fault_name(feature), int(code)))
    return faults


def _activate_document(adapter: Any, model: Any, label: str) -> Any:
    """Bring ``model`` to the foreground before any selection-based COM call."""
    title = str(_read_member(model, "GetTitle") or "")
    if not title:
        raise RuntimeError(f"{label}: cannot activate a document without a title")
    # Early-bound ISldWorks::ActivateDoc3 returns (model, errors): pass literal 0
    # for the [out] Errors and consume the tuple. The retval is a DYNAMIC dispatch
    # (no resultCLSID in the wrapper), so rebind it to IModelDoc2 before storing it
    # as currentModel, else its .Extension.SelectByID2(..., None, ...) re-triggers
    # the VT_NULL callout failure on the dynamic path.
    result = adapter._attempt(
        lambda: adapter.swApp.ActivateDoc3(title, False, 2, 0), default=None
    )
    if not result:
        raise RuntimeError(f"{label}: ActivateDoc3({title!r}) failed")
    activated, errors = result
    if activated is None or int(errors) != 0:
        raise RuntimeError(f"{label}: ActivateDoc3({title!r}) failed (errors={errors})")
    activated = _early_bound(activated, "IModelDoc2")
    adapter.currentModel = activated
    return activated


def _repair_cache_dangles(adapter: Any, name: str) -> Any:
    """Repair code-48 mate dangles, rebuild, and prove the active model clean.

    The caller still runs the complete DOF/interference/deep-health battery and
    saves only after every gate passes.  A successful repair remains local; it
    is deliberately not republished under the foreign remote-cache key.
    """
    faults = _deep_mate_faults(adapter)
    before = [fault for fault in faults if fault[3] == DANGLING_ENTITY_NOT_FOUND]
    if not before:
        return None
    ineligible = [
        f"{label}:{mate} [{code}]"
        for label, _doc, mate, code in faults
        if code != DANGLING_ENTITY_NOT_FOUND
    ]
    if ineligible:
        raise RuntimeError(
            f"{name}: refusing AutoMateRepair because non-48 faults coexist: "
            + ", ".join(ineligible)
        )
    top = adapter.currentModel
    with _telemetry.span("verify.auto_repair", name=name, faults=len(before)) as sp:
        repaired = 0
        repaired_docs: dict[str, tuple[str, Any]] = {}
        try:
            for label, model, _mate, _code in before:
                key = str(
                    adapter._attempt(lambda m=model: m.GetPathName(), default="")
                    or label
                )
                if key in repaired_docs:
                    continue
                stem = name if model is top else Path(key).stem
                active = _activate_document(adapter, model, stem)
                repaired_docs[key] = (stem, active)
                repaired += repair_dangling_mates(adapter, active)
                adapter._attempt(lambda m=active: m.ForceRebuild3(False), default=None)
        finally:
            _activate_document(adapter, top, name)
        rebuilt = adapter._attempt(lambda: top.ForceRebuild3(False), default=None)
        remaining = [
            f"{label}:{mate} [{code}]"
            for label, _doc, mate, code in _deep_mate_faults(adapter)
        ]
        sp.set_attribute("repaired", repaired)
        sp.set_attribute("remaining_faults", len(remaining))
        if repaired <= 0 or remaining:
            raise RuntimeError(
                f"{name}: AutoMateRepair did not produce a clean assembly "
                f"(reported repaired={repaired}, remaining={remaining})"
            )
        _telemetry.event("verify.auto_repair.completed", asm=name, repaired=repaired)
        _telemetry.warn(
            f"{name}: opt-in AutoMateRepair re-bound {repaired} mate(s); "
            "running the full soundness battery before saving locally"
        )
        return {
            "rebuilt": rebuilt,
            "documents": tuple(repaired_docs.values()),
        }


def _assert_soundness_health(adapter: Any, name: str, rebuilt: Any) -> None:
    """Run deep health and give code-48 failures an actionable retry."""
    try:
        assert_model_healthy(adapter, label=name, deep=True, rebuilt=rebuilt)
    except RuntimeError as exc:
        if "[48]" in str(exc):
            raise RuntimeError(
                f"{exc}; cache/PID mate dangle detected — retry explicitly with "
                f"`uv run python cad/scripts/verify.py {name} --suite soundness "
                "--auto-repair` (the repair can re-bind wrong topology, so it "
                "is never automatic)"
            ) from exc
        raise


def _reopen_assembly_rest_pose(adapter: Any, name: str, sldasm: Path) -> None:
    """Freshly reopen ``name`` for post-repair rendering without stale COM handles."""
    adapter._attempt(lambda: adapter.swApp.CloseAllDocuments(True), default=None)
    check(f"open {name}", adapter.open_model(str(sldasm)))
    configs = check("list configurations", adapter.list_configurations())
    if REST in (configs or []) and active_configuration_name(adapter) != REST:
        check(f"activate {REST}", adapter.set_active_configuration(REST))


def _soundness_chain_mounts(name: str) -> Any:
    """The authored wheel mounts for an assembly whose contract says it carries
    the roller chain, else None: its build passes them to check_no_interference
    (541011de0), so the soundness gate must too, or every chain-link-on-sprocket
    mesh contact reads as interference."""
    if not assembly_contract(name).carries_chain:
        return None
    return mounted_wheels()


def _shared_reference_counts(name: str) -> dict[str, dict[str, int]]:
    """Expected role-local inventories in each native parent scope."""
    if name == "ha-harmonic-analyzer":
        return {
            f"{child}-1": _shared_reference_counts(child)[""]
            for child in ("dt-drive-train", "pd-paper-drive", "mg-magnifier", "pn-pen")
        }
    if name == "pd-paper-drive":
        from _chain import LINK_COUNT

        return {"": {"InnerLink": LINK_COUNT // 2, "OuterLink": LINK_COUNT // 2 - 1}}
    roles = {
        "dt-drive-train": {"FootScrew": 1, "SwingStopScrew": 1},
        "mg-magnifier": {"LeverWire": 1},
        "pn-pen": {"PenWire": 1},
    }.get(name)
    return {"": roles} if roles is not None else {}


def _assert_shared_component_references(adapter: Any, name: str) -> None:
    """Prove persisted shared members and exact role counts in the open document."""
    scopes = _shared_reference_counts(name)
    if not scopes:
        return
    expected = {
        f"{scope}/@{role}:{number}" if scope else f"@{role}:{number}"
        for scope, counts in scopes.items()
        for role, count in counts.items()
        for number in range(1, count + 1)
    }
    assembly = _early_bound(adapter.currentModel, "IAssemblyDoc")
    for native_name, component in by_name(assembly.GetComponents(False)):
        native_name = native_name.replace("\\", "/")
        scope, _separator, _leaf = native_name.rpartition("/")
        counts = scopes.get(scope)
        if counts is None:
            continue
        reference = str(component.ComponentReference or "")
        role = reference.partition(":")[0]
        native_stem = PureWindowsPath(str(component.GetPathName() or "")).stem.casefold()
        if role not in counts and native_stem not in {
            REFERENCE_IDENTITIES[member][0] for member in counts
        }:
            continue
        selector = f"{scope}/@{reference}" if scope else f"@{reference}"
        if selector not in expected:
            raise RuntimeError(
                f"{name}: unexpected shared occurrence {native_name!r}, "
                f"file {native_stem!r}, reference {reference!r}; "
                "shared role inventory must match exactly"
            )
    # Native helper proves file+selected member (only ' Simplified' normalized),
    # missing references and duplicates; no Name2 allocator suffix is assumed.
    bind_component_selectors(adapter.currentModel, sorted(expected))


def _run_soundness_battery(
    adapter: Any, name: str, report: Report, rebuilt: Any, *, repaired: bool = False
) -> None:
    """Run the complete per-document soundness battery on the active assembly.

    The freed operational DOF have no driver mates in the saved model (see
    AGENTS.md "Default-free DOF"). Prove NECESSITY -- each freed DOF's
    component family itself reads under-constrained (the aggregate count alone
    passes on the crank chain even with the swing pinned -- codex 2026-07-04)
    -- and the EXACT SET: no component outside the allowed coupled families may
    read under-constrained. pd-paper-drive alone has a SHARED stem (three
    pd-transgear-removable siblings), so it targets the EXACT T12 crank
    instance from the recorded DOF manifest (codex #189 :679) and fails loud
    when the manifest records none, instead of falling back to the weak
    shared-stem check.

    component-count is REMOVED (every historical failure was a stale band or a
    gate bug); the expected counts survive as reference data in
    ``_COMPONENT_BAND``. channel-independence (the "no component pattern for
    moving parts" invariant) runs here because soundness already opens
    ``ch-channel``. Spring native contacts run only where no builder proof
    covers the bytes: on an auto-repaired document before it is saved, and on
    a saved file without its ``.massprops.sha`` proof (the builder writes it
    only after ``native_contact_check`` passed on the saved bytes; a verify
    auto-repair revokes it before saving). The builder proves the stations of
    its ``CHANNEL_COUNT``, so a debug build with that override is certified
    for those stations only.
    """
    free_dof = _expected_free_dof(name)
    if free_dof:
        insts = _required_free_instances(name) if name == "pd-paper-drive" else ()
        if name == "pd-paper-drive" and not insts:
            report.gate(
                f"{name}:dof-free-necessity",
                lambda: _fail(
                    "free pd-paper-drive but .pd-paper-drive.dof.json records no "
                    "crank_spin instance -- stale/missing DOF manifest; refusing "
                    "the weak stem fallback. Rebuild pd-paper-drive to regenerate it."
                ),
            )
        else:
            stems = () if insts else _required_free_stems(name)
            report.gate(
                f"{name}:dof-free-necessity",
                lambda: assert_free_dof_necessity(
                    adapter,
                    free_dof,
                    resolve=False,
                    required_stems=stems,
                    required_instances=insts,
                    allowed_stems=allowed_free_stems(name),
                ),
            )
    else:
        report.gate(
            f"{name}:dof-fully-defined",
            lambda: assert_components_fully_defined(adapter, resolve=False),
        )
    report.gate(
        f"{name}:no-over-constrained",
        lambda: assert_no_over_constrained(adapter, resolve=False),
    )
    report.gate(
        f"{name}:model-healthy",
        lambda: _assert_soundness_health(adapter, name, rebuilt),
    )
    if _shared_reference_counts(name):
        report.gate(
            f"{name}:shared-component-references",
            lambda: _assert_shared_component_references(adapter, name),
        )
    report.gate(
        f"{name}:interference-free",
        lambda: check_no_interference(
            adapter,
            allowed_pairs=_allowed_pairs(name),
            chain_mounts=_soundness_chain_mounts(name),
        ),
    )
    if name in ("ch-channel", "sm-summing") and (
        repaired or not _massprops_sidecar(name).exists()
    ):
        report.gate(
            f"{name}:spring-native-contacts",
            lambda: assert_assembly_spring_contacts(adapter, name),
        )
    if name in GEAR_ASSEMBLIES:
        report.gate(f"{name}:gear-ratios", lambda: assert_gear_ratios(adapter, name))
    if name == CHANNEL_OWNER:
        report.gate(
            f"{name}:channel-independence",
            lambda: assert_channel_independence(adapter),
        )


def _verify_static_one(
    adapter: Any, name: str, report: Report, *, auto_repair: bool = False
) -> None:
    sldasm = OUT_SLDASM / f"{name}.SLDASM"
    if not sldasm.exists():
        report.failed.append((f"{name}:open", f"not built: {sldasm}"))
        _telemetry.error(f"{sldasm.name} not built -- run doit")
        return

    # Fresh session per assembly: accumulating open docs across the multi-assembly
    # run degrades the COM session: the InterferenceDetectionManager comes back
    # null after several opens, failing its interference gate spuriously. Reset
    # first, exactly as the isolation and
    # motion suites do (see _verify_isolation_one / _verify_motion_one).
    adapter._attempt(lambda: adapter.swApp.CloseAllDocuments(True), default=None)
    # Span the open+activate: loading and re-posing the document is 8-27 s of COM
    # work per assembly that otherwise sits in an unspanned gap between gates.
    with _telemetry.span("verify.open", name=name):
        check(f"open {name}", adapter.open_model(str(sldasm)))
        # Capture the persisted flag before configuration activation, whose adapter
        # path rebuilds and can clear the evidence in memory.
        report.gate(
            f"{name}:saved-rebuild-clean",
            lambda: assert_saved_rebuild_clean(adapter, name),
        )
        configs = check("list configurations", adapter.list_configurations())
        if REST in (configs or []) and active_configuration_name(adapter) != REST:
            check(f"activate {REST}", adapter.set_active_configuration(REST))
    log(f"--- verifying {name} ({REST} pose) ---")

    # Single ForceRebuild3 shared across the static battery (DOF, over-constrained,
    # model-healthy): these gates only read status and never mutate the model,
    # saving ~50 s per avoided rebuild on the top assembly. Pass the boolean
    # result to model-healthy so a False rebuild still fails health.
    with _telemetry.span("verify.rebuild", name=name):
        rebuilt = adapter._attempt(
            lambda: adapter.currentModel.ForceRebuild3(False), default=None
        )

    repaired = False
    if auto_repair and _dangling_faults(adapter):
        state: dict[str, Any] = {}

        def _repair() -> None:
            state["rebuilt"] = _repair_cache_dangles(adapter, name)

        failures_before = len(report.failed)
        report.gate(f"{name}:auto-repair", _repair)
        if len(report.failed) != failures_before:
            return
        repair_result = state["rebuilt"]
        rebuilt = repair_result["rebuilt"]
        repaired_documents = repair_result["documents"]
        repaired = True

    assembly_failures_before = len(report.failed)

    _run_soundness_battery(adapter, name, report, rebuilt, repaired=repaired)

    if repaired:
        if len(report.failed) != assembly_failures_before:
            _telemetry.warn(
                f"{name}: repaired mate state NOT saved because a soundness gate failed"
            )
            _seat_session.discard_open_documents(adapter)
            adapter.currentModel = None
            return
        # Validate every repaired child while all dirty documents remain open so
        # a later child gate cannot fail after an earlier sibling was persisted.
        for repaired_name, model in repaired_documents:
            activated: dict[str, Any] = {}
            report.gate(
                f"{repaired_name}:auto-repair-activate",
                lambda n=repaired_name, m=model: activated.setdefault(
                    "model", _activate_document(adapter, m, n)
                ),
            )
            if len(report.failed) != assembly_failures_before:
                _seat_session.discard_open_documents(adapter)
                adapter.currentModel = None
                return
            active = activated["model"]
            if repaired_name != name:
                rebuilt_child = adapter._attempt(
                    lambda m=active: m.ForceRebuild3(False), default=None
                )
                child_failures_before = len(report.failed)
                _run_soundness_battery(
                    adapter, repaired_name, report, rebuilt_child, repaired=True
                )
                if len(report.failed) != child_failures_before:
                    _telemetry.warn(
                        f"{repaired_name}: repaired child NOT saved because "
                        "its standalone soundness battery failed"
                    )
                    _seat_session.discard_open_documents(adapter)
                    adapter.currentModel = None
                    return

        # Save every dirty repaired document before any reconciliation. The
        # reconciliation helper closes the entire SolidWorks session, so calling
        # it inside this loop would discard every later sibling's unsaved repair.
        for repaired_name, model in repaired_documents:
            activated: dict[str, Any] = {}
            report.gate(
                f"{repaired_name}:auto-repair-save-activate",
                lambda n=repaired_name, m=model: activated.setdefault(
                    "model", _activate_document(adapter, m, n)
                ),
            )
            if len(report.failed) != assembly_failures_before:
                _seat_session.discard_open_documents(adapter)
                adapter.currentModel = None
                return
            active = activated["model"]
            if repaired_name in ("ch-channel", "sm-summing"):
                report.gate(
                    f"{repaired_name}:auto-repair-invalidate-proof",
                    lambda n=repaired_name: _invalidate_massprops_proof(
                        _massprops_sidecar(n)
                    ),
                )
                if len(report.failed) != assembly_failures_before:
                    _seat_session.discard_open_documents(adapter)
                    adapter.currentModel = None
                    return
            report.gate(
                f"{repaired_name}:auto-repair-save",
                lambda n=repaired_name, m=active: save_assembly_in_place(
                    adapter, n, geometry_changed=True, model=m
                ),
            )
            if len(report.failed) != assembly_failures_before:
                _seat_session.discard_open_documents(adapter)
                adapter.currentModel = None
                return

        # Reconcile all saved repairs before returning, target last, without
        # reusing pre-reconcile COM handles after CloseAllDocuments. Producer
        # fingerprints stay absent so the next refresh re-gates and stamps them.
        reconcile_order = sorted(repaired_documents, key=lambda item: item[0] == name)
        for repaired_name, _stale_model in reconcile_order:
            failures_before_reconcile = len(report.failed)
            report.gate(
                f"{repaired_name}:auto-repair-reconcile",
                lambda n=repaired_name: reconcile_saved_rebuild_state(
                    adapter, n, OUT_SLDASM / f"{n}.SLDASM"
                ),
            )
            if len(report.failed) != failures_before_reconcile:
                continue
            if repaired_name in ("ch-channel", "sm-summing"):
                report.gate(
                    f"{repaired_name}:auto-repair-persisted-spring-native-contacts",
                    lambda n=repaired_name: assert_assembly_spring_contacts(adapter, n),
                )

        if len(report.failed) != assembly_failures_before:
            _seat_session.discard_open_documents(adapter)
            adapter.currentModel = None
            return

        # Image export dirties view/zoom state, so run it only after all saved
        # repairs reconcile and spring assemblies certify. Each reopen discards
        # the previous document's view-only changes; geometry is already saved.
        repaired_names = list(dict.fromkeys(n for n, _model in reconcile_order))
        render_names = [n for n in repaired_names if n != name] + [name]
        for render_name in render_names:
            render_failures_before = len(report.failed)
            report.gate(
                f"{render_name}:auto-repair-render-reopen",
                lambda n=render_name: _reopen_assembly_rest_pose(
                    adapter, n, OUT_SLDASM / f"{n}.SLDASM"
                ),
            )
            if len(report.failed) != render_failures_before:
                continue
            report.gate(
                f"{render_name}:auto-repair-renders",
                lambda n=render_name: _export_assembly_images(
                    adapter, n, ("front", "top", "isometric")
                ),
            )

        if len(report.failed) != assembly_failures_before:
            _seat_session.discard_open_documents(adapter)
            adapter.currentModel = None
            return


def _rebuild(adapter: Any) -> None:
    """Re-solve after a CrankDeg change so the pen-driver equation re-evaluates
    the whole partial-sum chain and the mate-driven pose updates."""
    adapter._attempt(lambda: adapter.currentModel.ForceRebuild3(False), default=None)
    adapter._attempt(lambda: adapter.currentModel.EditRebuild3(), default=None)


def _pen_marker_name(adapter: Any) -> str:
    for n in component_names(adapter):
        if _INSTANCE_SUFFIX.sub("", n) == PEN_MARKER_STEM:
            return n
    raise RuntimeError(f"{PEN_MARKER_STEM!r} instance not in this assembly")


def _tip_y_mm(adapter: Any, marker: str) -> float:
    """Pen-tip Y in the assembly frame (mm) -- the Transform2 translation Y."""
    return component_transform(adapter, marker)[10] * 1000.0


def _motion_sweep_coefficients() -> tuple[str, list[float]]:
    """Return ``(preset_label, coefficients)`` for the transient pen-driver sweep.

    When the configured preset has non-zero harmonics, sweep it directly. Under
    the shipped ``neutral`` preset every configured ``a_j`` is 0, which makes
    both sides of the tip comparison identically zero (#890); in that case
    install ``truth_model.coefficients("square")`` transiently and discard
    unsaved, keeping the saved neutral model untouched.
    """
    configured = truth_model.coefficients("config")
    if any(configured):
        return (str(_config.machine("amplitude", "preset")), configured)
    return (_MOTION_FALLBACK_PRESET, truth_model.coefficients(_MOTION_FALLBACK_PRESET))


def _verify_motion_one(adapter: Any, report: Report) -> None:
    """Kinematic pen-driver fidelity (plan F5): sweep CrankDeg, prove the tip traces truth_model.

    pn-pen.SLDASM's pen-rod travel mate is equation-linked to a CrankDeg global
    through the chained Fourier sum (authored + installed transiently here from
    the recorded DOF manifest; the shipped model leaves the travel a live free
    DOF).
    Setting CrankDeg and rebuilding must displace the pen-marker tip by exactly
    ``pen_driver.expected_tip_disp_mm(theta)`` from the rest pose -- the computed
    (not force-simulated) summation, mapped onto the physical half-stroke. The
    sweep runs first (collecting the worst deviation + any stroke-extreme
    interference); the sync gates then assert on what it collected.
    """
    name = MOTION_OWNER
    sldasm = OUT_SLDASM / f"{name}.SLDASM"
    if not sldasm.exists():
        report.failed.append((f"motion:{name}:open", f"not built: {sldasm}"))
        _telemetry.error(f"{sldasm.name} not built -- run doit")
        return

    adapter._attempt(lambda: adapter.swApp.CloseAllDocuments(True), default=None)
    check(f"open {name}", adapter.open_model(str(sldasm)))
    try:
        # The shipped pen.SLDASM has neither the travel mate nor the F5
        # equation (the carriage is a live free DOF). Author the drive mate
        # transiently from the recorded DOF manifest (DRIVE_pen_travel),
        # install the equation on it, then sweep as usual. The doc is mutated
        # in memory only: verify never saves, and the ``finally`` below
        # discards it.
        travel = [s for s in load_dof_manifest(name) if s.get("key") == "pen_travel"]
        if len(travel) != 1:
            report.failed.append(
                (
                    f"motion:{name}:dof-manifest",
                    f"expected exactly 1 recorded pen_travel drive spec, found "
                    f"{len(travel)} -- rebuild pen",
                )
            )
            _telemetry.error(f"{name}: pen_travel drive spec missing/ambiguous")
            return
        (travel_mate,) = author_dof_drives(adapter, travel)
        base_mm = abs(float(travel[0]["params"]["distance"]))
        param = adapter._attempt(
            lambda: adapter.currentModel.Parameter(f"D1@{travel_mate}"), default=None
        )
        if param is None:
            report.failed.append(
                (
                    f"motion:{name}:pen-driver-install",
                    f"cannot read D1@{travel_mate} on the transient travel mate",
                )
            )
            _telemetry.error(f"{name}: cannot read D1@{travel_mate}")
            return
        base_doc = float(_read_member(param, "Value"))  # IPS doc -> inches
        preset_label, sweep_coeffs = _motion_sweep_coefficients()
        info = pen_driver.install(
            adapter,
            travel_mate,
            base_doc,
            base_doc / base_mm,
            coeffs=sweep_coeffs,
        )
        log(
            f"pen driver (transient, preset={preset_label}): {info['links']}-link chain, "
            f"scale {info['scale_mm_per_unit']:.4g} mm/unit, rest {info['rest_deg']:g} deg"
        )
        log(
            f"--- motion: {name} pen-driver sweep (preset={preset_label}, "
            f"rest {pen_driver.rest_crank_deg():g} deg, "
            f"stroke +-{pen_driver.stroke_half_mm():g} mm) ---"
        )
        marker = _pen_marker_name(adapter)

        # Rest pose: at pen_rest_crank_deg the driver equation subtracts pen_y(rest),
        # so the mate sits at its build datum; tip0 is the saved render pose.
        pen_driver.set_crank_deg(adapter, pen_driver.rest_crank_deg())
        _rebuild(adapter)
        tip0 = _tip_y_mm(adapter, marker)

        sweep: list[tuple[float, float, float]] = []  # (theta_deg, got_mm, want_mm)
        for theta in _MOTION_SWEEP_DEG:
            pen_driver.set_crank_deg(adapter, theta)
            _rebuild(adapter)
            got = _tip_y_mm(adapter, marker) - tip0
            want = pen_driver.expected_tip_disp_mm(
                math.radians(theta), coeffs=sweep_coeffs
            )
            sweep.append((theta, got, want))
            err = abs(got - want)
            emit = _telemetry.success if err <= _MOTION_TOL_MM else _telemetry.error
            emit(
                f"CrankDeg={theta:6.1f}  tipDisp={got:+8.4f}  "
                f"want={want:+8.4f}  |err|={err:.2e}"
            )
        worst = max((abs(g - w) for _, g, w in sweep), default=0.0)
        span = max((abs(w) for _, _, w in sweep), default=0.0)

        # Interference at both stroke extremes (most negative and most positive
        # displacement from rest, where the pen carriage is most likely to bind).
        # Picking min/max avoids selecting both 0 deg and 360 deg (same +peak)
        # while missing 180 deg (-peak).
        low_theta = min(sweep, key=lambda item: item[2])[0]
        high_theta = max(sweep, key=lambda item: item[2])[0]
        far = [low_theta] if low_theta == high_theta else [low_theta, high_theta]
        interference: list[tuple[float, str]] = []
        for theta in far:
            pen_driver.set_crank_deg(adapter, theta)
            _rebuild(adapter)
            try:
                check_no_interference(
                    adapter, allowed_pairs=_allowed_pairs(name)
                )
            except Exception as exc:  # noqa: BLE001 (collect, gate below)
                interference.append((theta, str(exc)))

        # Leave the doc at its deterministic rest datum (matches the saved pose).
        pen_driver.set_crank_deg(adapter, pen_driver.rest_crank_deg())
        _rebuild(adapter)

        report.gate(
            f"motion:{name}:non-zero-sweep",
            lambda: _expect(
                span >= _MOTION_MIN_SPAN_MM,
                f"pen sweep is vacuous (max |want|={span:.3e} mm < "
                f"{_MOTION_MIN_SPAN_MM} mm)",
            ),
        )
        report.gate(
            f"motion:{name}:tip-traces-truth",
            lambda: _expect(
                worst <= _MOTION_TOL_MM,
                f"pen tip deviates from truth_model by {worst:.3e} mm "
                f"(> {_MOTION_TOL_MM} mm) over the CrankDeg sweep",
            ),
        )
        report.gate(
            f"motion:{name}:stroke-interference-free",
            lambda: _expect(
                not interference,
                f"interference at stroke extremes (CrankDeg deg): {interference}",
            ),
        )
        report.gate(
            f"motion:{name}:dof-fully-defined",
            lambda: assert_components_fully_defined(adapter),
        )
    finally:
        # The sweep dirties the doc (CrankDeg edits, transient DRIVE_pen_travel
        # mate, F5 equations), and CloseAllDocuments(True) can still pop a save
        # modal for dirty children. Discard by title on every exit (codex #201).
        _seat_session.discard_open_documents(adapter)


# Magnifier live-chain sweep (WIRE 1). Small angles: the real machine's lever
# tip arc is ~6 mm at r~215 (~1.6 deg of knife rock, engineerguy video 4/4).
# Positive offsets only: the rock rest angle sits at 0 deg, and an angle
# dimension cannot go negative without flipping branches at 0.
_CHAIN_SWEEP_DEG = (0.25, 0.5, 1.0)
_CHAIN_AXIS_TOL_MM = 0.05  # wire centreline must hold the tangency radius
_CHAIN_HOOK_TOL_MM = 0.02  # ball joint residual
_CHAIN_MIN_WHEEL_SPAN_DEG = 5.0  # coupling-alive floor over the 0..1 deg sweep
_CHAIN_REST_TOL = 0.02  # mm / deg drift allowed after restoring the rest pose
_MIN_POSE_STATION_TOL_MM = 0.01  # clamp & hook placement tolerance at r_min
_MIN_POSE_WIRE_LEN_TOL_MM = 0.01  # in-memory WireLength / HookPoint readback tol
_MIN_POSE_HUB_Z_TOL_MM = 0.05  # hub-end Z stay-in-drum-lane tolerance (DRUM_END_Z)
_MIN_POSE_STROKE_TOL_MM = 0.05  # full-stroke wire travel reach tolerance
_MIN_POSE_WHEEL_SPAN_TOL_DEG = 3.0  # bidirectional yoke span vs analytic expectation


def _magnifier_minimum_pose_geometry() -> dict[str, Any]:
    """Analytical minimum operating pose for ``mg-magnifier`` (#748).

    Derives every target coordinate, wire length, tangency azimuth and exact
    nonlinear bidirectional lever rock angles (reaching ``±pen_trace_half_mm``
    at the pen) directly from the geometry owners
    (``operating_clamp_radius_band``, ``sh_vn_music_wire_lever_geom``,
    ``mg_output_fixture_geom``, ``mg_magnifying_wheel_geom`` and
    ``output.pen_trace_half_mm``).
    """
    import build_mg_magnifier_assembly as _mag
    import mg_magnifying_lever_geom as _lever
    import mg_magnifying_wheel_geom as _wheel
    from mg_output_fixture_geom import HOOK_OFFSET_X
    import sh_vn_music_wire_lever_geom as _wire

    r_min, r_built, _r_max = _lever.operating_clamp_radius_band()
    clamp_x_min = float(_mag.KNIFE[0]) + r_min
    delta_x = clamp_x_min - float(_mag.CLAMP_X)
    hook_min = (clamp_x_min + HOOK_OFFSET_X, _wire.HOOK_Y, _wire.HOOK_Z)
    end_min = _wire.tangent_end(hook_min[0], hook_min[1])
    wire_len_min = math.dist(hook_min, end_min)
    theta_built = _wire.tangent_theta(_wire.HOOK_X, _wire.HOOK_Y)
    theta_min = _wire.tangent_theta(hook_min[0], hook_min[1])
    d_theta_deg = math.degrees(theta_min - theta_built)

    kx = float(_mag.KNIFE[0])
    ky = float(_mag.KNIFE_CONTACT_Y)
    u_min = (
        (hook_min[0] - end_min[0]) / wire_len_min,
        (hook_min[1] - end_min[1]) / wire_len_min,
    )
    k_to_h = (hook_min[0] - kx, hook_min[1] - ky)
    wire_arm_min = abs(k_to_h[0] * u_min[1] - k_to_h[1] * u_min[0])

    pen_half_mm = float(_config.machine("output", "pen_trace_half_mm"))
    wire_half_mm = pen_half_mm / _wheel.WIRE_RATIO

    def _hook_at_rock(alpha_rad: float) -> tuple[float, float, float]:
        c, s = math.cos(alpha_rad), math.sin(alpha_rad)
        return (
            kx + k_to_h[0] * c - k_to_h[1] * s,
            ky + k_to_h[0] * s + k_to_h[1] * c,
            hook_min[2],
        )

    def _wire_travel_at_rock(alpha_rad: float) -> float:
        hook_a = _hook_at_rock(alpha_rad)
        end_a = _wire.tangent_end(hook_a[0], hook_a[1])
        return math.dist(hook_a, end_a) - wire_len_min

    def _solve_rock_deg(target_travel_mm: float) -> float:
        lo, hi = math.radians(-15.0), math.radians(15.0)
        f_lo = _wire_travel_at_rock(lo) - target_travel_mm
        f_hi = _wire_travel_at_rock(hi) - target_travel_mm
        if f_lo * f_hi > 0.0:
            raise RuntimeError(
                f"rock angle bracket failed for wire travel {target_travel_mm:+.4f} mm"
            )
        for _ in range(80):
            mid = 0.5 * (lo + hi)
            if (_wire_travel_at_rock(mid) - target_travel_mm) * f_lo <= 0.0:
                hi = mid
            else:
                lo = mid
        return math.degrees(0.5 * (lo + hi))

    rock_neg_deg = _solve_rock_deg(-wire_half_mm)
    rock_pos_deg = _solve_rock_deg(+wire_half_mm)

    # Exact in-plane WIRE-1 yoke wheel rotation:
    # sin(theta(alpha) - theta_min - phi) = dL / YOKE_PITCH_R
    # => phi = (theta(alpha) - theta_min) - arcsin(dL / YOKE_PITCH_R).
    hook_neg = _hook_at_rock(math.radians(rock_neg_deg))
    hook_pos = _hook_at_rock(math.radians(rock_pos_deg))
    d_theta_neg_deg = math.degrees(_wire.tangent_theta(hook_neg[0], hook_neg[1]) - theta_min)
    d_theta_pos_deg = math.degrees(_wire.tangent_theta(hook_pos[0], hook_pos[1]) - theta_min)
    yoke_half_deg = math.degrees(
        math.asin(min(1.0, wire_half_mm / _wire.YOKE_PITCH_R))
    )
    expected_wheel_neg_deg = d_theta_neg_deg + yoke_half_deg
    expected_wheel_pos_deg = d_theta_pos_deg - yoke_half_deg
    expected_wheel_span_deg = abs(expected_wheel_neg_deg - expected_wheel_pos_deg)
    return {
        "r_min_mm": r_min,
        "r_built_mm": r_built,
        "clamp_x_min_mm": clamp_x_min,
        "delta_x_mm": delta_x,
        "hook_min_mm": hook_min,
        "end_min_mm": end_min,
        "wire_len_mm": wire_len_min,
        "d_theta_deg": d_theta_deg,
        "wire_arm_min_mm": wire_arm_min,
        "pen_half_mm": pen_half_mm,
        "wire_half_mm": wire_half_mm,
        "rock_neg_deg": rock_neg_deg,
        "rock_pos_deg": rock_pos_deg,
        "expected_wheel_neg_deg": expected_wheel_neg_deg,
        "expected_wheel_pos_deg": expected_wheel_pos_deg,
        "expected_wheel_span_deg": expected_wheel_span_deg,
    }


def _mate_owners(adapter: Any, feature: Any) -> set[str]:
    """Return component instance names referenced by a mate feature."""
    mate = _read_member(feature, "GetSpecificFeature2")
    if mate is None:
        return set()
    mate = _early_bound(mate, "IMate2")
    count = int(adapter._attempt(lambda m=mate: m.GetMateEntityCount(), default=0) or 0)
    owners: set[str] = set()
    for index in range(count):
        entity = adapter._attempt(lambda m=mate, i=index: m.MateEntity(i), default=None)
        if entity is None:
            continue
        owner = _read_member(entity, "ReferenceComponent")
        if owner is None:
            continue
        owner_name = str(_read_member(_early_bound(owner, "IComponent2"), "Name2") or "")
        if owner_name:
            owners.add(owner_name)
    return owners


def _closest_distance_mm(adapter: Any, comp_a: str, comp_b: str) -> float | None:
    """Measure native ``IModelDoc2::ClosestDistance`` between two components (mm)."""
    model = _early_bound(adapter.currentModel, "IModelDoc2")
    assembly = _early_bound(adapter.currentModel, "IAssemblyDoc")
    a = assembly.GetComponentByName(comp_a)
    b = assembly.GetComponentByName(comp_b)
    if a is None or b is None:
        return None
    result = adapter._attempt(lambda: model.ClosestDistance(a, b), default=None)
    if not result or not isinstance(result, (tuple, list)) or result[0] is None:
        return None
    dist_m = float(result[0])
    if not math.isfinite(dist_m) or dist_m < 0.0:
        return None
    return dist_m * 1000.0


def _read_part_ref_point_mm(model: Any, feature_name: str) -> tuple[float, float, float]:
    """Read a part reference point's local coordinates (mm)."""
    feature = _early_bound(model, "IPartDoc").FeatureByName(feature_name)
    if feature is None:
        raise RuntimeError(f"part is missing reference point {feature_name!r}")
    ref = _early_bound(feature, "IFeature").GetSpecificFeature2()
    if ref is None:
        raise RuntimeError(f"{feature_name!r} is not native reference geometry")
    point = _early_bound(ref, "IRefPoint").GetRefPoint()
    if point is None:
        raise RuntimeError(f"{feature_name!r} has no native point")
    coords = tuple(
        float(v) * 1000.0
        for v in _read_member(_early_bound(point, "IMathPoint"), "ArrayData")
    )
    if len(coords) != 3:
        raise RuntimeError(f"{feature_name!r} returned unexpected coordinates: {coords!r}")
    return coords


def _signed_angle_delta_deg(angle: float, base: float) -> float:
    """Shortest signed angular delta ``angle - base`` wrapped to ``(-180, 180]``."""
    return ((angle - base + 180.0) % 360.0) - 180.0


def _verify_paper_feed_one(adapter: Any, report: Report) -> None:
    """Kinematic proof that the crank drives the WHOLE paper feed (codex #189).

    The belt/chain (T12->T24) and rack-pinion ratios are otherwise exercised only by
    the hand-run ``build_kinematic_probe.py``, so a paper-feed regression could ship
    with the standard gates green. This wires that proof into ``verify:kinematics``:
    open paper-drive, drive the crank, and assert T24 / drive collar / knob
    shaft (integral 15T) / the 150T disc / the feed pinion all turn and the
    platen feeds (the probe's own assertions). The driven (dirty) model is
    discarded without saving. The belt
    mate ratio is build-time-checked but the rack coefficient and the
    end-to-end train are only proven by driving (codex #189)."""
    name = "pd-paper-drive"
    sldasm = OUT_SLDASM / f"{name}.SLDASM"
    if not sldasm.exists():
        report.failed.append((f"motion:{name}:open", f"not built: {sldasm}"))
        _telemetry.error(f"{sldasm.name} not built -- run doit")
        return

    adapter._attempt(lambda: adapter.swApp.CloseAllDocuments(True), default=None)
    check(f"open {name}", adapter.open_model(str(sldasm)))
    log(f"--- motion: {name} crank->feed kinematic proof (codex #189) ---")
    # _drive_and_measure authors a temporary crank driver, rebuilds, and asserts the
    # whole train follows, raising on any broken coupling (belt / lock / rack-pinion).
    from build_kinematic_probe import _drive_and_measure  # noqa: E402

    try:
        report.gate(f"{name}:crank-feed", lambda: _drive_and_measure(adapter))
    finally:
        _seat_session.discard_open_documents(adapter)


def _verify_live_chain_one(adapter: Any, report: Report) -> None:
    """Magnifier live-chain physics sweep (WIRE 1 articulation).

    Catches the regression class the 2026-07-04 side-view screenshot exposed
    (a rigidly locked wire's hub tip swept laterally ~10 mm off the hub as the
    chain moved): author ONLY the lever's ``lever_rock`` drive from the DOF
    manifest (the wire's swing/spin stay free -- that freedom IS the
    articulation), sweep the knife rock over a realistic 0..1 deg, and at every
    pose assert the wire still behaves like a wire:

    * wire-rides-hub: the wire's centreline stays at the stand-off tangency
      radius of the wheel axis (drum r + wire r + clearance);
    * hook-ball-holds: the wire's hook end stays on the fixture's anchor;
    * coupling-alive: the wheel angle actually spans with the lever (the yoke
      transmits);
    * restores-to-rest: driving back to the recorded rest angle returns the
      wheel and wire to the authored pose.

    The transient drive mate is discarded by closing the doc UNSAVED, so the
    shipped free model is untouched.
    """
    import build_mg_magnifier_assembly as _mag
    from mg_output_fixture_geom import HOOK_LOCAL
    import sh_vn_music_wire_lever_geom as _wire

    name = "mg-magnifier"
    sldasm = OUT_SLDASM / f"{name}.SLDASM"
    if not sldasm.exists():
        report.failed.append((f"chain:{name}:open", f"not built: {sldasm}"))
        _telemetry.error(f"{sldasm.name} not built -- run doit")
        return

    specs = [s for s in load_dof_manifest(name) if s.get("key") == "lever_rock"]
    if len(specs) != 1:
        report.failed.append(
            (
                f"chain:{name}:dof-manifest",
                f"expected 1 lever_rock drive spec, got {len(specs)}",
            )
        )
        return

    adapter._attempt(lambda: adapter.swApp.CloseAllDocuments(True), default=None)
    check(f"open {name}", adapter.open_model(str(sldasm)))
    model = adapter.currentModel
    wire_name = bind_component_selectors(model, ("@LeverWire:1",))["@LeverWire:1"]
    log("--- live chain: magnifier lever sweep (knife rock, WIRE 1) ---")

    # Machine anchors for the invariants (the magnifier is authored
    # machine-handed, #151; constants feed straight through).
    axis_xy = (_mag.WHEEL_X, _mag.WHEEL_BAR_Y)  # wheel axis, along Z
    r_expect = _wire.DRUM_DIA / 2.0 + _wire.WIRE_DIA / 2.0 + _wire.CLEARANCE

    def _xform(comp: str) -> tuple[list[list[float]], list[float]]:
        a = component_transform(adapter, comp)
        rows = [list(a[0:3]), list(a[3:6]), list(a[6:9])]
        pos = [v * 1000.0 for v in a[9:12]]
        return rows, pos

    def _wheel_deg() -> float:
        rows, _ = _xform("mg-magnifying-wheel-1")
        return math.degrees(math.atan2(rows[0][1], rows[0][0]))

    def _wire_state() -> tuple[float, float, list[float]]:
        """(centreline-to-axis distance, hook ball residual, hub-end pos)."""
        rows, pos = _xform(wire_name)
        u = rows[1]  # wire axis (+Y local = hub -> hook)
        # line-line distance to the wheel axis (direction Z at axis_xy)
        n = [u[1], -u[0], 0.0]  # u x z-hat
        n_len = math.hypot(n[0], n[1])
        w = [pos[0] - axis_xy[0], pos[1] - axis_xy[1]]
        d_axis = abs(w[0] * n[0] + w[1] * n[1]) / n_len
        hook = [p + _wire.WIRE_LEN * ui for p, ui in zip(pos, u)]
        frows, fpos = _xform("mg-output-fixture-1")
        anchor = [
            fpos[k]
            + HOOK_LOCAL[0] * frows[0][k]
            + HOOK_LOCAL[1] * frows[1][k]
            + HOOK_LOCAL[2] * frows[2][k]
            for k in range(3)
        ]
        d_hook = math.dist(hook, anchor)
        return d_axis, d_hook, pos

    replayed = author_dof_drives(adapter, specs)
    mate = replayed[0]
    param = adapter._attempt(lambda: model.Parameter(f"D1@{mate}"), default=None)
    if param is None:
        report.failed.append((f"chain:{name}:driver", f"cannot read D1@{mate}"))
        return
    rest_rad = float(_read_member(param, "SystemValue"))

    def _set_lever(rad: float) -> None:
        param.SystemValue = rad
        _rebuild(adapter)

    _rebuild(adapter)
    wheel0, (axis0, hook0, wire_pos0) = _wheel_deg(), _wire_state()
    worst_axis = abs(axis0 - r_expect)
    worst_hook = hook0
    wheel_angles: list[float] = []
    for delta in _CHAIN_SWEEP_DEG:
        _set_lever(rest_rad + math.radians(delta))
        d_axis, d_hook, _ = _wire_state()
        w = _wheel_deg()
        wheel_angles.append(w)
        worst_axis = max(worst_axis, abs(d_axis - r_expect))
        worst_hook = max(worst_hook, d_hook)
        emit = (
            _telemetry.success
            if abs(d_axis - r_expect) <= _CHAIN_AXIS_TOL_MM
            and d_hook <= _CHAIN_HOOK_TOL_MM
            else _telemetry.error
        )
        emit(
            f"lever {delta:+5.2f} deg  wheel {w - wheel0:+8.3f} deg  "
            f"wire-axis d={d_axis:7.4f} (want {r_expect:g})  hook res={d_hook:.4f}"
        )
    wheel_span = max(wheel_angles) - min(wheel_angles)

    # Restore the recorded rest pose, measure the drift, then discard unsaved.
    _set_lever(rest_rad)
    wheel_back = abs(_wheel_deg() - wheel0)
    _, _, wire_back_pos = _wire_state()
    wire_back = math.dist(wire_back_pos, wire_pos0)
    title = str(_read_member(model, "GetTitle"))
    adapter._attempt(lambda: adapter.swApp.CloseDoc(title), default=None)
    adapter.currentModel = None

    report.gate(
        f"chain:{name}:wire-rides-hub",
        lambda: _expect(
            worst_axis <= _CHAIN_AXIS_TOL_MM,
            f"wire centreline strays {worst_axis:.3f} mm off the {r_expect:g} mm "
            f"hub tangency radius over the sweep (> {_CHAIN_AXIS_TOL_MM})",
        ),
    )
    report.gate(
        f"chain:{name}:hook-ball-holds",
        lambda: _expect(
            worst_hook <= _CHAIN_HOOK_TOL_MM,
            f"hook ball residual {worst_hook:.3f} mm (> {_CHAIN_HOOK_TOL_MM})",
        ),
    )
    report.gate(
        f"chain:{name}:coupling-alive",
        lambda: _expect(
            wheel_span >= _CHAIN_MIN_WHEEL_SPAN_DEG,
            f"wheel spans only {wheel_span:.2f} deg over the 0..1 deg lever sweep "
            f"(< {_CHAIN_MIN_WHEEL_SPAN_DEG}) -- WIRE-1 coupling dead?",
        ),
    )
    report.gate(
        f"chain:{name}:restores-to-rest",
        lambda: _expect(
            wheel_back <= _CHAIN_REST_TOL and wire_back <= _CHAIN_REST_TOL,
            f"rest pose drift after sweep: wheel {wheel_back:.4f} deg, "
            f"wire {wire_back:.4f} mm (> {_CHAIN_REST_TOL})",
        ),
    )


def _verify_magnifier_minimum_pose(adapter: Any, report: Report) -> None:
    """Native SolidWorks clearance & full-stroke articulation gate at r_min (#748).

    Opens the saved ``mg-magnifier.SLDASM``, slides the clamp group (clamp, clamp
    thumb screw, vertical rod, output fixture, fixture thumb screw) transiently to
    ``operating_clamp_radius_band()[0]``, adjusts the in-memory lever wire length
    and drum tangency azimuth to match the shortened rest run, re-locks the clamp
    to the lever, and sweeps the lever bidirectionally across the full
    ``±pen_trace_half_mm`` operating stroke (driven via a 90 deg Top/Right angle
    mate to stay clear of the 0 deg branch flip).

    At rest and both stroke extremes, runs SolidWorks' native interference
    detector (``check_no_interference``), model health, native ``ClosestDistance``
    clearance telemetry, and the WIRE-1 articulation invariants. Discards every
    dirty document (assembly and wire part) unsaved on exit.
    """
    import build_mg_magnifier_assembly as _mag
    import mg_magnifying_wheel_geom as _wheel
    from mg_output_fixture_geom import HOOK_LOCAL
    import sh_vn_music_wire_lever_geom as _wire
    from solidworks_mcp.adapters.base import (
        MateRefParameters,
        MoveComponentParameters,
        RotateComponentParameters,
        SetGlobalVariableParameters,
        SuppressMateParameters,
    )

    name = "mg-magnifier"
    sldasm = OUT_SLDASM / f"{name}.SLDASM"
    if not sldasm.exists():
        report.failed.append((f"min-pose:{name}:open", f"not built: {sldasm}"))
        _telemetry.error(f"{sldasm.name} not built -- run doit")
        return

    geom = _magnifier_minimum_pose_geometry()
    r_min = geom["r_min_mm"]
    clamp_x_min = geom["clamp_x_min_mm"]
    delta_x = geom["delta_x_mm"]
    hook_min = geom["hook_min_mm"]
    end_min = geom["end_min_mm"]
    wire_len_min = geom["wire_len_mm"]
    d_theta_deg = geom["d_theta_deg"]
    wire_half_mm = geom["wire_half_mm"]
    rock_neg_deg = geom["rock_neg_deg"]
    rock_pos_deg = geom["rock_pos_deg"]
    expected_wheel_span = geom["expected_wheel_span_deg"]
    axis_xy = (_mag.WHEEL_X, _mag.WHEEL_BAR_Y)
    r_expect = _wire.DRUM_DIA / 2.0 + _wire.WIRE_DIA / 2.0 + _wire.CLEARANCE

    log(
        f"--- min-pose: {name} at r_min={r_min:.3f} mm (clamp x={clamp_x_min:.3f}, "
        f"wire_len={wire_len_min:.3f}, stroke={rock_neg_deg:+.3f}..{rock_pos_deg:+.3f} deg "
        f"for +-{geom['pen_half_mm']:g} mm pen) ---"
    )

    with _telemetry.span("verify.min_pose", name=name, r_min_mm=round(r_min, 3)):
        adapter._attempt(lambda: adapter.swApp.CloseAllDocuments(True), default=None)
        try:
            with _telemetry.span("verify.open", name=name):
                check(f"open {name}", adapter.open_model(str(sldasm)))
                configs = check("list configurations", adapter.list_configurations())
                if REST in (configs or []) and active_configuration_name(adapter) != REST:
                    check(f"activate {REST}", adapter.set_active_configuration(REST))

            with _telemetry.span("verify.min_pose.repose", name=name):
                asm_model = adapter.currentModel
                wire_name = bind_component_selectors(asm_model, ("@LeverWire:1",))["@LeverWire:1"]

                all_comps = component_names(adapter)
                lever_name = next(
                    c for c in all_comps if _INSTANCE_SUFFIX.sub("", c) == "mg-magnifying-lever"
                )
                clamp_name = next(
                    c for c in all_comps if _INSTANCE_SUFFIX.sub("", c) == "mg-magnifying-clamp"
                )
                vrod_name = next(
                    c
                    for c in all_comps
                    if _INSTANCE_SUFFIX.sub("", c) == "mg-magnifying-vertical-rod"
                )
                fixture_name = next(
                    c for c in all_comps if _INSTANCE_SUFFIX.sub("", c) == "mg-output-fixture"
                )
                wheel_name = next(
                    c for c in all_comps if _INSTANCE_SUFFIX.sub("", c) == "mg-magnifying-wheel"
                )
                drum_name = next(
                    c for c in all_comps if _INSTANCE_SUFFIX.sub("", c) == "mg-wheel-drum"
                )
                bracket_name = next(
                    c
                    for c in all_comps
                    if _INSTANCE_SUFFIX.sub("", c) == "mg-magnifying-bracket"
                )
                thumb_screws = sorted(
                    c for c in all_comps if _INSTANCE_SUFFIX.sub("", c) == "sh-vn-thumb-screw"
                )
                clamp_group = [clamp_name, vrod_name, fixture_name, *thumb_screws]

                # Identify the clamp-to-lever lock mate and the 3 wire mates by their
                # referenced components rather than SolidWorks' auto-numbered names.
                clamp_lever_locks: list[str] = []
                wire_mates: list[str] = []
                for feat in _mate_group_subfeatures(adapter):
                    feat_name = str(_read_member(feat, "Name") or "")
                    owners = _mate_owners(adapter, feat)
                    if owners == {clamp_name, lever_name}:
                        clamp_lever_locks.append(feat_name)
                    if wire_name in owners:
                        wire_mates.append(feat_name)

                if len(clamp_lever_locks) != 1 or len(wire_mates) != 3:
                    report.failed.append(
                        (
                            f"min-pose:{name}:mate-discovery",
                            f"expected 1 clamp/lever lock and 3 wire mates, found "
                            f"locks={clamp_lever_locks}, wire_mates={wire_mates}",
                        )
                    )
                    return

                origins_before = {c: component_origin(adapter, c) for c in clamp_group}

                # Detach clamp from lever and suppress wire mates while re-posing.
                check(
                    f"delete {clamp_lever_locks[0]}",
                    adapter.delete_mate(MateRefParameters(name=clamp_lever_locks[0])),
                )
                for mate_name in wire_mates:
                    check(
                        f"suppress {mate_name}",
                        adapter.suppress_mate(
                            SuppressMateParameters(name=mate_name, suppress=True)
                        ),
                    )

                # Slide the clamp (carrying its lock-mated thumb screw, vertical rod,
                # output fixture and fixture screw) to r_min and re-lock to the lever.
                check(
                    f"move {clamp_name} by dx={delta_x:.3f}",
                    adapter.move_component(
                        MoveComponentParameters(
                            name=clamp_name, position=[delta_x, 0.0, 0.0], relative=True
                        )
                    ),
                )
                _rebuild(adapter)
                lock_mate(
                    adapter,
                    named_ref(f"Front Plane@{clamp_name}", "PLANE"),
                    named_ref(f"Front Plane@{lever_name}", "PLANE"),
                    label="min-pose clamp locked to lever",
                )

                # Update the in-memory wire length on sh-vn-music-wire.SLDPRT (never saved).
                asm_iface = _early_bound(asm_model, "IAssemblyDoc")
                wire_comp = _early_bound(asm_iface.GetComponentByName(wire_name), "IComponent2")
                wire_doc = wire_comp.GetModelDoc2()
                if wire_doc is None:
                    raise RuntimeError(f"wire part document not loaded for {wire_name!r}")
                wire_path = str(_read_member(wire_doc, "GetPathName") or "")
                if not wire_path:
                    raise RuntimeError(f"wire part path unavailable for {wire_name!r}")
                check(f"open {wire_name} part", adapter.open_model(wire_path))
                check(
                    f"set WireLength={wire_len_min:.6f}mm",
                    adapter.set_global_variable(
                        SetGlobalVariableParameters(
                            name="WireLength",
                            expression=f"{wire_len_min:.6f}mm",
                            configuration=_wire.CONFIGURATION,
                        )
                    ),
                )
                adapter._attempt(lambda: adapter.currentModel.ForceRebuild3(False), default=None)
                wire_hook_local = _read_part_ref_point_mm(adapter.currentModel, "HookPoint")
                if abs(wire_hook_local[1] - wire_len_min) > _MIN_POSE_WIRE_LEN_TOL_MM:
                    raise RuntimeError(
                        f"wire HookPoint Y={wire_hook_local[1]:.4f} mm != target "
                        f"{wire_len_min:.4f} mm after in-memory WireLength edit"
                    )
                asm_model = _activate_document(adapter, asm_model, name)

                # Rotate the wheel (+ lock-mated drum) and wire to the minimum-pose
                # tangency azimuth, move the wire origin to end_min, restore its mates,
                # and transiently pin wire_swing (hub-end Z to DRUM_END_Z) so the solver
                # cannot tilt the wire out of the brass drum lane during the stroke.
                check(
                    f"rotate {wheel_name} by {d_theta_deg:+.4f} deg",
                    adapter.rotate_component(
                        RotateComponentParameters(
                            name=wheel_name,
                            angle=d_theta_deg,
                            axis_vector=[0.0, 0.0, 1.0],
                            axis_point=[_mag.WHEEL_X, _mag.WHEEL_BAR_Y, 0.0],
                            mode="exact",
                        )
                    ),
                )
                check(
                    f"rotate {wire_name} by {d_theta_deg:+.4f} deg",
                    adapter.rotate_component(
                        RotateComponentParameters(
                            name=wire_name,
                            angle=d_theta_deg,
                            axis_vector=[0.0, 0.0, 1.0],
                            axis_point=list(_wire.WIRE_END),
                            mode="exact",
                        )
                    ),
                )
                check(
                    f"move {wire_name} to end_min",
                    adapter.move_component(
                        MoveComponentParameters(
                            name=wire_name, position=list(end_min), relative=False
                        )
                    ),
                )
                for mate_name in wire_mates:
                    check(
                        f"unsuppress {mate_name}",
                        adapter.suppress_mate(
                            SuppressMateParameters(name=mate_name, suppress=False)
                        ),
                    )
                _rebuild(adapter)
                distance_driver(
                    adapter,
                    component_named_ref(wire_name, "HubPoint", "POINT"),
                    named_ref("Front Plane", "PLANE"),
                    end_min[2],
                    label="min-pose lever-wire hub depth",
                    verify=(wire_name, list(end_min)),
                    flip=end_min[2] < 0.0,
                )
                _rebuild(adapter)

                # Verify every clamp-group component shifted rigidly to r_min and that
                # the output fixture's HookAnchorPoint sits on hook_min.
                station_errors: list[str] = []
                for comp in clamp_group:
                    before = origins_before[comp]
                    after = component_origin(adapter, comp)
                    expected = [before[0] + delta_x, before[1], before[2]]
                    err = math.dist(after, expected)
                    if err > _MIN_POSE_STATION_TOL_MM:
                        station_errors.append(
                            f"{comp} at {after} != expected {expected} (err {err:.4f} mm)"
                        )
                clamp_x_actual = component_origin(adapter, clamp_name)[0]
                if abs(clamp_x_actual - clamp_x_min) > _MIN_POSE_STATION_TOL_MM:
                    station_errors.append(
                        f"{clamp_name} X={clamp_x_actual:.4f} != {clamp_x_min:.4f} mm"
                    )
                hook_actual = world_point(adapter, fixture_name, list(HOOK_LOCAL))
                hook_err = math.dist(hook_actual, hook_min)
                if hook_err > _MIN_POSE_STATION_TOL_MM:
                    station_errors.append(
                        f"fixture hook {hook_actual} != {hook_min} (err {hook_err:.4f} mm)"
                    )

            report.gate(
                f"min-pose:{name}:clamp-station",
                lambda: _expect(
                    not station_errors,
                    "minimum-pose placement mismatch: " + "; ".join(station_errors),
                ),
            )

            def _xform(comp: str) -> tuple[list[list[float]], list[float]]:
                a = component_transform(adapter, comp)
                rows = [list(a[0:3]), list(a[3:6]), list(a[6:9])]
                pos = [v * 1000.0 for v in a[9:12]]
                return rows, pos

            def _wheel_deg() -> float:
                rows, _ = _xform(wheel_name)
                return math.degrees(math.atan2(rows[0][1], rows[0][0]))

            def _wire_state() -> tuple[float, float, list[float], list[float]]:
                rows, pos = _xform(wire_name)
                u = rows[1]
                n = [u[1], -u[0], 0.0]
                n_len = math.hypot(n[0], n[1])
                w = [pos[0] - axis_xy[0], pos[1] - axis_xy[1]]
                d_axis = abs(w[0] * n[0] + w[1] * n[1]) / n_len
                hook = [p + wire_len_min * ui for p, ui in zip(pos, u)]
                frows, fpos = _xform(fixture_name)
                anchor = [
                    fpos[k]
                    + HOOK_LOCAL[0] * frows[0][k]
                    + HOOK_LOCAL[1] * frows[1][k]
                    + HOOK_LOCAL[2] * frows[2][k]
                    for k in range(3)
                ]
                return d_axis, math.dist(hook, anchor), pos, anchor

            def _log_clearances(pose_label: str) -> dict[str, float]:
                pairs = [
                    ("clamp-bracket", clamp_name, bracket_name),
                    ("wire-fixture", wire_name, fixture_name),
                    ("wire-drum", wire_name, drum_name),
                    ("wire-wheel", wire_name, wheel_name),
                    ("vrod-bracket", vrod_name, bracket_name),
                    ("fixture-wheel", fixture_name, wheel_name),
                ]
                if len(thumb_screws) >= 2:
                    pairs.append(("wire-fixture-screw", wire_name, thumb_screws[-1]))
                measured: dict[str, float] = {}
                for label, comp_a, comp_b in pairs:
                    dist = _closest_distance_mm(adapter, comp_a, comp_b)
                    if dist is not None:
                        measured[label] = dist
                if measured:
                    summary = ", ".join(f"{k}={v:.3f}mm" for k, v in measured.items())
                    _telemetry.info(f"min-pose clearances [{pose_label}]: {summary}")
                return measured

            health_faults: list[str] = []
            interferences: list[tuple[str, str]] = []

            def _check_pose(pose_label: str) -> None:
                faults = [
                    f"{feat} [{code}]"
                    for feat, code, warning in whats_wrong(adapter, asm_model)
                    if not warning
                ]
                if faults:
                    health_faults.append(f"{pose_label}: {', '.join(faults)}")
                _log_clearances(pose_label)
                try:
                    check_no_interference(adapter, allowed_pairs=_allowed_pairs(name))
                except Exception as exc:  # noqa: BLE001 (collect, gate below)
                    interferences.append((pose_label, str(exc)))

            with _telemetry.span("verify.min_pose.sweep", name=name):
                # Author a 90 deg angle driver (Top Plane@lever vs Right Plane) so the
                # lever sweeps in both directions without crossing a 0 deg branch flip.
                rock_mate = angle_driver(
                    adapter,
                    named_ref(f"Top Plane@{lever_name}", "PLANE"),
                    named_ref("Right Plane", "PLANE"),
                    90.0,
                    label="min-pose lever rock driver",
                    verify=None,
                )
                rock_mate_name = (
                    rock_mate["name"] if isinstance(rock_mate, dict) else str(rock_mate)
                )
                param = adapter._attempt(
                    lambda: asm_model.Parameter(f"D1@{rock_mate_name}"), default=None
                )
                if param is None:
                    report.failed.append(
                        (f"min-pose:{name}:driver", f"cannot read D1@{rock_mate_name}")
                    )
                    return
                rest_rad = float(_read_member(param, "SystemValue"))

                def _set_lever(rad: float) -> None:
                    param.SystemValue = rad
                    _rebuild(adapter)

                _rebuild(adapter)
                wheel0 = _wheel_deg()
                axis0, hook0, wire_pos0, _ = _wire_state()
                worst_axis = abs(axis0 - r_expect)
                worst_hook = hook0
                worst_hub_z = abs(wire_pos0[2] - end_min[2])
                _telemetry.info(
                    f"min-pose rest: wire-axis d={axis0:7.4f} (want {r_expect:g})  "
                    f"hook res={hook0:.4f}  hub-z={wire_pos0[2]:.4f} "
                    f"(want {end_min[2]:.4f}, err={worst_hub_z:.4f})"
                )

                _check_pose("rest(0.00deg)")

                wheel_deltas: list[float] = [0.0]
                extreme_wire_travels: list[float] = []
                ccw_sign = 1.0

                def _step_and_record(
                    delta_deg: float, *, is_extreme: bool, detect_sign: bool = False
                ) -> float:
                    nonlocal worst_axis, worst_hook, worst_hub_z, ccw_sign
                    _set_lever(rest_rad + math.radians(delta_deg))
                    d_axis, d_hook, wire_pos, anchor = _wire_state()
                    if detect_sign:
                        ccw_sign = 1.0 if anchor[1] >= hook_min[1] else -1.0
                    rock_ccw = ccw_sign * delta_deg
                    w_delta = _signed_angle_delta_deg(_wheel_deg(), wheel0)
                    hub_z_err = abs(wire_pos[2] - end_min[2])
                    wire_travel = (
                        math.dist(anchor, _wire.tangent_end(anchor[0], anchor[1]))
                        - wire_len_min
                    )
                    pen_travel = wire_travel * _wheel.WIRE_RATIO
                    wheel_deltas.append(w_delta)
                    worst_axis = max(worst_axis, abs(d_axis - r_expect))
                    worst_hook = max(worst_hook, d_hook)
                    worst_hub_z = max(worst_hub_z, hub_z_err)
                    emit = (
                        _telemetry.success
                        if abs(d_axis - r_expect) <= _CHAIN_AXIS_TOL_MM
                        and d_hook <= _CHAIN_HOOK_TOL_MM
                        and hub_z_err <= _MIN_POSE_HUB_Z_TOL_MM
                        else _telemetry.error
                    )
                    emit(
                        f"min-pose lever {rock_ccw:+6.3f} deg (d1 {delta_deg:+6.3f})  "
                        f"pen {pen_travel:+7.3f} mm  wheel {w_delta:+8.3f} deg  "
                        f"wire-axis d={d_axis:7.4f} (want {r_expect:g})  "
                        f"hook res={d_hook:.4f}  hub-z err={hub_z_err:.4f}"
                    )
                    if is_extreme:
                        extreme_wire_travels.append(wire_travel)
                        _check_pose(f"rock({rock_ccw:+.2f}deg)")
                    return ccw_sign

                # Step outward and back through intermediate half-steps so every
                # solver rebuild takes a small uniform step (no full-stroke return
                # jump). The first half-step also detects the 90 deg angle mate's
                # sign so the asymmetric nonlinear rock angles always drive their
                # intended negative and positive +-25 mm stroke extremes.
                probe_delta = rock_pos_deg / 2.0
                detected_sign = _step_and_record(
                    probe_delta, is_extreme=False, detect_sign=True
                )
                if detected_sign > 0.0:
                    remaining_steps = (
                        (rock_pos_deg, True),
                        (rock_pos_deg / 2.0, False),
                        (0.0, False),
                        (rock_neg_deg / 2.0, False),
                        (rock_neg_deg, True),
                        (rock_neg_deg / 2.0, False),
                        (0.0, False),
                    )
                else:
                    remaining_steps = (
                        (-rock_neg_deg, True),
                        (-rock_neg_deg / 2.0, False),
                        (0.0, False),
                        (-rock_pos_deg / 2.0, False),
                        (-rock_pos_deg, True),
                        (-rock_pos_deg / 2.0, False),
                        (0.0, False),
                    )
                for delta_deg, is_extreme in remaining_steps:
                    _step_and_record(delta_deg, is_extreme=is_extreme)

                wheel_min_delta = min(wheel_deltas)
                wheel_max_delta = max(wheel_deltas)
                wheel_span = wheel_max_delta - wheel_min_delta

                wheel_back = abs(_signed_angle_delta_deg(_wheel_deg(), wheel0))
                _, _, wire_back_pos, _ = _wire_state()
                wire_back = math.dist(wire_back_pos, wire_pos0)

            report.gate(
                f"min-pose:{name}:model-healthy",
                lambda: _expect(
                    not health_faults,
                    "mate/rebuild faults at minimum pose: " + "; ".join(health_faults),
                ),
            )
            report.gate(
                f"min-pose:{name}:interference-free",
                lambda: _expect(
                    not interferences,
                    f"interference at minimum pose (r_min={r_min:.3f} mm): {interferences}",
                ),
            )
            report.gate(
                f"min-pose:{name}:wire-rides-hub",
                lambda: _expect(
                    worst_axis <= _CHAIN_AXIS_TOL_MM
                    and worst_hub_z <= _MIN_POSE_HUB_Z_TOL_MM,
                    f"wire strays off hub tangency/drum lane over minimum-pose stroke: "
                    f"radial err {worst_axis:.4f} mm (tol {_CHAIN_AXIS_TOL_MM}), "
                    f"hub-end Z err {worst_hub_z:.4f} mm from {end_min[2]:.4f} mm "
                    f"(tol {_MIN_POSE_HUB_Z_TOL_MM})",
                ),
            )
            report.gate(
                f"min-pose:{name}:hook-ball-holds",
                lambda: _expect(
                    worst_hook <= _CHAIN_HOOK_TOL_MM,
                    f"hook ball residual {worst_hook:.3f} mm at minimum pose (> {_CHAIN_HOOK_TOL_MM})",
                ),
            )
            stroke_reached = (
                len(extreme_wire_travels) == 2
                and min(extreme_wire_travels) <= -wire_half_mm + _MIN_POSE_STROKE_TOL_MM
                and max(extreme_wire_travels) >= wire_half_mm - _MIN_POSE_STROKE_TOL_MM
            )
            report.gate(
                f"min-pose:{name}:coupling-alive",
                lambda: _expect(
                    stroke_reached
                    and wheel_min_delta < -expected_wheel_span / 4.0
                    and wheel_max_delta > expected_wheel_span / 4.0
                    and abs(wheel_span - expected_wheel_span) <= _MIN_POSE_WHEEL_SPAN_TOL_DEG,
                    f"wheel span {wheel_span:.2f} deg ({wheel_min_delta:+.2f}..{wheel_max_delta:+.2f}), "
                    f"wire travels {[round(t, 3) for t in extreme_wire_travels]} mm "
                    f"(want +-{wire_half_mm:.3f} mm) over {rock_neg_deg:+.2f}..{rock_pos_deg:+.2f} deg "
                    f"rock at r_min={r_min:.3f} mm != expected {expected_wheel_span:.2f} "
                    f"+/-{_MIN_POSE_WHEEL_SPAN_TOL_DEG:.1f} deg",
                ),
            )
            report.gate(
                f"min-pose:{name}:restores-to-rest",
                lambda: _expect(
                    wheel_back <= _CHAIN_REST_TOL and wire_back <= _CHAIN_REST_TOL,
                    f"minimum-pose rest drift after sweep: wheel {wheel_back:.4f} deg, "
                    f"wire {wire_back:.4f} mm (> {_CHAIN_REST_TOL})",
                ),
            )
        finally:
            with _telemetry.span("verify.min_pose.discard", name=name):
                _seat_session.discard_open_documents(adapter)
                adapter.currentModel = None


def verify_truth(report: Report) -> None:
    """Analytic self-check of the synthesis math (no SolidWorks).

    Proves ``truth_model`` is a correct band-limited Fourier synthesiser before
    any geometry is asked to reproduce it: harmonics are 1..20, the square-wave
    preset is the right odd-harmonic set and is antisymmetric, the fundamental
    is a pure scaled cosine, and a zero coefficient vector gives a flat pen.
    """
    js = truth_model.harmonics()
    report.gate(
        "truth:harmonics-1..20",
        lambda: _expect(sorted(js) == list(range(1, 21)), f"harmonics={sorted(js)}"),
    )
    sq = truth_model.coefficients("square")
    report.gate(
        "truth:square-odd-only",
        lambda: _expect(
            all((a != 0) == (j % 2 == 1) for a, j in zip(sq, js)),
            "square preset must populate exactly the odd harmonics",
        ),
    )

    def _antisymmetric() -> None:
        # f(x) = Σ (1/j) cos(j x), odd j -> f(x + π) == -f(x) for a square partial set.
        for i in range(1, 12):
            x = i * math.pi / 12.0
            a, b = truth_model.pen_y(x, sq), truth_model.pen_y(x + math.pi, sq)
            _expect(
                abs(a + b) < 1e-9,
                f"square not antisymmetric at x={x:.3f}: {a:+.4f} vs {b:+.4f}",
            )

    report.gate("truth:square-antisymmetric", _antisymmetric)

    def _fundamental() -> None:
        fund = truth_model.coefficients("fundamental")
        mag = truth_model.magnify()
        for i in range(13):
            x = i * truth_model.TWO_PI / 13.0
            _expect(
                abs(truth_model.pen_y(x, fund) - mag * math.cos(x)) < 1e-9,
                f"fundamental != magnify·cos at x={x:.3f}",
            )

    report.gate("truth:fundamental-pure-cosine", _fundamental)
    report.gate(
        "truth:zeros-flat-pen",
        lambda: _expect(
            all(
                y == 0.0
                for _, y in truth_model.pen_curve(truth_model.coefficients("zeros"))
            ),
            "zero coefficients must give a flat (zero) pen trace",
        ),
    )

    def _single_channel_term() -> None:
        # The output proof, per channel: setting only a_k=1 must make the pen trace
        # the single term magnify·cos(j_k·x + φ_k), the geometry's per-channel
        # sinusoid that Basic Motion is later asked to reproduce (handoff §10).
        mag, js, ph = (
            truth_model.magnify(),
            truth_model.harmonics(),
            truth_model.phases_rad(),
        )
        for k in range(len(js)):
            e_k = [1.0 if i == k else 0.0 for i in range(len(js))]
            for i in range(7):
                x = i * truth_model.TWO_PI / 7.0
                want = mag * math.cos(js[k] * x + ph[k])
                got = truth_model.pen_y(x, e_k)
                _expect(
                    abs(got - want) < 1e-9,
                    f"channel {k} (j={js[k]}) term wrong at x={x:.3f}: {got:+.4f} vs {want:+.4f}",
                )

    report.gate("truth:single-channel-term", _single_channel_term)

    def _superposition() -> None:
        # Summation linearity: the pen trace for an arbitrary coefficient vector
        # must equal the sum of per-channel traces (cad/docs/motion-policy.md).
        js = truth_model.harmonics()
        coeffs = truth_model.coefficients("sawtooth")
        for i in range(11):
            x = i * truth_model.TWO_PI / 11.0
            whole = truth_model.pen_y(x, coeffs)
            parts = sum(
                truth_model.pen_y(
                    x, [c if t == k else 0.0 for t, c in enumerate(coeffs)]
                )
                for k in range(len(js))
            )
            _expect(
                abs(whole - parts) < 1e-9,
                f"superposition broken at x={x:.3f}: whole {whole:+.5f} != Σ parts {parts:+.5f}",
            )

    report.gate("truth:superposition", _superposition)

    def _sawtooth_band_limited() -> None:
        # The textbook target vector (all harmonics 1/j) must populate every one of
        # the 20 representable harmonics, exercising the machine's full bandwidth.
        saw = truth_model.coefficients("sawtooth")
        _expect(
            all(a > 0 for a in saw) and len(saw) == 20,
            f"sawtooth must fill all 20 harmonics: {saw}",
        )

    report.gate("truth:sawtooth-band-limited", _sawtooth_band_limited)


def verify_spring_base(report: Report) -> None:
    """Verify supplier-length semantics and loaded stock mounting envelopes."""

    def _channel_mounts() -> None:
        import build_ch_channel_assembly as channel
        import ch_vn_channel_spring_installed_spec as spec
        import ch_vn_channel_spring_stock_geom as stock
        import spring_mount_geom as mounts

        stations = sorted(
            {
                0.0,
                float(_config.machine("amplitude", "max_travel_mm")),
                *_config.amplitudes(),
            }
        )
        for station in stations:
            pose = mounts.channel_pose(station)
            length = spec.INSTALLED_LENGTH_MM if station == 0.0 else pose.length_mm
            ends = stock.end_centers_mm(length)
            for local, expected in zip(
                ends, (pose.lower_eye_xy, pose.upper_eye_xy), strict=True
            ):
                actual = tuple(
                    pose.centre_xy[k] + local[0] * pose.axis_xy[k] for k in range(2)
                )
                _expect(
                    math.dist(actual, expected) < 1e-6,
                    f"stock channel spring end misses its loaded seat at station {station:g}",
                )
            channel._assert_spring_mount(pose, station, state="catalog_seed")
            _expect(
                mounts.channel_force_n(length) <= spec.MAXIMUM_LOAD_N,
                f"stock channel spring exceeds catalog load at station {station:g}",
            )

    def _counter_mount() -> None:
        import build_sm_summing_assembly as summing
        import spring_mount_geom as mounts
        from _counter_spring_hang import assert_counter_spring_top_hang

        pose = mounts.COUNTER_REFERENCE_POSE
        summing._assert_counter_spring_hang(pose)
        assert_counter_spring_top_hang(pose, mounts.GOOSENECK_ORIGIN_Y)

    report.gate("spring:stock-channel-mounts", _channel_mounts)
    report.gate("spring:stock-counter-mount", _counter_mount)


def verify_base_footprint(report: Report) -> None:
    """Keep fixed hardware and swing-platform support on the base top plate.

    This is the gate class the 2026-07-02 slab regression slipped through: the
    crank pedestal was re-placed with over half its foot past the base edge and
    all 48 gates stayed green -- nothing asserted "a mount bolted to the base
    stands ON the base". Interference can't see it (air interferes with
    nothing) and the DOF/health gates don't know where the base ends. Extend
    the mount list when a new base-standing component joins the drive train
    (frame components live in build_frame_assembly and centre themselves on the
    base datums, so they are not swept here).
    """

    def _mounts_on_plate() -> None:
        import build_dt_arbor_pedestal as arbor_post
        import dt_vn_cone_pivot_screw_spec as pscrew
        import dt_cone_swing_platform_geometry as platform
        import build_dt_drive_train_assembly as train
        import fr_harmonic_base_spec as base
        import dt_swing_stop_screw_spec as sscrew
        import dt_vn_cone_lock_knob_spec as knob

        half_len = base.TOP_LENGTH / 2.0
        front_z, rear_z = base.TOP_FRONT_Z, base.TOP_REAR_Z
        pv = train.cone_station(train.PIVOT_STATION)
        # (label, centre x, centre z, plan half-x, plan half-z); circular feet
        # use the radius both ways. Merged cone-pivot-post rides the plate and
        # is plate-contained at drive-train import, not base-swept here.
        mounts = (
            # U34c: each foot runs 28 outboard of its strap inner face, so
            # its plan centre is the band's mid-point, not the part origin.
            (
                "arbor-pedestal south",
                train.X_DRUM,
                sum(train.ARBOR_PED_SOUTH_Z_BAND) / 2.0,
                arbor_post.FOOT_WIDTH / 2.0,
                arbor_post.FOOT_DEPTH / 2.0,
            ),
            (
                "arbor-pedestal north",
                train.X_DRUM,
                sum(train.ARBOR_PED_NORTH_Z_BAND) / 2.0,
                arbor_post.FOOT_WIDTH / 2.0,
                arbor_post.FOOT_DEPTH / 2.0,
            ),
            # base-bolted statics; head/washer is each one's widest plan extent
            (
                "dt-vn-cone-lock-knob",
                train.KNOB_X,
                train.KNOB_Z,
                knob.HEAD_DIA / 2.0,
                knob.HEAD_DIA / 2.0,
            ),
            (
                "dt-vn-cone-pivot-screw",
                pv[0],
                pv[2],
                pscrew.HEAD_DIA / 2.0,
                pscrew.HEAD_DIA / 2.0,
            ),
            (
                "@SwingStopScrew:1",
                train.STOP_X,
                train.STOP_Z,
                sscrew.HEAD_DIA / 2.0,
                sscrew.HEAD_DIA / 2.0,
            ),
        )
        for label, cx, cz, hx, hz in mounts:
            _expect(
                abs(cx) + hx <= half_len + 1e-9
                and cz - hz >= front_z - 1e-9
                and cz + hz <= rear_z + 1e-9,
                f"{label} foot hangs off the base top plate: plan centre "
                f"({cx:.2f}, {cz:.2f}) half-extents ({hx:.2f}, {hz:.2f}) vs "
                f"plate x +-{half_len:.2f}, z {front_z:.2f}..{rear_z:.2f}",
            )
        # Cone swing platform lies flat on the base rotated by the cone incline
        # about its pivot: local +x tips west at engaged pose (west flare holds
        # the open-ended lock notch). Sharp-corner sweep is conservative (fillets
        # stay inside); sweep every corner at engaged and disengaged poses
        # (train.DISENGAGE_DEG, ch30 +35.415-mm post station) inside the base pad.
        # Post and tip-block plate containment is checked at drive-train import.
        for label, station in (
            ("pivot-post load centre", train.POST_STATION),
            ("tip-block load centre", train.TIP_BLOCK_STATION),
        ):
            centre = train.cone_station(station)
            _expect(
                abs(centre[0]) <= half_len + 1e-9
                and front_z - 1e-9 <= centre[2] <= rear_z + 1e-9,
                f"{label} ({centre[0]:.2f}, {centre[2]:.2f}) lies outside "
                f"the base top plate (x +-{half_len:.2f}, "
                f"z {front_z:.2f}..{rear_z:.2f})",
            )
        corners_local = (
            # The NW corner stands at WEST_HALF_N, the NE at HALF_WIDTH_N.
            ("plate", platform.WEST_HALF_N, platform.NORTH_OVERHANG),
            ("plate", -platform.HALF_WIDTH_N, platform.NORTH_OVERHANG),
            (
                "plate",
                -platform.EAST_HALF_S,
                platform.NORTH_OVERHANG - platform.PLATE_LEN,
            ),
            (
                "plate",
                platform.WEST_HALF_S,
                platform.NORTH_OVERHANG - platform.PLATE_LEN,
            ),
        )
        poses = (
            ("engaged", math.radians(train.INCLINE_DEG)),
            ("disengaged", math.radians(train.INCLINE_DEG + train.DISENGAGE_DEG)),
        )
        for pose, ang in poses:
            cos_a, sin_a = math.cos(ang), math.sin(ang)
            # Ry(+ang) plate->machine plan map (the engaged-pose case is
            # train._plate_local_to_machine): local +x -> (+cos, -sin).
            for part, lx, lz in corners_local:
                cx = pv[0] + lx * cos_a + lz * sin_a
                cz = pv[2] - lx * sin_a + lz * cos_a
                _expect(
                    abs(cx) <= half_len + 1e-9
                    and front_z - 1e-9 <= cz <= rear_z + 1e-9,
                    f"cone-swing-platform {part} corner ({cx:.2f}, {cz:.2f}) "
                    f"exceeds the base top plate (x +-{half_len:.2f}, "
                    f"z {front_z:.2f}..{rear_z:.2f}) at the {pose} pose",
                )

    report.gate("footprint:drive-train-mounts-on-base", _mounts_on_plate)


def _expect(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def _num(pattern: str, text: str) -> float:
    """First regex group in ``text`` as a float (raises if the cell changed shape)."""
    m = re.search(pattern, text)
    if not m:
        raise RuntimeError(f"no {pattern!r} in dimension cell {text!r}")
    return float(m.group(1))


def verify_config_vs_dimensions(report: Report) -> None:
    """Cross-check the build config against the cited DIMENSIONS rows (no SolidWorks).

    This is the drift gate that a prose-only DIMENSIONS.md cannot give: the
    numbers the scripts actually build with (machine.yaml / channels.yaml) must
    equal the numbers the research record cites. Each check locates the row by
    chapter + dimension name and parses its value cell, so an edit to either side
    that breaks the agreement fails here.
    """
    doc = gen_dimensions.load_doc()

    def _check(
        label: str, heading: str, dim: str, fn: Callable[[list[str]], None]
    ) -> None:
        def run() -> None:
            row = gen_dimensions.find_row(doc, heading, dim)
            if row is None:
                raise RuntimeError(f"dimension row not found: {heading} / {dim}")
            fn(row)

        report.gate(label, run)

    _check(
        "dims:cone-DP",
        "Chapter 12",
        "Diametral pitch",
        lambda r: _expect(
            _num(r"DP\s*(\d+(?:\.\d+)?)", r[1])
            == _config.machine("gear_train", "diametral_pitch"),
            f"cone DP: dims {r[1]!r} != machine.yaml {_config.machine('gear_train', 'diametral_pitch')}",
        ),
    )
    _check(
        "dims:cylinder-teeth",
        "Chapter 13",
        "Tooth count",
        lambda r: _expect(
            _num(r"(\d+)", r[1]) == _config.machine("gear_train", "cylinder_teeth"),
            f"cylinder teeth: dims {r[1]!r} != machine.yaml",
        ),
    )
    _check(
        "dims:pinion-teeth",
        "Chapter 25",
        "Tooth count",
        lambda r: _expect(
            _num(r"(\d+)", r[1]) == _config.machine("alignment_pinion", "teeth"),
            f"alignment-pinion teeth: dims {r[1]!r} != machine.yaml",
        ),
    )
    _check(
        "dims:crank-reduction",
        "Chapter 12",
        "Crank→cone reduction",
        lambda r: _expect(
            _num(r"(\d+):1", r[1]) == _crank_reduction(),
            f"crank reduction: dims {r[1]!r} != crank_drive_ratio {_config.machine('gear_train', 'crank_drive_ratio')}",
        ),
    )
    _check(
        "dims:cone-teeth-series",
        "Chapter 12",
        "Tooth counts",
        lambda r: _expect(
            "120" in r[1] and "step 6" in r[1] and _cone_series_ok(),
            f"cone tooth series: dims {r[1]!r} != channels.yaml 120-6*index",
        ),
    )
    _check(
        "dims:cone-incline",
        "Chapter 13",
        "Cone plan incline",
        lambda r: _expect(
            abs(
                _num(r"(\d+\.\d+)", r[1])
                - _config.machine("cone_incline", "derived_incline_deg")
            )
            < 1e-3,
            f"cone incline: dims {r[1]!r} != machine.yaml {_config.machine('cone_incline', 'derived_incline_deg')}",
        ),
    )
    _check(
        "dims:magnify",
        "Chapter 20",
        "Magnification",
        lambda r: _expect(
            _num(r"(\d+)×", r[1]) == _config.machine("output", "magnify_factor"),
            f"magnify: dims {r[1]!r} != output.magnify_factor",
        ),
    )


def _crank_reduction() -> float:
    num, den = _config.machine("gear_train", "crank_drive_ratio")
    return max(num, den) / min(num, den)


def _cone_series_ok() -> bool:
    fund = int(_config.machine("gear_train", "fundamental_cone_teeth"))
    return all(ch["cone_teeth"] == fund - 6 * ch["index"] for ch in _config.channels())


def _declared_part_names() -> set[str]:
    """Every ``PART_NAME = "..."`` declared by a machine part build script.

    This is the set of parts the build actually saves -- the ground truth the
    registry is audited against. Scanning the source (not ``cad/out``) keeps the
    audit runnable with no SolidWorks and no prior build. The script set is
    ``_buildgraph.part_scripts()`` -- the same canonical part-script list the
    DAG uses, so assemblies, post-hooks and off-graph standalone repros
    (``NON_PART_SCRIPTS``) are excluded here exactly as they are from the graph.
    """
    from _buildgraph import part_scripts

    names: set[str] = set()
    for script in part_scripts():
        names.update(_PART_NAME_RE.findall(script.read_text(encoding="utf-8")))
    return names


def _audit_rows() -> tuple[list[dict[str, str]], dict[str, list[str]]]:
    """Build the per-part audit rows plus the cross-cut problem buckets.

    A row is emitted for the union of declared build parts and registry parts,
    so drift in either direction is visible in the CSV. ``problems`` collects the
    hard-fail sets the gates assert on (missing required field, unregistered
    build, orphan registry entry, dangling class reference).
    """
    declared = _declared_part_names()
    registry = _config.parts()
    tol = _config._doc("tolerances")
    tol_classes = set(tol.get("general", {}))
    fit_classes = set(tol.get("fits", {}))

    problems: dict[str, list[str]] = {
        "missing_field": [],
        "unregistered_build": [],
        "orphan_registry": [],
        "bad_tolerance_class": [],
        "bad_fit_class": [],
    }
    rows: list[dict[str, str]] = []
    for part in sorted(declared | set(registry)):
        issues: list[str] = []
        rec = registry.get(part)
        if rec is None:
            issues.append("not in parts.yaml registry")
            problems["unregistered_build"].append(part)
            rows.append(
                {
                    "part": part,
                    "status": "FAIL",
                    "issues": "; ".join(issues),
                    **{
                        c: ""
                        for c in _AUDIT_COLUMNS
                        if c not in ("part", "status", "issues")
                    },
                }
            )
            continue
        if part not in declared:
            issues.append("registry entry has no build_*.py PART_NAME")
            problems["orphan_registry"].append(part)
        merged = {**_config.parts().get(part, {}), **{k: rec[k] for k in rec}}
        confidence = merged.get(
            "confidence",
            _config._doc("parts").get("defaults", {}).get("confidence", ""),
        )
        for fieldname in _REQUIRED_PART_FIELDS:
            value = merged.get(fieldname)
            if value in (None, "", "None"):
                issues.append(f"missing {fieldname}")
                problems["missing_field"].append(f"{part}.{fieldname}")
        tclass = merged.get("tolerance_class")
        if tclass and tclass not in tol_classes:
            issues.append(f"unknown tolerance_class {tclass!r}")
            problems["bad_tolerance_class"].append(f"{part}:{tclass}")
        fclass = merged.get("fit_class")
        if fclass and fclass not in fit_classes:
            issues.append(f"unknown fit_class {fclass!r}")
            problems["bad_fit_class"].append(f"{part}:{fclass}")
        rows.append(
            {
                "part": part,
                "number": str(merged.get("number", "")),
                "material": str(merged.get("material", "")),
                "tolerance_class": str(tclass or ""),
                "fit_class": str(fclass or ""),
                "process": str(merged.get("process", "")),
                "confidence": str(confidence or ""),
                "status": "FAIL" if issues else "OK",
                "issues": "; ".join(issues),
            }
        )
    return rows, problems


def verify_tolerance_audit(report: Report) -> None:
    """Tolerance / metadata audit (handoff §14.2 Gate E), emits a CSV report.

    Reconciles the parts.yaml registry against the parts the build scripts
    actually save, and asserts every part carries the custom-property fields
    (material / tolerance class / process) with class names that resolve in
    tolerances/. Writes ``cad/out/reports/tolerance_audit.csv`` whether or
    not the gates pass, so the artifact always reflects the current state.
    """
    rows, problems = _audit_rows()
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = REPORTS_DIR / "tolerance_audit.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=_AUDIT_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)  # type: ignore[arg-type]  # dict[str, str] is structurally compatible; DictWriter stubs use Literal key union
    n_fit = sum(1 for r in rows if r.get("fit_class"))
    _telemetry.debug(
        f"tolerance audit -> {csv_path} ({len(rows)} parts, {n_fit} with a fit class)"
    )

    report.gate(
        "audit:registry-matches-builds",
        lambda: _expect(
            not problems["unregistered_build"] and not problems["orphan_registry"],
            "registry/build drift -- "
            f"built but unregistered: {problems['unregistered_build'] or 'none'}; "
            f"registered but never built: {problems['orphan_registry'] or 'none'}",
        ),
    )
    report.gate(
        "audit:required-fields",
        lambda: _expect(
            not problems["missing_field"],
            f"parts missing required metadata: {problems['missing_field']}",
        ),
    )
    report.gate(
        "audit:class-refs-resolve",
        lambda: _expect(
            not problems["bad_tolerance_class"] and not problems["bad_fit_class"],
            "dangling class refs -- "
            f"tolerance_class: {problems['bad_tolerance_class'] or 'none'}; "
            f"fit_class: {problems['bad_fit_class'] or 'none'}",
        ),
    )


def verify_amplitude_preset(report: Report) -> None:
    """The amplitude-bar stations in channels.yaml obey the machine.yaml preset law.

    machine.yaml ``amplitude:`` declares the waveform the bars encode and the
    fundamental station; channels.yaml ``amplitude_mm`` is the per-channel a_j the
    geometry is actually built to. This gate asserts the two cannot drift: for the
    ``square`` preset a_j = fundamental_station_mm / harmonic_n on the ODD harmonics
    and 0 on the even ones, every station is within the seesaw travel, and the
    vector matches what truth_model synthesises from the same file (so the computed
    pen curve always equals the as-built bar stations).
    """
    preset = _config.machine("amplitude", "preset")
    fundamental = float(_config.machine("amplitude", "fundamental_station_mm"))
    max_travel = float(_config.machine("amplitude", "max_travel_mm"))
    rows = _config.channels()

    def _law() -> None:
        # `neutral` (TEMPORARY): every bar reset to its neutral position, a_j = 0.
        if preset == "neutral":
            for ch in rows:
                got = float(ch["amplitude_mm"])
                _expect(
                    abs(got) < 5e-4,
                    f"channel {ch['index']}: neutral preset requires amplitude_mm 0, got {got}",
                )
            return
        _expect(
            preset == "square",
            f"amplitude preset is {preset!r}, not 'square'/'neutral' (update this gate)",
        )
        for ch in rows:
            n = ch["harmonic_n"]
            want = fundamental / n if n % 2 == 1 else 0.0
            got = float(ch["amplitude_mm"])
            _expect(
                abs(got - want) < 5e-4,
                f"channel {ch['index']} (n={n}): amplitude_mm {got} != 80/n law {want:.4f}",
            )

    report.gate("amplitude:preset-law", _law)
    report.gate(
        "amplitude:within-travel",
        lambda: _expect(
            all(abs(float(ch["amplitude_mm"])) <= max_travel for ch in rows),
            f"a bar station exceeds the ±{max_travel} mm seesaw travel: "
            f"{[ch['amplitude_mm'] for ch in rows if abs(float(ch['amplitude_mm'])) > max_travel]}",
        ),
    )

    def _matches_truth() -> None:
        # truth_model.coefficients('config') reads the same amplitude_mm vector, so the
        # computed curve is guaranteed to be what the geometry is set to (F3 / handoff §10).
        a_yaml = _config.amplitudes()
        a_truth = truth_model.coefficients("config")
        _expect(
            a_yaml == a_truth,
            f"truth_model 'config' vector {a_truth} != channels.yaml {a_yaml}",
        )

    report.gate("amplitude:truth-reads-same-vector", _matches_truth)


def build(adapter: Any) -> dict[str, str]:
    """Entry for ``run_build``: dispatch to the requested suite(s)."""
    suite, names = _ARGS.suite, _ARGS.names
    report = Report()

    if suite == "soundness":
        for name in names:
            _verify_static_one(
                adapter, name, report, auto_repair=_ARGS.auto_repair
            )
    if suite == "kinematics":
        _verify_motion_one(adapter, report)
        _verify_live_chain_one(adapter, report)
        _verify_magnifier_minimum_pose(adapter, report)
        _verify_paper_feed_one(adapter, report)
    if suite == "math":
        verify_truth(report)
        verify_spring_base(report)
        verify_base_footprint(report)
    if suite == "config":
        verify_config_vs_dimensions(report)
        verify_tolerance_audit(report)
        verify_amplitude_preset(report)

    _print_summary(report)
    if report.failed:
        raise RuntimeError(f"{len(report.failed)} gate(s) failed")
    return {"verify": f"{len(report.passed)} gate(s) passed ({suite})"}


def _print_summary(report: Report) -> None:
    emit = _telemetry.success if not report.failed else _telemetry.error
    emit(f"VERIFY SUMMARY: {len(report.passed)} passed, {len(report.failed)} failed")
    for label, why in report.failed:
        _telemetry.error(f"FAIL {label}: {why}")


def _built_assemblies() -> list[str]:
    # Skip SolidWorks lock files (``~$<name>.SLDASM``), the transient temp file SW
    # creates while a doc is open; it is not a built assembly and won't open.
    return sorted(
        p.stem for p in OUT_SLDASM.glob("*.SLDASM") if not p.name.startswith("~$")
    )


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("names", nargs="*", help="assembly stem(s); default = all built")
    ap.add_argument(
        "--suite",
        default="soundness",
        choices=["soundness", "kinematics", "math", "config"],
    )
    ap.add_argument(
        "--auto-repair",
        action="store_true",
        help=(
            "opt in to AutoMateRepair for What's Wrong [48] cache/PID mate "
            "dangles; soundness only, saved locally only after every gate passes"
        ),
    )
    args = ap.parse_args()
    if args.auto_repair and args.suite != "soundness":
        ap.error("--auto-repair is valid only with --suite soundness")
    if not args.names:
        # math/config need no model; kinematics targets MOTION_OWNER (pen);
        # soundness defaults to all built (`doit build` is the safe aggregate
        # entry point; channel independence runs inside soundness on `channel`).
        if args.suite in ("math", "config"):
            args.names = []
        elif args.suite == "kinematics":
            args.names = [MOTION_OWNER]
        else:
            args.names = _built_assemblies()
    return args


if __name__ == "__main__":
    _ARGS = _parse_args()
    # Advertise the verify suite as this process's telemetry resource (Aspire
    # "resource" column); fallback-only so dodo's OTEL_SERVICE_NAME wins.
    _telemetry.set_service(f"verify-{_ARGS.suite}")
    if _ARGS.suite in ("math", "config"):
        # No SolidWorks needed: run directly without connecting.
        _report = Report()
        if _ARGS.suite == "math":
            verify_truth(_report)
            verify_spring_base(_report)
            verify_base_footprint(_report)
        else:
            verify_config_vs_dimensions(_report)
            verify_tolerance_audit(_report)
            verify_amplitude_preset(_report)
        _print_summary(_report)
        sys.exit(1 if _report.failed else 0)
    sys.exit(run_build(build))
