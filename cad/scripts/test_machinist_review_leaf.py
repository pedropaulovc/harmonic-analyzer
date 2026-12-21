"""Cached machinist verdicts and AST enforcement, without models or SolidWorks."""

from __future__ import annotations

import ast
from contextlib import nullcontext
from dataclasses import replace
import importlib.util
import json
from pathlib import Path
import re
from types import SimpleNamespace

import pytest
from doit.loader import load_tasks
from doit.task import dict_to_task

from _buildgraph import RECIPE_SKIP_MODULES
from _machinist_review_mode import MachinistReviewMode, mode_for_drawing
from machinist_review_config import (
    DEFAULT_EFFORTS,
    DEFAULT_MODELS,
    ENV_FIELDS,
    ENV_PREFIX,
    ReviewProfile,
    registered_review_profile,
    validate_review_profile,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
PROFILE_FIELDS = ReviewProfile._fields
PROFILE_CHANGES = [
    ("model", "claude-fable-5-1"),
    ("effort", "high"),
    ("judge_model", "claude-fable-5-1"),
    ("judge_effort", "high"),
]
INVALID_PROFILE_VALUES = [
    ("backend", "other"), ("judge_backend", "other"),
    ("backend", "codex"), ("judge_backend", "codex"),
    ("backend", ""), ("judge_backend", " claude"),
    ("backend", "Claude"), ("backend", "claude "),
    ("effort", "maximum"), ("judge_effort", "minimal"),
    ("effort", ""), ("judge_effort", "high "),
    ("model", ""), ("judge_model", " "),
    ("model", "gpt-6-astra\n"), ("judge_model", "--model=other"),
]


@pytest.fixture(scope="module")
def loaded_dodo():
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("HARMONIC_REMOTE_CACHE_MODE", "off")
        for suffix in ENV_FIELDS.values():
            patch.delenv(ENV_PREFIX + suffix, raising=False)
        spec = importlib.util.spec_from_file_location("dodo", REPO_ROOT / "dodo.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


@pytest.fixture
def dodo(loaded_dodo, monkeypatch):
    monkeypatch.setenv("HARMONIC_REMOTE_CACHE_MODE", "off")
    monkeypatch.setattr(
        loaded_dodo, "_MACHINIST_REVIEW_PROFILE", registered_review_profile({})
    )
    loaded_dodo._reviewed_drawings.cache_clear()
    yield loaded_dodo
    loaded_dodo._reviewed_drawings.cache_clear()


# OFF never reaches the action: it yields no task.
REVIEWED_MODES = [MachinistReviewMode.LEARN, MachinistReviewMode.ENFORCE]


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("raise RuntimeError('must not import')\n", MachinistReviewMode.OFF),
        ("MACHINIST_REVIEW = MachinistReviewMode.OFF\n", MachinistReviewMode.OFF),
        (
            "MACHINIST_REVIEW = MachinistReviewMode.ENFORCE\n",
            MachinistReviewMode.ENFORCE,
        ),
        ("MACHINIST_REVIEW = MachinistReviewMode.LEARN\n", MachinistReviewMode.LEARN),
        ("def helper():\n    MACHINIST_REVIEW = 'local'\n", MachinistReviewMode.OFF),
    ],
)
def test_mode_is_read_without_importing(tmp_path, source, expected):
    script = tmp_path / "draw_probe.py"
    script.write_text(source, encoding="utf-8")
    assert mode_for_drawing(script) is expected


@pytest.mark.parametrize(
    "source",
    [
        "MACHINIST_REVIEW = 'enforce'",
        "MACHINIST_REVIEW = True",
        "MACHINIST_REVIEW = MachinistReviewMode.UNKNOWN",
        "MACHINIST_REVIEW = Other.ENFORCE",
        "MACHINIST_REVIEW = choose_mode()",
        "MACHINIST_REVIEW: str = MachinistReviewMode.ENFORCE",
        "if enabled:\n    MACHINIST_REVIEW = MachinistReviewMode.ENFORCE",
        "MACHINIST_REVIEW = MachinistReviewMode.LEARN\nMACHINIST_REVIEW = MachinistReviewMode.ENFORCE",
        "from settings import MACHINIST_REVIEW",
        "def MACHINIST_REVIEW(): pass",
    ],
)
def test_invalid_modes_fail_loud_at_graph_load(tmp_path, source):
    script = tmp_path / "draw_probe.py"
    script.write_text(source + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="MACHINIST_REVIEW must be"):
        mode_for_drawing(script)


def _local_import_closure(entry: Path) -> set[str]:
    """Unlike the CAD recipe walker, include non-underscore review modules too."""
    scripts = entry.parent
    found = set()
    pending = [entry]
    while pending:
        path = pending.pop()
        if path.name in found or path.name in RECIPE_SKIP_MODULES:
            continue
        found.add(path.name)
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module.split(".")[0]]
            for name in names:
                local = scripts / f"{name}.py"
                # Registry is only used by interactive name/--all selectors;
                # the leaf supplies PDF, kind and name. The ASSEMBLY.md
                # generator keys a review by the section it renders, through
                # dodo._machinist_review_fitup_text (rule 22). The traveler
                # module runs only for --kind traveler, which keys no drawing.
                # Cache lifetimes and API-key routing change no verdict
                # (pinned below).
                if local.is_file() and name not in {
                    "_drawing_registry", "ha_assembly_package", "machinist_review_traveler",
                    "machinist_review_cache_ttl", "machinist_review_credentials",
                }:
                    pending.append(local)
    return found


def test_declared_review_modules_equal_the_real_import_closure(dodo):
    assert _local_import_closure(dodo.SCRIPTS_DIR / "machinist_review.py") == set(
        dodo._MACHINIST_REVIEW_MODULES
    )


def test_cache_lifetime_module_holds_only_cache_lifetimes():
    """``machinist_review_cache_ttl`` is imported by the transport but left out
    of every review key: a provider cache lifetime changes no verdict. Pin it
    to exactly its two literal settings so it cannot become an unkeyed home for
    anything a reviewer reads (prompt text, model, effort, tools)."""
    import machinist_review_cache_ttl as lifetimes

    source = REPO_ROOT / "cad" / "scripts" / "machinist_review_cache_ttl.py"
    body = ast.parse(source.read_text(encoding="utf-8")).body
    assert isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
    assignments = body[1:]
    assert all(
        isinstance(node, ast.Assign) and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
        for node in assignments
    ), "only top-level literal assignments: no imports, functions or logic"
    assert [node.targets[0].id for node in assignments] == [
        "OMP_CACHE_RETENTION", "CLAUDE_CODE_CACHE_TTL_ENV",
    ]
    for node in assignments:
        ast.literal_eval(node.value)
    assert lifetimes.OMP_CACHE_RETENTION in {"short", "long"}
    assert set(lifetimes.CLAUDE_CODE_CACHE_TTL_ENV) == {
        "CLAUDE_CODE_PROMPT_CACHE_TTL", "CLAUDE_CODE_MESSAGES_PROMPT_CACHE_TTL",
    }
    assert set(lifetimes.CLAUDE_CODE_CACHE_TTL_ENV.values()) <= {"5m", "1h"}


def test_cache_lifetime_edit_rekeys_no_review(inputs):
    dodo = inputs.module
    before = _review_key(dodo, "probe")
    lifetimes = inputs.scripts / "machinist_review_cache_ttl.py"
    lifetimes.write_text('OMP_CACHE_RETENTION = "long"\n', encoding="utf-8")
    assert str(lifetimes.resolve()) not in dodo._machinist_review_file_deps("probe")
    assert _review_key(dodo, "probe") == before


# The API-key pool may import only these: no review module, prompt, config or
# drawing input can reach it, so what it decides is which key pays, never what
# a reviewer reads.
_CREDENTIAL_IMPORTS = {
    "__future__", "contextlib", "dataclasses", "hashlib", "json", "os", "pathlib",
    "re", "stat", "tempfile", "time", "filelock", "_telemetry",
    "msvcrt", "ntsecuritycon", "win32api", "win32con", "win32security",
}


def test_credential_pool_module_stays_verdict_free():
    """``machinist_review_credentials`` is imported by the transport but left
    out of every review key: it claims and rotates API keys. Pin its imports
    and its top-level surface so it cannot become an unkeyed home for anything
    a reviewer reads (prompt text, model, effort, tools, sheets)."""
    source = REPO_ROOT / "cad" / "scripts" / "machinist_review_credentials.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add((node.module or "").split(".")[0])
    assert imported <= _CREDENTIAL_IMPORTS, sorted(imported - _CREDENTIAL_IMPORTS)
    surface = {}
    for index, node in enumerate(tree.body):
        if index == 0 and isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        if isinstance(node, ast.Assign) and all(isinstance(t, ast.Name) for t in node.targets):
            surface.update((target.id, ()) for target in node.targets)
            continue
        if isinstance(node, ast.FunctionDef):
            surface[node.name] = ()
            continue
        assert isinstance(node, ast.ClassDef), (
            f"unexpected top-level {type(node).__name__} at line {node.lineno}"
        )
        surface[node.name] = tuple(
            member.name if isinstance(member, ast.FunctionDef) else member.target.id
            for member in node.body
            if isinstance(member, ast.FunctionDef)
            or isinstance(member, ast.AnnAssign) and isinstance(member.target, ast.Name)
        )
        assert len(surface[node.name]) == len(node.body), f"unexpected member in {node.name}"
    assert surface == {
        "_LABEL": (),
        "Credential": ("id", "api_key", "quota_group", "fingerprint"),
        "_windows_acl": (), "_private_json": (), "_credentials": (), "_directory": (),
        "CredentialPool": (
            "__init__", "redact", "_fresh", "_state", "_validate_state", "claim", "unavailable",
        ),
    }
    # "system" is left out: the Windows ACL code names the SYSTEM account.
    words = re.compile(r"\b(?:model|effort|prompt|tools?|sheets?|rubric)\b", re.IGNORECASE)
    assert not [
        node.value for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
        and words.search(node.value)
    ]


def test_credential_pool_edit_rekeys_no_review(inputs):
    dodo = inputs.module
    before = _review_key(dodo, "probe")
    pool = inputs.scripts / "machinist_review_credentials.py"
    pool.write_text("# a different key-count rule\n", encoding="utf-8")
    assert str(pool.resolve()) not in dodo._machinist_review_file_deps("probe")
    assert _review_key(dodo, "probe") == before


def test_assembly_review_keys_on_its_rendered_fitup_section(dodo, monkeypatch, tmp_path):
    """Rule 22: the review reads its package's ASSEMBLY.md section, so the
    rendered text keys it, not the code and config that print it."""
    import ha_assembly_package

    assert dodo._steps_in_document() == ha_assembly_package.STEPS_IN_DOCUMENT
    monkeypatch.setattr(dodo, "REPORTS", tmp_path)
    stem = "mg_magnifier_assembly"
    monkeypatch.setattr(dodo, "_steps_in_document", lambda: ())
    assert dodo._machinist_review_fitup_text(stem) is None

    monkeypatch.setattr(dodo, "_steps_in_document", lambda: ("mg-magnifier",))
    deps = dodo._machinist_review_key_deps(stem)
    fitup = dodo._machinist_review_fitup_text(stem)
    assert str(fitup) in deps
    assert fitup.read_text(encoding="utf-8") == "\n".join(
        ha_assembly_package.fitup_lines("mg-magnifier")
    ).strip()
    assert not {"mg_magnifier_assembly_sheet.py", "_config.py"} & {Path(d).name for d in deps}


def test_leaf_command_runs_three_blind_reviews(inputs, monkeypatch):
    import sys

    spec = importlib.util.spec_from_file_location(
        "_leaf_review", REPO_ROOT / "cad" / "scripts" / "machinist_review.py"
    )
    review = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, review)
    spec.loader.exec_module(review)
    calls = []

    def clean_review(package, **kwargs):
        calls.append(package)
        return SimpleNamespace(
            verdict={
                "verdict": "SHIP",
                "summary": "No findings.",
                **{category: [] for category in review.FINDING_KEYS},
            },
            error=None,
            blind=True,
            passed=True,
            sheet_count=1,
            extra={"inspection_proven": True},
        )

    monkeypatch.setattr(review, "review_package", clean_review)
    command = inputs.module._machinist_review_command(
        "probe", inputs.module._machinist_review_profile()
    )
    assert review.main(command[2:]) == 0
    assert len(calls) == 3
    aggregate = inputs.module._read_machinist_aggregate("probe")
    assert aggregate["verdict"] == "SHIP"
    assert aggregate["error"] is None


def test_explicit_pdf_command_cannot_select_a_registry_package(dodo):
    stem = "pd_platen_guide"
    command = dodo._machinist_review_command(stem, dodo._machinist_review_profile())
    assert command[0] == dodo.sys.executable
    assert command[2:] == [
        "--pdf",
        str(dodo.DRAWINGS_BY_NAME[stem].outputs["pdf"]),
        "--name",
        stem,
        "--kind",
        "part",
        "--runs",
        "3",
        "--report-dir",
        str(dodo._machinist_review_dir(stem)),
        "--reviewer",
        "claude",
        "--model",
        "claude-opus-5-5",
        "--effort",
        "medium",
        "--judge-reviewer",
        "claude",
        "--judge-model",
        "claude-opus-5-5",
        "--judge-effort",
        "medium",
    ]


@pytest.fixture
def inputs(dodo, tmp_path, monkeypatch):
    root = tmp_path / "repo"
    scripts = root / "cad" / "scripts"
    prompts = scripts / "prompts"
    prompts.mkdir(parents=True)
    (root / "pyproject.toml").write_text(
        '[project]\ndependencies = ["claude-agent-sdk==0.1.0"]\n',
        encoding="utf-8",
    )
    (root / "uv.lock").write_text(
        '[[package]]\nname = "claude-agent-sdk"\nversion = "0.1.0"\n',
        encoding="utf-8",
    )
    for name in dodo._MACHINIST_REVIEW_MODULES:
        (scripts / name).write_text("# review code\n", encoding="utf-8")
    (scripts / "_drawing_diff.py").write_text("# unused PDF diff\n", encoding="utf-8")
    pairing = root / "cad" / "comparisons" / "tools" / "release_diff.py"
    pairing.parent.mkdir(parents=True)
    pairing.write_text("# release identity pairing\n", encoding="utf-8")
    for name in (
        "machinist_review_part.md",
        "machinist_review_assembly.md",
        "machinist_review_traveler.md",
        "machinist_review_part_severity.md",
        "machinist_review_assembly_severity.md",
        "machinist_review_traveler_severity.md",
        "machinist_review_schema.json",
        "machinist_review_judge.md",
        "machinist_review_judge_schema.json",
    ):
        (prompts / name).write_text("{}", encoding="utf-8")
    guidelines = root / "cad" / "docs" / "drawing-guidelines.md"
    guidelines.parent.mkdir()
    guidelines.write_text(
        "---\nmajor_version: 1\n---\n# Guidelines\n\nRule 1.\n", encoding="utf-8"
    )
    traveler_guidelines = root / "cad" / "docs" / "traveler-guidelines.md"
    traveler_guidelines.write_text(
        "---\nmajor_version: 1\n---\n# Traveler Guidelines\n\nRule T1.\n",
        encoding="utf-8",
    )
    config = root / "cad" / "config"
    (config / "parts").mkdir(parents=True)
    (config / "assemblies").mkdir()
    (config / "exceptions").mkdir()
    for name in ("current-identity-map.json", "identity-migration-map.json"):
        (config / name).write_text("{}", encoding="utf-8")
    exception = config / "exceptions" / "probe.yaml"
    exception.write_text("machinist_exceptions: []\n", encoding="utf-8")
    pdf = root / "cad" / "out" / "pdf" / "probe.pdf"
    pdf.parent.mkdir(parents=True)
    pdf.write_bytes(b"PDF fixture")
    draw = scripts / "draw_probe.py"
    draw.write_text("# LEARN by default\n", encoding="utf-8")
    registry = scripts / "_drawing_registry.py"
    registry.write_text("# unrelated registry row\n", encoding="utf-8")
    spec = SimpleNamespace(
        outputs={"pdf": pdf},
        source_kind="part",
        script=draw,
    )
    monkeypatch.setattr(dodo, "REPO_ROOT", root)
    monkeypatch.setattr(dodo, "SCRIPTS_DIR", scripts)
    monkeypatch.setattr(dodo, "CONFIG_DIR", config)
    monkeypatch.setattr(dodo, "REPORTS", root / "cad" / "out" / "reports")
    monkeypatch.setattr(dodo, "CAD_OUT", root / "cad" / "out")
    monkeypatch.setattr(dodo, "DRAWINGS_BY_NAME", {"probe": spec})
    monkeypatch.setattr(dodo._cache, "REPO_ROOT", root)
    return SimpleNamespace(
        module=dodo,
        root=root,
        scripts=scripts,
        pdf=pdf,
        guidelines=guidelines,
        traveler_guidelines=traveler_guidelines,
        exception=exception,
        prompts=prompts,
        draw=draw,
        registry=registry,
        spec=spec,
    )


def _review_key(dodo, stem="probe", label=None):
    return dodo._machinist_review_cache_key(
        stem, dodo._machinist_review_profile(), label
    )


def test_key_changes_only_with_review_inputs(inputs):
    dodo = inputs.module

    def key():
        return _review_key(dodo)

    initial = key()
    # The guidelines enter through their major-version sidecar, which every
    # key computation rewrites from the guidelines themselves; the tests below
    # change the version instead.
    sidecar = Path(dodo._drawing_guidelines_version_dep())
    changed_inputs = [
        Path(path) for path in dodo._machinist_review_file_deps("probe")
        if Path(path) != sidecar
    ]
    for path in changed_inputs:
        before = path.read_bytes()
        path.write_bytes(before + b"\nchanged: true\n")
        assert key() != initial, path
        path.write_bytes(before)
    inputs.registry.write_text("# registry changes do not affect explicit PDFs\n")
    inputs.draw.write_text("MACHINIST_REVIEW = MachinistReviewMode.ENFORCE\n")
    assert key() == initial
    inputs.exception.unlink()
    assert key() != initial
    inputs.spec.source_kind = "assembly"
    assert key() != initial


def _set_guidelines(inputs, head, body="# Guidelines\n\nRule 1.\n"):
    inputs.guidelines.write_text(head + body, encoding="utf-8")


def test_guidelines_key_the_review_by_major_version_only(inputs, monkeypatch):
    dodo = inputs.module
    monkeypatch.setattr(dodo, "_drawing_order", lambda: ["probe"])
    inputs.draw.write_text("MACHINIST_REVIEW = MachinistReviewMode.LEARN\n")
    dodo._reviewed_drawings.cache_clear()
    task = next(dodo._machinist_review_tasks())
    dodo._reviewed_drawings.cache_clear()
    sidecar = Path(dodo._drawing_guidelines_version_dep())
    # doit sees the version sidecar, never the guidelines' bytes.
    assert str(inputs.guidelines.resolve()) not in task["file_dep"]
    assert str(sidecar) in task["file_dep"]
    initial, stamp = _review_key(dodo), sidecar.stat().st_mtime_ns

    _set_guidelines(inputs, "---\n# reworded\nmajor_version: 1\n---\n", "# New text\n")
    assert _review_key(dodo) == initial
    assert sidecar.stat().st_mtime_ns == stamp  # doit's stat fast path holds

    _set_guidelines(inputs, "---\nmajor_version: 2\n---\n")
    bumped = _review_key(dodo)
    assert bumped != initial
    inputs.spec.source_kind = "assembly"
    assert _review_key(dodo) != bumped  # still a full key, not the version alone


def test_bumped_guidelines_rekey_every_review(inputs):
    dodo = inputs.module
    other = SimpleNamespace(
        outputs={"pdf": inputs.pdf}, source_kind="assembly", script=inputs.draw,
    )
    dodo.DRAWINGS_BY_NAME["other_assembly"] = other
    stems = ("probe", "other_assembly")
    before = {stem: _review_key(dodo, stem) for stem in stems}
    _set_guidelines(inputs, "---\nmajor_version: 2\n---\n")
    after = {stem: _review_key(dodo, stem) for stem in stems}
    assert all(after[stem] != before[stem] for stem in stems)


def test_traveler_inputs_do_not_rekey_drawing_reviews(inputs):
    dodo = inputs.module
    before = _review_key(dodo, "probe")
    (inputs.prompts / "machinist_review_traveler.md").write_text(
        "updated traveler reviewer prompt\n", encoding="utf-8"
    )
    (inputs.prompts / "machinist_review_traveler_severity.md").write_text(
        "updated traveler severity\n", encoding="utf-8"
    )
    inputs.traveler_guidelines.write_text(
        "---\nmajor_version: 2\n---\n# Traveler v2\n", encoding="utf-8"
    )
    traveler_module = inputs.scripts / "machinist_review_traveler.py"
    traveler_module.write_text("# traveler-only review code, edited\n", encoding="utf-8")
    deps = dodo._machinist_review_file_deps("probe")
    assert str(traveler_module.resolve()) not in deps
    assert _review_key(dodo, "probe") == before


def test_traveler_module_stays_off_the_drawing_review_path():
    """The traveler module is excluded from _MACHINIST_REVIEW_MODULES (it
    keys no drawing review), so machinist_review.py may import it only inside
    a function body, on the traveler path."""
    source = REPO_ROOT / "cad" / "scripts" / "machinist_review.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    top_level = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            top_level.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            top_level.add(node.module.split(".")[0])
    assert "machinist_review_traveler" not in top_level


@pytest.mark.parametrize(
    "head",
    ["", "---\nversion: 1\n---\n", "---\nmajor_version: '1'\n---\n",
     "---\nmajor_version: 1.0\n---\n"],
    ids=["no-frontmatter", "missing", "string", "float"],
)
def test_review_key_refuses_guidelines_without_an_integer_major_version(inputs, head):
    _set_guidelines(inputs, head)
    with pytest.raises(ValueError, match="major_version|frontmatter"):
        _review_key(inputs.module)


def _export_sheet(path, line_end, created):
    """One sheet as SolidWorks exports it: same marks, new time, ID and offsets."""
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, NameObject

    writer = PdfWriter()
    page = writer.add_blank_page(width=200, height=100)
    content = DecodedStreamObject()
    content.set_data(f"2 w 20 50 m {line_end} 50 l S".encode())
    page[NameObject("/Contents")] = writer._add_object(content)
    writer.add_metadata({"/CreationDate": created, "/ModDate": created})
    with path.open("wb") as stream:
        writer.write(stream)


def test_rebuilt_sheet_with_the_same_ink_keeps_its_review_key(inputs):
    dodo = inputs.module
    _export_sheet(inputs.pdf, 150, "D:20261112094451-08'00'")
    first_bytes = inputs.pdf.read_bytes()
    first = _review_key(dodo)
    _export_sheet(inputs.pdf, 150, "D:20261112174226-08'00'")
    assert inputs.pdf.read_bytes() != first_bytes
    assert _review_key(dodo) == first
    _export_sheet(inputs.pdf, 151, "D:20261112174226-08'00'")
    assert _review_key(dodo) != first


@pytest.mark.parametrize(
    "relative_path",
    [
        # A dependency release changes transport, not the verdict (#2882).
        "pyproject.toml",
        "uv.lock",
        "cad/scripts/_drawing_diff.py",
        "cad/comparisons/tools/release_diff.py",
        "cad/config/current-identity-map.json",
        "cad/config/identity-migration-map.json",
    ],
)
def test_non_review_inputs_do_not_rekey_review(inputs, relative_path):
    dodo = inputs.module
    path = inputs.root / relative_path
    assert str(path.resolve()) not in dodo._machinist_review_file_deps("probe")
    initial = _review_key(dodo)
    path.write_bytes(path.read_bytes() + b"\nchanged non-review input\n")
    assert _review_key(dodo) == initial


def test_key_tracks_only_selected_kind_severity_contract(inputs):
    dodo = inputs.module

    def key():
        return _review_key(dodo)

    for selected, opposite in (("part", "assembly"), ("assembly", "part")):
        inputs.spec.source_kind = selected
        initial = key()
        for kind in (selected, opposite):
            path = inputs.prompts / f"machinist_review_{kind}_severity.md"
            before = path.read_bytes()
            path.write_bytes(before + b"\nchanged: true\n")
            if kind == selected:
                assert key() != initial, path
            else:
                assert key() == initial, path
            path.write_bytes(before)
            assert key() == initial


def test_review_keys_exclude_the_shared_recipe_skip_set(inputs, monkeypatch):
    dodo = inputs.module
    for name in RECIPE_SKIP_MODULES:
        (inputs.scripts / name).write_text("# observation-only infrastructure\n")
    deps = dodo._machinist_review_file_deps("probe")
    assert {Path(path).name for path in deps}.isdisjoint(RECIPE_SKIP_MODULES)
    initial = _review_key(dodo)
    # An inert import entering the explicit manifest must still follow the
    # recipe policy instead of accidentally charging for another review.
    monkeypatch.setattr(
        dodo,
        "_MACHINIST_REVIEW_MODULES",
        (*dodo._MACHINIST_REVIEW_MODULES, *sorted(RECIPE_SKIP_MODULES)),
    )
    assert dodo._machinist_review_file_deps("probe") == deps
    for name in RECIPE_SKIP_MODULES:
        (inputs.scripts / name).write_text("# logging-only edit must not re-review\n")
        assert _review_key(dodo) == initial


def test_assembly_exception_register_keeps_the_assembly_suffix(inputs):
    """Assembly exception registers keep ``-assembly`` (#3663), matching
    necessity/; the assembly build contract is never a review file_dep."""
    dodo = inputs.module
    inputs.spec.source_kind = "assembly"
    dodo.DRAWINGS_BY_NAME["probe_assembly"] = inputs.spec
    register = dodo.CONFIG_DIR / "exceptions" / "probe-assembly.yaml"
    register.write_text("machinist_exceptions: []\n", encoding="utf-8")
    contract = dodo.CONFIG_DIR / "assemblies" / "probe.yaml"
    contract.write_text("number: MHA-XX-00\n", encoding="utf-8")
    deps = set(dodo._machinist_review_file_deps("probe_assembly"))
    assert str(register.resolve()) in deps
    assert str(contract.resolve()) not in deps


def test_exception_register_keys_its_own_review_only(inputs):
    dodo = inputs.module
    inputs.exception.unlink()
    before = _review_key(dodo)
    # Build-contract part YAML is not a review dep; unrelated exception registers
    # are not either.
    part_row = dodo.CONFIG_DIR / "parts" / "probe.yaml"
    part_row.write_text("probe: {number: MHA-XX-01}\n", encoding="utf-8")
    other = dodo.CONFIG_DIR / "exceptions" / "other-part.yaml"
    other.write_text("machinist_exceptions: []\n", encoding="utf-8")
    assert _review_key(dodo) == before
    assert str(part_row.resolve()) not in dodo._machinist_review_file_deps("probe")
    own = dodo.CONFIG_DIR / "exceptions" / "probe.yaml"
    own.write_text("machinist_exceptions: []\n", encoding="utf-8")
    assert str(own.resolve()) in dodo._machinist_review_file_deps("probe")
    assert _review_key(dodo) != before


def test_necessity_register_keys_its_own_review_only(inputs):
    dodo = inputs.module
    before = _review_key(dodo)
    other = dodo.CONFIG_DIR / "necessity" / "other-part.yaml"
    other.parent.mkdir(parents=True)
    other.write_text("necessity: []\n")
    assert _review_key(dodo) == before
    own = dodo.CONFIG_DIR / "necessity" / "probe.yaml"
    own.write_text("necessity: []\n")
    assert str(own.resolve()) in dodo._machinist_review_file_deps("probe")
    assert _review_key(dodo) != before


def test_mode_and_input_set_changes_invalidate_doit_but_not_the_verdict_key(
    inputs,
    monkeypatch,
):
    dodo = inputs.module
    monkeypatch.setattr(dodo, "_drawing_order", lambda: ["probe"])
    inputs.draw.write_text("MACHINIST_REVIEW = MachinistReviewMode.LEARN\n")

    current, saved = _review_freshness(dodo, {})
    assert not current
    assert _review_freshness(dodo, saved)[0]
    key = _review_key(dodo)
    inputs.draw.write_text("MACHINIST_REVIEW = MachinistReviewMode.ENFORCE\n")
    current, enforced_saved = _review_freshness(dodo, saved)
    assert not current
    assert _review_key(dodo) == key
    inputs.exception.unlink()
    assert not _review_freshness(dodo, enforced_saved)[0]


def _review_freshness(dodo, values):
    """Exercise doit's configure/evaluate/success-save lifecycle without actions."""
    dodo._reviewed_drawings.cache_clear()
    task = dict_to_task(next(dodo._machinist_review_tasks()))
    checker, args, kwargs = task.uptodate[0]
    assert task.value_savers, "config_changed must register its successful-run saver"
    current = checker(task, values, *args, **kwargs)
    task.save_extra_values()
    return current, dict(task.values)


@pytest.fixture
def review_freshness(inputs, monkeypatch):
    monkeypatch.setattr(inputs.module, "_drawing_order", lambda: ["probe"])
    inputs.draw.write_text(
        "MACHINIST_REVIEW = MachinistReviewMode.LEARN\n", encoding="utf-8"
    )
    return lambda values: _review_freshness(inputs.module, values)


@pytest.mark.parametrize(("field", "value"), PROFILE_CHANGES)
def test_each_resolved_field_rekeys_review_and_invalidates_local_freshness(
    inputs, monkeypatch, review_freshness, field, value
):
    dodo = inputs.module
    label = "check:machinist_review:probe"
    defaults = registered_review_profile({})
    initial = _review_key(dodo, label=label)
    current, saved = review_freshness({})
    assert not current
    assert review_freshness(saved)[0]
    # Isolate exactly one field, including each backend independently. A model's
    # availability is a provider concern, not a reason to normalize its key.
    changed = defaults._replace(**{field: value})
    assert {
        name for name in PROFILE_FIELDS
        if getattr(defaults, name) != getattr(changed, name)
    } == {field}
    monkeypatch.setattr(dodo, "_MACHINIST_REVIEW_PROFILE", changed)
    assert _review_key(dodo, label=label) != initial
    current, changed_saved = review_freshness(saved)
    assert not current
    assert review_freshness(changed_saved)[0]
    command = dodo._machinist_review_command("probe", changed)
    for name, selected in changed._asdict().items():
        option = "--" + ENV_FIELDS[name].lower().replace("_", "-")
        assert command[command.index(option) + 1] == selected
    # Returning to the old profile must not reuse the newer profile's stamp.
    monkeypatch.setattr(dodo, "_MACHINIST_REVIEW_PROFILE", defaults)
    assert _review_key(dodo, label=label) == initial
    assert not review_freshness(changed_saved)[0]


def test_explicit_default_profile_has_the_same_key_and_local_freshness(
    inputs, monkeypatch, review_freshness
):
    dodo = inputs.module
    defaults = registered_review_profile({})
    explicit = registered_review_profile({
        ENV_PREFIX + ENV_FIELDS[field]: value
        for field, value in defaults._asdict().items()
    })
    assert explicit == defaults
    label = "check:machinist_review:probe"
    initial = _review_key(dodo, label=label)
    current, saved = review_freshness({})
    assert not current
    monkeypatch.setattr(dodo, "_MACHINIST_REVIEW_PROFILE", explicit)
    assert _review_key(dodo, label=label) == initial
    assert review_freshness(saved)[0]


@pytest.mark.parametrize(("field", "value"), PROFILE_CHANGES)
def test_reviewer_selection_does_not_rekey_real_native_leaves(
    dodo, monkeypatch, field, value
):
    stem = "sm_summing_lever"
    part = next(
        path for path in dodo.part_scripts() if path.stem == f"build_{stem}"
    )
    rows = [
        (f"part:{stem}", dodo._part_file_deps(part, stem)),
        (f"drawing:{stem}", dodo._drawing_file_deps(stem)),
    ]
    config_path = str(dodo.SCRIPTS_DIR / "machinist_review_config.py")
    # Even a native dependency on the canonical config source must get the
    # plain content digest, never the review-only contextual selection.
    rows.append(("part:config_probe", [config_path]))
    initial = [dodo._cache_key(deps, label) for label, deps in rows]
    plain = [
        dodo._cache.cache_key(deps, dodo.ContentChecker._digest)
        for _label, deps in rows
    ]
    assert initial == plain
    monkeypatch.setattr(
        dodo, "_MACHINIST_REVIEW_PROFILE",
        registered_review_profile({})._replace(**{field: value}),
    )
    assert [dodo._cache_key(deps, label) for label, deps in rows] == initial


@pytest.mark.parametrize("manifest", ["pyproject.toml", "uv.lock"])
def test_dependency_manifest_edits_rekey_neither_review_nor_native_geometry(
    dodo, monkeypatch, manifest
):
    stem = "sm_summing_lever"
    part = next(
        path for path in dodo.part_scripts() if path.stem == f"build_{stem}"
    )
    rows = [
        (f"part:{stem}", dodo._part_file_deps(part, stem)),
        (f"drawing:{stem}", dodo._drawing_file_deps(stem)),
    ]
    initial = [dodo._cache_key(deps, label) for label, deps in rows]
    review_key = _review_key(dodo, stem)
    manifest_path = (dodo.REPO_ROOT / manifest).resolve()
    original_digest = dodo.ContentChecker._digest

    def changed_manifest_digest(path):
        source = original_digest(path)
        if Path(path).resolve() == manifest_path:
            return source + "-changed-dependency-manifest"
        return source

    # Simulate a manifest-only content change without touching this checkout.
    monkeypatch.setattr(
        dodo.ContentChecker, "_digest", staticmethod(changed_manifest_digest)
    )
    assert _review_key(dodo, stem) == review_key
    assert [dodo._cache_key(deps, label) for label, deps in rows] == initial


@pytest.mark.parametrize(
    ("environment", "expected"),
    [
        ({}, ReviewProfile(
            "claude", "claude-opus-5-5", "medium",
            "claude", "claude-opus-5-5", "medium",
        )),
        ({
            "HARMONIC_MACHINIST_MODEL": "provider/reviewer:v1",
            "HARMONIC_MACHINIST_EFFORT": "high",
            "HARMONIC_MACHINIST_JUDGE_REVIEWER": "claude",
            "HARMONIC_MACHINIST_JUDGE_MODEL": "provider/judge:v2",
            "HARMONIC_MACHINIST_JUDGE_EFFORT": "xhigh",
        }, ReviewProfile(
            "claude", "provider/reviewer:v1", "high",
            "claude", "provider/judge:v2", "xhigh",
        )),
    ],
)
def test_registered_backend_fallback_and_explicit_stage_precedence(
    environment, expected
):
    assert registered_review_profile(environment) == expected


@pytest.mark.parametrize(("field", "value"), PROFILE_CHANGES)
def test_explicit_model_and_effort_overrides_are_stage_local(field, value):
    defaults = registered_review_profile({})
    selected = registered_review_profile({ENV_PREFIX + ENV_FIELDS[field]: value})
    assert selected == defaults._replace(**{field: value})


@pytest.mark.parametrize("effort", ("high", "max"))
def test_review_configuration_is_explicit_for_both_stages(dodo, monkeypatch, effort):
    profile = registered_review_profile({
        "HARMONIC_MACHINIST_EFFORT": effort,
        "HARMONIC_MACHINIST_JUDGE_EFFORT": effort,
    })
    monkeypatch.setattr(dodo, "_MACHINIST_REVIEW_PROFILE", profile)
    command = dodo._machinist_review_command(
        "sm_summing_lever", dodo._machinist_review_profile()
    )
    assert command[-12:] == [
        "--reviewer", "claude", "--model", "claude-opus-5-5", "--effort", effort,
        "--judge-reviewer", "claude", "--judge-model", "claude-opus-5-5",
        "--judge-effort", effort,
    ]


def test_environment_is_not_reread_between_freshness_key_and_command(
    inputs, monkeypatch, review_freshness
):
    dodo = inputs.module
    label = "check:machinist_review:probe"
    profile = dodo._machinist_review_profile()
    key = _review_key(dodo, label=label)
    command = dodo._machinist_review_command("probe", profile)
    current, saved = review_freshness({})
    assert not current
    for suffix in ENV_FIELDS.values():
        monkeypatch.setenv(ENV_PREFIX + suffix, "invalid-after-import")
    assert dodo._machinist_review_profile() is profile
    assert _review_key(dodo, label=label) == key
    assert dodo._machinist_review_command(
        "probe", dodo._machinist_review_profile()
    ) == command
    assert review_freshness(saved)[0]


def test_registered_profile_uses_environment_only_when_mapping_is_omitted(monkeypatch):
    for suffix in ENV_FIELDS.values():
        monkeypatch.delenv(ENV_PREFIX + suffix, raising=False)
    monkeypatch.setenv("HARMONIC_MACHINIST_MODEL", "claude-fable-5-1")
    assert registered_review_profile() == registered_review_profile({
        "HARMONIC_MACHINIST_MODEL": "claude-fable-5-1",
    })
    assert registered_review_profile({}).model == "claude-opus-5-5"


def test_validation_does_not_reresolve_environment_or_provider_defaults(monkeypatch):
    profile = registered_review_profile({})
    for suffix in ENV_FIELDS.values():
        monkeypatch.setenv(ENV_PREFIX + suffix, "invalid-after-resolution")
    monkeypatch.setitem(DEFAULT_MODELS, "claude", "changed-model")
    monkeypatch.setitem(DEFAULT_EFFORTS, "claude", "invalid-default")
    assert validate_review_profile(profile) is None


@pytest.mark.parametrize("stage", ("", "judge_"))
@pytest.mark.parametrize("model", ("claude-opus-5-5", "claude-fable-5-1"))
def test_claude_xhigh_effort_is_preserved(stage, model):
    profile = registered_review_profile({
        ENV_PREFIX + ENV_FIELDS[stage + "model"]: model,
        ENV_PREFIX + ENV_FIELDS[stage + "effort"]: "xhigh",
    })
    assert getattr(profile, stage + "model") == model
    assert getattr(profile, stage + "effort") == "xhigh"


def test_graph_load_freezes_all_environment_overrides_before_prewarm(
    dodo, monkeypatch
):
    expected = ReviewProfile(
        "claude", "explicit-review", "max",
        "claude", "explicit-judge", "xhigh",
    )
    for field, value in expected._asdict().items():
        monkeypatch.setenv(ENV_PREFIX + ENV_FIELDS[field], value)
    spec = importlib.util.spec_from_file_location(
        "configured_review_dodo", REPO_ROOT / "dodo.py"
    )
    module = importlib.util.module_from_spec(spec)
    prewarmed = []

    def prewarm():
        assert module._MACHINIST_REVIEW_PROFILE == expected
        prewarmed.append(module._MACHINIST_REVIEW_PROFILE)

    monkeypatch.setattr(dodo._cache, "prewarm", prewarm)
    spec.loader.exec_module(module)
    assert prewarmed == [expected]
    frozen = module._machinist_review_profile()
    assert frozen == expected
    for suffix in ENV_FIELDS.values():
        monkeypatch.setenv(ENV_PREFIX + suffix, "invalid-after-import")
    assert module._machinist_review_profile() is frozen


@pytest.mark.parametrize(("field", "value"), INVALID_PROFILE_VALUES)
def test_invalid_profile_fails_graph_load_before_cache_or_native_work(
    dodo, monkeypatch, field, value
):
    for suffix in ENV_FIELDS.values():
        monkeypatch.delenv(ENV_PREFIX + suffix, raising=False)
    variable = ENV_PREFIX + ENV_FIELDS[field]
    monkeypatch.setenv(variable, value)
    monkeypatch.setattr(
        dodo._cache, "prewarm",
        lambda: pytest.fail("invalid review selection reached cache prewarming"),
    )
    spec = importlib.util.spec_from_file_location(
        "invalid_review_dodo", REPO_ROOT / "dodo.py"
    )
    module = importlib.util.module_from_spec(spec)
    with pytest.raises(ValueError, match=variable):
        spec.loader.exec_module(module)


@pytest.mark.parametrize(("field", "value"), PROFILE_CHANGES)
def test_cache_status_probes_the_same_selected_review_key(
    inputs, monkeypatch, field, value
):
    dodo = inputs.module
    label = "check:machinist_review:probe"
    defaults = dodo._machinist_review_profile()
    default_key = _review_key(dodo, label=label)
    profile = defaults._replace(**{field: value})
    monkeypatch.setattr(dodo, "_MACHINIST_REVIEW_PROFILE", profile)
    deps = dodo._machinist_review_file_deps("probe")
    expected = _review_key(dodo, label=label)
    assert expected != default_key
    native_label = "part:config_probe"
    native_deps = [str(inputs.scripts / "machinist_review_config.py")]
    native_key = dodo._cache_key(native_deps, native_label)
    assert native_key == dodo._cache.cache_key(
        native_deps, dodo.ContentChecker._digest
    )
    probed = []
    monkeypatch.setattr(
        dodo, "_cache_rows",
        lambda: [(label, deps), (native_label, native_deps)],
    )
    monkeypatch.setattr(dodo._cache, "probe", lambda key: probed.append(key))
    monkeypatch.setattr(dodo._cache, "last_stored_key", lambda _label: None)
    for suffix in ENV_FIELDS.values():
        monkeypatch.setenv(ENV_PREFIX + suffix, "invalid-after-resolution")
    dodo._cache_status([])
    assert probed == [expected, native_key]



def test_review_telemetry_has_a_stage_resource(dodo):
    assert dodo._stage_name("check:machinist_review:probe") == "check-machinist-review"


@pytest.fixture
def action(inputs, monkeypatch):
    dodo = inputs.module
    original_probe = dodo._probe_cache
    original_store = dodo._cache.store
    original_key = dodo._machinist_review_cache_key
    profile = dodo._machinist_review_profile()
    calls = {"run": 0, "store": 0, "warnings": [], "probe": []}
    state = {"verdict": "SHIP", "error": None, "hit": False, "code": 0}
    monkeypatch.setenv("HARMONIC_EXECUTOR", "farm")
    monkeypatch.setattr(dodo, "_machinist_review_cache_key", lambda *_args: "a" * 64)
    monkeypatch.setattr(
        dodo._telemetry,
        "span",
        lambda *_args, **_kwargs: nullcontext(
            SimpleNamespace(set_attribute=lambda *_args: None)
        ),
    )
    monkeypatch.setattr(dodo._telemetry, "warn", calls["warnings"].append)

    def forbidden(*_args, **_kwargs):
        pytest.fail("review touched COM or dispatched to the farm")

    monkeypatch.setattr(dodo, "_com_seat", forbidden)
    monkeypatch.setattr(dodo, "_farm_build", forbidden)

    def report():
        directory = dodo._machinist_review_dir("probe")
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "probe.aggregate.json").write_text(
            json.dumps(
                {
                    "name": "probe",
                    "kind": "part",
                    "verdict": state["verdict"],
                    "gating_count": 0 if state["verdict"] == "SHIP" else 2,
                    "error": state["error"],
                }
            ),
            encoding="utf-8",
        )

    def probe(_key, outputs, label, _span):
        calls["probe"].append(label)
        if state["hit"]:
            report()
            return "hit"
        return "miss"

    def run(*_args, **_kwargs):
        calls["run"] += 1
        report()
        return state["code"]

    def store(_key, outputs, _label):
        calls["store"] += 1
        assert outputs == [dodo._machinist_review_dir("probe")]
        assert not dodo._machinist_review_stamp("probe").exists()
        return "stored"

    monkeypatch.setattr(dodo, "_probe_cache", probe)
    monkeypatch.setattr(dodo, "_run_subprocess", run)
    monkeypatch.setattr(dodo._cache, "store", store)
    return SimpleNamespace(
        dodo=dodo,
        calls=calls,
        state=state,
        original_probe=original_probe,
        profile=profile,
        original_store=original_store,
        original_key=original_key,
    )


@pytest.fixture
def review_sessions(monkeypatch):
    """Replace only the model-session boundary, not CLI/aggregate consumers."""
    import machinist_review as mr

    seen = []

    def session(package, **kwargs):
        findings = kwargs.get("judge_findings")
        role = "judge" if findings is not None else "reviewer"
        seen.append((role, kwargs["reviewer"], kwargs["model"], kwargs["effort"]))
        claim = {
            "where": "front view", "issue": "hermetic claim", "fix": "check the sheet",
        }
        if findings is None:
            verdict = {
                "verdict": "FIX", "summary": "requires adjudication",
                "blockers": [claim], "over_specification": [], "clarity": [], "minor": [],
            }
        else:
            verdict = {"clusters": [{
                **claim, "category": "blockers", "decision": "rejected",
                "member_ids": [finding["id"] for finding in findings],
                "reason": "The hermetic judge rejects this synthetic claim.",
            }]}
        return replace(
            mr._failed_review(
                package, kwargs["reviewer"], kwargs["model"], kwargs["effort"],
                [mr._sha256(source) for source in package.sources], "unused",
            ),
            verdict=verdict, error=None, passed=findings is not None, sheet_count=1,
            prompt_sha256="hermetic-session", extra={"inspection_proven": True},
        )

    monkeypatch.setattr(mr, "_review_session", session)
    return SimpleNamespace(module=mr, seen=seen)


@pytest.mark.parametrize(
    ("environment", "expected"),
    [
        ({}, ReviewProfile(
            "claude", "claude-opus-5-5", "medium",
            "claude", "claude-opus-5-5", "medium",
        )),
        ({
            "HARMONIC_MACHINIST_MODEL": "explicit-review",
            "HARMONIC_MACHINIST_EFFORT": "high",
            "HARMONIC_MACHINIST_JUDGE_REVIEWER": "claude",
            "HARMONIC_MACHINIST_JUDGE_MODEL": "explicit-judge",
            "HARMONIC_MACHINIST_JUDGE_EFFORT": "low",
        }, ReviewProfile(
            "claude", "explicit-review", "high", "claude", "explicit-judge", "low",
        )),
        ({
            "HARMONIC_MACHINIST_EFFORT": "max",
            "HARMONIC_MACHINIST_JUDGE_EFFORT": "max",
        }, ReviewProfile(
            "claude", "claude-opus-5-5", "max", "claude", "claude-opus-5-5", "max",
        )),
    ],
)
def test_registered_selection_reaches_real_cli_reviewers_and_judge(
    action, review_sessions, monkeypatch, environment, expected
):
    dodo = action.dodo
    # Replacing the process snapshot simulates a newly imported dodo, rather
    # than depending on forbidden ambient environment rereads after import.
    profile = registered_review_profile(environment)
    assert profile == expected
    monkeypatch.setattr(dodo, "_MACHINIST_REVIEW_PROFILE", profile)
    monkeypatch.setattr(dodo, "_drawing_order", lambda: ["probe"])
    monkeypatch.setattr(
        dodo, "mode_for_drawing", lambda _script: MachinistReviewMode.ENFORCE
    )
    task = next(dodo._machinist_review_tasks())
    # Each task captures one profile for freshness, command and key, even if a
    # later process configuration or the ambient environment changes.
    for suffix in ENV_FIELDS.values():
        monkeypatch.setenv(ENV_PREFIX + suffix, "invalid-after-snapshot")
    monkeypatch.setattr(
        dodo, "_MACHINIST_REVIEW_PROFILE", profile._replace(model="later-model")
    )
    keyed_profiles = []
    monkeypatch.setattr(
        dodo, "_machinist_review_cache_key",
        lambda stem, profile, label: keyed_profiles.append(profile) or "a" * 64,
    )

    def run(command, *_args, **_kwargs):
        return review_sessions.module.main(command[2:])

    monkeypatch.setattr(dodo, "_run_subprocess", run)
    execute, arguments = task["actions"][0]
    execute(*arguments)
    assert keyed_profiles == [profile]
    reviewer = expected[:3]
    judge = expected[3:]
    assert sorted(review_sessions.seen) == sorted([
        ("reviewer", *reviewer), ("reviewer", *reviewer), ("reviewer", *reviewer),
        ("judge", *judge),
    ])
    aggregate = dodo._read_machinist_aggregate("probe")
    assert (aggregate["reviewer"], aggregate["model"], aggregate["effort"]) == reviewer
    assert tuple(
        aggregate["judge"][name] for name in ("reviewer", "model", "effort")
    ) == judge
    assert aggregate["judge"]["skipped"] is False
    assert aggregate["verdict"] == "SHIP"
    assert dodo._machinist_review_stamp("probe").is_file()


@pytest.mark.parametrize(
    ("flags", "reviewer", "judge"),
    [
        ([], ("claude", "claude-opus-5-5", "medium"),
         ("claude", "claude-opus-5-5", "medium")),
        (["--model", "explicit-review", "--effort", "high",
          "--judge-reviewer", "claude", "--judge-model", "explicit-judge",
          "--judge-effort", "low"],
         ("claude", "explicit-review", "high"), ("claude", "explicit-judge", "low")),
    ],
)
def test_standalone_cli_ignores_all_registered_environment_overrides(
    inputs, review_sessions, monkeypatch, tmp_path, flags, reviewer, judge
):
    for suffix in ENV_FIELDS.values():
        monkeypatch.setenv(ENV_PREFIX + suffix, "invalid-for-registered-gate")
    assert review_sessions.module.main([
        "--pdf", str(inputs.pdf), "--name", "probe", "--kind", "part",
        "--report-dir", str(tmp_path / "standalone"), *flags,
    ]) == 0
    assert sorted(review_sessions.seen) == sorted([
        ("reviewer", *reviewer), ("reviewer", *reviewer), ("reviewer", *reviewer),
        ("judge", *judge),
    ])


@pytest.mark.parametrize(
    ("profile", "error"),
    [
        (None, "ReviewProfile"),
        ("codex", "ReviewProfile"),
        (registered_review_profile({})._asdict(), "ReviewProfile"),
        (tuple(registered_review_profile({})), "ReviewProfile"),
        *[
            (
                registered_review_profile({})._replace(**{field: value}),
                ENV_PREFIX + ENV_FIELDS[field],
            )
            for field, value in INVALID_PROFILE_VALUES
        ],
        *[
            (
                registered_review_profile({})._replace(**{field: None}),
                ENV_PREFIX + ENV_FIELDS[field],
            )
            for field in PROFILE_FIELDS
        ],
    ],
)
def test_direct_action_rejects_unresolved_or_invalid_profile_before_work(
    action, monkeypatch, profile, error
):
    dodo = action.dodo
    stamp = dodo._machinist_review_stamp("probe")
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.write_text("prior success")
    directory = dodo._machinist_review_dir("probe")
    directory.mkdir(parents=True)
    evidence = directory / "prior-evidence.json"
    evidence.write_text("prior evidence")

    def forbidden(*_args, **_kwargs):
        pytest.fail("invalid action profile performed review work")

    monkeypatch.setattr(dodo, "_machinist_review_dir", forbidden)
    monkeypatch.setattr(dodo, "_machinist_review_file_deps", forbidden)
    monkeypatch.setattr(dodo, "_probe_cache", forbidden)
    monkeypatch.setattr(dodo, "_run_subprocess", forbidden)
    monkeypatch.setattr(dodo._cache, "store", forbidden)
    with pytest.raises(ValueError, match=error):
        dodo._cached_machinist_review_action(
            "probe", MachinistReviewMode.ENFORCE, profile
        )
    assert stamp.read_text() == "prior success"
    assert evidence.read_text() == "prior evidence"


@pytest.mark.parametrize(("field", "value"), PROFILE_CHANGES)
def test_effective_profile_invalidates_real_freshness_and_cached_action(
    action, review_sessions, monkeypatch, field, value
):
    from doit.task import Stream

    from test_artifact_cache import _BlockBlobService

    dodo = action.dodo
    cache = dodo._cache
    root = dodo.REPO_ROOT
    label = "check:machinist_review:probe"
    monkeypatch.setenv("HARMONIC_REMOTE_CACHE_MODE", "rw")
    monkeypatch.setattr(cache, "_CACHE_OUTPUT_ROOT", root / "cad" / "out")
    monkeypatch.setattr(cache, "_REPORTS", dodo.REPORTS)
    monkeypatch.setattr(cache, "_EVENTS_LOG", dodo.REPORTS / "cache.jsonl")
    monkeypatch.setattr(cache, "_KEYDIR", dodo.REPORTS / "cache-keys")
    monkeypatch.setattr(cache, "_BACKEND", cache._BlobBackend(_BlockBlobService()))
    monkeypatch.setattr(dodo, "_machinist_review_cache_key", action.original_key)
    monkeypatch.setattr(dodo, "_drawing_order", lambda: ["probe"])
    monkeypatch.setattr(
        dodo, "mode_for_drawing", lambda _script: MachinistReviewMode.ENFORCE
    )
    commands = []
    probed_keys = []
    stored_keys = []

    def probe(key, *args):
        probed_keys.append(key)
        return action.original_probe(key, *args)

    def store(key, *args):
        stored_keys.append(key)
        return action.original_store(key, *args)

    monkeypatch.setattr(dodo, "_probe_cache", probe)
    monkeypatch.setattr(cache, "store", store)

    def run(command, *_args, **_kwargs):
        commands.append(command)
        return review_sessions.module.main(command[2:])

    monkeypatch.setattr(dodo, "_run_subprocess", run)

    def registered_task():
        return dict_to_task(next(dodo._machinist_review_tasks()))

    def freshness(task, values):
        check, args, kwargs = task.uptodate[0]
        return check(task, values, *args, **kwargs)

    def execute(previous):
        task = registered_task()
        # Task construction registers config_changed's saver; doit evaluates
        # freshness before execution and saves values only after success.
        assert not freshness(task, previous)
        assert task.execute(Stream(0)) is None
        task.save_extra_values()
        key = _review_key(dodo, label=label)
        return dict(task.values), key, dict(cache._KEY_INPUTS[(label, key)])

    saved, first_key, first_inputs = execute({})
    assert freshness(registered_task(), saved)
    assert len(commands) == 1 and len(review_sessions.seen) == 4
    changed = action.profile._replace(**{field: value})
    assert {
        name for name in PROFILE_FIELDS
        if getattr(action.profile, name) != getattr(changed, name)
    } == {field}
    with monkeypatch.context() as change:
        change.setattr(dodo, "_MACHINIST_REVIEW_PROFILE", changed)
        assert not freshness(registered_task(), saved)
        second_saved, second_key, second_inputs = execute(saved)
        assert first_key != second_key
        assert len(commands) == 2 and len(review_sessions.seen) == 8
        aggregate = dodo._read_machinist_aggregate("probe")
        assert tuple(
            aggregate[name] for name in ("reviewer", "model", "effort")
        ) == changed[:3]
        assert tuple(
            aggregate["judge"][name] for name in ("reviewer", "model", "effort")
        ) == changed[3:]
        for name, selected in changed._asdict().items():
            option = "--" + ENV_FIELDS[name].lower().replace("_", "-")
            assert commands[-1][commands[-1].index(option) + 1] == selected

    reverted = registered_task()
    assert freshness(reverted, saved)
    assert not freshness(reverted, second_saved)
    _, restored_key, _ = execute(second_saved)
    assert restored_key == first_key
    assert len(commands) == 2 and len(review_sessions.seen) == 8
    aggregate = dodo._read_machinist_aggregate("probe")
    assert tuple(
        aggregate[name] for name in ("reviewer", "model", "effort")
    ) == action.profile[:3]
    assert tuple(
        aggregate["judge"][name] for name in ("reviewer", "model", "effort")
    ) == action.profile[3:]
    assert probed_keys == [first_key, second_key, first_key]
    assert stored_keys == [first_key, second_key]
    config_tag = "cad/scripts/machinist_review_config.py"
    assert {path for path in first_inputs if first_inputs[path] != second_inputs[path]} == {
        config_tag,
    }
    assert all((root / path).is_file() for path in first_inputs)
    config_path = str(root / config_tag)
    effective = json.dumps(
        action.profile._asdict(), sort_keys=True, separators=(",", ":")
    )
    source = dodo._canonical_file_md5(config_path)
    assert first_inputs[config_tag] == dodo.hashlib.sha256(
        f"{source}\0{effective}".encode()
    ).hexdigest()
    assert cache.key_input_paths(label, first_key) == sorted(first_inputs)


@pytest.mark.parametrize("verdict", ["SHIP", "FIX", "ERROR"])
@pytest.mark.parametrize("mode", REVIEWED_MODES)
@pytest.mark.parametrize("hit", [False, True])
def test_cached_verdict_policy_and_error_publication(action, verdict, mode, hit):
    action.state.update(verdict=verdict, hit=hit, code=0 if verdict == "SHIP" else 1)
    if mode is MachinistReviewMode.ENFORCE and verdict != "SHIP":
        with pytest.raises(RuntimeError, match=f"{verdict}, gating_count=2"):
            action.dodo._cached_machinist_review_action("probe", mode, action.profile)
    else:
        action.dodo._cached_machinist_review_action("probe", mode, action.profile)
    assert action.calls["run"] == int(not hit)
    assert action.calls["store"] == int(not hit and verdict != "ERROR")
    assert len(action.calls["warnings"]) == int(
        mode is MachinistReviewMode.LEARN and verdict != "SHIP"
    )
    assert action.dodo._machinist_review_stamp("probe").exists() == (
        verdict != "ERROR"
        and not (mode is MachinistReviewMode.ENFORCE and verdict == "FIX")
    )


@pytest.mark.parametrize("executor", ["local", "farm"])
@pytest.mark.parametrize("outcome", ["stored", "error", "provider_error"])
def test_forced_review_uses_shared_refresh_probe_store_and_freshness(
    action, monkeypatch, executor, outcome
):
    dodo = action.dodo
    label = "check:machinist_review:probe"
    reason = "Owner - Refresh cached judgement"
    refreshes = []
    monkeypatch.setenv("HARMONIC_EXECUTOR", executor)
    monkeypatch.setenv("HARMONIC_REMOTE_CACHE_MODE", "rw")
    # The reviewed PDF is offered to carries through a recording fake: rw must
    # reach neither the shared cache nor this machine's Azure credential.
    import _review_carry

    indexed = []
    monkeypatch.setattr(
        _review_carry,
        "index",
        lambda stem, context, key, pdf: indexed.append((stem, key)) or "stored",
    )
    monkeypatch.setattr(
        dodo._cache, "_backend", lambda: pytest.fail("reached the remote cache")
    )
    monkeypatch.setenv(
        "HARMONIC_CACHE_REFRESH", json.dumps({"labels": [label], "reason": reason})
    )
    monkeypatch.setattr(dodo, "_drawing_order", lambda: ["probe"])
    dodo.DRAWINGS_BY_NAME["probe"].script.write_text(
        "MACHINIST_REVIEW = MachinistReviewMode.LEARN\n"
    )
    dodo._reviewed_drawings.cache_clear()
    monkeypatch.setattr(dodo, "_probe_cache", action.original_probe)
    monkeypatch.setattr(dodo._cache, "store", action.original_store)
    monkeypatch.setattr(
        dodo._cache, "restore", lambda *_args: pytest.fail("forced review restored")
    )
    monkeypatch.setattr(
        dodo._cache, "note_refresh", lambda *args: refreshes.append(args)
    )
    monkeypatch.setattr(dodo._cache, "_REFRESH_ETAGS", {(label, "a" * 64): None})

    def publish(_key, outputs, published_label, *, replace_etag=None):
        action.calls["store"] += 1
        assert outputs == [dodo._machinist_review_dir("probe")]
        assert published_label == label
        assert not dodo._machinist_review_stamp("probe").exists()
        return outcome

    monkeypatch.setattr(dodo._cache, "_store", publish)
    task = next(dodo._machinist_review_tasks())
    assert False in task["uptodate"]
    if outcome == "provider_error":
        action.state.update(verdict="ERROR", error="provider unavailable", code=1)
    run, arguments = task["actions"][0]
    if outcome == "stored":
        run(*arguments)
    else:
        expected = "ERROR" if outcome == "provider_error" else "did not store outputs"
        with pytest.raises(RuntimeError, match=expected):
            run(*arguments)
    assert refreshes == [(label, "a" * 64, reason)]
    assert action.calls["run"] == 1
    assert action.calls["store"] == int(outcome != "provider_error")
    assert dodo._machinist_review_stamp("probe").exists() == (outcome == "stored")
    assert not action.calls["warnings"]
    assert indexed == ([("probe", "a" * 64)] if outcome == "stored" else [])


@pytest.mark.parametrize("refresh", [False, True])
@pytest.mark.parametrize(
    ("verdict", "error"),
    [
        ("ERROR", None),
        ("ERROR", "provider unavailable"),
        ("SHIP", "provider unavailable"),
    ],
)
def test_provider_error_is_not_cached_and_forced_refresh_overrides_learning(
    action, monkeypatch, refresh, verdict, error
):
    action.state.update(verdict=verdict, error=error, code=int(verdict == "ERROR"))
    monkeypatch.delenv("HARMONIC_CACHE_REFRESH", raising=False)
    if refresh:
        monkeypatch.setenv("HARMONIC_REMOTE_CACHE_MODE", "rw")
        monkeypatch.setenv(
            "HARMONIC_CACHE_REFRESH",
            json.dumps(
                {
                    "labels": ["check:machinist_review:probe"],
                    "reason": "provider recovery requested",
                }
            ),
        )
        with pytest.raises(RuntimeError, match=f"{verdict}, gating_count="):
            action.dodo._cached_machinist_review_action(
                "probe", MachinistReviewMode.LEARN, action.profile
            )
    else:
        action.dodo._cached_machinist_review_action(
            "probe", MachinistReviewMode.LEARN, action.profile
        )
        assert f"{verdict}, gating_count=" in action.calls["warnings"][0]
    assert action.calls["store"] == 0
    assert not action.dodo._machinist_review_stamp("probe").exists()
    assert bool(action.calls["warnings"]) is not refresh


def test_failed_runner_cannot_reuse_a_previous_aggregate(action, monkeypatch):
    directory = action.dodo._machinist_review_dir("probe")
    directory.mkdir(parents=True)
    (directory / "probe.aggregate.json").write_text('{"verdict": "SHIP"}')
    monkeypatch.setattr(action.dodo, "_run_subprocess", lambda *_args, **_kwargs: 2)
    action.dodo._cached_machinist_review_action(
        "probe", MachinistReviewMode.LEARN, action.profile
    )
    assert action.calls["store"] == 0
    assert "ERROR" in action.calls["warnings"][0]


def test_cache_hit_replaces_instead_of_mixing_previous_evidence(action):
    directory = action.dodo._machinist_review_dir("probe")
    directory.mkdir(parents=True)
    old_attempt = directory / "unrelated-old-attempt.json"
    old_attempt.write_text("{}")
    action.state["hit"] = True
    action.dodo._cached_machinist_review_action(
        "probe", MachinistReviewMode.LEARN, action.profile
    )
    assert not old_attempt.exists()
    assert action.calls["run"] == 0
    assert action.calls["store"] == 0


def _write_aggregate(directory, verdict):
    directory.mkdir(parents=True)
    (directory / "probe.aggregate.json").write_text(json.dumps({
        "name": "probe", "kind": "part", "verdict": verdict,
        "gating_count": 0 if verdict == "SHIP" else 2, "error": None,
    }), encoding="utf-8")


@pytest.fixture
def carry(action, monkeypatch):
    """A cache with one reviewed PDF of probe, published under ``reviewed``."""
    import _review_carry

    dodo = action.dodo
    state = {"found": True, "verdict": "FIX", "carried_archive": False}
    restored, events, indexed = [], [], []
    reviewed = "b" * 64

    def find(stem, context, pdf):
        assert (stem, pdf) == ("probe", dodo.DRAWINGS_BY_NAME["probe"].outputs["pdf"])
        assert context == dodo._machinist_review_context("probe", action.profile)
        if not state["found"]:
            return None
        pages = [{"page": 1, "old_stamp": ["v49"], "new_stamp": ["v50"], "pixels_differing": 12}]
        return _review_carry.Carry(reviewed, "c" * 64, {"unchanged": True, "reason": None, "pages": pages})

    def restore(key, outputs, _label):
        restored.append(key)
        if key != reviewed:
            return False
        _write_aggregate(outputs[0], state["verdict"])
        if state["carried_archive"]:
            carried = outputs[0] / _review_carry.CARRIED_FILE
            carried.parent.mkdir(parents=True, exist_ok=True)
            carried.write_text("{}", encoding="utf-8")
        return True

    monkeypatch.setattr(_review_carry, "find", find)
    monkeypatch.setattr(
        _review_carry, "index",
        lambda stem, context, key, pdf: indexed.append((stem, context, key)) or "stored",
    )
    monkeypatch.setattr(dodo._cache, "restore", restore)
    monkeypatch.setattr(
        dodo._cache, "record_event",
        lambda event, label, key, **extra: events.append((event, key, extra)),
    )
    return SimpleNamespace(
        state=state, restored=restored, events=events, indexed=indexed, reviewed=reviewed
    )


@pytest.mark.parametrize("verdict", ["SHIP", "FIX"])
def test_sheet_printing_a_reviewed_sheet_carries_its_verdict(action, carry, verdict):
    import _review_carry

    dodo = action.dodo
    carry.state["verdict"] = verdict
    dodo._cached_machinist_review_action("probe", MachinistReviewMode.LEARN, action.profile)
    assert carry.restored == [carry.reviewed]
    assert action.calls["run"] == 0
    assert action.calls["store"] == 1
    assert dodo._read_machinist_aggregate("probe")["verdict"] == verdict
    record = json.loads(
        (dodo._machinist_review_dir("probe") / _review_carry.CARRIED_FILE).read_text(
            encoding="utf-8"
        )
    )
    assert record["carried_from"]["review_key"] == carry.reviewed
    assert record["carried_from"]["pdf_sha256"] == "c" * 64
    assert record["carried_from"]["verdict"] == verdict
    assert record["difference"][0]["new_stamp"] == ["v50"]
    assert [event for event, _key, _extra in carry.events] == ["review_carried"]
    assert carry.events[0][2]["from_key"] == carry.reviewed
    # A carried verdict is never offered to later carries.
    assert carry.indexed == []
    # machinist_review.load_reviews reads every top-level *.json as a review:
    # the provenance stays out of that glob.
    reports = dodo._machinist_review_dir("probe").glob("*.json")
    assert [path.name for path in reports] == ["probe.aggregate.json"]


def test_lost_carry_adopts_the_winner_without_claiming_a_carry(action, carry, monkeypatch):
    dodo = action.dodo
    adopted = []
    monkeypatch.setattr(dodo._cache, "store", lambda *_args: "lost")
    monkeypatch.setattr(
        dodo, "_adopt_canonical_review",
        lambda stem, key, directory, label: adopted.append(key) or {"verdict": "SHIP"},
    )
    dodo._cached_machinist_review_action("probe", MachinistReviewMode.LEARN, action.profile)
    assert adopted == ["a" * 64]
    assert carry.events == []
    assert action.calls["run"] == 0


def test_a_carry_search_that_fails_reviews_afresh(action, carry, monkeypatch):
    import _review_carry

    def unwritable(*_args):
        raise OSError("no scratch space")

    monkeypatch.setattr(_review_carry, "find", unwritable)
    action.dodo._cached_machinist_review_action(
        "probe", MachinistReviewMode.LEARN, action.profile
    )
    assert action.calls["run"] == 1
    assert carry.events == []


def test_sheet_without_a_matching_reviewed_sheet_is_reviewed(action, carry):
    carry.state["found"] = False
    action.dodo._cached_machinist_review_action(
        "probe", MachinistReviewMode.LEARN, action.profile
    )
    assert action.calls["run"] == 1
    assert carry.indexed == [(
        "probe", action.dodo._machinist_review_context("probe", action.profile), "a" * 64,
    )]


def test_a_verdict_that_was_itself_carried_is_not_carried_again(action, carry):
    carry.state["carried_archive"] = True
    action.dodo._cached_machinist_review_action(
        "probe", MachinistReviewMode.LEARN, action.profile
    )
    assert action.calls["run"] == 1
    assert carry.events == []


def test_reviewed_verdict_hit_is_indexed_for_later_carries(action, carry):
    action.state["hit"] = True
    action.dodo._cached_machinist_review_action(
        "probe", MachinistReviewMode.LEARN, action.profile
    )
    assert action.calls["run"] == 0
    assert [key for _stem, _context, key in carry.indexed] == ["a" * 64]


def test_carry_scope_excludes_the_pdf_and_moves_with_other_review_inputs(inputs):
    dodo = inputs.module
    profile = dodo._machinist_review_profile()
    context = dodo._machinist_review_context("probe", profile)
    inputs.pdf.write_bytes(b"another PDF")
    assert dodo._machinist_review_context("probe", profile) == context
    # Prompt edit moves carry scope.
    prompt = inputs.prompts / "machinist_review_part.md"
    before_prompt = prompt.read_text(encoding="utf-8")
    prompt.write_text(before_prompt + "\n# extra rule\n", encoding="utf-8")
    assert dodo._machinist_review_context("probe", profile) != context
    prompt.write_text(before_prompt, encoding="utf-8")
    assert dodo._machinist_review_context("probe", profile) == context
    # Profile edit moves carry scope.
    other_profile = profile._replace(effort="high")
    assert dodo._machinist_review_context("probe", other_profile) != context
    # Exception register edit moves carry scope.
    inputs.exception.write_text("machinist_exceptions: [{id: RV-01}]\n", encoding="utf-8")
    assert dodo._machinist_review_context("probe", profile) != context


def test_carry_scope_ignores_the_remote_cache_salt(inputs, monkeypatch):
    """#4158: a SOLIDWORKS salt bump changes no review input, so a reviewed
    sheet's verdict stays reachable for unchanged ink."""
    dodo = inputs.module
    profile = dodo._machinist_review_profile()
    monkeypatch.setenv("HARMONIC_CACHE_SALT", "salt-a")
    context = dodo._machinist_review_context("probe", profile)
    key = dodo._machinist_review_cache_key("probe", profile)
    monkeypatch.setenv("HARMONIC_CACHE_SALT", "salt-b")
    assert dodo._machinist_review_context("probe", profile) == context
    assert dodo._machinist_review_cache_key("probe", profile) != key


# Real build PDFs (testdata/review-carry): dt_pinion_handle's v48 release sheet
# and the v49 sheet that differs from it only in the BUILD/REV value; two builds
# of dt_cone_gear_tl_phasing_comb whose ink differs by 52 pixels, all within
# 1 px; two builds of pd_transgear_drive_collar whose pin callout and note 2
# were reworded.
_CARRY_PAIRS = Path(__file__).resolve().parent / "testdata" / "review-carry"


def _reviewed_index(monkeypatch, entries):
    """``_review_carry`` over a cache index holding ``entries`` (sidecar name
    to bytes, newest first)."""
    import _review_carry

    monkeypatch.setattr(
        _review_carry._cache, "list_sidecars",
        lambda prefix: [(name, 0.0) for name in entries if name.startswith(prefix)],
    )
    monkeypatch.setattr(_review_carry._cache, "fetch_sidecar", entries.get)
    return _review_carry


def test_carry_skips_other_sheets_and_unreadable_entries_for_a_stamp_only_rebuild(
    monkeypatch,
):
    import hashlib
    import _review_carry

    v48 = (_CARRY_PAIRS / "stamp-v48.pdf").read_bytes()
    name = lambda key: _review_carry.entry_name("dt_pinion_handle", "ctx", key)  # noqa: E731
    rc = _reviewed_index(monkeypatch, {
        name("e" * 64): (_CARRY_PAIRS / "edit-a.pdf").read_bytes(),
        name("f" * 64): b"not a PDF",
        name("d" * 64): v48,
        _review_carry.entry_name("dt_pinion_handle", "other", "9" * 64): v48,
    })
    carry = rc.find("dt_pinion_handle", "ctx", _CARRY_PAIRS / "stamp-v49.pdf")
    assert carry.review_key == "d" * 64
    assert carry.pdf_sha256 == hashlib.sha256(v48).hexdigest()
    [page] = carry.comparison["pages"]
    assert (page["old_stamp"], page["new_stamp"]) == (
        ["v48", "v48", "CAST/MACHINED"], ["v49", "v49", "CAST/MACHINED"]
    )


def test_carry_renders_the_sheet_once_for_all_candidates(monkeypatch):
    import _drawing_diff
    import _review_carry

    edit = (_CARRY_PAIRS / "edit-a.pdf").read_bytes()
    rc = _reviewed_index(monkeypatch, {
        _review_carry.entry_name("drive_collar", "ctx", str(n) * 64): edit for n in range(3)
    })
    rendered = []
    render = _drawing_diff.render_pages
    monkeypatch.setattr(
        _drawing_diff, "render_pages",
        lambda path, *values: rendered.append(path) or render(path, *values),
    )
    sheet = _CARRY_PAIRS / "edit-b.pdf"
    assert rc.find("drive_collar", "ctx", sheet) is None
    assert rendered.count(sheet) == 1
    assert len(rendered) == 4


def test_carry_takes_a_sheet_whose_ink_moved_within_one_pixel(monkeypatch):
    import _pdf_ink_digest
    import _review_carry

    before, after = _CARRY_PAIRS / "jitter-a.pdf", _CARRY_PAIRS / "jitter-b.pdf"
    # The ink key misses this pair; only the carry reuses its verdict.
    assert _pdf_ink_digest.pdf_ink_digest(before) != _pdf_ink_digest.pdf_ink_digest(after)
    entry = _review_carry.entry_name("phasing_comb", "ctx", "d" * 64)
    rc = _reviewed_index(monkeypatch, {entry: before.read_bytes()})
    carry = rc.find("phasing_comb", "ctx", after)
    assert carry.review_key == "d" * 64
    assert carry.comparison["pages"][0]["pixels_differing"] == 52


# Two farm builds of sh_column_clamp_front from one source but the title
# block's surface row: CAST/MACHINED (#4700 at a92c0d53d) and STOCK/MACHINED
# (#4696 Q-C).
_SURFACE_CAST = _CARRY_PAIRS / "surface-cast.pdf"
_SURFACE_STOCK = _CARRY_PAIRS / "surface-stock.pdf"


def test_carry_takes_a_sheet_whose_surface_row_was_renamed_in_place(monkeypatch):
    import _drawing_diff
    import _review_carry

    # The release diff still shows the rename; only the carry masks it.
    assert not _drawing_diff.compare_drawings(_SURFACE_CAST, _SURFACE_STOCK)["unchanged"]
    entry = _review_carry.entry_name("sh_column_clamp_front", "ctx", "d" * 64)
    rc = _reviewed_index(monkeypatch, {entry: _SURFACE_CAST.read_bytes()})
    carry = rc.find("sh_column_clamp_front", "ctx", _SURFACE_STOCK)
    assert carry.review_key == "d" * 64
    [page] = carry.comparison["pages"]
    assert "CAST/MACHINED" in page["old_stamp"]
    assert "STOCK/MACHINED" in page["new_stamp"]


def test_carry_refuses_the_surface_row_renamed_backwards(monkeypatch):
    import _review_carry

    entry = _review_carry.entry_name("sh_column_clamp_front", "ctx", "d" * 64)
    rc = _reviewed_index(monkeypatch, {entry: _SURFACE_STOCK.read_bytes()})
    assert rc.find("sh_column_clamp_front", "ctx", _SURFACE_CAST) is None


@pytest.mark.parametrize("change", ["moved", "dropped"])
def test_carry_refuses_a_renamed_cell_that_moved_or_vanished(change):
    import dataclasses

    import _drawing_diff
    import _review_carry

    values = _review_carry._TITLE_VALUES
    reviewed = _drawing_diff.render_pages(_SURFACE_CAST, values)
    sheet = _drawing_diff.render_pages(_SURFACE_STOCK, values)
    assert _review_carry._cells_match(reviewed, sheet)
    [(value, (_x, y))] = sheet[0].cells
    [(_value, (x, _y))] = reviewed[0].cells
    moved = x + _drawing_diff.SPATIAL_TOLERANCE_PIXELS + 1
    cells = ((value, (moved, y)),) if change == "moved" else ()
    sheet[0] = dataclasses.replace(sheet[0], cells=cells)
    assert not _review_carry._cells_match(reviewed, sheet)


@pytest.mark.parametrize("entry", [None, "edit-a.pdf"])
def test_carry_reviews_afresh_without_a_reviewed_sheet_that_prints_the_same(
    monkeypatch, entry
):
    import _review_carry

    entries = {}
    if entry:
        name = _review_carry.entry_name("drive_collar", "ctx", "d" * 64)
        entries[name] = (_CARRY_PAIRS / entry).read_bytes()
    rc = _reviewed_index(monkeypatch, entries)
    assert rc.find("drive_collar", "ctx", _CARRY_PAIRS / "edit-b.pdf") is None


@pytest.mark.parametrize("listed", [False, True])
def test_indexing_uploads_a_reviewed_pdf_only_once(monkeypatch, listed):
    import _review_carry

    pdf = _CARRY_PAIRS / "stamp-v49.pdf"
    name = _review_carry.entry_name("dt_pinion_handle", "ctx", "d" * 64)
    published = []
    monkeypatch.setattr(_review_carry._cache, "writable", lambda: True)
    monkeypatch.setattr(
        _review_carry._cache, "list_sidecars",
        lambda prefix: [(name, 0.0)] if listed and name.startswith(prefix) else [],
    )
    monkeypatch.setattr(
        _review_carry._cache, "publish_sidecar",
        lambda entry, data: published.append((entry, data)) or "stored",
    )
    outcome = _review_carry.index("dt_pinion_handle", "ctx", "d" * 64, pdf)
    assert outcome == ("exists" if listed else "stored")
    assert published == ([] if listed else [(name, pdf.read_bytes())])



@pytest.mark.parametrize("mode", REVIEWED_MODES)
def test_farm_restore_lock_uses_the_drawing_error_policy(action, monkeypatch, mode):
    def locked(*_args):
        raise action.dodo._cache.RestoreLocked(
            "probe", "a" * 64, PermissionError("locked")
        )

    monkeypatch.setattr(action.dodo, "_probe_cache", locked)
    if mode is MachinistReviewMode.ENFORCE:
        with pytest.raises(RuntimeError, match="ERROR"):
            action.dodo._cached_machinist_review_action("probe", mode, action.profile)
    else:
        action.dodo._cached_machinist_review_action("probe", mode, action.profile)
        assert "ERROR" in action.calls["warnings"][0]
    assert action.calls["run"] == action.calls["store"] == 0
    assert not action.dodo._machinist_review_stamp("probe").exists()


def test_invalid_refresh_carrier_is_not_demoted_to_a_learning_warning(
    action, monkeypatch
):
    def malformed(*_args):
        raise ValueError("malformed HARMONIC_CACHE_REFRESH")

    monkeypatch.setattr(action.dodo, "_probe_cache", malformed)
    with pytest.raises(ValueError, match="HARMONIC_CACHE_REFRESH"):
        action.dodo._cached_machinist_review_action(
            "probe", MachinistReviewMode.LEARN, action.profile
        )
    assert not action.calls["warnings"]


@pytest.mark.parametrize("winner,loser", [("FIX", "SHIP"), ("SHIP", "FIX")])
@pytest.mark.parametrize("mode", REVIEWED_MODES)
def test_losing_review_restores_full_winner_and_rereads_verdict(
    action, monkeypatch, winner, loser, mode, request
):
    from test_artifact_cache import _BlockBlobService

    dodo = action.dodo
    cache = dodo._cache
    root = dodo.REPO_ROOT
    directory = dodo._machinist_review_dir("probe")
    monkeypatch.setenv("HARMONIC_REMOTE_CACHE_MODE", "rw")
    monkeypatch.setattr(cache, "_CACHE_OUTPUT_ROOT", root / "cad" / "out")
    monkeypatch.setattr(cache, "_REPORTS", dodo.REPORTS)
    monkeypatch.setattr(cache, "_EVENTS_LOG", dodo.REPORTS / "cache.jsonl")
    monkeypatch.setattr(cache, "_KEYDIR", dodo.REPORTS / "cache-keys")
    backend = cache._BlobBackend(_BlockBlobService())
    monkeypatch.setattr(cache, "_BACKEND", backend)
    monkeypatch.setattr(dodo, "_machinist_review_cache_key", action.original_key)
    key = _review_key(dodo)
    directory.mkdir(parents=True)
    (directory / "probe.aggregate.json").write_text(json.dumps({
        "name": "probe", "kind": "part", "verdict": winner,
        "gating_count": 2 if winner == "FIX" else 0, "error": None,
    }), encoding="utf-8")
    (directory / "winner-evidence.json").write_text('{"producer":"A"}', encoding="utf-8")
    winning_archive = cache._pack([directory])
    request.addfinalizer(winning_archive.close)
    # The first probe misses. Another producer publishes only once our own
    # expensive review has completed, before its conditional publication.
    run = dodo._run_subprocess
    action.state.update(verdict=loser, code=int(loser == "FIX"))

    def competing_review(*args, **kwargs):
        code = run(*args, **kwargs)
        (directory / "loser-only-attempt.json").write_text("{}", encoding="utf-8")
        backend.put(key, winning_archive)
        return code

    monkeypatch.setattr(dodo, "_run_subprocess", competing_review)
    monkeypatch.setattr(dodo, "_probe_cache", action.original_probe)
    monkeypatch.setattr(cache, "store", action.original_store)
    if mode is MachinistReviewMode.ENFORCE and winner == "FIX":
        with pytest.raises(RuntimeError, match="FIX, gating_count=2"):
            dodo._cached_machinist_review_action("probe", mode, action.profile)
    else:
        dodo._cached_machinist_review_action("probe", mode, action.profile)
    assert dodo._read_machinist_aggregate("probe")["verdict"] == winner
    assert (directory / "winner-evidence.json").is_file()
    assert not (directory / "loser-only-attempt.json").exists()
    assert dodo._machinist_review_stamp("probe").exists() == (
        winner == "SHIP" or mode is MachinistReviewMode.LEARN
    )
    assert action.calls["run"] == 1
    assert cache.last_stored_key("check:machinist_review:probe") is None


@pytest.mark.parametrize("failure", ["missing", "locked", "cleanup", "invalid-aggregate"])
def test_failed_review_adoption_is_fatal_even_in_learn(action, monkeypatch, failure):
    dodo = action.dodo
    directory = dodo._machinist_review_dir("probe")
    monkeypatch.setattr(dodo._cache, "store", lambda *_args: "lost")
    monkeypatch.setattr(dodo._cache, "record_event", lambda *_args, **_kwargs: None)

    def restore(key, outputs, label):
        assert outputs == [directory]
        if failure == "locked":
            raise dodo._cache.RestoreLocked(label, key, PermissionError("locked"))
        if failure == "invalid-aggregate":
            directory.mkdir(exist_ok=True)
            (directory / "probe.aggregate.json").write_text("{}", encoding="utf-8")
            return True
        return False

    monkeypatch.setattr(dodo._cache, "restore", restore)
    if failure == "cleanup":
        def locked_cleanup(_path):
            raise PermissionError("report directory locked")

        monkeypatch.setattr(dodo.shutil, "rmtree", locked_cleanup)
    with pytest.raises(RuntimeError, match="canonical|share-locked"):
        dodo._cached_machinist_review_action(
            "probe", MachinistReviewMode.LEARN, action.profile
        )
    assert not dodo._machinist_review_stamp("probe").exists()
    assert not action.calls["warnings"]


def test_only_opted_in_drawings_are_submitter_only_build_and_release_leaves(
    dodo,
    tmp_path,
    monkeypatch,
):
    import build
    import farm_build
    from doit.cmd_base import tasks_and_deps_iter

    stems = list(dodo.DRAWINGS_BY_NAME)
    declared = {
        dodo.DRAWINGS_BY_NAME[stems[0]].script: MachinistReviewMode.LEARN,
        dodo.DRAWINGS_BY_NAME[stems[1]].script: MachinistReviewMode.ENFORCE,
    }
    monkeypatch.setattr(
        dodo,
        "mode_for_drawing",
        lambda script: declared.get(script, MachinistReviewMode.OFF),
    )
    leaves = {task["name"]: task for task in dodo._machinist_review_tasks()}
    expected = {f"machinist_review:{stem}" for stem in stems[:2]}
    assert set(leaves) == expected
    reviews_in = [
        name for name in dodo.task_build()["task_dep"]
        if name.startswith("check:machinist_review:")
    ]
    assert set(reviews_in) == {f"check:{name}" for name in leaves}
    assert {f"check:{name}" for name in leaves} <= set(dodo.task_release()["task_dep"])
    assert f"check:machinist_review:{stems[2]}" not in dodo.task_release()["task_dep"]
    tasks = list(load_tasks(vars(dodo), [], allow_delayed=False))
    control = build._validate_farm_selection(tasks, ["build"])
    closure = list(tasks_and_deps_iter(control.tasks, control.selected_tasks))
    (tmp_path / "agent").mkdir()
    (tmp_path / "agent" / "protocol.py").write_text(
        "import json\n"
        "from pathlib import Path\n"
        "def leaf_admitted(task):\n"
        "    log = Path(__file__).resolve().parents[1] / 'queried.jsonl'\n"
        "    with log.open('a', encoding='utf-8') as out:\n"
        "        out.write(json.dumps(task) + '\\n')\n"
        "    return not task.startswith('check:machinist_review:')\n",
        encoding="utf-8",
    )
    dispatchable = farm_build.require_leaf_admission(closure, tmp_path)
    queried = [
        json.loads(line)
        for line in (tmp_path / "queried.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert sorted(queried) == dispatchable
    assert dispatchable
    assert not {f"check:{name}" for name in leaves} & set(dispatchable)
    for name, task in leaves.items():
        stem = name.split(":", 1)[1]
        assert (
            str(dodo.DRAWINGS_BY_NAME[stem].outputs["pdf"].resolve())
            in task["file_dep"]
        )
        assert task["task_dep"] == [f"drawing:{stem}"]
        assert task["actions"][0][0]._remote_cache_action
        assert not getattr(task["actions"][0][0], "_farm_leaf_action", False)


def test_invalid_declaration_is_checked_when_generating_graph(
    dodo, tmp_path, monkeypatch
):
    stem, original = next(iter(dodo.DRAWINGS_BY_NAME.items()))
    script = tmp_path / "draw_invalid.py"
    script.write_text("MACHINIST_REVIEW = 'typo'\n")
    monkeypatch.setattr(
        dodo,
        "DRAWINGS_BY_NAME",
        {
            stem: replace(original, script_name=str(script)),
        },
    )
    with pytest.raises(ValueError, match="MACHINIST_REVIEW"):
        list(dodo._machinist_review_tasks())


@pytest.fixture
def sweep(action, monkeypatch):
    """The review sweep over probe, with a reviewer that stamps its reviews."""
    dodo = action.dodo
    state = {"cached_at": None, "carried": False, "sweep_verdict": "FIX"}
    reviews = []

    def write(directory, verdict, reviewed_at):
        directory.mkdir(parents=True, exist_ok=True)
        gating = [{
            "category": "clarity", "where": "view A", "issue": "hole not located",
            "fix": "add a dimension", "run_count": 2, "gating": True,
        }] if verdict == "FIX" else []
        (directory / "probe.aggregate.json").write_text(json.dumps({
            "name": "probe", "kind": "part", "verdict": verdict,
            "gating_count": len(gating), "error": None, "reviewed_at": reviewed_at,
            "confirmed": gating,
        }), encoding="utf-8")

    def probe(_key, outputs, _label, _span):
        if state["cached_at"] is None:
            return "miss"
        write(outputs[0], "SHIP", state["cached_at"])
        if state["carried"]:
            import _review_carry

            carried = outputs[0] / _review_carry.CARRIED_FILE
            carried.parent.mkdir(parents=True, exist_ok=True)
            carried.write_text("{}", encoding="utf-8")
        return "hit"

    def run(cmd, *_args, **_kwargs):
        directory = Path(cmd[cmd.index("--report-dir") + 1])
        reviews.append(directory)
        now = dodo.datetime.datetime.now(dodo.datetime.UTC).isoformat(timespec="seconds")
        write(directory, state["sweep_verdict"], now)
        return 1 if state["sweep_verdict"] == "FIX" else 0

    monkeypatch.setattr(dodo, "_probe_cache", probe)
    monkeypatch.setattr(dodo, "_run_subprocess", run)

    def swept():
        dodo._review_sweep_action("probe", action.profile)
        dodo._write_review_sweep_summary()
        directory = dodo._review_sweep_dir()
        return json.loads((directory / "summary.json").read_text(encoding="utf-8"))

    return SimpleNamespace(state=state, reviews=reviews, swept=swept)


def _days_ago(dodo, days):
    moment = dodo.datetime.datetime.now(dodo.datetime.UTC) - dodo.datetime.timedelta(days=days)
    return moment.isoformat(timespec="seconds")


def test_sweep_skips_a_sheet_reviewed_recently(action, sweep):
    sweep.state["cached_at"] = _days_ago(action.dodo, 3)
    summary = sweep.swept()
    assert summary["sheets"][0]["action"] == "fresh"
    assert sweep.reviews == []
    assert summary["counts"]["issue_drafts"] == 0


def test_sweep_reviews_an_unreviewed_sheet_and_caches_it_for_builds(action, sweep):
    summary = sweep.swept()
    sheet = summary["sheets"][0]
    assert sheet["action"] == "reviewed"
    assert sweep.reviews == [action.dodo._machinist_review_dir("probe")]
    assert action.calls["store"] == 1
    assert sheet["issue_draft"] == "issues/probe.md"
    draft = (action.dodo._review_sweep_dir() / "issues" / "probe.md").read_text(encoding="utf-8")
    assert "hole not located" in draft


@pytest.mark.parametrize("why", ["old", "carried", "all"])
def test_sweep_reviews_old_or_carried_ink_without_replacing_its_verdict(
    action, sweep, monkeypatch, why
):
    dodo = action.dodo
    sweep.state["cached_at"] = _days_ago(dodo, 45 if why == "old" else 1)
    sweep.state["carried"] = why == "carried"
    if why == "all":
        monkeypatch.setenv("HARMONIC_REVIEW_SWEEP_DAYS", "all")
    sheet = sweep.swept()["sheets"][0]
    assert sheet["action"] == "re-reviewed"
    assert sweep.reviews == [dodo._review_sweep_dir() / "probe"]
    assert action.calls["store"] == 0
    assert dodo._read_machinist_aggregate("probe")["verdict"] == "SHIP"
    assert sheet["sweep"]["verdict"] == "FIX"
    assert sheet["issue_draft"] == "issues/probe.md"


def test_sweep_records_a_failed_review_instead_of_failing(action, sweep, monkeypatch):
    def broken(*_args, **_kwargs):
        raise OSError("reviewer unavailable")

    sweep.state["cached_at"] = _days_ago(action.dodo, 45)
    monkeypatch.setattr(action.dodo, "_run_subprocess", broken)
    sheet = sweep.swept()["sheets"][0]
    assert "reviewer unavailable" in sheet["error"]


@pytest.mark.parametrize("outcome", ["error verdict", "exit 1 with SHIP"])
def test_sweep_counts_an_inconsistent_or_failed_review_as_an_error(
    action, sweep, monkeypatch, outcome
):
    dodo = action.dodo
    sweep.state["cached_at"] = _days_ago(dodo, 45)
    sweep.state["sweep_verdict"] = "ERROR" if outcome == "error verdict" else "SHIP"
    if outcome == "exit 1 with SHIP":
        review = dodo._run_subprocess
        monkeypatch.setattr(dodo, "_run_subprocess", lambda *a, **k: review(*a, **k) or 1)
    summary = sweep.swept()
    assert summary["sheets"][0]["error"]
    assert summary["counts"]["errors"] == 1
    assert summary["counts"]["issue_drafts"] == 0


@pytest.mark.parametrize("outcome", ["error verdict", "exit 1 with SHIP"])
def test_sweep_counts_a_failed_review_by_the_leaf_as_an_error(
    action, sweep, monkeypatch, outcome
):
    dodo = action.dodo
    sweep.state["sweep_verdict"] = "ERROR" if outcome == "error verdict" else "SHIP"
    if outcome == "exit 1 with SHIP":
        review = dodo._run_subprocess
        monkeypatch.setattr(dodo, "_run_subprocess", lambda *a, **k: review(*a, **k) or 1)
    summary = sweep.swept()
    sheet = summary["sheets"][0]
    assert sheet["error"].startswith("ValueError: review leaf:")
    assert summary["counts"]["errors"] == 1
    assert summary["counts"]["reviewed"] == 0


def test_sweep_reports_only_this_invocation_and_drops_older_records(action, sweep):
    dodo = action.dodo
    records = dodo._review_sweep_dir() / "records"
    records.mkdir(parents=True)
    stale = records / "earlier.json"
    stale.write_text(json.dumps({
        "stem": "earlier", "swept_at": "2026-01-01T00:00:00+00:00", "action": "re-reviewed",
        "cached": {"verdict": "SHIP", "reviewed_at": None, "carried": False, "gating": []},
        "sweep": {"verdict": "FIX", "gating": [{"category": "c", "where": "w", "issue": "i",
                                               "fix": "f", "run_count": 2}]},
        "review_key": "k", "kind": "part",
    }), encoding="utf-8")
    sweep.state["cached_at"] = _days_ago(dodo, 3)
    summary = sweep.swept()
    assert [sheet["stem"] for sheet in summary["sheets"]] == ["probe"]
    assert not stale.exists()
    assert not (dodo._review_sweep_dir() / "issues" / "earlier.md").exists()


def test_sweep_keys_the_sheet_once_and_shares_the_leaf_lock(action, sweep, monkeypatch):
    dodo = action.dodo
    keys, locks = [], []
    key_of = dodo._machinist_review_cache_key
    lock_of = dodo._machinist_review_lock
    monkeypatch.setattr(
        dodo, "_machinist_review_cache_key", lambda *a, **k: keys.append(a) or key_of(*a, **k)
    )
    monkeypatch.setattr(
        dodo, "_machinist_review_lock", lambda stem: locks.append(stem) or lock_of(stem)
    )
    sweep.state["cached_at"] = _days_ago(dodo, 3)
    sheet = sweep.swept()["sheets"][0]
    assert len(keys) == 1
    assert sheet["review_key"] == "a" * 64
    dodo._cached_machinist_review_action("probe", MachinistReviewMode.LEARN, action.profile)
    assert locks == ["probe", "probe"]


def test_issue_draft_cells_keep_reviewer_text_on_one_row(dodo):
    assert dodo._review_sweep_cell("Ø6 | 0.05\n  then ream") == "Ø6 \\| 0.05 then ream"


def test_review_sweep_is_a_canonical_task_family(dodo):
    stem = dodo._reviewed_drawings()[0][0]
    group, child = dodo.canonical_tasks(["review_sweep", f"review_sweep:{stem}"])
    assert f"review_sweep:{stem}" in group.task_dep
    assert child.name == f"review_sweep:{stem}"
    assert child.actions[0].py_callable is dodo._review_sweep_action


@pytest.mark.parametrize("value", ["0", "-3", "week"])
def test_sweep_refuses_a_malformed_age_limit(action, monkeypatch, value):
    monkeypatch.setenv("HARMONIC_REVIEW_SWEEP_DAYS", value)
    with pytest.raises(ValueError, match="HARMONIC_REVIEW_SWEEP_DAYS"):
        action.dodo._review_sweep_action("probe", action.profile)


def test_sweep_is_opt_in_and_never_in_build_or_release(dodo):
    sweeps = {f"review_sweep:{task['name']}" for task in dodo.task_review_sweep()}
    assert sweeps == {f"review_sweep:{stem}" for stem, _mode in dodo._reviewed_drawings()}
    for aggregate in (dodo.task_build(), dodo.task_release()):
        assert not any(dep.startswith("review_sweep") for dep in aggregate["task_dep"])
