# Operating the analyzer: what the trace is, and what the operator does with it

This is the operator's view of the machine: the two modes, what each produces, and
why the analysis mode ends with pencil-and-paper arithmetic instead of a number
read straight off the pen. That arithmetic is easy to miss (the
2014 book and the video series present the traces, and the 1898 paper states the
procedure in one sentence), yet most of the machine's accuracy lives in that step.
The release ships the step-by-step form of it as `READOUT.md` (generated
by `error_budget.py --procedure`) with this page beside it under `docs/`; this document
is the *why* behind that file, and `READOUT.md` points back here.

**None of this is new.** Every step below is Michelson's own practice, cited to the
1898 paper or the 2014 book where it appears. What the error budget adds is the
*size* of each step's effect, so the operator knows which ones matter and why the
drawings carry the tolerances they do.

## Two modes, one mechanism

The mechanism is fixed: 20 gears turn 20 eccentric cams; each cam rocks an arm; a
bar set at station $d_i$ along that arm scales the motion; 20 springs sum the
motions on a lever; a magnifier draws the sum with a pen. The 80-turn crank makes
gear $i$ turn $i/80$ of a revolution per crank turn, so at crank angle $\theta$ the
pen draws

$$
y(\theta) \propto \sum_{i=1}^{20} x_i \cos(i\theta),
$$

with $x_i$ proportional to the station of bar $i$. Which *question* the trace answers
depends only on what the operator put on the bars (book p. 8, "Fourier Analysis";
1898 pp. 9-10).

```mermaid
flowchart LR
    subgraph synthesis["SYNTHESIS — the trace is the answer"]
        a1["set bars to the<br/>Fourier coefficients a_i"] --> a2["crank"] --> a3(["pen draws f(θ) = Σ a_i cos(iθ)"])
    end
    subgraph analysis["ANALYSIS — the trace is an intermediate"]
        b1["set bars to 20 samples<br/>f(x_i) of the function"] --> b2["crank; stop every 2 turns<br/>with the arm straight down"] --> b3["read the pen height r_k<br/>at θ_k = kπ/20, k = 0…20"] --> b4["normalise + correct<br/>(READOUT.md)"] --> b5(["21 coefficients a_k"])
    end
```

### Synthesis: the plot is the product

Set the bars to the coefficients, crank, keep the paper. Nothing is read
numerically, so nothing is normalised or corrected. The machine's own distortions
(next section) are in the ink, and at pen scale they are a few tenths of a
millimetre on a 25 mm half-stroke, which is invisible. Every trace in the book's "Output
from the machine" section (pp. 75-89) and in the 1898 paper's Figures 2-10 was made
this way, and none of them was post-processed.

### Analysis: the pen draws a *curve of coefficients*, and the operator reads it

Michelson's description of the analysis mode (1898, p. 10, with the machine's
$m = 80$ elements):

> "the lower ends of the vertical rods $R$ are moved along the levers $B$ to
> distances proportional to the ordinates of the curve $y = f(n\alpha)$. The curve
> thus obtained for $a_k$ is a *continuous* function of $k$ … To obtain the values
> corresponding to the coefficients of the Fourier series, the angle $\theta = \pi$,
> or the corresponding distance on the curve, is divided into $m$ equal parts. The
> required coefficients are then **proportional to the ordinates erected at these
> divisions**."

Three things follow directly, and all three are in the book too (p. 99, "Math
Overview: Analysis"; p. 8):

1. **The output is a curve, not a number.** Coefficient $k$ is the *height of the
   trace* at crank position $\theta_k = k\pi/20$ (on this 20-element machine, every
   two full turns of the crank; book p. 8: "read every two full cranks to yield the
   approximate value of $a_n$"). So the operator reads 21 heights off the ruled paper,
   in millimetres.
2. **Those heights are only *proportional* to the coefficients.** The constant of
   proportionality is the pen scale (the magnifier setting times the spring/lever
   ratio), and it is not known in advance. Book p. 99: "We can ignore the leading
   factor of $2\Delta/\pi$ because we are concerned only with relative values of
   $a_n$. On the machine, these values can be scaled by adjusting the magnifying
   lever." Michelson resolved the scale the same way in every published table: the
   $k = 0$ reading is set to 100 and everything else is expressed relative to it
   (1898 pp. 10-11, the `obs.` columns of Figures 11 and 12 all start `100·0`; the
   error statements are "of the value of the greatest term"). **That division by the
   $k = 0$ reading is the normalisation.** It is not an extra step this project
   introduced; it is how the 1898 numbers were produced.
3. **The stick that sets the bars is itself a calibration.** The 1898 machine's
   gauge (book p. 34) is "marked 0 to 10 … not inches, nor centimeters" and "hand
   stamped … unevenly spaced — the distance between 0.4 and 0.5 is smaller than the
   distance between 0.5 and 0.6". A bar's contribution is not exactly linear in its
   station (the rocker pin rides an arc, the bar's foot rides another), and
   Michelson's answer was to stamp the stick where the machine actually reads each
   ordinate. This reconstruction keeps the stick linear (14.20 mm per division, so it
   can be inspected against a rule) and moves the same correction into a table. It
   sets a bar Michelson's way (MHA-MS-00 steps 11-13A: the stop on the rocker arm's
   outer tip, the bar slid out to the stick's 10 end), so the stick's zero lies about
   2.7 mm from the pivot; the table's stick-reading column carries that offset and
   zero is the stop on the 0.2 tick (#2434).

So the analysis mode has always been: set, crank, **read, normalise**. The
reconstruction adds two small **corrections** after the normalisation, both of which
Michelson's 0.7 % error *contains* and both of which are deterministic properties
of the design, not of any one machine.

## What the operator must do, and why each step exists

Full procedure with the numbers: `READOUT.md` in the release bundle (or
`uv run python cad/scripts/error_budget.py --procedure <path>`). In summary:

| step | what | why | provenance |
|---|---|---|---|
| 0 | **choose the ordinate scale** from the current release's `READOUT.md`: its capacity uses the conservative **component operating minimum**, not nominal model travel or extra travel admitted by as-made inspection. Keep $P(f)=\sum_i t_i(1+\kappa_i)$ no greater than the generated capacity rounded **down** to two decimals, with each $t_i$ read at the scaled station before division by $f$. Solve a broader input's scale from the table, not by proportion (idle bars retain a fixed read ordinate), then use the clamp-station table to fill the stroke, **no farther than the built 165 mm**. A sparse input may need scaling up within capacity and bar travel; otherwise reading errors grow by $25/r_0$. | the full one-sided clamp envelope must remain on cylindrical plain stock, clear of runout/thread, bracket and the free hemisphere. The conservative minimum pose is natively CAD-gated in `verify:kinematics` for solid interference clearance and full bidirectional ±25 mm stroke articulation (`min-pose:mg-magnifier:*`, #748), alongside static rest clearance (`verify:soundness`) and the one-way 0..1° live-chain sweep (`chain:mg-magnifier:*`) at the built pose; check the as-made sliding bore and fit-up as described below. | book p. 99 ("scaled by adjusting the magnifying lever"); `error_budget.py` derives capacity from `operating_clamp_radius_band()`, not historical collar dimensions; [#748](https://github.com/pedropaulovc/harmonic-analyzer/issues/748) |
| 1 | set bar $i$ to the linear station $f\,x_i \cdot 88$ mm; **record the ordinate it reads** from the station table, divided by $f$ so steps 3-4 use the function's own units | a bar at zero still moves (≈ 0.028 of full scale: the null lies behind the pivot); the ordinate-per-mm slope changes by +4.1 % across the range | Michelson's unevenly-stamped stick (book p. 34); here a linear stick + table |
| 2 | crank in one direction; read the pen height $r_k$ (mm) off the trace's own mean line at $\theta_k$, i.e. after $2k$ turns with the crank arm pointing straight down (the saved pose), judged by eye; a digital angle gauge on the arm may be used if needed (owner ruling 2026-11-20, #2385) | the coefficients are the ordinates at those divisions | 1898 p. 10; book p. 8 |
| 3 | **normalise**: $s = r_0 / (S + C_2)$ with $S = \sum x^{read}_i$, $C_2 = \sum x^{read}_i \kappa_i$; then $O'_k = r_k / s$ | the pen scale is unknown; the $k = 0$ reading is the greatest term and fixes it | 1898 pp. 10-11 (`obs.` $n = 0$ ≡ 100); book p. 99 |
| 4a | subtract $\sum_i x^{read}_i \kappa_i \cos(2i\theta_k)$, $\kappa_i$ from the table | a slider-crank is not a cosine: the rod adds a 2nd harmonic of $e/4L$ ≈ 1.4 % per channel, which aliases onto every readout point | design property of the eccentric-and-rod drive; not in the paper, *inside* its 0.7 % |
| 4b | subtract $\sum_i (x^{read}_i - x^{set}_i)\cos(i\theta_k)$ | the read-vs-set difference of step 1 is a known vector ($20\ell$ at $k = 0$, $-\ell$ at odd $k$ for a common lift $\ell$) | the same fact Michelson's stick absorbed |
| 5 | report $e_k = (O_k - C_k)/\max|C|$ with $C_k$ from the same 20-sample rule | so quadrature error is never charged to the hardware | 1898 p. 11 ("of the value of the greatest term"); [`michelson-1898-trial-accuracy.md`](./michelson-1898-trial-accuracy.md) |

### Model travel, published capacity and as-made fit-up

`mg_magnifying_lever_geom.operating_clamp_radius_band()` is the source for the
current **83.920 / 165.0 / 193.115 mm** minimum / built / maximum distances from
the knife axis to the clamp's bottom-rod/tap axis. The built pose and actual
part geometry have not moved. The component upper bound is not the setup
limit: `READOUT.md` still caps this procedure at the built 165 mm station.

The full **17 mm one-sided calculated body bound** starts at the actual tap
axis inside the finished block; do not assume a centred ±8.5 mm envelope.
This comes from ordinary HEX size and default drawn angles over the full
height, not a separate printed receiving limit or unconstrained supplied stock.
The fitted **tip projection**, not the free tip's nominal coordinate, locates
the rod in the bracket. Let $C=55$ mm be knife-to-neck-centre distance,
$N=12.5\pm0.8$ neck thickness, $P=1.25\pm0.51$ installed projection,
$L=167.5\pm0.8$ rod length and $T=18.00\pm0.51$ thread length. In the
knife frame the free tip is $K=C-N/2-P+L$. The conservative near stop is
$\max(C-N_{\min}/2-P_{\min}+T_{\max},\,C+N_{\max}/2)+17=83.920$ mm.
Rod length cancels at that end. At the free end the entire bore must remain
on cylindrical plain stock beyond the hemisphere, so
$K_{\min}-D_{\max}/2-17=193.115$ mm. The shortest rod, thickest neck and
greatest projection act together at this upper bound. These are component
interval bounds, **not a native all-machine clearance or articulation proof**.

Before setting the clamp on hardware, verify the **as-made sliding bore clearance**
against the drawing's fit requirement. With the clamp loose, inspect both bore ends:
the entire bore must clear the actual thread and runout, the bracket near face,
and the free hemisphere. Check that the actual tap axis and block faces leave
the required directional envelope inside finished stock. Secure the clamp and
verify that it does not bind or enter runout. Then check the complete assembly
through the required stroke in both directions, including clamp, bottom rod,
threaded bracket and wire clearance. The conservative minimum pose is natively
CAD-gated in `verify:kinematics` for solid interference clearance and full
bidirectional ±25 mm stroke articulation (`min-pose:mg-magnifier:*`, #748),
while the as-built pose carries static rest interference checks in
`verify:soundness` plus the one-way 0..1° WIRE-1 live-chain sweep
(`chain:mg-magnifier:*`); the bench check confirms the actual machined parts
match.

The nominal `clamp_radius_band(block_depth)` helper is for model visualization
and export, not published capacity. Inspection of a particular assembly may
admit more travel than the conservative bounds, but **do not advertise that
extra travel as capacity** or substitute it for the generated operating table.


Use the operating-band setup below; the procedure's built-station cap is
stricter than the component's maximum available travel.

| Setting | Knife axis to clamp/bottom-rod axis | Use |
|---|---:|---|
| Conservative component minimum | 83.920 mm | Entire clamp clears thread runout and the bracket. |
| Built station / procedure maximum | 165.0 mm | Current readout setup cap; nominal CAD pose is unchanged. |
| Conservative component maximum | 193.115 mm | Entire bore remains on plain stock before the free hemisphere; not extra advertised readout capacity. |

The generated report's `nominal_design_errors` gives the value of each
correction step for perfect parts at this operating-band setup. Use that
current report and its generated `READOUT.md` instead of a copied numerical
error table that can outlive the component interval or output-chain model.

The CAD's cam lobes stand vertical at crank home: each is cut half a tooth
pitch clockwise of a crest, so the drive train's tooth-in-gap lock turns it up
([#749](https://github.com/pedropaulovc/harmonic-analyzer/issues/749)). A phase
common to all 20 lobes adds a sine-transform residual no step here can remove;
the report scores the cam fixture's common phase that way, beside the CAD's.

Compare those residuals with the current report's combined part and
station-setting scatter (`monte_carlo.combined`), not a copied result from a
different clamp range. The corrections are where the accuracy lives; drawings
and setup are where the scatter lives. `READOUT.md` ships beside the drawings
as a manufacturing output, not as a footnote.

## Is the machine "biased", then?

Only in the sense that any analogue integrator is: it computes $\sum x_i u_i(\theta)$
for the $u_i$ its mechanism actually produces, and $u_i$ is a cosine to about 1.4 %.
Michelson knew this and stated the achieved accuracy honestly (0.65-0.7 %, "where an
error of one or two per cent is unimportant", 1898 p. 13). The corrections recover
most of that 1.4 % because it is *deterministic* (the same on every channel of every
unit built to these drawings), so it can be tabulated once. A part-tolerance error is
random per channel and cannot be tabulated; that is the line between what the
procedure removes and what the drawings must hold.

Two design changes would remove the need for 4a and 4b at the source, and both are
rejected for the same reason:

- a **longer connecting rod** shrinks the 2nd harmonic in proportion to $e/L$, but the
  photographed rod is 163 mm and the reconstruction is photo-faithful;
- a **non-linearly engraved stick** (Michelson's actual solution) absorbs the
  read-vs-set vector, but a non-linear scale cannot be inspected against a rule,
  which is why the table ships in `READOUT.md` beside the stick drawing instead.

The normalisation (step 3) can never be removed: it is the price of an adjustable
magnifier, and the reason the trace can span the paper for any input. What *can*
change is how much the operator has to give up to fit the pen: published
capacity keeps the complete directional clamp envelope on cylindrical plain
body, clear of thread runout and the free hemisphere. A broad function needs
the reduced scale solved in the current `READOUT.md`; fixed errors grow by the
inverse scale. Use the current report to rank those terms. The conservative
minimum pose is natively CAD-gated in `verify:kinematics` for solid clearance
and full bidirectional ±25 mm stroke articulation (`min-pose:mg-magnifier:*`,
#748), alongside static rest clearance (`verify:soundness`) and the one-way
0..1° live-chain sweep (`chain:mg-magnifier:*`) at the as-built pose.

## For the impatient builder

You do not have to do the arithmetic by hand. The 1898 operator used a slide rule; a
spreadsheet does it in one column: 21 readings in, the 23-row table from `READOUT.md`,
two sums, done. The web simulator (`web/`) is the natural place to do it live: set the
bars, and it can read the coefficients for you.

## Where this connects

- [`tolerance-policy.md`](./tolerance-policy.md): how the procedure's residual and
  the part tolerances share the 0.7 % benchmark; the sensitivity of every critical
  feature.
- [`michelson-1898-trial-accuracy.md`](./michelson-1898-trial-accuracy.md): what the
  1898 trials measured and what they do and do not authorise.
- `cad/scripts/error_budget.py`: the model (`NominalTrial.readout` is steps 2-4 in
  code; `calibration_table` is the station table; `readout_procedure` renders
  `READOUT.md`).
- `cad/config/error_budget.yaml`: the allowances.
- Primary sources: A. A. Michelson and S. W. Stratton, "A New Harmonic Analyzer",
  *Am. J. Sci.* 4th ser. vol. V (Jan 1898) pp. 1-13, journal pp. 9-13
  ([`references/…/28_Michelsons_1898_Paper.pdf`](../../references/albert-michelsons-harmonic-analyzer/28_Michelsons_1898_Paper.pdf));
  B. Hammack, S. Kranz, B. Carpenter, *Albert Michelson's Harmonic Analyzer* (2014),
  pp. 8 ("Fourier Analysis"), 34 ("Measuring Stick"), 98-99 ("Math Overview").
  The book is non-commercial-use only; nothing from it goes into the commercial
  product (see `kickstarter/campaign/risks.md`).
