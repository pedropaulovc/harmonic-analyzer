r"""Stock cone tip block hold-down screw (McMaster 91251A108) nominals.

PURE DATA, no SolidWorks/COM calls and no ``build_*`` module in its import
closure: the thread, shank and head dims the drive-train assembly reads to
prove MHA-DT-VN-60 is the screw the tip block and platform were sized for. The
vendor dims are ``DIMS`` in ``_mcmaster_91251a108.py``
(SolidWorks-free at import). Consumers read them here, not from
``build_dt_vn_cone_tip_block_screw``, whose stock build recipe would otherwise ride
their cache keys (#880).
"""

from __future__ import annotations

from _mcmaster_91251a108 import DIMS

THREAD = "#4-40"
SHANK_DIA = DIMS.major_dia
# The thinnest shank a float takes (owner ruling 2026-11-29 (Pedro): screw
# floats take the thread class's minimum major, not the nominal): 91251A108
# is a class 3A socket head screw, #4-40 UNC-3A major .1120/.1069 (ASME B1.1).
SHANK_DIA_MIN = 0.1069 * 25.4
SHANK_LEN = DIMS.length
HEAD_DIA = DIMS.head_dia
HEAD_H = DIMS.head_h
