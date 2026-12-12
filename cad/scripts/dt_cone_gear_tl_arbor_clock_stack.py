r"""The whole keyway-to-tooth clock of each keyed cone gear cut on MHA-DT-03-TL-05.

error_budget.yaml ``cone_flat_clock`` holds each keyed cone gear's keyway on
its phase-0 tooth at the angle the gear sheets' note 1 prints, 1.55 deg (owner
ruling 2026-12-12, Q6, #4354, superseding 2026-11-30 option B's 1.15 deg). The
kit sets that clock, so every term of it is summed here at its worst (owner,
2026-11-30):

- the blank turning on the key by half its keyway's side clearance
  (``arbor.KEY_CLOCK_PLAY_DEG``);
- the key's setting on item 1's witness flat: the flat's sweep and the key's
  centring in its cut-to-key keyseat
  (``kit.KEY_CLOCK_FROM_READING_DEG``);
- the first index's pin and hole error at the gear, the drilled plate
  MHA-DT-03-TL-01's worst (``index_plate.INDEX_ERROR_GEAR_DEG``), which bounds
  the head's stock plates too;
- the blank's centre floating in the seat's play: an offset c across the key
  moves the cut tooth against the keyway by c * (1/r_bore - 1/r_pitch), the
  play's share at the keyway taken in the first term;
- the cutter's centre plane off the head's axis by ``CUTTER_CENTRING`` (the
  gear travelers' touch-off, #3941), e / r_pitch at the tooth;
- the keyseat's centre plane off item 1's axis by ``KEYSEAT_CENTRING``: the
  CNC's Y zero is the midpoint of the shop's two-touch 3D-probe centre-find
  on the Ø.376 seat (the keyed arbor's traveler), its two touches agreeing
  within ``KEYSEAT_PROBE_AGREEMENT``, so the midpoint sits within half that,
  .0005, the indicator reading the shop works to (tolerance-policy.md;
  owner ruling 2026-11-30, option B); e / r_bore at the keyway. The witness
  flat, cut in the same setup, cannot see it.

A module of its own, imported by tests only: the index plate's spec stays off
the kit's build closure (Codjiflo round 1 on #3940).
"""

from __future__ import annotations

import math

import dt_cone_gear_spec as cone
import dt_cone_gear_tl_arbor_assembly_spec as kit
import dt_cone_gear_tl_index_plate_spec as index_plate
import dt_cone_gear_tl_keyed_arbor_spec as arbor

INCH = arbor.INCH
CUTTER_CENTRING = 0.0005 * INCH
KEYSEAT_PROBE_AGREEMENT = 0.001 * INCH
KEYSEAT_CENTRING = KEYSEAT_PROBE_AGREEMENT / 2.0
INDEX_CLOCK_DEG = max(index_plate.INDEX_ERROR_GEAR_DEG.values())
SEAT_FLOAT = arbor.SEAT_CLEARANCE_MM[1] / 2.0


def cone_clock_stack_deg(teeth: int) -> float:
    """One cut cone gear's keyway-to-tooth clock at its worst, degrees."""
    pitch_radius = teeth / cone.DIAMETRAL_PITCH * INCH / 2.0
    bore_radius = arbor.BORE_MIN_MM / 2.0
    return (
        arbor.KEY_CLOCK_PLAY_DEG
        + kit.KEY_CLOCK_FROM_READING_DEG
        + INDEX_CLOCK_DEG
        + math.degrees(SEAT_FLOAT * (1.0 / bore_radius - 1.0 / pitch_radius))
        + math.degrees(CUTTER_CENTRING / pitch_radius)
        + math.degrees(KEYSEAT_CENTRING / bore_radius)
    )


CONE_CLOCK_STACK_DEG: dict[int, float] = {
    teeth: cone_clock_stack_deg(teeth) for teeth in cone.KEYED_TEETH
}
if max(CONE_CLOCK_STACK_DEG.values()) > arbor.KEY_CLOCK_TOLERANCE_DEG:
    raise AssertionError("a cut cone gear's keyway clock stack exceeds its angle")
