"""Build-session connection, document cleanup and teardown.

Separate module so edits affect only recipes that use this scope.
"""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

# Recipe-inert (in no cache key; see its docstring and check:inert). Imported as a
# module and used by attribute: it reads these helpers the same way, so neither
# side needs the other fully initialised at import time.
import _seat_forensics
import _telemetry
import _watchdog  # COM crash/hang watchdog (started per session in run_build)
from _com import _early_bound, _read_member, _scalar
from _paths import CAD_ROOT, PART_TEMPLATE

_T0 = time.perf_counter()


_PREF_DEFAULT_PART_TEMPLATE = 8  # swUserPreferenceStringValue_e.swDefaultTemplatePart


@_telemetry.traced("seat.pin_part_template")
def _pin_default_part_template(adapter: Any) -> None:
    """Point the seat's default part template at the repo-owned PRTDOT.

    ``NewPart()`` inherits DimXpert defaults that COM cannot write (decimals and
    angular block tolerance). Pinning the repo PRTDOT removes per-seat drift
    and folds the template into every part's cache key; ``apply_block_tolerances``
    still validates the read-only prefs against ``title_block.yaml``.
    """
    if not PART_TEMPLATE.is_file() or PART_TEMPLATE.stat().st_size == 0:
        raise FileNotFoundError(f"repo part template missing: {PART_TEMPLATE}")
    sw = adapter.swApp
    ok = adapter._attempt(
        lambda: sw.SetUserPreferenceStringValue(
            _PREF_DEFAULT_PART_TEMPLATE, str(PART_TEMPLATE)
        ),
        default=False,
    )
    got = str(
        adapter._attempt(
            lambda: sw.GetUserPreferenceStringValue(_PREF_DEFAULT_PART_TEMPLATE),
            default="",
        )
        or ""
    )
    if not ok or not got or Path(got).resolve() != PART_TEMPLATE.resolve():
        raise RuntimeError(
            f"failed to pin default part template: set={ok} readback={got!r}"
        )
    _telemetry.success(f"default part template pinned -> {PART_TEMPLATE.name}")


def _visible_document_paths(adapter: Any) -> list[str]:
    """Paths of the documents a user could see in the session (not Toolbox
    residents), for the post-CloseAllDocuments check."""
    paths: list[str] = []
    doc = adapter.swApp.GetFirstDocument()
    while doc is not None:
        doc = _early_bound(doc, "IModelDoc2")
        if bool(doc.Visible):
            paths.append(str(doc.GetPathName() or ""))
        doc = doc.GetNext()
    return paths


def _resident_output_documents(adapter: Any) -> list[str]:
    """Paths of resident documents (visible or hidden) under ``cad/out``.

    Hidden residents still hold Windows share locks on their files; Toolbox
    library parts live outside ``cad/out`` and are excluded.
    """
    out_root = (CAD_ROOT / "out").resolve()
    paths: list[str] = []
    doc = adapter.swApp.GetFirstDocument()
    while doc is not None:
        doc = _early_bound(doc, "IModelDoc2")
        path = str(doc.GetPathName() or "")
        if path and Path(path).resolve().is_relative_to(out_root):
            paths.append(path)
        doc = doc.GetNext()
    return paths


def discard_open_documents(adapter: Any) -> None:
    """Close all open documents without triggering a Save Modified Documents prompt.

    ``CloseAllDocuments(True)`` still pops the save modal for dirty referenced
    children in 3DX R2026x, hanging headless runs. Mirrors
    ``package_native._discard_open_documents``: closes active docs by title via
    ``CloseDoc`` first (refusing empty titles, which no-op on assemblies), then
    calls ``CloseAllDocuments(True)`` as a backstop.
    """
    for _ in range(500):
        doc = adapter._attempt(
            lambda: _read_member(adapter.swApp, "IActiveDoc2"), default=None
        )
        if doc is None:
            break
        title = str(_read_member(doc, "GetTitle") or "")
        if not title:
            raise RuntimeError(
                "active document has an empty title -- refusing CloseDoc(''), which "
                "silently no-ops on assemblies and would leave the document resident"
            )
        adapter._attempt(lambda t=title: adapter.swApp.CloseDoc(t), default=None)
    adapter._attempt(lambda: adapter.swApp.CloseAllDocuments(True), default=None)


# Telemetry helper parameter names; rename colliding captured keys instead of dropping them.
_TELEMETRY_OWNED_KEYS = frozenset({"name", "message", "service", "exc_info"})


def _attributes_of(values: Mapping[str, Any]) -> dict[str, Any]:
    """Captured values as telemetry attributes: scalars, no shadowed keywords."""
    return {
        (f"captured_{key}" if key in _TELEMETRY_OWNED_KEYS else key): _scalar(value)
        for key, value in values.items()
    }


def run_build(build: Callable[[Any], dict[str, str]]) -> int:
    """Connect, run ``build(adapter)``, disconnect; return a process exit code."""
    from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter

    # Build output carries non-ASCII (e.g. the "A ∩ B" named-axis labels). When
    # stdout is redirected to a file/pipe Windows defaults it to cp1252, so the
    # first such print would raise UnicodeEncodeError and abort the build. Force
    # UTF-8 so a piped from-scratch build doesn't depend on PYTHONUTF8=1.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")

    script = Path(sys.argv[0]).stem if sys.argv and sys.argv[0] else "build"
    # Derive the target name from script/argv so span titles name the part/assembly/drawing.
    if script == "refresh_assembly" and len(sys.argv) > 1:
        target = sys.argv[1].removesuffix(".SLDASM").replace("_", "-")
    elif script.startswith("draw_"):
        target = script.removeprefix("draw_")
    else:
        target = script.removeprefix("build_").removesuffix("_assembly")

    # Classify build scripts vs. non-build tools (verify, export, probes) to
    # control the <kind>.build grouping span and fallback service label.
    if script == "refresh_assembly":
        kind: str | None = "assembly"
    elif script.startswith("build_"):
        kind = "assembly" if script.endswith("_assembly") else "part"
    elif script.startswith("draw_"):
        kind = "drawing"
    else:
        kind = None
    # Fallback service name for standalone runs; dodo's OTEL_SERVICE_NAME wins under doit.
    if kind == "drawing":
        _telemetry.set_service("drawing-export")
    elif kind is not None:
        _telemetry.set_service(f"{kind}-build")

    def _run() -> dict[str, str]:
        # Guard against doit-launched COM tasks that forgot dodo._com_seat():
        # TRACEPARENT is injected by doit, HARMONIC_COM_SEAT by _com_seat.
        # Standalone runs (no TRACEPARENT) remain exempt.
        if os.environ.get("TRACEPARENT") and not os.environ.get("HARMONIC_COM_SEAT"):
            raise RuntimeError(
                "COM build launched under doit without holding the SolidWorks seat "
                "(HARMONIC_COM_SEAT unset) -- a COM task is missing _com_seat(); "
                "see dodo.py._com_seat"
            )
        # Crash/hang watchdog (see _watchdog.py): exits on new sldexitapp.exe or 15 min idle.
        adapter = PyWin32Adapter({})
        _watchdog.start()
        try:
            with _telemetry.span("sw.connect"):
                _telemetry.info("connecting to SolidWorks")
                # Snapshot existing PIDs before connect so provenance distinguishes
                # newly launched seats from attached ones.
                with _telemetry.span("sw.dispatch"):
                    _seat_forensics.note_seats_before_connect()
                    adapter.connect()
                _telemetry.success("connected")
                # Record seat PID, age, memory, and startup readiness before any work.
                with _telemetry.span("seat.identity"):
                    provenance = _seat_forensics.record_seat_provenance(adapter)
                # Close stale cad/out docs (hidden included) so saves do not hit
                # share locks; Toolbox library parts outside cad/out are ignored.
                with _telemetry.span("seat.discard"):
                    discard_open_documents(adapter)
                    holding = _resident_output_documents(adapter)
                    if holding:
                        raise RuntimeError(
                            f"{len(holding)} cad/out document(s) still open after "
                            f"discard_open_documents: {holding}"
                        )
                _telemetry.success("all documents closed (clean session)")
                _pin_default_part_template(adapter)
            # Group build operations under <kind>.build (sibling of connect/disconnect);
            # non-build tools (verify/export/probes) keep operations flat.
            if kind is None:
                return build(adapter)
            with _telemetry.span(f"{kind}.build", target=target, **provenance):
                return build(adapter)
        finally:
            # Close cad/out docs, park cwd, and disconnect; always stop watchdog last.
            try:
                with _telemetry.span("sw.disconnect"):
                    _seat_forensics.teardown_seat(adapter)
            finally:
                # Stop watchdog so pure-Python post-processing cannot trip idle timeout.
                _watchdog.stop()

    # Continue doit's injected span, or open a standalone build.<target> root span.
    with _telemetry.build_session(target, script=script) as root:
        try:
            artefacts = _run()
        except Exception as exc:  # noqa: BLE001 - recorded on the root span
            # Mark standalone root span ERROR before returning rc=1.
            if root is not None:
                root.record_exception(exc)
                root.set_status(
                    _telemetry.Status(_telemetry.StatusCode.ERROR, str(exc))
                )
            _telemetry.error(f"build {script} failed: {exc}", exc_info=True)
            rc = 1
        else:
            _telemetry.success(f"done in {time.perf_counter() - _T0:.1f}s")
            for key, value in artefacts.items():
                _telemetry.info(f"artefact {key}: {value}")
            rc = 0
    # Flush after build_session exits so an ERROR root span is exported.
    _telemetry.shutdown()
    return rc
