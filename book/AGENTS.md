# AGENTS.md: book/

Quarto book source (prose and figures; no CAD, no COM).
The `/developing-solidworks` skill is not required for writing or figures in
`book/`; it applies to `cad/`. Load it if a task sends you into `cad/scripts/`
to change geometry.

## Non-negotiables

1. **Never invent a machining process.** Every setup, feed, speed, tool and
   depth of cut in this book comes from an actual operation recorded in
   `logbook/entries/`, or from a cited reference (`references/machinerys-handbook/`,
   `references/gears-and-gear-cutting/`,
   `references/machining-for-hobbyists-getting-started/`). If neither exists,
   write `TODO(cut it first)` instead of filling the gap with a plausible guess.
   A wrong feed rate in a machining book breaks tools and hurts people.
2. **Read every dimension from the model.** Never quote a dimension from memory.
   The source of truth is `cad/config/` and `cad/scripts/build_*.py`. Quote the
   number and name where it came from. `cad/config/dimensions.yaml` carries
   provenance and a confidence level per dimension; carry the caveat through
   when confidence is low.
3. **Every figure is generated or tracked, never pasted.** CAD figures come
   from `cad/out/` via `scripts/collect_figures.py`; hand-drawn diagrams live in
   `figures/hand/` and are tracked. Nothing from the 2014 Hammack/Kranz/
   Carpenter book goes in this commercial product (see
   `kickstarter/campaign/risks.md`).
4. **Chapter status is honest.** The `status:` field in each chapter's
   frontmatter progresses through `stub` -> `drafted` (written from CAD, not
   yet cut) -> `verified` (the part has been made following exactly this text).
   Never promote a chapter's status because it reads well.
5. **Units: decimal inches primary.** Fabricated parts are drawn in decimal
   inches (issue #290); only metric-only purchased lines keep millimetre
   sheets. The build scripts still hold their constants in millimetres, so
   quote the inch value the drawing prints. The original machine is a mix (the
   fastener policy is US customary, see
   `memory/fastener-policy-us-customary.md`, and drill/tap sizes are imperial).
   Give inches first with the metric equivalent in parentheses where a reader
   will buy a metric tool: `Ø.375 in (9.525 mm)`.
6. **Write specific safety warnings.** Where an operation can grab, throw or
   cut, name the exact hazard ("the 0.4 mm slitting saw will grab if the feed
   stalls") instead of writing a generic caution.

## Voice

Write machinist-to-machinist, in second person, using imperative verbs for
operations. Keep sentences short, prefer numbers over adjectives, and state
what can go wrong before the step that causes it. Match the tone of *Gears and
Gear Cutting* and *Home Shop Machinist* serials instead of a textbook.

## Adding a chapter

1. Copy `_templates/part-chapter.qmd` (a part) or `_templates/operation.qmd`
   (a skill/operation).
2. Add it to `_quarto.yml` in reading order; `_quarto.yml` controls chapter
   order, while filenames alone do not.
3. Add a row to `outline.md`.
4. Cross-reference with Quarto refs (`@sec-cone-gears`, `@fig-cone-tip`), never
   with page numbers.

## Rendering

`quarto render book`. If it fails on LaTeX, `quarto install tinytex` first.
Don't commit `_book/`, `.quarto/` or `figures/generated/`; all three are
gitignored.
