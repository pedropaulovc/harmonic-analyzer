"""Pure contract shared by the paper-drive builder's explode and its drawing.

One native presentation opens two groups. The MHA-PD-00 platen-and-support
sheet balloons the bar, its column clamps, the platen and everything that
rides it; the transgear-exploded sheet balloons the hanger arm, the disc
cluster on its pin and the knob stack on its shaft, each drawn apart along
its own axis. Each sheet shows only its own group, so the other group's moves
never reach it. This module names that presentation and the ordered native
steps that open it. Positions come from the opened model; distances are
presentation offsets, not dimensions. The chain, the hanger pivot stack, the
latch hook and the crank and spare wheels never move. A shared purchased
file whose members serve both groups is one family per member
(``member_family``), so each member moves and shows with its own group.

Machine frame: +Y up, -Z front (the paper side). Both sheets look from the
front-left-top isometric, so a part raised in +Y or pushed rearward in +Z
draws above the parts in front of it, and a screw drawn forward in -Z stands
clear in front of its hole. The transgear sheet draws two views of the same
presentation, the hanger and knob stack in one and the disc cluster in the
other, so each axis's parts spread along it in the order they go on: the
cup, plate screws, plate and dowels rearward of the arm, the knob stack
forward of it, and along the pin the pin rearward of the rear bushing and
the cluster forward of it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Sequence

import pd_feed_rack_screw_spec as _rack_screw
import pd_transgear_disc_screw_spec as _disc_screw

EXPLODED_VIEW_NAME = "PAPER_DRIVE_EXPLODED"
SOURCE_CONFIGURATION = "Default"


@dataclass(frozen=True)
class ExplodeStep:
    """One native explode step: every instance of each member family, and
    each named instance, moves ``distance_mm`` along the world ``axis``
    (sign = direction)."""

    label: str
    stems: tuple[str, ...]
    axis: Literal["x", "y", "z"]
    distance_mm: float
    instances: tuple[str, ...] = ()


# The four rack screws (MHA-PD-VN-72, 91794A059) hold the MHA-PD-26 feed rack
# to the MHA-PD-27 bottom guide (platen sheet); the three disc screws
# (MHA-SH-VN-59, 91794A055) hold the MHA-PD-06 disc to its hub (transgear sheet).
RACK_SCREW = _rack_screw.STEM
DISC_SCREW = _disc_screw.STEM
if DISC_SCREW == RACK_SCREW:
    raise AssertionError("the rack and disc screws must have distinct stems")


def member_family(stem: str, configuration: str) -> str:
    """A component's family key in the paper-drive explode."""
    del configuration
    return stem


# The bottom guide MHA-PD-27 no longer rises with the top guide: the rack
# hangs from its underside on the four rack screws, so the three drop below
# the platen together, the rack then drops clear of the guide and the screws
# rise out of their counterbores, standing above the guide's top face in the
# order they go in. With 1/2 in screws on the .405 floor (#3738), at 45 down
# the guide's top stands at 246.3 and the screws, 21 up, span 249.1 (tip) to
# 263.1 (head top): clear above the guide and under the platen sight line
# (267.0). The rack's top face, 20 under the guide's underside, shows its taps.
PLATEN_STEPS: tuple[ExplodeStep, ...] = (
    ExplodeStep(
        "bottom guide, rack and rack screws below the platen",
        ("pd-platen-bottom-guide", "pd-feed-rack", RACK_SCREW),
        "y",
        -45.0,
    ),
    ExplodeStep("rack below the bottom guide", ("pd-feed-rack",), "y", -20.0),
    ExplodeStep("rack screws above the bottom guide", (RACK_SCREW,), "y", 21.0),
    ExplodeStep("guide screws forward", ("sh-vn-brass-fillister-screw",), "z", -45.0),
    ExplodeStep(
        "clips and paper forward",
        ("pd-platen-clip", "pd-platen-paper", "pd-vn-platen-clip-screw"),
        "z",
        -40.0,
    ),
    ExplodeStep("clip screws forward", ("pd-vn-platen-clip-screw",), "z", -30.0),
    ExplodeStep(
        "top guide and locks above the platen",
        ("pd-platen-guide", "pd-guide-lock", "pd-vn-guide-lock-screw"),
        "y",
        110.0,
    ),
    ExplodeStep(
        "locks above the top guide",
        ("pd-guide-lock", "pd-vn-guide-lock-screw"),
        "y",
        45.0,
    ),
    ExplodeStep("lock screws rearward", ("pd-vn-guide-lock-screw",), "z", 35.0),
    ExplodeStep(
        "bar above the locks",
        (
            "pd-support-bar",
            "sh-column-clamp-front",
            "sh-column-clamp-back",
            "sh-vn-clamp-screw",
        ),
        "y",
        200.0,
    ),
    ExplodeStep(
        "clamp arcs rearward",
        ("sh-column-clamp-front", "sh-column-clamp-back"),
        "z",
        30.0,
    ),
    ExplodeStep("back arcs rearward", ("sh-column-clamp-back",), "z", 30.0),
    ExplodeStep("clamp screws forward", ("sh-vn-clamp-screw",), "z", -45.0),
)
# The platen carries the balloons in place.
STATIONARY_STEMS = frozenset({"pd-platen"})
# Every family the platen-and-support sheet shows and balloons.
SHOWN_STEMS = STATIONARY_STEMS | frozenset(
    stem for step in PLATEN_STEPS for stem in step.stems
)

# The mounted knob wheel; the crank wheel and the spare share its family.
KNOB_WHEEL_INSTANCE = "pd-transgear-removable-1"
# The two MHA-PD-VN-73 set screws share a family: the hub's, inserted first,
# and the MHA-PD-29 front nut's (owner ruling 2026-11-30, #3902, design F).
# Each moves by its instance, with the part it sits in.
HUB_SET_SCREW_INSTANCE = "pd-vn-transgear-hub-set-screw-1"
NUT_SET_SCREW_INSTANCE = "pd-vn-transgear-hub-set-screw-2"
# Gaps along each axis are a few millimetres between neighbours. The cluster
# and the knob stack are drawn in separate views, so a wide part (the 120T
# disc, the hub flange, the T24) never sits over the other axis's parts.
TRANSGEAR_STEPS: tuple[ExplodeStep, ...] = (
    # Knob shaft's rear, in the reverse of the A06 knob stack (the shaft on
    # the ring, the journal's stand-out measured, the cup's front faced and
    # bonded, the screw in): the cup off the journal with its MHA-PD-VN-71
    # screw, then the screw rearward out of the cup along the knob axis, its
    # tip (3.1 in front of the cup's front face when seated) clear of the
    # cup's rear face by about 6.
    ExplodeStep(
        "knob cup rearward",
        ("pd-transgear-knob-cup", "pd-vn-transgear-knob-cup-screw"),
        "z",
        92.0,
    ),
    ExplodeStep(
        "cup screw out of the cup", ("pd-vn-transgear-knob-cup-screw",), "z", 18.0
    ),
    # The thrust ring rearward along the journal, clear of the 15T it bears
    # on, so the shaft's teeth, the ring and the bush's hub read in fitting
    # order (2026-11-03 ENFORCE review of #2095's run 20261103T013313660Z,
    # r1/r3: the pinion was drawn partly inside ring 38).  The ring stops
    # well short of the bush's hub, thrown 86 mm rearward with the plate below.
    ExplodeStep("thrust ring rearward", ("pd-transgear-knob-thrust-ring",), "z", 12.0),
    # The plate off the arm's rear face with its pressed MHA-PD-28 bush (pressed
    # and reamed before the plate goes on the arm), its screws behind it and
    # the two locating dowels drawn out of the arm between them.  At 16 mm the
    # isometric drew the plate on the arm's top edge with the dowels hidden
    # under it (2026-10-27 ENFORCE review, r1, r2: balloon 20 landed on a
    # barely visible tip).  At 20 mm the dowels stood behind the arm's hub
    # (ENFORCE reviews of 30dde0c577 and b1161da53b).  At 58/18/40 the lower
    # dowel still clipped behind the arm's pivot round and both dowels kissed
    # the plate's left edge (v57 machinist review, 2/3 clarity); 86/18/48
    # (cup 92, keeping the cup's front ~6 mm behind the moved bush's rear face)
    # opens a clear gap between arm, both dowels and plate so both dowels read
    # in full and balloon 22's leader clears plate 20's upper-left corner.
    ExplodeStep(
        "arm plate rearward",
        (
            "pd-transgear-arm-plate",
            "pd-transgear-knob-bush",
            "pd-vn-transgear-arm-plate-screw",
        ),
        "z",
        86.0,
    ),
    ExplodeStep(
        "plate screws rearward", ("pd-vn-transgear-arm-plate-screw",), "z", 18.0
    ),
    ExplodeStep(
        "plate dowels rearward",
        ("pd-vn-transgear-arm-plate-locating-pin",),
        "z",
        48.0,
    ),
    # The disc cluster along its pin, in the order it goes on, each part a
    # clear gap from the next (round 11 review: the pin, rear bushing and
    # sleeve read as one stack): the pin rearward out of the arm (which
    # the cluster's view does not draw), the MHA-PD-24 rear bushing in place,
    # then the sleeve with everything on it forward.  The pin's head is the
    # view's rearmost point, so its throw grows the view's projected box: at
    # 12 mm the ring stood 147.4 mm tall in a 147.0 mm field (round 12).
    ExplodeStep("pin rearward", ("pd-transgear-pin",), "z", 4.0),
    ExplodeStep(
        "cluster forward",
        (
            "pd-transgear-feed-pinion",
            "pd-rack-pinion",
            "pd-transgear-disc-hub",
            DISC_SCREW,
            "pd-transgear-thrust-washer",
            "pd-transgear-front-nut",
        ),
        "z",
        -6.0,
        instances=(HUB_SET_SCREW_INSTANCE, NUT_SET_SCREW_INSTANCE),
    ),
    ExplodeStep(
        "disc off the sleeve",
        (
            "pd-rack-pinion",
            "pd-transgear-disc-hub",
            DISC_SCREW,
            "pd-transgear-thrust-washer",
            "pd-transgear-front-nut",
        ),
        "z",
        -20.0,
        instances=(HUB_SET_SCREW_INSTANCE, NUT_SET_SCREW_INSTANCE),
    ),
    ExplodeStep(
        "hub off the disc",
        (
            "pd-transgear-disc-hub",
            DISC_SCREW,
            "pd-transgear-thrust-washer",
            "pd-transgear-front-nut",
        ),
        "z",
        -18.0,
        instances=(HUB_SET_SCREW_INSTANCE, NUT_SET_SCREW_INSTANCE),
    ),
    ExplodeStep("disc screws forward", (DISC_SCREW,), "z", -14.0),
    # #3902: the hub's set screw out of its tap the way it went in, along its
    # own axis (machine -Y, outward from the sleeve's flat), clear of the hub.
    ExplodeStep("hub set screw out", (), "y", -10.0, instances=(HUB_SET_SCREW_INSTANCE,)),
    ExplodeStep(
        "washer forward",
        ("pd-transgear-thrust-washer", "pd-transgear-front-nut"),
        "z",
        -18.0,
        instances=(NUT_SET_SCREW_INSTANCE,),
    ),
    ExplodeStep(
        "nut forward",
        ("pd-transgear-front-nut",),
        "z",
        -10.0,
        instances=(NUT_SET_SCREW_INSTANCE,),
    ),
    # The nut's set screw out of its tap along its own axis (machine +Y, up
    # from the tail's spot), clear of the nut.
    ExplodeStep("nut set screw out", (), "y", 10.0, instances=(NUT_SET_SCREW_INSTANCE,)),
    # The knob stack's front off the shaft's stud: collar off the knurl, its
    # two drive dowels drawn forward into the open gap between the collar and
    # the knob wheel (so both dowels and the collar's front face read wholly
    # unobstructed and balloon 38 lands on the lower dowel without crossing the
    # wheel), then the knob wheel, then the thumbnut.
    ExplodeStep(
        "drive collar forward",
        (
            "pd-transgear-drive-collar",
            "sh-vn-sprocket-drive-pin",
            "pd-transgear-thumbnut",
        ),
        "z",
        -26.0,
        instances=(KNOB_WHEEL_INSTANCE,),
    ),
    ExplodeStep(
        "drive dowels forward",
        ("sh-vn-sprocket-drive-pin",),
        "z",
        -18.0,
    ),
    ExplodeStep(
        "knob wheel forward",
        ("pd-transgear-thumbnut",),
        "z",
        -48.0,
        instances=(KNOB_WHEEL_INSTANCE,),
    ),
    ExplodeStep("thumbnut forward", ("pd-transgear-thumbnut",), "z", -18.0),
)
# The arm, its pressed latch pin, the cluster's rear bushing and the knob
# shaft stay put; the moved parts read against them.
TRANSGEAR_STATIONARY_STEMS = frozenset(
    {
        "pd-transgear-arm",
        "pd-vn-transgear-latch-pin",
        "pd-transgear-rear-bushing",
        "pd-transgear-knob-shaft",
    }
)
# Every family the transgear-exploded sheet shows and balloons (the knob
# wheel and the two set screws by their instances).
TRANSGEAR_SHOWN_STEMS = (
    TRANSGEAR_STATIONARY_STEMS
    | frozenset(stem for step in TRANSGEAR_STEPS for stem in step.stems)
    | frozenset({"pd-transgear-removable", "pd-vn-transgear-hub-set-screw"})
)

EXPLODE_STEPS: tuple[ExplodeStep, ...] = PLATEN_STEPS + TRANSGEAR_STEPS


@dataclass(frozen=True)
class Instance:
    """One model component: its name and its family key (``member_family``)."""

    name: str
    stem: str


def plan_explode(
    instances: Sequence[Instance],
) -> list[tuple[ExplodeStep, tuple[str, ...]]]:
    """Resolve every step to the component names it moves.

    Refuses a shown family or a named instance the model lacks. Families
    outside both shown groups are never moved.
    """
    stems = {instance.stem for instance in instances}
    names = {instance.name for instance in instances}
    missing = sorted((SHOWN_STEMS | TRANSGEAR_SHOWN_STEMS) - stems)
    if missing:
        raise ValueError(f"explode families absent from the model: {missing!r}")
    absent = sorted({name for step in EXPLODE_STEPS for name in step.instances} - names)
    if absent:
        raise ValueError(f"explode instances absent from the model: {absent!r}")
    return [
        (
            step,
            tuple(
                sorted(
                    instance.name
                    for instance in instances
                    if instance.stem in step.stems or instance.name in step.instances
                )
            ),
        )
        for step in EXPLODE_STEPS
    ]
