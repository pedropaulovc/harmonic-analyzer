# Book outline

**Working title:** *Albert Michelson's Harmonic Analyzer: A Project for Hobby
Machinists*

**Promise to the reader:** by the end of this book you will have built a
machine that adds twenty sine waves with gears and springs, and you will be a
better machinist than when you started.

**Reader assumed at page 1:** owns or has access to a CNC bench mill and a
manual lathe, can read a drawing, has never cut a gear. Not assumed: writing
CAM programs, a dividing head, a surface grinder, or any prior gear work.

**Structure principle:** *skills before parts, parts before assemblies.* Every
skill chapter in Part III ends by cutting a real part from the machine, so the
reader is never practising on scrap for its own sake, and Part IV never asks
for an operation Part III didn't teach.

Chapter maturity lives only in each source file's `status:` frontmatter:
`stub` (skeleton only), `drafted` (written from CAD, not yet cut), or
`verified` (part made by following exactly this text). This outline owns scope
and order, not status.

## Front matter

| # | chapter | contains |
|---|---|---|
| — | Preface | Why this machine, why now, what this book covers. Credit to Hammack/Kranz/Carpenter and the engineerguy series: the machine is thoroughly *documented*, yet has never been written down as something buildable. Where the machine ends up: donated to Matemateca at IME-USP for use with school students. |
| — | How to use this book | The three routes through it: read it, build one sub-assembly, build the whole machine. Conventions, units, symbols. |
| — | Safety | Machine-specific hazards: slitting saws, small-diameter work, indexing with the spindle live, spring tension at assembly. |

## Part I: The machine

| # | chapter | contains |
|---|---|---|
| 1 | What the machine does | Fourier synthesis and analysis with the minimum maths to build intentionally. Crank -> twenty frequencies -> weighted sum -> pen. |
| 2 | A tour of the mechanism | Sub-assembly by sub-assembly, using the CAD renders: frame, drive train, channels, summing, magnifier, pen, paper drive. The signal path end to end. |
| 3 | Design decisions and deviations | Where this reproduction departs from the surviving machine and why: dimension provenance and confidence, the parts derived from photographs, the pen mechanism (itself a 2013 reconstruction), fastener policy. |
| 4 | The plan of attack | Build order, what gates what, roughly how long each stage takes, and where to stop if you only want part of it. |

## Part II: The shop

| # | chapter | contains |
|---|---|---|
| 5 | Machines and tooling | Minimum viable shop for this project. CNC mill, manual lathe, dividing head, what size, what to skip. What the author used (PM-30MV converted to CNC: FluidNC, CNCjs, tool setter, touch probe; PM-1127VF-LB) and what else works. The CAM toolchain (FreeCAD) and the G-code each release ships. |
| 6 | Measuring | Micrometers, bore gauges, indicators, gauge blocks, DRO. What each tolerance in this book means at the bench and how to check it. |
| 7 | Materials and stock | Brass, steel, cast iron; why the original used what it used; the full stock list with sizes and quantities, cut from the BOM. |
| 8 | Workholding and fixturing | Collets, chucks, vices, mandrels, soft jaws; the fixturing problems this machine specifically creates (tiny gears, long slender shafts, thin discs). |

## Part III: Skills

Each chapter ends with a **"Now make"** box: a real part from the machine.

| # | chapter | ends by making |
|---|---|---|
| 9 | Turning: facing, OD, shoulders | `dt-pinion-arbor-collar` blank (OD and facing), `ch-pivot-shaft` blank (facing and doming) |
| 10 | Drilling, boring, reaming | `ch-rocker-arm` hub pivot bore; cross-drill bought `dt-crank-pin` (MHA-DT-09, McMaster-Carr 98390A254 No. 3 × 1-3/4 in taper pin) #45 keeper-ring hole |
| 11 | Parting off to a length tolerance | the 20 rocker-arm hubs (`ch-rocker-hub` on the built-up route) and the 20 `ch-channel-lever` hubs; the 19 bushing spacers are retired, so hub length sets the .300 in (7.62 mm) channel pitch |
| 12 | Slender work: steadies and followers | `dt-cone-gear-shaft` (stepped two-land keyed shaft, `(Ø.3750)` land 1 and `(Ø.2500)` land 2, with `Ø.0615` reamed tip socket) |
| 13 | Milling: squaring, profiling, edges | `ch-rocker-arm` (R800 concave top edge as a 2D profile, ×20) |
| 14 | Hole patterns and tapping | `fr-rocker-arm-support` (4× 5/16 drilled foot clearances, `cad/scripts/fr_rocker_arm_support_spec.py`), the 20 Ø2.0 spring holes |
| 15 | Indexing and the dividing head | `dt-cylinder-gear` 0.4 mm alignment notches, co-phased |
| 16 | **Making your own gear cutters** | the DT6-FORM1 ground form tool for the `dt-cone-gear` T006, the one gear outside the stock 48DP 20° cutter ranges; Law's button-tool method (ch. 12) for shop-made form cutters |
| 17 | **Cutting the gears** | first `dt-cone-gear` (T120, the easy end) |
| 18 | Keying and bonding the cone gear stack | Fit the 1/16 in land-1 key (`MHA-DT-VN-71`) for 64T and T120–T030; bond T024 on a .015–.020 in feeler and T018/T012/T006 on the spigot with LOCTITE 638 |
| 19 | Finishing | Draw filing, stoning, polishing, blacking; matching the original's finishes |

## Part IV: Making the parts

Organized by sub-assembly, in build order. Each part gets a spread: drawing,
stock, setups, operations, inspection, and what went wrong the first time.

| # | chapter | parts |
|---|---|---|
| 20 | Frame and base | `fr-harmonic-base`, `fr-tube-frame`, `fr-top-frame`, `pd-support-bar`, `fr-rocker-arm-support`, feet |
| 21 | The crank and drive train | `dt-crank-arm`, `dt-crank-handle`, `dt-crank-pin` (bought No. 3 taper pin, cross-drilled only), `dt-crankshaft`, `dt-crank-drive-gear`, `dt-crank-pinion` |
| 22 | **The cone gear set** | `dt-cone-gear` ×19 (T012–T120), `dt-cone-tip-gear` (MHA-DT-37, T006 with integral `Ø.0615` spigot and pivot), `dt-cone-gear-shaft`, `dt-cone-tip-bushing` (`MHA-DT-38`), `dt-cone-tip-end-screw` (`MHA-DT-39`), the swing platform, pivot and tip block. Hardest chapter in the book: twenty coaxial 48DP gears plus a shop-made T006 form cutter. |
| 23 | The cylinder gear set | `dt-cylinder-gear` ×20 with integral eccentric cam and 0.4 mm index notch; `dt-cylinder-gear-shaft`, `dt-arbor-pedestal` |
| 24 | The alignment pinion | `dt-alignment-pinion`, `dt-pinion-arbor`, bracket, lever, cam and lift rod (the sine/cosine setup mechanism) |
| 25 | A channel, twenty times | `ch-connecting-rod`, `ch-rocker-arm` (with `ch-rocker-hub` on the built-up route), `ch-amplitude-bar`, `ch-channel-lever`, springs. Batch strategy: how to make twenty identical things without drift (one program for the milled parts; stops and fixtures on the lathe). |
| 26 | The measuring stick | `ms-stick` (hand-stamped divisions, and why the original's are uneven); `ms-stop-block` + `ms-stop-plate`, the thumbscrew stop clamped at the 2.0 mark |
| 27 | The summing lever and knife edge | `sm-summing-lever`, `sm-knife-mount`, `sm-vn-knife-hanger-stud`, `sm-vn-knife-mount-dowel`, `sm-vn-boss-hook`, `sm-vn-counter-spring`. The fabrication decision: cast, fabricate, or hog from solid. |
| 28 | The magnifier | `mg-magnifying-lever`, `mg-magnifying-wheel` (100 mm rim, ×5 via the pressed brass `mg-wheel-drum`), `mg-wheel-axle` + `mg-wheel-axle-spacer`, bracket, clamp, vertical rod, and the purchased music wire `sh-vn-music-wire` (`LeverWire` configuration; McMaster 9666K142) |
| 29 | The pen mechanism | `pn-pen-frame`, `pn-pen-v-block`, `pn-pen-rod`, the purchased music wire `sh-vn-music-wire` (`PenWire` configuration; McMaster 9666K142), `mg-output-fixture`, and the purchased Sharpie Fine Point marker `pn-vn-pen-marker`. Note: the original was lost; this follows the 2013 reconstruction. |
| 30 | The paper drive | `pd-platen`, `pd-feed-rack`, `pd-platen-guide`, `pd-platen-bottom-guide`, `pd-platen-clip`, transgear train, `pd-transgear-removable` sprocket configurations + roller chain, `pd-transgear-arm` hanger, `pd-latch-hook` (one-piece formed half-hard brass, screwed to the support bar) |
| 31 | Springs | 20 channel springs + the counter spring: winding your own, or specifying them for a spring house |
| 32 | Fasteners and small parts | The screw families, period-appropriate heads, and what to substitute |

## Part V: Assembly, calibration, operation

| # | chapter | contains |
|---|---|---|
| 33 | Assembly | Order of operations, what must be aligned before what, the load-bearing mates. Mirrors the CAD assembly order. |
| 34 | Alignment and calibration | Squaring the frame, phasing the twenty cams to a common datum, setting spring tension, zeroing the summing lever, setting the magnification. |
| 35 | Operating it | Setting the amplitude bars with the measuring stick, sine vs cosine setup via the alignment pinion, choosing translational gearing, reading the output. |
| 36 | When it doesn't work | Symptom, cause, and fix, written from the real calibration. |

## Appendices

| # | appendix | contains |
|---|---|---|
| A | Bill of materials | Every resolved part and quantity from `cad/out/ha-harmonic-analyzer-bom.csv`, generated by the top-level CAD assembly build. |
| B | Drawing index | Every drawing sheet, cross-referenced to its chapter. Generated from the CAD build. |
| C | Gear tables | Tooth counts, DP, PA, pitch/outside diameters, centre distances, cutter numbers, dividing-head plates and hole counts for every gear in the machine. |
| D | Fits and tolerances | Every fit in the machine with the shop check that verifies it. From `cad/docs/tolerance-gdt-assessment.md`. |
| E | Suppliers and sources | Stock, tooling, springs, chain. |
| F | The mathematics | The full Fourier treatment for readers who want it, kept out of the build chapters deliberately. |
| G | Further reading | Michelson & Stratton 1898; Hammack, Kranz & Carpenter 2014; the engineerguy series; the machining literature. |

## Decided

- **Drawing sheets ship both ways.** Owner ruling 2026-11-20 (Pedro,
  [#470](https://github.com/pedropaulovc/harmonic-analyzer/issues/470)):
  reduced drawings inline in the book, plus the full-size sheets as a free PDF
  pack. It stands subject to a bench legibility test: the owner works from one
  dense sheet printed at the book's trim size (US letter, `papersize` in
  `_quarto.yml`). Until that test passes, the inline drawings are not settled.

## Open questions

- **Page count and format:** drives every print quote in
  [`../kickstarter/rewards/tiers.md`](../kickstarter/rewards/tiers.md). Blocked
  until the two sample chapters in
  [#468](https://github.com/pedropaulovc/harmonic-analyzer/issues/468) are `drafted`
  at real length.
- **How much Fourier maths belongs in Part I** vs Appendix F. Current split:
  Part I gives only what changes a build decision.
- **Chapter 22 ordering:** the cone gears are the hardest part and also the
  most motivating. Early (readers quit) or late (readers are ready)? Currently
  late, gated by Part III.
