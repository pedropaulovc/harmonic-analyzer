"""Content-addressed YAML digests shared across dependency checks."""

from functools import lru_cache
import hashlib

import yaml

# CSafeLoader matches yaml.safe_load on every tracked YAML and error class
# while cutting cold parse time ~7x. Keep yaml.safe_dump (Python emitter) so
# canonical line-wrapping and MD5 digests stay byte-for-byte identical.
_SAFE_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


@lru_cache(maxsize=512)
def yaml_digest(raw: bytes) -> str | None:
    """Digest parsed YAML, or return ``None`` when loading raises ``YAMLError``.

    Cache only immutable input bytes and digest results, never paths or parsed
    objects. Callers still read the file on every check so even same-size edits
    within one filesystem timestamp tick get a new content key. Successful
    digests also ride ``_buildgraph._FACTS`` across processes keyed by the
    exact raw bytes SHA-256 (errors and malformed inputs are never stored).
    """
    import _buildgraph as bg

    key = hashlib.sha256(b"yaml_digest\0" + raw).digest()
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
