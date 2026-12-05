"""SolidWorks early-bound COM interface resolution with a method-flagging fallback.

Primary path: :func:`early_bound` wraps a pywin32 dispatch in the vendored
makepy class for ``sldworks.tlb`` (``._generated.sldworks_2026``) or an
auxiliary typelib in ``_AUX_TYPELIBS`` (e.g. ``swdimxpert.tlb``, which exposes
no type info). Members invoke by DISPID via ``InvokeTypes`` without
``GetIDsOfNames`` round-trips; callers reassign ``x = early_bound_or_flag(...)``.

Wrappers use :func:`_strict_subclass` and raise ``AttributeError`` on undeclared
members instead of late-binding; bind the owning interface explicitly
(e.g. ``early_bound(face, "IEntity").Select2(...)``). When early binding is
unavailable, :func:`flag_methods` / :func:`flag_method_names` fall back to
``CDispatch._FlagAsMethod``."""

from __future__ import annotations

import inspect
import threading
import weakref
from pathlib import Path
from typing import Any

from loguru import logger

try:
    import win32com.client  # noqa: F401 (optional Windows dep)
    from win32com.client import DispatchBaseClass, gencache

    PYWIN32_AVAILABLE = True
except ImportError:
    PYWIN32_AVAILABLE = False


# SolidWorks type library IID (stable across SW versions).
SW_TLB_IID = "{83A33D31-27C5-11CE-BFD4-00400513BB57}"

# Auxiliary SolidWorks typelibs served by early_bound (filename -> expected IID).
# DimXpert dispatches expose no type info (GetTypeInfo -> "Invalid index"), so
# Dispatch/CastTo fall back to CDispatch and reject property puts; wrapping the
# raw _oleobj_ in the makepy class generated from swdimxpert.tlb is required.
# Generated lazily into gen_py on first miss against the primary wrapper (~0.1 s).
_AUX_TYPELIBS: dict[str, str] = {
    "swdimxpert.tlb": "{582D0D5B-FF58-42CD-8968-A8A001A52454}",
}

# Loaded aux wrapper modules; None = not yet attempted (lazy). Published only
# after every registered typelib has been attempted (under _aux_lock), so a
# concurrent first lookup never observes a half-built list.
_aux_modules: list[Any] | None = None
_aux_lock = threading.Lock()

# Module state: populated by _load_wrapper() the first time it's needed.
_wrapper_module: Any | None = None
_interface_methods: dict[str, frozenset[str]] = {}
# Flagged interfaces per object, keyed by id(obj) with a weakref to detect
# address reuse (recycled addresses otherwise left methods like GetActiveSketch2
# unflagged on new documents). Dead entries are evicted via weakref callback.
_flag_cache: dict[int, tuple[weakref.ref[Any], set[str]]] = {}


# Native enum values are read once from the installed constants typelib, not
# the adapter's intentionally small legacy constant table.
_constants: dict[str, int] | None = None
_constants_lock = threading.Lock()


def constant(name: str) -> int:
    """Resolve a named enum from the installed swconst.tlb, cached per process."""
    global _constants
    if _constants is None:
        with _constants_lock:
            if _constants is None:
                if not PYWIN32_AVAILABLE:
                    raise RuntimeError("SolidWorks constants require pywin32")
                import pythoncom

                path = _find_aux_tlb("swconst.tlb")
                if path is None:
                    raise RuntimeError("Installed SolidWorks swconst.tlb not found")
                typelib = pythoncom.LoadTypeLib(str(path))
                values: dict[str, int] = {}
                for index in range(typelib.GetTypeInfoCount()):
                    if typelib.GetTypeInfoType(index) != pythoncom.TKIND_ENUM:
                        continue
                    info = typelib.GetTypeInfo(index)
                    for variable in range(info.GetTypeAttr().cVars):
                        descriptor = info.GetVarDesc(variable)
                        values[info.GetNames(descriptor[0])[0]] = int(descriptor[1])
                _constants = values
    try:
        return _constants[name]
    except KeyError as exc:
        raise RuntimeError(f"SolidWorks named constant unavailable: {name}") from exc


def _cache_entry_for(obj: Any) -> set[str]:
    """Return the flagged-interface set for ``obj``, verifying identity.

    A hit requires the stored weakref to resolve to ``obj`` itself; a stale
    entry from a garbage-collected object at the same address is replaced.
    Objects that cannot be weak-referenced get a fresh (uncached) set each
    call (correct, just without the no-op shortcut).
    """
    obj_id = id(obj)
    entry = _flag_cache.get(obj_id)
    if entry is not None and entry[0]() is obj:
        return entry[1]

    already: set[str] = set()

    def _evict(ref: weakref.ref[Any], obj_id: int = obj_id) -> None:
        current = _flag_cache.get(obj_id)
        if current is not None and current[0] is ref:
            del _flag_cache[obj_id]

    try:
        _flag_cache[obj_id] = (weakref.ref(obj, _evict), already)
    except TypeError:
        pass
    return already


def _load_wrapper() -> None:
    """Load the generated wrapper and extract per-interface method names.

    The checked-in wrapper is the normal path.  Its module name records where
    it was generated (the SOLIDWORKS 2026, v34, type library), not the seat it
    serves: SOLIDWORKS keeps existing automation interface IIDs and DISPIDs
    binary compatible between releases, so it binds older supported seats and
    newer ones alike.  Measured for 2027 (v35) on 2026-12-05: every IID and
    DISPID matches, and 2027 only adds members, so ``sldworks_2026`` stays.
    ``gencache`` remains only as a compatibility fallback for an installation
    where the vendored artifact cannot be imported.
    """
    global _wrapper_module, _interface_methods

    if not PYWIN32_AVAILABLE:
        return

    try:
        from ._generated import sldworks_2026

        _wrapper_module = sldworks_2026
    except Exception as exc:
        logger.warning(
            "Checked-in SolidWorks wrapper could not be imported; "
            f"falling back to pywin32 gen_py: {exc}"
        )

    # Compatibility only: reuse an existing per-user wrapper.  Probe common
    # versions because the type-library major changes with each SW release.
    for major in (35, 34, 33, 32, 31, 30) if _wrapper_module is None else ():
        try:
            mod = gencache.GetModuleForTypelib(SW_TLB_IID, 0, major, 0)
        except Exception:
            mod = None
        if mod is not None:
            _wrapper_module = mod
            break

    if _wrapper_module is None:
        # Last resort for unusual installations or damaged package artifacts.
        for major in (35, 34, 33, 32, 31, 30):
            try:
                gencache.EnsureModule(SW_TLB_IID, 0, major, 0)
                _wrapper_module = gencache.GetModuleForTypelib(SW_TLB_IID, 0, major, 0)
                if _wrapper_module is not None:
                    break
            except Exception:
                continue

    if _wrapper_module is None:
        logger.warning(
            "SolidWorks generated wrapper not available; method flagging "
            "disabled. Zero-arg SW methods may raise TypeError. To fix, "
            "run: python -m win32com.client.makepy "
            '"C:\\Program Files\\SOLIDWORKS Corp\\SOLIDWORKS\\sldworks.tlb"'
        )
        return

    # Build per-interface method sets by inspecting each DispatchBaseClass
    # subclass in the wrapper module.
    for name in dir(_wrapper_module):
        cls = getattr(_wrapper_module, name, None)
        if not (inspect.isclass(cls) and issubclass(cls, DispatchBaseClass)):
            continue
        method_names: set[str] = set()
        for attr_name, attr in cls.__dict__.items():
            if attr_name.startswith("_"):
                continue
            if callable(attr):
                method_names.add(attr_name)
        if method_names:
            _interface_methods[name] = frozenset(method_names)

    # Make typed COM returns strict too (see _register_strict_classes).
    _register_strict_classes(_wrapper_module)

    logger.info(
        f"SolidWorks type info loaded: {len(_interface_methods)} interfaces, "
        f"wrapper={_wrapper_module.__name__}"
    )


def _ensure_loaded() -> None:
    """Lazy-load the wrapper on first use."""
    if _wrapper_module is None and PYWIN32_AVAILABLE:
        _load_wrapper()


def _find_aux_tlb(filename: str) -> Path | None:
    """Locate an auxiliary .tlb next to the registered SolidWorks server exe,
    falling back to the conventional install roots."""
    try:
        from . import sw_install

        exe = sw_install.resolve_com_server_path()
    except Exception:
        exe = None
    if exe:
        candidate = Path(exe).parent / filename
        if candidate.is_file():
            return candidate
    hits: list[Path] = []
    for pattern in (
        (Path(r"C:\Program Files\Dassault Systemes"), f"SOLIDWORKS*/SOLIDWORKS/{filename}"),
        (Path(r"C:\Program Files\SOLIDWORKS Corp"), f"SOLIDWORKS/{filename}"),
    ):
        root, glob = pattern
        if root.is_dir():
            hits.extend(sorted(root.glob(glob)))
    return hits[-1] if hits else None


def _load_aux_wrappers() -> list[Any]:
    """makepy-generate (and import) the auxiliary typelib wrappers.

    Lazy and memoized: runs on the first :func:`early_bound` miss against the
    primary wrapper. Best-effort per library: a seat without the .tlb (mock
    mode, no SolidWorks install) simply yields no aux modules, and
    ``early_bound`` then raises its normal unknown-interface ``ValueError``.
    The typelib version is read off the installed file (``LoadTypeLib`` →
    ``GetLibAttr``), never hard-coded, so a SolidWorks upgrade that bumps the
    library version keeps binding without a code change.
    """
    global _aux_modules
    if _aux_modules is not None:
        return _aux_modules
    with _aux_lock:
        if _aux_modules is not None:  # lost the race: another thread finished
            return _aux_modules
        loaded: list[Any] = []
        if not PYWIN32_AVAILABLE:
            _aux_modules = loaded
            return _aux_modules
        import pythoncom

        for filename, expected_iid in _AUX_TYPELIBS.items():
            path = _find_aux_tlb(filename)
            if path is None:
                logger.warning(
                    f"auxiliary typelib {filename} not found; its interfaces are "
                    "unavailable to early_bound"
                )
                continue
            try:
                iid, lcid, _syskind, major, minor, _flags = pythoncom.LoadTypeLib(
                    str(path)
                ).GetLibAttr()
                if str(iid) != expected_iid:
                    logger.warning(
                        f"{filename} reports IID {iid}, expected {expected_iid}; "
                        "binding it anyway"
                    )
                module = gencache.EnsureModule(str(iid), lcid, major, minor)
                if module is None:
                    raise RuntimeError("gencache.EnsureModule returned None")
            except Exception as exc:
                logger.warning(f"auxiliary typelib {filename} failed to load: {exc}")
                continue
            _register_strict_classes(module)
            loaded.append(module)
            logger.info(
                f"auxiliary SolidWorks typelib loaded: {filename} ({module.__name__})"
            )
        _aux_modules = loaded
    return _aux_modules


def _interface_class(interface: str) -> type | None:
    """Resolve an interface name to its makepy class: primary wrapper first,
    then the lazily-loaded auxiliary typelibs."""
    cls = getattr(_wrapper_module, interface, None) if _wrapper_module else None
    if inspect.isclass(cls):
        return cls
    for module in _load_aux_wrappers():
        cls = getattr(module, interface, None)
        if inspect.isclass(cls):
            return cls
    return None


def interface_method_names(interface: str) -> frozenset[str]:
    """Return the set of method names declared by the given SW interface.

    Args:
        interface: Interface name as it appears in the type library
            (e.g. ``"ISldWorks"``, ``"IModelDoc2"``).

    Returns:
        Immutable set of method names, or an empty set if the interface is
        unknown or the wrapper isn't loaded.
    """
    _ensure_loaded()
    return _interface_methods.get(interface, frozenset())


# Interface sets most tool operations need to flag. When acquiring a doc
# dispatch, always flag IModelDoc2 (base) plus the subclass that matches the
# doc type. For the app root, flag ISldWorks.
DOC_TYPE_TO_INTERFACES: dict[int, tuple[str, ...]] = {
    # Values match swDocumentTypes_e: 1=Part, 2=Assembly, 3=Drawing
    1: ("IModelDoc2", "IPartDoc"),
    2: ("IModelDoc2", "IAssemblyDoc"),
    3: ("IModelDoc2", "IDrawingDoc"),
}


def flag_methods(obj: Any, *interfaces: str) -> int:
    """Flag SW methods on ``obj`` so pywin32 dispatches them as methods, not properties.

    Results are cached per ``id(obj)``; unknown names on the dispatch are skipped.
    Returns the number of methods flagged.
    """
    _ensure_loaded()

    if not _interface_methods or obj is None:
        return 0

    already = _cache_entry_for(obj)

    # Only flag methods from interfaces we haven't already processed for
    # this object. Repeats are a no-op; novel interfaces add incrementally.
    new_interfaces = [i for i in interfaces if i not in already]
    if not new_interfaces:
        return 0

    names: set[str] = set()
    for iface in new_interfaces:
        names.update(_interface_methods.get(iface, ()))

    flagged = 0
    for name in sorted(names):
        try:
            obj._FlagAsMethod(name)
            flagged += 1
        except Exception:
            # Name not on this dispatch's real interface; skip silently.
            pass

    already.update(new_interfaces)
    return flagged


def flag_method_names(obj: Any, *names: str) -> int:
    """Flag specific zero-argument method names on ``obj`` via ``_FlagAsMethod``.

    Used for transient dispatches (drawing and feature-tree walks) where
    whole-interface flagging is too slow. Performs one ``GetIDsOfNames`` round
    trip per name and caches attempts per object. Returns the count flagged.
    """
    if obj is None:
        return 0
    flag = getattr(obj, "_FlagAsMethod", None)
    if not callable(flag):
        return 0

    already = _cache_entry_for(obj)
    flagged_count = 0
    for name in names:
        cache_key = f"@method:{name}"
        if cache_key in already:
            continue
        try:
            flag(name)
            flagged_count += 1
        except Exception:
            pass
        already.add(cache_key)
    return flagged_count


def flagged(obj: Any, *interfaces: str) -> Any:
    """Flag ``obj``'s methods then return ``obj`` (call-chain friendly).

    Useful for inline flagging of short-lived dispatches::

        config = sw_type_info.flagged(
            model.GetActiveConfiguration(), "IConfiguration"
        )
        name = config.GetName()

    If ``obj`` is ``None`` (e.g. SW returned Nothing), passes through
    unchanged.
    """
    if obj is not None:
        flag_methods(obj, *interfaces)
    return obj


# Cache of strict subclasses keyed by their makepy base class, so every
# ``early_bound(obj, "IFace2")`` reuses one generated subclass instead of
# minting a new type per call.
_strict_classes: dict[type, type] = {}


def _strict_subclass(base: type) -> type:
    """Return a subclass of makepy class ``base`` that raises on undeclared members.

    Declared methods and properties use DISPID ``InvokeTypes`` as usual. Any
    member not declared on ``base`` raises ``AttributeError`` naming the
    interface and member instead of falling back to late binding (Task #7).
    Bind the owning interface at the call site, e.g.
    ``early_bound(obj, "IEntity").Select2(...)``.
    """
    cached = _strict_classes.get(base)
    if cached is not None:
        return cached

    class _EarlyBoundStrict(base):  # type: ignore[valid-type, misc]
        def __getattr__(self, attr: str) -> Any:
            # Reject underscore/dunder probes (pickle, copy, getattr(obj, "_FlagAsMethod"))
            # without a COM round-trip so strict wrappers are not mistaken for CDispatch.
            if attr.startswith("_"):
                raise AttributeError(attr)
            # Declared property on this interface: let makepy resolve it.
            try:
                return base.__getattr__(self, attr)
            except AttributeError:
                pass
            # Off-interface member: raise instead of falling back to late binding.
            raise AttributeError(
                f"{base.__name__} does not declare {attr!r}. The dispatch may "
                f"expose it through another interface — bind that interface at the "
                f"call site (e.g. early_bound(obj, '<IOwningInterface>').{attr}"
                f"(...)); the late-binding fallback was removed in task #7."
            )

        def __setattr__(self, attr: str, value: Any) -> None:
            # Keep internal attrs on __dict__ instead of forwarding to COM.
            if attr.startswith("_"):
                self.__dict__[attr] = value
                return
            try:
                base.__setattr__(self, attr, value)
            except AttributeError:
                raise AttributeError(
                    f"{base.__name__} does not declare a settable {attr!r}. Rebind "
                    f"the call site to the owning interface; the late-binding "
                    f"fallback was removed in task #7."
                ) from None

    _EarlyBoundStrict.__name__ = f"{base.__name__}_EarlyBound"
    _EarlyBoundStrict.__qualname__ = _EarlyBoundStrict.__name__
    _strict_classes[base] = _EarlyBoundStrict
    return _EarlyBoundStrict


def _register_strict_classes(module: Any) -> None:
    """Re-register every CLSID in ``module.CLSIDToClassMap`` to its strict subclass.

    pywin32 consults ``CLSIDToClass`` whenever it wraps a typed COM return
    (such as ``OpenDoc6`` -> ``IModelDoc2`` or ``Extension`` ->
    ``IModelDocExtension``). Replacing plain makepy classes with
    :func:`_strict_subclass` makes typed returns fail with the same clear
    ``AttributeError`` on off-interface access and lets ``isinstance(obj, cls)``
    in :func:`early_bound` short-circuit cleanly.

    Side effect: process-global; any SolidWorks COM dispatch created in this
    process after loading the wrapper uses the strict subclass.
    """
    try:
        from win32com.client import CLSIDToClass
    except Exception:
        return
    mapping = getattr(module, "CLSIDToClassMap", None)
    if not mapping:
        return
    for clsid, cls in list(mapping.items()):
        if inspect.isclass(cls) and issubclass(cls, DispatchBaseClass):
            try:
                CLSIDToClass.RegisterCLSID(clsid, _strict_subclass(cls))
            except Exception:
                # Best-effort: a class that won't re-register just keeps its
                # plain wrapper; early_bound() still upgrades it on a cross-cast.
                pass


def early_bound(obj: Any, interface: str) -> Any:
    """Wrap a SolidWorks COM dispatch in its strict early-bound ``interface`` class.

    Invokes members by DISPID via ``InvokeTypes``, which avoids per-name
    ``GetIDsOfNames`` round-trips (~155 ms/object) and reaches methods missing
    from SolidWorks's name table (e.g. ``GetMotionStudyManager``, which raises
    ``-2147352573 Member not found`` under late binding). Constructed from the
    raw ``_oleobj_`` (passing ``CDispatch`` directly breaks ``InvokeTypes``).

    Returns ``obj`` unchanged if the wrapper is unavailable or ``obj`` has no
    ``_oleobj_`` (mock/test double). Raises ``ValueError`` for an unknown
    interface name and ``RuntimeError`` if wrapping ``_oleobj_`` fails.
    """
    _ensure_loaded()
    if obj is None or _wrapper_module is None:
        return obj
    cls = _interface_class(interface)
    if cls is None:
        # Wrapper is loaded, but the interface is missing from it and all aux
        # typelibs; raise immediately instead of returning an unwrapped dispatch.
        raise ValueError(
            f"early_bound: interface {interface!r} is not defined in the loaded "
            f"SolidWorks wrapper ({getattr(_wrapper_module, '__name__', '?')}) "
            f"or any auxiliary typelib ({', '.join(sorted(_AUX_TYPELIBS))}). "
            "Check the interface name against the type library, or regenerate the "
            "checked-in wrapper after a SolidWorks version upgrade."
        )
    oleobj = getattr(obj, "_oleobj_", None)
    if oleobj is None:
        # Not a real COM dispatch (a mock/test double); nothing to wrap.
        return obj
    if isinstance(obj, cls):
        return obj
    try:
        return _strict_subclass(cls)(oleobj)
    except Exception as exc:
        raise RuntimeError(
            f"early_bound: failed to construct {interface!r} from "
            f"{type(obj).__name__} using the loaded SolidWorks wrapper "
            f"({getattr(_wrapper_module, '__name__', '?')})"
        ) from exc


def is_early_bound(obj: Any, interface: str) -> bool:
    """Return whether ``obj`` already uses the generated interface wrapper."""
    _ensure_loaded()
    if obj is None or _wrapper_module is None:
        return False
    cls = _interface_class(interface)
    return bool(cls is not None and isinstance(obj, cls))


# swSketchSegments_e value -> derived ISketch* interface declaring point accessors
# (GetStartPoint2, GetEndPoint2, GetCenterPoint2, ...). swSketchTEXT (4) and
# swSketchPARABOLA (5) have none and stay on ISketchSegment.
_SKETCH_SEGMENT_INTERFACE: dict[int, str] = {
    0: "ISketchLine",  # swSketchLINE
    1: "ISketchArc",  # swSketchARC (also full circles)
    2: "ISketchEllipse",  # swSketchELLIPSE
    3: "ISketchSpline",  # swSketchSPLINE
}


def concrete_sketch_segment(obj: Any) -> Any:
    """Re-bind a sketch segment from ``ISketchSegment`` to its derived interface.

    makepy returns ``CreateLine``/``CreateArc``/... results as base
    ``ISketchSegment``, which lacks point accessors (``GetStartPoint2``,
    ``GetCenterPoint2``, ...). Reads ``GetType()`` (``swSketchSegments_e``) and
    re-binds to ``ISketchLine``/``ISketchArc``/``ISketchEllipse``/``ISketchSpline``;
    ``swSketchTEXT`` and ``swSketchPARABOLA`` stay on ``ISketchSegment``.
    Non-segment dispatches or sessions without the wrapper pass through unchanged.
    """
    segment = early_bound(obj, "ISketchSegment")
    if not is_early_bound(segment, "ISketchSegment"):
        return obj  # wrapper module not loaded (mock/degraded); leave untouched
    seg_type = int(segment.GetType())
    interface = _SKETCH_SEGMENT_INTERFACE.get(seg_type)
    return early_bound(obj, interface) if interface else segment


# swDocumentTypes_e value -> concrete document interface declaring doc-type-specific
# members (FeatureByName, GetComponents, GetFirstView, ...) absent from IModelDoc2.
_DOCUMENT_INTERFACE: dict[int, str] = {
    1: "IPartDoc",  # swDocPART
    2: "IAssemblyDoc",  # swDocASSEMBLY
    3: "IDrawingDoc",  # swDocDRAWING
}


def early_bound_doc(obj: Any) -> Any:
    """Re-bind a document dispatch from ``IModelDoc2`` to its concrete interface.

    ``IModelDoc2`` omits doc-type-specific members (``FeatureByName``,
    ``GetComponents``, ``GetFirstView``, ...). Reads ``GetType()``
    (``swDocumentTypes_e``) and re-binds to ``IPartDoc``, ``IAssemblyDoc``, or
    ``IDrawingDoc``. Passes through unchanged when the wrapper is unavailable or
    the document type is unknown.
    """
    model = early_bound(obj, "IModelDoc2")
    if not is_early_bound(model, "IModelDoc2"):
        return obj  # wrapper module not loaded (mock/degraded); leave untouched
    interface = _DOCUMENT_INTERFACE.get(int(model.GetType()))
    return early_bound(obj, interface) if interface else model


def early_bound_or_flag(obj: Any, interface: str, *method_names: str) -> Any:
    """Use the generated interface, or selectively flag exact fallback methods."""
    typed = early_bound(obj, interface)
    if typed is obj and not is_early_bound(obj, interface):
        flag_method_names(obj, *method_names)
    return typed


def flag_doc(obj: Any, doc_type: int) -> int:
    """Flag methods for a SolidWorks document dispatch given its type.

    Convenience wrapper around ``flag_methods`` that looks up the correct
    interface list for the document type.

    Args:
        obj: ``CDispatch`` wrapping the document.
        doc_type: Value returned by ``swDoc.GetType()`` (1=Part, 2=Assembly,
            3=Drawing).

    Returns:
        Number of methods flagged.
    """
    interfaces = DOC_TYPE_TO_INTERFACES.get(doc_type, ("IModelDoc2",))
    return flag_methods(obj, *interfaces)


def invalidate_flag_cache(obj: Any | None = None) -> None:
    """Forget that ``obj`` has been flagged, or clear the cache entirely.

    Address reuse by a *different* object is detected automatically (the
    cache stores a weakref and verifies identity), so this is only needed
    when the same live dispatch must be re-flagged (e.g. after its gen_py
    wrapper state was rebuilt).
    """
    if obj is None:
        _flag_cache.clear()
    else:
        _flag_cache.pop(id(obj), None)
