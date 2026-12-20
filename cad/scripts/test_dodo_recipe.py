"""Regression test for the recipe-change detector in ``dodo.py`` (D2 fix).

``_RecipeTracker`` must decide FULL-vs-REFRESH from the recipe *content* digest
compared against the value saved on the last SUCCESSFUL run, never from doit's
injected ``changed`` arg, which is corrupted after an intervening failed task.
"""

import ast
import contextlib
from functools import cache, lru_cache
import importlib.util
import inspect
import os
import re
import time
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def local_executor(monkeypatch):
    """Pin every recipe test to the LOCAL executor.

    These tests drive ``dodo``'s cached-action internals directly and stub the local
    path (``_exec_com``, ``_com_seat``, ``_cache``). ``HARMONIC_EXECUTOR`` is process
    environment, so a farm-mode parent (a ``farm_build.py`` build runs the
    ``check:recipe`` pytest as a subprocess) leaked ``farm`` in here and sent the
    stubbed leaves to the REAL farm: the fake ``"k" * 64`` cache key came back as
    ``invalid_request: cache key must be a lowercase 64-hex digest`` and three tests
    failed only because of how the suite was invoked. The suite's verdict must not
    depend on the caller's executor.
    """
    monkeypatch.setenv("HARMONIC_EXECUTOR", "local")


def _load_dodo():
    spec = importlib.util.spec_from_file_location("dodo", REPO_ROOT / "dodo.py")
    assert spec is not None and spec.loader is not None, (
        f"could not locate dodo.py under {REPO_ROOT}"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _FakeTask:
    def __init__(self):
        self.value_savers = []

    def saved(self):
        """Mimic doit running value_savers on success and merging the dicts."""
        out = {}
        for saver in self.value_savers:
            out.update(saver())
        return out


def test_recipe_tracker_full_vs_refresh(tmp_path):
    dodo = _load_dodo()
    recipe = tmp_path / "build_x_assembly.py"
    helper = tmp_path / "_session.py"
    recipe.write_text("recipe v0\n")
    helper.write_text("helper v0\n")
    files = [str(recipe), str(helper)]

    def run(values):
        """One up-to-date evaluation: returns (up_to_date, recipe_changed, saved)."""
        tracker = dodo._RecipeTracker("x", files)
        task = _FakeTask()
        up_to_date = tracker(task, values)
        return up_to_date, dodo._RECIPE_CHANGED["x"], task.saved()

    # 1. first ever run: no saved digest -> recipe "changed" -> FULL
    up, changed, saved1 = run({})
    assert up is False and changed is True

    # 2. unchanged recipe vs last success -> up-to-date / REFRESH territory
    up, changed, saved2 = run(saved1)
    assert up is True and changed is False

    # 3. THE D2 CASE: a prior task FAILED, so `values` still holds the last
    #    *successful* digest (savers never ran on failure). Recipe is untouched,
    #    only parts changed -> must still be REFRESH, never a spurious FULL.
    up, changed, _ = run(saved1)  # same last-success values as step 2
    assert up is True and changed is False, "post-failure parts-only must REFRESH"

    # 4. a real recipe edit -> digest differs from last success -> FULL
    recipe.write_text("recipe v1\n")
    up, changed, saved4 = run(saved1)
    assert up is False and changed is True

    # 5. after that FULL succeeds and saves, an unchanged recipe is REFRESH again
    up, changed, _ = run(saved4)
    assert up is True and changed is False


def test_recipe_tracker_detects_any_recipe_member(tmp_path):
    """Editing a shared helper must trigger FULL, just like editing the assembly script."""
    dodo = _load_dodo()
    recipe = tmp_path / "build_x_assembly.py"
    helper = tmp_path / "_session.py"
    hook = tmp_path / "hook.py"
    for f in (recipe, helper, hook):
        f.write_text("v0\n")
    files = [str(recipe), str(helper), str(hook)]

    tracker = dodo._RecipeTracker("x", files)
    task = _FakeTask()
    tracker(task, {})
    saved = task.saved()

    for member in (recipe, helper, hook):
        member.write_text("v1\n")
        t2 = _FakeTask()
        up = dodo._RecipeTracker("x", files)(t2, saved)
        assert up is False, f"editing {member.name} must invalidate the recipe"
        member.write_text("v0\n")  # restore for next iteration


def test_drawing_depends_on_actual_part_execution():
    dodo = _load_dodo()
    token = dodo._part_execution_token("pd_platen_guide")
    part = next(task for task in dodo.task_part() if task["name"] == "pd_platen_guide")
    drawing = next(
        task for task in dodo.task_drawing() if task["name"] == "pd_platen_guide"
    )
    assert token in part["targets"]
    assert token in drawing["file_dep"]


def test_assembly_drawing_depends_on_actual_assembly_execution():
    dodo = _load_dodo()
    token = dodo._assembly_execution_token("pn_pen")
    assembly = next(task for task in dodo.task_assembly() if task["name"] == "pn_pen")
    drawing = next(
        task for task in dodo.task_drawing() if task["name"] == "pn_pen_assembly"
    )
    assert token in assembly["targets"]
    assert token in drawing["file_dep"]


_MISSING_DIGEST = object()


def _make_norm_resolved():
    resolved_cache: dict[str, str] = {}

    def norm_resolved(file_path: str) -> str:
        cached = resolved_cache.get(file_path)
        if cached is None:
            cached = os.path.normcase(str(Path(file_path).resolve()))
            resolved_cache[file_path] = cached
        return cached

    return norm_resolved


def _make_frozen_baseline_digest(
    dodo,
    original,
    *,
    norm_resolved,
    skip_declared_artefacts: bool = True,
):
    """Wrap a path-digest callable so each non-artefact disk file is hashed at most once.

    Missing files (``OSError``) are frozen alongside present digests so concurrent
    farm restores or rewrites under ``cad/out/`` between passes cannot produce
    spurious key diffs. Declared ``.SLDPRT``/``.SLDASM`` targets are bypassed when
    ``skip_declared_artefacts=True`` because their digests are pure recipe functions
    recomputed per pass after clearing ``_ARTEFACT_DIGEST_MEMO``.
    """
    baseline: dict[str, str | object] = {}
    artefact_index = dodo._artefact_index() if skip_declared_artefacts else {}

    def frozen(file_path: str) -> str:
        if (
            skip_declared_artefacts
            and file_path.lower().endswith((".sldprt", ".sldasm"))
            and dodo._artefact_key(file_path) in artefact_index
        ):
            return original(file_path)
        key = norm_resolved(file_path)
        cached = baseline.get(key)
        if cached is _MISSING_DIGEST:
            raise FileNotFoundError(file_path)
        if cached is not None:
            return cached
        try:
            digest = original(file_path)
        except OSError:
            baseline[key] = _MISSING_DIGEST
            raise
        baseline[key] = digest
        return digest

    return frozen


def _make_release_bump_key_snapshot(
    dodo, monkeypatch, *, revision_file: Path | None = None
):
    """Return ``(norm_resolved, revision_key, keys)`` over one frozen baseline snapshot."""
    norm_resolved = _make_norm_resolved()
    revision_path = (
        Path(dodo.RELEASE_VERSION_FILE) if revision_file is None else Path(revision_file)
    )
    revision_key = norm_resolved(str(revision_path))
    original = dodo.ContentChecker._digest
    baseline_digest = _make_frozen_baseline_digest(
        dodo, original, norm_resolved=norm_resolved
    )

    def bumped_digest(file_path: str) -> str:
        digest = baseline_digest(file_path)
        if norm_resolved(file_path) == revision_key:
            return f"bumped-{digest}"
        return digest

    monkeypatch.setattr(dodo._cache, "_rel", lru_cache(maxsize=None)(dodo._cache._rel))
    monkeypatch.setattr(dodo, "_rel_tag", lru_cache(maxsize=None)(dodo._rel_tag))

    def keys(
        target_rows: list[tuple[str, list[str]]], *, bump_release: bool = False
    ) -> dict[str, str]:
        dodo._ARTEFACT_DIGEST_MEMO.clear()
        digest_fn = bumped_digest if bump_release else baseline_digest
        monkeypatch.setattr(dodo.ContentChecker, "_digest", staticmethod(digest_fn))
        return {
            label: dodo._cache.key_inputs(deps, digest_fn)[0]
            for label, deps in target_rows
        }

    return norm_resolved, revision_key, keys


def test_release_bump_rekeys_only_stamp_leaves(monkeypatch):
    """The key-dump regression: a release.yaml bump moves only the two stamp leaves.

    ``release.yaml`` is a declared input of ``package:stamp:solidworks`` and
    ``package:stamp:slddrw`` and of no other cached COM leaf (0 parts, 0
    assemblies, 0 drawings, 0 feature STEPs, 0 export, 0 pack). Every
    cacheable leaf's remote-cache key is computed twice through the real dep
    graph -- once as-is, once with release.yaml's content digest changed (what
    a ``next_revision`` bump does). Transitive paths count: part, assembly,
    drawing, feature-STEP and export digests fold their recipe closures, so any
    helper that still read ``_config.release_revision`` would re-key its whole
    family here.
    """
    import _buildgraph as bg

    dodo = _load_dodo()
    rows = dodo._cache_rows()
    norm_resolved, revision_key, keys = _make_release_bump_key_snapshot(dodo, monkeypatch)

    carrying = sorted(
        label
        for label, deps in rows
        if any(norm_resolved(dep) == revision_key for dep in deps)
    )
    assert carrying == ["package:stamp:slddrw", "package:stamp:solidworks"]

    try:
        before = keys(rows)
        after = keys(rows, bump_release=True)

        assert before.keys() == after.keys()
        assert len(before) > 200  # every part, assembly, drawing, feature and gate leaf
        moved = sorted(label for label in before if before[label] != after[label])
        assert moved == ["package:stamp:slddrw", "package:stamp:solidworks"]

        # Negative control: if a shared part helper re-introduces a
        # _config.release_revision() read, parts immediately start moving on a bump.
        orig_config_files_of = bg.config_files_of
        part_props = (dodo.SCRIPTS_DIR / "_part_properties.py").resolve()
        probe_script = (dodo.SCRIPTS_DIR / "build_pd_platen_guide.py").resolve()

        def leaky_config_files_of(script: Path) -> frozenset[str]:
            tokens = orig_config_files_of(script)
            if Path(script).resolve() == part_props or any(
                Path(dep).resolve() == part_props for dep in bg.module_deps_of(script)
            ):
                return tokens | {"release.yaml"}
            return tokens

        monkeypatch.setattr(dodo, "config_files_of", leaky_config_files_of)
        leaky_rows = [
            ("part:pd_platen_guide", dodo._part_file_deps(probe_script, "pd_platen_guide"))
        ]
        leaky_before = keys(leaky_rows)
        leaky_after = keys(leaky_rows, bump_release=True)
        assert leaky_before["part:pd_platen_guide"] != leaky_after["part:pd_platen_guide"]
    finally:
        dodo._ARTEFACT_DIGEST_MEMO.clear()


def test_release_bump_rekey_snapshot_ignores_concurrent_out_mutations(
    tmp_path, monkeypatch
):
    """Concurrent farm restores under ``cad/out/`` between ``before`` and ``after``
    passes must not cause false-positive key moves, while bumping ``release.yaml``
    still moves the two stamp leaves and a leaky part row."""
    dodo = _load_dodo()
    monkeypatch.setattr(dodo, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(dodo._cache, "REPO_ROOT", tmp_path)

    release_yaml = tmp_path / "cad" / "config" / "release.yaml"
    release_yaml.parent.mkdir(parents=True)
    release_yaml.write_text("next_revision: 1\n", encoding="utf-8")

    part_script = tmp_path / "cad" / "scripts" / "build_pd_platen_guide.py"
    part_script.parent.mkdir(parents=True)
    part_script.write_text("PART_NAME = 'pd-platen-guide'\n", encoding="utf-8")

    sheet_existing = tmp_path / "cad" / "out" / "pdf" / "sheet-existing.pdf"
    sheet_existing.parent.mkdir(parents=True)
    sheet_existing.write_bytes(b"%PDF-1.4 before\n")
    sheet_restored = tmp_path / "cad" / "out" / "pdf" / "sheet-restored.pdf"
    exec_token = tmp_path / "cad" / "out" / "sldprt" / ".pd-platen-guide.execution"

    raw_digest = dodo.ContentChecker._digest
    old_existing_digest = raw_digest(str(sheet_existing))

    rows = [
        ("package:stamp:slddrw", [str(release_yaml)]),
        ("package:stamp:solidworks", [str(release_yaml)]),
        ("check:machinist_review:sheet_restored", [str(sheet_restored)]),
        ("check:machinist_review:sheet_existing", [str(sheet_existing)]),
        ("drawing:pd_platen_guide", [str(part_script), str(exec_token)]),
        ("part:pd_platen_guide", [str(part_script)]),
    ]

    _norm, _rev_key, keys = _make_release_bump_key_snapshot(
        dodo, monkeypatch, revision_file=release_yaml
    )
    try:
        before = keys(rows)

        # Simulate concurrent farm leaves creating/rewriting cad/out/ artefacts
        # between the before and after passes.
        sheet_restored.write_bytes(b"%PDF-1.4 restored-mid-test\n")
        sheet_existing.write_bytes(b"%PDF-1.4 overwritten-mid-test\n")
        exec_token.parent.mkdir(parents=True, exist_ok=True)
        exec_token.write_text("a" * 64 + "\n", encoding="utf-8")

        # Positive control: disk contents genuinely changed under raw ContentChecker._digest.
        assert raw_digest(str(sheet_existing)) != old_existing_digest
        assert raw_digest(str(sheet_restored))
        assert raw_digest(str(exec_token))

        after = keys(rows, bump_release=True)
        moved = sorted(label for label in before if before[label] != after[label])
        assert moved == ["package:stamp:slddrw", "package:stamp:solidworks"]

        # Negative control: a leaky part helper carrying release.yaml (even via an
        # unnormalized path spelling) still moves on a bump.
        unnormalized_release = str(release_yaml.parent / ".." / "config" / "release.yaml")
        leaky_rows = [("part:pd_platen_guide", [str(part_script), unnormalized_release])]
        assert (
            keys(leaky_rows)["part:pd_platen_guide"]
            != keys(leaky_rows, bump_release=True)["part:pd_platen_guide"]
        )
    finally:
        dodo._ARTEFACT_DIGEST_MEMO.clear()


def test_drawing_tasks_depend_on_all_selected_layout_templates():
    dodo = _load_dodo()
    tasks = {task["name"]: task for task in dodo.task_drawing()}

    assert tasks.keys() == dodo.DRAWINGS_BY_NAME.keys()
    for stem, spec in dodo.DRAWINGS_BY_NAME.items():
        layouts = dict.fromkeys((spec.layout, *spec.additional_layouts))
        selected = {
            str(dodo.DRAWING_TEMPLATES[layout].path.resolve()) for layout in layouts
        }
        assert {str(path.resolve()) for path in spec.assets} == selected, stem
        template_deps = {
            str(Path(path).resolve())
            for path in tasks[stem]["file_dep"]
            if Path(path).suffix.casefold() == ".drwdot"
        }
        assert template_deps == selected, stem


@pytest.mark.parametrize(
    ("stem", "rows"),
    [
        # cone_gear_shaft and the drive-train sheet read the cone gear's
        # grouped spec. (R1 hard-codes the crank numbers crank_pinion_spec
        # prints, test_crank_pinion_drawing pins them to the registry, so the
        # pin sheet no longer reads a foreign row.)
        ("dt_cone_gear_shaft", ("dt-cone-gear",)),
        ("dt_drive_train_assembly", ("dt-cone-gear",)),
    ],
)
def test_drawing_depends_on_the_config_rows_its_closure_reads(stem, rows):
    """Codex #936 T_oyK: a sheet that prints another part's registry row must
    go stale, and miss the cache, when only that row changes."""
    dodo = _load_dodo()
    spec = dodo.DRAWINGS_BY_NAME[stem]
    deps = set(dodo._drawing_file_deps(stem))
    for row in rows:
        assert str((dodo.CONFIG_DIR / "parts" / f"{row}.yaml").resolve()) in deps
    assert set(dodo._config_deps(spec.script, spec.part, "drawing")) <= deps
    drawing = next(task for task in dodo.task_drawing() if task["name"] == stem)
    assert deps <= set(drawing["file_dep"])


def test_every_drawing_carries_its_config_read_set():
    dodo = _load_dodo()
    for stem, spec in dodo.DRAWINGS_BY_NAME.items():
        config = set(dodo._config_deps(spec.script, spec.part, "drawing"))
        assert config <= set(dodo._drawing_file_deps(stem)), stem


def test_drawing_reading_a_foreign_part_row_carries_that_row(tmp_path):
    """The Codex example itself: a draw script that prints pivot-bracket's
    number from the registry depends on parts/ch-pivot-bracket.yaml."""
    dodo = _load_dodo()
    script = tmp_path / "draw_foreign_row_probe.py"
    script.write_text(
        'import _config\nPIVOT_NUMBER = _config.parts("ch-pivot-bracket")["number"]\n',
        encoding="utf-8",
    )
    deps = dodo._config_deps(script, "fr_rocker_arm_support", "drawing")
    parts = dodo.CONFIG_DIR / "parts"
    assert str((parts / "ch-pivot-bracket.yaml").resolve()) in deps
    # A literal read names its row; it does not also pull the sheet's own row.
    assert str((parts / "fr-rocker-arm-support.yaml").resolve()) not in deps


# Every source that reads the registry through a NON-literal part name
# (config_files_of's "parts/*" token) inside a drawing closure, and why that
# name is the drawing's OWN part.  dodo._expand_parts_token narrows "parts/*"
# to the own row for a drawing on exactly this premise; a new dynamic reader
# must be reviewed here, or the narrowing would hide a foreign row edit.
_DRAWING_OWN_ROW_READERS = {
    # part_properties(name): the name arrives from a caller, pinned below to
    # build_<own part>.py's PART_NAME.
    "_part_properties.py",
    # save_part_and_images(adapter, name) forwards its caller's part name to
    # part_properties(name), which the dynamic-row scan sees here.
    "_part_save.py",
    # save_simplified_part(adapter, part_name) forwards the same caller-owned
    # name to save_part_and_images; its entrypoint is pinned below as well.
    "_simplified_part.py",
    # apply_drawing_properties(adapter, name): same callers, same pin.
    "_drawing_marks.py",
    # _config.parts(stock.part_name) after the source identity check
    # (spec.source.stem == stock.part_name).
    "_purchased_fastener_drawing.py",
    # The configured sheet reads spec.source.stem, derived from spec.part;
    # output artifact labels cannot select a foreign registry row.
    "_purchased_variant_drawing.py",
    # Configured purchased members read/export only the part_name supplied by
    # their producer. The caller argument checks below cover these entrypoints.
    "_part_configuration_exports.py",
    "_purchased_part_variants.py",
    # Supplier stock diagrams bind source = spec.source before their registry
    # read; the binding and callers' own registered SPEC are checked below.
    "_supplier_spring_drawing.py",
}
# Registry-reading helper -> (argument index, keyword spelling).
_OWN_ROW_HELPERS = {
    "part_properties": (0, "part_name"),
    "save_part_and_images": (1, "part_name"),
    "save_simplified_part": (1, "part_name"),
    "apply_drawing_properties": (1, "part_name"),
    "member_configurations": (0, "stem"),
    "require_member_configurations": (0, "part_name"),
    "create_member_configurations": (1, "part_name"),
    "apply_member_properties": (1, "part_name"),
    "assert_member_properties": (1, "part_name"),
    "save_member_part": (1, "part_name"),
    "export_member_configurations": (1, "part_name"),
    "configuration_export_paths": (0, "stem"),
    "configuration_producer_paths": (0, "stem"),
    "part_configuration_outputs": (0, "stem"),
    "validate_member_exports": (0, "stem"),
    "build_supplier_spring_drawing": (1, "spec"),
}


def _module_part_name(tree: ast.Module) -> str | None:
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and any(
                isinstance(t, ast.Name) and t.id == "PART_NAME" for t in node.targets
            )
            and isinstance(node.value, ast.Constant)
        ):
            return node.value.value
    return None


def _helper_name_arguments(tree: ast.AST) -> tuple[tuple[str, str], ...]:
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        if name not in _OWN_ROW_HELPERS:
            continue
        index, keyword = _OWN_ROW_HELPERS[name]
        args = [*node.args[index : index + 1]]
        args += [kw.value for kw in node.keywords if kw.arg == keyword]
        assert len(args) == 1, f"{name}: missing or ambiguous part-name argument"
        found.extend((name, ast.unparse(arg)) for arg in args)
    return tuple(found)


def _registered_drawing_spec(tree: ast.Module) -> str | None:
    """Return the registered drawing only when SPEC has one unshadowed binding."""
    imported = any(
        isinstance(node, ast.ImportFrom)
        and node.module == "_drawing_registry"
        and any(alias.name == "DRAWINGS_BY_NAME" and alias.asname is None for alias in node.names)
        for node in tree.body
    )
    bindings = [
        node.value
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "SPEC" for target in node.targets)
    ]
    if not imported or len(bindings) != 1:
        return None
    # Only the one module assignment may bind SPEC. AST name stores cover
    # assignments, loops, with-targets and comprehensions; parameters, imports,
    # definitions, exception handlers and pattern captures bind names separately.
    if sum(
        isinstance(node, ast.Name) and node.id == "SPEC"
        and isinstance(node.ctx, (ast.Store, ast.Del))
        for node in ast.walk(tree)
    ) != 1:
        return None
    for node in ast.walk(tree):
        if isinstance(node, ast.arg) and node.arg == "SPEC":
            return None
        if isinstance(node, ast.alias) and (
            (node.asname or node.name.split(".")[0]) == "SPEC" or node.name == "*"
        ):
            return None
        if isinstance(
            node,
            (ast.FunctionDef, ast.ClassDef,
             ast.ExceptHandler, ast.MatchAs, ast.MatchStar),
        ) and node.name == "SPEC":
            return None
        if isinstance(node, ast.MatchMapping) and node.rest == "SPEC":
            return None
    value = bindings[0]
    if not (
        isinstance(value, ast.Subscript)
        and isinstance(value.value, ast.Name)
        and value.value.id == "DRAWINGS_BY_NAME"
        and isinstance(value.slice, ast.Constant)
        and isinstance(value.slice.value, str)
    ):
        return None
    return value.slice.value


def _registered_source_row(tree: ast.Module) -> str | None:
    """Only the declared drawing's native source can select its dynamic row."""
    registered = _registered_drawing_spec(tree)
    if registered is None or any(
        isinstance(node, ast.Import)
        and any(alias.name == "_config" and alias.asname for alias in node.names)
        for node in ast.walk(tree)
    ):
        return None
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "_config"
        and node.func.attr == "parts"
    ]
    if not calls or any(
        len(call.args) != 1
        or call.keywords
        or ast.unparse(call.args[0]) != "SPEC.source.stem"
        for call in calls
    ):
        return None
    return registered


@pytest.mark.parametrize(
    "name,index",
    (
        ("require_member_configurations", 0),
        ("create_member_configurations", 1),
        ("save_member_part", 1),
        ("apply_member_properties", 1),
        ("assert_member_properties", 1),
        ("save_simplified_part", 1),
        ("member_configurations", 0),
        ("export_member_configurations", 1),
        ("configuration_export_paths", 0),
        ("configuration_producer_paths", 0),
        ("part_configuration_outputs", 0),
        ("validate_member_exports", 0),
    ),
)
@pytest.mark.parametrize("selected", ("PART_NAME", "foreign_part", None))
@pytest.mark.parametrize("keyword_call", (False, True))
def test_configured_member_row_calls_reject_foreign_or_missing_part_inputs(
    monkeypatch, tmp_path, name, index, selected, keyword_call
):
    import _buildgraph as bg

    script = tmp_path / "build_sh_vn_chain_link.py"
    arguments = ["adapter"] * index
    if selected is not None:
        _index, keyword = _OWN_ROW_HELPERS[name]
        arguments.append(f"{keyword}={selected}" if keyword_call else selected)
    script.write_text(
        'import _config\nPART_NAME = "sh-vn-chain-link"\n'
        '_config.parts(PART_NAME)\n'
        f"{name}({', '.join(arguments)})\n",
        encoding="utf-8",
    )
    spec = SimpleNamespace(script=script, part="sh_vn_chain_link")
    monkeypatch.setitem(
        globals(), "_load_dodo",
        lambda: SimpleNamespace(DRAWINGS_BY_NAME={"fixture": spec}),
    )
    monkeypatch.setattr(bg, "module_deps_of", lambda _script: ())
    if selected == "PART_NAME":
        test_drawing_closures_read_no_foreign_dynamic_part_row()
    else:
        with pytest.raises(AssertionError):
            test_drawing_closures_read_no_foreign_dynamic_part_row()


@pytest.mark.parametrize("registered", ("fixture", "foreign", None))
@pytest.mark.parametrize("selector", ("SPEC.source.stem", "foreign_source.stem"))
@pytest.mark.parametrize("aliased_read", (False, True))
@pytest.mark.parametrize(
    "filename",
    ("draw_fixture.py", "draw_sh_vn_chain_link.py",
     "draw_sh_vn_music_wire.py", "draw_sh_vn_thumb_screw.py"),
)
def test_drawing_source_rows_require_the_selected_registered_native(
    monkeypatch, tmp_path, registered, selector, aliased_read, filename
):
    import _buildgraph as bg

    script = tmp_path / filename
    binding = "" if registered is None else f"SPEC = DRAWINGS_BY_NAME[{registered!r}]\n"
    extra_read = (
        "import _config as cfg\ncfg.parts(foreign_source.stem)\n"
        if aliased_read
        else ""
    )
    script.write_text(
        "from _drawing_registry import DRAWINGS_BY_NAME\nimport _config\n"
        + binding
        + f"_config.parts({selector})\n" + extra_read,
        encoding="utf-8",
    )
    spec = SimpleNamespace(script=script, part="sh_vn_thumb_screw")
    monkeypatch.setitem(
        globals(), "_load_dodo",
        lambda: SimpleNamespace(DRAWINGS_BY_NAME={"fixture": spec}),
    )
    monkeypatch.setattr(bg, "module_deps_of", lambda _script: ())
    if registered == "fixture" and selector == "SPEC.source.stem" and not aliased_read:
        test_drawing_closures_read_no_foreign_dynamic_part_row()
    else:
        with pytest.raises(AssertionError):
            test_drawing_closures_read_no_foreign_dynamic_part_row()


@pytest.mark.parametrize(
    "filename", ("draw_sh_vn_music_wire.py", "draw_sh_vn_thumb_screw.py"),
)
@pytest.mark.parametrize("reader", ("direct", "supplier", "supplier_keyword"))
@pytest.mark.parametrize(
    "shadow",
    (
        "SPEC = foreign_spec\n",
        "def read(SPEC):\n    return {read}\n",
        "def read(*, SPEC):\n    return {read}\n",
        "read = lambda SPEC: {read}\n",
        "def read():\n    SPEC = foreign_spec\n    return {read}\n",
        "for SPEC in foreign_specs:\n    pass\n",
        "with foreign_context() as SPEC:\n    pass\n",
        "rows = [SPEC for SPEC in foreign_specs]\n",
        "try:\n    pass\nexcept Exception as SPEC:\n    pass\n",
        "match foreign_spec:\n    case SPEC:\n        pass\n",
        "match foreign_spec:\n    case [*SPEC]:\n        pass\n",
        "match foreign_spec:\n    case {{**SPEC}}:\n        pass\n",
        "import foreign_spec as SPEC\n",
        "from foreign_module import SPEC\n",
        "def SPEC():\n    pass\n",
        "class SPEC:\n    pass\n",
        "del SPEC\n",
    ),
)
def test_registered_drawing_spec_rejects_shadowed_spec(
    monkeypatch, tmp_path, filename, shadow, reader
):
    import _buildgraph as bg

    script = tmp_path / filename
    read = (
        "_config.parts(SPEC.source.stem)" if reader == "direct"
        else "build_supplier_spring_drawing(adapter, spec=SPEC)"
        if reader == "supplier_keyword"
        else "build_supplier_spring_drawing(adapter, SPEC)"
    )
    shadow = shadow.format(read=read)
    valid = (
        "from _drawing_registry import DRAWINGS_BY_NAME\nimport _config\n"
        "SPEC = DRAWINGS_BY_NAME['fixture']\n"
        f"def read():\n    return {read}\n"
    )
    spec = SimpleNamespace(script=script, part=filename.removeprefix("draw_").removesuffix(".py"))
    monkeypatch.setitem(
        globals(), "_load_dodo",
        lambda: SimpleNamespace(DRAWINGS_BY_NAME={"fixture": spec}),
    )
    monkeypatch.setattr(bg, "module_deps_of", lambda _script: ())
    script.write_text(valid, encoding="utf-8")
    assert _registered_drawing_spec(ast.parse(valid)) == "fixture"
    if reader == "direct":
        assert _registered_source_row(ast.parse(valid)) == "fixture"
    test_drawing_closures_read_no_foreign_dynamic_part_row()
    script.write_text(valid + shadow, encoding="utf-8")
    assert _registered_drawing_spec(ast.parse(valid + shadow)) is None
    if reader == "direct":
        assert _registered_source_row(ast.parse(valid + shadow)) is None
    with pytest.raises(AssertionError):
        test_drawing_closures_read_no_foreign_dynamic_part_row()


@pytest.mark.parametrize(
    "filename",
    ("draw_sh_vn_chain_link.py", "draw_sh_vn_music_wire.py", "draw_sh_vn_thumb_screw.py"),
)
@pytest.mark.parametrize(
    "call",
    ("apply_drawing_properties(adapter, foreign_part)",
     "configuration_export_paths(stem=foreign_part)"),
)
def test_registered_drawing_readers_reject_direct_part_helper_calls(
    monkeypatch, tmp_path, filename, call
):
    import _buildgraph as bg

    script = tmp_path / filename
    valid = (
        "from _drawing_registry import DRAWINGS_BY_NAME\nimport _config\n"
        "SPEC = DRAWINGS_BY_NAME['fixture']\n"
        "_config.parts(SPEC.source.stem)\n"
    )
    spec = SimpleNamespace(script=script, part="sh_vn_chain_link")
    monkeypatch.setitem(
        globals(), "_load_dodo",
        lambda: SimpleNamespace(DRAWINGS_BY_NAME={"fixture": spec}),
    )
    monkeypatch.setattr(bg, "module_deps_of", lambda _script: ())
    script.write_text(valid, encoding="utf-8")
    test_drawing_closures_read_no_foreign_dynamic_part_row()
    script.write_text(valid + call + "\n", encoding="utf-8")
    with pytest.raises(AssertionError):
        test_drawing_closures_read_no_foreign_dynamic_part_row()


@pytest.mark.parametrize("registered", ("fixture", "foreign"))
@pytest.mark.parametrize("selected", ("SPEC", "foreign_spec"))
@pytest.mark.parametrize("keyword_call", (False, True))
def test_supplier_drawing_call_requires_own_registered_spec(
    monkeypatch, tmp_path, registered, selected, keyword_call
):
    import _buildgraph as bg

    script = tmp_path / "draw_fixture.py"
    argument = f"spec={selected}" if keyword_call else selected
    candidate = (
        "from _drawing_registry import DRAWINGS_BY_NAME\n"
        f"SPEC = DRAWINGS_BY_NAME[{registered!r}]\n"
        f"build_supplier_spring_drawing(adapter, {argument})\n"
    )
    spec = SimpleNamespace(script=script, part="sh_vn_chain_link")
    monkeypatch.setitem(
        globals(), "_load_dodo",
        lambda: SimpleNamespace(DRAWINGS_BY_NAME={"fixture": spec}),
    )
    monkeypatch.setattr(bg, "module_deps_of", lambda _script: ())
    valid_argument = "spec=SPEC" if keyword_call else "SPEC"
    script.write_text(
        "from _drawing_registry import DRAWINGS_BY_NAME\n"
        "SPEC = DRAWINGS_BY_NAME['fixture']\n"
        f"build_supplier_spring_drawing(adapter, {valid_argument})\n",
        encoding="utf-8",
    )
    test_drawing_closures_read_no_foreign_dynamic_part_row()
    script.write_text(candidate, encoding="utf-8")
    if registered == "fixture" and selected == "SPEC":
        test_drawing_closures_read_no_foreign_dynamic_part_row()
    else:
        with pytest.raises(AssertionError):
            test_drawing_closures_read_no_foreign_dynamic_part_row()


@pytest.mark.parametrize("selected", ("part_name", "foreign_part"))
@pytest.mark.parametrize("extra_call", (False, True))
def test_simplified_part_wrapper_requires_exact_passthrough(
    monkeypatch, tmp_path, selected, extra_call
):
    import _buildgraph as bg

    script = tmp_path / "draw_fixture.py"
    script.write_text("", encoding="utf-8")
    wrapper = tmp_path / "_simplified_part.py"
    candidate = (
        "def save_simplified_part(adapter, part_name):\n"
        f"    save_part_and_images(adapter, {selected})\n"
        + ("save_part_and_images(adapter, foreign_part)\n" if extra_call else "")
    )
    spec = SimpleNamespace(script=script, part="sh_vn_chain_link")
    monkeypatch.setitem(
        globals(), "_load_dodo",
        lambda: SimpleNamespace(DRAWINGS_BY_NAME={"fixture": spec}),
    )
    monkeypatch.setattr(bg, "module_deps_of", lambda _script: (wrapper,))
    wrapper.write_text(
        "def save_simplified_part(adapter, part_name):\n"
        "    save_part_and_images(adapter, part_name)\n",
        encoding="utf-8",
    )
    test_drawing_closures_read_no_foreign_dynamic_part_row()
    wrapper.write_text(candidate, encoding="utf-8")
    if selected == "part_name" and not extra_call:
        test_drawing_closures_read_no_foreign_dynamic_part_row()
    else:
        with pytest.raises(AssertionError):
            test_drawing_closures_read_no_foreign_dynamic_part_row()


@pytest.mark.parametrize("binding", ("spec.source", "foreign_spec.source"))
@pytest.mark.parametrize("rebind", (False, True))
def test_supplier_row_reader_requires_unmodified_source_binding(
    monkeypatch, tmp_path, binding, rebind
):
    import _buildgraph as bg

    script = tmp_path / "draw_fixture.py"
    script.write_text("", encoding="utf-8")
    supplier = tmp_path / "_supplier_spring_drawing.py"
    candidate = (
        "import _config\n"
        "def build_supplier_spring_drawing(adapter, spec):\n"
        f"    source = {binding}\n"
        + ("    source = foreign_spec.source\n" if rebind else "")
        + "    return _config.parts(source.stem)\n"
    )
    spec = SimpleNamespace(script=script, part="sh_vn_chain_link")
    monkeypatch.setitem(
        globals(), "_load_dodo",
        lambda: SimpleNamespace(DRAWINGS_BY_NAME={"fixture": spec}),
    )
    monkeypatch.setattr(bg, "module_deps_of", lambda _script: (supplier,))
    supplier.write_text(
        "import _config\n"
        "def build_supplier_spring_drawing(adapter, spec):\n"
        "    source = spec.source\n"
        "    return _config.parts(source.stem)\n",
        encoding="utf-8",
    )
    test_drawing_closures_read_no_foreign_dynamic_part_row()
    supplier.write_text(candidate, encoding="utf-8")
    if binding == "spec.source" and not rebind:
        test_drawing_closures_read_no_foreign_dynamic_part_row()
    else:
        with pytest.raises(AssertionError):
            test_drawing_closures_read_no_foreign_dynamic_part_row()


def test_no_com_leaf_closure_reads_the_review_only_config():
    """The necessity register and the check register are read by review
    alone (owner ruling 2026-11-24: the reason
    lives in the part's registry without rebuilding the part). A recipe that
    read one, by name or through a whole-config read, would turn every
    reason into a SolidWorks rebuild."""
    import _buildgraph as bg

    scripts = [
        *bg.part_scripts(),
        *(bg.script_for(stem) for stem in bg.ASSEMBLY_ORDER),
        *bg.SCRIPTS_DIR.glob("draw_*.py"),
        bg.SCRIPTS_DIR / "export_features.py",
    ]
    review_only = ("necessity/", "checks/")
    loaders = {"machinist_necessity.py", "check_register.py"}
    for script in scripts:
        tokens = bg.config_files_of(script)
        assert "**" not in tokens, script.name
        assert not [tok for tok in tokens if tok.startswith(review_only)], script.name
        modules = {Path(path).name for path in bg.module_deps_of(script)}
        assert not loaders & modules, script.name


def test_drawing_closures_read_no_foreign_dynamic_part_row():
    import _buildgraph as bg

    dodo = _load_dodo()
    drawing_names = {
        spec.script.resolve(): stem for stem, spec in dodo.DRAWINGS_BY_NAME.items()
    }

    @cache
    def source_facts(source: Path):
        # A shared helper can occur in every drawing closure. Source is unchanged
        # throughout this scan; cache immutable facts, not a production AST oracle.
        try:
            tokens = bg._config_tokens_in_source(source)
        except bg._UnknownConfigUse:
            return None  # the whole-config fallback narrows nothing
        tree = ast.parse(source.read_text(encoding="utf-8"))
        calls = _helper_name_arguments(tree)
        supplier_calls = tuple(
            call for call in calls if call[0] == "build_supplier_spring_drawing"
        )
        if supplier_calls:
            # A SPEC-shaped expression is safe only if it selects this script's
            # own registered drawing, not another drawing's native source.
            assert source in drawing_names, (source.name, supplier_calls)
            assert _registered_drawing_spec(tree) == drawing_names[source], source.name
            assert {arg for _name, arg in supplier_calls} <= {"SPEC"}, supplier_calls
        if source.name == "_supplier_spring_drawing.py":
            reads = [
                node for node in ast.walk(tree)
                if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute) and node.func.attr == "parts"
                and bg._literal_first_arg(node) is None
            ]
            arguments = {
                ast.unparse(node.args[0]) if node.args else "<whole registry>"
                for node in reads
            }
            assert arguments == {"source.stem"}, (source.name, arguments)
        if source.name == "_supplier_spring_drawing.py":
            # source is only an alias for the caller's spec, never a foreign row.
            supplier = next(
                node for node in tree.body
                if isinstance(node, ast.FunctionDef)
                and node.name == "build_supplier_spring_drawing"
            )
            assert supplier.args.args[1].arg == "spec"
            local_nodes = tuple(ast.walk(supplier))
            assert all(read in local_nodes for read in reads), source.name
            binding = next(
                node for node in supplier.body
                if isinstance(node, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "source" for t in node.targets)
            )
            assert isinstance(binding.value, ast.Attribute)
            assert binding.value.attr == "source"
            assert isinstance(binding.value.value, ast.Name)
            assert binding.value.value.id == "spec"
            assert [
                node.id
                for node in local_nodes
                if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)
                and node.id in {"source", "spec"}
            ] == ["source"], source.name
        if source.name == "_simplified_part.py":
            # This wrapper forwards the caller's part_name. Keep its exact
            # boundary checked; save_simplified_part callers still go through
            # the own-builder/PART_NAME checks below.
            wrapper = next(
                node for node in tree.body
                if isinstance(node, ast.FunctionDef)
                and node.name == "save_simplified_part"
            )
            assert wrapper.args.args[1].arg == "part_name"
            assert _helper_name_arguments(tree) == _helper_name_arguments(wrapper) == (
                ("save_part_and_images", "part_name"),
            )
            return tokens, (), None
        if source.name in _DRAWING_OWN_ROW_READERS:
            return tokens, supplier_calls, None  # checked/forwarded identities only
        return tokens, calls, _module_part_name(tree)

    for stem, spec in dodo.DRAWINGS_BY_NAME.items():
        script = spec.script.resolve()
        own_build = f"build_{spec.part}.py"
        for source in (script, *(Path(path) for path in bg.module_deps_of(script))):
            facts = source_facts(source)
            if facts is None:
                continue
            tokens, calls, part_name = facts
            if "parts/*" in tokens:
                registered_source = source == script and _registered_source_row(
                    ast.parse(source.read_text(encoding="utf-8"))
                ) == stem
                assert (
                    source.name in {*_DRAWING_OWN_ROW_READERS, own_build}
                    or registered_source
                ), (
                    f"drawing:{stem} reaches a new dynamic registry read in "
                    f"{source.name}; review it against _expand_parts_token"
                )
            supplier_calls = tuple(
                call for call in calls if call[0] == "build_supplier_spring_drawing"
            )
            if supplier_calls:
                assert source == script, (stem, source.name, supplier_calls)
            calls = tuple(
                call for call in calls if call[0] != "build_supplier_spring_drawing"
            )
            if not calls:
                continue
            assert source.name == own_build, (stem, source.name, calls)
            assert {arg for _name, arg in calls} == {"PART_NAME"}, (stem, calls)
            assert part_name == spec.part.replace("_", "-"), stem


@pytest.fixture
def isolated_drawing_keys(tmp_path, monkeypatch):
    """Copy real drawing closures; keep all native inputs and writes isolated."""
    import _buildgraph as bg

    dodo = _load_dodo()
    stems = ("pd_platen_guide", "sh_vn_thumb_screw", "pn_pen_assembly")
    release_relative = dodo.RELEASE_VERSION_FILE.relative_to(REPO_ROOT)
    config_relative = dodo.CONFIG_DIR.relative_to(REPO_ROOT)
    # The drawing recipe folds the config rows its closure reads (Codex #936
    # T_oyK), so the checkout carries the config tree its keys hash.
    sources = {dodo.RELEASE_VERSION_FILE, *dodo.CONFIG_DIR.rglob("*.yaml")}
    for stem in stems:
        spec = dodo.DRAWINGS_BY_NAME[stem]
        sources.update((spec.script, *spec.assets))
        sources.update(Path(path) for path in dodo._helper_deps(spec.script))
    contents = {
        path.resolve().relative_to(REPO_ROOT): path.read_bytes() for path in sources
    }

    def clear_closure():
        bg.clear_import_caches()
        bg.config_files_of.cache_clear()

    def checkout(name="repo", *, crlf=False, drawing_stems=stems):
        root = tmp_path / name
        scripts = root / "cad" / "scripts"
        for relative, content in contents.items():
            copied = root / relative
            copied.parent.mkdir(parents=True, exist_ok=True)
            if crlf and copied.suffix == ".py":
                content = content.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
            copied.write_bytes(content)
        monkeypatch.setattr(dodo, "REPO_ROOT", root)
        monkeypatch.setattr(dodo._cache, "REPO_ROOT", root)
        monkeypatch.setattr(dodo, "SCRIPTS_DIR", scripts)
        monkeypatch.setattr(bg, "SCRIPTS_DIR", scripts)
        monkeypatch.setattr(dodo, "CONFIG_DIR", root / config_relative)
        monkeypatch.setattr(bg, "CONFIG_DIR", dodo.CONFIG_DIR)
        monkeypatch.setattr(bg, "ASSEMBLY_CONTRACT_DIR", dodo.CONFIG_DIR / "assemblies")
        monkeypatch.setattr(dodo, "CAD_OUT", root / "cad" / "out")
        monkeypatch.setattr(bg, "CAD_OUT", dodo.CAD_OUT)
        monkeypatch.setattr(
            dodo,
            "RELEASE_VERSION_FILE",
            root / release_relative,
        )
        native_recipe = root / "native-recipe.py"
        native_recipe.write_bytes(b"MODEL_DIMENSION = 1\n")
        monkeypatch.setattr(
            dodo, "_part_file_deps", lambda _script, _stem: [str(native_recipe)]
        )
        monkeypatch.setattr(dodo, "_recipe_files", lambda _stem: [str(native_recipe)])
        monkeypatch.setattr(dodo, "references_of", lambda _stem: ())

        def load_isolated(path: Path, name: str) -> ModuleType:
            module = ModuleType(name)
            module.__file__ = str(path)
            monkeypatch.setitem(sys.modules, module.__name__, module)
            # Compile current bytes directly: same-size, same-second row edits
            # must not be hidden by Python's timestamp-based .pyc cache.
            exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
            return module

        def reload_registry():
            # The copied row schema roots every spec path in the checkout; the
            # copied registry imports it under its real name.
            load_isolated(scripts / "_drawing_types.py", "_drawing_types")
            module = load_isolated(
                scripts / "_drawing_registry.py", "_isolated_drawing_registry"
            )
            monkeypatch.setattr(dodo, "DRAWINGS_BY_NAME", module.DRAWINGS_BY_NAME)

        reload_registry()
        index = {}
        for stem in drawing_stems:
            spec = dodo.DRAWINGS_BY_NAME[stem]
            kind = spec.source_kind
            source = Path(
                dodo._sldasm(spec.part)
                if kind == "assembly"
                else dodo._sldprt(spec.part)
            )
            token = Path(
                dodo._assembly_execution_token(spec.part)
                if kind == "assembly"
                else dodo._part_execution_token(spec.part)
            )
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_bytes(b"fixed native model identity")
            token.write_bytes(b"a" * 64 + b"\n")
            index[dodo._artefact_key(str(source))] = (kind, spec.part)
        dodo._ARTEFACT_INDEX = index

        def snapshot():
            reload_registry()
            clear_closure()
            dodo._ARTEFACT_DIGEST_MEMO.clear()
            result = {}
            for stem in drawing_stems:
                deps = dodo._drawing_file_deps(stem)
                assert all(
                    Path(path).resolve().is_relative_to(root.resolve()) for path in deps
                ), stem
                result[stem] = (dodo._digest_files(deps), dodo._cache_key(deps))
            return result

        return dodo, root, snapshot

    try:
        yield checkout
    finally:
        clear_closure()


def _drawing_closure(bg, spec) -> list[Path]:
    script = spec.script.resolve()
    return [script, *(Path(path) for path in bg.module_deps_of(script))]


def test_only_draw_scripts_import_the_drawing_row_table():
    """#2164: shared drawing helpers import the row schema and templates from
    _drawing_types, never the row table, so a row edit cannot reach every
    drawing through them."""
    import _buildgraph as bg

    dodo = _load_dodo()
    importers = {
        source.name
        for spec in dodo.DRAWINGS_BY_NAME.values()
        for source in _drawing_closure(bg, spec)
        if "_drawing_registry" in bg._direct_local_imports(source)
        and not source.name.startswith("draw_")
    }
    assert not importers, f"import _drawing_types instead: {sorted(importers)}"


def test_every_drawing_closure_reads_only_its_own_registry_row():
    """#2164 (a): every drawing's whole closure is classified as reading only
    its own row, so dodo folds the projected row, not the registry file. A
    helper reading DRAWINGS, another row, or an unclassified access fails here
    by name."""
    import _buildgraph as bg

    dodo = _load_dodo()
    registry = (dodo.SCRIPTS_DIR / "_drawing_registry.py").resolve()
    whole_file = {}
    for stem, spec in dodo.DRAWINGS_BY_NAME.items():
        closure = _drawing_closure(bg, spec)
        if registry not in closure:
            continue
        readers = [
            source.name
            for source in closure
            if source != registry
            and (rows := bg._drawing_registry_reads(bg.read_source(source))) != frozenset()
            and rows != frozenset({stem})
        ]
        if readers:
            whole_file[stem] = readers
    assert not whole_file


def test_one_registry_row_change_rekeys_only_that_drawing():
    """#2164 (a), fleet-wide: appending a row changes no drawing's projected
    registry recipe; editing one row changes only that drawing's."""
    import _buildgraph as bg

    dodo = _load_dodo()
    source = (dodo.SCRIPTS_DIR / "_drawing_registry.py").read_text(encoding="utf-8")
    marker = ")\n\nDRAWINGS_BY_NAME"
    assert source.count(marker) == 1
    added = source.replace(
        marker,
        '    DrawingSpec("zz_new", "zz_new", "zz-new", "draw_zz_new.py",'
        " DrawingLayout.LANDSCAPE),\n" + marker,
    )
    edited = source.replace(
        'artifact_stem="pd-platen-guide"', 'artifact_stem="pd-platen-guide-revised"'
    )
    assert len({source, added, edited}) == 3
    changed = set()
    for stem, spec in dodo.DRAWINGS_BY_NAME.items():
        before = bg.drawing_registry_recipe(source, spec)
        assert bg.drawing_registry_recipe(added, spec) == before, stem
        if bg.drawing_registry_recipe(edited, spec) != before:
            changed.add(stem)
    assert changed == {"pd_platen_guide"}


# Assembly drawings whose closure reaches a contract by a runtime stem, and so
# keep the whole cad/config/assemblies family (#2164):
_WHOLE_CONTRACT_FAMILY_DRAWINGS = {
    # BOM_PART_NUMBERS reads every BOM component's contract number in a loop.
    "ha_harmonic_analyzer_assembly",
    # _pd_paper_drive_explode -> _explode -> _assembly_patterns -> _assembly, whose
    # title/number/free-stem helpers take the stem as a parameter.
    "pd_paper_drive_assembly",
}


def test_assembly_drawings_fold_only_the_contracts_they_read(tmp_path, monkeypatch):
    """#2164 (b): a drawing folds exactly the assembly contracts its closure
    names by literal stem, so adding a kit's contract re-keys no other sheet
    except the documented whole-family readers."""
    import shutil

    import _buildgraph as bg

    dodo = _load_dodo()

    def contract_deps():
        out = {}
        for stem, spec in dodo.DRAWINGS_BY_NAME.items():
            folded = {
                Path(path).name
                for path in dodo._config_deps(spec.script, spec.part, "drawing")
                if Path(path).parent == bg.ASSEMBLY_CONTRACT_DIR.resolve()
            }
            if folded:
                out[stem] = folded
        return out

    contracts = tmp_path / "assemblies"
    shutil.copytree(bg.ASSEMBLY_CONTRACT_DIR, contracts)
    monkeypatch.setattr(bg, "ASSEMBLY_CONTRACT_DIR", contracts)
    before = contract_deps()
    for stem, folded in before.items():
        spec = dodo.DRAWINGS_BY_NAME[stem]
        if stem in _WHOLE_CONTRACT_FAMILY_DRAWINGS:
            assert len(folded) > 1, stem
        else:
            assert spec.source_kind == "assembly", stem
            assert folded == {f"{spec.part.replace('_', '-')}.yaml"}, stem
    assert _WHOLE_CONTRACT_FAMILY_DRAWINGS <= before.keys()
    (contracts / "zz-new-kit.yaml").write_text("number: MHA-ZZ-00\n", encoding="utf-8")
    after = contract_deps()
    rekeyed = {stem for stem in before if after.get(stem) != before[stem]}
    assert rekeyed == _WHOLE_CONTRACT_FAMILY_DRAWINGS


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ('from _assembly_contract import assembly_contract\nU = assembly_contract("pn-pen")\n', {"pn-pen"}),
        ("from _assembly_contract import AssemblyContract\nX: AssemblyContract\n", set()),
        ("from _assembly_contract import assembly_contract\nU = assembly_contract(NAME)\n", None),
        ("from _assembly_contract import contract_files\nALL = contract_files()\n", None),
        ("import _assembly_contract\nU = _assembly_contract.assembly_contract('pn-pen')\n", None),
        ("from _assembly_contract import assembly_contract as load\n", None),
        ("from _assembly import assembly_contract\n", None),
        ("import importlib\nm = importlib.import_module('_assembly_contract')\n", None),
        ("def f(s):\n    return vars()\n", None),
    ],
    ids=[
        "literal", "type-only", "runtime-stem", "family", "module", "alias",
        "re-export", "dynamic-import", "namespace",
    ],
)
def test_assembly_contract_read_classifier(source, expected):
    import _buildgraph as bg

    reads = bg._assembly_contract_reads(source)
    assert (None if reads is None else set(reads)) == expected


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("from _drawing_registry import DRAWINGS_BY_NAME\nS = DRAWINGS_BY_NAME['x']\n", {"x"}),
        # The schema moved to _drawing_types; the row table no longer exports it.
        ("from _drawing_registry import DrawingLayout\n", None),
        ("import spec_module as spec\nNS = vars(spec)\n", set()),
        ("from _drawing_registry import DRAWINGS_BY_NAME\nNS = vars()\n", None),
        ("from _drawing_registry import DRAWINGS_BY_NAME\nNS = vars(DRAWINGS_BY_NAME)\n", None),
    ],
    ids=["own-row", "stale-schema-import", "module-vars", "bare-vars", "registry-vars"],
)
def test_drawing_registry_read_classifier(source, expected):
    import _buildgraph as bg

    reads = bg._drawing_registry_reads(source)
    assert (None if reads is None else set(reads)) == expected


def test_drawing_registry_projection_accepts_only_declarative_layout_members():
    import _buildgraph as bg

    dodo = _load_dodo()
    registry = dodo.SCRIPTS_DIR / "_drawing_registry.py"
    source = registry.read_text(encoding="utf-8")
    marker = "layout=DrawingLayout.LANDSCAPE,"
    spec = dodo.DRAWINGS_BY_NAME["pd_platen_guide"]

    for member in ("LANDSCAPE", "PORTRAIT"):
        candidate = source.replace(
            marker,
            f"layout=DrawingLayout.{member},",
            1,
        )
        assert bg.drawing_registry_recipe(candidate, spec)

    executable = source.replace(marker, "layout=choose_layout(),", 1)
    with pytest.raises(
        ValueError,
        match="only literals or DrawingLayout members",
    ):
        bg.drawing_registry_recipe(executable, spec)


@pytest.mark.parametrize("change", ["edit", "add"])
def test_unrelated_drawing_rows_preserve_freshness_and_cache_keys(
    isolated_drawing_keys, change
):
    dodo, root, snapshot = isolated_drawing_keys()
    before = snapshot()
    generated = {
        Path(path)
        for stem in before
        for path in dodo._drawing_file_deps(stem)
        if Path(path).is_relative_to(dodo.CAD_OUT) and Path(path).suffix == ".digest"
    }
    old_time = 1_600_000_000_000_000_000
    for path in generated:
        os.utime(path, ns=(old_time, old_time))
    persisted = {
        path: (path.read_bytes(), path.stat().st_mtime_ns) for path in generated
    }
    registry = root / "cad" / "scripts" / "_drawing_registry.py"
    text = registry.read_text(encoding="utf-8")
    original = text
    if change == "edit":
        text = text.replace(
            'artifact_stem="dt-crank-arm"', 'artifact_stem="dt-crank-arm-new"'
        )
    else:
        text = text.replace(
            "DRAWINGS: tuple[DrawingSpec, ...] = (",
            "DRAWINGS: tuple[DrawingSpec, ...] = (\n"
            '    DrawingSpec("unrelated", "unrelated", "unrelated", '
            '"draw_unrelated.py", DrawingLayout.LANDSCAPE),',
        )
    assert text != original, "the unrelated registry mutation must actually change its fixture"
    registry.write_text(text, encoding="utf-8")
    assert snapshot() == before
    assert generated, "drawing projection must have a persisted freshness input"
    assert {
        path: (path.read_bytes(), path.stat().st_mtime_ns) for path in generated
    } == persisted


def test_selected_drawing_row_changes_only_its_freshness_and_cache_key(
    isolated_drawing_keys,
):
    _dodo, root, snapshot = isolated_drawing_keys()
    before = snapshot()
    registry = root / "cad" / "scripts" / "_drawing_registry.py"
    registry.write_text(
        registry.read_text(encoding="utf-8").replace(
            'artifact_stem="pd-platen-guide"', 'artifact_stem="pd-platen-guide-revised"'
        ),
        encoding="utf-8",
    )
    after = snapshot()
    assert all(a != b for a, b in zip(before["pd_platen_guide"], after["pd_platen_guide"]))
    for stem in ("sh_vn_thumb_screw", "pn_pen_assembly"):
        assert after[stem] == before[stem]


def test_config_row_change_moves_only_its_readers_freshness_and_cache_key(
    isolated_drawing_keys,
):
    dodo, _root, snapshot = isolated_drawing_keys()
    before = snapshot()
    # A renumbering: no geometry input moves, only the printed registry value.
    row = dodo.CONFIG_DIR / "parts" / "pd-platen-guide.yaml"
    text = row.read_text(encoding="utf-8")
    renumbered = re.sub(r"(?m)^(\s+number:\s*)\S+$", r"\g<1>MHA-PD-99", text, count=1)
    assert renumbered != text
    row.write_text(renumbered, encoding="utf-8")
    after = snapshot()
    assert all(a != b for a, b in zip(before["pd_platen_guide"], after["pd_platen_guide"]))
    for stem in ("sh_vn_thumb_screw", "pn_pen_assembly"):
        assert after[stem] == before[stem], stem


@pytest.mark.parametrize(
    "member",
    ["shared_registry", "drawing_types", "transitive_helper", "template"],
)
def test_shared_drawing_inputs_invalidate_freshness_and_cache_keys(
    isolated_drawing_keys, member
):
    dodo, root, snapshot = isolated_drawing_keys()
    before = snapshot()
    scripts = root / "cad" / "scripts"
    if member == "shared_registry":
        path = scripts / "_drawing_registry.py"
        text = path.read_text(encoding="utf-8")
        changed = text.replace(
            '"drawing registry contains duplicate task names"',
            '"drawing registry repeats a task name"',
        )
        assert changed != text
        path.write_text(changed, encoding="utf-8")
    elif member == "drawing_types":
        path = scripts / "_drawing_types.py"
        text = path.read_text(encoding="utf-8")
        changed = text.replace(
            'f"{self.artifact_stem}_drawing.png"',
            'f"{self.artifact_stem}_preview.png"',
        )
        assert changed != text
        path.write_text(changed, encoding="utf-8")
    else:
        path = {
            "transitive_helper": scripts / "_drawing_common.py",
            "template": next(iter(dodo.DRAWINGS_BY_NAME["pd_platen_guide"].assets)),
        }[member]
        path.write_bytes(path.read_bytes() + b"\nCHANGED_SHARED_INPUT = 1\n")
    after = snapshot()
    for stem in before:
        assert all(a != b for a, b in zip(before[stem], after[stem])), stem


def test_release_revision_edit_leaves_drawing_keys_unchanged(isolated_drawing_keys):
    """A drawing prints ``DEV``; only package:stamp:* reads release.yaml."""
    dodo, _root, snapshot = isolated_drawing_keys()
    before = snapshot()
    dodo.RELEASE_VERSION_FILE.write_text("next_revision: v999\n", encoding="utf-8")
    assert snapshot() == before


def test_registry_imported_helper_remains_in_complete_drawing_closure(
    isolated_drawing_keys, monkeypatch
):
    _dodo, root, snapshot = isolated_drawing_keys()
    scripts = root / "cad" / "scripts"
    helper = scripts / "_drawing_recipe_extra.py"
    helper.write_text("VALUE = 1\n", encoding="utf-8")
    module = ModuleType("_drawing_recipe_extra")
    exec(compile(helper.read_bytes(), str(helper), "exec"), module.__dict__)
    monkeypatch.setitem(sys.modules, module.__name__, module)
    registry = scripts / "_drawing_registry.py"
    registry.write_text(
        registry.read_text(encoding="utf-8")
        + "\nfrom _drawing_recipe_extra import VALUE\n",
        encoding="utf-8",
    )
    before = snapshot()
    helper.write_text("VALUE = 2\n", encoding="utf-8")
    after = snapshot()
    for stem in before:
        assert all(a != b for a, b in zip(before[stem], after[stem])), stem


@pytest.mark.parametrize(
    "consumer",
    [
        "from _drawing_registry import DRAWINGS\nALL_DRAWINGS = tuple(DRAWINGS)\n",
        "from _drawing_registry import DRAWINGS_BY_NAME\nOTHER = DRAWINGS_BY_NAME['dt_crank_arm']\n",
        "from _drawing_registry import DRAWINGS_BY_NAME\n"
        "def select(name):\n    return DRAWINGS_BY_NAME[name]\n",
        "import _drawing_registry as registry\ndef expose():\n    return registry\n",
        "from _drawing_registry import DRAWINGS_BY_NAME as rows\n"
        "def lookup():\n    return rows.get('pd_platen_guide')\n",
        "import importlib\n"
        "registry = importlib.import_module('_drawing_registry')\n"
        "OTHER = registry.DRAWINGS_BY_NAME['dt_crank_arm']\n",
        "import sys\n"
        "registry = sys.modules['_drawing_registry']\n"
        "OTHER = registry.DRAWINGS_BY_NAME['dt_crank_arm']\n",
        "from importlib import import_module as load\n"
        "registry = load('_drawing_' + 'registry')\n"
        "OTHER = registry.DRAWINGS_BY_NAME['dt_crank_arm']\n",
        "REGISTRY_NAME = '_drawing_registry'\n"
        "def other_row(loader):\n"
        "    return loader(REGISTRY_NAME).DRAWINGS_BY_NAME['dt_crank_arm']\n",
    ],
    ids=[
        "whole",
        "other-row",
        "dynamic",
        "escaped-module",
        "unknown-mapping-call",
        "dynamic-import",
        "sys-modules",
        "computed-module-import",
        "escaped-module-name",
    ],
)
def test_unclassified_transitive_registry_consumers_keep_full_dependency(
    isolated_drawing_keys, consumer
):
    _dodo, root, snapshot = isolated_drawing_keys()
    scripts = root / "cad" / "scripts"
    helper = scripts / "_drawing_common.py"
    helper.write_text(
        helper.read_text(encoding="utf-8") + "\n" + consumer, encoding="utf-8"
    )
    before = snapshot()
    registry = scripts / "_drawing_registry.py"
    registry.write_text(
        registry.read_text(encoding="utf-8").replace(
            'artifact_stem="dt-crank-arm"', 'artifact_stem="dt-crank-arm-revised"'
        ),
        encoding="utf-8",
    )
    after = snapshot()
    for stem in before:
        assert all(a != b for a, b in zip(before[stem], after[stem])), stem


def test_drawing_registry_keys_are_checkout_and_eol_independent(isolated_drawing_keys):
    _dodo, _root, snapshot = isolated_drawing_keys("lf")
    before = snapshot()
    _dodo, _root, snapshot = isolated_drawing_keys("crlf", crlf=True)
    assert snapshot() == before


@pytest.mark.parametrize("stem", ["pd_platen_guide", "pn_pen_assembly"])
def test_drawing_projection_preserves_exact_native_execution_identity(
    isolated_drawing_keys, stem
):
    dodo, _root, snapshot = isolated_drawing_keys()
    before = snapshot()
    spec = dodo.DRAWINGS_BY_NAME[stem]
    assembly = spec.source_kind == "assembly"
    source = dodo._sldasm(spec.part) if assembly else dodo._sldprt(spec.part)
    token = (
        dodo._assembly_execution_token(spec.part)
        if assembly
        else dodo._part_execution_token(spec.part)
    )
    Path(source).write_bytes(b"same recipe with foreign persistent-reference IDs")
    assert snapshot() == before, (
        "recipe identity deliberately ignores native save bytes"
    )
    Path(token).write_bytes(b"b" * 64 + b"\n")
    after = snapshot()
    assert all(a != b for a, b in zip(before[stem], after[stem]))
    for other in before.keys() - {stem}:
        assert after[other] == before[other]


def test_execution_identity_is_stable_for_same_artifact(tmp_path, monkeypatch):
    dodo = _load_dodo()
    part = tmp_path / "part.SLDPRT"
    token = tmp_path / ".part.execution"
    monkeypatch.setattr(dodo, "_sldprt", lambda _stem: str(part))
    monkeypatch.setattr(dodo, "_part_execution_token", lambda _stem: str(token))

    part.write_bytes(b"cached artifact A")
    dodo._stamp_part_execution("part")
    first = token.read_text()
    dodo._stamp_part_execution("part")
    assert token.read_text() == first

    part.write_bytes(b"same recipe, different SolidWorks identity")
    dodo._stamp_part_execution("part")
    assert token.read_text() != first


def test_execution_identity_tracker_migrates_missing_and_legacy_tokens(tmp_path):
    dodo = _load_dodo()
    token = tmp_path / ".part.execution"
    tracker = dodo._ExecutionIdentityTracker(str(token))
    assert list(inspect.signature(tracker).parameters) == ["task", "values"]

    assert tracker(None, {}) is False
    token.write_text("1720860000000000000\n")
    assert tracker(None, {}) is False
    token.write_text("a" * 64 + "\n")
    assert tracker(None, {}) is True


@pytest.fixture
def isolated_assembly_helper_keys(tmp_path, monkeypatch):
    """Real discovered dependency sets and key functions, copied input bytes only.

    Discovery reads source but never native outputs. All artifacts, execution
    tokens, and synthetic adapter dependencies live under this fixture before
    task generation; changing a helper cannot race a concurrent CAD build.
    """
    import _buildgraph

    dodo = _load_dodo()
    fixture_root = tmp_path / "repo"
    fixture_root.mkdir()
    monkeypatch.setattr(dodo, "CAD_OUT", fixture_root / "cad" / "out")
    monkeypatch.setattr(_buildgraph, "CAD_OUT", dodo.CAD_OUT)

    assembly_recipes = {stem: dodo._recipe_files(stem) for stem in dodo.ASSEMBLY_ORDER}
    part_tasks = {task["name"]: task for task in dodo.task_part()}
    assembly_tasks = {task["name"]: task for task in dodo.task_assembly()}
    sources = {path for recipe in assembly_recipes.values() for path in recipe} | {
        path for task in part_tasks.values() for path in task["file_dep"]
    }
    mapped = {}
    for path in sources:
        original = Path(path).resolve()
        if original.is_relative_to(fixture_root):
            mapped[path] = str(original)
            continue
        copied = fixture_root / original.relative_to(REPO_ROOT)
        assert copied.resolve().is_relative_to(fixture_root.resolve())
        copied.parent.mkdir(parents=True, exist_ok=True)
        if original.exists():
            copied.write_bytes(original.read_bytes())
        mapped[path] = str(copied)

    for task in [*part_tasks.values(), *assembly_tasks.values()]:
        for target in task["targets"]:
            path = Path(target)
            assert path.resolve().is_relative_to(fixture_root.resolve()), path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"a" * 64 + b"\n")

    recipes = {
        stem: [mapped[path] for path in paths]
        for stem, paths in assembly_recipes.items()
    }
    part_deps = {
        stem: [mapped[path] for path in task["file_dep"]]
        for stem, task in part_tasks.items()
    }
    monkeypatch.setattr(dodo, "_recipe_files", lambda stem: recipes[stem])
    monkeypatch.setattr(dodo, "_part_file_deps", lambda _script, stem: part_deps[stem])
    monkeypatch.setattr(dodo, "REPO_ROOT", fixture_root)
    monkeypatch.setattr(dodo._cache, "REPO_ROOT", fixture_root)
    dodo._ARTEFACT_INDEX = None
    dodo._ARTEFACT_DIGEST_MEMO.clear()
    for stem, task in assembly_tasks.items():
        assert dodo._assembly_file_deps(stem) == [
            mapped.get(path, path) for path in task["file_dep"]
        ]

    def snapshot():
        dodo._ARTEFACT_DIGEST_MEMO.clear()
        # Generate again after redirecting recipe paths; the discovery-time
        # assembly_tasks above are used only to initialize isolated targets.
        current_assembly_tasks = {task["name"]: task for task in dodo.task_assembly()}
        for stem, task in current_assembly_tasks.items():
            assert task["file_dep"] == dodo._assembly_file_deps(stem)
            assert all(
                Path(path).resolve().is_relative_to(fixture_root.resolve())
                for path in task["file_dep"]
            ), stem
        return {
            "recipes": {
                stem: dodo._digest_files(paths) for stem, paths in recipes.items()
            },
            "assemblies": {
                stem: dodo._cache_key(task["file_dep"])
                for stem, task in current_assembly_tasks.items()
            },
            "part_recipes": {
                stem: dodo._digest_files(paths) for stem, paths in part_deps.items()
            },
            "parts": {
                stem: dodo._cache_key(paths) for stem, paths in part_deps.items()
            },
        }

    return dodo, fixture_root, snapshot


@pytest.mark.parametrize(
    ("helper", "consumers"),
    [
        (
            "_assembly_patterns",
            {
                "ch_channel",
                "dt_drive_train",
                "fr_frame",
                "mg_magnifier",
                "pd_paper_drive",
                "ms_measuring_stick",
                "pn_pen",
                "sm_summing",
                "ha_harmonic_analyzer",
            },
        ),
        ("_assembly_couplings", {"dt_drive_train", "pd_paper_drive"}),
        ("_assembly", None),
        ("_component_references", None),
    ],
)
def test_assembly_helper_edits_change_only_real_recipe_and_cache_consumers(
    isolated_assembly_helper_keys, helper, consumers
):
    dodo, root, snapshot = isolated_assembly_helper_keys
    expected = set(dodo.ASSEMBLY_ORDER) if consumers is None else consumers
    before = snapshot()
    copied_helper = root / "cad" / "scripts" / f"{helper}.py"
    assert copied_helper.is_file(), f"missing real helper input: {helper}"
    copied_helper.write_bytes(
        copied_helper.read_bytes() + b"\nISOLATED_KEY_MUTATION = 1\n"
    )
    after = snapshot()

    def changed(group):
        return {
            stem for stem in before[group] if before[group][stem] != after[group][stem]
        }

    assert changed("recipes") == expected
    # Parent keys legitimately include child recipe digests before their exact
    # execution tokens change. This is not a direct top-level FULL rebuild.
    assert changed("assemblies") == expected | {"ha_harmonic_analyzer"}
    assert changed("part_recipes") == set()
    assert changed("parts") == set()


def test_assembly_depends_on_exact_child_execution_identities():
    """Issue #301: recipe-equal CAD files can carry different PIDs/rebuild stamps."""
    dodo = _load_dodo()
    for stem in dodo.ASSEMBLY_ORDER:
        deps = set(dodo._assembly_file_deps(stem))
        for ref in dodo.references_of(stem):
            token = (
                dodo._assembly_execution_token(ref)
                if ref in dodo.ASSEMBLY_ORDER
                else dodo._part_execution_token(ref)
            )
            assert token in deps, f"assembly:{stem} lacks exact identity for {ref}"


@pytest.mark.parametrize(
    ("assembly", "producers"),
    [
        (
            "dt_drive_train",
            ("sh_vn_fillister_screw_90280a108",),
        ),
        (
            "pd_paper_drive",
            ("sh_vn_chain_link", "sh_vn_fillister_screw_90280a108"),
        ),
    ],
)
def test_repeated_roles_and_configured_members_share_exact_producer_dependencies(
    assembly, producers,
):
    dodo = _load_dodo()
    dependencies = dodo._assembly_file_deps(assembly)
    references = dodo.references_of(assembly)
    for producer in producers:
        assert references.count(producer) == 1
        assert dependencies.count(dodo._sldprt(producer)) == 1
        assert dependencies.count(dodo._part_execution_token(producer)) == 1


def test_assembly_file_deps_drop_only_non_inserted_source_targets():
    dodo = _load_dodo()
    removed = {
        "fr_frame": ("sm_gooseneck", "ch_rocker_arm"),
        "dt_drive_train": ("fr_harmonic_base", "ch_channel"),
        "ch_channel": ("dt_cylinder_gear", "fr_frame"),
    }
    for assembly, sources in removed.items():
        dependencies = set(dodo._assembly_file_deps(assembly))
        for source in sources:
            if source in dodo.ASSEMBLY_ORDER:
                target = dodo._sldasm(source)
                token = dodo._assembly_execution_token(source)
            else:
                target = dodo._sldprt(source)
                token = dodo._part_execution_token(source)
            assert target not in dependencies, (assembly, source)
            assert token not in dependencies, (assembly, source)


def test_source_graph_cache_keys_preserve_real_transitive_identity_edges(
    tmp_path, monkeypatch
):
    """Actual DAG, isolated recipe bytes/tokens: never read a live builder's files."""
    import _buildgraph

    dodo = _load_dodo()
    monkeypatch.setattr(dodo, "CAD_OUT", tmp_path / "out")
    monkeypatch.setattr(_buildgraph, "CAD_OUT", dodo.CAD_OUT)
    recipes = {}
    part_tokens = {}
    assembly_tokens = {}
    for kind, stems in (("part", dodo.part_stems()), ("assembly", dodo.ASSEMBLY_ORDER)):
        for stem in stems:
            recipe = tmp_path / f"{kind}-{stem}.input"
            recipe.write_text(f"source recipe for {kind}:{stem}\n")
            recipes[kind, stem] = str(recipe)
            target = Path(dodo._sldprt(stem) if kind == "part" else dodo._sldasm(stem))
            token = Path(
                dodo._part_execution_token(stem)
                if kind == "part"
                else dodo._assembly_execution_token(stem)
            )
            assert target.resolve().is_relative_to(tmp_path.resolve()), target
            assert token.resolve().is_relative_to(tmp_path.resolve()), token
            target.parent.mkdir(parents=True, exist_ok=True)
            token.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"CAD identity A")
            token.write_text("a" * 64 + "\n")
            (part_tokens if kind == "part" else assembly_tokens)[stem] = token
    monkeypatch.setattr(dodo, "_recipe_files", lambda stem: [recipes["assembly", stem]])
    monkeypatch.setattr(
        dodo, "_part_file_deps", lambda _script, stem: [recipes["part", stem]]
    )

    def keys():
        dodo._ARTEFACT_DIGEST_MEMO.clear()
        return {
            stem: dodo._cache_key(dodo._assembly_file_deps(stem))
            for stem in dodo.ASSEMBLY_ORDER
        }

    def changed(before, after):
        return {stem for stem in before if before[stem] != after[stem]}

    baseline = keys()
    cases = {
        "ch_rocker_arm": {"ch_channel"},
        "sm_gooseneck": {"sm_summing"},
        "fr_harmonic_base": {"fr_frame"},
        "dt_cylinder_gear": {"dt_drive_train"},
        "ch_vn_frame_side_screw": {"ch_channel"},
        "fr_vn_frame_cross_screw": {"fr_frame"},
    }
    for source, expected in cases.items():
        part_tokens[source].write_text("b" * 64 + "\n")
        assert changed(baseline, keys()) == expected, source
        part_tokens[source].write_text("a" * 64 + "\n")

    # A real channel-child identity refresh restamps channel, then invalidates
    # top-level CAD. It must never traverse the removed channel->drive edge.
    part_tokens["ch_rocker_arm"].write_text("b" * 64 + "\n")
    channel_dirty = keys()
    assembly_tokens["ch_channel"].write_text("c" * 64 + "\n")
    assert changed(channel_dirty, keys()) == {"ha_harmonic_analyzer"}
    assembly_tokens["ch_channel"].write_text("a" * 64 + "\n")
    part_tokens["ch_rocker_arm"].write_text("a" * 64 + "\n")

    # Recipe changes propagate recursively even before execution tokens change.
    Path(recipes["part", "ch_rocker_arm"]).write_text("changed rocker geometry recipe\n")
    assert changed(baseline, keys()) == {"ch_channel", "ha_harmonic_analyzer"}


def test_verify_gates_depend_on_exact_assembly_identities():
    """An identity-only refresh must invalidate persisted verify stamps."""
    dodo = _load_dodo()
    soundness = {task["name"]: task for task in dodo.task_verify_soundness()}
    for stem in dodo.ASSEMBLY_ORDER:
        assert dodo._assembly_execution_token(stem) in soundness[stem]["file_dep"]

    kinematics = next(
        task for task in dodo.task_verify() if task["name"] == "kinematics"
    )
    for stem in ("pn_pen", "mg_magnifier", "pd_paper_drive"):
        assert dodo._assembly_execution_token(stem) in kinematics["file_dep"]


def test_assembly_cache_key_changes_with_child_identity(tmp_path, monkeypatch):
    """A foreign same-recipe child must miss instead of restoring an incompatible assembly."""
    dodo = _load_dodo()
    recipe = tmp_path / "build_parent_assembly.py"
    child = tmp_path / "child.SLDPRT"
    token = tmp_path / ".child.execution"
    recipe.write_text("unchanged recipe\n")
    child.write_bytes(b"recipe-stable CAD placeholder")
    token.write_text("a" * 64 + "\n")

    monkeypatch.setattr(dodo, "references_of", lambda _stem: ("child",))
    monkeypatch.setattr(dodo, "_recipe_files", lambda _stem: [str(recipe)])
    monkeypatch.setattr(dodo, "_sldprt", lambda _stem: str(child))
    monkeypatch.setattr(dodo, "_part_execution_token", lambda _stem: str(token))

    first = dodo._cache_key(dodo._assembly_file_deps("parent"))
    token.write_text("b" * 64 + "\n")
    second = dodo._cache_key(dodo._assembly_file_deps("parent"))
    assert first != second


def test_cached_drawing_hit_never_builds(tmp_path, monkeypatch):
    dodo = _load_dodo()
    output = tmp_path / "pd-platen-guide.SLDDRW"
    restores = []
    stores = []

    monkeypatch.setattr(
        dodo, "_drawing_file_deps", lambda _stem: [str(tmp_path / "dep")]
    )
    monkeypatch.setattr(dodo, "_drawing_cache_outputs", lambda _stem: [output])
    monkeypatch.setattr(dodo, "_cache_key", lambda _deps, _label: "k" * 64)
    monkeypatch.setattr(
        dodo._cache,
        "restore",
        lambda key, outputs, label: restores.append((key, outputs, label)) or True,
    )
    monkeypatch.setattr(
        dodo._cache,
        "store",
        lambda key, outputs, label: stores.append((key, outputs, label)) or "stored",
    )
    monkeypatch.setattr(
        dodo,
        "_exec",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("cache HIT built drawing")
        ),
    )

    dodo._cached_drawing_action("pd_platen_guide")

    assert len(restores) == 1
    assert not stores


def test_cached_drawing_miss_builds_once_then_stores(tmp_path, monkeypatch):
    dodo = _load_dodo()
    output = tmp_path / "pd-platen-guide.SLDDRW"
    outcomes = iter((False, False))
    restores = []
    builds = []
    stores = []

    monkeypatch.setattr(
        dodo, "_drawing_file_deps", lambda _stem: [str(tmp_path / "dep")]
    )
    monkeypatch.setattr(dodo, "_drawing_cache_outputs", lambda _stem: [output])
    monkeypatch.setattr(dodo, "_cache_key", lambda _deps, _label: "k" * 64)
    monkeypatch.setattr(
        dodo._cache,
        "restore",
        lambda key, outputs, label: (
            restores.append((key, outputs, label)) or next(outcomes)
        ),
    )
    monkeypatch.setattr(dodo, "_com_seat", lambda _label: contextlib.nullcontext())
    monkeypatch.setattr(dodo, "_sw_ensure_once", lambda: None)

    def build(*_args, **_kwargs):
        builds.append(True)
        output.write_bytes(b"drawing")

    monkeypatch.setattr(dodo, "_exec_com", build)
    monkeypatch.setattr(
        dodo._cache,
        "store",
        lambda key, outputs, label: stores.append((key, outputs, label)) or "stored",
    )

    dodo._cached_drawing_action("pd_platen_guide")

    assert len(restores) == 2
    assert builds == [True]
    assert len(stores) == 1
    assert stores[0][1] == [output]


def _locked(dodo, key, label):
    return dodo._cache.RestoreLocked(
        label, key, PermissionError(13, "Permission denied", "pd-platen-guide.SLDDRW")
    )


def test_cached_drawing_locked_restore_releases_seat_then_restores(
    tmp_path, monkeypatch
):
    """A HIT refused by a share lock must NOT fall through to a local build (that
    forks the artefact identity off the fleet's): release the seat's resident
    documents under the seat, then the re-probe restores the cached build."""
    dodo = _load_dodo()
    output = tmp_path / "pd-platen-guide.SLDDRW"
    events = []

    monkeypatch.setattr(
        dodo, "_drawing_file_deps", lambda _stem: [str(tmp_path / "dep")]
    )
    monkeypatch.setattr(dodo, "_drawing_cache_outputs", lambda _stem: [output])
    monkeypatch.setattr(dodo, "_cache_key", lambda _deps, _label: "k" * 64)
    outcomes = iter(("locked", True))

    def restore(key, outputs, label):
        outcome = next(outcomes)
        events.append(("restore", outcome))
        if outcome == "locked":
            raise _locked(dodo, key, label)
        return outcome

    monkeypatch.setattr(dodo._cache, "restore", restore)
    monkeypatch.setattr(dodo, "_com_seat", lambda _label: contextlib.nullcontext())
    monkeypatch.setattr(dodo, "_sw_ensure_once", lambda: None)
    monkeypatch.setattr(
        dodo,
        "_exec_com",
        lambda cmd, label, **_kwargs: events.append(("exec", Path(cmd[1]).name)),
    )
    monkeypatch.setattr(
        dodo._cache,
        "store",
        lambda *_args: events.append(("store", None)) or "stored",
    )

    dodo._cached_drawing_action("pd_platen_guide")

    assert events == [
        ("restore", "locked"),
        ("exec", "release_seat_documents.py"),
        ("restore", True),
    ]


def test_cached_drawing_lock_first_seen_under_seat_still_recovers(
    tmp_path, monkeypatch
):
    """Outside probe: miss. A peer publishes while we queue; the under-seat
    probe is the first to hit the lock; it still gets the release + one
    re-probe instead of failing (CodeRabbit, #754)."""
    dodo = _load_dodo()
    output = tmp_path / "pd-platen-guide.SLDDRW"
    events = []

    monkeypatch.setattr(
        dodo, "_drawing_file_deps", lambda _stem: [str(tmp_path / "dep")]
    )
    monkeypatch.setattr(dodo, "_drawing_cache_outputs", lambda _stem: [output])
    monkeypatch.setattr(dodo, "_cache_key", lambda _deps, _label: "k" * 64)
    outcomes = iter((False, "locked", True))

    def restore(key, outputs, label):
        outcome = next(outcomes)
        events.append(("restore", outcome))
        if outcome == "locked":
            raise _locked(dodo, key, label)
        return outcome

    monkeypatch.setattr(dodo._cache, "restore", restore)
    monkeypatch.setattr(dodo, "_com_seat", lambda _label: contextlib.nullcontext())
    monkeypatch.setattr(dodo, "_sw_ensure_once", lambda: None)
    monkeypatch.setattr(
        dodo,
        "_exec_com",
        lambda cmd, label, **_kwargs: events.append(("exec", Path(cmd[1]).name)),
    )
    monkeypatch.setattr(dodo._cache, "store", lambda *_args: "stored")

    dodo._cached_drawing_action("pd_platen_guide")

    assert events == [
        ("restore", False),
        ("restore", "locked"),
        ("exec", "release_seat_documents.py"),
        ("restore", True),
    ]


def test_cached_drawing_still_locked_after_release_fails_loud(tmp_path, monkeypatch):
    dodo = _load_dodo()
    output = tmp_path / "pd-platen-guide.SLDDRW"
    builds = []

    monkeypatch.setattr(
        dodo, "_drawing_file_deps", lambda _stem: [str(tmp_path / "dep")]
    )
    monkeypatch.setattr(dodo, "_drawing_cache_outputs", lambda _stem: [output])
    monkeypatch.setattr(dodo, "_cache_key", lambda _deps, _label: "k" * 64)

    def restore(key, outputs, label):
        raise _locked(dodo, key, label)

    monkeypatch.setattr(dodo._cache, "restore", restore)
    monkeypatch.setattr(dodo, "_com_seat", lambda _label: contextlib.nullcontext())
    monkeypatch.setattr(dodo, "_sw_ensure_once", lambda: None)
    monkeypatch.setattr(
        dodo, "_exec_com", lambda cmd, label, **_kwargs: builds.append(Path(cmd[1]).name)
    )

    with pytest.raises(RuntimeError, match="still share-locked"):
        dodo._cached_drawing_action("pd_platen_guide")

    # The release ran; the drawing itself was never built over the locked file.
    assert builds == ["release_seat_documents.py"]


def test_cached_drawing_locked_restore_under_farm_fails_loud(tmp_path, monkeypatch):
    """The farm submitter holds no seat to release: a locked restore is fatal
    before any leaf is dispatched."""
    dodo = _load_dodo()
    output = tmp_path / "pd-platen-guide.SLDDRW"

    monkeypatch.setattr(
        dodo, "_drawing_file_deps", lambda _stem: [str(tmp_path / "dep")]
    )
    monkeypatch.setattr(dodo, "_drawing_cache_outputs", lambda _stem: [output])
    monkeypatch.setattr(dodo, "_cache_key", lambda _deps, _label: "k" * 64)

    def restore(key, outputs, label):
        raise _locked(dodo, key, label)

    monkeypatch.setattr(dodo._cache, "restore", restore)
    monkeypatch.setattr(dodo._farm, "enabled", lambda: True)
    monkeypatch.setattr(
        dodo._farm,
        "run_leaf",
        lambda *_args: (_ for _ in ()).throw(AssertionError("leaf dispatched")),
    )

    with pytest.raises(dodo._cache.RestoreLocked, match="share-locked"):
        dodo._cached_drawing_action("pd_platen_guide")


def test_cache_status_covers_drawings():
    dodo = _load_dodo()
    rows = dict(dodo._cache_rows())
    stem = dodo._drawing_order()[0]
    assert rows[f"drawing:{stem}"] == dodo._drawing_file_deps(stem)


def test_content_checker_digest_ignores_yaml_noise(tmp_path):
    """Option A: ContentChecker digests the PARSED yaml, so comment / whitespace /
    numeric-reflow edits to a shared cad/config/*.yaml leave the digest unchanged
    (no spurious part rebuild); a real value change still flips it."""

    dodo = _load_dodo()
    digest = dodo.ContentChecker._digest

    cfg = tmp_path / "tolerances.yaml"
    cfg.write_text("rack_backlash_mm: 0.30\nseat_clearance_mm: 1.5\n")
    base = digest(str(cfg))

    cfg.write_text(
        "# provenance: retargeted\nrack_backlash_mm: 0.300\nseat_clearance_mm: 1.5\n  \n"
    )
    assert digest(str(cfg)) == base, (
        "comment/whitespace/0.30->0.300 reflow must be inert"
    )

    cfg.write_text("rack_backlash_mm: 0.31\nseat_clearance_mm: 1.5\n")
    assert digest(str(cfg)) != base, "a real value change must invalidate"

    nonyaml = tmp_path / "build_x.py"
    nonyaml.write_text("WIDTH = 3.0\n")
    assert digest(str(nonyaml)) == dodo._canonical_file_md5(str(nonyaml))


def test_content_checker_yaml_digest_reads_same_size_same_mtime_edits(tmp_path):
    dodo = _load_dodo()
    digest = dodo.ContentChecker._digest
    cfg = tmp_path / "config.yaml"
    cfg.write_bytes(b"value: 1\n")
    original_stat = cfg.stat()
    original_digest = digest(str(cfg))

    cfg.write_bytes(b"value: 2\n")
    os.utime(cfg, ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns))
    assert digest(str(cfg)) != original_digest

    cfg.write_bytes(b"value: 1\n")
    assert digest(str(cfg)) == original_digest
    cfg.unlink()
    with pytest.raises(FileNotFoundError):
        digest(str(cfg))
    cfg.mkdir()
    with pytest.raises(OSError):
        digest(str(cfg))


@pytest.mark.parametrize(
    "raw",
    [
        b"value: [\n",
        b"value: [\r\n",
        b"value: \xff\r\n",
        b"value: \x00\r\n",
    ],
)
def test_content_checker_yaml_load_failure_keeps_raw_fallback(tmp_path, raw):
    dodo = _load_dodo()
    cfg = tmp_path / "malformed.yaml"
    cfg.write_bytes(raw)
    expected = dodo._canonical_file_md5(str(cfg))
    assert dodo.ContentChecker._digest(str(cfg)) == expected
    assert dodo.ContentChecker._digest(str(cfg)) == expected
    cfg.write_bytes(b"value: 1\n")
    assert dodo.ContentChecker._digest(str(cfg)) != expected


def test_content_checker_yaml_digest_preserves_mapping_order(tmp_path):
    dodo = _load_dodo()
    cfg = tmp_path / "config.yaml"
    cfg.write_bytes(b"first: 1\nsecond: 2\n")
    original = dodo.ContentChecker._digest(str(cfg))
    cfg.write_bytes(b"second: 2\nfirst: 1\n")
    assert dodo.ContentChecker._digest(str(cfg)) != original


def test_content_checker_yaml_digest_preserves_binary_reader_encoding(tmp_path):
    dodo = _load_dodo()
    cfg = tmp_path / "config.yaml"
    text = "value: caf\u00e9\n"
    cfg.write_bytes(text.encode("utf-8"))
    original = dodo.ContentChecker._digest(str(cfg))
    cfg.write_bytes(text.encode("utf-16"))
    assert dodo.ContentChecker._digest(str(cfg)) == original


def test_content_checker_yaml_non_yaml_load_error_propagates(tmp_path):
    dodo = _load_dodo()
    cfg = tmp_path / "config.yaml"
    cfg.write_bytes(b"date: 2026-13-01\n")
    with pytest.raises(ValueError):
        dodo.ContentChecker._digest(str(cfg))


def test_content_checker_digest_is_checkout_eol_independent(tmp_path):
    """Issue #255: Git-equivalent text content must produce one digest whether a
    Windows checkout materialises LF, CRLF, or mixed line endings. Binary inputs
    remain byte-sensitive, since newline bytes can be meaningful inside a binary."""
    dodo = _load_dodo()
    digest = dodo.ContentChecker._digest

    source = tmp_path / "build_x.py"
    source.write_bytes(b"WIDTH = 3.0\nHEIGHT = 4.0\n")
    lf = digest(str(source))
    source.write_bytes(b"WIDTH = 3.0\r\nHEIGHT = 4.0\r\n")
    assert digest(str(source)) == lf
    source.write_bytes(b"WIDTH = 3.0\r\nHEIGHT = 4.0\n")
    assert digest(str(source)) == lf

    source.write_bytes(b"WIDTH = 3.1\r\nHEIGHT = 4.0\r\n")
    assert digest(str(source)) != lf, "a real source edit must still invalidate"

    binary = tmp_path / "input.bin"
    binary.write_bytes(b"\x00row\n")
    binary_lf = digest(str(binary))
    binary.write_bytes(b"\x00row\r\n")
    assert digest(str(binary)) != binary_lf


def test_part_cache_key_is_checkout_eol_independent(tmp_path):
    """Exercise #255 through the real cache-key boundary in addition to its digest
    helper: changing one Python dep's checkout representation must leave the final
    task key unchanged while a semantic source edit must move it."""
    dodo = _load_dodo()
    source = tmp_path / "build_x.py"
    source.write_bytes(b"VALUE = 1\n")
    lf = dodo._cache_key([str(source)], "part:x")
    source.write_bytes(b"VALUE = 1\r\n")
    assert dodo._cache_key([str(source)], "part:x") == lf
    source.write_bytes(b"VALUE = 2\r\n")
    assert dodo._cache_key([str(source)], "part:x") != lf


def test_content_checker_check_modified_ignores_comment(tmp_path):
    """The full check_modified path (mtime + size differ for a comment edit) must
    still report NOT-modified; the stock MD5Checker would short-circuit to
    modified on the size delta before ever comparing content."""
    dodo = _load_dodo()
    checker = dodo.ContentChecker()
    cfg = tmp_path / "c.yaml"
    cfg.write_text("k: 1\n")
    state = checker.get_state(str(cfg), None)

    # comment edit + FORCE a distinct mtime so the fast-path can't short-circuit
    cfg.write_text("# a comment\nk: 1\n")
    os.utime(str(cfg), (state[0] + 10, state[0] + 10))
    st = os.stat(str(cfg))
    assert st.st_mtime != state[0] and st.st_size != state[1]
    assert checker.check_modified(str(cfg), st, state) is False, (
        "comment edit must be inert"
    )

    # real value change with a distinct mtime -> modified
    cfg.write_text("k: 2\n")
    os.utime(str(cfg), (state[0] + 20, state[0] + 20))
    st = os.stat(str(cfg))
    assert checker.check_modified(str(cfg), st, state) is True, (
        "value change must invalidate"
    )


def test_content_checker_sees_a_same_tick_same_size_rewrite(tmp_path):
    """A dep rewritten at the same size inside the file-time tick its state was
    recorded in keeps its mtime, so the mtime fast path alone would vouch for the
    stale content and leave the task up to date. Pinning one mtime across both
    writes reproduces that tick deterministically."""
    dodo = _load_dodo()
    checker = dodo.ContentChecker()
    src = tmp_path / "s.py"
    src.write_text("X = 'old'\n")
    tick = (time.time_ns(),) * 2
    os.utime(src, ns=tick)
    state = checker.get_state(str(src), None)
    src.write_text("X = 'new'\n")
    os.utime(src, ns=tick)
    assert checker.check_modified(str(src), os.stat(src), state) is True


def test_content_checker_keeps_the_fast_path_for_settled_deps(tmp_path):
    """A dep whose mtime settled before its state was recorded keeps doit's mtime
    fast path: an unchanged mtime means unchanged, with no digest recomputed."""
    dodo = _load_dodo()
    checker = dodo.ContentChecker()
    src = tmp_path / "s.py"
    src.write_text("X = 1\n")
    settled = (time.time_ns() - 60_000_000_000,) * 2
    os.utime(src, ns=settled)
    state = checker.get_state(str(src), None)
    assert state[0] == os.stat(src).st_mtime
    assert checker.get_state(str(src), state) is None


class _FakeStat:
    """Minimal os.stat stand-in: ContentChecker.check_modified only reads st_mtime."""

    def __init__(self, mtime: float):
        self.st_mtime = mtime


def test_artefact_digest_is_recipe_not_bytes():
    """A .SLDPRT/.SLDASM digest is its producing task's build-input recipe, NOT the
    artefact bytes, so it is computed WITHOUT ever reading the (possibly absent /
    byte-churned) artefact, and equals the part task's file_dep recipe digest."""
    dodo = _load_dodo()
    stem = dodo.part_stems()[0]
    art = dodo._sldprt(stem)
    recipe = dodo._digest_files(
        dodo._part_file_deps(dodo.SCRIPTS_DIR / f"build_{stem}.py", stem)
    )
    assert dodo.ContentChecker._digest(art) == recipe
    # Deterministic across calls (memoized), and independent of the bytes on disk:
    # the artefact need not even exist for the digest to resolve.
    assert dodo.ContentChecker._digest(art) == recipe
    assert not os.path.exists(art) or dodo.ContentChecker._digest(art) == recipe


def test_shop_file_readers_stay_outside_every_com_leaf():
    """Neither shop TOML is in a COM leaf's key, so the modules that read them
    may never join a part, assembly, drawing, soundness, feature or export
    closure."""
    dodo = _load_dodo()
    readers = {
        str((dodo.SCRIPTS_DIR / name).resolve())
        for name in (
            "_process_plans.py",
            "_measured_cuts.py",
            "_shop_equipment.py",
            "cam_nc.py",
            "ha_assembly_package.py",
        )
    }
    roots = [
        *dodo.part_scripts(),
        *(dodo.script_for(stem) for stem in dodo.ASSEMBLY_ORDER),
        *(spec.script for spec in dodo.DRAWINGS_BY_NAME.values()),
        # Soundness: verify.py loads each assembly's interference table by name.
        dodo.VERIFY_PY,
        dodo.POSTBUILD_PY,
        *(dodo.interference_contract_file(stem) for stem in dodo.ASSEMBLY_ORDER),
        # Feature bundles and the neutral export both run export_models.py.
        dodo.EXPORT_PY,
    ]
    reached = {
        str(root): sorted(
            readers & {str(Path(dep).resolve()) for dep in dodo.module_deps_of(Path(root))}
        )
        for root in roots
    }
    assert {root: hits for root, hits in reached.items() if hits} == {}


@pytest.fixture(scope="module")
def _cached_dodo_rows():
    dodo = _load_dodo()
    return dodo, dodo._cache_rows()


def test_review_registers_stay_outside_every_native_leaf(_cached_dodo_rows):
    """The exception and necessity registers (#3663, #2495, #1991, rule 4) are
    read by the machinist review alone. Neither a register file nor a module
    that reads one may enter any other cached leaf's key (part, assembly,
    drawing, soundness, kinematics, export, feature or release), or an entry
    edit would rebuild native leaves again."""
    dodo, rows = _cached_dodo_rows
    registers = {
        os.path.normcase(str((dodo.CONFIG_DIR / family).resolve()))
        for family in ("exceptions", "necessity")
    }
    readers = {
        os.path.normcase(str((dodo.SCRIPTS_DIR / name).resolve()))
        for name in ("machinist_exceptions.py", "machinist_necessity.py")
    }
    leaked = {}
    for label, deps in rows:
        if label.startswith("check:machinist_review:"):
            continue
        hits = sorted(
            dep
            for dep in deps
            if os.path.normcase(os.path.dirname(dep)) in registers
            or os.path.normcase(dep) in readers
        )
        if hits:
            leaked[label] = hits
    assert leaked == {}


def test_editing_exception_register_rekeys_only_its_own_review_leaf(
    monkeypatch, _cached_dodo_rows
):
    """Rewording an exception entry's ``where``/``reason`` in
    ``cad/config/exceptions/<stem>.yaml`` must move ONLY
    ``check:machinist_review:<stem>`` across every row of ``dodo._cache_rows()``
    (#1991, #2495, #3663), while editing the build contract still re-keys its
    native leaf (positive control)."""
    dodo, rows = _cached_dodo_rows
    profile = dodo._machinist_review_profile()
    orig_digest = dodo.ContentChecker._digest
    norm_resolved = _make_norm_resolved()
    # Freeze _rel, _rel_tag, and non-artefact file digests (including missing
    # cad/out/ files and PDF ink digests) across sweeps so concurrent farm
    # restores cannot drift keys between passes and repeated Windows
    # Path.resolve() syscalls do not dominate test time, while
    # _ARTEFACT_DIGEST_MEMO is still cleared every sweep so .SLDPRT/.SLDASM
    # recipe propagation is genuinely recomputed.
    monkeypatch.setattr(dodo._cache, "_rel", lru_cache(maxsize=None)(dodo._cache._rel))
    monkeypatch.setattr(dodo, "_rel_tag", lru_cache(maxsize=None)(dodo._rel_tag))
    cached_orig_digest = _make_frozen_baseline_digest(
        dodo, orig_digest, norm_resolved=norm_resolved
    )
    base_review_digest = dodo._machinist_review_digest(profile)
    frozen_pdf_review_digest = _make_frozen_baseline_digest(
        dodo,
        base_review_digest,
        norm_resolved=norm_resolved,
        skip_declared_artefacts=False,
    )

    def _compute_all_keys(overridden: Path | None = None) -> dict[str, str]:
        dodo._ARTEFACT_DIGEST_MEMO.clear()
        if overridden is None:
            digest_impl = cached_orig_digest
        else:
            overridden_norm = norm_resolved(str(overridden))

            def digest_impl(path: str) -> str:
                if norm_resolved(path) == overridden_norm:
                    return f"edited-{overridden.name}-digest"
                return cached_orig_digest(path)

        monkeypatch.setattr(dodo.ContentChecker, "_digest", staticmethod(digest_impl))
        review_digest = dodo._machinist_review_digest(profile)

        def frozen_review_digest(path: str) -> str:
            if path.lower().endswith(".pdf"):
                return frozen_pdf_review_digest(path)
            return review_digest(path)

        keys = {}
        for label, deps in rows:
            digest_fn = (
                frozen_review_digest
                if label.startswith("check:machinist_review:")
                else dodo.ContentChecker._digest
            )
            keys[label] = dodo._cache.key_inputs(deps, digest_fn)[0]
        return keys

    cases = (
        # Historically worst part (#3707: 88 leaves) and assembly (#3663: DT + HA chain).
        ("pd_support_bar", "pd-support-bar.yaml", "parts/pd-support-bar.yaml", "part:pd_support_bar"),
        (
            "dt_drive_train_assembly",
            "dt-drive-train-assembly.yaml",
            "assemblies/dt-drive-train.yaml",
            "assembly:dt_drive_train",
        ),
    )
    try:
        before = _compute_all_keys()
        for review_stem, register_name, contract_rel, contract_leaf in cases:
            target = (dodo.CONFIG_DIR / "exceptions" / register_name).resolve()
            contract = (dodo.CONFIG_DIR / contract_rel).resolve()
            assert target.is_file(), target
            assert contract.is_file(), contract

            after_exception_edit = _compute_all_keys(target)
            moved_exc = sorted(
                label for label in before if before[label] != after_exception_edit[label]
            )
            assert moved_exc == [f"check:machinist_review:{review_stem}"]

            # Positive control: editing the build contract still re-keys its
            # native leaf (and never re-keys the review leaf directly).
            after_contract_edit = _compute_all_keys(contract)
            moved_contract = {
                label for label in before if before[label] != after_contract_edit[label]
            }
            assert contract_leaf in moved_contract
            assert f"check:machinist_review:{review_stem}" not in moved_contract
    finally:
        dodo._ARTEFACT_DIGEST_MEMO.clear()


def test_verify_gate_logic_off_build_closure_is_a_file_dep():
    """A verify gate whose LOGIC lives in a module on NO assembly's build
    closure (so it rides no .SLDASM digest) MUST list that module as a direct
    file_dep, or a change to the gate logic leaves the verify-*.ok stamp
    stale-fresh and SKIPS the gate (codex PR #193: the transient-drive replay
    lives in _assembly_postbuild.py, off every build closure). Derive each leaf's
    helpers from the Python entry points it actually executes, not from a shared
    verify.py closure that unrelated verification commands need not execute."""
    dodo = _load_dodo()
    import _buildgraph as bg

    asm_closure = set()
    for a in bg.ASSEMBLY_ORDER:
        asm_closure |= {
            os.path.basename(m) for m in bg.module_deps_of(bg.script_for(a))
        }

    def _orphan_helpers(script):
        helpers = {
            os.path.basename(m)
            for m in bg.module_deps_of(script)
            if os.path.basename(m).startswith("_")
        }
        return helpers - asm_closure  # gate-logic helpers riding no .SLDASM digest

    tasks = [
        (f"verify:{task['name']}", task) for task in dodo.task_verify()
    ] + [
        (f"verify_soundness:{task['name']}", task)
        for task in dodo.task_verify_soundness()
    ]
    verify_entry_seen = False
    for label, task in tasks:
        entries = set()
        for action, args in task["actions"]:
            if action is dodo._cached_com_action:
                command_entries = {
                    Path(arg).resolve()
                    for arg in args[1]
                    if str(arg).endswith(".py")
                }
                assert command_entries, f"{label} runs no Python entry point"
                entries.update(command_entries)
        if not entries:
            # Stamp-only aggregates inherit execution from their child stamps;
            # their explicit Python dependencies describe the gate they aggregate.
            entries = {
                Path(dep).resolve()
                for dep in task["file_dep"]
                if str(dep).endswith(".py")
            }
        assert entries, f"{label} has no gate source to inspect"
        deps = {os.path.basename(dep) for dep in task["file_dep"]}
        for entry in entries:
            orphans = _orphan_helpers(entry)
            if entry == Path(dodo.VERIFY_PY).resolve():
                verify_entry_seen = True
                assert "_assembly_postbuild.py" in orphans, orphans
            assert orphans <= deps, (
                f"{label} ({entry.name}) missing gate-logic deps: {orphans - deps}"
            )
    assert verify_entry_seen, "the verify.py gate closure was never inspected"


def test_artefact_digest_immune_to_byte_churn():
    """THE idempotency fix: a SolidWorks save rewrites a part's bytes (new mtime +
    size) without changing its geometry inputs. check_modified must report
    NOT-modified (the stored recipe digest still matches) so the dependent
    assembly is not refreshed for nothing. A stored BYTE md5 (the one-time migration
    off the old checker, or a genuine recipe change) still reports modified."""
    dodo = _load_dodo()
    stem = dodo.part_stems()[0]
    art = dodo._sldprt(stem)
    checker = dodo.ContentChecker()
    recipe = dodo.ContentChecker._digest(art)

    # Save churn: mtime + size differ, stored digest == recipe digest -> inert.
    churned = (10.0, 999_999, recipe)
    assert (
        checker.check_modified(art, _FakeStat(churned[0] + 1234), churned) is False
    ), "byte churn with an unchanged recipe must NOT mark the artefact modified"

    # A stored byte md5 (pre-migration / real input change) differs from the recipe
    # digest -> modified, so the one rebuild that re-stamps the ledger still happens.
    stale = (10.0, 12345, "0" * 32)
    assert checker.check_modified(art, _FakeStat(stale[0] + 1234), stale) is True


# --- Per-seat part order (cold-build divergence so two machines split the work).


def test_seat_part_order_is_a_permutation(monkeypatch):
    """_seat_part_order reorders but never drops/duplicates a part; the spine must
    still cover exactly part_stems(), or a part would silently never build."""
    dodo = _load_dodo()
    monkeypatch.setenv("HARMONIC_BUILD_ORDER_SEED", "seat-A")
    order = dodo._seat_part_order()
    assert sorted(order) == sorted(dodo.part_stems())
    assert len(order) == len(set(order))


def test_seat_part_order_deterministic_per_seed(monkeypatch):
    """Same seed -> identical order on every call. The COM seat lock (not the order)
    now guarantees correctness, so a diverging order can no longer deadlock; but a
    stable per-seat order keeps the fleet cache-split hint coherent across a seat's
    parent + ``-n`` worker processes."""
    dodo = _load_dodo()
    monkeypatch.setenv("HARMONIC_BUILD_ORDER_SEED", "seat-A")
    first = dodo._seat_part_order()
    second = dodo._seat_part_order()
    assert first == second


def test_seat_part_order_diverges_across_seats(monkeypatch):
    """Different seats -> different order (the whole point: cold builders don't march
    in lock-step). With dozens of parts a fixed permutation makes a collision
    astronomically unlikely, so any two distinct seeds must reorder."""
    dodo = _load_dodo()
    monkeypatch.setenv("HARMONIC_BUILD_ORDER_SEED", "seat-A")
    a = dodo._seat_part_order()
    monkeypatch.setenv("HARMONIC_BUILD_ORDER_SEED", "seat-B")
    b = dodo._seat_part_order()
    assert a != b, "distinct seats must not build parts in the same order"


# --- COM seat lock (replaced the spine): serialize the single SW seat at runtime.


def test_com_seat_acquires_sets_env_and_releases(tmp_path, monkeypatch):
    """``_com_seat`` acquires the machine-global file lock, marks the seat held via
    HARMONIC_COM_SEAT (inherited by the COM subprocess -> _session.run_build's tripwire), and
    releases both on exit. Lock path is overridable so the test never touches the
    real %PROGRAMDATA% lock."""
    monkeypatch.setenv("HARMONIC_COM_LOCK", str(tmp_path / "seat.lock"))
    monkeypatch.setenv("HARMONIC_LOCAL_SEAT", "1")
    monkeypatch.delenv("HARMONIC_COM_SEAT", raising=False)
    dodo = _load_dodo()
    assert dodo._COM_LOCK_PATH == tmp_path / "seat.lock"
    assert not dodo._COM_LOCK.is_locked
    with dodo._com_seat("part:x"):
        assert dodo._COM_LOCK.is_locked
        assert os.environ["HARMONIC_COM_SEAT"].startswith("part:x")
        assert dodo._read_seat_holder().startswith("part:x")
    assert not dodo._COM_LOCK.is_locked
    assert "HARMONIC_COM_SEAT" not in os.environ


def test_restore_only_executor_refuses_the_seat_before_locking(tmp_path, monkeypatch):
    """A seatless CI runner (``HARMONIC_EXECUTOR=restore-only``) never builds a
    leaf the cache missed: ``_com_seat`` refuses before taking the lock, and the
    message carries the marker the CI job collects plus the farm command."""
    monkeypatch.setenv("HARMONIC_COM_LOCK", str(tmp_path / "seat.lock"))
    dodo = _load_dodo()
    monkeypatch.setenv("HARMONIC_EXECUTOR", dodo.RESTORE_ONLY_EXECUTOR)
    with pytest.raises(RuntimeError) as refused:
        with dodo._com_seat("package:features:ms_stick"):
            pytest.fail("restore-only took the seat")
    message = str(refused.value)
    assert message.startswith(f"{dodo.RESTORE_ONLY_MISS} package:features:ms_stick:")
    assert "farm_build.py run package:features:ms_stick" in message
    assert not dodo._COM_LOCK.is_locked
    assert not (tmp_path / "seat.lock").exists()


def _local_part_build(tmp_path, monkeypatch, dodo, restores, calls):
    """Drive ``_cached_part_action`` through the REAL seat lock, autostart and
    ``_exec_com``, with every SolidWorks-reaching call faked to a recorder: the
    lifecycle (``ensure_ready``/``force_recover``/``is_connected``), the memory
    preflight and the COM subprocess runner. Records into the caller's
    ``calls``, so calls made before a raise are still seen."""
    script = tmp_path / "build_pn_pen_rod.py"
    script.write_text("", encoding="utf-8")
    outcomes = iter(restores)
    monkeypatch.setattr(dodo, "_part_file_deps", lambda _script, _stem: [str(script)])
    monkeypatch.setattr(
        dodo, "_part_cache_outputs", lambda _stem: [tmp_path / "pn-pen-rod.SLDPRT"]
    )
    monkeypatch.setattr(dodo, "_cache_key", lambda _deps, _label: "k" * 64)
    monkeypatch.setattr(dodo._cache, "restore", lambda *_a: next(outcomes))
    monkeypatch.setattr(dodo._cache, "store", lambda *_a: calls.append("store") or "stored")
    monkeypatch.setattr(dodo, "_stamp_part_execution", lambda _stem: None)
    monkeypatch.setattr(dodo, "_validate_part_configuration_outputs", lambda *_a: None)
    monkeypatch.setattr(dodo, "_SW_ENSURED", False)
    for name in ("ensure_ready", "force_recover", "wait_until_ready"):
        monkeypatch.setattr(
            dodo._sw_lifecycle, name, lambda name=name: calls.append(name) or "connected"
        )
    monkeypatch.setattr(
        dodo._sw_lifecycle, "is_connected", lambda: calls.append("is_connected") or True
    )
    monkeypatch.setattr(dodo, "_sw_preflight", lambda: calls.append("preflight"))
    monkeypatch.setattr(
        dodo, "_run_subprocess", lambda cmd, *_a, **_kw: calls.append("com") or 0
    )
    dodo._cached_part_action("pn_pen_rod", script)


def test_local_com_leaf_refuses_the_seat_without_the_opt_in(tmp_path, monkeypatch):
    """#3946: a local doit run never starts or attaches to SolidWorks unless the
    caller opted in (``HARMONIC_LOCAL_SEAT=1``). With autostart at its local
    default (on), a cache HIT still restores, but a MISS fails in ``_com_seat``
    before the lock, the autostart, the preflight or any COM subprocess, naming
    the farm run to use instead."""
    monkeypatch.setenv("HARMONIC_COM_LOCK", str(tmp_path / "seat.lock"))
    monkeypatch.setenv("HARMONIC_SW_AUTOSTART", "1")
    monkeypatch.delenv("HARMONIC_LOCAL_SEAT", raising=False)
    dodo = _load_dodo()

    calls: list[str] = []
    _local_part_build(tmp_path, monkeypatch, dodo, [True], calls)
    assert calls == []

    with pytest.raises(RuntimeError) as refused:
        _local_part_build(tmp_path, monkeypatch, dodo, [False], calls)
    message = str(refused.value)
    assert message.startswith(f"{dodo.LOCAL_SEAT_REFUSED} part:pn_pen_rod:")
    assert "uv run --frozen python farm_build.py run part:pn_pen_rod " in message
    assert "build.py --local-seat" in message and "HARMONIC_LOCAL_SEAT=1" in message
    assert calls == []
    assert not dodo._SW_ENSURED
    assert not dodo._COM_LOCK.is_locked
    assert not (tmp_path / "seat.lock").exists()


@pytest.mark.parametrize("value", ["0", "", "true", "yes"])
def test_local_seat_opt_in_is_exactly_one(tmp_path, monkeypatch, value):
    """Only ``HARMONIC_LOCAL_SEAT=1`` opts in; anything else refuses."""
    monkeypatch.setenv("HARMONIC_COM_LOCK", str(tmp_path / "seat.lock"))
    monkeypatch.setenv("HARMONIC_LOCAL_SEAT", value)
    dodo = _load_dodo()
    with pytest.raises(RuntimeError, match=re.escape(dodo.LOCAL_SEAT_REFUSED)):
        with dodo._com_seat("part:x"):
            pytest.fail("took the seat without the opt-in")


def test_local_com_leaf_builds_on_the_seat_with_the_opt_in(tmp_path, monkeypatch):
    """With ``HARMONIC_LOCAL_SEAT=1`` a local miss takes the seat, brings
    SolidWorks up once (autostart on) and runs the COM subprocess."""
    monkeypatch.setenv("HARMONIC_COM_LOCK", str(tmp_path / "seat.lock"))
    monkeypatch.setenv("HARMONIC_SW_AUTOSTART", "1")
    monkeypatch.setenv("HARMONIC_LOCAL_SEAT", "1")
    dodo = _load_dodo()
    calls: list[str] = []
    _local_part_build(tmp_path, monkeypatch, dodo, [False, False], calls)
    assert calls == ["ensure_ready", "preflight", "com", "store"]
    assert not dodo._COM_LOCK.is_locked


def test_farm_worker_leaf_builds_on_the_pools_seat(tmp_path, monkeypatch):
    """A farm worker runs each leaf through ``build.py --farm-execution-*``,
    which opts in, with ``HARMONIC_EXECUTOR=local`` and
    ``HARMONIC_SW_AUTOSTART=0`` (the pool owns the seat): the leaf builds, and
    dodo neither starts nor recovers SolidWorks."""
    monkeypatch.setenv("HARMONIC_COM_LOCK", str(tmp_path / "seat.lock"))
    monkeypatch.setenv("HARMONIC_EXECUTOR", "local")
    monkeypatch.setenv("HARMONIC_SW_AUTOSTART", "0")
    monkeypatch.setenv("HARMONIC_LOCAL_SEAT", "1")
    dodo = _load_dodo()
    calls: list[str] = []
    _local_part_build(tmp_path, monkeypatch, dodo, [False, False], calls)
    assert calls == ["com", "store"]


@pytest.mark.parametrize(
    ("opted_in", "running", "expected"),
    [(False, True, []), (True, False, []), (True, True, ["connect", "close_all"])],
)
def test_clean_lock_release_needs_the_opt_in_and_a_running_seat(
    monkeypatch, opted_in, running, expected
):
    """``doit clean``'s lock-release nudge (``_close_sw_documents``) touches no
    SolidWorks without the local-seat opt-in, and with it only attaches to a
    running one: a clean never launches SolidWorks."""
    from solidworks_mcp.adapters import pywin32_adapter, sw_recovery

    calls: list[str] = []

    class FakeAdapter:
        def __init__(self, _config):
            self.swApp = SimpleNamespace(
                CloseAllDocuments=lambda _save: calls.append("close_all")
            )

        def connect(self):
            calls.append("connect")

        def _attempt(self, action, default):
            return action()

    monkeypatch.setattr(pywin32_adapter, "PyWin32Adapter", FakeAdapter)
    monkeypatch.setattr(
        sw_recovery, "pids_of_image", lambda _image: {4242} if running else set()
    )
    if opted_in:
        monkeypatch.setenv("HARMONIC_LOCAL_SEAT", "1")
    dodo = _load_dodo()
    dodo._close_sw_documents()
    assert calls == expected


def test_com_seat_wait_gets_its_own_top_level_span(tmp_path, monkeypatch):
    """A busy-seat poll is BOTH a log per poll and its own ``com.seat.wait <label>``
    span. That span is top-level and ends at acquisition, so the caller's ``task``
    span is its SIBLING, timing the work alone so the wait can never inflate it."""
    monkeypatch.setenv("HARMONIC_COM_LOCK", str(tmp_path / "seat.lock"))
    monkeypatch.setenv("HARMONIC_LOCAL_SEAT", "1")
    dodo = _load_dodo()
    acquire = dodo._COM_LOCK.acquire
    attempts = 0

    def acquire_after_one_timeout(*args, **kwargs):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise dodo.Timeout(str(dodo._COM_LOCK_PATH))
        return acquire(*args, **kwargs)

    spans: list[tuple[str, dict]] = []
    debug_messages: list[str] = []

    @contextlib.contextmanager
    def record_span(name, **attrs):
        entry = (name, dict(attrs))
        spans.append(entry)

        class _Span:
            def set_attribute(self, key, value):
                entry[1][key] = value

        yield _Span()
        assert dodo._COM_LOCK.is_locked, (
            "the wait span must close once the seat is held"
        )

    monkeypatch.setattr(dodo._COM_LOCK, "acquire", acquire_after_one_timeout)
    monkeypatch.setattr(dodo._telemetry, "span", record_span)
    monkeypatch.setattr(dodo._telemetry, "debug", debug_messages.append)

    with dodo._com_seat("part:x"):
        assert spans == [
            (
                "com.seat.wait part:x",
                {"label": "part:x", "polls": 1, "service": "build-infra"},
            )
        ], "the wait must be timed by its own build-infra span, before the seat is held"

    assert attempts == 2
    assert debug_messages == ["[com.seat] part:x waiting for the SolidWorks seat"]


class _FakeClock:
    """``time`` stand-in yielding scripted monotonic readings (rest passes through)."""

    def __init__(self, *ticks: float) -> None:
        self._ticks = list(ticks)

    def monotonic(self) -> float:
        return self._ticks.pop(0)

    def __getattr__(self, name):
        return getattr(time, name)


def test_com_seat_hands_back_its_wait_and_logs_total_elapsed(tmp_path, monkeypatch):
    """The wait is yielded so the sibling ``task`` span can carry it as
    ``seat_wait_s``, and release logs the seat's TOTAL elapsed time (wait + held) --
    which is where the retired ``com.seat`` span event went, the task span having
    already closed by then."""
    monkeypatch.setenv("HARMONIC_COM_LOCK", str(tmp_path / "seat.lock"))
    monkeypatch.setenv("HARMONIC_LOCAL_SEAT", "1")
    dodo = _load_dodo()
    # entered=100.0, acquired=145.0 (45 s blocked), released=150.5 (5.5 s held).
    monkeypatch.setattr(dodo, "time", _FakeClock(100.0, 145.0, 150.5))

    infos: list[tuple[str, dict]] = []
    monkeypatch.setattr(
        dodo._telemetry,
        "info",
        lambda message, **fields: infos.append((message, fields)),
    )

    with dodo._com_seat("part:x") as waited:
        assert waited == 45.0
        assert not infos, "the total is only known at release"

    (message, fields) = infos[-1]
    assert message == (
        "[com.seat] part:x released after 50.5s total (waited 45.0s, held 5.5s)"
    )
    # Written after com.seat.wait closed, so it names its resource itself --
    # otherwise it lands on the umbrella resource, parentless (4.9k rows / 7 d).
    assert fields == {
        "wait_s": 45.0,
        "held_s": 5.5,
        "elapsed_s": 50.5,
        "service": dodo._telemetry.BUILD_INFRA_SERVICE,
    }


@pytest.fixture
def vendor_warning_capture(monkeypatch):
    """Capture the real severity/resource-routed OTel logs without disk or OTLP."""
    from opentelemetry._logs import get_logger_provider
    from opentelemetry.sdk._logs.export import (
        InMemoryLogRecordExporter,
        SimpleLogRecordProcessor,
    )
    import _telemetry

    try:
        with monkeypatch.context() as capture_patch:
            capture_patch.setattr(
                _telemetry, "_resolve_otlp_endpoint", lambda _signal, **_kw: None
            )
            capture_patch.setattr(_telemetry, "_telemetry_dir", lambda: None)
            capture_patch.setenv("HARMONIC_VERBOSITY", "warn")
            _telemetry.configure(force=True)
            logs = InMemoryLogRecordExporter()
            get_logger_provider().add_log_record_processor(
                SimpleLogRecordProcessor(logs)
            )
            yield logs
    finally:
        _telemetry.configure(force=True)


@pytest.mark.parametrize("failed", [False, True], ids=["normal-exit", "exception"])
def test_vendor_warning_capture_restores_jsonl_sink(tmp_path, monkeypatch, failed):
    """A subsequent real log reaches the restored sink even after a test raises."""
    import json
    import _telemetry

    try:
        with monkeypatch.context() as restored:
            restored.setattr(_telemetry, "_telemetry_dir", lambda: tmp_path)
            restored.setattr(
                _telemetry, "_resolve_otlp_endpoint", lambda _signal, **_kw: None
            )
            capture = vendor_warning_capture.__wrapped__(monkeypatch)
            try:
                next(capture)
                _telemetry.warn("temporary capture", fixture_probe="captured")
                assert not (tmp_path / "logs.jsonl").exists()
                if failed:
                    with pytest.raises(RuntimeError):
                        capture.throw(RuntimeError("test failed during capture"))
            finally:
                capture.close()

            _telemetry.warn("restored sink", fixture_probe="restored")
            rows = [
                json.loads(line)
                for line in (tmp_path / "logs.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            assert any(
                row.get("attributes", {}).get("fixture_probe") == "restored"
                for row in rows
            )
    finally:
        _telemetry.configure(force=True)


@pytest.mark.parametrize(
    "stem,executor,restores,worker,expected",
    [
        pytest.param("dt_vn_bearing", "local", (False, False), False, True, id="local-build"),
        pytest.param("dt_vn_bearing", "local", (False, False), True, True, id="worker-build"),
        pytest.param("dt_vn_bearing", "local", (True,), False, False, id="initial-hit"),
        pytest.param("dt_vn_bearing", "local", (False, True), False, False, id="hit-after-wait"),
        pytest.param("dt_vn_bearing", "farm", (False,), False, False, id="submitter-dispatch"),
        pytest.param("pn_pen_rod", "local", (False, False), False, False, id="ordinary-part"),
        pytest.param("dt_vn_bearing", "drawing", (False, False), False, False, id="vendor-drawing"),
    ],
)
def test_vendor_part_warning_only_at_actual_build(
    tmp_path, monkeypatch, capsys, vendor_warning_capture,
    stem, executor, restores, worker, expected
):
    """Warn at the work boundary, not a miss that later restores or dispatches.

    A farm worker executes with the local executor and autostart disabled. All
    host-facing collaborators are replaced, including prewarm before dodo import.
    """
    import _artifact_cache

    monkeypatch.setattr(_artifact_cache, "prewarm", lambda: None)
    monkeypatch.setenv("HARMONIC_EXECUTOR", "farm" if executor == "farm" else "local")
    if worker:
        monkeypatch.setenv("HARMONIC_SW_AUTOSTART", "0")
        monkeypatch.setenv("OTEL_RESOURCE_ATTRIBUTES", "farm.execution=test-vendor-warning")
    dodo = _load_dodo()
    key = "a" * 64
    script = tmp_path / f"build_{stem}.py"
    output = tmp_path / f"{stem}.SLDPRT"
    outcomes = iter(restores)
    events = []
    logs = vendor_warning_capture
    label = f"part:{stem}"

    def vendor_warnings():
        return [
            record.log_record
            for record in logs.get_finished_logs()
            if (record.log_record.attributes or {}).get("label") == label
        ]

    def execute(*_args, **_kwargs):
        # Inspect the consumer-visible record at the execution boundary.
        assert len(vendor_warnings()) == int(expected)
        events.append("execute")

    monkeypatch.setattr(dodo, "_part_file_deps", lambda *_a: [])
    monkeypatch.setattr(dodo, "_part_cache_outputs", lambda _stem: [output])
    monkeypatch.setattr(dodo, "_cache_key", lambda *_a: key)
    monkeypatch.setattr(dodo._cache, "restore", lambda *_a: next(outcomes))
    monkeypatch.setattr(dodo._cache, "store", lambda *_a: "stored")
    monkeypatch.setattr(dodo, "_stamp_part_execution", lambda _stem: None)
    monkeypatch.setattr(dodo, "_sw_ensure_once", lambda: None)
    monkeypatch.setattr(dodo, "_com_seat", lambda _label: contextlib.nullcontext(0.0))
    monkeypatch.setattr(dodo, "_farm_build", lambda *_a: events.append("dispatch"))
    monkeypatch.setattr(dodo, "_exec_com", execute)

    if executor == "drawing":
        dodo._cached_com_action(
            f"drawing:{stem}", [sys.executable, str(script)], [], [output], "drawing"
        )
    else:
        dodo._cached_part_action(stem, script)

    warnings = vendor_warnings()
    console = capsys.readouterr().err
    if expected:
        from opentelemetry._logs import SeverityNumber

        assert len(warnings) == 1
        record = warnings[0]
        assert record.severity_number == SeverityNumber.WARN
        assert record.attributes["cache.key"] == key[:12]
        assert record.attributes["key_full"] == key
        assert record.trace_id and record.span_id
        assert "!!" in console and label in console and key[:12] in console
        assert events == ["execute"]
    else:
        assert warnings == []
        assert "!!" not in console
        if executor == "farm":
            assert events == ["dispatch"]
        elif not all(outcome is False for outcome in restores):
            assert events == []
        else:
            assert events == ["execute"]


def test_cached_part_miss_emits_four_sibling_phase_spans(tmp_path, monkeypatch):
    """A cached COM task is FOUR top-level spans, never nested: the cache probe (the
    Azure restore attempt), the seat wait, the task itself (starting once the seat is
    held), and the publish. Each phase is timed separately, so the ``task`` span
    cannot absorb queueing or network transfers."""
    dodo = _load_dodo()
    script = tmp_path / "build_pn_pen_rod.py"
    script.write_text("", encoding="utf-8")
    outcomes = iter((False, False))  # probe MISS, re-probe under the seat MISS

    monkeypatch.setattr(dodo, "_part_file_deps", lambda _script, _stem: [str(script)])
    monkeypatch.setattr(
        dodo, "_part_cache_outputs", lambda _stem: [tmp_path / "pn-pen-rod.SLDPRT"]
    )
    monkeypatch.setattr(dodo, "_cache_key", lambda _deps, _label: "k" * 64)
    monkeypatch.setattr(dodo._cache, "restore", lambda *_a: next(outcomes))
    monkeypatch.setattr(dodo._cache, "store", lambda *_a: "stored")
    monkeypatch.setattr(dodo, "_stamp_part_execution", lambda _stem: None)
    monkeypatch.setattr(dodo, "_exec_com", lambda *_a, **_kw: None)
    monkeypatch.setattr(dodo, "_sw_ensure_once", lambda: None)
    monkeypatch.setattr(dodo, "_com_seat", lambda _label: contextlib.nullcontext(45.0))

    opened: list[str] = []
    depth = 0

    @contextlib.contextmanager
    def record_span(name, **_attrs):
        nonlocal depth
        opened.append(name)
        assert depth == 0, f"{name} must be top-level, not nested under a phase span"
        depth += 1

        class _Span:
            def set_attribute(self, key, value):
                pass

        try:
            yield _Span()
        finally:
            depth -= 1

    monkeypatch.setattr(dodo._telemetry, "span", record_span)

    dodo._cached_part_action("pn_pen_rod", script)

    # The seat wait span is _com_seat's, so it is not in this list.
    assert opened == [
        "cache.probe part:pn_pen_rod",
        "cache.reprobe part:pn_pen_rod",
        "task part:pn_pen_rod",
        "cache.store part:pn_pen_rod",
    ]


def test_autostart_ensures_sw_as_a_top_level_sibling_before_the_task(
    tmp_path, monkeypatch
):
    """With autostart ON, the first COM build brings SolidWorks up via a TOP-LEVEL
    ``sw.ensure_ready`` span positioned AFTER the under-seat re-probe and BEFORE the
    ``task`` span, never nested inside it, so the task span stays pure build-work
    timing (regression guard: an earlier cut called ensure_ready inside _exec_com,
    nesting it under the task span)."""
    dodo = _load_dodo()
    script = tmp_path / "build_pn_pen_rod.py"
    script.write_text("", encoding="utf-8")
    outcomes = iter((False, False))  # probe MISS, re-probe MISS -> builds

    monkeypatch.setattr(dodo, "_part_file_deps", lambda _script, _stem: [str(script)])
    monkeypatch.setattr(
        dodo, "_part_cache_outputs", lambda _stem: [tmp_path / "pn-pen-rod.SLDPRT"]
    )
    monkeypatch.setattr(dodo, "_cache_key", lambda _deps, _label: "k" * 64)
    monkeypatch.setattr(dodo._cache, "restore", lambda *_a: next(outcomes))
    monkeypatch.setattr(dodo._cache, "store", lambda *_a: "stored")
    monkeypatch.setattr(dodo, "_stamp_part_execution", lambda _stem: None)
    monkeypatch.setattr(dodo, "_exec_com", lambda *_a, **_kw: None)
    monkeypatch.setattr(dodo, "_com_seat", lambda _label: contextlib.nullcontext(45.0))
    monkeypatch.setattr(dodo, "_SW_ENSURED", False)
    monkeypatch.setenv("HARMONIC_SW_AUTOSTART", "1")
    # The real preflight reads the live sldworks.exe commit and force-recovers
    # (stops and relaunches) SolidWorks past the budget.
    monkeypatch.setattr(dodo, "_sw_preflight", lambda: None)

    opened: list[str] = []
    depth = 0

    @contextlib.contextmanager
    def record_span(name, **_attrs):
        nonlocal depth
        opened.append(name)
        assert depth == 0, f"{name} must be top-level, not nested under a phase span"
        depth += 1

        class _Span:
            def set_attribute(self, key, value):
                pass

        try:
            yield _Span()
        finally:
            depth -= 1

    monkeypatch.setattr(dodo._telemetry, "span", record_span)

    def fake_ensure():
        with dodo._telemetry.span("sw.ensure_ready"):
            return dodo._sw_lifecycle.CONNECTED_STATE

    monkeypatch.setattr(dodo._sw_lifecycle, "ensure_ready", fake_ensure)

    dodo._cached_part_action("pn_pen_rod", script)

    assert opened == [
        "cache.probe part:pn_pen_rod",
        "cache.reprobe part:pn_pen_rod",
        "sw.ensure_ready",
        "task part:pn_pen_rod",
        "cache.store part:pn_pen_rod",
    ]


def test_sw_ensure_once_runs_once_while_ready_and_respects_the_opt_out(monkeypatch):
    """``_sw_ensure_once`` skips re-running ``ensure_ready`` while SolidWorks
    stays ready, re-runs it if SolidWorks dies while idle (#433), and skips
    entirely under ``HARMONIC_SW_AUTOSTART=0``."""
    dodo = _load_dodo()
    calls: list[int] = []
    ready = True
    monkeypatch.setattr(
        dodo._sw_lifecycle,
        "ensure_ready",
        lambda: (calls.append(1), dodo._sw_lifecycle.CONNECTED_STATE)[1],
    )
    monkeypatch.setattr(dodo._sw_lifecycle, "is_ready", lambda *_a: ready)
    # The real preflight reads the live sldworks.exe commit and force-recovers
    # (stops and relaunches) SolidWorks past the budget.
    monkeypatch.setattr(dodo, "_sw_preflight", lambda: None)

    monkeypatch.setattr(dodo, "_SW_ENSURED", False)
    monkeypatch.setenv("HARMONIC_SW_AUTOSTART", "1")
    dodo._sw_ensure_once()
    dodo._sw_ensure_once()  # still ready -> fast path, no second ensure_ready
    assert calls == [1]

    # Mid-idle crash/disconnect -> must re-check and re-run ensure_ready (#433).
    ready = False
    dodo._sw_ensure_once()
    assert calls == [1, 1]

    monkeypatch.setattr(dodo, "_SW_ENSURED", False)
    monkeypatch.setenv("HARMONIC_SW_AUTOSTART", "0")
    dodo._sw_ensure_once()  # opt-out: never calls ensure_ready
    assert calls == [1, 1]


def test_sw_ensure_once_gates_makers_cold_start_when_ensure_fails(monkeypatch):
    """#433 P1: on 3DEXPERIENCE/Makers, a failed ensure_ready must refuse COM
    connect explicitly instead of proceeding into an unsupported cold start."""
    dodo = _load_dodo()
    monkeypatch.setenv("HARMONIC_SW_AUTOSTART", "1")
    monkeypatch.setattr(dodo, "_SW_ENSURED", False)
    monkeypatch.setattr(dodo, "_sw_preflight", lambda: None)
    monkeypatch.setattr(
        dodo._sw_lifecycle, "ensure_ready", lambda: "dotnet_splash_wedge"
    )
    monkeypatch.setattr(dodo._sw_lifecycle, "is_makers_install", lambda: True)

    with pytest.raises(RuntimeError, match="3DEXPERIENCE/Makers"):
        dodo._sw_ensure_once()
    assert not dodo._SW_ENSURED

    # Non-Makers desktop install leaves _SW_ENSURED false and records the unready
    # state so _exec_com fails fast into recovery rather than running COM (#769).
    monkeypatch.setattr(dodo._sw_lifecycle, "is_makers_install", lambda: False)
    dodo._sw_ensure_once()
    assert not dodo._SW_ENSURED
    assert dodo._SW_LAST_UNREADY_STATE == "dotnet_splash_wedge"


def test_exec_com_fails_fast_and_recovers_when_ensure_ready_ends_starting(monkeypatch):
    """#769: when ensure_ready exhausts its connect budget in state=starting,
    _exec_com must not launch COM against the connector-less SolidWorks; it must
    force-recover first and only run COM once SolidWorks is connected."""
    dodo = _load_dodo()
    calls: list[str] = []

    monkeypatch.setenv("HARMONIC_SW_AUTOSTART", "1")
    monkeypatch.setattr(dodo, "_SW_ENSURED", False)
    monkeypatch.setattr(dodo, "_SW_LAST_UNREADY_STATE", None)
    monkeypatch.setattr(dodo, "_sw_preflight", lambda: calls.append("preflight"))
    monkeypatch.setattr(dodo, "_com_retry_backoff", lambda: (0,))
    monkeypatch.setattr(dodo._sw_lifecycle, "is_makers_install", lambda: False)
    monkeypatch.setattr(
        dodo._sw_lifecycle,
        "ensure_ready",
        lambda: (calls.append("ensure_ready"), "starting")[1],
    )
    monkeypatch.setattr(
        dodo._sw_lifecycle,
        "wait_until_ready",
        lambda: (calls.append("wait"), "starting")[1],
    )
    monkeypatch.setattr(
        dodo._sw_lifecycle,
        "force_recover",
        lambda: (calls.append("recover"), "connected")[1],
    )
    monkeypatch.setattr(
        dodo,
        "_run_subprocess",
        lambda *_a, **_kw: (calls.append("run"), 0)[1],
    )

    dodo._sw_ensure_once()
    dodo._exec_com(["x"], "drawing:ch_rocker_arm")

    assert calls == ["ensure_ready", "wait", "recover", "run"], calls
    assert dodo._SW_LAST_UNREADY_STATE is None


def test_exec_com_surfaces_lifecycle_state_when_unready_retries_exhaust(monkeypatch):
    """#769: if recovery still leaves SolidWorks in a known non-connected state
    (starting / not_running), _exec_com never runs COM and fails with the
    lifecycle state in the error message."""
    dodo = _load_dodo()
    calls: list[str] = []

    monkeypatch.setenv("HARMONIC_SW_AUTOSTART", "1")
    monkeypatch.setattr(dodo, "_SW_ENSURED", False)
    monkeypatch.setattr(dodo, "_SW_LAST_UNREADY_STATE", None)
    monkeypatch.setattr(dodo, "_sw_preflight", lambda: calls.append("preflight"))
    monkeypatch.setattr(dodo, "_com_retry_backoff", lambda: (0, 0))
    monkeypatch.setattr(dodo._sw_lifecycle, "is_makers_install", lambda: False)
    monkeypatch.setattr(
        dodo._sw_lifecycle,
        "ensure_ready",
        lambda: (calls.append("ensure_ready"), "not_running")[1],
    )
    monkeypatch.setattr(
        dodo._sw_lifecycle,
        "force_recover",
        lambda: (calls.append("recover"), "starting")[1],
    )
    monkeypatch.setattr(
        dodo._sw_lifecycle,
        "wait_until_ready",
        lambda: (calls.append("wait"), "starting")[1],
    )
    monkeypatch.setattr(
        dodo,
        "_run_subprocess",
        lambda *_a, **_kw: (calls.append("run"), 0)[1],
    )

    dodo._sw_ensure_once()
    with pytest.raises(RuntimeError, match=r"state=starting.*exit 89"):
        dodo._exec_com(["x"], "drawing:ch_rocker_arm")

    assert "run" not in calls
    assert calls == ["ensure_ready", "recover", "wait", "recover", "wait"], calls


def test_task_span_carries_its_pipeline_stage_resource():
    """Task labels map to the pipeline stage advertised by their subprocess."""
    dodo = _load_dodo()
    assert dodo._stage_name("part:pn_pen_rod") == "part-build"
    assert dodo._stage_name("assembly:pn_pen") == "assembly-build"
    assert dodo._stage_name("drawing:pn_pen_rod") == "drawing-export"
    assert dodo._stage_name("package:features:ch_rocker_arm") == "export"
    assert dodo._stage_name("package:features") == "harmonic-analyzer"
    assert dodo._stage_name("verify soundness") == "verify-soundness"
    assert dodo._stage_name("nothing recognisable") == "harmonic-analyzer"


def test_external_logs_follow_warning_default_and_explicit_verbosity(monkeypatch):
    dodo = _load_dodo()
    monkeypatch.delenv("HARMONIC_VERBOSITY", raising=False)
    assert dodo._external_console_level() == "WARNING"
    monkeypatch.setenv("HARMONIC_VERBOSITY", "debug")
    assert dodo._external_console_level() == "DEBUG"
    monkeypatch.setenv("HARMONIC_VERBOSITY", "success")
    assert dodo._external_console_level() == "SUCCESS"


def test_tag_seat_wait_labels_the_task_span_only_when_a_seat_was_taken():
    """``check:*`` gates take no seat (``_run`` yields None from nullcontext), so the
    task span must not grow a meaningless ``seat_wait_s=0``."""
    dodo = _load_dodo()

    class _Span:
        def __init__(self):
            self.attrs = {}

        def set_attribute(self, key, value):
            self.attrs[key] = value

    com, gate = _Span(), _Span()
    dodo._tag_seat_wait(com, 45.004)
    dodo._tag_seat_wait(gate, None)
    assert com.attrs == {"seat_wait_s": 45.0}
    assert gate.attrs == {}


def test_every_cache_phase_span_names_its_cache_key(monkeypatch):
    """The phase spans are sibling ROOT traces, so a build can be tied to the key
    it produced only if each span names it: probe, re-probe, task and store all
    carry ``cache.key`` (the 12-hex prefix ``cache.jsonl`` prints)."""
    dodo = _load_dodo()
    key = "0123456789abcdef" * 4
    spans: list[tuple[str, dict]] = []

    @contextlib.contextmanager
    def record_span(name, **attrs):
        entry = (name, dict(attrs))
        spans.append(entry)

        class _Span:
            def set_attribute(self, attr, value):
                entry[1][attr] = value

        yield _Span()

    @contextlib.contextmanager
    def free_seat(label):
        yield 0.0

    monkeypatch.setattr(dodo._telemetry, "span", record_span)
    monkeypatch.setattr(dodo, "_cache_key", lambda file_deps, label: key)
    monkeypatch.setattr(dodo._cache, "restore", lambda *args: False)
    monkeypatch.setattr(dodo._cache, "store", lambda *args: "stored")
    monkeypatch.setattr(dodo._farm, "enabled", lambda: False)
    monkeypatch.setattr(dodo, "_com_seat", free_seat)
    monkeypatch.setattr(dodo, "_sw_ensure_once", lambda: None)
    monkeypatch.setattr(dodo, "_exec_com", lambda *args, **kwargs: None)

    dodo._cached_com_action("part:x", ["build"], [], [], "part-x")

    tagged = {name.split()[0]: attrs.get("cache.key") for name, attrs in spans}
    assert tagged == {
        "cache.probe": key[:12],
        "cache.reprobe": key[:12],
        "task": key[:12],
        "cache.store": key[:12],
    }


def test_farm_restore_span_names_its_cache_key(monkeypatch):
    """Under the farm executor the submitter's phases are ``cache.probe`` then
    ``cache.restore`` (the worker publishes, this side downloads). The restore is
    the span that proves the leaf landed, so it names the key like the rest."""
    dodo = _load_dodo()
    key = "fedcba9876543210" * 4
    spans: list[tuple[str, dict]] = []
    restores = iter([False, True])  # probe misses, post-farm restore hits

    @contextlib.contextmanager
    def record_span(name, **attrs):
        entry = (name, dict(attrs))
        spans.append(entry)

        class _Span:
            def set_attribute(self, attr, value):
                entry[1][attr] = value

        yield _Span()

    succeeded = dodo._farm.LeafResult(
        state="succeeded",
        exit_code=0,
        worker_id="w@1",
        attempt=1,
        cache_present=True,
        log_blob=None,
        failure_category=None,
        failure_message=None,
    )
    monkeypatch.setattr(dodo._telemetry, "span", record_span)
    monkeypatch.setattr(dodo, "_cache_key", lambda file_deps, label: key)
    monkeypatch.setattr(dodo._cache, "restore", lambda *args: next(restores))
    monkeypatch.setattr(dodo._farm, "enabled", lambda: True)
    monkeypatch.setattr(dodo._farm, "run_leaf", lambda label, k: succeeded)

    dodo._cached_com_action("part:x", ["build"], [], [], "part-x")

    tagged = {name.split()[0]: attrs.get("cache.key") for name, attrs in spans}
    assert tagged == {"cache.probe": key[:12], "cache.restore": key[:12]}


def test_com_seat_is_reentrant_within_a_process(tmp_path, monkeypatch):
    """filelock counts same-process acquisitions, so a nested ``_com_seat`` (defensive,
    as no COM action nests today) neither deadlocks nor releases the seat early: the
    lock stays held until the OUTERMOST exit."""
    monkeypatch.setenv("HARMONIC_COM_LOCK", str(tmp_path / "seat.lock"))
    monkeypatch.setenv("HARMONIC_LOCAL_SEAT", "1")
    dodo = _load_dodo()
    with dodo._com_seat("a"):
        with dodo._com_seat("b"):
            assert dodo._COM_LOCK.is_locked
        assert dodo._COM_LOCK.is_locked, "inner exit must not free the seat"
    assert not dodo._COM_LOCK.is_locked


def test_com_tasks_carry_no_inter_com_task_dep():
    """DAG accuracy: with the spine gone, part/assembly/verify tasks must
    carry NO ``task_dep`` on another COM task; ordering comes from their real
    file_dep on built artefacts, serialization from the seat lock. (export/release
    DO carry real gate edges, asserted separately below.)

    ``verify:soundness`` and ``package:features`` are seat-free aggregators over
    their own COM leaves. Their explicit edges include those leaves in the
    packaged farm graph without serializing unrelated work."""
    dodo = _load_dodo()
    for t in dodo.task_part():
        assert not t.get("task_dep"), f"part:{t['name']} has a stray task_dep"
    for t in dodo.task_assembly():
        assert not t.get("task_dep"), f"assembly:{t['name']} has a stray task_dep"
    for t in dodo.task_verify_soundness():
        assert not t.get("task_dep"), (
            f"verify_soundness:{t['name']} has a stray task_dep"
        )
    for t in dodo.task_package():
        if t["name"].startswith(("features:", "stamp:")) or t["name"] == "pack":
            assert not t.get("task_dep"), f"package:{t['name']} has a stray task_dep"
    aggregated = {
        "soundness": [f"verify_soundness:{stem}" for stem in dodo.ASSEMBLY_ORDER]
    }
    for t in dodo.task_verify():
        assert t.get("task_dep", []) == aggregated.get(t["name"], []), (
            f"verify:{t['name']} carries an unexpected task_dep"
        )


def test_export_is_gated_on_the_sw_verify_suites():
    """export writes neutral formats + refreshes the comparison gallery into cad/out,
    so it must run only AFTER the SW verify gates pass, a real edge that used to be
    implicit in the spine (fable review)."""
    dodo = _load_dodo()
    deps = set(dodo.task_export()["task_dep"])
    assert {"verify:soundness", "verify:kinematics"} <= deps, deps


def test_release_is_gated_on_every_gate_and_staged_drawing():
    """Release has real edges to every gate and drawing artifact it stages."""
    dodo = _load_dodo()
    deps = set(dodo.task_release()["task_dep"])
    expected = {
        "export",
        "verify:soundness",
        "verify:kinematics",
        *(f"check:{c}" for c in dodo._CHECK_NAMES),
        *(f"drawing:{s}" for s in dodo._drawing_order()),
    }
    assert expected <= deps, expected - deps


def test_part_tasks_cover_every_stem_once(monkeypatch):
    """The per-seat yield order must still emit EXACTLY every part stem once; a
    dropped/duplicated stem would silently never build (the old
    _assert_spine_complete coverage check, reframed for the yield order)."""
    monkeypatch.setenv("HARMONIC_BUILD_ORDER_SEED", "seat-A")
    dodo = _load_dodo()
    names = [t["name"] for t in dodo.task_part()]
    assert sorted(names) == sorted(dodo.part_stems())
    assert len(names) == len(set(names))


def test_assembly_artefact_digest_folds_in_refs():
    """An assembly's stable digest folds its own recipe together with each referenced
    artefact's digest recursively, so a leaf-part input change propagates up to
    every ancestor (correct invalidation) while pure save-churn of an unchanged part
    does not (idempotency)."""
    dodo = _load_dodo()
    asm = "fr_frame"
    got = dodo.ContentChecker._digest(dodo._sldasm(asm))

    import hashlib

    h = hashlib.md5()
    h.update(dodo._digest_files(dodo._recipe_files(asm)).encode())
    for ref in dodo.references_of(asm):
        rp = dodo._sldasm(ref) if ref in dodo.ASSEMBLY_ORDER else dodo._sldprt(ref)
        h.update((dodo._stable_artefact_digest(rp) or "").encode())
    assert got == h.hexdigest()
    # The refs contribute to the digest; it differs from the own-recipe digest.
    assert got != dodo._digest_files(dodo._recipe_files(asm))


def test_unknown_artefact_falls_back_to_byte_md5(tmp_path):
    """A .SLDPRT that is not a declared part/assembly target (e.g. a native
    seat-calibration fixture spring) has no recipe in the graph, so the digest
    falls back to the stock byte md5 instead of crashing or fabricating one."""
    from doit.dependency import get_file_md5

    dodo = _load_dodo()
    orphan = tmp_path / "ch-vn-channel-spring-calib07.SLDPRT"
    orphan.write_bytes(b"\x00solidworks-bytes\x01")
    assert dodo._stable_artefact_digest(str(orphan)) is None
    assert dodo.ContentChecker._digest(str(orphan)) == get_file_md5(str(orphan))


def test_channel_cache_outputs_and_cleanup_leave_spring_files_alone(
    tmp_path, monkeypatch
):
    """The channel no longer builds spring variants (#1610): the spring's
    SLDPRT/STL belong to its part task, never to the assembly's archive or
    cleanup."""
    dodo = _load_dodo()
    out = tmp_path / "cad" / "out"
    monkeypatch.setattr(dodo, "CAD_OUT", out)
    monkeypatch.setattr(
        dodo, "_sldasm", lambda stem: str(out / "sldasm" / f"{stem}.SLDASM")
    )
    monkeypatch.setattr(
        dodo, "_input_ledger", lambda stem: out / "sldasm" / f".{stem}.inputs.json"
    )
    spring = [
        out / "sldprt" / "ch-vn-channel-spring-installed.SLDPRT",
        out / "stl" / "ch-vn-channel-spring-installed.STL",
    ]
    for path in spring:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"part")
    outputs = set(map(Path, dodo._assembly_cache_outputs("ch_channel")))
    assert not outputs & set(spring)
    removed: list[Path] = []
    monkeypatch.setattr(dodo, "_force_remove", removed.append)
    dodo._clean_assembly("ch_channel")
    assert not set(map(Path, removed)) & set(spring)



def test_digest_files_is_location_independent(tmp_path):
    """P2 #1 (PR #103 review): the recipe digest must be IDENTICAL across checkout
    roots, because it now feeds the cross-machine remote-cache key via
    ``_stable_artefact_digest``. ``_digest_files`` tags each member by its
    REPO-RELATIVE path (``_rel_tag``), not its absolute path; an absolute tag would
    shift every assembly's key per seat and silently kill cross-machine cache hits."""
    dodo = _load_dodo()

    def make(root: Path):
        sub = root / "cad" / "scripts"
        sub.mkdir(parents=True)
        (sub / "build_x_assembly.py").write_text("recipe v0\n")
        (sub / "x.yaml").write_text("station_pitch_mm: 10\n")
        return [str(sub / "build_x_assembly.py"), str(sub / "x.yaml")]

    files_a, files_b = make(tmp_path / "A"), make(tmp_path / "B")
    orig = dodo.REPO_ROOT
    try:
        setattr(dodo, "REPO_ROOT", tmp_path / "A")
        a = dodo._digest_files(files_a)
        tag = dodo._rel_tag(files_a[0])
        assert tag == "cad/scripts/build_x_assembly.py", tag
        assert ":" not in tag and not tag.startswith("/"), (
            f"tag not repo-relative: {tag}"
        )
        setattr(dodo, "REPO_ROOT", tmp_path / "B")
        b = dodo._digest_files(files_b)
    finally:
        setattr(dodo, "REPO_ROOT", orig)
    assert a == b, (
        "recipe digest must be identical across checkout roots (cross-machine cache key)"
    )


def _rel(paths, root):
    """Config-relative names of the paths under ``root`` (ignores .py recipe
    members like the assembly script / helpers)."""
    out = set()
    for p in paths:
        rp = Path(p).resolve()
        if root in rp.parents:
            # as_posix() so the "machine/foo.yaml" literals below match on Windows
            # too (str() would yield OS-native backslashes off-POSIX).
            out.add(rp.relative_to(root).as_posix())
    return out


def test_config_deps_are_fine_grained():
    """dodo honors the per-script config read-set at SUB-FILE granularity, with
    machine.yaml/parts.yaml split per-subsystem/per-part. Never dimensions.yaml,
    and always a subset of the whole-config set it replaced."""
    dodo = _load_dodo()
    scripts = dodo.SCRIPTS_DIR
    cfg = (REPO_ROOT / "cad" / "config").resolve()
    whole = set(dodo._CONFIG_YAMLS)

    # Face width is floor(SEAT_PITCH * 1e4) / 1e4: SEAT_PITCH depends on DP
    # and nominal drum-seat length, hence gear_train + cone_incline. The stamped
    # contact-ratio screen needs the cone_drum_oblique_mesh group for edge slack
    # and journal float: c_deep=(N_cone*M + PD_drum)/2 + edge_slack, then
    # opening/runout; the drum tip band comes from the gear_tip group.
    # World station_z0 and active_count cancel; channels.yaml remains unread.
    cone = dodo._config_deps(scripts / "build_dt_cone_gear.py", "dt_cone_gear", "part")
    assert _rel(cone, cfg) == {
        "machine/gear_train.yaml",
        "machine/cone_incline.yaml",
        "tolerances/cone_drum_oblique_mesh.yaml",
        "tolerances/gear_tip.yaml",
        "parts/dt-cone-gear.yaml",
        "parts/_defaults.yaml",
        "title_block.yaml",
    }, _rel(cone, cfg)
    cylinder = dodo._config_deps(
        scripts / "build_dt_cylinder_gear.py", "dt_cylinder_gear", "part"
    )
    assert "machine/gear_train.yaml" in _rel(cylinder, cfg)
    assert set(cone) <= whole

    # Editing ONE part's registry row rebuilds only that part: a leaf screw depends
    # on its own row + shared defaults + title_block.yaml, nothing else.
    screw = dodo._config_deps(
        scripts / "build_sh_vn_brass_fillister_screw.py",
        "sh_vn_brass_fillister_screw",
        "part",
    )
    assert _rel(screw, cfg) == {
        "parts/sh-vn-brass-fillister-screw.yaml",
        "parts/_defaults.yaml",
        "title_block.yaml",
    }

    # No part depends on dimensions.yaml.
    for stem in dodo.part_stems():
        deps = {
            Path(p).name
            for p in dodo._config_deps(scripts / f"build_{stem}.py", stem, "part")
        }
        assert "dimensions.yaml" not in deps, stem

    # A non-stamping assembly needs NO parts row (part-row edits propagate via the
    # rebuilt .SLDPRT -> REFRESH); a stamping one (channel) tracks the rows it
    # stamps. _recipe_files is the single source for the FULL/REFRESH digest AND the
    # file_dep, so narrowing it keeps that parity intact.
    frame_recipe = _rel(dodo._recipe_files("fr_frame"), cfg)
    # After the #290/#2701 spec-unit cutover, specs state their unit literally
    # instead of reading _config.parts() at import; only fr_tube_frame_spec's
    # mate part-number callout reads (base and top-frame rows) remain.
    frame_part_rows = {
        "parts/_defaults.yaml",
        "parts/fr-harmonic-base.yaml",
        "parts/fr-top-frame.yaml",
    }
    assert not any(
        t.startswith("parts/") and t not in frame_part_rows for t in frame_recipe
    ), frame_recipe
    # #2701 regression guard: editing ch-connecting-rod.yaml must not re-key
    # unrelated drawings that import ch_connecting_rod_spec for geometry only.
    pinion_lever_drawing_deps = _rel(
        dodo._drawing_file_deps("dt_pinion_lever"),
        cfg,
    )
    assert "parts/ch-connecting-rod.yaml" not in pinion_lever_drawing_deps, (
        pinion_lever_drawing_deps
    )
    assert "dimensions.yaml" not in frame_recipe
    # Assembly title stamping is a separate contract: every released assembly
    # drawing owns TOL_* properties and therefore tracks title_block.yaml, but
    # that must not imply ownership of part-registry rows or the part template.
    # Tolerance fit classes stay out of frame.
    assert not any(path.startswith("tolerances/") for path in frame_recipe), frame_recipe
    assert "title_block.yaml" in frame_recipe, frame_recipe
    assert "release.yaml" not in frame_recipe, frame_recipe
    channel_recipe = _rel(dodo._recipe_files("ch_channel"), cfg)
    assert "parts/ch-vn-channel-spring-installed.yaml" in channel_recipe, channel_recipe
    assert "release.yaml" not in channel_recipe, channel_recipe
    assert "title_block.yaml" in channel_recipe, channel_recipe
    # The part TEMPLATE narrows identically: no assembly generates parts
    # in-script any more (the channel's springs are configurations of their
    # part, #1610), so no assembly carries the PRTDOT as a direct recipe
    # member; each gets it only transitively (re-stamped parts -> shifted
    # artefact digests -> REFRESH).
    for stem in dodo.ASSEMBLY_ORDER:
        recipe = dodo._recipe_files(stem)
        rel_recipe = _rel(recipe, cfg)
        names = {Path(path).name.lower() for path in recipe}
        script = dodo.script_for(stem)
        dynamic_part_rows = dodo._expand_parts_token(stem, "assembly", script)
        assert "title_block.yaml" in rel_recipe, stem
        assert dynamic_part_rows == [], stem
        assert "harmonic-analyzer.prtdot" not in names, stem
    # ... and every normal part task carries it directly (NewPart instantiates it).
    a_stem = next(iter(dodo.part_stems()))
    part_names = {
        Path(p).name.lower()
        for p in dodo._part_file_deps(scripts / f"build_{a_stem}.py", a_stem)
    }
    assert "harmonic-analyzer.prtdot" in part_names, part_names


def test_config_deps_recipe_digest_skips_unread_yaml():
    """A change to a config file the assembly does NOT read leaves its recipe digest
    unchanged (no spurious ~500 s FULL re-insert), while a file it DOES read flips
    it. Proven structurally: the digest is taken over _recipe_files, which lists
    only the read files. active_count lives in machine/channels.yaml: drive_train
    reads it (station geometry), frame does not."""
    dodo = _load_dodo()
    cfg = (REPO_ROOT / "cad" / "config").resolve()
    drive = _rel(dodo._recipe_files("dt_drive_train"), cfg)
    frame = _rel(dodo._recipe_files("fr_frame"), cfg)
    assert "machine/channels.yaml" in drive, drive
    assert "machine/channels.yaml" not in frame, (
        "frame must not FULL on an active_count edit"
    )
    frame_modules = {Path(path).name for path in dodo._recipe_files("fr_frame")}
    # The post-mount penetration is the drive train's interference row only
    # (#2181): the frame's recipe no longer folds it.
    assert "dt_post_mount_stack.py" not in frame_modules, frame_modules
    drive_modules = {Path(path).name for path in dodo._recipe_files("dt_drive_train")}
    assert "dt_post_mount_stack.py" in drive_modules, drive_modules
    assert not frame_modules & {
        "dt_vn_post_mount_screw_spec.py",
        "dt_cone_swing_platform_spec.py",
        "cone_line.py",
    }, frame_modules


def test_shared_post_mount_interference_depth_matches_the_part():
    """The universal exception needs penetration, not the cone's world pose.

    Keep its import-free nominal law tied to the physical owners, including
    the cut-length rounding; a second pinned engagement could drift silently.
    """
    import dt_post_mount_stack as stack
    import _cone_axis_constants as axis
    import dt_cone_pivot_post_spec as post
    import dt_cone_swing_platform_spec as platform
    import dt_vn_post_mount_screw_spec as screw

    assert stack.POST_BODY_HEIGHT_MM == post.BLOCK_HEIGHT
    assert stack.POST_MOUNT_COUNTERBORE_DEPTH_MM == post.ATTACHMENT_CBORE_DEPTH
    assert axis.PLATFORM_THICKNESS_MM == platform.PLATE_THICKNESS
    assert stack.CUT_TO_FIT_SHORT_MM == platform.POST_SCREW_CUT_TO_FIT_SHORT
    assert stack.CUT_LENGTH_PLACES == screw.DRAWING_PRECISION_BY_NAME["CutLength"]
    assert stack.GRIP_MM == screw.GRIP_MM
    assert stack.CUT_LENGTH_MM == screw.CUT_LENGTH_MM
    assert stack.POST_SCREW_ENGAGEMENT_NOMINAL == screw.ENGAGEMENT_NOMINAL_MM


def test_recipe_digest_ignores_yaml_comments(tmp_path):
    """Option A reaches the ASSEMBLY recipe digest too: _digest_files folds YAML
    members in by parsed content, so a comment/reflow edit to a recipe YAML leaves
    the digest unchanged (no spurious FULL rebuild), while a real value change
    (or any non-YAML recipe member edit) still flips it."""
    dodo = _load_dodo()
    yaml_cfg = tmp_path / "channels.yaml"
    script = tmp_path / "build_x_assembly.py"
    yaml_cfg.write_text("station_pitch_mm: 10\nrows: 3\n")
    script.write_text("v0\n")
    files = [str(script), str(yaml_cfg)]
    base = dodo._digest_files(files)

    yaml_cfg.write_text("# placement note\nstation_pitch_mm: 10\nrows: 3\n  \n")
    assert dodo._digest_files(files) == base, (
        "yaml comment/whitespace in recipe must be inert"
    )

    yaml_cfg.write_text("station_pitch_mm: 11\nrows: 3\n")
    assert dodo._digest_files(files) != base, (
        "real placement-value change must FULL-rebuild"
    )

    yaml_cfg.write_text(
        "station_pitch_mm: 10\nrows: 3\n"
    )  # restore yaml -> back to base
    assert dodo._digest_files(files) == base
    script.write_text("v1\n")
    assert dodo._digest_files(files) != base, "assembly-script change must FULL-rebuild"


def test_kinematics_verify_depends_on_pen_driver_and_truth_model():
    """Post-#221 (park-driver machinery removed): build_pen_assembly no longer
    imports pen_driver/truth_model, so those modules ride no assembly's .SLDASM
    digest. The F5 chained-Fourier equation they define is now authored
    TRANSIENTLY by verify:kinematics instead, so the guard for "an edit to
    pen_driver/truth_model must invalidate the stamp" moved from the pen build
    recipe to dodo.task_verify's kinematics file_dep (see the comment block there).
    Pin that it is still wired up: a dropped file_dep would leave a fresh
    verify-kinematics.ok stamp valid after a pen_driver/truth_model edit and SKIP
    the re-authored equation entirely. Ditto the config VALUES those modules read
    (machine/output.yaml + channels.yaml): post-#221 they ride no pen .SLDASM
    recipe either, so they must be direct file_deps too (codex #224). (_config.py
    itself needs no direct dep because it stays on pen's build closure and rides
    the pn-pen.SLDASM recipe digest.)"""
    dodo = _load_dodo()
    kinematics = next(t for t in dodo.task_verify() if t["name"] == "kinematics")
    deps = {Path(d).name for d in kinematics["file_dep"]}
    assert "pen_driver.py" in deps, deps
    assert "truth_model.py" in deps, deps
    cfg = (REPO_ROOT / "cad" / "config").resolve()
    cfg_rel = _rel(kinematics["file_dep"], cfg)
    assert "machine/output.yaml" in cfg_rel, cfg_rel
    assert "channels.yaml" in cfg_rel, cfg_rel


def test_recipe_gate_tracks_sources_imported_by_its_tests():
    """Editing code exercised by the drawing tests must stale the
    ``check:recipe`` stamp even when the test files themselves are unchanged."""
    dodo = _load_dodo()
    recipe = next(task for task in dodo.task_check() if task["name"] == "recipe")
    deps = {Path(path).name for path in recipe["file_dep"]}
    assert {
        "_holes.py",
        "build_pd_platen_guide.py",
        "identity-migration-map.json",
        "current-identity-map.json",
    } <= deps
    assert {
        str(template.path.resolve()) for template in dodo.DRAWING_TEMPLATES.values()
    } <= set(recipe["file_dep"])
    pytest_command = recipe["actions"][0][1][0]
    assert {
        "test_drawing_marks.py",
        "test_cone_drawing_batch_contract.py",
        "test_fastener_catalog.py",
        "test_grouped_bom_properties.py",
        "test_ch_vn_arbor_set_screw.py",
        "test_dt_vn_fillister_screw.py",
        "test_mg_vn_clamp_screw.py",
        "test_mg_vn_thumb_screw.py",
        "test_drawing_specification_purity.py",
        "test_drawing_surface_finish_validation.py",
        "test_gtol_contracts.py",
        "test_part_owned_geometric_tolerances.py",
        "test_probe_surface_finish_pmi_telemetry.py",
        "test_surface_finish.py",
        "test_surface_finish_ownership_a.py",
        "test_pose_manifest.py",
        "test_render_offline.py",
    } <= {Path(argument).name for argument in pytest_command}

    assert {
        "composite.py",
        "pose_manifest.py",
        "render_offline.py",
    } <= deps


def test_recipe_gate_tracks_machinist_prompt_and_schema_contract() -> None:
    """Runtime-read review inputs must invalidate the offline contract stamp."""
    dodo = _load_dodo()
    recipe = next(task for task in dodo.task_check() if task["name"] == "recipe")
    prompt_dir = (dodo.SCRIPTS_DIR / "prompts").resolve()
    expected = {
        str((dodo.SCRIPTS_DIR.parent / "docs" / "drawing-guidelines.md").resolve()),
        str(prompt_dir / "machinist_review_part.md"),
        str(prompt_dir / "machinist_review_assembly.md"),
        str(prompt_dir / "machinist_review_schema.json"),
    }
    assert expected <= set(recipe["file_dep"])


def test_retry_waits_out_a_cold_start_instead_of_spending_an_attempt(monkeypatch):
    """A recovery that ends 'starting' must not release the retry immediately.

    Measured on the seat: force_recover ran its full budget, ended
    final_state=starting, and the retry it released died inside the adapter's
    60 s COM-attach window, burning a slot on a SolidWorks that could not have
    answered. The retry has to wait for the cold start first.
    """
    dodo = _load_dodo()
    calls = []

    monkeypatch.setattr(dodo, "_sw_autostart_enabled", lambda: True)
    monkeypatch.setattr(dodo, "_com_retry_backoff", lambda: (0,))
    monkeypatch.setattr(
        dodo,
        "_run_subprocess",
        lambda *_a, **_kw: (calls.append("run"), 86 if len(calls) == 1 else 0)[1],
    )
    monkeypatch.setattr(
        dodo._sw_lifecycle,
        "force_recover",
        lambda: (calls.append("recover"), "starting")[1],
    )
    monkeypatch.setattr(
        dodo._sw_lifecycle,
        "wait_until_ready",
        lambda: (calls.append("wait"), "connected")[1],
    )

    dodo._exec_com(["x"], "drawing:thing")

    assert calls == ["run", "recover", "wait", "run"], calls


def test_retry_does_not_wait_when_recovery_came_back_connected(monkeypatch):
    """The wait is for a cold start, not a tax on every recovery."""
    dodo = _load_dodo()
    calls = []

    monkeypatch.setattr(dodo, "_sw_autostart_enabled", lambda: True)
    monkeypatch.setattr(dodo, "_com_retry_backoff", lambda: (0,))
    monkeypatch.setattr(
        dodo,
        "_run_subprocess",
        lambda *_a, **_kw: (calls.append("run"), 86 if len(calls) == 1 else 0)[1],
    )
    monkeypatch.setattr(
        dodo._sw_lifecycle,
        "force_recover",
        lambda: (calls.append("recover"), "connected")[1],
    )
    monkeypatch.setattr(
        dodo._sw_lifecycle,
        "wait_until_ready",
        lambda: calls.append("wait"),
    )

    dodo._exec_com(["x"], "drawing:thing")

    assert calls == ["run", "recover", "run"], calls


def test_cold_start_connect_budget_exceeds_the_measured_failure(monkeypatch):
    """300 s was calibrated on a warm relaunch; a cold 3DEXPERIENCE start blew
    straight through it (sw.start 302 s, still 'starting')."""
    dodo = _load_dodo()
    monkeypatch.delenv("HARMONIC_SW_CONNECT_TIMEOUT", raising=False)
    assert dodo._sw_lifecycle._connect_timeout() >= 900.0


def test_post_recovery_grace_is_bounded_not_a_second_full_budget(monkeypatch):
    """A dead seat must not cost two full connect budgets per retry.

    force_recover already waits the whole budget; if wait_until_ready waited
    another, a genuinely dead SolidWorks would burn ~30 min per retry and ~90 min
    before the build failed, worse than the wasted retry the wait prevents.
    """
    dodo = _load_dodo()
    lifecycle = dodo._sw_lifecycle
    waited = []
    monkeypatch.setattr(lifecycle, "_wait", lambda _r, t: waited.append(t))
    monkeypatch.setattr(lifecycle, "_state_value", lambda _r: "starting")
    monkeypatch.delenv("HARMONIC_SW_CONNECT_TIMEOUT", raising=False)

    lifecycle.wait_until_ready()

    budget = lifecycle._connect_timeout()
    assert waited and waited[0] < budget, (waited, budget)
    # Still has to clear the ~110 s the second force_recover needed, measured.
    assert waited[0] >= 200.0, waited


def test_a_state_probe_failure_cannot_abort_the_retry_path(monkeypatch):
    """force_recover returns "error" exactly when detect_state() raised.

    Re-probing with is_connected() would re-run that same failing call and let
    the exception escape _exec_com, aborting the task instead of retrying --
    the opposite of the best-effort contract. The decision reads the returned
    state instead, so a lifecycle that is itself broken still gets its retry.
    """
    dodo = _load_dodo()
    calls = []

    def boom():
        raise RuntimeError("detect_state exploded")

    monkeypatch.setattr(dodo, "_sw_autostart_enabled", lambda: True)
    monkeypatch.setattr(dodo, "_com_retry_backoff", lambda: (0,))
    monkeypatch.setattr(
        dodo,
        "_run_subprocess",
        lambda *_a, **_kw: (calls.append("run"), 86 if len(calls) == 1 else 0)[1],
    )
    monkeypatch.setattr(
        dodo._sw_lifecycle,
        "force_recover",
        lambda: (calls.append("recover"), "error")[1],
    )
    monkeypatch.setattr(dodo._sw_lifecycle, "is_connected", boom)
    monkeypatch.setattr(
        dodo._sw_lifecycle,
        "wait_until_ready",
        lambda: (calls.append("wait"), "error")[1],
    )

    dodo._exec_com(["x"], "drawing:thing")  # must not raise

    assert calls == ["run", "recover", "wait", "run"], calls


def test_abandoning_the_grace_is_recorded_on_the_span(monkeypatch):
    """Giving up on the wait is a decision inside sw.wait_ready.

    The retry that follows an abandoned grace will probably fail, so the trace
    has to show WHEN the wait was given up on; a span that merely ran its
    full length looks identical to one that waited successfully.
    """
    dodo = _load_dodo()
    lifecycle = dodo._sw_lifecycle
    events = []

    def blow_up(_r, _t):
        raise RuntimeError("connector never answered")

    monkeypatch.setattr(lifecycle, "_wait", blow_up)
    monkeypatch.setattr(lifecycle, "_state_value", lambda _r: "starting")
    monkeypatch.setattr(
        lifecycle._telemetry,
        "event",
        lambda name, **kw: events.append((name, kw)),
    )

    assert lifecycle.wait_until_ready() == "starting"  # never raises

    assert [n for n, _ in events] == ["sw.grace_abandoned"], events
    assert events[0][1]["grace_s"] > 0


def test_modal_dialog_exit_code_is_a_solidworks_failure():
    # exit 88 (_watchdog.EXIT_MODAL_DIALOG) must take the kill + relaunch + retry
    # path like a crash, not raise as an ordinary gate failure.
    dodo = _load_dodo()
    assert {86, 87, 88} <= set(dodo._WATCHDOG_EXIT_CODES)


def test_sw_preflight_restarts_only_past_the_commit_budget(monkeypatch):
    dodo = _load_dodo()
    calls: list[str] = []
    monkeypatch.setattr(
        dodo._sw_lifecycle,
        "force_recover",
        lambda: calls.append("recover") or "connected",
    )
    monkeypatch.setattr(
        dodo._sw_lifecycle,
        "wait_until_ready",
        lambda: calls.append("wait") or "connected",
    )
    monkeypatch.setenv("HARMONIC_SW_MAX_COMMIT_GB", "40")

    monkeypatch.setattr(dodo, "_sw_commit_gb", lambda: 12.5)
    dodo._sw_preflight()
    assert calls == []

    monkeypatch.setattr(dodo, "_sw_commit_gb", lambda: 66.3)  # the 2026-09-02 seat
    dodo._sw_preflight()
    assert calls == ["recover"]

    monkeypatch.setattr(
        dodo, "_sw_commit_gb", lambda: None
    )  # not running / probe glitch
    dodo._sw_preflight()
    assert calls == ["recover"]

    monkeypatch.setattr(dodo, "_sw_commit_gb", lambda: 66.3)
    monkeypatch.setenv("HARMONIC_SW_MAX_COMMIT_GB", "0")  # disabled
    dodo._sw_preflight()
    assert calls == ["recover"]


def test_sw_preflight_waits_out_a_slow_cold_start(monkeypatch):
    dodo = _load_dodo()
    calls: list[str] = []
    monkeypatch.setattr(
        dodo._sw_lifecycle,
        "force_recover",
        lambda: calls.append("recover") or "starting",
    )
    monkeypatch.setattr(
        dodo._sw_lifecycle,
        "wait_until_ready",
        lambda: calls.append("wait") or "connected",
    )
    monkeypatch.setenv("HARMONIC_SW_MAX_COMMIT_GB", "40")
    monkeypatch.setattr(dodo, "_sw_commit_gb", lambda: 66.3)
    dodo._sw_preflight()
    assert calls == ["recover", "wait"]


def test_sw_preflight_budget_rejects_non_finite_overrides(monkeypatch):
    dodo = _load_dodo()
    for raw in ("nan", "inf", "-inf", "banana"):
        monkeypatch.setenv("HARMONIC_SW_MAX_COMMIT_GB", raw)
        assert dodo._sw_max_commit_gb() == dodo._SW_MAX_COMMIT_GB_DEFAULT, raw
    monkeypatch.setenv("HARMONIC_SW_MAX_COMMIT_GB", "12.5")
    assert dodo._sw_max_commit_gb() == 12.5


def test_zombie_crash_beats_watchdog_poll_and_triggers_recovery(monkeypatch):
    """#433 P1: a zombie crash leaves registry CONNECTED stale, so is_connected()
    reads True. Folding active sldexitapp crash detection into sw_broke still
    triggers recovery + retry."""
    dodo = _load_dodo()
    calls: list[str] = []
    monkeypatch.setattr(dodo, "_sw_autostart_enabled", lambda: True)
    monkeypatch.setattr(dodo, "_com_retry_backoff", lambda: (0,))
    monkeypatch.setattr(
        dodo,
        "_run_subprocess",
        lambda *_a, **_kw: (calls.append("run"), 1 if len(calls) == 1 else 0)[1],
    )
    monkeypatch.setattr(dodo._sw_lifecycle, "is_connected", lambda: True)
    monkeypatch.setattr(dodo._sw_lifecycle, "has_active_crash", lambda *_a: True)
    monkeypatch.setattr(
        dodo._sw_lifecycle,
        "force_recover",
        lambda: (calls.append("recover"), "connected")[1],
    )

    dodo._exec_com(["x"], "drawing:thing")
    assert calls == ["run", "recover", "run"], calls


def test_retry_appends_to_crash_log_and_traces_backoff_sleep(tmp_path, monkeypatch):
    """#433 P2: retries append to the log file instead of overwriting the failed
    attempt's output, and wrap the backoff sleep in a named sw.retry_backoff span."""
    dodo = _load_dodo()
    monkeypatch.setattr(dodo, "LOGS", tmp_path)
    monkeypatch.setattr(dodo, "_sw_autostart_enabled", lambda: True)
    monkeypatch.setattr(dodo, "_com_retry_backoff", lambda: (7,))
    monkeypatch.setattr(dodo._sw_lifecycle, "is_connected", lambda: True)
    monkeypatch.setattr(dodo._sw_lifecycle, "has_active_crash", lambda *_a: False)
    monkeypatch.setattr(dodo._sw_lifecycle, "force_recover", lambda: "connected")

    slept: list[float] = []
    monkeypatch.setattr(dodo.time, "sleep", slept.append)

    spans: list[tuple[str, dict]] = []
    orig_span = dodo._telemetry.span

    @contextlib.contextmanager
    def record_span(name, **attrs):
        spans.append((name, attrs))
        with orig_span(name, **attrs) as sp:
            yield sp

    monkeypatch.setattr(dodo._telemetry, "span", record_span)

    attempt = 0

    class _FakeProc:
        def __init__(self, lines: list[str], rc: int) -> None:
            self.stdout = iter(lines)
            self._rc = rc

        def wait(self) -> int:
            return self._rc

    def fake_popen(*_a, **_kw):
        nonlocal attempt
        attempt += 1
        if attempt == 1:
            return _FakeProc(["crash output from attempt 1\n"], 86)
        return _FakeProc(["success output from attempt 2\n"], 0)

    monkeypatch.setattr(dodo.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(dodo, "_fastener_rows_env", lambda _task: None)

    dodo._exec_com(["python", "build.py"], "part:demo", log_stem="part-demo")

    log_text = (tmp_path / "part-demo.log").read_text(encoding="utf-8")
    assert "crash output from attempt 1" in log_text
    assert "<<  part:demo: exit 86" in log_text
    assert "success output from attempt 2" in log_text
    assert log_text.splitlines()[-1] == "<<  part:demo: exit 0"
    assert slept == [7]
    backoff_spans = [(n, a) for n, a in spans if n == "sw.retry_backoff"]
    assert len(backoff_spans) == 1
    assert backoff_spans[0][1]["backoff_s"] == 7
    assert backoff_spans[0][1]["exit_code"] == 86


def test_com_seat_crash_poison_survives_lock_handoff_and_allows_recovery(
    tmp_path, monkeypatch
):
    """#381: holder detects exit 86 -> poisons the seat generation before releasing
    _com_seat -> waiting worker acquiring the lock stops BEFORE COM connection ->
    recovery succeeds after clearing crash dialog + relaunching, AND also works
    when a verified healthy new SolidWorks runs beside an unrelated old dialog."""
    from solidworks_mcp.adapters import sw_recovery
    from solidworks_mcp.adapters.sw_recovery import SolidWorksState

    monkeypatch.setenv("HARMONIC_COM_LOCK", str(tmp_path / "seat.lock"))
    monkeypatch.setenv("HARMONIC_LOCAL_SEAT", "1")
    monkeypatch.setenv("HARMONIC_SW_AUTOSTART", "0")
    dodo = _load_dodo()

    # Simulated machine process state.
    state = SimpleNamespace(
        crash_pids=set(),
        sw_pids={12345},
        starts={12345: 100.0},
        sw_state=SolidWorksState.CONNECTED,
    )
    monkeypatch.setattr(sw_recovery, "crash_report_pids", lambda: set(state.crash_pids))
    monkeypatch.setattr(sw_recovery, "pids_of_image", lambda _img: set(state.sw_pids))
    monkeypatch.setattr(sw_recovery, "process_started_at", lambda pid: state.starts.get(pid))
    monkeypatch.setattr(sw_recovery, "detect_state", lambda: state.sw_state)

    # Holder runs and hits exit 86 (spawning sldexitapp 29684); poison is written
    # BEFORE _com_seat releases.
    def crash_with_29684(*_a, **_kw):
        state.crash_pids = {29684}
        state.sw_state = SolidWorksState.NOT_RUNNING
        return 86

    monkeypatch.setattr(dodo, "_run_subprocess", crash_with_29684)
    with pytest.raises(RuntimeError, match="exit 86"):
        with dodo._com_seat("drawing:dt_pinion_arbor"):
            dodo._exec_com(["python", "draw.py"], "drawing:dt_pinion_arbor")

    assert not dodo._COM_LOCK.is_locked
    assert dodo._com_poison_path().is_file()

    # Crashed sldworks exited; sldexitapp 29684 is still running.
    state.sw_pids = set()

    # Waiting worker acquires seat -> MUST fail before launching any COM subprocess!
    com_called = False

    def forbidden_com(*_a, **_kw):
        nonlocal com_called
        com_called = True
        return 0

    monkeypatch.setattr(dodo, "_run_subprocess", forbidden_com)
    with pytest.raises(RuntimeError, match=re.escape(dodo.SEAT_POISONED_MARKER)):
        with dodo._com_seat("drawing:vn_counter_spring"):
            dodo._exec_com(["python", "draw2.py"], "drawing:vn_counter_spring")

    assert not com_called
    assert not dodo._COM_LOCK.is_locked

    # Verified healthy NEW SolidWorks instance running beside the unrelated old
    # crash dialog 29684 -> waiter clears poison and proceeds cleanly!
    state.sw_pids = {55555}
    state.starts = {55555: time.time() + 10.0}
    state.sw_state = SolidWorksState.CONNECTED
    monkeypatch.setattr(dodo, "_run_subprocess", lambda *_a, **_kw: 0)
    with dodo._com_seat("drawing:vn_counter_spring"):
        dodo._exec_com(["python", "draw2.py"], "drawing:vn_counter_spring")
    assert not dodo._com_poison_path().exists()
    assert not dodo._COM_LOCK.is_locked

    # Poison again, then clear crash dialog and relaunch -> waiter proceeds!
    state.crash_pids = set()
    state.sw_pids = {55555}
    state.starts = {55555: 200.0}
    state.sw_state = SolidWorksState.CONNECTED

    def crash_with_33333(*_a, **_kw):
        state.crash_pids = {33333}
        state.sw_state = SolidWorksState.NOT_RUNNING
        return 86

    monkeypatch.setattr(dodo, "_run_subprocess", crash_with_33333)
    with pytest.raises(RuntimeError, match="exit 86"):
        with dodo._com_seat("drawing:dt_pinion_arbor"):
            dodo._exec_com(["python", "draw.py"], "drawing:dt_pinion_arbor")
    assert dodo._com_poison_path().is_file()

    state.crash_pids = set()
    state.sw_pids = {77777}
    state.starts = {77777: time.time() + 20.0}
    state.sw_state = SolidWorksState.CONNECTED
    monkeypatch.setattr(dodo, "_run_subprocess", lambda *_a, **_kw: 0)
    with dodo._com_seat("drawing:sm_summing_lever"):
        dodo._exec_com(["python", "draw3.py"], "drawing:sm_summing_lever")
    assert not dodo._com_poison_path().exists()


def test_com_seat_releases_lock_if_pre_yield_setup_raises(tmp_path, monkeypatch):
    """_com_seat must release _COM_LOCK if evaluate_seat_crash or pre-yield setup raises."""
    monkeypatch.setenv("HARMONIC_COM_LOCK", str(tmp_path / "seat.lock"))
    monkeypatch.setenv("HARMONIC_LOCAL_SEAT", "1")
    dodo = _load_dodo()

    monkeypatch.setattr(
        dodo._sw_lifecycle,
        "evaluate_seat_crash",
        lambda _p: (_ for _ in ()).throw(RuntimeError("corrupt poison")),
    )
    with pytest.raises(RuntimeError, match="corrupt poison"):
        with dodo._com_seat("part:demo"):
            pass
    assert not dodo._COM_LOCK.is_locked

    # Also verify env and holder are restored if crash_report_pids raises after setting env.
    monkeypatch.setattr(
        dodo._sw_lifecycle,
        "evaluate_seat_crash",
        lambda _p: (dodo._sw_lifecycle.SeatCrashStatus.CLEAR, None),
    )
    monkeypatch.setattr(
        dodo._sw_lifecycle,
        "crash_report_pids",
        lambda: (_ for _ in ()).throw(RuntimeError("probe boom")),
    )
    with pytest.raises(RuntimeError, match="probe boom"):
        with dodo._com_seat("part:demo"):
            pass
    assert not dodo._COM_LOCK.is_locked
    assert dodo._COM_SEAT_HELD_ENV not in os.environ
    assert dodo._sw_lifecycle.CRASH_STATE_ENV not in os.environ
    assert dodo._sw_lifecycle.BASELINE_CRASH_PIDS_ENV not in os.environ


def test_exec_com_preserves_watchdog_poison_and_filters_stale_crash_pids(
    tmp_path, monkeypatch
):
    """_exec_com must preserve a fresh watchdog poison record (including seat_pid
    and filtered crash_pids) and must never sweep unrelated stale sldexitapp PIDs
    into com-seat.crash.json when dodo writes the poison itself."""
    import json

    from solidworks_mcp.adapters import sw_recovery

    monkeypatch.setenv("HARMONIC_COM_LOCK", str(tmp_path / "seat.lock"))
    monkeypatch.setenv("HARMONIC_LOCAL_SEAT", "1")
    monkeypatch.setenv("HARMONIC_SW_AUTOSTART", "0")
    dodo = _load_dodo()

    # Unrelated older crash dialog 1111 already running before the seat is taken.
    live_crash = {1111}
    live_sw: set[int] = {12345}
    starts = {1111: 50.0, 12345: 100.0}
    monkeypatch.setattr(sw_recovery, "crash_report_pids", lambda: set(live_crash))
    monkeypatch.setattr(sw_recovery, "pids_of_image", lambda _img: set(live_sw))
    monkeypatch.setattr(sw_recovery, "process_started_at", lambda pid: starts.get(pid))

    # 1. Watchdog writes fresh poison with exact seat_pid 12345 and filtered
    #    crash_pids [29684]; sldworks exits before parent returns.
    def child_watchdog_abort(*_a, **_kw):
        live_crash.add(29684)
        live_sw.clear()
        dodo._sw_lifecycle.record_seat_crash(
            os.environ[dodo._sw_lifecycle.CRASH_STATE_ENV],
            reason="crash",
            exit_code=86,
            crash_pids=[29684],
            label="drawing:dt_pinion_arbor",
            seat_pid=12345,
            seat_started_epoch_s=100.0,
        )
        return 86

    monkeypatch.setattr(dodo, "_run_subprocess", child_watchdog_abort)
    with pytest.raises(RuntimeError, match="exit 86"):
        with dodo._com_seat("drawing:dt_pinion_arbor"):
            dodo._exec_com(["python", "draw.py"], "drawing:dt_pinion_arbor")

    data = json.loads(dodo._com_poison_path().read_text(encoding="utf-8"))
    assert data["crash_pids"] == [29684]
    assert 1111 not in data["crash_pids"]
    assert data["sw_pids"] == [12345]
    assert data["sw_started_epoch_s"] == {"12345": 100.0}

    # 2. Without a child watchdog poison record, dodo writes ONLY active crash PID
    #    29684 (never sweeping unrelated stale dialog 1111).
    dodo._com_poison_path().unlink()
    live_crash.clear()
    live_crash.add(1111)
    live_sw.add(12345)

    def zombie_crash_no_watchdog(*_a, **_kw):
        live_crash.add(29684)
        starts[29684] = 200.0
        return 1

    monkeypatch.setattr(dodo, "_run_subprocess", zombie_crash_no_watchdog)
    with pytest.raises(RuntimeError, match="exit 1"):
        with dodo._com_seat("drawing:dt_pinion_arbor"):
            dodo._exec_com(["python", "draw.py"], "drawing:dt_pinion_arbor")

    data2 = json.loads(dodo._com_poison_path().read_text(encoding="utf-8"))
    assert data2["crash_pids"] == [29684]
    assert 1111 not in data2["crash_pids"]


def test_retry_recovery_and_ensure_prune_baseline_without_adding_fresh_crash_pids(
    tmp_path, monkeypatch
):
    """Neither _exec_com retry recovery nor _sw_ensure_once may add fresh crash PIDs
    to BASELINE_CRASH_PIDS_ENV; both must prune dead/killed PIDs by intersection."""
    monkeypatch.setenv("HARMONIC_COM_LOCK", str(tmp_path / "seat.lock"))
    monkeypatch.setenv("HARMONIC_LOCAL_SEAT", "1")
    monkeypatch.setenv("HARMONIC_SW_AUTOSTART", "1")
    dodo = _load_dodo()

    # 1. Retry recovery: old baselined PID 1111 gets killed during force_recover(),
    #    and a brand-new relaunch crash spawns 9999. Next retry MUST NOT see 9999
    #    in BASELINE_CRASH_PIDS_ENV (and 1111 must be pruned).
    live_crashes = {1111}
    monkeypatch.setattr(dodo._sw_lifecycle, "crash_report_pids", lambda: set(live_crashes))
    monkeypatch.setattr(dodo._sw_lifecycle, "is_connected", lambda: False)
    monkeypatch.setattr(dodo._sw_lifecycle, "has_active_crash", lambda *_a: False)
    monkeypatch.setattr(dodo, "_com_retry_backoff", lambda: (0,))
    monkeypatch.setattr(dodo.time, "sleep", lambda _s: None)

    seen_baselines: list[str] = []

    def fake_run(*_a, **_kw):
        seen_baselines.append(os.environ.get(dodo._sw_lifecycle.BASELINE_CRASH_PIDS_ENV, ""))
        return 87 if len(seen_baselines) == 1 else 0

    def fake_force_recover():
        # Kills old 1111, then crashes during relaunch spawning 9999.
        live_crashes.clear()
        live_crashes.add(9999)
        return dodo._sw_lifecycle.CONNECTED_STATE

    monkeypatch.setattr(dodo, "_run_subprocess", fake_run)
    monkeypatch.setattr(dodo._sw_lifecycle, "force_recover", fake_force_recover)

    with dodo._com_seat("part:demo"):
        dodo._exec_com(["python", "build.py"], "part:demo")

    assert seen_baselines == ["1111", ""]

    # 2. _sw_ensure_once prunes killed baseline PIDs after successful ensure_ready().
    live_crashes.clear()
    live_crashes.add(2222)
    monkeypatch.setattr(dodo, "_SW_ENSURED", False)
    monkeypatch.setattr(dodo, "_sw_preflight", lambda: None)

    def fake_ensure_ready():
        live_crashes.clear()  # killed 2222 during recovery
        return dodo._sw_lifecycle.CONNECTED_STATE

    monkeypatch.setattr(dodo._sw_lifecycle, "ensure_ready", fake_ensure_ready)
    with dodo._com_seat("part:demo"):
        assert os.environ[dodo._sw_lifecycle.BASELINE_CRASH_PIDS_ENV] == "2222"
        dodo._sw_ensure_once()
        assert os.environ[dodo._sw_lifecycle.BASELINE_CRASH_PIDS_ENV] == ""


def test_export_cache_ships_every_file_it_certifies():
    """The export cache entry must cover the whole release-neutral inventory.

    `release-neutral.json` records a sha256 + byte count per bundle file and
    `cut_release` refuses to stage a file whose bytes moved, so any inventory
    member missing from the cache payload means a farm-run export certifies bytes
    the submitter never receives: it keeps its own older, recipe-equivalent copy,
    and the release dies at staging (v36: `alignment-pinion_isometric.png`).
    Renders are the sharp case: they are not reproducible across seats.
    """
    dodo = _load_dodo()
    sys.path.insert(0, str(REPO_ROOT / "cad" / "scripts"))
    import export_models

    parts = export_models.part_stems()
    assemblies = list(export_models.ASSEMBLY_ORDER)
    # Scene meshes come from built boxes JSONs; the per-config STLs they add live in
    # cad/out/stl, already covered by the part entries below, so an empty scene map
    # keeps this test independent of whether anything is built.
    inventory = export_models._release_inventory(parts, assemblies, {}, set(assemblies))
    covered = [p.resolve() for p in dodo._export_cache_outputs()]

    uncovered = sorted(
        destination for destination, source in inventory.items()
        if not any(
            source.resolve() == entry or entry in source.resolve().parents
            for entry in covered
        )
    )
    assert not uncovered, (
        f"{len(uncovered)} certified release file(s) are not in the export cache "
        f"payload: {uncovered[:5]}"
    )


def test_check_pytest_commands_disable_the_shared_cache():
    """Parallel offline gates must not create root-level cache temp directories."""
    dodo = _load_dodo()
    pytest_gates = {}
    for task in dodo.task_check():
        if task["actions"][0][0] is not dodo._run_stamped:
            continue
        command = task["actions"][0][1][0]
        if command[1:3] == ["-m", "pytest"]:
            pytest_gates[task["name"]] = command
    assert {"graph", "numerals", "recipe"} <= pytest_gates.keys()
    for name, command in pytest_gates.items():
        assert command[4:6] == ["-p", "no:cacheprovider"], (
            f"check:{name} shares pytest's atomic cache-directory rename"
        )


def test_check_gates_depend_on_everything_they_execute():
    """Every ``check:*`` stamp must go stale when code or config it EXECUTES
    changes, or the gate reports green without running.

    For each gate, the entry points are the ``.py`` arguments of its command
    (``verify.py`` for math/config, the pytest files otherwise). Their local
    import closure (``module_deps_of``, which follows lazy function-local
    imports too) and the config files that closure reads (``_config_deps``,
    conservative whole-config on any unclassified use) must all be declared
    ``file_dep``s. ``check:math`` missed ``build_sm_summing_assembly.py`` and
    ``sm_gooseneck_geom.py``: a gooseneck edit left the stamp green (2026-09-23),
    and only an unrelated config change later re-ran it, failing red.

    Not covered by this derivation, so still hand-listed where a gate needs
    them: modules ``module_deps_of`` excludes by design (``_buildgraph``,
    ``_telemetry``, ``_watchdog``, ``test_*`` helpers), ``dodo.py`` itself
    (outside ``cad/scripts``, loaded via ``spec_from_file_location``), other
    ``importlib``/``runpy`` loads, and data files read at run time.
    """
    dodo = _load_dodo()
    gaps: dict[str, list[str]] = {}
    all_checks = (
        *dodo.task_check(),
        dodo.task_check_features_bound(),
        *(dodo.task_machinist_review() or ()),
    )
    for task in all_checks:
        label = task.get("name") or task["basename"].removeprefix("check:")
        if task["actions"][0][0] is dodo._render_machinist_review_fitup:
            # Renders in-process and runs every time: its output, not its
            # code, keys the review it feeds (test_machinist_review_leaf).
            continue
        if task["actions"][0][0] is dodo._cached_machinist_review_action:
            # This leaf's explicit PDF/name/kind path excludes registry lookup;
            # test_machinist_review_leaf pins its complete local-import closure
            # and runtime-read rubric/exception inputs separately.
            assert set(dodo._machinist_review_file_deps(
                label.split(":", 1)[1]
            )) <= set(task["file_dep"])
            continue
        declared = {str(Path(dep).resolve()) for dep in task["file_dep"]}
        command = task["actions"][0][1][0]
        entries = [Path(arg) for arg in command if str(arg).endswith(".py")]
        assert entries, f"check:{label} runs no .py entry point: {command}"
        executed = {
            path
            for entry in entries
            for path in (
                str(entry.resolve()),
                *dodo.module_deps_of(entry),
                *dodo._config_deps(entry),
            )
        }
        missing = sorted(executed - declared)
        if missing:
            gaps[label] = [
                str(Path(path).relative_to(REPO_ROOT)) for path in missing
            ]
    assert not gaps, "check:* gates execute undeclared inputs (stale-green): " + "; ".join(
        f"check:{name} misses {len(paths)}: {', '.join(paths)}"
        for name, paths in sorted(gaps.items())
    )


def test_fastener_catalog_dep_is_narrowed_to_the_rows_each_task_reads():
    """Catalogue readers carry only their rows; pure-dimension consumers carry
    no catalogue digest, and the build subprocess is told exactly the rows read."""
    dodo = _load_dodo()
    catalog = str(dodo._FASTENER_CATALOG)
    part = dodo._part_file_deps(
        dodo.SCRIPTS_DIR / "build_ch_vn_frame_side_screw.py", "ch_vn_frame_side_screw"
    )
    drawing = dodo._drawing_file_deps("sh_vn_thumb_screw")
    assembly = dodo._recipe_files("pn_pen")
    for label, deps in (
        ("part-ch_vn_frame_side_screw", part),
        ("drawing-sh_vn_thumb_screw", drawing),
    ):
        assert catalog not in deps, label
        assert any(
            Path(dep).name == f"{label}.digest"
            and Path(dep).parent.name == ".fastener-catalog"
            for dep in deps
        ), label
    assert dodo._fastener_rows_env("part:ch_vn_frame_side_screw") == "ch-vn-frame-side-screw"
    assert dodo._fastener_rows_env("drawing:sh_vn_thumb_screw") == "sh-vn-thumb-screw"
    # The pen reads the pure SKU dimensions, not the stock builder's catalogue row.
    assert catalog not in assembly
    assert not any(Path(dep).parent.name == ".fastener-catalog" for dep in assembly)
    assert dodo._fastener_rows_env("assembly:pn_pen") is None
    assert dodo._fastener_rows_env("check:math") is None


def test_run_subprocess_hands_the_fastener_rows_to_the_build(monkeypatch):
    dodo = _load_dodo()
    seen = {}

    def fake_run(cmd, cwd, env):
        seen.update(env)
        return type("Done", (), {"returncode": 0})()

    monkeypatch.setenv("HARMONIC_FASTENER_ROWS", "inherited-must-not-leak")
    monkeypatch.setattr(dodo.subprocess, "run", fake_run)
    assert dodo._run_subprocess(["x"], "part:ch_vn_frame_side_screw") == 0
    assert seen["HARMONIC_FASTENER_ROWS"] == "ch-vn-frame-side-screw"
    seen.clear()
    assert dodo._run_subprocess(["x"], "check:math") == 0
    assert "HARMONIC_FASTENER_ROWS" not in seen
    seen.clear()
    assert dodo._run_subprocess(["x"], "package:features") == 0
    assert "HARMONIC_FASTENER_ROWS" not in seen



def test_fit_config_dependencies_expand_conservatively(tmp_path):
    dodo = _load_dodo()
    script = tmp_path / "fit_probe.py"
    script.write_text("import _config\nvalue = _config.fit('gear_mesh', 'backlash_mm')\n")
    assert dodo._config_deps(script) == [
        str((dodo.CONFIG_DIR / "tolerances" / "gear_mesh.yaml").resolve())
    ]
    script = tmp_path / "dynamic_fit_probe.py"
    script.write_text("import _config\nreader = _config.fit\nvalue = reader(group)\n")
    assert set(dodo._config_deps(script)) == set(dodo.tolerance_family_files())
    assert str((dodo.CONFIG_DIR / "tolerances" / "_base.yaml").resolve()) in dodo._config_deps(script)


def _assembly_subprocess_envs(dodo, monkeypatch, tmp_path, stem, *, mode):
    """Drive a local ``build_or_refresh(stem)`` miss through ``mode`` ("full" with
    one injected post-assembly hook, or "refresh") and return ``(label, env)`` for
    every subprocess it launched."""
    launched = []

    class FakePopen:
        def __init__(self, cmd, cwd, env, **_kw):
            launched.append((cmd, env))
            self.stdout = iter(())

        def wait(self):
            return 0

    @contextlib.contextmanager
    def free_seat(label):
        yield 0.0

    target = tmp_path / f"{stem}.SLDASM"
    ledger = tmp_path / f".{stem}.inputs.json"
    # Prime the task's rows from the real recipe, then stub the recipe so the
    # injected hook (no such file) is never read.
    dodo._fastener_rows_env(f"assembly:{stem}")
    deps = dodo._recipe_files(stem)
    if mode == "refresh":
        # Built from exactly the current recipe: only a reference could differ.
        target.write_bytes(b"asm")
        dodo._write_input_ledger(ledger, dodo._ledger_inputs(deps))
    monkeypatch.setattr(dodo, "_recipe_files", lambda _stem: deps)
    monkeypatch.setattr(dodo, "_assembly_file_deps", lambda _stem: deps)
    monkeypatch.setattr(dodo, "LOGS", tmp_path / "logs")
    monkeypatch.setattr(dodo, "POST_ASSEMBLY", {stem: ("hook_probe.py",)})
    monkeypatch.setattr(dodo, "_cache_key", lambda _deps, _label: "k" * 64)
    monkeypatch.setattr(dodo._cache, "restore", lambda *_a: False)
    monkeypatch.setattr(dodo._cache, "store", lambda *_a, **_kw: "stored")
    monkeypatch.setattr(dodo._cache, "writable", lambda: True)
    monkeypatch.setattr(
        dodo, "_soundness_stamp", lambda _stem: str(tmp_path / "soundness.ok")
    )
    monkeypatch.setattr(dodo, "_soundness_file_deps", lambda _stem: [])
    monkeypatch.setattr(dodo._farm, "enabled", lambda: False)
    monkeypatch.setattr(dodo, "_com_seat", free_seat)
    monkeypatch.setattr(dodo, "_reprobe_under_seat", lambda *_a: False)
    monkeypatch.setattr(dodo, "_sw_ensure_once", lambda: None)
    monkeypatch.setattr(dodo, "_sw_autostart_enabled", lambda: False)
    monkeypatch.setattr(dodo, "_input_ledger", lambda _stem: ledger)
    monkeypatch.setattr(dodo, "_assembly_cache_outputs", lambda _stem: [])
    monkeypatch.setattr(dodo, "_stamp_assembly_execution", lambda _stem: None)
    monkeypatch.setattr(dodo.subprocess, "Popen", FakePopen)
    monkeypatch.setenv("HARMONIC_FASTENER_ROWS", "inherited-must-not-leak")

    dodo.build_or_refresh(stem, [], [], [str(target)])

    return [(Path(cmd[1]).name, env) for cmd, env in launched]


@pytest.mark.parametrize("mode", ["full", "refresh"])
def test_every_assembly_subprocess_is_guarded_by_its_rows(monkeypatch, tmp_path, mode):
    """Codex on #868: the FULL/REFRESH/hook subprocesses carry display labels, so
    keying the guard on the label dropped it for every assembly build. The guard
    is keyed on the doit task instead, whatever the display label says."""
    dodo = _load_dodo()
    # Exercise a narrowed assembly's guard plumbing; the row is a stand-in.
    monkeypatch.setitem(
        dodo._FASTENER_ROWS, "assembly:ms_measuring_stick", frozenset({"pn-vn-pen-set-screw"})
    )
    launched = _assembly_subprocess_envs(
        dodo, monkeypatch, tmp_path, "ms_measuring_stick", mode=mode
    )

    scripts = [name for name, _env in launched]
    # The in-leaf soundness battery follows every seat build of the leaf.
    if mode == "full":
        assert scripts == ["build_ms_measuring_stick_assembly.py", "hook_probe.py", "verify.py"]
    else:
        assert scripts == ["refresh_assembly.py", "verify.py"]
    for name, env in launched[:-1]:
        assert env.get("HARMONIC_FASTENER_ROWS") == "pn-vn-pen-set-screw", name


@pytest.mark.parametrize(
    "case", ["proved", "failed", "key_moved", "published", "forced", "read_only"]
)
def test_in_leaf_soundness_publishes_only_a_proof_of_the_saved_bytes(
    monkeypatch, tmp_path, case
):
    """A published soundness stamp is restored fleet-wide in place of the gate,
    so the in-leaf proof may store it only after the battery passed on bytes
    whose soundness key is still the one it proved."""
    dodo = _load_dodo()
    stem, label = "ms_measuring_stick", "verify_soundness:ms_measuring_stick"
    stamp = tmp_path / "verify-soundness-ms-measuring-stick.ok"
    keys = iter(["k1", "k2" if case == "key_moved" else "k1"])
    ran, stored = [], []

    def exec_com(_cmd, task_label, **_kw):
        ran.append(task_label)
        if case == "failed":
            raise RuntimeError("GATE FAILED")

    monkeypatch.setattr(dodo, "_soundness_stamp", lambda _stem: str(stamp))
    monkeypatch.setattr(dodo, "_soundness_file_deps", lambda _stem: [])
    monkeypatch.setattr(dodo, "_cache_key", lambda _deps, _label: next(keys))
    monkeypatch.setattr(dodo._cache, "writable", lambda: case != "read_only")
    monkeypatch.setattr(
        dodo._cache, "forced_refresh", lambda _label: {} if case == "forced" else None
    )
    monkeypatch.setattr(
        dodo, "_probe_cache", lambda *_a: "hit" if case == "published" else "miss"
    )
    monkeypatch.setattr(dodo, "_exec_com", exec_com)
    monkeypatch.setattr(dodo, "_sw_ensure_once", lambda: None)
    monkeypatch.setattr(dodo, "_store_outputs", lambda *args: stored.append(args))

    proved = dodo._prove_soundness_in_leaf(stem)
    if proved is not None:
        dodo._publish_soundness(stem, proved)

    assert ran == ([label] if case in ("proved", "failed", "key_moved") else [])
    if case == "proved":
        assert stored == [(label, "k1", [stamp])]
        assert stamp.read_text(encoding="utf-8") == f"{label}\n"
    else:
        assert stored == [] and not stamp.exists()


@pytest.mark.parametrize(
    "label",
    [
        "FULL build channel (target missing)",
        "REFRESH channel",
        "hook hook_probe.py",
        "check math",
        "release documents part:ch_vn_frame_side_screw",
        "part:no_such_part",
        "assembly:no_such_assembly",
        "drawing:no_such_drawing",
        "",
    ],
)
def test_fastener_rows_refuse_a_label_that_names_no_task(label):
    """Silently mapping a display label to "no rows" is what dropped the guard; a
    label that is not a task (or names a task that does not exist) fails loud."""
    dodo = _load_dodo()
    with pytest.raises(ValueError):
        dodo._fastener_rows_env(label)


def test_fastener_rows_leave_unnarrowed_tasks_unguarded():
    dodo = _load_dodo()
    assert dodo._fastener_rows_env("check:math") is None
    assert dodo._fastener_rows_env("release") is None
    assert dodo._fastener_rows_env("verify:kinematics") is None


def test_every_subprocess_launch_names_a_task_the_guard_can_map():
    """Every task action that launches a subprocess under a display label passes
    its doit task, so none can reach the guard's refusal at run time."""
    dodo = _load_dodo()
    for task in (*dodo.task_check(), dodo.task_check_features_bound()):
        for action, args in task["actions"]:
            if action is dodo._run_stamped:
                dodo._fastener_rows_env(args[3])  # raises on an unmappable task


def test_every_python_action_passes_doits_argument_rules():
    """doit refuses, at run time, a python action whose callable declares one of
    its reserved names (``task``, ``targets``, ``dependencies``, ``changed``) with a
    default.  ``gallery`` passed ``_run`` straight through after ``_run`` gained a
    keyword-only ``task=None``, and the break surfaced only inside ``release``,
    the one command that runs ``gallery`` (v37, 2026-09-27).  Prepare every
    action's arguments through doit's own code to check the whole graph offline,
    covering tasks a normal build skips."""
    from doit.action import PythonAction
    from doit.loader import load_tasks

    dodo = _load_dodo()
    tasks = load_tasks(dict(vars(dodo)), allow_delayed=True)
    assert any(task.name == "gallery" for task in tasks)
    refused = []
    for task in tasks:
        # doit fills these just before it executes a task.
        task.init_options()
        task.dep_changed = []
        for action in task.actions:
            if not isinstance(action, PythonAction):
                continue
            action.task = task
            try:
                action._prepare_kwargs()
            except Exception as problem:  # doit raises InvalidTask
                refused.append(f"{task.name}: {problem}")
    assert not refused, "\n".join(refused)



@pytest.fixture
def isolated_export_keys(tmp_path, monkeypatch):
    """Use discovered export dependencies, but mutate only their isolated copies."""
    import export_models

    dodo = _load_dodo()
    monkeypatch.setattr(dodo, "_cad_identity_deps", lambda: [])
    deps = dodo._export_requirement_deps()
    root = tmp_path / "repo"
    copied = []
    for source in deps:
        original = Path(source)
        destination = root / original.relative_to(REPO_ROOT)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(original.read_bytes())
        copied.append(str(destination))
    monkeypatch.setattr(dodo._cache, "REPO_ROOT", root)
    monkeypatch.setattr(dodo, "_export_requirement_deps", lambda: copied)
    bundles = []
    for source in dodo._feature_bundle_outputs():
        destination = root / source.relative_to(REPO_ROOT)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b"produced feature bundle input\n")
        bundles.append(destination)
    monkeypatch.setattr(dodo, "_feature_bundle_outputs", lambda: bundles)
    monkeypatch.setattr(export_models, "_import_dodo", lambda: dodo)
    monkeypatch.setattr(export_models, "__file__", str(root / "cad/scripts/export_models.py"))

    def snapshot():
        return (
            dodo._cache_key(dodo._export_file_deps(), "export"),
            export_models._exporter_digest(),
        )

    return root, snapshot


@pytest.mark.parametrize(
    "source",
    [
        "export_features.py", "features_bound.py", "_export_feature_faces.py",
        "_gtol_face_read.py", "_gtol_face.py",
    ],
)
def test_export_runtime_inputs_invalidate_outer_key_and_internal_ledger(
    isolated_export_keys, source,
):
    root, snapshot = isolated_export_keys
    before = snapshot()
    member = root / "cad/scripts" / source
    with member.open("a", encoding="utf-8") as stream:
        stream.write("\nFEATURE_EXPORT_INPUT_REVISION = 2\n")

    after = snapshot()

    assert after[0] != before[0], source
    assert after[1] != before[1], source


@pytest.mark.parametrize("member", ["ch-rocker-arm.faces.json", "ch-rocker-arm.STEP"])
def test_produced_bundle_edits_rekey_full_export_without_invalidating_native_ledger(
    isolated_export_keys, member,
):
    root, snapshot = isolated_export_keys
    before = snapshot()
    source = root / "cad/out/features/ch_rocker_arm" / member
    source.write_bytes(source.read_bytes() + b"bundle revision\n")
    after = snapshot()
    assert after[0] != before[0]
    assert after[1] == before[1]


@pytest.mark.parametrize("source", [
    "draw_ch_rocker_arm.py",
    "_drawing_layout_audit.py", "_pdf_ink.py",
])
def test_draw_source_edits_do_not_rekey_full_export_before_producing_bundles(
    isolated_export_keys, source,
):
    root, snapshot = isolated_export_keys
    member = root / "cad/scripts" / source
    assert not member.exists(), "full export must not fold drawing/declaration closures"
    member.write_bytes(b"DRAWING_REVISION = 1\n")
    before = snapshot()
    member.write_bytes(b"DRAWING_REVISION = 2\n")
    assert snapshot() == before


def test_feature_cache_and_status_share_the_parsed_yaml_key(tmp_path, monkeypatch):
    dodo = _load_dodo()
    source = tmp_path / "drawing.yaml"
    source.write_text("diameter: 6.5\n", encoding="utf-8")
    deps = [str(source)]
    label = "package:features:ch_rocker_arm"
    probes = []
    messages = []
    monkeypatch.setattr(dodo, "_cache_rows", lambda: [(label, deps)])
    monkeypatch.setattr(dodo._cache, "probe", lambda key: (probes.append(key), False)[1])
    monkeypatch.setattr(dodo._cache, "last_stored_key", lambda _label: None)
    for level in ("info", "warn", "success", "debug"):
        monkeypatch.setattr(dodo._telemetry, level, messages.append)

    before = dodo._cache_key(deps, label)
    dodo._cache_status([label])
    source.write_text("# Authored value unchanged.\ndiameter: 6.500\n", encoding="utf-8")
    unchanged = dodo._cache_key(deps, label)
    dodo._cache_status([label])
    source.write_text("diameter: 6.6\n", encoding="utf-8")
    changed = dodo._cache_key(deps, label)
    dodo._cache_status([label])

    assert unchanged == before
    assert changed != before
    assert probes == [before, unchanged, changed]
    assert f"MISS {before[:12]}  {label}" in messages
    assert f"MISS {changed[:12]}  {label}" in messages


def test_cache_status_flags_missing_execution_tokens_as_provisional(tmp_path, monkeypatch):
    """#935: keys computed over unmaterialized .execution token deps are marked
    PROVISIONAL(missing <path>) and counted in the summary."""
    dodo = _load_dodo()
    src = tmp_path / "draw_probe.py"
    src.write_text("X = 1\n", encoding="utf-8")
    missing_token = tmp_path / ".probe-part.execution"
    present_token = tmp_path / ".ready-part.execution"
    present_token.write_text("done\n", encoding="utf-8")

    rows = [
        ("drawing:probe_part", [str(src), str(missing_token)]),
        ("drawing:ready_part", [str(src), str(present_token)]),
    ]
    messages: list[str] = []
    monkeypatch.setattr(dodo, "_cache_rows", lambda: rows)
    monkeypatch.setattr(dodo._cache, "probe", lambda _key: False)
    monkeypatch.setattr(dodo._cache, "last_stored_key", lambda _label: None)
    for level in ("info", "warn", "success", "debug"):
        monkeypatch.setattr(dodo._telemetry, level, messages.append)

    dodo._cache_status([])

    probe_lines = [m for m in messages if "drawing:probe_part" in m]
    assert len(probe_lines) == 1
    assert "PROVISIONAL(missing " in probe_lines[0]
    assert ".probe-part.execution)" in probe_lines[0]

    ready_lines = [m for m in messages if "drawing:ready_part" in m]
    assert len(ready_lines) == 1
    assert "PROVISIONAL" not in ready_lines[0]

    assert "[cache_status] 0 hit / 2 miss / 0 unknown / 1 provisional" in messages


def test_every_pytest_check_task_records_test_shard_in_uptodate(monkeypatch):
    """#4274 (#4261 P3): conftest.py applies HARMONIC_TEST_SHARD to every pytest
    session, so every pytest-backed check:* gate must record test_shard in its
    single config_changed() uptodate entry."""
    from doit.tools import config_changed

    dodo = _load_dodo()
    monkeypatch.delenv("HARMONIC_TEST_SHARD", raising=False)
    unsharded = {name: dodo._check_task(name) for name in ("graph", "recipe", "math")}
    monkeypatch.setenv("HARMONIC_TEST_SHARD", "1/2")
    sharded = {name: dodo._check_task(name) for name in ("graph", "recipe", "math")}

    for name in ("graph", "recipe"):
        u_cfg = [u for u in unsharded[name]["uptodate"] if isinstance(u, config_changed)]
        s_cfg = [u for u in sharded[name]["uptodate"] if isinstance(u, config_changed)]
        assert len(u_cfg) == 1 and len(s_cfg) == 1
        assert u_cfg[0].config["test_shard"] == ""
        assert s_cfg[0].config["test_shard"] == "1/2"
        assert u_cfg[0]._calc_digest() != s_cfg[0]._calc_digest()

    assert not [u for u in unsharded["math"]["uptodate"] if isinstance(u, config_changed)]
    assert not [u for u in sharded["math"]["uptodate"] if isinstance(u, config_changed)]


@pytest.fixture
def synthetic_prechips_task(tmp_path, monkeypatch):
    import _process_plans
    import export_features

    dodo = _load_dodo()
    stem = "ch_rocker_arm"
    root = tmp_path / "process"
    source = root / stem / "plan.toml"
    source.parent.mkdir(parents=True)
    source.write_text('features = "unused"\n')
    # Setup diagrams the plan embeds live beside it and are task inputs too.
    diagram = root / stem / "diagrams" / "setup.svg"
    diagram.parent.mkdir()
    diagram.write_text("<svg/>\n")
    shop = root / "shop" / "common.toml"
    shop.parent.mkdir()
    shop.write_text("version = 1\n")
    monkeypatch.setattr(_process_plans, "PROCESS_ROOT", root)
    monkeypatch.setattr(_process_plans, "SHOP_DIR", shop.parent)
    monkeypatch.setattr(_process_plans, "TRAVELER_STEMS", (stem,))
    return dodo, _process_plans, export_features, stem, source, diagram, shop


def test_prechips_task_shape_and_complete_dependency_closure(synthetic_prechips_task):
    dodo, plans, exporter, stem, source, diagram, shop = synthetic_prechips_task
    unrelated = plans.plan_path("synthetic_other_part")
    unrelated.parent.mkdir(parents=True)
    unrelated.write_text('features = "other"\n')
    # A compiled cam.py, as importing the recipe leaves it mid-run, is no
    # input: it appearing between two loads changed the task (#3313's gates).
    compiled = source.parent / "__pycache__" / "cam.cpython-314.pyc"
    compiled.parent.mkdir()
    compiled.write_bytes(b"\0")
    stray_pyc = source.parent / "cam.pyc"
    stray_pyc.write_bytes(b"\0")
    task = next(dodo.task_prechips())
    assert task["name"] == stem
    assert task["task_dep"] == [f"package:manifest:{stem}"]
    deps = set(task["file_dep"])
    manifest, step = exporter.bundle_paths(stem, dodo.CAD_OUT)
    expected = {
        str(path.resolve()) for path in (
            source, diagram, shop, manifest,
            dodo.SCRIPTS_DIR / "prechips_traveler.py",
            dodo.SCRIPTS_DIR / "_process_plans.py",
            # The drill-entry gate and its declarations.
            dodo.SCRIPTS_DIR / "drill_entry.py",
            dodo.REPO_ROOT / "cad" / "config" / "drill-entry.toml",
        )
    }
    assert expected <= deps
    # prechips is not locked (#2502): the lock is no traveler input.
    assert str((dodo.REPO_ROOT / "uv.lock").resolve()) not in deps
    assert str(unrelated.resolve()) not in deps
    assert str(compiled.resolve()) not in deps
    assert str(stray_pyc.resolve()) not in deps
    assert str(step.resolve()) not in deps
    stamp = str(dodo.REPORTS / f"prechips-{stem}.ok")
    assert task["targets"] == [
        stamp, *(str(path) for path in plans.traveler_outputs(stem, dodo.CAD_OUT)),
    ]
    assert [Path(target).name for target in task["targets"][1:]] == [
        "traveler.html", "traveler-hobby.html", "ch-rocker-arm-traveler.pdf",
    ]
    assert task["targets"] == dodo._canonical_targets(f"prechips:{stem}")
    # The generator is the latest PyPI release, so a request always runs it.
    assert task["uptodate"] == [False]
    clear, (action, args) = task["actions"]
    assert clear == (Path.unlink, [Path(stamp)], {"missing_ok": True})
    assert action is dodo._run_stamped
    assert args[1:] == [f"prechips:{stem}", stamp, f"prechips:{stem}"]
    assert args[0] == [
        dodo.sys.executable, str(dodo.SCRIPTS_DIR / "prechips_traveler.py"),
        stem, "--out", str(dodo.CAD_OUT),
    ]


def test_prechips_standing_task_renders_the_shop_page_from_every_shop_file(
    synthetic_prechips_task,
):
    import prechips_traveler

    dodo, _, _, stem, source, _, shop = synthetic_prechips_task
    second = shop.parent / "notes.toml"
    second.write_text("[notes.burrs]\n")
    *travelers, task = dodo.task_prechips()
    assert [t["name"] for t in travelers] == [stem]
    assert task["name"] == "standing"
    assert dodo._canonical_subtask_names("prechips") == [stem, "standing"]
    deps = set(task["file_dep"])
    assert {str(shop.resolve()), str(second.resolve())} <= deps
    assert str((dodo.SCRIPTS_DIR / "prechips_traveler.py").resolve()) in deps
    # The page is the shop's, not any plan's.
    assert str(source.resolve()) not in deps
    assert "task_dep" not in task
    stamp = str(dodo.REPORTS / "prechips-standing.ok")
    html, pdf = prechips_traveler.standing_paths(dodo.CAD_OUT)
    assert task["targets"] == [stamp, str(html), str(pdf)]
    assert task["targets"] == dodo._canonical_targets("prechips:standing")
    assert [Path(target).name for target in task["targets"][1:]] == [
        "shop-standing-instructions.html", "shop-standing-instructions.pdf",
    ]
    assert task["uptodate"] == [False]
    clear, (action, args) = task["actions"]
    assert clear == (Path.unlink, [Path(stamp)], {"missing_ok": True})
    assert action is dodo._run_stamped
    assert args[1:] == ["prechips:standing", stamp, "prechips:standing"]
    assert args[0] == [
        dodo.sys.executable, str(dodo.SCRIPTS_DIR / "prechips_traveler.py"),
        "--standing", "--out", str(dodo.CAD_OUT),
    ]
    assert dodo._canonical_subtask_definition("prechips", "standing")["targets"] == task["targets"]
    assert dodo._stage_name("prechips:standing") == "prechips-traveler"


def test_build_and_release_render_every_traveler_build_bare_none(synthetic_prechips_task):
    """``build`` renders each enrolled traveler beside the drawing PDFs and
    ``release`` ships its hobby PDF (owner rulings 2026-11-14), so both reach
    every ``prechips`` task; ``build_bare`` reaches none through an explicit,
    setup or file-implied edge."""
    from doit.loader import load_tasks

    dodo, _, _, stem, _, _, _ = synthetic_prechips_task
    tasks = {task.name: task for task in load_tasks(dict(vars(dodo)), allow_delayed=True)}
    owners = {target: task.name for task in tasks.values() for target in task.targets}

    def closure(root: str) -> set[str]:
        seen, todo = set(), [root]
        while todo:
            name = todo.pop()
            if name in seen:
                continue
            seen.add(name)
            task = tasks[name]
            todo.extend(task.task_dep)
            todo.extend(task.setup_tasks)
            todo.extend(owners[path] for path in task.file_dep if path in owners)
        return seen

    assert not any(name.startswith("prechips") for name in closure("build_bare"))
    for root in ("build", "release"):
        assert f"prechips:{stem}" in closure(root), root
        assert "prechips:standing" in closure(root), root
    assert dodo._stage_name(f"prechips:{stem}") == "prechips-traveler"
    assert not any(name.startswith("traveler_") for name in dodo._CHECK_NAMES)
    assert not any(task["name"].startswith("traveler_") for task in dodo.task_check())


@pytest.mark.parametrize("consumer", ["traveler", "export"])
def test_feature_failure_blocks_full_export_but_not_another_traveler(
    synthetic_prechips_task, consumer,
):
    from doit.control import TaskControl
    from doit.loader import load_tasks

    dodo, _, exporter, stem, _, _, _ = synthetic_prechips_task
    failing = next(part for part in exporter.SUPPORTED_PARTS if part != stem)
    selected = f"prechips:{stem}" if consumer == "traveler" else "export"
    control = TaskControl(load_tasks(dict(vars(dodo)), allow_delayed=True))
    control.process([selected])
    dispatcher = control.task_dispatcher()
    scheduled = {}
    processed = None
    while True:
        try:
            node = dispatcher.generator.send(processed)
        except StopIteration:
            break
        assert not isinstance(node, str), "all dispatched tasks receive a completion"
        # No task action executes: model one failed feature leaf in doit's real
        # scheduler, and propagate its failure through consumer dependency nodes.
        node.run_status = (
            "failure" if node.task.name == f"package:features:{failing}" or node.bad_deps
            else "done"
        )
        scheduled[node.task.name] = node.run_status
        processed = node
    feature_leaves = {
        name for name in scheduled if name.startswith("package:features:")
    }
    if consumer == "traveler":
        assert feature_leaves == {f"package:features:{stem}"}
        assert scheduled[selected] == "done"
    else:
        assert feature_leaves == {
            f"package:features:{part}" for part in exporter.SUPPORTED_PARTS
        }
        assert scheduled[selected] == "failure"


def test_prechips_failed_action_never_writes_stamp(tmp_path, monkeypatch):
    dodo = _load_dodo()
    stamp = tmp_path / "prechips-synthetic.ok"
    def fail(*args, **kwargs):
        raise RuntimeError("synthetic strict traveler exit 2")
    monkeypatch.setattr(dodo, "_run", fail)
    with pytest.raises(RuntimeError, match="exit 2"):
        dodo._run_stamped(["synthetic-only"], "traveler", str(stamp), "prechips:ch_rocker_arm")
    assert not stamp.exists()


def test_recipe_enrolls_strict_traveler_tests():
    dodo = _load_dodo()
    recipe = next(task for task in dodo.task_check() if task["name"] == "recipe")
    deps = {Path(path).name for path in recipe["file_dep"]}
    assert "test_prechips_traveler.py" in deps
    assert not {"test_process_plans.py", "test_process_shop.py"} & deps
    command = " ".join(str(arg) for _, args in recipe["actions"] for arg in args[0])
    assert "test_prechips_traveler.py" in command
    assert "test_process_plans.py" not in command
    assert "test_process_shop.py" not in command
    shop = sorted((dodo.REPO_ROOT / "cad" / "process" / "shop").glob("*.toml"))
    equipment = sorted(
        (dodo.REPO_ROOT / "cad" / "config" / "shop-equipment").glob("*.*")
    )
    assert shop and equipment
    for path in (*shop, *equipment):
        assert str(path.resolve()) in recipe["file_dep"], path


@pytest.fixture
def isolated_feature_keys(isolated_assembly_helper_keys, monkeypatch):
    """Use real leaf/manifest/native recipes and keys, mutating only isolated source bytes."""
    import export_features

    dodo, root, native_snapshot = isolated_assembly_helper_keys
    sources = {
        stem: dodo._feature_requirement_deps(stem)
        for stem in export_features.SUPPORTED_PARTS
    }
    exporters = {
        stem: dodo._feature_exporter_deps(stem)
        for stem in export_features.SUPPORTED_PARTS
    }
    copied_sources = {}
    for source in {path for paths in (*sources.values(), *exporters.values()) for path in paths}:
        original = Path(source).resolve()
        copied = root / original.relative_to(REPO_ROOT)
        assert copied.resolve().is_relative_to(root.resolve())
        copied.parent.mkdir(parents=True, exist_ok=True)
        copied.write_bytes(original.read_bytes())
        copied_sources[source] = str(copied)
    monkeypatch.setattr(
        dodo, "_feature_requirement_deps",
        lambda stem: [copied_sources[path] for path in sources[stem]],
    )
    monkeypatch.setattr(
        dodo, "_feature_exporter_deps",
        lambda stem: [copied_sources[path] for path in exporters[stem]],
    )
    release_version = root / dodo.RELEASE_VERSION_FILE.relative_to(REPO_ROOT)
    release_version.parent.mkdir(parents=True, exist_ok=True)
    release_version.write_bytes(dodo.RELEASE_VERSION_FILE.read_bytes())
    monkeypatch.setattr(dodo, "RELEASE_VERSION_FILE", release_version)
    provenance = root / dodo.FEATURE_PROVENANCE_PY.relative_to(REPO_ROOT)
    provenance.parent.mkdir(parents=True, exist_ok=True)
    provenance.write_bytes(dodo.FEATURE_PROVENANCE_PY.read_bytes())
    monkeypatch.setattr(dodo, "FEATURE_PROVENANCE_PY", provenance)
    # The labelled STEPs and inventories a manifest binds (CAD_OUT is already
    # isolated under root): produced bytes.
    for stem in export_features.SUPPORTED_PARTS:
        for path in dodo._feature_export_outputs(stem):
            assert path.is_relative_to(root.resolve()), path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"produced labelled STEP or inventory\n")

    def snapshot(*, native=True):
        """Every key group, or with ``native=False`` only ``features`` (the COM
        leaves) and ``manifests`` (the seat-free binders).

        Feature-only callers skip regenerating every part and assembly key, but
        still start from an empty artefact-digest memo exactly as a full
        snapshot does, so an edit made since the last call is always re-read.
        """
        if native:
            result = native_snapshot()
        else:
            dodo._ARTEFACT_DIGEST_MEMO.clear()
            result = {}
        for group, prefix in (("features", "features:"), ("manifests", "manifest:")):
            tasks = {
                task["name"].removeprefix(prefix): task
                for task in dodo.task_package()
                if task["name"].startswith(prefix)
            }
            for stem, task in tasks.items():
                assert all(
                    Path(path).resolve().is_relative_to(root.resolve())
                    for path in task["file_dep"]
                ), stem
            result[group] = {
                stem: dodo._cache_key(task["file_dep"], f"package:{prefix}{stem}")
                for stem, task in tasks.items()
            }
        return result

    return dodo, root, snapshot


def test_one_draw_edit_rekeys_only_its_manifest_not_any_com_leaf(
    isolated_feature_keys,
):
    dodo, root, snapshot = isolated_feature_keys
    before = snapshot()
    source = root / "cad/scripts/draw_ch_rocker_arm.py"
    assert source.is_file()
    source.write_bytes(source.read_bytes() + b"\nFEATURE_RECIPE_REVISION = 2\n")
    after = snapshot()
    changed = {
        stem for stem in before["manifests"]
        if before["manifests"][stem] != after["manifests"][stem]
    }
    assert changed == {"ch_rocker_arm"}
    # A new or changed declaration binds offline: no labelled-STEP leaf re-keys.
    for group in ("features", "recipes", "assemblies", "part_recipes", "parts"):
        assert after[group] == before[group], group
    assert all(
        str(source) not in dodo._part_file_deps(script, script.stem.removeprefix("build_"))
        for script in dodo.part_scripts()
    )


@pytest.mark.parametrize(
    "member",
    [
        "cad/scripts/export_models.py", "cad/scripts/_export_feature_faces.py",
        "cad/scripts/_feature_requirements.py", "cad/config/release.yaml",
        "cad/scripts/solidworks_mcp/adapters/solidworks/features.py",
        "cad/config/parts/ch-rocker-arm.yaml",
        "cad/config/title_block.yaml",
        "cad/out/sldprt/.ch-rocker-arm.execution",
    ],
)
def test_features_keys_fold_each_real_shared_or_own_input(isolated_feature_keys, member):
    dodo, root, snapshot = isolated_feature_keys
    before = snapshot(native=False)
    source = root / member
    assert source.is_file(), member
    if source.suffix == ".yaml":
        source.write_bytes(source.read_bytes() + b"\nfeature_recipe_revision: 2\n")
    elif source.suffix == ".py":
        source.write_bytes(source.read_bytes() + b"\nFEATURE_RECIPE_REVISION = 2\n")
    else:
        source.write_bytes(b"b" * 64 + b"\n")
    after = snapshot(native=False)
    scripts = {script.stem.removeprefix("build_"): script for script in dodo.part_scripts()}

    def native(stem):
        # A COM leaf's native identity is its part's recipe key, so an input
        # of that part's build re-keys the leaf through its .SLDPRT.
        return dodo._part_file_deps(scripts[stem], stem)

    for group, deps in (
        ("features", lambda stem: [*dodo._feature_export_file_deps(stem), *native(stem)]),
        ("manifests", dodo._feature_manifest_file_deps),
    ):
        expected = {stem for stem in before[group] if str(source.resolve()) in deps(stem)}
        assert {stem for stem in before[group] if before[group][stem] != after[group][stem]} == expected, group
    assert "ch_rocker_arm" in {
        stem for group in ("features", "manifests") for stem in before[group]
        if before[group][stem] != after[group][stem]
    }, member


@pytest.mark.parametrize(
    "member",
    ["cad/config/parts/fr-nameplate.yaml", "cad/config/assemblies/pd-paper-drive.yaml"],
)
def test_unrelated_config_edit_preserves_rocker_feature_key(isolated_feature_keys, member):
    dodo, root, snapshot = isolated_feature_keys
    source = root / member
    assert source.is_file(), member
    assert str(source.resolve()) not in dodo._feature_export_file_deps("ch_rocker_arm")
    assert str(source.resolve()) not in dodo._feature_manifest_file_deps("ch_rocker_arm")
    before = snapshot(native=False)
    source.write_bytes(source.read_bytes() + b"\nfeature_recipe_revision: 2\n")
    after = snapshot(native=False)
    for group in ("features", "manifests"):
        assert after[group]["ch_rocker_arm"] == before[group]["ch_rocker_arm"], group


def test_prechips_rejects_unexported_enrollment(monkeypatch):
    import _process_plans
    dodo = _load_dodo()
    monkeypatch.setattr(_process_plans, "TRAVELER_STEMS", ("synthetic_not_exported",))
    monkeypatch.setattr(_process_plans, "PLAN_ERRORS", {})
    tasks = {t["name"]: t for t in dodo.task_prechips()}
    assert "synthetic_not_exported" in tasks
    _clear, (action, args) = tasks["synthetic_not_exported"]["actions"]
    assert action is dodo._fail_process_task
    with pytest.raises(RuntimeError, match="synthetic_not_exported"):
        action(*args)


def test_bad_plan_or_cam_recipe_fails_only_its_own_task_and_keeps_graph_loading(
    synthetic_prechips_task, monkeypatch,
):
    import _cam_programs

    dodo, plans, _exporter, good_stem, _source, _diagram, _shop = synthetic_prechips_task
    bad_plan_error = "unreadable process plan cad/process/broken_plan/plan.toml: invalid TOML"
    bad_cam_error = "unreadable CAM recipe cad/process/broken_cam/cam.py: invalid syntax"
    monkeypatch.setattr(plans, "PLAN_ERRORS", {"broken_plan": bad_plan_error})
    monkeypatch.setattr(_cam_programs, "CAM_STEMS", ("broken_cam",))
    monkeypatch.setattr(_cam_programs, "CAM_ERRORS", {"broken_cam": bad_cam_error})

    # Unrelated tasks still load cleanly via canonical_tasks and task generators.
    unrelated = dodo.canonical_tasks(["part:pn_pen_rod", f"prechips:{good_stem}"])
    assert {t.name for t in unrelated} == {"part:pn_pen_rod", f"prechips:{good_stem}"}

    prechips_tasks = {t["name"]: t for t in dodo.task_prechips()}
    assert {good_stem, "broken_plan", "standing"} == prechips_tasks.keys()
    _clear, (fail_action, fail_args) = prechips_tasks["broken_plan"]["actions"]
    with pytest.raises(RuntimeError, match="broken_plan.*invalid TOML"):
        fail_action(*fail_args)

    cam_tasks = {t["name"]: t for t in dodo.task_cam()}
    assert list(cam_tasks) == ["broken_cam"]
    _clear_cam, (cam_action, cam_args) = cam_tasks["broken_cam"]["actions"]
    with pytest.raises(RuntimeError, match="broken_cam.*invalid syntax"):
        cam_action(*cam_args)


def test_a_cam_task_keys_the_text_of_its_recipe_side_helpers(monkeypatch):
    # manifest.json records each cam input's bytes, so a comment edit in a
    # helper the recipe imports must re-post, not leave the manifest stale.
    import _cam_programs

    dodo = _load_dodo()
    # An earlier synthetic-plan test can leave _cam_programs bound to its tmp root.
    monkeypatch.setattr(_cam_programs, "PROCESS_ROOT", _cam_programs.REPO_ROOT / "cad" / "process")
    folded: list[str] = []
    monkeypatch.setattr(dodo, "source_text_digest", lambda path: folded.append(Path(path).name) or "text")
    monkeypatch.setattr(dodo, "_write_digest_sidecar", lambda path, digest: str(path))
    dodo._cam_task("ch_amplitude_bar")
    assert {"_cam_flatbar.py", "_freecad_cam_runtime.py"} <= set(folded)


def test_comment_edit_moves_no_leaf_key(isolated_feature_keys, monkeypatch):
    import _buildgraph

    dodo, root, snapshot = isolated_feature_keys
    scripts = root / "cad" / "scripts"
    copies = {path.resolve(): path.stem for path in scripts.rglob("*.py")}
    monkeypatch.setattr(_buildgraph, "_module_by_path", lambda: copies)
    source = scripts / "_rocker_interface.py"
    before = snapshot()

    source.write_bytes(b"# shifts every declaration down a line\n" + source.read_bytes())
    assert snapshot() == before

    source.write_bytes(source.read_bytes() + b"\nRECIPE_REVISION = 2\n")
    after = snapshot()
    assert after["parts"] != before["parts"]
    assert after["manifests"] != before["manifests"]


def test_prechips_empty_enrollment_has_no_tasks(monkeypatch):
    import _process_plans
    dodo = _load_dodo()
    monkeypatch.setattr(_process_plans, "TRAVELER_STEMS", ())
    assert list(dodo.task_prechips()) == []


@pytest.mark.parametrize("kind", ["part", "assembly", "gate"])
@pytest.mark.parametrize("outcome", ["stored", "lost", "skip", "empty", "error", "off"])
def test_forced_refresh_never_restores_and_requires_a_stored_result(
    monkeypatch, tmp_path, kind, outcome
):
    import json
    import _artifact_cache

    monkeypatch.setattr(_artifact_cache, "prewarm", lambda: None)
    monkeypatch.setenv("HARMONIC_REMOTE_CACHE_MODE", "rw")
    dodo = _load_dodo()
    labels = {
        "part": "part:pn_pen_rod",
        "assembly": "assembly:ms_measuring_stick",
        "gate": "verify:kinematics",
    }
    label = labels[kind]
    monkeypatch.setenv("HARMONIC_CACHE_REFRESH", json.dumps({
        "labels": [label], "reason": "Owner - Re-evaluate unchanged inputs",
    }))
    output = tmp_path / "result"
    ledger = tmp_path / "inputs.json"
    builds = []
    stores = []
    refreshes = []
    commands = []

    def execute(cmd, *_args, **_kwargs):
        builds.append(label)
        commands.append(cmd)

    monkeypatch.setattr(dodo, "_cache_key", lambda *_a: "a" * 64)
    monkeypatch.setattr(
        dodo._cache, "restore", lambda *_a: pytest.fail("refreshed leaf restored")
    )
    monkeypatch.setattr(dodo._cache, "note_refresh", lambda *args: refreshes.append(args))
    monkeypatch.setattr(dodo._cache, "capture_refresh", lambda *_args: None)
    monkeypatch.setattr(
        dodo._cache, "store", lambda *args, **_kw: stores.append(args) or outcome
    )
    monkeypatch.setattr(dodo, "_com_seat", lambda _label: contextlib.nullcontext(0.0))
    monkeypatch.setattr(dodo, "_sw_ensure_once", lambda: None)
    monkeypatch.setattr(dodo, "_exec_com", execute)
    monkeypatch.setattr(dodo, "_part_file_deps", lambda *_a: [])
    monkeypatch.setattr(dodo, "_part_cache_outputs", lambda *_a: [output])
    monkeypatch.setattr(dodo, "_stamp_part_execution", lambda *_a: None)
    monkeypatch.setattr(dodo, "_assembly_file_deps", lambda *_a: [])
    monkeypatch.setattr(dodo, "_assembly_cache_outputs", lambda *_a: [output])
    monkeypatch.setattr(dodo, "_stamp_assembly_execution", lambda *_a: None)
    monkeypatch.setattr(dodo, "_prove_soundness_in_leaf", lambda _stem: None)
    monkeypatch.setattr(dodo, "_input_ledger", lambda *_a: ledger)
    if kind == "assembly":
        # A matching local target and ledger must not launder the old cached
        # assembly by taking a cheap reload tier instead of rerunning its recipe.
        output.write_bytes(b"old cached assembly")
        (tmp_path / ".result.massprops.sha").write_text("proof\n", encoding="utf-8")
        dodo._write_input_ledger(ledger, {})

    def run():
        if kind == "part":
            dodo._cached_part_action("pn_pen_rod", tmp_path / "build.py")
        elif kind == "assembly":
            dodo.build_or_refresh(label.split(":")[1], [], [], [str(output)])
        else:
            dodo._cached_com_action(label, ["gate"], [], [output], "gate")

    if outcome == "stored":
        run()
    else:
        with pytest.raises(RuntimeError, match="forced cache refresh did not store outputs"):
            run()
    assert builds == [label]
    if kind == "assembly":
        assert Path(commands[0][1]).name == "build_ms_measuring_stick_assembly.py"
    expected = [("a" * 64, [output], label)]
    assert stores == expected
    # Both the first probe and under-seat re-probe bypassed restore.
    assert refreshes == [(label, "a" * 64, "Owner - Re-evaluate unchanged inputs")] * 2


@pytest.fixture
def canonical_publication(tmp_path, monkeypatch):
    """Real pack/unpack, keys and native tokens; only COM/Azure transport are fake."""
    import hashlib
    from types import SimpleNamespace
    import _artifact_cache
    from test_artifact_cache import _BlockBlobService

    monkeypatch.setattr(_artifact_cache, "prewarm", lambda: None)
    monkeypatch.setenv("HARMONIC_REMOTE_CACHE_MODE", "rw")
    monkeypatch.delenv("HARMONIC_CACHE_REFRESH", raising=False)
    dodo = _load_dodo()
    # Publication only: the in-leaf soundness proof has its own test.
    monkeypatch.setattr(dodo, "_prove_soundness_in_leaf", lambda _stem: None)
    cache_module = dodo._cache
    complete_part_cache_outputs = dodo._part_cache_outputs
    service = _BlockBlobService()
    seats, probes, publications = {}, [], []
    references = {}

    class Backend(cache_module._BlobBackend):
        def put(self, key, blob, *, replace_etag=None):
            assert not seats.get(dodo.REPO_ROOT, 0), "publication held the COM seat"
            publications.append((dodo.REPO_ROOT.name, key, replace_etag))
            return super().put(key, blob, replace_etag=replace_etag)

    backend = Backend(service)
    monkeypatch.setattr(cache_module, "_BACKEND", backend)
    monkeypatch.setattr(cache_module, "_REFRESH_ETAGS", {})
    monkeypatch.setattr(cache_module, "_KEY_INPUTS", {})
    monkeypatch.setattr(cache_module, "_KEY_CONTEXT", {})
    monkeypatch.setattr(cache_module, "_KEY_MANIFESTS", {})
    monkeypatch.setattr(dodo._farm, "enabled", lambda: False)
    monkeypatch.setattr(dodo, "_sw_ensure_once", lambda: None)
    monkeypatch.setattr(
        dodo, "_exec_com", lambda *_a, **_kw: pytest.fail("unconfigured fake COM work")
    )
    monkeypatch.setattr(
        dodo, "_farm_build", lambda *_a: pytest.fail("unexpected farm dispatch")
    )
    monkeypatch.setattr(
        dodo, "_release_seat_documents",
        lambda _label: pytest.fail("unexpected document-release subprocess"),
    )

    @contextlib.contextmanager
    def seat(_label):
        root = dodo.REPO_ROOT
        assert not seats.get(root, 0)
        seats[root] = 1
        try:
            yield 0.0
        finally:
            seats[root] = 0

    monkeypatch.setattr(dodo, "_com_seat", seat)
    monkeypatch.setattr(
        dodo, "_sldprt",
        lambda stem: str(dodo.CAD_OUT / "sldprt" / f"{stem}.SLDPRT"),
    )
    monkeypatch.setattr(
        dodo, "_sldasm",
        lambda stem: str(dodo.CAD_OUT / "sldasm" / f"{stem}.SLDASM"),
    )

    def script(stem, assembly=False):
        suffix = "_assembly" if assembly else ""
        return dodo.REPO_ROOT / "cad" / "scripts" / f"build_{stem}{suffix}.py"

    def deps(stem):
        result = [str(script(stem, assembly=True))]
        for kind, child in references.get(stem, ()):
            result.append(
                dodo._part_execution_token(child) if kind == "part"
                else dodo._assembly_execution_token(child)
            )
        return result

    def outputs(kind, stem="leaf"):
        out = dodo.CAD_OUT
        if kind == "part":
            return [
                Path(dodo._sldprt(stem)), out / "stl" / f"{stem}.STL",
                out / "png" / f"{stem}.png",
            ]
        if kind == "assembly":
            return [
                Path(dodo._sldasm(stem)), dodo._input_ledger(stem),
                out / "sldasm" / f".{stem}.massprops.sha",
                out / "png" / f"{stem}.png",
            ]
        if kind == "drawing":
            return [
                out / "drawings" / "leaf.SLDDRW", out / "sldprt" / "leaf.SLDPRT",
                out / "pdf" / "leaf.pdf",
            ]
        return [out / "reports" / "gate.ok", out / "reports" / "gate.json"]

    monkeypatch.setattr(dodo, "_part_file_deps", lambda path, _stem: [str(path)])
    monkeypatch.setattr(dodo, "_part_cache_outputs", lambda stem: outputs("part", stem))
    monkeypatch.setattr(dodo, "_assembly_file_deps", deps)
    monkeypatch.setattr(dodo, "_assembly_cache_outputs", lambda stem: outputs("assembly", stem))
    monkeypatch.setattr(dodo, "_input_ledger", lambda stem: dodo.CAD_OUT / "sldasm" / f".{stem}.inputs.json")
    monkeypatch.setattr(dodo, "_recipe_files", lambda stem: [str(script(stem, True))])
    monkeypatch.setattr(dodo, "POST_ASSEMBLY", {})
    monkeypatch.setattr(dodo, "_assembly_tier", lambda *_a: (dodo.RefreshTier.FULL, "test missing"))
    monkeypatch.setattr(dodo, "_drawing_file_deps", lambda _stem: [str(script("leaf"))])
    monkeypatch.setattr(dodo, "_drawing_cache_outputs", lambda _stem: outputs("drawing"))
    original_restore = cache_module.restore

    def restore(key, paths, label):
        hit = original_restore(key, paths, label)
        probes.append((dodo.REPO_ROOT.name, label, hit))
        return hit

    monkeypatch.setattr(cache_module, "restore", restore)

    @contextlib.contextmanager
    def at(name):
        root = (tmp_path / name).resolve()
        scripts = root / "cad" / "scripts"
        scripts.mkdir(parents=True, exist_ok=True)
        for stem in ("leaf", "mid", "top"):
            for suffix in ("", "_assembly"):
                path = scripts / f"build_{stem}{suffix}.py"
                if not path.exists():
                    path.write_text(f"# same {stem}{suffix} recipe\n", encoding="utf-8")
        out = root / "cad" / "out"
        with monkeypatch.context() as patch:
            patch.setattr(dodo, "REPO_ROOT", root)
            patch.setattr(dodo, "CAD_OUT", out)
            patch.setattr(dodo, "REPORTS", out / "reports")
            patch.setattr(cache_module, "REPO_ROOT", root)
            patch.setattr(cache_module, "_CACHE_OUTPUT_ROOT", out)
            patch.setattr(cache_module, "_REPORTS", out / "reports")
            patch.setattr(cache_module, "_EVENTS_LOG", out / "reports" / "cache.jsonl")
            patch.setattr(cache_module, "_KEYDIR", out / "reports" / "cache-keys")
            yield root

    def emit(kind, payload, stem="leaf"):
        for path in outputs(kind, stem):
            if path == dodo._input_ledger(stem):
                continue  # the real action writes the ledger
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(payload + b":" + path.name.encode())

    def run(kind, stem="leaf"):
        if kind == "part":
            dodo._cached_part_action(stem, script(stem))
        elif kind == "assembly":
            dodo.build_or_refresh(stem, [], [], [dodo._sldasm(stem)])
        elif kind == "drawing":
            dodo._cached_drawing_action("pd_platen_guide")
        else:
            paths = outputs(kind)
            dodo._cached_com_action(
                "verify:test", ["fake-gate"], [str(script("leaf"))],
                paths, "test-gate", stamp=str(paths[0]),
            )

    def identity(kind, stem="leaf"):
        if kind in ("part", "assembly"):
            token = (
                dodo._part_execution_token(stem) if kind == "part"
                else dodo._assembly_execution_token(stem)
            )
            native = Path(dodo._sldprt(stem) if kind == "part" else dodo._sldasm(stem))
            value = Path(token).read_text(encoding="utf-8").strip()
            assert value == hashlib.sha256(native.read_bytes()).hexdigest()
            return value
        return hashlib.sha256(outputs(kind)[-1].read_bytes()).hexdigest()

    return SimpleNamespace(
        dodo=dodo, cache=cache_module, backend=backend, service=service,
        at=at, run=run, emit=emit, identity=identity, outputs=outputs,
        references=references, probes=probes, publications=publications, seats=seats,
        complete_part_cache_outputs=complete_part_cache_outputs,
    )


def _canonical_two_producer_race(fixture, monkeypatch, kind, after_consumer=None):
    """Schedule barrier: both miss; A publishes; consumer hits; B finishes late."""
    f = fixture
    seen, arrived = {}, False

    def execute(_cmd, label, **kwargs):
        nonlocal arrived
        if f.dodo.REPO_ROOT.name == "B" and not arrived:
            arrived = True
            with f.at("A"):
                f.run(kind)
                seen["A"] = f.identity(kind)
            with f.at("consumer"):
                f.run(kind)
                seen["consumer"] = f.identity(kind)
                if after_consumer is not None:
                    after_consumer()
        f.emit(kind, f.dodo.REPO_ROOT.name.encode())

    monkeypatch.setattr(f.dodo, "_exec_com", execute)
    with f.at("B"):
        f.run(kind)
        seen["B"] = f.identity(kind)
        if kind == "assembly":
            assert f.dodo._read_input_ledger(f.dodo._input_ledger("leaf")) == f.dodo._ledger_inputs(
                f.dodo._assembly_file_deps("leaf")
            )
    assert seen["B"] == seen["consumer"] == seen["A"], "canonical identity fork"
    assert [hit for name, _label, hit in f.probes if name == "B"] == [False, False, True]
    with f.at("late-consumer"):
        f.run(kind)
        assert f.identity(kind) == seen["consumer"], "canonical identity changed after publication"
    return seen


@pytest.mark.parametrize("kind", ["part", "assembly", "drawing", "generic"])
def test_two_producers_and_consumer_adopt_one_complete_canonical_bundle(
    canonical_publication, monkeypatch, kind
):
    f = canonical_publication
    ledger_writes = []
    write_ledger = f.dodo._write_input_ledger

    def record_ledger(path, inputs):
        ledger_writes.append((f.dodo.REPO_ROOT.name, Path(f.dodo._sldasm("leaf")).read_bytes()))
        write_ledger(path, inputs)

    if kind == "assembly":
        monkeypatch.setattr(f.dodo, "_write_input_ledger", record_ledger)
    _canonical_two_producer_race(f, monkeypatch, kind)
    if kind == "assembly":
        assert [body[:2] for name, body in ledger_writes if name == "B"] == [b"B:", b"A:"]
    with f.at("B"):
        for path in f.outputs(kind):
            if path.name.endswith(".inputs.json") or path.name == "gate.ok":
                continue
            assert path.read_bytes().startswith(b"A:"), path


def test_same_race_rejects_an_overwrite_backend_mutation(canonical_publication, monkeypatch):
    f = canonical_publication
    original = f.backend.put

    def overwrite(key, blob, *, replace_etag=None):
        return original(key, blob, replace_etag=f.backend.etag(key))

    monkeypatch.setattr(f.backend, "put", overwrite)
    # The exact same oracle must reject the old last-writer behavior.
    with pytest.raises(AssertionError, match="canonical identity fork"):
        _canonical_two_producer_race(f, monkeypatch, "part")


def test_inline_prerequisite_adoption_converges_nested_assembly_keys(
    canonical_publication, monkeypatch
):
    f = canonical_publication
    f.references.update(mid=[("part", "leaf")], top=[("assembly", "mid")])
    expected = {}

    def downstream():
        def emit_assembly(_cmd, label, **kwargs):
            stem = kwargs["task"].split(":")[1]
            f.emit("assembly", b"consumer-native", stem)

        with monkeypatch.context() as patch:
            patch.setattr(f.dodo, "_exec_com", emit_assembly)
            for stem in ("mid", "top"):
                f.run("assembly", stem)
                expected[stem] = (
                    f.dodo._cache_key(f.dodo._assembly_file_deps(stem)),
                    f.identity("assembly", stem),
                )

    _canonical_two_producer_race(f, monkeypatch, "part", after_consumer=downstream)
    # A worker leaf can build a missing prerequisite inline, then keep walking
    # its native closure; no private losing identity may leak into either level.
    monkeypatch.setattr(
        f.dodo, "_exec_com", lambda *_a, **_kw: pytest.fail("nested key diverged")
    )
    with f.at("B"):
        for stem in ("mid", "top"):
            assert f.dodo._cache_key(f.dodo._assembly_file_deps(stem)) == expected[stem][0]
            f.run("assembly", stem)
            assert f.identity("assembly", stem) == expected[stem][1]


@pytest.mark.parametrize("persistent", [False, True], ids=["release-recovers", "still-locked"])
def test_loser_adoption_holds_seat_and_releases_documents_once(
    canonical_publication, monkeypatch, persistent
):
    f = canonical_publication
    released = []
    original_unpack = f.cache._unpack

    def unpack(blob, outputs):
        if f.dodo.REPO_ROOT.name == "B":
            assert f.seats[f.dodo.REPO_ROOT] == 1
            if persistent or not released:
                raise PermissionError(13, "share-locked", "leaf.SLDPRT")
        original_unpack(blob, outputs)

    def release(_label):
        assert f.seats[f.dodo.REPO_ROOT] == 1
        released.append(f.dodo.REPO_ROOT.name)

    monkeypatch.setattr(f.cache, "_unpack", unpack)
    monkeypatch.setattr(f.dodo, "_release_seat_documents", release)
    if persistent:
        with pytest.raises(RuntimeError, match="still share-locked"):
            _canonical_two_producer_race(f, monkeypatch, "part")
    else:
        _canonical_two_producer_race(f, monkeypatch, "part")
    assert released == ["B"]
    assert not any(f.seats.values())


@pytest.mark.parametrize("lock_at,persistent", [
    (None, False),
    ("optional-file", False), ("optional-file", True),
    ("directory", False), ("directory", True),
    ("install", False), ("install", True),
])
def test_sparse_winner_adoption_removes_loser_geometry_and_retries_replacement_locks(
    canonical_publication, monkeypatch, lock_at, persistent
):
    """Different real archive members converge, including cleanup/install locks."""
    import _transforms

    f = canonical_publication
    released, refused = [], []
    winner_identity = None

    def outputs():
        return [
            Path(f.dodo._sldprt("leaf")),
            f.dodo.CAD_OUT / "stl" / "leaf.STL",
            f.dodo.CAD_OUT / "png" / "leaf",
        ]

    monkeypatch.setattr(f.dodo, "_part_cache_outputs", lambda _stem: outputs())

    def execute(*_args, **_kwargs):
        nonlocal winner_identity
        producer = f.dodo.REPO_ROOT.name
        if producer == "B":
            with f.at("A"):
                f.run("part")
                winner_identity = f.identity("part")
        native, optional, views = outputs()
        native.parent.mkdir(parents=True, exist_ok=True)
        native.write_bytes(producer.encode() + b"-native")
        views.mkdir(parents=True, exist_ok=True)
        (views / "canonical.png").write_bytes(producer.encode() + b"-render")
        if producer == "B":
            optional.parent.mkdir(parents=True)
            optional.write_bytes(
                b"solid loser\nvertex 0 0 0\nvertex 9 8 0\nvertex 0 0 7\nendsolid\n"
            )
            stale = views / "loser-only"
            stale.mkdir()
            (stale / "geometry.STL").write_bytes(b"loser-only directory member")

    def release(_label):
        assert f.seats[f.dodo.REPO_ROOT] == 1
        released.append("B")

    def locked(phase, path):
        if (
            f.dodo.REPO_ROOT.name == "B" and phase == lock_at
            and (persistent or not released)
        ):
            assert f.seats[f.dodo.REPO_ROOT] == 1
            refused.append(phase)
            raise PermissionError(13, "share-locked replacement", str(path))

    unlink = Path.unlink
    rmtree = f.cache.shutil.rmtree
    replace = f.cache.os.replace

    def unlink_output(path, *args, **kwargs):
        if path == outputs()[1]:
            locked("optional-file", path)
        return unlink(path, *args, **kwargs)

    def remove_directory(path, *args, **kwargs):
        if Path(path) == outputs()[2]:
            locked("directory", path)
        return rmtree(path, *args, **kwargs)

    def install(source, target, *args, **kwargs):
        if Path(target) == outputs()[0]:
            locked("install", target)
        return replace(source, target, *args, **kwargs)

    monkeypatch.setattr(f.dodo, "_exec_com", execute)
    monkeypatch.setattr(f.dodo, "_release_seat_documents", release)
    monkeypatch.setattr(Path, "unlink", unlink_output)
    monkeypatch.setattr(f.cache.shutil, "rmtree", remove_directory)
    monkeypatch.setattr(f.cache.os, "replace", install)
    with f.at("B"):
        sibling = f.dodo.CAD_OUT / "png" / "unrelated" / "keep.png"
        sibling.parent.mkdir(parents=True)
        sibling.write_bytes(b"unrelated")
        if persistent:
            with pytest.raises(RuntimeError, match="still share-locked"):
                f.run("part")
        else:
            f.run("part")
            native, optional, views = outputs()
            assert f.identity("part") == winner_identity
            assert native.read_bytes() == b"A-native"
            assert (views / "canonical.png").read_bytes() == b"A-render"
            assert not optional.exists()
            assert not (views / "loser-only").exists()
            monkeypatch.setattr(_transforms, "OUT_STL", optional.parent)
            monkeypatch.setattr(_transforms, "_STL_BBOX_CACHE", {})
            with pytest.raises(FileNotFoundError):
                _transforms.stl_bbox_mm("leaf")
        assert sibling.read_bytes() == b"unrelated"
        assert not list(f.dodo.CAD_OUT.glob(".cache-restore-*"))
    assert released == (["B"] if lock_at else [])
    assert refused == ([lock_at] * (2 if persistent else 1) if lock_at else [])
    assert not any(f.seats.values())


def test_hash_invalid_canonical_adoption_is_fatal(canonical_publication, monkeypatch):
    f = canonical_publication

    def corrupt_after_consumer():
        _producer, key, _etag = f.publications[-1]
        f.service.metadata[f.backend._name(key)]["archive_sha256"] = "0" * 64

    with pytest.raises(RuntimeError, match="canonical outputs could not be restored"):
        _canonical_two_producer_race(
            f, monkeypatch, "part", after_consumer=corrupt_after_consumer
        )


@pytest.mark.parametrize("initially_present", [False, True])
@pytest.mark.parametrize("conflict", [False, True])
def test_forced_root_cas_snapshot_before_seat_and_work(
    canonical_publication, monkeypatch, initially_present, conflict
):
    import json
    from test_artifact_cache import _get_bytes, _put_bytes

    f = canonical_publication
    with f.at("A"):
        root_key = f.dodo._cache_key(f.dodo._assembly_file_deps("leaf"))
        if initially_present:
            f.emit("assembly", b"old-A")
            f.dodo._write_input_ledger(f.dodo._input_ledger("leaf"), {})
            with f.cache._pack(f.outputs("assembly")) as archive:
                f.backend.put(root_key, archive)
    monkeypatch.setenv("HARMONIC_CACHE_REFRESH", json.dumps({
        "labels": ["assembly:leaf"], "reason": "Owner - Refresh root",
    }))
    initial_etags = dict(f.service.etags)
    seat = f.dodo._com_seat
    snapshots = []

    @contextlib.contextmanager
    def before_seat(label):
        heads = [call[1] for call in f.service.calls if call[0] == "etag"]
        assert heads == [f.backend._name(root_key)]
        snapshots.extend(heads)
        if conflict:
            _put_bytes(
                f.backend, root_key, b"concurrent canonical",
                replace_etag=initial_etags.get(f.backend._name(root_key)),
            )
        with seat(label) as waited:
            yield waited

    def execute(*_args, **_kwargs):
        assert len(snapshots) == 1
        f.emit("assembly", b"refresh-B")

    monkeypatch.setattr(f.dodo, "_com_seat", before_seat)
    monkeypatch.setattr(f.dodo, "_exec_com", execute)
    with f.at("B"):
        if conflict:
            with pytest.raises(RuntimeError, match="did not store outputs \\(lost\\)"):
                f.run("assembly")
        else:
            f.run("assembly")
    heads = [call[1] for call in f.service.calls if call[0] == "etag"]
    assert heads == snapshots  # no under-seat or pre-upload recapture
    if conflict:
        assert _get_bytes(f.backend, root_key) == b"concurrent canonical"


def test_refresh_snapshot_head_error_is_fatal_before_work(canonical_publication, monkeypatch):
    import json

    f = canonical_publication

    def fail(_key):
        raise OSError("HEAD unavailable, not absence")

    monkeypatch.setattr(f.backend, "etag", fail)
    monkeypatch.setenv("HARMONIC_CACHE_REFRESH", json.dumps({
        "labels": ["assembly:leaf"], "reason": "Owner - Snapshot failure",
    }))
    monkeypatch.setattr(f.dodo, "_com_seat", lambda *_a: pytest.fail("waited for seat after failed HEAD"))
    monkeypatch.setattr(f.dodo, "_exec_com", lambda *_a, **_kw: pytest.fail("built after failed HEAD"))
    with f.at("B"), pytest.raises(OSError, match="HEAD unavailable"):
        f.run("assembly")
    assert not f.publications


@pytest.mark.parametrize("initially_present", [False, True])
def test_root_refresh_upload_failure_is_fatal(
    canonical_publication, monkeypatch, initially_present
):
    import json

    f = canonical_publication
    with f.at("A"):
        root_key = f.dodo._cache_key(f.dodo._assembly_file_deps("leaf"))
        if initially_present:
            f.emit("assembly", b"old-A")
            f.dodo._write_input_ledger(f.dodo._input_ledger("leaf"), {})
            with f.cache._pack(f.outputs("assembly")) as archive:
                f.backend.put(root_key, archive)
    initial_etags = dict(f.service.etags)

    def upload(_key, _blob, *, replace_etag=None):
        raise OSError("upload unavailable")

    monkeypatch.setattr(f.backend, "put", upload)
    monkeypatch.setattr(f.dodo, "_exec_com", lambda *_a, **_kw: f.emit("assembly", b"refresh-B"))
    monkeypatch.setenv("HARMONIC_CACHE_REFRESH", json.dumps({
        "labels": ["assembly:leaf"], "reason": "Owner - Publish failure",
    }))
    outcome = "lost" if initially_present else "error"
    with f.at("B"), pytest.raises(RuntimeError, match=f"did not store outputs \\({outcome}\\)"):
        f.run("assembly")
    assert f.service.etags == initial_etags


def test_refresh_bypasses_each_cached_task_family_freshness(monkeypatch):
    import json
    import _artifact_cache

    monkeypatch.setattr(_artifact_cache, "prewarm", lambda: None)
    dodo = _load_dodo()
    labels = [
        "part:pn_pen_rod", "assembly:pn_pen", "drawing:pn_pen_rod",
        "verify_soundness:pn_pen", "verify:kinematics",
    ]
    monkeypatch.setenv("HARMONIC_REMOTE_CACHE_MODE", "rw")
    monkeypatch.setenv("HARMONIC_CACHE_REFRESH", json.dumps({
        "labels": labels, "reason": "Re-evaluate",
    }))
    monkeypatch.setattr(dodo, "_seat_part_order", lambda: ["pn_pen_rod"])
    monkeypatch.setattr(dodo, "_drawing_order", lambda: ["pn_pen_rod"])
    monkeypatch.setattr(dodo, "ASSEMBLY_ORDER", ["pn_pen"])
    monkeypatch.setattr(dodo, "_part_file_deps", lambda *_a: [])
    monkeypatch.setattr(dodo, "_assembly_file_deps", lambda *_a: [])
    monkeypatch.setattr(dodo, "_drawing_file_deps", lambda *_a: [])
    monkeypatch.setattr(dodo, "_drawing_cache_outputs", lambda *_a: [])
    monkeypatch.setattr(dodo, "_recipe_files", lambda *_a: [])
    monkeypatch.setattr(dodo, "_soundness_file_deps", lambda *_a: [])
    monkeypatch.setattr(dodo, "_kinematics_file_deps", lambda: [])
    tasks = [
        *dodo.task_part(), *dodo.task_assembly(), *dodo.task_drawing(),
        *dodo.task_verify_soundness(),
        *(task for task in dodo.task_verify() if task["name"] == "kinematics"),
    ]
    assert len(tasks) == len(labels)
    for task in tasks:
        assert False in task["uptodate"]
        assert all(getattr(action[0], "_remote_cache_action", False) for action in task["actions"])


_SHARED_MEMBER_STEMS = (
    "sh_vn_chain_link",
    "sh_vn_music_wire",
)


@pytest.fixture
def part_member_cache_action(tmp_path, monkeypatch):
    """Exercise the action with real inventory, stamps and neutral validation.

    Only host/cache boundaries are faked. The archive contains bytes selected by
    the production output list, including recursive render directories, rather
    than a restore mock that regenerates whatever the consumer expects.
    """
    import hashlib
    import json
    from types import SimpleNamespace

    import _artifact_cache
    import _part_configuration_exports as exports

    monkeypatch.setattr(_artifact_cache, "prewarm", lambda: None)
    monkeypatch.delenv("HARMONIC_CACHE_REFRESH", raising=False)
    monkeypatch.setenv("HARMONIC_REMOTE_CACHE_MODE", "rw")
    dodo = _load_dodo()
    state = SimpleNamespace(
        dodo=dodo, exports=exports, archive={}, restores=[], events=[],
        farm=False, build=None,
    )

    def use_root(root):
        monkeypatch.setattr(dodo, "CAD_OUT", root)

    use_root(tmp_path / "producer")
    # artefact_for normally resolves through the repository build graph; only
    # redirect its native location, leaving the cache inventory itself untouched.
    monkeypatch.setattr(
        dodo, "_sldprt",
        lambda stem: str(dodo.CAD_OUT / "sldprt" / f"{stem.replace('_', '-')}.SLDPRT"),
    )
    monkeypatch.setattr(dodo, "_part_file_deps", lambda *_args: [])
    monkeypatch.setattr(dodo, "_cache_key", lambda *_args: "a" * 64)
    monkeypatch.setattr(dodo._farm, "enabled", lambda: state.farm)

    def write(path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def seed(stem):
        root = dodo.CAD_OUT
        native = Path(dodo._sldprt(stem))
        write(native, f"saved native for {stem}".encode())
        members = exports.configuration_producer_paths(stem, root)
        records = {}
        for configuration, paths in members.items():
            records[configuration] = {}
            for kind in ("step", "png"):
                path = paths[kind]
                data = f"{stem}/{configuration}/{kind} producer bytes".encode()
                write(path, data)
                records[configuration][kind] = {
                    "path": path.relative_to(root).as_posix(),
                    "bytes": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                }
        certificate = {
            "schema": "harmonic-analyzer/part-member-neutral@1",
            "source": native.relative_to(root).as_posix(),
            "execution_identity": hashlib.sha256(native.read_bytes()).hexdigest(),
            "default_configuration": next(iter(members)),
            "configurations": records,
        }
        write(
            exports.configuration_manifest_path(stem, root),
            json.dumps(certificate).encode(),
        )

    def pack(outputs):
        archive = {}
        for output in outputs:
            files = output.rglob("*") if output.is_dir() else (output,)
            for path in files:
                if path.is_file():
                    archive[path.relative_to(dodo.CAD_OUT).as_posix()] = path.read_bytes()
        return archive

    def unpack():
        for name, data in state.archive.items():
            write(dodo.CAD_OUT / name, data)

    def restore(*_args):
        state.events.append("restore")
        hit = state.restores.pop(0)
        if hit:
            unpack()
        return hit

    def store(_key, outputs, _label):
        state.events.append("store")
        state.archive = pack(outputs)
        return "stored"

    def execute(*_args, **_kwargs):
        state.events.append("build")
        assert state.build is not None, "restored member set must not trigger COM"
        state.build()

    def farm_build(*_args):
        state.events.append("farm")
        unpack()

    monkeypatch.setattr(dodo._cache, "restore", restore)
    monkeypatch.setattr(dodo._cache, "store", store)
    monkeypatch.setattr(dodo, "_exec_com", execute)
    monkeypatch.setattr(dodo, "_farm_build", farm_build)
    monkeypatch.setattr(dodo, "_com_seat", lambda _label: contextlib.nullcontext(0.0))
    monkeypatch.setattr(
        dodo, "_sw_ensure_once", lambda: state.events.append("ensure"),
    )

    def corrupt(stem, defect):
        members = exports.configuration_producer_paths(stem, dodo.CAD_OUT)
        # Non-default members are not inside the default render directory: losing
        # their inventory entries must actually lose their bytes from the archive.
        paths = list(members.values())[-1]
        if defect == "missing-certificate":
            exports.configuration_manifest_path(stem, dodo.CAD_OUT).unlink()
        elif defect == "native-mismatch":
            Path(dodo._sldprt(stem)).write_bytes(b"another saved native identity")
        else:
            operation, kind = defect.split("-")
            if operation == "missing":
                paths[kind].unlink()
            else:
                data = paths[kind].read_bytes()
                paths[kind].write_bytes(bytes([data[0] ^ 1]) + data[1:])

    def prepare_restore(stem, route, defect=None):
        seed(stem)
        if defect:
            corrupt(stem, defect)
        state.archive = pack(dodo._part_cache_outputs(stem))
        use_root(tmp_path / "consumer")
        state.farm = route == "farm"
        state.restores = [False, True] if route == "reprobe" else [route == "probe"]

    state.use_root = use_root
    state.seed = seed
    state.corrupt = corrupt
    state.prepare_restore = prepare_restore
    state.run = lambda stem: dodo._cached_part_action(
        stem, tmp_path / f"build_{stem}.py",
    )
    return state


@pytest.mark.parametrize("stem", _SHARED_MEMBER_STEMS)
@pytest.mark.parametrize("route", ["probe", "reprobe", "farm"])
def test_part_member_cache_restores_complete_set_without_com(
    part_member_cache_action, stem, route,
):
    action = part_member_cache_action
    action.prepare_restore(stem, route)

    action.run(stem)

    root = action.dodo.CAD_OUT
    assert all(
        path.is_file()
        for path in action.exports.part_configuration_outputs(stem, root)
    )
    validated = action.exports.validate_member_exports(stem, root)
    assert validated
    assert "build" not in action.events
    assert "ensure" not in action.events
    assert "store" not in action.events
    assert action.events == {
        "probe": ["restore"],
        "reprobe": ["restore", "restore"],
        "farm": ["restore", "farm"],
    }[route]


@pytest.mark.parametrize("stem", _SHARED_MEMBER_STEMS)
@pytest.mark.parametrize("route", ["probe", "reprobe", "farm"])
@pytest.mark.parametrize(
    "defect",
    [
        "missing-certificate", "missing-step", "missing-png",
        "stale-step", "stale-png", "native-mismatch",
    ],
)
def test_part_member_cache_invalid_restored_set_fails_closed(
    part_member_cache_action, stem, route, defect,
):
    action = part_member_cache_action
    action.prepare_restore(stem, route, defect)

    with pytest.raises(RuntimeError, match=stem.replace("_", "-")):
        action.run(stem)

    # A claimed hit must not fork the cached native identity by rebuilding it.
    assert action.events == {
        "probe": ["restore"],
        "reprobe": ["restore", "restore"],
        "farm": ["restore", "farm"],
    }[route]


@pytest.mark.parametrize("stem", _SHARED_MEMBER_STEMS)
@pytest.mark.parametrize(
    "defect", ["missing-certificate", "missing-step", "missing-png", "native-mismatch"],
)
def test_part_member_incomplete_local_build_never_publishes(
    part_member_cache_action, stem, defect,
):
    action = part_member_cache_action
    action.restores = [False, False]

    def build():
        action.seed(stem)
        action.corrupt(stem, defect)

    action.build = build
    with pytest.raises(RuntimeError, match=stem.replace("_", "-")):
        action.run(stem)

    assert action.events == ["restore", "restore", "ensure", "build"]
    assert action.archive == {}


@pytest.mark.parametrize("stem", _SHARED_MEMBER_STEMS)
def test_part_member_local_publish_reconstructs_validated_set_on_new_root(
    part_member_cache_action, tmp_path, stem,
):
    action = part_member_cache_action
    action.restores = [False, False]
    action.build = lambda: action.seed(stem)

    action.run(stem)

    assert action.events == ["restore", "restore", "ensure", "build", "store"]
    producer_root = action.dodo.CAD_OUT
    expected = {
        path.relative_to(producer_root): path.read_bytes()
        for path in action.exports.part_configuration_outputs(stem, producer_root)
    }
    action.use_root(tmp_path / "fresh-submit")
    action.events.clear()
    action.restores = [True]
    action.build = None

    action.run(stem)

    root = action.dodo.CAD_OUT
    assert action.events == ["restore"]
    assert {path: (root / path).read_bytes() for path in expected} == expected
    assert action.exports.validate_member_exports(stem, root)


@pytest.mark.parametrize("stem", _SHARED_MEMBER_STEMS)
@pytest.mark.parametrize(
    "defect",
    [
        None, "missing-certificate", "certificate-identity",
        "missing-step", "missing-png", "stale-step", "stale-png",
    ],
)
def test_part_member_publication_loser_adopts_and_validates_winner_whole_set(
    canonical_publication, monkeypatch, stem, defect,
):
    """Real create-only publication must adopt member authority, not repair it."""
    import hashlib
    import json
    import _part_configuration_exports as exports

    f = canonical_publication
    dodo = f.dodo
    loser_identity = hashlib.sha256(b"B-native").hexdigest()
    winner_identity = hashlib.sha256(b"A-native").hexdigest()
    winner_bundle, observations, builds = {}, [], []
    monkeypatch.setattr(
        dodo, "_sldprt",
        lambda selected: str(
            dodo.CAD_OUT / "sldprt" / f"{selected.replace('_', '-')}.SLDPRT"
        ),
    )
    monkeypatch.setattr(dodo, "_part_cache_outputs", f.complete_part_cache_outputs)

    def script():
        # Both checkouts have this identical recipe; the member registry and real
        # production cache inventory still select the configured part's outputs.
        return dodo.REPO_ROOT / "cad" / "scripts" / "build_leaf.py"

    def write(path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def emit(producer):
        root = dodo.CAD_OUT
        native = Path(dodo._sldprt(stem))
        write(native, producer.encode() + b"-native")
        members = exports.configuration_producer_paths(stem, root)
        records = {}
        for configuration, paths in members.items():
            records[configuration] = {}
            for kind in ("step", "png"):
                path = paths[kind]
                data = f"{producer}/{configuration}/{kind} member bytes".encode()
                write(path, data)
                records[configuration][kind] = {
                    "path": path.relative_to(root).as_posix(),
                    "bytes": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                }
        certificate = {
            "schema": "harmonic-analyzer/part-member-neutral@1",
            "source": native.relative_to(root).as_posix(),
            "execution_identity": hashlib.sha256(native.read_bytes()).hexdigest(),
            "default_configuration": next(iter(members)),
            "configurations": records,
        }
        write(
            exports.configuration_manifest_path(stem, root),
            json.dumps(certificate).encode(),
        )
        if producer == "B":
            write(dodo._stl(stem), b"loser-only STL")
            write(dodo._png_dir(stem) / "loser-only" / "stale.png", b"loser render")

    def snapshot():
        return {
            path.relative_to(dodo.CAD_OUT): path.read_bytes()
            for output in dodo._part_cache_outputs(stem)
            for path in (output.rglob("*") if output.is_dir() else (output,))
            if path.is_file()
        }

    def execute(*_args, **_kwargs):
        assert dodo.REPO_ROOT.name == "B"
        builds.append("B")
        # B has already missed both probes. Publish A's different native and
        # member bytes now, before B finishes its own otherwise valid build.
        with f.at("A"):
            emit("A")
            manifest = exports.configuration_manifest_path(stem, dodo.CAD_OUT)
            if defect == "missing-certificate":
                manifest.unlink()
            elif defect == "certificate-identity":
                certificate = json.loads(manifest.read_text(encoding="utf-8"))
                certificate["execution_identity"] = loser_identity
                manifest.write_text(json.dumps(certificate), encoding="utf-8")
            elif defect is not None:
                members = exports.configuration_producer_paths(stem, dodo.CAD_OUT)
                paths = list(members.values())[-1]
                operation, kind = defect.split("-")
                if operation == "missing":
                    paths[kind].unlink()
                else:
                    paths[kind].write_bytes(b"corrupt winner member")
            winner_bundle.update(snapshot())
            key = dodo._cache_key(dodo._part_file_deps(script(), stem), f"part:{stem}")
            # Transport integrity is valid even for a defective member bundle.
            # Its independent certificate must still fail closed on adoption.
            f.backend.put(key, f.cache._pack(dodo._part_cache_outputs(stem)))
        emit("B")

    stamp = dodo._stamp_part_execution
    validate = dodo._validate_part_configuration_outputs

    def record_stamp(selected):
        stamp(selected)
        observations.append(("stamp", f.identity("part", selected)))

    def record_validation(selected, key):
        observations.append(("validate", f.identity("part", selected)))
        validate(selected, key)

    monkeypatch.setattr(dodo, "_exec_com", execute)
    monkeypatch.setattr(dodo, "_stamp_part_execution", record_stamp)
    monkeypatch.setattr(dodo, "_validate_part_configuration_outputs", record_validation)
    with f.at("B"):
        sibling = dodo.CAD_OUT / "png" / "unrelated" / "keep.png"
        write(sibling, b"unrelated")
        if defect is None:
            dodo._cached_part_action(stem, script())
            assert exports.validate_member_exports(stem, dodo.CAD_OUT)
        else:
            with pytest.raises(RuntimeError, match="invalid member exports for cache key") as caught:
                dodo._cached_part_action(stem, script())
            assert "explicit forced cache refresh" in str(caught.value)
        assert f.identity("part", stem) == winner_identity != loser_identity
        assert snapshot() == winner_bundle
        # Check the full registry inventory independently of the packing helper:
        # absent canonical members/certificates must remove valid loser leftovers.
        for path in exports.part_configuration_outputs(stem, dodo.CAD_OUT):
            relative = path.relative_to(dodo.CAD_OUT)
            if relative in winner_bundle:
                assert path.read_bytes() == winner_bundle[relative]
            else:
                assert not path.exists()
        assert not dodo._stl(stem).exists()
        assert not (dodo._png_dir(stem) / "loser-only").exists()
        assert sibling.read_bytes() == b"unrelated"
    assert builds == ["B"]
    assert observations == [
        ("stamp", loser_identity),
        ("validate", loser_identity),
        ("validate", loser_identity),
        ("stamp", winner_identity),
        ("validate", winner_identity),
    ]
    assert [hit for name, _label, hit in f.probes if name == "B"] == [False, False, True]
    assert [(name, etag) for name, _key, etag in f.publications] == [
        ("A", None), ("B", None),
    ]
    assert not any(f.seats.values())


@pytest.mark.parametrize("flag", ["-s", "--single"])
def test_doit_single_mode_runs_all_explicitly_selected_tasks(tmp_path, flag):
    """``doit -s`` with multiple selected tasks must run every one of them (#4303).

    doit 0.37's Run._execute calls TaskControl.process(self.sel_tasks) twice in
    single mode; without dodo's idempotent-process patch, the second pass hits
    Task.init_options() returning None on already-parsed tasks and silently drops
    every task after the first while exiting 0.
    """
    from doit.cmd_base import ModuleTaskLoader
    from doit.control import TaskControl
    from doit.doit_cmd import DoitMain

    _load_dodo()
    patched_process = TaskControl.process
    assert getattr(patched_process, "_ha_idempotent_process", False) is True
    # Reloading dodo must not stack duplicate wrappers on TaskControl.process.
    _load_dodo()
    assert TaskControl.process is patched_process

    ran: list[str] = []

    def record(stem: str) -> None:
        ran.append(stem)

    def task_dep():
        return {"actions": [lambda: pytest.fail("task_dep must be skipped under -s")]}

    def task_prechips():
        for stem in ("first", "second", "third"):
            yield {
                "name": stem,
                "task_dep": ["dep"],
                "uptodate": [False],
                "actions": [(record, [stem])],
            }

    namespace = {
        "task_dep": task_dep,
        "task_prechips": task_prechips,
        "DOIT_CONFIG": {
            "backend": "json",
            "dep_file": str(tmp_path / ".doit.db"),
        },
    }
    rc = DoitMain(ModuleTaskLoader(namespace)).run(
        [flag, "prechips:first", "prechips:second", "prechips:third"]
    )
    assert rc == 0
    assert ran == ["first", "second", "third"]

    # Selecting the parent group under -s must still clear each subtask's task_dep.
    ran.clear()
    rc_group = DoitMain(ModuleTaskLoader(namespace)).run([flag, "prechips"])
    assert rc_group == 0
    assert ran == ["first", "second", "third"]


def test_check_group_closure_has_no_com_tasks():
    """``doit check`` must stay strictly SolidWorks-free (#1389).

    No task in the default ``check`` group may reach any COM task (``part:``,
    ``assembly:``, ``drawing:``, ``verify_soundness:``, ``verify:``,
    ``preflight``, ``export``, ``package:``) through transitive ``task_dep``,
    ``setup_tasks``, or ``file_dep`` -> producing-task edges. COM-reaching
    checks (``check:features_bound`` and ``check:machinist_review:<stem>``)
    remain standalone tasks wired into ``release`` / ``build``.
    """
    from doit.loader import load_tasks

    dodo = _load_dodo()
    tasks = {task.name: task for task in load_tasks(dict(vars(dodo)), allow_delayed=True)}
    owners = {target: task.name for task in tasks.values() for target in task.targets}

    com_prefixes = (
        "part:",
        "assembly:",
        "drawing:",
        "verify_soundness:",
        "verify:",
        "package:",
    )
    com_exact = {"export", "preflight"}

    def is_com_task(name: str) -> bool:
        return name in com_exact or name.startswith(com_prefixes)

    def closure(root: str) -> set[str]:
        seen: set[str] = set()
        todo = [root]
        while todo:
            name = todo.pop()
            if name in seen:
                continue
            seen.add(name)
            task = tasks[name]
            todo.extend(task.task_dep)
            todo.extend(task.setup_tasks)
            todo.extend(owners[path] for path in task.file_dep if path in owners)
        return seen

    check_members = set(tasks["check"].task_dep)
    expected_offline = {f"check:{name}" for name in dodo._CHECK_NAMES}
    assert expected_offline <= check_members

    offenders = {
        member: sorted(name for name in closure(member) if is_com_task(name))
        for member in sorted(check_members)
    }
    offenders = {member: com for member, com in offenders.items() if com}
    assert not offenders, (
        "default `check` group reaches COM tasks: "
        + "; ".join(
            f"{member} -> {len(com)} ({', '.join(com[:3])})"
            for member, com in offenders.items()
        )
    )

    assert "check:features_bound" in tasks
    assert tasks["check:features_bound"].subtask_of is None
    assert "check:features_bound" not in check_members
    assert "check:features_bound" in tasks["release"].task_dep

    reviewed = {f"check:machinist_review:{stem}" for stem, _mode in dodo._reviewed_drawings()}
    assert reviewed
    for name in sorted(reviewed):
        assert name in tasks
        assert tasks[name].subtask_of is None
        assert name not in check_members
        assert name in tasks["build"].task_dep
        assert name in tasks["release"].task_dep


def test_check_recipe_dechatter_deps_come_from_measured_cuts_records() -> None:
    """#3440: check:recipe derives its dechatter HTML dependencies from
    _measured_cuts.records() instead of globbing every dechatter/*.html, while
    still tracking the *-results.json files test_measured_cuts reads."""
    import _measured_cuts
    import _process_plans

    dodo = _load_dodo()
    recipe = next(t for t in dodo.task_check() if t["name"] == "recipe")
    file_deps = {str(Path(p).resolve()) for p in recipe["file_dep"]}
    repo_root = dodo.REPO_ROOT

    expected = {
        str((repo_root / record[field]).resolve())
        for record in _measured_cuts.records().values()
        for field in ("report", "results")
        if field in record
    }
    expected_results = {
        str(p.resolve())
        for p in (_process_plans.PROCESS_ROOT / "dechatter").glob("*-results.json")
    }
    assert expected <= file_deps
    assert expected_results <= file_deps

    # Unrelated HTML reports sitting in cad/process/dechatter/ must not widen
    # check:recipe's cache key.
    referenced_html = {
        str((repo_root / record["report"]).resolve())
        for record in _measured_cuts.records().values()
    }
    all_html = {
        str(p.resolve())
        for p in (_process_plans.PROCESS_ROOT / "dechatter").glob("*.html")
    }
    unrelated_html = all_html - referenced_html
    assert unrelated_html, "fixture check: dechatter/ holds unreferenced HTML reports"
    assert not (unrelated_html & file_deps)


@pytest.mark.parametrize(
    "stem",
    (
        "sh_vn_chain_link",
        "sh_vn_music_wire",
        "sh_vn_fillister_screw_91794a055",
    ),
)
def test_vendor_parts_do_not_depend_on_paper_drive_stock_check_modules(
    stem: str,
) -> None:
    """#1637: stock-envelope and stock-inspection checks live outside the
    paper-drive geometry specs so unrelated vendor parts are never re-keyed by
    edits to paper_drive_stock_envelope.py or paper_drive_stock_inspection.py."""
    dodo = _load_dodo()
    script = dodo.SCRIPTS_DIR / f"build_{stem}.py"
    dep_names = {Path(path).name for path in dodo._part_file_deps(script, stem)}
    assert "paper_drive_stock_envelope.py" not in dep_names
    assert "paper_drive_stock_inspection.py" not in dep_names


def test_fast_part_configuration_outputs_matches_part_configuration_exports_for_every_part():
    from _part_configuration_exports import part_configuration_outputs

    dodo = _load_dodo()
    stems = dodo.part_stems()
    assert len(stems) > 100
    for stem in stems:
        assert dodo._part_configuration_outputs(stem) == part_configuration_outputs(
            stem, dodo.CAD_OUT
        ), stem


def test_closure_equality_single_leaf_vs_full_generators_and_cache_keys(monkeypatch):
    """#785 ironclad rule: single-leaf canonical construction produces the exact
    same file_dep, targets, task_dep, and cache key as the full task generators."""
    dodo = _load_dodo()
    # Freeze binary/token file reads (e.g. .execution tokens under cad/out/)
    # across the two calls without patching ContentChecker._digest so
    # dodo._cache_key still exercises its memoized fast path.
    monkeypatch.setattr(
        dodo,
        "_canonical_file_md5",
        _make_frozen_baseline_digest(
            dodo,
            dodo._canonical_file_md5,
            norm_resolved=_make_norm_resolved(),
            skip_declared_artefacts=False,
        ),
    )
    assert dodo.ContentChecker._digest is dodo._ORIG_CONTENT_DIGEST

    full_parts = {f"part:{t['name']}": t for t in dodo.task_part()}
    full_asms = {f"assembly:{t['name']}": t for t in dodo.task_assembly()}
    full_draws = {f"drawing:{t['name']}": t for t in dodo.task_drawing()}
    full_soundness = {
        f"verify_soundness:{t['name']}": t for t in dodo.task_verify_soundness()
    }
    full_checks = {f"check:{t['name']}": t for t in dodo.task_check()}

    samples = [
        ("part:dt_cone_gear", full_parts["part:dt_cone_gear"], True),
        ("part:sh_vn_chain_link", full_parts["part:sh_vn_chain_link"], True),
        ("assembly:pd_paper_drive", full_asms["assembly:pd_paper_drive"], True),
        ("drawing:dt_cone_gear", full_draws["drawing:dt_cone_gear"], True),
        ("verify_soundness:pd_paper_drive", full_soundness["verify_soundness:pd_paper_drive"], True),
        ("check:math", full_checks["check:math"], False),
        ("check:graph", full_checks["check:graph"], False),
    ]
    for label, full_def, cacheable in samples:
        (selected_task,) = dodo.canonical_tasks([label])
        full_file_dep = set(full_def.get("file_dep", []))
        assert selected_task.file_dep == full_file_dep, label
        assert list(selected_task.targets) == list(full_def.get("targets", [])), label
        assert sorted(selected_task.task_dep) == sorted(full_def.get("task_dep", [])), label
        if cacheable:
            # Compare memoized dodo._cache_key against un-memoized _cache.cache_key.
            assert dodo._cache_key(sorted(selected_task.file_dep), label) == (
                dodo._cache.cache_key(
                    sorted(full_file_dep), dodo.ContentChecker._digest, label
                )
            ), label


def test_part_configuration_outputs_fails_loud_on_mistyped_top_level_key(
    tmp_path, monkeypatch
):
    import _config
    from _part_configuration_exports import part_configuration_outputs

    dodo = _load_dodo()
    parts_dir = tmp_path / "parts"
    parts_dir.mkdir()
    (parts_dir / "_defaults.yaml").write_text("defaults: {}\n", encoding="utf-8")
    (parts_dir / "bad-part.yaml").write_text(
        "wrong-key:\n  number: MHA-XX-01\n", encoding="utf-8"
    )
    monkeypatch.setattr(dodo, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(_config, "CONFIG_DIR", tmp_path)
    _config._doc.cache_clear()
    try:
        with pytest.raises(ValueError, match="must define exactly the part 'bad-part'"):
            part_configuration_outputs("bad_part", tmp_path)
        with pytest.raises(ValueError, match="must define exactly the part 'bad-part'"):
            dodo._part_configuration_outputs("bad_part")
    finally:
        _config._doc.cache_clear()


def test_write_digest_sidecar_restores_external_overwrite_and_clears_cache(tmp_path):
    import _buildgraph as bg

    dodo = _load_dodo()
    sidecar = tmp_path / "test.digest"
    old_mtime = time.time() - 60.0

    bg.clear_import_caches()
    try:
        resolved = dodo._write_digest_sidecar(sidecar, "abc123")
        assert Path(resolved).read_text(encoding="utf-8") == "abc123\n"
        # Backdate past _RACY_NS so _WRITTEN_SIDECARS memoizes the settled stamp.
        os.utime(sidecar, (old_mtime, old_mtime))
        dodo._write_digest_sidecar(sidecar, "abc123")
        assert sidecar in dodo._WRITTEN_SIDECARS

        # External overwrite (even same length) must be detected and restored.
        sidecar.write_text("zzz999\n", encoding="utf-8")
        dodo._write_digest_sidecar(sidecar, "abc123")
        assert sidecar.read_text(encoding="utf-8") == "abc123\n"

        bg.clear_import_caches()
        assert not dodo._WRITTEN_SIDECARS
    finally:
        bg.clear_import_caches()


def test_rel_tag_tracks_chdir_for_relative_paths_and_clears_cache(monkeypatch):
    import _buildgraph as bg

    dodo = _load_dodo()
    bg.clear_import_caches()
    try:
        monkeypatch.chdir(dodo.SCRIPTS_DIR)
        assert dodo._rel_tag("build_dt_cone_gear.py") == "cad/scripts/build_dt_cone_gear.py"

        monkeypatch.chdir(dodo.REPO_ROOT / "cad")
        assert dodo._rel_tag("build_dt_cone_gear.py") == "cad/build_dt_cone_gear.py"

        abs_script = str(dodo.SCRIPTS_DIR / "build_dt_cone_gear.py")
        assert dodo._rel_tag(abs_script) == "cad/scripts/build_dt_cone_gear.py"
        assert (dodo.REPO_ROOT, abs_script) in dodo._REL_TAG_CACHE

        bg.clear_import_caches()
        assert not dodo._REL_TAG_CACHE
    finally:
        bg.clear_import_caches()


def test_cached_mode_for_drawing_preserves_script_path_on_syntax_error(tmp_path):
    dodo = _load_dodo()
    broken = tmp_path / "draw_broken_syntax.py"
    broken.write_text("def (:\n", encoding="utf-8")
    with pytest.raises(SyntaxError) as exc_info:
        dodo._cached_mode_for_drawing(broken)
    assert exc_info.value.filename == str(broken)
