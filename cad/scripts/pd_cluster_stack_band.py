"""The paper-drive disc cluster's length band and the stack its callouts name.

The cluster's end float is set at assembly by the MHA-PD-29 front nut
(owner ruling 2026-11-30, #3902, design F; it was shimmed, owner ruling
2026-11-01, #2124).  Every length that also sets the collar-to-disc or the
disc-to-platen air or keeps the hub off the sleeve's nose, the knob train's
three and the rear bushing's included, prints at ``FIT_LENGTH_BAND_IN``, and
each names the stack it serves at its callout (drawing-guidelines.md rule
4): ``STACK_NAME``.  ``transgear_cluster_fit`` owns the closed-form stack;
the specs that own the terms read the band here, so none of them imports
the stack.

Pure data; no SolidWorks.
"""

from __future__ import annotations

# +/-.001 in: the statistical collar and platen airs and the hub's recess
# need it.
FIT_LENGTH_BAND_IN = 0.0254
# The stack a tight band names (rule 4).
STACK_NAME = "DISC CLUSTER STACK"
