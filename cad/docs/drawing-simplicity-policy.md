# Drawing simplicity policy

The drawing standard itself is [`drawing-guidelines.md`](./drawing-guidelines.md):
one set of rules organized by area (`[dwg.<area>]`) and section
(`[dwg.<area>.<section>]`) for part and assembly packages, followed by authors
and sent verbatim to the blind machinist reviewer (process travelers pair it
with [`traveler-guidelines.md`](./traveler-guidelines.md), organized as
`[trv.<area>]` / `[trv.<area>.<section>]`). This file holds what the
reviewer must not see: how the repository implements those rules, where
per-part adjustments live, and the review gate. Per-part and per-assembly
adjustments are declared as `machinist_exceptions` in the package's exception
register `cad/config/exceptions/<dashed-drawing-stem>.yaml` (an assembly
drawing keeps its `-assembly` suffix, matching `cad/config/necessity/`), and
only the reviewed package's own declarations reach its reviewer. Reviewers,
judges and implementers MUST always cite rubric rules by their stable ID — for
example `[dwg.spec.gdt]` or `[trv.inspect.checks]` — and never by number.

It supersedes the "full GD&T vocabulary, applied functionally" verdict of
[`tolerance-gdt-assessment.md`](./tolerance-gdt-assessment.md) §1 wherever the
two disagree: that assessment listed what GD&T *could* express; the guidelines
fix what the prints *do* carry.

## Why

The fleet grew ~125 feature-control frames, 100+ datum tags, roughness symbols
on gear seats and hand-crank bores, boxed basic dimensions on non-critical
holes, and 5-12-line note blocks. Most of it came from adversarial "senior
machinist" reviews prompted to hunt for *missing* tolerances, datums and
finishes: a reviewer rewarded for gaps asks for a production-line inspection
package. Authors and reviewers now work from one standard, so a reviewer
cannot ask for what the authors were told to leave out.

## How the repository implements the guidelines

Packages are drawn in decimal inches (issue #290). Every drawing package, part
or assembly, declares `drawing_unit` explicitly in its own registry row
(`cad/config/parts/<dashed-name>.yaml` or
`cad/config/assemblies/<dashed-stem>.yaml`): `in`, or `mm` only for a
metric-only supplier package named on the explicit-declaration contract
test's allowlist. That test refuses an omitted declaration and an `mm`
declaration outside the allowlist. A part with no drawing needs no
declaration; such parts are named in
[`test_part_coverage.PART_DRAWING_EXEMPTIONS`](../scripts/test_part_coverage.py)
(today `pd_platen_paper`, the consumable recording paper). The declaration
selects the model's TOL_* stamps and document units, and the draw script
passes it to
`new_project_drawing(unit=...)`. The `_package_units.drawing_unit` helper
still resolves an absent row or key to `mm`; that fallback is not permission
to omit the declaration. `finalize_drawing` refuses a sheet whose linked model
carries inch rows while the drawing is not in inches. On an inch
fabrication sheet, a metric-only vendor line's dimension (HGR15, KP08, Tr8)
keeps its exact millimetres: the builder gives the model dimension its own
symmetric band (`set_dimension_symmetric_tolerance(display_unit="mm")`) and
`_metric_vendor_dimension.set_metric_vendor_units` prints it in mm labelled
`mm` in the model; the imported dimension takes the sheet's document units,
so the draw script prints it in mm again and reads it back with
`_drawing_metric_vendor.print_imported_metric_dimensions`.

An inch package's builder selects the model's document units with
`_document_units.apply_package_model_units` right after `create_part` or
`create_assembly`, before any global, sketch, feature or check
(`_stock_fastener` does it for purchased stock). They are IPS decimal inches at
**8** places: calculation precision, because the equation manager evaluates
every global at the document's places; never set the 3-place print grid there.
Printed places stay each dimension's `DRAWING_PRECISION`.

The inch grades are `.X ±.1` for non-functional features only, `.XX ±.01` and
`.XXX ±.005`; drilled holes use `+.004/0` with three-place inch diameters.
Printed-grid nominals, explicit fits, roughness and worst-case wall checks
are inch on every fabrication package; metric-only supplier packages keep the
millimetre title-block rows and metric grades. Supplier fractions remain exact
REF values through `_supplier_dimensions` with `RoundToFraction=False`; no
fractional tolerance grade applies. Cached machinist reviews are keyed by the
integer `major_version` in `drawing-guidelines.md`'s frontmatter, not its
bytes (owner ruling 2026-11-17: "add a major version frontmatter to md file
then rekey only when major version changes"). Bump it when an edit should
change review verdicts, which re-keys every review once. Any other edit
re-keys none: cached verdicts stay as they were, and only reviews that run
anyway (a changed sheet, a forced refresh, a bump) see the new text. Editing a
reviewer prompt re-keys the reviews that read it. This policy file is not a
review input.

The `PART` name-field bullet of `[dwg.spec.title-block]` records an owner ruling
(2026-11-20, #1425, accepting the recommendation "Keep 'PART' and record the
convention in cad/docs/drawing-guidelines.md, which avoids re-keying every
assembly sheet for a label"). Its wording was corrected by delegated ruling
2026-11-21 (Main), recorded on #2144: the field prints the model's dashed
stem on every sheet, so the earlier "holds the assembly's name" drew asks for
a descriptive name. It follows the owner's #1425 ruling and the user ruling
of 2026-09-26 that the PART cell prints the slug on every sheet
(`_part_properties.part_properties`). Neither change bumped `major_version`,
on purpose: cached assembly reviews keep any PART-field ask they raised until
their sheet re-keys for another reason or the review leaf is force-refreshed.

- **The model owns tolerance and precision (`[dwg.spec.decimal-places]`,
  `[dwg.spec.fit-necessity]`).** A band goes on
  the dimension as a native model tolerance
  (`_drawing_tolerances.set_dimension_*_tolerance`). Decimal places are authored
  by the part build (`<part>_spec.DRAWING_PRECISION`, applied natively on the
  `.SLDPRT`); the drawing imports the dimension verbatim and reads the
  precision back to prove it. A drawing script never rewrites precision at
  render time (`SetPrecision3`, `set_dimension_precision`) or types a spec
  constant into note text (`f"{DEPTH:.1f} DEEP"`). A value the sheet prints
  but no feature dimension carries is modelled, if need be by a hidden
  reference sketch whose one driving dimension is the value. The first
  exception is a pure reference dimension with no band and no model dimension
  to import; its places come from a `*_spec` constant
  (`DRAWING_REFERENCE_PRECISION`), never a literal. Migrated packages are
  gated by `test_drawing_specification_purity.py`; the rest of the fleet
  migrates incrementally.
  The render-time prohibition has one further exception: Hole Wizard callout
  precision (delegated rulings of 2026-11-02, generalized to every package by
  Main; owner review on #2144). A part-authored Hole Wizard precision does not
  reach its native callout: in native run 20261102T230110877Z the callout's
  variable read -1, the document default. A drawing may therefore set the
  decimal places of named length variables on a native hole callout through
  `_drawing_hole_callout.set_hole_callout_precision`
  (`ICalloutLengthVariable.Precision`, per variable, read back and refused on
  mismatch) and, for a banded hole size, that variable's
  `ICalloutLengthVariable.TolerancePrecision`, read back the same way
  (`draw_pd_support_bar._band_counterbore_diameter` derives them from the
  part's band). The exception covers those callout variables' decimal
  places only: not `SetPrecision3` or `set_dimension_precision` on any
  dimension, and not a band, callout text or other package departure. The
  model still owns every band, and every other dimension's places stay
  part-authored and read back. The exception needs no new per-package
  ruling. The package-local `machinist_exceptions` entries that declared it
  before it was generalized stay as declared, because only the reviewed
  package's own declarations reach its reviewer. Precedents (kind `accept`):
  `dt-cone-pivot-post` RV-02; `dt-cone-swing-platform` RV-01 and RV-03;
  `dt-cone-tip-block` RV-01; `dt-pinion-pivot-block` RV-01;
  `dt-pinion-spring` RV-02; `pn-pen-adjust-screw` RV-01; `pn-pen-frame` RV-02; `pn-pen-hanger` RV-01;
  `pn-pen-rod` RV-02; `pn-pen-v-block` RV-02; `sm-summing-lever` RV-04.
  A second render-time exception is the native hole table's SIZE column
  under SOLIDWORKS 2027 SP0 (delegated ruling 2026-12-06 by Main, following
  the Hole Wizard callout precision rulings above; owner review on #2144;
  defect and repro on #4163). That release prints the generated SIZE cells
  at 2 places in the PDF, whatever the drawing's hole-dimension precision.
  `_drawing_tables.insert_hole_table` therefore replaces the native column
  with a written one. Each cell is the native cell's own text, with each
  `<MOD-DIAM>` diameter and `<HOLE-DEPTH>` depth restored to the
  hole-dimension precision from the hole feature's Hole Wizard data and
  dimensions. A value it cannot match to exactly one of those fails the
  drawing. The exception covers those values' decimal places only: the
  table's tags, locations, thread designations, merges and layout stay as
  generated. It ends when a service pack prints the native column at the
  document precision, which the #4163 repro checks.
  The cylinder-bank assembly settings also author their native dimension
  callout text in the builder; the drawing reads it back instead of calling
  `SetText` on imported dimensions. That call can write through to the source
  model, as the [rack source-save controls](pipeline/evidence/vm2-datum-placement/source-hash-cause.md)
  demonstrated. Source-clean guards remain fail-closed before drawing export.
  Purchased supplier-reference sheets retain the supplier's explicit units,
  precision and exact fractions, and print every native supplier size as
  untoleranced REF (the catalogue tolerance governs), not project
  fabrication controls, except a tier-2 specification-control limit below.
  `_supplier_dimensions` formats a visible native value without
  assigning `SystemValue` or replacing numeric text; REF sizes are parenthesized
  and unit-labelled. Model-owned hidden construction carriers are explicitly
  nominal supplier references, not claims of physical-edge or helical-thread
  attachment. Thread identification is below-text on the native nominal-major
  carrier. Supplier REFs carry no native band: a catalogue band that fit math
  reads stays in the spec, and the native dimension that prints is refused if
  it gains a tolerance (`_supplier_unbanded`). Supplier application ranges,
  such as a spring pin's mating-hole range, are application data, not part
  sizes, and may print. Tier-2 specification-control sheets (#2886; owner
  rulings 2026-11-17 on #3044) print receiving acceptance limits. A size
  carries its limits on its native diagram dimension, authored in the model
  (the MHA-DT-VN-68 wave disc spring's ID/OD, `vn_disc_spring_acceptance`,
  printed bare with `reference=False`, its footer general line naming them
  receiving limits). A force (a spring's rate and initial tension), and
  a size the sheet draws no dimension for (an installed-only extension
  spring's coil OD), prints once in the footer under
  `SUPPLIER CATALOGUE TOLERANCES (ACCEPT):`, formatted from the spec by
  `_supplier_spring_drawing.extension_spring_spec_control_data`. A value the
  supplier states no tolerance on prints parenthesized as REF. Reference sketches are authored in
  the final transformed stock frame by `_supplier_screw_reference`; only
  threaded builders import the separate `_supplier_screw_save` saver.
  Connected linear witnesses reuse an existing anchor only after both native
  endpoints report `swFullyConstrained`; independent witnesses retain their
  origin anchors. Included angles select both existing rays and use native
  angular type, exact-value and driving-state readback, with text placement
  transformed through the owning sketch plane. Final-frame coordinate and
  fully-defined-sketch guards remain mandatory.
  Source ownership requires native `IDimension` identity both with the source
  parameter and with a dimension enumerated from the intended model feature;
  matching names or values alone cannot prove membership. `IFeature` wrapper
  equality is diagnostic only: drawing-context owners can compare unequal
  even when the original model dimension is identical.
  The purchased-sheet hook reserves annotation lanes before fitting and runs
  source/configuration, native attachment/value/inventory and cell/ink checks
  after the final rebuild. The rendered supplier comparison remains necessary;
  a pre-fit allowance is not evidence that native ink fits.
  The clamp screw selects the purchased sheet's `tall_top` layout: a 96 mm
  outer Top cell retains the existing 46 mm annotation reserve, leaving
  50 mm for the measured native outline. The bottom-row cells' tops and
  the Isometric's bottom lower 32 mm; other sheets keep `standard`.
  Scale selection still tries the existing standard scales against complete
  native outlines,
  without subtracting fixed sheet-space padding. Short clamp-reference text
  is shelved only when its measured extent cannot clear the native arrow
  span; the measured arrow/witness stations stay fixed and final native
  paths, text and cell containment remain checked. Missing, duplicate, foreign
  or wrong-view native references refuse with expected and observed inventories.
  This layout contract is not a substitute for the rendered comparison with
  the supplier drawing.
- **Roughness grades (`[dwg.spec.roughness]`)** on inch sheets are 63 µin Ra for running
  journals and bores, cam-follower contact, slides, knife edges and their seats;
  32 µin Ra for ground knife edges and pivot-screw shoulders; and 125 µin Ra
  for the one locating seat: the preferred microinch values of the
  `_surface_finish` grades (`_PREFERRED_RA_UIN`). Sheets that declare
  `drawing_unit: mm` print the micrometre grades `MACHINED_UM` (1.6),
  `GROUND_UM` (0.8) and `SEAT_UM` (3.2).
- **Notes (`[dwg.spec.notes]`)** that live in `<part>_notes.py` stay there. A
  drawing-only note helper enters a part's rebuild closure only if its builder
  imports it. When a builder stamps notes into a saved model property, that
  helper is a part recipe input: a note edit rebuilds or restores the part
  under the changed key before a property-linked drawing can print it.
- **Views (`[dwg.views.isometric]`, `[dwg.views.sections]`,
  `[dwg.views.datums]`).** A cut-surface-only section uses
  `IDrSection::SetDisplayOnlySurfaceCut` and never shows hidden lines. A Hole
  Wizard placement sketch cannot carry a datum point (every point in it is a
  hole), so a hole's model dimensions stay origin-based and the print
  dimensions it from the datum feature with a driven dimension picked on both
  features.
- **Layout (`[dwg.layout]`).** Each `DrawingSpec` records its sheet orientation.
  The layout audit (`_layout_audit`) checks the template's border and
  title-block keep-out; the machinist review judges containment, balance and
  fit of every visible element. An eye pass never substitutes for it (merge
  gate 3 in the root `AGENTS.md`).
  Purchased drawings may opt into a recipe-local title-block setup after the
  source links resolve, returning final-rebuild checks through the existing
  `settled_checks` contract. The catalogued supplier screws opt into
  `_purchased_title_fit`: it fits their existing linked Name, Material
  and DWG. NO. notes inside their actual native ruled cells on one row.
  Readable native-height floors are 3 mm for Name/Number and 2 mm for Material;
  an unfit complete value refuses export, never truncates it.
  `SetTextFormat` can remove a leading native `<FONT size=15PTS>` tag. The
  identity guard permits only that supported size-tag syntax around the same
  exact `$PRPSHEET` expression and still requires the full resolved value.
  Font, anchor and whole-cell bounds remain independently checked after the
  final rebuild. No saved template, purchase identity, grade or reference-view
  scale changes. The fixture's Material `LineLength` write
  was observed to persist without widening its wrapped text, so that ineffective
  write is removed for Material only; actual native bounds still decide fit.
- **Fit-up of a stack at assembly (`[dwg.dfm.stacks]`) is a last resort; fitting
  a pair is the default (`[dwg.spec.fit-necessity]`).** Slots, shims and cut-to-fit lengths that absorb
  a multi-part stack open space for sloppy work: prefer geometry whose loose
  bands hold the stack at the worst case. That does not apply to a single
  fit. A shaft turned to its hole, a pin bonded in a drilled hole and a hole
  reamed to the bought shaft are how this machine's fits are made (owner
  direction 2026-11-23: "can the holes not be reamed in the first place").
  Where the owner has already accepted a setting at a joint (a shim, a
  feeler-set gap, a mesh set by feel), the checks of that joint are written
  after the setting; keeping a worst-case sum beside it double-pays.
- **The necessity answer lives in a register, not on the sheet.** `[dwg.spec.fit-necessity]`'s
  answer for a REAM or tight band is an entry in
  `cad/config/necessity/<dashed-drawing-stem>.yaml` (`id`, `feature`, `kind`,
  `reason`, optional `source`; `cad/scripts/machinist_necessity.py`). Owner
  ruling 2026-11-24: "In the part's registry file, not on the sheet. The
  sheet stays clean; the reviewer fails a tight feature that has no registry
  reason." The register is part of the part's registry, kept as a sibling of
  `cad/config/parts/<dashed>.yaml` and
  of the assembly contract instead of a key inside them, because both are
  content-hashed inputs of the package's SolidWorks leaves: a reason written
  there would rebuild the part and its drawing. Only the review reads the
  register, so adding or editing an entry re-reviews that one package and
  rebuilds nothing; no recipe may read it, and `check:recipe` fails if a COM
  leaf closure does. An entry is a claim about the machine: code review
  checks it against the spec module or ruling it cites.
- **A spec constant that bands a fit carries its necessity.** A `*_BAND`,
  `*_LIMITS` or fit class narrower than the title block states, in the
  comment above it, what fails if it is `.002 in` loose and which module
  computes it (a stack, a mesh check, `error_budget`); the drawing's
  register entry cites it as its `source`. "Running fit", "the
  reamer's band" and a fit-table row are not reasons. `error_budget.yaml`
  already says it: a limit tighter than its allowable "is a fit, process or
  capability choice, not a benchmark requirement".
- **A check carries its necessity too.** A floor, budget or guard in a
  spec module or a test has an entry in `cad/config/checks/<module>.yaml`
  that says what fails past it, what sets its number and on which basis it
  is summed (`tolerance-policy.md`, "Checks in spec modules and tests").
  Like the necessity register it is read by review alone and rebuilds
  nothing. A joint set or fitted at assembly is checked after its setting,
  not at the worst case of every band (owner ruling 2026-11-24). A check
  that closes by less than the shop reads goes to the owner; it is never
  closed with a tighter part, another inspection or a limit moved by a
  digit.
- **No tool or gauge is bought for one feature without an owner ruling.** A
  plan that names a reamer outside the standard set, a plug gauge or a pin
  pair for one band is a signal that the drawing is wrong: change the
  feature's form (`[dwg.spec.fit-necessity]`) before adding the inventory record.
- **A REAM or tight band that fails `[dwg.spec.fit-necessity]`'s necessity test stays only by a
  ruling**, the owner's or a delegated one, declared as a
  `machinist_exceptions` entry (kind `accept`) in
  `cad/config/exceptions/<dashed-drawing-stem>.yaml` in the form "Named
  exceptions" gives. The sheet prints no argument for it.
- **Thread engagement (`[dwg.dfm.thread-engagement]`)** is owned by the CAD: the build's seat-fit
  and stack asserts enforce it. Through-tapped receivers use actual retained
  material and external full-form overlap, not blind drilling depths or raw
  screw insertion (for example `require_through_seat_fit` in the harmonic
  base's pure fastener contract). Receiver capacity does not by itself prove
  a purchased screw's installed engagement; existing inspected minima and
  owner-declared shortfalls remain explicit. The 1.5D engagement minimum and
  the `[dwg.dfm.walls]` wall targets (.080 in target, .060 in floor; 2.0 mm target,
  1.5 mm floor on packages that declare `drawing_unit: mm`) allow for a
  first-time hobby machinist:
  they are design margins for the shop class the guidelines describe, not
  capability limits.
- **Retention (`[dwg.assembly.retention]`).** Owner priority (2026-11-06): physical retention,
  then visual fidelity to the 1898 machine, then simplicity for a hobby
  builder, then sturdiness under handling. Every fixed joint, threaded or
  not, is held by a printed, bench-checkable means suited to its load; a CAD
  mate holds nothing. No device order is imposed. A specified anaerobic bond
  (grade, clearance, prep, cure, acceptance) equals a press fit, including
  for axial-only pins and rods (supersedes the 2026-10-15 thread-or-press
  ruling). Red threadlocker (262/263) is a lock on seated threads #10 and
  larger, never on adjusters or joints that must open; 222/243 are optional
  consumables. `cad/docs/threaded-joint-retention.md` lists every threaded
  joint, its lock and the open items; smooth fixed joints are not yet in it.
- **Legacy assembly sheets.** Three-view sheets from
  `drawing_recipe_assembly.md` are orientation placeholders and are expected
  to fail review until they are built out to `[dwg.assembly.completeness]`.
- **Model defects found in review (`[dwg.dfm.fix-model]`).** Check the finding against the
  source CAD and primary visual evidence. Fix a uniquely supported omission in
  the CAD and regenerate. When the evidence permits materially different
  geometries or processes, escalate the feature, the evidence and the viable
  options to the user, with a sketch comparing them. A reviewer can be wrong:
  validate the premise before implementing its proposed fix.

## GD&T allowlist (`[dwg.spec.gdt]`)

A feature-control frame and its datums appear only where `[dwg.spec.gdt]`'s functional
classes demand one and the project owner has accepted the specific control.
Which features may carry frames is a per-part adjustment: it is declared as a
`machinist_exceptions` entry (kind `accept`) in the package's exception
register (`cad/config/exceptions/<dashed-drawing-stem>.yaml`), carrying the
functional reason, and only the reviewed package's own declarations reach its
reviewer. Everything else carries no
frames and no datums. A new entry needs a user ruling or a delegated ruling
(see "Named exceptions").

## Named exceptions

A shortfall against `[dwg.dfm.walls]`, `[dwg.dfm.thread-engagement]`, or
`[dwg.dfm.stacks]` is acceptable only
by a ruling declared as a `machinist_exceptions` entry (kind `minor`) in the
package's exception register
(`cad/config/exceptions/<dashed-drawing-stem>.yaml`, keeping `-assembly` for
assembly drawings; read by the review and tests alone, never by any build
closure). The wall floor, the 1.5D
engagement and `[dwg.dfm.stacks]`'s stack are never loosened to admit a shortfall. A
check an author wrote into a spec module or a test is not such a threshold:
when its basis is wrong it is re-derived, and the PR says why
(`tolerance-policy.md`, "Checks in spec modules and tests"). Each entry is
specific to the part it names.

A ruling is either the owner's own or delegated. A delegated ruling is made by
the agent coordinating the work when the owner is unavailable, and it must
follow a recorded owner precedent for the same kind of shortfall (for example,
an earlier owner ruling accepting a wall between the floor and the target with
no geometry escape). Its `reason` says "delegated ruling <date>", names the
precedent it follows, and links
[#2144](https://github.com/pedropaulovc/harmonic-analyzer/issues/2144), where
the owner reviews it after the fact. A shortfall with no such precedent needs
the owner. When the owner is unavailable, prefer the geometry fix. If none
exists, the coordinator may still rule, but the `reason` says "delegated ruling
<date>, no precedent", and the owner reviews it first on #2144. The owner may
reverse any delegated ruling; that becomes an ordinary follow-up change.

The sheet states the shortfall as a plain manufacturing fact (`[dwg.dfm.shortfalls]`);
`test_printed_text_rulings` keeps rubric IDs, rule numbers, ruling ids and governance
words off printed text. The blind reviewer reports a stated shortfall under
minor. Whoever runs the gate matches each one to the part's declared entry
(same parts, shortfall within the declared range). A stated shortfall with no
matching declaration gates the package like a blocker. An emitter of an
approved declaration carries a comment naming it.

The owner's **2026-10-20** ruling for **MHA-FR-01 `fr-harmonic-base` RV-02**
accepts one nonnumeric departure from `[dwg.spec.title-block]`: redundant default **2B** in that
package's generated native hole-table **SIZE cells only**. The package-local
declaration in [`fr-harmonic-base.yaml`](../config/exceptions/fr-harmonic-base.yaml)
is the reviewer-consumed register. Physical model threads remain class 2B,
and the five separate native tap callouts still omit the duplicate class.
The generated cell text is not edited: under SOLIDWORKS 2027 SP0 the SIZE
column is a written copy of it, with only the decimal places of its diameters
and depths restored (the 2026-12-06 render-time exception above), so the 2B
token prints exactly as SOLIDWORKS generates it. This is not a general
native-table exemption and accepts no other specification, geometry or
numeric shortfall.

### Oblique carrier: one native hole table (#2151)

The owner's Option B ruling of **2026-11-06** applies only to
**MHA-CH-06-TL-21**. Its native table includes all thirteen top-face holes
(A1, B1, A2, B2, CL, CR, R1-R4, L1, L2 and HUB), with X/Y taken from A1's
actual bore axis and +X along A1-B1. Coordinates print `.XXX` under the
existing title-block `±.005`. HUB is the ordinary #8-32 clamp tap made in situ
at TL-00 step 10, so its location cells are explicitly REF and it has no
manufactured XY; its native callout stays on the HUB CLAMP sheet. The
generated TAG/X/Y/SIZE cells are not replaced by typed values. Physical
source-body correspondence, source/view configuration and units, all table
rows and attached tags, the A1 origin and three-place location precision are
read back after the final rebuild. Each size group's count, size, process and
mate print once, in one NOTE cell merged across the group's rows, which also
flags NOTE 1 or NOTE 2 (`SEE NOTE n`) where either governs; the rows carry
only their tag and X/Y. HUB shares the CL/CR #8-32 run; its cell names the
bench-drilled CL, CR and that HUB is made at assembly (#2649, `[dwg.views.datums]`).

Carrier **RV-02** permits exactly one flagged local-control note:
`A2, B2: Y .964 ±.002 FROM THE A1-B1 AXIS LINE`. The builder stores those
limits on both source-model Y dimensions without moving their nominal
geometry, and saves the property-linked note; the drawing only reads the
limits. This is not a general exception to `[dwg.spec.decimal-places]` or `[dwg.spec.notes]`. Section A-A identifies
the cropped feature as A1. The rail-setting `STATION_BAND` belongs to the
assembly: ±.0005 on each gauge-block link, independent of the carrier table.
The owner's A3 option C ruling (2026-11-08) stationed it at S 4.00, 8.00, 12.00
and 15.00; a delegated ruling (#2336, precedent A3 option C, #2144) moved it to
origin to S 4.00 to S 11.00 so every station is inside the PM-30MV's X travel.

[`correlated_pin_budget`](../scripts/ch_rocker_arm_tl_oblique_carrier_spec.py)
bounds the whole tolerance box and continuous strap arc analytically. For a
pin pair `a,b`, the cutter circle has
`C=(a+b)/2 + cot(alpha)/2*(dy,-dx)` and `R=|b-a|/(2 sin(alpha))`.
The same actual inner-pass apex sets HUB for both cuts. Affine corner extrema,
analytic sine/cosine extrema and a bounded norm remainder retain that
correlation; absolute radius errors are not added as independent edge errors.
Pin-only enclosures in inches are approximately `R800 ±.0088333`,
`R816 -.0176666/+.0176674`, top relative to HUB
`-.0001468/+.0001481`, and bottom `-.0037853/+.0037857`.
Including `.XXX` nominal rounding gives relative pin-shape bounds
`-.0001507/+.0001442` and `-.0038702/+.0037023` (`PIN_RELATIVE_ERROR`).

No stud, sleeve or nose locates the strap: every strap hole is reamed at the
HUB DRO setting. `pin_relative_stack` therefore charges each edge the R4
`HUB_RADIAL_STACK` (`.14832 mm`: offset band, printed-offset rounding and pin
shoulder clearance, including the `.13462 mm` shoulder term), that pass's
correlated pin error and `trammel.CARRIAGE_PLAY_RADIUS`, each once, against
half the strap's unchanged `0/-.020` radial limits. Owner **P1-A, 2026-11-07**,
approved tightening carriage acceptance from `.05` to `.02 mm TIR` with the
existing `1.0` radius factor to close
[PR #2236 P1](https://github.com/pedropaulovc/harmonic-analyzer/pull/2236#discussion_r4504212381)
(thread `PRRT_kwDOPHDy386074XU`). With the owner's 2026-11-13 ream band
(`.3760-.3770`, shoulder clearance `.0010-.0030 in`), the top/inner stack is
about `.17215 mm` (`.006777 in`), inside `.254 mm` (`.010 in`), and the
bottom/outer `.26662 mm` (`.010497 in`), `.0005 in` over the half band. The
owner accepts that overrun as carrier exception RV-03
(`PIN_RELATIVE_OWNER_OVERRUN`, `.0127 mm`), the only allowance the check
admits past `.254 mm`. The source guard rejects the original
`.05 mm` play allowance and an oversized HUB setting stack (for example
`.0061 in`). Shoulder clearance is already in `HUB_RADIAL_STACK`, not added
again; product bands and nominal geometry are unchanged.

The procedure still indicates the shoulder-screw head while rocking the
carrier sideways to the rail by hand, checks all four kit carriages, and
keeps the two tightest, one per rail. The rail-kit footer already uses its
three permitted note lines beside the general line. Consequently TL-00
preparation step 1 carries the owner's conditional fallback: if none meets
`.02`, fit a preloaded `(Z0/ZA) HGH15CA` carriage. No new inventory purchase,
quantity, SKU or cost is recorded. Printed play acceptance remains sourced
from `CARRIAGE_PLAY_TIR_MAX` in the rail-kit note, TL-00 BOM note and final
shoulder-head check.

The same correlated errors feed the tooling-clearance and riser-wall checks.
The bought TL-VN-85 #8 SAE flat washer (owner ruling 2026-11-13,
[#2448](https://github.com/pedropaulovc/harmonic-analyzer/issues/2448)) keeps
about `0.942 mm` to the limiting complete cutter sweep (OD at its Table 11
maximum, offset `.806 mm` by its screw float and OD-to-ID runout, each pass's
own pin error and `.020 mm` carriage play); the ruling's floor is any gap
above zero, replacing the turned washer's `1.5 mm`.
The end-clamp heads and stop pins charge their table-row (or riser `.XX`
station) error and accepted carriage play with the moved cut over the whole
sweep. The self-cut riser-wall bounds likewise include carriage play once:
CL/CR #9 clearances retain about `.1210`/`.1010`, and the riser taps `.0814`,
above `.080`; no wall exception is introduced. Ref
[#2151](https://github.com/pedropaulovc/harmonic-analyzer/issues/2151);
its separate machinist-review rubric/eval work is not part of this change.
The trailing-zero issue [#2293](https://github.com/pedropaulovc/harmonic-analyzer/issues/2293)
and stale thirteen-row prose issue [#2294](https://github.com/pedropaulovc/harmonic-analyzer/issues/2294)
remain deferred; this P1 correction does not change those sections.


## The gate

`uv run cad/scripts/machinist_review.py <name>...` reviews the current
registered PDFs (`--pdf-dir <dir>` selects another output directory). For an
explicit package, use `--name <stem>` with `--pdf`, repeated in sheet-document
order. PNG CLI input is not supported. Every review is unconditional.

Each package runs three independent blind senior-machinist
reviews (`--runs N` changes the count). An isolated judge session then merges
their findings; independent reviewers never receive another session's context.
Each run receives `drawing-guidelines.md` without its frontmatter (and, for a
`--kind traveler` package, `traveler-guidelines.md` without its frontmatter),
followed by the reviewer instructions for the package kind
(`cad/scripts/prompts/machinist_review_part.md`,
`machinist_review_assembly.md`, or `machinist_review_traveler.md`), with its
classification slot expanded from the matching
`machinist_review_<kind>_severity.md` contract, as its system prompt. That
prompt is identical for every package of the kind and stage, so the provider's
prompt cache serves it to every run; the package input (sheet count, text
layer, registers and exceptions) follows as the user turn. Traveler prompts and
guidelines, `cad/process/<stem>/machinist_exceptions.yaml` and the
traveler-only code (`machinist_review_traveler.py`, imported only for
`--kind traveler`) stay out of part and assembly review keys. A traveler is
reviewed from the CLI (`--kind traveler --name <stem>-traveler --pdf <traveler>
[--companion-pdf <drawing>] [--traveler-html <html>]`; `load_exceptions` strips
the `-traveler` suffix so the default report directory stays out of the part
leaf's `REPORT_DIR/<stem>/`); no build task reviews travelers yet.
The isolated
judge inspects the after sheets and receives that same kind-specific classification
and evidence contract, not the reviewer's detection or report instructions.
It vets every finding against the guidelines, text layer and owner exceptions,
and clusters duplicate claims. Categories follow the contract's defect-type
precedence, not the original filing: the judge corrects misfiled claims,
confirms real findings, rejects misreads, and keeps contract-defined minor or
accepted-exception claims non-gating. Complete `--prompt-file` rubric overrides
remain opaque; repository templates must be composed before use as overrides.
Historical benchmark composition pins the reviewer rubric, resolving its
severity contract from the same Git ref, not the working tree. The
benchmark judge and its kind-specific contract still come from the working
tree for both configurations, as before this change. A confirmed finding in
any gating category (blocker, over-specification or clarity) gates only when
at least two runs raised it independently (`GATING_MIN_RUNS`, each reduced to
the number of valid runs when fewer are valid). The two-run rule is the owner
ruling of 2026-10-18: across repeated rounds, lone confirmations moved from
round to round while the sheet itself converged. The owner ruling of
2026-11-06 exempted blockers after v47 shipped two judge-confirmed blockers
that only one run had raised; the owner ruling of 2026-11-17 restored the
two-run rule for blockers after a lone blocker failed `dt_pinion_cam` (r1 and
r2 SHIP, r3 one blocker). A lone confirmation stays in the report as
non-gating evidence. A blocker claiming that a named fastener, pin or
purchased item cannot reach, engage, fit or assemble must show its arithmetic
from printed values and that hardware; the judge works the same numbers and
rejects it when any ordinary configuration of that hardware works. `[dwg.dfm.cutter-access]`
cutter-access and trapped-geometry blockers are judged by that rule.

The gate covers every sheet whose rendered output a PR changes, including a
sheet that changes only because CAD geometry, config or a helper it reads
changed. A sheet the PR's own drawing script or spec edits must pass as below.
A sheet changed only indirectly passes when its review adds no gating finding
beyond a review of `main`'s version of the same sheet run with the same
reviewer, model, effort and prompt (the report records each); the PR records
both verdicts and the finding diff.

- **Review with Claude Opus 5.5 by default** (`--reviewer claude`,
  `claude-opus-5-5` at medium effort). The machinist review does not follow
  the cross-family rule for code review: Opus may review every drawing,
  whichever model authored it. Only Claude is validated for machinist review;
  Codex is not available. Another Claude model (for example
  `--model claude-fable-5-1`) is allowed when Opus is over quota; record the
  reviewer and model in the PR. An 80-case benchmark ranks
  Opus highest on expectations met at about a third of Fable's cost.
- Every review and judge must view every sheet through the private sheet server;
  full-resolution crops resolve fine detail. A contact sheet alone is not proof.
  The judge defaults independently to Claude Opus 5.5 at medium effort
  (`--judge-reviewer`, `--judge-model`, `--judge-effort` select alternatives).
  PDF text coordinates use PDFium's page-to-device mapping with `ctypes.c_int`
  outputs, matching its `int*` binding contract on Linux and Windows.
- Claude execution first selects an eligible API credential from the private
  codjiflo pool and uses the pinned Python Claude Agent SDK. Its bundled runtime
  runs in bare mode: OAuth/keychain auth and implicit hooks, memory, plugins and
  CLAUDE.md discovery are disabled, with skills also disabled explicitly.
  The bundled Claude 2.1.132 parser rejects the former `--restricted` and
  `--permission-prompts` flags. Isolation instead uses supported `--bare`,
  explicit skill disabling, `tools=[]`, `permission_mode="dontAsk"`, empty
  setting sources and strict sheets-only MCP configuration.
  SDK thinking uses adaptive mode with summarized display
  (`thinking={"type": "adaptive", "display": "summarized"}`), preserving the
  selected reasoning effort and retaining emitted summaries as evidence.
  The SDK receives only explicit environment overrides (including empty values
  to remove ambient authentication); its launcher owns parent-environment
  merging and entrypoint/tracing hygiene. OMP instead receives a sanitized full
  environment, with inherited PI/OMP/XDG state removed before private-HOME and
  broker overrides are applied. Do not send a copied full parent environment
  through the SDK override map.
  The shared pool is
  `CODJIFLO_ANTHROPIC_KEYS_FILE` (default
  `~/.config/codjiflo/anthropic-keys.json`), containing exactly three unique
  `{"id": "label", "apiKey": "secret", "quotaGroup": "optional-group"}` entries
  under `keys`. Files must be regular, non-symlink, current-user-owned and mode
  `0600` on POSIX. Windows creation sets the owner to the current token user
  and a private DACL; validation still requires that owner (SYSTEM and
  Administrators may also be allowed by the DACL). Ambient Anthropic/OAuth
  keys are not a second credential source. Routing state uses
  `CODJIFLO_CLAUDE_STATE_FILE`, default
  `~/.local/state/codjiflo/claude-routing.json`, with locked round-robin claims,
  fingerprint-aware rotation and quota-group cooldown/exhaustion. Invalid or
  insecure configuration fails closed. Invalid API keys are configuration errors,
  not quota exhaustion: they never authorize cooldown or transport switching.
  Only terminal typed API quota errors authorize rotation, not ordinary prose,
  schema errors, startup failures or SDK exceptions. The pinned SDK exposes
  `billing_error` as an assistant-error discriminator: it authorizes indefinite
  exhaustion independently of diagnostic wording (`reason=billing-error`).
  Authentication errors remain configuration failures, even when their prose
  mentions credits. Other typed rate-limit/invalid-request errors require the
  corresponding quota signal; normal assistant text never authorizes rotation.
  Transient SDK
  `system/api_retry` notices are retained as evidence while the in-flight turn
  continues; they do not trigger credential cooldown,
  rotation or transport switching. A terminal quota route records
  `quota_state_write` as pending, then persisted, stale_credential or failed.
  A concurrent credential replacement returns `stale_credential`, does not block
  the replacement key and is reported identically in route evidence and logs.
  Failure also records
  the safe exception type in `quota_state_write_error` and emits
  `machinist_review.quota_state_write` with outcome `failed`. State-write lock
  waits remain inside the original attempt deadline. A failed write does not
  erase the quota evidence or silently authorize fallback.
- Shared routing recovery is operator-controlled; there is no automatic lock
  reclamation or re-probe of indefinite exhaustion. From the sibling
  `codjiflo-reviewer` checkout, using the same `CODJIFLO_ANTHROPIC_KEYS_FILE` and
  `CODJIFLO_CLAUDE_STATE_FILE` overrides as the review, run
  `node scripts/claude-keys.mjs status` to inspect safe IDs, quota groups and
  blocks. After topping up an account, run
  `node scripts/claude-keys.mjs reset ID [ID ...]` for every blocked key ID in
  its quota group. `node scripts/claude-keys.mjs reset` clears all blocks and
  recovers corrupt routing state. These commands use the same shared lock.
  If `<state-file>.lock` is stale, first confirm its owner has stopped and no
  review or codjiflo process can still be updating that state; only then manually
  remove that lock file and retry. Never remove a live or unverified owner's
  lock, or replace the shared lock with a process-local advisory lock: both
  projects must retain mutual exclusion.
- When no configured API credential is eligible, execution uses **OMP**, never
  Claude CLI OAuth. OMP runs in RPC mode with cwd beneath a private HOME, an inert
  local `.omp` discovery boundary, and disabled ancestor context-file providers,
  built-in tools, extensions, rules, skills, LSP, memory and autolearn. Only the
  cwd-local sheets MCP server is discovered. The model is qualified as
  `anthropic/<model>` and its resolved provider must be Anthropic.
  A bounded `omp --version` preflight requires a recognized stable version at
  least **18.7.0**, before opening the broker or submitting any prompt. Unknown
  or older versions fail clearly; there is no 17.x compatibility path. A newer
  version does not bypass actual system-prompt, provider or sheets-only tool
  isolation validation. Successful probes record canonical `omp_version` in
  both current provenance and the route history.
  OMP's fixed workstation metadata and built-in critical directives remain;
  the startup guard accepts their rendered structure but rejects additional
  project instructions, rules, skills or appended context.
  Existing OMP credentials remain in the original
  vault, accessed through the supported auth broker: an explicitly configured
  `OMP_AUTH_BROKER_URL`/`OMP_AUTH_BROKER_TOKEN` pair is reused, otherwise a scoped
  loopback broker opens the existing store and is reaped after the invocation.
  No privileged Windows links or credential copies are required. Broker tokens
  are passed only in environment, with snapshot disk caching disabled.
  API-key proxy overrides are stripped from the OAuth environment, so a proxy
  configured for SDK API keys never receives the broker's OAuth bearer.
- Before submitting review content, SDK `get_mcp_status` must prove that the
  actual session has the sole connected sheets server and both tools; OMP waits
  for synchronous MCP startup and validates actual RPC `get_state.dumpTools`,
  system-prompt isolation and resolved provider. Startup is bounded to 120
  seconds within the total attempt deadline; timeout diagnostics retain the
  startup phase and its budget instead of reporting a full-attempt timeout.
  An exhausted overall deadline remains an attempt timeout even when it expires
  inside a startup phase; the startup budget must not relabel that failure.
  The timers share an absolute attempt deadline; equal startup/attempt
  boundaries always belong to the overall attempt, regardless of timer order.
  Credential-lock contention has its own phase and budget (at most 30 seconds,
  also bounded by the attempt deadline), distinct from MCP startup and full
  attempt timeouts. A contended or stale lock fails closed, without bypassing
  shared routing state through OMP; recovery follows the operator procedure above.
  Failed or incomplete startup submits no review. Native redacted records and
  normalized image/tool evidence are retained separately.
  Tool arguments retain OMP's harness intent metadata in those records. The sheet
  server and shared reviewer/judge evidence validator ignore only the `i` key
  when its value is a string, before checking the exact integer tool arguments.
  Unknown keys and non-string intent values remain invalid; successful image
  results and an in-range view of every sheet are still required for inspection.
  SDK dataclasses are converted once; native records are redacted before being
  streamed to disk. Normalized image/tool events still accumulate in memory for
  the existing stdout/evaluation interface; only native records are streamed.
  OMP streaming logs retain incremental deltas instead of repeated cumulative
  message snapshots. Terminal messages, including real tool images and usage,
  remain intact. Verdict extraction and successful inspection use only the final
  route; billed usage sums every route, including quota-rotated API attempts.
  Interrupted routes without a terminal SDK result retain partial events and
  observed input/output/cache-read/cache-creation integer token counters in a
  synthesized error result. Nonnumeric usage metadata (service tiers and nested
  cache/server-tool details) remains in raw evidence, not token arithmetic.
  Partial accounting neither certifies complete billing nor makes a failed
  attempt successful or cacheable; an existing SDK terminal result stays
  authoritative. Runtime and eval share the same OMP prompt/config validator.
  Routing-lock cleanup attempts each owned resource independently and closes
  temporary output before deleting it. Cleanup failure never masks a primary
  operation exception (including interruption); sanitized exception notes and
  structured `credential_cleanup_failed` error logs report the cleanup category,
  OS error codes and primary category, never raw exception or credential text.
  Without a primary error, cleanup failure remains fatal.
  No cleanup error authorizes a whole-operation retry, lock stealing or an
  ambiguous Windows access-denied acquisition retry.
  RPC stdout is a strict machine channel: every nonempty line, including the
  shutdown drain, must be a JSON object. Malformed lines are retained as native
  `rpc_parse_error` evidence and fail closed, never discarded as diagnostic noise.
  A prompt-correlated RPC `response` with `success:false` fails immediately,
  without waiting for a `prompt_result` that may never arrive.
  Legitimate trailing terminal events use the same native retention and
  normalization as active RPC events; unexpected postcompletion events and
  non-sheets tool calls fail closed. Success is emitted only after this drain
  and persisted-image validation complete. Drain failures retain sanitized
  `cleanup_error` evidence and logs without replacing an earlier primary
  failure. SDK disconnect and transcript-redaction failures follow the same
  primary-error rule; redaction failure alone is fatal, never permission to
  return a successful verdict with unsanitized native state.
  Valid findings are never retried.
  When quota rotation starts a new SDK route or falls back to OMP, route entry
  rebuilds provenance from explicitly owned run metadata, not a completion-field
  denylist. Unknown completion fields cannot leak into a successor; prior route
  outcomes remain. Each route retains only its lifecycle-owned private HOME and
  run metadata. Every attempt deletes its private SDK transcripts and OMP
  agent/blob state after retaining redacted event/image evidence; the aggregate
  retries any incomplete removal. Native session IDs remain historical
  provenance, not standalone CLI resume recipes after cleanup.
- Structured operation logs and span events record credential decisions (safe
  IDs/counts), SDK route starts, quota unavailability and OMP fallback reasons.
  Logs also record broker readiness and terminal outcome or original failure
  category; redacting a provider exception must not collapse its structured
  category to `RuntimeError`. Keys/tokens, environment maps and unredacted
  exceptions are never logged or retained. Eval identities record runtime versions and
  each attempt's actual transport provenance; SDK descriptors are not CLI argv.
  Descriptor config/schema paths must match the staged cwd-local inputs; a
  mismatched recorded path fails before submitting a provider request.
  Each retained `native-events.jsonl` is SHA-256/count-bound to its invocation.
  Eval parses every JSONL record as an object envelope with object `native_event`;
  indexes must belong to started routes, agree with normalized-event route
  boundaries and cover successful/provider-event routes. Failures before the
  first provider event need no native records. Validation remains offline:
  `CredentialPool.redact` checks explicitly known environment credential values
  without opening credential stores; arbitrary unknown-secret detection is not
  claimed. Digests catch later injection, truncation and substitution.
  SDK provenance records the effective isolation options in `sdk_isolation`
  (tools, permission mode, setting sources and strict MCP configuration).
  Both transports record `resolved_model` as a provider/id object; the SDK
  provider is `anthropic`.
  Successful OMP evidence records `omp_effective_options`: actual argv, parsed
  overlay JSON, actual `get_state` system-prompt parts and sorted tools, and
  actual cwd. Evaluation independently checks the isolation flags and overlay,
  runtime context/tools, private-HOME cwd and session containment, nonempty valid
  persisted image digests, and completed shutdown. `omp_prompt` and
  `omp_prompt_sha256` bind the exact submitted message, including its appended
  JSON schema, not just the rubric. These completion requirements apply
  to successful invocations; failed startup/attempt history remains usable
  without pretending completion evidence exists.
  OMP has no constrained decoding. When its final text fails the verdict
  extractor's own parser or the supplied JSON schema, the transport sends at
  most two correction prompts in the same session. Each quotes the error and
  asks for only the corrected JSON object: same content, no new findings, no
  tool calls. `omp_repair_turns` records each error and a
  `machinist_review.omp_repair_turn` span event marks it. Once a correction is
  requested, any tool call event fails the attempt, including trailing events
  read by later control requests or the shutdown drain, so corrections never
  add sheet evidence. The result event and verdict are the final text;
  validators are unchanged, so text still invalid after two corrections fails
  exactly as before.
  The pinned SDK package/version is mandatory. OMP is an optional fallback for
  SDK runs: a missing executable or failed, empty, timed-out or OS-error
  `omp --version` probe does not prevent SDK execution. Runtime identity records
  the explicit probe outcome (and exit code when available), not raw failed-probe
  output or exception text that could leak secrets. An executed fallback still
  fails normally if OMP is unavailable. This transport policy does not regroup
  project dependencies or change dependency-group installation semantics.
  The cache key identifies the SDK-first/OMP-fallback **routing policy**, not a
  quota-dependent route selected in advance. The canonical cached result records
  the route actually used and its per-attempt provenance, which adopters retain;
  it does not claim SDK and OMP are identical inference harnesses.
  Review-verdict inputs exclude repository-root `pyproject.toml` and `uv.lock`:
  a dependency release changes the transport, not the verdict's inputs (#2882).
  SDK-only run identity excludes optional OMP version probes; diagnostics remain
  in aggregate `runtime_probes`. An actual OMP route's recorded version must
  match a successful current probe before reuse. An unavailable cached OMP probe
  stops clearly without issuing paid reruns; a changed successful version
  invalidates the evidence.
- Claude multi-run reviews use **initial-request staggering, then concurrent
  continuation**: `r1` starts alone; the other isolated runs start after its
  first real positive-usage provider assistant response, while `r1` continues.
  Initialization, MCP readiness, diagnostics, synthetic/API errors and zero-usage
  events do not release the followers; the first assistant event's partial
  output count is not a completed review. If `r1` terminates before responding,
  including exhausted retries or timeout, followers still run under the existing
  partial-failure policy, without claiming a warmed cache. Each run keeps its
  own neutral cwd and fresh session UUID, the same frozen sheets, rubric, model
  and effort, and no shared history. Single-run
  reviews, the judge and the two-run support rule are unchanged.
- The authoritative result is `<name>.aggregate.json` and its companion
  `<name>.aggregate.md`, not an individual run's verdict. `FIX` means at least one
  **confirmed** blocker, over-specification or clarity finding raised by two or
  more runs. Confirmed minor findings, single-run confirmations and rejected
  clusters remain in the report but do not gate. `SHIP`
  means no confirmed gating findings and no aggregate error. If valid runs return zero findings, findings
  adjudication is skipped. The judge schema enumerates the submitted finding
  ids, so a cluster citing any other id is a schema violation (repaired in the
  same OMP session when possible). If all runs fail, or
  the judge fails after retries (including incomplete/duplicate finding
  coverage), the result is `ERROR` and exits nonzero. Partial run failures
  remain visible alongside valid evidence; run reports and isolated judge
  transcripts are retained separately.
- A review counts as a merge gate's visual check only on the exact drawing
  version being merged.

Use `uv run tools/machinist-review-evals/machinist_review_bench.py run --workspace <outside-git-root>
--evals <id-or-name>... --reviewer claude --baseline-ref origin/main` to compare
release-package reviews with the working-tree skill (`with_skill`) and the
baseline skill (`old_skill`); `--ref <git-ref>` pins `with_skill` instead.
Review model and reasoning controls are `--model` and `--effort`.
Use `--baseline-ref none` to run only `with_skill`, without loading or reviewing
the baseline prompt.
Alternatively, `import --workspace <outside-git-root> --evals <id-or-name>...
--config with_skill=<review-directory> --config old_skill=<review-directory>`
enrolls existing reviews without running another reviewer.
A single `--config with_skill=<review-directory>` or
`--config old_skill=<review-directory>` is also allowed; only the supplied
configuration is graded and displayed, with no comparison or delta columns.
Both commands create
an `iteration-N` outside Git, with descriptive eval names and per-configuration
`run-K/outputs/review.json`. Run `grade <iteration-directory>` to grade it.
The grader is currently implemented only for the Codex CLI (`gpt-6.1-sol`,
medium), which is not available, so `grade` cannot run until it gains a Claude
grader ([#3856](https://github.com/pedropaulovc/harmonic-analyzer/issues/3856)); `--grader-model`, `--grader-effort`,
`--grader-timeout` and `--jobs` control grading. Aggregation writes
`benchmark.json`, `benchmark.md`, and `failures.json`; failed assertions retain
their rule, polarity, confidence and grader evidence, with unknown legacy rule
or confidence recorded as `null`. Then run
`view <iteration-directory> --static <output.html>` for the skill-creator
viewer; `--skill-creator-path <checkout>` selects its installation. The bench
viewer includes formatted findings with highlighted rule citations and the
release drawing sheets, with links to full-size sheet images. Omit
`--workspace` to use `$HARMONIC_AGENT_SCRATCHPAD/harmonic-analyzer/machinist-review-evals`,
or, when unset,
`%LOCALAPPDATA%/harmonic-analyzer-agent-scratchpad/harmonic-analyzer/machinist-review-evals`.
The benchmark measures release-package/LLM review regressions; its cases are
`tools/machinist-review-evals/evals.json`.
A case whose drawing was renamed after its release names the current registry
package and the release's PDF basename in `release_pdf`; run and import read
that PDF.
A case whose sheet no published release carries yet sets `release` to
`committed`: its PDF is committed under its registry basename in
`tools/machinist-review-evals/pdf/`, read there in place, and the case's
`expected_output` names the build that produced it.

Regression tests defend observable manufacturing contracts and plausible
failures, not note wording, line counts or mocked API-call sequences. Native
drawing generation verifies persisted dimension values, tolerances, reference
state and required view modes. A finish attachment identifies the controlled
model face and keeps its physical leader landing, not just a non-dangling
transient silhouette. A sheet-derived linear reference reads back a linear
native dimension type before its system value is read as a length.
