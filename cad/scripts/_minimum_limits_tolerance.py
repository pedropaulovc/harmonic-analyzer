"""A model dimension cut at its printed minimum, printed as its two limits.

``swTolLIMIT`` prints the upper limit over the lower and no nominal.  Where
the model sits at the lower limit (a chamfer cut to its least leg, its upper
limit the title block's cap: ruling Q10, auto-selected after timeout
2026-12-01, owner may reverse; delegated ruling 2026-12-01, no precedent,
owner review #2144), the lower deviation is zero and the upper is
the band's width; ``_limit_tolerance.set_limits`` keeps its nominal strictly
inside the limits, so it cannot carry this case without moving the model.
The two limits print at the caller's places.  Separate (as
``_single_limit_tolerance``) to limit cache blast radius: only the recipes
that call it carry it in their closure.
"""

from __future__ import annotations

import math
from typing import Any

import _telemetry
from _com import _early_bound
from _drawing_precision import _named_dimension
from _drawing_tolerances import _set_tolerance_precision
from _limit_tolerance import SW_TOL_LIMIT


@_telemetry.traced("dim.limits_at_minimum", label_param="dimension_name")
def set_limits_at_minimum(
    adapter: Any,
    feature_name: str,
    dimension_name: str,
    *,
    limits: tuple[float, float],
    places: int,
    display_unit: str,
) -> None:
    """Print ``dimension_name@feature_name``, modelled at its minimum, as the
    ``(minimum, maximum)`` mm limits at ``places`` decimals of ``display_unit``.

    Fails loud when the model's nominal is not the minimum, when the limits
    are not increasing, when SolidWorks rejects the deviations, when
    ``places`` would round a printed limit, or when the type, the deviations
    or the precision do not read back.
    """
    label = f"{dimension_name}@{feature_name}"
    minimum, maximum = limits
    if not minimum < maximum:
        raise ValueError(f"{label}: limits {minimum:g}-{maximum:g} are not increasing")
    display, dimension = _named_dimension(adapter, feature_name, dimension_name)
    value = float(dimension.SystemValue) * 1000.0
    if not math.isclose(value, minimum, abs_tol=1e-6):
        raise RuntimeError(f"{label}: nominal {value:.7f} is not the minimum {minimum:g}")
    upper = maximum - minimum
    tolerance = _early_bound(dimension.Tolerance, "IDimensionTolerance")
    tolerance.Type = SW_TOL_LIMIT
    if not tolerance.SetValues(0.0, upper / 1000.0):
        raise RuntimeError(f"{label}: SetValues rejected 0/{upper:+g} mm")
    if (
        int(tolerance.Type) != SW_TOL_LIMIT
        or not math.isclose(float(tolerance.GetMinValue()), 0.0, abs_tol=1e-12)
        or not math.isclose(float(tolerance.GetMaxValue()), upper / 1000.0, abs_tol=1e-12)
    ):
        raise RuntimeError(f"{label}: LIMIT tolerance readback changed")
    # The limits, not the deviations from the nominal, are what prints.
    _set_tolerance_precision(
        display, limits, display_unit=display_unit, label=label, places=places
    )
    _telemetry.success(f"{label}: limits {minimum:g}-{maximum:g} mm at {places} places")
