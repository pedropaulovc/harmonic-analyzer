---
# Bump major_version when an edit should change traveler machinist-review
# verdicts; other edits do not re-run cached reviews.
major_version: 10
---
# Traveler guidelines

The standard every process traveler (CNC setup sheet, manual-lathe traveler and
saw/bench sheet) in this project is written to and reviewed against. Authors
follow it. Each blind traveler review receives `drawing-guidelines.md` from its
title down, then this file from its title down, followed by its own reviewer
instructions, and with the sheet the text of the shop's standing instructions
page (`[trv.spec.standing-head]`).

This rubric is organized by area (`[trv.<area>]`) and section
(`[trv.<area>.<section>]`). Reviewers, judges and implementers MUST always
cite traveler rules by their stable ID — for example `[trv.inspect.checks]` —
and shared drawing rules by their `[dwg.<area>.<section>]` ID — for example
`[dwg.package.standard-forms]` — and never by number.

## Scope and build gates [trv.scope]

### Who reads a traveler, and how it pairs with the drawing [trv.scope.shop]

One builder, the same first-time hobby machinist as `drawing-guidelines.md`,
reading the traveler **step by step at the machine** rather than once. Where a
part drawing defines *what* the finished part is (and bans manufacturing
methods under `[dwg.spec.notes]`), the traveler defines *how* this shop cuts,
holds and checks it from arriving stock to finished part.

The declared shop is the equipment in `[dwg.scope.audience]`, plus the shop's
process equipment:

- **CNC mill:** a CNC-converted PM-30MV running FluidNC 4.1.1 and CNCjs with
  manual tool change, a Bobbercycle plunger tool setter and a non-spinning
  XUNKUANER WP-500 3D touch probe. Every traveler zeroes with the probe and
  measures tools on the setter as the owner's probing manual says
  (`cncjs-whb04b6-el400-integration` `docs/probing/README.md`; owner ruling
  2026-12-11); no traveler uses an edge finder. Spindle speed (`100–2800 rpm`
  on the low belt) is set by hand on the headstock knob; X and Y have
  ballscrews.
- **Manual lathe:** a PM-1127VF-LB lathe (belt A `70–380`, belt B `380–2200 rpm`, set on a spindle rpm readout) with a
  two-axis DRO, chucks, live/dead centres and lathe boring bars; there is no
  milling boring head and no CNC lathe.
- **Bench, hand tools and bore checks:** assume a well-equipped home shop —
  most ordinary hand tools (files, stones, abrasive rolls, scrapers, blades,
  squares, clamps, hex keys, wrenches, torque wrenches / torque screwdriver,
  bench vise (its aluminium soft jaws are to buy, so a traveler that uses them
  lists them), hacksaws, miter saw or bandsaw, spring-loaded spindle tap guide,
  feeler leaves) are available even when not itemized on the Tools table. A
  fit bore is accepted with its mate, as `[dwg.scope.shop-capability]` says:
  the bought shaft or pin tried in it, or the made mate turned to it. A
  pin-gauge set in `.001 in` steps and telescoping gauges read on the
  `.0001 in` outside micrometers serve to read a hole for the mate's first cut
  (see `[trv.inspect.instruments]` for what they cannot accept). No traveler
  adds a plug gauge, a GO / NO-GO pin pair or a reamer bought for one band on
  its own account: a band that seems to need one is a drawing defect
  (`[dwg.spec.fit-necessity]`), raised against the drawing, not answered with
  a purchase. Where the part drawing still prints such a band, the traveler
  checks it as printed, with pin gauges where their step resolves the band and
  otherwise a named GO / NO-GO pair (`[trv.inspect.instruments]`), and the
  review summary reports the band as a drawing defect. A CMM, optical
  comparator, air gauge, bore micrometer, small-hole gauge or production
  metrology lab is not in the shop.

How `drawing-guidelines.md` applies to a traveler review:

- **Applies unchanged:** `[dwg.scope.no-questions]`, `[dwg.spec.title-block]`,
  `[dwg.spec.decimal-places]`, `[dwg.spec.fit-necessity]` and
  `[dwg.scope.shop-capability]` (as the authority for the part requirements
  the traveler must meet), `[dwg.views.datums]` (pick-up from real physical
  features), `[dwg.package.consistency]` (every sheet agrees with every other)
  and `[dwg.package.standard-forms]` (standard shop words and unit discipline).
- **Applies by analogy:** `[dwg.assembly.completeness]`'s step discipline
  (concise steps, check and remedy separated, as a Stop line or a conditional
  op per `[trv.inspect.readability]`, consumables named) and
  `[dwg.assembly.retention]`'s requirement to name adhesives and retaining
  compounds by product and grade.
- **Does not apply to travelers:** `[dwg.spec.notes]`'s ban on methods
  (methods are the traveler's purpose), `[dwg.spec.gdt]`,
  `[dwg.spec.roughness]`, `[dwg.views]` and `[dwg.layout]` on schematic setup
  pictures (setup diagrams are process schematics, not ASME orthographic
  projections), and `[dwg.assembly]`'s assembly-BOM/balloon rules. Never
  re-review the companion part drawing's own drafting layout, GD&T or note
  count during a traveler review; the drawing has its own review and is taken
  as the specification authority.

### Division of labour with deterministic build gates [trv.scope.build-gates]

For a part enrolled in the CNC build, `build` and `release` run two
deterministic gates on the same plan the traveler prints from:

- **`prechips:<stem>`** renders the traveler and refuses it (no sheet at all)
  on a failed enforced check: `stock_fit`, `cutting_speeds`,
  `milling_deflection`, `turning_deflection`, `tool_sizing`,
  `gauge_capability`, `vise_holding`, `lathe_holding`, `machine_capacity`,
  `drill_pecking` and `indexing`. Its CAD values (`{{cad.*}}`) come from the
  part's exported `features.toml`.
- **`cam:<stem>`** posts the NC programs and checks each against the checks
  its recipe selects: cut depths and hole bottoms, spindle speeds per tool
  section (a speed change needs an `M0`), `M0` stops and `M6` tool changes
  with the tool retracted above the stock top, the spindle stopped where the
  recipe asks and an operator comment before each, rapids above the stock
  top, program bounds and keep-out regions. No file probes or sets a work
  zero: the operator zeroes by the standing page's Zeroing row.
- **`drill_entry`** (run by `prechips:<stem>` before any sheet renders)
  reads the part's geometry (`features.toml` and the face inventory beside its
  STEP) for drilled holes whose wall is open on one side along them, or whose
  point meets a curved or inclined face, and refuses the render unless
  `cad/config/drill-entry.toml` declares the answer and the plan's operation
  order and tools bear it out (`[trv.setup.drill-entry]`).

Do not recompute what those checks own: cutting speeds and chip load,
deflection, vise or chuck holding, machine travel, pecking, gauge resolution
against a band, or posted depths and retract heights. A traveler sheet is not
proof that the gates ran for it, and a gate does not read the sheet: still
report any step the sheet prints that contradicts itself, the drawing or a
safe stop (for example a hands-in step at an `M0` the sheet does not say is
retracted; the spindle off at its switch before any hands-in step is the
standing page's Spindle row, not the step's: owner ruling 2026-12-20), and show arithmetic from printed numbers
whenever claiming two printed values collide or fail to clean up. Adhesive
and tape bond strength is not gated; judge it under `[trv.spec.fixtures]`.
Rigidity is not gated either: `vise_holding`, `lathe_holding`,
`milling_deflection` and `turning_deflection` screen the grip and the plan's
declared beam or cuts statically, and never judge whether the work is
supported and held where it is cut; `[trv.setup.rigidity]` asks that of every
setup. Nor is drill entry pecking: `drill_entry` sees the geometry, not the
printed sheet, so `[trv.setup.drill-entry]` still asks of every hole whether
the sheet's route drills it in solid.

---

## Specification and prerequisites [trv.spec]

### Identity, stock and units [trv.spec.identity]

- The header prints the part title, drawing number and revision. When the
  companion part drawing is supplied, the drawing number and revision match its
  title block, and the traveler's material sits within the drawing's permitted
  material alternatives.
- Arriving stock is stated by material condition, form, nominal cross-section,
  blank cut size and lot quantity (and supplier/SKU where stock condition or
  geometry depends on it).
- The header states the traveler's default unit (`Inches unless mm`) and any
  job-wide machine state (such as a single spindle belt range or single-piece
  flow across setups). The shop standing instructions state the unit and the
  standing machine state for every sheet that points to them
  (`[trv.spec.standing-head]`); such a sheet states only a job-wide state the
  standing page does not (single-piece flow) or a departure from it.
- Every value the operator types into the controller or reads off it (a
  `G10 L20 P1` zero, an MDI or console move, a DRO reading or target, a
  level's or a picture's Z or X/Y) is in inches, to the posted file's four
  places where it is a position (`G0 Y-.1000`). No per-part
  traveler tells the operator to send `G20` or `G21` (owner 2026-11-29:
  every NC file is posted in `G20` and the traveler is inch throughout;
  `test_traveler_inches.py`): only the shop standing page prints the `G20`
  after a probe widget step (`[trv.spec.standing-head]`).

### Every drawing requirement is made and accepted [trv.spec.completeness]

- Every manufactured feature on the part drawing (faces, profiles, holes,
  reams, threads, slots, grooves, chamfers, reliefs) is produced by an
  operation on the traveler, unless the drawing or traveler explicitly defers
  it to assembly or a joined parent part (`finished after joining its parent
  part`, `drilled at assembly`).
- **Inspect what matters, not every dimension on the print.** This is a hobby
  machining process, not aerospace part manufacture: a CNC program or fixed
  tooling already holds interpolated contours, routine clearance-hole pitches
  and `.X` / `.XX` non-critical features once setup registration and cutter
  size are verified. Require explicit per-piece checks only where scrap risk or
  fit demands them (tight fit bores/journals, press or sliding thicknesses,
  critical stack datums, incoming stock gates); cover CNC-interpolated shapes
  and routine geometry with **First article only** checks or one registration
  check, without defensive `"Not gauged: …"` disclaimers on the printed sheet
  (owner ruling 2026-12-11). Never demand 100% dimensional inspection
  of a 20-piece hobby lot (see `[trv.inspect.checks]` and
  `[trv.inspect.nothing-extra]`).
- Every `SHARP`, `NO BURR`, local edge-break override and surface-finish
  requirement on the drawing is carried into the traveler's cutting and
  deburring operations, never rounded over by a blanket edge break.
- Traveler acceptance limits match the drawing's limits: never looser
  (`[trv.spec.consistency]`) and never tighter as final acceptance
  (`[trv.inspect.nothing-extra]`). Tighten an in-process target only when a
  later operation or stress release needs stock left on, and say so.

### Fixtures, hardware and consumables are identified [trv.spec.fixtures]

- Every shop-made fixture, sub-plate, locating plug, soft jaw, arbor, template
  or gauge bar that a setup depends on is either:
  - standard shop equipment from `[trv.scope.shop]`, or
  - identified by its own drawing/fixture reference, or given enough setup/make
    dimensions on the sheet (or in a `Setup 0`) for the builder to make or
    verify the interface features the part's setups rely on (locating faces,
    pilot sizes, relief counterbores, clamp-nose and fence heights below the
    cut). Saying only "sub-plate (made beforehand)" when clearances, `G54`
    zeros and pilot fits depend on unprinted plate/plug geometry leaves the
    builder unable to build or verify the setup.
- Purchased workholding and hold-down hardware whose **envelope or height
  governs cutter clearance or clamping** is named specifically (the edge
  clamp's make, model and thread; the screw's thread, length and head type
  with its washer OD), not merely "edge clamps" or "washer and screw".
- Any adhesive, tape, wax, retaining compound or solvent whose bond strength,
  thickness or residue removal the route depends on is named by product,
  grade and critical thickness, just as `[dwg.assembly.retention]` names a
  Loctite grade. Ordinary cutting oil needs no brand name unless a specific
  fluid is required.

### Stock arrival and blank variation gates [trv.spec.stock-gates]

- Cold-finished bar, extruded flat, tubing and sawn blanks vary in thickness,
  width and bow. Whenever a fixed-Z CNC program, fixed stop or preset pass
  assumes the arriving blank sits within a size window (so a thin blank would
  miss cleanup or a thick blank would overload the cutter or leave the part
  thick), an operation before the cut measures the blank, prints the acceptable
  range and states the stop action (`mic it, .nnn nominal, every reading
  .nnn–.nnn, else stop`). This incoming-stock gate is required even when the
  stock size is a REF or untoleranced size on the drawing; it is not the
  over-inspection `[trv.inspect.checks]` lists.
- Rough-sawn blank lengths and other supply sizes carry no tolerance band
  unless printed arithmetic shows that ordinary sawing variation (`±1/16 in`)
  breaks clamping, stop contact or stock cleanup in a later setup.
- No op re-checks what the traveler already specifies (the Stock/Material
  line, a bought part's spec) or what an earlier op already guaranteed; a
  check earns its op only where a real error can slip through at that point
  (e.g. a size band the programs depend on). An op that checks the bar's
  tag, mill cert or order against the material the Stock/Material line
  already names is such a repeat (owner 2026-11-30); the Stock/Material line
  carries the full spec (grade, condition or hardness, faces used as
  supplied) instead. A reading a later op uses (a gauge pin's actual size
  written down to set a bore's window) is not a re-check.

### The standing page is common sense; cautions only where they bite [trv.spec.standing-head]

The shop prints one **standing instructions** page for every traveler
(`cad/process/shop/standing.toml`, shipped as
`travelers/shop-standing-instructions.pdf`; owner 2026-11-25: "a generic
instructions page with any disclaimers that apply to all travelers this way
all reviewers are on the same page on what is common sense"). Every review
receives its text with the sheet. Anything it covers is common sense in this
shop: units and `G20` (owner 2026-11-29: every file, console entry and DRO
reading in inches; the probe widget's steps leave mm, and `G20` after each
brings inches back), speeds and belts,
homing and when to home again, what follows
a homing again (owner 2026-12-02: no setup prints its own branch), Feed Hold / Reset, tool changes at an `M6`,
proving a file in air, burrs off before a face seats, the work stop and its rod
before a touch-off, what to do on a failed check, the finishing chemicals'
hazards (owner 2026-11-29: once per product, not in every op), the mill's
spindle, which only its switch stops, off and stopped before any hands-in step
(owner ruling 2026-12-20, #2144: "should be covered by general safety note in
shop rules"; a step that says it again is a repeat), the picture colours
and the disclaimer that a traveler is not approval to machine. On the rendered
sheet:

- **Nothing on the standing page is repeated or re-worded.** A sentence, row
  or caution, in the head or in a step, that says again what the standing page
  covers is a finding. A different value or condition is a contradiction. A
  step that departs from a standing instruction says so at that step (`do not
  home from here to the end of ms-stop-block-04-height`, `this file has no M6: console M6 T2
  before running it again`): that is not a repeat.
- **A caution prints at the step where it applies, and only when that step is
  critical, uncommon or confusing for this part** (owner 2026-11-25: "too
  common sense to be justified even in hobby mode; maybe add a note with that
  on a setup that has this as a critical step or uncommon or confusing"). A
  common-sense caution, a caution printed away from its step (in the head),
  or the same caution repeated across setups is a finding.
- **A non-obvious hazard covered neither by the standing page nor at its
  step is a blocker,** as `[trv.setup.traps]` describes.
- **The head is the pointer and this job.** Sheet 1, between the stock line
  and the Tools table, prints one line pointing to the standing page and a
  `This job` overview the setups do not give in one place (which setups serve
  which part, program prefixes, where finished sizes are tabled), plus a
  job-specific note only if it passes the test above. No block (paragraph,
  list item or table cell) over 60 printed words; items titled, one idea each;
  no head sentence that only says again what a setup's Holding, Datum or op
  prints. A sheet without the pointer line is a finding.
- **Every printed page names its part** (owner 2026-11-25: "all traveler
  pages must have header and footer with most info from drawing title bar").
  A loose page on the bench must identify itself: each page's running header
  and footer carry the project title, each part's slug and drawing number,
  the revision, and `SHEET n OF N`. A page missing one of them, or one that
  disagrees with the drawing's title block, is a finding (a disagreeing
  drawing number or revision is a contradiction).

### Cross-document consistency [trv.spec.consistency]

Between the traveler and its companion part drawing (and across the traveler's
own header, diagrams, ops, settings column and inspection block), any two
statements that cannot both be obeyed are a **blocker contradiction**
(`[dwg.package.consistency]`):

- part number, revision, material or default unit disagreement;
- a printed size, tolerance band, hole diameter, station, count or `SHARP` /
  edge-break requirement that differs from the drawing;
- an op instruction whose RPM, feed, tool or Z height contradicts its own
  `Tool / settings` column or `Holding` / `Datum` header;
- a final check measured from a different datum or along a different direction
  than the drawing's where the geometric difference can pass bad parts or
  reject good ones.

---

## Setups, zeros and operations [trv.setup]

### Workholding, seating and cutter clearance [trv.setup.workholding]

- Every machining setup states **Holding**: what holds the work (vise jaws,
  parallels, sub-plate, chuck, collet, centres, tape, clamps, hold-down screw),
  which face seats down, which edge or end registers against which stop/fence,
  and any critical clamp stations or torque (where over-torquing bows a thin
  workpiece or crushes a tube).
- Every jaw, parallel, fence, stop, clamp nose, screw head or washer that a
  cutter passes over or beside stays clear of the lowest/closest cut: state the
  controlling height or clearance on the setup where tight, and verify hand-set
  clamp/stop heights during prove-out (`[trv.setup.handoffs]`).
- Mid-process holding changes (removing or inserting a locating plug so drills
  clear a relief, backing off edge clamps once a blank is taped so freed waste
  is not pinched into the cutter) are stated explicitly at the setup or op
  where they happen.
- Any adhesive, tape, wax, tab or onion-skin hold states a **release method**
  that does not bend, pry, nick or spring the finished part (`work a thin blade
  under it along its length; do not lever it up from one end`).

### Square a block only where the drawing needs it [trv.setup.squaring]

Owner 2026-11-30: "most parts purposefully accept stock as purchased to save
time, but yes I would like a standard when it does matter."

- **Default: the stock as bought.** A cold-finished, drawn or ground face is a
  reference as it arrives. No face is machined only to square a block, and a
  flip gripped on as-bought faces needs no rod.
- **The test.** Bar is sold to a size band, not to squareness: ASTM A108
  Table A1.1 (1018 cold-finished: squares to 3/4 `−.002`, flats to 1-1/2
  wide `−.003`/`−.004`) and OnlineMetals' C360 rectangle table (3/8 or 3/4 ×
  1-1/4: thickness `±.004`/`±.0045`, width `±.005`) give no angle. So two
  as-bought faces are parallel only within that band, and a flat moving jaw on
  one tilts the work by up to the band over the gripped height. The standard
  applies only when that tilt, carried to the feature, breaks a drawing
  requirement on the face being cut: a perpendicularity or parallelism frame,
  a size or location band measured from the fixed-jaw or seated face, or a fit
  or check that depends on it. The title block's `±1°` on an implied 90° is
  `.017` per inch; a `.008` spread over a 1.25 grip is `.4°` and holds it.
- **The standard.** The finished reference face against the fixed jaw; a rod
  (or round) at the moving jaw whenever it bears on an unfinished or
  non-parallel face; where parallelism matters, the next side faced with the
  previous finished side down, tapped down on the parallels. The rod is the
  vise rod, 6 in of the shop's 1/8 in O1 drill rod (plain, never a drill's
  flutes, and the jaw's width, so a long bar stays clamped along it); it lies
  on a third stack against the moving jaw, so the stack under the work stays
  under it (pd-platen-bottom-guide Setup 3).
- **Where it is decided.** A setup that applies the standard names the
  requirement that drives it in one clause in a plan comment, never on the
  sheet (`[trv.inspect.nothing-extra]`); a later side gripped on as-bought
  faces says in one plan comment why the stock holds. `vise_holding` refuses a
  machined fixed-jaw face against an unmachined moving-jaw face held flat
  unless the hold declares `moving_jaw_contact = "rod"`; an as-bought (not
  sawn) moving-jaw face may instead declare `square_basis = "stock"` with its
  `square_basis_reason` (prechips 0.11.63).
- **Review.** A missing rod is a finding only where the companion drawing
  needs the cut square or parallel beyond what the stock holds, stated with
  the printed band, the grip and the resulting error at the feature; never as
  a blanket rule.

### Work zero (`G54` / DRO) pick-up and persistence [trv.setup.zeros]

- Every machining setup states its work zero in the setup's **Zero** table
  (`zero = { offset, x, y, z }` in the plan, one row per axis), each axis zero
  (`X0`, `Y0`, `Z0`) placed on a real physical feature the builder can touch
  off, probe or indicate (a faced fixture top, a milled fence or
  stop face, a vise fixed jaw, a faced bar end, a reamed bore axis —
  `[dwg.views.datums]`).
  The **Datum** prose does not repeat the table: it keeps the program, how and
  when the zero is set or checked, and what to do when it cannot be.
- On the CNC mill, the traveler makes clear how `Z0` ties to `M6` tool-length
  measurement on the tool setter, and when `G54` must be picked up or
  re-verified (once per vise/fixture installation, and after any fixture move,
  controller reset, stall or E-stop). The shop standing instructions state the
  tool-setter tie and the standing re-verify conditions for every sheet that
  points to them (`[trv.spec.standing-head]`); such a sheet states each
  setup's own pick-up and any departure at its step. Any tool the setter cannot
  measure (a saw on its arbor, a large fly cutter) or that must never spin
  (`3D touch probe — SPINDLE OFF`) states its touch-off rule explicitly.
- Whenever a setup claims `G54 unchanged`, every intervening action must leave
  those physical zero surfaces undisturbed. If a tape layer, shim or flip shifts
  the work relative to `Z0`, state whether the NC program offsets for it (`Z0
  the plate top; the file works .011 above it for the tape stack`) or the operator
  re-zeros.
- On the manual lathe, state the `Z0` faced end for each chucking
  (`[dwg.views.lathe]`) and keep diameter vs. radius convention unambiguous.

### 3D orientation through flips and reseats [trv.setup.orientation]

- Faces, ends and edges whose identity matters across operations are named when
  first established (`face 1, the first one roughed`) and tracked consistently
  through every flip, reseat, bond and deburr step.
- Every flip or reseat states **both** which face ends up on top (or down on
  the seat) **and** which edge/end seats against `X0` and `Y0`. Watch the
  geometry of "flip end for end" vs. "turn over": rotating a strip in its own
  plane swaps ends without changing which face is up; rolling it over front-to-back
  swaps faces *and* puts the opposite long edge against the fence; turning it
  over while swapping ends swaps faces *and* keeps the same long edge on the
  fence when symmetric, or mirrors asymmetric features. Say which face is up/down
  and which edge touches the fence so a first-time builder cannot load the blank
  wrong-face-up or mirror an asymmetric part.
- A broken face-tracking chain (for example, finishing `face 2` twice or
  putting the wrong face against the datum) is a blocker contradiction.

### CNC program handoffs (`M0` / `M6`) and prove-out [trv.setup.handoffs]

- Every CNC operation names the program file it runs (`Pnn_rough_faces`, or
  `Same file` for subsequent sections of one multi-tool program).
- Because spindle RPM is set manually on the PM-30MV and CNCjs pauses at tool
  changes and stops, every `M6` and `M0` handoff states:
  - the tool number (`T1`, `T2`, …) and tool description (matching the Tools
    table), plus collet stickout range where clearance or flute reach requires
    it (`.nn–.nn out of the collet`);
  - the spindle speed to set by hand (`set nnnn`), cutting oil/air where used,
    and any special retract behavior worth knowing (`feeds in and out, spindle
    running: no rapid leaves the bore`);
  - every physical action the operator performs while stopped (mic thickness,
    unclamp, flip, reclamp) before pressing `Cycle Start`.
- Hands-in operator actions (measuring on the machine, unclamping, flipping,
  removing waste, wiping) happen **only** before `Cycle Start`, after program
  end, or at an explicit `M0`/`M6` stop.
- **First-run prove-out:** each program is proved before cutting metal on the
  first part (for example, single-block / air pass with `Z` offset above the
  work and a physical check that installed clamp/fence heights sit below the
  lowest cut). The shop standing instructions state it for every sheet that
  points to them (`[trv.spec.standing-head]`); a sheet that does not states it
  once, in the header or first CNC setup.

### Rigidity under every cut [trv.setup.rigidity]

The work is supported under each cut and held against its side push (owner
ruling 2026-11-28: rigidity gates). `vise_holding`, `lathe_holding`,
`milling_deflection` and `turning_deflection` screen the grip and the plan's
declared beam statically; they do not judge whether the work is supported and
held where it is cut. Every machining setup is checked against the shop's
screening limits, each a defect whatever a static deflection estimate says:

- a cut, drilled or tapped station more than about 1 in past the work's jaws,
  parallels, blocks or clamp points with nothing (jack, parallel, block, clamp)
  under or on it there;
- a side, slot or face cut along a span over about 4 in between clamp points
  with no support under it;
- a part (not waste) freed by a cut while the cutter is still in it and held
  then only by strap or toe-clamp friction (no tabs, bond, fixture or vise
  grip);
- turned work more than about 3 diameters out of the chuck with no tailstock
  or steady under a turning, boring or parting cut.

Good practice: a block and clamp mid-span, tabs that hold the part until the
last pass, a jack or parallel under the overhang, a short overhang, a re-clamp.
A cut inside the jaws on work seated on its parallels is no finding.

Roughing passes do not step over along a wall: the cutter turns in the corner
with stock on two sides and chatters (owner 2026-12-21, on
ch-pivot-bracket-06-step). Run the passes parallel to the wall and turn in air
beside the part (`_cam_face.wall_lanes`); in a closed pocket, arc the link or
lift.

### Sequence and handling traps that code gates do not model [trv.setup.traps]

Parametric depth, clamp clearance, the static deflection screen and holding
force belong to `prechips` and `cam:<stem>` as listed in
`[trv.scope.build-gates]`, not to manual re-calculation here. Focus sequence
review on qualitative shop-floor traps in the written steps:

- **Thin-bar distortion and stress release:** hogging one side of cold-finished
  bar bows thin parts; roughing both faces, releasing clamps to let stress
  relax, reseating, and taking light finish passes is good practice, whereas
  one-sided heavy removal on a thin strip without stress release or a
  straightening step is a defect when flatness or thickness governs.
- **Live clamping on parted waste and fragile release:** live side/edge clamps
  left engaged across a through-cut pinch freed waste into small end mills, and
  levering a thin taped part up from one end bends it; backing clamps off once
  bonded/screwed and working a thin blade along the length are valid
  protections, whereas prying or pinching freed pieces is a defect.
- **Unmodelled setup collisions or incomplete cuts visible in the text:** if
  two printed instructions directly contradict each other (for example, leaving
  a locating plug in a counterbore during the setup that drills through into
  that counterbore, or a printed drill/cut depth visibly shorter than the
  printed part thickness plus `0.3D` drill point when no relief is used), show
  the arithmetic from printed numbers. Work every ordinary configuration first;
  if any ordinary configuration works, there is no finding.
- **Deburring vs. datum seats and `SHARP` features:** sawn or milled burrs on a
  seating face/edge must come off before clamping on a precision datum, and
  final deburring must remove skin/tab witnesses while sparing any edge the
  drawing marks `SHARP`.

### Every drill cuts in solid and enters square [trv.setup.drill-entry]

Owner 2026-11-29, on MHA-PD-22: "this should have been caught by machinist
review". Its Setup 2 drilled the #53 for the .0615 flat-pin hole at .118 from
the #11 bore Setup 1 had already drilled: .118 − .0595/2 = .088, under the
bore's .0955 radius, so the hole broke into the bore along its whole length,
the drill ran toward it and the reamer followed the wandered hole. The sheet
said the hole "breaks into the bore" and cleared the slivers at the bench; it
never answered it.

A twist drill is steered by its point and steadied by its margins all round.
For every drilled, reamed and tapped hole, in route order, work out from the
printed sizes and positions what is already cut when it is drilled:

- **Open side (blocker):** the hole runs beside a hole, bore, slot or edge an
  earlier op cut, close enough that its wall is open on one side along its
  length (centre distance less the drill's radius is under that hole's
  radius, or the drill's radius is over its distance to the edge). The drill
  and any reamer after it run toward the opening. The sheet answers it, and
  its op order and tools carry the answer out: the hole drilled first, in
  solid, before what it breaks into (the larger tool then crosses it);
  what it breaks into filled with a snug plug of a free-cutting material
  (brass or aluminium rod, never a hardened pin) that the drill cuts
  through; or an end mill or boring bar instead of a drill. A departure the
  owner accepts is supplied to the review as a `machinist_exceptions` entry
  (and declared to the `drill_entry` gate), never printed on the sheet
  (`[trv.inspect.nothing-extra]`). A larger drill crossing an earlier small
  hole, and a hole exiting into a bore through its axis, are not this.
- **Sloped entry (blocker):** the point first meets a curved face (a cross
  hole in a round, a set-screw hole in an O.D.), a corner or a face inclined
  to the hole, with no centre-drill spot on that point, or no flat milled
  square to the hole where the slope is too steep for a spot, before it.

The reviewer states both features, their printed sizes and positions, the
arithmetic, the op that cut the earlier feature, the op that drills and the
answer printed (or its absence). Words that only describe the hazard ("it
breaks into the bore", "clear the breakthrough slivers") are not an answer.

### No wasted or repeated work in the route [trv.setup.route-efficiency]

The owner asks reviewers to be skeptical that setups are efficient (owner
2026-11-24: "ask agent to be skeptical if setups are efficient"). Walk the
route once in order and ask of every op: *does a later op undo or repeat
this?* and *could this be done once, later?* Report each hit with both op
numbers:

- **Wasted work:** a bench or finishing op (deburr, edge break, stone,
  polish, wash, finish coat) on a surface or edge that a later op cuts,
  faces or re-machines, so the later op removes what the earlier one did.
- **Duplicated hand work:** the same hand operation on the same feature in two
  setups with no reason printed for the first (deburring the same tap mouths
  twice, washing twice with no machining between).
- **Cleaning before more machining:** a wash, degrease or finish-prep step
  followed by further machining of the part before the finish it prepares for.
- **Repeated inspection:** a measurement repeated with nothing changed between
  (`[trv.inspect.checks]`).
- **Work stop moved back and forth:** the stop's base goes to the vise's other
  end and later returns (owner 2026-12-21). Putting the opposite parallel face
  on the fixed jaw turns the part 180° on the same parallels and keeps the stop
  face on its side; when nothing else moves, X0 and the rod stand too. Not where
  the setup cuts a feature the drawing locates from the face that would leave
  the fixed jaw: the tolerance on the width between the two faces then adds to
  its position.
- **Redundant check:** an op that re-checks what the traveler already
  specifies or an earlier op already guaranteed (`[trv.spec.stock-gates]`):
  checking the bar's tag or order against the Stock/Material line, re-reading
  a bought part's spec.

**Not wasted (never report):** an early op that a later cut, seat or check
depends on, even though a later op removes its surface: burrs filed off before
a face seats on parallels, a fixed jaw or a mate (`[trv.setup.traps]`); tap or
drill exits scraped flush and a no-rock seat check before a bolted pair is
bored; a skim that gives the next setup its datum; and **an orienting or
identity mark** (a part number such as F1 or K1, a face letter, a scribed end)
that tells the operator how to load the blank or which part it is, even when a
later cut removes it and a later op marks it again (owner 2026-11-25: marks on
a face a later cut removes are "Allowed"). If the printed sheet says why the
first op is needed, it is not duplicated.
A route that merely could be combined or reordered, with nothing
undone or repeated, is a non-gating `polish` note; do not propose a different
process for a route that works (`[trv.inspect.nothing-extra]`).

### Manual lathe setups [trv.setup.lathe]

- State the chucking/collet, approximate stickout, and tailstock centre or
  steady-rest support; use a centre hole only when the drawing permits `CENTRES
  OK` or the centred end is later parted/faced off.
- Lengths run from the end faced in that chucking (`[dwg.views.lathe]`), with
  DRO zero stated clearly; allow stock for parting and face the second end to
  overall length when held in a second chucking.
- Indicate a second chucking true only when coaxiality/runout across chuckings
  matters functionally, and only within `[dwg.scope.shop-capability]`.
- Keep facing and parting tools on centre; check threads with a thread gauge or
  the mating part.

### Saw, bench and manual secondary operations [trv.setup.bench]

- Sawing states cut length, stock orientation on the saw bed, and deburring
  before a blank seats against a precision plate, fence or vise jaw.
- Hand tapping names the tap drill (if not already drilled), guides the tap
  square (spindle tap guide or tapping block) when thread squareness matters,
  and states thread depth/acceptance.
- Manual filing, stoning or straightening on the surface plate states what
  surface/edge is worked, what edge stays `SHARP`, and the concrete flatness or
  dimensional recheck afterward.
- Operations performed *at assembly* (match-drilling, reaming in place, Loctite
  assembly bonding) belong in the assembly package, not as uncontextualized
  steps on a standalone part traveler.

---

## Inspection and readability [trv.inspect]

### Every check is doable, and travelers avoid over-inspection [trv.inspect.checks]

This is a hobby shop making one machine (or a small 20-piece channel set), not
an aerospace supplier writing AS9102 inspection sheets. **Over-inspection is a
defect** (`over_specification`, `[trv.inspect.nothing-extra]`) just as a broken
check is:

- **Flag over-inspection:**
  - requiring per-piece inspection across a multi-piece lot (`quantity > 1`) on
    CNC-repeated contours, angles, `.X`/`.XX` profile features or routine hole
    locations that cannot drift independently once the setup and first article
    are proved (those belong at most under **First article only** or one
    registration check; do not add defensive `"Not gauged"` disclaimers);
  - repeating the same measurement in multiple ops/setups without an
    intervening cut or stress release that could change it;
  - multi-step surface-plate / sine-bar / gauge-block metrology setups on loose
    title-block bands where calipers, a rule, a mating part or the CNC program
    itself suffices;
  - naming the micrometers for a band the calipers can judge: a band of
    `.010 in` or wider is read with the calipers (their `.001 in`
    repeatability is a tenth of it) unless the reading carries more than the
    band (a tighter spread limit, a value written down and fed into an offset
    or subtracted, a limit taken from another reading). The render refuses an
    undeclared one (`cad/scripts/gauge_choice.py`,
    `cad/config/gauge-choice.toml`);
  - checking un-toleranced or reference `(REF)` dimensions as pass/fail final
    acceptance (a `[trv.spec.stock-gates]` incoming-stock gate and a labelled
    in-process target are not over-inspection).
- **Every kept check is doable as written:** each in-process or final check
  states **what** is measured, **from what reference and in what direction**
  (where slant vs. projected distance differs), **with which declared shop
  instrument**, and the **acceptance criterion** (numeric limits or plain
  functional check such as `lies flat on the surface plate without rocking`,
  `both edges sharp, no burr`).
- **Geometric measurability (caliper/gauge geometry):** verify with arithmetic
  that the named instrument's physical reading measures the toleranced
  quantity. Calipers spanning from a bore or centre to an elevated or angled
  corner measure **slant (point-to-point) distance**, not horizontal `X`
  projection from a centreline; when that slant shifts the reading across or
  outside the band on a nominal part, either print a workable route or gauge a
  directly measurable span (such as symmetric tip-to-tip length).
- **In-process gate remedies:** an in-process check happens while the part can
  still be saved or stopped before wasting downstream setups, and states a
  concrete fail action (`stop`, `scrap`, or how to re-skim — never a vague
  `goes back for a skim` on a fixed-Z file). Keep check and remedy distinct:
  the remedy is a Stop line or step in the check's op, or its own conditional
  remedy op (`[trv.inspect.readability]`).

### Instruments stay within the declared shop [trv.inspect.instruments]

- Inspections use only gauges and tools in `[trv.scope.shop]`. Requiring a CMM,
  optical comparator, air gauge, bore micrometer or small-hole gauge is a
  defect.
- Do not argue gauge resolution against a tolerance band when `prechips`
  `gauge_capability` owns it, EXCEPT when the prose names a transfer tool that
  contradicts how the check is physically read. A telescoping gauge read on a
  micrometer repeats to about `.0005 in`, so it does not accept a bore band of
  `.0005 in` or similar. Where the drawing prints no band on the bore, it is
  accepted with its mate (`[trv.scope.shop]`). Where the drawing still prints
  such a band, the traveler checks it with pin gauges where their `.001 in`
  step resolves the band, and otherwise with a named GO / NO-GO plug gauge
  pair, and the review summary reports the band as a drawing defect.
  Calipers on a `.001 in` band are the same defect.

### Nothing extra (over-specification on travelers) [trv.inspect.nothing-extra]

A hobby traveler is a practical setup sheet, **not** aerospace production
paperwork and **not** a second engineering drawing:

- **Welcome (not over-specification):** brief one-clause shop reasons that tell
  a novice *why* a step prevents scrap or crash (`the rough passes' stress is
  let go before the finish cuts`, `no rapid leaves the bore`, `a tight slot
  means a waste piece has moved`).
- **Over-specification and over-inspection (defect):**
  - **over-inspection (`[trv.inspect.checks]`):** per-piece lot gauging of
    CNC-repeated `.X`/`.XX` features that first-article prove-out already locks
    in, duplicate checks with no intervening cut/release, or surface-plate
    metrology rituals on loose bands;
  - final inspection bands tighter than the part drawing's bands;
  - treating un-toleranced or `(REF)` features as pass/fail final acceptance
    rather than labelled in-process or diagnostic checks;
  - fixtures wildly disproportionate to a loose band;
  - multi-sentence design-history or physics essays inside an op row;
  - production QA paperwork (FAI / AS9102 forms, operator sign-off blocks, lot
    traceability, SPC/Cpk, calibration logs, PPE boilerplate);
  - printed provenance (owner 2026-11-29): who ruled or measured what and
    when, an issue number, a listing or maker's-sheet citation, or that an
    item is "on hand" (provenance stays in plan comments); and acceptance
    statements (owner 2026-11-30): who accepted a figure ("strength accepted
    by the shop, not from a data sheet"), "data sheet", "on record". A gauge
    or mate that accepts a feature ("the ream is accepted by its mate") is an
    acceptance check, not provenance. `cad/scripts/printed_text.py` refuses
    both on every rendered sheet, text prechips prints from plan data
    included;
    The sheet's shopping list is not provenance: the `To buy`, `Bought, not
    received` and `To make` rows of the `This job` table, and the
    `(to order)` / `(not received)` tag after a Tools-table item, are
    derived from the shop inventory for every traveler and tell the builder
    what the job still lacks before Setup 1. Never report them; an item on
    hand prints no status at all;
  - sending the reader to the owner (owner 2026-11-29: "the machinist IS the
    owner"): "stop and tell the owner", "ask the owner", "owner decides". A
    failed check names the action (measure again, recut, scrap and remake,
    note it in the logbook, work it out from the drawing).

### Operations read cleanly at the machine [trv.inspect.readability]

- Operations are numbered in execution order (`10, 20, …`). Each numbered op
  covers **one coherent action group** in **at most six printed lines** in
  its Work cell (each step of a steps list included) and **at most four
  printed lines** in its own **Check:** paragraph, on the rendered sheet.
  Split multi-stage preparation/bonding essays into separate numbered ops. The
  render measures both in the browser that prints the sheet
  (`cad/scripts/work_lines.py`) and refuses an op over either; a count from
  the plan's text cannot see the wrap.
- Do not fragment an op. A fragment is either a lone stop or check (an op
  that only judges, or stops on, the action of the op before it) split off
  the op whose action it judges, or a timed sequence (glue, accelerator, then
  press within 10 seconds) cut across ops. Either is a presentation finding:
  the stop or check belongs in the op whose action it judges, the sequence in
  one op. Over a limit, shorten the text, or split between whole actions, each
  op with its own check.
- A conditional remedy op is not a fragment. An op the operator runs only when
  the check before it fails may stand as its own op when it reads as
  conditional: it opens with its condition and a colon, then gives the rework
  and where the route goes next (`If over .502: one more light pass, then Op
  120 again.`). A remedy op with no stated condition, or no way back into the
  route, is a presentation finding.
- Program sub-sections that run continuously inside one NC file without operator
  intervention (such as roughing, finishing and cutting through an outline in
  one `Pnn` run) should make clear they are stages of that running file rather
  than separate manual Cycle Starts.
- Follow the project's inch and shop notation
  (`[dwg.package.standard-forms]`): no private slang, and avoid giving one word
  two conflicting meanings on the same sheet (for example, a Picture Key word
  that is also the part's own name).
- What the operator types or selects at the controller is a code span: wrap
  each G-code command, MDI line, CNCjs/FluidNC console command and parameter
  name in backticks (`` `G10 L20 P1 Z.0020` ``, `` `M6 T1` ``, `` `$H` ``,
  `` `G54` ``), one span per command, so prechips prints it
  monospaced on a grey ground in every printed field (owner 2026-11-29). An
  axis zero named as a datum ("Z0 the top face") and a metric thread size
  ("M8 x 1.25") are prose. `test_traveler_code_spans.py` refuses a bare G or M
  word or `$` command in printed text (`cam:` task names are forbidden in
  printed text altogether by `printed_text.BUILD_METADATA`); picture text prints
  as typed and takes no backticks.
- A number the builder works out inside a line to type is written in angle
  brackets after its word's letter, the brackets in the span:
  `` `G10 L20 P1 Z<the DRO Z + .0100>` ``, `` `G0 X<half that reading>` ``
  (#4009). Never parentheses: the controller reads `(...)` as a comment, so
  `` `Z(the DRO Z + .0100)` `` typed as printed is a valid line with no Z
  word, while a line sent with `<...>` in it is refused. The standing page
  says once what `<...>` means (type the number it works out to in its
  place); a step does not say it again. `test_traveler_code_spans.py`
  and the render's `printed_text.py` gate refuse a parenthesis straight
  after a letter inside a code span; a comment after a space
  (`` `M0 (MSG, …)` ``) passes.
- A step zeroes with the 3D probe's widget and prints its action, never a
  touch entry (owner-approved convention on #4476, 2026-12-12; the
  standing page's Zeroing row): "Zero tab X, corner BL: on the blank's
  LEFT end", "Zero tab Y, corner BR: on the fixed jaw", "ball over the
  parallel: Z zero + setter reference". The corner is the way the widget
  probes: BL toward +X and +Y, BR toward −X and +Y, TL toward +X and −Y, TR
  toward −X and −Y; one corner serves both axes of a step where it fits.
  The widget's zero holds the probe radius: `test_traveler_zeroing.py`
  refuses an X or Y `G10 L20 P1` set to a value (`` `G10 L20 P1 X-.0571` ``,
  a bound or `<…>` value not read from the DRO) and a Z one other than a
  kept hand touch.
- A face that is not at 0 is zeroed so, then put at its value n by one
  offset, `` `G10 L20 P1 X<the DRO X + n>` `` (`+ n` makes the face just
  zeroed read +n, and every other place its reading + n). Its n shows
  where it comes from (#3993, owner 2026-12-02, both profiles): one space,
  then a parenthesis holding only signed, named terms that add up to n,
  which a label naming the place may lead,
  `` `G10 L20 P1 X<the DRO X − .5000>` (left end at −.5000) ``,
  `` `G10 L20 P1 Y<the DRO Y − .0060>` (W 3.9940 − 4.0000 nominal) ``,
  `` `G10 L20 P1 Z<the DRO Z + .4405>` (the jaw top at +.4405: jaw top
  1.7695 − parallel height 1.3290) ``; one named term will do,
  `` `G10 L20 P1 Z<the DRO Z + .0200>` (the skim) ``. The probe radius is
  never one of an X or Y offset's terms (a face value less the radius is
  the old touch entry carried over); a face put at the radius on purpose
  names it as the one term (`` (drum face at +probe radius .0571) ``, Y0
  at the ball's centre). An n the step writes as words
  (`` `Z<the DRO Z − the written excess>` ``) is its own derivation, and a
  number it then works out for an example needs none. Where several Z
  touches pick a high or low point,
  each is a Z zero + setter reference whose Work Z0 the step writes down,
  and one offset from the last finishes it, never a re-probe. Bind each
  term (`{{process.…}}`, `{{cad.…}}`) where the offset is bound; a remark
  that is not a term goes after the parenthesis. Every shop value a term
  cites (probe body, ball radius, vise, parallels) is printed on the
  standing page's "Shop values the travelers use" block (without raw
  inventory record keys; owner ruling 2026-12-11), so a traveler names it
  and never restates its source. `test_traveler_zero_derivations.py` holds
  the format, the sum and the standing rows to their inventory/shop
  records.
- Every Z0 shift a step prints, an offset after Z zero + setter reference,
  a recovery's shift (a patch left, over size, over depth) and its shift
  back, is followed in its sentence by "then Setter reference with current
  tool", on both profiles (the pro text may say it as "lower `G54` Z by …,
  then Setter reference with current tool"): the next file's `M6` Measure
  tool refuses a `G54` Z moved since the last reference, and with a stale
  one would undo the shift. Not while the tool in is one the setter cannot
  measure (a slitting saw, a gear or form cutter, a fly cutter, a face
  mill): those hand Z zeros keep their exact text in `test_traveler_zeroing.py`'s
  `KEEP_HAND_Z`, and a shift with such a tool in is listed, with its reason,
  in its `KEEP_NO_SETTER`. An X or Y shift takes no setter reference.
- A Tool / settings cell names what is used (owner 2026-11-30): never the
  unqualified "hand" ("hand", "by hand", "hand, light"). A hand-turned tap or
  reamer is "by hand, T-handle tap wrench", a die "by hand, die stock", a
  hand-fed lathe cut its handwheel ("cross-slide handwheel", "carriage and
  cross-slide handwheels, light"), the miter saw "saw arm lowered by hand";
  bench work, filing on the lathe and spindle-off actions leave the feed out.
  A Tools-list entry names the tool's type and size ("chain-nose pliers,
  smooth jaws, about 5 in", never a bare "Pliers", "Clamp" or "Wrench").
  `test_traveler_printed_text.py` and the render's `printed_text.py` gate
  refuse a bare "hand" cell.

---

## Setup diagrams and pictures [trv.pictures]

Owner 2026-11-25: "work stop does not appear in sketches ; cutter is a wide
yellow rectangle even for 1/2 in end mills". Each section below passes or
fails on the rendered sheet image.

### Setup diagrams and printed layout [trv.pictures.layout]

- Every setup on a hobby traveler carries a schematic diagram consistent with
  the Picture Key and the setup's Holding, Datum and Work text.
- Schematic simplification is expected (a single cutter-path arrow may stand for
  multi-pass facing; dimensions need not follow ASME Y14.5 projection rules).
  However:
  - every callout leader and dimension witness must land on the **actual feature
    and station** it names — never floating in blank air and never pointing to
    an off-centre station on a curved edge whose height there lies outside the
    stated centreline band;
  - Picture Key fills, hatches and labels must remain distinguishable in
    grayscale print and match how the setup diagrams use them (do not draw one
    kind of hardware in a fill whose legend names another);
  - clamps backed off or plugs removed in a setup must match the diagram;
  - no unresolved template tokens (`{{…}}`, `?`, `NaN`), clipped text, colliding
    labels or mid-row page splits may appear on the rendered PDF pages.

### Named holding is drawn [trv.pictures.named-holding]

Every workholding element a setup's Holding, Datum or op text names (jaws,
parallels or stacks, 1-2-3 block, V-block, angle plate, jack, work stop,
screws, tap guide) has a drawn or labelled shape in that setup's picture.

### Every zero is marked [trv.pictures.zeros]

Owner 2026-12-17. Each axis the setup's Zero table names (`[trv.setup.zeros]`)
is marked in that setup's picture at the feature the table names: a datum mark
on the feature (the fixed jaw's face, the parallels' top, the faced end, the
X0/Y0 corner from above) and a datum label naming the axis and the feature,
`Y0 (B)`, `Z0 (parallels)`, `X0 (LEFT) Y0`. An axis whose feature no view
shows is labelled with a leader onto it. A zero missing from the picture, or
marked on another feature than the table's, fails. `test_picture_zeros.py`
(`check:recipe`) refuses a hand-drawn picture with no datum label for an
axis; prechips marks the zeros of its template pictures.

### Nothing unnamed is drawn [trv.pictures.no-unnamed]

A drawn fixture the setup text does not use (a work stop where the Datum says
"No work stop here") fails.

### Tools and locators to scale [trv.pictures.scale]

A cutter, drill, tap, tap guide or locator (the stop's rod, a pin) is within
5 % of its recorded diameter at the view's scale (taken from a part dimension
in the same view); a fixed glyph the same for every tool fails.

### Tool position and direction [trv.pictures.tool-position]

Each tool is drawn at a pass, station or hole the program cuts, with its
direction arrowed: a face cutter on a real pass, standing over the part rather
than over a jaw; a drill in its hole, its point where the plan stops it. A
cutter floating over no pass, a cutter circle across a jaw seen from above, or
a drill with no hole under it fails.

### One moment per picture [trv.pictures.one-moment]

Every view of a picture shows the same tool at the same place. A setup's
picture shows its first cutting op; each later tool (drill, tap) is drawn in
its own op's picture; a centre drill spotting what the next drill drills is
not drawn separately. One view with one tool and another view with another, or
a setup that drills with no picture of its drill, fails.

### A round tool in side view carries the arc [trv.pictures.tool-profile]

A square-ended end mill, tap, tap guide body or the stop's rod seen from the
side ends in a shallow arc (10–15 % of its diameter deep) whose apex is its
true end, measured for `[trv.pictures.scale]` to that apex; a drill keeps its
point. A flat-ended rectangle, or an arc so deep that a square end mill reads
as a ball nose, fails.

### Colour follows what moves [trv.pictures.tool-colour]

The tool colour (key "tool, T-handle") covers the tool and all that turns or
travels with it or is held in the spindle: cutter, drill, tap, the tap wrench
or T-handle, the tap guide, a drill chuck where drawn. Grey (rest of bar,
hardware) is the work's surroundings only; the work stop keeps its own entry.
A tap wrench, T-handle, chuck or guide drawn grey fails.

### Unrecorded sizes are schematic [trv.pictures.schematic]

A size with no record is drawn schematic and says so, or stays out; a long
tool or rod drawn short ends in a break line.

### One key for every role [trv.pictures.key]

The sheet's picture key has an entry for every colour and pattern the pictures
use, and a locator is drawn as what it is: the work stop as a round rod
reaching in from its post, with its own key entry, not the supports' hatch.

### A locator that would hide the part is left out of that view [trv.pictures.obstructed-locator]

A locator that would lie across or behind the part in a view is not drawn in
it, and that view says so in a short callout ("work stop rod not shown (see
from above)"); the locator appears in at least one view of the picture. A
picture whose only view leaves it out names in the callout which end it is on.
The stop drawn end-on over or behind the part in a side view, a locator left
out of every view, or a side-view-only picture whose callout does not name the
end fails.

### A confusing locator is named in the picture [trv.pictures.locator-label]

A locator that moves between parts of one setup, or is uncommon or confusing
(the work stop set after the first blank's touch-offs; its rod moving from the
left to the right end), is named once, in the first picture that draws it,
with when it is set or moved, not in a page-1 box
(`[trv.spec.standing-head]`).

### No clutter [trv.pictures.no-clutter]

Not drawn: touch-off tools in a cutting picture, every pass of a multi-pass
face (one pass and the stepover arrow suffice), the same fixture labelled
again in every later picture, dimensions the setup's text does not use.
