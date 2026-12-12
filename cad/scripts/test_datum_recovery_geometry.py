"""Datum recovery and setup-datum coordinates match plan parameters and program geometry (#3648).

Follow-up to #3521 (home-once, 578cf89bf0): ``test_traveler_zero_derivations``
checks that the terms inside a ``G10 L20 P1`` parenthetical sum to the entry,
and ``test_traveler_bindings`` checks that template tokens resolve, but neither
verified printed datum-recovery values against their setup's touch-off ops,
part specs, or CAM recipe geometry.

This module enforces four seat-free, FreeCAD-free checks across every enrolled
``cad/process/<stem>/plan.toml``:

1. Any ``G10 L20 P1`` recovery entry in ``setup.datum`` must be template-bound
   (never a raw numeric literal), pass zero-derivation validation, and match
   that setup's own touch-off ``G10 L20 P1`` on the same axis (either identical
   or offset by an explicit stock/skim parameter in the op's derivation).
2. Any single-term ``G10 L20 P1 Z<value> (...{{process.*}}...)`` entry across
   all setups and operations must equal the cited process parameter (closing
   the single-term Z blind spot in ``test_traveler_zero_derivations``).
3. Every literal ``X``/``Y``/``Z`` coordinate printed in any ``setup.datum``
   (outside ``{{...}}`` bindings) must match its authoritative geometric source
   (part spec, requirement manifest, plan parameters, or setup touch-off ops);
   any new unverified literal fails immediately.
4. For ``ch_rocker_strap_tl_sub_plate`` and every CAM plan whose ``setup.datum``
   prints a disturbance-recovery work-zero or re-clocking coordinate, the
   printed coordinate matches the recipe's offline ``context()`` program
   geometry (and for the sub-plate, all seven ``sp01_*``/``sp02_*`` work-zero
   parameters match ``ch_rocker_strap_tl_sub_plate_spec`` and the inventory
   probe radius).
"""

from __future__ import annotations

import copy
import re
import tomllib
from typing import Any

import pytest

import _cam_programs
import _process_plans
import _shop_equipment
import ch_rocker_strap_tl_sub_plate_spec as sub_plate_spec
import dt_cone_tip_block_spec
import dt_cylinder_gear_tl_cam_clock_pin_spec as clock_pin_spec
import export_features
import test_traveler_zero_derivations as zero_derivations

IN = 25.4
COORD_TOL_IN = 0.0005
DERIV_TOL_IN = 0.00015

# Literal axis coordinate in setup.datum outside {{...}} template tokens:
# e.g. "X 1.5000", "X −.5906", "Y +3.5491", "Z−.0900", "Y-2.5571".
_LITERAL_AXIS_RE = re.compile(
    r"(?<![A-Za-z0-9_{])([XYZ])\s*([±+−-]?)\s*(\d*\.\d+)(?![A-Za-z0-9_}])"
)
_WORD_RE = re.compile(r"([XYZ])(-?\d+(?:\.\d+)?)")
_ADDITIVE_PHRASE_RE = re.compile(
    r"\b(?:plus|minus|less)\b|[+−-]\s*(?:\d|\.\d|\{\{)", re.IGNORECASE
)


def _probe_radius_mm() -> float:
    return (
        float(_shop_equipment.load()["cnc"]["touch-probe"]["effective_tip_dia_mm"])
        / 2.0
    )


def _load_plan(stem: str) -> dict[str, Any]:
    return tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))


def _parse_literal_axes(text: str) -> list[tuple[str, str, float]]:
    """Return ``(axis, sign, unsigned_value)`` for every literal axis coordinate in ``text``."""
    stripped = re.sub(r"\{\{[^}]*\}\}", "<BIND>", text)
    return [
        (m.group(1), m.group(2), float(m.group(3)))
        for m in _LITERAL_AXIS_RE.finditer(stripped)
    ]


def _setup_op_g10_entries(
    setup: dict[str, Any], params: dict[str, float]
) -> dict[str, list[tuple[float, str]]]:
    """Map axis -> list of ``(value_in, derivation_text)`` for every G10 L20 P1 in ``setup``'s ops."""
    by_axis: dict[str, list[tuple[float, str]]] = {}
    for op in setup.get("operations", ()):
        for field in ("instruction", "instruction_detailed"):
            text = op.get(field)
            if not isinstance(text, str):
                continue
            for m in zero_derivations.SPAN_ENTRY.finditer(text):
                axis, raw_val = m.group(1), m.group(2)
                num = zero_derivations._number(raw_val, params)
                if num is None:
                    continue
                d = zero_derivations.DERIVATION.match(text, m.end())
                deriv = d.group(1) if d else ""
                by_axis.setdefault(axis, []).append((num, deriv))
    return by_axis


def datum_g10_findings(stem: str, plan: dict[str, Any]) -> list[str]:
    """Check every ``G10 L20 P1`` entry in ``setup.datum`` against template binding
    and the setup's own touch-off operations."""
    params = zero_derivations._parameters(plan)
    findings: list[str] = []
    for si, setup in enumerate(plan.get("setups", ()), 1):
        datum = setup.get("datum")
        if not isinstance(datum, str) or "G10 L20" not in datum:
            continue
        findings.extend(
            f"{stem} Setup {si} datum: {err}"
            for err in zero_derivations.derivation_findings(datum, params)
        )
        op_entries = _setup_op_g10_entries(setup, params)
        for m in zero_derivations.SPAN_ENTRY.finditer(datum):
            axis, raw_val = m.group(1), m.group(2)
            # Recovery G10 L20 entries in setup.datum must bind a parameter rather
            # than hardcode a numeric literal (#3648).
            if zero_derivations.BINDING.fullmatch(raw_val) is None:
                findings.append(
                    f"{stem} Setup {si} datum: {m.group(0)} uses a literal instead of a "
                    "{{process.*}} or {{cad.*}} binding"
                )
            datum_val = zero_derivations._number(raw_val, params)
            if datum_val is None:
                continue
            candidates = op_entries.get(axis, [])
            if not candidates:
                findings.append(
                    f"{stem} Setup {si} datum: {m.group(0)} has no matching {axis} "
                    "G10 L20 P1 touch-off in this setup's operations"
                )
                continue
            matched = False
            for op_val, op_deriv in candidates:
                if abs(datum_val - op_val) <= DERIV_TOL_IN:
                    matched = True
                    break
                # Allow a finished-face recovery entry that differs from the raw-stock
                # touch-off by a single process parameter named in the op's derivation
                # (e.g. edge_stock_mm removed before the recovery touch).
                for bm in zero_derivations.BINDING.finditer(op_deriv):
                    offset = zero_derivations._number(bm.group(0), params)
                    if offset is not None and (
                        abs(abs(datum_val - op_val) - abs(offset)) <= DERIV_TOL_IN
                    ):
                        matched = True
                        break
                if matched:
                    break
            if not matched:
                op_vals = [round(v, 4) for v, _ in candidates]
                findings.append(
                    f"{stem} Setup {si} datum: {m.group(0)} ({datum_val:+.4f} in) does not "
                    f"match this setup's touch-off {axis} entries {op_vals}"
                )
    return findings


def single_term_z_findings(stem: str, plan: dict[str, Any]) -> list[str]:
    """Every single-term ``G10 L20 P1 Z<val> (...{{process.k}}...)`` entry must
    match the bound process parameter (closes the single-term Z blind spot)."""
    params = zero_derivations._parameters(plan)
    findings: list[str] = []
    for si, setup in enumerate(plan.get("setups", ()), 1):
        sources: list[tuple[str, str]] = []
        if isinstance(setup.get("datum"), str):
            sources.append(("datum", setup["datum"]))
        for oi, op in enumerate(setup.get("operations", ()), 1):
            for field in ("instruction", "instruction_detailed"):
                if isinstance(op.get(field), str):
                    sources.append((f"op {oi} {field}", op[field]))
        for where, text in sources:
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
                if _ADDITIVE_PHRASE_RE.search(inside):
                    continue
                binds = list(zero_derivations.BINDING.finditer(inside))
                if len(binds) != 1:
                    continue
                entry_val = zero_derivations._number(raw_val, params)
                bound_val = zero_derivations._number(binds[0].group(0), params)
                if entry_val is None or bound_val is None:
                    continue
                if abs(abs(entry_val) - abs(bound_val)) > DERIV_TOL_IN:
                    findings.append(
                        f"{stem} Setup {si} ({where}): {m.group(0)} ({inside}) prints "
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
        # Probe touch height on Z must match the setup's own touch-off op.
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
            return [("X", "±", e_x), ("Y", "+", rear_y)]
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


def _context_coords_mm(ctx: dict[str, Any]) -> dict[str, list[float]]:
    """Collect all X/Y/Z coordinates (mm) from a CAM recipe's ``context()``."""
    coords: dict[str, set[float]] = {"X": set(), "Y": set(), "Z": set()}

    def walk(obj: Any) -> None:
        if isinstance(obj, str):
            for ax, val in _WORD_RE.findall(obj):
                coords[ax].add(float(val))
        elif isinstance(obj, dict):
            for key, val in obj.items():
                if key == "at" and isinstance(val, (list, tuple)) and len(val) >= 2:
                    if isinstance(val[0], (int, float)):
                        coords["X"].add(float(val[0]))
                    if isinstance(val[1], (int, float)):
                        coords["Y"].add(float(val[1]))
                    if len(val) >= 3 and isinstance(val[2], (int, float)):
                        coords["Z"].add(float(val[2]))
                elif key in ("holes", "centres", "centers") and isinstance(
                    val, (list, tuple)
                ):
                    for item in val:
                        if (
                            isinstance(item, (list, tuple))
                            and len(item) >= 2
                            and all(isinstance(n, (int, float)) for n in item[:2])
                        ):
                            coords["X"].add(float(item[0]))
                            coords["Y"].add(float(item[1]))
                        else:
                            walk(item)
                else:
                    walk(val)
        elif isinstance(obj, (list, tuple)):
            for item in obj:
                walk(item)

    walk(ctx.get("jobs"))
    walk(ctx.get("expect"))
    return {ax: sorted(vals) for ax, vals in coords.items()}


def _has_coord_in(
    coords_mm: list[float], target_in: float, tol_in: float = 0.001
) -> bool:
    target_mm = target_in * IN
    return any(abs(v - target_mm) <= tol_in * IN for v in coords_mm)


def cam_recovery_coord_findings(
    stem: str,
    plan: dict[str, Any],
    ctx: dict[str, Any],
    features: dict[str, Any],
) -> list[str]:
    """Verify disturbance-recovery coordinates in ``setup.datum`` against the
    recipe's offline ``context()`` program geometry."""
    coords = _context_coords_mm(ctx)
    params = zero_derivations._parameters(plan)
    probe_r = _probe_radius_mm()
    f = features.get("features", {})
    findings: list[str] = []

    if stem == "ch_rocker_strap_tl_sub_plate":
        # Setup 2 datum recovery touches the finished front edge: the cutter centre
        # on the front edge finish pass runs half_cutter_dia_mm/2 outside y_front.
        y_front_mm = params["sp01_y_finished_set_mm"] + probe_r
        cutter_r = params["half_cutter_dia_mm"] / 2.0
        expected_pass_in = (y_front_mm - cutter_r) / IN
        if not _has_coord_in(coords["Y"], expected_pass_in):
            findings.append(
                f"{stem}: Setup 2 datum finished-edge recovery implies front-edge pass at "
                f"Y{expected_pass_in:+.4f}, not found in recipe context"
            )
        return findings

    if stem == "dt_crank_hub":
        x_in = float(f["pin_hole"]["station_nominal"]) / IN
        if not (_has_coord_in(coords["X"], x_in) and _has_coord_in(coords["Y"], 0.0)):
            findings.append(
                f"{stem}: Setup 3 datum recovery jog X{x_in:.4f} Y0 not in recipe context"
            )
        return findings

    if stem == "dt_cylinder_gear_tl_cam_fixture":
        stub_y = float(f["stub_hole"]["offset_nominal"]) / IN
        pin_x = float(f["clock_pin_hole"]["station_x_nominal"]) / IN
        pin_y = float(f["clock_pin_hole"]["station_y_nominal"]) / IN
        if not (_has_coord_in(coords["X"], 0.0) and _has_coord_in(coords["Y"], stub_y)):
            findings.append(
                f"{stem}: Setup 4 stub hole X0 Y{stub_y:.4f} not in recipe context"
            )
        if not (
            _has_coord_in(coords["X"], pin_x) and _has_coord_in(coords["Y"], pin_y)
        ):
            findings.append(
                f"{stem}: Setup 4 clock-pin hole X{pin_x:.4f} Y{pin_y:.4f} not in recipe context"
            )
        return findings

    if stem == "pd_transgear_disc_hub":
        x_in = float(f["flange_hole_1"]["at"][0]) / IN
        if not (_has_coord_in(coords["X"], x_in) and _has_coord_in(coords["Y"], 0.0)):
            findings.append(
                f"{stem}: Setup 3 datum recovery jog X{x_in:.4f} Y0 not in recipe context"
            )
        return findings

    if stem == "pd_transgear_drive_collar":
        x_in = float(f["dowel_a"]["offset_nominal"]) / IN
        for sign in (1.0, -1.0):
            if not (
                _has_coord_in(coords["X"], sign * x_in)
                and _has_coord_in(coords["Y"], 0.0)
            ):
                findings.append(
                    f"{stem}: Setup 2 datum recovery dowel X{sign * x_in:+.4f} Y0 not in recipe context"
                )
        return findings

    return findings


@pytest.mark.parametrize("stem", _process_plans.TRAVELER_STEMS)
def test_datum_g10_entries_bind_parameters_and_match_setup_touch_offs(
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
    """Every Setup 2 and Setup 3 work-zero parameter on MHA-CH-13-TL-01 (including
    the #3648 finished-edge datum recovery entry) matches the plate spec and
    inventory probe radius."""
    plan = _load_plan("ch_rocker_strap_tl_sub_plate")
    p = plan["parameters"]
    probe_r = _probe_radius_mm()
    assert p["probe_radius_mm"] == pytest.approx(probe_r, abs=1e-6)
    assert p["sp01_x_set_mm"] == pytest.approx(
        sub_plate_spec.LEFT_END_X - probe_r, abs=1e-4
    )
    assert p["sp01_y_set_mm"] == pytest.approx(
        sub_plate_spec.FRONT_EDGE_Y - p["edge_stock_mm"] - probe_r, abs=1e-4
    )
    assert p["sp01_y_finished_set_mm"] == pytest.approx(
        sub_plate_spec.FRONT_EDGE_Y - probe_r, abs=1e-4
    )
    assert p["sp01_table_z_mm"] == pytest.approx(
        p["block_height_mm"] - sub_plate_spec.UNDERSIDE_Z, abs=1e-4
    )
    assert p["sp02_x_set_mm"] == pytest.approx(
        sub_plate_spec.LEFT_END_X - probe_r, abs=1e-4
    )
    assert p["sp02_y_set_mm"] == pytest.approx(
        sub_plate_spec.BACK_EDGE_Y - probe_r, abs=1e-4
    )
    assert p["sp02_parallel_z_mm"] == pytest.approx(
        -sub_plate_spec.UNDERSIDE_Z, abs=1e-4
    )


def test_fr_top_frame_e_hole_touch_offs_match_datum_signs() -> None:
    """S18 and S19 touch-off ops' E-hole G10 L20 entries match S18/S19 datum signs."""
    plan = _load_plan("fr_top_frame")
    e_x, _rear_y, front_y = _fr_top_frame_expected_e_holes()
    for setup_idx, expected_front_x in ((18, -e_x), (19, +e_x)):
        op_entries = _setup_op_g10_entries(plan["setups"][setup_idx - 1], {})
        xs = [v for v, _ in op_entries.get("X", ())]
        ys = [v for v, _ in op_entries.get("Y", ())]
        assert any(abs(v - expected_front_x) <= COORD_TOL_IN for v in xs), (
            f"fr_top_frame S{setup_idx}: expected front E-hole X{expected_front_x:+.4f}, got {xs}"
        )
        assert any(abs(v - front_y) <= COORD_TOL_IN for v in ys), (
            f"fr_top_frame S{setup_idx}: expected front E-hole Y{front_y:+.4f}, got {ys}"
        )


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
    """Synthetic negative tests: a drifted datum recovery check value, literal
    datum G10 entry, flipped datum sign, drifted single-term Z skim, or drifted
    CAM recovery coordinate must fail."""
    probe_r = _probe_radius_mm()

    # 1. Hardcoded literal G10 L20 in setup.datum is refused.
    literal_plan = {
        "parameters": {"y_raw_mm": -65.9675, "edge_stock_mm": 1.016},
        "setups": [
            {
                "datum": "Moved: `G10 L20 P1 Y-2.5571` (front edge −2.5000 − probe radius .0571).",
                "operations": [
                    {
                        "instruction": (
                            "`G10 L20 P1 Y{{process.y_raw_mm:in.4dot}}` "
                            "(front edge −2.5000 − edge stock {{process.edge_stock_mm:in.4dot}} − probe radius .0571)."
                        )
                    }
                ],
            }
        ],
    }
    found_literal = datum_g10_findings("synthetic_part", literal_plan)
    assert any("uses a literal instead of" in err for err in found_literal)

    # 2. Bound but drifted datum recovery value (off by .050 in from touch-off + stock) is caught.
    drifted_plan = {
        "parameters": {
            "y_raw_mm": -65.9675,
            "y_fin_mm": -64.9515 - 0.050 * IN,
            "edge_stock_mm": 1.016,
            "probe_radius_mm": probe_r,
        },
        "setups": [
            {
                "datum": (
                    "Moved: `G10 L20 P1 Y{{process.y_fin_mm:in.4dot}}` "
                    "(front edge −2.5500 − probe radius {{process.probe_radius_mm:in.4dot}})."
                ),
                "operations": [
                    {
                        "instruction": (
                            "`G10 L20 P1 Y{{process.y_raw_mm:in.4dot}}` "
                            "(front edge −2.5000 − edge stock {{process.edge_stock_mm:in.4dot}} − probe radius .0571)."
                        )
                    }
                ],
            }
        ],
    }
    found_drifted = datum_g10_findings("synthetic_part", drifted_plan)
    assert any(
        "does not match this setup's touch-off Y entries" in err
        for err in found_drifted
    )

    # 3. Single-term Z literal that drifted from its cited {{process.*}} parameter is caught.
    drifted_z_plan = {
        "parameters": {"seat_skim_mm": 0.508},
        "setups": [
            {
                "operations": [
                    {
                        "instruction_detailed": "`G10 L20 P1 Z.0250` (the {{process.seat_skim_mm:in.3dot}} skim)."
                    }
                ]
            }
        ],
    }
    found_z = single_term_z_findings("synthetic_part", drifted_z_plan)
    assert len(found_z) == 1 and "prints Z+0.0250" in found_z[0]

    # 4. Unverified literal coordinate added to setup.datum is caught.
    unverified_plan = {
        "parameters": {},
        "setups": [{"datum": "Program foo-01. Hole at X 1.2345."}],
    }
    found_unverified = literal_datum_coord_findings("synthetic_part", unverified_plan)
    assert any("unverified literal coordinate" in err for err in found_unverified)

    # 5. Flipped sign on a verified literal coordinate (fr_top_frame S18 rear) is caught.
    top_frame = copy.deepcopy(_load_plan("fr_top_frame"))
    top_frame["setups"][17]["datum"] = top_frame["setups"][17]["datum"].replace(
        "rear: X +.5906", "rear: X −.5906"
    )
    found_sign = literal_datum_coord_findings("fr_top_frame", top_frame)
    assert any("Setup 18 datum" in err for err in found_sign)

    # 6. Drifted recovery coordinate vs recipe context geometry is caught.
    sub_plan = copy.deepcopy(_load_plan("ch_rocker_strap_tl_sub_plate"))
    sub_plan["parameters"]["sp01_y_finished_set_mm"] -= 0.050 * IN
    fake_ctx = {
        "jobs": [{"ops": [["front_edge", "front", ["G1 Y-69.850"]]]}],
        "expect": [],
    }
    found_cam = cam_recovery_coord_findings(
        "ch_rocker_strap_tl_sub_plate", sub_plan, fake_ctx, {}
    )
    assert len(found_cam) == 1 and "not found in recipe context" in found_cam[0]
