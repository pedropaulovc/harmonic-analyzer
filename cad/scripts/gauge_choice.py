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
prechips and prints each check with the place prechips' gauge check names
(``Setup N`` for a setup's own checks, ``Op N`` for an operation's).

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

# Runs inside prechips' tool environment: each gauge check of the plan named in
# argv[1], with its band resolved, in prechips' own Setup/Op numbering.
_PROBE = """\
import json, sys
from pathlib import Path
from prechips.traveler import load_plan

plan = load_plan(Path(sys.argv[1]))
found, number = [], 0

def note(owner, where):
    declared = owner.get("gauge_checks")
    if isinstance(declared, list):
        for item in declared:
            found.append({"where": where, "gauge": item["gauge"], "band_mm": item["band_mm"]})

for index, setup in enumerate(plan.data["setups"], 1):
    note(setup, f"Setup {index}")
    for operation in setup["operations"]:
        number += 10
        note(operation, f"Op {number}")
print(json.dumps(found))
"""


def probe_command(uv: str, version: str, plan: Path) -> list[str]:
    return [
        uv, "tool", "run", "--from", f"prechips=={version}", "python", "-c", _PROBE, str(plan),
    ]


def resolved_checks(uv: str, version: str, plan: Path) -> list[dict[str, Any]]:
    """The plan's gauge checks as prechips ``version`` resolves them."""
    result = subprocess.run(
        probe_command(uv, version, plan), env=_telemetry.inject_env(),
        capture_output=True, encoding="utf-8", errors="replace", check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"prechips {version} could not resolve {plan}'s gauge checks "
            f"(exit {result.returncode}): {(result.stderr or '').strip()}"
        )
    return json.loads(result.stdout)


def load_declarations(path: Path = DECLARATIONS) -> list[dict[str, Any]]:
    return list(tomllib.loads(path.read_text(encoding="utf-8")).get("micrometer", ()))


def _wide(check: Mapping[str, Any]) -> bool:
    low, high = check["band_mm"]
    return check["gauge"] == "micrometers" and high - low >= CALIPER_BAND_MM - _TIE_MM


def findings(
    stem: str, checks: Sequence[Mapping[str, Any]], declarations: Sequence[Mapping[str, Any]],
) -> list[str]:
    """Each micrometer check on a caliper-wide band that ``declarations`` do
    not cover, then each of the plan's declarations that covers none."""
    declared = {item["where"] for item in declarations if item["plan"] == stem}
    wide = [check for check in checks if _wide(check)]
    found = [
        f"{stem} {check['where']}: micrometers on "
        f"{check['band_mm'][0] / 25.4:.4f}–{check['band_mm'][1] / 25.4:.4f} in "
        f"(band {(check['band_mm'][1] - check['band_mm'][0]) / 25.4:.4f} in, .010 or wider): "
        "read it with the calipers, or declare why the micrometer is needed "
        "in cad/config/gauge-choice.toml"
        for check in wide
        if check["where"] not in declared
    ]
    needed = {check["where"] for check in wide}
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
    checks = resolved_checks(uv, version, _process_plans.plan_path(stem))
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
    found = [
        line
        for stem in args.stems or sorted(_process_plans.TRAVELER_STEMS)
        for line in check(stem, uv, version, declarations)
    ]
    for line in found:
        print(line)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
