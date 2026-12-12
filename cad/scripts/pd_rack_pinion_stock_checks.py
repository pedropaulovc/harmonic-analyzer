"""Toothspace-gauge inspection checks for the MHA-PD-06 150T reducer disc.

Check-only module (#1637): kept out of ``pd_rack_pinion_spec`` so geometry-only
consumers (shared vendor wires and disc screws) do not inherit
``paper_drive_stock_inspection`` in their cache-key closures.
"""

from __future__ import annotations

import pd_rack_pinion_spec as DISC
from paper_drive_stock_inspection import GaugeContact, toothspace_gauge_contact_mm


def tooth_space_gauge_contacts(actual_pin_dia_mm: float) -> tuple[GaugeContact, ...]:
    """Qualify actual certified pin contact over every accepted finite corner."""
    return tuple(
        toothspace_gauge_contact_mm(profile, actual_pin_dia_mm)
        for profile in DISC.manufactured_profiles()
    )


_GAUGE_CORNERS = tooth_space_gauge_contacts(DISC.TOOTH_SPACE_GAUGE_PIN_DIA_MM)
TOOTH_SPACE_GAUGE_ROOT_AIR_MIN_MM = min(contact.root_air_mm for contact in _GAUGE_CORNERS)
TOOTH_SPACE_GAUGE_TIP_AIR_MIN_MM = min(contact.tip_air_mm for contact in _GAUGE_CORNERS)
