"""Central-web half-thickness of the rocker-arm support casting (MHA-FR-05).

PURE DATA, no imports: shared by ``rocker_bracket_seat_layout`` (the bracket
hold-down seat stack) and ``fr_frame_assembly_sheet`` (the bench X locate from
the base end face to the +X web face, #849). Kept out of
``fr_rocker_arm_support_section_spec`` so a web edit does not re-key the base or
drive train, and out of ``rocker_bracket_seat_layout`` so
``draw_fr_frame_assembly`` does not pull channel and cylinder-gear specs into
its cache key.
"""

from __future__ import annotations

WEB = 6.35  # 12.70 (1/2 in) central web (owner Q13c)
WEB_PLACES = 2
