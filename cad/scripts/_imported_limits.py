"""Read back the swTolLIMIT pairs a part authored on its model dimensions.

The drawing-side mirror of ``_limit_tolerance.set_limits``: an imported
dimension must keep the LIMIT type, both limits and the tolerance places the
part wrote, or the sheet would print the template's two-place default (or the
nominal) instead of the authored range. Kept apart from ``_limit_tolerance``
so the part recipes that author limits do not carry this drawing check in
their cache keys.
"""

from __future__ import annotations

import math
from typing import Any, Iterable

from solidworks_mcp.adapters import sw_type_info as _sw_type_info
from solidworks_mcp.adapters.solidworks.drawing import dimension_name

import _telemetry
from _com import _early_bound

SW_TOL_LIMIT = 3  # swTolType_e.swTolLIMIT


@_telemetry.traced("drawing.imported_limits")
def assert_imported_limits(
    adapter: Any,
    annotations: Iterable[Any],
    limits: dict[str, tuple[float, float]],
    places: dict[str, int],
) -> None:
    """Fail unless each named imported dimension prints its ``(minimum,
    maximum)`` mm LIMIT pair at ``places[name]`` tolerance decimals; an
    unmatched name is an error."""
    remaining = dict(limits)
    for annotation in annotations:
        annotation = _sw_type_info.early_bound_or_flag(
            annotation, "IAnnotation", "GetSpecificAnnotation"
        )
        name = dimension_name(adapter, annotation)
        wanted = remaining.pop(name, None)
        if wanted is None:
            continue
        display = _early_bound(
            adapter._attempt(lambda a=annotation: a.GetSpecificAnnotation()),
            "IDisplayDimension",
        )
        dimension = _early_bound(display.GetDimension2(0), "IDimension")
        tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
        value = float(dimension.SystemValue)
        read = (
            value + float(tolerance.GetMinValue()),
            value + float(tolerance.GetMaxValue()),
        )
        tol_places = int(display.GetPrimaryTolPrecision2())
        if (
            int(tolerance.Type) != SW_TOL_LIMIT
            or not all(
                math.isclose(got, want / 1000.0, abs_tol=1e-9)
                for got, want in zip(read, wanted, strict=True)
            )
            or tol_places != places[name]
        ):
            raise RuntimeError(
                f"{name} lost its part's LIMIT {wanted} mm: type {int(tolerance.Type)}, "
                f"{read!r} m, tolerance places {tol_places} (want {places[name]})"
            )
        _telemetry.success(f"{name}: LIMIT {wanted} mm at {tol_places} places")
    if remaining:
        raise RuntimeError(f"part-authored LIMIT never reached the sheet: {sorted(remaining)}")
