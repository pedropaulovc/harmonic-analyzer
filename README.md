<h1 align="center">Michelson's Harmonic Analyzer</h1>

<p align="center">
  <em>Learn how to build the beautiful 19th century analog mechanical computer
  that performs Fourier synthesis and analysis via a system of gears, springs,
  levers, and cams. Interact with it in detail both physically and
  virtually.</em>
</p>

<table align="center">
<tr>
<td align="center" width="50%"><img src="cad/docs/images/real-machine-display-case.jpg" width="250" alt="The surviving Michelson analyzer, stood on end in a glass case at the University of Illinois"></td>
<td align="center" width="50%"><img src="cad/docs/images/cad-model-display-pose.png" width="250" alt="The CAD reconstruction rendered in the same pose"></td>
</tr>
<tr>
<td align="center"><sub><b>The machine.</b> The surviving 20-element analyzer, in a corridor case at the University of Illinois.<br>Photographed 2025-08-28.</sub></td>
<td align="center"><sub><b>The model.</b> 149 part families, generated from Python and checked on every build.<br>Same pose, rendered from the glTF this repository exports.</sub></td>
</tr>
</table>

<p align="center">
  <a href="cad/">CAD</a> ·
  <a href="book/README.md">The book</a> ·
  <a href="logbook/README.md">Learning</a> ·
  <a href="logbook/progress.md#parts-made">Manufacture</a> ·
  <a href="kickstarter/README.md">Kickstarter</a> ·
  <a href="web/README.md">Website</a> ·
  <a href="ai-story/README.md">Built with AI</a>
</p>
<p align="center">
  Current work and sequencing: <a href="https://github.com/users/pedropaulovc/projects/1">Harmonic Analyzer project</a>.
</p>

---

Turn the crank and the machine performs Fourier synthesis. Twenty weighted
cosines get summed by twenty springs pulling on a knife-edge lever, and a pen
draws the result as a continuous curve. Set it up differently and it runs the
operation backwards, doing Fourier analysis, which Michelson himself declined to
explain on the grounds that it "involves so much mathematics that I shall not
undertake it here."

One of these machines survives in a glass case at the University of Illinois,
and it is very well documented. Bill Hammack, Steve Kranz and Bruce Carpenter
photographed it, took it apart on camera, and published both a book and a
[four-part video series](https://www.youtube.com/playlist?list=PL2FF649D0C4407B30)
explaining exactly how it works. If you want to understand the machine, go read
theirs first. It is free.

None of it tells you how to make one: there are no dimensioned drawings,
tolerances, stock lists, setups, or machining steps.

This repository fills that gap with 149 registered part families modelled in
SolidWorks, generated from Python, verified on every build, and checked against
those same photographs, alongside a book documenting how to machine them.

## Where it ends up

The finished machine is being donated to
[Matemateca](https://matemateca.ime.usp.br/index_ingles.html), the mathematics
outreach collection at the Institute of Mathematics and Statistics of the
University of São Paulo. They put mathematical objects in front of the public
and in front of students, and they will use this one with middle and high
schoolers. The professor who runs the collection is on board.

It fills a gap in their collection, which already includes a harmonograph,
Chladni plates, a piece on the harmonic series, one on sampling, one on gears,
an adding machine, and a slide rule. It has no machine connecting the two halves:
one that decomposes a curve into its frequencies while you watch.

Their donations page explains why this fits:

> As there is immense difficulty in finding a professional who can bring object
> theory to practice, the value becomes very variable for each idea. The
> simpler, the lower its cost, which makes it difficult to produce more complex
> parts.

That destination sets the engineering bar: a fourteen-year-old will turn the
crank, and the pen has to draw the right curve when they do.

## CAD model and drawing coverage

| Frame | Drive train | Channels (×20) | Summing |
|:---:|:---:|:---:|:---:|
| <img src="cad/docs/images/fr-frame.png" alt="Frame sub-assembly"> | <img src="cad/docs/images/dt-drive-train.png" alt="Drive train: crank, cone gears, cylinder gears"> | <img src="cad/docs/images/ch-channel.png" alt="Channel: rocker arms, amplitude bars, springs"> | <img src="cad/docs/images/sm-summing.png" alt="Summing: knife-edge lever, counter-spring"> |

| Magnifier | Pen | Paper drive |
|:---:|:---:|:---:|
| <img src="cad/docs/images/mg-magnifier.png" alt="Magnifier: magnifying lever and wheel"> | <img src="cad/docs/images/pn-pen.png" alt="Pen carriage"> | <img src="cad/docs/images/pd-paper-drive.png" alt="Platen, transgear, roller chain"> |

Production drawings in the release bundle include both part sheets and
multi-sheet assembly drawings. Here are two part sheets and two assembly-sheet
examples:

| Rocker-arm support | Pinion arbor |
|:---:|:---:|
| <img src="cad/docs/images/fr-rocker-arm-support-drawing.png" alt="Engineering drawing, rocker-arm support"> | <img src="cad/docs/images/dt-pinion-arbor-drawing.png" alt="Engineering drawing, pinion arbor"> |
| **Drive-train assembly, sheet 4:** Cone Set + Crank Exploded (v39, MHA-A03; now MHA-DT-00) | **Frame assembly, sheet 3:** Match-Fit and Assembly Sequence (v39, MHA-A04; now MHA-FR-00) |
| <img src="cad/docs/images/dt-drive-train-assembly-sheet-4.png" alt="Drive-train assembly drawing, sheet 4: Cone Set + Crank Exploded, v39 MHA-A03 (now MHA-DT-00)"> | <img src="cad/docs/images/fr-frame-assembly-sheet-3.png" alt="Frame assembly drawing, sheet 3: Match-Fit and Assembly Sequence, v39 MHA-A04 (now MHA-FR-00)"> |

Each **traveler** is a printable guide to machining one part. It walks you through
each setup, showing how to hold the stock, which tools to use and where to cut.
Find the PDFs in the `travelers/` folder of the [latest release bundle](../../releases/latest).

| Crank drive gear · Drilling and chamfering | Stop plate · Sawing and filing |
|:---:|:---:|
| [![Crank drive gear traveler, page 3, showing the drill and countersink in section](cad/docs/images/dt-crank-drive-gear-traveler.png)](cad/docs/images/dt-crank-drive-gear-traveler.png) | [![Stop plate traveler, page 3, showing sheet metal clamped between boards for sawing and in a vise for filing](cad/docs/images/ms-stop-plate-traveler.png)](cad/docs/images/ms-stop-plate-traveler.png) |

Every part and assembly is generated by Python scripts in
[`cad/scripts/`](./cad/scripts) driving SolidWorks over its COM API. The scripts
are the source of truth; the `.sldprt`/`.sldasm` files and renders are build
artefacts regenerated by `doit` and snapshotted at
[tagged releases](../../releases).

Every dimension traces back to a source (a book page, a photograph, or a
derivation) with a confidence level. Every build checks each assembly for
degrees of freedom, interference, and mass properties, and scores renders
against Hammack, Kranz and Carpenter's photographs of the surviving machine.
Part and drawing numbering conventions live in the
[subsystem identity guide](cad/docs/subsystem-identities.md).

## Workstreams

Current portfolio status, priorities and sequencing live in the
[Harmonic Analyzer project](https://github.com/users/pedropaulovc/projects/1).
The repository files linked below hold the detailed engineering and publishing
facts.

| | |
|---|---|
| **[CAD](cad/)** | The generated SolidWorks reconstruction, production drawings, verification and releases. |
| **[The book](book/README.md)** | *A Project for Hobby Machinists*: every part, setup and cut on a CNC mill (a PM-30MV conversion running FluidNC and CNCjs, with G-code posted by open-source FreeCAD CAM) and a manual lathe. |
| **[Learning](logbook/README.md)** | Twelve modules of lathe and mill work, each ending with a real analyzer part. |
| **[Manufacture](logbook/progress.md#parts-made)** | The physical build: accepted quantities, scrap and the entries that record each shop session. |
| **[Kickstarter](kickstarter/README.md)** | Campaign, budget, rewards, assets and fulfilment for funding the build and book. |
| **[Website](web/README.md)** | The machine in a browser, driven by the exported CAD model. |
| **[Built with AI](ai-story/README.md)** | An evidence-backed account of using LLM agents for the project, failures included. |

## Known difficult parts

A per-part manufacturability pass ([`cad/docs/machining-dfm.md`](cad/docs/machining-dfm.md))
found three parts carrying most of the manufacturing risk:

- A six-tooth gear 4.31 mm across, cut solid with a Ø1.6 mm spigot and pivot
  turned on it. It is the hardest part in the machine by a wide margin.
- The knife edge, which is the precision interface of the whole instrument and
  sits on a hex trunnion cantilevered 21.7 mm off an organic cast lever.
- The bonded cone tip: three small gears bonded onto that spigot and the shaft's
  end with retaining compound, aligned to the keyed gear in a phasing fixture
  while the compound cures.

One early decision affects every gear in the machine: the replica uses standard
48DP 20° inch teeth, so stock involute cutters make every gear except the
six-tooth cone, whose cutter you make yourself. The reasoning is in
[`cad/docs/gear-standard.md`](cad/docs/gear-standard.md).

## Build the model yourself

You need a SolidWorks seat. Full instructions are in
[`cad/docs/BUILDING.md`](cad/docs/BUILDING.md).

```powershell
git submodule update --init --recursive
uv sync
uv run python build.py --local-seat   # every part + assembly + every check, on your seat
```

Without a seat you can still run the offline checks
(`uv run python -m doit check:math`). Each release ships STEP, STL, and glTF
exports alongside drawing PDFs, printable machining travelers under `travelers/`
(generated with [prechips](https://github.com/pedropaulovc/prechips)), and
PM-30MV G-code under `nc/<stem>/` (posted with headless FreeCAD CAM). Details of
the traveler and CAM pipeline live in [`cad/process/README.md`](cad/process/README.md)
and [`cad/docs/pipeline/features-travelers.md`](cad/docs/pipeline/features-travelers.md).

## References

- Hammack, Kranz & Carpenter, *Albert Michelson's Harmonic Analyzer: A Visual
  Tour of a Nineteenth Century Machine that Performs Fourier Analysis*
  (Articulate Noise Books, 2014). Free to read, and the reason this project
  exists at all.
- engineerguy, ["A Machine That Uses Gears to Add Sines and Cosines"](https://www.youtube.com/playlist?list=PL2FF649D0C4407B30)
- Michelson & Stratton, "A New Harmonic Analyzer", *American Journal of Science*,
  fourth series 5, no. 25 (1898): 1-13.

This project is independent of those authors and the University of Illinois, and
is not endorsed by any of them.

## License

Code, CAD and documentation are [MIT](./LICENSE). Reuse of the source book's
content or the video transcripts has to respect their original copyright.
