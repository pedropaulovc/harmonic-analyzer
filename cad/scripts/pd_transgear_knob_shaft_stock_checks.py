"""Toothspace-gauge inspection checks for the MHA-PD-08 15T knob shaft.

Check-only module (#1637): kept out of ``pd_transgear_knob_shaft_spec`` so
geometry-only consumers do not inherit ``paper_drive_stock_inspection`` in
their cache-key closures.
"""

from __future__ import annotations

import math

import pd_transgear_knob_shaft_spec as SHAFT
from paper_drive_stock_inspection import GaugeContact, toothspace_gauge_contact_mm


def tooth_space_gauge_contacts(actual_pin_dia_mm: float) -> tuple[GaugeContact, ...]:
    """Qualify the actual certified pin against every accepted finite corner."""
    return tuple(
        toothspace_gauge_contact_mm(profile, actual_pin_dia_mm)
        for profile in SHAFT.manufactured_profiles()
    )


_GAUGE_CORNERS = tooth_space_gauge_contacts(SHAFT.TOOTH_SPACE_GAUGE_PIN_DIA_MM)
TOOTH_SPACE_GAUGE_ROOT_AIR_MIN_MM = min(c.root_air_mm for c in _GAUGE_CORNERS)
TOOTH_SPACE_GAUGE_TIP_AIR_MIN_MM = min(c.tip_air_mm for c in _GAUGE_CORNERS)

_GAUGE_CONTACT = toothspace_gauge_contact_mm(
    SHAFT.STOCK_PROFILE, SHAFT.TOOTH_SPACE_GAUGE_PIN_DIA_MM
)
_GAUGE_COS = math.cos(math.pi / SHAFT.TEETH)
_GAUGE_SIN = math.sin(math.pi / SHAFT.TEETH)
_GAUGE_X, _GAUGE_Y = _GAUGE_CONTACT.flank_point_mm
TOOTH_SPACE_CALLOUT_POINT_MM = (
    _GAUGE_COS * _GAUGE_X - _GAUGE_SIN * _GAUGE_Y,
    _GAUGE_SIN * _GAUGE_X + _GAUGE_COS * _GAUGE_Y,
    0.0,
)
