"""Seat-free traveler template-binding and manifest-contract checks (#3585, #4242).

Without SolidWorks, FreeCAD, STEP bundles or network access, checks every
enrolled ``cad/process/<stem>/plan.toml`` and its ``diagrams/*.svg``:

1. Every ``{{...}}`` token is well-formed (no unclosed braces, valid namespace,
   ``:in`` prefix only on ``*_mm`` keys).
2. Every ``{{process.*}}`` token resolves in the plan's ``[parameters]`` (and
   each family part's ``[[parts]].parameters``).
3. Every ``{{shop.*}}`` token resolves in ``cad/process/shop/``.
4. Every feature-derived ``{{cad.*}}`` token agrees with the part's
   ``export_features.requirement_manifest`` (e.g. a renamed/dropped
   ``finish_ra`` or a band field demoted out of ``requirements`` or turned into
   ``*_ref`` fails here in ``check:recipe`` before merge), and ``turned_bush`` /
   ``turned_shaft`` manifest contracts (``dia_ref``) hold.
5. Offline unit tests for ``traveler_ci.py`` (the PR CI job that renders every
   enrolled plan with real ``prechips@latest`` against pure requirement
   manifests).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import re
import subprocess
import tomllib
from collections.abc import Iterator
from typing import Any

import pytest

import _process_plans
import export_features
import traveler_ci

_VALID_NS = frozenset({"cad", "process", "fluid", "shop", "setup", "op"})
_TOKEN_RE = re.compile(r"\{\{([a-z]+)\.([a-zA-Z0-9_.-]+)(?::([^}]*))?\}\}")
_BAND_SUFFIX_RE = re.compile(r"^(.+)_(min_in|max_in|band_mm)$")


def _walk_plan_strings(
    value: object, where: str, scope_part: str | None = None
) -> Iterator[tuple[str, str, str | None]]:
    if isinstance(value, str):
        yield where, value, scope_part
    elif isinstance(value, dict):
        part = value.get("part") if isinstance(value.get("part"), str) else scope_part
        for key, item in value.items():
            yield from _walk_plan_strings(item, f"{where}.{key}", part)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _walk_plan_strings(item, f"{where}[{index}]", scope_part)


def _plan_and_svg_strings(
    plan_dir: Path, plan: dict[str, Any]
) -> list[tuple[str, str, str | None]]:
    items = list(_walk_plan_strings(plan, "plan"))
    for svg in sorted((plan_dir / "diagrams").glob("*.svg")):
        items.append((svg.name, svg.read_text(encoding="utf-8"), None))
    return items


def _resolve_shop_key(shop: dict[str, Any], key: str) -> bool:
    node: Any = shop
    for segment in key.split("."):
        if not isinstance(node, dict) or segment not in node:
            return False
        node = node[segment]
    return True


def process_and_shop_findings(
    plan_dir: Path, plan: dict[str, Any], shop: dict[str, Any]
) -> list[str]:
    """Validate token syntax, ``{{process.*}}`` and ``{{shop.*}}`` bindings."""
    base_params = set(plan.get("parameters", {}))
    part_params = {
        part["id"]: base_params | set(part.get("parameters", {}))
        for part in plan.get("parts", ())
    }
    all_params = base_params | {k for params in part_params.values() for k in params}
    plan_file = plan_dir / "plan.toml"
    ref_nums = _process_plans.ref_numbers(plan, plan_file if plan_file.is_file() else None)
    findings: list[str] = []

    for where, text, scope_part in _plan_and_svg_strings(plan_dir, plan):
        remainder = _TOKEN_RE.sub("", text)
        if "{{" in remainder or "}}" in remainder:
            findings.append(f"{where}: malformed template token in {text!r}")
        for match in _TOKEN_RE.finditer(text):
            ns, key, spec = match.groups()
            token = match.group(0)
            if ns not in _VALID_NS:
                findings.append(f"{where}: unknown binding namespace {ns!r} in {token}")
                continue
            if spec and spec.startswith("in"):
                last_segment = key.rsplit(".", 1)[-1]
                is_mm = last_segment.endswith("_mm") or (
                    ns == "shop" and any(seg.endswith("_mm") for seg in key.split("."))
                )
                if not is_mm:
                    findings.append(f"{where}: ':in' prefix on non-mm key in {token}")
            if ns == "process":
                if "." in key:
                    pid, pkey = key.split(".", 1)
                    if pid not in part_params or pkey not in part_params[pid]:
                        findings.append(f"{where}: unknown family parameter {token}")
                else:
                    allowed = (
                        part_params[scope_part]
                        if scope_part and scope_part in part_params
                        else all_params
                    )
                    if key not in allowed:
                        findings.append(f"{where}: unknown process binding {token}")
            elif ns == "shop":
                if not _resolve_shop_key(shop, key):
                    findings.append(f"{where}: unknown shop binding {token}")
            elif ns in ("setup", "op"):
                if spec not in (None, "d"):
                    findings.append(f"{where}: invalid format {spec!r} on {token} (only 'd' is allowed)")
                if key not in ref_nums[ns]:
                    findings.append(f"{where}: unknown {ns} id binding {token}")
    return findings


def _is_finite_positive(value: object) -> bool:
    return (
        type(value) in (int, float)
        and math.isfinite(float(value))
        and float(value) > 0
    )


def _is_adapter_derived_band_field(feat: dict[str, Any], field: str, suffix: str) -> bool:
    """True when ``<feat>_<field>_<suffix>`` is a scalar limit or adapter-derived
    key backed by real manifest fields in ``feat`` (not a dropped/renamed field)."""
    # Scalar *_min / *_max field rendered as *_min_in / *_max_in (e.g. root_r_max,
    # root_radius_max, corner_radius_max).
    if suffix == "min_in":
        if f"{field}_min" in feat:
            return True
        if field.endswith("_r") and f"{field[:-2]}_radius_min" in feat:
            return True
    if suffix == "max_in":
        if f"{field}_max" in feat:
            return True
        if field.endswith("_r") and f"{field[:-2]}_radius_max" in feat:
            return True
    # Coordinate-frame projections derived from feature geometry/stations.
    if field in ("x_from", "y_from", "z_from") and any(
        k in feat for k in ("at", "plane", "station", "center", "centre", "rise", "height", "x_from_pivot", "z_from_pivot")
    ):
        return True
    # arc_strap's hole offsets from the hub hole (rod_hole_from_hub_x_band_mm):
    # derived from a hole located from hub_hole by its x_from_pivot and its
    # height above or below the pivot.
    if (
        field in ("from_hub_x", "from_hub_y")
        and ("y_above_pivot" in feat or "y_below_pivot" in feat)
        and "x_from_pivot" in feat
    ):
        return True
    # clamp_half's outside-face distance from the bore axis (a front's depth,
    # a back's depth plus its grip offset): alike for both halves, so a family
    # plan's shared outside-face op binds it (sh_column_clamp, owner ruling
    # 2026-12-18).
    if field == "axis_depth" and "axis" in feat:
        return True
    # Fit/thread/station adapter shorthands backed by explicit manifest fields.
    if field in ("clearance", "clearance_ref") and any(
        k in feat for k in ("diametral_clearance", "mate", "fit", "open_to")
    ):
        return True
    if field == "interference" and any(
        k in feat for k in ("diametral_interference", "interference", "mate", "fit")
    ):
        return True
    if field == "drill_dia" and "dia" in feat and "thread" in feat:
        return True
    if field == "reach" and any(k in feat for k in ("thread_depth", "tap_reach")):
        return True
    if field == "location" and "location_from_near_side" in feat:
        return True
    if field == "boss" and "station" in feat:
        return True
    if field in ("csk_dia", "countersink_dia") and any(
        k in feat for k in ("countersink_dia_max", "csk_dia_max", "countersink_dia", "csk_dia", "thread", "nominal_dia")
    ):
        return True
    if field == "cbore_corner_r" and any(
        k in feat for k in ("cbore_corner_r_max", "counterbore_dia", "cbore_dia", "nominal_dia")
    ):
        return True
    return False


def cad_binding_findings(
    plan_dir: Path,
    plan: dict[str, Any],
    manifests: dict[str, dict[str, Any]],
) -> list[str]:
    """Validate ``{{cad.*}}`` feature-field bindings and adapter manifest contracts."""
    findings: list[str] = []
    plan_adapter = plan.get("cad", {}).get("adapter")
    part_adapters = {
        part["id"]: part.get("adapter", plan_adapter)
        for part in plan.get("parts", ())
        if isinstance(part, dict) and isinstance(part.get("id"), str)
    }

    # Adapter-level manifest contracts (#3585: turned_shaft/turned_bush dia_ref).
    for pid, manifest in manifests.items():
        adapter = part_adapters.get(pid, plan_adapter)
        if adapter not in ("turned_shaft", "turned_bush"):
            continue
        label = f"{pid}." if pid else ""
        features = manifest.get("features", {})
        outer = features.get("outer")
        if isinstance(outer, dict):
            reqs = set(outer.get("requirements", ()))
            if (
                "dia" not in reqs
                and reqs & {"stock", "diametral_clearance", "fit_feel"}
                and not _is_finite_positive(outer.get("dia_ref"))
            ):
                findings.append(
                    f"{label}outer.dia_ref: expected a finite positive number for {adapter}"
                )
        pocket = features.get("pocket")
        if adapter == "turned_bush" and isinstance(pocket, dict):
            reqs = set(pocket.get("requirements", ()))
            if (
                "dia" not in reqs
                and "diametral_clearance" in reqs
                and not _is_finite_positive(pocket.get("dia_ref"))
            ):
                findings.append(
                    f"{label}pocket.dia_ref: expected a finite positive number for {adapter}"
                )

    for where, text, scope_part in _plan_and_svg_strings(plan_dir, plan):
        for match in _TOKEN_RE.finditer(text):
            ns, raw_key, _spec = match.groups()
            if ns != "cad":
                continue
            token = match.group(0)
            if "." in raw_key:
                pid, key = raw_key.split(".", 1)
                if pid not in manifests:
                    findings.append(f"{where}: unknown family part {pid!r} in {token}")
                    continue
                targets = [manifests[pid]]
            else:
                key = raw_key
                if scope_part and scope_part in manifests:
                    targets = [manifests[scope_part]]
                else:
                    targets = list(manifests.values())

            if key.endswith("_finish_ra"):
                feat_name = key.removesuffix("_finish_ra")
                if any(feat_name in mf.get("features", {}) for mf in targets):
                    if not any(
                        "finish_ra" in mf["features"].get(feat_name, {})
                        for mf in targets
                    ):
                        findings.append(
                            f"{where}: {token} cites {feat_name}.finish_ra, absent from manifest"
                        )
                continue

            if band := _BAND_SUFFIX_RE.match(key):
                prefix, suffix = band.groups()
                for mf in targets:
                    features = mf.get("features", {})
                    matched = [name for name in features if prefix.startswith(f"{name}_")]
                    if not matched:
                        continue
                    feat_name = max(matched, key=len)
                    field = prefix[len(feat_name) + 1 :]
                    feat = features[feat_name]
                    if field in feat:
                        val = feat[field]
                        reqs = feat.get("requirements", ())
                        prec = feat.get("precision", {})
                        in_contract = field in reqs or (
                            suffix == "band_mm" and isinstance(prec, dict) and field in prec
                        )
                        if not in_contract:
                            findings.append(
                                f"{where}: {token} binds band on {feat_name}.{field}, "
                                f"not listed in requirements {list(reqs)}"
                            )
                        elif not (
                            isinstance(val, list)
                            and len(val) == 2
                            and all(type(v) in (int, float) and math.isfinite(v) for v in val)
                            and val[0] <= val[1]
                        ):
                            findings.append(
                                f"{where}: {token} expects a 2-number band on {feat_name}.{field}, "
                                f"got {val!r}"
                            )
                    elif f"{field}_ref" in feat:
                        # A fit-controlled bore (e.g. dia_ref + diametral_clearance + mate_od_nominal)
                        # derives its gauge band from the mate clearance.
                        fit_derived_band = (
                            suffix == "band_mm"
                            and field == "dia"
                            and "diametral_clearance" in feat
                            and "mate_od_nominal" in feat
                        )
                        if not fit_derived_band:
                            findings.append(
                                f"{where}: {token} binds a tolerance band on {feat_name}.{field}, "
                                f"which the manifest exports only as {field}_ref"
                            )
                    elif not _is_adapter_derived_band_field(feat, field, suffix):
                        findings.append(
                            f"{where}: {token} binds missing field {feat_name}.{field} "
                            f"(feature fields: {sorted(feat)})"
                        )
                continue
    return findings


@pytest.mark.parametrize("stem", _process_plans.TRAVELER_STEMS)
def test_plan_and_diagram_process_and_shop_bindings_resolve(stem: str) -> None:
    path = _process_plans.plan_path(stem)
    plan = tomllib.loads(path.read_text(encoding="utf-8"))
    shop = _process_plans.load_shop()
    assert process_and_shop_findings(path.parent, plan, shop) == []


@pytest.mark.parametrize("stem", _process_plans.TRAVELER_STEMS)
def test_plan_and_diagram_cad_bindings_match_requirement_manifest(stem: str) -> None:
    path = _process_plans.plan_path(stem)
    plan = tomllib.loads(path.read_text(encoding="utf-8"))
    family = _process_plans.family_parts(stem)
    manifests = (
        {pid: export_features.requirement_manifest(part) for pid, part in family.items()}
        if family
        else {"": export_features.requirement_manifest(stem)}
    )
    assert cad_binding_findings(path.parent, plan, manifests) == []


def test_demoted_renamed_and_unknown_bindings_are_caught(tmp_path: Path) -> None:
    # #4233 / #4242: pivot_bore.top_relief_width demoted out of requirements
    # (checked for both min_in/max_in and band_mm), missing field, and _ref demotion.
    plan_demoted = {
        "cad": {"adapter": "flat_bar"},
        "parameters": {"skim_mm": 0.5, "count": 2},
        "setups": [
            {
                "operations": [
                    {
                        "instruction": (
                            "Check {{cad.pivot_bore_top_relief_width_min_in:.3dot}}–"
                            "{{cad.pivot_bore_top_relief_width_max_in:.3dot}} and "
                            "{{cad.arbor_bore_finish_ra}} and {{cad.adjuster_height_min_in:.3dot}} "
                            "and {{cad.pivot_bore_ghost_min_in:.3dot}}"
                        ),
                        "gauge_checks": [
                            {"band_mm": "{{cad.pivot_bore_top_relief_width_band_mm}}"},
                            {"band_mm": "{{cad.adjuster_height_band_mm}}"},
                        ],
                    }
                ]
            }
        ],
    }
    manifest = {
        "features": {
            "pivot_bore": {"requirements": ["dia"], "top_relief_width": [5.0, 5.2]},
            "arbor_bore": {"requirements": ["dia"], "dia": [10.0, 10.1]},
            "adjuster": {"requirements": [], "height_ref": 12.0},
        }
    }
    found = cad_binding_findings(tmp_path, plan_demoted, {"": manifest})
    assert any("pivot_bore_top_relief_width_min_in" in f and "not listed in requirements" in f for f in found)
    assert any("pivot_bore_top_relief_width_band_mm" in f and "not listed in requirements" in f for f in found)
    assert any("arbor_bore.finish_ra, absent from manifest" in f for f in found)
    assert any("adjuster_height_min_in" in f and "exports only as height_ref" in f for f in found)
    assert any("adjuster_height_band_mm" in f and "exports only as height_ref" in f for f in found)
    assert any("pivot_bore.ghost" in f and "missing field" in f for f in found)

    # Family plans: check every manifest (not just parts[0]) and each part's own adapter.
    family_plan = {
        "parts": [
            {"id": "front", "adapter": "flat_bar"},
            {"id": "back", "adapter": "turned_shaft"},
        ],
        "setups": [{"operations": [{"instruction": "Check {{cad.bore_dia_min_in:.3dot}}"}]}],
    }
    family_manifests = {
        "front": {"features": {"bore": {"requirements": ["dia"], "dia": [5.0, 5.1]}}},
        "back": {
            "features": {
                "bore": {"requirements": [], "dia_ref": 5.0},
                "outer": {"requirements": ["stock"]},
            }
        },
    }
    fam_found = cad_binding_findings(tmp_path, family_plan, family_manifests)
    assert any("back.outer.dia_ref: expected a finite positive number for turned_shaft" in f for f in fam_found)
    assert any("bore.dia, which the manifest exports only as dia_ref" in f for f in fam_found)

    # #3585: turned_shaft stock without outer.dia_ref
    shaft_plan = {"cad": {"adapter": "turned_shaft"}, "setups": []}
    shaft_manifest = {"features": {"outer": {"requirements": ["stock"]}}}
    assert cad_binding_findings(tmp_path, shaft_plan, {"": shaft_manifest}) == [
        "outer.dia_ref: expected a finite positive number for turned_shaft"
    ]

    # Process & syntax errors
    bad_proc_plan = {
        "parameters": {"count": 2},
        "setups": [
            {
                "operations": [
                    {"instruction": "Missing {{process.missing_mm:in.3f}} and {{process.count:in.2f}} and {{cad.unclosed"}
                ]
            }
        ],
    }
    proc_found = process_and_shop_findings(tmp_path, bad_proc_plan, {})
    assert any("unknown process binding {{process.missing_mm:in.3f}}" in f for f in proc_found)
    assert any("':in' prefix on non-mm key in {{process.count:in.2f}}" in f for f in proc_found)
    assert any("malformed template token" in f for f in proc_found)


# --- traveler_ci offline unit tests (#4242) -----------------------------------


def test_traveler_ci_stage_workspace_and_build_jobs(tmp_path: Path, monkeypatch) -> None:
    proc_src = tmp_path / "src_process"
    (proc_src / "shop").mkdir(parents=True)
    (proc_src / "shop" / "fluids.toml").write_text(
        '[cutting_fluids.wood]\nmaterials = ["white-oak"]\n'
        '[cutting_fluids.cast_iron]\nmaterials = ["gray-iron"]\n',
        encoding="utf-8",
    )
    (proc_src / "wood-turning.toml").write_text("[pecking]\nmax_ld = 12.0\n", encoding="utf-8")
    (proc_src / "gray-iron-turning.toml").write_text("[pecking]\nmax_ld = 12.0\n", encoding="utf-8")
    (proc_src / "wood_part").mkdir()
    (proc_src / "wood_part" / "plan.toml").write_text(
        'revision = "{{cad.revision}}"\nmaterial_key = "white-oak"\n', encoding="utf-8"
    )
    (proc_src / "pair_plan").mkdir()
    (proc_src / "pair_plan" / "plan.toml").write_text(
        'revision = "{{cad.revision}}"\n'
        '[[parts]]\nid = "front"\nfile = "../../out/features/pair_front/features.toml"\n'
        '[[parts]]\nid = "back"\nfile = "../../out/features/pair_back/features.toml"\n',
        encoding="utf-8",
    )
    equip_src = tmp_path / "src_equip"
    equip_src.mkdir()
    (equip_src / "cnc.toml").write_text("[cnc]\n", encoding="utf-8")

    def fake_manifest(part: str) -> dict[str, Any]:
        return {
            "part": part.replace("_", "-"),
            "units": "mm",
            "step": f"{part}.STEP",
            "step_sha256": export_features.UNKNOWN,
            "drawing": {"number": "MHA-XX-01", "revision": export_features.UNKNOWN},
            "features": {"bore": {"kind": "hole", "faces": export_features.UNKNOWN}},
        }

    monkeypatch.setattr(export_features, "requirement_manifest", fake_manifest)
    staging = tmp_path / "staging"
    proc_dir = traveler_ci.stage_workspace(
        staging,
        ("wood_part", "pair_plan"),
        "v99",
        process_root=proc_src,
        equipment_dir=equip_src,
        workers=1,
    )
    for part in ("wood_part", "pair_front", "pair_back"):
        manifest = tomllib.loads((staging / "out" / "features" / part / "features.toml").read_text(encoding="utf-8"))
        assert manifest["drawing"]["revision"] == "v99"
        assert manifest["step_sha256"] == "0" * 64
        assert manifest["features"]["bore"]["faces"] == ["HAF_F0001"]

    jobs = traveler_ci.build_jobs(proc_dir, staging / "html", ("wood_part", "pair_plan"), "v99")
    tags = [(stem, tag) for stem, tag, _argv in jobs]
    assert tags == [
        ("wood_part", "pro"),
        ("wood_part", "hobby"),
        ("pair_plan", "pro"),
        ("pair_plan", "hobby"),
        ("pair_plan", "placeholder:front"),
        ("pair_plan", "placeholder:back"),
        ("standing", "standing"),
    ]
    wood_pro_argv = jobs[0][2]
    assert "--turning-config" in wood_pro_argv
    assert wood_pro_argv[wood_pro_argv.index("--turning-config") + 1].endswith("wood-turning.toml")
    standing_argv = jobs[-1][2]
    assert standing_argv[:1] == ["standing"] and "--revision" in standing_argv and "v99" in standing_argv


@pytest.mark.parametrize(
    ("runner_rc", "failures", "expected_exit"),
    [
        (0, [], 0),
        (0, [["dt_cone_swing_platform", "pro", 2, "prechips: unknown binding cad.foo"]], 2),
        (1, [], 1),
    ],
)
def test_traveler_ci_main_exit_codes_and_summary(
    tmp_path: Path, monkeypatch, runner_rc: int, failures: list[list[Any]], expected_exit: int
) -> None:
    summary_file = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary_file))
    monkeypatch.setattr(_process_plans, "PLAN_ERRORS", {})
    monkeypatch.setattr(traveler_ci.prechips_traveler, "_uv", lambda: "uv-test")
    monkeypatch.setattr(traveler_ci.prechips_traveler, "latest_version", lambda _uv: "0.99.0")
    monkeypatch.setattr(traveler_ci._config, "release_revision", lambda: "v99")
    monkeypatch.setattr(
        traveler_ci,
        "stage_workspace",
        lambda staging, stems, rev, **kw: staging / "process",
    )
    monkeypatch.setattr(
        traveler_ci,
        "build_jobs",
        lambda proc_dir, html_dir, stems, rev, **kw: [["dt_cone_swing_platform", "pro", ["traveler"]]],
    )

    def fake_run(cmd, **kwargs):
        results_path = Path(cmd[cmd.index("python") + 3])
        if runner_rc == 0:
            results_path.write_text(json.dumps({"total": 1, "failures": failures}), encoding="utf-8")
        return subprocess.CompletedProcess(cmd, runner_rc, "", "error: Failed to fetch" if runner_rc else "")

    monkeypatch.setattr(traveler_ci.subprocess, "run", fake_run)
    code = traveler_ci.main(["--stems", "dt_cone_swing_platform", "--workers", "1"])
    assert code == expected_exit
    summary = summary_file.read_text(encoding="utf-8")
    assert "0.99.0" in summary
    if failures:
        assert "unknown binding cad.foo" in summary


def test_traveler_ci_main_fails_fast_on_plan_errors(tmp_path: Path, monkeypatch) -> None:
    summary_file = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary_file))
    monkeypatch.setattr(_process_plans, "PLAN_ERRORS", {"broken_part": "unreadable TOML"})
    assert traveler_ci.main([]) == 2
    assert "broken_part" in summary_file.read_text(encoding="utf-8")


def test_traveler_ci_runner_handles_system_exit_none_and_string() -> None:
    import sys
    from types import ModuleType

    # Load _RUNNER_SOURCE with a stubbed prechips.cli.main to test _run_one directly.
    pkg = ModuleType("prechips")
    cli = ModuleType("prechips.cli")

    def fake_main(argv: list[str]) -> int:
        if argv == ["ok-none"]:
            raise SystemExit(None)
        if argv == ["err-str"]:
            raise SystemExit("bad binding detail")
        return 0

    cli.main = fake_main  # type: ignore[attr-defined]
    pkg.cli = cli  # type: ignore[attr-defined]
    saved_pkg = sys.modules.get("prechips")
    saved_cli = sys.modules.get("prechips.cli")
    sys.modules["prechips"] = pkg
    sys.modules["prechips.cli"] = cli
    try:
        ns: dict[str, Any] = {}
        exec(compile(traveler_ci._RUNNER_SOURCE, "<runner>", "exec"), ns)
    finally:
        if saved_pkg is None:
            sys.modules.pop("prechips", None)
        else:
            sys.modules["prechips"] = saved_pkg
        if saved_cli is None:
            sys.modules.pop("prechips.cli", None)
        else:
            sys.modules["prechips.cli"] = saved_cli

    run_one = ns["_run_one"]
    assert run_one(["s", "pro", ["ok-none"]]) == ["s", "pro", 0, ""]
    stem, tag, code, detail = run_one(["s", "pro", ["err-str"]])
    assert (stem, tag, code) == ("s", "pro", 1)
    assert "bad binding detail" in detail


def test_traveler_ci_stage_workspace_prewarms_gencache_before_pool(
    tmp_path: Path, monkeypatch
) -> None:
    proc_src = tmp_path / "src_process"
    (proc_src / "shop").mkdir(parents=True)
    for stem in ("part_a", "part_b"):
        (proc_src / stem).mkdir()
        (proc_src / stem / "plan.toml").write_text('revision = "{{cad.revision}}"\n', encoding="utf-8")
    equip_src = tmp_path / "src_equip"
    equip_src.mkdir()

    events: list[Any] = []

    def fake_prewarm() -> None:
        events.append("prewarm")

    class FakePool:
        def __init__(self, max_workers: int) -> None:
            events.append(("pool", max_workers))

        def __enter__(self) -> FakePool:
            return self

        def __exit__(self, *exc_info: object) -> None:
            return None

        def map(self, fn, items):
            events.append("map")
            return [fn(item) for item in items]

    def fake_manifest(part: str) -> dict[str, Any]:
        return {
            "part": part.replace("_", "-"),
            "units": "mm",
            "step": f"{part}.STEP",
            "step_sha256": export_features.UNKNOWN,
            "drawing": {"number": "MHA-XX-01", "revision": export_features.UNKNOWN},
            "features": {},
        }

    monkeypatch.setattr(traveler_ci, "_prewarm_win32com_gencache", fake_prewarm)
    monkeypatch.setattr(traveler_ci, "ProcessPoolExecutor", FakePool)
    monkeypatch.setattr(export_features, "requirement_manifest", fake_manifest)

    staging = tmp_path / "staging"
    traveler_ci.stage_workspace(
        staging,
        ("part_a", "part_b"),
        "v99",
        process_root=proc_src,
        equipment_dir=equip_src,
        workers=2,
    )
    assert events == ["prewarm", ("pool", 2), "map"]
    for part in ("part_a", "part_b"):
        assert (staging / "out" / "features" / part / "features.toml").is_file()


def test_traveler_ci_prewarm_win32com_gencache_handles_missing_pywin32(monkeypatch) -> None:
    import sys

    monkeypatch.setitem(sys.modules, "win32com", None)
    monkeypatch.setitem(sys.modules, "win32com.client", None)
    traveler_ci._prewarm_win32com_gencache()
