"""Parts an assembly's fit-up stacks as required but its model does not place.

PURE DATA.  Each part is its own modelled part and drawing package; the
assembly drawing lists it as its own BOM row with an as-required quantity
instead of a modelled instance count, and it belongs to the machine through
that assembly (test_part_coverage, hardware_schedule.used_in).

Owner ruling 2026-12-08 (Pedro; Q: pivot relief and shims; M3): MHA-DT-VN-73,
the cone pivot shims, is its own modelled part; MHA-DT-00's BOM lists it AS
REQ'D and its model does not place it (at the model's nominal the stack is
zero and MHA-DT-20 swings free on the bare MHA-DT-VN-52 head).
"""

from __future__ import annotations

# Assembly build stem -> dashed part stems.
AS_REQUIRED: dict[str, tuple[str, ...]] = {
    "dt_drive_train": ("dt-vn-cone-pivot-shim",),
}
