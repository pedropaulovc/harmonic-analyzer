"""Post one enrolled part's NC programs from its CAM recipe with headless FreeCAD.

``python cad/scripts/cam_nc.py <stem> [--out cad/out]``

1. Reads the part's exported feature bundle (``cad/out/features/<stem>/``:
   ``features.toml`` and the STEP it binds), ``cad/process/<stem>/plan.toml``
   and the shop directory ``cad/process/shop/`` (merged), and has the recipe
   (``cad/process/<stem>/cam.py``) derive every number it needs from them.
   A family plan's recipe posts for every part at once: it is given each
   part's features, its reading of the plan (``_process_plans.part_view``)
   and its STEP path, each as a dict by the part's id in the plan.
2. Writes that context, the recipe's path and its programs to a JSON job spec
   in a fresh staging directory and runs ``freecadcmd`` on
   ``_freecad_cam_runtime.py``. FreeCAD imports the STEP, builds one CAM Job
   per program section (one tool; a section per hand-set spindle speed) and
   posts each program through the PM-30MV machine definition
   (``pm-30mv.fcm``, FreeCAD's machine-based post) into the staging directory,
   joining sections at an operator comment and ``M0``.
3. Checks every posted file against the recipe's ``expectations`` (``_gcode``):
   depths, hole positions, slot cutter-centre bounds, pass positions, steps
   and directions, spindle speeds, no rapid below the stock top and no feed
   move above it. Writes rule T-grip's report (``grip_report``: each vise
   setup's cut air over the jaw tops and the owned parallel the rule picks,
   ``cnc.toml`` cnc.vise-grip) to ``grip.json`` in ``cad/out/nc/<stem>/``
   and a warning per setup that breaks it; a recipe with
   ``ENFORCE_GRIP = True`` fails on it, except on the setups its
   ``GRIP_WAIVERS`` (plan setup id to the argued reason) waives, and on a
   waiver whose setup keeps the rule. ``grip_census.py`` prints the same
   report for every stem from already-posted programs, without FreeCAD.
4. Moves the checked programs into ``cad/out/nc/<stem>/``, logs each
   program's cutting / air-at-feed / rapid minutes and writes them to
   ``cycle_times.json``, then writes ``manifest.json``: the HEAD source commit
   (recorded at post time, never a doit input), the SHA-256 of every input and
   output, the FreeCAD version and the post file FreeCAD loaded.
   freecadcmd's console output stays in ``freecadcmd.log`` beside them.
5. Reports the part those programs cut against its CAD (``_as_machined``):
   ``as_machined.json`` (and ``as_machined.png`` over the noise line) beside
   them. The report is no task output; a recipe in report mode
   (``AS_MACHINED_MODE``) never fails on it, one in gate mode does.
   ``HARMONIC_AS_MACHINED=skip`` skips a report-mode recipe's report.

Exit 0 only when every program posted and every check passed (and, for a
gate-mode recipe, its as-machined report found nothing). Any failure
removes every output and exits 1, so a stale or unchecked program is never
left beside a manifest; a feature bundle not built from this checkout's
geometry (``_features_provenance``, #3668) exits 2 before FreeCAD runs.
FreeCAD (26.3 or later) is ``$HARMONIC_FREECAD`` or the
newest discovered install; the task fails loud when there is none.
"""

from __future__ import annotations

import argparse
import dataclasses
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import tomllib
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import _as_machined
import _cam_fixtures
import _cam_programs
import _features_provenance
import _gcode
import _process_plans
import _shop_equipment
import _telemetry

FREECAD_ENV = "HARMONIC_FREECAD"
# The runtime writes its result (posted files, FreeCAD version, post file, or
# the traceback) to this file in the staging directory. Not a console line:
# FreeCAD 26.3 interleaves its own console output into the middle of lines.
RESULT_NAME = "freecad_result.json"
STAGING_DIR = ".staging"
# The base bar's nine programs build and post in about 20 s; a hung FreeCAD
# must not hold the task forever.
FREECAD_TIMEOUT_S = 900
# The runtime uses FreeCAD 26.3's CAM API (MillFace Angle, Drilling
# PeckRetract and ChipBreakEnabled, the machine library and export2).
MIN_FREECAD = (26, 3)
# freecadcmd's console output, rewritten every run and kept after a failure.
LOG_NAME = "freecadcmd.log"


class FreeCadError(RuntimeError):
    """FreeCAD did not build and post the programs."""


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _source_commit() -> str:
    """Full HEAD commit SHA recorded in ``manifest.json`` (not a doit input)."""
    git = shutil.which("git")
    if git is None:
        raise RuntimeError("git executable not found on PATH; cannot record NC source_commit")
    completed = subprocess.run(  # noqa: S603 - resolved Git; fixed internal argv
        [str(Path(git).resolve()), "rev-parse", "--verify", "HEAD"],
        cwd=str(_cam_programs.SCRIPTS_DIR),
        capture_output=True,
        text=True,
        check=False,
    )
    commit = completed.stdout.strip()
    if completed.returncode != 0 or not commit:
        detail = completed.stderr.strip() or f"exit {completed.returncode}"
        raise RuntimeError(f"cannot determine git HEAD for NC manifest: {detail}")
    return commit


def _path_version(path: str) -> tuple[int, ...]:
    match = re.search(r"FreeCAD (\d+)\.(\d+)", path)
    return (int(match.group(1)), int(match.group(2))) if match else (-1,)


def freecad_version(freecadcmd: Path) -> tuple[int, int]:
    """(major, minor) that ``freecadcmd --version`` reports ("FreeCAD 26.3.0 ...")."""
    try:
        out = subprocess.run([str(freecadcmd), "--version"], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=120, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise FreeCadError(f"{freecadcmd} --version failed: {exc}") from exc
    match = re.search(r"FreeCAD (\d+)\.(\d+)", out.stdout + out.stderr)
    if not match:
        raise FreeCadError(f"{freecadcmd} --version printed no FreeCAD version")
    return int(match.group(1)), int(match.group(2))


def resolve_freecadcmd() -> Path:
    """``$HARMONIC_FREECAD`` (the ``freecadcmd`` executable) wins; otherwise the
    newest ``FreeCAD <version>`` install under the per-user or machine-wide
    Windows program directories, then ``freecadcmd`` on PATH. The one chosen
    must report FreeCAD 26.3 or later: the runtime uses 26.3's CAM API."""
    override = os.environ.get(FREECAD_ENV)
    if override:
        if not Path(override).is_file():
            raise FreeCadError(f"freecadcmd not found at {override} (${FREECAD_ENV})")
        chosen = Path(override)
    else:
        roots = [os.environ.get("LOCALAPPDATA", ""), os.environ.get("ProgramFiles", "")]
        found = [
            exe
            for root in roots if root
            for exe in glob.glob(os.path.join(root, "Programs", "FreeCAD *", "bin", "freecadcmd.exe"))
            + glob.glob(os.path.join(root, "FreeCAD *", "bin", "freecadcmd.exe"))
        ]
        which = shutil.which("freecadcmd")
        if found:
            chosen = Path(max(found, key=_path_version))
        elif which:
            chosen = Path(which)
        else:
            raise FreeCadError(f"no FreeCAD found; install FreeCAD 26.3 or set ${FREECAD_ENV} to freecadcmd")
    version = freecad_version(chosen)
    if version < MIN_FREECAD:
        raise FreeCadError(f"{chosen} is FreeCAD {version[0]}.{version[1]}; the CAM runtime needs {MIN_FREECAD[0]}.{MIN_FREECAD[1]}+")
    return chosen


def parse_result(path: Path) -> dict[str, Any]:
    """The runtime's result file. Its absence is a failure, never success:
    freecadcmd exits 0 even when its script raised."""
    if not path.is_file():
        raise FreeCadError(f"FreeCAD wrote no result ({path.name})")
    result = json.loads(path.read_text(encoding="utf-8"))
    if "error" in result:
        raise FreeCadError(f"FreeCAD CAM failed:\n{result['error']}")
    return result


def run_freecad(recipe: Path, ctx: dict[str, Any], programs, staging: Path, freecadcmd: Path, log: Path) -> dict[str, Any]:
    """Build and post ``programs`` in freecadcmd into ``staging``; return the
    runtime's result (posted files, FreeCAD version, post script). The full
    console output goes to ``log``, which outlives the staging directory."""
    spec = staging / "spec.json"
    result = staging / RESULT_NAME
    # A result left from an earlier run in this directory must not pass for
    # this one.
    result.unlink(missing_ok=True)
    spec.write_text(json.dumps({
        "recipe": str(Path(recipe).resolve()),
        "ctx": ctx,
        "programs": [[name, list(keys)] for name, keys in programs],
        "out_dir": str(staging.resolve()),
        "machine": str(stage_machine(staging).resolve()),
        "result": str(result.resolve()),
    }), encoding="utf-8")
    completed = subprocess.run(
        [str(freecadcmd), str(_cam_programs.RUNTIME_PATH)],
        env={**os.environ, _cam_programs.SPEC_ENV: str(spec.resolve())},
        cwd=staging, capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=FREECAD_TIMEOUT_S, check=False,
    )
    output = completed.stdout + completed.stderr
    log.write_text(output, encoding="utf-8")
    try:
        return parse_result(result)
    except FreeCadError as exc:
        raise FreeCadError(f"{exc}\n(full freecadcmd output: {log})") from exc


def _program(directory: Path, name: str, cache: dict[str, _gcode.Program]) -> _gcode.Program:
    """The posted program ``name``, or with ``NAME@k`` its ``k``-th tool section."""
    file, _, section = name.partition("@")
    if file not in cache:
        cache[file] = _gcode.read_program(directory / f"{file}.nc")
    return cache[file].tool_section(int(section)) if section else cache[file]


# Posted files known to pass a cutter over a vise jaw with less air than the
# shop floor (cad/config/shop-equipment cnc.jaw-clearance: D32, delegated
# ruling 2026-11-25 (Main), no precedent; the owner reviews it on #2144,
# cad/docs/drawing-simplicity-policy.md "Named exceptions":
# https://github.com/pedropaulovc/harmonic-analyzer/issues/2144#issuecomment-7171575340,
# corrected at
# https://github.com/pedropaulovc/harmonic-analyzer/issues/2144#issuecomment-7171657471),
# by file name, each naming its issue. verify reports their jaw_clearance
# findings as known (a warning) instead of failing on them, and fails when a
# listed file no longer falls under the floor: its owner empties its entry once
# fixed. Nothing else exempts a file from the floor.
KNOWN_JAW_CLEARANCE_VIOLATIONS: dict[str, str] = {}


def jaw_clearance_min_mm() -> float:
    """The shop's least air between a cutter and a jaw or clamp it passes over.

    Read from ``cnc.toml`` alone, the one inventory file ``cam_inputs``
    declares, so no other inventory file can reach the check."""
    cnc = _shop_equipment.merge([_cam_programs.CNC_EQUIPMENT_PATH])
    return float(cnc["cnc"]["jaw-clearance"]["jaw_clearance_min_mm"])


# The sentence that opens the op running a listed file (the plan op whose
# instruction says "Run <program>"), so the operator reads the stop where the
# file is run: "Do not run this file: <why> (<issue>); stop and tell the
# owner." test_cam_nc ties these stops to KNOWN_JAW_CLEARANCE_VIOLATIONS both
# ways, so a stop leaves its plan with the file's entry.
DO_NOT_RUN_STOP = "Do not run this file:"


def ream_full_diameter_past_min_mm(plan: dict[str, Any], reamer: str) -> float:
    """How far past a through hole's far face the plan tool ``reamer``'s tip
    must go for its full diameter to reach that face: its recorded end
    chamfer plus the shop's margin (``cnc.toml`` cnc.ream-full-diameter, the
    one inventory file ``cam_inputs`` declares). A reamer the record exempts
    (blind holes only) or with no recorded chamfer is refused, so a new one is
    recorded before it reams through."""
    ref = next(tool["ref"] for tool in plan["tools"] if tool["id"] == reamer)
    cnc = _shop_equipment.merge([_cam_programs.CNC_EQUIPMENT_PATH])
    rule = cnc["cnc"]["ream-full-diameter"]
    if ref in rule["exempt"]:
        raise ValueError(f"{ref} reams no through hole: {rule['exempt'][ref]}")
    if ref not in rule["chamfer_length_mm"]:
        raise ValueError(f"{ref}: no end chamfer recorded in cnc.ream-full-diameter")
    return float(rule["chamfer_length_mm"][ref]) + float(rule["past_margin_mm"])


def shank_clearance(plan: dict[str, Any], tool: str) -> dict[str, float]:
    """The :func:`_gcode.check_shank` diameters of the plan tool ``tool``, from
    ``cnc.toml`` cnc.shank-clearance (the one inventory file ``cam_inputs``
    declares, keyed by the cad/process/shop/ tool record): the cutter at its
    smallest (``radius``), the shank at its largest (``shank_radius``) and the
    shop's least air between the shank and a wall the flutes finished
    (``min_clear``). A tool with no recorded diameters is refused, so they are
    recorded before a recipe checks its shank."""
    ref = next(t["ref"] for t in plan["tools"] if t["id"] == tool)
    rule = _shop_equipment.merge([_cam_programs.CNC_EQUIPMENT_PATH])["cnc"]["shank-clearance"]
    if ref not in rule["diameter_min_mm"] or ref not in rule["shank_diameter_max_mm"]:
        raise ValueError(f"{ref}: no cutter or shank diameter recorded in cnc.shank-clearance")
    return {
        "radius": float(rule["diameter_min_mm"][ref]) / 2,
        "shank_radius": float(rule["shank_diameter_max_mm"][ref]) / 2,
        "min_clear": float(rule["min_clear_mm"]),
    }


def ream_end_face_clear(
    reamer: str,
    tip_mm: float,
    drill_full_mm: float,
    far_face_mm: float,
    solid_below_mm: float,
) -> None:
    """Refuse a ream whose flat end face would push into solid material.

    A reamer cuts only on its 45° end chamfer; the face inside it is flat and
    does not cut. Below its pre-drill's full diameter (``drill_full_mm``, Z)
    the drill's 118° cone narrows below the reamer's diameter. No reamer we
    buy publishes its chamfer, and a shorter one widens the face, so the face
    is taken as the full diameter: it meets the cone at ``drill_full_mm``.
    ``tip_mm`` is the reamer's tip (Z). Material is solid above the part's
    far face ``far_face_mm`` (``-math.inf`` for a blind hole) and below
    ``solid_below_mm`` (spoil or a fixture; ``-math.inf`` for air under the
    part, the far face for spoil straight under it); between them is air.
    The face's travel from ``drill_full_mm`` down to ``tip_mm`` must stay in
    that air."""
    if tip_mm < drill_full_mm and (
        drill_full_mm > far_face_mm or tip_mm < solid_below_mm
    ):
        raise ValueError(
            f"{reamer}: its flat end goes past the pre-drill's full diameter (Z{drill_full_mm:.3f}) "
            f"to Z{tip_mm:.3f} in solid material (the part above Z{far_face_mm:.3f}, "
            f"solid below Z{solid_below_mm:.3f})"
        )


def verify(expectations, directory: Path, known: dict[str, str] | None = None) -> list[_gcode.Finding]:
    """Run every expectation against its posted program or tool section, and
    :func:`_gcode.check_inches`, :func:`_gcode.check_tool_identifiers`,
    :func:`_gcode.check_stops_wait`, :func:`_gcode.check_spindle_claims`,
    :func:`_gcode.check_no_probing` and :func:`_gcode.check_hands_on_stops`
    against every file they name: every program runs in inches, gives each
    tool number one unambiguous tool label and Haas SKU (with no leaked
    FreeCAD suppressed tool-change comments), pauses only once the machine
    has stopped, never tells the builder the controller stopped the spindle,
    never probes or sets a work zero (``G38.x``, ``G10 L20``: the operator
    zeroes by the standing page) and never stops (``M0``) for a setup change,
    which is a file boundary. Every ``M6`` in those files resumes as
    :func:`_gcode.check_tool_change_resume` requires, through the file's
    ``tool_changes``/``tap_stop`` expectation or, without one, on its own.

    Every ``keep_out`` and ``fixtures`` check runs with the shop's
    jaw-clearance floor; a recipe's own ``clearance`` may raise it, not lower
    it. A listed file's (``known``, by default
    :data:`KNOWN_JAW_CLEARANCE_VIOLATIONS`) ``jaw_clearance`` findings are
    logged as known, not returned; a listed file the expectations check with
    no such finding is a finding itself."""
    known = KNOWN_JAW_CLEARANCE_VIOLATIONS if known is None else known
    floor = jaw_clearance_min_mm()
    findings: list[_gcode.Finding] = []
    cache: dict[str, _gcode.Program] = {}
    floored: set[str] = set()
    # The M6 lines a tool_changes or tap_stop expectation already resume-checked.
    resumed: set[tuple[str, int]] = set()
    for program, check, kwargs in expectations:
        if check in ("keep_out", "fixtures"):
            own = kwargs.get("clearance", floor)
            if own < floor:
                raise ValueError(f"{program}: {check} clearance {own} is under the shop floor {floor} mm")
            kwargs = {**kwargs, "clearance": own}
            if check == "keep_out":
                floored.add(f"{program.partition('@')[0]}.nc")
        checked = _program(directory, program, cache)
        findings += getattr(_gcode, f"check_{check}")(checked, **kwargs)
        if check in ("tool_changes", "tap_stop"):
            resumed |= {(checked.path.name, stop.line) for stop in checked.tool_changes}
    for nc in cache.values():
        findings += _gcode.check_inches(nc)
        findings += _gcode.check_tool_identifiers(nc)
        findings += _gcode.check_spindle_claims(nc)
        findings += _gcode.check_no_probing(nc)
        findings += _gcode.check_stops_wait(nc)
        findings += _gcode.check_hands_on_stops(nc)
        if unchecked := tuple(s for s in nc.stops if s.kind == "M6" and (nc.path.name, s.line) not in resumed):
            findings += _gcode.check_tool_change_resume(dataclasses.replace(nc, stops=unchecked))
    kept: list[_gcode.Finding] = []
    violating: set[str] = set()
    for finding in findings:
        file = finding.program.partition("@")[0]
        if finding.check == "jaw_clearance" and file in known:
            violating.add(file)
            _telemetry.warn(f"known jaw-clearance violation ({known[file]}): {finding}")
        else:
            kept.append(finding)
    for file in sorted((floored & known.keys()) - violating):
        kept.append(_gcode.Finding(
            file, "jaw_clearance",
            f"listed in cam_nc.KNOWN_JAW_CLEARANCE_VIOLATIONS ({known[file]}) but clears the floor: remove its entry",
        ))
    return kept


# An axis word a plan prints from a millimetre parameter in inches: "MDI G0
# X{{process.cross_x_mm:in.4dot}}", "its point at Z{{process.tip_mm:in.4f}}".
_PRINTED_AXIS = re.compile(r"(?<![\w.{-])([XYZ])\s?([+−-]?)\{\{process\.([a-z0-9_]+_mm):in\.4(?:dot|f)\}\}")
_POSTED_AXIS = re.compile(r"([XYZ])(-?\d*\.\d+)")
# A posted line whose coordinates are not the part's: a CNCjs %msg, or a
# move in machine coordinates.
_NOT_PART_COORDINATES = re.compile(r"^\s*%|\bG(?:28|30|53)\b(?!\.)")
# Two values this close on one axis name the same move: a printed value this
# near a posted one, and not equal to it at four places, is the same
# coordinate rounded from another source.
_SAME_MOVE_IN = 0.00105
_RUN_PROGRAM = re.compile(r"\b[Rr]un\s+([a-z][a-z0-9]*(?:-[a-z0-9]+)*-\d\d-[a-z0-9]+(?:-[a-z0-9]+)*)\b")
_M6_TOOL = re.compile(r"\bM6\s+T(\d+)\b")
_CONSOLE_M6_PREFIX = re.compile(r"\b(?:console|MDI)\s+`?$", re.IGNORECASE)
_OPTIONAL_M6_QUALIFIER = re.compile(r"`?\s*\(\s*(?:if\s+reloaded|only\s+if\b)", re.IGNORECASE)
_M0_WORD = re.compile(r"\bM0\b")
_STOP_WORD = re.compile(r"\b(?:M0|stop|stops|pause|pauses)\b", re.IGNORECASE)
_MANUAL_RPM = re.compile(r"\bset\s+(\d{2,5})\b(?!\s*(?:in|mm|deg|°|to\b))", re.IGNORECASE)
_PROBE_TOOL = 99


def _op_primary_text(op: dict[str, Any]) -> str:
    if isinstance(op.get("instruction"), str):
        return op["instruction"]
    return "\n".join(
        step["text"]
        for step in op.get("steps", ())
        if isinstance(step, dict) and isinstance(step.get("text"), str)
    )


def handoff_findings(plan_path: Path, directory: Path) -> list[_gcode.Finding]:
    """Cross-check traveler M6 tool numbers, manual ``set <RPM>`` speeds, and
    ``M0`` pause text in ``plan_path`` against the posted ``.nc`` files in
    ``directory`` (#3061)."""
    plan = _load_toml(plan_path)
    posted = {nc.stem: _gcode.read_program(nc) for nc in sorted(directory.glob("*.nc"))}
    if not posted:
        return []
    findings: list[_gcode.Finding] = []
    program_texts: dict[str, list[str]] = {name: [] for name in posted}

    for setup in plan.get("setups", ()):
        active: str | None = None
        for op in setup.get("operations", ()):
            primary = _op_primary_text(op)
            all_text = "\n".join(
                t
                for t in (primary, op.get("instruction_detailed"))
                if isinstance(t, str) and t
            )
            runs = list(dict.fromkeys(m.group(1) for m in _RUN_PROGRAM.finditer(all_text) if m.group(1) in posted))
            if len(runs) == 1:
                active = runs[0]
            elif len(runs) > 1:
                active = None
                continue
            elif not re.search(r"\bSame\s+file\b", primary, re.IGNORECASE):
                continue
            if active is None:
                continue
            program_texts[active].append(all_text)
            nc = posted[active]

            # M6 T<n> tool numbers in the op's instruction must appear in the posted .nc
            # (skipping manual console/MDI reloads and per-occurrence optional reloads).
            posted_tools = {s.tool for s in nc.tool_changes if s.tool is not None}
            for match in _M6_TOOL.finditer(primary):
                if _CONSOLE_M6_PREFIX.search(primary[: match.start()]):
                    continue
                if _OPTIONAL_M6_QUALIFIER.match(primary, match.end()):
                    continue
                tool_n = int(match.group(1))
                if tool_n == _PROBE_TOOL:
                    continue
                if tool_n not in posted_tools:
                    findings.append(_gcode.Finding(
                        f"{active}.nc",
                        "handoff",
                        f"plan cites M6 T{tool_n}, posted file has M6 tools {sorted(posted_tools)}",
                    ))

            # Manual spindle speeds in the op's instruction must match posted S words
            # (including spindle-off files, where posted_rpms is empty).
            posted_rpms = {round(rpm) for rpm in nc.spindle_rpm}
            for match in _MANUAL_RPM.finditer(primary):
                rpm = int(match.group(1))
                if rpm not in posted_rpms:
                    findings.append(_gcode.Finding(
                        f"{active}.nc",
                        "handoff",
                        f"plan says 'set {rpm}', posted file has S words {sorted(posted_rpms)}",
                    ))

            # Explicit M0 stop mentions require posted M0 pauses
            if _M0_WORD.search(primary) and not nc.pauses:
                findings.append(_gcode.Finding(
                    f"{active}.nc",
                    "handoff",
                    "plan mentions an M0 stop, but the posted file has 0 M0 pauses",
                ))

    for name, nc in posted.items():
        if nc.pauses and program_texts[name]:
            joined = "\n".join(program_texts[name])
            if not _STOP_WORD.search(joined):
                findings.append(_gcode.Finding(
                    f"{name}.nc",
                    "handoff",
                    f"posted file has {len(nc.pauses)} M0 pause(s), but the plan ops running it describe no stop",
                ))
    return findings


def _printed_strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _printed_strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _printed_strings(v)]
    return []


def printed_coordinate_findings(plan_path: Path, diagrams: list[Path], directory: Path) -> list[_gcode.Finding]:
    """Every coordinate the plan and its pictures (``diagrams``) print from a
    process parameter in inches agrees, at the posted file's four places,
    with the posted coordinate on the same axis it names: one within .001 in
    of it must be equal to it. A family plan is read once per part, its
    parameters as that part binds them. A coordinate bound to the CAD
    (``{{cad.…}}``) is the exact value the recipe posts from; a hand-typed
    one is not checked."""
    plan = _load_toml(plan_path)
    views = [_process_plans.part_view(plan, part["id"]) for part in plan["parts"]] if plan.get("parts") else [plan]
    pictures = [
        text for svg in diagrams
        for text in re.findall(r"<text\b[^>]*>(.*?)</text>", svg.read_text(encoding="utf-8"), re.S)
    ]
    posted: dict[str, set[float]] = {"X": set(), "Y": set(), "Z": set()}
    for nc in sorted(directory.glob("*.nc")):
        for line in nc.read_text(encoding="utf-8").splitlines():
            line = _gcode.strip_comments(line)
            if _NOT_PART_COORDINATES.search(line):
                continue
            for axis, value in _POSTED_AXIS.findall(line):
                posted[axis].add(float(value))
    findings: dict[str, _gcode.Finding] = {}
    for view in views:
        parameters = view.get("parameters", {})
        for text in _printed_strings(view) + pictures:
            for match in _PRINTED_AXIS.finditer(text):
                axis, sign, key = match.groups()
                value = parameters.get(key)
                if not isinstance(value, (int, float)):
                    continue
                printed = float(f"{value / _gcode.MM_PER_INCH:.4f}") * (-1 if sign in ("−", "-") else 1)
                near = min(posted[axis], key=lambda v: abs(v - printed), default=None)
                if near is not None and 0.00005 <= abs(near - printed) <= _SAME_MOVE_IN:
                    detail = f"{match[0]} prints {axis}{printed:.4f}; the posted files have {axis}{near:.4f}"
                    findings[detail] = _gcode.Finding(plan_path.parent.name, "printed", detail)
    return list(findings.values())


def stage_machine(directory: Path) -> Path:
    """``pm-30mv.fcm`` written into ``directory`` with each axis's soft
    limits from the shop's one travel record (``common.toml``
    machines.pm-30mv travel_mm): every axis homes toward + to machine 0 and
    travels to minus its travel. The tracked file carries no limits of its
    own, so a new travel reading is a one-file change."""
    machine = json.loads(_cam_programs.MACHINE_PATH.read_text(encoding="utf-8"))
    travel = _process_plans.load_shop()["machines"]["pm-30mv"]["travel_mm"]
    for name, axis in machine["machine"]["axes"].items():
        axis["limits"] = {"min": -float(travel[name.lower()]), "max": 0.0}
    path = directory / _cam_programs.MACHINE_PATH.name
    path.write_text(json.dumps(machine, indent=2), encoding="utf-8")
    return path


def table_y_reach_mm(travel_y: float | None = None) -> dict[str, float]:
    """Where the PM-30MV's spindle reaches over its table: ``front``, the
    spindle's place at the Y front limit back from the table's front edge
    (``cnc.toml`` cnc.pm-30mv table_y_front_mm), and ``back``, that plus the
    Y travel (``common.toml`` machines.pm-30mv travel_mm, the one travel
    record, or ``travel_y`` when given); the ``margin`` a placement keeps inside each end; ``column``,
    how far behind the spindle the column's bellows bracket stands, and the
    ``floor`` anything on the table keeps short of it."""
    record = _shop_equipment.merge([_cam_programs.CNC_EQUIPMENT_PATH])["cnc"]["pm-30mv"]
    front = float(record["table_y_front_mm"])
    if travel_y is None:
        travel_y = float(_process_plans.load_shop()["machines"]["pm-30mv"]["travel_mm"]["y"])
    back = front + travel_y
    return {"front": front, "back": back, "margin": float(record["table_y_reach_margin_mm"]),
            "column": float(record["column_reach_mm"]), "floor": float(record["column_floor_mm"])}


def travel_findings(directory: Path, clampings, travel: dict[str, float]) -> list[_gcode.Finding]:
    """Every posted file in ``directory`` spans no more than the mill's
    ``travel`` on each axis, and so does every clamping the recipe declares:
    the files run in one placement of the part (``programs``, each moved by
    its work offset's origin in the clamping's ``G54`` when ``offsets`` names
    one) together with the stations the plan's hand moves and probe touches
    visit there (``reach``: per axis, lower-case, a list of coordinates). A
    clamping that says where its ``G54`` Y0 stands on the table
    (``table_y0_mm``, back from the table's front edge) keeps its whole Y
    reach inside the span the spindle reaches (:func:`table_y_reach_mm`), the
    margin inside each end; one that names the rear-most Y of anything it
    stands on the table (``rear_mm``, in its ``G54``) keeps that the floor
    short of the column's bracket at its front-most Y."""
    findings: list[_gcode.Finding] = []
    reaches: dict[str, tuple[tuple[float, float] | None, ...]] = {}

    def over(name: str, spans: dict[str, tuple[float, float]]) -> None:
        for axis, (lo, hi) in spans.items():
            if hi - lo > travel[axis.lower()] + 1e-6:
                findings.append(_gcode.Finding(name, "travel", f"{axis} {lo:.3f}..{hi:.3f} spans {hi - lo:.3f}, over the mill's {travel[axis.lower()]:g} mm"))

    for nc in sorted(directory.glob("*.nc")):
        reaches[nc.stem] = _gcode.reach(_gcode.read_program(nc))
        over(nc.name, {axis: span for axis, span in zip("XYZ", reaches[nc.stem]) if span is not None})
    mill = table_y_reach_mm(float(travel["y"]))
    front, back, margin = mill["front"], mill["back"], mill["margin"]
    for clamping in clampings:
        name = f"clamping {clamping['name']}"
        points: list[list[float]] = [[], [], []]
        for program in clamping["programs"]:
            if program not in reaches:
                findings.append(_gcode.Finding(name, "travel", f"names {program}, which is not posted"))
                continue
            offset = clamping.get("offsets", {}).get(program, (0.0, 0.0, 0.0))
            for i, span in enumerate(reaches[program]):
                points[i] += [value + offset[i] for value in span or ()]
        for i, axis in enumerate("xyz"):
            points[i] += [float(v) for v in clamping.get("reach", {}).get(axis, ())]
        if not points[1]:
            findings.append(_gcode.Finding(name, "travel", "reaches no Y station"))
            continue
        spans = {axis: (min(p), max(p)) for axis, p in zip("XYZ", points) if p}
        over(name, spans)
        if (y0 := clamping.get("table_y0_mm")) is not None:
            lo, hi = y0 + spans["Y"][0], y0 + spans["Y"][1]
            if lo < front + margin - 1e-6 or hi > back - margin + 1e-6:
                findings.append(_gcode.Finding(name, "travel", (
                    f"Y reach {lo:.1f}..{hi:.1f} back from the table's front edge leaves the spindle's "
                    f"{front + margin:g}..{back - margin:g}")))
        if (rear := clamping.get("rear_mm")) is not None:
            gap = spans["Y"][0] + mill["column"] - rear
            if gap < mill["floor"] - 1e-6:
                findings.append(_gcode.Finding(name, "column", (
                    f"at Y{spans['Y'][0]:.1f} what stands back to Y{rear:.1f} comes within {gap:.1f} of the column's "
                    f"bracket ({mill['column']:g} behind the spindle), under {mill['floor']:g}")))
    return findings


# Rule T-grip's report beside the posted programs (no task output: like the
# as-machined report it is rewritten every run and never shipped).
GRIP_NAME = "grip.json"
GRIP_OK = "ok"
GRIP_NO_CUT = "no cut at the jaws"
_TOL_MM = 1e-6


def _part_height(plan: dict[str, Any], value: Any) -> float | None:
    """A vise hold's ``part_height_mm``: a number or a ``{{process.*}}``
    parameter. One bound from the CAD (``{{cad.*}}``) is prechips' to
    resolve, so its hold is held to ``vise_grip_min_mm`` alone here."""
    if value is None or (isinstance(value, str) and "{{cad." in value):
        return None
    return _cam_fixtures.resolve_param(plan, value, "vise_hold.part_height_mm")


def _setup_plan(plan: dict[str, Any], setup: dict[str, Any]) -> dict[str, Any]:
    """``plan`` as ``setup`` binds its ``{{process.*}}`` parameters: in a
    family plan a setup naming a ``part`` reads that part's parameters laid
    over the plan's (as :func:`_process_plans.part_view` does)."""
    part_id = setup.get("part")
    if part_id is None or not plan.get("parts"):
        return plan
    own = next(part for part in plan["parts"] if part["id"] == part_id)
    return {**plan, "parameters": plan.get("parameters", {}) | own.get("parameters", {})}


def vise_grip_rule() -> dict[str, Any]:
    """Rule T-grip's numbers (``cnc.toml`` cnc.vise-grip, the one inventory
    file ``cam_inputs`` declares): the least air between the lowest cut at
    the jaws and the jaw tops, and the owned parallel heights."""
    rule = _shop_equipment.merge([_cam_programs.CNC_EQUIPMENT_PATH])["cnc"]["vise-grip"]
    return {"stickout_after_cut_min_mm": float(rule["stickout_after_cut_min_mm"]),
            "parallel_heights_mm": [float(h) for h in rule["parallel_heights_mm"]]}


def _is_vise_jaw(name: str) -> bool:
    """A vise jaw's own keep-out or fixture solid: a jaw shape
    (:func:`_gcode.is_jaw_shape`, after an optional leading ``"the "``, as
    :func:`_gcode.vise_solids` names them) that names a jaw, not a clamp or
    strap, and not an arbor part's shifted copy (``"fixed jaw (the arbor's ...)"``)."""
    bare = re.sub(r"^the\s+", "", name, flags=re.IGNORECASE)
    return _gcode.is_jaw_shape(bare) and "(" not in bare and re.search(r"\bjaws?\b", bare, re.IGNORECASE) is not None


def _section_inputs(expectations) -> tuple[dict[str, list[dict[str, Any]]], dict[str, float]]:
    """The vise jaws ({``x``, ``y``, ``top``}) and cutter radius the
    expectations give each posted file (``NAME``) or tool section
    (``NAME@k``): a ``keep_out`` check's jaw boxes before a ``fixtures``
    check's jaw solids (its ``solids`` and the :func:`_gcode.vise_solids` of
    its ``vise``); a section's radius from its own jaw keep-out, else its
    fixtures tool, and a file's from its jaw keep-out. A keep-out with no
    vise jaw (an arbor cap, a spindle nose) gives no radius."""
    jaws: dict[str, list[dict[str, Any]]] = {}
    solid_jaws: dict[str, list[dict[str, Any]]] = {}
    file_radius: dict[str, float] = {}
    tool_radius: dict[str, float] = {}
    section_radius: dict[str, float] = {}
    for program, check, kwargs in expectations:
        if check == "keep_out":
            found = [{"x": tuple(b["x"]), "y": tuple(b["y"]), "top": float(b["z_top"])}
                     for b in kwargs.get("boxes", ()) if "z_bottom" not in b and _is_vise_jaw(b["name"])]
            if found:
                jaws.setdefault(program, found)
                (section_radius if "@" in program else file_radius).setdefault(program, float(kwargs["radius"]))
        elif check == "fixtures":
            solids = [*kwargs.get("solids", ()), *(_gcode.vise_solids(**kwargs["vise"]) if kwargs.get("vise") else ())]
            found = [{"x": tuple(s["x"]), "y": tuple(s["y"]), "top": float(s["z"][1])}
                     for s in solids if "x" in s and s["z"][1] is not None and _is_vise_jaw(s["name"])]
            if found:
                solid_jaws.setdefault(program, found)
            for k, tool in enumerate(kwargs.get("tools", ())):
                tool_radius.setdefault(program if "@" in program else f"{program}@{k}", float(tool["radius"]))
    for program, found in solid_jaws.items():
        jaws.setdefault(program, found)
    return jaws, {**file_radius, **tool_radius, **section_radius}


def grip_report(expectations, directory: Path, plan: dict[str, Any], shop: dict[str, Any], names) -> dict[str, Any]:
    """Rule T-grip (``cnc.toml`` cnc.vise-grip) for every setup that holds
    a posted program (``names``, in ``directory``) in the vise.

    A tool section is in the vise when its expectations declare vise jaws
    (:func:`_section_inputs`). Each such section's ``stickout_mm`` is the
    lowest Z its milling reaches over a jaw or with the cutter's edge within
    the jaw-clearance floor of a jaw's face (:func:`_gcode.jaw_reach`) over
    the jaws' top (``inside_stickout_mm``, for the record, the same of its
    lowest milling anywhere between the jaws); its ``bed_air_mm`` the lowest
    point anything reaches between the jaws over the vise bed, the jaws'
    height (``workholding.vise-pm-6``) under their top. All are differences,
    so the sections of one setup compare whatever Z0 each file uses. A
    setup (``setup_by_program``) takes its sections' least of each, its
    support height from its ``vise_hold`` ``parallel_height_mm``, and
    :func:`_cam_fixtures.choose_parallel` picks the height the rule wants,
    keeping the floor over the bed and the grip ``limits``
    (``vise_grip_min_mm``, ``vise_grip_fraction_min`` × its
    ``part_height_mm``). ``status`` is ``ok`` when that is the height it
    stands on; ``no cut at the jaws`` when no milling comes near a jaw (the
    rule does not apply); otherwise what is wrong."""
    rule = vise_grip_rule()
    floor = jaw_clearance_min_mm()
    jaws_of, radius_of = _section_inputs(expectations)
    if not jaws_of:
        # Nothing of this set is held in the vise.
        return {"rule": {**rule, "jaw_clearance_min_mm": floor}, "setups": [], "sections": []}
    jaw_height = float(shop["workholding"]["vise-pm-6"]["jaw_height_mm"])
    limits = shop.get("limits", {})
    setup_of = _cam_fixtures.setup_by_program(plan, list(names))
    setups = list(plan.get("setups", ()))
    sections: list[dict[str, Any]] = []
    for name in names:
        nc = _gcode.read_program(directory / f"{name}.nc")
        parts = nc.tool_sections()
        for k, section in enumerate(parts):
            label = f"{name}@{k}" if len(parts) > 1 else name
            jaws = jaws_of.get(f"{name}@{k}") or jaws_of.get(name)
            radius = radius_of.get(f"{name}@{k}", radius_of.get(name))
            if not jaws or radius is None:
                continue
            top = max(j["top"] for j in jaws)
            reach = _gcode.jaw_reach(section, radius, jaws, floor)
            su = setup_of.get(name)
            sections.append({
                "program": label,
                "setup": next((i for i, s in enumerate(setups, 1) if s is su), None),
                "jaw_top_mm": top,
                "milled": reach.milled,
                "cut_z_mm": reach.cut_z,
                "cut_line": reach.cut_line or None,
                "stickout_mm": None if reach.cut_z is None else reach.cut_z - top,
                "inside_stickout_mm": None if reach.milled_z is None else reach.milled_z - top,
                "bed_air_mm": None if reach.low_z is None else reach.low_z - (top - jaw_height),
            })
    rows: list[dict[str, Any]] = []
    for index in sorted({s["setup"] for s in sections}, key=lambda i: (i is None, i or 0)):
        mine = [s for s in sections if s["setup"] == index]
        su = setups[index - 1] if index else {}
        row: dict[str, Any] = {
            "setup": index,
            "id": su.get("id"),
            "title": su.get("title", su.get("name", "")),
            "programs": sorted({s["program"].partition("@")[0] for s in mine}, key=list(names).index),
        }
        cuts = [s for s in mine if s["stickout_mm"] is not None]
        beds = [s["bed_air_mm"] for s in mine if s["bed_air_mm"] is not None]
        row["stickout_mm"] = min((s["stickout_mm"] for s in cuts), default=None)
        row["cut_program"] = min(cuts, key=lambda s: s["stickout_mm"])["program"] if cuts else None
        row["bed_air_mm"] = min(beds, default=None)
        # Not the rule's: the lowest milling anywhere between the jaws (a
        # pocket, a bore, a profile inside a gripped frame) over their top.
        row["inside_stickout_mm"] = min((s["inside_stickout_mm"] for s in mine if s["inside_stickout_mm"] is not None),
                                        default=None)
        bound = _setup_plan(plan, su)
        try:
            now = _cam_fixtures.vise_parallel_height(bound, su.get("vise_hold"))
        except ValueError as exc:
            now, why = None, str(exc)
        else:
            why = "its vise_hold names no parallel_height_mm"
        row["parallel_now_mm"] = now
        if not cuts:
            row.update(status=GRIP_NO_CUT, suggested_mm=None, suggested_stickout_mm=None, reason="")
        elif now is None:
            row.update(status="parallel unknown", suggested_mm=None, suggested_stickout_mm=None,
                       reason=why if index else "no plan setup runs these programs")
        else:
            heights = [h for e in _vise_holds(su) if (h := _part_height(bound, e.get("part_height_mm"))) is not None]
            row["part_height_mm"] = max(heights, default=None)
            needed = float(limits.get("vise_grip_min_mm", 0.0))
            if heights:
                needed = max(needed, float(limits.get("vise_grip_fraction_min", 0.0)) * max(heights))
            row["grip_needed_mm"] = needed
            choice = _cam_fixtures.choose_parallel(
                rule["parallel_heights_mm"], now, row["stickout_mm"],
                stickout_min=rule["stickout_after_cut_min_mm"], jaw_height=jaw_height,
                bed_air=row["bed_air_mm"], floor=floor, grip_needed=needed,
            )
            if choice.height is None:
                status = "no owned parallel"
            elif abs(choice.height - now) < _TOL_MM:
                status = GRIP_OK
            elif choice.height < now:
                status = "more grip available"
            elif row["stickout_mm"] < rule["stickout_after_cut_min_mm"] - _TOL_MM:
                status = "too low"
            else:
                # The cut clears the jaws; a drill point or deep cut between
                # them comes nearer the vise bed than the floor.
                status = "too near the bed"
            row.update(status=status, suggested_mm=choice.height, suggested_stickout_mm=choice.stickout, reason=choice.reason)
        rows.append(row)
    return {"rule": {**rule, "jaw_clearance_min_mm": floor, "jaw_height_mm": jaw_height},
            "setups": rows, "sections": sections}


def _vise_holds(setup: dict[str, Any]) -> list[dict[str, Any]]:
    hold = setup.get("vise_hold")
    if isinstance(hold, dict):
        return [hold]
    return [h for h in hold if isinstance(h, dict)] if isinstance(hold, list) else []


def _inch(mm: float | None, places: int = 3) -> str:
    return "-" if mm is None else f"{mm / _gcode.MM_PER_INCH:.{places}f}"


def _grip_breaks(report: dict[str, Any]) -> list[tuple[dict[str, Any], str, str]]:
    """Each setup row of ``report`` (:func:`grip_report`) that breaks rule
    T-grip, with ``setup N (its programs)`` and what is wrong: what it stands
    on, the cut's air over the jaws, and what the rule picks."""
    found = []
    least = _inch(report["rule"]["stickout_after_cut_min_mm"])
    for row in report["setups"]:
        if row["status"] in (GRIP_OK, GRIP_NO_CUT):
            continue
        pick = (f"the rule picks {_inch(row['suggested_mm'], 4)} in (air {_inch(row['suggested_stickout_mm'])} in)"
                if row["suggested_mm"] is not None else row["reason"])
        found.append((
            row,
            f"setup {row['setup']} ({', '.join(row['programs'])})",
            f"{row['status']}: on {_inch(row['parallel_now_mm'], 4)} in parallels the cut stands "
            f"{_inch(row['stickout_mm'])} in over the jaws (rule: at least {least}); {pick}",
        ))
    return found


def grip_lines(report: dict[str, Any], waivers: dict[str, str] | None = None) -> list[str]:
    """One warning line per setup of ``report`` that breaks rule T-grip,
    naming the recipe's waiver (``waivers``, by plan setup id) where it has one."""
    waivers = waivers or {}
    return [f"T-grip {where}: {what}" + (f" (waived: {waivers[row['id']]})" if row["id"] in waivers else "")
            for row, where, what in _grip_breaks(report)]


def grip_findings(report: dict[str, Any], waivers: dict[str, str] | None = None) -> list[_gcode.Finding]:
    """What an ``ENFORCE_GRIP`` recipe fails on: each setup of ``report``
    that breaks rule T-grip as a ``grip`` finding, unless the recipe waives
    it (``waivers``, its ``GRIP_WAIVERS``: plan setup id to the argued
    reason), and each waiver whose setup now keeps the rule, or that names
    no setup the report holds to it, so a waiver leaves once its setup is fixed."""
    waivers = waivers or {}
    argued = {setup: reason for setup, reason in waivers.items()
              if isinstance(setup, str) and isinstance(reason, str) and reason.strip()}
    found = [_gcode.Finding(f"setup {setup}", "grip", "GRIP_WAIVERS must give a plan setup id the argued reason, "
                            "citing the plan's note, not an empty one")
             for setup in waivers if setup not in argued]
    breaks = _grip_breaks(report)
    found += [_gcode.Finding(where, "grip", what) for row, where, what in breaks if row["id"] not in argued]
    broken = {row["id"] for row, _where, _what in breaks}
    found += [
        _gcode.Finding(f"setup {setup}", "grip", "GRIP_WAIVERS waives it, but it keeps rule T-grip (or is no vise setup the "
                       "report holds to it): remove the waiver")
        for setup in sorted(argued.keys() - broken)
    ]
    return found


def cycle_times(expectations, directory: Path, rapid_mm_min: float = _gcode.RAPID_MM_MIN) -> dict[str, _gcode.CycleTime]:
    """Each posted file's cycle time, split at the stock top its ``air_feed``
    expectation names: exactly one for the whole file, or exactly one per tool
    section (``NAME@k``) of a file whose stock top drops between tools."""
    tops: dict[str, dict[str, list[float]]] = {}
    for program, check, kwargs in expectations:
        file, _, section = program.partition("@")
        found = tops.setdefault(file, {}).setdefault(section, [])
        if check == "air_feed":
            found.append(kwargs["z_top"])
    times = {}
    for file, by_section in tops.items():
        nc = _gcode.read_program(directory / f"{file}.nc")
        sections = nc.tool_sections()
        whole = by_section.get("", [])
        split = {key: found for key, found in by_section.items() if key}
        if len(whole) == 1 and not any(split.values()):
            times[file] = _gcode.cycle_time(nc, rapid_mm_min, whole[0])
        elif not whole and sorted(split) == sorted(str(k) for k in range(len(sections))) and all(len(f) == 1 for f in split.values()):
            parts = [_gcode.cycle_time(sections[int(key)], rapid_mm_min, found[0]) for key, found in split.items()]
            times[file] = _gcode.CycleTime(*(sum(getattr(p, field) for p in parts) for field in ("cutting", "air", "rapid")))
        else:
            raise ValueError(f"{file} needs exactly one air_feed expectation (its stock top), or one per tool section")
    return times


def time_table(times: dict[str, _gcode.CycleTime]) -> str:
    rows = [(name, t.cutting, t.air, t.rapid, t.total) for name, t in times.items()]
    rows.append(("total", *(sum(row[i] for row in rows) for i in range(1, 5))))
    width = max(len(row[0]) for row in rows)
    lines = [f"{'program':<{width}}  cutting  air@feed    rapid    total  (min)"]
    lines += [f"{name:<{width}}  {c:7.2f}  {a:8.2f}  {r:7.2f}  {t:7.2f}" for name, c, a, r, t in rows]
    return "\n".join(lines)


def _load_toml(path: Path) -> dict[str, Any]:
    with Path(path).open("rb") as handle:
        return tomllib.load(handle)


def recipe_context(stem: str, recipe: Any, inputs: dict[str, Path], plan: dict[str, Any]) -> tuple[dict[str, Any], SimpleNamespace]:
    """The recipe's context from the part's (or a family's every part's)
    feature bundle, ``plan`` and the shop directory, and what it was given
    (``features``, ``plan``, ``shop``, ``steps``). A STEP that is not the one
    its ``features.toml`` binds is refused."""
    family = _process_plans.family_parts(stem)
    bundles = {
        part_id: (inputs[f"features/{part}"], inputs[f"step/{part}"])
        for part_id, part in family.items()
    } or {"": (inputs["features"], inputs["step"])}
    features, steps = {}, {}
    for part_id, (features_path, step_path) in bundles.items():
        features[part_id] = _load_toml(features_path)
        if features[part_id]["step_sha256"] != sha256(step_path):
            raise ValueError(f"{step_path.name} does not match its features.toml step_sha256")
        steps[part_id] = str(step_path.resolve())
    shop = _process_plans.load_shop()
    if family:
        views = {part_id: _process_plans.part_view(plan, part_id) for part_id in family}
        return recipe.context(features, views, shop, steps), SimpleNamespace(features=features, plan=views, shop=shop, steps=steps)
    return (recipe.context(features[""], plan, shop, steps[""]),
            SimpleNamespace(features=features[""], plan=plan, shop=shop, steps=steps))


def _remove_outputs(directory: Path) -> None:
    """Every program, the cycle times and the manifest, whatever the recipe now
    declares: a broken or renamed recipe must not leave a previous run's NC behind."""
    for path in (*directory.glob("*.nc"), directory / _cam_programs.CYCLE_TIMES_NAME, directory / _cam_programs.MANIFEST_NAME):
        path.unlink(missing_ok=True)


def _fail(root, stem: str, exc: Exception, directory: Path) -> int:
    """Remove every output, mark the pipeline span failed and return 2 for a
    feature bundle not built from this checkout, else 1."""
    _remove_outputs(directory)
    root.record_exception(exc)
    root.set_status(_telemetry.Status(_telemetry.StatusCode.ERROR, str(exc)))
    _telemetry.error(f"{stem}: {exc}")
    return 2 if isinstance(exc, _features_provenance.StaleBundle) else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("stem", choices=_cam_programs.CAM_STEMS)
    parser.add_argument("--out", type=Path, default=_cam_programs.CAD_OUT)
    args = parser.parse_args(argv)
    _telemetry.set_service("cam-nc")
    stem = args.stem
    with _telemetry.run_pipeline_span("cam_nc", stem=stem) as root:
        directory = _cam_programs.nc_dir(stem, args.out)
        _remove_outputs(directory)
        # A previous run's reports must not sit beside programs it did not read.
        for name in (*_as_machined.OUTPUT_NAMES, GRIP_NAME):
            (directory / name).unlink(missing_ok=True)
        # FreeCAD posts into a fresh staging directory; files reach ``directory``
        # only after every check passed.
        staging_root = directory / STAGING_DIR
        shutil.rmtree(staging_root, ignore_errors=True)
        staging = staging_root / uuid.uuid4().hex
        staging.mkdir(parents=True)
        try:
            # A broken recipe declaration (EXTRA_INPUTS) fails here, through
            # _fail, with the staging directory removed.
            inputs = _cam_programs.cam_inputs(stem, args.out)
            recipe_path, plan_path = inputs["recipe"], inputs["plan"]
            recipe = _cam_programs.load_recipe(stem)
            programs = [directory / f"{name}.nc" for name, _ops in recipe.PROGRAMS]
            times_path = directory / _cam_programs.CYCLE_TIMES_NAME
            manifest_path = directory / _cam_programs.MANIFEST_NAME
            missing = [str(p) for p in inputs.values() if not Path(p).is_file()]
            if missing:
                parts = " ".join(_process_plans.part_stems(stem))
                raise FileNotFoundError(f"missing inputs {missing}; run package:manifest:<part> (or fetch_features.py {parts}) first")
            _features_provenance.require_current(_cam_programs.cam_parts(stem), args.out)
            plan = _load_toml(plan_path)
            with _telemetry.span("cam.context", stem=stem):
                ctx, inputs_seen = recipe_context(stem, recipe, inputs, plan)
                shop = inputs_seen.shop
            with _telemetry.span("cam.freecad", stem=stem) as span:
                freecadcmd = resolve_freecadcmd()
                result = run_freecad(recipe_path, ctx, recipe.PROGRAMS, staging, freecadcmd, directory / LOG_NAME)
                span.set_attribute("freecad.version", result["freecad_version"])
            posted = {Path(f).resolve() for f in result["files"]}
            expected = {(staging / p.name).resolve() for p in programs}
            if posted != expected:
                raise RuntimeError(f"FreeCAD posted {sorted(map(str, posted))}, expected {sorted(map(str, expected))}")
            with _telemetry.span("cam.verify", stem=stem) as span:
                checks = recipe.expectations(ctx)
                diagrams = [path for name, path in inputs.items() if name.startswith("diagrams/")]
                findings = (
                    verify(checks, staging)
                    + printed_coordinate_findings(plan_path, diagrams, staging)
                    + handoff_findings(plan_path, staging)
                    + travel_findings(staging, ctx.get("clampings", ()), shop["machines"]["pm-30mv"]["travel_mm"])
                )
                grip = grip_report(checks, staging, plan, shop, [name for name, _ops in recipe.PROGRAMS])
                enforced = bool(getattr(recipe, "ENFORCE_GRIP", False))
                waivers = dict(getattr(recipe, "GRIP_WAIVERS", {}))
                (directory / GRIP_NAME).write_text(
                    json.dumps({"stem": stem, "enforced": enforced, "waivers": waivers, **grip}, indent=2) + "\n",
                    encoding="utf-8")
                for line in grip_lines(grip, waivers):
                    _telemetry.warn(f"{stem}: {line}{'' if enforced else ' (reported; ENFORCE_GRIP is off)'}")
                if enforced:
                    findings += grip_findings(grip, waivers)
                elif waivers:
                    findings.append(_gcode.Finding(stem, "grip", "GRIP_WAIVERS waives setups of a recipe that does not set ENFORCE_GRIP"))
                span.set_attribute("cam.checks", len(checks))
                span.set_attribute("cam.findings", len(findings))
            if findings:
                raise RuntimeError("posted G-code failed its checks:\n  " + "\n  ".join(map(str, findings)))
            times = cycle_times(checks, staging)
            # Operator stops are not machine time; their counts go beside it.
            stops = {name: _gcode.read_program(staging / f"{name}.nc") for name in times}
            for path in programs:
                os.replace(staging / path.name, path)
            times_path.write_text(json.dumps({
                "rapid_mm_min": _gcode.RAPID_MM_MIN,
                "programs": {name: {"cutting_min": t.cutting, "air_feed_min": t.air, "rapid_min": t.rapid, "total_min": t.total,
                                    "tool_changes": len(stops[name].tool_changes), "pauses": len(stops[name].pauses)}
                             for name, t in times.items()},
                "total_min": sum(t.total for t in times.values()),
            }, indent=2) + "\n", encoding="utf-8")
            manifest = {
                "stem": stem,
                "source_commit": _source_commit(),
                "freecad_version": result["freecad_version"],
                # The post file is nearly empty under the machine-based post:
                # its logic is FreeCAD's Processor.py (recorded, as FreeCAD
                # itself is, never an input).
                "post": {"file": result["post"], "sha256": sha256(Path(result["post"])),
                         "processor": result["processor"], "processor_sha256": sha256(Path(result["processor"]))},
                "inputs": {name: {"path": Path(p).name, "sha256": sha256(Path(p))} for name, p in inputs.items()},
                "programs": {p.name: sha256(p) for p in programs},
                "cycle_times": sha256(times_path),
                "checks": len(checks),
            }
            manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        except Exception as exc:  # noqa: BLE001 -- every failure must remove every output
            return _fail(root, stem, exc, directory)
        finally:
            shutil.rmtree(staging_root, ignore_errors=True)
        for line in time_table(times).splitlines():
            _telemetry.info(line)
        _telemetry.info(f"{stem}: posted {len(programs)} programs, {len(checks)} checks passed (FreeCAD {result['freecad_version']})")
        if (os.environ.get(_as_machined.SKIP_ENV) == "skip"
                and getattr(recipe, "AS_MACHINED_MODE", None) != _as_machined.MODE_GATE):
            _telemetry.info(f"{stem}: as-machined report skipped ({_as_machined.SKIP_ENV}=skip)")
            return 0
        failed = as_machined(stem, recipe, ctx, inputs_seen, directory, lambda: freecadcmd)
        if failed and getattr(recipe, "AS_MACHINED_MODE", None) == _as_machined.MODE_GATE:
            return _fail(root, stem, RuntimeError("as-machined report:\n  " + "\n  ".join(failed)), directory)
        return 0


def as_machined(stem: str, recipe: Any, ctx: dict[str, Any], inputs: SimpleNamespace, directory: Path,
                freecadcmd) -> list[str]:
    """Write the as-machined report beside the programs, under one span
    carrying its numbers; what a gating recipe fails on. Never raises: a
    report-mode recipe's task does not fail on its report."""
    with _telemetry.span("cam.as_machined", stem=stem) as span:
        try:
            out = _as_machined.report(stem, recipe, ctx, inputs, directory, freecadcmd)
        except Exception as exc:  # noqa: BLE001 -- the report never breaks the post
            span.record_exception(exc)
            _telemetry.warn(f"{stem}: as-machined report failed: {exc}")
            return [f"{stem}: the report failed: {exc}"]
        for key, value in _as_machined.headline(out).items():
            span.set_attribute(key, value)
    if not out["covered"]:
        _telemetry.info(f"{stem}: as-machined not covered: {out['reason']}")
        return _as_machined.failures(out)
    found = _as_machined.failures(out)
    for line in found:
        _telemetry.warn(f"{stem}: as-machined {line}")
    explained = sum(1 for part in (out.get("parts") or {}).values() for v in part["variants"].values()
                    for r in v["over_noise"] if r["expected"])
    _telemetry.info(f"{stem}: as-machined report ({out['mode']}) in {out['seconds']:.1f} s: "
                    f"{explained} expected differences, {len(found)} unexplained or gone")
    return found


if __name__ == "__main__":
    raise SystemExit(main())
