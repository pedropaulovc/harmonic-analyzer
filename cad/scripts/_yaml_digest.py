"""Content-addressed YAML digests shared across dependency checks."""

from functools import lru_cache
import hashlib
from pathlib import Path

import yaml

# CSafeLoader matches yaml.safe_load on every tracked YAML and error class
# while cutting cold parse time ~7x. Keep yaml.safe_dump (Python emitter) so
# canonical line-wrapping and MD5 digests stay byte-for-byte identical.
_SAFE_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


@lru_cache(maxsize=1)
def _yaml_analyzer_tag() -> bytes:
    """Bind persisted YAML digests to this file, PyYAML version, and loader."""
    file_hash = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:16]
    yaml_version = getattr(yaml, "__version__", "unknown")
    loader_name = getattr(_SAFE_LOADER, "__name__", type(_SAFE_LOADER).__name__)
    return f"yaml_digest\0{file_hash}\0{yaml_version}\0{loader_name}\0".encode("utf-8")


@lru_cache(maxsize=512)
def yaml_digest(raw: bytes) -> str | None:
    """Digest parsed YAML, or return ``None`` when loading raises ``YAMLError``.

    Cache only immutable input bytes and digest results, never paths or parsed
    objects. Callers still read the file on every check so even same-size edits
    within one filesystem timestamp tick get a new content key. Successful
    digests also ride ``_buildgraph._FACTS`` across processes keyed by the
    analyzer/PyYAML tag and exact raw bytes SHA-256 (errors and malformed
    inputs are never stored).
    """
    import _buildgraph as bg

    key = hashlib.sha256(_yaml_analyzer_tag() + raw).digest()
    found, stored = bg._FACTS.get(key)
    if found and isinstance(stored, str):
        return stored
    try:
        data = yaml.load(raw, Loader=_SAFE_LOADER)
    except yaml.YAMLError:
        return None
    # Only load errors select the caller's raw-file fallback. Dump failures must
    # propagate, just as they did before canonicalization was cached.
    canon = yaml.safe_dump(
        data, default_flow_style=False, sort_keys=False, allow_unicode=True
    )
    digest = hashlib.md5(canon.encode("utf-8")).hexdigest()
    bg._FACTS.put(key, digest)
    return digest
