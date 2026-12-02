"""The MHA-PD-00 paper-drive (transgear) assembly sequence, numbered in one place.

The drive_train_steps pattern (MHA-DT-00): a step's number is its position in
SEQUENCE, so inserting a step renumbers every later one and every pointer that
cites a step by key follows. The sheet prints the step text
(draw_pd_paper_drive_assembly); this module holds the order and the few fit-up
values no part spec owns, because they belong to the assembly procedure, not
to a part. The current feed reference comes from ``paper_drive_geom``'s
selected sprocket and gear ratios, not a historical pitch or tip-based
rolling diameter. The collar rear-face fit, wheel/pilot float and stud cut
come from MHA-PD-22 (its sheet shares the fit phrases, R9-30). Its actual
loaded overlap inspection precedes final platen installation and does not
turn the static F-to-disc setting into a clearance certificate.
The feed rack's datum setup band and its closed-form gates live in
``paper_drive_rack_setup`` (the builder gates on them) as design proofs; the
sheet sets and accepts that mesh by function, not on the band (#2416).
Drawing-only: no assembly builder imports it. No SolidWorks or live proof.
"""

from __future__ import annotations

import math

from pd_rack_pinion_spec import inch_ceil_mm, inch_floor_mm, inch_text

import dt_drive_train_steps
import dt_feeler_leaves as feeler_leaves
import pd_cluster_air as cluster_air
import pd_transgear_drive_collar_spec as collar
import paper_drive_mesh_check as mesh_check
import pd_transgear_feed_pinion_spec as feed_pinion
import pd_feed_rack_spec as feed_rack
import pd_platen_bottom_guide_spec as bottom_guide
import _gear_quality as gear_quality
import paper_drive_geom as paper_geometry
import _paper_drive_placement as paper_placement
import transgear_cluster_fit as cluster_fit

DRAWING_NUMBER = "MHA-PD-00"

# The chain fit-up starts from the crank side complete per its own fit-up
# (CONTRACT-paper-drive.md §13.2 procedure (1)): the 16T set on its feeler and
# the seat washer faced (MHA-DT-00 "crank-mesh-checked"), then the selected chain
# wheel on the crankshaft (MHA-DT-00 "paper-drive-wheel"). Cited by key so the
# pointer follows any renumbering of MHA-DT-00; both print on its crank
# sequence sheet (draw_dt_drive_train_assembly.CRANK_SHEET, sheet 8 since #2470
# added it).
CRANK_SIDE_KEYS = ("crank-mesh-checked", "paper-drive-wheel")
CRANK_SIDE_SHEET = 8
CRANK_SIDE_REF = (
    f"{dt_drive_train_steps.DRAWING_NUMBER} SHEET {CRANK_SIDE_SHEET}, STEPS "
    + " AND ".join(str(dt_drive_train_steps.step_number(key)) for key in CRANK_SIDE_KEYS)
)

SEQUENCE: tuple[str, ...] = (
    # Platen and support, on the exploded sheet: the bar on the columns at its
    # height, the platen built up on the bench, then hung with its locks.
    "bar-clamped",
    "rack-screwed",
    "guides-screwed",
    "clips-fitted",
    "platen-hung",
    # Platen on the bar (R9-49: the locks set clear of the hanger; owner ruling
    # 2026-11-24 and 2026-11-28, audit part 2 question C4: the platen's float checked by
    # leaves, pd_platen_guide_spec.LOCK_GAP_FIT, no seat milled).
    "guide-locks-set",
    "lock-gaps-checked",
    # Disc cluster, on the bench, before anything is fixed on the arm, so the
    # reducer's trial mesh can run on it (R9-68: the disc on the sleeve's seat
    # shoulder, the hub's bore on its boss, its set screw on the flat (#3902);
    # R9-8, R9-9). Hub and bushing
    # are printed lengths (transgear_cluster_fit); nothing is faced: the float
    # is set at assembly by the MHA-PD-29 front nut (owner ruling 2026-11-30,
    # #3902, design F).
    # Centre and seat the disc to the sleeve's actual running-bore datum
    # before transfer-spotting; lock, re-indicate every space, then match-mark.
    # Ahead of the arm's steps, so an arm remedy that repeats from
    # "latch-pin-pressed" never repeats the cluster's one-time transfer.
    "disc-cluster-assembled",
    "disc-taps-transferred",
    # Hanger, on the bench, then hung (R9-6: the spacer is fitted as made).
    "latch-pin-pressed",
    # R9-68: the plain one-diameter pin bonded in the arm's reamed hole, head
    # on the arm's rear face (pd_transgear_pin_spec; a slip fit with LOCTITE
    # 638, fit audit 2026-11-23), before the plate is set: the
    # bonded shank is the cluster's running axis, so the setting indicates
    # it (not the head, which no drawing control holds to the shank: codjiflo
    # P2 on 8e8d5d5) and the trial mesh runs the cluster on it (#2417).
    "pin-pressed",
    # The plate's knob bore K is set on the mill DRO from the pressed pin's
    # shank S at MHA-PD-00 DETAIL K's model dimensions, the arm front up, and
    # held by clamps while the reducer is trial-meshed on its real seats (the
    # cluster on the pin, the knob shaft in the plate bore) and read with the
    # indicator; the trial may move the plate once, within DETAIL K's S to N
    # limits (owner ruling 2026-11-24, audit part 2 question C1), and
    # only then are the two locating holes drilled and given their separate
    # final press/slip reams (#2417: doweled before any trial, a bad mesh was
    # found only at the chain fit-up and rebuilt twelve parts). The doweled
    # plate is read again before anything irreversible is done on the arm.
    "arm-plate-located",
    # The trial mesh's part remedies, one action each, take more sub-steps
    # than the located step's letters (machinist review of 061b70f50d, rule
    # 22; owner ruling 2026-11-28, #3558).
    "trial-mesh-parts-renewed",
    "arm-plate-fitted",
    "arm-plate-screws-cut",
    "hanger-pivoted",
    # The pivot's renewal, one action each, past the pivoted step's letters
    # (machinist review of 061b70f50d, rule 22; owner ruling 2026-11-28,
    # #3558).
    "hanger-pivot-renewed",
    # R9-47: tips flush to 0.20 below the disc's rear face, cut ends broken
    # (pd_transgear_disc_screw_spec.TIP_BELOW_REAR_FACE, CUT_END_BREAK_MAX).
    "disc-screws-cut",
    "oil-hole-drilled",
    # R9-68: on the pin, the rear bushing on the arm's front face, then the
    # sleeve, the MHA-PD-30 washer on its nose and the MHA-PD-29 nut run onto
    # the pin's #4-40 tail by hand.
    "disc-cluster-hung",
    # Owner ruling 2026-11-30 (#3902, design F): with the cluster pushed
    # rearward the nut is run up to DETAIL E's feeler gap off the washer, the
    # tail spotted through its #0-80 tap and the nut locked by a second
    # MHA-PD-VN-73 in the spot, the gap read again.  The collar-to-disc and
    # platen-air acceptances below read the cluster as this locks it.
    "front-nut-locked",
    # Knob stack, front to rear (contract §1). R9-70 (N-A): the collar's pilot
    # faced on the bench to stand proud of every removable wheel, the
    # thumbnut's seat (pd_transgear_drive_collar_spec.PILOT_PROUD_RANGE); R9-70
    # (K-1), #2425: the cup's front faced at assembly to the measured stand-out
    # behind the MHA-PD-28 bush, bonded (LOCTITE 641) and screwed to the journal.
    "collar-pins-pressed",
    "pilot-faced-to-fit",
    "knob-stack-fitted",
    # Latch (R9-15, R9-24). The hanger is meshed in the rack and run over the
    # platen's travel first; the hook's pin hole is then match-drilled from
    # the pin to hold that mesh, and the hook refitted.
    "latch-hook-fitted",
    "hanger-meshed",
    "hook-pin-hole-match-drilled",
    # Preserve one positively loaded tooth-centred setup while inspecting the
    # entire located recording stroke, with the physical supports seated.
    "loaded-rack-geometry-checked",
    # Chain fit-up (contract §13.2 procedure (2)-(8)).
    "fitup-pose-set",
    # The reducer's confirmation remedies, one action each, take more
    # sub-steps than one step's letters (machinist review, #2417).
    "fitup-mesh-remedied",
    # The drive collar's rear face is fitted on the actual gear front F; the
    # thumbnut reacts through pilot, collar and F.
    "collar-rear-faced-to-fit",
    "collar-shoulder-seated",
    "stud-end-cut",
    # Inspect the actual loaded overlap with the trial platen off the bar,
    # without changing the arm's operating latch pose; refit and re-check.
    # After the nut is locked: its feeler window and its tilt on the tail are
    # accepted here (delegated ruling 2026-11-30 (Main), #3902).
    "collar-disc-air-inspected",
    # The platen air is accepted after the last setting that moves the disc
    # (the collar's re-face), on the set's thinnest leaf (delegated ruling
    # 2026-11-30 (Main), #3902).
    "platen-air-accepted",
    "fitup-accepted",
    # The chain closed over both wheels and run (contract §13.2, ch. 23).
    "chain-closed",
    "chain-run-accepted",
)

_NUMBER = {key: index for index, key in enumerate(SEQUENCE, start=1)}
if len(_NUMBER) != len(SEQUENCE):
    raise ValueError("pd_paper_drive_assembly_steps.SEQUENCE repeats a key")


def step_number(key: str) -> int:
    """The printed number of ``key``; a KeyError names an unknown step."""
    return _NUMBER[key]


def step_ref(key: str) -> str:
    """A pointer another sheet prints, e.g. ``MHA-PD-00 STEP 4``."""
    return f"{DRAWING_NUMBER} STEP {step_number(key)}"


# The assembly sheet's enlargements of sheet 1's detail circles K and E
# (rule 9: a detail is labelled DETAIL, not VIEW; integration review at
# 8fb7fb46f7): K, the reducer's S-K setting, at which the arm and plate are
# match-drilled (pd_paper_drive_knob_setting_spec); E, the cluster's set nut
# gap (pd_paper_drive_cluster_float_spec, whose own VIEW_NAME no sheet
# reads any more: #2323).
KNOB_SETTING_VIEW_NAME = "DETAIL K"
CLUSTER_FLOAT_VIEW_NAME = "DETAIL E"


def knob_setting_ref() -> str:
    """The pointer the arm and plate sheets print: ``MHA-PD-00 DETAIL K``."""
    return f"{DRAWING_NUMBER} {KNOB_SETTING_VIEW_NAME}"


def inch_window(limits_mm: tuple[float, float], places: int, joiner: str = "-") -> str:
    """A (min, max) window in this inch sheet's units, rounded inward so the
    printed window never admits a value the part spec refuses."""
    low = inch_ceil_mm(limits_mm[0], places)
    high = inch_floor_mm(limits_mm[1], places)
    return f"{inch_text(low, places)}{joiner}{inch_text(high, places)}"


def inch_max_text(limit_mm: float, places: int) -> str:
    """A maximum in inches, rounded down so the printed limit never admits a
    value the part spec refuses."""
    return f"{inch_text(inch_floor_mm(limit_mm, places), places)} MAX"


def inch_min_text(limit_mm: float, places: int) -> str:
    """A minimum in inches, rounded up for the same reason."""
    return f"{inch_text(inch_ceil_mm(limit_mm, places), places)} MIN"


# --- Values the procedure owns (CONTRACT-paper-drive.md §13.2) --------------
# A reference operating quantity, not a second gear-data block. The current
# travel law uses the reference pitch circle. A finite cutter's setting
# changes the tooth boundary, not the feed per revolution. A reference value
# prints to four inch places (machinist review: six read as a demanded precision).
PAPER_FEED_REFERENCE_PLACES = 4
PAPER_TRAVEL_PER_CRANK_TEXT = inch_text(
    paper_geometry.NET_RACK_TRAVEL_PER_CRANK_REV, PAPER_FEED_REFERENCE_PLACES
)

# The bar's top above the base deck: the builder's BAR_TOP_Y less the deck's
# BASE_DECK_Y. Its height affects the chain's centre distance, not the feed
# ratio; the fixed-centre loop's slack is solved by _chain from the current
# knob and crank axes. The title block's .XX band holds the height
# (Main, 2026-10-01), printed rounded from the builder's model value.
BAR_TOP_ABOVE_DECK = 266.934
BAR_TOP_ABOVE_DECK_TEXT = inch_text(BAR_TOP_ABOVE_DECK, 2)
# The rack's crests below the platen's bottom edge (the builder's PLATE_Y0
# less RACK_TIP_Y). The hook's pin hole is match-drilled wherever the meshed
# hanger puts the pin, but a rack set off this band swings the latched hanger
# and moves the pin along the hook's straight run, so the band is held where
# the MHA-PD-27 bottom guide, the rack screwed on, is set on the platen and
# its platen taps are transferred (pd_platen_bottom_guide_spec.CREST_SET_BAND).
# The feed mesh's datum pitch-line distance sets the crest drop.
RACK_CREST_DROP = paper_placement.RACK_CREST_DROP
RACK_CREST_TOL = bottom_guide.CREST_SET_BAND  # .002
# The feed rack's datum setup band and its gates are the builder's design
# proofs (paper_drive_rack_setup). The sheet prints no number for that mesh:
# the fitter sets it by feel and accepts it on function, no tight spot, no
# skipped tooth, a steady feed (owner direction 2026-11-11, #2416: the mesh
# must not bind, must not come loose and must feed at constant speed;
# backlash is not a function). As on the original, the arm is swung up until
# the teeth are fully engaged without binding and latched there; a tight spot
# is cleared by easing the arm off at it. No feeler, gauge or stop is used.
# What the feel set guarantees is the floor: the arm sits at the first bind,
# the flanks wedging at zero tooth-centred backlash or, at the corners where it
# comes first, a rack crest on the pinion's flank below its base circle (the
# interference point). The run's tight spot sets it, so every other station
# runs looser by the rack's relative index error and the feed's lateral terms
# (along the rack), the pinion's toothspace runout over a turn and the rack's
# crest drift along the run (radial: the crest set's band alone would let one
# end of the engaged feed sit 2 x RACK_CREST_TOL higher than the other,
# codjiflo P2 on 6fa30c1d3, so the first set also holds the two ends alike
# within LEVEL_RACK_CREST_DRIFT: delegated ruling 2026-11-26 (Main), no
# precedent; owner review #2144; D48, fit audit part 2, B4). The loosest feel set
# books those from the later of the two
# binds. Easing past the bind is not booked: the remedy eases the arm only
# until the teeth just turn free at the tight spot, which keeps the set at that
# spot's bind (draw_pd_paper_drive_assembly, "hanger-meshed"); the no-skip
# check before the hook is drilled only guards against the mesh coming loose.


def _feed_first_bind_backlash_mm() -> float:
    """The datum backlash at which the last printed corner clears interference."""
    low, high = 0.0, feed_pinion.RACK_BACKLASH_RANGE[1]
    if mesh_check.feed_rack_mesh((high, high)).interference_margin_min_mm < 0.0:
        raise AssertionError(
            "the feed mesh's design band reaches the interference point"
        )
    if mesh_check.feed_rack_mesh((low, low)).interference_margin_min_mm >= 0.0:
        return low
    for _ in range(60):
        middle = (low + high) / 2.0
        if mesh_check.feed_rack_mesh((middle, middle)).interference_margin_min_mm < 0.0:
            low = middle
        else:
            high = middle
    return high


FEED_FIRST_BIND_BACKLASH_MM = _feed_first_bind_backlash_mm()
# At the bind every printed corner keeps the rack's root clearance, positive
# backlash and its crests clear of the interference point.
mesh_check.feed_rack_mesh((FEED_FIRST_BIND_BACKLASH_MM,) * 2).require()
_PRESSURE_ANGLE_TAN = math.tan(math.radians(feed_pinion.PRESSURE_ANGLE_DEG))
# The rack's crests at the two ends of the run read alike within one .001
# division of the height gauge's test indicator when the bottom guide is set
# (draw_pd_paper_drive_assembly, "guides-screwed"), and again whenever it is
# set again. Before the delegated ruling of 2026-11-26 (Main, no precedent;
# owner review #2144; D48, fit audit part 2, B4) this held only in the
# steady-advance rework; the first set allowed 2 x RACK_CREST_TOL (.004) of
# drift.
LEVEL_RACK_CREST_DRIFT = 0.0254  # one .001 height-gauge division
# Each opening as tooth-centred backlash along the rack (a radial opening r
# gives 2 r tan(PA)).
FEED_LOOSE_TERMS_MM = {
    "rack relative index": gear_quality.rack_pitch_index_deviation_mm(),
    "feed lateral terms": paper_geometry.feed_lateral_deviation_mm(),
    "pinion toothspace runout": (
        2.0 * feed_pinion.TOOTH_SPACE_RUNOUT_TIR_MM * _PRESSURE_ANGLE_TAN
    ),
    "rack crest drift along the run": (
        2.0 * LEVEL_RACK_CREST_DRIFT * _PRESSURE_ANGLE_TAN
    ),
}
# The terms are independent (the stock rack's index, the mounting and cock of
# the feed, the pinion's cut, the bottom guide's crest set), so the loose side takes
# their root sum square. Delegated ruling (Main, 2026-11-11, under the owner
# direction on #2416; owner review #2144): RSS here because the setting is by
# feel and the acceptance is functional; an exception to the repo's
# worst-case mesh stacks, limited to this mesh.
FEED_LOOSEST_BACKLASH_MM = FEED_FIRST_BIND_BACKLASH_MM + math.hypot(
    *FEED_LOOSE_TERMS_MM.values()
)
# Every term at its limit together: gated too, since the first set holds the
# crests level (delegated ruling 2026-11-26 (Main), no precedent; owner review
# #2144; D48, fit audit part 2, B4); before, with .004 of drift, it read 0.932
# and was only reported.
FEED_WORST_CASE_BACKLASH_MM = FEED_FIRST_BIND_BACKLASH_MM + math.fsum(
    FEED_LOOSE_TERMS_MM.values()
)
# Against coming loose and for a feed at constant speed: a contact ratio of at
# least 1.0 at the loosest feel set, at every printed corner, keeps one tooth
# pair in conjugate contact through every handover. Delegated ruling (Main,
# 2026-11-11, under the owner direction on #2416; owner review #2144): no
# precedent; it departs from the owner's 1.1 continuous-action floors at a
# loose extreme (the reducer's runout extreme, 2026-10-11, and option C's 1.1
# for the removed .003 leaf fallback), which only a gauged set could hold here.
# Residual accepted under the same ruling: the floor holds at the pinion/rack
# phase felt in step 26. A later re-latch enters at another tooth offset, and
# the pinion's toothspace runout can bring its high tooth to the tightest
# station, up to one TIR (0.051 mm) radial past the felt bind, about 0.037 mm
# of backlash. A bind there is felt in service and cured by re-setting the arm
# (step 27's remedy), as on the original.
FEED_CONTACT_RATIO_FLOOR = 1.0
FEED_LOOSEST_MESH = mesh_check.feed_rack_mesh(
    (FEED_FIRST_BIND_BACKLASH_MM, FEED_LOOSEST_BACKLASH_MM)
)
if not FEED_LOOSEST_MESH.contact_ratio_min >= FEED_CONTACT_RATIO_FLOOR:
    raise AssertionError(
        f"the loosest feel set leaves the feed mesh: {FEED_LOOSEST_MESH.summary}"
    )
# Every term stacked is gated too, so a build with every part inside its sheet
# passes the steady-advance check ("loaded-rack-geometry-checked"). Its rework
# re-sets the bottom guide, the guide screws slackened, per the first set,
# crests level, before setting the mesh again by feel on a new hook; this
# gate is why that loop ends. Its floor is owner ruling 2026-12-02 (Pedro,
# Q51 option c): MHA-PD-10's depth band .0684-.0700, a band the mill holds,
# with this stack's floor at what that band gives, 0.98852 written 0.988 and
# compared unrounded (Main 2026-12-02: 0.989 was a rounding of it). The basis:
# the statistical gate above reads 1.129 there, and the stack needs all five
# terms (the four loose terms and the depth band) at their limits together.
FEED_WORST_CASE_CONTACT_RATIO_FLOOR = 0.988
FEED_WORST_CASE_MESH = mesh_check.feed_rack_mesh(
    (FEED_FIRST_BIND_BACKLASH_MM, FEED_WORST_CASE_BACKLASH_MM)
)
if not FEED_WORST_CASE_MESH.contact_ratio_min >= FEED_WORST_CASE_CONTACT_RATIO_FLOOR:
    raise AssertionError(
        f"every loose term stacked leaves the feed mesh: {FEED_WORST_CASE_MESH.summary}"
    )

# The collar is set to pd_transgear_drive_collar_spec.FIT_UP_OFFSET_SET_TEXT and
# accepted within OFFSET_ACCEPT_TOL of the same target at the re-check
# (procedure (8), in machine z, forward is -z).  Both readings
# take the knob wheel held back on its collar seat ("fitup-pose-set"): it floats
# KNOB_FLOAT_RANGE forward under the nut; reading it floated forward
# would set and accept the pair up to that float off.
# The re-check takes the largest .001 band the chain plane's ±1 mm leaves at
# the forward end, where every float adds (#2420), in mm: 1 - 0.0508 target
# - 0.05 half plate - 0.25 crank end play - 0.254 knob end float - 0.1524
# wheel float = 0.2428 (.0096), so .009.
OFFSET_ACCEPT_TOL = 0.2286  # .009
# What the acceptance passes, in service: the seated front faces within the
# accepted band, the mid-planes a half plate band either way (both chain
# wheels are MHA-PD-09 plates); then the crank's end play, the knob's end
# float and the knob wheel's own float under the nut forward. Nothing moves the
# crank wheel rearward: MHA-PD-VN-63 holds the arm on a spacer bonded on the
# MHA-PD-VN-57 shoulder, so its tilt is fixed in the bar and read here as made
# (pd_transgear_drive_collar_spec's in-service terms, one helper for the
# setting and this re-check):
ACCEPTED_CHAIN_OFFSET_IN_SERVICE = collar.chain_offset_in_service(OFFSET_ACCEPT_TOL)
if max(map(abs, ACCEPTED_CHAIN_OFFSET_IN_SERVICE)) > collar.CHAIN_OFFSET_LIMIT:
    raise AssertionError(
        f"an accepted chain pair runs {ACCEPTED_CHAIN_OFFSET_IN_SERVICE[0]:+.3f}.."
        f"{ACCEPTED_CHAIN_OFFSET_IN_SERVICE[1]:+.3f} in service, past "
        f"±{collar.CHAIN_OFFSET_LIMIT}"
    )
# R9-47/R9-68's F-to-disc fit window is a static axial setting, not a
# certificate of clearance at the actual collar/disc overlap. The independent
# physical criterion is inspected through a whole disc turn with all play
# biased closing, as the collar's current assembly contract requires.
COLLAR_DISC_AIR_MIN = collar.COLLAR_DISC_AIR_MIN

# Owner ruling 2026-11-30 (#3902, design F): the MHA-PD-29 nut is run up to
# a gap between the MHA-PD-30 washer and its rear face, cluster rearward,
# read on the shop's Pittsburgh feeler set (cad/config/shop-equipment/
# gauges.toml ``gauges.feeler-gauges``); DETAIL E dimensions the same window.
NUT_GAP_TEXT = inch_window(cluster_fit.FLOAT_RANGE, 3, " TO ")
# Delegated ruling 2026-11-30 (Main), #3902 (hub rock an after-setting
# residual, tolerance-policy.md basis after_setting, owner ruling
# 2026-11-24): MHA-PD-00 accepts the disc-to-platen air, cluster rearward and
# the disc turned a full turn, on the set's thinnest leaf that still proves
# the air's floor (pd_cluster_air.PLATEN_AIR_MIN, D10) at its least, its
# etched size less the leaf's own error: the .002, whose .0015 least clears
# .0012 where the .0015 leaf's .0010 does not.  Its most stays under the air
# the stack leaves (test_pd_paper_drive_assembly_stack, which sees
# build_pd_paper_drive_assembly.PLATEN_AIR), so a sound build passes it.
PLATEN_AIR_LEAF_MM = feeler_leaves.smallest_setting(cluster_air.PLATEN_AIR_MIN, 0.0)
if len(feeler_leaves.leaf_stack(PLATEN_AIR_LEAF_MM)) != 1:
    raise AssertionError("the platen-air feeler is a stack, not one leaf")
if PLATEN_AIR_LEAF_MM - feeler_leaves.LEAF_TOLERANCE < cluster_air.PLATEN_AIR_MIN:
    raise AssertionError("the platen-air leaf at its least is under the air's floor")
PLATEN_AIR_LEAF_TEXT = feeler_leaves.leaf_text(PLATEN_AIR_LEAF_MM)

# The printed forms of those bands: a drawing script only places them.
OFFSET_ACCEPT_TEXT = (
    f"{inch_text(collar.FIT_UP_OFFSET_TARGET, 3)} \u00b1{inch_text(OFFSET_ACCEPT_TOL, 3)}"
)
COLLAR_DISC_AIR_TEXT = inch_min_text(COLLAR_DISC_AIR_MIN, 3)
RACK_CREST_TEXT = f"{inch_text(RACK_CREST_DROP, 3)} \u00b1{inch_text(RACK_CREST_TOL, 3)}"
# The rack's front face behind the bottom guide's (so the platen's back) face,
# set against a rule when the guide's rack-screw holes are struck.
RACK_FRONT_SET_TEXT = (
    f"{inch_text(feed_rack.FRONT_BEHIND_PLATEN, 3)} "
    f"\u00b1{inch_text(feed_rack.FRONT_SET_BAND, 3)}"
)
