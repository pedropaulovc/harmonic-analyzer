"""Create the purchased reference drawing for the frame tube cap."""

from __future__ import annotations

import argparse
import sys
from typing import Any

import _telemetry
import fr_vn_tube_frame_cap_spec as cap_spec
from _session import run_build
from _drawing_registry import DRAWINGS_BY_NAME
from _part_properties import part_drawing_unit
from _purchased_fastener_drawing import build_purchased_fastener_drawing
from _machinist_review_mode import MachinistReviewMode

MACHINIST_REVIEW = MachinistReviewMode.ENFORCE


SPEC = DRAWINGS_BY_NAME["fr_vn_tube_frame_cap"]
# The footer's ITEM row: McMaster-Carr's catalogue designation in plain text
# ("Metal Round Cap for 1\" OD, Steel", PO 1103PCAMPOS line 35), with the tube
# it caps named by drawing number (rule 4: FOR names its mate).
ITEM = "METAL ROUND CAP FOR MHA-FR-03 1 IN OD TUBE (23/32 INSIDE HT)"


def _inch(value_mm: float) -> str:
    text = f"{value_mm / 25.4:.3f}"
    return text[1:] if text.startswith("0.") else text


# Harvested supplier envelope in inches, parenthesized as REF.
SUPPLIER_DATA = (
    f"WALL ({_inch(cap_spec.WALL_THICKNESS)}), "
    f"BODY OD (Ø{_inch(cap_spec.OUTER_DIAMETER)}), "
    f"FLARED SKIRT OD (Ø{_inch(cap_spec.MAX_OUTER_DIAMETER)}).",
    f"OVERALL HT ({_inch(cap_spec.TOTAL_HEIGHT)}), "
    f"FLARED MOUTH ID (Ø{_inch(cap_spec.MOUTH_INNER_DIAMETER)}).",
)


def build(adapter: Any) -> dict[str, str]:
    return build_purchased_fastener_drawing(
        adapter,
        SPEC,
        item=ITEM,
        supplier_data=SUPPLIER_DATA,
        unit=part_drawing_unit("fr-vn-tube-frame-cap"),
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=[SPEC.artifact_stem])
    return parser.parse_args()


if __name__ == "__main__":
    _parse_args()
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))
