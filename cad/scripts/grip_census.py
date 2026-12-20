"""Print rule T-grip's report for posted CAM stems, without FreeCAD.

``uv run --frozen python cad/scripts/grip_census.py [<stem> ...] [--out cad/out] [--json]``

Rule T-grip (``cad/config/shop-equipment/cnc.toml`` cnc.vise-grip): the
parallels under a vise setup stand the lowest milled Z at the jaws at least
1/8 in over the jaw tops, the owned parallel leaving the least such air.
``cam:<stem>`` writes it into ``grip.json`` beside the programs it posts; this
recomputes the same report (``cam_nc.grip_report``) for every stem named (all
of ``_cam_programs.CAM_STEMS`` by default) from the programs already under
``<out>/nc/<stem>/`` (posted by ``cam:<stem>``, or a release's ``nc/<stem>/``
copied there) and the recipe's expectations (the part's feature bundle, its
plan and the shop directory), so no FreeCAD runs. Posting the programs in the
first place needs FreeCAD; a stem whose programs or bundle are missing is
listed as skipped with the reason. Prints one Markdown row per vise setup
(inches), or with ``--json`` every stem's report.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import _cam_programs
import cam_nc

_IN = 25.4


def stem_report(stem: str, out: Path) -> dict:
    """``cam_nc.grip_report`` for ``stem`` from its posted programs under ``out``."""
    recipe = _cam_programs.load_recipe(stem)
    inputs = _cam_programs.cam_inputs(stem, out)
    names = [name for name, _ops in recipe.PROGRAMS]
    directory = _cam_programs.nc_dir(stem, out)
    missing = [str(p) for p in inputs.values() if not Path(p).is_file()]
    missing += [f"{name}.nc" for name in names if not (directory / f"{name}.nc").is_file()]
    if missing:
        raise FileNotFoundError(f"missing {', '.join(missing)}")
    plan = cam_nc._load_toml(inputs["plan"])
    ctx, seen = cam_nc.recipe_context(stem, recipe, inputs, plan)
    return {"stem": stem, "enforced": bool(getattr(recipe, "ENFORCE_GRIP", False)),
            "waivers": dict(getattr(recipe, "GRIP_WAIVERS", {})),
            **cam_nc.grip_report(recipe.expectations(ctx), directory, plan, seen.shop, names)}


def _in(mm: float | None, places: int = 3) -> str:
    return "" if mm is None else f"{mm / _IN:.{places}f}"


def compliant(row: dict) -> str:
    """``y`` when the setup stands on the height rule T-grip picks, ``n``
    when it does not (too low, more grip available, no owned parallel
    will do), ``n/a`` when no milling comes near a jaw and ``?`` when the
    plan does not say what it stands on."""
    if row["status"] == cam_nc.GRIP_OK:
        return "y"
    if row["status"] == cam_nc.GRIP_NO_CUT:
        return "n/a"
    return "?" if row["parallel_now_mm"] is None else "n"


def summary(reports: list[dict], skipped: dict[str, str]) -> str:
    """One row per subsystem prefix (``ch``, ``dt``, ...): stems read and
    skipped, vise setups by :func:`compliant`."""
    counts: dict[str, dict[str, int]] = {}
    for report in reports:
        tally = counts.setdefault(report["stem"].split("_")[0], {})
        tally["stems"] = tally.get("stems", 0) + 1
        for row in report["setups"]:
            key = compliant(row)
            tally[key] = tally.get(key, 0) + 1
    for stem in skipped:
        tally = counts.setdefault(stem.split("_")[0], {})
        tally["skipped"] = tally.get("skipped", 0) + 1
    lines = [
        "| prefix | stems read | stems skipped | vise setups | compliant | non-compliant | rule n/a | parallels unknown |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for prefix in sorted(counts):
        t = counts[prefix]
        setups = sum(t.get(k, 0) for k in ("y", "n", "n/a", "?"))
        lines.append(f"| {prefix} | {t.get('stems', 0)} | {t.get('skipped', 0)} | {setups} | {t.get('y', 0)} "
                     f"| {t.get('n', 0)} | {t.get('n/a', 0)} | {t.get('?', 0)} |")
    return "\n".join(lines)


def markdown(reports: list[dict], skipped: dict[str, str]) -> str:
    lines = [
        summary(reports, skipped),
        "",
        "Inches. Jaw top and lowest cut Z in the program's frame; air: lowest cut Z at the jaws over the jaw tops.",
        "",
        "| stem | setup | programs | parallels now | jaw top Z | lowest cut Z at the jaws | air over jaws "
        "| rule picks | air on it | compliant | status | lowest milling between the jaws, over their top |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for report in reports:
        sections = {s["program"]: s for s in report["sections"]}
        for row in report["setups"]:
            cut = sections.get(row["cut_program"] or "", {})
            status = row["status"] + (f" ({row['reason']})" if row["reason"] else "")
            lines.append(
                f"| {report['stem']} | {row['setup'] or '?'} {row['title']} | {', '.join(row['programs'])} "
                f"| {_in(row['parallel_now_mm'], 4)} | {_in(cut.get('jaw_top_mm'), 4)} | {_in(cut.get('cut_z_mm'), 4)} "
                f"| {_in(row['stickout_mm'])} | {_in(row['suggested_mm'], 4)} | {_in(row['suggested_stickout_mm'])} "
                f"| {compliant(row)} | {status} | {_in(row['inside_stickout_mm'])} |"
            )
    lines += [f"| {stem} | skipped: {why} | | | | | | | | | | |" for stem, why in skipped.items()]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("stems", nargs="*", metavar="stem", help="CAM stems (default: every one)")
    parser.add_argument("--out", type=Path, default=_cam_programs.CAD_OUT)
    parser.add_argument("--json", action="store_true", help="print every stem's report as JSON")
    args = parser.parse_args(argv)
    if unknown := sorted(set(args.stems) - set(_cam_programs.CAM_STEMS)):
        parser.error(f"not CAM stems: {', '.join(unknown)}")
    reports, skipped = [], {}
    for stem in args.stems or _cam_programs.CAM_STEMS:
        try:
            reports.append(stem_report(stem, args.out))
        except Exception as exc:  # noqa: BLE001 -- a census lists what it could not read
            skipped[stem] = f"{type(exc).__name__}: {exc}".replace("|", "/").replace("\n", " ")
    if args.json:
        print(json.dumps({"reports": reports, "skipped": skipped}, indent=2))
    else:
        print(markdown(reports, skipped))
    return 0


if __name__ == "__main__":
    sys.exit(main())
