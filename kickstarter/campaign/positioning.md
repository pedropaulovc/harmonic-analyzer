# Positioning

## The one-liner

> **A 19th-century mechanical computer, reverse-engineered into a shop manual.**
> Michelson's harmonic analyzer adds twenty sine waves with gears and springs.
> The machine is well explained, yet nobody has published how to build one. This
> book covers every part, setup, and cut, and the finished machine goes to a
> university maths museum.

## The audience, in priority order

1. **Hobby machinists with a lathe and a mill** who want a hard, finite build.
   They buy books like *Gears and Gear Cutting* and read Machinery's Handbook
   for fun. They are the paying core.
2. **The engineerguy audience.** Bill Hammack's four-video series on this
   machine has millions of views, with no follow-on build resource for viewers
   who want to make one.
3. **Mathematicians, physicists and educators** who want a Fourier machine on a
   department bench. They may not machine it themselves, yet they buy the book
   and share it.
4. **People who like the object.** Coffee-table interest; they fund at the low
   tiers and drive the algorithm.

## Why this project and not another

- **The mechanism is well explained, with no build instructions.** Do not claim
  the machine is undocumented; that is false and unfair to the authors of the
  2014 book and video series, which explain how it works clearly. They provide a
  *visual tour* with photographs and scattered dimensions, and no drawings,
  tolerances, or shop process. This project supplies the manufacturing
  documentation.
- **The finished machine has a confirmed public destination.** It goes to
  [Matemateca](https://matemateca.ime.usp.br/index_ingles.html), the mathematics
  outreach collection at IME-USP, for use with middle and high school students.
  The professor who runs the collection is on board, and I do not keep the
  machine. Lead the campaign page with this, backed by three checkable points:
  1. It fills a gap in their collection. They already have a harmonograph,
     Chladni plates, a harmonic-series piece, a sampling piece, gears, an adding
     machine and a slide rule, with nothing that decomposes a curve into its
     frequencies mechanically.
  2. Their donations page notes that complex pieces are hard to produce because
     few people can turn theory into working hardware. An analyzer with
     [149 registered part families](../../cad/docs/subsystem-identities.md) sits
     at the far end of that scale.
  3. Machinists fund the book while schoolchildren use the finished machine.

  **Before their name goes on a public commercial page, get written
  confirmation.** An enthusiastic email from a professor is not an institution
  agreeing to appear in a crowdfunding campaign. See [`risks.md`](risks.md).
- **The CAD work is already done and public.** A complete parametric CAD model
  with [149 registered part families](../../cad/docs/subsystem-identities.md),
  verified assemblies, and a photo-comparison gallery scoring it against the
  surviving machine lets backers inspect the design before pledging.
- **It is a sequenced skills ladder.** Facing a bar, turning bushings to a
  length tolerance, boring, and indexed gear cutting with stock form cutters
  plus one self-made cutter build machining skill step by step.
- **The failure mode is honest.** Even if the pen never draws a clean square
  wave, the machining chapters stand alone and the debugging record is still
  useful.

## What we are not selling

- No kit, no machined parts, and no finished analyzer (see
  [`../rewards/tiers.md`](../rewards/tiers.md)).
- No CNC demo. The milled parts run as CNC programs on a converted bench
  mill because makerspace mill time is the scarce resource; turned parts stay on
  a manual lathe, and the machine keeps the original's accuracy.
- No reprint of the 2014 book, and no affiliation with it.

## Competitive / adjacent shelf

| work | what it gives | what it doesn't |
|---|---|---|
| Hammack, Kranz & Carpenter, *Albert Michelson's Harmonic Analyzer* (2014) | The visual and conceptual tour | No dimensions, no drawings, no process |
| engineerguy video series (4 parts + bonuses) | How the machine works, on video | Nothing to build from |
| Michelson & Stratton, *A New Harmonic Analyzer* (1898) | The primary source, 80-element variant | 13 pages, no shop detail |
| Gingery, *Build Your Own Metal Working Shop From Scrap* | Sequenced shop instruction that assumes no prior experience | Different machine, different era |
| Model-engineering serials (*Model Engineer*, *Home Shop Machinist*) | The tone and pacing to imitate | Serialized, not a single project |

The visual tour, primary paper, and general machining literature already exist;
what is missing is step-by-step build documentation for parts like the six-tooth
gear with 0.64 mm of metal under its teeth.

## Proof points to lead with (all verifiable today)

- [149 registered part families and 8 assembly identities](../../cad/docs/subsystem-identities.md).
  These are registry counts; obtain current task and drawing counts from
  `uv run python -m doit list --all` instead of treating them as the same
  inventory.
- Every dimension traced to a source (book page, photograph, or derivation) with
  a confidence level in `cad/config/dimensions.yaml`.
- Assemblies gated on degrees of freedom, interference and mass properties on
  every build; a kinematic model you can drag by the crank.
- A per-part manufacturability pass that already names the three parts carrying
  the risk: the six-tooth cone gear, the summing lever's knife edge, and the
  0.79 mm cone-gear shaft journal.

## Tone

Machinist-to-machinist. Specific numbers over adjectives. Show the 0.64 mm web
and say "this is the part that will beat you", not "an exciting challenge
awaits". Admit what isn't solved.
