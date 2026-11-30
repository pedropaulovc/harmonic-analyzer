"""Class 2A external-thread major-diameter minimums (ASME B1.1), by thread.

``_hole_spec.THREAD_MAJOR_MM`` holds the basic major, the size the CAD
models. A bought screw's crests may be cut as small as its class's minimum
major, and a shank that small floats farthest in its clearance hole. A
check that pushes a screw head its full float toward a counterbore or pocket
wall takes the float from this minimum, not from the basic major (owner
ruling 2026-11-29 (Pedro), counterbore floors with the screw head pushed to
the wall). A check that needs the float's least size (a screw that must
find its hole, a slot that must take up a stack) keeps the basic major,
which is never under the class's largest.

The table lives apart from ``_hole_spec`` because that module's bytes key
nearly every part's native build; only the head-float checks read this one.
Values: ASME B1.1, external threads class 2A, major diameter MIN (inch),
the same row the repo's existing per-screw minimums quote
(``pd_vn_guide_lock_screw_spec.SCREW_MAJOR_MIN`` .1061 for #4-40,
``pd_vn_transgear_arm_plate_screw_spec.THREAD_MAJOR_MIN`` .1571 for #8-32).
"""

from __future__ import annotations

from _hole_spec import THREAD_MAJOR_MM

_MM_PER_IN = 25.4

THREAD_MAJOR_MIN_2A_MM = {
    "#0-80": 0.0563 * _MM_PER_IN,
    "#2-56": 0.0813 * _MM_PER_IN,
    "#4-40": 0.1061 * _MM_PER_IN,
    "#8-32": 0.1571 * _MM_PER_IN,
    "1/4-20": 0.2408 * _MM_PER_IN,
}
for _thread, _major_min in THREAD_MAJOR_MIN_2A_MM.items():
    if not 0.0 < _major_min < THREAD_MAJOR_MM[_thread]:
        raise AssertionError(f"{_thread}: the 2A minimum major is not under the basic major")


def shank_float_max_mm(hole_dia_max_mm: float, thread: str) -> float:
    """The farthest a class 2A screw's axis can stand off the axis of a
    clearance hole ``hole_dia_max_mm`` across at its largest: the shank at
    its minimum major against one side."""
    return (hole_dia_max_mm - THREAD_MAJOR_MIN_2A_MM[thread]) / 2.0
