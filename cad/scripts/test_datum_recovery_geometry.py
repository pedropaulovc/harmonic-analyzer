"""Datum recovery and setup-datum coordinates match plan parameters and program geometry (#3648).

Follow-up to #3521 (home-once, 578cf89bf0): ``test_traveler_zero_derivations``
checks that the terms inside a ``G10 L20 P1`` parenthetical sum to the entry,
and ``test_traveler_bindings`` checks that template tokens resolve, but neither
verified printed datum-recovery values against their setup's touch-off ops,
part specs, or CAM recipe geometry.

This module enforces four seat-free, FreeCAD-free checks across every enrolled
``cad/process/<stem>/plan.toml``:

1. Any ``G10 L20 P1 A<the DRO A ± n>`` recovery offset in ``setup.datum``
   must bind n (never a raw numeric literal), name in its derivation the place
   n puts the face at, and match one of that setup's own offsets on the same
   axis (either identical or less the exact signed removal of a stock/skim
   parameter in the op's derivation: the finished face's place).
2. Any single-term ``G10 L20 P1 Z<value> (...{{process.*}}...)`` entry across
   all printed plan fields (including ``inspection``) must equal the cited
   process parameter with matching sign (closing the single-term Z blind spot
   in ``test_traveler_zero_derivations``).
3. Every literal ``X``/``Y``/``Z`` coordinate printed in any ``setup.datum``
   (outside ``{{...}}`` bindings) must match its authoritative geometric source
   (part spec, requirement manifest, plan parameters, or setup touch-off ops);
   any new unverified literal fails immediately.
4. For ``ch_rocker_strap_tl_sub_plate`` and every CAM plan whose ``setup.datum``
   prints a disturbance-recovery work-zero or re-clocking coordinate, the
   bound coordinate parsed directly from ``setup.datum`` (preserving sign and
   axis) matches the target program's scoped ``context()["expect"]`` geometry
   (paired ``(x, y)`` hole centres or exact ``side_passes`` finish pass), and
   for the sub-plate the Setup 2 recovery is one ``Y<the DRO Y ± binding>``
   offset after the probe widget's Y zero, and all ``sp*`` work-zero offsets
   match ``ch_rocker_strap_tl_sub_plate_spec``.
"""

from __future__ import annotations

import copy
import re
import tomllib
from typing import Any

import pytest

import _cam_programs
import _process_plans
import ch_rocker_strap_tl_sub_plate_spec as sub_plate_spec
import dt_cone_tip_block_spec
import dt_cylinder_gear_tl_cam_clock_pin_spec as clock_pin_spec
import export_features
import test_traveler_zero_derivations as zero_derivations

IN = 25.4
COORD_TOL_IN = 0.0005
DERIV_TOL_IN = 0.00015
MM_TOL = 0.025

# Literal axis coordinate in setup.datum outside {{...}} template tokens:
# e.g. "X 1.5000", "X −.5906", "Y +3.5491", "Z−.0900", "Y-2.5571", plus
# "or +3.5560" continuations sharing the preceding axis.
_LITERAL_AXIS_RE = re.compile(
    r"(?<![A-Za-z0-9_{])([XYZ])\s*([±+−-]?)\s*(\d*\.\d+)(?![A-Za-z0-9_}])"
    r"|\bor\s+([±+−-])\s*(\d*\.\d+)(?![A-Za-z0-9_}])"
)
# An offset typed after the probe widget's Y zero, a signed binding:
# `G10 L20 P1 Y<the DRO Y − {{process.sp01_front_finished_mm:in.4dot}}>`.
_DRO_OFFSET_Y_RE = re.compile(
    r"`G10 L20 P1 Y<the DRO Y ([+−-]) (\{\{(?:cad|process)\.\w+(?::[^}]*)?\}\})>`"
)
# Multi-term prose or spaced infix arithmetic operator (never matches hyphenated
# shop tokens like "1-2-3", "#4-40", "#10-32" or leading unary minus).
_MULTI_TERM_PROSE_RE = re.compile(
    r"\b(?:plus|minus|less)\b|(?<=\S)\s+[+−-]\s+(?=\S)", re.IGNORECASE
)
# Coordinate expressions in setup.datum (bound or literal):
# e.g. "X{{cad.pin_hole_station_mm:in.4dot}} Y0", "X0 Y{{cad.stub_hole_offset_mm:in.4dot}}",
# "X ±{{cad.dowel_a_offset_in:.4f}}".
_COORD_EXPR = r"([+−-]?)\s*(\{\{[^}]+\}\}|(?:\d+\.\d+|\.\d+|\d+))"
_XY_PAIR_RE = re.compile(rf"(?<!`G54`\s)\bX\s*{_COORD_EXPR}\s+Y\s*{_COORD_EXPR}")
_X_PM_RE = re.compile(rf"\bX\s*±\s*{_COORD_EXPR}")
_CAD_TOKEN_RE = re.compile(r"^\{\{cad\.([a-z0-9_]+)(?::([^}]+))?\}\}$")
_PROC_TOKEN_RE = re.compile(r"^\{\{process\.([a-z0-9_]+)(?::([^}]+))?\}\}$")


def _load_plan(stem: str) -> dict[str, Any]:
    return tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))


def _parse_literal_axes(text: str) -> list[tuple[str, str, float]]:
    """Return ``(axis, sign, unsigned_value)`` for every literal axis coordinate in ``text``."""
    stripped = re.sub(r"\{\{[^}]*\}\}", "<BIND>", text)
    coords: list[tuple[str, str, float]] = []
    last_axis: str | None = None
    for m in _LITERAL_AXIS_RE.finditer(stripped):
        if m.group(1) is not None:
            last_axis = m.group(1)
            coords.append((last_axis, m.group(2), float(m.group(3))))
        elif last_axis is not None:
            coords.append((last_axis, m.group(4), float(m.group(5))))
    return coords


def _offset_value(sign: str, value: str, params: dict[str, float]) -> float | None:
    """An offset's n in inches, signed as typed (``− {{…}}`` is minus the value)."""
    n = zero_derivations._number(value, params)
    if n is None:
        return None
    return -n if sign in ("-", "−") else n


def _setup_op_offsets(
    setup: dict[str, Any], params: dict[str, float]
) -> dict[str, list[tuple[float, str]]]:
    """Map axis -> list of ``(n_in, derivation_text)`` for every one-number
    ``G10 L20 P1 A<the DRO A ± n>`` offset in ``setup``'s operations."""
    by_axis: dict[str, list[tuple[float, str]]] = {}
    for op in setup.get("operations", ()):
        for field in ("instruction", "instruction_detailed"):
            text = op.get(field)
            if not isinstance(text, str):
                continue
            for m in zero_derivations.DRO_OFFSET.finditer(text):
                number = zero_derivations.NUMBER_OFFSET.fullmatch(m[2].strip())
                if number is None:
                    continue
                n = _offset_value(number[1], number[2], params)
                if n is None:
                    continue
                d = zero_derivations.DERIVATION.match(text, m.end())
                by_axis.setdefault(m[1], []).append((n, d[1] if d else ""))
    return by_axis


def _derivation_total(derivation: str, params: dict[str, float]) -> float | None:
    """The signed sum of a derivation's terms (after a label naming the place),
    in inches; None unless every term carries one number that resolves."""
    total = 0.0
    for sign, term in zero_derivations._terms(derivation.rsplit(": ", 1)[-1]):
        value = zero_derivations._term_value(term)
        read = None if value is None else zero_derivations._number(value, params)
        if read is None:
            return None
        total += -read if sign in ("-", "−") else read
    return total


def _recovers(datum_val: float, op_val: float, op_deriv: str, params: dict[str, float]) -> bool:
    """The datum's n is the op's, or the op's less one bound stock/skim term of
    its derivation (the finished face's place)."""
    if abs(datum_val - op_val) <= DERIV_TOL_IN:
        return True
    for sign, term in zero_derivations._terms(op_deriv.rsplit(": ", 1)[-1]):
        binds = list(zero_derivations.BINDING.finditer(term))
        if len(binds) != 1:
            continue
        term_val = zero_derivations._number(binds[0].group(0), params)
        if term_val is None:
            continue
        signed_term = -term_val if sign in ("-", "−") else term_val
        if abs(datum_val - op_val + signed_term) <= DERIV_TOL_IN:
            return True
    return False


def datum_g10_findings(stem: str, plan: dict[str, Any]) -> list[str]:
    """Check every ``G10 L20 P1 A<the DRO A ± n>`` recovery offset in
    ``setup.datum`` against its binding, its derivation and the setup's own
    offsets."""
    params = zero_derivations._parameters(plan)
    findings: list[str] = []
    for si, setup in enumerate(plan.get("setups", ()), 1):
        datum = setup.get("datum")
        if not isinstance(datum, str) or "G10 L20" not in datum:
            continue
        where = f"{stem} Setup {si} datum"
        findings.extend(
            f"{where}: {err}" for err in zero_derivations.derivation_findings(datum, params)
        )
        op_offsets = _setup_op_offsets(setup, params)
        for m in zero_derivations.DRO_OFFSET.finditer(datum):
            axis, shown = m[1], m[0]
            number = zero_derivations.NUMBER_OFFSET.fullmatch(m[2].strip())
            if number is None:
                # n in words (``+ d``): the operator works it out on the spot.
                continue
            # A recovery offset binds a parameter rather than hardcoding a
            # numeric literal (#3648).
            if zero_derivations.BINDING.fullmatch(number[2].lstrip("+")) is None:
                findings.append(
                    f"{where}: {shown} uses a literal instead of a "
                    "{{process.*}} or {{cad.*}} binding"
                )
                continue
            # A recovery offset says where its place is (#3993): a
            # parenthesised derivation, each term of which carries one number
            # (a {{cad.*}} binding counts), whatever the offset binds.
            d = zero_derivations.DERIVATION.match(datum, m.end())
            if d is None:
                findings.append(f"{where}: {shown} has no (derivation) of its place")
                continue
            terms = zero_derivations._terms(d[1].rsplit(": ", 1)[-1])
            if any(zero_derivations._term_value(term) is None for _, term in terms):
                findings.append(f"{where}: {shown} ({d[1]}): a derivation term carries no one number")
                continue
            datum_val = _offset_value(number[1], number[2], params)
            if datum_val is None:
                continue
            total = _derivation_total(d[1], params)
            if total is not None and abs(total - datum_val) > DERIV_TOL_IN:
                findings.append(
                    f"{where}: {shown} ({d[1]}): the derivation gives {total:+.4f} in, "
                    f"not the offset's {datum_val:+.4f}"
                )
            candidates = op_offsets.get(axis, [])
            if not candidates:
                findings.append(
                    f"{where}: {shown} has no {axis} offset in this setup's operations to recover"
                )
                continue
            if not any(_recovers(datum_val, v, deriv, params) for v, deriv in candidates):
                op_vals = [round(v, 4) for v, _ in candidates]
                findings.append(
                    f"{where}: {shown} ({datum_val:+.4f} in) does not match this "
                    f"setup's {axis} offsets {op_vals}"
                )
    return findings


def _iter_plan_texts(plan: dict[str, Any]) -> list[tuple[str, str]]:
    """Yield ``(where, text)`` for every printed text field in ``plan`` (setups,
    operations, steps, inspection, holding, notes)."""
    out: list[tuple[str, str]] = []
    for si, setup in enumerate(plan.get("setups", ()), 1):
        for field in ("datum", "holding", "notes", "summary"):
            val = setup.get(field)
            if isinstance(val, str):
                out.append((f"Setup {si} {field}", val))
        for oi, op in enumerate(setup.get("operations", ()), 1):
            for field in ("instruction", "instruction_detailed", "inspection", "notes"):
                val = op.get(field)
                if isinstance(val, str):
                    out.append((f"Setup {si} op {oi} {field}", val))
            for st_i, step in enumerate(op.get("steps", ()), 1):
                if isinstance(step, dict) and isinstance(step.get("text"), str):
                    out.append((f"Setup {si} op {oi} step {st_i}", step["text"]))
    return out


def single_term_z_findings(stem: str, plan: dict[str, Any]) -> list[str]:
    """Every single-term ``G10 L20 P1 Z<val> (...{{process.k}}...)`` entry across
    all printed plan fields must match the bound process parameter with sign."""
    params = zero_derivations._parameters(plan)
    findings: list[str] = []
    for where, text in _iter_plan_texts(plan):
        for m in zero_derivations.SPAN_ENTRY.finditer(text):
            axis, raw_val = m.group(1), m.group(2)
            if axis != "Z":
                continue
            d = zero_derivations.DERIVATION.match(text, m.end())
            if d is None:
                continue
            inside = d.group(1)
            if len(zero_derivations._terms(inside)) != 1:
                continue
            if _MULTI_TERM_PROSE_RE.search(inside):
                continue
            binds = list(zero_derivations.BINDING.finditer(inside))
            if len(binds) != 1:
                continue
            entry_val = zero_derivations._number(raw_val, params)
            bound_val = zero_derivations._number(binds[0].group(0), params)
            if entry_val is None or bound_val is None:
                continue
            if abs(entry_val - bound_val) > DERIV_TOL_IN:
                findings.append(
                    f"{stem} ({where}): {m.group(0)} ({inside}) prints "
                    f"Z{entry_val:+.4f}, but {binds[0].group(0)} is {bound_val:+.4f}"
                )
    return findings


def _fr_top_frame_expected_e_holes() -> tuple[float, float, float]:
    """Derive ``(e_x_abs_in, rear_y_in, front_y_in)`` from ``fr_top_frame``'s manifest."""
    fe = export_features.requirement_manifest("fr_top_frame")["features"]
    hanger = fe["hanger_holes"]
    col_z = abs(fe["sockets"]["at"][2])
    e_x_abs_in = abs(float(hanger["x_ref"])) / IN
    rear_y_in = abs(-col_z + float(hanger["rear_station_ref"])) / IN
    front_y_in = abs(-col_z + float(hanger["front_station_ref"])) / IN
    return e_x_abs_in, rear_y_in, front_y_in


def _expected_literal_datum_coords(
    stem: str, setup_index: int, plan: dict[str, Any]
) -> list[tuple[str, str, float]] | None:
    """Authoritative ``[(axis, sign, unsigned_in), ...]`` for every plan that
    prints literal ``X``/``Y``/``Z`` coordinates in ``setup.datum``.

    Returns ``None`` for setups not in the allowlist so any newly added literal
    coordinate in any plan's ``setup.datum`` fails immediately unless bound via
    ``{{process.*}}``/``{{cad.*}}`` or derived here.
    """
    params = zero_derivations._parameters(plan)
    if stem == "dt_cone_tip_block" and setup_index == 8:
        return [("X", "", dt_cone_tip_block_spec.ADJUSTER_AXIS_HEIGHT / IN)]
    if stem == "dt_cone_tip_block" and setup_index == 9:
        return [("X", "−", dt_cone_tip_block_spec.ADJUSTER_AXIS_HEIGHT / IN)]
    if stem == "dt_cylinder_gear_tl_cam_clock_pin" and setup_index == 4:
        tip_in = (clock_pin_spec.PIN_LENGTH - clock_pin_spec.SHANK_LENGTH) / IN
        return [("Z", "−", tip_in)]
    if stem == "fr_harmonic_base" and setup_index in (10, 12):
        setup = plan["setups"][setup_index - 1]
        op_texts = "\n".join(
            op.get(f) or ""
            for op in setup.get("operations", ())
            for f in ("instruction", "instruction_detailed")
        )
        expected_z = 2.0 if setup_index == 10 else 1.3
        if f"Z{expected_z:.4f}" not in op_texts:
            return []
        return [("Z", "", expected_z)]
    if stem == "fr_top_frame" and setup_index in (17, 18, 19, 20):
        e_x, rear_y, front_y = _fr_top_frame_expected_e_holes()
        if setup_index == 17:
            return [("X", "±", e_x), ("Y", "+", rear_y), ("Y", "+", front_y)]
        # Top-up (S18, S20): rear is turned (+X), front is unturned (−X).
        # Underside-up (S19): rear is unturned (−X), front is turned (+X).
        rear_sign, front_sign = ("+", "−") if setup_index in (18, 20) else ("−", "+")
        return [
            ("X", rear_sign, e_x),
            ("Y", "+", rear_y),
            ("X", front_sign, e_x),
            ("Y", "+", front_y),
        ]
    if stem == "mg_magnifying_lever" and setup_index == 3:
        shoulder_z = params["stub_in"] - params["pilot_length_in"]
        return [("Z", "+", shoulder_z)]
    if stem == "pd_transgear_arm" and setup_index == 2:
        return [("Y", "−", params["blank_width_mm"] / 2.0 / IN)]
    if stem == "pd_transgear_arm" and setup_index == 3:
        half_plate = params["plate_width_mm"] / 2.0 / IN
        return [("Y", "−", half_plate), ("Y", "−", half_plate)]
    return None


def _norm_sign(sign: str) -> str:
    return "-" if sign in ("-", "−") else sign


def literal_datum_coord_findings(stem: str, plan: dict[str, Any]) -> list[str]:
    """Verify every literal ``X``/``Y``/``Z`` coordinate printed in ``setup.datum``."""
    findings: list[str] = []
    for si, setup in enumerate(plan.get("setups", ()), 1):
        datum = setup.get("datum")
        if not isinstance(datum, str):
            continue
        actual = _parse_literal_axes(datum)
        expected = _expected_literal_datum_coords(stem, si, plan)
        if not actual:
            if expected is not None:
                findings.append(
                    f"{stem} Setup {si} datum: expected literal coords {expected}, found none"
                )
            continue
        if expected is None:
            findings.append(
                f"{stem} Setup {si} datum: unverified literal coordinate(s) {actual}; "
                "bind via {{process.*}}/{{cad.*}} or derive from geometry"
            )
            continue
        if len(actual) != len(expected):
            findings.append(
                f"{stem} Setup {si} datum: found {len(actual)} literal coords {actual}, "
                f"expected {len(expected)} ({expected})"
            )
            continue
        for (ax, sgn, val), (eax, esgn, eval_in) in zip(actual, expected, strict=True):
            if (
                ax != eax
                or _norm_sign(sgn) != _norm_sign(esgn)
                or abs(val - eval_in) > COORD_TOL_IN
            ):
                findings.append(
                    f"{stem} Setup {si} datum: printed {ax}{sgn}{val:.4f}, "
                    f"geometry gives {eax}{esgn}{eval_in:.4f}"
                )
    return findings


def _resolve_cad_binding_mm(key: str, features: dict[str, Any]) -> float | None:
    """Resolve a ``{{cad.<key>}}`` scalar length/coordinate to millimetres from
    ``features["features"]``."""
    is_in = key.endswith("_in")
    base = key[:-3] if key.endswith(("_mm", "_in")) else key
    feat_map = features.get("features", {})
    for feat_name, feat in feat_map.items():
        if not isinstance(feat, dict) or not base.startswith(f"{feat_name}_"):
            continue
        suffix = base[len(feat_name) + 1 :]
        raw: float | None = None
        if suffix == "x" and isinstance(feat.get("at"), (list, tuple)) and len(feat["at"]) >= 1:
            raw = float(feat["at"][0])
        elif suffix == "y" and isinstance(feat.get("at"), (list, tuple)) and len(feat["at"]) >= 2:
            raw = float(feat["at"][1])
        elif f"{suffix}_nominal" in feat and isinstance(feat[f"{suffix}_nominal"], (int, float)):
            raw = float(feat[f"{suffix}_nominal"])
        elif suffix in feat and isinstance(feat[suffix], (int, float)):
            raw = float(feat[suffix])
        if raw is not None:
            # Feature manifests store values in mm; *_in template bindings divide by 25.4
            # for display, so raw is already in mm regardless of key suffix.
            _ = is_in
            return raw
    return None


def _resolve_datum_expr_mm(
    sign: str, expr: str, params: dict[str, float], features: dict[str, Any]
) -> float | None:
    """Resolve a datum coordinate expression (literal inches, ``{{cad.*}}``, or
    ``{{process.*}}``) to millimetres, preserving its leading sign."""
    val_mm: float | None = None
    cad_m = _CAD_TOKEN_RE.match(expr)
    proc_m = _PROC_TOKEN_RE.match(expr)
    if cad_m is not None:
        val_mm = _resolve_cad_binding_mm(cad_m.group(1), features)
    elif proc_m is not None:
        key = proc_m.group(1)
        if key in params:
            val_mm = params[key] if key.endswith("_mm") else params[key] * IN
    else:
        val_mm = float(expr) * IN
    if val_mm is None:
        return None
    return -val_mm if sign in ("-", "−") else val_mm


def _program_hole_centres_mm(ctx: dict[str, Any], program: str) -> list[tuple[float, float]]:
    """Return paired ``(x_mm, y_mm)`` hole centres declared in ``ctx['expect']``
    for ``program`` (matching ``program`` or ``program@<section>``)."""
    centres: list[tuple[float, float]] = []
    for entry in ctx.get("expect", ()):
        if not isinstance(entry, (list, tuple)) or len(entry) < 3:
            continue
        prog_name, check_kind, kw = entry[0], entry[1], entry[2]
        if check_kind != "holes" or not isinstance(kw, dict):
            continue
        if prog_name != program and not str(prog_name).startswith(f"{program}@"):
            continue
        for item in kw.get("centres", ()):
            if (
                isinstance(item, (list, tuple))
                and len(item) >= 2
                and all(isinstance(n, (int, float)) for n in item[:2])
            ):
                centres.append((float(item[0]), float(item[1])))
    return centres


def _program_side_pass_finals_mm(
    ctx: dict[str, Any], program: str, axis: str
) -> list[float]:
    """Return exact finish-pass ``final`` positions (mm) declared in ``ctx['expect']``
    ``side_passes`` for ``program`` and ``axis``."""
    finals: list[float] = []
    for entry in ctx.get("expect", ()):
        if not isinstance(entry, (list, tuple)) or len(entry) < 3:
            continue
        prog_name, check_kind, kw = entry[0], entry[1], entry[2]
        if check_kind != "side_passes" or not isinstance(kw, dict):
            continue
        if prog_name != program and not str(prog_name).startswith(f"{program}@"):
            continue
        if kw.get("axis") == axis and isinstance(kw.get("final"), (int, float)):
            finals.append(float(kw["final"]))
    return finals


def _has_paired_xy(
    centres: list[tuple[float, float]], x_mm: float, y_mm: float
) -> bool:
    return any(
        abs(cx - x_mm) <= MM_TOL and abs(cy - y_mm) <= MM_TOL
        for cx, cy in centres
    )


def _datum_xy_pairs_mm(
    datum: str, params: dict[str, float], features: dict[str, Any]
) -> list[tuple[float, float]]:
    """Parse every ``X<expr> Y<expr>`` and ``X ±<expr>`` coordinate printed in ``datum``."""
    pairs: list[tuple[float, float]] = []
    for m in _XY_PAIR_RE.finditer(datum):
        x_mm = _resolve_datum_expr_mm(m.group(1), m.group(2), params, features)
        y_mm = _resolve_datum_expr_mm(m.group(3), m.group(4), params, features)
        if x_mm is not None and y_mm is not None:
            pairs.append((x_mm, y_mm))
    for m in _X_PM_RE.finditer(datum):
        x_mm = _resolve_datum_expr_mm(m.group(1), m.group(2), params, features)
        if x_mm is not None:
            pairs.append((x_mm, 0.0))
            pairs.append((-x_mm, 0.0))
    return pairs


# Target (setup_index_1based, program_name, min_expected_pairs) for CAM plans
# whose setup.datum prints XY hole/jog recovery coordinates.
_CAM_HOLE_RECOVERY_SPECS: dict[str, tuple[tuple[int, str, int], ...]] = {
    "dt_crank_hub": ((3, "dt-crank-hub-01-pin-hole", 1),),
    "dt_cylinder_gear_tl_cam_fixture": (
        (4, "dt-cylinder-gear-tl-cam-fixture-01-holes", 2),
    ),
    "pd_transgear_disc_hub": (
        (3, "pd-transgear-disc-hub-01-flange-holes", 1),
        (4, "pd-transgear-disc-hub-02-set-screw", 1),
    ),
    "pd_transgear_drive_collar": ((2, "pd-transgear-drive-collar-01-holes", 3),),
}


def cam_recovery_coord_findings(
    stem: str,
    plan: dict[str, Any],
    ctx: dict[str, Any],
    features: dict[str, Any],
) -> list[str]:
    """Parse disturbance-recovery coordinates directly from ``setup.datum`` and
    verify them against the target program's scoped ``context()['expect']`` geometry."""
    params = zero_derivations._parameters(plan)
    findings: list[str] = []

    if stem == "ch_rocker_strap_tl_sub_plate":
        # The recovery's Y offset typed after the probe widget's Y zero on the
        # finished front edge: `G10 L20 P1 Y<the DRO Y − {{process.…}}>` puts
        # that edge at the signed binding.
        datum = plan["setups"][1].get("datum", "")
        g10_y = _DRO_OFFSET_Y_RE.findall(datum)
        if len(g10_y) != 1 or zero_derivations.SPAN_ENTRY.search(datum) is not None:
            findings.append(
                f"{stem}: Setup 2 datum expected one G10 L20 P1 Y<the DRO Y ± binding> "
                f"recovery entry, found {g10_y!r}"
            )
            return findings
        sign, expr = g10_y[0]
        y_front_mm = _resolve_datum_expr_mm(sign, expr, params, features)
        if y_front_mm is None:
            findings.append(
                f"{stem}: Setup 2 datum Y recovery binding {expr!r} could not be resolved"
            )
            return findings
        cutter_r = params["half_cutter_dia_mm"] / 2.0
        expected_pass_mm = y_front_mm - cutter_r
        finals = _program_side_pass_finals_mm(
            ctx, "ch-rocker-strap-tl-sub-plate-01-edges", "Y"
        )
        if not any(abs(v - expected_pass_mm) <= MM_TOL for v in finals):
            findings.append(
                f"{stem}: Setup 2 datum finished-edge recovery ({sign}{expr}) implies "
                f"front-edge finish pass at Y{expected_pass_mm:.3f} mm, not in "
                f"ch-rocker-strap-tl-sub-plate-01-edges Y side_passes finals {finals}"
            )
        return findings

    for setup_idx, program, min_pairs in _CAM_HOLE_RECOVERY_SPECS.get(stem, ()):
        datum = plan["setups"][setup_idx - 1].get("datum", "")
        pairs = _datum_xy_pairs_mm(datum, params, features)
        if len(pairs) < min_pairs:
            findings.append(
                f"{stem}: Setup {setup_idx} datum parsed {len(pairs)} XY coordinate(s), "
                f"expected at least {min_pairs}"
            )
            continue
        centres = _program_hole_centres_mm(ctx, program)
        for x_mm, y_mm in pairs:
            if not _has_paired_xy(centres, x_mm, y_mm):
                findings.append(
                    f"{stem}: Setup {setup_idx} datum coordinate "
                    f"(X{x_mm:.3f}, Y{y_mm:.3f}) mm not in {program} hole centres {centres}"
                )
    return findings


@pytest.mark.parametrize("stem", _process_plans.TRAVELER_STEMS)
def test_datum_recovery_offsets_bind_parameters_and_match_setup_offsets(
    stem: str,
) -> None:
    assert datum_g10_findings(stem, _load_plan(stem)) == []


@pytest.mark.parametrize("stem", _process_plans.TRAVELER_STEMS)
def test_single_term_z_entries_match_cited_process_parameter(stem: str) -> None:
    assert single_term_z_findings(stem, _load_plan(stem)) == []


@pytest.mark.parametrize("stem", _process_plans.TRAVELER_STEMS)
def test_every_literal_xyz_coordinate_in_datum_matches_geometry(stem: str) -> None:
    assert literal_datum_coord_findings(stem, _load_plan(stem)) == []


def test_sub_plate_work_zeros_match_plate_geometry() -> None:
    """Every Setup 2 and Setup 3 work-zero offset on MHA-CH-13-TL-01 (including
    the #3648 finished-edge datum recovery entry) matches the plate spec: each
    is the touched face's distance from its zero, typed after the probe
    widget's zero on that face."""
    plan = _load_plan("ch_rocker_strap_tl_sub_plate")
    p = plan["parameters"]
    assert p["sp_left_end_mm"] == pytest.approx(-sub_plate_spec.LEFT_END_X, abs=1e-4)
    assert p["sp01_front_edge_mm"] == pytest.approx(
        -sub_plate_spec.FRONT_EDGE_Y + p["edge_stock_mm"], abs=1e-4
    )
    assert p["sp01_front_finished_mm"] == pytest.approx(
        -sub_plate_spec.FRONT_EDGE_Y, abs=1e-4
    )
    assert p["sp01_table_z_mm"] == pytest.approx(
        p["block_height_mm"] - sub_plate_spec.UNDERSIDE_Z, abs=1e-4
    )
    assert p["sp02_back_edge_mm"] == pytest.approx(sub_plate_spec.BACK_EDGE_Y, abs=1e-4)
    assert p["sp02_parallel_z_mm"] == pytest.approx(
        -sub_plate_spec.UNDERSIDE_Z, abs=1e-4
    )


# An E hole's middle as fr_top_frame's pick-ups print it (Reading a size):
# "the middle at X-.5906 (…), then at Y3.5560" or "middle X.5906 Y3.5560".
_E_HOLE_MIDDLE_RE = re.compile(r"\b(?:middle(?: at)?|then at)\s+((?:[XY][+−-]?\d*\.\d+\s*)+)")
_E_HOLE_AXIS_RE = re.compile(r"([XY])([+−-]?\d*\.\d+)")


def _fr_top_frame_e_hole_middles(
    setup: dict[str, Any], fields: tuple[str, ...] = ("instruction", "instruction_detailed")
) -> dict[str, list[float]]:
    """Map axis -> every E-hole middle coordinate ``setup``'s operations print."""
    by_axis: dict[str, list[float]] = {}
    for op in setup.get("operations", ()):
        for field in fields:
            text = op.get(field)
            if not isinstance(text, str):
                continue
            for span in _E_HOLE_MIDDLE_RE.finditer(text):
                for axis, raw in _E_HOLE_AXIS_RE.findall(span.group(1)):
                    by_axis.setdefault(axis, []).append(float(raw.replace("−", "-")))
    return by_axis


def test_fr_top_frame_e_hole_touch_offs_match_datum_signs() -> None:
    """S18 and S19 pick-ups' front E-hole middles (Reading a size, X then Y)
    match S18/S19 datum signs, in the pro instruction and the detailed one."""
    plan = _load_plan("fr_top_frame")
    e_x, _rear_y, front_y = _fr_top_frame_expected_e_holes()
    for setup_idx, expected_front_x in ((18, -e_x), (19, +e_x)):
        middles = _fr_top_frame_e_hole_middles(plan["setups"][setup_idx - 1])
        xs, ys = middles.get("X", []), middles.get("Y", [])
        assert any(abs(v - expected_front_x) <= COORD_TOL_IN for v in xs), (
            f"fr_top_frame S{setup_idx}: expected front E-hole X{expected_front_x:+.4f}, got {xs}"
        )
        assert any(abs(v - front_y) <= COORD_TOL_IN for v in ys), (
            f"fr_top_frame S{setup_idx}: expected front E-hole Y{front_y:+.4f}, got {ys}"
        )
    # Setup 19's pro instruction ("Front E hole's middle X.5906 Y3.5560")
    # must itself carry the middle (not only instruction_detailed).
    s19_inst = _fr_top_frame_e_hole_middles(plan["setups"][18], ("instruction",))
    assert any(abs(v - (+e_x)) <= COORD_TOL_IN for v in s19_inst.get("X", ()))
    assert any(abs(v - front_y) <= COORD_TOL_IN for v in s19_inst.get("Y", ()))


@pytest.mark.parametrize(
    "stem",
    (
        "ch_rocker_strap_tl_sub_plate",
        "dt_crank_hub",
        "dt_cylinder_gear_tl_cam_fixture",
        "pd_transgear_disc_hub",
        "pd_transgear_drive_collar",
    ),
)
def test_cam_datum_recovery_coordinates_match_recipe_geometry(stem: str) -> None:
    plan = _load_plan(stem)
    shop = _process_plans.load_shop()
    recipe = _cam_programs.load_recipe(stem)
    features = export_features.requirement_manifest(stem)
    ctx = recipe.context(features, plan, shop, f"{stem}.step")
    assert cam_recovery_coord_findings(stem, plan, ctx, features) == []


def test_drifted_datum_recovery_values_are_caught() -> None:
    """Synthetic negative tests: literal datum offset, drifted binding,
    flipped sign, stale derivation, sign-flipped single-term Z skim (including
    in inspection), unverified literal coordinate, flipped datum sign, and
    mutated setup.datum CAM recovery bindings/signs/axes must all fail."""

    # 1-3. A datum recovery offset (#3648): n bound, its derivation's place n,
    # and n the setup's own offset, or that offset less a bound stock term.
    def offset_plan(entry: str) -> dict[str, Any]:
        return {
            "parameters": {
                "y_edge_mm": 64.516,
                "y_finished_mm": 63.5,
                "y_wrong_mm": 62.5,
                "edge_stock_mm": 1.016,
            },
            "setups": [
                {
                    "datum": f"Moved: repeat the first operation; on a finished edge {entry}.",
                    "operations": [
                        {
                            "instruction": (
                                "Zero tab Y, corner BL, on the front edge; then "
                                "`G10 L20 P1 Y<the DRO Y − {{process.y_edge_mm:in.4dot}}>` "
                                "(front edge at −2.5000 − edge stock {{process.edge_stock_mm:in.4dot}})."
                            )
                        }
                    ],
                }
            ],
        }

    finished = "`G10 L20 P1 Y<the DRO Y − {{process.y_finished_mm:in.4dot}}>` (front edge at −2.5000)"
    assert datum_g10_findings("synthetic_part", offset_plan(finished)) == []
    # 1. A literal n, even one its derivation repeats, is refused.
    found_literal = datum_g10_findings(
        "synthetic_part", offset_plan("`G10 L20 P1 Y<the DRO Y − .5000>` (front edge at −.5000)")
    )
    assert any("uses a literal instead of" in err for err in found_literal)
    # 2. A drifted binding or a flipped sign matches none of the setup's offsets.
    for drifted in (
        finished.replace("y_finished_mm", "y_wrong_mm").replace("−2.5000", "−2.4606"),
        finished.replace("Y − {{", "Y + {{").replace("−2.5000", "+2.5000"),
    ):
        found = datum_g10_findings("synthetic_part", offset_plan(drifted))
        assert any("does not match this setup's Y offsets" in err for err in found), drifted
    # 3. A derivation that names a place other than n is caught.
    found_stale = datum_g10_findings("synthetic_part", offset_plan(finished.replace("−2.5000", "−2.4000")))
    assert any("the derivation gives" in err for err in found_stale)
    # 3b. A missing derivation, or a term in it with no one number, even
    # beside a numbered term or on a {{cad.*}} offset (#4482).
    found_bare = datum_g10_findings(
        "synthetic_part", offset_plan(finished.removesuffix(" (front edge at −2.5000)"))
    )
    assert any("has no (derivation)" in err for err in found_bare)
    for wordy in (
        finished.replace("−2.5000", "the front edge"),
        finished.replace("−2.5000", "−2.4000 − edge stock"),
        finished.replace("process.y_finished_mm", "cad.y_finished_mm").replace("−2.5000", "the front edge"),
    ):
        found_wordy = datum_g10_findings("synthetic_part", offset_plan(wordy))
        assert any("a derivation term carries no one number" in err for err in found_wordy), wordy
    # The per-plan scan reaches the sub-plate's real recovery offset.
    literal_sub = copy.deepcopy(_load_plan("ch_rocker_strap_tl_sub_plate"))
    literal_sub["setups"][1]["datum"] = literal_sub["setups"][1]["datum"].replace(
        "{{process.sp01_front_finished_mm:in.4dot}}", "2.5000"
    )
    found_sub_literal = datum_g10_findings("ch_rocker_strap_tl_sub_plate", literal_sub)
    assert any("Setup 2 datum" in err and "uses a literal" in err for err in found_sub_literal)

    # 4. Single-term Z sign flip (even inside inspection with hyphenated "#4-40") is caught.
    flipped_z_plan = {
        "parameters": {"seat_skim_mm": 0.508},
        "setups": [
            {
                "operations": [
                    {
                        "inspection": "`G10 L20 P1 Z-.0200` (the #4-40 {{process.seat_skim_mm:in.3dot}} skim)."
                    }
                ]
            }
        ],
    }
    found_z = single_term_z_findings("synthetic_part", flipped_z_plan)
    assert len(found_z) == 1 and "prints Z-0.0200" in found_z[0]

    # 5. Unverified literal coordinate added to setup.datum is caught.
    unverified_plan = {
        "parameters": {},
        "setups": [{"datum": "Program foo-01. Hole at X 1.2345."}],
    }
    found_unverified = literal_datum_coord_findings("synthetic_part", unverified_plan)
    assert any("unverified literal coordinate" in err for err in found_unverified)

    # 6. Flipped sign on fr_top_frame S18 rear AND drifted S17 front Y are caught.
    top_frame = copy.deepcopy(_load_plan("fr_top_frame"))
    top_frame["setups"][17]["datum"] = top_frame["setups"][17]["datum"].replace(
        "rear: X +.5906", "rear: X −.5906"
    )
    top_frame["setups"][16]["datum"] = top_frame["setups"][16]["datum"].replace(
        "+3.5560", "+3.5999"
    )
    found_tf = literal_datum_coord_findings("fr_top_frame", top_frame)
    assert any("Setup 18 datum" in err for err in found_tf)
    assert any("Setup 17 datum" in err for err in found_tf)

    # 7. Mutating setup.datum directly (wrong binding on sub-plate; flipped sign on
    #    dt_crank_hub; swapped X/Y on dt_cylinder_gear_tl_cam_fixture) is caught.
    sub_plan = copy.deepcopy(_load_plan("ch_rocker_strap_tl_sub_plate"))
    sub_plan["setups"][1]["datum"] = sub_plan["setups"][1]["datum"].replace(
        "sp01_front_finished_mm", "sp01_front_edge_mm"
    )
    sub_ctx = {
        "expect": [
            [
                "ch-rocker-strap-tl-sub-plate-01-edges",
                "side_passes",
                {"axis": "Y", "final": -69.85, "raw": -70.866},
            ]
        ]
    }
    found_sub = cam_recovery_coord_findings(
        "ch_rocker_strap_tl_sub_plate", sub_plan, sub_ctx, {}
    )
    assert len(found_sub) == 1 and "sp01_front_edge_mm" in found_sub[0]
    # Flipping the recovery offset's sign (front edge behind Y0) is caught too.
    flipped_sub = copy.deepcopy(_load_plan("ch_rocker_strap_tl_sub_plate"))
    flipped_sub["setups"][1]["datum"] = flipped_sub["setups"][1]["datum"].replace(
        "Y<the DRO Y − {{process.sp01_front_finished_mm", "Y<the DRO Y + {{process.sp01_front_finished_mm"
    )
    found_flip = cam_recovery_coord_findings(
        "ch_rocker_strap_tl_sub_plate", flipped_sub, sub_ctx, {}
    )
    assert len(found_flip) == 1 and "implies front-edge finish pass" in found_flip[0]

    hub_plan = copy.deepcopy(_load_plan("dt_crank_hub"))
    hub_plan["setups"][2]["datum"] = hub_plan["setups"][2]["datum"].replace(
        "X{{cad.pin_hole_station_mm:in.4dot}}",
        "X-{{cad.pin_hole_station_mm:in.4dot}}",
    )
    hub_fe = export_features.requirement_manifest("dt_crank_hub")
    hub_ctx = {
        "expect": [
            ["dt-crank-hub-01-pin-hole@0", "holes", {"centres": [[13.462, 0.0]]}]
        ]
    }
    found_hub = cam_recovery_coord_findings("dt_crank_hub", hub_plan, hub_ctx, hub_fe)
    assert len(found_hub) == 1 and "-13.462" in found_hub[0]

    cam_fix_plan = copy.deepcopy(_load_plan("dt_cylinder_gear_tl_cam_fixture"))
    cam_fix_plan["setups"][3]["datum"] = cam_fix_plan["setups"][3]["datum"].replace(
        "X{{cad.clock_pin_hole_station_x_mm:in.4dot}} Y{{cad.clock_pin_hole_station_y_mm:in.4dot}}",
        "X{{cad.clock_pin_hole_station_y_mm:in.4dot}} Y{{cad.clock_pin_hole_station_x_mm:in.4dot}}",
    )
    cam_fix_fe = export_features.requirement_manifest("dt_cylinder_gear_tl_cam_fixture")
    cam_fix_ctx = {
        "expect": [
            [
                "dt-cylinder-gear-tl-cam-fixture-01-holes@0",
                "holes",
                {"centres": [[0.0, -8.641], [-1.798, 23.505]]},
            ]
        ]
    }
    found_swapped = cam_recovery_coord_findings(
        "dt_cylinder_gear_tl_cam_fixture", cam_fix_plan, cam_fix_ctx, cam_fix_fe
    )
    assert len(found_swapped) == 1 and "X23.505" in found_swapped[0]
