"""The round cutting arbor's cuts beside its tailstock centre, against the
live centre of record.

``cad/process/dt_cone_gear_tl_round_arbor/plan.toml`` turns the arbor with the
centre in a stub .30 beyond the thread's end, cut off at the end. The live
centre (fixtures.live-centre-mt3, read through ``_live_centre``) carries every
cut: the AR tool's passes and the threading bit's start at Z+.20, over the
stub tip, and the stub's cut-off is made at Z0. Each tool is read from its
point to its tailstock-side end, the centre's point seated in the centre
drill's mouth; a larger centre that fouls one fails here.
"""

from __future__ import annotations

import math
import tomllib

import _live_centre
import _process_plans
import export_features

STEM = "dt_cone_gear_tl_round_arbor"
P = tomllib.loads(_process_plans.plan_path(STEM).read_text(encoding="utf-8"))["parameters"]
FEATURES = export_features.requirement_manifest(STEM)["features"]
IN = 25.4
CLEAR = 0.03
# Each tool's body toward the tailstock past its point, and its trailing
# edge's rise, from the shop's records: the AR's 3/8 holder under a 60° TCMT
# (insert-tcmt-21-51-hfp), the 5/16 threading bit's 60° point on its middle
# (threading-bits-lms-6685), the P1 blade square.
AR_WIDTH_IN, AR_RISE_DEG = 3 / 8, 30.0
BIT_WIDTH_IN, BIT_RISE_DEG = 5 / 32, 60.0


def _clearance(point_from_z0_in: float, radius_in: float, width_in: float, rise_deg: float) -> float:
    """The room a tool leaves the live centre, its point given from Z0 (the
    thread's end plane), the stub's faced end at Z+centre_stub_in."""
    point = point_from_z0_in - P["centre_stub_in"]
    return _live_centre.load().tool_clearance_in(point, radius_in, width_in, rise_deg, P["centre_mouth_in"])


def _blank_min_radius() -> float:
    return FEATURES["step_thread"]["dia"][0] / IN / 2


def test_the_ar_passes_from_z_plus_20_clear_the_live_centre() -> None:
    """Ops 60-100 start every pass at Z+.20, over the stub tip; the thread
    blank, at its least Ø, is the smallest of them."""
    room = _clearance(P["turn_start_z_in"], _blank_min_radius(), AR_WIDTH_IN, AR_RISE_DEG)
    assert room >= CLEAR


def test_the_threads_passes_clear_the_live_centre() -> None:
    """Op 150: #8-32 single-pointed at 29° on the compound from Z+.20. At full
    depth the point runs depth × tan 29° nearer the chuck than the DRO and
    stands at the root."""
    depth = 0.61343 / 32
    point = P["turn_start_z_in"] - depth * math.tan(math.radians(29))
    room = _clearance(point, _blank_min_radius() - depth, BIT_WIDTH_IN, BIT_RISE_DEG)
    assert room >= CLEAR


def test_the_stubs_cut_off_clears_the_live_centre() -> None:
    """Op 190: the blade's chuck-side face at Z0 leaves the stub on a small
    core with the centre still in, the blade's width short of the stub's end."""
    assert _clearance(0.0, P["stub_core_dia_in"] / 2, P["blade_width_in"], 0.0) >= CLEAR
