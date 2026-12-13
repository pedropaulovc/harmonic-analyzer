"""Sheet text for the MHA-DT-VN-61 cone pivot post mount screw.

``dt_vn_post_mount_screw_spec`` feeds ``build_dt_vn_post_mount_screw`` and
``dt_drive_train_acceptance_assembly_sheet``, so words printed only on this
drawing live here: editing them re-keys only ``drawing:dt_vn_post_mount_screw``
(and seat-free ``package:manifest:dt_vn_post_mount_screw``).
"""

from __future__ import annotations

from _msc_40923906 import SUPPLIER_THREAD
from dt_vn_post_mount_screw_spec import (
    CUT_TO_FIT_SHORT_PLACES,
    MANUFACTURING_NOTES,
    MM_PER_IN,
    POST_MOUNT_ENGAGEMENT_PRINTED,
    POST_SCREW_CUT_TO_FIT_SHORT,
    STOCK_LENGTH_MM,
    inch_text,
)

# Owning assembly and head-seating mating stack (MHA-DT-05 counterbore floor on
# MHA-DT-20 tapped platform) that define the cut-to-fit length at assembly.
OWNING_ASSEMBLY_NUMBER = "MHA-DT-00"
POST_NUMBER = "MHA-DT-05"
PLATFORM_NUMBER = "MHA-DT-20"

# Acceptance text does not fit between the extension lines, so the CutLength
# callout points to note 1 (cut-to-fit at assembly, acceptance band against
# mate, and floored minimum engagement).
CUT_LENGTH_NOTE_NUMBER = 1
CUT_LENGTH_CALLOUT = f"SEE NOTE {CUT_LENGTH_NOTE_NUMBER}"
CUT_LENGTH_NOTE = (
    f"{CUT_LENGTH_NOTE_NUMBER}. CUT TO LENGTH AT {OWNING_ASSEMBLY_NUMBER} ASSEMBLY "
    f"({POST_NUMBER} ON {PLATFORM_NUMBER}):\n"
    f"    END FLUSH TO {inch_text(POST_SCREW_CUT_TO_FIT_SHORT, CUT_TO_FIT_SHORT_PLACES)} "
    f"SHORT OF {PLATFORM_NUMBER} UNDERSIDE.\n"
    f"    ENGAGEMENT {POST_MOUNT_ENGAGEMENT_PRINTED:.2f}D MIN."
)

# Purchased screw nominal US customary thread designation (D and pitch, class
# from the title block) and as-supplied stock length as REF, printed in the
# lower-left purchased-part block so D in Note 1 and the thread to deburr are
# stated on the sheet.
_STOCK_LENGTH_IN = STOCK_LENGTH_MM / MM_PER_IN
if abs(_STOCK_LENGTH_IN - round(_STOCK_LENGTH_IN)) > 1e-9:
    raise ValueError(
        f"supplied stock length {_STOCK_LENGTH_IN!r} in is not a whole inch"
    )
SUPPLIED_STOCK_NOTE = (
    f"{SUPPLIER_THREAD} X {round(_STOCK_LENGTH_IN)} IN AS SUPPLIED (REF)"
)

# The sheet's notes, as printed (export_features reads them): note 1, then
# the "Manufacturing Notes" property's reference note.
DRAWING_NOTES = "\n".join((CUT_LENGTH_NOTE, MANUFACTURING_NOTES))
