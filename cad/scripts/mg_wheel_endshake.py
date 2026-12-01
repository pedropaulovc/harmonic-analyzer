r"""The magnifying wheel's endshake on its axle: set at assembly with the nut,
by feeler (MHA-MG-00 DETAIL B).

PURE DATA. Apart from ``mg_wheel_group`` so the wheel axle's spec can derive
its thread band from the trial stack (``mg_wheel_axle_spec``) without importing
the group, which imports the axle.
"""

from __future__ import annotations

ENDSHAKE = 0.1016  # .004, modelled
ENDSHAKE_MIN = 0.0508  # .002
ENDSHAKE_MAX = 0.1524  # .006
