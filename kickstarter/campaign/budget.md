# Funding goal

> Every figure is `TBD` until sourced. Fill a row only with a real quote, a
> real invoice, or a linked supplier price, and name the source in the row.

## The rule

Set the goal at the minimum required to produce the book. Kickstarter is
all-or-nothing: a goal 30 % too high returns every pledge. Stretch goals capture
the upside; the base goal only has to cover the things without which there is no
book.

## Base goal (must-fund line items)

| item | why it's load-bearing | cost | source |
|---|---|---|---|
| Stock: brass bar (gears, bushings, platen) | 40 gears + 38 bushings | TBD | — |
| Stock: steel bar and plate (shafts, rocker arms, frame) | 20 rocker arms, long slender shafts | TBD | — |
| Cast iron / castings or fabrication for the 3 cast parts | summing lever, rocker-arm support, connecting rods | TBD | `cad/docs/machining-dfm.md` |
| Gear cutters: stock 48DP, 32DP and 24DP 20° involute cutters, plus blank and tool steel for one self-made six-tooth cutter | stock cutters cover every gear except the six-tooth cone | TBD | `cad/docs/machining-dfm.md` |
| Dividing head | required for the 40 indexed gears; delivered, installed and usable | acquired; cost TBD | [#465](https://github.com/pedropaulovc/harmonic-analyzer/issues/465) |
| Dividing-head tailstock | supports long indexed work; acquisition state unverified | TBD | — |
| Measuring: micrometers, bore gauges, indicators, gauge blocks | the book's tolerances are meaningless without inspection | TBD | `cad/docs/tolerance-gdt-assessment.md` |
| Springs (20 + 1 counter spring), wound to spec | not off-the-shelf | TBD | — |
| Editing + proofreading | a self-edited technical book reads like one | TBD | — |
| Book design and layout | | TBD | — |
| Photography (lighting, macro lens or rental) | every operation needs a photograph | TBD | — |
| ISBN(s) | one per format | TBD | — |
| Kickstarter + processing fees (~8-10 % of raise) | | derived | — |
| Print run / POD setup | | TBD | `../rewards/fulfilment.md` |
| Shipping and packaging | | TBD | `../rewards/fulfilment.md` |
| Tax on the funded amount | the raise is taxable income | derived | — |
| Contingency (+20 %) | first-article parts get scrapped; that is the method | derived | — |

**Already owned (exclude from the goal)** and say so on the page: mill, lathe,
SolidWorks seat, the CAD work to date, and the reference library.

## Candidate stretch goals

| multiple | goal | cost driver |
|---|---|---|
| 1.25× | Full-colour print interior | print unit cost |
| 1.5× | Professional video series documenting the build | edit time |
| 1.75× | Second machine built by an independent machinist for build validation (independent proof the book works) | their time + stock |
| 2× | Translated edition (pt-BR) | translation |
| 2.5× | Interactive simulator gets full motion + a settable amplitude-bar UI | dev time |

An independent build at 1.75× is a direct test of whether the instructions are
complete and is easy for backers to evaluate.

## Sanity checks before publishing a goal

- [ ] Does the base goal survive 10 % fees + 6 % dropped pledges + tax?
- [ ] If exactly 100 backers fund at the median tier, does it clear the goal?
- [ ] Is there any line item whose absence stops the book? If so it belongs in
      the base, not a stretch goal.
- [ ] Is any physical reward's fulfilment cost larger than its tier price?
