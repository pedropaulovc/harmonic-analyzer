r"""Sheet 2 of MHA-DT-05: the built-up post's items, bond note and wall note.

Drawing-only text (the part build never imports it, so a wording change
re-runs only the drawing and its manifest).  Owner ruling 2026-12-02 (Pedro,
Q32 C): the post is built up from a turned body (item 1), a crank sleeve
(item 2) bonded through a cross-bore in its head and two pad plugs (item 3)
bonded in blind sockets; the sizes are ``dt_cone_pivot_post_pieces``'.

Sheet 1 numbers its fit notes 1 to 3, so sheet 2's continues at 4 (rule 7:
a flag reads the same as a note on its sheet).  Note 4 is the bonded fit
(rule 4 form 2: each piece is made to its hole, the clearance is the
requirement; rule 23: grade, clearance, degrease, compound on the piece and
not the blind seat, cure before the first cut, and the bench acceptance);
it is also the explicit built-up statement the feature manifest's
``construction`` reads (``export_features._construction``).  Its cure
before any cut orders the bores, faces and mounting holes after the bond
(they run through the joints) without a method note.
"""

from __future__ import annotations

from dt_cone_gear_shaft_spec import inch_text
import dt_cone_pivot_post_pieces as pieces

BOND_NOTE_NUMBER = 4

_CLEARANCE = (
    f"{inch_text(pieces.BOND_CLEARANCE[0], 4)}-{inch_text(pieces.BOND_CLEARANCE[1], 3)}"
)
BUILT_UP_PERMISSION_NOTE = "\n".join(
    (
        f"{BOND_NOTE_NUMBER}. ITEMS 2 AND 3: TURNED TO THEIR HOLES, CLEARANCE {_CLEARANCE}; DEGREASE;",
        f"   {pieces.BOND_COMPOUND} ON ITEMS 2 AND 3, NOT THE HOLES; ITEMS 3 ON THEIR FLOORS;",
        f"   CURE {pieces.BOND_CURE_HOURS} H BEFORE ANY CUT. NO ITEM THEN TURNS OR SLIDES BY HAND.",
    )
)
DRAWING_NOTES = BUILT_UP_PERMISSION_NOTE

# The roof of head over the crank sleeve, stated where it is (rule 20; owner
# ruling 2026-12-02, Q43a (i)).
ROOF_WALL_NOTE = pieces.ROOF_WALL_NOTE

# The item table: each piece as it is made, before the bond (rule 26: a
# location may be a table row).  Item 1's outside is sheet 1's; its holes
# take their title-block grades and name the item each is made for (rule 3:
# a three-place size states its function).  Items 2 and 3 print their
# diameters REF: each is made to its hole (note 4).  The socket corners and
# the plug's seated-end chamfer let each plug land on its floor
# (``dt_cone_pivot_post_pieces.PLUG_SEAT_CHAMFER``).
ITEM_TABLE_TITLE = "ITEMS, AS MADE BEFORE BONDING"
ITEM_TABLE_HEADER = ("ITEM", "QTY", "PIECE")
ITEM_TABLE_ROWS = (
    ("1", "1", "BODY, TURNED TO THE SHEET 1 OUTSIDE;"),
    (
        "",
        "",
        f"CROSS-BORE Ø{inch_text(pieces.CROSS_BORE_DIA, pieces.CROSS_BORE_PLACES)} THRU ON CRANK AXIS FOR ITEM 2;",
    ),
    (
        "",
        "",
        f"2X SOCKET Ø{inch_text(pieces.SOCKET_DIA, pieces.SOCKET_PLACES)} ON CONE BORE AXIS FOR ITEMS 3;",
    ),
    (
        "",
        "",
        f"FLAT FLOOR {inch_text(pieces.SOCKET_FLOOR, pieces.SOCKET_FLOOR_PLACES)} FROM POST AXIS,"
        f" CORNERS R{inch_text(pieces.SOCKET_FLOOR_CORNER_R_MAX, 3)} MAX",
    ),
    (
        "2",
        "1",
        f"CRANK SLEEVE, SOLID Ø{inch_text(pieces.SLEEVE_DIA_REF, 2)} REF X "
        f"{inch_text(pieces.SLEEVE_LENGTH, pieces.SLEEVE_LENGTH_PLACES)}, NOTE {BOND_NOTE_NUMBER}",
    ),
    (
        "3",
        str(pieces.PLUG_COUNT),
        f"PAD PLUG, SOLID Ø{inch_text(pieces.PLUG_DIA_REF, 2)} REF X "
        f"{inch_text(pieces.PLUG_LENGTH, pieces.PLUG_LENGTH_PLACES)}, NOTE {BOND_NOTE_NUMBER};",
    ),
    (
        "",
        "",
        f"{inch_text(pieces.PLUG_SEAT_CHAMFER, pieces.PLUG_SEAT_CHAMFER_PLACES)} X 45° CHAMFER ON THE SEATED END",
    ),
)

# The leader labels naming each item where the sections cut it.
ITEM_LABELS = {1: "ITEM 1", 2: "ITEM 2", 3: f"{pieces.PLUG_COUNT}X ITEM 3"}
