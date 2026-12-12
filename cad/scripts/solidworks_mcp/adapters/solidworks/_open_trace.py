"""Optional telemetry span and log wrapper around SolidWorks ``OpenDoc6`` calls (#886)."""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from typing import Any

from loguru import logger


def _load_telemetry() -> Any | None:
    """Return the repo's ``_telemetry`` module when available, else ``None``.

    Looked up lazily so vendored ``solidworks_mcp`` stays importable standalone
    outside ``cad/scripts`` and tests can monkeypatch ``_telemetry`` directly.
    """
    try:
        import _telemetry
    except ImportError:
        return None
    return _telemetry


@contextlib.contextmanager
def open_doc_span(
    prefix: str,
    file_name: str,
    file_path: str,
    *,
    preload: bool = False,
) -> Iterator[None]:
    """Log ``opening <file>`` and open a span named ``<prefix> <file>`` around ``OpenDoc6``."""
    telemetry = _load_telemetry()
    attrs: dict[str, Any] = {"file": file_name, "path": file_path}
    if preload:
        attrs["preload"] = True
    if telemetry is None:
        logger.info("opening {}", file_name)
        yield
        return
    telemetry.info(f"opening {file_name}", **attrs)
    with telemetry.span(f"{prefix} {file_name}", **attrs):
        yield
