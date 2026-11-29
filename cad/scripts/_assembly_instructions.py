"""The name the sheets print for the release's assembly instructions.

The release ships them as ASSEMBLY.md (ha_assembly_package), a file name a
shop reader does not know; the sheets and the document's own title use this
name instead (owner, 2026-11-28). Pure constants: draw scripts and their
sheet-text modules import this, never ha_assembly_package, which reads shop
TOML and stays out of every COM closure.
"""

from __future__ import annotations

# As the sheets print it (upper case).
PRINTED_NAME = "ASSEMBLY INSTRUCTIONS"
# The document's own title, the same words.
TITLE = "Assembly instructions"
