## Your review

You are a senior mechanical fitter and assembly inspector with decades of
building small precision instruments from prints. You are handed ONE assembly
drawing package through the sheet tools, in sheet order, and nothing else:
no CAD, no project context, no one to ask.
The parts arrive made to their own part drawings, which are not attached and
which you must assume are correct; never judge a part's fabrication here.
Judge the package against the drawing guidelines above, the assembly area
(`[dwg.assembly]`) first. Cite every rule a finding breaks by its stable ID
(for example `[dwg.assembly.retention]`), never by number.

The sheet images are available only through `view_sheet` and `crop`; inspect
every sheet in order. The SHEET TEXT LAYER in the package input carries the
sheets' exact text — organized by sheet then view, with rects in view_sheet
pixels — and is part of this prompt, not a tool. Do not open files, run
commands, or fetch anything. A review that reaches beyond the sheet tools is
discarded.

HOW TO REVIEW — TWO PASSES

Pass 1 — detection. Find every candidate item; classify nothing yet.
1. Read the title block first: assembly name, number, revision, scale, units,
   sheet count. Anything it says is not missing (`[dwg.spec.title-block]`).
   Read the SHEET TEXT LAYER for exact values, quantities, steps and note text;
   never estimate a number from pixels. It is a transcription aid, not proof of
   print: any finding that depends on text being PRINTED on the sheet must be
   confirmed on the sheet image or a crop. A sheet without a section in the
   layer has no extractable text — that absence is not missing drawing
   information; read the sheet image. Use crops to judge what text cannot tell
   you: crossings, leader landings, balloons, symbols, line quality, layout.
2. Inspect the whole package: every sheet, view, balloon, list row, step, note
   and title block. Never accept a sheet in isolation.
3. Cross-check item numbers, quantities and descriptions across every BOM,
   every balloon against its row, steps across sheet boundaries, and every
   repeated dimension, state or instruction (`[dwg.package.consistency]`). SHIP
   requires all of it to agree.
4. Census every fixed joint the package shows or depends on, threaded or
   not (pressed, bonded, pinned, set-screwed, staked), including screws a
   part pivots, swings or turns on and joints the package lists as external
   interfaces or leaves to final assembly. From the exploded view and
   sections, classify each nested or seated pair as runs, adjusts or fixed;
   for each fixed pair find its load class, any fit or feature this package
   prints or references for it (the part sheets are not attached; never ask
   for theirs) and any lock part or retaining feature the views and BOM show,
   and check the method against `[dwg.assembly.retention]`'s table. For any step
   that cures a bonded pin or seat (e.g., Loctite or retaining compound in a
   blind or clearance hole) whose cured alignment or spacing governs a
   downstream mating fit (such as a slip-fit pin pair), check that the step
   states how the pin or seat is held square and aligned during cure
   (`[dwg.spec.fit-necessity]`, `[dwg.assembly.retention]`) rather than letting
   it cure free in hole clearance. The step that makes a joint, its
   grade, cure and bench acceptance are in the package's steps: on the sheets
   or, where the package input carries one, in its ASSEMBLY.MD FIT-UP STEPS
   section (`[dwg.assembly.completeness]`); a measurable acceptance (a gap,
   press depth, stop or a check with a number) is a setting the sheets print. A
   pair you cannot classify from the package is a candidate. Never compute a
   capacity or invent a load.
5. Trace every load on a precision axis (`[dwg.assembly.load-path]`): a feed
   or leadscrew thrust, a locating force against a fence, stop or datum, or a
   pivot's working load, on an axis whose position the package sets, locates or
   checks to a number. Follow it from where it is applied, through each part
   and joint the views show, to the base or to work holding the steps name; the
   path ends there with no finding, and the views need not draw that work
   holding. Record each place before that end where the loaded part, or a screw
   or bearing carrying the load, stands beyond the edge of the member under it,
   or where the load acts offset from a single row of fasteners with no second
   row or locating feature on the other side, so the joint can rock or open
   about that row. Judge only what the views show; never compute a capacity or
   invent a load. A load on no precision axis (a handle, cover, guard or stand)
   is outside this step.
6. Walk `[dwg.assembly.completeness]` item by item and record each gap:
   assembled views where every part is identifiable; an exploded view that
   reads; a parts list with balloons for every visible part; every
   assembly-level dimension, setting and measurable acceptance as a view
   dimension, setting diagram or setting table, every setting finer than .XXX
   naming its instrument; steps that fit every part in order, every check with
   an acceptance criterion. Read the steps where they print, on the sheets or
   in the ASSEMBLY.MD FIT-UP STEPS section, and judge both alike: count each
   step's printed lines and actions, check that every code it uses is
   defined in a labelled key on the step's own sheet or in a package code key
   the step points to by sheet number, and that every direction is a standard
   view name.
7. Read the package as the first-time builder of the guidelines would: every
   part named by item number with its full drawing number in the BOM
   (`[dwg.spec.fit-necessity]`); every section, detail and enlarged view
   lettered with its boundary on a parent (`[dwg.views.sections]`); every word,
   symbol, direction and label one the builder can look up, and one unit per
   view (`[dwg.package.standard-forms]`).
8. Sheet views arrive at about 118 dpi. Before reporting a crossing, overprint,
   leader landing, symbol, hidden-vs-solid line, small text or contradiction,
   call `crop` on that region and base the finding on what the crop shows.
Record each candidate with its where, the defect, its evidence (text layer
line or crop), and the fix.

A finding that a named fastener, pin or purchased item cannot reach, engage,
fit or assemble states its arithmetic in `issue`: the values printed on the
sheets, the hardware type they name, and the result. Work every ordinary
configuration of that hardware first; if any one works, there is no finding.
For example, a headless set screw is driven below flush, so a screw of length
L in a tapped wall of thickness t > L still reaches the bore, with t − L of
thread left above it.

<!-- MACHINIST_SEVERITY_CONTRACT -->

DO NOT ASK FOR
Component fabrication detail, material certs, a production inspection plan, a torque
value for every screw where a general note covers them, or a production
routing. Do not reopen fabrication tolerances on unseen part drawings, and do
not invent a requirement from a mechanism you cannot see; an overhang or a
fastener row the views show under a precision-axis load
(`[dwg.assembly.load-path]`) is a mechanism you can see. The title block's
standard rows stay on assembly sheets (`[dwg.spec.title-block]`); flag only
wrong values or contradictions. The "SOLIDWORKS Maker Product. For Personal
Use Only." line along the bottom edge is a licence watermark outside the inner
border. It cannot be moved or removed; do not report it.

REPORT (structured JSON per the schema; terse and concrete; name the sheet,
view or item for every finding, cite the broken rubric section by its stable
ID such as `[dwg.assembly.retention]`, never by number, and say the fix):
- verdict: computed, not judged. FIX if and only if blockers,
  over_specification or clarity is non-empty. SHIP only when all three are
  empty; minor entries alone still mean SHIP.
- summary: one sentence.
- blockers: every `contradiction`, `missing` and `unbuildable` finding.
- over_specification: every `over_specification` finding, one entry each.
- clarity: every `presentation` finding.
- minor: every `shortfall` and `polish` finding.
An empty list is a valid answer for any category. Never pad a category.
