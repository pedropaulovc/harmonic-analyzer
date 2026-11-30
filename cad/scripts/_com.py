"""Low-level COM binding, invocation and scalar reads.

Separate module so edits affect only recipes that use this scope.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any


def _read_member(obj: Any, name: str) -> Any:
    """Read a COM accessor that pywin32 may expose as a method or property."""
    member = getattr(obj, name, None)
    if not callable(member):
        return member
    try:
        return member()
    except Exception:
        return member


# Assembly helpers (M6): assemblies are authored machine-handed on exact transforms (#151).

# swConstrainedStatus_e
UNDER_CONSTRAINED = 2


FULLY_CONSTRAINED = 3


def _flag(obj: Any, interface: str) -> None:
    from solidworks_mcp.adapters import sw_type_info

    try:
        sw_type_info.flag_methods(obj, interface)
    except Exception:
        pass


def _early_bound(obj: Any, interface: str) -> Any:
    """Return the early-bound makepy wrapper for ``obj`` as ``interface``, or raise.

    Never falls back to a raw late-bound dispatch: 542 SolidWorks methods carry
    ``[out]`` parameters that return as tuples under early binding but require
    ``VT_BYREF`` VARIANTs under late binding, where unwritten byrefs read as
    "no errors". Passes through ``None`` and non-COM test doubles (no ``_oleobj_``).
    """
    from solidworks_mcp.adapters import sw_type_info

    if obj is None or getattr(obj, "_oleobj_", None) is None:
        return obj  # not a COM dispatch: nothing to bind, nothing to marshal

    # Raises ValueError on an interface absent from the wrapper (a typo or a
    # wrapper that needs regenerating). Let it propagate; that is a bug.
    typed = sw_type_info.early_bound(obj, interface)
    if sw_type_info.is_early_bound(typed, interface):
        return typed

    raise RuntimeError(
        f"_early_bound({interface}) could not bind a generated wrapper to a live"
        f" COM dispatch ({type(obj).__name__}). Refusing to hand back the raw"
        " late-bound object: [out] params would then need VT_BYREF VARIANTs"
        " instead of the return tuple, and getting that wrong reads as 'no"
        " data' rather than failing. Regenerate the checked-in makepy wrapper"
        " for this SolidWorks version, or bind the interface that declares the"
        " member being called."
    )


class _RecordedInvoke:
    """Stands in for a raw dispatch, so a generated member hands over its call."""

    def __init__(self) -> None:
        self.args: tuple[Any, ...] = ()

    def InvokeTypes(self, *args: Any) -> None:
        self.args = args

    def Invoke(self, *args: Any) -> None:  # a generated property put
        self.args = args


_COM_HEADERS: dict[tuple[str, str], tuple[Any, ...]] = {}


def _com_header(interface: str, member: str) -> tuple[Any, ...]:
    """The ``(dispid, lcid, flags, return type, arg types)`` that ``interface``'s
    generated wrapper sends for ``member``, recorded once per process.

    The numbers come from the type-library wrapper, never from a hand-written
    dispid, and recording them makes no COM call: the wrapper is built on a
    stand-in that keeps the call instead of sending it."""
    key = (interface, member)
    header = _COM_HEADERS.get(key)
    if header is None:
        recorded = _RecordedInvoke()
        wrapper = _early_bound(SimpleNamespace(_oleobj_=recorded), interface)
        value = getattr(wrapper, member)  # a property sends its call here
        if callable(value):
            value()  # every generated parameter has a placeholder default
        if len(recorded.args) < 5:
            raise RuntimeError(f"{interface}.{member}: the wrapper sent no call")
        header = _COM_HEADERS[key] = recorded.args[:5]
    return header


def _com_invoke(obj: Any, interface: str, member: str, *args: Any) -> Any:
    """Invoke ``interface.member`` by dispid on ``obj``'s raw dispatch.

    Keeps object results as raw ``PyIDispatch`` to avoid three extra round trips
    (~7 ms per stepped object) from pywin32's ``GetTypeInfo``/``QueryInterface``
    wrapping during feature walks; call :func:`_bind` on kept objects. Falls
    back to normal attribute lookup on test doubles without ``InvokeTypes``.
    """
    raw = getattr(obj, "_oleobj_", obj)
    invoke = getattr(raw, "InvokeTypes", None)
    if invoke is None:
        value = getattr(obj, member)
        return value(*args) if callable(value) else value
    return invoke(*_com_header(interface, member), *args)


def _com_put(obj: Any, interface: str, member: str, value: Any) -> None:
    """Set property ``interface.member`` on ``obj``'s raw dispatch without binding first."""
    raw = getattr(obj, "_oleobj_", obj)
    invoke = getattr(raw, "Invoke", None)
    if invoke is None or not hasattr(raw, "InvokeTypes"):
        setattr(obj, member, value)
        return
    key = (interface, f"{member}=")
    header = _COM_HEADERS.get(key)
    if header is None:
        recorded = _RecordedInvoke()
        wrapper = _early_bound(SimpleNamespace(_oleobj_=recorded), interface)
        setattr(wrapper, member, None)
        if len(recorded.args) < 5:
            raise RuntimeError(f"{interface}.{member}: the wrapper sent no put")
        header = _COM_HEADERS[key] = recorded.args
    invoke(*header[:4], value, *header[5:])


def _bind(raw: Any, interface: str) -> Any:
    """Early-bind one raw dispatch :func:`_com_invoke` returned (one
    ``QueryInterface``); ``None``, a wrapper or a test double passes through."""
    if raw is None or getattr(raw, "_oleobj_", None) is not None:
        return raw
    if not hasattr(raw, "InvokeTypes"):
        return raw
    return _early_bound(SimpleNamespace(_oleobj_=raw), interface)


def _flag_only(obj: Any, *method_names: str) -> None:
    """Flag specific zero-arg methods on ``obj`` instead of its whole interface (#87).

    Avoids the ~0.45 s cost of flagging all ~165 ``IComponent2`` methods in
    per-component loops (~3 ms per ``GetIDsOfNames`` call). Properties and
    methods called with arguments need no flagging.
    """
    flag = getattr(obj, "_FlagAsMethod", None)
    if flag is None:
        return
    for name in method_names:
        try:
            flag(name)
        except Exception:
            pass


def _scalar(value: Any) -> Any:
    """An OTel-safe attribute value: scalars pass through, anything else is JSON."""
    if isinstance(value, (bool, int, float, str)):
        return value
    return json.dumps(value, default=str, sort_keys=True)
