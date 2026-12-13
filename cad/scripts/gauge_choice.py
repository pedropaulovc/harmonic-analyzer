"""Micrometers only where calipers cannot judge the band (traveler rule T10).

prechips' gauge capability check refuses a gauge too coarse for its band, but
never one finer than the band needs, so a plan can send the operator to the
micrometers for a ``.020 in`` diameter that the calipers read at a glance.
This gate is the other side: a ``gauge_checks`` entry naming ``micrometers``
on a band of at least ``CALIPER_BAND_MM`` (``.010 in``: ten times the calipers'
``.001 in`` repeatability, cad/docs/tolerance-gdt-assessment.md) refuses the
traveler render, unless ``cad/config/gauge-choice.toml`` declares why that
reading needs the micrometer anyway (a spread limit, a reading that feeds an
offset, one taken relative to another). A declaration the plan no longer bears
out refuses the render too, so the list cannot go stale.

The bands are prechips' own, resolved from the plan and its feature bundles:
``uv tool run --from prechips==<version> python`` loads the plan with
prechips and prints each check keyed on its stable id
(``setup.<id>`` for a setup's own checks, ``op.<id>`` for an operation's).

``uv run --frozen python cad/scripts/gauge_choice.py [stem ...]`` lists the
findings for the named enrolled plans (every one without a stem), against the
feature bundles under ``cad/out/features``.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tomllib
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import _process_plans
import _telemetry

# .010 in: at this band the calipers' ~.001 in repeatability is a tenth of it.
CALIPER_BAND_MM = 0.254
DECLARATIONS = Path(__file__).resolve().parents[1] / "config" / "gauge-choice.toml"
# Floating-point noise in high - low must not decide an exact .010 band.
_TIE_MM = 1e-6

# Runs inside prechips' tool environment: for each plan named in argv[1:], its
# gauge checks with their bands resolved, keyed on stable setup.<id> / op.<id>,
# or ``{"refused": <message>}`` when prechips cannot load that plan (a missing
# feature bundle, a bad plan), so one plan cannot hide the others' findings.
_PROBE = """\
import json, sys
from pathlib import Path
from prechips.traveler import PlanError, load_plan

def checks(path):
    plan = load_plan(Path(path))
    found = []

    def note(owner, where):
        declared = owner.get("gauge_checks")
        if isinstance(declared, list):
            for item in declared:
                found.append({"where": where, **item})

    for index, setup in enumerate(plan.data["setups"], 1):
        setup_id = setup.get("id")
        if not isinstance(setup_id, str) or not setup_id:
            raise PlanError(f"setups[{index}]: missing stable setup id")
        note(setup, f"setup.{setup_id}")
        for op_index, operation in enumerate(setup["operations"], 1):
            op_id = operation.get("id")
            if not isinstance(op_id, str) or not op_id:
                raise PlanError(
                    f"setups[{index}].operations[{op_index}]: missing stable operation id"
                )
            note(operation, f"op.{op_id}")
    return found

def probe(path):
    try:
        return checks(path)
    except PlanError as error:
        return {"refused": str(error)}

print(json.dumps({path: probe(path) for path in sys.argv[1:]}))
"""


class ProbeFailed(RuntimeError):
    """The probe's ``uv tool run`` exited non-zero; ``code`` and ``stderr``
    let the caller tell uv's own failure from prechips refusing the plan."""

    def __init__(self, message: str, code: int, stderr: str) -> None:
        super().__init__(message)
        self.code = code
        self.stderr = stderr


def probe_command(uv: str, version: str, plans: Sequence[Path]) -> list[str]:
    return [
        uv, "tool", "run", "--from", f"prechips=={version}", "python", "-c", _PROBE,
        *(str(plan) for plan in plans),
    ]


def resolved_checks(uv: str, version: str, plans: Sequence[Path]) -> dict[str, list[dict[str, Any]]]:
    """Each plan's gauge checks as prechips ``version`` resolves them, keyed by
    the plan path as given; one ``uv tool run`` for all of them."""
    result = subprocess.run(
        probe_command(uv, version, plans), env=_telemetry.inject_env(),
        capture_output=True, encoding="utf-8", errors="replace", check=False,
    )
    if result.returncode != 0:
        stderr = result.stderr or ""
        raise ProbeFailed(
            f"prechips {version} could not resolve the gauge checks of "
            f"{', '.join(str(plan) for plan in plans)} (exit {result.returncode}): {stderr.strip()}",
            result.returncode, stderr,
        )
    return json.loads(result.stdout)


def load_declarations(path: Path = DECLARATIONS) -> list[dict[str, Any]]:
    return list(tomllib.loads(path.read_text(encoding="utf-8")).get("micrometer", ()))


def _wide_detail(check: Mapping[str, Any]) -> str | None:
    """Description when a micrometer check's width is caliper-wide, else None.

    Only modes that carry a defined band width are screened: ``band_mm``,
    ``offset_band_mm``, ``band_width_mm``, and paired ``go_mm``/``nogo_mm``.
    One-sided bounds (``min_mm``, ``max_mm``, single ``go_mm``/``nogo_mm``)
    do not declare a tolerance width.
    """
    if check.get("gauge") != "micrometers":
        return None
    if "band_mm" in check:
        low, high = check["band_mm"]
        width = high - low
        if width >= CALIPER_BAND_MM - _TIE_MM:
            return f"{low / 25.4:.4f}–{high / 25.4:.4f} in (band {width / 25.4:.4f} in, .010 or wider)"
        return None
    if "offset_band_mm" in check:
        low, high = check["offset_band_mm"]
        width = high - low
        if width >= CALIPER_BAND_MM - _TIE_MM:
            return f"offset {low / 25.4:+.4f}–{high / 25.4:+.4f} in (band {width / 25.4:.4f} in, .010 or wider)"
        return None
    if "band_width_mm" in check:
        width = float(check["band_width_mm"])
        if width >= CALIPER_BAND_MM - _TIE_MM:
            return f"band width {width / 25.4:.4f} in (.010 or wider)"
        return None
    if "go_mm" in check and "nogo_mm" in check:
        go_val, nogo_val = float(check["go_mm"]), float(check["nogo_mm"])
        width = abs(nogo_val - go_val)
        if width >= CALIPER_BAND_MM - _TIE_MM:
            return f"go/nogo {go_val / 25.4:.4f}–{nogo_val / 25.4:.4f} in (band {width / 25.4:.4f} in, .010 or wider)"
        return None
    return None


def findings(
    stem: str,
    checks: Sequence[Mapping[str, Any]] | Mapping[str, str],
    declarations: Sequence[Mapping[str, Any]],
) -> list[str]:
    """Each micrometer check on a caliper-wide band that ``declarations`` do
    not cover, then each of the plan's declarations that covers none; for a
    plan prechips refused to load (``{"refused": ...}``), that refusal."""
    if isinstance(checks, Mapping):
        return [f"{stem}: prechips could not load the plan, so its gauge checks went unread: {checks['refused']}"]
    declared = {item["where"] for item in declarations if item["plan"] == stem}
    wide = [(check, detail) for check in checks if (detail := _wide_detail(check)) is not None]
    found = [
        f"{stem} {check['where']}: micrometers on {detail}: "
        "read it with the calipers, or declare why the micrometer is needed "
        "in cad/config/gauge-choice.toml"
        for check, detail in wide
        if check["where"] not in declared
    ]
    needed = {check["where"] for check, _ in wide}
    found += [
        f"{stem} {where}: declared in cad/config/gauge-choice.toml, but it has no "
        "micrometer check on a band of .010 in or wider: delete the declaration"
        for where in sorted(declared - needed)
    ]
    return found


def check(
    stem: str, uv: str, version: str, declarations: Sequence[Mapping[str, Any]] | None = None,
) -> list[str]:
    """The findings for enrolled plan ``stem`` under prechips ``version``."""
    plan = _process_plans.plan_path(stem)
    checks = resolved_checks(uv, version, [plan])[str(plan)]
    return findings(stem, checks, load_declarations() if declarations is None else declarations)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stems", nargs="*")
    args = parser.parse_args(argv)
    _telemetry.set_service("gauge-choice")
    import prechips_traveler

    uv = prechips_traveler._uv()
    version = prechips_traveler.latest_version(uv)
    declarations = load_declarations()
    plans = {stem: _process_plans.plan_path(stem) for stem in args.stems or sorted(_process_plans.TRAVELER_STEMS)}
    resolved = resolved_checks(uv, version, list(plans.values()))
    found = [
        line
        for stem, plan in plans.items()
        for line in findings(stem, resolved[str(plan)], declarations)
    ]
    for line in found:
        print(line)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
