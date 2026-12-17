"""The MHA-CH-00 channel-assembly fit-up sequence, numbered in one place.

The drive_train_steps pattern (MHA-DT-00): a step's number is its position in
SEQUENCE, so inserting a step renumbers every later one and every pointer that
cites a step by key follows. The sheet prints the step text; this module holds
only the order. Pure data: no SolidWorks, no config reads.

Each step does one thing (drawing-guidelines.md rule 22): a check and its
remedy are their own steps, and every fixed joint the package makes is
accepted at the bench right after it is made (rule 23).
"""

from __future__ import annotations

import dt_drive_train_steps

DRAWING_NUMBER = "MHA-CH-00"
# The north pivot bracket is set by DRO in the drive-train fit-up, off the
# located drum bank's datum (user ruling on #936 P1 b, option A), so this sheet
# points there by key: MHA-DT-00 prints the same key's number as the step head,
# so the pointer follows any renumbering of MHA-DT-00.
NORTH_BRACKET_SET_KEY = "north-pivot-bracket-set"
NORTH_BRACKET_SET_REF = dt_drive_train_steps.step_ref(NORTH_BRACKET_SET_KEY)
# Each rod's ring is captured in its closed cam slot as the cylinder stack goes
# together (MHA-DT-00 BANK_STEPS), and the rod's fork is pinned to its arm with
# a pin pressed at the bench, so the rod + arm pair must be pinned BEFORE that
# step: the pinning step points there by key, and that drive-train step points
# back at the pinning step (RODS_PINNED_KEY). The arms float on the pivot
# shaft, each located along it by its rod (#3114).
CYLINDER_STACK_KEY = "cylinder-stack-accepted"
CYLINDER_STACK_REF = dt_drive_train_steps.step_ref(CYLINDER_STACK_KEY)
RODS_PINNED_KEY = "rod-forks-pinned"
# The pivot shaft's set screws are run onto its flats and left unstaked: the
# shaft comes out to change one channel part (owner ruling 2026-11-20, #2397).
# The fulcrum shaft's end keepers (MHA-CH-07) come finished to their own
# print (#2338: no pair ream); the pair is set on the top frame by DRO with
# the shaft through both (the frame's keeper taps are transferred from the
# foot holes), the shaft is checked to slide through both once they are
# screwed down, and the set screws are driven onto its flats once the shaft
# carries the lever bank, unstaked (#2397, as the pivot shaft's).
KEEPERS_SET_KEY = "fulcrum-keepers-set"
KEEPERS_SCREWED_KEY = "fulcrum-keepers-screwed"
FULCRUM_SET_SCREWS_DRIVEN_KEY = "fulcrum-set-screws-driven"
# The lever bank: each amplitude bar is pinned to its lever at the bench (the
# pin is pressed into the bar's cheeks and runs in the lever), then the levers
# go onto the fulcrum shaft between the set keepers in channel order, each
# bar's foot notch dropped over its rocker's arm, before the keeper set
# screws are driven onto the shaft's flats. The channel springs are hooked
# last; their anchors are threaded and set at MHA-HA-00.
BARS_PINNED_KEY = "bars-pinned"
LEVER_BANK_THREADED_KEY = "lever-bank-threaded"
SPRINGS_HOOKED_KEY = "springs-hooked"
# The anchors are threaded, locked and set at MHA-HA-00 (key
# "channel-anchors-set"). The pointer stays literal so the part sheets that
# import this module do not take MHA-HA-00's order as a dependency;
# test_ha_harmonic_analyzer_assembly_drawing proves it against that registry.
HA_ANCHORS_SET_REF = "MHA-HA-00 STEP 5"

# The south bracket is set by edge finder and DRO off the north one to the
# ears' inner-face span while the shaft runs bare through both ears (with the
# arms on it each inner face is only .05 from its end hub, out of the edge
# finder's reach). It stays only clamped while the shaft is drawn back, the
# arms are threaded on, each end arm is pushed toward its ear as far as its
# rod lets it (a floating arm would slide away from the leaf) and the end
# hubs are checked clear of the ears (machinist review, PR #1605: a failed
# check re-sets a bracket that can still move). The remedy is one block, one
# action a step (rule 22), in the order it is used. test_channel_axial_budget
# names every term the end air charges as a kitted part (checked loose at
# parts-kitted, or each MHA-DT-12 at MHA-DT-00 step 8A), a fitter's setting
# the block makes again (the left bracket at MHA-DT-00 10B-10F, the right
# ear's span), the bank's datum, checked at MHA-DT-00 while the bank is still
# open (8W-8Y: MHA-DT-26 miced again, the front MHA-DT-02 found again in its
# setting table row 2, both re-set from 8S if either fails), or nominal
# geometry, and proves that with every kitted part within its limits, the
# datum checked and every setting made within its band each end hub passes
# its leaf. Owner ruling 2026-12-06 (Pedro, #4192, option b): "(b) Catch it
# earlier: add an end-air check at MHA-DT-00 right after the bank datum is
# set (8T), while the bank is still open and nothing is drilled against it;
# if it fails there, re-set 8S-8T (or re-kit) before going on; CH-00 then
# only has bracket and span re-sets left." So a failure here is a bracket
# setting made outside its band: the block re-makes the left bracket per its
# own sub-steps (its own foot hole still on its own tap) and takes the right
# ear out to the span's upper limit, then goes back to the bare shaft. The
# foot hole is transferred and the bracket screwed down only once the check
# has passed. The arms are checked to slide freely with their rods once the
# shaft is held.
END_HUB_REMEDY: tuple[str, ...] = (
    "hub-shaft-drawn-back",
    "hub-clamp-eased",
    "hub-hold-down-loosened",
    "hub-bracket-reset",
    "hub-hold-down-tightened",
    "hub-bracket-rechecked",
    "hub-span-to-upper-limit",
    "hub-return",
)
# The kit: at the bench, first, before anything is pinned or the bank is
# closed, each ITEM 9 arm and ITEM 10 rod is checked on exactly the features
# whose bands the end air charges (test_channel_axial_budget.END_AIR_CLASS:
# the arm's hub length, arm thickness and strap position to the hub; the
# rod's ring thickness and ring face position, its tine wall and its fork
# slot width), and one outside its drawing is exchanged then, while it is
# still loose, for one that passes the same check. The brackets are set on
# their ears' inner faces, so no bracket band is charged. The MHA-DT-12
# gears are checked at MHA-DT-00 step 8A.
KIT_CHECK: tuple[str, ...] = (
    "parts-kitted",
    "kit-part-exchanged",
)
# A pin that slid in by hand rejects its rod or bar (owner ruling 2026-11-28:
# drawing note 1's press fit holds; the 2026-11-24 SLIP-and-bond route is
# withdrawn): the pin is pushed out, the part replaced, and the new part goes
# back to the step that starts it, one action a step (rule 22). Every step
# after the push-out carries the block's prefix, so none reads as main flow.
# A near tine or cheek the press bent into its slot (its stack no longer
# enters, #2524) takes the same block: the rod or bar is replaced.
ROD_PIN_REMEDY: tuple[str, ...] = (
    "rod-pin-pushed-out",
    "rod-replaced",
    "rod-pin-return",
)
BAR_PIN_REMEDY: tuple[str, ...] = (
    "bar-pin-pushed-out",
    "bar-replaced",
    "bar-pin-return",
)
# #2524: the friction of a pressed pin passing through the near tine (or
# cheek) loads that thin blade toward the slot past its yield, and nothing
# backed it but the running arm (or lever) across the side gap. Each pair is
# pressed one at a time with the arm (lever) on the far tine (cheek) and the
# near gap below the pin filled by the thickest feeler stack that enters, a
# stack made to the pair (no printed number: the fitter sets it); slid out,
# the same stack must still enter, so the press did not narrow the slot. A
# stack that no longer enters sends the pair to the pin remedy.
ROD_PRESS: tuple[str, ...] = (RODS_PINNED_KEY, "rod-side-gap-kept")
BAR_PRESS: tuple[str, ...] = (BARS_PINNED_KEY, "bar-side-gap-kept")
# Each arm's strap is accepted where it works, in its rod's fork: once the
# rocker bank is on the shaft with the rods in their cams, and before the
# lever bank's bars sit on the arms, the strap must shake sideways between
# the tines (owner ruling 2026-11-20, #2343: the fork clearance is the
# functional check of the strap's position); a strap that binds is set by
# hand and checked again (rule 22: the remedy is its own steps). It closes
# the rocker bank, in its short column under detail A.
STRAP_SHAKE_REMEDY: tuple[str, ...] = (
    "strap-set-by-hand",
    "strap-set-return",
)
ROCKER_SEQUENCE: tuple[str, ...] = (
    *KIT_CHECK,
    *ROD_PRESS,
    "rod-pins-dressed",
    "rod-pins-held",
    "rod-arms-swing",
    *ROD_PIN_REMEDY,
    "north-bracket-held",
    "south-bracket-stood",
    "bare-shaft-through-ears",
    "south-bracket-span-set",
    "south-bracket-x-set",
    "south-bracket-clamped",
    "shaft-drawn-back",
    "arms-swung-up",
    "rocker-hubs-threaded",
    "end-arms-pushed-to-ears",
    "end-hubs-clear",
    *END_HUB_REMEDY,
    "south-foot-transferred",
    "south-foot-tapped",
    "south-bracket-screwed",
    "south-bracket-unclamped",
    "south-bracket-held",
    "shaft-set",
    "set-screws-driven",
    "pivot-shaft-held",
    "arms-follow-rods",
    "straps-shake-in-forks",
    *STRAP_SHAKE_REMEDY,
)
LEVER_SEQUENCE: tuple[str, ...] = (
    "keepers-on-frame",
    "fulcrum-shaft-through-keepers",
    KEEPERS_SET_KEY,
    "keeper-faces-set",
    "rear-keeper-to-stack",
    "keepers-clamped-on-frame",
    "rear-keeper-leaf-removed",
    "keeper-feet-transferred",
    "keeper-feet-tapped",
    KEEPERS_SCREWED_KEY,
    "keepers-unclamped",
    "keepers-held",
    "keeper-bores-checked",
    "fulcrum-shaft-withdrawn",
    "bars-straight",
    "bar-straightened",
    "bar-straightened-return",
    "bar-notches-set",
    *BAR_PRESS,
    "bar-pins-dressed",
    "bar-pins-held",
    "bars-swing",
    *BAR_PIN_REMEDY,
    LEVER_BANK_THREADED_KEY,
    "bar-feet-seated",
    "bars-gapped",
    "levers-swing",
    "lever-bank-slides",
    "fulcrum-flats-aligned",
    FULCRUM_SET_SCREWS_DRIVEN_KEY,
    "fulcrum-shaft-held",
    SPRINGS_HOOKED_KEY,
    "spring-bottom-loops-left",
)
SEQUENCE: tuple[str, ...] = ROCKER_SEQUENCE + LEVER_SEQUENCE

_NUMBER = {key: index for index, key in enumerate(SEQUENCE, start=1)}
if len(_NUMBER) != len(SEQUENCE):
    raise ValueError("ch_channel_assembly_steps.SEQUENCE repeats a key")


def step_number(key: str) -> int:
    """The printed number of ``key``; a KeyError names an unknown step."""
    return _NUMBER[key]


def step_ref(key: str) -> str:
    """A pointer another sheet prints, e.g. ``MHA-CH-00 STEP 4``."""
    return f"{DRAWING_NUMBER} STEP {step_number(key)}"


RODS_PINNED_REF = step_ref(RODS_PINNED_KEY)
