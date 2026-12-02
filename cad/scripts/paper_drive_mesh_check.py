"""Closed-form AGMA-style checks for the paper drive's two gear meshes.

Geometry comes only from the part specs: the 15T:150T 48DP PA20 reducer
(MHA-PD knob shaft on the MHA-PD-06 disc) and the 12T 32DP PA20 feed pinion
(MHA-PD-10) on the purchased 32DP PA20 rack (MHA-PD-26). Each mesh is
checked at its assembled (datum) state over every manufactured profile
corner the spec prints (tip band x translation band): contact ratio at the
minimum outside diameters, positive backlash at the tight extreme, root
clearance, and the interference (undercut) limit. Loaded service
displacement is not part of these gates (user decision 2026-10-09, as on
main); the native assembly's interference check covers the built pose.

The feed pinion is a stock #8 form cut; its form is translated
rigidly outward by ``s`` along each gap bisector (the spec's RADIAL_SETTING);
translation keeps every flank normal, so against a straight rack it acts as
the untranslated involute with the rack and the tip both moved inward by the
radial part of that translation, s*cos(pi/N). The reducer pinion (stock #7)
and the disc (stock #1) are cut at standard depth, so they take the ordinary
external-gear formulas at the operating pressure angle.

The reducer's contact ratio has two tiers (user decision 2026-10-11): CR at
least 1.2 at the nominal centre, and at least 1.1 at the loose runout
extreme (the centre opened by the two tooth-space runouts). AGMA guidance
treats a contact ratio at or above about 1.1 as continuous action -- more
than one tooth pair in contact at handover -- which is enough for this slow,
hand-driven reducer; 1.2 remains the nominal design floor. Owner ruling
2026-11-24, audit part 2 question C3: "Yes, O.D. +0/-.0015." (MHA-PD-08's
15T tip), with 1.2 checked at the nominal centre and 1.1 at the runout
extreme the one gate over the set band, then "Print +0/-.0015 as ruled; the
gate is read at three places (1.100 passes)." At the band's top with the
smallest tips the runout extreme gives 1.0997, which reads 1.100.

The reducer's centre takes the ordinary fine-pitch set band, nominal to
+.002 in (pd_rack_pinion_spec.CENTRE_DISTANCE_WINDOW; owner ruling on #2034
x #2011). With C3's tips the nominal end gives CR 1.284 at the set centre
and 1.191 at the runout extreme; the far end, 43.845, gives 1.191 and
1.0997 (reads 1.100), the 1.1 gate's edge.
MHA-PD-00's trial mesh may move the plate .001 in below the nominal
(pd_rack_pinion_spec.CENTRE_DISTANCE_TRIAL_WINDOW; owner ruling 2026-11-24,
audit part 2 question C1): reducer_trial_low_mesh holds every gate there.

Finite-profile bound (not a gate). These formulas take the ideal involutes.
Over the active profile at the printed corners, the disc cut by the stock
#1 (135T) cutter translated 3.959 to 3.979 mm is at most 0.23 um fuller than
the ideal 150T involute (same pitch thickness) and relieved toward the tip,
by 1.2 to 2.2 um at the tip. The 15T pinion, cut by the stock #7 (14T)
cutter translated 0.261 to 0.271 mm, is at most 1.05 um fuller just below
the pitch circle and relieved by 8.6 to 11.7 um at the tip. Hence: backlash
loses at most about 1.3 um (normal) to the extra material; the ideal
interference check is conservative, since relief only removes metal at
unchanged tip radii; and the contact ratios are computed on the ideal
involute, so the relieved pinion tip carries little load at handover.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import math

import pd_feed_rack_spec as rack
import pd_rack_pinion_spec as disc
import pd_transgear_feed_pinion_spec as feed
import pd_transgear_knob_shaft_spec as knob

MM_PER_IN = 25.4
# AGMA's recommended minimum transverse contact ratio for spur gears.
CONTACT_RATIO_FLOOR = 1.2
# The reducer's loose runout extreme: continuous action for a slow,
# hand-driven reducer (user decision 2026-10-11; see the module docstring).
RUNOUT_CONTACT_RATIO_FLOOR = 1.1
# The feed pinion on the bought rack, at the datum set band: owner ruling
# 2026-12-02 (Pedro, Q51 B), the rack's contact-ratio floor 1.2 -> 1.162,
# what MHA-PD-10's depth of cut at the table's milled row (.0680-.0700)
# gives at the loose datum (1.16213), compared unrounded; the statistical
# gate on the feel set (pd_paper_drive_assembly_steps, C-02) reads 1.113
# there.
RACK_CONTACT_RATIO_FLOOR = 1.162
# The rack mesh's existing physical gate (pd_paper_drive_assembly_steps).
RACK_ROOT_CLEARANCE_FLOOR_MM = 0.25
# AGMA fine-pitch standard clearance, 0.200/P + 0.002 in, at the reducer's
# 48DP: 0.00617 in.
REDUCER_ROOT_CLEARANCE_FLOOR_MM = (
    0.200 / disc.DIAMETRAL_PITCH + 0.002
) * MM_PER_IN


def _inv(angle: float) -> float:
    return math.tan(angle) - angle


@dataclass(frozen=True)
class MeshCheck:
    """One mesh's closed-form numbers at its worst manufactured corners."""

    label: str
    contact_ratio_min: float
    backlash_mm: tuple[float, float]
    root_clearance_min_mm: float
    root_clearance_floor_mm: float
    interference_margin_min_mm: float
    # CR at the loose runout extreme; None where contact_ratio_min is
    # already taken there (the rack mesh).
    runout_contact_ratio_min: float | None = None
    # The floor contact_ratio_min is held to; None where only the runout
    # extreme is gated (the reducer away from its nominal centre, C3).
    contact_ratio_floor: float | None = CONTACT_RATIO_FLOOR

    def failures(self) -> list[str]:
        # Every gate below is an ordered comparison, which NaN passes; an
        # undefined number is a failure, never a pass.
        values = {
            "contact ratio": self.contact_ratio_min,
            "tight backlash": self.backlash_mm[0],
            "loose backlash": self.backlash_mm[1],
            "root clearance": self.root_clearance_min_mm,
            "root clearance floor": self.root_clearance_floor_mm,
            "interference margin": self.interference_margin_min_mm,
        }
        if self.runout_contact_ratio_min is not None:
            values["runout contact ratio"] = self.runout_contact_ratio_min
        problems = [
            f"{name} is not a finite number ({value!r})"
            for name, value in values.items() if not math.isfinite(value)
        ]
        if problems:
            return problems
        if (self.contact_ratio_floor is not None
                and self.contact_ratio_min < self.contact_ratio_floor):
            problems.append(
                f"contact ratio {self.contact_ratio_min:.3f} < {self.contact_ratio_floor}"
            )
        # Read at three places, as reported: owner ruling 2026-11-24, audit
        # part 2 question C3, "Print +0/-.0015 as ruled; the gate is read at
        # three places (1.100 passes)." (the band-top corner is 1.0997).
        if (self.runout_contact_ratio_min is not None
                and round(self.runout_contact_ratio_min, 3) < RUNOUT_CONTACT_RATIO_FLOOR):
            problems.append(
                f"runout-extreme contact ratio {self.runout_contact_ratio_min:.3f} < "
                f"{RUNOUT_CONTACT_RATIO_FLOOR}"
            )
        if self.backlash_mm[0] <= 0.0:
            problems.append(f"backlash {self.backlash_mm[0]:.4f} mm at the tight extreme")
        if self.root_clearance_min_mm < self.root_clearance_floor_mm:
            problems.append(
                f"root clearance {self.root_clearance_min_mm:.3f} < "
                f"{self.root_clearance_floor_mm:.3f} mm"
            )
        if self.interference_margin_min_mm < 0.0:
            problems.append(
                f"tip reaches {-self.interference_margin_min_mm:.3f} mm past the "
                "interference point"
            )
        return problems

    def require(self) -> MeshCheck:
        problems = self.failures()
        if problems:
            raise ValueError(f"{self.label}: " + "; ".join(problems))
        return self

    @property
    def summary(self) -> str:
        low, high = self.backlash_mm
        runout = (
            "" if self.runout_contact_ratio_min is None
            else f" ({self.runout_contact_ratio_min:.3f} at the runout extreme)"
        )
        return (
            f"{self.label}: CR {self.contact_ratio_min:.3f} min{runout}, backlash "
            f"{low:.3f}..{high:.3f}, root clearance {self.root_clearance_min_mm:.3f}, "
            f"interference margin {self.interference_margin_min_mm:.3f}"
        )


# --- Feed pinion on the purchased rack ------------------------------------------
_FEED_PA = math.radians(feed.PRESSURE_ANGLE_DEG)


def feed_rack_axis_distance_mm(backlash_mm: float, translation_mm: float) -> float:
    """Pinion axis to rack pitch line at a tooth-centred datum backlash.

    The spec's translated-form law (pd_transgear_feed_pinion_spec):
    b = 2(H - r)tan(a) - 2s*sin(a + pi/N)/cos(a).
    """
    return feed.PITCH_DIA / 2.0 + (
        backlash_mm
        + 2.0 * translation_mm * math.sin(_FEED_PA + math.pi / feed.TEETH)
        / math.cos(_FEED_PA)
    ) / (2.0 * math.tan(_FEED_PA))


def _rack_contact(profile, axis_distance_mm: float) -> tuple[float, float, float]:
    """(approach, recess, rack working depth) along the line of action, mm."""
    radius = feed.PITCH_DIA / 2.0
    base = radius * math.cos(_FEED_PA)
    shift = profile.radial_translation_mm * math.cos(math.pi / feed.TEETH)
    tip = profile.blank_radius_mm - shift
    depth = rack.ADDENDUM - (axis_distance_mm - shift - radius)
    approach = math.sqrt(tip**2 - base**2) - radius * math.sin(_FEED_PA)
    recess = min(depth / math.sin(_FEED_PA), radius * math.sin(_FEED_PA))
    return approach, recess, depth


def feed_rack_mesh(
    backlash_band_mm: tuple[float, float] = feed.RACK_BACKLASH_RANGE,
    extra_opening_mm: float = 0.0,
) -> MeshCheck:
    """The rack mesh over the datum backlash band and every printed corner.

    ``extra_opening_mm`` adds a set opening to the loose end (the latch
    pin's drop when it is set with travel left).
    """
    low, high = backlash_band_mm
    if not all(math.isfinite(value) for value in (low, high, extra_opening_mm)):
        raise ValueError("feed rack mesh inputs must be finite")
    radius = feed.PITCH_DIA / 2.0
    pitch = math.pi * feed.MODULE_MM * math.cos(_FEED_PA)
    interference_depth = radius * math.sin(_FEED_PA) ** 2
    ratios, clearances, margins = [], [], []
    for profile in feed.manufactured_profiles():
        s = profile.radial_translation_mm
        tight = feed_rack_axis_distance_mm(low, s)
        loose = feed_rack_axis_distance_mm(high, s) + extra_opening_mm
        approach, recess, _depth = _rack_contact(profile, loose)
        ratios.append((approach + recess) / pitch)
        _approach, _recess, depth = _rack_contact(profile, tight)
        margins.append(interference_depth - depth)
        clearances.append(min(
            tight - rack.ADDENDUM - profile.root_radius_max_mm,
            tight + rack.DEDENDUM - profile.blank_radius_mm,
        ))
    return MeshCheck(
        "feed pinion on rack",
        min(ratios),
        (low, high),
        min(clearances),
        RACK_ROOT_CLEARANCE_FLOOR_MM,
        min(margins),
        contact_ratio_floor=RACK_CONTACT_RATIO_FLOOR,
    )


def feed_rack_contact_half_width_mm(
    backlash_band_mm: tuple[float, float] = feed.RACK_BACKLASH_RANGE,
) -> float:
    """Largest rack-X reach of a contact point either side of the pitch point.

    The path of contact projected on the rack: the longer of approach and
    recess times cos(a), over every corner, at the tight end where the
    recess is longest. The feed reverses, so both sides take the larger.
    """
    reach = 0.0
    for profile in feed.manufactured_profiles():
        tight = feed_rack_axis_distance_mm(backlash_band_mm[0], profile.radial_translation_mm)
        approach, recess, _depth = _rack_contact(profile, tight)
        reach = max(reach, max(approach, recess) * math.cos(_FEED_PA))
    return reach


# --- Knob pinion : disc reducer -------------------------------------------------
_REDUCER_PA = math.radians(disc.PRESSURE_ANGLE_DEG)


def _operating_angle(centre_distance_mm: float) -> float:
    base_sum = (knob.PITCH_DIA + disc.PITCH_DIA) / 2.0 * math.cos(_REDUCER_PA)
    return math.acos(base_sum / centre_distance_mm)


def reducer_contact_ratio(
    centre_distance_mm: float, pinion_tip_mm: float, disc_tip_mm: float
) -> float:
    angle = _operating_angle(centre_distance_mm)
    pinion_base = knob.PITCH_DIA / 2.0 * math.cos(_REDUCER_PA)
    disc_base = disc.PITCH_DIA / 2.0 * math.cos(_REDUCER_PA)
    path = (
        math.sqrt(pinion_tip_mm**2 - pinion_base**2)
        + math.sqrt(disc_tip_mm**2 - disc_base**2)
        - centre_distance_mm * math.sin(angle)
    )
    return path / (math.pi * disc.MODULE_MM * math.cos(_REDUCER_PA))


def reducer_backlash_mm(
    centre_distance_mm: float, pinion_thickness_mm: float, disc_thickness_mm: float
) -> float:
    """Circular backlash on the operating pitch circles."""
    angle = _operating_angle(centre_distance_mm)
    scale = math.cos(_REDUCER_PA) / math.cos(angle)
    pinion_r, disc_r = knob.PITCH_DIA / 2.0, disc.PITCH_DIA / 2.0
    involute = 2.0 * (_inv(_REDUCER_PA) - _inv(angle))
    pinion_w = pinion_r * scale * (pinion_thickness_mm / pinion_r + involute)
    disc_w = disc_r * scale * (disc_thickness_mm / disc_r + involute)
    return 2.0 * math.pi * pinion_r * scale / knob.TEETH - pinion_w - disc_w


def reducer_runout_shift_mm() -> float:
    """Worst centre change from tooth-space runout: each eccentricity is TIR/2."""
    return (knob.TOOTH_SPACE_RUNOUT_TIR_MM + disc.TOOTH_SPACE_RUNOUT_TIR_MM) / 2.0


def reducer_mesh(centre_distance_mm: float = disc.CENTRE_DISTANCE) -> MeshCheck:
    """The reducer at its assembled centre over every printed corner.

    Contact ratio at the minimum tips, at the nominal centre and at the
    loose runout extreme (two tiers); backlash at the runout-shifted centres with the thickest and thinnest printed teeth;
    root clearance and the interference points at the tight centre with the
    largest tips.
    """
    if not math.isfinite(centre_distance_mm):
        raise ValueError("reducer centre distance must be finite")
    pinions = knob.manufactured_profiles()
    discs = disc.manufactured_profiles()
    shift = reducer_runout_shift_mm()
    tight, loose = centre_distance_mm - shift, centre_distance_mm + shift
    pinion_tip_min = min(p.blank_radius_mm for p in pinions)
    disc_tip_min = min(p.blank_radius_mm for p in discs)
    pinion_tip_max = max(p.blank_radius_mm for p in pinions)
    disc_tip_max = max(p.blank_radius_mm for p in discs)
    pinion_t = [p.pitch_tooth_thickness_mm for p in pinions]
    disc_t = [p.pitch_tooth_thickness_mm for p in discs]
    backlash = (
        reducer_backlash_mm(tight, max(pinion_t), max(disc_t)),
        reducer_backlash_mm(loose, min(pinion_t), min(disc_t)),
    )
    clearance = min(
        tight - pinion_tip_max - max(p.root_radius_max_mm for p in discs),
        tight - disc_tip_max - max(p.root_radius_max_mm for p in pinions),
    )
    # The other gear's tip must meet the line of action outside this gear's
    # base-circle tangency point, so contact stays on the involute.
    angle = _operating_angle(tight)
    line = tight * math.sin(angle)
    pinion_base = knob.PITCH_DIA / 2.0 * math.cos(_REDUCER_PA)
    disc_base = disc.PITCH_DIA / 2.0 * math.cos(_REDUCER_PA)
    margin = min(
        line - math.sqrt(disc_tip_max**2 - disc_base**2),
        line - math.sqrt(pinion_tip_max**2 - pinion_base**2),
    )
    return MeshCheck(
        f"{knob.TEETH}T:{disc.TEETH}T reducer",
        reducer_contact_ratio(centre_distance_mm, pinion_tip_min, disc_tip_min),
        backlash,
        clearance,
        REDUCER_ROOT_CLEARANCE_FLOOR_MM,
        margin,
        reducer_contact_ratio(loose, pinion_tip_min, disc_tip_min),
    )


def reducer_band_meshes() -> tuple[MeshCheck, MeshCheck]:
    """The reducer at both ends of its set band: 1.2 at the nominal end, the
    runout extreme's 1.1 the one contact-ratio gate at the top (owner ruling
    2026-11-24, audit part 2 question C3)."""
    low, high = disc.CENTRE_DISTANCE_WINDOW
    top = reducer_mesh(high)
    return reducer_mesh(low), replace(
        top, label=f"{top.label} at +{high - low:.3f}", contact_ratio_floor=None
    )


def reducer_trial_low_mesh() -> MeshCheck:
    """The reducer at the lowest centre the trial mesh may move the plate to
    (the top of that window is the set band's own)."""
    low = disc.CENTRE_DISTANCE_TRIAL_WINDOW[0]
    mesh = reducer_mesh(low)
    return replace(mesh, label=f"{mesh.label} at {low - disc.CENTRE_DISTANCE:+.3f}")
