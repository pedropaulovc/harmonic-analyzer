# Machining DFM: per-part manufacturability pass (Tier-1)

> Companion to [`tolerance-gdt-assessment.md`](./tolerance-gdt-assessment.md). That doc's §6 tiers
> the parts by **tolerance/fit/GD&T** effort; this one is the **machinability** layer for the same
> Tier-1 parts: *can the machinist actually cut this, in what stock, in how many setups, and where
> will it fight back.* Generic DFM checklists ("radius internal corners", "minimize setups") are
> useless as bare bullets; every row below is attached to a **named feature with a real number** from
> the build script. Audience + toolchain per §1/§11: period **brass + steel**. The shop's machines
> are in `cad/process/shop/` (`machines.*`) and `cad/config/shop-equipment/`: the **PM-30MV
> mill**, CNC-converted (`cnc.pm-30mv`, `cnc.pm-30mv-controller`: FluidNC, sent from CNCjs), the
> **PM-1127VF-LB lathe** (manual, with a DRO) and the **BS-0 dividing head**. Milled work is authored
> for CNC (owner ruling 2026-11-17): each enrolled part's G-code is posted headless with FreeCAD CAM
> from its `cad/process/<stem>/cam.py` recipe, with speed of manufacture the priority. The rows below
> were written for manual work, where the repeat parts get their repeatability from fixtures, stops
> and indexing; a milled part moves to CNC programs as it is enrolled (`cad/process/README.md`), and
> the lathe rows stay manual.

All numbers are from the `cad/scripts/build_*.py` sources (mm). Where a part is modeled as a
**casting** but you intend to cut it from bar, that is a *substitution*, flagged because the
geometry is casting-shaped, not milling-shaped.

The `dt-arbor-pedestal` and `dt-cone-pivot-post` inside corners take the
shop-wide **R1.0 MAX** title-block default. Their former duplicate local notes
and time-limited inside-corner exceptions have been retired; the sharp modeled
junctions and the post's separate crank-bore angularity authorization are
unchanged. The cylinder gear's native notch-phase dimension and Detail A define
its first-root position; no second general note restates that location.

## The headlines (read these first)

- **Three parts carry the whole risk. Everything else is generous.**
  1. **`dt-cone-tip-gear` (T006, MHA-DT-37):** six leaves on a **Ø4.31 mm OD** solid, with an integral
     Ø.0615 in spigot (.76 in long, L/D about 12.6) to the south and an integral Ø.0615 in pivot (.25 in) to the north
     (owner decision C1 keyed, 2026-11-09, PR #1992). The single hardest part in the machine. Its
     turning route is selected by owner ruling 2026-12-02 Q25 (route a, implemented in
     `cad/process/dt_cone_tip_gear/plan.toml`, using 3/4 C67500 bar `stock.c675-round-3-4`, turned to 5/8, in
     `cad/config/shop-equipment/stock-to-order.toml`): grip a 3 in piece 1.75 in out in the 3-jaw
     (L/D 2.8, no steady rest), face and centre-drill a Ø.110 tail stub with a No. 1 centre drill,
     then step-turn every diameter toward the chuck in one chucking (pivot in .125 steps, leaves,
     spigot in .15 steps) so the uncut 5/8 bar always backs the cut; cut the six leaves on the BS-0
     dividing head between the 3-jaw and the head's tailstock centre with the DT6-FORM1 fly cutter;
     part into the bar at the spigot's end to a Ø.040 core with the lathe's live centre in the tail
     stub, then saw off the core and tail stub at the bench vise (legacy `process:` text in
     `cad/config/parts/dt-cone-tip-gear.yaml` and note 3 `CENTRES OK.` in `dt_cone_tip_gear_notes.py`
     remain for a CAD/farm pass because both are SolidWorks COM inputs;
     [#2468](https://github.com/pedropaulovc/harmonic-analyzer/issues/2468)). The teeth are involute
     flanks closed by a gap floor with printed diameter limits, and the floor, cut by DT6-FORM1, is
     Ø2.136 MIN / Ø2.201 MAX, the cutter running off over both stems (.011 in radial). T006 has no bore, so
     the former 0.62 mm web floor exception is gone. The thinnest cone web is now T012's 1.725 mm
     (.0679 in MIN, owner-accepted RV-03) over its reamed Ø.0615 in bore on the spigot; the T018 and T024
     webs meet the target.
     Period mitigation: the tip gears were a harder yellow metal.
  2. **`sm-summing-lever` knife edge:** the sharp top-vertex ridge of a hex trunnion that protrudes
     **21.717 mm unsupported** past each end of a casting-shaped organic lever. Delicate (nicks/rounds)
     *and* fixturing-hostile from bar. As §6 asks, the edge is a **separate insert** (owner ruling
     2026-12-02): machined from pre-hardened 4140 HT bar, as hard as the MHA-SM-02 seat, and bonded
     into a slot milled from the top at each end of the iron body, which removes it from the body's
     machining hazard.
  3. **The bonded cone tip** (owner decision C1 keyed, 2026-11-09, PR #1992): T024 bonded with LOCTITE 638
     on round land 2 one .019 feeler setting off T030 (0.37 to 0.52 mm stack float); T018 and T012 bonded on the
     MHA-DT-37 spigot, whose end is bonded in the reamed Ø.0615 × .20 in socket in MHA-DT-04's end; land 2
     ends .030 in inside T024's bore so T018 always butts T024. Degrease, phase each bonded gear to the keyed
     stack within the compound's fixture time with the MHA-DT-03-TL-02 phasing comb (owner rulings
     2026-11-09, 2026-11-10, 2026-11-13 and 2026-11-14: one flat sheet cut to a U and clipped over the tip
     of the cone standing on its journal, one blade per gear in the tooth space beside its phase-0 tooth,
     T030 to T006, and a spring arm's second blade in T030's opposite space), and let it cure before load; a bonded
     slip fit has nothing to adjust afterwards. The bonds cure in two rounds (#2470), each accepted on the
     comb once cured. Step 1 bonds T024 alone, its joint degreased, then T030's back face, the key's back end
     and the feeler waxed (none on the land) against its squeeze-out; once T024 has cured and the wax is
     wiped off, the comb must drop into T030 and T024. Step 2 then bonds T018, T012 and the spigot, the
     spigot held home in its blind socket until the bonds grab, and the cured comb must drop into all five
     gears. A failed round's parts come off at about 250 °C, the cured film is cleaned off every parted face,
     and the round is redone (the second from MHA-DT-38's bond: the heat frees a bond there too).
     The MHA-DT-38 brass bushing is bonded (LOCTITE 638) on the pivot against the leaves, its bore reamed
     .0615 with the stems' reamer (owner ruling 2026-11-20, #2469; the pivot prints -.0003/-.0013; owner
     direction 2026-11-28: one 1/16-family reamer, the .0615, for every stem hole).
     The MHA-DT-39 end screw (stock 91794A559, 1/4-28 × 3/4, owner ruling 2026-11-20, #2726, with a
     1/16 drilled × .12 in pivot hole, wall to the 2A
     thread root .065 in MIN, RV-01) threads into MHA-DT-21: run it in until the shaft stops shuttling, back
     off 1/8 turn for 0.05 to 0.25 mm end play, then tighten the pinch screw. Drill the end-screw hole held on
     its thread so it runs true. MHA-DT-21's axis height is made to the measured MHA-DT-05 journal-axis
     height above MHA-DT-20 (matched fit, ±.003 in) so the pivot enters the end screw; tighten the block's
     hold-down with the pivot running free in MHA-DT-39. At the print-worst stack the 3/4 end screw keeps
     1.524D of full thread in the .44 block, over `[dwg.dfm.thread-engagement]`'s 1.5D (owner ruling 2026-11-20, #2726; DT-07 retired).
     `dt_cone_tip_air.py` owns the cone-tip air to G19 over the whole swing: the bushing, the end
     screw's proud end and MHA-DT-21's south face where it stands over G19. Use worst-case arithmetic
     over every source if it clears everywhere; otherwise use the statistical method everywhere: nominal
     air minus the arithmetic sum of `IN_SERVICE_CLEARANCES`, minus the RSS of independent printed
     manufacturing and set tolerances, minus the swing-interval arc allowance. Fastener and running
     clearances, thread centring, shaft swing in the post journal and G19 cock can all be taken up
     together; never put them in the RSS. The current calculated least air is 0.080 mm at the bushing,
     3.940 mm at the end screw and 5.001 mm at the block (`dt_cone_tip_air.require_air()`), not a measured
     clearance; the saved bodies are held only to the `interference-free` gate.
     The shaft drawing (one sheet, **Shaft Controls**) dimensions each chucking
     from its own collar face (`[dwg.views.lathe]`): the journal and the collar web from the
     journal-side thrust face, the land step and the tip from the
     collar's tip-side (MHA-DT-07 seat) face. The journal, web and tip station
     chain the two ends; the front-to-tip overall is a reference. The
     presentation does not prescribe a workholding arrangement.

- **The repeat families (make N identical: a CNC program repeats a milled part once it is enrolled; on the manual lathe and for milled work not yet on a program, fixtures, stops and indexing carry the repeatability):**
  | family | qty | repeat risk and route |
  |---|---|---|
  | `dt-cylinder-gear` (+ integral cam) | 20 | 120 teeth + eccentric cam + 0.4 mm index notch, all co-phased +Y (hand-repeating 20× scatters the phase). Bore and OD first, then teeth and notch together on an arbor with the stock #2 cutter on the BS-0, then the cam on the lathe fixture MHA-DT-12-TL-01 (fitting sheet MHA-DT-12-TL-00): the throw is set on its stub by indicator and its clock pin, in the notched tooth space, clocks the phase, once for all 20 (see [Cylinder-gear cam](#cylinder-gear-cam)). The notch needs a .014 in screw-slotting saw that is not yet owned (`cad/config/shop-equipment/tools-cutting.toml` `tools.cylinder-notch-saw`, [#2364](https://github.com/pedropaulovc/harmonic-analyzer/issues/2364)) |
  | `dt-cone-gear` | 19 | involute teeth cut with stock 48DP PA20 range cutters indexed on the BS-0 dividing head; T006 (`dt-cone-tip-gear`) alone needs a special cutter (see [Cutter plan](#cutter-plan)); wire-EDM = outsource alt. T030 to T120 are bored and broached first, then cut on the keyed arbor MHA-DT-03-TL-03 (fitting sheet MHA-DT-03-TL-05), which clocks each blank by its keyway; T024 is reamed round first, then cut on the round arbor MHA-DT-03-TL-07 (see [T024 on the round arbor](#t024-on-the-round-arbor)). The cutters, cutter arbors and broach are recorded to buy, not owned (`cad/config/shop-equipment/tools-gear-cutting.toml`, "gear cutting kit"; owner ruling 2026-11-14 on [#2356](https://github.com/pedropaulovc/harmonic-analyzer/issues/2356): route A, make every gear as designed, so the kit is to buy) |
  | `ch-rocker-arm` / `ch-channel-lever` hubs | 20 each | the `ch-channel-lever` hubs stack face to face and set the 7.62 (.300) channel pitch; the `ch-rocker-arm` hubs are .278 ±.002, shorter than the pitch, so each arm floats on the pivot shaft and is located along the bank by its own connecting rod (owner ruling 2026-11-18, [#3114](https://github.com/pedropaulovc/harmonic-analyzer/issues/3114)); the 19 `pivot-bushing` and 19 `lever-bushing` spacers are retired. Hub width consistency across each set is the point ([#2344](https://github.com/pedropaulovc/harmonic-analyzer/issues/2344)) |
  | `ch-rocker-arm` | 20 | strap with a pressed hub; the R800/R816 arcs are the strap's outline, cut by the strap's CNC programs (`cad/process/ch_rocker_strap/`), the first part routed for the CNC mill; the oblique jig MHA-CH-06-TL-00 and its manual route were deleted (2026-11-17) |
  | `ch-connecting-rod` | 20 | flat outline from the bought 1/4 x 2 1018 CF flat, slotted fork; the ring and shank come off both faces equally inside the blank's uncut edges, released and reseated before the finish passes and set straight by hand to their bands (registry `process:`, [#2340](https://github.com/pedropaulovc/harmonic-analyzer/issues/2340)); CNC route `cam:ch_connecting_rod` (ch-connecting-rod-01-rough-2 to ch-connecting-rod-08-outline): two blanks a load in the vise on a 6061 support plate, bore, slot and pin hole in the frame, outline last on seven tabs (vise route provisional, the owner has not chosen it) |
  | `sm-knife-mount` | 2 | trivial prismatic block, 2 identical; 4140/4142 HT pre-hardened bar (27-32 HRC), no heat treatment |

- **Casting-vs-bar substitution:** `fr-rocker-arm-support` is a benign stock
  substitution; the **`sm-summing-lever` now explicitly uses a machined-from-solid
  route** in its registry. Option A simplifies its coefficient side to a uniform
  7.00 mm slab and one shared tangent rib profile, but does not turn the retained
  cylinder, counter web and delicate knife trunnions into a simple plate part.
  Plan the multi-setup workholding and cutter access for the actual solid; the
  setup count and machining clearance still need native/CAM qualification.
  - **`sm-knife-mount` material is settled:** bar stock, 4140/4142 HT pre-hardened to 27-32 HRC
    as supplied (`parts/sm-knife-mount.yaml`, owner ruling 2026-11-10 (Pedro), #2334 option B1); the
    builder keeps the generic `Plain Carbon Steel` library material for density only.

- `fr-rocker-arm-support` carries four **5/16 through clearance drills**. Four
  McMaster 92240A540 1/4-20 UNC-2A × 3/4 in hex-head screws install from the
  top into **through-tapped** UNC-2B seats in `fr-harmonic-base`. The exact
  vendor under-head washer transition still seats on the support, leaving
  **12.422 mm nominal insertion**. Insertion is not useful engagement: the
  retained metal limits full-thread overlap, and any excess shank projects
  into the underside pocket. The seat contracts account separately for the
  printed material limits, edge breaks, full thread, protrusion and bench
  clearance; there is no blind drill depth or tap-lead reserve at these seats.
  Other receivers are threaded too; the `sm-knife-mount` #10-24 bottoming hanger-bolt tap is one
  example. The 20 `dt-cone-gear`s and the 64T `dt-crank-drive-gear` transmit torque
  through a 1/16 square key on land 1 (the 64T and T030 to T120, owner decision C1
  keyed, 2026-11-09, PR #1992); T024 is bonded with LOCTITE 638 on round land 2,
  and T018 and T012 on the integral spigot of `dt-cone-tip-gear` (T006), itself
  bonded in the shaft's end socket; the cylinder gears ride free on their
  stationary arbor. The gears seat against each other without spacers from the
  collar-supported 64T to T030 and from T024 to T006, one feeler-set float between.

- **`fr-harmonic-base` cross-screw seats:** the green-top height and the
  cross-screw axis are dimensioned from the same faced underside instead of
  deriving the land through the flange, pad and deck-rise chain. With ordinary
  `.X` ±0.8 mm bands, the minimum ligament above the Ø9.0 spotface is
  `(47.8 − 0.8) − (38.1 + 0.8) − (9.0 + 0.8)/2 = 3.2 mm`.
  This changes the dimensioning scheme, not the base or its interfaces.
  Owner ruling **2026-11-05** removed the long-reach reduced-shank #10-32 tap
  from all eight frame cross-screw paths (MHA-FR-01 here, MHA-FR-02 below):
  the near wall is a **#10 close clearance, Ø.206** (`DRILL TO
  SOCKET`), wide enough for a standard-shank 10-32 tap to pass and to guide
  the tube's Ø.197 match drill, and only the far wall is threaded. The shared
  contract is `fr_frame_cross_screw`. Depths still run from the spotface floor.
  Engagement counts the far wall alone, at the shortest stock screw (B18.6.3
  −.06 length), 0.7P tip loss, the most outboard printed seat, a Ø26.0 matched
  socket and the far mouth's .010 edge break: **7.50 mm (1.55D)** of full
  thread (6.87 mm, 1.42D, if a 1.5P tip loss is assumed instead), above the
  1.5D = 7.24 mm floor. The 0.7P tip is a nominal allowance, as for the swing
  stop, so MHA-FR-00 check 2 accepts each installed screw at full-form
  far-wall engagement of at least 1.5 screw diameters. The tap keeps its bottoming lead (`↧ 1.93 MIN` drill;
  the lug's past-tip guard leaves no room for a plug lead). The callout reads
  `DEPTHS FROM SPOTFACE FLOOR` / `FAR WALL ONLY 10-32 UNF`, naming the face
  the depths start from as the top frame's does, and its associative
  full-thread and minimum-drill depth tokens are unchanged.
  **Cross-screw setup (#2387).** The four paths run along the 11.31 width,
  so on the PM-30MV the base stands on one long edge (its flange edge on
  the table, the faced underside clamped to an angle plate so the axis
  stays parallel to it); the drill thrust bears down into the table. Laying
  it flat under the 90°-tilted head instead puts the 18.00 length across the
  8.25 table with the two stations 15.51 apart, past the 8.75 Y travel. On
  edge the pad face stands 11.06 above the table against the 17 in spindle
  limit, so each tool is chosen for its projection (drill chuck 3.74 in, an
  unmeasured placeholder): the Ø.35 spotface interpolated with the owned
  LMS 6784 5/16 end mill (3/8 shank) in the 3/8 R8 collet, no chuck (tool
  audit 2026-11-23; no 11/32 end mill); the Ø.206 near-wall clearance with a
  #5 screw-machine drill (2-3/8 OAL, 16.4 in at the first touch); and the
  far-wall Ø.159 tap drill with a jobber drill dropped through that
  clearance onto the socket's far wall, 1.50 below the face, before the chuck
  closes on it (15.7 in, 15.1 at the 1.93 depth). The 10-32 tap is turned
  by hand, its .194 shank guided by the Ø.206 clearance. The top frame's
  paths take the same tools at 10.59 on edge. The stub drill and the angle
  plate are to buy (`tools.frame-clearance-stub-drill`,
  `fixtures.angle-plate-4`, $32.35 in all).
- **`fr-harmonic-base` socket pattern (#2386).** The four Ø1.004 sockets
  are transferred from the finished MHA-FR-02 sockets (sheet 2 note 2; their
  table X/Y are reference), so the bored top frame is the master: its
  sockets are bored after welding, roughing and finishing within ⌖ Ø.010 | A of
  each other, and the base takes
  whatever pattern it got. The 8.820 row pitch is past the 8.75 Y travel, so
  each row is a clamping: with the base clamped and the top frame set on
  it square to its outline, indicate each reachable top-frame socket, lift
  the frame off and bore the base socket at that DRO position; turn the
  base 180°, set the frame back on it located by two offcuts of the MHA-FR-03
  tube through the bored row, and repeat for the other row.
- **`fr-harmonic-base` pivot seat D1 (#2366).** D1 is transfer-punched
  through the MHA-DT-20 pivot bore with the cone set at its feel-set pose,
  then spotted, drilled and tapped with the base still on the mill (MHA-DT-00
  step 23, owner ruling 2026-11-08). Sheet 2 note 1 says so and makes D1's
  table X/Y reference; the model keeps its nominal offsets from the nearer
  pedestal seat as untoleranced, unprinted references. The swing's stacks
  book the transfer, not a band from the pedestal seats:
  `cone_set_stack.PIVOT_SEAT_TRANSFER_MM`, the 1/4 in transfer punch's
  radial play in the Ø.2500-.2505 bore (.00175) plus centring the spindle on
  the punch mark (.002), 0.095 mm in all; the tip-air sweep still closes
  arithmetically (bushing 0.080 mm least). The note's native tag is resolved
  from the physical pivot station, and that hole-table row carries
  `SEE NOTE 1` in a custom NOTE column (#1744), because generated hole-table
  cells are not editable.

Owner exception **RV-02**, selected **2026-10-20** and registered under
`fr-harmonic-base` in its package YAML, permits redundant default **2B** only
in the generated native hole-table **SIZE cells** on sheet 2. The cells stay
model-linked and are not rewritten; all physical Hole Wizard threads remain
class 2B. The five separate native tap callouts still omit the duplicated
class token. This presentation-only exception does not extend to other
callouts, packages, tolerances, engagement or clearance limits. The existing
reviewer and judge consume the package declaration through their standard
owner-exception mechanism; the general drawing rubric is unchanged.

The flange perimeter remains the hole table's coordinate origin, not a
specified mating seat. A layout reference alone does not justify Ra 3.2 under
`[dwg.spec.roughness]`, so the four flange-side roughness controls are
removed from both the native part and drawing. The deck, underside and matched
column-socket finish controls remain; neither the flange shape nor the native
hole-table origin changes.

The modeled stamped ID must read **2** in the native top projection. Its
3.5 mm artwork stays centered at machine X161.0/Z124.25 and cuts 0.3 mm deep.
The DXF generator accounts for both the Top-sketch Y/part-Z mapping and the
plan's downward-positive Z projection; the artwork is reflected in sketch Y
to avoid a reflected numeral on the actual part. This changes orientation,
not the glyph area, cut volume, location or drawing-view orientation.

The base's **18 deck seats** are through-tapped at their existing stations
and thread designations: four rocker-support, one cone-pivot, one cone-lock,
one swing-stop, four pinion-block, one spring-foot, two arbor-pedestal and four
nameplate seats. All **11 round interior islands and five rectangular pads**
formerly backing those seats are removed. The perimeter, four socket bosses,
two relieved ribs and four horizontal cross-tap lugs remain. A through tap
continues through any retained rib or other casting in its path; it is not a
clearance hole, and no underside nut is introduced. The cross taps remain
blind and retain their independent manufacturing and engagement contracts.

Owner ruling **2026-10-20** retains a **13.0 mm nominal deck skin** by making
the underside pocket **1.0 mm shallower** (37.8 mm pocket depth). The deck
top, mounting stations, hardware and existing loose tolerance scheme stay
unchanged. The controlling dimensions remain green-top height, deck rise and
pocket depth, each with the title block's `.X` ±0.8 mm band; the skin is not
silently made a directly controlled or tighter dimension. The worst-case
female full-thread depth at a skin-only seat is
`(47.8−0.8)+(3.0−0.8)−(37.8+0.8)−2×0.25 = 10.10 mm`.
That exceeds the 1/4-20 receiver's **1.5D = 9.525 mm** requirement by
**0.575 mm**, after both edge breaks. The former 12 mm skin would retain
only 9.10 mm under the same chain and was not accepted for this conversion.

The retained cross-tap lugs extend from Y26.5 to the pocket ceiling Y37.8,
where they join the green skin up to Y47.8. The unchanged cross-tap axis at
Y38.1 is 0.3 mm above that shared boundary: the lug/skin union, not the skin
alone, backs its complete thread. Lug-bottom and top-land wall checks remain
controlling; the ceiling need not be above the cross-tap axis.

The separate 49 MIN cross-drill callout has no upper depth limit. Its existing
tip/past-tip proof therefore describes the nominal native drill, not a
worst-case manufactured deep end. The finite lateral and vertical backing
checks charge the printed bands and require a continuous 2 mm envelope through
the retained lug/socket/wall union, with the socket bore and spotface entrance
treated as intended openings. No fillet credit or new depth band is assumed.

The per-station material map includes retained ribs, socket bosses, lugs,
walls and pocket fillets instead of assuming every hole crosses only the
deck skin. A maximum-radius fillet may contribute material to the nominal
model, but that optional material cannot be counted as guaranteed full thread
when the print permits a smaller radius. Native readbacks must prove the
actual cut opens through every retained material segment. Existing screws,
their top-side bearing seats and the cone knob's clamp/bare-base poses stay
unchanged; the original pivot-screw operational-retention issue is not fixed
merely by breaking its tap through the deck.

The current live stations have the following retained material. Coordinates
are machine X/Z; the source-owned station tuples, not these rounded labels,
remain authoritative. `THROUGH_SEAT_MATERIAL` records every individual seat.

| Seats | Count | Nominal metal on the hole axis | Complete-circumference nominal receiver |
|---|---:|---:|---:|
| Rocker support | 4 | 13.0 mm | 13.0 mm |
| Cone pivot, cone lock, swing stop | 1 each | 13.0 mm | 13.0 mm |
| Pinion blocks, `PINION_PIVOT_X − 8.5` | 2 | 13.0 mm | 13.0 mm |
| Pinion blocks, `PINION_PIVOT_X + 8.5` (X ≈ −4.652) | 2 | 13.0 mm | 13.0 mm |
| Spring foot | 1 | 13.0 mm | 13.0 mm |
| Arbor pedestals, including ±2 X / ±5 Z transfer envelopes | 2 | 13.0 mm | 13.0 mm |
| Nameplate | 4 | 13.0 mm | 13.0 mm |

The owner subsequently selected moving the **whole cross rib +11.0 mm in X**,
not local notches. Its 10.0 mm width, full Z span, 3.0 mm bench relief and
connection to the long rib/end walls remain unchanged. Its west/east faces
are now X6.0/X16.0. This removes the two inner block bores' former 34.8 mm
interrupted continuation down the rib; all eighteen axes and their thread
footprints now exit the 13.0 mm skin into pocket air.

The nearest #8-32 axis is X≈−4.652206 with major radius 2.083 mm.
The existing `.X` location band plus half the flange-length band bounds the
rib face by ±(0.8+0.4), independently of the ±0.8 hole-position allowance:
`6.0−(0.8+0.4)−(−4.652206+0.8+2.083) = 6.569206 mm` minimum
bare-face clearance. The implemented all-station exit gate is more conservative:
it subtracts three `(0.8+0.05)` location/rounding allowances and the 0.25 mm
edge break from the 8.569206 mm nominal gap, giving **5.769206 mm** at these
block seats, still above their 2.0 mm exit-clearance requirement.
Existing R6 MAX vertical root/end fillets are retained:
cross/long-rib patches lie at |Z| 5 to 11, and cross-rib/end-wall patches at
|Z| 119.25 to 125.25, far from these block stations at about Z−85.589/+87.311.
The material/clearance contracts cover every seat and pedestal transfer
envelope against the actual finite fillet patches, not an infinite rib line.
No unrequested horizontal root fillet is introduced.
These bounds describe the authored geometry, not the size or clearance of an
unmodelled foundry root; no such root allowance is qualified by this proof.

All eighteen receivers use the conservative full-form interval
**0.25 to 10.35 mm** below the deck at the printed limits. The current lock is
13.53 mm inside the pocket wall, and the stop is about 5.43 mm beyond the long
rib's edge; neither is backed by those structures. No current hole footprint
reaches an R6 patch, socket boss or cross-tap lug.

Receiver capacity is distinct from unchanged stock-screw limitations.
The base and assemblies share one insertion window per support/pedestal
joint instead of independently choosing stock or title-block limits.
The support window charges the ASME B18.2.1 pointed hex-cap-screw
[+0/−0.03 in length limit](https://www.portlandbolt.com/technical/faqs/bolt-length-tolerance/)
exactly as 0.762 mm, the support foot's ±0.51 mm band, and the actual
0.2778125 mm washer-bearing offset. With the harvested nominal 0.75-pitch
tip, minimum complete overlap is
`19.05−0.762−(6.35+0.51)−0.2778125−0.9525−0.25 = 9.9476875 mm`,
above 1.5D=9.525 mm; it is not the entire 10.10 mm receiver capacity.
Pedestal windows retain their existing 0.76 mm short-stock allowance and
±0.8 mm flange band. Nominal vendor tip/runout geometry is not a published
stock-tip tolerance; these calculations do not silently qualify unknown
end-form limits or replace the existing installed inspections.

The nameplate's existing **RV-03** ruling (`parts/fr-nameplate.yaml`) retains the
1/4 in brass screw and the printed **3.73 MIN** external full-form projection:
`6.35−0.508−(1.500+0.13)−0.75×0.635 = 3.73575 mm`.
That inherited calculation omits the female entrance edge break. Charging
the unchanged 0.25 mm maximum entrance loss gives **3.48575 mm** female
overlap; the conversion does not shorten it, and it must not be described as
a new 1.5D-qualified joint. The frame checks that the new receiver fully
covers the existing screw reach and records this finite overlap separately.
The pivot shoulder screw likewise retains its existing installed **4.83 mm
minimum** inspection: the harvested tail's nominal full-form interval is
`[2.3368, 9.525−0.43434]`, or **6.75386 mm**, not 9.525 mm of useful thread.
Neither inherited stock limitation is remedied by removing casting islands.
The existing [base thread audit #617](https://github.com/pedropaulovc/harmonic-analyzer/issues/617)
and [engagement audit #846](https://github.com/pedropaulovc/harmonic-analyzer/issues/846)
retain the inherited qualification questions; this geometry conversion does
not close either audit or authorize a new shortfall.

### Blind-thread DFM rule

Applied from the [thread-depth DFM walkthrough](https://www.youtube.com/watch?v=c1o3ZQY25jI)
(12:30-21:30):

- Specify the **installed engagement**, **usable full-thread depth**, and
  deeper **tap-drill depth** separately. Screw projection through a clearance
  part is not engagement, and a modeled tap-minor cylinder is not full thread.
- Ordinary steel/iron joints rarely need more than 2-3 diameters of engagement;
  1.5D is adequate here. More thread adds tapping risk without adding useful
  clamp capacity.
- A machine plug tap needs four chamfered lead threads plus one pitch of
  margin beyond the usable full threads. A bottoming tap reduces that allowance
  to one or two pitches; use it only when the design actually needs threads
  near the bottom.
- Model the tap-minor diameter, then check the **major-diameter envelope**
  against outer walls and neighboring cavities. The drill fitting does not
  prove the finished thread avoids breakout.
- About 3D is the practical machine-tapping depth ceiling. If a design demands
  full thread substantially beyond that, redesign the joint or thread-mill it
  instead of encoding an optimistic tap callout.

---

## Per-part rows

### Summing lever & knife edge (T1 — least forgiving interface)

By explicit owner decision, MHA-SM-03's two bracket receivers are conventional
blind **2-56 UNC 2B** taps fastening **MHA-MG-01**. The native callout prints
**2X Ø.070 DRILL .26** and **.195 MIN** full thread, with the concise
**FASTENS MHA-MG-01** caption. The drill diameter inherits the **+.004/0 in**
drilled-hole row and the routine two-place depth the **.XX ±.01 in** title-block
band (6.350 to 6.858 mm about the 6.604 mm model depth);
the native cylindrical depth is explicitly symmetric. Native usable
full-thread metadata remains **4.95 ±0.0508 mm** (±.002 in) for the screw stack.
The printed minimum is not a cutting-depth maximum. There is no additional
finished-cavity envelope or printed wall-acceptance requirement.

The owner's **2026-10-22 plate-tap relocation** makes all three rib extrusions
**5.08 mm**, printed **.20** under the two-place **±.01 in** band. Both edge ribs
retain their outer faces at **Z=±76.20 mm**; their inner caps are now
**Z=±71.12 mm**, and the middle rib remains centered on Z=0. One native
**3X .20** thickness dimension replaces the three separate thickness authorities.
The separate counter-arm web is **7.00 mm**, centered on Y=0 with the coefficient plate per owner issue **#2129**; it is not a rib extrusion.

The two receiver axes are at local **Y=+0.2488 mm**, the nearest .001 in top-relative offset to the bracket's **+0.25 mm** row.
**ReceiverY0 = .128 ±.002 in (3.2512 ±0.0508 mm) below the actual coefficient top** still owns that
location, not the unchanged hex centre. The matching bracket clearance holes
and installed MHA-MG-VN-53 screws move by the same delta. Their X stations,
**13.7 mm** pitch, Z stations, **3.175 mm** flange grip, bracket body/seat,
threaded-lever pose do not move. The coefficient spring seats move up **0.96 mm** with the plate. The bracket's row
ordinate is derived from its actual lower flange edge in `magnifying_bracket_joint_layout`.

The drill continues beyond the 5 mm rib into the continuous 7 mm coefficient
plate. Requiring either the full thread or pilot point to end inside the rib
is obsolete. `magnifying_bracket_joint_layout.receiver_pilot_material_wall_budget`
and `RECEIVER_PILOT_MATERIAL_WALL_MIN` instead enforce the independent
**≥.080 in (2.032 mm) pilot-only connected-material wall**. The actual-top-referenced row
cancels top-face position error; the nearest top and bottom axis floors are
**3.25−0.0508 = 3.1992 mm** and **6.858−3.25−0.0508 = 3.5572 mm**, the second
at the plate's printed **.27 in** (6.858 mm) minimum.
The printed **Ø.070 +.004/0** pilot has maximum radius **0.9398 mm**. Its
118° point and 0.3° drift over the deepest **6.858 mm** cylinder plus point
give **0.038865 mm** wander, leaving conservative top/bottom pilot walls
of approximately **2.221735 / 2.577335 mm**. The connected-plate proof takes
no helpful rib or root-fillet credit after the inner cap.

The drill lead reserve is **0.442057 mm**. Usable screw engagement
remains **3.305 mm minimum**, above **1.5D = 3.2766 mm**, and the native
full-thread metadata retains **0.0067 mm** minimum tip gap. These are
stack/design checks, not a strength or native-geometry certificate.

`sm_summing_lever_profile.receiver_pilot_wall_budget` /
`ReceiverPilotWallBudget` independently bound both longitudinal pilot walls
against `RECEIVER_PILOT_WALL_MIN`, using the actual tangent profile, printed
shape/plate limits, correlated actual-top/free-edge positions, and the printed
pilot radius plus drill wander. The independent native **PlateTopY** dimension
takes **±0.564 mm**, the larger printed excursion of VIEW G's **R.60** rib
crest less its **.46** above datum C (both ±.01 in). **ReceiverY0**
remains **±.002 in (0.0508 mm) from the actual top**, so top/axis motion stays
correlated; the independent thickness takes its printed **.28 ±.01 in** limits
(−0.142/+0.366 mm about 7.00). The boundary test constructs
the permitted common-tangent wall independently and rejects the obsolete
half-band budget. The native trimmed-face comparison separately uses the
actual pilot radius, **TAP_DRILL_DIA/2**.

These proofs cover pilot drilling and the retained engagement stack, not
unknown physical thread-cutting geometry. The native model contains a Hole
Wizard pilot and cosmetic threads; it does not establish all finished-hole
wall thicknesses.

Native backing verification emits one `part.receiver_plate_backing` child span
with `receivers`/`boundaries` counts. This operation-level span adds no
per-witness spans or COM reads. The knife ridge's height above datum C is a
model-owned dimension of the lever's hidden `KnifeWallReference` sketch,
imported into VIEW F like the other knife locations.

Owner issue **#2129** centers both the coefficient plate and the separate
counter-arm web on **Y=0**, each **7.00 mm** thick with faces at
**Y=±3.50 mm**. The coefficient slab still spans
**X=0..44.45, Z=±76.20 mm**. Its twenty X/Z spring stations are unchanged;
the spring-neck top seat rises **0.96 mm**. The anchors thread straight into
the plate with no jam nut, so the pattern is **Ø.010 RFS**, the cap for a tap
with no ream or register (#2326).
At the level installed pose the world top is **983.1932 mm** and the underside
**976.1932 mm** (`top_frame_plane.KNIFE_Y` plus each local face). The matched bracket mounting row also rises **0.96 mm**;
the bracket body and threaded-lever installation stay fixed.
The full-width lower face eliminates the integral underside pad and its step.

View G locates the boss's upper axial face at **Y=+9.525 mm** relative to the
coefficient top at **Y=+3.50 mm**: the actual-edge native vertical dimension
measures **6.025 mm**, printed **.24** under the `.XX` ±.01 in band. Its
attachments are the boss upper rim and the actual +Z coefficient-top edge,
with projected +Y checked before annotation and attachment/value rechecked
after settling. The **19.05 mm** boss length remains; the counter web is
**7.00 mm** thick and shares both coefficient-plate faces at **Y=±3.50 mm**.
The boss, web and coefficient plate all share Y=0: VIEW G prints the R.60
rib crest **.46** above datum C (**11.74 mm**, `.XX`), tying C to the
cylinder's axis, and VIEW F each seated knife ridge **2X .064** above datum C
(**HEX_H/2 − COEFFICIENT_TOP_Y = 1.634 mm**, `.XXX`), the insert's controlling
height; each slot floor is made to its insert (note 2).
Both locations remain associative native dimensions, not typed values.

The source-neighbour intent is **X reach 35.814 mm (1.41 in) before the worst
protruding anchor-shank footprint at X37.970 mm** (no jam nut, #2326), not a claim of axial separation. Charging the
printed rib reach (**1.41 ±.01 in**, at most 36.068 mm) gives
**37.970−36.068 = 1.902 mm** geometric
X clearance. Native full-interference validation must still qualify the
rib/anchor-shank, screw-head/knife-mount and installed-neighbour clearances.

The middle rib's negative-X contour retains its nominal geometry but is now
controlled by **MiddleRibCounterAngle@MiddleRibProfile**, driven from the
**CounterFlankAngle** native equation
`atn("ArcR" / sqr("SumH" * "SumH" - "ArcR" * "ArcR"))`. In SolidWorks' degree
dialect this is `degrees(asin(RIB_WRAP_R / abs(TIP_X)))`
(**11.53695903281549°**), without a rounded degree literal.
One upper-flank angle to an on-axis construction ray controls
both tangents through their shared apex and coradial wrap arcs; no second
angle or mirror relation is added. Native readback requires both counter
planes, their derived apex at **X=−76.20, Y=0 mm** within **0.000001 mm**,
and the exact angle value. Its native state is driving (2) at creation and
equation-controlled/driven (1) after binding, matching the same part's
equation-bound plate-width dimension. The drawing imports one decimal under the ordinary
title-block angular band, without a tighter local tolerance or reference
parentheses. **SumH** remains the web/boss authority, not a second rib-apex
dimension.

All three positive-X ribs now share the **R15.24** wrap, tangent flanks and
**R.040** transitions into the coefficient top/bottom faces at **X=35.814 mm**;
the negative-X middle-rib contour is unchanged. The title block's
**INSIDE CORNERS R.040 MAX** row controls the roots and blends; no local
callout repeats that ceiling (`[dwg.spec.title-block]`). The bounded native
R.040 controls and geometry guards cover the modeled profile transitions
and rib inner-cap side roots against the plate, pivot cylinder and counter
web. Further families model every remaining inside corner, all without
tangent propagation:

- **CoefficientUndersideRootFillets** and **CoefficientTopRootFillets**: both
  coefficient faces to the pivot cylinder between rib caps, at X≈+12.21 mm.
- **CounterWebTopRootFillets** and **CounterWebUndersideRootFillets**: both
  counter-web faces to the cylinder at X≈−12.21 mm, from the middle-rib caps
  to where the web's side arc leaves the cylinder (|Z|≈56.79 mm).
- **CounterWebJunctionFillets**: the boss rim on both web faces, the two
  web-side creases into the boss at its Z extremes, and both creases at
  X≈−59.06 mm where the negative-X middle-rib flanks sink into the web
  faces. With the 7.00 web the flank stays inside the web wherever it meets
  the boss (1.94 mm above Y0 at the boss rim), so no flank-to-boss junction
  exists.
- **CounterWebSideRootFillets**: where each web side arc leaves the pivot
  cylinder (|Z|≈56.8 mm), across the web's 7.00 mm. The blend between the
  crossed cylinders need not be analytic; its feature radius carries the
  R.040 MAX band and an exact envelope bounds its faces.
- **KnifeShoulderFillets**: each stub's six lateral faces and ridge round
  into the body end face, under the same title-block **R.040 MAX**; the two
  lower flanks' roots meet mitred at the sharp bottom vertex. They occupy
  |Z| 76.20 to 77.22 mm; the worst-case knife-mount face is at |Z| 79.95 mm, so
  the seat and rock are unaffected (2.73 mm clear). Delegated ruling
  (coordinator, 2026-11-09), no precedent, prompted by the owner's question
  "why not leave default radius": knife-stub roots take the title-block
  R.040 MAX; the #1625 **R.020 MAX** figure (R0.5 in mm) had no functional
  basis. Awaiting owner review in
  [#2144](https://github.com/pedropaulovc/harmonic-analyzer/issues/2144).

These remove the former **RV-02** sharp-junction exception (b2c8d954,
2026-10-18) by owner ruling 2026-11-09.

The longitudinal picks derive from **sqrt(CylR² − FaceY²), FaceY** and the
midpoints of the actual two inboard runs. They are applied after the three
cap-root families, while these mid-run edges still exist. Each family's added
native volume must be strictly positive and no more than
**2R² × (sum of selected edge lengths + corner neighbourhoods)**. Exact
six-direction sheet-body extrema bound every new surface: a longitudinal face
to its own tangent section plus finite corner neighbourhoods, and both runs
must contain native **R.040 cylinders parallel to Z at the derived tangent
centre**; the web family to the web faces ±R, outside the boss's top seat and
inboard of the crease; the knife roots to one shoulder radius off the end face
around each hexagon. A nonanalytic corner patch cannot replace a missing run
or evade the bounds. Every family participates in the native radius/MAX-band
readback, and all envelope audits run again on the final rebuilt model.

The complete bounded coefficient-blend envelopes are X-disjoint from both receiver
pilots, charging the printed pilot radius, drill wander, ordinary free-edge
variation and actual-axis position bands.
Their Z envelopes stay inside the rib caps' finite neighbourhoods and away from
the receiver entry/body-end/knife faces; their X reach stays clear of the spring
and anchor-shank lane and outer plate edge, and neither Y envelope reaches the opposite seat.
The analytic section adds material only. Receiver wall proofs therefore take
**no extra wall credit** for these blends and retain their independent pilot
and connected-material gates.

There is no end ledge or reference-only **(0.44)** contract: the former
pad-step scope and RV-04 ledge exception are removed. The lever is gray iron,
ASTM A48 class 40C, with its knife edges as machined, not hardened (delegated
ruling 2026-11-17, #1611 option A, owner review on
[#2144](https://github.com/pedropaulovc/harmonic-analyzer/issues/2144);
precedent: owner ruling 2026-11-10, #2334 B1).

The screw/grip, engagement, tip-gap and bottoming-tap-lead guards are retained.
The bounded **.26 ±.01 in** drill (6.604 mm model depth) now runs into the connected coefficient
plate instead of relying on a special deep rib. Native **4.95 ±0.0508 mm**
full-thread metadata remains a screw-stack input, not a maximum imposed by the
printed **.195 MIN**. An unbounded MIN drill remains unacceptable.
`magnifying_bracket_joint_layout` owns those stacks and the independent
pilot-only material budget. The **.128 ±.002 in** actual-top row location
places both receiver axes at local **Y=+0.2488 mm**; the matched bracket holes
and screws follow it without shifting the bracket body, seat or threaded-lever pose.

The drawing retains **6 views**, reduced from 9 by removing C-C and H-H and
combining knife detail D and ridge detail E into **D at 10:1**, with the
knife dimensions, ridge **R.004 MAX** and datum A together. The rib-side/profile
R.040 ceiling comes from the title block, not a redundant local VIEW G callout.
The six views are the sheet-1 top/plan view, VIEW G, sheet-1 standard isometric,
sheet-2 VIEW F, Detail D, and the existing sheet-2 isometric reoriented to
underside rear-bottom-right **(+X,−Y,−Z)** at **1:4**. This exposes the receiver
underside without adding a seventh view; there are no sections.
The underside pictorial remains useful for the lower longitudinal blend and
reentrant rib roots; the standard top isometric does not replace it. Detail D
cannot be removed merely because the ribs are uniform: it uniquely owns the
knife envelope, ridge radius and datum. This change simplifies rib dimensions,
not the actual six-view count.
`PlateThickness@PlateProfile` remains model-owned at **7.00 mm**, printed
**.28** under the two-place ±.01 in band. Changes to wording or annotations still require
fresh native acceptance.

Datum A remains on the actual **−Z knife ridge** in Detail D. The plan's
owned theoretical-sharp centreline now uses that same stub for the anchor-X
and spring-row BASIC dimensions. The two stubs share one nominal axis, so
this does not correct the **39.85** nominal or change any numerical control;
it removes the opposite-stub association. Native acceptance must inspect
the longer dimension witnesses instead of suppressing them.

Native nominal dimension readbacks use a fixed absolute allowance of
**1e-9 m (1e-6 mm)** with no relative component, matching the builder's
native dimensional checks. This applies to the imported plate thickness
and knife-ridge radius, not their manufacturing bands.
Length globals enter the inch document with explicit `mm` units; their
equation-driven SI readbacks need not exactly equal the requested decimal
(the 7 mm native readback can be **0.006999999969999999 m**).
This numerical allowance does not enlarge a printed MAX limit or any
tolerance deviation. After capture, the thickness check still requires the
same native display/model objects and exactly unchanged full name, raw
value and tolerance metadata, even for a change smaller than that allowance;
the existing view-ownership and visible free-end witness proofs also remain.

The r6 native display includes a horizontal text leader as well as the two
thickness witnesses. The check selects exactly one horizontal witness at each
projected plate-face level, retaining the native-gap/free-end origin and
arrow-intersection proof; extra horizontal ink must join the arrow-axis
dimension line. Duplicate face-level candidates are refused. Recorded r6
tuples cover initial and settled checks without implying a regenerated
drawing has passed.

Native layout iteration moved VIEW F and its annotations clear of Detail D
while preserving the receiver coordinates, source-detail circle and owned
receiver centreline. Receiver-callout and caption placements live in the
drawing recipe instead of a second set of coordinates here.

Detail D retains the complete 10:1 knife envelope, native exterior angle arc,
outboard flank text, ridge round and datum A. The flank-text shelf sits below
the detail boundary and height dimension; its native leader clearance still
requires rendered inspection. Local witness gaps preserve their attachment
landings; the parent-view identifier must clear the screw-pattern dimensions.

Recorded historical ink and analytical replays are not after-change
acceptance. Native readbacks, audit and enlarged-sheet inspection must prove
the complete text, leaders, witnesses, source circle and isometric clearance
on both sheets, with all dimensions and six views retained, with no sections.
The r7 `19X7.06` BASIC-box left-border strike lies in whitespace
(prefix ends **284.309 mm**, border **284.6645 mm**, value begins
**285.731 mm**); the enlarged PDF is visibly unstruck, so it is unchanged.
Known edge-missing collector artifacts remain reported, not demoted.

The part authors every printed decimal place (`sm_summing_lever_spec.DRAWING_PRECISION`)
and the drawing imports them unchanged; the body-end **PlateLength** is read
back immediately after its top-view import. It prints **6.25** under the
two-place **±.01 in** band (#1038 owner ruling 4: the body's front, −Z, end
stands .25 in farther out than datum B's end, so the .300 in spring row keeps
a `[dwg.dfm.walls]` wall at both ends; `sm_summing_lever_spec.SPRING_TAP_END_WALL_MIN`
refuses at import below it). The receiver pilot-material budget charges that
band at the opposite end (`PLATE_L_DEVIATIONS`). The receivers and the
MHA-MG-01 seat ride the extended end. Native precision/ink acceptance
remains pending with the layout changes above.

**Historical source-only material/gravity estimate (against #1761, b2c8d954,
at the prior 8.20 receiver depth).** The following numbers describe the earlier
rib dimensions and downward-only slab, not the current centered plate/web design, and are not current
mass/CG acceptance values. The gross downward box is 10.080 cm³, but it overlaps the
existing cylinder and ribs. Integrating the source prism unions gives
**+5.808 cm³** for the plate
extension with the old ribs plus **+0.961 cm³** for the shared-rib reprofile:
**+6.769 cm³ net**. The signed-delta centroid is approximately
**(22.744, −3.517, −0.0777) mm**, not the final part CG or the centroid of
only the added material; some old upper-flank material is removed.
The source first moment is **∫X dV ≈153,950 mm⁴**. With explicitly
illustrative density **7.2 to 7.85 g/cm³**, that is about **49 to 53 g** and
**10.87 to 11.85 N·mm** of additional level-pose gravity moment. The estimate
includes the R1 in-plane rib transitions and overlap subtraction but
**excludes out-of-plane root-blend changes**. Unchanged cuts cancel only
under the retained containment/seat contracts. These are ideal-profile
estimates, not native mass/CG acceptance values.

Added +X weight **reduces the required counter-spring tension**. Its relevant
installed margin is the force above the measured **initial-tension floor**,
not catalog maximum load minus operating force and not the full catalog
force span. `solve_bank_balance` and the default error budget omit lever
gravity; neither qualifies this change. Native final mass/CG readback
(including the implemented blends), underside and full swept-clearance
qualification, and measured installed balance throughout the operating
poses remain outstanding. The opt-in
`diagnostics/diag_stock_spring_gravity.py` is an existing native gravity
probe, not evidence that it has been run for option A.

| part | stock / form | key features | machinability hazards | setups | route |
|---|---|---|---|---|---|
| **`sm-summing-lever`** | machined-from-solid organic first-class lever; coefficient slab and counter web both 7.00 thick, centered Y±3.50 | solid pivot cylinder Ø25.4×158.75 (**no bore**; Z −82.55..+76.2 about the spring datum, #1038); 2× unchanged hex knife trunnions protruding 21.717 each end; 20× #6-32 through-taps in the 7.00 slab @ 7.62 (.300 in) pitch (Ø2.705 tap drill), anchors threaded straight in (no jam nuts, #2326); one #10-24 tap through the Ø19.05×19.05 summation-anchor boss, its anchor threaded straight in; shared R15.24 tangent positive ribs; bounded R.040 MAX side roots, profile blends, longitudinal plate/web, boss, crease and knife-stub root blends at every inside corner | delicate knife ridge; slender trunnions and cantilevered faces complicate workholding; small through-taps require controlled tapping; independent pilot wall guards retain the .080 in (2.032 mm) pilot floor | multiple setups; native/CAM route not yet qualified | **machined from solid**, per registry; spring seats and matched bracket rows follow the centered plate; mounts stay fixed; evaluate hardened knife insert separately (§6) |
| **`sm-knife-mount`** | rectangular block 25.4 ±0.8 wide ×29.6×14.0 (bar/plate), 4140/4142 HT pre-hardened bar, 27-32 HRC as supplied and not heat treated, the bore reamed once to its printed band and B drilled #30 (owner ruling 2026-11-10 (Pedro), #2334 option B1; widened to 27-32 HRC per owner ruling 2026-11-24, #3516; supersedes the 2026-11-08 harden-less O1 ruling; B drilled: owner ruling 2026-11-24, fit audit OQ19); **2 identical** | Ø.4985 +.0015/0 (12.662 +0.038/0) reamed through bore, cut by the .4990 reamer (owner ruling 2026-11-23, tool audit Q13: "dia .4985 +.0015/0 (owner chose against the agent's recommendation to keep .4720); no 12 mm reamer"; the book's close bore, ch18 p.42, was Ø.472: this bore is 5.6 % larger), centre .824 (20.9296) BASIC below the top face (`BORE_CY` −6.0636 from the knife-edge origin, the crown .57475 under the top face, block top +14.866, clamped to the casting underside); #10-24 UNC-2B bottoming tap on the bore axis: #25 Ø3.7973 under the title-block DRILLED HOLES +0.10/0 row, cylindrical drill depth .438 ±.002 (11.1252 ±0.0508), full thread .375 ±.005 (9.525 ±0.127); fully charged drill-point crown web 2.0997 (≥2.032), no break-in (conservative proof envelope Ø3.924, above accepted MAX Ø3.8989; point MIN 117°); one MHA-SM-VN-53 slip hole cut from the top seat, full diameter 9.398 deep over a 118° drill point (owner ruling 2026-10-24, T+H3; owner decision 2026-11-19, #3124 item 4): datum B, a #30 Ø.1285 (3.2639) blind drilled round hole under the title-block DRILLED HOLES +.004/0 row, 7.62 (.300) +X of the tap axis, ⊥Ø.001 to A. Owner ruling 2026-11-08 (Pedro), #2144 item 11.3 (scheme S1) deletes the −X slot (datum C) and its notch: the bore carries ⌖Ø.008 to A and B (datum C) plus a separate ∥.002 to A, and the tap is cut on the part at ⌖Ø.005 | A | B | C▷ (owner ruling 2026-11-10 (Pedro), #2334, S1 and margin option 1a; formerly spotted through MHA-FR-02's #10 hole); the bore's yaw about B is set at MHA-SM-00 by a (Ø.49) × 8.0 in gauge bar through both mounts' bores, turned until it slides through both mounts, DIA .496 MIN (#2334, S2; owner ruling 2026-11-24, fit audit S6, replacing the .0026-.0041 matched fit of owner ruling 2026-11-20 (Pedro), #2499; a straight bar through two conforming bores pitched within ∥.002 and at opposite heights in ⌖Ø.008 needs .00255, so the floor stands .00005 over that corner pair's largest bar, under the shop's .001 reading unit, and the trial governs): knife rock 8.53° worst against the 5.0° floor (7.12° in the former Ø.4720), the far-end offset 0.1103 being the bar's .0040 diametral clearance in the largest bore plus the lever ridge's yaw from that clearance over its 166.25 minimum mouth span (#1038: the front mount stands .25 in farther out); the block keeps its 1.17 height, so the bore's bottom wall is 2.083 (.0820) at worst against the .080 target | hold the explicit tap/drill depth bands and accepted pilot diameter/point-angle bounds to preserve ≥2.0 crown web; all joint webs ≥2.0 at printed worst cases | 1-2 (square block, bore one axis) | manual (×2). Modified #10-24 hex-head Bolt MHA-SM-VN-52 (92314A253, cut under head at MHA-SM-00 step 4 to its hole's measured crossbar-underside-to-washer-top stack plus .351 ±.005 in (8.9154 ±0.127); 46.70 nominal, printed (1.84) as a reference) and new 18-8 SAE washer MHA-SM-VN-54 (96659A104) clamp the block to the top-frame's integral crossbar through a letter E drill Ø6.350 (.250) #10 clearance on D within ⌖ .010 | D (owner ruling 2026-11-24, fit audit OQ19; the letter C of the owner ruling 2026-11-06 before). Crossbar width 25.0 ±0.8, symmetric about X=−15; washer seat on the whole faced top (no SPOTFACE), 36.50 (title-block .XXX ±0.13) above faced underside. Nominal reach 8.9173, range 8.7884 to 9.0424; full-form engagement MIN 7.730067 ≥7.239, tip air MIN 0.3556. The bolt goes in plain, without threadlocker (coordinator ruling 2026-10-16: a doweled static clamp needs no lock). One MHA-SM-VN-53 dowel per mount (98381A473, 1/8 ×3/4) presses 11.94 into a Ø3.150 +0.013/0 blind ream, full diameter 12.70 MIN over a 118° drill point, in the crossbar's faced underside, until it stands .28 ±.01 proud (set at MHA-SM-00, owner decision 2026-11-19, #3124 item 3) (0.015 to 0.033 interference), .300 ±.005 (7.62 ±0.127) +X of its bolt axis at the same Z and ⊥Ø0.025 (.001) to A (owner ruling 2026-11-06), pierced by a #51 (Ø1.70) knockout drilled up from its drill point on the ream's axis; its proud end slips .0032 to .0074 into the block's drilled B, so the block fits one way round only (owner ruling 2026-11-08 (Pedro), #2144 item 11.3: the −X reams and their ⌖ frames are deleted). The #10 holes' ⌖ .010 | D to the bar's two-face width median datum D limits their X shift to ±0.127, retaining the Z socket station and ≥2.0 webs. The former #6 socket-head counterbore route is obsolete |

The hanger clearance hole is a **letter E drill, Ø6.35 (.250)**, under the
title block's DRILLED HOLES +0.10/0 row (Ø6.452 at most; owner ruling
2026-11-24, fit audit OQ19, superseding the 2026-11-06 letter C): undersize would fail bolt float. With this maximum hole diameter and
the MHA-SM-VN-53 press reams (owner ruling 2026-10-24, T+H3; one per
station, .300 ±.005 from the bolt axis, since owner ruling 2026-11-08
(Pedro), #2144 item 11.3), the worst-case screw-to-ream web is
2.302 mm. The crossbar's sides are as welded (owner rulings B2 and B5,
2026-11-10, #2333), so the walls to them are charged at the bar's least
printed width, .99 − .03 on the faced underside: the ream keeps 2.545 mm to
the bar side (2.483 mm at its underside mouth, inside the title-block
break), and the #51 knockouts (Ø1.70, DRILLED HOLES +0.10/0) keep 3.098 mm
to the bar face and 2.855 mm to the screw hole
(`build_fr_top_frame.PIN_HOLE_SCREW_WALL`, `PIN_HOLE_BAR_WALL`,
`PIN_HOLE_MOUTH_BAR_WALL`, `KNOCKOUT_BAR_WALL`, `KNOCKOUT_SCREW_WALL`), each
over the 2.032 mm (.080) target. The ream's full diameter is **.50 MIN**
deep, open above, so the ream walls are charged over the whole grip. Owner
decision 2026-11-19 (#3124, item 3): each ream is drilled and reamed to a
118° drill point, and MHA-SM-00 step 1 presses the dowel to its proud
(DETAIL A), not to a floor, so the former FLAT BOTTOM, its corner limit and
the .0124 floor land (machinist exception RV-06, now removed) are gone; THRU
was checked and rejected, because the exit at the faced top would sit under
the MHA-SM-VN-54 washer's rim. The 1/16 in punch still lands at least
0.3157 mm inside the pressed end's flat at the drawn coaxiality's implied
±0.127 per axis. Each knockout is a ~14 D run (23.49 mm from where it meets
the shallowest ream's drill point to the top at the grip's far limit):
the shop drills it with a pecked **taper-length #51** (2 in flute, 3-3/4 in
overall), whose flutes clear the 36.63 mm from the underside, and removes a
dowel from the faced top with an extra-long 1/16 in pin punch or drill-rod
drift of at least **36.63 mm** reach (`HANGER_KNOCKOUT_PUNCH_REACH_MIN`).

The washer-seat grip is the model's actual driving thickness dimension
`HangerGrip@Crossbar`, **36.50 mm** (1.437) from the finished underside to the
whole faced top, except the four corner bosses that remain 4.57 mm (.18) proud.
The builder authors no band on it and section F-F imports it bare under the
title block's .XXX **±0.127 mm** band (owner ruling 2026-10-18; #290 prints
it 1.437). Both its ends are faced planes, so the as-welded ±.03 does not
reach it (owner ruling B2, 2026-11-10, #2333); there is no
hanger spotface, separate floor driver or cleanup-stock offset in the model.

On the MHA-FR-02 CROSS-TAPS sheet the near wall is the same **#10
close clearance, Ø.206** (owner ruling 2026-11-05, `fr_frame_cross_screw`),
called out natively as `4X ⌀.206 / DRILL TO SOCKET`, and the native 10-32
hole callout's mate line states **`FAR WALL ONLY`**. Because the clearance
consumes the tap's entry rim, the tap callout
attaches to the far mouth, where the tap drill breaks into the socket, seen
through the clearance. The requirement travels with the feature, not a
detached A-A note; the Hole Wizard still owns the thread depth, from the
counterbore floor. Owner ruling 2026-12-07 (Q64 A) cuts each counterbore,
#4 clearance and #21 far-wall hole in its loose boss before welding: each
floor is located **.66** from its own boss's axis (replacing D5's .62 from
the socket axis), the cross-screw axis prints **.90 ±.03** below the boss
top (the model's `CB1FromTop`, as welded), and each side rail's cope takes
a #21 hole **.50** deep on that axis, so the tap callout prints
`⌀.159 THRU BOSS, ↧.50 INTO SIDE RAIL` instead of a drill depth the
two-piece hole cannot hold. The plumb barrel the counterbore is cut in
leaves the fillister head **.0012** under the mouth's lowest point at the
printed limits (`COUNTERBORE_PRINTED_HEAD_RECESS`). The walls to the socket
bored after welding charge the boss's ⌖ Ø.06 | A | B: near wall **.1155**,
cap ligament **.085**, clearance-to-cap ligament **.113**. The print-worst
far-wall engagement is **11.34 mm (2.35D)** at the 0.7P tip (**10.70 mm,
2.22D**, at 1.5P), against the 1.5D = 7.24 mm floor;
`build_fr_top_frame.TOP_CROSS_SCREW_FAR_WALL_MIN_ENGAGEMENT` proves it.

The A-A cap-recess-depth callout retains its full **MHA-FR-VN-54** skirt
mate, three qualifier rows and **16.30 +0.3/0.0 mm** band. Its native sheet
anchor is **(382, 158) mm**, 4 mm left of the former placement, with the
same boss-face and recess-floor attachments. The longer parent-scoped name
left only **0.21 mm** between the underline and border strokes at the old
anchor. The regenerated native PDF measured **4.21 mm** of border air;
subsequent native inspection must retain that gap and check the neighbouring
boss-height callouts. The **1.0 X 45 DEG CAP / GOOSENECK TOP** chamfer keeps
its original creation point and exact-vertex measurement, while its native
text-only jog moves the three rows to **(315, 174) mm**. Native inspection
found that enabling `OffsetText` re-dressed the dimension line from
**y = 153.6656 mm** to **y = 162.000 mm**, the unchanged creation-point y.
The measuring vertices and 1.0 control are unchanged; the native dimension
line's paper placement is not invariant. The text shelf is now separate
from the dimension line and witness overrun. Inspection must distinguish
the offset leader joining its own native arrow/witness widget from a
text/witness strike, and confirm clearance to the 4.5 boss-height leader.

The top-frame's live view identifiers are **H-H** (front/rear rail section),
**DETAIL J** (underside hub enlargement) and **K-K** (set-screw boss
section); DETAIL L retired with the crossbar's dowel slot.
Datum A is new: the faced underside on F-F, to which the two press reams
carry **2X ⊥Ø0.025** (.001, RV-05; owner ruling 2026-11-06). The press
reams are no datums: owner ruling 2026-11-06 retired the crossbar's datums B
and C and the ▷ modifier, and owner ruling 2026-11-08 (Pedro), #2144 item
11.3 deletes the −X reams and every ream position frame (the 2X ⌖Ø0.10
(.004) | A | D, SEP REQT pair frame with them). Datum D and A-A/E-E/F-F/VIEW G
are unchanged. Owner rulings 2026-11-10 (#2333) add datum B, the 4X socket
pattern (no relation to the retired ream datum B), on HOLES-SOCKETS. Sheet 7,
WELDMENT, carries the item table, the weld symbols and note, and datum D's
as-welded width and station (#3891 Q18 A retired the cast datum targets).
Section stations, endpoints,
profiles, orientations and scales retain the historical B/E/D placement
calibration; old B/D glyph bounds do not establish H/K glyph clearance.

Owner ruling 2026-10-24 (T+H3) retires the crossbar's dowel slot and round
slip holes, and owner ruling 2026-11-08 (Pedro), #2144 item 11.3 (scheme S1)
leaves one dowel per mount. Each knife-mount station carries one
**Ø3.150 +0.013/0 mm** (.1240 +.0005/0) blind press ream, **11.94 ±0.25 mm**
deep from the faced underside to a flat floor, into which its MHA-SM-VN-53
dowel presses to the floor; it is
pierced on its axis by a **#51 knockout** drilled up from its floor on the
ream's axis (no setup note), which exits at the faced top under the MHA-SM-VN-54 washer
(the washer's bearing width round the hole, not an unbroken ring inside the knockout, is its seat: owner ruling 2026-11-24, fit audit C12). The ream
stands **.300 ±.005 in** (.XXX) from its bolt axis at the same Z on F-F, with
no position frame: the bolt-float stack charges exactly that band. The
former −X ream, its BASIC span and its ⌖ frame (owner ruling 2026-11-06's
BASIC 7.620 either side of D under 2X ⌖Ø0.10 | A | D, SEP REQT) are
deleted, so the block fits one way round only, and the MHA-SM-02 slot
(datum C) is gone too. The block may turn about its one dowel; a (Ø.49)
gauge bar through both mounts' bores sets the front mount's turn at
MHA-SM-00 step 5, and the rock gauge sets the rear mount's at step 6G: its
bolt stays finger-tight through step 5, comes out at step 6 to re-hang the
mount on the lever's stub, goes back finger-tight at 6E and is tightened
only at 6H (#2400).
The F-F and underside-locator annotations belong to `draw_fr_top_frame`
and need native inspection (the knockout callout's leader now lands on the
front ream); the historical slot-text placements and glyph clearances do
not carry over.
The native 36.50 grip text sits on its line right of F-F's profile at
**(158, 75) mm** (`HANGER_GRIP_TEXT_XY`).
The top-frame recipe sets and reads back drawing-document wireframe curve
quality (Custom, value 100, high curve quality enabled) before creating views.
This per-drawing tessellation control is independent of the views' precise
HLR mode (`Faceted=False`); it does not change geometry, dimensions, tolerance
exceptions, crops or scales. Successful preference readback or offline tests
do not prove smooth exported ink: inspection of the resulting native drawing
and actual exported vector PDF is required.

The whole top except the four corner bosses is finished Ra 3.2 µm, and the
four boss tops are faced too, with their own native Ra 3.2 µm symbol (owner
ruling B3, 2026-11-10, #2333). The right
(west) rail alone remains flat within 0.04 so both MHA-CH-07 keeper bores
align. The finished underside and knife-mount pose remain unchanged.

The flange corner crops and convex edge breaks are judged at the
print's limits, not on the nominal model. Each corner's crop chord ends on
the smallest printed corner-boss barrel at the farthest printed rail faces
(`CORNER_CROP_BOSS_R_MIN`, `CORNER_CROP_FACE_OFFSETS`), so no conforming
frame keeps a flange nib outside a barrel. The 1/16 in × 45° break goes
only on edges that hold its print-worst leg and sliver land at those limits:
the rails' flange undersides (3.81 and 5.72 mm of shelf,
`T_FLANGE_SHELF_PRINTED_MIN`) and the hub rib's outer bottom beside the
set-screw boss (4.19 mm, `HUB_RIB_STUB_PRINTED_MIN`) do; the .99-wide
crossbar's flange undersides (0.76 mm) do not, once its web and sides take
the as-welded ±.03 (owner ruling B2, 2026-11-10, #2333). The break
itself keeps .06 at the title block's ±.01: at the as-welded ±.03 two legs
(4.57 mm) would overrun that 4.19 mm stub. The model leaves the rest unbroken
at .06: the crossbar's flange undersides, the gusset hypotenuses under the
knife seats, the crossbar's front full-depth side bottoms, the rib's inner
bottom, the V-gussets and the set-screw boss's edges on the faced top. The
front side bottoms are no longer under a knife seat (#1038 moved the front
station .25 out) and are not broken .06 like the rear ones: each is an
as-welded underside edge clear of every mate (owner ruling 2026-11-20
(Pedro), #2620 option B). Owner ruling 2026-11-07 scopes general note 1 to
the convex edges the views show chamfered, so those edges take the
title block's .010 break and nothing on the sheet reads SHARP. That break
(`TITLE_BLOCK_EDGE_BREAK_MAX`, 0.254) stays inside the knife seats' 0.5
edge-break clearance, and the dowel reams' underside mouths keep their wall
to the crossbar side inside it (`PIN_HOLE_MOUTH_BAR_WALL`). No band is
tightened to recover a break.

The grip no longer sets **MHA-SM-VN-52 thread engagement**: MHA-SM-00 step 4
cuts each bolt to its own hole's measured stack plus **.351 ±.005 in** (8.9154 ±0.127 mm)
reach. The crossbar median datum D controls the hanger axes in X only:
their BASIC X location is on D.
Owner rulings B5 and D2 (2026-11-10, #2333) replace the D locator from the
left bosses' tangent: D's station is as welded and prints **8.35 ±.03** from
the west socket axes on the WELDMENT sheet (`build_fr_top_frame.D_STATION`),
and the hole table's BASIC origin is the virtual sharp of the rear-west
boss's west and rear tangents (`[dwg.views.datums]`: a corner, never a hole centre). The hanger holes
left the table; their front and rear Z stations print .XXX from the front
socket axes (.854 and 7.959) and remain ordinary toleranced dimensions.

The mount's tap is cut on the part at **⌖Ø.005 | A | B | C▷**, datum C the
reamed bore, which only clocks it about B (owner ruling 2026-11-10 (Pedro),
#2334 option B1, S1, superseding the spot-through of sm Q3; zone Ø.005 by
margin option 1a of the same date, superseding B1's Ø.008, which left 0.018
of bolt spare once the gauge bar's play was charged; machinist exception
RV-06), and is charged its zone's radius (0.0635). Owner ruling
2026-11-08 (Pedro), #2144 item 11.3 (scheme S1) hangs each block on one
dowel, pressed into the crossbar and slipped into B, and the bolt. The X
leg is the ream's .XXX station (0.127), that tap radius, B's loosest slip
(the #30 drill's .0074, owner ruling 2026-11-24, fit audit OQ19)
and B's datum simulator, which within ⊥Ø.001 to A may sit t/2 off the pin
root: **0.2972 mm**. The Z leg is the ream's implied-zero SAME Z (0.127),
the same three block terms, and the turn the gauge bar gives the block
about its dowel: the bar line runs through both bores, each off its station
by the #10 hole's ⌖ .010 | D centring (0.127, owner ruling 2026-11-06), the
ream's station, B's slip and simulator and the bore's ⌖Ø.008 radius (0.414
in all), at opposite limits over the 180.47 station spacing, a **0.294°**
turn; each block also turns on the bar by the bar's own .0040 maximum
diametral clearance over its shortest 13.72 bore, a further **0.424°**
(owner review of #2334; owner ruling 2026-11-24, fit audit S6: the bar is
turned until it slides through both mounts, DIA .496 MIN, replacing the
.0026-.0041 matched fit of owner ruling 2026-11-20 (Pedro), #2499). The tap, clocked
to the bore, turns with the block through **0.718°**, moving 7.62 from B
across by 0.0955: **hypot(0.2972, 0.3927) = 0.4924 mm**. Full-crossbar
drill drift over the printed grip's thickest **36.63 mm** (36.50 + 0.13) is
**0.1918 mm**; together they consume 0.6842 of the **0.762 mm** radial
float (the E drill's Ø6.35 minimum less the bolt's 4.826 major, halved),
leaving **0.0778 mm** (and a 1.472 mm washer bearing width round the hole). The rear mount, re-hung on the lever's stub at MHA-SM-00
step 6 and swung about its dowel until the rock gauge passes, may turn
**1.424°** inside its bolt float, above the 0.718° the bar line and play can ask of
it (`build_sm_summing_assembly.KNIFE_REAR_YAW_RANGE_DEG`). The block
carries no dowel-pattern frame: datum B is its round hole.

Owner ruling 2026-10-27 (#2016 option A) bounds the pin-to-hole tilt the
slip fit must take: the crossbar ream carries **⊥Ø0.025** (.001, owner
ruling 2026-11-06) to the faced underside and the block's round hole B
**⊥Ø.001** to A (the slot and its ⊥ are gone, owner ruling 2026-11-08
(Pedro), #2144 item 11.3). At the shortest printed depths less the floors'
corners (the ream's CORNER R.003 MAX; the block's title-block R.040 MAX,
since nothing seats on its floor) and less a 0.5 lead allowance (11.11 ream
wall, 7.63 hole wall), they tilt the pin against its hole by 0.1310° +
0.1908°. The lead allowance is
conservatism beyond the print, not an undersize tail: each hole's size band
applies over its full depth, so a conforming ream is full size to its floor
corner, the pin bottoms and the proud length holds.
An assumed 0.01 conformity of the clamped seats across the block's shortest
13.72 seat depth adds 0.0418°; this is an assumption about
ordinary face-milled seats drawn flat by the bolt, not a drawing control.
The charge totals **0.3636°**, inside the **0.4032°** the tightest slip
(.0020 clearance) takes over the longest proud pin short of its rounded
free end (`build_sm_summing_assembly.KNIFE_DOWEL_TILT_CHARGED_DEG` and
`KNIFE_DOWEL_TILT_ALLOWED_DEG`), a margin of 0.040°: the seats bind past
.00077 in (0.0195 mm).

The earlier 2.020267 mm crown-web proof was undercharged: it used the
nominal Ø3.797 pilot and an exact 118° point, omitting physical drill
oversize and point-angle variation. The correction is a tap-depth and
finished-bolt acceptance change, not new material, a bore change or a pose
change. The native Hole Wizard pilot row uses the **#25 drill designation**
instead of a three-place diameter, without repeating the title block's
**DRILLED HOLES +0.10/0** band. The indexed row (`STUD_TAP_DIA_BAND`)
accepts **Ø3.7973 to 3.8973 mm** (`STUD_TAP_DIA_ACCEPTED`), from the true
0.1495 in #25 size; native callout
variables clear the duplicate band and verify the readback. The crown proof
charges the conservative envelope **MAX Ø3.927 mm** (`STUD_TAP_DIA_MAX`),
retaining the earlier rounded .XXX ±0.13 reading. It is 0.0297 mm above the
accepted maximum. That envelope is charged, not accepted: nothing is drilled,
inspected or passed to Ø3.927. The row also dimensions the physical point
using the native drill-angle variable (`<hw-drlang>`,
`swCalloutVariable_Drill_Angle`):
**#25 DRILL ▽ .438 ±.002 X 118°**. The callout names **MHA-SM-VN-52**
and states that the depth bands set its tip clearance; it does not prescribe
a tapping tool. With no duplicate diameter band, the callout remains inside
the four-row limit. The title block supplies default class 2B; the thread
row prints **#10-24 UNC ▽ .375** under the title block's .XXX ±.005. The native point and physical
acceptance limits are unchanged. The final native layout audit remains
active and must prove the rebuilt sheet.
The now-dimensioned point takes the title block's **angular ±1°**, giving
117° to 119°; the proof charges **MIN 117°**. This is not a claim that an
undimensioned tool point was already governed by the general angular grade.
The resulting point height is 1.2023 mm. With drill depth MAX
11.176 mm (.438 +.002), the built top at 14.866
leaves **2.1060 mm** over the worst-case bore crown, above the 2.032 floor
(`sm_knife_mount_spec.STUD_TAP_WEB_WORST`, `STUD_TAP_WEB_MIN`).
Full thread **.375 ±.005 in** (9.525 ±0.127 mm) gives MIN 9.398 mm, leaving
**0.3556 mm** tip air under the bolt's 9.0424 mm longest fit-up reach.
Drill-minus-full-thread runout is 1.6002 mm nominal and 1.4224 mm at the
adverse depth limits, above one 1.058333 mm pitch.

**Modified hanger-bolt shop route (MHA-SM-VN-52, two).** Source McMaster
92314A253, 18-8 stainless plain external-hex #10-24 UNC-2A ×2 in stock;
retain the supplied head. Leave the supplied length uncut at the bench:
MHA-SM-00 step 4 seats washer 96659A104 on each crossbar hole's faced top,
measures crossbar underside to washer top, and cuts the bolt to that plus
**.351 ±.005 in** (8.9154 ±0.127 mm) under the head (46.70 mm nominal; the
drawing prints it as the reference (1.84)). Restore the cut-end chamfer to
**RADIAL .03 ×45°** under the title block's **.XX ±.01 in** and **±1°** rows,
and deburr the thread start. Retain the conservative inspection
limit **MAX 1 P incomplete tip** (P = 1.058333 mm). The minimum radial
chamfer (0.508 mm) gives tip-flat Ø3.7846 on the largest class 2A major
(4.8006 mm), below the #25 drill Ø3.797; the maximum axial chamfer extent is
about 1.052 mm, below 1 P. Retain **.418 MIN (10.6172 mm) threaded tail from
the cut end**, giving useful full form ≥9.558867 mm
after the MAX 1 P chamfer. Check the retained #10-24 class 2A thread with
a GO gauge. These are manufactured acceptances; the live SKU omits
dimensional tolerances and a conformity standard. Nominal head AF 7.9375 mm
and height 3.175 mm do not imply a supplier head tolerance or under-head
bearing-circle bound. The ordinary hex-head-on-SAE-washer joint is accepted
practice, not a guaranteed stress or material allowable; no head-minimum,
neck or radial-play inspection is required. Assemble with washer 96659A104
seated on the whole faced top, not on unfaced bar.
The washer's actual ASME B18.21.1 bounds are ID 5.4356 to 5.7658,
OD 12.573 to 13.081 and thickness 0.9144 to 1.651 mm; use the full conservative
0.3302 mm radial OD-to-ID runout in the support/clearance stack.
The top-seat support proof charges full washer float over the sourced
#10-24 class 2A external-thread major-diameter limits **4.61772 to 4.8006 mm**
(0.1818 to 0.1890 in; [thread chart](https://www.engineersedge.com/screw_threads_chart.htm)).
Washer-to-thread radial float is 0.57404 mm. The frame builder also
charges hanger-pattern mismatch, through-hole drift and washer eccentricity
against the actual top-face edge: each washer bears wholly on the faced top,
inside the crossbar's 1/16 in × 45° top-rim break (printed 1.6 X 45 DEG),
charged at its print-worst leg of 2.4 mm. No neck or radial-play inspection is added.
Over the printed grip (36.373 to 36.627 mm) and washer (0.9144 to 1.651 mm) the cut
ranges 46.0756 to 47.3202 mm, leaving at least 3.4798 mm of the 50.8 mm stock to
remove with its factory end; inspect the cut bolt's threaded tail and thread
gauge acceptance instead of treating these as new SKU dimensions or vendor
tolerances. Useful-tail coverage beyond maximum reach is
9.558867 − 9.0424 = 0.516467 mm.
See [live vendor evidence](../references/mcmaster/README.md).

This route is shop documentation, not a generated traveler. The part has no
`cad/process/` plan and is not enrolled (`_process_plans.TRAVELER_STEMS`). No COM or
farm validation of the route is claimed here.

### Cylinder gear + cam, connecting rod (T1: the 20 function generators)

| part | stock / form | key features | machinability hazards | setups | route |
|---|---|---|---|---|---|
| **`dt-cylinder-gear`** ×20 | round brass bar ~65; toothed disc OD64.41×3 + integral eccentric cam OD30.6×4.6228 (throw 8.64, lobe on the tooth space 1.5° clockwise of the +Y crest, 3.0° from the notch, #749); total H 7.62 (.3000, the channel pitch) | Ø9.550 (.3760 +.0005/0) reamed through bore on the Ø9.525 (3/8") arbor (**rides free on arbor, no keyway**); 120T involute 48DP PA20 (2.5D through-cut, patterned → **DXF/2.5D-machinable**); cam = plain eccentric circle (2.5D); **0.4 mm alignment notch** = the +Y co-phased timing datum | cam thin-side wall **1.80 mm** (.071 MIN, RV-01); notch kerf **0.4 mm** (.014 in screw-slotting saw on a 1 in saw arbor, fragile crests; the saw is to buy, `tools.cylinder-notch-saw`, [#2364](https://github.com/pedropaulovc/harmonic-analyzer/issues/2364)); 3 mm slender disc; **double-sided** (teeth+notch front / cam boss far face) | **≥2** (flip for cam boss) | **manual:** lathe bore+OD, teeth with a stock 48DP PA20 #2 cutter indexed on the BS-0 (see [Cutter plan](#cutter-plan); wire-EDM = outsource); the cam turned last on the lathe fixture MHA-DT-12-TL-01 (fitting sheet MHA-DT-12-TL-00), its throw set on the fixture's stub by indicator and its phase clocked by the pin in the notched tooth space (see [Cylinder-gear cam](#cylinder-gear-cam); .68° worst inside the print's ±.7°, [#2361](https://github.com/pedropaulovc/harmonic-analyzer/issues/2361)); **hold the +Y phasing identical on all 20** |
| **`ch-connecting-rod`** ×20 | 1/4 x 2 1018 CF flat, faced to .240; 2D outline ~7.4×1.61; ring .170 ±.002 with its near face .035 ±.002 from the fork's datum face, shank .13 with its near face .05 from the same face (both at the title block's .XX), fork .240; ring and fork on one mid-plane, the shank's .005 off it toward the datum face (the original's proportions, owner ruling 2026-11-18, [#3114](https://github.com/pedropaulovc/harmonic-analyzer/issues/3114)); black finish | Ø1.213 +.005/0 strap bore (rides the Ø30.6 mm MHA-DT-12 cam, clearance .008-.015; owner ruling 2026-11-21); the ring slides between the two tooth discs of its cam slot (.179 MIN) with .007 MIN total clearance, which locates the rod and, through the fork, its floating rocker arm; fork .390 wide, full R.195 crown on the pin, .710 long from the crown; tine .067 ±.002 from the datum face, slot .106 ±.002, .580 deep from the crown (#982); Ø.0775 pin hole reamed through both tines with no band, inside a Ø.014 position zone (owner ruling 2026-11-24, fit audit question 3; bought pin MHA-SH-VN-58 pressed in at assembly, ends dressed flush; user ruling 2026-10-09, PR #1292) | tines **.067** (.065 MIN, owner-accepted RV-02) beside a .106 slot (slitting saw or a 3/32 end mill in two passes, hold the 3-place band); both faces stepped (.13 shank ~6 long faced from the 1/4 flat: chatter/curl); the pin itself is the ream's gauge (sheet note 1: it does not enter by hand); a hole it enters by hand rejects the rod (owner ruling 2026-11-28: note 1's press fit holds, no bond); MHA-CH-01's top-pin ream is the same hole and takes the same controls | **2** (flip to face the second side; slot, drill and ream in the second) | **manual** (no CNC program yet); the outline (ring, shank, fork) is **route not selected** ([#2340](https://github.com/pedropaulovc/harmonic-analyzer/issues/2340)); face both sides to the two levels, slit the fork, drill + ream |

### Cone gears + shaft (T1: the 48DP PA20 train, tip gears fragile)

| part | stock / form | key features | machinability hazards | setups | route |
|---|---|---|---|---|---|
| **`dt-cone-gear`** ×19 (T012→T120) | round brass bar, extruded disc, face **7.4528 ±0.051** each, OD printed per gear at the AGMA (N + 2)/DP blank, +0/−0.05, capped by the cutter's form (`dt_cone_gear_spec.py`); tip gears T012 to T024 harder yellow metal (`material_tip_specification`; the title block still prints `Brass`, [#1080](https://github.com/pedropaulovc/harmonic-analyzer/issues/1080)) | T030+ round Ø9.525 bore broached for the land-1 1/16 key (1/16 A broach, 3/8 A bushing; keyway on +X, clocked to the phase-0 tooth); T024 reamed round Ø6.350 (+.0018/+.0010 in) and T012/T018 reamed Ø1.5621 (.0615 in, +.0005/−0 in), bonded slip fits (owner decision C1 keyed, 2026-11-09, PR #1992); 12 to 120 involute teeth PA20, tooth thickness ±0.075 (T012/T018/T024 +0.075/−0, which keeps their standard (N + 2)/DP blank: owner ruling 2026-11-22, [#2473](https://github.com/pedropaulovc/harmonic-analyzer/issues/2473) option G), 2.5D through-cut | **T012 web 1.725 mm (.0679 in) minimum** over its reamed bore (RV-03); T030 keyway-corner web .0631 in (RV-07); whole gear tiny → difficult workholding | ≥2 (turn/bore, indexed teeth) | stock 48DP PA20 range cutter per gear, **indexed**; T024 to T120 set up within 0.05 TIR of the finished bore (see [Cutter plan](#cutter-plan)). T012/T018: turn the OD and ream the bore in one chucking on the bar, then cut the teeth on the bar and part off; the sheet accepts them on tooth-space runout to the bore, .0015 TIR with the Ø.040 pin in every space (owner ruling 2026-11-21, [#3219](https://github.com/pedropaulovc/harmonic-analyzer/issues/3219) option D). Measure the keyed faces 64T to T030 as one stack and T024 to T006 as the bonded tip | 
| **`dt-cone-tip-gear`** ×1 (T006, MHA-DT-37) | C67500 bar (`stock.c675-round-3-4`, 3/4 in round turned to 5/8); six leaves Ø4.31 +0/−0.02 OD, face 7.4528 ±0.051, integral Ø.0615 in spigot × .76 south and Ø.0615 in pivot × .25 north, both −.0003/−.0013 in | DT6-FORM1 leaves, tooth thickness +0/−0.04; spigot bonded in MHA-DT-04's socket and through T012/T018; pivot carries the bonded MHA-DT-38 bushing and runs in MHA-DT-39 | spigot L/D about 12.6 whips; ~4 mm gear hard to grip; the cutter must run off over both stems | 5 (saw, single-chucking step turn, BS-0 fly-cut leaves, part to core, bench saw/file) | Q25 route a (`cad/process/dt_cone_tip_gear/plan.toml`, owner ruling 2026-12-02, [#2468](https://github.com/pedropaulovc/harmonic-analyzer/issues/2468)): step-turn from 5/8 C67500 bar toward the 3-jaw in one chucking with a Ø.110 centre-drilled tail stub (no steady rest), cut six leaves with DT6-FORM1 on the BS-0 between 3-jaw and tailstock centre ([#2358](https://github.com/pedropaulovc/harmonic-analyzer/issues/2358)), part to a Ø.040 core on the live centre, saw off core and tail stub at the bench | 
| **`dt-cone-gear-shaft`** ×1 | stepped steel bar; integral Ø12.2555 post journal, thrust collar then Ø9.525 keyed land 1 and Ø6.35 round land 2 | turned steps plus **a 1/16 square keyseat milled along the Ø9.525 land on +X** (S .335 +0/−.004 in, width .0625 +.0020/−0 in; carries the MHA-DT-VN-71 key); land 2 ends .030 in inside the bonded T024's bore with a reamed Ø.0615 × .20 in socket for the MHA-DT-37 spigot. Finish the post journal for its printed running clearance | the keyseat is 4.53 in long and one 1/16 end mill wide: a cutter broken in the slot scraps the shaft, and a long slot down one side can bow the Ø.375 land. The slender terminal land, its D-flats and the tailstock note are gone (C1 keyed) | lathe + 1 milling setup (keyseat) | manual lathe, drill and ream the end socket, then mill the keyseat before the post journal is finished to size: the land on V-blocks or on parallels in the vise, supported along its length, the 1/16 two-flute end mill (`cad/config/shop-equipment/tools-gear-cutting.toml` `tools.keyseat-endmill-1-16`; measure it first) at the mill's top speed, full depth in two passes. The recorded cutter is ground 0/+.002, so one pass lands inside the width band; an undersize cutter needs a second pass a few tenths to one side by the DRO ([#2467](https://github.com/pedropaulovc/harmonic-analyzer/issues/2467)). Try the key, and check the land for bow afterwards | 
| **`dt-cone-tip-bushing`** ×1 (MHA-DT-38) | C36000 brass bar; Ø.228 × .160 in, both O.D. corners broken .04 × 45° (the corner toward T006 is the cone tip's nearest point to G19, #2697) | Ø.0615 in reamed bore, LOCTITE 638 bonded slip fit on the MHA-DT-37 pivot (#2469); north face bears on MHA-DT-39 | wall .0805 in minimum | 1 (turn, ream, part) | manual lathe | 
| **`dt-cone-tip-end-screw`** ×1 (MHA-DT-39) | McMaster-Carr 91794A559 18-8 slotted fillister 1/4-28 × 3/4 (#2726) | 1/16 drilled × .12 in pivot hole concentric in the threaded end (running fit on the MHA-DT-37 pivot) | wall to the 2A thread root **.065 in MIN** (RV-01, `[dwg.dfm.walls]` minor) | 1 (hold on the thread in a split bush in the 4-jaw) | manual lathe, centre drill, drill | 

### Pivot and fulcrum shafts (T1: the 20-channel stacks)

| part | stock / form | key features | machinability hazards | setups | route |
|---|---|---|---|---|---|
| **`ch-pivot-shaft`** ×1 | 1018 CF bar per its registry, or 1/4 ground stock as the print allows (stock allocation: [#2346](https://github.com/pedropaulovc/harmonic-analyzer/issues/2346)); Ø.2500 +0/−.0008 × 6.85 tip to tip | domed both ends; two set-screw flats in line, one side, one at each end | **L/D about 27:1** → whip; follow rest | 2 (turn, face and dome both ends; mill both flats in one setup) | manual lathe, chuck and tailstock centre with a follow rest, then mill |
| **`ch-fulcrum-shaft`** ×1 | plain steel bar Ø6.35×178.05 (7.01) | domed R3.175 ends; two 0.3-deep set-screw flats on one side at ±80.772 | **L/D 28:1** → whip; **same stock as pivot-shaft; don't mix** | 2 (turn domes; mill both flats in one setup) | manual lathe + steady, mill |

The 19 `pivot-bushing` and 19 `lever-bushing` spacers are retired. The 20 channel levers ride the
fulcrum shaft on their own integral hubs, which stack face to face and set the 7.62 (.300) channel
pitch (`ch_channel_lever_spec.HUB_LENGTH`). The 20 rocker arms float on the pivot shaft: each hub is
.278 ±.002 (`ch_rocker_arm_spec.HUB_LENGTH`), shorter than the pitch, and each arm is located along
the bank by its own connecting rod, whose ring slides in its cam slot; nothing bears on a bracket
ear, and the ears stand 6.094 ±.005 apart on their inner faces, the title block's .XXX
(`rocker_bank_layout`, owner ruling 2026-11-18,
[#3114](https://github.com/pedropaulovc/harmonic-analyzer/issues/3114); D20).

### Rocker arms + support (T1: built-up profile arm + cast bracket)

| part | stock / form | key features | machinability hazards | setups | route |
|---|---|---|---|---|---|
| **`ch-rocker-arm`** ×20 | one piece from solid per its registry, or (sheet note 2, RV-06, owner route v3 2026-10-16) built up: strap MHA-CH-13 from 1018 CF 1/8 × 1-1/2 flat faced to .098 ±.001, about 292 long (11.494 REF), with hub MHA-CH-12 turned from 1018 round and pressed into the strap's reamed hole | **top edge = R800 concave arc** (BASIC R31.486 under a .020 profile, RV-02; the amplitude-bar rides ON it): it is the **2D OUTLINE of the strap, NOT a concave pocket/face**; bottom edge R816 concentric; integral hub .278 ±.002 long, shorter than the 7.62 (.300) channel pitch, so the arm floats on the pivot shaft and follows its rod ([#3114](https://github.com/pedropaulovc/harmonic-analyzer/issues/3114)); reamed pivot bore through the hub, #47 rod-pin hole through the strap | thin strap faced from 1/8 bar ([#2340](https://github.com/pedropaulovc/harmonic-analyzer/issues/2340)); hub wall .064 MIN (RV-03); the CNC mill interpolates the arcs, so they need no jig | strap per its CNC process plan; hub turned; bore and length finished on the joined arm | **CNC** (strap): the first part routed for the CNC mill, from `cad/process/ch_rocker_strap/` (`cam:ch_rocker_strap`); hub on the manual lathe. The oblique jig MHA-CH-06-TL-00 and its held manual route were deleted (2026-11-17) |
| **`fr-rocker-arm-support`** | made from 1018 bar, 3 × 8 × 8 in (`stock.1018-flat-3x8`; owner ruling 2026-11-20 (Pedro), [#635](https://github.com/pedropaulovc/harmonic-analyzer/issues/635)), modeled and printed as low-carbon steel; trapezoidal wedge, 6.35 mm shell/web | opposed 165.1 mm pockets with **R6.35** internal corners; through cavity with **R12.7** corners; **4× 5/16 through clearance drills** in the 6.35 mm foot for top-down 1/4-20 hex-head screws; .06 × 45° rim chamfer; 2× #8-32 bottoming-tapped seats in the top face, transferred from the MHA-CH-08 brackets at assembly | 6.35 mm web/shell; from solid stock, each pocket reaches about 28.6 mm at the wide foot. R6.35 is ordinary contour geometry on the PM-30MV and does not need square-corner EDM; a 1/8″ end mill can finish the radius, but its long reach in 1018 favors roughing with a stiffer cutter first | solid-stock route: **2 opposed pocket setups** + foot drilling | rough both pockets from 1018 with a larger cutter and finish the R6.35 corners with a 1/8″ end mill; drill the clearance pattern from the seat face |

### Frame (T1: welded top frame and base)

Owner rulings 2026-12-02 (#3891) make both frame parts welded fabrications
of AISI 1018 cold-finished bar and plate: Q18 A the top frame, nine pieces;
Q19 A the base, seven pieces, pocket corners R.26 MAX; Q21 welded at a
makerspace or on a borrowed machine, process-neutral (MIG default, ER70S-6
or equivalent, no preheat); Q54 (final, superseding Q22) no stress relief:
every machined face roughed leaving .02, unclamped, rested overnight at room
temperature, then finished; Q23 one
drawing per weldment with the pieces as items, AWS A2.4 symbols and a
general weld note (`_weld_notes.WELD_NOTES`). The gray-iron casting of owner
ruling 2026-11-10 (#2333 option a) is superseded, and with it the draft
rulings B1, D1 and D4, the cast datum targets B6 and D6's E | F | G tier.
Rulings B2-B5, D2's off-table hanger holes, D3 and D5 still hold (see the
top frame's registry row). Every dimension with an end the welding can move
carries **±.03** (`AS_WELDED_BAND`, the base's `AS_WELDED_BAND_MM`);
machined-to-machined dimensions keep the title block. #3891 Q47 A cuts the
east rail's 1/4-20 set-screw tap and its spot face before welding, so both
print ±.04 from the gooseneck bore drilled after it; Q52 A grows the three
rail webs .51 → .60, so the keeper 2-56 tap drill wall is .0876 against the
.080 target.

| part | stock / form | key features | machinability hazards | setups | route |
|---|---|---|---|---|---|
| **`fr-top-frame`** | welded 1018 CF bar, 17.35 × 10.59 × 1.93 in finished: 4 corner bosses Ø1-3/4 × 2.00, front and rear rails 1-1/2 × 2 × 14.75, west rail 1-1/2 × 2 × 7.85, crossbar with its 4 gussets from 2 × 2-1/2 × 8.25, east rail with its hub and set-screw boss from 2 × 2 × 7.85 (`fr_top_frame_spec.WELDMENT_ITEMS`) | J1, eight rail ends coped on their boss barrels, 3/16 fillet all around; J2, the crossbar's .40 tongue and gusset feet in the two rail lands, 3/16 bevel groove from top and underside, flush; walls plumb (no draft), T rails .32 flange, .60 web, the .99 crossbar with its 1.117 pockets, four Ø1.77 bosses .18 proud; **machined after welding:** the faced top and underside (datum A, both knife seats), the four boss tops, the west bosses' keeper reliefs .67 from each socket axis (owner ruling 2026-11-11, #1038, K5), 4 Ø1.004 sockets, 4 Ø1.083 cap recesses, the 33/64 gooseneck bore, 4 cross-screw counterbores, Ø.206 clearances and 10-32 far-wall taps, 2 hanger holes with their Ø.1240 dowel reams and #51 knockouts, the 2 keeper 2-56 taps transferred at assembly | at the as-welded limits the binding walls are the keeper 2-56 tap drill wall .0876 (target .080), the counterbore-to-cap-recess ligament .088, the dowel ream to the crossbar side .100 (.098 at its mouth) and the socket to its barrel .336; the set-screw spot face keeps .040 of stock; weld shrinkage pulls the rails toward the bosses, so the sequence balances opposite joints | the spindle stands 7.5 in from the column cover and the frame is 10.59 deep: each face takes two setups, the part turned 180° between them; the socket rows are 8.820 apart, past the 8.75 Y travel, so the far row is picked up from the near row with a test indicator in an MHA-FR-03 tube offcut (#2386); the cross-screw paths are drilled with the part on edge as the base's (#2387) | pieces milled from bar; fit up, tack and weld; no stress relief (Q54): rough every machined face leaving .02, unclamp and rest it overnight; face the top and boss tops, turn over and face the underside to the 1.437 grip (datum A), bore the socket pattern, carry the faced top into the two west bosses, then transfer-bore the base from it (#2386) |
| **`fr-harmonic-base`** | welded 1018 CF bar and plate: deck plate 3/4 × 12 × 13.25, 2 end bars 2 × 2-1/2 × 11.52 (sawn 11.45–11.58) with their socket bosses and lugs, 2 long walls 3/4 × 1-3/4 × 13.25, long rib 3/8 × 1-1/2 × 16.65 and cross rib 3/8 × 1-1/2 × 9.95, half-lapped where they cross (`fr_harmonic_base_notes.WELDMENT_ITEMS`) | W1, the deck plate's ends on the end bars, 3/8 bevel groove from the pocket; W2, the plate's edges on the long walls, and W3, the walls' ends on the end bars, 3/16 bevel groove from outside, flush; W4, each rib on the deck plate, 3/16 fillet one side; pocket corners R.26 MAX; **machined after welding:** the underside faced to the 1.49 pocket depth off the deck plate, the green land and deck to height, the pad and flange outlines, the four sockets (transferred from the top frame) and every seat | the tightest as-welded join is the socket to its wall, .031 at the ±.03 offsets; the 3/4 × 12 deck carries rolling stress that welding and the pocket-side cuts release, which roughing every face leaving .02, unclamping and an overnight rest take out before the finish cuts (Q54, no stress relief) | 18.00 × 11.31 overall, past the 8.25 table and the 8.75 Y travel: the sockets are bored one row per clamping from the top frame (#2386), the cross-screw paths on edge against an angle plate (#2387) | pieces cut and milled; fit up, tack and weld; no stress relief (Q54): rough every face leaving .02, unclamp and rest it overnight; face the underside, then the deck side; bore the sockets from the top frame; drill and tap the seats |

---

## Recommended actions (gaps this pass surfaced)

1. **Retain the executable native wall guard for the cone gears.** After a forced
   rebuild, `build_dt_cone_gear.py` measures the native floor edges directly and compares both radial
   extrema with `dt_cone_gear_spec.floor_radius_min_mm` / `floor_radius_max_mm` within 0.002 mm.
   These are the nominal finite-arc envelope; the separate printed diameters from `floor_limits_mm`
   also enclose the manufacturing corners. The guard checks the native web at the maximum allowed
   bore against the retained web requirement; `test_dt_cone_gear_drawing` pins the T012 web exception
   (`WEB_EXCEPTIONS_MM`). Keep both when changing the tooth profile or bore bands.
2. **Qualify the selected `sm-summing-lever` solid-stock route and the unchanged
   knife roots/edge.** Option A removes the pad step and rib ledge, not the
   multi-setup workholding, cutter-access or hardened-insert debt. Native/CAM
   clearance, mass/CG, swept fit and measured installed balance remain open.
3. ~~**Model the `sm-knife-mount` mounting holes**~~ (RESOLVED; top-frame rederive, 2026-08-02; #10-24 hex-head cutover, 2026-10-13): the
   block is clamped to the top-frame casting's integral crossbar by the cut-to-length 18-8 hex-head Bolt
   and new #10 SAE washer on the whole faced top, into a #10-24 bottoming tap and located by one dowel pressed into the crossbar's blind underside ream and slipped into the block's round hole (owner ruling 2026-10-24, T+H3; one dowel per mount and a gauge bar through both bores setting their yaw at MHA-SM-00, owner ruling 2026-11-08 (Pedro), #2144 item 11.3; #10-24 tap cut on the part, 4140 HT as supplied, owner ruling 2026-11-10 (Pedro), #2334); the current route is documented above. Its revised native wizard and dimension import require the scoped farm proof; offline tests alone are not native evidence.
4. ~~**Reconcile the `ch-rocker-arm` R800 vs book 812.8 mm**~~ (RESOLVED): the arm keeps the book's
   R800 arc (`_rocker_interface.BOOK_TOP_RADIUS`), set to the middle of its profile zone (owner ruling
   2026-11-08 (Pedro), #2144 item 10.3); the sheet prints it BASIC R31.486 under a .020 profile (RV-02).
5. **Consider enlarging the tip cone gears** (T006 `dt-cone-tip-gear` and T012): the model already flags them marginal and a
   period build used harder metal. **DP caveat:** enlarging OD at a *fixed tooth count* changes the
   DP/module and **breaks the shared 48DP mesh**. Tooth *counts* preserve the ratio, while DP/pitch
   diameter preserves the *mesh* (`dt_cone_gear_spec.py` and `dt_cylinder_gear_spec.py` both read `diametral_pitch` from `gear_train.yaml`; §4
   treats the shared DP/PA as the meshing-domain constraint). So a real enlargement must either re-cut
   the mating **cylinder gear + centre distance** to the same new DP for that pair, or keep DP and accept
   the small size. That makes it harder than it first looks; the cheaper de-risk is the **harder tip metal**
   the original used.
6. ~~**Reconcile the `sm-knife-mount` material**~~ (RESOLVED): 4140/4142 HT as supplied (owner ruling
   2026-11-10 (Pedro), #2334); the registry stamps the BOM/drawing, the builder's library material is density only.

> These are machinability flags, not tolerance rules. The fits/finish/GD&T for the same parts live in
> [`tolerance-gdt-assessment.md`](./tolerance-gdt-assessment.md) §6, and the drawing/CAM outputs that
> carry them to the bench in §11. Those drawings now carry the **full** GD&T vocabulary (runout,
> position, profile, perpendicularity per ASME Y14.5-2018), not a runout-only "lite" subset. The DFM
> consequence: **each geometric callout is itself a machinability + inspection cost**. A tight
> runout or profile constrains the process (form-cut, single-setup, mandrel) and adds an inspection
> step, so a frame is spent only where the error model rewards it (the knife edge, the 20 cams,
> channel consistency), exactly the parts flagged T1 above. Over-calling GD&T is the same trap as
> over-tolerancing: it limits the process and inflates inspection for no functional gain.

## How to get this reviewed (strategy, for future reference)

Nobody reviews a 100+-part reproduction for free, and none should. **Review the risk, not the whole
machine:** the ~10 T1 parts above plus a few go/no-go questions, spread across cheap targeted
steps instead of one big engagement.

**The automated-DFM ladder (necessary, not sufficient, and each tool is blind in a different place):**

- **DFMPro (SW add-in) and Xometry auto-DFM: false-green here (observed).** Both passed *every* SLDPRT,
  yet the model is full of sharp internal corners (every gear-tooth root, the cam notch) a round tool
  cannot cut, plus the thin T006 **root-to-bore web** (0.621 mm in the model they checked). Their rule sets are tuned for
  moulding / sheet / generic 3-axis and don't flag manual-machining hazards. **A green from these
  means little; trust it for nothing on the corners or walls.**
- **Fusion 360 CAM verify/simulate: a desk check only, with a known edge.** The PM-30MV's
  programs are posted from FreeCAD (`cad/process/README.md`), so no Fusion program runs on it; but because it
  simulates the *actual tool against the actual solid*, it **surfaces the class DFMPro missed**: an
  internal corner smaller than the smallest endmill shows up as **un-cut stock** (you can't program a
  sharp internal corner), and tool-reach / gouge / holder-collision are caught. Banking on Fusion for
  the **majority of tool-access & gouge issues is reasonable**; it's a real simulation, not a
  rule-of-thumb checker.
  - **But its blind spot is exactly where the worst risk lives.** Fusion treats geometry as **rigid**
  and stock as **held**, so it will *not* warn that the **T012 web (1.64 mm minimum)** breaks in
  workholding, the **Ø1.5621 mm T006 spigot** whips, the **1.80 mm cam wall** is fragile, or that
  a ~4 mm gear can't be gripped. Thin-wall / fragile-feature / fixturing failures are not modelled
  by CAM sim. **A clean Fusion sim is not a substitute for a first cut on the fragile parts.**

**Order that actually de-risks the build:**
1. **Fusion CAM verify** (desk check): cheap; catches the tool-access/gouge/reach majority, incl. the sharp corners
   (as uncut stock).
2. **First-article cut:** cut **one** of each fragile/hard part (a T006 gear, a cam-gear, a rocker arm,
   the thin shaft) and inspect **before** committing to 20×. The only check that catches
   thin-wall/workholding, which is precisely Fusion's blind spot.
3. Narrow paid consults / outsource-quotes only for whatever 1-2 leave open.

**Inspecting the geometric callouts (what the first-article cut actually measures).** The full-GD&T
frames map to concrete shop checks (this is part of the per-part inspection cost above, not free):
**runout** (gears, cams, journals, wheel) → mandrel + dial gauge rotated per cross-section (a
workflow the audience already knows as "indicating"); **flatness / straightness** (mount seats,
shaft axes) → dial-indicator sweep on jacks / Vee-blocks; **position** of the hole patterns (support
feet, the 20 spring holes) and **profile** (the R800 rocker, cam eccentric, gear-tooth flanks) →
CMM against the basic-dimension grid / nominal curve, since a hand gauge can't hold a profile; any
**angularity** → sine bar. The profile and position checks on the fragile T1 parts are where a CMM
(or an outsourced inspection) earns its keep; budget for it instead of assuming calipers suffice.

**Go/no-go on gear cutters: RESOLVED (stock cutters, one special).** The train moved from the
measured-photo pitch DP 49.82 to standard 48DP PA20 so that stock involute cutters cover every gear
except the T006 cone ([`gear-standard.md`](./gear-standard.md)). The per-part plan is below;
wire-EDM and hobbing stay outsource alternates.

## Cutter plan

Every cut gear uses a stock involute form cutter from the eight-cutter set for its pitch,
indexed on the dividing head, except the T006 cone. Three sets cover the machine: 48DP (cones,
cylinder gears, alignment drum and paper reducer), 24DP (crank pair) and 32DP (feed pinion); the
rack is bought. The cutter numbers follow the Brown & Sharpe
ranges (#1 135 teeth to a rack, #2 55-134, #3 35-54, #4 26-34, #5 21-25, #6 17-20, #7 14-16,
#8 12-13), which date to the period catalogues
([Brown & Sharpe 1904](https://archive.org/details/BrownAndSharpeMachineryAndTools1904Catalogue))
and are still sold today ([C.R.Tools](https://crtoolsuk.com/product/diametrical-pitch-involute-gear-cutters/),
[Newman Tools chart](https://www.newmantools.com/cutters/gear.htm)). Module cutters number the
same ranges in reverse, so order by DP.

The kit to buy is recorded in `cad/config/shop-equipment/tools-gear-cutting.toml` under "gear cutting kit", none of
it owned: eleven Travers TTC 20° cutters (48DP #1 to #8, 24DP #2 and #7, 32DP #8), a stub arbor
for each cutter hole (the 48DP cutters have a 7/8 in hole, the 24DP and 32DP ones a 1 in hole),
the 1/16-A keyway broach with its 3/8-A bushing, and the keyseat end mill
(`test_gear_cutting_kit.py` checks the records against the gear specs). No R8 stub arbor with a
7/8 in pilot is sold, so the 48DP cutters run on a straight-shank stub arbor in a 3/4 in collet.
McMaster's 48DP cutters are 14½° and do not suit this train. The kit is to buy: owner ruling
2026-11-14 on [#2356](https://github.com/pedropaulovc/harmonic-analyzer/issues/2356), route A,
make every gear as designed. The comparison with catalogue gears is in
`research/3-detailed-design/gear-train-purchase-options/`.

Indexing assumes a 40:1 head, the ratio of the shop's Precision Matthews BS-0, so one tooth is
40/N crank turns. The hole circles are the standard Brown & Sharpe plates (15, 16, 17, 18, 19,
20, 21, 23, 27, 29, 31, 33, 37, 39, 41, 43, 47, 49), from
`references/machinerys-handbook/` (printed p. 2008, which also covers differential indexing). The
BS-0's own manual (owner photographs 2026-11-24, booklet p. 2 and parts list p. 13-14; maker's
figures, not measurements) gives the same ratio (1:40) and the same three plates: A 15-20;
B 21, 23, 27, 29, 31, 33; C 37, 39, 41, 43, 47, 49. It offers differential indexing and its change
gears for the BS-2 only, and its dividing table (p. 17-18) lists 96, 102 and 114 divisions only
with change gears, so the BS-0 cannot index them on its stock plates.

### Cone and cylinder train, 48DP PA20

| part | teeth | cutter | index per tooth (40:1) |
|---|--:|:--:|---|
| `dt-cone-tip-gear` T006 | 6 | special, see below | 6 turns + 10 holes on 15 |
| `dt-cone-gear` T012 | 12 | #8 | 3 turns + 5 on 15 |
| `dt-cone-gear` T018 | 18 | #6 | 2 turns + 4 on 18 |
| `dt-cone-gear` T024 | 24 | #5 | 1 turn + 10 on 15 |
| `dt-cone-gear` T030 | 30 | #4 | 1 turn + 5 on 15 |
| `dt-cone-gear` T036 | 36 | #3 | 1 turn + 2 on 18 |
| `dt-cone-gear` T042 | 42 | #3 | 20 on 21 |
| `dt-cone-gear` T048 | 48 | #3 | 20 on 24 (MHA-DT-03-TL-01) |
| `dt-cone-gear` T054 | 54 | #3 | 20 on 27 |
| `dt-cone-gear` T060 | 60 | #2 | 10 on 15 |
| `dt-cone-gear` T066 | 66 | #2 | 20 on 33 |
| `dt-cone-gear` T072 | 72 | #2 | 10 on 18 |
| `dt-cone-gear` T078 | 78 | #2 | 20 on 39 |
| `dt-cone-gear` T084 | 84 | #2 | 10 on 21 |
| `dt-cone-gear` T090 | 90 | #2 | 8 on 18 |
| `dt-cone-gear` T096 | 96 | #2 | 10 on 24 (MHA-DT-03-TL-01) |
| `dt-cone-gear` T102 | 102 | #2 | 20 on 51 (MHA-DT-03-TL-01) |
| `dt-cone-gear` T108 | 108 | #2 | 10 on 27 |
| `dt-cone-gear` T114 | 114 | #2 | 20 on 57 (MHA-DT-03-TL-01) |
| `dt-cone-gear` T120 | 120 | #2 | 6 on 18 |
| `dt-cylinder-gear` ×20 | 120 | #2 | 5 on 15 |
| `dt-alignment-pinion` | 32 | #4 | 1 turn + 4 on 16 |

T096, T102 and T114 need 5/12, 20/51 and 20/57 of a crank turn, which no stock plate gives. The
shop-made index plate MHA-DT-03-TL-01 (`dt-cone-gear-tl-index-plate`) carries 24-, 51- and
57-hole circles for them (10, 20 and 20 hole spaces a tooth). Its 132 pin holes are drilled #31
(.120), just over the head's measured index pin (owner fact 2026-11-24: "0.117 in dia dividing head
pin"; owner ruling 2026-11-23, tool audit Q15: drilled, no reamer). The pin's .003-.007 play in a
hole, the Ø.014 position zone a drilled pattern holds and the bore's clearance on the head's Ø.8245
hub (bored to the hub, .0075 at the loosest the title block passes) together misplace a tooth by at
most .0151° at the gear, 0.40 % of a 96-tooth pitch. The owner
measured the stock plate and the head on 2026-11-24: OD 3.94, bore .8270, .120 pin holes,
counterbored 15/64 screw holes on a 32 mm circle; the plate reuses the head's own screws. The
three hole circles stand within the stock plate's own circle band (R1.028 to R1.807), which the
index arm reaches
([#2157](https://github.com/pedropaulovc/harmonic-analyzer/issues/2157)). Differential indexing on a
universal head with change gears is the alternative. Those tooth counts did not change with the
pitch, so this was already true of the old train.

Each keyed blank's first index (MHA-DT-03-TL-05's setup table, half a tooth from the key) is half
its index per tooth on the same circle, so the head is never re-plated between the first index and
the cut: T048 is indexed 20 on 24 and T120 6 on 18 for that reason (15 on 18 and 5 on 15 halve to
no whole hole; two-model tooling panel 2026-11-30).

Each gear is modelled as the gap its stock cutter makes: the tooth of the lowest count in the
cutter's range. Each cone is cut at standard depth, so the cutter's pitch line sits on the cone's
pitch circle, and its blank is the AGMA standard outside diameter, (N + 2)/DP, cut down only where
the cutter's form would stop supporting the tip
([`gear-standard.md`](./gear-standard.md#cutter-native-teeth)). The meshes are not conjugate.
They are accepted by closed-form contact-ratio, interference, backlash and root-clearance checks
on the printed limits, plus the SolidWorks assembly interference gate
([`gear-standard.md`](./gear-standard.md#how-the-meshes-are-accepted)). Cut and roll one gear per
cutter before committing a set all the same.

Boston Y48120 is a catalogue brass 48DP PA20 120T spur with a .125 in face and a .3125 in bore.
As a donor for the cylinder-gear teeth it would turn the integral cam into a separate bonded part,
and twenty cost about fourteen times the brass bar; the part is not designed around it. Catalogue
48DP PA20 brass gears exist for fourteen of the cone's tooth counts, all with a .125 in face
against the cone's .2934 (the comparison is in the folder named above).

### Keyed cone gears on the arbor

T030 to T120 and the 64T are bored Ø.375 and broached before their teeth are cut, then cut on the
keyed arbor MHA-DT-03-TL-03 (kit MHA-DT-03-TL-05: arbor, key MHA-DT-03-TL-06, three backing
collars MHA-DT-03-TL-04 and a 1/4-28 nut). The arbor's key carries the blank's clock. The key is
bonded in a keyseat cut to its width, and the same CNC setup mills a witness flat on the arbor's
grip. Before the blank goes on, the kit sheet's fitting steps stand that flat upright facing the
cutter (a .250 sweep by Z, zero within .0020), which points the key at the cutter. They then turn
the head by the blank's first index from the kit's setup table, which centres a tooth on the
keyway as the gear sheets draw it. Summed at their worst, the blank's play on the key, the key's
setting, the first index, the blank floating in the seat's play, a .0005 cutter centring and the
keyseat's .0005 centring on the arbor (the shop's two-touch probe centre-find) hold every cut
gear's keyway clock at 1.48 to 1.50 degrees, inside the 1.55 degrees the gear sheets' note 1
prints (owner ruling 2026-12-12, Q6, #4354, superseding 2026-11-30's 1.15°: the error budget closes there). The 64T's
index prints as REF (any index serves): its 16T is match-drilled to the
crankshaft wherever it meshes, so nothing reads its clock on the key. Use the largest collar under the blank's root
(Ø.50 for T030 to T048, Ø1.00 for T054 to T084, Ø1.75 for T090 to T120 and the 64T) and feed
toward the collar. Every blank is cut with the arbor's Ø.61 grip in the head's chuck, its shoulder
1.26 to 1.30 from the jaw faces, from the key's clock through the blank's mount: the 24DP cutter's
radius, its run past the blank's face and air, on the head tilted 12° (the 1.75 and 2.25 cutters
reach .88 and 1.13 behind the face they cross). The grip is turned with the seat in one chucking,
so the kit's step 12 reads the seat's runout on the neck and pilot within .0005 before any blank
goes on (shimming a jaw if needed). The cone gears add the tailstock centre in the arbor's threaded
end once the nut is tight at 30 in-lb; for the 64T the head is tilted and there is no tail centre.

### T024 on the round arbor

T024 is reamed round Ø.250 for MHA-DT-04's land 2, so the keyed arbor cannot carry it: its 1/4-28
nut and smallest collar stand over T024's root. It is cut on the round arbor MHA-DT-03-TL-07 with
its one Ø.38 collar MHA-DT-03-TL-08 and a purchased #8-32 hex nut (McMaster 90480A009), each under
T024's root (owner ruling 2026-11-20 on
[#2356](https://github.com/pedropaulovc/harmonic-analyzer/issues/2356#issuecomment-7051703304),
Option 2). The round bore takes no clock: index from wherever the first tooth lands. Grip the
arbor's Ø.61 in the head's chuck with its shoulder at least .98 from the jaw faces (the 48DP
cutter's radius, its run past the blank's face and air), indicate its Ø.40 neck and Ø.220 pilot
within .0005 TIR as the head turns (shim a jaw if needed), wipe the shoulder, seat, blank faces
and collar clean and dry, tighten the #8-32 nut to **10 in-lb dry** (both target and ceiling: at
an upper-bound `K = 0.20`, `d = .164` that produces 305 lbf preload while keeping the Ø.107 min
thread relief at 63% of 1018 CD yield in tension and 92% von Mises under tightening torsion) and
feed conventional **+X toward the collar** with the horizontal #5 cutter on the operator's side
(`-Y`) at `Z0` under `M3`. Because collar TL-08 floats on the pilot (.003–.017 diametral
clearance), slip resistance takes zero credit from the collar: at a conservative dry upper nut
factor `K = 0.25` (243.9 lbf minimum preload), the integral Ø.40 shoulder alone (`.390` min OD
over T024's `.2518` max bore, mean radius `.1605 in`) supplies **5.87 in·lbf** at `μ = 0.15`. On
the vertical PM-30MV the horizontal disc cutter's primary cutting force lies in the horizontal XY
plane (axial `+X` and radial `+Y` through the arbor axis), producing zero nominal torque about the
arbor axis; only flank imbalance can twist the blank, and even 100% of the peak 48DP C67500 slab
load (108 rpm, 1.4 in/min, `0.70 hp·min/in³`, 11.1–13.3 lbf on 12–10 teeth) applied tangentially
at T024's `R.250` pitch radius is **2.76–3.32 in·lbf** (1.77–2.13× below lower-bound `K = 0.25`,
`μ = 0.15` shoulder friction alone; verified in `test_dt_cone_gear_process.py` C-03,
[#3227](https://github.com/pedropaulovc/harmonic-analyzer/issues/3227)).
Because shoulder friction holds T024 against creep, no turning load reaches the floating collar or
backs off the #8-32 nut. There is no tail centre: the overhang is the owner-accepted compliance.

### Cylinder-gear cam

The cam is turned last, on the fixture MHA-DT-12-TL-01. The body is gripped in the four-jaw chuck
with the stub in line with one pair of jaws (MHA-DT-12-TL-00 steps 15–16), its Ø3.25 OD (the
register) indicated to .0005 TIR with a dial test indicator (step 17), and left there for all 20
gears. The throw is then set, not cut to a number, and read as a gap near a dial test indicator's
zero instead of as .68 of travel on a dial indicator (whose error over that travel the shop does
not know, and which the orbiting stub would leave). The test indicator is set on the side of the
stub and zeroed where the stub stands nearest it, found by rocking the chuck until the reading
turns back (step 18). The chuck is turned half a turn (step 19), which puts the stub twice the
throw farther away, and the shop's gauge blocks .1004, .130 and .450 wrung to .6804 are held
between the stub and the stylus (step 20). Rocking the chuck and the blocks, the reading must turn
back within .001 of zero (step 21); if not, one jaw of the pair in line with the stub is loosened
and the other tightened, and the work repeats from step 18 (step 22), which leaves all four jaws
tight at the check (cross-axis OD check, steps 23–24). The gap's errors, each added to the next,
are the check's .001, a division of the shop's 0.001 mm lever indicator (.00004), three turn-backs
of half a division (.00006) and the stack (.00009): .00119, half of it on the throw. With the
stack's .00004 rounding and each gear's bore float on the stub (.0007) that is .0013 in worst case,
inside MHA-DT-12's ±.0020; the stub hole's ±.002 station drops out. Steps 1 to 17 are on sheet 1
and are done once; sheet 2 carries steps 18 to 24 (throw set-up, done once) and steps 25 to 34
(for each gear, under the setting table). Each
gear goes on the stub by its reamed bore, with the notched tooth space over the clock pin (steps
25–27), is turned clockwise onto the pin in the direction the cut pushes it (step 28) and is
clamped by the #10-32 screw in the stub's end (steps 29–31; Setup 7 tightens it to **12 in-lb
dry** with the owned torque driver's 5/32 hex bit — superseding TL-00 step 30's hand-snug hex-key
wording pending a COM/farm pass — under the spec's 14.1 in-lb upper-bound hand
torque so stub retention, bearing and washer checks stay conservative). Even at a conservative
upper dry nut factor `K = 0.25` (252.6 lbf minimum preload) and `μ = 0.15` acting at the bore edge
alone (`r .188`), back-face friction supplies **7.1 in·lbf** (`9.0 in·lbf` at Machinery's Handbook
lubricated `μ = 0.19`), carrying the cut without loading the Ø.0375 clock pin (which yields brass
at a few lbf and only clocks the gear). Because Setup 3 grips the concentric Ø1.92 boss and Setups
4–5 stack ten blanks face to face on it, the traveler keeps the boss concentric into Setup 7 and
caps interrupted roughing passes on TL-00 at **.010 a side at .0025 in/rev** (300 rpm), keeping
peak cut torque at the boss's `R.960` worst arm about the stub to **4.75 in·lbf** at the
Machinery's Handbook Table 3a `0.50 hp·min/in³` (`198 ksi`) brass bound (finish pass `1.03 in·lbf`),
below lower-bound bore-edge friction alone (`test_dt_cylinder_gear_process.py`,
[#3932](https://github.com/pedropaulovc/harmonic-analyzer/issues/3932)). Cut with spindle forward
and tool in front so the cut pushes the gear clockwise onto the pin (`CUT_TURNS_GEAR_CLOCKWISE`),
keep tooth-tip edge breaks at the notched tooth space ≤ .003 (the pin seats just under the tips),
wipe the fixture, gear back face and notched tooth space clean of brass chips before seating, and
touch Z0 on each gear's own web face (matched-set thicknesses vary).

The phase is clocked by the pin, not set by reading. The fixture's holes are located at the shop's
±.002 row, so the stations, the register and the jaw pair's line give every gear the same error of
up to .47°, and each gear adds .13° of its own (bore float and tooth form): .68° worst, inside
MHA-DT-12's 3.0° ±.7°. The print was widened from ±.25° to cover the common part (delegated
ruling 2026-11-17 on [#2361](https://github.com/pedropaulovc/harmonic-analyzer/issues/2361#issuecomment-6970972769),
for the owner's review on [#2144](https://github.com/pedropaulovc/harmonic-analyzer/issues/2144)):
the gear-to-gear .13° stays inside the error budget's ±.25° `cam_phase`, and the common .47° is a
common cam phase (no crank index removes it),
recorded and scored in `error_budget.yaml` (`fixture_common_cam_phase_deg`; about .1% of the
greatest term, mean). A reading on the set fixture would find the throw line through the stub,
whose baseline is the .34 throw, so a .001 reading error moves the phase .17°; that is too coarse
to set it.

The stub hole is reamed .3740 for .0006-.0013 interference, so the least press holds the clamp
screw's pull more than five times over. The clamp screw's full-thread engagement, .12-.21 in
(0.63D-1.10D), is under `[dwg.dfm.thread-engagement]`'s 1.5D floor (MHA-DT-12-TL-00 RV-01, a delegated ruling following
the DT-07 precedent). The stub and clock pin are pressed; if either one slides in by hand, item 1
fails that hole's press fit and is rejected and remade (steps 2 and 5).

### T006 special cutter

No range cutter reaches 6 teeth, so T006 needs a tool made in the shop: DT6-FORM1, a single-point
form tool. It is drawn as MHA-DT-37-TL-01 (the bit: Ø1/8 O1 drill rod, zero top rake, so the
form on its face is the T006 tooth space), held in the cutter bar MHA-DT-37-TL-02 and set by the
fitting sheet MHA-DT-37-TL-00. Sheet 2 of the MHA-DT-37 package still defines the tooth space
point by point; the bit is built from the same curves. The form has no tolerance band of its own:
the shop owns nothing finer than a 10× loupe with a .1 mm reticle, so the tool is accepted by the
gear it cuts. Before hardening, compare the bit's face with a printed enlargement of sheet 2
under the loupe and try its tip and widths with pin gauges; then make a trial cut in brass and
measure it over pins against the MHA-DT-37 gear data. Final acceptance is the cut gear's
over-pins size and its mesh at assembly
([#2358](https://github.com/pedropaulovc/harmonic-analyzer/issues/2358)). T006 has no bore since owner
decision C1 keyed (2026-11-09, PR #1992), so the cutter leaves no root-to-bore web; it runs off over
the integral spigot and pivot (.011 in radial).

For background on shop-made form cutters, Law's *Gears and Gear Cutting*
(`references/gears-and-gear-cutting/`, ch. 12) forms the cutter profile with a button tool: two
hardened round buttons set at a chosen centre distance. The Eureka device named there is only an
attachment for relieving the cutter. Law's button table covers cutters from a 17-tooth pinion up,
so it does not give a six-tooth form.

### Crossed crank pair, normal 24DP PA20

| part | teeth | form | cutter | index per tooth (40:1) |
|---|--:|---|:--:|---|
| `dt-crank-pinion` | 16 | straight spur | #7 | 2 turns + 10 on 20 |
| `dt-crank-drive-gear` | 64 | straight teeth inclined 12.0247° right hand | #2 (virtual 68 teeth) | 10 on 16 |

Owner ruling 2026-11-10 (#2332, option A) supersedes the earlier true right-hand helix (lead
945.862 mm): the 64T has straight teeth inclined at the cone incline. The cutter is still the one
chosen for its virtual tooth count, N / cos³ of the 12.0247° inclination, which lands in the #2
range ([John F's workshop, helical gears](https://johnfsworkshop.org/home/making-other/gears-links/helical-gears-links/making-helical-gears-on-a-vertical-milling-machine/)).
Tilt the installed Precision Matthews BS-0
([BS-0](https://www.precisionmatthews.com/products/dividinghead-bs-0)) 12°, feed the #2 cutter in
a straight line through each tooth space and plain-index between spaces. Set the cutter centre
plane to cross the gear axis 1.778 mm (.07 in) north of the south (collar) face. No lead gearing
or spiral-capable head is needed. The printed tooth data are unchanged; approval is conditional
on the straight model passing the drive-train interference and soundness gates.

The tilt sense sets the hand, and every other printed number is the same for a left-hand gear.
With the cutter on the vertical spindle's stub arbor (cutter plane horizontal) and the head at
the left end of the table, raise the head's nose 12° and cut on the operator's side of the
blank. Putting the head at the right end, or the cutter behind the blank, cuts a left-hand gear;
doing both cuts a right-hand one again. Check the first scribed pass and the finished gear:
stood on either face, the teeth nearest you rise to the right.

Set each crank gear up for tooth cutting within 0.05 mm TIR of its finished bore
(`cad/config/tolerances/crank_mesh.yaml`, `tooth_cutting_runout_tir_mm`, read by both gear specs). This is a
setup allowance, not a gear accuracy grade.

### Paper drive

| part | teeth | pitch | cutter | index per tooth (40:1) |
|---|--:|---|:--:|---|
| `pd-rack-pinion` (reducer disc) | 150 | 48DP PA20 | #1, TTC 10-289-481 | 4 on 15 |
| `pd-transgear-knob-shaft` integral pinion | 15 | 48DP PA20 | #7, TTC 10-289-487 | 2 turns + 10 on 15 |
| `pd-transgear-feed-pinion` | 12 | 32DP PA20 | #8, Precise/Penn 10-289-328 | 3 turns + 5 on 15 |
| `pd-feed-rack` | rack, pitch 2.4936 mm | 32DP PA20 | none: bought as stock rack | none |

The reducer is 15:150 at 48DP (#2034 replaced 12:120; the ratio stays 1:10). Its two 48DP
cutters, #1 and #7, are sizes the cones do not use, so the 48DP set needs both. The knob's 15T is
cut straight through its face: its form root stands above the journal, so the cutter runs out in
air with no endcut. The feed 12T carries the stock #8 form, and its hub is shaped so the cutter
runs out clear.
The reducer disc is too thin (.118 in at Ø3.17) to take 150 gashes on its own stiffness. It is
cut on the shop-made arbor in `cad/config/shop-equipment/fixtures.toml` (`fixtures.pd-rack-pinion-cutting-arbor`,
#2412): the reamed Ø.480 bore slides on the arbor's journal between two Ø3.00 backing discs that
stop .036 in under the least root, clamped by the arbor nut, and the arbor runs in the BS-0
chuck with the tailstock centre in its end. The bore is reamed with the .480 reamer, to order
(owner ruling 2026-11-29, #3902: the hub spigot is turned to it, Ø.477 REF, to keep the centring
clearance), so the journal is turned to slide in that bore. Before the arbor, hold the sawn Ø3.25 blank in the lathe chuck: face one
side, bore and ream it, turn it over and face it to .118, so both faces are finished across the
bore before the teeth are cut.
The disc's blank is 1/8 × 4 in C360 flat (`stock.c360-flat-1-8x4` in `cad/config/shop-equipment/stock-to-order.toml`).
The knob shaft's 1/4-20 stud (owner ruling 2026-11-29, #3902) is single-pointed before the 15T is cut, with the tip carried on a
tailstock centre in sacrificial length parted off afterwards; the Ø.170 relief (.165 at its least) is the stud's
least section under the tool (#2419). Its 40 TPI knurl's crests are turned last, to the drive collar's measured bore plus the press.
The rack is bought, not cut: SDP/SI A1B12-Y324, a 48 in brass 32DP 20° rack, 3/16 × 3/16 in
(4.7625 mm) square ([product page](https://shop.sdp-si.com/a-1b12-y324.html),
[D820 catalogue](https://sdp-si.com/D820/PDFS/Gears.pdf)), cut to the platen's printed 10.62 in
(`cad/config/parts/pd-feed-rack.yaml`, MHA-PD-26; `pd_feed_rack_spec.DRAWING_PRECISION` prints it
at the ordinary .XX band). Four #0-80 taps go in its flat top, each on a tooth centre, and four
stock #0-80 fillisters screw it to the underside of the MHA-PD-27 bottom guide rail
(`pd-platen-bottom-guide`), whose holes are struck from those taps at MHA-PD-00; there is no
backer and no solder (#2410). Check it against the feed pinion before fitting; the pitch-index limit the model
allows for it is in `cad/config/tolerances/stock_form_quality.yaml` (`rack_pitch_index_deviation_mm`).

The chain is 66 links of ANSI #25, 12:24 from the crank sprocket to the knob sprocket (#2034
moved the knob 6.64 mm nearer the crank; the former 68 links no longer close). The
sprockets are made from McMaster 6793K blanks. The transgear arm and its plate are located by two
MHA-PD-VN-64 dowels (McMaster 98381A216, 1/8 × 5/16); the screws only clamp.

The knob-shaft journal length is **1.62 in**, under the title block's
two-place **±.01 in** row (#2169, Main delegated ruling 2026-11-04 under
#989). It runs .264 in behind the cup face, which sits at 1.356 ±.005 in
from the gear rear; the cup pin is at .120 in from the cup front, marked out
within ±.004 in on the cup sheet and ±.005 in on the assembly step. The
journal's rear-end rim takes the title block's .010 in edge break. The
crosshole is match-drilled through cup and journal together, so its mouths
stay buried in the cup bore and are left unbroken. The shortest journal,
less that break, leaves **.0825 in** beyond the largest Ø.065 pin hole at
the cup sheet's station band and **.0815 in** at the assembly step's; both
clear the .080 in wall target. The longest journal stays **.031 in** inside
the shortest cup (.056 in nominal). The cup and pin stations do not move;
only the journal is longer.
