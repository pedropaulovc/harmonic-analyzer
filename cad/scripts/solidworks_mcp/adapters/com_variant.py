"""COM VARIANT marshalling helpers for pywin32 SolidWorks calls.

Some SolidWorks arguments do not round-trip from plain Python values and need an
explicit VARIANT wrapper at the COM boundary.

There is no by-reference helper for ``[out]`` parameters: under makepy early
binding, ``[out]`` values come back in the return tuple
(``ret, errors, warnings = doc.Save3(opts, 0, 0)``), and passing a byref VARIANT
leaves it unwritten.

All helpers import ``pywin32`` lazily and fall back to plain Python values when
it is unavailable (e.g. Linux CI mock tests).
"""

from __future__ import annotations

from typing import Any


def null_dispatch() -> Any:
    """Return the null value for an optional ``IDispatch`` object-pointer param.

    Under makepy early binding (``InvokeTypes``), a typed ``VT_DISPATCH`` slot
    expects bare ``None`` (verified live on SW 2026: ``SelectByID2(..., None, 0)``
    returns ``True``). Passing ``VARIANT(VT_DISPATCH, None)`` raises
    ``TypeError: The Python instance can not be converted to a COM object``.
    Used for ``SelectByID2``'s ``Callout`` (see :func:`null_callout`) and
    ``IModelDocExtension::SaveAs2``'s ``ExportData``.
    """
    return None


def null_variant() -> Any:
    """Return the null value for an optional ``System.object`` (VT_VARIANT) param.

    Unlike :func:`null_dispatch` (for typed ``(9,x)`` ``VT_DISPATCH`` slots),
    this targets ``(12,x)`` ``VT_VARIANT`` parameters such as
    ``IEquationMgr::Add3``'s ``ConfigNames``, ``IFeature::SetSuppression2``'s
    ``Config_names``, and ``IMeasure::Calculate``'s ``Entities``. Bare ``None``
    marshals as ``VT_NULL`` and leaves the equation or suppression unset, so
    ``VARIANT(VT_DISPATCH, None)`` is required under both early and late binding.
    Falls back to ``None`` when pywin32 is unavailable.
    """
    try:
        import pythoncom
        from win32com.client import VARIANT

        return VARIANT(pythoncom.VT_DISPATCH, None)
    except Exception:
        return None


def null_callout() -> Any:
    """Return a null ``Callout`` argument for ``SelectByID2`` (see :func:`null_dispatch`)."""
    return null_dispatch()


def bstr_array(values: list[str]) -> Any:
    """Wrap ``values`` in a ``VT_ARRAY | VT_BSTR`` VARIANT for ``string[]`` params.

    Methods like ``IEquationMgr::Add3`` expect a ``System.object`` holding a
    string array. Under late binding a bare Python list unpacks into positional
    VARIANTs and fails with ``DISP_E_BADPARAMCOUNT``. Falls back to ``values``
    when pywin32 is unavailable.
    """
    try:
        import pythoncom
        from win32com.client import VARIANT

        return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BSTR, values)
    except Exception:
        return values


def double_array(values: list[float]) -> Any:
    """Wrap ``values`` in a ``VT_ARRAY | VT_R8`` VARIANT for ``double[]`` params.

    Methods like ``IMathUtility::CreateTransform`` expect a ``System.object``
    holding a double array. A bare Python list marshals as ``VT_ARRAY | VT_VARIANT``,
    which ``CreateTransform`` ignores by returning an identity transform, so
    ``IComponent2::SetTransformAndSolve3`` appears to succeed without moving the
    component. Falls back to a coerced float list when pywin32 is unavailable.
    """
    coerced = [float(v) for v in values]
    try:
        import pythoncom
        from win32com.client import VARIANT

        return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, coerced)
    except Exception:
        return coerced


def dispatch_array(values: list[Any]) -> Any:
    """Wrap ``values`` in a ``VT_ARRAY | VT_DISPATCH`` VARIANT for ``object[]`` params.

    Properties like ``IDistanceMateFeatureData::EntitiesToMate`` take an
    ``IDispatch`` array inside a ``System.object``; a bare Python list does not
    marshal as a SAFEARRAY under late binding. Falls back to ``list(values)``
    when pywin32 is unavailable.
    """
    try:
        import pythoncom
        from win32com.client import VARIANT

        return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, list(values))
    except Exception:
        return list(values)


def bool_array(values: list[bool]) -> Any:
    """Wrap ``values`` in a ``VT_ARRAY | VT_BOOL`` VARIANT for ``bool[]`` params.

    Properties like ``IBeltChainFeatureData::FlipSides`` reject a bare Python
    list because it marshals as ``VT_ARRAY | VT_VARIANT``. Falls back to a
    coerced bool list when pywin32 is unavailable.
    """
    coerced = [bool(v) for v in values]
    try:
        import pythoncom
        from win32com.client import VARIANT

        return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BOOL, coerced)
    except Exception:
        return coerced


def empty_double_array() -> Any:
    """Return an empty ``VT_ARRAY | VT_R8`` VARIANT for unused ``double[]`` params.

    Used for optional arrays such as ``Radii`` in ``IModelDoc2::FeatureFillet3``
    when the radius count is zero, where bare ``None`` marshals as ``VT_NULL``.
    Falls back to ``None`` when pywin32 is unavailable.
    """
    try:
        import pythoncom
        from win32com.client import VARIANT

        return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [])
    except Exception:
        return None
