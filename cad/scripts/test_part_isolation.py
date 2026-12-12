r"""Guard: a part recipe never reaches assembly-level or excluded seat-session code (no SolidWorks).

A part's cache key is its build script plus every repo-local module it
transitively imports (``module_deps_of``). If a part reached the assembly
helpers, the MHA-DT-00 step registry, or a recipe-inert seat/session module
(``_buildgraph.RECIPE_INERT_MODULES``), every edit to them would either
invalidate the ~100 parts or risk serving stale geometry from cache, so the
``check:partiso`` gate fails loud on any such import, directly or through a
helper.

    python cad/scripts/test_part_isolation.py     # or: pytest cad/scripts/test_part_isolation.py
"""

from __future__ import annotations

import ast
import sys
from collections.abc import Iterable
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "cad" / "scripts"))

import _buildgraph as bg  # noqa: E402
from _buildgraph import module_deps_of, part_scripts  # noqa: E402


def test_no_part_imports_main_assembly_helper():
    """No part reaches core or specialized assembly helpers transitively.

    Name the extracted providers even if they later stop importing core: their
    assembly-only policy must not depend on an incidental import back-edge.
    """
    assembly_helpers = {
        "_assembly", "_motion", "_assembly_patterns", "_assembly_couplings"
    }
    offenders = {
        script.name: sorted(Path(p).stem for p in module_deps_of(script)
                            if Path(p).stem in assembly_helpers)
        for script in part_scripts()
    }
    offenders = {k: v for k, v in offenders.items() if v}
    assert not offenders, (
        f"part scripts transitively import an assembly-level helper: {offenders}")


def test_no_part_reads_the_assembly_step_registry():
    """No part's recipe depends on MHA-DT-00's step numbering.

    A step pointer is sheet text, so renumbering the sequence re-keys the
    drawings that print it, never a part (Main's TbPB ruling 2, 2026-09-27:
    a part spec that imported ``drive_train_steps`` for its note re-keyed the
    part and the assemblies above it on every sequence edit).
    """
    offenders = sorted(
        script.name
        for script in part_scripts()
        if any(Path(p).stem == "dt_drive_train_steps" for p in module_deps_of(script))
    )
    assert not offenders, (
        "part scripts transitively import the MHA-DT-00 step registry "
        f"(drive_train_steps): {offenders}. Print the pointer from the drawing.")


def _direct_import_stems(path: Path) -> set[str]:
    """Top-level module names directly imported by ``path`` (syntax only)."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    stems: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                stems.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            stems.add(node.module.split(".")[0])
    return stems


def _assert_parts_do_not_reach_recipe_inert(scripts: Iterable[Path]) -> None:
    """Fail loud if any part script imports or folds a ``RECIPE_INERT_MODULES`` entry.

    Derives the forbidden set from :data:`_buildgraph.RECIPE_INERT_MODULES`
    (single source of truth; never a hand-written copy). Checks both:
    - the full ``module_deps_of`` closure (guards against an excluded module
      leaking back into part cache keys), and
    - direct AST imports in each part build script (guards against a part
      script directly calling an excluded seat-session/teardown helper).
    """
    forbidden_stems = {Path(name).stem for name in bg.RECIPE_INERT_MODULES}
    assert forbidden_stems, "RECIPE_INERT_MODULES is empty"
    forbidden_paths = {
        (bg.SCRIPTS_DIR / name).resolve() for name in bg.RECIPE_INERT_MODULES
    }

    closure_offenders: dict[str, list[str]] = {}
    direct_offenders: dict[str, list[str]] = {}
    for script in scripts:
        leaked = sorted(
            Path(dep).stem
            for dep in module_deps_of(script)
            if Path(dep).resolve() in forbidden_paths
            or Path(dep).stem in forbidden_stems
        )
        if leaked:
            closure_offenders[script.name] = leaked
        direct = sorted(_direct_import_stems(script) & forbidden_stems)
        if direct:
            direct_offenders[script.name] = direct

    assert not closure_offenders, (
        "part scripts fold recipe-inert modules into module_deps_of: "
        f"{closure_offenders}"
    )
    assert not direct_offenders, (
        "part scripts directly import recipe-inert modules: "
        f"{direct_offenders}"
    )


def test_no_part_reaches_recipe_inert_modules():
    """#784: no part script imports or folds any ``RECIPE_INERT_MODULES`` helper."""
    _assert_parts_do_not_reach_recipe_inert(part_scripts())


def test_recipe_inert_isolation_negative_control(tmp_path: Path):
    """Negative control (#784): mutating one part script to import ``_seat_session`` fails loud."""
    mutated = tmp_path / "build_mutated_probe.py"
    mutated.write_text(
        "import _seat_session\n"
        "def build(adapter):\n"
        "    _seat_session.discard_open_documents(adapter)\n"
        "    return {}\n",
        encoding="utf-8",
    )
    with pytest.raises(AssertionError, match="_seat_session"):
        _assert_parts_do_not_reach_recipe_inert([mutated])


def _main() -> int:
    test_no_part_imports_main_assembly_helper()
    test_no_part_reads_the_assembly_step_registry()
    test_no_part_reaches_recipe_inert_modules()
    print(
        f"OK  part-isolation: {len(part_scripts())} part scripts reach no "
        "assembly helper or recipe-inert module"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
