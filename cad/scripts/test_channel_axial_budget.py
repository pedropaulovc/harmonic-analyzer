"""Offline contract: every rocker arm is located along the bank by its own
connecting rod (#3114, owner ruling 2026-11-18; #743 L20 d').

The rod is flat: its ring rides the cam and its fork straddles the arm in one
plane (rocker_bank_layout.ARM_MID_DZ is cam_plane.CAM_MID_DZ). The ring, at
the original's .170, slides between the two tooth discs of its cam slot, so
the slot locates the rod; the arm floats on the pivot shaft and its strap
follows the fork. The cam bank's build-up puts each slot up to about 0.45 off
its nominal station, and the arm goes with it: the hubs are shorter than the
pitch so that no arm, and no run of arms, is held off its rod, and the
bracket ears stand clear of the end arms. The two banks are laid out by
separate modules; only a test sees both, so the cross-bank budget lives here.
"""

from __future__ import annotations

import pytest

import cam_plane
import ch_amplitude_bar_spec as bar
import ch_channel_lever_spec as lever
import ch_connecting_rod_spec as rod
import ch_keeper_fitup as fitup
import ch_rocker_arm_spec as arm
import cylinder_bank_layout as bank
import dt_cylinder_gear_spec as gear
import rocker_bank_layout as rocker
import sh_vn_pivot_pin_rod_spec as pin
import ch_channel_assembly_sheet as sheet
import ch_channel_assembly_steps as steps


def _slot_centre_band(j: int) -> tuple[float, float]:
    """(south, north) deviation of cam slot j's centre from its nominal
    station: the cam bank accumulated from its south datum, the slot centre
    being south datum + sum(T0..Tj-1) + (Tj - FWj)/2."""
    datum = sum(bank.DATUM_CHAIN_STACK.values())
    upper, lower = bank.partial_stack_band(j)
    half_slot = (gear.FACE_WIDTH_TOLERANCE_MM + gear.OVERALL_THICKNESS_BAND[0]) / 2.0
    return -datum + lower - half_slot, datum + upper + half_slot


def _carry() -> float:
    """How far a hub's mid-plane may stand off its rod's ring mid-plane with
    every float centred: the rod's printed locations (#982: the ring's near
    face, the near tine and the slot, all from the fork's datum face, and the
    ring's thickness) and half the strap-to-hub symmetry zone."""
    ring_offset = rod.RING_FACE_BAND[0] + rod.RING_THICKNESS_BAND[0] / 2.0
    slot_offset = rod.TINE_BAND[0] + rod.FORK_SLOT_BAND[0] / 2.0
    return ring_offset + slot_offset + arm.STRAP_HUB_SYMMETRY / 2.0


def _float() -> tuple[float, float]:
    """(least, most) play each side between a cam slot and its arm: the
    ring's in the slot plus the fork's on the strap."""
    slot_max = (
        gear.OVERALL_THICKNESS
        + gear.OVERALL_THICKNESS_BAND[0]
        - (gear.FACE_WIDTH - gear.FACE_WIDTH_TOLERANCE_MM)
    )
    ring_min = rod.RING_THICKNESS + rod.RING_THICKNESS_BAND[1]
    ring = (bank.RING_SLOT_MARGIN / 2.0, (slot_max - ring_min) / 2.0)
    fork = (
        pin.BUDGET["side_clearance_min"] / 2.0,
        pin.BUDGET["side_clearance_max"] / 2.0,
    )
    return ring[0] + fork[0], ring[1] + fork[1]


def _follow_band(j: int) -> tuple[float, float]:
    """(south, north) farthest hub j's mid-plane stands off its nominal
    station while its arm follows its rod."""
    south, north = _slot_centre_band(j)
    reach = _carry() + _float()[1]
    return south - reach, north + reach


def _slot_spacing_min(n: int) -> float:
    """Least distance between the centres of two cam slots n stations apart:
    sum(Ti..Tk-1) + (Tk - Ti)/2 - (FWk - FWi)/2, every gear thin and the two
    face widths opposed."""
    return (
        n * (gear.OVERALL_THICKNESS + gear.OVERALL_THICKNESS_BAND[1])
        - gear.FACE_WIDTH_TOLERANCE_MM
    )


def test_the_arm_plane_is_the_cam_plane() -> None:
    assert rocker.ARM_MID_DZ == cam_plane.CAM_MID_DZ  # one nominal plane


def test_the_ring_is_the_originals_and_slides_in_its_cam_slot() -> None:
    # Owner ruling 2026-11-18: ring about .170, shank about .138 (.13 at the
    # sheet's two places).
    assert rod.RING_THICKNESS == pytest.approx(0.170 * 25.4)
    assert rod.SHANK_THICKNESS == pytest.approx(0.13 * 25.4)
    assert rod.RING_FACE_BAND == rod.RING_THICKNESS_BAND == (0.0508, -0.0508)
    # The thinnest slot passes the thickest ring with the running floor, and
    # the shank is never proud of the ring.
    assert bank.SLOT_MIN == pytest.approx(4.5466)
    assert bank.RING_SLOT_MARGIN == pytest.approx(0.1778)
    assert bank.RING_SLOT_MARGIN >= bank.RUNNING_FLOOR == rocker.RUNNING_FLOOR
    assert min(rod.SHANK_INSIDE_RING_MIN) > 0.0
    assert _float() == pytest.approx((0.1524, 0.3556))
    assert _carry() == pytest.approx(0.2032)


def test_the_rocker_bank_is_not_preloaded() -> None:
    for gone in (
        "ROCKER_SPRING_SET",
        "ROCKER_PRELOAD",
        "STACK_L20_ACCEPT",
        "NORTH_WASHER_Z",
        "SOUTH_WASHER_Z",
    ):
        assert not hasattr(rocker, gone)
    assert arm.HUB_LENGTH_MAX < rocker.PITCH
    assert rocker.HUB_GAP == pytest.approx(0.5588)


def test_the_worst_station_is_mid_bank() -> None:
    spread = {j: _slot_centre_band(j) for j in range(bank.COUNT)}
    worst = max(spread, key=lambda j: spread[j][1] - spread[j][0])
    assert worst == 12
    assert spread[worst] == pytest.approx((-0.4543, 0.4543), abs=1e-4)
    assert _follow_band(worst) == pytest.approx((-1.0131, 1.0131), abs=1e-4)


@pytest.mark.parametrize("j", range(bank.COUNT - 1))
def test_neighbouring_hubs_clear_with_each_arm_centred_on_its_rod(j: int) -> None:
    """With each arm centred in its rod's play, the printed locations alone
    never bring two neighbouring hubs together."""
    clearance = _slot_spacing_min(1) - 2.0 * _carry() - arm.HUB_LENGTH_MAX
    assert clearance == pytest.approx(0.0254)
    assert clearance > 0.0


@pytest.mark.parametrize("n", range(1, bank.COUNT))
def test_no_run_of_hubs_holds_a_rod_off_its_cam_slot(n: int) -> None:
    """Two arms n stations apart, with the n - 1 between them, closed up hub
    on hub at the hubs' longest: the run still fits between the two rods'
    windows with the running floor to spare, so the hubs never push a ring
    onto a tooth disc."""
    windows = _slot_spacing_min(n) - 2.0 * _carry() + 2.0 * _float()[0]
    run = n * arm.HUB_LENGTH_MAX
    assert windows - run >= rocker.RUNNING_FLOOR
    if n == 1:
        assert windows - run == pytest.approx(0.3302)


@pytest.mark.parametrize("j", range(bank.COUNT))
def test_every_rocker_follows_its_rod_inside_the_hub_gaps_and_the_ears(j: int) -> None:
    south, north = _follow_band(j)
    if j == 0:
        assert -south <= rocker.END_ARM_FOLLOW_MAX
        assert -south == pytest.approx(0.7099, abs=1e-4)
    if j == bank.COUNT - 1:
        assert north <= rocker.END_ARM_FOLLOW_MAX
        assert north == pytest.approx(0.8353, abs=1e-4)
    # The bar leans from its lever down to the rocker it rides; over the top
    # notch's depth the lean closes a cheek on the lever plate.
    assert _cheek_closure(j) < CHEEK_CLOSURE_LIMIT


# The bar slides on its pin across the lever plate, so its top notch closes
# on the plate only when the lean over the notch's depth spends the notch's
# least float: the least notch (.124, +.007/0) less the thickest plate (.118
# +.002/-.004), .004. Past it a cheek rubs the plate as the lever rocks on the
# pin (check register test-channel-axial-budget).
CHEEK_CLOSURE_LIMIT = bar.TOP_NOTCH_WIDTH + bar.TOP_NOTCH_WIDTH_BAND[1] - (
    lever.LEVER_THICKNESS + lever.LEVER_THICKNESS_BAND[0]
)  # 0.1016
# Foot notch least float on the thickest rocker strap: .104 (+0.006/0) less
# .099 (.098 ±.001) = .005 (0.1270 mm). Same lean-closure check at the foot end
# (#3332: 20 long MHA-CH-02 hubs at .3000-.3010 plus rocker follow).
FOOT_CHEEK_CLOSURE_LIMIT = bar.BOTTOM_NOTCH_WIDTH + bar.BOTTOM_NOTCH_WIDTH_BAND[1] - (
    arm.ARM_THICKNESS + arm.ARM_THICKNESS_BAND[0]
)  # 0.1270


def _bar_end_offset_max(j: int) -> float:
    """Worst-case Z offset between rocker arm j and channel lever j, booking
    the full 20-hub lever stack at HUB_LENGTH_BAND (.3000-.3010, ch_keeper_fitup),
    the arm's follow, the lever plate offset, and both bar notch ledges."""
    south, north = _follow_band(j)
    lever_low, lever_high = fitup.LEVER_STATION_OFFSET_MM
    notches = (
        2.0 * bar.NOTCH_OFFSET_TOLERANCE_MM
        + max(bar.TOP_NOTCH_WIDTH_BAND[0], bar.BOTTOM_NOTCH_WIDTH_BAND[0]) / 2.0
    )
    return (
        max(north - lever_low, lever_high - south)
        + lever.PLATE_OFFSET_TOLERANCE
        + notches
    )


def _cheek_closure(j: int) -> float:
    """The lean's closure over the top notch at station j, every band at its
    worst and no credit for either notch's float."""
    return _bar_end_offset_max(j) / bar.TOP_PIN_Y * bar.TOP_NOTCH_HEIGHT


def _foot_cheek_closure(j: int) -> float:
    """The lean's closure over the foot notch at station j, every band at its
    worst and no credit for either notch's float."""
    return _bar_end_offset_max(j) / bar.TOP_PIN_Y * bar.BOTTOM_NOTCH_HEIGHT


def test_the_bar_lean_books_the_lever_bank_and_closes_no_cheek() -> None:
    """Fit audit 2026-11-23 (second pass) found the lean booked from the
    rocker's follow alone, against RUNNING_FLOOR / 4; with the levers' float
    between the keeper lugs (20 hubs at HUB_LENGTH_BAND .3000-.3010) it is
    booked here against both the top and foot notches (#3332)."""
    assert fitup.LEVER_HUB_LENGTH_MM == (
        lever.HUB_LENGTH + lever.HUB_LENGTH_BAND[1],
        lever.HUB_LENGTH + lever.HUB_LENGTH_BAND[0],
    )
    # Long hubs strictly widen adjacent lever pitch, so pitch_min = HUB_LENGTH
    # is the conservative limit for sh_vn_pivot_pin_bar_spec.joint_budget.
    assert lever.HUB_LENGTH + lever.HUB_LENGTH_BAND[0] > lever.HUB_LENGTH
    assert CHEEK_CLOSURE_LIMIT == pytest.approx(0.1016)
    closures = [_cheek_closure(j) for j in range(bank.COUNT)]
    worst = max(range(bank.COUNT), key=closures.__getitem__)
    assert worst == 12
    assert closures[worst] == pytest.approx(0.0330, abs=1e-4)
    assert closures[worst] < CHEEK_CLOSURE_LIMIT
    assert FOOT_CHEEK_CLOSURE_LIMIT == pytest.approx(0.1270)
    foot_closures = [_foot_cheek_closure(j) for j in range(bank.COUNT)]
    assert foot_closures[worst] == pytest.approx(0.0056, abs=1e-4)
    assert all(closure < FOOT_CHEEK_CLOSURE_LIMIT for closure in foot_closures)


def test_the_end_hubs_never_reach_their_ears() -> None:
    south, north = rocker.END_CLEARANCE_MIN
    # The south ear at the span's ±.005 (D20) on the north ear's .010 DRO
    # window (MHA-DT-00 row 5, Codjiflo 3550-r5).
    assert (south, north) == pytest.approx((0.5284, 0.2490), abs=1e-4)
    assert min(south, north) >= rocker.RUNNING_FLOOR
    assert rocker.END_FLOAT == pytest.approx((1.6764, 1.27))
    # The same from this test's own stack, the ear at its locate band.
    for j, standoff, locate in (
        (0, rocker.SOUTH_EAR_STANDOFF, rocker.EAR_LOCATE_BAND[0]),
        (bank.COUNT - 1, rocker.NORTH_EAR_STANDOFF, rocker.EAR_LOCATE_BAND[1]),
    ):
        reach = max(abs(v) for v in _follow_band(j)) if j else -_follow_band(j)[0]
        assert standoff - locate - reach - arm.HUB_LENGTH_MAX / 2.0 >= rocker.RUNNING_FLOOR


def test_the_end_bars_never_reach_the_ears() -> None:
    """The end amplitude bar straddles its strap and floats in its foot
    notch; it stays off the ear its arm faces with the floor and the spare."""
    foot_float = (
        bar.BOTTOM_NOTCH_WIDTH
        + bar.BOTTOM_NOTCH_WIDTH_BAND[0]
        - (arm.ARM_THICKNESS + arm.ARM_THICKNESS_BAND[1])
    ) / 2.0
    for j, standoff, locate in (
        (0, rocker.SOUTH_EAR_STANDOFF, rocker.EAR_LOCATE_BAND[0]),
        (bank.COUNT - 1, rocker.NORTH_EAR_STANDOFF, rocker.EAR_LOCATE_BAND[1]),
    ):
        south, north = _follow_band(j)
        # The strap, not the hub: the symmetry zone is out of this chain.
        strap = (-south if j == 0 else north) - arm.STRAP_HUB_SYMMETRY / 2.0
        bar_face = (
            strap + foot_float + bar.NOTCH_OFFSET_TOLERANCE_MM + bar.BAR_WIDTH / 2.0
        )
        assert standoff - locate - bar_face >= rocker.RUNNING_FLOOR + rocker.MARGIN_SPARE
    assert rocker.BAR_TO_EAR == pytest.approx(
        rocker.NORTH_EAR_STANDOFF - bar.BAR_WIDTH / 2.0
    )


# Who answers for each term of an end hub's air (MHA-CH-00, the leaf of
# setting table row 1): a part checked loose against its drawing before it is
# fitted (MHA-CH-00 parts-kitted; each MHA-DT-12 at MHA-DT-00 8A, the 20-gear
# stack at 8G), a setting the fitter makes and the end-hub block makes again
# (the left bracket at MHA-DT-00 10B-10F, the right ear's span at MHA-CH-00
# south-bracket-span-set), the bank's datum, checked at MHA-DT-00 8W-8Y while
# the bank is still open and re-set from 8S there if it fails (owner ruling
# 2026-12-06, #4192, option b), or nominal geometry.
KITTED = "kitted part"
FITTER_SET = "fitter's setting"
DATUM_CHECKED = "bank datum, checked at MHA-DT-00"
NOMINAL = "nominal geometry"
# The end-hub block's step that makes each fitter's setting again.
REMADE_BY = {
    "left bracket ear set": "hub-bracket-reset",
    "right ear span": "hub-span-to-upper-limit",
}
END_AIR_CLASS = {
    "ear standoff": NOMINAL,
    "half hub, nominal": NOMINAL,
    "ring play in its slot, nominal": NOMINAL,
    "fork play on its strap, nominal": NOMINAL,
    "ITEM 9 hub length": KITTED,
    "ITEM 9 strap position to the hub": KITTED,
    "ITEM 9 arm thickness": KITTED,
    "ITEM 10 ring face position": KITTED,
    "ITEM 10 ring thickness, carry": KITTED,
    "ITEM 10 ring thickness, play": KITTED,
    "ITEM 10 tine wall": KITTED,
    "ITEM 10 fork slot width, carry": KITTED,
    "ITEM 10 fork slot width, play": KITTED,
    "MHA-DT-12 thickness, slot centre": KITTED,
    "MHA-DT-12 thickness, slot play": KITTED,
    "MHA-DT-12 face width, slot centre": KITTED,
    "MHA-DT-12 face width, slot play": KITTED,
    "MHA-DT-12 stack to the end slot": KITTED,
    "left bracket ear set": FITTER_SET,
    "bank datum, front pedestal set": DATUM_CHECKED,
    "bank datum, MHA-DT-26 as miced": DATUM_CHECKED,
    "right ear span": FITTER_SET,
}


def _end_air_terms(j: int) -> dict[str, float]:
    """Every term of end hub j's worst-case air to its ear, each band at the
    limit that closes it, as a signed contribution (mm)."""
    north = j == bank.COUNT - 1
    upper, lower = bank.partial_stack_band(j)
    terms = {
        "ear standoff": rocker.NORTH_EAR_STANDOFF if north else rocker.SOUTH_EAR_STANDOFF,
        "left bracket ear set": -rocker.NORTH_EAR_LOCATE_BAND,
        "bank datum, front pedestal set": -bank.FRONT_STRAP_LOCATE_BAND,
        "bank datum, MHA-DT-26 as miced": -bank.MIC_RESIDUAL,
        "MHA-DT-12 stack to the end slot": -(upper if north else -lower),
        "MHA-DT-12 face width, slot centre": -gear.FACE_WIDTH_TOLERANCE_MM / 2.0,
        "MHA-DT-12 thickness, slot centre": -gear.OVERALL_THICKNESS_BAND[0] / 2.0,
        "ITEM 10 ring face position": -rod.RING_FACE_BAND[0],
        "ITEM 10 ring thickness, carry": -rod.RING_THICKNESS_BAND[0] / 2.0,
        "ITEM 10 tine wall": -rod.TINE_BAND[0],
        "ITEM 10 fork slot width, carry": -rod.FORK_SLOT_BAND[0] / 2.0,
        "ITEM 9 strap position to the hub": -arm.STRAP_HUB_SYMMETRY / 2.0,
        "ring play in its slot, nominal": -(
            gear.OVERALL_THICKNESS - gear.FACE_WIDTH - rod.RING_THICKNESS
        )
        / 2.0,
        "MHA-DT-12 thickness, slot play": -gear.OVERALL_THICKNESS_BAND[0] / 2.0,
        "MHA-DT-12 face width, slot play": -gear.FACE_WIDTH_TOLERANCE_MM / 2.0,
        "ITEM 10 ring thickness, play": rod.RING_THICKNESS_BAND[1] / 2.0,
        "fork play on its strap, nominal": -(rod.FORK_SLOT_WIDTH - arm.ARM_THICKNESS) / 2.0,
        "ITEM 10 fork slot width, play": -rod.FORK_SLOT_BAND[0] / 2.0,
        "ITEM 9 arm thickness": arm.ARM_THICKNESS_BAND[1] / 2.0,
        "half hub, nominal": -arm.HUB_LENGTH / 2.0,
        "ITEM 9 hub length": -arm.HUB_LENGTH_BAND[0] / 2.0,
    }
    if not north:
        # The right ear is set off the left one to the span, at its band.
        terms["right ear span"] = -rocker.EAR_SPAN_BAND
    return terms


@pytest.mark.parametrize("j", (0, bank.COUNT - 1))
def test_every_end_air_term_is_kitted_set_checked_or_nominal_and_the_leaf_passes(
    j: int,
) -> None:
    """MHA-CH-00's end-hub block exits on this: every term of the end air is
    named and classified (an unclassified term fails), the named terms sum to
    the air this module's own stack gives (a term added to the stack and not
    named here fails), and with every kitted part at its worst limit, the
    bank's datum at the far edge of what MHA-DT-00's datum check accepts and
    every setting made at the far edge of its band the hub passes the leaf of
    setting table row 1. So a failure after the kit and the datum check is a
    bracket setting made outside its band, which the block makes again."""
    terms = _end_air_terms(j)
    unclassified = set(terms) - set(END_AIR_CLASS)
    assert not unclassified, f"unclassified end-air terms: {sorted(unclassified)}"
    side = 0 if j == 0 else 1
    standoff = (rocker.SOUTH_EAR_STANDOFF, rocker.NORTH_EAR_STANDOFF)[side]
    south, north = _follow_band(j)
    toward_ear = -south if j == 0 else north
    air = standoff - rocker.EAR_LOCATE_BAND[side] - toward_ear - arm.HUB_LENGTH_MAX / 2.0
    assert sum(terms.values()) == pytest.approx(air, abs=1e-9)
    # Every band of a kitted part or a setting closes the air, none opens it.
    for name, value in terms.items():
        if END_AIR_CLASS[name] != NOMINAL:
            assert value <= 0.0, name
    # The datum terms are exactly what MHA-DT-00 8W-8X read again (W within
    # the micrometer's residual, the front MHA-DT-02 inside row 2's edge-finder
    # band), and every fitter's setting is one the end-hub block makes again.
    datum = [-value for name, value in terms.items() if END_AIR_CLASS[name] == DATUM_CHECKED]
    assert sorted(datum) == sorted(bank.DATUM_CHAIN_STACK.values())
    for name in terms:
        if END_AIR_CLASS[name] == FITTER_SET:
            assert REMADE_BY[name] in steps.END_HUB_REMEDY, name
    leaf = sheet.END_HUB_LEAF_MM
    assert leaf == pytest.approx(0.009 * 25.4)
    assert air >= rocker.END_CLEARANCE_MIN[side] >= leaf
    # North, the tight end: .0109 from the bands, against the .009 leaf.
    if side:
        assert air == pytest.approx(0.2773, abs=1e-4)


def test_adjacent_channel_springs_clear_at_the_catalogue_maximum_od() -> None:
    # Every channel spring's axis lies in its station plane (z_j + ARM_MID_DZ,
    # build_ch_channel_assembly), so neighbours' coils stand one station pitch
    # apart across Z whatever their in-plane angle. At the 9432K31 catalogue
    # maximum coil OD (.250 +.008, owner ruling 2026-11-17, #3044) they keep
    # about 1.07 mm.
    import _config
    import ch_vn_channel_spring_installed_spec as spring

    pitch = _config.machine("channels", "station_pitch_mm")
    od_max = spring.SUPPLIER_COIL_OD_MM + spring.SUPPLIER_COIL_OD_TOLERANCE_MM
    assert pitch - od_max == pytest.approx(1.0668)
    assert pitch - od_max > 1.0
