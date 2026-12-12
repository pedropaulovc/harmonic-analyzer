"""OpenTelemetry tracing and logging for the harmonic-analyzer pipeline.

Configured lazily on first log, span, or :func:`inject_env` (import only
registers the exit flush). Writes severity-prefixed lines to stderr (``..``
DEBUG, ``--`` INFO, ``OK`` SUCCESS, ``!!`` WARN, ``xx`` ERROR) with
``[total +step]`` stamps, bridges records into OTel logs with trace/span IDs,
and prints depth-indented span summaries at debug level.

:func:`span` records exceptions and marks spans ERROR before re-raising;
:func:`run_pipeline_span` opens a process root span. JSONL traces and logs are
written best-effort under ``cad/out/reports/telemetry/`` (or
``HARMONIC_TELEMETRY_DIR``). ``_check`` wraps ``progress``/``success``/``warn``/``error``.
"""

from __future__ import annotations

import atexit
import contextlib
import contextvars
import functools
import inspect
import ipaddress
import logging
import os
import socket
import sys
import threading
import time
import urllib.parse
from collections.abc import Generator, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import IO, Any, cast

from opentelemetry import context as otel_context
from opentelemetry import trace
from opentelemetry._logs import set_logger_provider
from opentelemetry.propagate import extract, inject
from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler, LogRecordProcessor
from opentelemetry.sdk._logs.export import (
    BatchLogRecordProcessor,
    ConsoleLogRecordExporter,
    SimpleLogRecordProcessor,
)
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, SpanProcessor, TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SimpleSpanProcessor,
)
from opentelemetry.trace import Span, Status, StatusCode

# --------------------------------------------------------------------------- #
# Severity model. The build pipeline always thought in five levels; we keep    #
# them and add SUCCESS (the ``  OK  `` lines) as a first-class one between INFO #
# and WARNING so a passing gate reads differently from chatty progress.        #
# --------------------------------------------------------------------------- #

SUCCESS = 25  # between logging.INFO (20) and logging.WARNING (30)
logging.addLevelName(SUCCESS, "SUCCESS")

# severity -> the glyph prefix the build console has always used.
_GLYPH = {
    logging.DEBUG: "..",
    logging.INFO: "--",
    SUCCESS: "OK",
    logging.WARNING: "!!",
    logging.ERROR: "xx",
    logging.CRITICAL: "XX",
}

_SERVICE_NAME = "harmonic-analyzer"
_LOGGER_NAME = "harmonic"

# Advertise the pipeline stage (part-build, assembly-build, verify-*, export,
# release) as ``service.name`` under the shared ``service.namespace`` umbrella.
# Read from ``OTEL_SERVICE_NAME`` (set per subprocess by dodo's ``_stage_name``)
# or :func:`set_service`, falling back to the umbrella name.
_SERVICE_NAMESPACE = "harmonic-analyzer"
_DEFAULT_SERVICE_NAME = "harmonic-analyzer"

# Build infrastructure (COM seat queue, remote artifact cache) runs in the doit
# parent outside any pipeline stage. Emitting it under a second provider
# (:func:`_provider_for_service`) separates queueing/transfer time in Aspire;
# both providers share this process's processors, console stream, and JSONL handles.
BUILD_INFRA_SERVICE = "build-infra"

# Wall-clock import time (comparable across processes) and the env var a parent
# stamps right before spawning a child, exposing the ~2-5 s spawn/boot/import gap
# before the child's first span. See :func:`record_process_startup`.
_IMPORT_NS = time.time_ns()
SPAWN_ENV = "HARMONIC_SPAWN_NS"


def _resolve_service_name() -> str:
    return os.environ.get("OTEL_SERVICE_NAME") or _DEFAULT_SERVICE_NAME


_service_name = _resolve_service_name()

# Populate ``service.instance.id`` (Azure Monitor's ``cloud_RoleInstance``) so
# farm workers are distinguishable. Order: ``OTEL_SERVICE_INSTANCE_ID``, then
# ``HARMONIC_WORKER_ID`` (``<computername>@<instance-id>``), then hostname.
# Skipped when ``OTEL_RESOURCE_ATTRIBUTES`` already declares it so the SDK's
# value is not overwritten.
_INSTANCE_ID_ENV = "OTEL_SERVICE_INSTANCE_ID"
_WORKER_ID_ENV = "HARMONIC_WORKER_ID"


def _declares_instance_id(spec: str) -> bool:
    """Does ``OTEL_RESOURCE_ATTRIBUTES`` set ``service.instance.id`` itself?

    Follows the ``OTELResourceDetector`` grammar (comma-separated entries split
    at their first ``=``) and compares the key exactly. A substring test would
    read a neighbouring ``service.instance.identifier=legacy`` as this attribute
    and drop the instance id entirely. The SDK exposes no public parser.
    """

    for entry in spec.split(","):
        key, separator, _ = entry.partition("=")
        if separator and key.strip() == "service.instance.id":
            return True
    return False


def _resolve_instance_id() -> str | None:
    if _declares_instance_id(os.environ.get("OTEL_RESOURCE_ATTRIBUTES", "")):
        return None
    for name in (_INSTANCE_ID_ENV, _WORKER_ID_ENV):
        value = os.environ.get(name, "").strip()
        if value:
            return value
    with contextlib.suppress(Exception):
        host = socket.gethostname().strip()
        if host:
            return host
    return None


def _resource_attributes(service: str) -> dict[str, str]:
    attributes = {
        "service.name": service,
        "service.namespace": _SERVICE_NAMESPACE,
        "service.version": os.environ.get("HARMONIC_VERSION", "dev"),
    }
    instance = _resolve_instance_id()
    if instance:
        attributes["service.instance.id"] = instance
    return attributes


# Default OTLP targets for a local .NET Aspire collector (gRPC on 18889,
# HTTP/protobuf on 18890). Use literal IPv4 first, never "localhost": Windows
# resolves "localhost" to ::1 before falling back to IPv4, adding ~2 s per
# signal (2.05 s vs 0.003 s) per process while holding the COM seat. Signal-
# specific endpoint env vars override or disable the global default; Azure
# Monitor Agent requires explicit endpoints plus OTEL_EXPORTER_OTLP_PROTOCOL=grpc.
_DEFAULT_OTLP_ENDPOINTS = {
    "grpc": ("http://127.0.0.1:18889", "http://[::1]:18889"),
    "http/protobuf": ("http://127.0.0.1:18890", "http://[::1]:18890"),
}
# Human-facing console verbosity. Structured file/OTLP capture remains complete;
# this setting only controls stderr logs and compact span boundaries. Set
# ``HARMONIC_VERBOSITY`` to ``debug``, ``info``, ``success``, ``warning``,
# ``error``, or ``critical``. The default is ``warning``.
_VERBOSITY_LEVELS = {
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "success": SUCCESS,
    "warning": logging.WARNING,
    "warn": logging.WARNING,
    "error": logging.ERROR,
    "critical": logging.CRITICAL,
}


def _console_level() -> int:
    raw = os.environ.get("HARMONIC_VERBOSITY", "warning")
    return _VERBOSITY_LEVELS.get(raw.strip().lower(), logging.WARNING)


def _endpoint_listening(endpoint: str, timeout: float = 0.15) -> bool:
    """True if something is accepting TCP on ``endpoint``'s host:port.

    A cheap reachability probe so default and explicit local endpoints are used
    only when their collectors are actually up. Without it, a headless build can
    pay OTLP export retries at shutdown merely because local telemetry is absent.
    """
    try:
        parsed = urllib.parse.urlsplit(endpoint)
        host = parsed.hostname or "localhost"
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except (OSError, ValueError):
        return False


def _is_local_otlp_host(host: str | None) -> bool:
    """Return whether *host* names a loopback or wildcard local interface."""
    if host == "localhost":
        return True
    if host is None:
        return False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    if address.is_loopback or address.is_unspecified:
        return True
    mapped = getattr(address, "ipv4_mapped", None)
    return mapped is not None and mapped.is_loopback


def _normalize_otlp_endpoint(endpoint: str, protocol: str) -> str:
    """Validate HTTP URLs and normalize schemeless local gRPC targets."""
    endpoint = endpoint.strip()
    parsed = urllib.parse.urlsplit(endpoint)
    if protocol == "grpc":
        if parsed.netloc:
            return endpoint
        local = urllib.parse.urlsplit(f"http://{endpoint}")
        if _is_local_otlp_host(local.hostname):
            return urllib.parse.urlunsplit(local)
        # Preserve the gRPC exporter's stock behavior: schemeless remote targets
        # use a secure channel. Plaintext remote collectors require ``http://``.
        return endpoint
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("endpoint requires an http:// or https:// URL")
    return endpoint


def _signal_otlp_endpoint(endpoint: str, signal: str, protocol: str) -> str:
    """Convert an OTLP base endpoint to the signal endpoint the exporter expects."""
    endpoint = _normalize_otlp_endpoint(endpoint, protocol)
    if protocol != "http/protobuf":
        return endpoint
    parsed = urllib.parse.urlsplit(endpoint)
    signal_path = f"{parsed.path.rstrip('/')}/v1/{signal}"
    return urllib.parse.urlunsplit(parsed._replace(path=signal_path))


def _explicit_endpoint_available(
    endpoint: str, endpoint_cache: dict[str, str | None] | None
) -> bool:
    """Probe explicit local collectors once; trust non-local configured targets."""
    parsed = urllib.parse.urlsplit(endpoint)
    if not _is_local_otlp_host(parsed.hostname):
        return True
    cache_key = f"explicit:{parsed.scheme}://{parsed.netloc}"
    if endpoint_cache is not None and cache_key in endpoint_cache:
        return endpoint_cache[cache_key] is not None
    available = _endpoint_listening(endpoint)
    if endpoint_cache is not None:
        endpoint_cache[cache_key] = endpoint if available else None
    return available


def _resolve_otlp_endpoint(
    signal: str,
    *,
    protocol: str | None = None,
    local_endpoints: dict[str, str | None] | None = None,
    pending_warnings: list[str] | None = None,
) -> str | None:
    """Return the configured endpoint for *signal*, or a reachable local default.

    A signal-specific endpoint wins verbatim. An explicitly empty value disables
    that signal. A global or local HTTP base gains the standard ``/v1/<signal>``
    path before it is pinned into the signal-specific exporter variable.

    ``local_endpoints`` shares reachability decisions within the initial
    configuration pass, so signals using the same protocol probe its local
    collector once before their resolved signal endpoints are pinned. Explicit
    loopback endpoints are also probed once so an unavailable local collector
    cannot stall every process during exporter shutdown.
    """
    signal_endpoint = f"OTEL_EXPORTER_OTLP_{signal.upper()}_ENDPOINT"
    configured = os.environ.get(signal_endpoint)
    is_signal_endpoint = configured is not None
    if configured is None:
        configured = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    if configured is not None and not configured:
        return None

    protocol = protocol or _otlp_protocol(signal)
    if protocol not in _DEFAULT_OTLP_ENDPOINTS:
        _warn_otlp_processor(
            signal.rstrip("s"),
            protocol,
            "unsupported protocol",
            pending_warnings=pending_warnings,
        )
        return None

    if configured is not None:
        try:
            endpoint = _normalize_otlp_endpoint(configured, protocol)
            if not is_signal_endpoint:
                endpoint = _signal_otlp_endpoint(endpoint, signal, protocol)
        except ValueError as exc:
            _warn_otlp_processor(
                signal.rstrip("s"),
                protocol,
                str(exc),
                pending_warnings=pending_warnings,
            )
            return None
        if not _explicit_endpoint_available(endpoint, local_endpoints):
            _warn_otlp_processor(
                signal.rstrip("s"),
                protocol,
                "configured local endpoint is unavailable",
                pending_warnings=pending_warnings,
            )
            return None
        return endpoint

    endpoints = _DEFAULT_OTLP_ENDPOINTS[protocol]
    if local_endpoints is not None and protocol in local_endpoints:
        endpoint = local_endpoints[protocol]
    else:
        endpoint = next((e for e in endpoints if _endpoint_listening(e)), None)
        if local_endpoints is not None:
            local_endpoints[protocol] = endpoint
    if endpoint is None:
        return None
    return _signal_otlp_endpoint(endpoint, signal, protocol)


_T0 = time.perf_counter()
_LAST_TICK = _T0
# Wall-clock (epoch) instant of _T0. Every ``[total +step]`` stamp is relative to
# it, so this is what makes an elapsed-seconds log correlatable with a blob's
# last_modified, an Application Insights row, or another worker's log.
_T0_EPOCH_S = time.time()

# Monotonic timestamp of the last span boundary or log record, used by the COM
# watchdog (_watchdog.py) to detect wedged COM calls.
_last_activity = time.monotonic()
_last_activity_op = "process-start"


def _touch_activity(op: str | None = None) -> None:
    global _last_activity, _last_activity_op
    _last_activity = time.monotonic()
    if op:
        _last_activity_op = op


def last_activity() -> float:
    """Monotonic time of the last span boundary or log record (see _watchdog)."""
    return _last_activity


def last_activity_op() -> str:
    """Last recorded activity (``span-start``/``span-end``/``log``) for watchdog idle aborts."""
    return _last_activity_op


class _ActivityFilter(logging.Filter):
    """Update the watchdog heartbeat on each log record.

    Excludes records with ``watchdog_signal=True`` so the watchdog's periodic
    hung-window warnings do not reset its own idle timer (codex #344 P1).
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if not getattr(record, "watchdog_signal", False):
            _touch_activity(f"log {str(record.msg)[:80]}")
        return True


# Span nesting depth for the compact console tracer, so the boundary lines
# indent into a tree and a missing parent is visible at a glance.
_depth: contextvars.ContextVar[int] = contextvars.ContextVar(
    "_telemetry_depth", default=0
)

_configured = False
# True while this process's configure runs; a same-thread re-entry (a log record
# routed during configure) returns instead of configuring twice.
_configuring = False
# Shared processor tuples for the active configuration. Every provider routes
# through them (:class:`_SharedSpanProcessors` / :class:`_SharedLogProcessors`)
# so console, JSONL, and OTLP handles are not duplicated and forced reconfigures
# reach all providers. Replaced immutably on add.
_span_processors: tuple[Any, ...] = ()
_log_processors: tuple[Any, ...] = ()
# OTel global provider pair, installed once (OTel refuses replacement).
_tracer_provider: TracerProvider | None = None
_logger_provider: LoggerProvider | None = None
# Cached providers keyed by ``service.name`` (a provider's resource is fixed at
# creation). Log records route to the active span's resource via
# :class:`_ResourceRoutedLoggingHandler`.
_aux_providers: dict[str, Any] = {}
_aux_logger_providers: dict[str, Any] = {}
# LogRecord attribute specifying a resource for records logged outside a span
# (``info(..., service=...)``); popped during routing and never exported.
_SERVICE_RECORD_ATTR = "_harmonic_service"


def _stamp() -> str:
    """``[total +step]`` wall-clock prefix; step = time since the last record."""
    global _LAST_TICK
    now = time.perf_counter()
    prefix = f"[{now - _T0:7.1f}s +{now - _LAST_TICK:5.1f}s]"
    _LAST_TICK = now
    return prefix


def _utc(epoch_s: float | None = None) -> str:
    """ISO-8601 UTC timestamp to the millisecond, always ending in ``Z``.

    All repo timestamps are UTC to match Azure blob ``last_modified`` metadata
    (a local-time connector log on 2026-09-17 appeared seven hours off its blob).
    """
    when = datetime.fromtimestamp(
        time.time() if epoch_s is None else epoch_s, tz=timezone.utc
    )
    return when.strftime("%Y-%m-%dT%H:%M:%S.") + f"{when.microsecond // 1000:03d}Z"


class _FriendlyFormatter(logging.Formatter):
    """Render a record as the historical ``  <glyph>  [stamp] message`` line.

    Relative stamps keep a 600-line build log readable, so WARNING-and-above
    records (the ones a reader correlates against a blob, an Application
    Insights row or another worker's log) carry an absolute UTC stamp as well.
    """

    def format(self, record: logging.LogRecord) -> str:
        glyph = _GLYPH.get(record.levelno, "..")
        message = record.getMessage()
        if record.exc_info:
            message = f"{message}\n{self.formatException(record.exc_info)}"
        line = f"  {glyph}  {_stamp()} {message}"
        if record.levelno >= logging.WARNING:
            return f"{line}  @{_utc(record.created)}"
        return line


def _compact_span(span: ReadableSpan) -> str:
    """One depth-indented line per finished span: ``⟩ name 1.23s OK [attrs]``."""
    depth_raw = (span.attributes or {}).get("harmonic.depth", 0)
    depth = int(depth_raw) if isinstance(depth_raw, (int, float, str)) else 0
    dur = (
        (span.end_time - span.start_time) / 1e9
        if span.end_time and span.start_time
        else 0.0
    )
    status = span.status.status_code.name if span.status else "UNSET"
    mark = {"OK": "OK", "ERROR": "xx", "UNSET": "--"}.get(status, status)
    indent = "  " * depth
    extra = ""
    if span.attributes:
        shown = {
            k: v for k, v in span.attributes.items() if not k.startswith("harmonic.")
        }
        if shown:
            extra = "  " + " ".join(f"{k}={v}" for k, v in shown.items())
    return f"  ⟩  {indent}{span.name} {dur:6.2f}s {mark}{extra}\n"


def _telemetry_dir() -> Path | None:
    """``HARMONIC_TELEMETRY_DIR``, else ``cad/out/reports/telemetry``, if it can be
    created; else ``None``. Unset or empty keeps the reports default.

    Best-effort, exactly like the cache ``.jsonl`` log: telemetry capture must
    never be the reason a build fails.
    """
    try:
        configured = os.environ.get("HARMONIC_TELEMETRY_DIR")
        out = (
            Path(configured)
            if configured
            else Path(__file__).resolve().parents[1] / "out" / "reports" / "telemetry"
        )
        out.mkdir(parents=True, exist_ok=True)
        return out
    except Exception:  # noqa: BLE001 - capture is best-effort, never fatal
        return None


class _AtomicJsonlWriter:
    """Append one JSONL record per kernel write so concurrent processes never splice lines.

    Under ``-n N``, multiple COM subprocesses append to ``traces.jsonl`` and
    ``logs.jsonl``. Buffered ``TextIOWrapper`` writes pick offsets in user space
    and splice >4 KB records, breaking ``rg``/``jq`` parsing. Opening append-only
    delegates EOF placement to the kernel without cross-process locking: on
    Windows that requires ``FILE_APPEND_DATA`` alone (0x0004; OR-ing
    ``FILE_WRITE_DATA`` loses atomicity). The ``O_APPEND`` branch supports
    non-Windows test environments. Writes are best-effort and never raise.
    """

    def __init__(self, path: Path):
        self._handle: Any | None = None
        self._fd: int | None = None
        # Count records lost to short writes or I/O errors so incomplete files
        # remain observable without failing builds (Codex P1).
        self.dropped = 0
        self._retired = False
        if os.name == "nt":
            import win32con
            import win32file

            _FILE_APPEND_DATA = 0x0004
            self._handle = win32file.CreateFile(
                str(path),
                _FILE_APPEND_DATA,
                win32con.FILE_SHARE_READ
                | win32con.FILE_SHARE_WRITE
                | win32con.FILE_SHARE_DELETE,
                None,
                win32con.OPEN_ALWAYS,
                win32con.FILE_ATTRIBUTE_NORMAL,
                None,
            )
            return
        self._fd = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o666)

    def _raw_write(self, payload: bytes) -> int:
        if self._handle is not None:
            import win32file

            _, written = win32file.WriteFile(self._handle, payload)
            return int(written)
        assert self._fd is not None
        return os.write(self._fd, payload)

    def write(self, value: str) -> int:
        """Append one record in a single kernel write, best-effort.

        Never raises: runs synchronously inside ``SimpleSpanProcessor`` /
        ``SimpleLogRecordProcessor``, and capture errors must not fail a build.

        Never retries short writes: a follow-up append can land after another
        process's record and corrupt both. On a partial write, terminates the
        orphan prefix with a lone newline (worst case a blank line if a peer
        wrote first) and retires the writer so later records increment
        :attr:`dropped` instead of cascading corruption. Lost records are
        counted, not logged, to avoid re-entering this exporter.
        """
        if self._retired:
            self.dropped += 1
            return len(value)
        payload = value.encode("utf-8")
        try:
            written = self._raw_write(payload)  # exactly once
            if written != len(payload):
                self.dropped += 1
                self._retired = True
                self._terminate_orphan(written)
        except Exception:  # noqa: BLE001 - capture is best-effort, never fatal
            self.dropped += 1
        return len(value)

    def _terminate_orphan(self, written: int) -> None:
        """Close the line a partial write left open at EOF (see :meth:`write`).

        Skipped on zero-length writes so no stray blank line is appended.
        """
        if written <= 0:
            return
        try:
            self._raw_write(b"\n")
        except Exception:  # noqa: BLE001 - a repair must not out-fail the failure
            pass

    def flush(self) -> None:
        # Already handed to the kernel; skip FlushFileBuffers/fsync to avoid
        # disk round-trips on the COM seat.
        return

    def close(self) -> None:
        if self._handle is not None:
            import win32file

            win32file.CloseHandle(self._handle)
            self._handle = None
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None


def _jsonl_stream(path: Path) -> IO[str]:
    """Atomic-append writer for ``path``, falling back to a buffered append.

    Capture must never be the reason a build fails (or goes dark), so a seat
    without the Win32 extensions still gets its JSONL, just without the
    interleaving guarantee.
    """
    try:
        return cast(IO[str], _AtomicJsonlWriter(path))
    except Exception:  # noqa: BLE001 - capture is best-effort, never fatal
        return path.open("a", encoding="utf-8")


def _close_jsonl_writer(out: Any, what: str) -> None:
    """Close an atomic writer and warn on stderr if any records were dropped.

    Writes directly to stderr to avoid re-entering this module's logging during
    shutdown. Latched to warn at most once because explicit ``shutdown()`` and
    ``atexit`` callbacks can both close the exporter.
    """
    with contextlib.suppress(Exception):
        dropped = int(getattr(out, "dropped", 0) or 0)
        if dropped and not getattr(out, "_reported", False):
            out._reported = True
            sys.stderr.write(
                f"  !!  telemetry capture dropped {dropped} {what} record(s) "
                f"(disk or I/O failure); the .jsonl is incomplete\n"
            )
    with contextlib.suppress(Exception):
        out.close()


class _JsonlSpanExporter(ConsoleSpanExporter):
    """``ConsoleSpanExporter`` that closes its atomic writer on shutdown."""

    def shutdown(self) -> None:
        _close_jsonl_writer(self.out, "span")


class _JsonlLogRecordExporter(ConsoleLogRecordExporter):
    """``ConsoleLogRecordExporter`` that closes its atomic writer on shutdown."""

    def shutdown(self) -> None:
        _close_jsonl_writer(self.out, "log")


def capture_external_telemetry(trace_provider: Any, log_provider: Any) -> None:
    """Capture library-owned providers in the pipeline's atomic JSONL streams.

    The library retains its resource, context propagation and OTLP exporters.
    This processor owns a separate append handle, so library shutdown cannot
    close the pipeline provider's exporters.
    """
    directory = _telemetry_dir()
    if directory is not None:
        trace_provider.add_span_processor(
            SimpleSpanProcessor(
                _JsonlSpanExporter(
                    out=_jsonl_stream(directory / "traces.jsonl"),
                    formatter=lambda span: span.to_json(indent=None) + "\n",
                )
            )
        )
        log_provider.add_log_record_processor(
            SimpleLogRecordProcessor(
                _JsonlLogRecordExporter(
                    out=_jsonl_stream(directory / "logs.jsonl"),
                    formatter=lambda record: record.to_json(indent=None) + "\n",
                )
            )
        )


class _LiveStderr:
    """Write proxy that resolves ``sys.stderr`` on every call.

    Allows callers that swap ``sys.stderr`` after configuration (such as
    ``cut_release``'s ``_Tee``) to capture telemetry logs and span lines
    instead of letting ``StreamHandler`` stay bound to the original stream.
    """

    def write(self, s: str) -> int:
        return sys.stderr.write(s)

    def flush(self) -> None:
        with contextlib.suppress(Exception):
            sys.stderr.flush()


class _LogCaptureHandler(logging.Handler):
    """Mirror telemetry records filtered out of stderr into a capture stream.

    ``cut_release._start_release_log`` tees ``sys.stderr`` into the per-version
    ``*-release.log``. Under the default ``HARMONIC_VERBOSITY=warning``, DEBUG
    and INFO progress records never reach ``sys.stderr`` (#721). This handler
    writes records below the console handler's threshold (or all records when
    no console handler is installed) directly to the capture stream and flushes
    immediately, without duplicating lines already teed through stderr.
    """

    def __init__(self, stream: IO[str], *, below_level: int | None) -> None:
        super().__init__(logging.DEBUG)
        self._stream = stream
        self._below_level = below_level
        self.setFormatter(_FriendlyFormatter())

    def emit(self, record: logging.LogRecord) -> None:
        if self._below_level is not None and record.levelno >= self._below_level:
            return
        try:
            self._stream.write(self.format(record) + "\n")
            self._stream.flush()
        except Exception:  # noqa: BLE001 - capture is best-effort
            self.handleError(record)


_log_capture_stream: IO[str] | None = None


def _sync_log_capture_handler(pylog: logging.Logger) -> None:
    """Keep the optional release-log capture handler aligned with ``pylog``."""
    pylog.handlers[:] = [
        h for h in pylog.handlers if not isinstance(h, _LogCaptureHandler)
    ]
    if _log_capture_stream is None:
        return
    console_handler = next(
        (h for h in pylog.handlers if isinstance(h, logging.StreamHandler)),
        None,
    )
    below_level = console_handler.level if console_handler is not None else None
    pylog.addHandler(_LogCaptureHandler(_log_capture_stream, below_level=below_level))


def set_log_capture(stream: IO[str] | None) -> IO[str] | None:
    """Capture telemetry records below the console verbosity threshold into
    ``stream`` (or detach capture when ``None``). Returns the previous stream."""
    global _log_capture_stream
    with _CONFIGURE_LOCK:
        previous = _log_capture_stream
        _log_capture_stream = stream
        if _configured:
            _sync_log_capture_handler(logging.getLogger(_LOGGER_NAME))
        return previous


# OTLP export uses Batch processors (console and JSONL stay Simple).
# The first OTLP span and log exports each cost ~2 s (HTTP/TLS setup; ~1 ms
# after), which on a Simple processor blocks the COM seat across ~110 tasks.
# Background batching removes that from the critical path; ``_session.run_build``
# and the watchdog flush via :func:`shutdown` before exit. Console stays live
# and JSONL stays synchronous so records are not lost in a queue.


def _otlp_protocol(signal: str) -> str:
    """Return the normalized standard OTLP transport configured for *signal*."""
    signal_protocol = f"OTEL_EXPORTER_OTLP_{signal.upper()}_PROTOCOL"
    protocol = (
        os.environ.get(signal_protocol)
        or os.environ.get("OTEL_EXPORTER_OTLP_PROTOCOL")
        or "http/protobuf"
    )
    return protocol.strip().lower()


def _emit_otlp_warning(message: str, pending_warnings: list[str] | None) -> None:
    if pending_warnings is not None:
        pending_warnings.append(message)
        return
    logging.getLogger(_LOGGER_NAME).warning("%s", message)


def _otlp_export_timeout(
    signal: str, *, pending_warnings: list[str] | None = None
) -> float:
    """Return a finite OTLP timeout in exporter-native seconds."""
    signal_timeout = f"OTEL_EXPORTER_OTLP_{signal.upper()}_TIMEOUT"
    for name in (signal_timeout, "OTEL_EXPORTER_OTLP_TIMEOUT"):
        configured_timeout = (os.environ.get(name) or "").strip()
        if not configured_timeout:
            continue
        try:
            timeout_milliseconds = int(configured_timeout)
        except ValueError:
            timeout_milliseconds = -1
        if 0 < timeout_milliseconds <= 2_147_483_647:
            return timeout_milliseconds / 1000
        _emit_otlp_warning(
            f"Ignoring invalid {name}={configured_timeout!r}; "
            "expected 1..2147483647 milliseconds",
            pending_warnings,
        )
    return 1.0


def _warn_otlp_processor(
    signal: str,
    protocol: str,
    reason: str,
    *,
    pending_warnings: list[str] | None = None,
) -> None:
    _emit_otlp_warning(
        f"OTLP {signal} export is disabled for protocol {protocol!r}: {reason}",
        pending_warnings,
    )


def _otlp_span_processor(*, pending_warnings: list[str] | None = None):
    """``BatchSpanProcessor`` around the configured OTLP span exporter."""
    protocol = _otlp_protocol("traces")
    try:
        if protocol == "grpc":
            from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import (
                OTLPSpanExporter,
            )
        elif protocol == "http/protobuf":
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
                OTLPSpanExporter,
            )
        else:
            _warn_otlp_processor(
                "trace",
                protocol,
                "unsupported protocol",
                pending_warnings=pending_warnings,
            )
            return None

        return BatchSpanProcessor(
            OTLPSpanExporter(
                timeout=_otlp_export_timeout(
                    "traces", pending_warnings=pending_warnings
                )
            )
        )
    except Exception as exc:
        _warn_otlp_processor(
            "trace", protocol, str(exc), pending_warnings=pending_warnings
        )
        return None


def _otlp_log_processor(*, pending_warnings: list[str] | None = None):
    """``BatchLogRecordProcessor`` around the configured OTLP log exporter."""
    protocol = _otlp_protocol("logs")
    try:
        if protocol == "grpc":
            from opentelemetry.exporter.otlp.proto.grpc._log_exporter import (
                OTLPLogExporter,
            )
        elif protocol == "http/protobuf":
            from opentelemetry.exporter.otlp.proto.http._log_exporter import (
                OTLPLogExporter,
            )
        else:
            _warn_otlp_processor(
                "log",
                protocol,
                "unsupported protocol",
                pending_warnings=pending_warnings,
            )
            return None

        return BatchLogRecordProcessor(
            OTLPLogExporter(
                timeout=_otlp_export_timeout("logs", pending_warnings=pending_warnings)
            )
        )
    except Exception as exc:
        _warn_otlp_processor(
            "log", protocol, str(exc), pending_warnings=pending_warnings
        )
        return None


class _SharedSpanProcessors(SpanProcessor):
    """Every provider's active span processor: forwards to :data:`_span_processors`.

    A provider's resource is fixed but its processors are this one indirection, so
    a relabelled process, ``build-infra`` and the global provider all ride the same
    exporters, and a forced reconfigure reaches every one of them without
    replacing a provider. ``add_span_processor`` on any provider registers with
    all of them."""

    def add_span_processor(self, span_processor: SpanProcessor) -> None:
        global _span_processors
        _span_processors = (*_span_processors, span_processor)

    def on_start(self, span: Any, parent_context: Any = None) -> None:
        for processor in _span_processors:
            processor.on_start(span, parent_context=parent_context)

    def on_end(self, span: ReadableSpan) -> None:
        for processor in _span_processors:
            processor.on_end(span)

    def shutdown(self) -> None:
        for processor in _span_processors:
            processor.shutdown()

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return all(p.force_flush(timeout_millis) for p in _span_processors)


class _SharedLogProcessors(LogRecordProcessor):
    """The log counterpart of :class:`_SharedSpanProcessors`, over
    :data:`_log_processors`."""

    def add_log_record_processor(
        self, log_record_processor: LogRecordProcessor
    ) -> None:
        global _log_processors
        _log_processors = (*_log_processors, log_record_processor)

    def on_emit(self, log_record: Any) -> None:
        for processor in _log_processors:
            processor.on_emit(log_record)

    def shutdown(self) -> None:
        for processor in _log_processors:
            processor.shutdown()

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return all(p.force_flush(timeout_millis) for p in _log_processors)


def _new_tracer_provider(service: str) -> TracerProvider:
    """A ``TracerProvider`` whose resource names ``service``, emitting through the
    shared processors. None registers an exit hook: :func:`configure` registers
    :func:`shutdown` once instead, which outlives any later reconfigure."""
    return TracerProvider(
        resource=Resource.create(_resource_attributes(service)),
        shutdown_on_exit=False,
        # Typed as the SDK's own multi-processor; ours keeps the same contract.
        active_span_processor=cast(Any, _SharedSpanProcessors()),
    )


def _new_logger_provider(service: str) -> LoggerProvider:
    """The ``LoggerProvider`` counterpart of :func:`_new_tracer_provider`."""
    return LoggerProvider(
        resource=Resource.create(_resource_attributes(service)),
        shutdown_on_exit=False,
        multi_log_record_processor=cast(Any, _SharedLogProcessors()),
    )


def configure(*, console: bool = True, force: bool = False) -> None:
    """Configure once, under a lock: ``_configured`` turns True only after
    processors and handlers are installed, so another thread's first telemetry
    call waits on the lock instead of running against a half-built state."""
    global _configured, _configuring
    if _configured and not force:
        return
    with _CONFIGURE_LOCK:
        if _configuring or (_configured and not force):
            return
        _configuring = True
        try:
            _configure(console=console)
        finally:
            _configuring = False
            _configured = True


# Reentrant: the first configure logs, and a log record may route to a provider
# that calls configure() again on the same thread.
_CONFIGURE_LOCK = threading.RLock()


def _configure(*, console: bool) -> None:
    """Wire up the trace + log providers. Idempotent; every public entry point that
    emits calls it, so the first log, span or :func:`inject_env` configures.

    ``console`` toggles the human-readable stderr stream (and the compact span
    tracer). File capture under ``cad/out/reports/telemetry`` (or
    ``HARMONIC_TELEMETRY_DIR``) is always attempted
    (best-effort). ``force`` re-reads the environment (verbosity, OTLP endpoints)
    and replaces the shared processors, shutting the previous ones down; the
    installed providers, and their resources, stay.
    """
    global _span_processors, _log_processors
    global _tracer_provider, _logger_provider

    want_console = console
    console_level = _console_level()
    # Before any exporter, resource or shutdown of the previous processors can
    # log through the SDK.
    _route_otel_diagnostics(want_console and console_level <= logging.DEBUG)

    # Resolve before constructing processors. Each exporter call gets a one-second
    # default below; batch shutdown can still make one call per queued batch.

    # Resolve each OTLP target once. Probe the local collector port that matches
    # each signal's selected protocol; signals sharing a protocol reuse the result
    # within this configuration pass. Pin each reachable endpoint together with
    # its protocol so every child inherits one internally consistent decision.
    local_endpoints: dict[str, str | None] = {}
    pending_otlp_warnings: list[str] = []
    otlp_endpoints: dict[str, str | None] = {}
    for signal in ("traces", "logs"):
        protocol = _otlp_protocol(signal)
        otlp_endpoints[signal] = _resolve_otlp_endpoint(
            signal,
            protocol=protocol,
            local_endpoints=local_endpoints,
            pending_warnings=pending_otlp_warnings,
        )
        if not otlp_endpoints[signal]:
            continue
        os.environ[f"OTEL_EXPORTER_OTLP_{signal.upper()}_ENDPOINT"] = otlp_endpoints[
            signal
        ]
        os.environ[f"OTEL_EXPORTER_OTLP_{signal.upper()}_PROTOCOL"] = protocol

    # ---- traces -------------------------------------------------------- #
    span_processors: list[Any] = []
    # Keep span boundaries debug-only: spans have no severity field, so higher
    # console levels hide the compact trace tree while JSONL/OTLP stays full.
    if want_console and console_level <= logging.DEBUG:
        span_processors.append(
            SimpleSpanProcessor(
                ConsoleSpanExporter(
                    # _LiveStderr is a write/flush proxy (duck-typed IO) that
                    # re-resolves sys.stderr per write; the stub wants a concrete IO.
                    out=cast(IO[str], _LiveStderr()),
                    formatter=_compact_span,
                )
            )
        )
    tdir = _telemetry_dir()
    if tdir is not None:
        with contextlib.suppress(Exception):
            traces = _jsonl_stream(tdir / "traces.jsonl")
            span_processors.append(
                SimpleSpanProcessor(
                    _JsonlSpanExporter(
                        out=traces, formatter=lambda s: s.to_json(indent=None) + "\n"
                    )
                )
            )
    if otlp_endpoints["traces"]:
        processor = _otlp_span_processor(pending_warnings=pending_otlp_warnings)
        if processor is not None:
            span_processors.append(processor)

    # ---- logs ---------------------------------------------------------- #
    log_processors: list[Any] = []
    if tdir is not None:
        with contextlib.suppress(Exception):
            logs = _jsonl_stream(tdir / "logs.jsonl")
            log_processors.append(
                SimpleLogRecordProcessor(
                    _JsonlLogRecordExporter(
                        out=logs, formatter=lambda r: r.to_json(indent=None) + "\n"
                    )
                )
            )
    if otlp_endpoints["logs"]:
        processor = _otlp_log_processor(pending_warnings=pending_otlp_warnings)
        if processor is not None:
            log_processors.append(processor)

    # Every provider emits through these, so swapping them reconfigures them all;
    # the previous set is flushed and closed, since nothing references it now.
    shutdown()
    _span_processors, _log_processors = tuple(span_processors), tuple(log_processors)
    if _tracer_provider is None:
        _tracer_provider = _new_tracer_provider(_service_name)
        _logger_provider = _new_logger_provider(_service_name)
        _aux_providers[_service_name] = _tracer_provider
        _aux_logger_providers[_service_name] = _logger_provider
        trace.set_tracer_provider(_tracer_provider)
        set_logger_provider(_logger_provider)

    pylog = logging.getLogger(_LOGGER_NAME)
    pylog.setLevel(logging.DEBUG)
    pylog.handlers.clear()
    pylog.filters.clear()
    pylog.addFilter(_ActivityFilter())
    pylog.propagate = False
    # Bridge into OTel's logs SDK: carries SeverityNumber + the active span's
    # trace/span id onto every record, so logs and traces correlate, and files
    # each record under the resource of that span.
    pylog.addHandler(
        _ResourceRoutedLoggingHandler(
            level=logging.DEBUG, logger_provider=_logger_provider
        )
    )
    if want_console:
        stream = logging.StreamHandler(stream=_LiveStderr())
        stream.setFormatter(_FriendlyFormatter())
        stream.setLevel(console_level)
        pylog.addHandler(stream)
        _log_utc_anchor(pylog, stream)
    _sync_log_capture_handler(pylog)
    _use_utc_in_loguru()
    for warning in pending_otlp_warnings:
        pylog.warning("%s", warning)


class _OtelDiagnosticFormatter(logging.Formatter):
    """One line per OTel SDK diagnostic, its exception folded into the line
    (a gRPC ``_InactiveRpcError`` renders over several)."""

    def format(self, record: logging.LogRecord) -> str:
        message = record.getMessage()
        exc = record.exc_info[1] if record.exc_info else None
        if exc is not None:
            message = f"{message} ({type(exc).__name__}: {exc})"
        return f"  ..  telemetry ({record.name}): {' '.join(message.split())}"


def _route_otel_diagnostics(show: bool) -> None:
    """Keep the OTel SDK's own diagnostics out of the tool's output.

    The SDK and its exporters log through the ``opentelemetry`` logger
    hierarchy, which has no handler of its own, so Python's last-resort handler
    printed them to stderr with a full traceback. An OTLP export that timed out
    against a slow collector therefore printed ~60 lines of ``ReadTimeout``
    from the batch worker, at exit, AFTER the tool's verdict: a reader of the
    output tail saw a crash, not the verdict (a STALE ``fetch_features``
    bundle taken for a fresh one). Export is best-effort and never changes a
    verdict, so these records are dropped, or shown as one line each, without
    traceback, at debug verbosity. They never reach ``pylog``: that would
    re-export them and poke the watchdog heartbeat."""
    if show:
        handler: logging.Handler = logging.StreamHandler(stream=_LiveStderr())
        handler.setFormatter(_OtelDiagnosticFormatter())
    else:
        handler = logging.NullHandler()
    otel = logging.getLogger("opentelemetry")
    # One assignment: a previous configuration's export thread, still live
    # until shutdown() joins it, never sees an empty handler list.
    otel.handlers = [handler]
    otel.propagate = False


_anchor_printed = False


def _log_utc_anchor(pylog: logging.Logger, stream: logging.Handler) -> None:
    """Print a once-per-process UTC anchor explaining the ``[total +step]`` stamps.

    Correlates elapsed-seconds leaf logs with Azure blob metadata and other
    workers (a local-time connector log on 2026-09-17 appeared seven hours off).
    Written directly to the console stream as a header so warning-only farm logs
    still include it, and emitted as an INFO record for structured sinks.
    """
    global _anchor_printed
    message = (
        f"log anchor: t=0.0s is {_utc(_T0_EPOCH_S)} (UTC); every [total +step] "
        f"stamp is seconds since it, and every WARN/ERROR line carries its own @UTC"
    )
    if not _anchor_printed:
        _anchor_printed = True
        with contextlib.suppress(Exception):
            stream.stream.write(f"  --  [    0.0s +  0.0s] {message}\n")  # type: ignore[attr-defined]
            stream.flush()
    pylog.info("%s", message)


_loguru_sink_id: int | None = None


def _use_utc_in_loguru() -> None:
    """Reconfigure ``solidworks_mcp``'s loguru sink to emit UTC timestamps.

    Replaces loguru's default local-time sink (id 0 on first call, or the prior
    sink id on reconfigure) so connector lines match the rest of the UTC leaf log.
    Best-effort; never raises.
    """
    global _loguru_sink_id
    with contextlib.suppress(Exception):
        from loguru import logger as _loguru

        with contextlib.suppress(Exception):
            _loguru.remove(0 if _loguru_sink_id is None else _loguru_sink_id)
        _loguru_sink_id = _loguru.add(
            _LiveStderr(),
            format=(
                "{time:YYYY-MM-DDTHH:mm:ss.SSS!UTC}Z | {level: <8} | "
                "{name}:{function}:{line} - {message}"
            ),
            # dodo already sets LOGURU_LEVEL in every COM child from
            # HARMONIC_VERBOSITY (warning by default), and loguru's own default
            # sink honoured it. Re-registering the sink must not silently restore
            # connector INFO chatter to a warning-only leaf log, so the
            # established variable is what governs; the level is normalised
            # because loguru rejects a lowercase name.
            level=(os.environ.get("LOGURU_LEVEL") or "INFO").strip().upper(),
        )


def get_logger() -> logging.Logger:
    configure()
    return logging.getLogger(_LOGGER_NAME)


def _provider_for_service(service: str):
    """The ``TracerProvider`` whose resource names ``service``, built lazily and cached.

    An OTel resource is fixed at provider creation and there is no per-span
    resource, so each ``service.name`` this process emits under (its own stage,
    a stage relabelled by :func:`set_service`, ``build-infra``) gets a provider
    of its own. All of them emit through the shared processors (see
    :class:`_SharedSpanProcessors`), so their spans ride the same console stream,
    ``traces.jsonl`` and OTLP exporter; only the resource differs. Context
    propagation is provider-independent, so a span from here still parents/nests
    exactly as usual."""
    configure()
    provider = _aux_providers.get(service)
    if provider is None:
        provider = _aux_providers[service] = _new_tracer_provider(service)
    return provider


def _logger_provider_for_service(service: str):
    """The ``LoggerProvider`` counterpart of :func:`_provider_for_service`."""
    provider = _aux_logger_providers.get(service)
    if provider is None:
        provider = _aux_logger_providers[service] = _new_logger_provider(service)
    return provider


class _ResourceRoutedLoggingHandler(LoggingHandler):
    """OTel logging bridge that routes each record to its active span's resource.

    A single ``LoggingHandler`` binds to one provider, which would file doit
    parent logs under ``harmonic-analyzer`` instead of ``build-infra`` or the
    task stage (76.9k rows in 30 days to 2026-09-28, 49.9k ``[cache]``).
    Routes by explicit ``service=``, then the active span's ``service.name``,
    falling back to this process's resource.
    """

    def emit(self, record: logging.LogRecord) -> None:
        service = record.__dict__.pop(_SERVICE_RECORD_ATTR, None)
        if service is None:
            resource = getattr(trace.get_current_span(), "resource", None)
            if resource is not None:
                service = resource.attributes.get("service.name")
        provider = _logger_provider_for_service(str(service or _service_name))
        provider.get_logger(record.name).emit(self._translate(record))


def get_tracer(name: str = _SERVICE_NAME, *, service: str | None = None):
    """Tracer for this process's own resource, or for ``service`` (see
    :func:`_provider_for_service`) when spans must be attributed elsewhere."""
    return _provider_for_service(service or _service_name).get_tracer(name)


def set_service(name: str, *, force: bool = False) -> None:
    """Relabel this process's ``service.name`` resource and ``OTEL_SERVICE_NAME``.

    Call before the first span so all process spans and child processes inherit
    the label. By default acts as a fallback only, keeping any non-default label
    inherited from dodo's ``_stage_name``; pass ``force=True`` to override.
    No-op if ``name`` is empty or already active.
    """
    global _service_name
    if not name or name == _service_name:
        return
    if not force and _service_name != _DEFAULT_SERVICE_NAME:
        return
    _service_name = name
    os.environ["OTEL_SERVICE_NAME"] = name


# --------------------------------------------------------------------------- #
# Severity-levelled log helpers. Each emits one structured record (bridged to  #
# OTel + printed to the console) at its level. ``progress`` and ``success``    #
# keep the names the build scripts read most naturally.                        #
# --------------------------------------------------------------------------- #


def _extra(fields: Mapping[str, Any]) -> dict[str, Any] | None:
    """Flatten caller fields into log-record attributes (OTel attribute values
    must be primitives, so non-primitives are stringified)."""
    if not fields:
        return None
    safe: dict[str, Any] = {}
    for key, value in fields.items():
        safe[key] = value if isinstance(value, (str, bool, int, float)) else repr(value)
    return safe


def _log_extra(fields: Mapping[str, Any], service: str | None) -> dict[str, Any] | None:
    """:func:`_extra` plus the record's explicit resource, when the caller names
    one (a build-infra line written after its span closed)."""
    extra = _extra(fields)
    if service is None:
        return extra
    return {**(extra or {}), _SERVICE_RECORD_ATTR: service}


# Point log ``code.*`` attributes at the caller frame outside telemetry plumbing
# (this module, contextlib span wrappers, and ``_check`` pass-throughs ``log``
# and ``check``) so App Insights attributes gaps to build code, not
# ``_telemetry.py`` (725k rows in 30 days to 2026-09-27).
_PLUMBING_FILES = frozenset(
    os.path.normcase(os.path.abspath(path)) for path in (__file__, contextlib.__file__)
)
_PASS_THROUGH_FUNCTIONS = frozenset({("_check.py", "log"), ("_check.py", "check")})


@functools.lru_cache(maxsize=512)
def _is_plumbing_file(filename: str) -> bool:
    return os.path.normcase(os.path.abspath(filename)) in _PLUMBING_FILES


def _is_plumbing(frame: Any) -> bool:
    code = frame.f_code
    if _is_plumbing_file(code.co_filename):
        return True
    return (os.path.basename(code.co_filename), code.co_name) in _PASS_THROUGH_FUNCTIONS


def _caller_stacklevel() -> int:
    """``stacklevel`` for a logger call made by one of the helpers below.

    ``logging``'s level 1 is the frame that called the logger (the helper, i.e.
    this function's caller), and each level above it is one frame further out."""
    level = 1
    frame = sys._getframe(1)
    with contextlib.suppress(Exception):
        while frame.f_back is not None and _is_plumbing(frame):
            frame = frame.f_back
            level += 1
    return level


# ``service`` routes records logged outside a span (e.g. build-infra lines after
# their span closes); inside a span, records inherit the span's resource.
def debug(message: str, *, service: str | None = None, **fields: Any) -> None:
    get_logger().debug(
        message, extra=_log_extra(fields, service), stacklevel=_caller_stacklevel()
    )


def info(message: str, *, service: str | None = None, **fields: Any) -> None:
    get_logger().info(
        message, extra=_log_extra(fields, service), stacklevel=_caller_stacklevel()
    )


def success(message: str, *, service: str | None = None, **fields: Any) -> None:
    get_logger().log(
        SUCCESS, message, extra=_log_extra(fields, service), stacklevel=_caller_stacklevel()
    )


def warn(message: str, *, service: str | None = None, **fields: Any) -> None:
    get_logger().warning(
        message, extra=_log_extra(fields, service), stacklevel=_caller_stacklevel()
    )


def error(
    message: str, *, exc_info: bool = False, service: str | None = None, **fields: Any
) -> None:
    get_logger().error(
        message,
        exc_info=exc_info,
        extra=_log_extra(fields, service),
        stacklevel=_caller_stacklevel(),
    )


# Logging aliases used by ``_check`` and other callers:
# ``progress`` == the old ``log()``, ``ok`` == a passing ``  OK  ``.
progress = debug
ok = success


def event(name: str, **attributes: Any) -> None:
    """Record a point-in-time OTel span event on the current span (best-effort).

    Use for moments tied to a span's timeline (cache hit/miss, mate flip
    recovery, driver re-engagement) so structured attributes appear in the
    trace timeline. No-op when no span is recording; never raises."""
    with contextlib.suppress(Exception):
        span = trace.get_current_span()
        if span is not None and span.get_span_context().is_valid:
            span.add_event(name, attributes=_extra(attributes) or {})


def annotate(**attributes: Any) -> None:
    """Set attributes on the current span (best-effort, like :func:`event`).

    Use for high-frequency helpers instead of opening a child span per item
    (see AGENTS.md, "Right granularity"). No-op when no span is recording;
    never raises."""
    with contextlib.suppress(Exception):
        span = trace.get_current_span()
        if span is not None and span.get_span_context().is_valid:
            span.set_attributes(_extra(attributes) or {})


def _enter_span(
    name: str, attributes: Mapping[str, Any] | None, service: str | None = None
) -> tuple[Span, Any, int]:
    _touch_activity(f"span-start {name}")
    tracer = get_tracer(service=service)
    depth = _depth.get()
    attrs = {"harmonic.depth": depth}
    if attributes:
        attrs.update({k: v for k, v in attributes.items() if v is not None})
    # We own exception recording + status in ``_exit_span``; disable the
    # context manager's built-in handling so the exception isn't recorded twice.
    cm = tracer.start_as_current_span(
        name,
        attributes=attrs,
        record_exception=False,
        set_status_on_exception=False,
    )
    span = cm.__enter__()
    token = _depth.set(depth + 1)
    return span, (cm, token), depth


# App Insights keeps a customDimensions value up to 8192 characters; a COM error text
# is a few hundred at most, and a runaway repr must not bloat every failed row.
_ERROR_MESSAGE_LIMIT = 2048


def _error_type(exc: BaseException) -> str:
    """OTel ``error.type``: the exception's fully qualified class name."""
    cls = type(exc)
    if cls.__module__ == "builtins":
        return cls.__qualname__
    return f"{cls.__module__}.{cls.__qualname__}"


def _fill_error_cause(span: Any, description: str | None) -> None:
    """Give a span marked ERROR by hand the same ``error.*`` cause attributes a
    raising body gets.

    ``_session.run_build`` run standalone catches the build's exception, records it
    on its ``build.<target>`` root, sets ERROR and returns normally, so the root
    exits clean and the raising branch of :func:`_exit_span` never sees the cause.
    The cause is taken from the newest recorded ``exception`` event, else the status
    description (``error.type`` is then OTel's ``_OTHER``). A cause the code already
    stamped is kept. Best-effort: never raises."""
    with contextlib.suppress(Exception):
        attributes = getattr(span, "attributes", None) or {}
        if "error.type" in attributes:
            return
        events = [e for e in getattr(span, "events", ()) if e.name == "exception"]
        if events:
            event_attributes = events[-1].attributes or {}
            error_type = str(event_attributes.get("exception.type") or "_OTHER")
            message = str(
                event_attributes.get("exception.message") or description or ""
            )
        else:
            error_type, message = "_OTHER", description or ""
        span.set_attributes(
            {"error.type": error_type, "error.message": message[:_ERROR_MESSAGE_LIMIT]}
        )


def _exit_span(handle: Any, exc: BaseException | None) -> None:
    cm, token = handle
    _depth.reset(token)
    span = trace.get_current_span()
    _touch_activity(f"span-end {getattr(span, 'name', '?')}")
    if exc is not None:
        span.record_exception(exc)
        # The ``exception`` event alone does not survive the farm's export path:
        # App Insights' ``exceptions`` rows arrive with an empty message and no
        # details (all 2.5k in the 30 days to 2026-09-27), and a failed
        # ``dependencies`` row carries no status description. Put the cause on the
        # span itself so ``dependencies | where success == false`` explains itself.
        span.set_attributes(
            {
                "error.type": _error_type(exc),
                "error.message": str(exc)[:_ERROR_MESSAGE_LIMIT],
            }
        )
        span.set_status(Status(StatusCode.ERROR, str(exc)))
        # Best-effort: a log handler that raises here would replace the very
        # exception this records (a SeatNotReady would become an exit 1) and
        # leave the span open.
        with contextlib.suppress(Exception):
            error(
                f"{span.name if isinstance(span, ReadableSpan) else 'span'} failed: {exc}"
            )
    elif isinstance(span, ReadableSpan):
        # Status inspection is SDK-only. A sampler-dropped NonRecordingSpan
        # implements the API's no-op setters, but has no readable status.
        status = span.status
        if status.status_code is StatusCode.UNSET:
            span.set_status(Status(StatusCode.OK))
        elif status.status_code is StatusCode.ERROR:
            _fill_error_cause(span, status.description)
    cm.__exit__(type(exc) if exc else None, exc, exc.__traceback__ if exc else None)


@contextlib.contextmanager
def span(
    name: str, /, *, service: str | None = None, **attributes: Any
) -> Generator[Span, None, None]:
    """Span context manager that leaves no gaps.

    On a clean exit the span status is set OK; on an exception it records the
    exception, marks the span ERROR, emits an ERROR log, then re-raises, so a
    failure is always attributable to a span instead of vanishing.
    Sampler-dropped spans are no-ops: their cleanup preserves the body's return
    value or exception without requiring SDK-only readable span attributes.

    ``service`` attributes the span to another resource than this process's stage
    (:data:`BUILD_INFRA_SERVICE` for the COM seat queue and the artefact cache); it
    changes only the resource, never the parent/child shape.
    """
    sp, handle, _ = _enter_span(name, attributes, service)
    try:
        yield sp
    except BaseException as exc:  # noqa: BLE001 - recorded then re-raised
        _exit_span(handle, exc)
        raise
    else:
        _exit_span(handle, None)


def traced(name: str, *, label_param: str | None = None):
    """Decorator that runs the wrapped function inside a span named ``name``.

    ``label_param`` names a parameter
    whose value is copied onto the span as a ``label`` attribute (so e.g.
    ``define_circle(..., label="blank_od")`` traces as ``sketch.circle
    label=blank_od``). This is how the focused per-operation helpers turn a
    build into a tree of operation spans instead of one monolithic ``build`` span.
    """

    def deco(fn):
        sig = inspect.signature(fn) if label_param else None

        def _attrs(args, kwargs) -> dict[str, Any]:
            if sig is None:
                return {}
            try:
                bound = sig.bind_partial(*args, **kwargs)
                if label_param in bound.arguments:
                    return {"label": bound.arguments[label_param]}
            except Exception:  # noqa: BLE001 - tracing must never break the call
                pass
            return {}

        @functools.wraps(fn)
        def wrap(*args, **kwargs):
            with span(name, **_attrs(args, kwargs)):
                return fn(*args, **kwargs)

        return wrap

    return deco


# Adapter instrumentation: build scripts often call PyWin32Adapter directly
# (42.9 h of 79.4 h in ``part.build`` over 30 days to 2026-09-27 had no child
# span, ~9 h from direct feature/sketch/document calls).

# The adapter class build processes construct (``_session.run_build``).
_ADAPTER_MODULE = "solidworks_mcp.adapters.pywin32_adapter"
_ADAPTER_CLASS = "PyWin32Adapter"

# Whole-feature and document methods (seconds each). High-frequency sketch and
# parameter calls stay unspanned to avoid trace flooding; ``sketch.*`` and
# ``param.*`` helpers group them. ``get_mass_properties`` is included because
# 31 non-diagnostic modules call it directly (~0.9 h of unattributed time).
# ``test_telemetry`` verifies every name exists on ``PyWin32Adapter``.
ADAPTER_TRACED_METHODS = frozenset(
    {
        # documents
        "create_part",
        "create_assembly",
        "create_drawing",
        "open_model",
        "close_model",
        "save_file",
        "export_file",
        "export_image",
        "rebuild_model",
        "create_configuration",
        "set_active_configuration",
        "get_mass_properties",
        # sketch lifecycle (the entities inside stay unspanned)
        "create_sketch",
        "exit_sketch",
        "import_dxf_dwg",
        "create_equation_driven_curve",
        # features
        "create_extrusion",
        "create_cut_extrude",
        "create_cut",
        "create_revolve",
        "create_sweep",
        "create_loft",
        "add_fillet",
        "add_chamfer",
        "shell",
        "draft",
        "mirror_feature",
        "circular_pattern_feature",
        "linear_pattern_feature",
        "add_thread",
        "insert_tapped_hole",
        # reference geometry
        "create_plane",
        "create_axis",
        "create_reference_point",
        "create_coordinate_system",
        # motion
        "calculate_motion",
        "export_motion_video",
    }
)
_ADAPTER_ARG_LIMIT = 120


def _adapter_arg(args: tuple[Any, ...]) -> str | None:
    """The call's leading string argument (a plane, configuration or file name).

    Stored as ``arg``, never ``label``: a non-build entry runs its body at the top
    level of the process, and ``label`` at depth 0 is the farm's leaf key (see
    ``test_attribute_names_the_log_farm_selects_on_are_pinned_here``)."""
    if not args:
        return None
    first = args[0]
    if isinstance(first, os.PathLike):
        return Path(first).name[:_ADAPTER_ARG_LIMIT]
    if isinstance(first, str):
        text = Path(first).name if ("/" in first or "\\" in first) else first
        return text[:_ADAPTER_ARG_LIMIT]
    return None


def _traced_adapter_method(name: str, method: Any) -> Any:
    span_name = f"adapter.{name}"

    @functools.wraps(method)
    def traced_call(self: Any, *args: Any, **kwargs: Any) -> Any:
        with span(span_name, arg=_adapter_arg(args)) as sp:
            result = method(self, *args, **kwargs)
            # The adapter returns failures via AdapterResult and callers probe
            # with them (e.g. build_dt_cone_gear trying axis candidates). Record
            # status as attributes; the caller's ``check`` raises when fatal.
            status = getattr(result, "status", None)
            if status is not None and not getattr(result, "is_success", True):
                with contextlib.suppress(Exception):
                    sp.set_attributes(
                        {
                            "adapter.status": str(getattr(status, "value", status)),
                            "error.message": str(result.error)[:_ERROR_MESSAGE_LIMIT],
                        }
                    )
            return result

    traced_call._harmonic_traced = True  # type: ignore[attr-defined]
    return traced_call


def instrument_adapter(cls: type) -> int:
    """Wrap ``cls``'s :data:`ADAPTER_TRACED_METHODS` in ``adapter.<method>`` spans.

    The OpenTelemetry instrumentation-library pattern (``RequestsInstrumentor``):
    the adapter is vendored in ``cad/scripts/solidworks_mcp``, in the import
    closure (and so the cache key) of every COM task, and a span there would
    re-key them all. Wrapping from here re-keys none (this module is
    recipe-inert), and a wrapper only times the call: same arguments, same
    result, same exception. Idempotent; returns how many methods it wrapped."""
    wrapped = 0
    for name in sorted(ADAPTER_TRACED_METHODS):
        method = getattr(cls, name, None)
        if (
            method is None
            or not callable(method)
            or getattr(method, "_harmonic_traced", False)
        ):
            continue
        setattr(cls, name, _traced_adapter_method(name, method))
        wrapped += 1
    return wrapped


_FEATURES_MODULE = "solidworks_mcp.adapters.solidworks.features"


def _record_tree_path(lookup: str, path: str) -> None:
    """Stamp which strategy a feature-tree lookup took on the current span:
    ``feature_tree.diff`` (``positional`` / ``walk``) on the ``adapter.*`` span
    whose creation call resolved its feature by tree diff, and
    ``feature_tree.last_profile`` (``newest_first`` / ``walk``). ``positional``
    means ``FeatureByPositionReverse`` agreed with the forward walk, so the
    added features were counted from the end instead of re-walking the tree."""
    annotate(**{f"feature_tree.{lookup}": path})


def _instrument_loaded_adapter() -> None:
    """Instrument the adapter class if this process has imported it.

    Looked up, never imported: a SolidWorks-free process that opens a build
    session must not pay for (or depend on) the COM stack."""
    module = sys.modules.get(_ADAPTER_MODULE)
    cls = getattr(module, _ADAPTER_CLASS, None) if module is not None else None
    if isinstance(cls, type):
        with contextlib.suppress(Exception):
            instrument_adapter(cls)
    features = sys.modules.get(_FEATURES_MODULE)
    observe = getattr(features, "set_tree_path_observer", None)
    if callable(observe):
        with contextlib.suppress(Exception):
            observe(_record_tree_path)


@contextlib.contextmanager
def build_session(
    label: str, /, **attributes: Any
) -> Generator[Span | None, None, None]:
    """Root context for a build process (``_session.run_build``).

    When ``TRACEPARENT`` is set (under doit), attaches to the parent trace and
    yields ``None`` so operation spans nest directly under the task span.
    Standalone runs open a ``build.<label>`` root span and yield it.

    Instruments ``PyWin32Adapter`` if already imported (:func:`instrument_adapter`).
    On non-``Exception`` exits such as ``SystemExit`` (e.g. ``SeatNotReady``,
    exit 89), logs the exit and flushes batched OTLP exporters after closing
    the root span before re-raising.
    """
    configure()
    _instrument_loaded_adapter()
    parent = _parent_context_from_env()
    try:
        if parent is not None:
            token = otel_context.attach(parent)
            try:
                # Run inside the attached parent context before any local span
                # starts so back-dated startup spans bill to the parent task
                # span without timestamp inversion.
                record_process_startup()
                yield None
            finally:
                otel_context.detach(token)
        else:
            record_process_startup()
            with span(f"build.{label}", label=label, **attributes) as root:
                yield root
    except (Exception, GeneratorExit):
        raise
    except BaseException as exc:
        code = getattr(exc, "code", None)
        # Best-effort, like the flush: a raising handler must not turn exit 89
        # into an ordinary exception.
        with contextlib.suppress(Exception):
            error(
                f"build {label} exiting ({type(exc).__name__}, exit {code}): {exc}",
                **({"exit_code": code} if isinstance(code, int) else {}),
            )
        shutdown()
        raise


_startup_recorded = False
# A stamp older than this is not our parent's (it is a stale value inherited through
# some intermediate process), so it is ignored instead of drawn as an absurd span.
_STARTUP_SANITY_S = 3600.0


def record_process_startup() -> None:
    """Emit back-dated startup spans covering spawn, boot, and imports (~2-5 s/task).

    Records ``proc.startup`` with children ``proc.launch`` (parent spawn to
    module import) and ``proc.import`` (import to first span) using OTel
    creation-time ``start_time`` timestamps in the past. Call once after
    attaching the parent trace context; repeated calls or runs without
    :data:`SPAWN_ENV` are no-ops. Best-effort; never raises.
    """
    global _startup_recorded
    if _startup_recorded:
        return
    _startup_recorded = True
    with contextlib.suppress(Exception):
        raw = os.environ.get(SPAWN_ENV)
        if not raw:
            return
        spawn_ns = int(raw)
        now = time.time_ns()
        if not 0 < now - spawn_ns < _STARTUP_SANITY_S * 1e9:
            return  # clock skew, or a stale value inherited from a grandparent
        tracer = get_tracer()
        depth = _depth.get()
        parent = tracer.start_span(
            "proc.startup",
            start_time=spawn_ns,
            attributes={"harmonic.depth": depth, "pid": os.getpid()},
        )
        parent.set_status(Status(StatusCode.OK))
        child_ctx = trace.set_span_in_context(parent)
        for name, start, end in (
            ("proc.launch", spawn_ns, _IMPORT_NS),
            ("proc.import", _IMPORT_NS, now),
        ):
            child = tracer.start_span(
                name,
                context=child_ctx,
                start_time=start,
                attributes={"harmonic.depth": depth + 1},
            )
            child.set_status(Status(StatusCode.OK))
            child.end(end_time=end)
        parent.end(end_time=now)


def inject_env(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Return a copy of ``env`` (default ``os.environ``) with W3C trace context
    (``TRACEPARENT`` / ``TRACESTATE``) and :data:`SPAWN_ENV` stamped for a child
    process so its spans and startup cost attach to this trace. Best-effort.
    """
    # Configure first: it pins the resolved OTLP endpoints into os.environ, so the
    # child inherits that decision instead of probing the collector again.
    configure()
    out = dict(env if env is not None else os.environ)
    out[SPAWN_ENV] = str(time.time_ns())
    with contextlib.suppress(Exception):
        carrier: dict[str, str] = {}
        inject(carrier)
        # propagators emit lowercase header names; subprocess env convention is
        # the upper-case TRACEPARENT/TRACESTATE pair.
        if "traceparent" in carrier:
            out["TRACEPARENT"] = carrier["traceparent"]
        if carrier.get("tracestate"):
            out["TRACESTATE"] = carrier["tracestate"]
    return out


def _parent_context_from_env() -> Any | None:
    """Extract a remote parent context from ``TRACEPARENT`` if a parent process
    injected one (see :func:`inject_env`); ``None`` when running standalone."""
    traceparent = os.environ.get("TRACEPARENT")
    if not traceparent:
        return None
    with contextlib.suppress(Exception):
        carrier = {"traceparent": traceparent}
        if os.environ.get("TRACESTATE"):
            carrier["tracestate"] = os.environ["TRACESTATE"]
        return extract(carrier)
    return None


@contextlib.contextmanager
def run_pipeline_span(stage: str, /, **attributes: Any) -> Generator[Span, None, None]:
    """Root span for a whole process invocation (a build script, a doit action,
    a verify suite). Opening this first guarantees every later span has a parent,
    acting as the outermost wrapper that closes the last gap in the trace.

    If a parent process injected a trace context into the environment (the doit
    spine does, via :func:`inject_env`), the root span continues that remote
    trace, so the doit task and the build subprocess it spawns share one
    end-to-end trace with no gap at the process boundary."""
    configure()
    parent = _parent_context_from_env()
    token = otel_context.attach(parent) if parent is not None else None
    try:
        # Before the pipeline span: ``proc.startup`` is back-dated to the spawn
        # instant, which precedes this span's start, so nesting it here would make a
        # child that begins before its parent (codex #424).
        record_process_startup()
        with span(f"pipeline.{stage}", **attributes) as sp:
            yield sp
    finally:
        if token is not None:
            otel_context.detach(token)


def shutdown() -> None:
    """Flush and close shared span and log processors (best-effort).

    Required for batched OTLP export (spans and logs); called after
    ``_session.run_build``, before watchdog ``os._exit``, and via ``atexit``.
    Retires processor tuples before closing so later records are dropped safely
    and repeated calls are no-ops.
    """
    global _span_processors, _log_processors
    retired = (*_span_processors, *_log_processors)
    _span_processors = _log_processors = ()
    for processor in retired:
        with contextlib.suppress(Exception):
            processor.shutdown()


# Registered on import so it runs after later exit hooks, such as
# ``_artifact_cache._join_prewarm``, which still emit telemetry.
atexit.register(shutdown)
