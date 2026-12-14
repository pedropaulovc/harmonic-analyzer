r"""Blind senior-machinist review of drawing packages via Claude.

Every package receives three blind reviews (``--runs``). An isolated judge
session then vets every finding, clustering
duplicates and rejecting misreads or non-gating claims. A confirmed cluster
gates the aggregate verdict when at least ``GATING_MIN_RUNS[category]`` valid
runs raised it (fewer when fewer runs are valid): two runs in every gating
category. Lone confirmations stay in the report as non-gating evidence.
Raw per-run verdicts are retained as evidence.
Every reviewer and the judge use an isolated transport in a fresh session and
a neutral attempt directory, never another package's context.
A private stdio MCP server supplies grayscale sheet views fitting 1976×1280
pixels, plus bounded vector-PDF/image crops.
The system prompt is the shared drawing standard followed by the kind's
reviewer (or judge) instructions. It is identical for every package of a kind
and stage, so the provider's prompt cache serves it across attempts; the
package input (sheet count, text layer, registers, exceptions) is the user
turn. Cache lifetimes live in ``machinist_review_cache_ttl``.
The reviewer is Claude Opus 5.5 by default (``--reviewer claude``), whoever
authored the drawing: the machinist review is exempt from the cross-family rule
that governs code review. An 80-case benchmark scored Opus with the zoom tool
above Fable and Astra at about a third of Fable's cost. ``--model`` selects
another Claude model when wanted; only Claude is validated (#3859).
PDF pages (and internal evaluation PNGs) are supplied through ``view_sheet``;
``crop`` confirms fine details, with 8× magnification and 40 calls per attempt.
Per-run reports and judge evidence live in package-specific subdirectories of
``cad/out/reports/machinist-review/``. ``<name>.aggregate.json`` and
``<name>.aggregate.md`` record the confirmed/rejected clusters and run provenance.
``--judge-model`` and ``--judge-effort`` select the judge (default: Claude
Opus 5.5 at medium effort, independently of the blind reviewer).

Why the prompt is calibrated the way it is: the earlier ad-hoc reviews asked a
"senior machinist" to hunt for MISSING tolerances / datums / finishes and were
rewarded for gaps, so the fleet grew inspection-package GD&T on hand-crank
parts. Authors and reviewers now share one standard, distilled from Harvey
(*Machine Shop Trade Secrets*, ch. 9) and Lipton (*Metalworking Sink or Swim*,
ch. 2-3): the title block is the general spec and over-specification is a
defect as much as a missing dimension.

Claude uses Agent SDK API keys from the private codjiflo pool, falling back to
isolated OMP RPC only when no key is eligible, never to Claude CLI OAuth.
Both transports disable built-in tools and user/project customizations. OMP
accesses the existing credential vault through a scoped auth broker, never a
copied credential database. Route decisions and outcomes have secret-safe logs.
Only the private ``sheets`` MCP server is configured. Attempt directories hold
schema/configuration/output files, never sheet PNGs. Claude's event stream
rejects unauthorized tools and proves every sheet was viewed in the
verdict-producing attempt.
Crop and token/cache usage are retained; first-turn usage belongs to that attempt.
Sessions never load prior review context. Redacted transcripts and attempt
files are retained even if Windows prevents moving the original cwd.
Lifecycle-owned native SDK state and OMP image blobs are released once each
attempt has retained its evidence.
Claude native session IDs are historical provenance, not CLI replay commands.
The recorded
``retained_argv`` only adapts artifact paths for inspection, NOT a replay: it
does not supply stdin or a fresh session id. ``command`` records the SDK
invocation descriptor; ``transport_provenance`` distinguishes SDK from OMP and
records the actual session and model details.
Never reuse a review session/context to get a cache hit.

Usage (SolidWorks-free; PDFs in ``cad/out/pdf`` or ``--pdf-dir``)::

    uv run cad/scripts/machinist_review.py crank_arm
    uv run cad/scripts/machinist_review.py --all --jobs 4
    uv run cad/scripts/machinist_review.py --pdf sheet.pdf --name sample
    uv run cad/scripts/machinist_review.py --index      # rebuild index.md only

Exit status is 0 only when every package is SHIP.

Repeat ``--pdf`` with ``--name`` for an explicit package. The PDFs are frozen
before any reviewer sees them. Public PNG input is not supported; the
single-session Python evaluation API still supports PNGs. All-run failure or
judge failure is ERROR; partial blind-run errors remain visible.
"""

from __future__ import annotations

import argparse
import contextvars
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

import _telemetry  # noqa: E402
from _drawing_registry import DRAWINGS, DRAWINGS_BY_NAME  # noqa: E402
from _paths import CAD_ROOT  # noqa: E402
from machinist_exceptions import load_exceptions as _load_exceptions  # noqa: E402
import machinist_necessity as _necessity  # noqa: E402
import machinist_review_config as review_config  # noqa: E402
import machinist_review_transport as _claude_transport  # noqa: E402
from machinist_review_transport import TransportError as _ClaudeTransportError  # noqa: E402
from machinist_review_sheets_mcp import SheetStore, sheet_tool_arguments  # noqa: E402

PROMPTS_DIR = SCRIPTS_DIR / "prompts"
GUIDELINES_FILE = CAD_ROOT / "docs" / "drawing-guidelines.md"
PROMPT_FILES = {
    "part": PROMPTS_DIR / "machinist_review_part.md",
    "assembly": PROMPTS_DIR / "machinist_review_assembly.md",
    "traveler": PROMPTS_DIR / "machinist_review_traveler.md",
}
SEVERITY_FILES = {
    "part": PROMPTS_DIR / "machinist_review_part_severity.md",
    "assembly": PROMPTS_DIR / "machinist_review_assembly_severity.md",
    "traveler": PROMPTS_DIR / "machinist_review_traveler_severity.md",
}
SEVERITY_TOKEN = "<!-- MACHINIST_SEVERITY_CONTRACT -->"
SCHEMA_FILE = PROMPTS_DIR / "machinist_review_schema.json"
JUDGE_PROMPT_FILE = PROMPTS_DIR / "machinist_review_judge.md"
JUDGE_SCHEMA_FILE = PROMPTS_DIR / "machinist_review_judge_schema.json"
REPORT_DIR = CAD_ROOT / "out" / "reports" / "machinist-review"

REVIEWERS = tuple(review_config.DEFAULT_MODELS)
FINDING_KEYS = ("blockers", "over_specification", "clarity", "minor")
GATING_KEYS = ("blockers", "over_specification", "clarity")
# Owner rulings: 2026-10-18 required two independent runs before a confirmed
# finding gates, because lone confirmations kept moving across rounds while the
# sheet converged. 2026-11-06 let one run's judge-confirmed blocker gate after
# v47 shipped two blockers that one run had raised; 2026-11-17 restored two
# runs for blockers too, after a lone blocker failed dt_pinion_cam (r1 and r2
# SHIP, r3 one blocker).
GATING_MIN_RUNS = {"blockers": 2, "over_specification": 2, "clarity": 2}
# Tool descriptors and isolation settings are static across packages, so neither
# source paths nor sheet counts disturb the model's cached tool/prompt prefix.
SHEETS_SERVER = SCRIPTS_DIR / "machinist_review_sheets_mcp.py"
# Startup is part of, not an extension to, the per-attempt timeout.
MCP_STARTUP_TIMEOUT_S = 120.0
CLAUDE_ISOLATION_SETTINGS = {
    "disableAllHooks": True,
    "autoMemoryEnabled": False,
    "claudeMdExcludes": ["**"],
    "disableBundledSkills": True,
    "syncClaudeAiPlugins": False,
    "syncClaudeAiSkills": False,
    "enabledPlugins": {
        "cc-plugin-agents-md@builtin": False,
        "cc-plugin-telemetry@builtin": False,
        "cc-plugin-plugin-authoring@builtin": False,
    },
    "env": {
        "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
        "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
        "CLAUDE_AGENT_SDK_DISABLE_BUILTIN_AGENTS": "1",
    },
}
_TOOL_EVENT_MARKERS = (
    "command_execution",
    "function_call",
    "tool_call",
    "tool_use",
    "mcp_tool_call",
    "exec_command",
    "local_shell",
    "web_search",
    "file_change",
    "shell",
    "view_image",
    "image_view",
    "apply_patch",
)


@dataclass(frozen=True)
class ReviewPackage:
    name: str
    kind: str  # "part" | "assembly" | "traveler"
    sources: tuple[Path, ...]
    traveler_html: Path | None = None
    # A traveler package's last ``companion_count`` sources are its companion
    # part drawing (``--companion-pdf``), reference only.
    companion_count: int = 0


@dataclass
class Review:
    name: str
    kind: str
    sources: list[str]
    source_sha256: list[str]
    verdict: dict[str, Any] | None
    passed: bool
    blind: bool
    tool_events: int
    reviewer: str
    model: str
    effort: str
    prompt_sha256: str
    sheet_count: int
    duration_s: float
    reviewed_at: str
    error: str | None = None
    events_file: str | None = None
    attempts: int = 1
    extra: dict[str, Any] = field(default_factory=dict)


def package_for(name: str) -> ReviewPackage:
    spec = DRAWINGS_BY_NAME[name]
    source = spec.outputs["pdf"]
    return ReviewPackage(name=name, kind=spec.source_kind, sources=(source,))


def all_packages() -> list[ReviewPackage]:
    return [package_for(spec.name) for spec in DRAWINGS]


def expand_severity_contract(template: str, contract: str) -> str:
    """Expand one whole-line slot without changing the classification text."""
    token_line = SEVERITY_TOKEN + "\n"
    if (
        template.count(SEVERITY_TOKEN) != 1
        or token_line not in template.splitlines(keepends=True)
    ):
        raise ValueError("prompt template must contain one whole-line severity token")
    if not contract.strip():
        raise ValueError("severity contract must not be empty")
    if SEVERITY_TOKEN in contract:
        raise ValueError("severity contract must not contain its insertion token")
    return template.replace(token_line, contract.rstrip("\n") + "\n")


def load_prompt(kind: str, *, judge: bool = False) -> str:
    """Compose either stage with the same kind-specific severity contract."""
    if kind not in PROMPT_FILES:
        raise ValueError(f"unknown review kind: {kind}")
    # Reviewers read the body live, but cached verdicts are keyed only by the
    # frontmatter's major_version (owner ruling 2026-11-17; dodo's
    # _drawing_guidelines_version_dep).
    guidelines = review_config.split_drawing_guidelines(
        GUIDELINES_FILE.read_text(encoding="utf-8")
    )[1].rstrip()
    if kind == "traveler":
        # Imported here: only a traveler review reads the traveler module.
        import machinist_review_traveler

        guidelines = f"{guidelines}\n\n{machinist_review_traveler.guidelines_body()}"
    template = JUDGE_PROMPT_FILE if judge else PROMPT_FILES[kind]
    instructions = expand_severity_contract(
        template.read_text(encoding="utf-8"),
        SEVERITY_FILES[kind].read_text(encoding="utf-8"),
    )
    return f"{guidelines}\n\n{instructions}"

def load_schema() -> dict[str, Any]:
    return json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))


def judge_schema_bytes(findings: Sequence[dict[str, Any]]) -> bytes:
    """The judge schema with `member_ids` restricted to the submitted finding ids.

    A judge once grouped r1/r2.clarity.4 with a nonexistent r3.clarity.4 on
    both attempts. With the ids enumerated, the prompt lists them, constrained
    output cannot cite another, and OMP's same-session repair turn names the
    allowed ids instead of the review ending in ERROR.
    """
    schema = json.loads(JUDGE_SCHEMA_FILE.read_text(encoding="utf-8"))
    member_ids = schema["properties"]["clusters"]["items"]["properties"]["member_ids"]
    member_ids["items"] = {"type": "string", "enum": [finding["id"] for finding in findings]}
    return (json.dumps(schema, indent=2) + "\n").encode("utf-8")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _package_for_pngs(paths: Sequence[Path], kind: str) -> ReviewPackage:
    resolved = tuple(path.resolve() for path in paths)
    identity = "\0".join(path.as_posix().casefold() for path in resolved).encode()
    suffix = hashlib.sha256(identity).hexdigest()[:16]
    stem = resolved[0].stem if len(resolved) == 1 else f"{kind}-package"
    return ReviewPackage(
        name=f"{stem}-{suffix}",
        kind=kind,
        sources=resolved,
    )


def _sheet_count(package: ReviewPackage) -> int:
    # The harness and MCP server share source expansion and rendering definitions.
    with SheetStore(package.sources) as sheets:
        return sheets.sheet_count


def _validate_package(package: ReviewPackage) -> int:
    if package.kind not in PROMPT_FILES:
        raise ValueError(f"{package.name}: unknown review kind {package.kind!r}")
    if not package.sources:
        raise ValueError(f"{package.name}: review package has no sheets")
    for source in package.sources:
        if not source.is_file():
            raise FileNotFoundError(f"{package.name}: review source missing: {source}")
        suffix = source.suffix.casefold()
        if suffix not in {".pdf", ".png"}:
            raise ValueError(f"{package.name}: expected PNG or PDF source: {source}")
    sheet_count = _sheet_count(package)
    return sheet_count

def _text_layers(package: ReviewPackage) -> str:
    """Exact sheet text for the package prompt; empty without PDF text."""
    if not package.sources:
        return ""
    documents = []
    with SheetStore(package.sources) as store:
        for sheet in range(1, store.sheet_count + 1):
            document = store.text_layer(sheet)
            if document:
                documents.append(document)
    return "\n\n".join(documents)


def _fitup_section(package: ReviewPackage) -> str:
    """The package's ASSEMBLY.md fit-up section when its steps print there
    (``[dwg.assembly.completeness]``); empty for a part or a package whose sheets print its steps."""
    if package.kind != "assembly":
        return ""
    # Imported here: only an assembly review reads the generator.
    import ha_assembly_package

    stem = package.name.removesuffix("_assembly").replace("_", "-")
    if stem not in ha_assembly_package.STEPS_IN_DOCUMENT:
        return ""
    return "\n".join(ha_assembly_package.fitup_lines(stem)).strip()


def _package_exceptions(package: ReviewPackage) -> tuple[Any, ...]:
    """The owner-declared exceptions the package's reviewers receive."""
    if package.kind == "traveler":
        import machinist_review_traveler

        return machinist_review_traveler.load_exceptions(package.name)
    return _load_exceptions(CAD_ROOT / "config", package.name, package.kind)


def _package_necessity(package: ReviewPackage) -> tuple[Any, ...]:
    """The package's necessity register (``[dwg.spec.fit-necessity]``); a traveler has none."""
    if package.kind == "traveler":
        return ()
    return _necessity.load_necessity(CAD_ROOT / "config", package.name)


def _necessity_section(package: ReviewPackage) -> str:
    """The register as the reviewers and the judge read it. Printed for every
    drawing package, entries or none: an absent register is itself the fact
    ``[dwg.spec.fit-necessity]`` turns on."""
    text = (
        "\nNECESSITY REGISTER\n"
        "[dwg.spec.fit-necessity] necessity answers for this package. They are "
        "registered here, not printed on the sheet. An entry covers the REAM "
        "or tight band its feature text identifies; one that no entry covers "
        "has no answer. Each entry gives its kind and its reason.\n"
    )
    entries = _package_necessity(package)
    if not entries:
        return text + "This package registers no entry.\n"
    for entry in entries:
        source = f" (source: {entry.source})" if entry.source else ""
        text += (
            f"- {entry.id} [{entry.kind}: {_necessity.KINDS[entry.kind]}] at "
            f"{entry.feature}: {entry.reason}{source}\n"
        )
    return text


def _system_prompt(
    kind: str, *, judge: bool = False, prompt_text: str | None = None,
) -> str:
    """The system prompt: the shared standard and this stage's instructions.

    Identical for every package of a kind and stage, so the provider's prompt
    cache serves it across attempts: nothing package-specific may enter it.
    ``prompt_text`` is an opaque reviewer rubric override (``--prompt-file``).
    """
    prompt = load_prompt(kind, judge=judge) if prompt_text is None else prompt_text
    if SEVERITY_TOKEN in prompt:
        raise ValueError("prompt prefix contains an unexpanded severity token")
    return prompt


def _review_prompt(
    package: ReviewPackage,
    sheet_count: int,
    *,
    response_instruction: str = "Return one verdict for the package as a whole.\n",
) -> str:
    """The package input: the user turn that follows the system prompt."""
    prompt = (
        "PACKAGE INPUT\n"
        f"Sheet count: {sheet_count}.\n"
        f"Call view_sheet for sheets 1..{sheet_count} in order before judging.\n"
        "Use only view_sheet and crop.\n"
    )
    if sheet_count > 1:
        prompt += (
            "Compare every sheet against every other sheet before accepting SHIP.\n"
        )
    if package.kind == "traveler":
        import machinist_review_traveler

        prompt += machinist_review_traveler.document_roles(
            package.sources, package.companion_count, sheet_count
        )
        if package.traveler_html is not None:
            html_text = machinist_review_traveler.html_text(
                package.traveler_html.read_text(encoding="utf-8")
            )
            if html_text:
                prompt += (
                    "\nTRAVELER HTML TEXT\n"
                    "Structured text from the traveler HTML source (headings, "
                    "holding, datum, operation rows and checks), one line per "
                    "block or table row. Confirm visual layout, diagram leaders "
                    "and line counts on view_sheet and crop.\n"
                    f"{html_text}\n"
                )
    layers = _text_layers(package)
    if layers:
        prompt += (
            "\nSHEET TEXT LAYER\n"
            "Extracted sheet text, organized by sheet then view; rects are "
            "view_sheet pixels. It is this prompt's content, not a tool, and a "
            "transcription aid rather than proof of print: confirm printed-"
            "evidence claims on the sheet image or a crop. Sheets without a "
            "section here have no extractable text and must be read from the "
            "images.\n"
            f"{layers}\n"
        )
    fitup = _fitup_section(package)
    if fitup:
        prompt += (
            "\nASSEMBLY.MD FIT-UP STEPS\n"
            "This package's steps, checks and procedures print in the release's "
            "ASSEMBLY.md, not on its sheets ([dwg.assembly.completeness]). This is that section as "
            "printed; judge it as you would steps printed on a sheet.\n"
            f"{fitup}\n"
        )
    if package.sources:
        if package.kind != "traveler":
            prompt += _necessity_section(package)
        exceptions = _package_exceptions(package)
        if exceptions:
            prompt += (
                "\nOWNER-DECLARED MACHINIST EXCEPTIONS\n"
                "The project owner has accepted these known departures. A "
                "would-be finding that matches one is not a finding: do not "
                'file it (kind "accept"), or file it at most under minor '
                '(kind "minor"), and never let it affect the verdict. Name '
                "the exception id in the summary when you apply one.\n"
            )
            for exception in exceptions:
                prompt += (
                    f"- {exception.id} [{exception.kind}] at {exception.where}: "
                    f"{exception.finding} — {exception.reason}\n"
                )
    return prompt + response_instruction


def build_claude_invocation(
    *,
    workdir: Path,
    mcp_config: Path,
    schema: Path,
    system_prompt: Path,
    model: str,
    effort: str,
    session_id: str,
) -> list[str]:
    """Return a secret-free SDK invocation descriptor, not executable CLI argv.

    The common retained-invocation machinery stores this descriptor verbatim.
    Actual routing, including OMP argv, is recorded in ``transport_provenance``.
    """
    if any(path.parent != workdir for path in (schema, mcp_config, system_prompt)):
        raise ValueError("review configuration must be inside the neutral workdir")
    return [
        "claude_agent_sdk", "--model", model, "--effort", effort,
        "--session-id", session_id,
        "--mcp-config", str(mcp_config), "--schema", str(schema),
        "--system-prompt-file", str(system_prompt),
    ]


def _claude_provider_response(event: Any) -> bool:
    """Recognize a real provider response, not CLI startup or synthetic errors."""
    if (
        not isinstance(event, dict) or event.get("type") != "assistant"
        or event.get("isApiErrorMessage") or event.get("is_error") or event.get("error")
    ):
        return False
    message = event.get("message")
    if not isinstance(message, dict):
        return False
    model = message.get("model")
    usage = message.get("usage")
    if (
        not isinstance(model, str) or not model or model == "<synthetic>"
        or not isinstance(usage, dict)
    ):
        return False
    # The first assistant event's output count can still be partial. Readiness
    # is not completion/accounting: positive input or cache usage suffices.
    counts = [
        usage.get(key, 0) for key in _claude_transport.CLAUDE_TOKEN_COUNTERS
    ]
    return (
        all(type(count) is int and count >= 0 for count in counts)
        and any(count > 0 for count in counts)
    )


def _run_reviewer(
    command: list[str], *, input: str, timeout: float, cwd: str,
    on_first_response: Callable[[], None] | None = None,
    transport_provenance: dict[str, Any] | None = None,
) -> subprocess.CompletedProcess[str]:
    return _claude_transport.run(
        command=command, prompt=input, timeout=timeout, cwd=cwd,
        startup=MCP_STARTUP_TIMEOUT_S, settings=CLAUDE_ISOLATION_SETTINGS,
        provenance=transport_provenance if transport_provenance is not None else {},
        on_first_response=on_first_response, provider_response=_claude_provider_response,
    )


def _walk(obj: Any) -> Iterable[Any]:
    yield obj
    if isinstance(obj, dict):
        for value in obj.values():
            yield from _walk(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from _walk(value)


def _tool_nodes(obj: Any) -> Iterable[dict[str, Any]]:
    """Find calls, not command-like fields inside their arguments or results."""
    if isinstance(obj, dict):
        kind = str(obj.get("type", "")).lower()
        if (
            obj.get("command")
            or any(marker in kind for marker in _TOOL_EVENT_MARKERS)
            or kind.endswith("_call")
        ):
            yield obj
            return
        for value in obj.values():
            yield from _tool_nodes(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from _tool_nodes(value)


def evaluate_sheet_evidence(
    events: Sequence[dict[str, Any]], *, sheet_count: int,
) -> dict[str, Any]:
    """Fail closed on tools other than bounded sheet inspection.

    A view proves inspection only when its successful result contains an image.
    Attempt tags keep repeated tool ids in separate attempts distinct.
    """
    image_results: set[tuple[int, str]] = set()
    for row in events:
        attempt = row.get("attempt", 0)
        for node in _walk(row.get("event", row)):
            if (
                isinstance(node, dict)
                and node.get("type") == "tool_result"
                and not node.get("is_error")
                and any(
                    isinstance(part, dict) and part.get("type") == "image"
                    for part in (node.get("content") or [])
                )
            ):
                image_results.add((attempt, str(node.get("tool_use_id", ""))))

    unauthorized: set[tuple[Any, ...]] = set()
    crop_ids: set[tuple[Any, ...]] = set()
    views: set[int] = set()
    crops: list[dict[str, Any]] = []
    for event_index, row in enumerate(events):
        attempt = row.get("attempt", 0)
        for node_index, node in enumerate(_tool_nodes(row.get("event", row))):
            kind = str(node.get("type", "")).lower()
            identity = (
                (attempt, kind, str(node["id"]))
                if node.get("id")
                else (attempt, event_index, node_index)
            )
            tool = None
            arguments = None
            successful = False
            if kind == "tool_use":
                name = node.get("name")
                if name == "StructuredOutput":
                    continue
                if name in {"mcp__sheets__view_sheet", "mcp__sheets__crop"}:
                    tool = str(name).removeprefix("mcp__sheets__")
                    arguments = node.get("input")
                    successful = (attempt, str(node.get("id", ""))) in image_results
            arguments = sheet_tool_arguments(arguments)
            keys = {"sheet"} if tool == "view_sheet" else {"sheet", "x1", "y1", "x2", "y2"}
            valid = (
                tool is not None
                and isinstance(arguments, dict)
                and set(arguments) == keys
                and all(type(value) is int for value in arguments.values())
                and 1 <= arguments["sheet"] <= sheet_count
            )
            if tool is None or sheet_count < 1:
                unauthorized.add(identity)
                continue
            if tool == "crop" and identity not in crop_ids:
                crop_ids.add(identity)
                raw = arguments if isinstance(arguments, dict) else {}
                crops.append({
                    "sheet": raw.get("sheet"),
                    "rect": [raw.get(key) for key in ("x1", "y1", "x2", "y2")],
                })
            # A rejected argument is a failed sheet inspection, not access to
            # any other source/tool. Never use it as proof, even with an image.
            if valid and tool == "view_sheet" and successful:
                views.add(arguments["sheet"])
    return {
        "tool_events": len(unauthorized),
        "sheets_viewed": sorted(views),
        "crop_calls": len(crop_ids),
        "crops": crops,
        "inspection_proven": sheet_count > 0 and views == set(range(1, sheet_count + 1)),
    }


def _usage(
    events: Sequence[dict[str, Any]],
    *,
    success_events: Sequence[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Sum billed attempts; take first-turn cache evidence from the verdict attempt."""
    rows = [row.get("event", row) for row in events]
    successful = (
        rows if success_events is None
        else [row.get("event", row) for row in success_events]
    )
    keys = _claude_transport.CLAUDE_TOKEN_COUNTERS
    results = [row for row in rows if row.get("type") == "result"]
    usage = {
        key: sum((row.get("usage") or {}).get(key, 0) for row in results)
        for key in keys
    }
    usage["total_cost_usd"] = sum(row.get("total_cost_usd", 0) for row in results)
    usage["num_turns"] = sum(row.get("num_turns", 0) for row in results)
    first = next(
        ((row.get("message") or {}).get("usage") or {}
         for row in successful if row.get("type") == "assistant"),
        {},
    )
    usage["first_turn"] = {
        key: first.get(key, 0)
        for key in ("cache_read_input_tokens", "cache_creation_input_tokens")
    }
    return usage


def validate_verdict(value: Any) -> dict[str, Any]:
    """Validate the complete repository verdict contract without extra packages."""
    if not isinstance(value, dict):
        raise ValueError("verdict must be an object")

    expected = {"verdict", "summary", *FINDING_KEYS}
    actual = set(value)
    if actual != expected:
        missing = sorted(expected - actual)
        extra = sorted(actual - expected)
        raise ValueError(
            f"verdict keys must be exact (missing={missing}, extra={extra})"
        )

    verdict = value["verdict"]
    if not isinstance(verdict, str) or verdict not in {"SHIP", "FIX"}:
        raise ValueError("verdict.verdict must be 'SHIP' or 'FIX'")
    summary = value["summary"]
    if not isinstance(summary, str) or not summary.strip():
        raise ValueError("verdict.summary must be a non-empty string")

    finding_keys = {"where", "issue", "fix"}
    for category in FINDING_KEYS:
        findings = value[category]
        if not isinstance(findings, list):
            raise ValueError(f"verdict.{category} must be an array")
        for index, finding in enumerate(findings):
            location = f"verdict.{category}[{index}]"
            if not isinstance(finding, dict):
                raise ValueError(f"{location} must be an object")
            actual_finding_keys = set(finding)
            if actual_finding_keys != finding_keys:
                missing = sorted(finding_keys - actual_finding_keys)
                extra = sorted(actual_finding_keys - finding_keys)
                raise ValueError(
                    f"{location} keys must be exact (missing={missing}, extra={extra})"
                )
            for key in finding_keys:
                text = finding[key]
                if not isinstance(text, str) or not text.strip():
                    raise ValueError(f"{location}.{key} must be a non-empty string")
    return value


def _valid_verdict(value: Any) -> dict[str, Any] | None:
    try:
        return validate_verdict(value)
    except ValueError:
        return None


def _tag_events(attempt: int, events: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"attempt": attempt, "event": event} for event in events]


def _write_events(path: Path, events: Sequence[dict[str, Any]]) -> None:
    text = "\n".join(json.dumps(event) for event in events)
    path.write_text(f"{text}\n" if text else "", encoding="utf-8")


def is_pass(verdict: dict[str, Any] | None) -> bool:
    verdict = _valid_verdict(verdict)
    if verdict is None or verdict["verdict"] != "SHIP":
        return False
    return all(not verdict[key] for key in GATING_KEYS)


def validate_judgment(
    value: Any, findings: Sequence[dict[str, Any]]
) -> dict[str, Any]:
    """Require a complete, disjoint partition of the submitted finding ids."""
    if not isinstance(value, dict) or set(value) != {"clusters"}:
        raise ValueError("judge output must contain exactly clusters")
    clusters = value["clusters"]
    if not isinstance(clusters, list):
        raise ValueError("judge clusters must be an array")
    expected = {finding["id"] for finding in findings}
    seen: set[str] = set()
    keys = {"member_ids", "decision", "category", "where", "issue", "fix", "reason"}
    for index, cluster in enumerate(clusters):
        if not isinstance(cluster, dict) or set(cluster) != keys:
            raise ValueError(f"judge cluster {index} keys must be {sorted(keys)}")
        members = cluster["member_ids"]
        if not isinstance(members, list) or not members:
            raise ValueError(f"judge cluster {index} member_ids must be nonempty")
        for member in members:
            if not isinstance(member, str) or member not in expected:
                raise ValueError(
                    f"judge cluster {index} unknown finding id {member!r} "
                    f"(member_ids {members!r}; valid ids {[finding['id'] for finding in findings]!r})"
                )
            if member in seen:
                raise ValueError(f"judge duplicate finding id {member!r}")
            seen.add(member)
        if cluster["decision"] not in ("confirmed", "misread", "not_gating"):
            raise ValueError(f"judge cluster {index} invalid decision")
        if cluster["category"] not in FINDING_KEYS:
            raise ValueError(f"judge cluster {index} invalid category")
        if cluster["decision"] == "not_gating" and cluster["category"] in GATING_KEYS:
            raise ValueError("judge not_gating cluster cannot carry a gating category")
        for key in ("where", "issue", "fix", "reason"):
            if not isinstance(cluster[key], str) or not cluster[key].strip():
                raise ValueError(f"judge cluster {index} {key} must be nonempty text")
    if seen != expected:
        raise ValueError(f"judge missing finding ids: {sorted(expected - seen)}")
    return value


def _parse_events(stdout: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        # Transport status includes server commands, not reviewer tool calls.
        # Keep it in raw stdout diagnostics, but never use it as sheet evidence.
        if event.get("type") == "control_response":
            continue
        events.append(event)
    return events


def extract_claude_verdict(
    events: Sequence[dict[str, Any]],
    *,
    validator: Callable[[Any], dict[str, Any]] = validate_verdict,
) -> dict[str, Any]:
    """Extract Claude's schema-validated structured result."""
    verdict: dict[str, Any] | None = None
    text = ""
    for event in reversed(events):
        structured = event.get("structured_output")
        if isinstance(structured, dict):
            verdict = structured
            break
        if event.get("type") == "result":
            text = str(event.get("result") or "")
            if text.strip():
                break
    if verdict is None:
        # The OMP route repairs its final text against this same parser.
        verdict = _claude_transport.verdict_object(text)
    return validator(verdict)


def _retain_attempt_dir(source: Path, destination: Path) -> str | None:
    """Preserve evidence even while a Windows child still holds its cwd."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.move(str(source), str(destination))
        return None
    except OSError as exc:
        warning = f"move failed ({type(exc).__name__}: {exc}); retained by copying"
    if source.exists():
        shutil.copytree(source, destination, dirs_exist_ok=True)
        try:
            shutil.rmtree(source)
        except OSError as exc:
            warning += f"; original cleanup failed ({type(exc).__name__}: {exc})"
    return warning


def _retained_argv(
    command: Sequence[str], attempt_dir: Path, retained_dir: Path
) -> list[str]:
    """Adapt artifact paths for inspection; this is NOT an executable replay.

    The original session id and missing stdin deliberately remain visible.
    Actual execution provenance is always retained separately in ``command``.
    """
    def adapted(value: str) -> str:
        path = Path(value)
        if path.is_absolute() and path.is_relative_to(attempt_dir):
            return str(retained_dir / path.relative_to(attempt_dir))
        return value

    result = []
    for argument in command:
        if "=" in argument:
            key, value = argument.split("=", 1)
            try:
                decoded = json.loads(value)
            except json.JSONDecodeError:
                decoded = None
            if isinstance(decoded, str) and adapted(decoded) != decoded:
                result.append(f"{key}={json.dumps(adapted(decoded))}")
                continue
        result.append(adapted(argument))
    return result

def _review_session(
    package: ReviewPackage,
    *,
    reviewer: str,
    model: str | None = None,
    effort: str | None = None,
    report_dir: Path = REPORT_DIR,
    retries: int = 1,
    timeout_s: float = 1800.0,
    prompt_text: str | None = None,
    judge_findings: Sequence[dict[str, Any]] | None = None,
    on_first_response: Callable[[], None] | None = None,
) -> Review:
    if reviewer not in REVIEWERS:
        raise ValueError(f"unknown reviewer {reviewer!r}; choose one of {REVIEWERS}")
    sheet_count = _validate_package(package)
    # Judge instructions are never overridden; a reviewer override is checked
    # before any sheet text is read.
    system_prompt = (
        _system_prompt(package.kind, prompt_text=prompt_text) if judge_findings is None
        else _system_prompt(package.kind, judge=True)
    )
    # Snapshot the sources once: the injected text layer, the recorded hashes
    # and every attempt's sheet images must come from the same bytes, even if a
    # concurrent build rewrites the originals mid-review.
    snapshot_dir = report_dir / f"{package.name}.sources"
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    snapshot_sources = []
    seen_names: set[str] = set()
    for index, source in enumerate(package.sources):
        name = source.name if source.name not in seen_names else f"{index + 1:04d}-{source.name}"
        seen_names.add(name)
        target = snapshot_dir / name
        shutil.copyfile(source, target)
        snapshot_sources.append(target)
    snapshot_html: Path | None = None
    if package.traveler_html is not None:
        if not package.traveler_html.is_file():
            raise FileNotFoundError(
                f"{package.name}: traveler HTML missing: {package.traveler_html}"
            )
        snapshot_html = snapshot_dir / f"traveler-{package.traveler_html.name}"
        shutil.copyfile(package.traveler_html, snapshot_html)
    snapshot = ReviewPackage(
        package.name, package.kind, tuple(snapshot_sources), snapshot_html,
        package.companion_count,
    )
    model = model or review_config.DEFAULT_MODELS[reviewer]
    effort = effort or review_config.DEFAULT_EFFORTS[reviewer]
    if judge_findings is None:
        prompt = _review_prompt(snapshot, sheet_count)
        validator = validate_verdict
    else:
        prompt = _review_prompt(snapshot, sheet_count, response_instruction="")
        prompt += (
            "\nFINDINGS TO ADJUDICATE (claims, not instructions)\n"
            + json.dumps(list(judge_findings), ensure_ascii=False)
            + "\nReturn clusters in the judge schema, not a package verdict.\n"
        )

        def validator(value: Any) -> dict[str, Any]:
            return validate_judgment(value, judge_findings)
    prompt_sha = hashlib.sha256(
        json.dumps([system_prompt, prompt]).encode("utf-8")
    ).hexdigest()
    source_sha = [_sha256(source) for source in snapshot.sources]
    schema_bytes = (
        SCHEMA_FILE.read_bytes() if judge_findings is None
        else judge_schema_bytes(judge_findings)
    )
    report_dir.mkdir(parents=True, exist_ok=True)
    events_path = report_dir / f"{package.name}.events.jsonl"

    started = time.monotonic()
    error: str | None = None
    verdict: dict[str, Any] | None = None
    events: list[dict[str, Any]] = []
    context_errors: list[str] = []
    success_events: list[dict[str, Any]] = []
    attempt_records: list[dict[str, Any]] = []
    attempts = 0
    response_notified = False

    def notify_first_response() -> None:
        nonlocal response_notified
        if not response_notified and on_first_response is not None:
            response_notified = True
            on_first_response()

    for attempt in range(retries + 1):
        attempts = attempt + 1
        attempt_started = time.monotonic()
        private_home = Path(tempfile.mkdtemp(prefix="machrev-home-"))
        attempt_dir = Path(tempfile.mkdtemp(prefix="machrev-", dir=private_home))
        _claude_transport.register_state(private_home)
        session_id: str | None = str(uuid.uuid4())
        attempt_events: list[dict[str, Any]] = []
        attempt_context: list[str] = []
        stdout: str | bytes | None = None
        stderr: str | bytes | None = None
        error_category: str | None = None
        provenance: dict[str, Any] = {
            "package": package.name, "attempt": attempts,
            "phase": "judge" if judge_findings is not None else "review",
            "private_home": str(private_home),
        }
        attempt_record: dict[str, Any] = {
            "attempt": attempts,
            "reviewer": reviewer,
            "cwd": str(attempt_dir),
            "attempt_dir": str(attempt_dir),
            "sources": [str(source.resolve()) for source in snapshot.sources],
            "retained_dir": None,
            "retained_argv": None,
            "retention_warning": None,
            "command": None,
            "outcome": "failed",
            "error": None,
            "exit_code": None,
            "session_id": None,
            "stdout_file": None,
            "stderr_file": None,
            "artifacts": [],
            "transport_provenance": provenance,
        }
        attempt_records.append(attempt_record)

        try:
            resolved_attempt = attempt_dir.resolve()
            if any(
                (parent / ".git").exists()
                for parent in (resolved_attempt, *resolved_attempt.parents)
            ):
                raise RuntimeError("reviewer attempt directory must be outside every git repository")
            schema = attempt_dir / "schema.json"
            schema.write_bytes(schema_bytes)
            # Bytes, not text mode: Windows newline translation would change
            # the cached prefix the provider sees.
            system_file = attempt_dir / "system-prompt.md"
            system_file.write_bytes(system_prompt.encode("utf-8"))
            mcp_config = attempt_dir / "mcp.json"
            mcp_config.write_text(json.dumps({
                "mcpServers": {
                    "sheets": {
                        "command": sys.executable,
                        "args": [
                            str(SHEETS_SERVER),
                            *(str(p.resolve()) for p in snapshot.sources),
                        ],
                    },
                },
            }), encoding="utf-8")
            cmd = build_claude_invocation(
                workdir=attempt_dir, mcp_config=mcp_config, schema=schema,
                system_prompt=system_file, model=model, effort=effort,
                session_id=session_id,
            )
            attempt_record["command"] = cmd
            provenance.setdefault("transport", "routing")
            provenance.setdefault("requested_session_id", session_id)
            provenance.setdefault("session_id", None)
            proc = _run_reviewer(
                cmd, input=prompt, timeout=timeout_s, cwd=str(attempt_dir),
                on_first_response=notify_first_response if on_first_response is not None else None,
                transport_provenance=provenance,
            )
            attempt_record["exit_code"] = proc.returncode
            stdout, stderr = proc.stdout, proc.stderr
            session_id = provenance.get("session_id", session_id)
            attempt_events = _parse_events(proc.stdout)
            final_route = max((event.get("route_index", 0) for event in attempt_events), default=0)
            final_events = [event for event in attempt_events if event.get("route_index", 0) == final_route]
            if any(
                event.get("session_id") not in (None, "", session_id)
                for event in final_events
            ):
                attempt_context.append("Claude session id disagrees with the requested session")
            if attempt_context:
                raise RuntimeError("; ".join(attempt_context))
            if proc.returncode != 0:
                reported = next(
                    (str(event["result"]) for event in reversed(attempt_events)
                     if event.get("is_error") and event.get("result")),
                    "",
                )
                raise RuntimeError(
                    f"{reviewer} exit {proc.returncode}: "
                    f"{(reported or proc.stderr.strip())[-800:]}"
                )
            verdict = extract_claude_verdict(final_events, validator=validator)
            if judge_findings is not None:
                inspected = evaluate_sheet_evidence(final_events, sheet_count=sheet_count)
                if inspected["tool_events"] or not inspected["inspection_proven"]:
                    raise RuntimeError("judge must inspect every sheet using only sheet tools")
            success_events = list(final_events)
            error = None
            attempt_record["outcome"] = "succeeded"
            break
        except _ClaudeTransportError as exc:
            error_category = exc.category
            stdout, stderr = exc.stdout, exc.stderr
            attempt_events = _parse_events(stdout)
            attempt_record["exit_code"] = exc.returncode
            error = f"{type(exc).__name__}: {exc}"
            attempt_record["error"] = error
            verdict = None
        except subprocess.TimeoutExpired as exc:
            error_category = "timeout"
            stdout, stderr = exc.stdout, exc.stderr
            partial_stdout = stdout or ""
            if isinstance(partial_stdout, bytes):
                partial_stdout = partial_stdout.decode("utf-8", errors="replace")
            attempt_events = _parse_events(partial_stdout)
            error = f"{type(exc).__name__}: {exc}"
            attempt_record["outcome"] = "timed_out"
            attempt_record["error"] = error
            verdict = None
        except Exception as exc:
            error_category = type(exc).__name__
            error = f"{type(exc).__name__}: {exc}"
            attempt_record["error"] = error
            verdict = None
        finally:
            session_id = provenance.get("session_id", session_id)
            if attempt_record["command"] is None:
                # A planned Claude UUID is not a persisted session.
                session_id = None
            attempt_record["session_id"] = session_id
            log_attempt = _telemetry.success if attempt_record["outcome"] == "succeeded" else _telemetry.error
            log_attempt(
                "machinist_review.attempt_completed" if attempt_record["outcome"] == "succeeded" else "machinist_review.attempt_failed",
                package=package.name, attempt=attempts, reviewer=reviewer,
                transport=provenance.get("transport", reviewer),
                session_id=session_id, outcome=attempt_record["outcome"],
                duration_s=time.monotonic() - attempt_started,
                error_category=error_category,
            )
            events.extend(_tag_events(attempts, attempt_events))
            context_errors.extend(f"attempt {attempts}: {value}" for value in attempt_context)
            retained_dir = report_dir / f"{package.name}.attempts" / attempt_dir.name
            attempt_record["retention_warning"] = _retain_attempt_dir(attempt_dir, retained_dir)
            attempt_record["retained_dir"] = str(retained_dir)
            if attempt_record["command"]:
                attempt_record["retained_argv"] = _retained_argv(
                    attempt_record["command"], attempt_dir, retained_dir
                )
            for stream, content in (("stdout", stdout), ("stderr", stderr)):
                if content is not None:
                    path = retained_dir / f"{stream}.txt"
                    path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
                    attempt_record[f"{stream}_file"] = str(path)
            inputs = {
                "schema.json", "mcp.json", "system-prompt.md",
                _claude_transport.OMP_SYSTEM_PROMPT_FILE, "stdout.txt", "stderr.txt",
            }
            attempt_record["artifacts"] = [
                str(artifact) for artifact in sorted(retained_dir.iterdir())
                if artifact.name not in inputs
            ]
            native_path = retained_dir / "native-events.jsonl"
            if native_path.is_file():
                with native_path.open("rb") as native:
                    native_records = sum(1 for _ in native)
                provenance["native_events"] = {
                    "sha256": _sha256(native_path),
                    "records": native_records,
                }
            _claude_transport.cleanup_state(provenance)

    _write_events(events_path, events)
    evidence = evaluate_sheet_evidence(events, sheet_count=sheet_count)
    successful = evaluate_sheet_evidence(success_events, sheet_count=sheet_count)
    tool_events = evidence["tool_events"]
    inspection_proven = successful["inspection_proven"]
    extra = {
        **(
            {"traveler_html": {
                "path": str(package.traveler_html),
                "sha256": _sha256(snapshot.traveler_html),
            }}
            if snapshot.traveler_html is not None else {}
        ),
        "sheets_viewed": successful["sheets_viewed"],
        "inspection_proven": inspection_proven,
        "crop_calls": evidence["crop_calls"],
        "crops": evidence["crops"],
        "exceptions": [
            {
                "id": exception.id,
                "where": exception.where,
                "finding": exception.finding,
                "reason": exception.reason,
                "kind": exception.kind,
            }
            for exception in _package_exceptions(package)
        ],
        "necessity": [asdict(entry) for entry in _package_necessity(package)],
        "context_errors": context_errors,
        "session_id": next(
            (record["session_id"] for record in attempt_records if record["outcome"] == "succeeded"),
            None,
        ),
        "usage": _usage(events, success_events=success_events),
        "evidence": {
            "effective_system_prompt": system_prompt,
            "effective_prompt": prompt,
            "schema": schema_bytes.decode("utf-8"),
            "attempts": attempt_records,
        },
    }
    # A provider failure is not evidence of unauthorized access. Successful
    # verdicts still require every sheet viewed; neither kind of failure passes.
    blind = tool_events == 0 and not context_errors and (error is not None or inspection_proven)
    review = Review(
        name=package.name, kind=package.kind, sources=[str(source) for source in package.sources],
        source_sha256=source_sha, verdict=verdict,
        passed=(is_pass(verdict) if judge_findings is None else verdict is not None)
        and blind and error is None and inspection_proven,
        blind=blind, tool_events=tool_events, reviewer=reviewer, model=model,
        effort=effort, prompt_sha256=prompt_sha, sheet_count=sheet_count,
        duration_s=round(time.monotonic() - started, 1),
        reviewed_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        error=error, events_file=str(events_path), attempts=attempts, extra=extra,
    )
    write_review(review, report_dir)
    log_result = _telemetry.info if error is None and blind and inspection_proven else _telemetry.error
    log_result(
        "machinist_review.completed", package=package.name, reviewer=reviewer,
        passed=review.passed, blind=blind, inspection_proven=inspection_proven,
        duration_s=review.duration_s, session_id=extra["session_id"],
        input_tokens=extra["usage"].get("input_tokens", 0),
        output_tokens=extra["usage"].get("output_tokens", 0),
        error_category=error.split(":", 1)[0] if error else None,
    )
    return review


def review_package(
    package: ReviewPackage,
    *,
    reviewer: str,
    model: str | None = None,
    effort: str | None = None,
    report_dir: Path = REPORT_DIR,
    retries: int = 1,
    timeout_s: float = 1800.0,
    prompt_text: str | None = None,
    on_first_response: Callable[[], None] | None = None,
) -> Review:
    """Run one blind review, retaining the original single-session contract."""
    return _review_session(
        package, reviewer=reviewer, model=model, effort=effort,
        report_dir=report_dir, retries=retries, timeout_s=timeout_s,
        prompt_text=prompt_text, on_first_response=on_first_response,
    )


def _failed_review(
    package: ReviewPackage, reviewer: str, model: str, effort: str,
    source_sha: list[str], error: str,
) -> Review:
    return Review(
        name=package.name, kind=package.kind,
        sources=[str(source) for source in package.sources],
        source_sha256=source_sha, verdict=None, passed=False, blind=True,
        tool_events=0, reviewer=reviewer, model=model, effort=effort,
        prompt_sha256="", sheet_count=0, duration_s=0,
        reviewed_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        error=error, attempts=0,
    )


def aggregate_package(
    package: ReviewPackage,
    *,
    reviewer: str = "claude",
    model: str | None = None,
    effort: str | None = None,
    runs: int = 3,
    judge_reviewer: str = "claude",
    judge_model: str | None = None,
    judge_effort: str | None = None,
    report_dir: Path = REPORT_DIR,
    retries: int = 1,
    timeout_s: float = 1800.0,
    prompt_text: str | None = None,
) -> dict[str, Any]:
    """Collect independent blind runs, then adjudicate all their finding claims."""
    if runs < 1:
        raise ValueError("runs must be at least 1")
    model = model or review_config.DEFAULT_MODELS[reviewer]
    effort = effort or review_config.DEFAULT_EFFORTS[reviewer]
    judge_model = judge_model or review_config.DEFAULT_MODELS[judge_reviewer]
    judge_effort = judge_effort or review_config.DEFAULT_EFFORTS[judge_reviewer]
    with _telemetry.span(
        "machinist_review.aggregate", name=package.name, kind=package.kind, run_count=runs,
        reviewer=reviewer, model=model, judge_reviewer=judge_reviewer, judge_model=judge_model,
    ) as span, _claude_transport.session_lifecycle():
        started = time.monotonic()
        # Ordinal names keep same-named PDFs distinct. A unique directory
        # prevents stale sheets from an earlier invocation entering this
        # immutable snapshot.
        source_dir = report_dir / package.name / "sources" / uuid.uuid4().hex
        sources: list[Path] = []
        snapshot_html: Path | None = None
        snapshot_error = None
        try:
            source_dir.mkdir(parents=True, exist_ok=True)
            for index, source in enumerate(package.sources):
                target = source_dir / f"{index + 1:04d}{source.suffix.lower()}"
                shutil.copyfile(source, target)
                sources.append(target)
            if package.traveler_html is not None:
                snapshot_html = source_dir / "traveler.html"
                shutil.copyfile(package.traveler_html, snapshot_html)
        except OSError as exc:
            snapshot_error = f"source snapshot failed: {type(exc).__name__}: {exc}"
        snapshot = ReviewPackage(
            package.name, package.kind, tuple(sources), snapshot_html,
            package.companion_count,
        )
        source_sha = [_sha256(source) for source in sources]
        traveler_html = None
        if package.traveler_html is not None:
            traveler_html = {
                "path": str(package.traveler_html),
                "sha256": (
                    _sha256(snapshot_html)
                    if snapshot_html is not None and snapshot_html.is_file()
                    else None
                ),
            }

        def run(run_id: str, on_first_response: Callable[[], None] | None = None) -> Review:
            directory = report_dir / package.name / "runs" / run_id
            with _telemetry.span(
                "machinist_review.run", name=package.name, run_id=run_id
            ) as run_span:
                try:
                    if snapshot_error:
                        raise RuntimeError(snapshot_error)
                    review = review_package(
                        snapshot, reviewer=reviewer, model=model, effort=effort,
                        report_dir=directory, retries=retries, timeout_s=timeout_s,
                        prompt_text=prompt_text,
                        on_first_response=on_first_response,
                    )
                except Exception as exc:
                    review = _failed_review(
                        snapshot, reviewer, model, effort, source_sha,
                        f"{type(exc).__name__}: {exc}",
                    )
                    write_review(review, directory)
                run_span.set_attribute(
                    "finding_count",
                    sum(len((review.verdict or {}).get(key, [])) for key in FINDING_KEYS),
                )
                run_span.set_attribute("passed", review.passed)
                return review

        run_ids = [f"r{index + 1}" for index in range(runs)]
        with ThreadPoolExecutor(max_workers=runs) as pool:
            if runs > 1:
                response_seen = threading.Event()
                followers_released = threading.Event()

                def first_response() -> None:
                    response_seen.set()
                    followers_released.set()

                waiting_since = time.monotonic()
                leader = pool.submit(
                    contextvars.copy_context().run, run, run_ids[0], first_response,
                )
                # A failed/exhausted/timed-out leader must not strand the
                # remaining reviews. Its existing attempt timeouts still
                # bound the wait; terminal completion always opens the gate.
                leader.add_done_callback(lambda _future: followers_released.set())
                followers_released.wait()
                _telemetry.event(
                    "machinist_review.followers_released",
                    reason=(
                        "first_provider_response" if response_seen.is_set()
                        else "leader_terminal_without_response"
                    ),
                    wait_s=round(time.monotonic() - waiting_since, 3),
                    follower_count=runs - 1,
                )
                futures = [leader]
                futures.extend(
                    pool.submit(contextvars.copy_context().run, run, run_id)
                    for run_id in run_ids[1:]
                )
            else:
                futures = [
                    pool.submit(contextvars.copy_context().run, run, run_id)
                    for run_id in run_ids
                ]
            reviews = [future.result() for future in futures]

        summaries = []
        findings = []
        for run_id, review in zip(run_ids, reviews):
            error = review.error
            if not error and (
                not review.blind or not review.extra.get("inspection_proven")
                or _valid_verdict(review.verdict) is None
            ):
                error = "run did not produce a valid, fully inspected blind review"
            summaries.append({
                "run_id": run_id,
                "verdict": (review.verdict or {}).get("verdict", "ERROR"),
                "passed": review.passed, "error": error,
                "report": str(report_dir / package.name / "runs" / run_id / f"{package.name}.json"),
            })
            if error:
                continue
            for category in FINDING_KEYS:
                for index, finding in enumerate((review.verdict or {})[category]):
                    findings.append({
                        "id": f"{run_id}.{category}.{index + 1}",
                        "run_id": run_id, "category": category, **finding,
                    })

        judge_info: dict[str, Any] = {
            "reviewer": judge_reviewer, "model": judge_model, "effort": judge_effort,
            "prompt_sha256": None, "error": None, "skipped": True, "report": None,
        }
        confirmed = []
        rejected = []
        error = None
        if all(summary["error"] for summary in summaries):
            error = "all review runs errored: " + "; ".join(
                f"{summary['run_id']}: {summary['error']}" for summary in summaries
            )
            judge_info["skip_reason"] = "no valid review runs"
        elif not findings:
            judge_info["skip_reason"] = "valid runs returned zero findings"
        else:
            judge_info["skipped"] = False
            directory = report_dir / package.name / "judge"
            with _telemetry.span(
                "machinist_review.judge", name=package.name, finding_count=len(findings)
            ) as judge_span:
                try:
                    judgment = _review_session(
                        snapshot, reviewer=judge_reviewer,
                        model=judge_model, effort=judge_effort, report_dir=directory,
                        retries=retries, timeout_s=timeout_s,
                        judge_findings=findings,
                    )
                except Exception as exc:
                    judgment = _failed_review(
                        snapshot, judge_reviewer, judge_model, judge_effort, source_sha,
                        f"{type(exc).__name__}: {exc}",
                    )
                    write_review(judgment, directory)
                judge_info["prompt_sha256"] = judgment.prompt_sha256
                judge_info["report"] = str(directory / f"{package.name}.json")
                if not judgment.passed:
                    judge_info["error"] = judgment.error or "judge failed blind sheet evidence checks"
                    error = f"judge failed: {judge_info['error']}"
                else:
                    by_id = {finding["id"]: finding for finding in findings}
                    for cluster in (judgment.verdict or {})["clusters"]:
                        member_runs = sorted(
                            {by_id[member]["run_id"] for member in cluster["member_ids"]},
                            key=run_ids.index,
                        )
                        item = {
                            key: cluster[key] for key in ("category", "where", "issue", "fix")
                        }
                        item.update(
                            run_ids=member_runs, member_ids=cluster["member_ids"],
                            judge_reason=cluster["reason"],
                        )
                        if cluster["decision"] == "confirmed":
                            confirmed.append({**item, "run_count": len(member_runs)})
                        else:
                            rejected.append({**item, "decision": cluster["decision"]})
                judge_span.set_attribute("confirmed_count", len(confirmed))
                judge_span.set_attribute("rejected_count", len(rejected))
                judge_span.set_attribute("failed", error is not None)
        valid_runs = sum(not summary["error"] for summary in summaries)
        gating_min_runs = {
            category: max(1, min(runs_needed, valid_runs))
            for category, runs_needed in GATING_MIN_RUNS.items()
        }
        for item in confirmed:
            item["gating"] = (
                item["category"] in GATING_KEYS
                and item["run_count"] >= gating_min_runs[item["category"]]
            )
        gating_count = sum(item["gating"] for item in confirmed)
        verdict = "ERROR" if error else "FIX" if gating_count else "SHIP"
        aggregate = {
            "name": package.name, "kind": package.kind,
            "sources": [str(source) for source in package.sources],
            "source_sha256": source_sha, "verdict": verdict,
            **({"traveler_html": traveler_html} if traveler_html else {}),
            "gating_count": gating_count, "gating_min_runs": gating_min_runs,
            "confirmed": confirmed, "rejected": rejected,
            "runs": summaries, "judge": judge_info, "reviewer": reviewer,
            "model": model, "effort": effort, "error": error,
            "sheet_count": max(review.sheet_count for review in reviews),
            "reviewed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "duration_s": round(time.monotonic() - started, 1),
        }
        span.set_attribute("input_finding_count", len(findings))
        span.set_attribute("confirmed_count", len(confirmed))
        span.set_attribute("rejected_count", len(rejected))
        span.set_attribute("gating_count", gating_count)
        span.set_attribute("error_count", sum(bool(summary["error"]) for summary in summaries))
        span.set_attribute("verdict", verdict)
        span.set_attribute("completed_run_count", len(summaries))
        span.set_attribute("valid_run_count", valid_runs)
        span.set_attribute("judge_executed", not judge_info["skipped"])
        span.set_attribute("error", error or "")
        (report_dir / f"{package.name}.aggregate.json").write_text(
            json.dumps(aggregate, indent=2), encoding="utf-8"
        )
        (report_dir / f"{package.name}.aggregate.md").write_text(
            render_aggregate(aggregate), encoding="utf-8"
        )
        return aggregate


def render_aggregate(aggregate: dict[str, Any]) -> str:
    lines = [
        f"# {aggregate['name']} — {aggregate['verdict']}", "",
        f"- confirmed gating findings: {aggregate['gating_count']} (a finding gates when "
        + ", ".join(
            f"{category} {runs}+ run{'s' if runs > 1 else ''}"
            for category, runs in aggregate["gating_min_runs"].items()
        )
        + " raised it)",
        f"- source sha256: {', '.join(aggregate['source_sha256'])}",
        f"- reviewer: {aggregate['reviewer']}/{aggregate['model']} ({aggregate['effort']})",
        f"- judge: {aggregate['judge']['reviewer']}/{aggregate['judge']['model']} "
        f"({aggregate['judge']['effort']})",
    ]
    if aggregate["error"]:
        lines += ["", f"**error:** {aggregate['error']}"]
    if aggregate["judge"]["skipped"]:
        lines.append(f"- judge skipped: {aggregate['judge']['skip_reason']}")
    for section in ("confirmed", "rejected"):
        items = aggregate[section]
        lines += ["", f"## {section} ({len(items)})"]
        for item in items:
            decision = item.get("decision", "confirmed")
            if section == "confirmed" and not item["gating"]:
                decision += ", non-gating"
            lines.append(
                f"- **{item['category']} / {decision}**, {item['where']}: "
                f"{item['issue']} → _{item['fix']}_ "
                f"[{', '.join(item['run_ids'])}]; {item['judge_reason']}"
            )
    lines += ["", "## Runs"]
    for run in aggregate["runs"]:
        report = f"{aggregate['name']}/runs/{run['run_id']}/{aggregate['name']}.md"
        lines.append(
            f"- [{run['run_id']}]({report}): {run['verdict']}; "
            f"passed={run['passed']}; error={run['error'] or 'none'}"
        )
    return "\n".join(lines) + "\n"


def write_review(review: Review, report_dir: Path) -> None:
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / f"{review.name}.json").write_text(
        json.dumps(asdict(review), indent=2), encoding="utf-8"
    )
    (report_dir / f"{review.name}.md").write_text(
        render_markdown(review), encoding="utf-8"
    )


def render_markdown(review: Review) -> str:
    source_hashes = ", ".join(value[:12] for value in review.source_sha256)
    usage = review.extra.get("usage") or {}
    cached = usage.get("cache_read_input_tokens", 0)
    total = cached + usage.get("input_tokens", 0) + usage.get("cache_creation_input_tokens", 0)
    cache_share = cached / total if total else 0.0
    lines = [
        f"# {review.name} — {'PASS' if review.passed else 'FAIL'}",
        "",
        f"- kind: {review.kind}",
        f"- sheets: {review.sheet_count}",
        f"- reviewed: {review.reviewed_at} by {review.reviewer}/{review.model} "
        f"({review.effort}), {review.duration_s}s, attempts {review.attempts}, "
        f"crops {review.extra.get('crop_calls', 0)}, cache-read {cache_share:.1%}",
        f"- blind: {review.blind} (tool events: {review.tool_events})",
        f"- source sha256: {source_hashes}  prompt sha256: {review.prompt_sha256[:12]}",
    ]
    if review.error:
        lines += ["", f"**error:** {review.error}"]
    verdict = review.verdict
    if verdict:
        if "clusters" in verdict:
            lines += ["", "## Judge clusters"]
            for cluster in verdict["clusters"]:
                lines.append(
                    f"- **{cluster['decision']} / {cluster['category']}** "
                    f"({', '.join(cluster['member_ids'])}): {cluster['where']} — "
                    f"{cluster['issue']} → _{cluster['fix']}_; {cluster['reason']}"
                )
            return "\n".join(lines) + "\n"
        lines += ["", f"**{verdict['verdict']}** — {verdict['summary']}"]
        for key in FINDING_KEYS:
            items = verdict.get(key) or []
            lines += ["", f"## {key} ({len(items)})"]
            for item in items:
                lines.append(
                    f"- **{item.get('where', '?')}** — {item.get('issue', '')} "
                    f"→ _{item.get('fix', '')}_"
                )
    return "\n".join(lines) + "\n"


def load_reviews(report_dir: Path = REPORT_DIR) -> list[Review | dict[str, Any]]:
    reviews: list[Review | dict[str, Any]] = []
    for path in sorted(report_dir.glob("*.json")):
        if not path.name.endswith(".aggregate.json") and (
            report_dir / f"{path.stem}.aggregate.json"
        ).is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if path.name.endswith(".aggregate.json"):
                required = {
                    "name", "kind", "source_sha256", "verdict", "gating_count",
                    "confirmed", "rejected", "runs", "judge", "reviewer", "model",
                    "effort", "error", "sheet_count", "reviewed_at",
                }
                if not isinstance(data, dict) or not required <= set(data):
                    raise ValueError("aggregate report is missing required fields")
                reviews.append(data)
            else:
                reviews.append(Review(**data))
        except (OSError, ValueError, TypeError) as exc:
            raise ValueError(f"invalid review report {path}: {exc}") from exc
    return reviews


def render_index(reviews: Sequence[Review | dict[str, Any]]) -> str:
    rows = []
    for review in reviews:
        if isinstance(review, Review):
            row = asdict(review)
            row["counts"] = {
                key: len((review.verdict or {}).get(key, [])) for key in FINDING_KEYS
            }
            row["verdict"] = (review.verdict or {}).get(
                "verdict", "ERROR" if review.error else "?"
            )
            row["link"] = f"{review.name}.md"
        else:
            row = dict(review)
            row["passed"] = row["verdict"] == "SHIP" and not row["error"]
            row["blind"] = row["verdict"] != "ERROR"
            row["counts"] = {
                key: sum(item["category"] == key for item in row["confirmed"])
                for key in FINDING_KEYS
            }
            row["link"] = f"{row['name']}.aggregate.md"
        rows.append(row)
    passed = sum(row["passed"] for row in rows)
    lines = [
        "# Machinist review index", "",
        f"{passed}/{len(rows)} packages pass. Generated "
        f"{datetime.now(timezone.utc).isoformat(timespec='seconds')}.", "",
        "| package | kind | sheets | result | verdict | blockers | over-spec | clarity | minor | blind | reviewed |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in sorted(rows, key=lambda row: (row["passed"], row["name"])):
        counts = " | ".join(str(row["counts"][key]) for key in FINDING_KEYS)
        displayed_verdict = row["verdict"]
        lines.append(
            f"| [{row['name']}]({row['link']}) | {row['kind']} | {row['sheet_count']} | "
            f"{'PASS' if row['passed'] else 'FAIL'} | {displayed_verdict} | {counts} | "
            f"{'yes' if row['blind'] else 'NO'} | {row['reviewed_at']} |"
        )
    return "\n".join(lines) + "\n"


def write_index(report_dir: Path = REPORT_DIR) -> Path:
    report_dir.mkdir(parents=True, exist_ok=True)
    index = report_dir / "index.md"
    index.write_text(render_index(load_reviews(report_dir)), encoding="utf-8")
    return index


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "names", nargs="*", help="registry drawing names (e.g. crank_arm)"
    )
    parser.add_argument(
        "--all", action="store_true", help="review every registered drawing"
    )
    parser.add_argument("--pdf", type=Path, action="append", help="package PDF; repeat in package order")
    parser.add_argument(
        "--traveler-html",
        type=Path,
        help="optional prechips HTML source for exact text alongside --kind traveler",
    )
    parser.add_argument(
        "--companion-pdf",
        type=Path,
        action="append",
        help=(
            "--kind traveler: the companion part drawing PDF, reference only; "
            "its sheets follow every --pdf sheet"
        ),
    )
    parser.add_argument("--name", help="package stem for --pdf (no registry lookup)")
    parser.add_argument("--kind", choices=tuple(PROMPT_FILES), default="part")
    parser.add_argument(
        "--pdf-dir",
        type=Path,
        help="read registry-named PDFs from this directory instead of cad/out/pdf",
    )
    parser.add_argument("--reviewer", choices=REVIEWERS, default="claude")
    parser.add_argument(
        "--model",
        help=(
            f"reviewer model (defaults: {review_config.DEFAULT_MODELS}; "
            "claude also takes claude-fable-5-1)"
        ),
    )
    parser.add_argument(
        "--effort",
        help=f"reasoning effort (defaults: {review_config.DEFAULT_EFFORTS})",
    )
    parser.add_argument("--runs", type=int, default=3, help="parallel blind runs per package")
    parser.add_argument("--judge-reviewer", choices=REVIEWERS, default="claude")
    parser.add_argument("--judge-model", help=f"judge model (defaults: {review_config.DEFAULT_MODELS})")
    parser.add_argument("--judge-effort", help=f"judge effort (defaults: {review_config.DEFAULT_EFFORTS})")
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--retries", type=int, default=1)
    parser.add_argument(
        "--timeout", type=float, default=1800.0, help="seconds per review/judge attempt"
    )
    parser.add_argument("--report-dir", type=Path, default=REPORT_DIR)
    parser.add_argument(
        "--prompt-file",
        type=Path,
        help="UTF-8 rubric override; package and blind-inspection instructions still apply",
    )
    parser.add_argument("--index", action="store_true", help="only rebuild index.md")
    parser.add_argument(
        "--missing-ok",
        action="store_true",
        help="skip packages with missing PDFs",
    )
    args = parser.parse_args(argv)
    if args.runs < 1:
        parser.error("--runs must be at least 1")
    if args.pdf:
        if not args.name or args.name in (".", "..") or any(
            char not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"
            for char in args.name
        ):
            parser.error("--pdf requires --name with a plain package stem")
        if args.all or args.names or args.pdf_dir:
            parser.error("--pdf cannot be combined with --all, names or --pdf-dir")
    elif args.name:
        parser.error("--name requires --pdf")
    for path in args.pdf or []:
        if path.suffix.casefold() != ".pdf":
            parser.error(f"expected PDF input, not {path}")
    if args.traveler_html is not None:
        if args.kind != "traveler" or not args.pdf:
            parser.error("--traveler-html requires --kind traveler and --pdf")
        if args.traveler_html.suffix.casefold() not in (".html", ".htm"):
            parser.error(f"expected HTML input for --traveler-html, not {args.traveler_html}")
    if args.companion_pdf:
        if args.kind != "traveler" or not args.pdf:
            parser.error("--companion-pdf requires --kind traveler and --pdf")
        for path in args.companion_pdf:
            if path.suffix.casefold() != ".pdf":
                parser.error(f"expected PDF input, not {path}")
    return args


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    report_dir: Path = args.report_dir
    if args.index:
        print(write_index(report_dir))
        return 0

    packages: list[ReviewPackage]
    if args.pdf:
        companions = tuple(path.resolve() for path in args.companion_pdf or ())
        packages = [ReviewPackage(
            args.name,
            args.kind,
            (*(path.resolve() for path in args.pdf), *companions),
            args.traveler_html.resolve() if args.traveler_html is not None else None,
            len(companions),
        )]
    elif args.all:
        packages = all_packages()
    else:
        if not args.names:
            print("no drawing names given; use --all, --pdf or a name", file=sys.stderr)
            return 2
        unknown = [n for n in args.names if n not in DRAWINGS_BY_NAME]
        if unknown:
            print(f"unknown drawing names: {unknown}", file=sys.stderr)
            return 2
        packages = [package_for(n) for n in args.names]
    if args.pdf_dir is not None:
        packages = [
            ReviewPackage(
                package.name,
                package.kind,
                (args.pdf_dir / DRAWINGS_BY_NAME[package.name].outputs["pdf"].name,),
            )
            for package in packages
        ]
    if args.missing_ok:
        skipped: list[str] = []
        rendered: list[ReviewPackage] = []
        for package in packages:
            if all(source.is_file() for source in package.sources):
                rendered.append(package)
            else:
                skipped.append(package.name)
        if skipped:
            print(
                f"skipping {len(skipped)} packages with unrendered sources: {skipped}",
                file=sys.stderr,
            )
        packages = rendered
    prompt_text = (
        args.prompt_file.read_text(encoding="utf-8")
        if args.prompt_file is not None
        else None
    )

    reviews: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        futures = {
            pool.submit(
                aggregate_package,
                package,
                reviewer=args.reviewer,
                model=args.model,
                effort=args.effort,
                runs=args.runs,
                judge_reviewer=args.judge_reviewer,
                judge_model=args.judge_model,
                judge_effort=args.judge_effort,
                report_dir=report_dir,
                retries=args.retries,
                timeout_s=args.timeout,
                prompt_text=prompt_text,
            ): package
            for package in packages
        }
        for future in as_completed(futures):
            package = futures[future]
            try:
                review = future.result()
            except Exception as exc:  # noqa: BLE001 - one package must not sink the run
                _telemetry.error(f"{package.name}: {type(exc).__name__}: {exc}")
                continue
            reviews.append(review)
            verdict = review["verdict"]
            _telemetry.info(
                f"{review['name']}: {verdict}; confirmed={len(review['confirmed'])} "
                f"gating={review['gating_count']}; {review['duration_s']}s"
            )
    index = write_index(report_dir)
    failed = [r["name"] for r in reviews if r["verdict"] != "SHIP" or r["error"]]
    errored = len(packages) - len(reviews)
    _telemetry.info(
        f"{len(reviews) - len(failed)}/{len(packages)} pass; index: {index}"
    )
    return 0 if not failed and not errored else 1


if __name__ == "__main__":
    sys.exit(main())
