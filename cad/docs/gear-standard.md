# Gear standard: why the replica cuts 20° inch-standard teeth

## Decision

Every gear in the replica uses a standard inch diametral pitch (DP) and a 20°
pressure angle (PA). These are anachronistic for a machine of the 1890s, and we
chose them on purpose so a hobby machinist can cut nearly every gear with a stock
involute cutter instead of making cutters for an odd pitch.

| Meshing domain | Parts | Tooth system |
|---|---|---|
| Cone and cylinder train | `dt-cone-tip-gear` T006, `dt-cone-gear` T012-T120, `dt-cylinder-gear` ×20 (120T), `dt-alignment-pinion` (32T) | 48DP, PA20, spur |
| Crossed crank pair | `dt-crank-pinion` (16T, straight), `dt-crank-drive-gear` (64T, straight teeth inclined 12.0247° right hand) | normal 24DP, normal PA20 |
| Paper-drive reducer | `pd-rack-pinion` (150T disc), `pd-transgear-knob-shaft` (integral 15T) | 48DP, PA20 (#1 and #7, added to the cone set) |
| Paper feed | `pd-transgear-feed-pinion` (12T), `pd-feed-rack` | 32DP, PA20 |
| Chain | crank and knob sprockets, 66 links | ANSI #25 |

The configured values live in [`../config/machine/gear_train.yaml`](../config/machine/gear_train.yaml)
and the part specs (`dt_cone_gear_spec.py`, `dt_crank_drive_gear_spec.py`,
`pd_rack_pinion_spec.py`, `pd_transgear_feed_pinion_spec.py`). This document
records why we chose them and what they change. The cutter plan that follows from
them is in [`machining-dfm.md`](./machining-dfm.md#cutter-plan).

## What the original used, and how sure we are

No source states the original's pitch or pressure angle. The previous model used
DP 49.82 and PA 14.5°, and neither value was measured:

- DP 49.82 came from one scaled measurement, a 62.2 mm cylinder-gear outside
  diameter read off a book photograph at low confidence, solved for the pitch of
  a standard 120-tooth gear: (120 + 2) / 2.449 in
  ([`../config/dimensions.yaml`](../config/dimensions.yaml), "Diametral pitch /
  module"). It reconciles a photo with a tooth count. Nobody listed 49.82 as a
  pitch.
- PA 14.5° was assumed as "period-typical; not stated anywhere" (same file,
  "Pressure angle").
- The paper drive's DP 38 and DP 30 teeth were scaled the same way.

The 14.5° assumption has good period support. Brown & Sharpe's *Practical
Treatise on Gearing* (7th edition, 1902; copyrights from 1886) builds its
involute rack with lines of pressure at 75½° to the radius, which is a 14½°
pressure angle ([archive.org scan](https://archive.org/details/treatisegear00browrich)).
Brown & Sharpe's 1904 catalogue sold involute cutters by whole-number diametral
pitch, eight cutters to a pitch (No. 1 for 135 teeth to a rack down to No. 8 for
12-13 teeth). Its list for the No. 3 gear-cutting machine runs through 36, 40
and 48 DP, the finer pitches made to order
([archive.org text](https://archive.org/stream/BrownAndSharpeMachineryAndTools1904Catalogue/Brown+and+Sharpe+Machinery+and+Tools+1904+Catalogue_djvu.txt),
catalogue pp. 262-265). A shop of the period would have cut a listed pitch, so
49.82 is best read as a measurement artefact; 48DP is itself a pitch Brown &
Sharpe offered at the time.

20° became the default much later. AGMA adopted 20° as its preferred normal
pressure angle in the early 1980s; the gains are load capacity and fewer teeth
before undercut
([Dengel, *Gear Solutions*, Sept. 2017](https://gearsolutions.com/departments/tooth-tips-under-pressure/)).
Fine-pitch inch stock gears are easy to find at 20°: Boston's
48DP 20° list includes the 120T Y48120, and SDP/SI lists 48DP 20° 32T and 120T
spurs ([Boston spur catalogue](https://www.altraliterature.com/-/media/Files/Literature/Brand/boston-gear/catalogs/p-1930-bg-sections/p-1930-bg_spur-gears.ashx),
[SDP/SI D820](https://sdp-si.com/D820/PDFS/Gears.pdf)). 14.5° cutters are still
sold ([Toolmex 14½° list](https://www.toolmex.com/catsearch/230/involute-gear-cutters-14-1-2-degree-pressure-angle/8)),
so pressure angle alone did not decide this. The tooth-count arithmetic below
did. A 20° gear cannot mesh with a 14.5° gear
([KHK](https://khkgears.net/new/gear_knowledge/gear-nomenclature/gears-with-a-pressure-angle-of-20-degrees.html)),
so the whole train changes together.

## Why 20° and standard pitches

### Stock cutters

At DP 49.82 no cutter was sold, so every form cutter would have been made in the
shop. At 48DP PA20 the ordinary eight-cutter ranges cover every cone from 12T to
120T, the 120T cylinder gears, the 32T alignment drum and the paper reducer. The
6T cone is the one gear left needing a cutter you make.

### Cutter-native teeth

A range cutter is ground to the tooth of the lowest count in its range: #8 for
12-13 teeth, #7 14-16, #6 17-20, #5 21-25, #4 26-34, #3 35-54, #2 55-134, #1
135 to a rack. The model draws every form-cut gear as the gap its stock cutter
makes, not as an ideal involute for its own tooth count. The 120T cylinder
gears carry the #2
form (55T reference), the 150T reducer disc the #1 form (135T), the 15T knob
pinion the #7 form (14T), the 32T alignment drum the #4 form (26T), the 16T crank
pinion the #7 form (14T), and the 64T crank gear the #2 form in its normal
section. Each cone is cut by the cutter for its own range at standard depth, so
the cutter's pitch line sits on the cone's pitch circle. Its blank is the AGMA
standard outside diameter, (N + 2)/DP, floored to 0.01 mm and cut down only
where the cutter's form would stop supporting the tip. The 6T cone is cut by
DT6-FORM1, a custom ground tool with its own sheet. The 12T feed pinion carries
the #8 form, and its hub is shaped so the cutter runs out clear; the 15T knob
pinion is cut straight through its face, its root above the journal.

### How the meshes are accepted

Each mesh gets the ordinary closed-form hand checks (`standard_mesh_checks`):
contact ratio, involute interference, backlash and root clearance, computed from
the printed tip and tooth-thickness limits of each gear and the booked range of
centre distance. The check uses each gear's ideal involute, which is the usual
shop approximation for range cutters; the SolidWorks assembly interference gate
checks the real flanks.

The tolerances are ordinary ones for a hobby build of an 1898 machine. Cone
blanks are OD +0/−0.05 mm and tooth thickness ±0.075 mm, and each cone and drum
is set up for tooth cutting within 0.05 mm TIR of its finished bore
(`dt_cone_gear_spec.py`; `cad/config/tolerances/cone_drum_oblique_mesh.yaml`). T006
keeps its own thin-only bands (thickness +0/−0.04 mm, OD +0/−0.02 mm), and
T012, T018 and T024 are thick-only (+0.075/−0 mm), which leaves them the
standard (N + 2)/DP blank (owner ruling 2026-11-22, #2473 option G). Close
running fits elsewhere use the ordinary H7/g6 class (`_fit_ream_h7.py`,
`_fit_close_running.py`).

The cone centre distance is not fixed. The operator sets it by feel at
assembly (owner direction 2026-11-11, #2365), so the gate is written for what
a feel set leaves (`cone_set_stack`, `dt_mesh_checks`,
`test_standard_mesh_checks`):

- No binding is what the feel set itself guarantees. Check 4 swings the set
  in until a gear just binds and holds it there and taps each pedestal in or
  out until the gears at its end just bind; check 5 then swings the set in
  until a gear just binds and eases it out in small steps to the first free
  run. No pair runs tighter than its own first bind, so at the tightest gear
  the backlash is at least zero (`cone_check` reports it; it is not a separate
  gate).
- Against coming loose, cones T012-T120 must reach a contact ratio of at least
  1.0 at the loosest centre a feel set leaves them: the highest first bind of
  any pair, opened by both gears' running runout. That loosest centre takes
  every pair to lie between the two pairs that hold the line; the holds are
  wherever the binds fall near each end, and a gear past a hold rides the
  line's extension, higher by its slope times the overhang. Whether that may
  let a gear come loose was asked on #2584: owner ruling 2026-11-14 (Pedro,
  option A) accepts it (dt-drive-train.yaml DT-08); MHA-DT-00 check 5C states
  it as a plain fact: a gear outside the two 4E binds may shake, and no gear
  may bind. The stack's contact ratio ≥ 1 holds for pairs
  between the holds; an end-side gear past a hold may run below it. No
  allowance is booked for it. Check 5A stops easing at the first free run, an
  observable stop; the ease is neither printed nor measured, and no number is
  booked for it (delegated ruling 2026-11-12, Main, following the owner's
  direction of 2026-11-11 on #2416; owner review
  [#2144](https://github.com/pedropaulovc/harmonic-analyzer/issues/2144),
  pending owner confirmation): the 0.04 mm allowance #2557 carried for it had
  no source. Nominal ratios at the loosest centre run from 1.07 (T012) up to
  about 1.20; T012 keeps a ratio of 1.0 for a further 0.04 mm of centre (REF).
- T006 is pending exception ruling #971. No full-depth six-tooth form reaches a contact
  ratio of 1 against the 20° 120T drum. Its DT6-FORM1 relief is gated at
  least 0.010 mm clear of every printed drum-tip path where the swing locks
  and at the loosest running centre, so the relief never holds the swing out
  further than the flanks do. Its contact ratio, 0.774 nominal and 0.765 at
  the printed corners, and its backlash where the swing locks (0.036 mm at the
  printed corners) are reference only: the 0.02 mm backlash of the
  2026-10-10 feeler set has no counterpart once the swing locks wherever no
  gear binds.
- The crank pair has a fixed centre. It must reach a contact ratio of at least
  1.0 at the nominal centre (1.088), and it is accepted by hand at assembly:
  MHA-DT-00 step 4J turns MHA-DT-07 a full revolution before the 16T is
  pinned, and if the teeth bind the 16T is recut, every tooth gap .004 in
  wider with the cutter moved sideways at the same depth (delegated ruling
  2026-11-17 on
  [#2481](https://github.com/pedropaulovc/harmonic-analyzer/issues/2481#issuecomment-6970972065),
  option B; precedent #2365 and #2416; the owner reviews it after the fact on
  [#2144](https://github.com/pedropaulovc/harmonic-analyzer/issues/2144);
  machinist exception DT-10 on MHA-DT-00). The mid-face closed form
  (`crank_mesh_stack.standard_check`) is
  still gated against binding at every printed corner; the per-station
  figures, which close by about 0.08 mm at the tightest whole-face corner,
  are reference. Its open-corner ratio is reference only.

Everything else these drive-train checks print is reference (REF): the
printed-corner contact ratios and the backlash at the loosest centre. A gear
that binds is cleared by easing the swing, never by stoning a tip.

The alignment pinion only meshes while the readout is zeroed, with the notches
set by eye. It must not bind; its contact ratio is reported, not gated.

The paper reducer has two mandatory contact-ratio gates, both at the minimum
printed tips: at least 1.2 at its nominal 43.794 mm centre (the standard
centre is 43.656 mm), and at least 1.1 at the loose runout extreme (the centre
opened by both tooth-space runouts). These are
`paper_drive_mesh_check.CONTACT_RATIO_FLOOR` and `RUNOUT_CONTACT_RATIO_FLOOR`
(user decision 2026-10-11); the centre comes from
`pd_rack_pinion_spec.CENTRE_DISTANCE`. The gates alone would allow
43.737-43.851, and 43.794 is that window's midpoint. The arm and plate are
match-drilled with that centre set to the standard fine-pitch band, nominal
to +.002 in (+0.0508/-0, `CENTRE_DISTANCE_WINDOW`; catalogue practice is
+0.002 in / -0), aimed mid-band. +0.050 is the radius of K's drawn setting
circle about S (`stock_form_quality.reducer_k_setting_diameter_mm`, Ø0.10).
The plate's B-referenced hole frames take that circle; S and the arm's
patterns keep the Ø0.050 reducer position zone. With the 15T's tips at
+0/-.0015 (owner ruling 2026-11-24, audit part 2 question C3), the gates
over the band are 1.2 at the nominal centre and 1.1 at the runout extreme,
read at three places (`paper_drive_mesh_check.reducer_band_meshes`): CR 1.284
and 1.191 at the runout extreme at the nominal end, 1.191 and 1.0997 (reads
1.100) at the far end, 43.845 (owner ruling on #2034 and #2011 for the band
and its mid-band aim; C3 for the gates).
MHA-PD-00's arm-plate-located step jig-bores it on the mill DRO after the
MHA-PD-23 pin is pressed: the arm trammed front up on its pivot bore and the
pin's shank in bore S, at the height the disc runs (the mesh's own plane), K set at mid-band
coordinates from S, each indicated true to a sweep under .0005. With
the plate still only clamped, the cluster and the knob shaft are slipped on and
the mesh is tried on a .001 in dial indicator (#2417): the knob shaft and the disc pressed
lightly together, the disc rocked, the plunger on the disc tooth next to the
15T. The acceptance, a shake that moves the needle and reads at most .008 in (owner
ruling 2026-11-24, audit part 2 question C2; no floor prints), has for its ceiling every reading the band, the gears'
runout and the two running fits can give (`draw_pd_paper_drive_assembly.REDUCER_SHAKE_MAX_MM`; #2510):
the band's backlash at the loosest centre the two running fits allow, read
at the tip and rounded up to the indicator's division. The 1 um lever indicator's 0.14 mm range is too
short for it (#2888). The trial may move the plate before a part is blamed
(owner ruling 2026-11-24, audit part 2 question C1: "Yes, the trial may move
the plate within those limits.", the owner's .001 each way, never above
+.002 nor below -.001 of DETAIL K, `CENTRE_DISTANCE_TRIAL_WINDOW`, 43.769 to
43.845). "Within" holds for N itself: every setting is indicated TRUE again,
whose radial error (.00078: DRO .00028, sweep .0005) is charged against the
limits (`pd_paper_drive_knob_setting_spec.TRUE_RADIAL_ERROR_MM`). From the
mid-band aim (+.00094) that leaves .00028 away from S, under what the mill
sets, so no away move prints and a tight pair takes the inspection; toward
S the pressed-shut running fits bind with N below -.00079, so the move for a
shake over .008 is .0006 along and .0006 across (N no lower than -.00069,
CR 1.316 and 1.223 there; the top, aim plus error at +.00172, gives 1.204 and
1.112). A part replaced after a move is tried again from DETAIL K's
setting. The pilots are drilled after the trial passes, and the doweled plate
is read the same way again before anything on the arm is made permanent.
The limits and the coordinates are the assembly's own model dimensions
(`pd_paper_drive_knob_setting_spec`, the hidden `KnobSettingReference`
sketch), printed in sheet 6's DETAIL K: the S-K centre distance toleranced
43.794 +.002/-.001 in (`CENTRE_TOLERANCE_MM`), the two DRO coordinates as
references.

The paper feed mesh (12T feed pinion on the purchased rack) is set by feel at
assembly, not on a number (owner direction on #2416, 2026-11-11: the mesh must
not bind, must not come loose, and must feed steadily; backlash is not a
function). As on the original, MHA-PD-00 step 26 swings the arm up until the
teeth are fully engaged without binding and clamps it there; the latch is then
match-drilled at that mesh. No feeler, gauge or stop is used. A tight spot is
cleared by easing the arm off at it only until the teeth just turn free there,
which keeps the set at that spot's bind. Before the hook is drilled, the
platen is pushed firmly by hand with the knob held and must skip no tooth; a
skip sends the fitter to the parts.
The latched mesh is then accepted on function: no tight spot over the whole
engaged feed, no skipped tooth, a steady advance.

No binding is what the feel set itself guarantees, at the pinion/rack phase
felt in step 26: the arm sits at the first bind. A later re-latch enters at
another tooth offset, and the pinion's toothspace runout can then bring its
high tooth to the tightest station, up to one TIR (0.051 mm) radial past the
felt bind, about 0.037 mm of backlash. That residual is accepted under the
ruling below: a bind there is felt in service and cured by re-setting the arm
(step 27's remedy), as on the original. At some printed corners a rack crest
reaches the pinion's flank below its
base circle before the flanks wedge, at 0.069 mm of tooth-centred backlash, so
the stack starts from that later bind, where every corner keeps the 0.25 mm
root clearance. The run's tight spot sets the arm, so every other station runs
looser by the rack's index error and the feed's lateral terms (along the rack),
the pinion's toothspace runout and the rack's crest drift along the run, at
most one .001 division (radial): the bottom rail is set with the rack's crests
.100 ±.002 below the platen and both ends alike within .001 on the height
gauge's test indicator (MHA-PD-00 step 3B; delegated ruling 2026-11-26 (Main),
no precedent; owner review #2144 (D48, fit audit part 2, B4): before, the
first set allowed twice the ±.002 band, .004). These are independent, and
the loose side takes their root sum square: 0.170 mm of backlash at the
loosest feel set. Against coming loose and for a feed at constant speed, every
printed corner must keep a contact ratio of at least 1.0 there; it is 1.113
(`pd_paper_drive_assembly_steps.FEED_LOOSEST_MESH`). If every term stacks
(0.252 mm, `FEED_WORST_CASE_MESH`), the contact ratio is 0.9722, gated by its
own 0.972 floor, compared unrounded (owner ruling 2026-12-02, Q51 B: the full
stack needs all five terms at their limits together). The 1.0 floor and
the root sum square are delegated rulings (Main,
2026-11-11, under the owner's #2416 direction; owner review #2144):
continuous conjugate action is what "paper advances at constant speed" asks,
and the 1.1 of the removed .003 leaf fallback is not kept; the root sum square
is used because the setting is by feel and the acceptance is functional, an
exception to the worst-case mesh stacks limited to this mesh. A hitch found by
the steady-advance check is cured by loosening the guide screws and re-setting
the bottom rail per step 3B, and the mesh is set again by feel on a new
hook. Easing
past the bind is not booked: the remedy stops where the teeth just turn free,
and the no-skip check only guards against the mesh coming loose. The builder's
0.12-0.14 datum band remains the design proof of the modelled mesh
(`paper_drive_rack_setup`).

### Setting the cone mesh

The cone set swings on a platform. The cone-lock knob, MHA-DT-VN-51, locks
the engaged mesh at assembly. The swing stop screw, the shared MHA-SH-VN-52 in its swing-stop occurrence, only
limits how far the set swings out when disengaged; it plays no part in the
mesh. As on the original, where a knob is loosened to swing the cone set
out for zeroing and back in, the operator swings the set in and out many
times and locks it by feel where the gears do not bind (owner direction
2026-11-11, #2365). No feeler, gauge or engaged stop is used. The order,
from MHA-DT-00 checks 4 (PEDESTALS SEATED) and 5 (CONE SWING SET):

1. Ease the arbor-pedestal screws until the pedestals move under light taps.
2. Hold the cone set swung in at the first bind and tap each pedestal in or
   out until the gears at its end just bind, so the arbor lies on a bind near
   each end (a gear past a hold may run loose: accepted, #2584). Tighten the pedestal
   screws.
3. Swing out, swing in until a gear just binds, ease out in small steps until
   four crank turns run free, hold it there, and lock MHA-DT-VN-51.
4. Turn the crank through one turn of every MHA-DT-12 (80 crank turns): no
   gear binds. If one does, loosen the knob there and ease out again.
5. Do not loosen the pedestals after the set. If you do, redo both settings.

The zeroing (check 6) ends by setting the swing the same way and cranking on
until every notch is back: 80 crank turns turn every MHA-DT-12 a whole number
of times, so the zero returns. The set
absorbs the pivot's play and the gears' seat floats, which take the mesh
load the same way when set as when running; the platform pivot is still
reamed Ø6.350 H7 (6.350-6.365 mm) on the stock 91829A560 shoulder. The
base's pivot seat is transfer-punched through that bore with the set at this
same feel pose (MHA-DT-00 step 23), so it is never located from the pedestal
seats; `cone_set_stack.PIVOT_SEAT_TRANSFER_MM` books the punch's play in the
bore and the spot's pick-up of the mark, 0.095 mm (#2366).

The CAD places every cone 0.20 mm above standard centre
(`cone_drum_oblique_mesh.edge_slack_mm`). A feel set runs tighter than that,
its tightest gear at zero backlash; `cone_set_stack.SWING_SET_FROM_PLACEMENT_MM`
books the largest departure at T120 in the swing's clearance stacks
(`dt_cone_tip_air`, `dt_cylinder_end_disc_clearance`).

### Undercut

A full-depth standard rack undercuts a gear with fewer than
2 / sin²α teeth: 17.1 at 20° and 31.9 at 14.5°, the usual "17 and 32"
([KHK involute profile reference](https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html)).
Five cones (6T to 30T) sit below the 14.5° limit; at 20° only the 6T and 12T do.

### Contact ratio on the small cones (study)

The study that chose the standard compared ideal involute teeth, before the
cutter-native ruling. The oblique cone mesh is backed off from standard centre
distance, so the small cones ran below a contact ratio of 1 at the worst
printed tolerance corner, and the 20° train improved every one of them. Values
are the deep-edge planar screen, nominal / worst:

| Cone | DP 49.82 PA14.5 | 48DP PA20 |
|--:|--:|--:|
| 6T | 0.659 / 0.179 | 0.928 / 0.650 |
| 12T | 0.920 / 0.430 | 1.223 / 0.804 |
| 18T | 1.104 / 0.606 | 1.331 / 0.907 |
| 24T | 1.252 / 0.747 | 1.413 / 0.985 |
| 30T | 1.375 / 0.864 | 1.468 / 1.036 |
| 36T | 1.482 / 0.966 | 1.517 / 1.082 |
| 42T | 1.577 / 1.056 | 1.542 / 1.104 |

From 48T up the worst-case ratio stays between about 1.12 and 1.21 in both trains.
These are comparison values only; the built teeth are accepted as described in
[How the meshes are accepted](#how-the-meshes-are-accepted).

### Paper-drive 12T pinions (study)

As ideal teeth, both 12T paper pinions needed positive profile shift to avoid
undercut: x = +0.298 with a 0.437-module tip land at 20°, against x = +0.624
with only 0.272 module of land at 14.5°. The built feed pinion is cut instead
with the stock 32DP #8 form. The knob pinion was a 48DP #8 12T until #2034
made it a 15T cut with the #7 form; this study no longer describes it.

## Why not 14.5° at 48DP

We built and ran a 48DP PA14.5 train to keep the period tooth form. It failed for
two independent reasons.

1. The small cones would still need special cutters. A stock cutter is made
   for the lowest tooth count in its range. Fitted to the cone profiles, the best
   PA14.5 cutter misses the 12T flank by 0.26 mm, against a 0.06 mm backlash
   screen; the PA20 #8 cutter misses the same cone by 0.004 mm. The 12T to 36T
   cones all fail at 14.5°, so the period form would have kept five custom
   cutters plus the 6T special.

   | Cone | Cutter | Max flank error, PA14.5 | Max flank error, PA20 |
   |--:|:--:|--:|--:|
   | 12T | #8 | 0.261 mm | 0.004 mm |
   | 18T | #6 | 0.225 mm | 0.014 mm |
   | 24T | #5 | 0.164 mm | 0.043 mm |
   | 30T | #4 | 0.121 mm | 0.049 mm |
   | 36T | #3 | 0.098 mm | 0.005 mm |

2. The crank mesh fell below its floor. With the crank and post architecture
   kept, the PA14.5 cone line pushed the 16:64 crank pair to a worst-case
   contact ratio of 0.572, under the retained 0.60 floor, and the native drive
   train assembly refused to build.

The 6T is a special at either angle. At 14.5° it needs a shift of at least
x = 0.838 to keep the 120T drum tips off its base circle, against 0.649 at 20°.

## What changes visibly

The pitch change from 49.82 to 48 scales every standard diameter by +3.79%.

- Cylinder gears (120T, #2 form): OD 62.20 → 64.44 mm. Alignment drum (32T, #4
  form): OD 17.33 → 17.63 mm. Both blanks sit under the ideal 48DP tips (64.56
  and 17.99 mm) so that the whole cutter-form flank stays inside the stock
  cutter's ground profile at every tolerance corner.
- Cone incline: 12.518° → 13.001°. Cone face width: 6.8887 → 6.8756 mm. The
  7.0565 mm channel pitch was unchanged by the pitch change. The #1038
  re-pitch (owner ruling 2026-11-11) then moved the channel pitch to 7.62 mm
  (.300 in): sin i = 1.5875/7.62 gives a cone incline of 12.025°, a seat
  pitch of 7.4528 mm (the cone face width, .2934 in) and a 149.056 mm
  twenty-gear cone stack. Tooth counts, DP, PA, bores and keyways did not
  move.
- Cone outside diameters follow the AGMA standard blank: 7.26 mm at 12T up to
  64.35 mm at 120T, where the #2 cutter's form caps it just under the ideal
  64.56 mm. T006 is 4.31 mm, above its AGMA 4.23 mm, so that its tip keeps a
  quarter-module land. The values are in `dt_cone_gear_spec.py`.
- Crank pair: centre distance 39.77 → 43.52 mm (+9.44%); 16T OD 17.38 → 18.87 mm;
  64T OD 65.21 → 71.04 mm. To make room the crank and the cone journals rise
  4.732 mm together, the cone pivot post grows from 86 to 94.732 mm (head 26.6 mm),
  the swing platform loses its relief pocket under the 64T, and the post
  mounting screw becomes a 4 in 1/4-20 (MSC 40923906), with a 94.9 mm REF cut
  length. Cut each screw to its own matched hole: end flush to 0.3 mm short of
  the platform underside, never proud, with 0.90D minimum engagement.
- Paper drive: the reducer was first modelled 12:120 at 48DP with the cone
  cutters, which shrank the disc from the earlier DP38 model's OD 81.55 mm
  (the photographed 1898 disc reads about 82 ± 2.5 mm) to 64.54 mm. The
  owner's ruling in #2034 changed it to 15:150, which keeps the 1:10 ratio
  and brings the disc back to OD 80.41 mm. The
  150T disc takes a #1 cutter (TTC 10-289-481) and the 15T knob pinion a #7
  (TTC 10-289-487), cut straight through its face; neither size is in the
  cone set. The 12T 32DP feed pinion runs on a purchased SDP/SI A1B12-Y324
  32DP rack, which shortens the paper advance from 1.596 to 1.496 mm per crank
  turn (−6.25%). The chain stays ANSI #25 on the 12T crank and 24T knob
  sprockets, now 66 links: the larger reducer moves the knob 6.64 mm nearer
  the crank (centres 154.853 → 148.211 mm), and the former 68 links no longer
  close.
- Tooth form: a 20° tooth has a smaller base circle (0.940 of pitch diameter,
  against 0.968 at 14.5°), so its flanks are more curved and its tip narrower.
  At 48DP the whole tooth is about 1.2 mm deep, so the difference shows only under a
  loupe, not across the room.

## What it costs

- The 6T cone still needs a cutter you make. No ordinary cutter range reaches
  6 teeth. In the first 48DP study its root-to-bore web fell from 0.621 mm to
  0.354 mm, because the PA20 gap floor sits lower. Since owner decision C1 keyed
  (2026-11-09, PR #1992) T006 is its own part, `dt-cone-tip-gear`, cut solid
  with an integral Ø1.5621 mm (.0615 in) spigot and pivot: with DT6-FORM1 the printed gap
  floor is Ø2.136 mm MIN, so the cutter runs off over the stems and no web
  remains to break. The thinnest cone web is now T012's 1.641 mm over its
  reamed spigot bore.
- The 64T crank gear has straight teeth inclined 12.0247° right hand (owner
  ruling 2026-11-10, #2332 option A, superseding the earlier true helix of lead
  945.86 mm per turn). Each tooth space is one straight pass of the #2 stock
  cutter with plain indexing on the shop's Precision Matthews BS-0
  ([BS-0](https://www.precisionmatthews.com/products/dividinghead-bs-0))
  tilted 12°, so no lead gearing or spiral-capable head is needed. The cutter
  centre plane crosses the gear axis 1.778 mm (.07 in) north of the south
  face. The tilt sense sets the hand
  ([machining-dfm.md](machining-dfm.md#crossed-crank-pair-normal-24dp-pa20)).
  The previous crank pair was also crossed, so the inclined setup is not
  new. The printed tooth data, the error budget and the mid-face mesh check
  are unchanged. Away from the station where the cutter crosses the axis a
  straight tooth is thicker on the pitch circle than the helix was, by up to
  0.011 mm at the north face; `crank_mesh_stack.station_checks` books it per
  face station (#2481). Off the pitch circle its flanks also lean against the
  helix's, one way at the tip and the other at the root; with drive and coast
  contact at different radii that takes 0.014 mm more backlash at the south
  face and 0.033 mm at the north face in the plane model. `station_checks`
  reports it beside the backlash and does not gate it: the pair is accepted
  by hand at assembly (#2481, option B, above). The ruling is conditional on
  the straight model passing the drive-train interference and soundness
  gates.
- The meshes are not conjugate. Drawing each gear as its cutter's form removes
  the earlier mismatch between range cutters and ideal profiles, at the price
  of some transmission error in each mesh, which the model does not quantify.
- The paper scale changes by −6.25%, as above.

## Sources

- Evidence reports from the gear-standard study (2026-10-08): 48DP PA20 cone
  study, 48DP PA14.5 cone study, all-inch drive train integration, inch paper
  drive, and the analytic mesh screen. Branches `exp/gear-std-cone-48pa20`,
  `exp/gear-std-cone-48pa145`, `exp/gear-std-inch-train` and
  `exp/gear-std-full-inch`.
- Brown & Sharpe Mfg. Co., *Practical Treatise on Gearing*, 7th ed., 1902,
  [archive.org](https://archive.org/details/treatisegear00browrich).
- Brown & Sharpe Mfg. Co., *Machinery and Tools* catalogue, 1904, involute cutter
  lists, [archive.org](https://archive.org/details/BrownAndSharpeMachineryAndTools1904Catalogue).
- Ivan Law, *Gears and Gear Cutting*, ch. 12 (`references/gears-and-gear-cutting/`):
  shop-made form cutters shaped with a button tool; the Eureka device there is
  a relieving attachment, not a way to generate the form.
- B. Dengel, "Under Pressure," *Gear Solutions*, September 2017,
  [gearsolutions.com](https://gearsolutions.com/departments/tooth-tips-under-pressure/).
- KHK, [Gears with a pressure angle of 20 degrees](https://khkgears.net/new/gear_knowledge/gear-nomenclature/gears-with-a-pressure-angle-of-20-degrees.html)
  and [involute gear profile](https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html).
- C.R.Tools, [DP PA20 involute gear cutters](https://crtoolsuk.com/product/diametrical-pitch-involute-gear-cutters/);
  Newman Tools, [involute and module cutter chart](https://www.newmantools.com/cutters/gear.htm).
