"""The pen assembly's layout and tolerance stacks, checked offline.

These guards ran at import of ``build_pn_pen_assembly.py``, so a COM leaf on the farm
paid for them before SolidWorks opened.  They are pure functions of the
spec modules and the builder's own placement constants, so they run here
under ``check:recipe`` instead.  Each stack reads the values the builder
places from.
"""

from __future__ import annotations

import pytest

import build_pn_pen_assembly
import math
import mg_wheel_bar_geom
import pn_pen_assembly_spec as spec
import pn_pen_carriage_geom
import pn_pen_hanger_spec
import sh_vn_fillister_screw_90280a108_spec
import sh_vn_music_wire_pen_geom


def _assembly_identity(pen) -> None:
    assert pen.ASM_NAME == spec.ASM_NAME, (pen.ASM_NAME, spec.ASM_NAME)


def _hanger_guides(pen) -> None:
    assert (
        pn_pen_carriage_geom.ROD_SQUARE_TOP_Y[0]
        >= pn_pen_hanger_spec.GUIDE_SPAN_Y[1] + pn_pen_hanger_spec.GUIDE_ENGAGE_MARGIN
    ), "pen-rod square leaves the upper U guide at the bottom of travel"
    assert (
        pn_pen_carriage_geom.CARRIAGE_TOP_Y[1]
        <= pn_pen_hanger_spec.GUIDE_SPAN_Y[0] - pn_pen_hanger_spec.GUIDE_ENGAGE_MARGIN
    ), "pen carriage reaches the lower U guide at the top of travel"


def _amplification_wire(pen) -> None:
    # The run's top rides the rim groove's tangent at the wheel-axis height; it hangs
    # plumb onto the stud's eye head, which stays below the rim at the top of travel.
    assert math.isclose(
        pen.PEN_WIRE_BOTTOM[1] + sh_vn_music_wire_pen_geom.WIRE_LEN,
        pen.WHEEL_BAR_Y,
        abs_tol=1e-9,
    ), "pen-wire top drifted from the wheel-axis tangent height"
    _RIM_LOW_Y_AT_WIRE = pen.WHEEL_BAR_Y - math.sqrt(
        pen._RIM_R**2 - (pen.WHEEL_X - pen.PEN_WIRE_BOTTOM[0]) ** 2
    )
    assert pn_pen_carriage_geom.STUD_HEAD_TOP_Y[1] <= _RIM_LOW_Y_AT_WIRE - 2.0, (
        "adjuster stud eye reaches the magnifying-wheel rim at the top of travel"
    )


def _hanger_fasteners(pen) -> None:
    import mg_wheel_bar_spec
    import pn_pen_hanger_pin_geometry as pin_geom

    assert len(pen.HANGER_SCREW_POSITIONS) == 2
    for pos, bar_x in zip(
        pen.HANGER_SCREW_POSITIONS,
        mg_wheel_bar_geom.HANGER_SCREW_MACHINE_X,
        strict=True,
    ):
        assert math.isclose(pos[0], bar_x, abs_tol=1e-9)
        assert math.isclose(pos[1], pen.WHEEL_BAR_Y, abs_tol=1e-9)
    assert len(pen.HANGER_PIN_POSITIONS) == 2
    for pos, drop in zip(
        pen.HANGER_PIN_POSITIONS, mg_wheel_bar_geom.HANGER_PIN_DROPS, strict=True
    ):
        assert math.isclose(pos[0], mg_wheel_bar_geom.HANGER_PIN_MACHINE_X, abs_tol=1e-9)
        assert math.isclose(
            pos[1], pen.HANGER_POS[1] - drop, abs_tol=1e-9
        )
    # Worst-case clearances charging strap stock (+/-.003), bar depth (+/-.005),
    # and pin/embed (.XX +/-.01) bands:
    head_to_rim_min = (
        pen.HANGER_HEAD_TO_RIM_Z - pn_pen_hanger_spec.STRAP_T_STOCK_BAND[0]
    )
    assert head_to_rim_min > 0.0, (
        "fillister screw heads reach the magnifying-wheel rim at thickest strap"
    )
    screw_back_recess_min = mg_wheel_bar_spec.BAR_DEPTH_MIN - (
        sh_vn_fillister_screw_90280a108_spec.SHANK_LEN
        - pn_pen_hanger_spec.STRAP_T_STOCK_RANGE[0]
    )
    assert screw_back_recess_min > 0.0, (
        "fillister screw tips protrude past the wheel bar back at thinnest stack"
    )
    pin_protrusion_max = (
        (pin_geom.PIN_LEN + pin_geom.PIN_LEN_BAND)
        - (pin_geom.BAR_EMBED_DEPTH - pin_geom.BAR_EMBED_BAND)
        - pn_pen_hanger_spec.STRAP_T_STOCK_RANGE[0]
    )
    assert pin_protrusion_max < sh_vn_fillister_screw_90280a108_spec.HEAD_H, (
        "alignment pins protrude past the adjacent fillister screw heads"
    )
    assert (
        pn_pen_hanger_spec.HANGER_THREAD_ENGAGEMENT_MIN
        >= 1.5 * sh_vn_fillister_screw_90280a108_spec.SHANK_DIA
    )


STACKS = (
    _assembly_identity,
    _hanger_guides,
    _amplification_wire,
    _hanger_fasteners,
)


@pytest.mark.parametrize("stack", STACKS, ids=lambda stack: stack.__name__.lstrip("_"))
def test_stack_closes(stack) -> None:
    stack(build_pn_pen_assembly)
