# Hand-made figures

Tracked figures that are **not** generated from the CAD build: signal-path
diagrams, setup sketches, exploded views drawn by hand, scanned notes.

Everything in `../generated/` is copied out of `cad/out/` by
[`../../scripts/collect_figures.py`](../../scripts/collect_figures.py) and is
gitignored. Everything here is committed.

## Rules

- **Original work only.** Nothing traced from or scanned out of the 2014
  Hammack/Kranz/Carpenter book, because this is a commercial product. See
  `kickstarter/campaign/risks.md`.
- Prefer vector (SVG/PDF) for diagrams so they survive print scaling.
- Name a figure after what it shows instead of its chapter number, because
  chapters get renumbered.
- Keep the source file (`.svg`, `.drawio`) alongside the exported image.
