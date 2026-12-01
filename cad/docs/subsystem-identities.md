# Subsystem identities

Current part and assembly identities are frozen in [`cad/config/parts/`](../config/parts/) and [`cad/config/assemblies/`](../config/assemblies/). Those registry files own the Number and canonical stem. Build scripts own geometry. [`cad/config/current-identity-map.json`](../config/current-identity-map.json) records the 2026-10-19 cutover to two-digit Numbers and parent-scoped vendor identities, the 2026-10-20 consolidation of repeated supplier SKUs into shared `sh-vn-*` identities, and later dated allocations: `parts_and_assemblies` supplies the active web projection, while `retired_identities` preserves full prior/current identity pairs marked `retired` for historical lookup and permanent Number reservations, not current CAD or API aliases. [`cad/config/identity-migration-map.json`](../config/identity-migration-map.json) keeps the released v39 lookup used by the category cutover at `bfde892a5`. This guide explains all three cutovers and later additions; it does not replace either source of truth.

## Naming and numbering

Use `<prefix>-<descriptive-name>` for native model and exported asset basenames, and `<prefix>_<descriptive_name>` for Python module and doit task stems. Assembly builders and drawing artefacts retain their `_assembly` or `-assembly` suffix. For example, `dt-drive-train.SLDASM` is built by `build_dt_drive_train_assembly.py`; its drawing artefact stem is `dt-drive-train-assembly`.

Drawing Numbers use `MHA-<CATEGORY>-<NN>`, with two-digit sequences. `00` is the category's assembly drawing; fabricated parts start at `01`. HA, CH, DT, FR, MG, MS, PD, PN and SM have assemblies. SH contains fabricated parts and shared vendor parts; it has no assembly. Numbers are stored in the registries, not recalculated when the graph changes. Configuration variants retain their existing qualifiers on the family Number, such as `MHA-DT-03-T012` for a cone-gear configuration: `T012` is a tooth count, not an identity sequence, so it keeps its three digits. Installed channel spring stretch variants retain the unqualified base Number. Named member configurations of a shared vendor part (`InnerLink`, `LeverWire`, `TNut`) are selections within one Number, not qualifiers on it.

Vendor parts are purchased finished parts. Supplier, SKU and commercial-process evidence decides that a part is a vendor part. A vendor part that one assembly uses directly belongs to that assembly. Its stem is the parent assembly's prefix, then `vn`, then the descriptive name, such as `dt-vn-cone-lock-knob`; a name that already began with the parent prefix drops the repeat, so the measuring stick's stop-plate screw is `ms-vn-stop-plate-screw`. Its Number puts `VN` after the parent's category and counts from `50` within that parent: `dt-vn-cone-lock-knob` is `MHA-DT-VN-51`. Containment through a sub-assembly or the top assembly is not direct use.

SH means Shared: one native model per supplier-qualified SKU (supplier plus SKU). A SKU qualifies as Shared when more than one assembly uses it directly, or when its installed members take more than one modelled form, even inside one assembly: the chain's inner and outer links are one SKU used by `pd-paper-drive` alone, and it is Shared. A shared vendor identity is stem `sh-vn-<descriptive-name>`, Number `MHA-SH-VN-<NN>` from `50`, one registry row, one native model and one drawing package. Every consuming assembly references that identity; a parent-scoped copy of a shared SKU is never created, and no compatibility alias or module stands in for a retired parent-scoped identity. A SKU with one installed form used by one assembly stays parent-scoped (`pd-vn-chain-connecting-link`, 6261K108, is the chain's one-form, one-consumer companion). Members of one SKU that differ in form are explicit named configurations of the one shared model; a consumer selects its member configuration explicitly and never relies on the default. Members that share one form use the `Default` configuration. The registry `quantity` of a shared vendor part counts installed member occurrences across the machine, and `configuration_quantities` splits that count per member; neither counts purchase units such as chains, coils or kits, which the drawing package and the supplier evidence disclose separately. Members share one purchase Number; their BOM rows differ by Description. See [Shared vendor families](#shared-vendor-families).

Shared physical dimensions live in pure-data `_mcmaster_<sku>.py` modules and in the shared part's own `sh_vn_<name>_spec.py` (or per-member `sh_vn_<name>_<member>_spec.py`) modules, not in a helper named after one consuming parent.

Shop fixtures, the shop-made tooling that holds or gauges one part while it is machined, carry their parent part's Number plus `-TL-<NN>`, sequenced per parent from `01`: `MHA-DT-03-TL-01` is the cone gear's index plate. The stem is the parent stem plus `-tl-<name>`, such as `dt-cone-gear-tl-index-plate`. Fixture parts never enter a machine assembly or BOM, and the table's part counts exclude them. A fixture kit may have its own TL-numbered assembly, such as `dt-cone-tip-gear-tl-cutter` (`MHA-DT-37-TL-00`, using the `00` assembly convention); it references only its fixture parts and never enters a machine assembly or BOM. A shop tool may also stand alone, with no kit assembly (owner ruling 2026-11-17, #2885, superseding the 2026-10-21 rule that every fixture part belongs to a registered assembly): the coverage contract (`test_part_coverage.py`) keeps tooling out of the machine tree but no longer requires assembly membership. The 18 standalone rocker-arm, pivot-bracket and cone-pivot-post fixtures retired on 2026-10-21 (MHA-CH-06-TL-04, TL-05 and TL-10 through TL-19; MHA-CH-08-TL-01 and TL-02; MHA-DT-05-TL-01 through TL-04) keep their rows below and their Numbers are never reissued; any shop-inventory geometry they kept after retirement is historical, last at `45952b66bc:cad/process/shop/inventory.toml`. Bought finished fixture hardware is modelled only when a fixture kit assembly must run native interference against it; its stem is the fixture parent part's stem plus `-tl-vn-<name>`, and its Number is that part's Number plus `-TL-VN-<NN>`, counted from `50` (`dt-cone-gear-tl-vn-arbor-nut` is `MHA-DT-03-TL-VN-50`).

The rocker arm's oblique trammel jig (`ch-rocker-arm-tl-oblique-jig`, MHA-CH-06-TL-00) was deleted on 2026-11-17 (owner ruling, #2885) with every part only it used: its made parts including the TL-20 base bar and its CAM recipe, its `ch-rocker-arm-tl-vn-*` purchased parts including the rail kit TL-VN-83 and leadscrew kit TL-VN-84, and the tooling-only shared clamping kit `sh-vn-clamping-kit-hardware` (MHA-SH-VN-57). Their rows below are retired and their Numbers are never reissued. Read surviving references to their modules, process plans or sheets as `ebd3bf3b44:<path>`, not as live modules or dependencies.

The 2026-10-21 standalone-tooling retirement removes CAD ownership. The held rocker reference route that kept analytic shop-process checks for the retired risers, shim stacks, filing stand and hub filing kit (`test_process_shop.py` against `cad/process/ch_rocker_arm/plan.toml`) was later deleted with the legacy process plans; its last version is at commit `45952b66bc`. Neither the route nor those checks qualified a physical fixture or machining route. Their historical source is revision `fcfc947c4`, under `cad/scripts/ch_rocker_arm_tl_{riser_block,strap_shim_stack,filing_stand,filing_button,filing_stud}_spec.py` and the corresponding drawing/tests; those are provenance references, not current imports.

Surviving native builders, drawings and specs also cite retired implementations as examples: the outline-template reference sketches and slot marks, the trammel-pivot-plate coordinate mapper and dimension text, `_trammel_block_drawing` edge selector, the trammel-pivot-point angle placement, the filing-stud single-limit setter, the filing-button center-mark audit, the trammel-setting-bar angle orientation, and the cone-post bond-cradle mapper/captions and soft-jaw hole callout. Read each such reference as `fcfc947c4:cad/scripts/<cited module>.py`, not as a live module or dependency. Keeping these historical example comments does not require re-keying every native recipe.

TL-VN-58 to TL-VN-60 are reserved; their Precision Matthews clamping-kit members became configurations of `sh-vn-clamping-kit-hardware` (MHA-SH-VN-57), retired with the jig on 2026-11-17.

Components of a built-up part are the detail parts a finished part may be made from when its own drawing notes permit it (`BUILT_UP_PERMISSION_NOTE` in its notes module). They are ordinary machine parts: each takes the next free Number in its category and its own stem, such as `ch-rocker-hub` (MHA-CH-12) and `ch-rocker-strap` (MHA-CH-13) for the rocker arm MHA-CH-06, and the table's part counts include them. The finished part stays the assembly's part, so a component never enters an assembly or BOM. Its registry row instead names its parent's stem in `component_of`, and the coverage contract (`test_part_coverage.py`) counts it reachable through that parent and refuses a `component_of` parent whose notes do not permit the built-up route. A component's drawing gives it as supplied to the joint; sizes finished after joining print on the parent's drawing only.

| Prefix | Category | Fabricated parts | Vendor parts |
|---|---|---:|---:|
| `ha` / `HA` | Harmonic analyzer | 0 | 0 |
| `ch` / `CH` | Channel | 10 | 5 |
| `dt` / `DT` | Drive train | 37 | 14 |
| `fr` / `FR` | Frame | 5 | 4 |
| `mg` / `MG` | Magnifier | 10 | 4 |
| `pd` / `PD` | Paper drive | 25 | 15 |
| `pn` / `PN` | Pen | 6 | 4 |
| `ms` / `MS` | Measuring stick | 3 | 1 |
| `sm` / `SM` | Summing | 4 | 6 |
| `sh` / `SH` | Shared parts | 2 | 9 |

The vendor column counts machine vendor families. The 2026-10-20 shared-vendor consolidation moved nineteen parent-scoped vendor identities into eight shared ones: CH lost 1 (8 to 7), DT lost 4 (19 to 15), FR lost 1 (5 to 4), MG lost 3 (7 to 4), PD lost 5 (18 to 13), PN lost 1 (8 to 7) and MS lost 1 (2 to 1); SM is unchanged. SH gained seven machine vendor families (MHA-SH-VN-50 to MHA-SH-VN-56) plus one tooling-only family, `sh-vn-clamping-kit-hardware` (MHA-SH-VN-57), which replaced three oblique-jig fixture identities and was never counted as a machine vendor family; it retired with the jig on 2026-11-17. The 2026-10-31 retirement of the MHA-PD-VN-67 pivot shim took PD from 13 to 12. The 2026-11-08 keeper-chain ruling (#2144 item 9.2) retired the MHA-DT-28 anchor eye and the MHA-DT-VN-66 loop link and added the MHA-DT-VN-70 keeper-chain screw: DT parts went from 35 to 34, and DT vendor families stayed at 15. The 2026-11-08 gooseneck ruling (#2144 item 11.4) retired MHA-SM-04 and added the MHA-SM-VN-56 shoulder screw (SM 3 parts, 7 vendor families). The 2026-11-09 spring-hook ruling (#2326) retired the MHA-CH-14 and MHA-SM-VN-55 jam nuts: CH parts went from 13 to 12 and SM vendor families from 7 to 6. The 2026-11-08 gooseneck end-plug rulings (#2315) added the MHA-SM-05 end plug: SM parts went from 3 to 4. The 2026-11-11 bought-pin change (#2339) retired the shop-made MHA-CH-10 rod and MHA-CH-11 bar pivot pins into the `RodPin` and `BarPin` members of one purchased dowel, `sh-vn-pivot-pin` (MHA-SH-VN-58, McMaster 90145A299): CH fabricated parts went from 12 to 10 and SH machine vendor families from 7 to 8. The 2026-11-11 Main ruling on #2409 added the MHA-PD-VN-69 hub key pin and the MHA-PD-VN-70 collar flat pin: PD vendor families went from 13 to 15. The 2026-11-13 platen-rack rulings (#2410) retired the MHA-PD-05 soldered rack and backer and added the MHA-PD-26 feed rack and the MHA-PD-27 bottom guide rail: PD parts went from 23 to 24. The 2026-11-14 rack-screw change (#2410) put the same McMaster 91794A055 #0-80 x 1/4 fillister in a second modelled form, so the MHA-PD-VN-55 disc screws retired into the `DiscScrew` member of the shared `sh-vn-fillister-screw-91794a055` (MHA-SH-VN-59), beside its `RackScrew` member: PD vendor families went from 15 to 14 and SH machine vendor families from 8 to 9.
The 2026-11-18 floating-rocker ruling (#3114) retired the MHA-CH-VN-54 rocker bank spring and the MHA-CH-VN-56 rocker thrust washer: CH vendor families went from 7 to 5.
The 2026-11-20 owner ruling on #2425 ("Variant of C ; I noticed there was a missing screw and an extra pin in current design; updated: C:\Users\pedro\Downloads\TransgearArmPlate.png") added the MHA-PD-28 knob bush, pressed into the flat MHA-PD-19 plate, and the MHA-PD-VN-71 knob cup screw, and retired the MHA-PD-VN-62 knob cup spring pin: PD parts went from 24 to 25, and PD vendor families stayed at 14.
The 2026-11-26 owner ruling on #3738 moved the four MHA-PD-26 rack screws from 1/4 in 91794A055 (`sh-vn-fillister-screw-91794a055` `RackScrew`) to 1/2 in McMaster 91794A060 (`pd-vn-feed-rack-screw`, MHA-PD-VN-72), leaving `sh-vn-fillister-screw-91794a055` (MHA-SH-VN-59) with the three cut-to-fit disc screws: PD vendor families went from 14 to 15 and SH vendor families stayed at 9.
The 2026-11-29 owner ruling (operation video 4/4 at 9:30) replaced the single rear-driven #8-32 hanger screw and double nuts (`pn-vn-hanger-screw` MHA-PN-VN-50, `pn-vn-pen-hanger-nut` MHA-PN-VN-54, `pn-vn-pen-hanger-jam-nut` MHA-PN-VN-55) with two front-driven shared #4-40 fillister screws (`sh-vn-fillister-screw-90280a108` MHA-SH-VN-52) and two vertically stacked shop-made 1/16 alignment pins (`pn-pen-hanger-pin` MHA-PN-08): PN fabricated parts went from 5 to 6 and PN vendor families went from 7 to 4.

SH contains fabricated parts used directly by several assemblies, currently the front and back column clamps, `sh-column-clamp-front` (MHA-SH-01) and `sh-column-clamp-back` (MHA-SH-02), and the shared vendor parts listed under [Shared vendor families](#shared-vendor-families). Each keeps one shared identity. The wheel axle nut, `mg-vn-wheel-axle-nut`, is a vendor part by commercial-process evidence. HA holds the top assembly only: its two former parts, the measuring stick and its stop, moved into the MS category on 2026-10-09 when the stop was re-derived as a block, a plate and stock screws inside their own `ms-measuring-stick` sub-assembly.

Purchased ANSI #25 inner and outer chain links (configurations of `sh-vn-chain-link`), the connecting link `pd-vn-chain-connecting-link` and finished ISO 2338 m6 crank
hub dowel stock are vendor parts, including cut-to-length modifications. Pins machined
from raw drill rod remain owned by their subsystem.

Doit selection uses the underscore stem:

```powershell
uv run python -m doit part:dt_cone_gear
uv run python -m doit part:dt_vn_cone_lock_knob
uv run python -m doit part:sh_vn_chain_link
uv run python -m doit assembly:pd_paper_drive
uv run python -m doit drawing:dt_drive_train_assembly
```
Drawing registry lookups use the underscore task name, for example
`DRAWINGS_BY_NAME["dt_crankshaft"]`. The dashed `artifact_stem`
(`dt-crankshaft`) names exported files; it is not a registry key or alias.


Follow [BUILDING.md](BUILDING.md) and [the farm-build contract](../../DEVELOPING.md#farm-builds-farm_buildpy) for executor and launch requirements. Geometric API names, features, sketches, dimensions, mate labels and machine-configuration concepts are unchanged by this naming policy.

Assembly saves and refreshes stamp the Number from the assembly's own YAML
contract. Each part's frozen registry row, selected by canonical `part_name`,
owns its Number; a consumer depends only on its own row.
Configuration variants retain their qualified drawing Numbers; family grouping
does not replace them.
Assembly `00` Numbers are assembly references, not part Numbers.

Assembly `allowed_free_stems` and `required_free_stems` lists use canonical
registered part stems, including vendor families coupled to moving components.
The material palette's `casting_green_parts` list uses those same canonical
part identities; the domain grouping and operational DOF counts are unchanged.
The current top-level assembly BOM path is
`cad/out/ha-harmonic-analyzer-bom.csv`; older BOM paths in dated evidence are
historical provenance, not current output aliases.

Drawing callouts retain complete category-qualified Numbers and process
information; do not abbreviate Numbers in cross-part callouts.
Per-configuration Gear Data and linked Manufacturing or Installation Notes
retain their complete mate identifiers.

## Drawing package layout

Wrap complete category-qualified Numbers and sheet references as indivisible
units; restore ordinary spaces in printed text. A continuation must not look
like a new numbered assembly step.

Compact part-note fields retain complete Numbers, fit limits, setup conditions
and operation counts when instructions are rewrapped or shortened. Include the
full mating Number in a dimension callout's clearance envelope; reposition
the callout within its existing field when wrapping alone is insufficient.

The package recipes own sheet counts and locations:

- [`draw_dt_drive_train_assembly.py`](../scripts/draw_dt_drive_train_assembly.py)
  retains sheets 1-10 and appends sheet 11 for assembly continuations. Its
  local BOM uses a 48 mm Number column and a 118 mm description column in two
  190 mm pieces. The reference isometric and scale metadata occupy separate
  fields below the first piece.
- [`draw_pd_paper_drive_assembly.py`](../scripts/draw_pd_paper_drive_assembly.py)
  retains sheets 1-7 and appends sheet 8 for the complete BOM. Its 48 mm Number
  column and 118 mm description column form two 190 mm pieces, split using
  rebuilt native row heights. Every instruction sheet has a reference model
  view for title-block property links.
- [`draw_ch_channel_assembly.py`](../scripts/draw_ch_channel_assembly.py)
  retains its four sheets and complete parent-scoped vendor Numbers. On sheet 2,
  the exploded-view caption follows the rebuilt native BOM bottom, including
  wrapped rows, not an estimated row pitch. Its actual native note
  extent must leave at least 4 mm below the table and remain clear of the border
  and title block, including after the final rebuild.
- [`ha_harmonic_analyzer_assembly_sheet.py`](../scripts/ha_harmonic_analyzer_assembly_sheet.py)
  identifies MHA-MG-00 as the clamp hardware supplier and MHA-PN-00 as the
  pen-wire supplier, not MG's same-stock lever wire. Their subassembly BOMs
  remain the parts/quantity authority; HA adds no duplicate rows or balloons.

Earlier selected-image page indices remain unchanged. Native note extents,
table growth and view outlines still determine containment; offline wrapping
budgets do not replace the native audit or complete-package visual review.



## Historical evidence

Dated reports, released packages, raw logs, source quotations and user-authored bench entries retain the identifiers, snapshot URLs and checksums they recorded. Their identifiers come from one of four epochs:

- v39 release identifiers: unprefixed stems with `MHA-NNN` part and `MHA-ANN` assembly Numbers, recorded in `identity-migration-map.json`.
- Category identifiers, current from `bfde892a5` (2026-10-02) until 2026-10-19: prefixed stems, three-digit `MHA-<CATEGORY>-<NNN>` Numbers such as `MHA-DT-005` and `MHA-DT-005-TL-01`, assembly Numbers ending `000`, and one machine-wide vendor category with `vn-` stems and `MHA-VN-<NNN>` Numbers.
- Two-digit parent-scoped identifiers, current from 2026-10-19 until 2026-10-20: as described above, but with every vendor family parent-scoped, so one repeated SKU had one `<parent>-vn-` identity per consuming assembly (`dt-vn-fillister-screw` MHA-DT-VN-50, `fr-vn-fillister-screw` MHA-FR-VN-50, `pd-vn-fillister-screw` MHA-PD-VN-52) and the chain, wire and clamping-kit members were separate identities. Only the nineteen identities in the [shared vendor transition table](#shared-vendor-families) belong to this epoch; every other two-digit identity is unchanged and current.
- Current identifiers, from 2026-10-20, as described above, with repeated SKUs shared under SH.

Read older identifiers through the table below when locating a current model. Current instructions, registry references, commands and asset links use current identities. A migration notice on a historical document does not change the evidence or certify it against the current model.

## Identity migration table

The table translates every v39 and category identity to its current identity or reserved Number, including retired families, shop fixtures and assemblies; a reserved Number does not make a retired family current. The v39 and category columns are lookup keys for historical evidence, not supported aliases for current commands or files. The 18 standalone tooling families retired on 2026-10-21 live only in the current map's `retired_identities`, outside the active `parts_and_assemblies` and web projection. Historical release comparisons deliberately consume both collections, rejecting undeclared duplicate stems or Numbers across their union; current projection validation rejects active/reserved collisions and reappearing retired registries. A family created after the v39 release has no v39 stem or Number (—). A category vendor family that several assemblies used directly now has one row, resolving to the shared `sh-vn-` identity; its earlier parent-scoped two-digit identities are in the [shared vendor transition table](#shared-vendor-families). Where several category families converged on one shared identity (the chain links, the wire forms, the three 90280A108 screws, the kit members), the current cells name the member configuration. Every other category Number maps to the same sequence written with two digits: MHA-DT-005 is now MHA-DT-05, MHA-DT-000 is MHA-DT-00 and MHA-CH-006-TL-000 is MHA-CH-06-TL-00.

Retired Numbers keep their rows here for historical lookup and are never reissued; a retired machine or fixture Number stays reserved in its two-digit form. MHA-PD-21 `pd-latch-hook-bracket` (category MHA-PD-021, v39 MHA-170) and the category vendor family `vn-latch-hook-rivet` (MHA-VN-045, v39 MHA-175) have no registry, builder or drawing: the one-piece formed latch hook MHA-PD-14 `pd-latch-hook` replaces the bracket, its rivets and the old riveted strip, and screws to the support bar with two MHA-SH-VN-52 `sh-vn-fillister-screw-90280a108` screws (formerly MHA-PD-VN-59). The old 1/2-inch `vn-knife-hanger-washer` (MHA-VN-026, v39 MHA-131) remains retired. The #10 18-8 washer that replaced it took the new category Number MHA-VN-060 under the same functional stem and is now `sm-vn-knife-hanger-washer`, MHA-SM-VN-54; it did not revive VN-026. `sm-vn-knife-hanger-stud` (MHA-SM-VN-52, category MHA-VN-024) keeps the drawing title **Bolt**; it is made by cutting #10-24 hex-head stock 92314A253 and is seated on the new washer on the MHA-FR-02 faced top. The former #6 socket-head/counterbore-floor route is obsolete. The category vendor family `vn-transgear-collar-cross-pin` (MHA-VN-037, v39 MHA-154) is retired: the true D-bore of the MHA-PD-22 drive collar carries the torque on the knob shaft's D-flat, so no front cross-pin remains. MHA-PN-03 `pn-pen-marker` (category MHA-PN-003, v39 MHA-050) is retired: the pen is a purchased Sharpie Fine Point, `pn-vn-pen-marker` MHA-PN-VN-56, not a turned brass barrel. Retired category vendor Numbers (MHA-VN-008, MHA-VN-026, MHA-VN-037 and MHA-VN-045) have no current form.

The measuring-stick cutover is recorded here and in the current registries, not in the sealed release identity map: `ha-measuring-stick` MHA-HA-001 became `ms-stick` MHA-MS-001 and `ha-measuring-stick-stop` MHA-HA-002 became `ms-stop-block` MHA-MS-002 on 2026-10-09, so the `measuring-stick` rows below carry their MS category Numbers, and the HA part Numbers (MHA-HA-01 and MHA-HA-02 in two-digit form) are never reissued. `cad/config/identity-migration-map.json` retains its released v39 bytes for provenance and release pairing; the v39 web model keeps its release-pinned identities until the next model release.

| Kind | v39 stem | v39 Number | Category stem | Category Number | Current stem | Current Number |
|---|---|---|---|---|---|---|
| part | `measuring-stick` | MHA-046 | `ms-stick` | MHA-MS-001 | `ms-stick` | MHA-MS-01 |
| part | `measuring-stick-stop` | MHA-122 | `ms-stop-block` | MHA-MS-002 | `ms-stop-block` | MHA-MS-02 |
| part | — | — | `ms-stop-plate` | MHA-MS-003 | `ms-stop-plate` | MHA-MS-03 |
| part | `amplitude-bar` | MHA-003 | `ch-amplitude-bar` | MHA-CH-001 | `ch-amplitude-bar` | MHA-CH-01 |
| part | `channel-lever` | MHA-009 | `ch-channel-lever` | MHA-CH-002 | `ch-channel-lever` | MHA-CH-02 |
| part | `connecting-rod` | MHA-017 | `ch-connecting-rod` | MHA-CH-003 | `ch-connecting-rod` | MHA-CH-03 |
| part | `fulcrum-shaft` | MHA-031 | `ch-fulcrum-shaft` | MHA-CH-004 | `ch-fulcrum-shaft` | MHA-CH-04 |
| part | `pivot-shaft` | MHA-065 | `ch-pivot-shaft` | MHA-CH-005 | `ch-pivot-shaft` | MHA-CH-05 |
| part | `rocker-arm` | MHA-071 | `ch-rocker-arm` | MHA-CH-006 | `ch-rocker-arm` | MHA-CH-06 |
| part | `fulcrum-keeper` | MHA-120 | `ch-fulcrum-keeper` | MHA-CH-007 | `ch-fulcrum-keeper` | MHA-CH-07 |
| part | `pivot-bracket` | MHA-123 | `ch-pivot-bracket` | MHA-CH-008 | `ch-pivot-bracket` | MHA-CH-08 |
| retired part | `rocker-thrust-washer` | MHA-148 | `ch-rocker-thrust-washer` | MHA-CH-009 | — | MHA-CH-09 (retired; never reissued) |
| retired part | — | — | `ch-rod-pivot-pin` | MHA-CH-010 | — (replaced by the purchased dowel `sh-vn-pivot-pin` `RodPin`, MHA-SH-VN-58) | MHA-CH-10 (retired 2026-11-11; never reissued) |
| retired part | — | — | `ch-bar-pivot-pin` | MHA-CH-011 | — (replaced by the purchased dowel `sh-vn-pivot-pin` `BarPin`, MHA-SH-VN-58) | MHA-CH-11 (retired 2026-11-11; never reissued) |
| retired part | — | — | `ch-anchor-jam-nut` | MHA-CH-014 | — | MHA-CH-14 (retired 2026-11-09; never reissued) |
| part | — | — | `ch-rocker-hub` | MHA-CH-012 | `ch-rocker-hub` | MHA-CH-12 |
| part | — | — | `ch-rocker-strap` | MHA-CH-013 | `ch-rocker-strap` | MHA-CH-13 |
| part | `alignment-pinion` | MHA-002 | `dt-alignment-pinion` | MHA-DT-001 | `dt-alignment-pinion` | MHA-DT-01 |
| part | `arbor-pedestal` | MHA-004 | `dt-arbor-pedestal` | MHA-DT-002 | `dt-arbor-pedestal` | MHA-DT-02 |
| part | `cone-gear` | MHA-013 | `dt-cone-gear` | MHA-DT-003 | `dt-cone-gear` | MHA-DT-03 |
| part | `cone-gear-shaft` | MHA-014 | `dt-cone-gear-shaft` | MHA-DT-004 | `dt-cone-gear-shaft` | MHA-DT-04 |
| part | `cone-pivot-post` | MHA-016 | `dt-cone-pivot-post` | MHA-DT-005 | `dt-cone-pivot-post` | MHA-DT-05 |
| part | `crank-arm` | MHA-020 | `dt-crank-arm` | MHA-DT-006 | `dt-crank-arm` | MHA-DT-06 |
| part | `crank-drive-gear` | MHA-021 | `dt-crank-drive-gear` | MHA-DT-007 | `dt-crank-drive-gear` | MHA-DT-07 |
| part | `crank-handle` | MHA-022 | `dt-crank-handle` | MHA-DT-008 | `dt-crank-handle` | MHA-DT-08 |
| part | `crank-pin` | MHA-024 | `dt-crank-pin` | MHA-DT-009 | `dt-crank-pin` | MHA-DT-09 |
| part | `crank-pinion` | MHA-025 | `dt-crank-pinion` | MHA-DT-010 | `dt-crank-pinion` | MHA-DT-10 |
| part | `crankshaft` | MHA-026 | `dt-crankshaft` | MHA-DT-011 | `dt-crankshaft` | MHA-DT-11 |
| part | `cylinder-gear` | MHA-027 | `dt-cylinder-gear` | MHA-DT-012 | `dt-cylinder-gear` | MHA-DT-12 |
| part | `cylinder-gear-shaft` | MHA-028 | `dt-cylinder-gear-shaft` | MHA-DT-013 | `dt-cylinder-gear-shaft` | MHA-DT-13 |
| part | `pinion-bracket` | MHA-056 | `dt-pinion-bracket` | MHA-DT-014 | `dt-pinion-bracket` | MHA-DT-14 |
| part | `pinion-handle` | MHA-058 | `dt-pinion-handle` | MHA-DT-015 | `dt-pinion-handle` | MHA-DT-15 |
| part | `pinion-lever` | MHA-059 | `dt-pinion-lever` | MHA-DT-016 | `dt-pinion-lever` | MHA-DT-16 |
| part | `pinion-lift-rod` | MHA-060 | `dt-pinion-lift-rod` | MHA-DT-017 | `dt-pinion-lift-rod` | MHA-DT-17 |
| part | `pinion-pivot-block` | MHA-061 | `dt-pinion-pivot-block` | MHA-DT-018 | `dt-pinion-pivot-block` | MHA-DT-18 |
| part | `pinion-pivot-shaft` | MHA-062 | `dt-pinion-pivot-shaft` | MHA-DT-019 | `dt-pinion-pivot-shaft` | MHA-DT-19 |
| part | `cone-swing-platform` | MHA-091 | `dt-cone-swing-platform` | MHA-DT-020 | `dt-cone-swing-platform` | MHA-DT-20 |
| part | `cone-tip-block` | MHA-092 | `dt-cone-tip-block` | MHA-DT-021 | `dt-cone-tip-block` | MHA-DT-21 |
| part | `pinion-arbor` | MHA-102 | `dt-pinion-arbor` | MHA-DT-022 | `dt-pinion-arbor` | MHA-DT-22 |
| part | `pinion-cam` | MHA-104 | `dt-pinion-cam` | MHA-DT-023 | `dt-pinion-cam` | MHA-DT-23 |
| part | `pinion-spring` | MHA-114 | `dt-pinion-spring` | MHA-DT-024 | `dt-pinion-spring` | MHA-DT-24 |
| part | `pinion-cam-pin` | MHA-116 | `dt-pinion-cam-pin` | MHA-DT-025 | `dt-pinion-cam-pin` | MHA-DT-25 |
| part | `cylinder-end-disc` | MHA-121 | `dt-cylinder-end-disc` | MHA-DT-026 | `dt-cylinder-end-disc` | MHA-DT-26 |
| part | `crank-pin-ring` | MHA-128 | `dt-crank-pin-ring` | MHA-DT-027 | `dt-crank-pin-ring` | MHA-DT-27 |
| retired part | `crank-pin-eye` | MHA-130 | `dt-crank-pin-eye` | MHA-DT-028 | — | MHA-DT-28 (retired 2026-11-08; never reissued) |
| part | `crank-pinion-pin` | MHA-134 | `dt-crank-pinion-pin` | MHA-DT-029 | `dt-crank-pinion-pin` | MHA-DT-29 |
| part | `pinion-lever-pin` | MHA-135 | `dt-pinion-lever-pin` | MHA-DT-030 | `dt-pinion-lever-pin` | MHA-DT-30 |
| part | `crank-hub` | MHA-137 | `dt-crank-hub` | MHA-DT-031 | `dt-crank-hub` | MHA-DT-31 |
| part | `crank-hub-pin` | MHA-138 | `vn-crank-hub-pin` | MHA-VN-029 | `dt-vn-crank-hub-pin` | MHA-DT-VN-59 |
| part | `crank-handle-pivot-screw` | MHA-139 | `dt-crank-handle-pivot-screw` | MHA-DT-032 | `dt-crank-handle-pivot-screw` | MHA-DT-32 |
| part | `pinion-arbor-collar` | MHA-144 | `dt-pinion-arbor-collar` | MHA-DT-033 | `dt-pinion-arbor-collar` | MHA-DT-33 |
| part | `crank-handle-ferrule` | MHA-152 | `dt-crank-handle-ferrule` | MHA-DT-034 | `dt-crank-handle-ferrule` | MHA-DT-34 |
| part | `crank-handle-butt-cup` | MHA-153 | `dt-crank-handle-butt-cup` | MHA-DT-035 | `dt-crank-handle-butt-cup` | MHA-DT-35 |
| retired part | `crank-seat-washer` | MHA-172 | `dt-crank-seat-washer` | MHA-DT-036 | — | MHA-DT-36 (retired; never reissued) |
| part | — | — | — | — | `dt-cone-tip-gear` | MHA-DT-37 |
| part | — | — | — | — | `dt-cone-tip-bushing` | MHA-DT-38 |
| part | — | — | — | — | `dt-cone-tip-end-screw` | MHA-DT-39 |
| part | `harmonic-base` | MHA-035 | `fr-harmonic-base` | MHA-FR-001 | `fr-harmonic-base` | MHA-FR-01 |
| part | `top-frame` | MHA-077 | `fr-top-frame` | MHA-FR-002 | `fr-top-frame` | MHA-FR-02 |
| part | `tube-frame` | MHA-083 | `fr-tube-frame` | MHA-FR-003 | `fr-tube-frame` | MHA-FR-03 |
| part | `nameplate` | MHA-086 | `fr-nameplate` | MHA-FR-004 | `fr-nameplate` | MHA-FR-04 |
| part | `rocker-arm-support` | MHA-089 | `fr-rocker-arm-support` | MHA-FR-005 | `fr-rocker-arm-support` | MHA-FR-05 |
| part | `magnifying-bracket` | MHA-041 | `mg-magnifying-bracket` | MHA-MG-001 | `mg-magnifying-bracket` | MHA-MG-01 |
| part | `magnifying-clamp` | MHA-042 | `mg-magnifying-clamp` | MHA-MG-002 | `mg-magnifying-clamp` | MHA-MG-02 |
| part | `magnifying-lever` | MHA-043 | `mg-magnifying-lever` | MHA-MG-003 | `mg-magnifying-lever` | MHA-MG-03 |
| part | `magnifying-vertical-rod` | MHA-044 | `mg-magnifying-vertical-rod` | MHA-MG-004 | `mg-magnifying-vertical-rod` | MHA-MG-04 |
| part | `magnifying-wheel` | MHA-045 | `mg-magnifying-wheel` | MHA-MG-005 | `mg-magnifying-wheel` | MHA-MG-05 |
| part | `output-fixture` | MHA-047 | `mg-output-fixture` | MHA-MG-006 | `mg-output-fixture` | MHA-MG-06 |
| part | `wheel-axle` | MHA-084 | `mg-wheel-axle` | MHA-MG-007 | `mg-wheel-axle` | MHA-MG-07 |
| part | `wheel-bar` | MHA-085 | `mg-wheel-bar` | MHA-MG-008 | `mg-wheel-bar` | MHA-MG-08 |
| retired part | `lever-wire` | MHA-115 | `mg-lever-wire` | MHA-MG-009 | — (replaced by the purchased wire, now `sh-vn-music-wire` `LeverWire`, MHA-SH-VN-56) | MHA-MG-09 (retired; never reissued) |
| part | — | — | `mg-wheel-drum` | MHA-MG-010 | `mg-wheel-drum` | MHA-MG-10 |
| part | — | — | `mg-wheel-axle-spacer` | MHA-MG-011 | `mg-wheel-axle-spacer` | MHA-MG-11 |
| part | `chain-inner-link` | MHA-006 | `vn-chain-inner-link` | MHA-VN-002 | `sh-vn-chain-link` (`InnerLink`) | MHA-SH-VN-50 |
| part | `chain-outer-link` | MHA-007 | `vn-chain-outer-link` | MHA-VN-003 | `sh-vn-chain-link` (`OuterLink`) | MHA-SH-VN-50 |
| retired part | `chain-sprocket` | MHA-008 | `pd-chain-sprocket` | MHA-PD-001 | — | MHA-PD-01 (retired; never reissued) |
| part | `platen` | MHA-066 | `pd-platen` | MHA-PD-002 | `pd-platen` | MHA-PD-02 |
| part | `platen-clip` | MHA-067 | `pd-platen-clip` | MHA-PD-003 | `pd-platen-clip` | MHA-PD-03 |
| part | `platen-paper` | MHA-068 | `pd-platen-paper` | MHA-PD-004 | `pd-platen-paper` | MHA-PD-04 |
| retired part | `platen-rack` | MHA-069 | `pd-platen-rack` | MHA-PD-005 | — (replaced by the screwed `pd-feed-rack`, MHA-PD-26) | MHA-PD-05 (retired 2026-11-13; never reissued) |
| part | `rack-pinion` | MHA-070 | `pd-rack-pinion` | MHA-PD-006 | `pd-rack-pinion` | MHA-PD-06 |
| part | `support-bar` | MHA-074 | `pd-support-bar` | MHA-PD-007 | `pd-support-bar` | MHA-PD-07 |
| part | `transgear-knob-shaft` | MHA-078 | `pd-transgear-knob-shaft` | MHA-PD-008 | `pd-transgear-knob-shaft` | MHA-PD-08 |
| part | `transgear-removable` | MHA-081 | `pd-transgear-removable` | MHA-PD-009 | `pd-transgear-removable` | MHA-PD-09 |
| part | `transgear-feed-pinion` | MHA-110 | `pd-transgear-feed-pinion` | MHA-PD-010 | `pd-transgear-feed-pinion` | MHA-PD-10 |
| part | `platen-guide` | MHA-111 | `pd-platen-guide` | MHA-PD-011 | `pd-platen-guide` | MHA-PD-11 |
| part | `guide-lock` | MHA-112 | `pd-guide-lock` | MHA-PD-012 | `pd-guide-lock` | MHA-PD-12 |
| part | `transgear-thumbnut` | MHA-126 | `pd-transgear-thumbnut` | MHA-PD-013 | `pd-transgear-thumbnut` | MHA-PD-13 |
| part | `latch-hook` | MHA-127 | `pd-latch-hook` | MHA-PD-014 | `pd-latch-hook` | MHA-PD-14 |
| part | `transgear-knob-thrust-ring` | MHA-156 | `pd-transgear-knob-thrust-ring` | MHA-PD-015 | `pd-transgear-knob-thrust-ring` | MHA-PD-15 |
| part | `transgear-knob-cup` | MHA-157 | `pd-transgear-knob-cup` | MHA-PD-016 | `pd-transgear-knob-cup` | MHA-PD-16 |
| part | `transgear-disc-hub` | MHA-159 | `pd-transgear-disc-hub` | MHA-PD-017 | `pd-transgear-disc-hub` | MHA-PD-17 |
| part | `transgear-arm` | MHA-164 | `pd-transgear-arm` | MHA-PD-018 | `pd-transgear-arm` | MHA-PD-18 |
| part | `transgear-arm-plate` | MHA-165 | `pd-transgear-arm-plate` | MHA-PD-019 | `pd-transgear-arm-plate` | MHA-PD-19 |
| part | `transgear-pivot-spacer` | MHA-167 | `pd-transgear-pivot-spacer` | MHA-PD-020 | `pd-transgear-pivot-spacer` | MHA-PD-20 |
| retired part | `latch-hook-bracket` | MHA-170 | `pd-latch-hook-bracket` | MHA-PD-021 | — | MHA-PD-21 (retired; never reissued) |
| part | `transgear-drive-collar` | MHA-177 | `pd-transgear-drive-collar` | MHA-PD-022 | `pd-transgear-drive-collar` | MHA-PD-22 |
| part | `transgear-pin` | MHA-179 | `pd-transgear-pin` | MHA-PD-023 | `pd-transgear-pin` | MHA-PD-23 |
| part | `transgear-rear-bushing` | MHA-180 | `pd-transgear-rear-bushing` | MHA-PD-024 | `pd-transgear-rear-bushing` | MHA-PD-24 |
| part | `transgear-front-bushing` | MHA-181 | `pd-transgear-front-bushing` | MHA-PD-025 | `pd-transgear-front-bushing` | MHA-PD-25 |
| part | `pen-frame` | MHA-048 | `pn-pen-frame` | MHA-PN-001 | `pn-pen-frame` | MHA-PN-01 |
| part | `pen-hanger` | MHA-049 | `pn-pen-hanger` | MHA-PN-002 | `pn-pen-hanger` | MHA-PN-02 |
| retired part | `pen-marker` | MHA-050 | `pn-pen-marker` | MHA-PN-003 | — (replaced by `pn-vn-pen-marker`, MHA-PN-VN-56) | MHA-PN-03 (retired; never reissued) |
| part | `pen-rod` | MHA-051 | `pn-pen-rod` | MHA-PN-004 | `pn-pen-rod` | MHA-PN-04 |
| part | `pen-v-block` | MHA-053 | `pn-pen-v-block` | MHA-PN-005 | `pn-pen-v-block` | MHA-PN-05 |
| retired part | `pen-wire` | MHA-100 | `pn-pen-wire` | MHA-PN-006 | — (replaced by the purchased wire, now `sh-vn-music-wire` `PenWire`, MHA-SH-VN-56) | MHA-PN-06 (retired; never reissued) |
| part | — | — | `pn-pen-adjust-screw` | MHA-PN-007 | `pn-pen-adjust-screw` | MHA-PN-07 |
| new part (2026-11-29) | — | — | — | — | `pn-pen-hanger-pin` | MHA-PN-08 |
| part | `gooseneck` | MHA-032 | `sm-gooseneck` | MHA-SM-001 | `sm-gooseneck` | MHA-SM-01 |
| part | `knife-mount` | MHA-037 | `sm-knife-mount` | MHA-SM-002 | `sm-knife-mount` | MHA-SM-02 |
| part | `summing-lever` | MHA-073 | `sm-summing-lever` | MHA-SM-003 | `sm-summing-lever` | MHA-SM-03 |
| retired part | — | — | `sm-gooseneck-spring-screw` | MHA-SM-004 | — (replaced by the purchased `sm-vn-gooseneck-shoulder-screw`, MHA-SM-VN-56) | MHA-SM-04 (retired 2026-11-08; never reissued) |
| part | — | — | — | — | `sm-gooseneck-end-plug` | MHA-SM-05 |
| part | `boss-hook` | MHA-005 | `vn-boss-hook` | MHA-VN-001 | `sm-vn-boss-hook` | MHA-SM-VN-50 |
| part | `channel-spring-installed` | MHA-011 | `vn-channel-spring-installed` | MHA-VN-004 | `ch-vn-channel-spring-installed` | MHA-CH-VN-50 |
| part | `counter-spring` | MHA-019 | `vn-counter-spring` | MHA-VN-005 | `sm-vn-counter-spring` | MHA-SM-VN-51 |
| part | `fillister-screw` | MHA-030 | `vn-fillister-screw` | MHA-VN-006 | `sh-vn-brass-fillister-screw` | MHA-SH-VN-51 |
| retired vendor part | `hanger-screw` | MHA-034 | `vn-hanger-screw` | MHA-VN-007 | — (replaced by 2× `sh-vn-fillister-screw-90280a108`, MHA-SH-VN-52) | MHA-PN-VN-50 (retired 2026-11-29; never reissued) |
| retired part | `hex-bolt` | MHA-036 | `vn-hex-bolt` | MHA-VN-008 | — | — (retired; MHA-VN-008 never reissued) |
| part | `lag-screw` | MHA-039 | `vn-lag-screw` | MHA-VN-009 | `fr-vn-lag-screw` | MHA-FR-VN-51 |
| part | `pen-set-screw` | MHA-052 | `vn-pen-set-screw` | MHA-VN-010 | `pn-vn-pen-set-screw` | MHA-PN-VN-51 |
| part | `thumb-screw` | MHA-075 | `vn-thumb-screw` | MHA-VN-011 | `sh-vn-thumb-screw` | MHA-SH-VN-55 |
| part | `spring-hook` | MHA-090 | `vn-spring-hook` | MHA-VN-012 | `ch-vn-spring-hook` | MHA-CH-VN-51 |
| part | `cone-lock-knob` | MHA-093 | `vn-cone-lock-knob` | MHA-VN-013 | `dt-vn-cone-lock-knob` | MHA-DT-VN-51 |
| part | `cone-pivot-screw` | MHA-094 | `vn-cone-pivot-screw` | MHA-VN-014 | `dt-vn-cone-pivot-screw` | MHA-DT-VN-52 |
| part | `swing-stop-screw` | MHA-095 | `vn-swing-stop-screw` | MHA-VN-015 | `sh-vn-fillister-screw-90280a108` (`Default`) | MHA-SH-VN-52 |
| retired part | `cone-tip-collar` | MHA-096 | `vn-cone-tip-collar` | MHA-VN-016 | — | MHA-DT-VN-54 (retired; never reissued) |
| retired part | `cone-tip-adjuster` | MHA-097 | `vn-cone-tip-adjuster` | MHA-VN-017 | — | MHA-DT-VN-55 (retired; never reissued) |
| part | `cone-tip-pinch-screw` | MHA-098 | `vn-cone-tip-pinch-screw` | MHA-VN-018 | `dt-vn-cone-tip-pinch-screw` | MHA-DT-VN-56 |
| part | `slotted-screw` | MHA-101 | `vn-slotted-screw` | MHA-VN-019 | `dt-vn-slotted-screw` | MHA-DT-VN-57 |
| part | `foot-screw` | MHA-103 | `vn-foot-screw` | MHA-VN-020 | `sh-vn-fillister-screw-90280a108` (`Default`) | MHA-SH-VN-52 |
| part | `clamp-screw` | MHA-107 | `vn-clamp-screw` | MHA-VN-021 | `sh-vn-clamp-screw` | MHA-SH-VN-53 |
| part | `frame-side-screw` | MHA-117 | `vn-frame-side-screw` | MHA-VN-022 | `ch-vn-frame-side-screw` | MHA-CH-VN-52 |
| part | `gooseneck-set-screw` | MHA-118 | `vn-gooseneck-set-screw` | MHA-VN-023 | `fr-vn-gooseneck-set-screw` | MHA-FR-VN-52 |
| part | `knife-hanger-stud` | MHA-119 | `vn-knife-hanger-stud` | MHA-VN-024 | `sm-vn-knife-hanger-stud` | MHA-SM-VN-52 |
| part | `wheel-axle-nut` | MHA-129 | `vn-wheel-axle-nut` | MHA-VN-025 | `mg-vn-wheel-axle-nut` | MHA-MG-VN-52 |
| retired part | `knife-hanger-washer` | MHA-131 | `vn-knife-hanger-washer` (old 1/2-inch family) | MHA-VN-026 | — | — (retired; MHA-VN-026 never reissued) |
| part | `frame-cross-screw` | MHA-132 | `vn-frame-cross-screw` | MHA-VN-027 | `fr-vn-frame-cross-screw` | MHA-FR-VN-53 |
| part | `tube-frame-cap` | MHA-133 | `vn-tube-frame-cap` | MHA-VN-028 | `fr-vn-tube-frame-cap` | MHA-FR-VN-54 |
| part | `cone-tip-block-screw` | MHA-140 | `vn-cone-tip-block-screw` | MHA-VN-030 | `dt-vn-cone-tip-block-screw` | MHA-DT-VN-60 |
| part | `post-mount-screw` | MHA-142 | `vn-post-mount-screw` | MHA-VN-031 | `dt-vn-post-mount-screw` | MHA-DT-VN-61 |
| part | `pedestal-hold-down-screw` | MHA-143 | `vn-pedestal-hold-down-screw` | MHA-VN-032 | `dt-vn-pedestal-hold-down-screw` | MHA-DT-VN-62 |
| part | `pinion-strap-pin` | MHA-145 | `vn-pinion-strap-pin` | MHA-VN-033 | `dt-vn-pinion-strap-pin` | MHA-DT-VN-63 |
| part | `arbor-set-screw` | MHA-147 | `vn-arbor-set-screw` | MHA-VN-034 | `sh-vn-arbor-set-screw` | MHA-SH-VN-54 |
| part | `keeper-chain` | MHA-149 | `vn-keeper-chain` | MHA-VN-035 | `dt-vn-keeper-chain` | MHA-DT-VN-65 |
| retired vendor part | `keeper-chain-link` | MHA-150 | `vn-keeper-chain-link` | MHA-VN-036 | — | MHA-DT-VN-66 (retired 2026-11-08; never reissued) |
| retired part | `transgear-collar-cross-pin` | MHA-154 | `vn-transgear-collar-cross-pin` | MHA-VN-037 | — | — (retired; MHA-VN-037 never reissued) |
| part | `transgear-knob-drive-pin` | MHA-155 | `vn-transgear-knob-drive-pin` | MHA-VN-038 | `pd-vn-transgear-knob-drive-pin` | MHA-PD-VN-54 |
| retired vendor part | `transgear-disc-screw` | MHA-161 | `vn-transgear-disc-screw` | MHA-VN-039 | — (now the shared `sh-vn-fillister-screw-91794a055` `DiscScrew`, MHA-SH-VN-59) | MHA-PD-VN-55 (retired 2026-11-14; never reissued) |
| part | `transgear-arm-plate-screw` | MHA-166 | `vn-transgear-arm-plate-screw` | MHA-VN-040 | `pd-vn-transgear-arm-plate-screw` | MHA-PD-VN-56 |
| part | `transgear-pivot-screw` | MHA-168 | `vn-transgear-pivot-screw` | MHA-VN-041 | `pd-vn-transgear-pivot-screw` | MHA-PD-VN-57 |
| part | `transgear-latch-pin` | MHA-169 | `vn-transgear-latch-pin` | MHA-VN-042 | `pd-vn-transgear-latch-pin` | MHA-PD-VN-58 |
| part | `latch-hook-bracket-screw` | MHA-171 | `vn-latch-hook-bracket-screw` | MHA-VN-043 | `sh-vn-fillister-screw-90280a108` (`Default`) | MHA-SH-VN-52 |
| part | `crank-seat-drive-pin` | MHA-173 | `vn-crank-seat-drive-pin` | MHA-VN-044 | `dt-vn-crank-seat-drive-pin` | MHA-DT-VN-67 |
| retired part | `latch-hook-rivet` | MHA-175 | `vn-latch-hook-rivet` | MHA-VN-045 | — | — (retired; MHA-VN-045 never reissued) |
| part | `guide-lock-screw` | MHA-176 | `vn-guide-lock-screw` | MHA-VN-046 | `pd-vn-guide-lock-screw` | MHA-PD-VN-60 |
| part | `transgear-retaining-ring` | MHA-182 | `vn-transgear-retaining-ring` | MHA-VN-047 | `pd-vn-transgear-retaining-ring` | MHA-PD-VN-61 |
| retired vendor part | `transgear-knob-cup-pin` | MHA-183 | `vn-transgear-knob-cup-pin` | MHA-VN-048 | — (replaced by the screw `pd-vn-transgear-knob-cup-screw`, MHA-PD-VN-71) | MHA-PD-VN-62 (retired 2026-11-20; never reissued) |
| part | `transgear-pivot-spring` | MHA-184 | `vn-transgear-pivot-spring` | MHA-VN-049 | `pd-vn-transgear-pivot-spring` | MHA-PD-VN-63 |
| part | — | — | `vn-magnifying-bracket-screw` | MHA-VN-050 | `mg-vn-magnifying-bracket-screw` | MHA-MG-VN-53 |
| part | — | — | `vn-knife-mount-dowel` | MHA-VN-051 | `sm-vn-knife-mount-dowel` | MHA-SM-VN-53 |
| part | — | — | `vn-cylinder-bank-spring` | MHA-VN-052 | `dt-vn-cylinder-bank-spring` | MHA-DT-VN-68 |
| retired vendor part | — | — | `vn-rocker-bank-spring` | MHA-VN-053 | — | MHA-CH-VN-54 (retired 2026-11-18; never reissued) |
| part | — | — | `vn-ms-stop-plate-screw` | MHA-VN-054 | `ms-vn-stop-plate-screw` | MHA-MS-VN-51 |
| part | — | — | `vn-fulcrum-set-screw` | MHA-VN-055 | `ch-vn-fulcrum-set-screw` | MHA-CH-VN-55 |
| part | — | — | `vn-transgear-arm-plate-locating-pin` | MHA-VN-056 | `pd-vn-transgear-arm-plate-locating-pin` | MHA-PD-VN-64 |
| part | — | — | `vn-wheel-axle-back-washer` | MHA-VN-057 | `mg-vn-wheel-axle-back-washer` | MHA-MG-VN-54 |
| part | — | — | `vn-wheel-axle-front-washer` | MHA-VN-058 | `mg-vn-wheel-axle-front-washer` | MHA-MG-VN-55 |
| part | — | — | `vn-platen-clip-screw` | MHA-VN-059 | `pd-vn-platen-clip-screw` | MHA-PD-VN-65 |
| part | — | — | `vn-pen-marker` | MHA-VN-065 | `pn-vn-pen-marker` | MHA-PN-VN-56 |
| retired part | — | — | `vn-pen-rod-set-screw` | MHA-VN-061 | — (replaced by the shared `sh-vn-arbor-set-screw`, MHA-SH-VN-54) | MHA-PN-VN-52 (retired; never reissued) |
| part | — | — | `vn-pen-adjust-nut` | MHA-VN-062 | `pn-vn-pen-adjust-nut` | MHA-PN-VN-53 |
| retired vendor part | — | — | `vn-pen-hanger-nut` | MHA-VN-063 | — | MHA-PN-VN-54 (retired 2026-11-29; never reissued) |
| retired vendor part | — | — | `vn-pen-hanger-jam-nut` | MHA-VN-064 | — | MHA-PN-VN-55 (retired 2026-11-29; never reissued) |
| part | — | — | `vn-lever-wire` | MHA-VN-066 | `sh-vn-music-wire` (`LeverWire`) | MHA-SH-VN-56 |
| part | — | — | `vn-pen-wire` | MHA-VN-067 | `sh-vn-music-wire` (`PenWire`) | MHA-SH-VN-56 |
| retired vendor part | — | — | `vn-transgear-pivot-shim` | MHA-VN-069 | — | MHA-PD-VN-67 (retired 2026-10-31; never reissued) |
| retired vendor part | — | — | `vn-rocker-thrust-washer` | MHA-VN-070 | — | MHA-CH-VN-56 (retired 2026-11-18; never reissued) |
| part | — | — | `vn-bracket-hold-down-screw` | MHA-VN-071 | `ch-vn-bracket-hold-down-screw` | MHA-CH-VN-57 |
| retired vendor part | — | — | `vn-boss-hook-jam-nut` | MHA-VN-072 | — | MHA-SM-VN-55 (retired 2026-11-09; never reissued) |
| part | — | — | — | — | `sm-vn-gooseneck-shoulder-screw` | MHA-SM-VN-56 |
| part | — | — | `vn-knife-hanger-washer` (new #10 family) | MHA-VN-060 | `sm-vn-knife-hanger-washer` | MHA-SM-VN-54 |
| part | — | — | `vn-chain-connecting-link` | MHA-VN-068 | `pd-vn-chain-connecting-link` | MHA-PD-VN-66 |
| part | — | — | — | — | `pd-vn-transgear-cluster-shim` | MHA-PD-VN-68 |
| part | — | — | — | — | `dt-vn-keeper-chain-screw` | MHA-DT-VN-70 |
| part | — | — | — | — | `dt-vn-locating-pin` | MHA-DT-VN-69 |
| part | — | — | — | — | `dt-vn-cone-shaft-key` | MHA-DT-VN-71 |
| part | — | — | — | — | `pd-vn-transgear-hub-key-pin` | MHA-PD-VN-69 |
| part | — | — | — | — | `pd-vn-transgear-collar-flat-pin` | MHA-PD-VN-70 |
| new part (2026-11-13) | — | — | — | — | `pd-feed-rack` | MHA-PD-26 |
| new part (2026-11-13) | — | — | — | — | `pd-platen-bottom-guide` | MHA-PD-27 |
| new part (2026-11-20) | — | — | — | — | `pd-transgear-knob-bush` | MHA-PD-28 |
| new part (2026-11-20) | — | — | — | — | `pd-vn-transgear-knob-cup-screw` | MHA-PD-VN-71 |
| new part (2026-11-26) | — | — | — | — | `pd-vn-feed-rack-screw` | MHA-PD-VN-72 |
| part | `column-clamp-front` | MHA-105 | `sh-column-clamp-front` | MHA-SH-001 | `sh-column-clamp-front` | MHA-SH-01 |
| part | `column-clamp-back` | MHA-106 | `sh-column-clamp-back` | MHA-SH-002 | `sh-column-clamp-back` | MHA-SH-02 |
| retired tooling part | — | — | `ch-rocker-arm-tl-vise-stop` | MHA-CH-006-TL-01 | — | MHA-CH-06-TL-01 (retired; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-profile-fixture` | MHA-CH-006-TL-02 | — | MHA-CH-06-TL-02 (retired; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-diamond-pin` | MHA-CH-006-TL-03 | — | MHA-CH-06-TL-03 (retired; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-filing-button` | MHA-CH-006-TL-04 | — | MHA-CH-06-TL-04 (retired 2026-10-21; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-filing-stud` | MHA-CH-006-TL-05 | — | MHA-CH-06-TL-05 (retired 2026-10-21; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-pivot-screw` | MHA-CH-006-TL-06 | — | MHA-CH-06-TL-06 (retired; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-pivot-washer` | MHA-CH-006-TL-07 | — | MHA-CH-06-TL-07 (retired; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-inspection-box` | MHA-CH-006-TL-08 | — | MHA-CH-06-TL-08 (retired; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-c-stop-bar` | MHA-CH-006-TL-09 | — | MHA-CH-06-TL-09 (retired; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-riser-block` | MHA-CH-006-TL-10 | — | MHA-CH-06-TL-10 (retired 2026-10-21; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-strap-shim-stack` | MHA-CH-006-TL-11 | — | MHA-CH-06-TL-11 (retired 2026-10-21; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-filing-stand` | MHA-CH-006-TL-12 | — | MHA-CH-06-TL-12 (retired 2026-10-21; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-outline-template` | MHA-CH-006-TL-13 | — | MHA-CH-06-TL-13 (retired 2026-10-21; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-trammel-pivot-block` | MHA-CH-006-TL-14 | — | MHA-CH-06-TL-14 (retired 2026-10-21; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-trammel-scriber-block` | MHA-CH-006-TL-15 | — | MHA-CH-06-TL-15 (retired 2026-10-21; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-trammel-scriber-point` | MHA-CH-006-TL-16 | — | MHA-CH-06-TL-16 (retired 2026-10-21; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-trammel-setting-bar` | MHA-CH-006-TL-17 | — | MHA-CH-06-TL-17 (retired 2026-10-21; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-trammel-pivot-point` | MHA-CH-006-TL-18 | — | MHA-CH-06-TL-18 (retired 2026-10-21; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-trammel-pivot-plate` | MHA-CH-006-TL-19 | — | MHA-CH-06-TL-19 (retired 2026-10-21; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-oblique-base-bar` | MHA-CH-006-TL-20 | — | MHA-CH-06-TL-20 (retired 2026-11-17; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-oblique-carrier` | MHA-CH-006-TL-21 | — | MHA-CH-06-TL-21 (retired 2026-11-17; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-oblique-pivot-block` | MHA-CH-006-TL-22 | — | MHA-CH-06-TL-22 (retired 2026-11-17; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-oblique-pivot-pin` | MHA-CH-006-TL-23 | — | MHA-CH-06-TL-23 (retired 2026-10-23; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-oblique-riser` | MHA-CH-006-TL-24 | — | MHA-CH-06-TL-24 (retired 2026-11-17; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-oblique-hub-pin` | MHA-CH-006-TL-25 | — | MHA-CH-06-TL-25 (retired 2026-10-23; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-oblique-feed-lever` | MHA-CH-006-TL-26 | — | MHA-CH-06-TL-26 (retired 2026-11-17; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-oblique-end-bracket` | MHA-CH-006-TL-28 | — | MHA-CH-06-TL-28 (retired 2026-11-17; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-oblique-nut-bracket` | MHA-CH-006-TL-29 | — | MHA-CH-06-TL-29 (retired 2026-10-23; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-oblique-pivot-cap` | MHA-CH-06-TL-30 | — | MHA-CH-06-TL-30 (retired 2026-10-23; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-oblique-pivot-retainer` | MHA-CH-06-TL-31 | — | MHA-CH-06-TL-31 (retired 2026-10-23; never reissued) |
| retired tooling part (added 2026-10-23) | — | — | `ch-rocker-arm-tl-oblique-feed-block` | — | — | MHA-CH-06-TL-32 (retired 2026-11-17; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-oblique-hub-washer` | MHA-CH-06-TL-52 | — | MHA-CH-06-TL-52 (retired 2026-11-13; never reissued) |
| retired tooling part | — | — | `ch-rocker-arm-tl-oblique-feed-nut` | MHA-CH-06-TL-27 | — | MHA-CH-06-TL-27 (retired 2026-11-04; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-oblique-rail` | MHA-CH-006-TL-30 | — | MHA-CH-06-TL-VN-50 (retired 2026-11-04 into TL-VN-83 `Rail`; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-oblique-carriage` | MHA-CH-006-TL-31 | — | MHA-CH-06-TL-VN-51 (retired 2026-11-04 into TL-VN-83 `Carriage`; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-oblique-bearing` | MHA-CH-006-TL-32 | — | MHA-CH-06-TL-VN-52 (retired 2026-10-23; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-oblique-cl-dowel` | MHA-CH-006-TL-33 | — | MHA-CH-06-TL-VN-53 (retired 2026-11-07; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-oblique-leadscrew` | MHA-CH-006-TL-34 | — | MHA-CH-06-TL-VN-54 (retired 2026-11-04 into TL-VN-84 `LeadScrew`; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-oblique-leadscrew-nut` | MHA-CH-006-TL-35 | — | MHA-CH-06-TL-VN-55 (retired 2026-11-01; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-oblique-pillow-block` | MHA-CH-006-TL-36 | — | MHA-CH-06-TL-VN-56 (retired 2026-11-17; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-oblique-handwheel` | MHA-CH-006-TL-37 | — | MHA-CH-06-TL-VN-57 (retired 2026-11-17; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-oblique-hold-down-stud` | MHA-CH-006-TL-38 | — | MHA-SH-VN-57 `HoldDownStud` (retired 2026-11-17; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-oblique-t-nut` | MHA-CH-006-TL-39 | — | MHA-SH-VN-57 `TNut` (retired 2026-11-17; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-oblique-flange-nut` | MHA-CH-006-TL-40 | — | MHA-SH-VN-57 `FlangeNut` (retired 2026-11-17; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-oblique-rail-screw` | MHA-CH-006-TL-41 | — | MHA-CH-06-TL-VN-61 (retired 2026-11-17; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-oblique-bracket-screw` | MHA-CH-006-TL-42 | — | MHA-CH-06-TL-VN-62 (retired 2026-11-17; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-oblique-block-screw` | MHA-CH-006-TL-43 | — | MHA-CH-06-TL-VN-63 (retired 2026-10-23; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-oblique-carriage-screw` | MHA-CH-006-TL-44 | — | MHA-CH-06-TL-VN-64 (retired 2026-11-17; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-oblique-kp08-screw` | MHA-CH-006-TL-45 | — | MHA-CH-06-TL-VN-65 (retired 2026-11-06; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-oblique-nut-screw` | MHA-CH-006-TL-46 | — | MHA-CH-06-TL-VN-66 (retired 2026-11-04; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-oblique-riser-screw` | MHA-CH-006-TL-47 | — | MHA-CH-06-TL-VN-67 (retired 2026-11-17; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-oblique-clamp-screw` | MHA-CH-006-TL-48 | — | MHA-CH-06-TL-VN-68 (retired 2026-11-07; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-oblique-lever-screw` | MHA-CH-006-TL-49 | — | MHA-CH-06-TL-VN-69 (retired 2026-11-17; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-oblique-block-washer` | MHA-CH-006-TL-50 | — | MHA-CH-06-TL-VN-70 (retired 2026-10-23; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-oblique-lever-washer` | MHA-CH-006-TL-51 | — | MHA-CH-06-TL-VN-71 (retired 2026-11-17; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-vn-oblique-pivot-cap-screw` | MHA-CH-06-TL-VN-73 | — | MHA-CH-06-TL-VN-73 (retired 2026-10-23; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-vn-oblique-pivot-clevis-pin` | MHA-CH-06-TL-VN-74 | — | MHA-CH-06-TL-VN-74 (retired 2026-10-23; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-vn-oblique-pivot-cotter` | MHA-CH-06-TL-VN-75 | — | MHA-CH-06-TL-VN-75 (retired 2026-10-23; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-vn-oblique-pivot-lock-wire` | MHA-CH-06-TL-VN-76 | — | MHA-CH-06-TL-VN-76 (retired 2026-10-23; never reissued) |
| retired tooling vendor part (added 2026-10-23) | — | — | `ch-rocker-arm-tl-vn-oblique-pivot-screw` | — | — | MHA-CH-06-TL-VN-77 (retired 2026-11-17; never reissued) |
| retired tooling vendor part (added 2026-10-23) | — | — | `ch-rocker-arm-tl-vn-oblique-pivot-spacer` | — | — | MHA-CH-06-TL-VN-78 (retired 2026-11-17; never reissued) |
| retired tooling vendor part (added 2026-10-23) | — | — | `ch-rocker-arm-tl-vn-oblique-pivot-shim` | — | — | MHA-CH-06-TL-VN-79 (retired 2026-11-17; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-vn-oblique-hub-pin` | MHA-CH-06-TL-VN-80 | — | MHA-CH-06-TL-VN-80 (retired 2026-11-06; never reissued) |
| retired tooling vendor part | — | — | `ch-rocker-arm-tl-vn-oblique-nut-dowel` | MHA-CH-06-TL-VN-81 | — | MHA-CH-06-TL-VN-81 (retired 2026-11-04; never reissued) |
| reserved tooling vendor Number | — | — | — | — | — | MHA-CH-06-TL-VN-82 (assigned to `ch-rocker-arm-tl-vn-oblique-feed-nut` 2026-11-04, never released; now TL-VN-84 `FeedNut`; never reissued) |
| retired tooling vendor part (added 2026-11-04) | — | — | `ch-rocker-arm-tl-vn-oblique-rail-kit` | — | — | MHA-CH-06-TL-VN-83 (retired 2026-11-17; never reissued) |
| retired tooling vendor part (added 2026-11-04) | — | — | `ch-rocker-arm-tl-vn-oblique-leadscrew-kit` | — | — | MHA-CH-06-TL-VN-84 (retired 2026-11-17; never reissued) |
| retired tooling vendor part (added 2026-11-13) | — | — | `ch-rocker-arm-tl-vn-oblique-hub-washer` | — | — | MHA-CH-06-TL-VN-85 (retired 2026-11-17; never reissued) |
| retired tooling part | — | — | `ch-pivot-bracket-tl-ledge` | MHA-CH-008-TL-01 | — | MHA-CH-08-TL-01 (retired 2026-10-21; never reissued) |
| retired tooling part | — | — | `ch-pivot-bracket-tl-angle-plate` | MHA-CH-008-TL-02 | — | MHA-CH-08-TL-02 (retired 2026-10-21; never reissued) |
| retired tooling part | — | — | `dt-cone-pivot-post-tl-bond-cradle` | MHA-DT-005-TL-01 | — | MHA-DT-05-TL-01 (retired 2026-10-21; never reissued) |
| retired tooling part | — | — | `dt-cone-pivot-post-tl-saw-cradle` | MHA-DT-005-TL-02 | — | MHA-DT-05-TL-02 (retired 2026-10-21; never reissued) |
| retired tooling part | — | — | `dt-cone-pivot-post-tl-cap-jaw-button` | MHA-DT-005-TL-03 | — | MHA-DT-05-TL-03 (retired 2026-10-21; never reissued) |
| retired tooling part | — | — | `dt-cone-pivot-post-tl-soft-jaw` | MHA-DT-005-TL-04 | — | MHA-DT-05-TL-04 (retired 2026-10-21; never reissued) |
| new tooling part (2026-11-02) | — | — | — | — | `dt-cone-gear-tl-index-plate` | MHA-DT-03-TL-01 |
| new tooling part (2026-11-09) | — | — | — | — | `dt-cone-gear-tl-phasing-comb` | MHA-DT-03-TL-02 |
| new tooling part (2026-11-12) | — | — | — | — | `dt-cone-tip-gear-tl-form-cutter` | MHA-DT-37-TL-01 |
| new tooling part (2026-11-12) | — | — | — | — | `dt-cone-tip-gear-tl-cutter-bar` | MHA-DT-37-TL-02 |
| new tooling part (2026-11-12) | — | — | — | — | `dt-cone-gear-tl-keyed-arbor` | MHA-DT-03-TL-03 |
| new tooling part (2026-11-12) | — | — | — | — | `dt-cone-gear-tl-arbor-collar` | MHA-DT-03-TL-04 |
| new tooling part (2026-11-12) | — | — | — | — | `dt-cone-gear-tl-arbor-key` | MHA-DT-03-TL-06 |
| new tooling vendor part (2026-11-12) | — | — | — | — | `dt-cone-gear-tl-vn-arbor-nut` | MHA-DT-03-TL-VN-50 |
| new tooling part (2026-11-20) | — | — | — | — | `dt-cone-gear-tl-round-arbor` | MHA-DT-03-TL-07 |
| new tooling part (2026-11-20) | — | — | — | — | `dt-cone-gear-tl-round-arbor-collar` | MHA-DT-03-TL-08 |
| new tooling part (2026-11-17) | — | — | — | — | `ch-rocker-strap-tl-sub-plate` | MHA-CH-13-TL-01 |
| retired tooling part (added 2026-11-17) | — | — | `ch-rocker-strap-tl-hub-plug` | — | — | MHA-CH-13-TL-02 (retired 2026-11-30; never reissued) |
| retired tooling part (added 2026-11-17) | — | — | `ch-rocker-strap-tl-hub-washer` | — | — | MHA-CH-13-TL-03 (retired 2026-11-23; never reissued) |
| new tooling vendor part (2026-11-17) | — | — | — | — | `ch-rocker-strap-tl-vn-edge-clamp` | MHA-CH-13-TL-VN-50 |
| new tooling vendor part (2026-11-17) | — | — | — | — | `ch-rocker-strap-tl-vn-hub-screw` | MHA-CH-13-TL-VN-51 |
| new tooling vendor part (2026-11-23) | — | — | — | — | `ch-rocker-strap-tl-vn-hub-washer` | MHA-CH-13-TL-VN-52 |
| new tooling part (2026-11-12) | — | — | — | — | `dt-cylinder-gear-tl-cam-fixture` | MHA-DT-12-TL-01 |
| new tooling vendor part (2026-11-12) | — | — | — | — | `dt-cylinder-gear-tl-vn-cam-stub` | MHA-DT-12-TL-VN-50 |
| retired tooling vendor part (added 2026-11-12) | — | — | — | — | `dt-cylinder-gear-tl-vn-cam-clock-pin` | MHA-DT-12-TL-VN-51 (retired 2026-11-30; never reissued) |
| new tooling part (2026-11-30) | — | — | — | — | `dt-cylinder-gear-tl-cam-clock-pin` | MHA-DT-12-TL-02 |
| new tooling vendor part (2026-11-12) | — | — | — | — | `dt-cylinder-gear-tl-vn-cam-clamp-screw` | MHA-DT-12-TL-VN-52 |
| retired tooling vendor part (added 2026-11-12) | — | — | — | — | `dt-cylinder-gear-tl-vn-cam-clamp-washer` | MHA-DT-12-TL-VN-53 (retired 2026-11-30; never reissued) |
| new tooling part (2026-11-30) | — | — | — | — | `dt-cylinder-gear-tl-cam-clamp-washer` | MHA-DT-12-TL-03 |
| assembly | `frame` | MHA-A04 | `fr-frame` | MHA-FR-000 | `fr-frame` | MHA-FR-00 |
| assembly | `drive-train` | MHA-A03 | `dt-drive-train` | MHA-DT-000 | `dt-drive-train` | MHA-DT-00 |
| assembly | `channel` | MHA-A02 | `ch-channel` | MHA-CH-000 | `ch-channel` | MHA-CH-00 |
| assembly | `summing` | MHA-A07 | `sm-summing` | MHA-SM-000 | `sm-summing` | MHA-SM-00 |
| assembly | `magnifier` | MHA-A05 | `mg-magnifier` | MHA-MG-000 | `mg-magnifier` | MHA-MG-00 |
| assembly | `pen` | MHA-A01 | `pn-pen` | MHA-PN-000 | `pn-pen` | MHA-PN-00 |
| assembly | `paper-drive` | MHA-A06 | `pd-paper-drive` | MHA-PD-000 | `pd-paper-drive` | MHA-PD-00 |
| assembly | — | — | `ms-measuring-stick` | MHA-MS-000 | `ms-measuring-stick` | MHA-MS-00 |
| assembly | `harmonic-analyzer` | MHA-A08 | `ha-harmonic-analyzer` | MHA-HA-000 | `ha-harmonic-analyzer` | MHA-HA-00 |
| retired tooling assembly | — | — | `ch-rocker-arm-tl-oblique-jig` | MHA-CH-006-TL-000 | — | MHA-CH-06-TL-00 (retired 2026-11-17; never reissued) |
| retired tooling assembly (added 2026-11-02) | — | — | `dt-cone-gear-tl-indexing` | — | — | MHA-DT-03-TL-00 (retired 2026-11-17; never reissued) |
| new tooling assembly (2026-11-12) | — | — | — | — | `dt-cone-tip-gear-tl-cutter` | MHA-DT-37-TL-00 |
| new tooling assembly (2026-11-12) | — | — | — | — | `dt-cone-gear-tl-arbor` | MHA-DT-03-TL-05 |
| new tooling assembly (2026-11-17) | — | — | — | — | `ch-rocker-strap-tl-fixture` | MHA-CH-13-TL-00 |
| new tooling assembly (2026-11-12) | — | — | — | — | `dt-cylinder-gear-tl-cam-turning` | MHA-DT-12-TL-00 |

### Shared vendor families

At the 2026-10-19 cutover, four category vendor families were in direct use by more than one assembly, and each consuming assembly received its own parent-scoped identity. On 2026-10-20 that duplication was reversed: every supplier-qualified SKU in repeated use became one shared SH vendor identity, and heterogeneous members of one SKU became named configurations of it. The ten current shared families are, in stable allocation order (the first eight sorted by supplier and SKU on 2026-10-20, later ones in the order allocated):

| Current stem | Current Number | Supplier and SKU | Configurations (installed members) | Direct consumers |
|---|---|---|---|---|
| `sh-vn-chain-link` | MHA-SH-VN-50 | McMaster-Carr 6261K171, sold by the foot | `InnerLink` 33; `OuterLink` 32 | `pd-paper-drive` (one cut 66-pitch loop closed by `pd-vn-chain-connecting-link` MHA-PD-VN-66, which stays parent-scoped: 6261K108 has one consumer; #2034 shortened it from 68 pitches) |
| `sh-vn-brass-fillister-screw` | MHA-SH-VN-51 | McMaster-Carr 90114A511 | `Default` | `fr-frame`, `pd-paper-drive` (`dt-drive-train`'s one keeper-anchor screw gave way to MHA-DT-VN-70 on 2026-11-08) |
| `sh-vn-fillister-screw-90280a108` | MHA-SH-VN-52 | McMaster-Carr 90280A108 | `Default` (foot's unshifted stock frame; the swing-stop's PROUD_LEN placement and application colours live in the consuming occurrences) | `dt-drive-train` (foot and swing-stop roles), `pd-paper-drive` (latch-hook screws), `pn-pen` (pen-hanger screws) |
| `sh-vn-clamp-screw` | MHA-SH-VN-53 | McMaster-Carr 90280A201 | `Default` | `mg-magnifier`, `pd-paper-drive` |
| `sh-vn-arbor-set-screw` | MHA-SH-VN-54 | McMaster-Carr 91375A106 | `Default` (alloy steel, Rockwell C45, black oxide, unchanged) | `ch-channel`, `dt-drive-train`, `pn-pen` (rod set screw) |
| `sh-vn-thumb-screw` | MHA-SH-VN-55 | McMaster-Carr 91882A221 | `Default` | `mg-magnifier`, `ms-measuring-stick` |
| `sh-vn-music-wire` | MHA-SH-VN-56 | McMaster-Carr 9666K142, one 1/4 lb coil (Ø.008; Ø.031 9666K56 until 2026-11-12, #2398) | `LeverWire` 1; `PenWire` 1 (a HARDWARE.md row since #2886: supplier wire Ø and SKU, each member cut to length and formed at assembly; terminations, wraps and cut lengths are not modelled) | `mg-magnifier` (lever wire), `pn-pen` (pen wire) |
| `sh-vn-pivot-pin` | MHA-SH-VN-58 | McMaster-Carr 90145A299, 18-8 stainless 5/64 x 5/16 dowel, sold in packs | `RodPin` 20; `BarPin` 20 (each pressed through its fork or bar and dressed flush to the installed length at MHA-CH-00) | `ch-channel` only (rod fork and bar notch joints, 2026-11-11, #2339) |
| `sh-vn-fillister-screw-91794a055` | MHA-SH-VN-59 | McMaster-Carr 91794A055, 18-8 stainless #0-80 x 1/4 slotted fillister | `Default` 3 (cut to fit under the MHA-PD-06 disc's rear face at MHA-PD-00; the four MHA-PD-26 rack screws moved to MHA-PD-VN-72, 91794A060, on 2026-11-26, #3738) | `pd-paper-drive` only (retained under its frozen 2026-11-14 SH Number) |

The registry `quantity` is the sum of the installed member counts (65 links, 2 wire forms, 40 pins, 7 screws), never the purchase units (one chain cut from 2 ft, one coil, pin and screw packs). Members share one purchase Number; where their bodies differ, their BOM rows differ by Description and are not summed into one row. The SKU suffix in `sh-vn-fillister-screw-90280a108` separates that steel fillister product from the brass 90114A511 one. No supplier dimension changed in the consolidation; the shared models carry the geometry the parent-scoped models had.

The configured chain reference sheet places each member caption from its measured native text extent and annotation position, centering the text box within its reserved panel-header band. After the final rebuild, strict containment checks require the actual note extent to remain inside both that band and the drawable sheet border. An insertion coordinate or a successful positioning call alone is not proof of fit. This placement contract does not change supplier dimensions, member geometry or installed quantities.

The wire is standard hardware (#2886): its HARDWARE.md row, not a purchase drawing, gives the designation, the ASTM A228 standard, the supplier Ø envelope from `_mcmaster_9666k142` and the example SKU. Its designation says each member is cut to length and formed at assembly per MHA-MG-00, MHA-PN-00 and MHA-HA-00, whose steps hook, wrap, tie and trim it: delegated ruling 2026-11-17 on #1459, following the owner's 2026-11-12 knotted-termination ruling on #2398 (PR #2674), for the owner's review on [#2144](https://github.com/pedropaulovc/harmonic-analyzer/issues/2144); the ruling is recorded beside the row in `cad/config/hardware.yaml`. The zero-body `SUPPLIER_REFERENCE` configuration that the retired sheet dimensioned stays in the part model.

SOLIDWORKS owns occurrence names and native instance indices. Shared components are identified by physical file, selected configuration and scoped `Role:N` component reference, not a custom `Name2` spelling. Logical BOM keys such as `sh-vn-chain-link--InnerLink` identify file/configuration rows; they are not native occurrence aliases. The pipeline never renames these occurrences or changes the application naming preference.

Drawing traversal calls `GetPathName` through `IDrawingComponent.Component` bound as `IComponent2` and propagates path-read failures. Shared-reference selectors (`@Role:N`) and configured member keys (`stem--member`) require native file/configuration identity, not a display-name substitute. A recognized reference also requires readable, non-empty native `Name2` before deriving its parent scope; an unavailable name must not turn a nested occurrence into an unscoped selector. Ordinary unreferenced bare-stem matching is unchanged.

Reference writes are idempotent and read back independently. After an explicit rebuild, bind semantic references to current native names again and verify parent scope, native instance index, configuration and pose. Move any existing pose-ledger entry unchanged to its current name, refusing collisions; never accept a stale name through a compatibility alias.

The paper-drive chain assigns references after the pattern exists. At that late rebuild, match pre- and post-rebuild occurrences by checked loop station and apply the same name/index/scope/ledger checks to every station, including the unreferenced connecting link. Preserve the four existing seed/closing-link ledger entries exactly; do not replace them with newly observed poses.

Native drawing BOMs display the released `Number` through a separate associative custom-property column while retaining the original native Part Number column hidden and physically last. Converting the original column was observed to remove paper drive's entire T12/T24/T18 row immediately, despite unchanged eligibility and BOM names. Bind `Number` with every real column visible, using only `IBomTableAnnotation.SetColumnCustomProperty` on an already-native custom-property type 204 column; require boolean `True`, dedicated getter agreement and unchanged all-visible physical types before hiding. No retyping or fallback binding API is used. `ColumnHidden`/`SetColumnHidden` use a separate zero-based visibility domain: a top-level BOM keeps one Quantity column per configuration in `IBomFeature.GetConfigurations` order, and each deselected configuration's Quantity is latent, counted by `TotalColumnCount` and that domain but absent from typed/text APIs with `IncludeHidden=True`. Latent columns of configurations ordered before the selected one sit immediately before its typed Quantity, later ones after the last typed column, so a typed column maps to its physical index plus the number of earlier latent columns when at or after the typed Quantity. Native2507 (Default Simplified selected) observed that offset as plus one: PROPERTY4 hid physical Qty3, whereas PROPERTY5 hid physical native2014 and retained visible QTY, grouped quantity 3 and InnerLink/OuterLink quantities 34/33. With Default selected (v45 run 20261023T163903809Z) the latent Quantity follows the native column and the offset is zero; writing plus one materialized that latent as a hidden typed QTY. The mapping requires exactly one selected configuration, one typed Quantity and configurations-minus-one latent columns, and mutations refuse any index beyond the typed prefix. All six observed native membership snapshots retained 43 rows and 145 occurrences, and source disk hashes/live save flags were unchanged. The earlier visible native Part Number in the Qty slot was an actual mistaken Qty hide, not a projection of a supposedly hidden201 column. Central visibility helpers translate only those visibility accessors; widths, moves, inserts, custom-property binding and row indexing are not shifted. Readback rediscovers the unique trailing201 after SKU insertion, requires the contiguous visible prefix and proves the Number column's dedicated property binding. `TotalColumnCount` is a bounded scan limit, not a mutation destination: discover the complete valid physical typed prefix before evaluating visibility and any empty unsupported tail against two independent beyond-count controls. The first typed-invalid physical index can equal the valid hidden201 visibility index; its own visibility control is mapped through the same configuration-dependent offset. Zero-width hidden typed columns remain valid. Interior gaps, nonempty unsupported entries, malformed metadata, accessor errors, visibility-count mismatches and unsupported bounds fail closed. Physical row/header reads and description/SKU writes retain `IncludeHidden=True`. `SetText2` on a property-bound cell writes into each component model's active configuration (native PD runs 20261023T190254133Z/192129678Z dirtied `sh-vn-clamp-screw`), so the template DESCRIPTION column is unlinked in place with `SetColumnCustomProperty(column, "")` while every column is visible, read back as `(204, '', 0)` after the rebuild and again before and after authoring, and every row needs nonblank drawing text; independently compare actual `IncludeHidden=False` type/title/header ordering and visible Number/Qty cells with the nonhidden physical columns. Unsplit readback requires equal visible/total row counts, and the header plus every validated global row must read `RowHidden=False`. Immutable snapshots retain global row, native file/configuration occurrence counts, canonical Number and quantity; settled tables and split pieces must preserve them, catching same-Number InnerLink/OuterLink reassignment, omitted rows and quantity drift. Split pieces retain their native global ranges, not local renumbering. Paper drive must retain distinct InnerLink/OuterLink rows and one T12/T24/T18 row with quantity 3, including the parked spare. No retries, fake rows or Number-based substitutes for native identity are permitted. Temporary native visibility controls and bulk diagnostic payloads are removed; split and saved/reopened associativity still require native qualification.

Paper drive authors BOM widths only while every real column is visible. Native2507 disproved the earlier claim that hidden201 caused the row-height explosion: PROPERTY4 had hidden Qty while leaving native201 visible. The unversioned width API has no `IncludeHidden` argument and does not inherit the visibility PROPERTY offset. Width setup rediscovers the unique trailing native column through the strict typed census, reads/exposes/restores it through the mapped visibility helpers, proves all-visible physical/visible type and header agreement, and checks each setter's actual return and every column's independent width readback. The retained native column keeps the existing 118 mm Description width solely to avoid changing another native dimension in this production canary; it is not a qualified hidden-row-minimum requirement. Its exact original hidden state is restored even on failure, and a restoration failure cannot mask the primary error. This window never rebinds Number, changes grouping or font, or adds a rebuild. Native2507 observed a 190 mm visible grid after hiding native201 correctly, but that unsplit control is not a production split/save/reopen qualification. Permanent split checks read each annotation's actual display-line grid: bounded ten-value native records must establish all five vertical boundaries and every repeated-header/data-row boundary with complete segment coverage. Missing, nonfinite, nonplanar, diagonal, extra or ambiguous geometry fails closed. Measured column intervals, top-to-bottom row intervals and the grid's top-left must independently agree with intended widths, native global-row heights and native annotation anchor before the measured rectangle is checked against its assigned field. Configured widths never supply missing geometry or normalize an ambiguous aggregate. Bounded raw grid, derived geometry and error evidence remain; temporary rendered-text/width observation bulk is removed. The SDK documents line encoding but not this table's display-coordinate or split-piece scope; production split geometry and saved/reopened readback still require native qualification.

Paper drive selects canonical `Default` native BOM membership at initial insertion, independently of its simplified rendered reference. The shared insertion helper's optional configuration override binds that one configuration before Number binding and normal width/height/split authoring; omitted overrides retain view-derived behavior. Top-level selection reads all available native configuration names, supplies the complete one-hot visibility array to `SetConfigurations(False, ...)`, and strictly reads that selection back before grouping or column authoring. Native2537 changed only the BOM configuration and observed the same attached pivot-screw balloon `* → 16 → *` across Simplified/Default/Simplified, with arm item 15 stable. All 43 source-document SHA-256/save-flag/active-configuration maps remained identical across those phases; 42 documents were already dirty, not clean. The late Default switch widened Qty from 12 to 21.427203109 mm: first-piece membership passed before its grid refused, so the second piece was not validated in that phase. This is why configuration selection precedes formatting instead of repairing a completed table.

Native2537 read both transgear isometric and inner views as `Default` after view operations; simplified creation policy does not establish their final configuration or identify which operation changed it. PD reads actual configuration against its selected BOM configuration immediately before each native balloon route, including the collar and the exploded platen view, which takes the full-detail role so it references `Default` at every ladder scale (native run 20261023T205501918Z: a `Default Simplified` occurrence resolved item `*` against the Default BOM); it never forces a view to pass. After the last rebuild, settled checks re-read native item text for every retained native balloon occurrence, including repeated stems, alongside attachment/leader and full split Number/Qty/membership/grid proofs. Circular item-text pivot notes are not native BOM balloons. Production all-43-row quantities 3/34/33, complete grids and saved/reopened associativity remain qualification gates, not results inferred from the controlled association experiment.

Installation checks remain with their subsystem, not the purchased identity. The platform's `dt_cone_swing_platform_checks` reads the retained `dt_swing_stop_screw_spec` application contract, which consumes the shared stock dimensions; extracting those checks must not restore the retired `dt_vn_swing_stop_screw_spec` import.

A configured part that loses a create-only cache publication adopts the winner's complete native/member archive, stamps the adopted execution identity, then validates its STEP/PNG certificate before succeeding. Pre-publication validation of the losing outputs is not evidence for the adopted winner. Missing or mismatched winner members fail closed; never regenerate them or rewrite their certificate from the losing build.

Longer shared identities are checked against native drawing geometry. Support-bar slot counterbores retain their proven screw-head clearance minimum with native asymmetric model limits; Detail C's text and leader must clear Section B-B. The measuring-stick section-A marker must clear the setting dimension without changing its value or section plane. Frame sheet 2 places the set-screw balloon below the measured BOM extent and verifies its ring and leader remain clear of the cap balloon after rebuilding.

#### Shared vendor transition table

The two-digit parent-scoped identities below were current from 2026-10-19 to 2026-10-20 and appear in evidence dated in that window. They are lookup keys, not aliases: no registry row, builder, drawing, module or current map entry carries them, and their Numbers stay reserved in their parents and are never reissued. Read a historical reference through this table to the current shared identity and, where the shared part is configured, to the member configuration.

| Former stem (2026-10-19) | Former Number | Former parent | Current stem | Configuration | Current Number |
|---|---|---|---|---|---|
| `pd-vn-chain-inner-link` | MHA-PD-VN-50 | `pd-paper-drive` | `sh-vn-chain-link` | `InnerLink` | MHA-SH-VN-50 |
| `pd-vn-chain-outer-link` | MHA-PD-VN-51 | `pd-paper-drive` | `sh-vn-chain-link` | `OuterLink` | MHA-SH-VN-50 |
| `dt-vn-fillister-screw` | MHA-DT-VN-50 | `dt-drive-train` | `sh-vn-brass-fillister-screw` | `Default` | MHA-SH-VN-51 |
| `fr-vn-fillister-screw` | MHA-FR-VN-50 | `fr-frame` | `sh-vn-brass-fillister-screw` | `Default` | MHA-SH-VN-51 |
| `pd-vn-fillister-screw` | MHA-PD-VN-52 | `pd-paper-drive` | `sh-vn-brass-fillister-screw` | `Default` | MHA-SH-VN-51 |
| `dt-vn-foot-screw` | MHA-DT-VN-58 | `dt-drive-train` | `sh-vn-fillister-screw-90280a108` | `Default` | MHA-SH-VN-52 |
| `dt-vn-swing-stop-screw` | MHA-DT-VN-53 | `dt-drive-train` | `sh-vn-fillister-screw-90280a108` | `Default` | MHA-SH-VN-52 |
| `pd-vn-latch-hook-bracket-screw` | MHA-PD-VN-59 | `pd-paper-drive` | `sh-vn-fillister-screw-90280a108` | `Default` | MHA-SH-VN-52 |
| `mg-vn-clamp-screw` | MHA-MG-VN-51 | `mg-magnifier` | `sh-vn-clamp-screw` | `Default` | MHA-SH-VN-53 |
| `pd-vn-clamp-screw` | MHA-PD-VN-53 | `pd-paper-drive` | `sh-vn-clamp-screw` | `Default` | MHA-SH-VN-53 |
| `ch-vn-arbor-set-screw` | MHA-CH-VN-53 | `ch-channel` | `sh-vn-arbor-set-screw` | `Default` | MHA-SH-VN-54 |
| `dt-vn-arbor-set-screw` | MHA-DT-VN-64 | `dt-drive-train` | `sh-vn-arbor-set-screw` | `Default` | MHA-SH-VN-54 |
| `mg-vn-thumb-screw` | MHA-MG-VN-50 | `mg-magnifier` | `sh-vn-thumb-screw` | `Default` | MHA-SH-VN-55 |
| `ms-vn-thumb-screw` | MHA-MS-VN-50 | `ms-measuring-stick` | `sh-vn-thumb-screw` | `Default` | MHA-SH-VN-55 |
| `mg-vn-lever-wire` | MHA-MG-VN-56 | `mg-magnifier` | `sh-vn-music-wire` | `LeverWire` | MHA-SH-VN-56 |
| `pn-vn-pen-wire` | MHA-PN-VN-57 | `pn-pen` | `sh-vn-music-wire` | `PenWire` | MHA-SH-VN-56 |
| `ch-rocker-arm-tl-vn-oblique-hold-down-stud` | MHA-CH-06-TL-VN-58 | `ch-rocker-arm-tl-oblique-jig` | `sh-vn-clamping-kit-hardware` | `HoldDownStud` | MHA-SH-VN-57 |
| `ch-rocker-arm-tl-vn-oblique-t-nut` | MHA-CH-06-TL-VN-59 | `ch-rocker-arm-tl-oblique-jig` | `sh-vn-clamping-kit-hardware` | `TNut` | MHA-SH-VN-57 |
| `ch-rocker-arm-tl-vn-oblique-flange-nut` | MHA-CH-06-TL-VN-60 | `ch-rocker-arm-tl-oblique-jig` | `sh-vn-clamping-kit-hardware` | `FlangeNut` | MHA-SH-VN-57 |

## Changes after the category cutover

A retired Number is never reused. A family added after a cutover takes the next free Number in its namespace: the next fabricated Number in its category, the next vendor Number from `50` under its direct parent assembly, the next shared vendor Number from `50` under SH, or the next TL Number under its fixture's parent part. It has no v39 stem or Number. This log is chronological: each entry uses the stem and Number current when it was written, so the `added` entries for the nineteen parent-scoped vendor identities of 2026-10-19 stand as written, and the `shared` entries at the end record their 2026-10-20 consolidation. Retired machine and fixture Numbers appear in their reserved two-digit form; retired category vendor families keep their category stem and Number, which have no current form. The tables above give each family's earlier identities, and the shared vendor transition table resolves a superseded parent-scoped identity to its shared identity and configuration.

| Change | Stem | Number | Note |
|---|---|---|---|
| retired | `pd-chain-sprocket` | MHA-PD-01 | orphan removed from assemblies in `29025dd34`; superseded by the MHA-PD-09 `pd-transgear-removable` sprocket configurations (#68; delivery #507 retired) |
| retired | `vn-hex-bolt` | MHA-VN-008 | orphan removed from the frame in `2ab7dc109`; no assembly uses this family (delivery #543 retired) |
| retired | `pd-latch-hook-bracket` | MHA-PD-21 | replaced by the one-piece formed MHA-PD-14 latch hook, screwed to the support bar by two MHA-SH-VN-52 screws (MHA-PD-VN-59 when this entry was written) |
| retired | `vn-latch-hook-rivet` | MHA-VN-045 | no replacement: the one-piece MHA-PD-14 latch hook has no riveted joint |
| retired | `vn-knife-hanger-washer` (old 1/2-inch family) | MHA-VN-026 | retired with the former 90126A211 washer; the new #10 washer took category Number MHA-VN-060 (now MHA-SM-VN-54), not a revived VN-026 |
| retired | `vn-transgear-collar-cross-pin` | MHA-VN-037 | no replacement: the MHA-PD-22 drive collar's true D-bore carried the torque on the knob shaft's D-flat (since #2409, the collar's pressed MHA-PD-VN-70 pin does) |
| retired | `ch-rocker-arm-tl-vise-stop` | MHA-CH-06-TL-01 | rocker shop fixture the rocker manufacturing route no longer uses; no registry, builder or drawing |
| retired | `ch-rocker-arm-tl-profile-fixture` | MHA-CH-06-TL-02 | rocker shop fixture the rocker manufacturing route no longer uses; no registry, builder or drawing |
| retired | `ch-rocker-arm-tl-diamond-pin` | MHA-CH-06-TL-03 | rocker shop fixture the rocker manufacturing route no longer uses; no registry, builder or drawing |
| retired | `ch-rocker-arm-tl-pivot-screw` | MHA-CH-06-TL-06 | rocker shop fixture the rocker manufacturing route no longer uses; no registry, builder or drawing |
| retired | `ch-rocker-arm-tl-pivot-washer` | MHA-CH-06-TL-07 | rocker shop fixture the rocker manufacturing route no longer uses; no registry, builder or drawing |
| retired | `ch-rocker-arm-tl-inspection-box` | MHA-CH-06-TL-08 | rocker shop fixture the rocker manufacturing route no longer uses; no registry, builder or drawing |
| retired | `ch-rocker-arm-tl-c-stop-bar` | MHA-CH-06-TL-09 | rocker shop fixture the rocker manufacturing route no longer uses; no registry, builder or drawing |
| added | `mg-vn-magnifying-bracket-screw` | MHA-MG-VN-53 | screws the MHA-MG-01 magnifying bracket to the MHA-SM-03 summing lever |
| added | `sm-vn-knife-mount-dowel` | MHA-SM-VN-53 | keys each MHA-SM-02 knife mount to the MHA-FR-02 crossbar |
| added | `mg-wheel-drum` | MHA-MG-10 | brass drum pressed on the MHA-MG-05 wheel spigot; carries the lever wire |
| added | `mg-vn-wheel-axle-back-washer` | MHA-MG-VN-54 | brass #10 washer between the MHA-MG-11 axle spacer and the MHA-MG-05 wheel hub |
| added | `mg-vn-wheel-axle-front-washer` | MHA-MG-VN-55 | brass #4 washer between the MHA-MG-05 wheel spigot face and the first MHA-MG-VN-52 nut; its Ø7.1 OD bears inside the Ø14.0 spigot end, clear of the MHA-MG-10 drum |
| added | `mg-wheel-axle-spacer` | MHA-MG-11 | brass sleeve on the MHA-MG-07 axle between the MHA-MG-08 wheel bar and the MHA-MG-VN-54 back washer; its length puts the MHA-MG-05 wheel's rim on the pen-rod line |
| added | `sm-gooseneck-spring-screw` | MHA-SM-04 | shop-turned 1/4-28 UNF slotted cheese-head screw clamps the counter spring's upper eye, seated on its plain Ø6.35 body, to the face of MHA-SM-01's solid end piece, in its blind 1/4-28 tap (owner rulings 2026-10-27 (#1951)), whose arm-end counterbore clears the screw's thread run-out |
| added | `pd-vn-platen-clip-screw` | MHA-PD-VN-65 | four brass #2-56 fillister screws hold the MHA-PD-03 platen clip to the MHA-PD-02 platen in place of the MHA-PD-VN-52 fillister screws |
| added | `sm-vn-knife-hanger-washer` (new #10 family) | MHA-SM-VN-54 | 18-8 SAE washer 96659A104 under the modified #10-24 hex-head MHA-SM-VN-52 Bolt on the MHA-FR-02 faced top; functional stem reused, retired Number never reused |
| retired | `pn-pen-marker` | MHA-PN-03 | replaced by the purchased MHA-PN-VN-56 Sharpie marker |
| added | `pn-vn-pen-marker` | MHA-PN-VN-56 | purchased Sharpie permanent marker, fine point (regular size), used uncapped; its cap-seat grip lies in the MHA-PN-05 v-block groove |
| added | `pn-vn-pen-rod-set-screw` | MHA-PN-VN-52 | #4-40 x 3/16 cup-point set screw in the MHA-PN-05 v-block, locking the MHA-PN-04 pen rod's pivot end |
| retired | `pn-vn-pen-rod-set-screw` | MHA-PN-VN-52 | 2026-11-03 (#2119): its 3/16 McMaster 91375A105 left .144 of full thread, under rule 18's 1.5 D (.168); replaced by the shared MHA-SH-VN-54 #4-40 x 1/4 cup point (McMaster 91375A106, .206); no registry, builder or drawing |
| added | `pn-vn-pen-adjust-nut` | MHA-PN-VN-53 | brass #0-80 jam nut on the MHA-PN-07 adjuster stud in the MHA-PN-04 pen rod's top |
| added | `pn-pen-adjust-screw` | MHA-PN-07 | turned brass #0-80 eye stud in the MHA-PN-04 pen rod's top, locked by the MHA-PN-VN-53 jam nut; the pen wire (now MHA-SH-VN-56 `PenWire`, then MHA-PN-VN-57) ties through its eye |
| added | `pn-vn-pen-hanger-nut` | MHA-PN-VN-54 | zinc-plated steel #8-32 hex nut on the strap front; holds the MHA-PN-02 pen hanger on the MHA-PN-VN-50 hanger screw through the strap's clearance hole |
| added | `pn-vn-pen-hanger-jam-nut` | MHA-PN-VN-55 | thin zinc-plated steel #8-32 hex nut jammed against the MHA-PN-VN-54 nut, locking the MHA-PN-VN-50 hanger screw |
| retired | `mg-lever-wire` | MHA-MG-09 | replaced by the purchased lever wire, MHA-MG-VN-56 when written and now MHA-SH-VN-56 `LeverWire` |
| retired | `pn-pen-wire` | MHA-PN-06 | replaced by the purchased pen wire, MHA-PN-VN-57 when written and now MHA-SH-VN-56 `PenWire` |
| added | `mg-vn-lever-wire` | MHA-MG-VN-56 | ASTM A228 music wire, 0.031 in, cut from McMaster-Carr 9666K56 coil; hooks on the MHA-MG-06 output fixture and wraps the MHA-MG-10 drum |
| added | `pn-vn-pen-wire` | MHA-PN-VN-57 | ASTM A228 music wire, 0.031 in, cut from the same McMaster-Carr 9666K56 coil; runs from the MHA-MG-05 wheel rim groove to the MHA-PN-07 adjuster stud's eye |
| added | `pd-vn-chain-connecting-link` | MHA-PD-VN-66 | McMaster 6261K108 clip-retained connecting link that joins the cut 6261K171 chain's two inner-link ends; MHA-PD-VN-51 keeps only the cut chain's 33 outer links |
| retired | `pd-vn-transgear-pivot-shim` | MHA-PD-VN-67 | 2026-10-31 owner ruling (#290): the MHA-PD-18 spot face is 0.5 shallower (floor 6.4 to 6.9 from the front face), which gives the MHA-PD-VN-63 spring the room the 98055A098 shim restored; no registry, builder or drawing; Number never reissued |
| added | `pd-vn-transgear-cluster-shim` | MHA-PD-VN-68 | 2026-11-01 owner ruling (#2124): 18-8 stainless shoulder shim, 1/8 ID x 1/4 OD x 0.005 in, McMaster-Carr 94773A606; shimmed between the MHA-PD-18 arm face and the MHA-PD-24 rear bushing to set the disc cluster's end float at assembly, so no cluster part is faced to fit |
| added | `dt-vn-locating-pin` | MHA-DT-VN-69 | rule-23 retention, owner ruling 2026-11-07 (MHA-DT-00 rubric sample, PR #2248): alloy-steel dowel pin, 1/16 x 3/8, Round x Chamfer ends, McMaster-Carr 98381A417; one in MHA-DT-00, the tip-block locating dowel: pressed to the floor of the MHA-DT-21 foot's blind .0620 REAM_H7 ream and a slip fit in the MHA-DT-20 plate's .0630 thru ream, match-drilled at MHA-DT-00 step 2, locating the MHA-DT-21 cone tip block on the MHA-DT-20 platform |
| retired | `ch-rocker-thrust-washer` | MHA-CH-09 | replaced by the purchased MHA-CH-VN-56 rocker thrust washer (owner, 2026-10-15: every washer is a purchased part) |
| added | `ch-vn-rocker-thrust-washer` | MHA-CH-VN-56 | carbon-steel ring shim, 1/4 ID x 3/8 OD x 0.031 in, McMaster-Carr 3088A429; one each end of the rocker bank on the MHA-CH-05 pivot shaft, the north one against the datum MHA-CH-08 ear |
| retired | `dt-crank-seat-washer` | MHA-DT-36 | deleted, owner ruling D1 2026-10-15: collar bears on the post boss |
| added | `ch-vn-bracket-hold-down-screw` | MHA-CH-VN-57 | McMaster 90280A196 #8-32 x 5/8 slotted narrow fillister, zinc-plated steel; one per MHA-CH-08 foot into MHA-FR-05's top-face seat (owner Q13c), so the transferred seat stays 11.5 thread / 14.7 drill; MHA-DT-VN-62 keeps the arbor pedestals |
| added | `ch-rocker-hub` | MHA-CH-12 | turned 1018 hub of the built-up MHA-CH-06 rocker arm (`component_of: ch-rocker-arm`); its Ø.4000 +.0009/+.0013 land is pressed into the MHA-CH-13 strap's reamed Ø.4000 +.0005/0 hole (.0004-.0013 diametral interference), then the bore and length are finished on MHA-CH-06 |
| added | `ch-rocker-strap` | MHA-CH-13 | 1018 flat strap of the built-up MHA-CH-06 rocker arm (`component_of: ch-rocker-arm`), milled from 1/8 x 2 flat to the finished outline and .098 thickness, with the reamed Ø.4000 hole for the MHA-CH-12 hub |
| added | `sm-vn-boss-hook-jam-nut` | MHA-SM-VN-55 | thin zinc-plated steel #10-24 narrow-profile hex nut jammed against the MHA-SM-03 boss top face, locking the MHA-SM-VN-50 counter anchor |
| added | `ch-anchor-jam-nut` | MHA-CH-14 | turned brass round #6-32 jam nut, Ø.260 ±.002, notched across its driven face for a forked driver, jammed against the MHA-SM-03 plate underside on each MHA-CH-VN-51 channel anchor; round because a hex overruns the .278 anchor pitch |
| added | `ch-rocker-arm-tl-vn-oblique-rail` | MHA-CH-06-TL-VN-50 | generic HIWIN-style HGR15 rail, 450 mm uncut, 8 holes at 60 pitch, E 15 (NUIBBYED-branded, not genuine HIWIN; Amazon B0C4DJNL33 kit of 2 rails + 4 HGH15CA carriages, sold by XIQI; hole count from the listing photos, pitch and end distance verified on receipt), one under each oblique trammel jig carriage, flush with its 17.32 in TL-20 bar's near end and overhanging the far end by 10.07 mm; Z0 preload and C accuracy not required, accepted by the fit-up play check (≤ 0.05 mm TIR at the pivot); bought fixture hardware modelled vendor-checked on HIWIN's HGR15 reference geometry for the jig assembly (was a genuine HIWIN special-order rail from Motion Constrained until 2026-11-04, issue #2177) (retired 2026-11-04 into the TL-VN-83 rail kit, below) |
| added | `ch-rocker-arm-tl-vn-oblique-carriage` | MHA-CH-06-TL-VN-51 | generic HIWIN-style HGH15CA carriage from the TL-VN-50 kit (NUIBBYED-branded, not genuine HIWIN), the two tightest of its four, one on each oblique trammel jig rail under a pivot block; Z0 preload and C accuracy not required, accepted by the fit-up play check (≤ 0.05 mm TIR at the pivot); bought fixture hardware modelled vendor-checked on HIWIN's HGH15CA reference geometry for the jig assembly (was a genuine HIWIN preloaded block from DigiKey/Midwest until 2026-11-04, issue #2177) (retired 2026-11-04 into the TL-VN-83 rail kit, below) |
| retired | `ch-rocker-arm-tl-vn-oblique-bearing` | MHA-CH-06-TL-VN-52 | 2026-10-23 plain-pivot simplification; owned 6200-2RS bearings remain shop stock without a jig identity; Number never reissued |
| added | `ch-rocker-arm-tl-vn-oblique-cl-dowel` | MHA-CH-06-TL-VN-53 | McMaster 98381A542 1/4 x 1 alloy-steel dowel (ASME B18.8.2, +.0001/+.0003), press-set above the actual riser in the oblique trammel jig carrier's CL hole; locates the rocker strap blank without standing above it; bought fixture hardware modelled for the jig assembly (was McMaster 91595A452 Ø6 x 20 m6 until 2026-10-31) |
| added | `ch-rocker-arm-tl-vn-oblique-leadscrew` | MHA-CH-06-TL-VN-54 | ReliaBot 600 mm T8 Tr8x2 SUS304 lead screw with brass nut (Amazon B085DDHJTW), cut to 410; the oblique trammel jig's feed screw in two KP08 pillow blocks; its nut is TL-VN-82; bought fixture hardware modelled datasheet-built for the jig assembly (was the ZYLtech HW-SC-T8x2-600 screw until 2026-11-04, issue #2177) (retired 2026-11-04 into the TL-VN-84 leadscrew kit, below) |
| changed | `ch-rocker-arm-tl-vn-oblique-leadscrew-nut` | MHA-CH-06-TL-VN-55 | ZYLtech HW-SC-T8x2-NUT brass nut (included with screw); mounts to the integral TL-32 feed-block lug (retired 2026-11-01, below) |
| added | `ch-rocker-arm-tl-vn-oblique-pillow-block` | MHA-CH-06-TL-VN-56 | uxcell KP08 pillow blocks (Amazon B0D2L8M4QR 6-pack, 55 x 13 x 28, Ø5 holes 42 apart) x2, one on each TL-28 end bracket, carrying the TL-VN-84 kit's leadscrew; axis height and foot thickness unpublished, verified on receipt; bought fixture hardware modelled datasheet-built for the jig assembly (was AMPEC KP08 from Bearings Direct until 2026-11-04, issue #2177) |
| added | `ch-rocker-arm-tl-vn-oblique-handwheel` | MHA-CH-06-TL-VN-57 | HARFINGTON Ø50 aluminium handwheel (Amazon B0DJ3DZT86), hub Ø26 x 14, Ø8 bore, rotating handle, two set screws supplied, on the TL-VN-84 kit's leadscrew; handle size, set-screw size and bore depth unpublished, verified on receipt; bought fixture hardware modelled datasheet-built for the jig assembly (was the MISUMI HOK40-HC8 wheel until 2026-11-04, issue #2177) |
| added | `ch-rocker-arm-tl-vn-oblique-hold-down-stud` | MHA-CH-06-TL-VN-58 | Precision Matthews 52PCCK-9/16-14mm kit 1/2-13 x 3 in STOCK studs x4, reworked at the unused upper free ends to 57.2 ±0.8 mm finished length; unchanged lower ends, loaded intervals, insertion and TL-20 table anchors; actual G ≥3 mm through both full hand sweeps and ≥one complete pitch beyond each seated nut with its full actual complete internal span engaged are required |
| added | `ch-rocker-arm-tl-vn-oblique-t-nut` | MHA-CH-06-TL-VN-59 | Precision Matthews 52PCCK-9/16-14mm kit 14 mm T-nuts x4, tapped 1/2-13, one under each TL-VN-58 stud; bought fixture hardware modelled datasheet-built for the jig assembly |
| added | `ch-rocker-arm-tl-vn-oblique-flange-nut` | MHA-CH-06-TL-VN-60 | Precision Matthews 52PCCK-9/16-14mm kit 1/2-13 flange nuts x4, one on each TL-VN-58 stud on the TL-20 base bar's top face; bought fixture hardware modelled datasheet-built for the jig assembly |
| added | `ch-rocker-arm-tl-vn-oblique-rail-screw` | MHA-CH-06-TL-VN-61 | McMaster 91251A197 #8-32 X 3/4 SHCS x16, eight a rail: holds an HGR15 rail to its TL-20 base bar, tapped THRU; bought fixture hardware modelled for the jig assembly |
| added | `ch-rocker-arm-tl-vn-oblique-bracket-screw` | MHA-CH-06-TL-VN-62 | McMaster 91251A196 #8-32 X 5/8 SHCS x8: holds a TL-28 end bracket (4 each) to the TL-20 base bar, up from the bar's underside into the bracket, tapped THRU; bought fixture hardware modelled for the jig assembly |
| retired | `ch-rocker-arm-tl-vn-oblique-block-screw` | MHA-CH-06-TL-VN-63 | 2026-10-23 integral feed block removes the separate bracket joint; Number never reissued |
| changed | `ch-rocker-arm-tl-vn-oblique-carriage-screw` | MHA-CH-06-TL-VN-64 | McMaster 91290A168 M4 X 20 SHCS x8, each cut to fit its counterbore floor at assembly: four each for TL-22 and TL-32 onto their HGH15CA carriages |
| changed | `ch-rocker-arm-tl-vn-oblique-kp08-screw` | MHA-CH-06-TL-VN-65 | McMaster 91255A150 #6-32 X 5/8 BHCS x4 at 1.0 N·m: holds the uxcell KP08 blocks to the raised TL-28 end brackets through the blocks' Ø5 holes, the Ø.262 button head covering each hole by 0.827 mm at full float (was McMaster 91251A150 #6-32 X 5/8 SHCS until 2026-11-04, owner option (b): its Ø.226 head covered the Ø5 hole by only 0.37 mm against 0.75 mm float) |
| changed | `ch-rocker-arm-tl-vn-oblique-nut-screw` | MHA-CH-06-TL-VN-66 | McMaster 91355A581 #4-40 X 3/4 flanged button head x2: holds the TL-27 feed nut to TL-32's lug through its Ø.170 clearance holes, tapped THRU, the flanges directly on the brass (was Olander 4C50BHCA #4-40 X 1/2 BHCS x4 on the bought TL-VN-55 flange until 2026-11-01; the flange replaced a #4 SHCS on 2026-11-02, whose head could not seat flat at the nut's fit-up eccentricity, Codjiflo P1 on #2112) (retired 2026-11-04, below) |
| added | `ch-rocker-arm-tl-vn-oblique-riser-screw` | MHA-CH-06-TL-VN-67 | McMaster 91771A112 #4-40 X 5/8 flat head x8: four hold the TL-24 riser to the TL-21 carrier, tapped THRU, and four hold the TL-VN-84 kit's feed nut to TL-32's lug in Ø4.6 82° countersinks on the nut's 16 mm PCD at 0.3 N·m, the lug's taps transferred through the seated nut; seat the head and keep the factory tip unless actual interference prevents assembly; bought fixture hardware modelled for the jig assembly (was x4, riser only, until 2026-11-04) |
| added | `ch-rocker-arm-tl-vn-oblique-clamp-screw` | MHA-CH-06-TL-VN-68 | McMaster 91251A541 1/4-20 X 7/8 SHCS x1: the CR clamp, clamping the rocker-arm strap and the riser down on the TL-21 carrier, tapped THRU; used full length, its tip standing below the carrier clear of the pivot blocks, over the rails; bought fixture hardware modelled for the jig assembly |
| added | `ch-rocker-arm-tl-vn-oblique-lever-screw` | MHA-CH-06-TL-VN-69 | McMaster 91251A583 5/16-18 X 1 SHCS x2: holds the TL-26 feed lever to the TL-21 carrier, tapped THRU, each head on a TL-VN-71 wedge-lock pair; bought fixture hardware modelled for the jig assembly |
| retired | `ch-rocker-arm-tl-vn-oblique-block-washer` | MHA-CH-06-TL-VN-70 | 2026-10-23 integral feed block removes its only joint; Number never reissued |
| added | `ch-rocker-arm-tl-vn-oblique-lever-washer` | MHA-CH-06-TL-VN-71 | McMaster 91812A230 5/16 wedge-lock washer pair x2: one under each TL-VN-69 feed lever screw head on the TL-26 lever's top face, the mechanical lock for the screws that carry the operator's reversing push and pull on the lever (rule 23); bought fixture hardware modelled for the jig assembly |
| retired | `ch-rocker-arm-tl-vn-oblique-nut-washer` | MHA-CH-06-TL-VN-72 | the #4 flat washer under each MHA-CH-06-TL-VN-66 nut screw head; removed when the nut screws became button heads bearing directly on the nut's flange (owner ruling 2026-10-20); no registry, builder or drawing, and the Number is never reissued |
| retired | `ch-rocker-arm-tl-filing-button` | MHA-CH-06-TL-04 | standalone rocker shop fixture no registered assembly references (tooling retirement 2026-10-21); no registry, builder or drawing |
| retired | `ch-rocker-arm-tl-filing-stud` | MHA-CH-06-TL-05 | standalone rocker shop fixture no registered assembly references (tooling retirement 2026-10-21); no registry, builder or drawing; its former hub-filing-button inventory geometry is historical, last at `45952b66bc:cad/process/shop/inventory.toml` |
| retired | `ch-rocker-arm-tl-riser-block` | MHA-CH-06-TL-10 | standalone rocker shop fixture no registered assembly references (tooling retirement 2026-10-21); no registry, builder or drawing; its former riser-block inventory geometry is historical, last at `45952b66bc:cad/process/shop/inventory.toml` |
| retired | `ch-rocker-arm-tl-strap-shim-stack` | MHA-CH-06-TL-11 | standalone rocker shop fixture no registered assembly references (tooling retirement 2026-10-21); no registry, builder or drawing; its former shim-stack inventory geometry is historical, last at `45952b66bc:cad/process/shop/inventory.toml` |
| retired | `ch-rocker-arm-tl-filing-stand` | MHA-CH-06-TL-12 | standalone rocker shop fixture no registered assembly references (tooling retirement 2026-10-21); no registry, builder or drawing; its former filing-stand inventory geometry is historical, last at `45952b66bc:cad/process/shop/inventory.toml` |
| retired | `ch-rocker-arm-tl-outline-template` | MHA-CH-06-TL-13 | standalone rocker gauge no registered assembly references (tooling retirement 2026-10-21); no registry, builder or drawing; its orphaned profile check (`ch_rocker_arm_profile_check.py`) and `gauges.arm-outline-template` record were deleted (#2888) and are historical, last at `ebd3bf3b44` |
| retired | `ch-rocker-arm-tl-trammel-pivot-block` | MHA-CH-06-TL-14 | standalone rocker trammel kit part no registered assembly references (tooling retirement 2026-10-21); the oblique trammel jig MHA-CH-06-TL-00 is the current rocker trammel; no registry, builder or drawing |
| retired | `ch-rocker-arm-tl-trammel-scriber-block` | MHA-CH-06-TL-15 | standalone rocker trammel kit part no registered assembly references (tooling retirement 2026-10-21); the oblique trammel jig MHA-CH-06-TL-00 is the current rocker trammel; no registry, builder or drawing |
| retired | `ch-rocker-arm-tl-trammel-scriber-point` | MHA-CH-06-TL-16 | standalone rocker trammel kit part no registered assembly references (tooling retirement 2026-10-21); the oblique trammel jig MHA-CH-06-TL-00 is the current rocker trammel; no registry, builder or drawing |
| retired | `ch-rocker-arm-tl-trammel-setting-bar` | MHA-CH-06-TL-17 | standalone rocker trammel gauge no registered assembly references (tooling retirement 2026-10-21); no registry, builder or drawing; its former setting-bar inventory geometry is historical, last at `45952b66bc:cad/process/shop/inventory.toml` |
| retired | `ch-rocker-arm-tl-trammel-pivot-point` | MHA-CH-06-TL-18 | standalone rocker trammel kit part no registered assembly references (tooling retirement 2026-10-21); the oblique trammel jig MHA-CH-06-TL-00 is the current rocker trammel; no registry, builder or drawing |
| retired | `ch-rocker-arm-tl-trammel-pivot-plate` | MHA-CH-06-TL-19 | standalone rocker trammel kit part no registered assembly references (tooling retirement 2026-10-21); no registry, builder or drawing; its former pivot-plate inventory geometry is historical, last at `45952b66bc:cad/process/shop/inventory.toml` |
| retired | `ch-pivot-bracket-tl-ledge` | MHA-CH-08-TL-01 | standalone pivot-bracket shop fixture no registered assembly references (tooling retirement 2026-10-21); no registry, builder or drawing; its print references and geometry are historical, last at `45952b66bc:cad/process/shop/inventory.toml` |
| retired | `ch-pivot-bracket-tl-angle-plate` | MHA-CH-08-TL-02 | standalone pivot-bracket shop fixture no registered assembly references (tooling retirement 2026-10-21); no registry, builder or drawing; its print references and geometry are historical, last at `45952b66bc:cad/process/shop/inventory.toml` |
| retired | `dt-cone-pivot-post-tl-bond-cradle` | MHA-DT-05-TL-01 | standalone cone-pivot-post S6 bond fixture no registered assembly references (tooling retirement 2026-10-21); no registry, builder or drawing; `cad/config/dimensions.yaml` retains descriptive geometry only, not matched-seat/pin-top limits, and its former shop-inventory geometry is historical at `45952b66bc:cad/process/shop/inventory.toml`; the former limits remain historical at `fcfc947c4:cad/scripts/dt_cone_pivot_post_tl_bond_cradle_spec.py` and its drawing |
| retired | `dt-cone-pivot-post-tl-saw-cradle` | MHA-DT-05-TL-02 | standalone cone-pivot-post S10 saw fixture no registered assembly references (tooling retirement 2026-10-21); no registry, builder or drawing; its print references and geometry are historical, last at `45952b66bc:cad/process/shop/inventory.toml` |
| retired | `dt-cone-pivot-post-tl-cap-jaw-button` | MHA-DT-05-TL-03 | standalone cone-pivot-post S11 vise-hold fixture no registered assembly references (tooling retirement 2026-10-21); no registry, builder or drawing; its print references and geometry are historical, last at `45952b66bc:cad/process/shop/inventory.toml` |
| retired | `dt-cone-pivot-post-tl-soft-jaw` | MHA-DT-05-TL-04 | standalone cone-pivot-post S11 vise-hold fixture no registered assembly references (tooling retirement 2026-10-21); no registry, builder or drawing |
| shared | `sh-vn-chain-link` | MHA-SH-VN-50 | 2026-10-20: McMaster 6261K171 chain members consolidated from `pd-vn-chain-inner-link` MHA-PD-VN-50 (`InnerLink`, 34 installed) and `pd-vn-chain-outer-link` MHA-PD-VN-51 (`OuterLink`, 33 installed); one cut 2 ft chain, closed by the parent-scoped MHA-PD-VN-66 connecting link; PD-VN-50 and PD-VN-51 reserved |
| shared | `sh-vn-brass-fillister-screw` | MHA-SH-VN-51 | 2026-10-20: McMaster 90114A511 consolidated from `dt-vn-fillister-screw` MHA-DT-VN-50, `fr-vn-fillister-screw` MHA-FR-VN-50 and `pd-vn-fillister-screw` MHA-PD-VN-52 (`Default`); those Numbers reserved |
| shared | `sh-vn-fillister-screw-90280a108` | MHA-SH-VN-52 | 2026-10-20: McMaster 90280A108 consolidated from `dt-vn-foot-screw` MHA-DT-VN-58, `dt-vn-swing-stop-screw` MHA-DT-VN-53 and `pd-vn-latch-hook-bracket-screw` MHA-PD-VN-59 (`Default`, the foot's unshifted stock frame; the swing-stop placement and application colours stay in its occurrences); those Numbers reserved |
| shared | `sh-vn-clamp-screw` | MHA-SH-VN-53 | 2026-10-20: McMaster 90280A201 consolidated from `mg-vn-clamp-screw` MHA-MG-VN-51 and `pd-vn-clamp-screw` MHA-PD-VN-53 (`Default`); those Numbers reserved |
| shared | `sh-vn-arbor-set-screw` | MHA-SH-VN-54 | 2026-10-20: McMaster 91375A106 consolidated from `ch-vn-arbor-set-screw` MHA-CH-VN-53 and `dt-vn-arbor-set-screw` MHA-DT-VN-64 (`Default`; alloy steel, Rockwell C45, black oxide unchanged); those Numbers reserved |
| shared | `sh-vn-thumb-screw` | MHA-SH-VN-55 | 2026-10-20: McMaster 91882A221 consolidated from `mg-vn-thumb-screw` MHA-MG-VN-50 and `ms-vn-thumb-screw` MHA-MS-VN-50 (`Default`); those Numbers reserved |
| shared | `sh-vn-music-wire` | MHA-SH-VN-56 | 2026-10-20: McMaster 9666K56 wire forms consolidated from `mg-vn-lever-wire` MHA-MG-VN-56 (`LeverWire`) and `pn-vn-pen-wire` MHA-PN-VN-57 (`PenWire`); one two-sheet reference package, still DO NOT RELEASE with developed cut lengths unmodelled; those Numbers reserved |
| shared | `sh-vn-clamping-kit-hardware` | MHA-SH-VN-57 | 2026-10-20: Precision Matthews 52PCCK-9/16-14mm kit members consolidated from `ch-rocker-arm-tl-vn-oblique-hold-down-stud` MHA-CH-06-TL-VN-58 (`HoldDownStud` x4), `ch-rocker-arm-tl-vn-oblique-t-nut` MHA-CH-06-TL-VN-59 (`TNut` x4) and `ch-rocker-arm-tl-vn-oblique-flange-nut` MHA-CH-06-TL-VN-60 (`FlangeNut` x4); `usage_scope: tooling`, jig only, never a machine BOM row; TL-VN-58 to TL-VN-60 reserved |
| retired | `ch-rocker-arm-tl-oblique-pivot-pin` | MHA-CH-06-TL-23 | 2026-10-23 purchased shoulder-screw pivot replaces the bearing cartridge; Number never reissued |
| retired | `ch-rocker-arm-tl-oblique-hub-pin` | MHA-CH-06-TL-25 | 2026-10-23 purchased gauge pin replaces the turned locator; Number never reissued |
| retired | `ch-rocker-arm-tl-oblique-nut-bracket` | MHA-CH-06-TL-29 | 2026-10-23 merged into TL-32; Number never reissued |
| retired | `ch-rocker-arm-tl-oblique-pivot-cap` | MHA-CH-06-TL-30 | 2026-10-23 shoulder-screw head provides lift capture; Number never reissued |
| retired | `ch-rocker-arm-tl-oblique-pivot-retainer` | MHA-CH-06-TL-31 | 2026-10-23 shoulder-screw head provides lift capture; Number never reissued |
| retired | `ch-rocker-arm-tl-vn-oblique-pivot-cap-screw` | MHA-CH-06-TL-VN-73 | 2026-10-23 cartridge removed; Number never reissued |
| retired | `ch-rocker-arm-tl-vn-oblique-pivot-clevis-pin` | MHA-CH-06-TL-VN-74 | 2026-10-23 cartridge removed; Number never reissued |
| retired | `ch-rocker-arm-tl-vn-oblique-pivot-cotter` | MHA-CH-06-TL-VN-75 | 2026-10-23 cartridge removed; Number never reissued |
| retired | `ch-rocker-arm-tl-vn-oblique-pivot-lock-wire` | MHA-CH-06-TL-VN-76 | 2026-10-23 cartridge removed; Number never reissued |
| added | `ch-rocker-arm-tl-oblique-feed-block` | MHA-CH-06-TL-32 | 2026-10-23 integral rail-1 block and nut lug from 6061 1 × 3-1/2 in bar |
| added | `ch-rocker-arm-tl-vn-oblique-pivot-screw` | MHA-CH-06-TL-VN-77 | Huyett BLTS40-0375-1500188P extended-thread shoulder screw x2, 3/8 × 1-1/2, 5/16-18, thread shop-cut to .570 (was McMaster 90323A492 until 2026-10-31) |
| added | `ch-rocker-arm-tl-vn-oblique-pivot-spacer` | MHA-CH-06-TL-VN-78 | AluminumSpacers.com AS62-18-40 6061 spacer x2, .382 ID × .625 OD × .625 (was McMaster 92871A359 until 2026-10-31) |
| added | `ch-rocker-arm-tl-vn-oblique-pivot-shim` | MHA-CH-06-TL-VN-79 | Huyett SHIM-0375-008 steel shim x10 nominal (five a support), 3/8 × 5/8 × .008; select fitting stock SHIM-0375-004/-008/-020 for measured running gap (was McMaster DIN 988 98055A118 until 2026-10-31) |
| added | `ch-rocker-arm-tl-vn-oblique-hub-pin` | MHA-CH-06-TL-VN-80 | McMaster 23065A855-23065A4 Class Z NO-GO .4000 plug gauge x1, 2 in supply, abrasive-cut to .79 and bonded (was McMaster 2281A11-6410N695 Ø10.2000 until 2026-10-31) |
| added | `dt-cone-gear-tl-index-plate` | MHA-DT-03-TL-01 | 2026-11-02 BS-0 dividing-head index plate with 57-, 51- and 24-hole circles for the 114T, 102T and 96T cone gears the stock plates cannot index; best-guess sizes pending measurement (#2157) |
| added | `dt-cone-gear-tl-indexing` | MHA-DT-03-TL-00 | 2026-11-02 one-part tooling assembly holding the index plate on the BS-0 head, so the plate belongs to a registered fixture kit; never in a machine assembly or BOM |
| added | `dt-cone-gear-tl-phasing-comb` | MHA-DT-03-TL-02 | Owner ruling 2026-11-09 (C1 keyed, [PR #1992](https://github.com/pedropaulovc/harmonic-analyzer/pull/1992), tip phasing option b1): flat steel comb with one blade per cone gear T030, T024, T018, T012 and T006 in the tooth space beside its phase-0 tooth at shop-row bands (single blade, owner ruling 2026-11-10), clocking the LOCTITE 638-bonded tip gears to the keyed T030 at MHA-DT-00 step 1; enrolled in the `dt-cone-gear-tl-indexing` kit (MHA-DT-03-TL-00 was already that kit's assembly Number); never in a machine assembly or BOM |
| added | `dt-cone-tip-gear-tl-form-cutter` | MHA-DT-37-TL-01 | 2026-11-12 (#2358): DT6-FORM1 single-point form bit, 1/8 O1 drill rod with the T006 tooth-space form on a zero-rake face, 10° front and 3° side clearance; enrolled in the `dt-cone-tip-gear-tl-cutter` kit; never in a machine assembly or BOM |
| added | `dt-cone-tip-gear-tl-cutter-bar` | MHA-DT-37-TL-02 | 2026-11-12 (#2358): 3/8 cold-finished fly-cutter bar, reamed cross hole for the TL-01 bit and #4-40 tap for the shared MHA-SH-VN-54 set screw; enrolled in the `dt-cone-tip-gear-tl-cutter` kit; never in a machine assembly or BOM |
| added | `dt-cone-tip-gear-tl-cutter` | MHA-DT-37-TL-00 | 2026-11-12 (#2358): fly-cutter kit, the TL-01 bit in the TL-02 bar held by one MHA-SH-VN-54 set screw at the stick-out the fitter sheet states; never in a machine assembly or BOM |
| added | `dt-cone-gear-tl-keyed-arbor` | MHA-DT-03-TL-03 | Issue #2465: keyed tooth-cutting arbor for T030..T120 (MHA-DT-03) and the 64T (MHA-DT-07), cut on their finished bore and keyway so the teeth are clocked to the keyway; between centres, or gripped in the BS-0 3-jaw for the 64T; enrolled in `dt-cone-gear-tl-arbor`; never in a machine assembly or BOM |
| added | `dt-cone-gear-tl-arbor-collar` | MHA-DT-03-TL-04 | Issue #2465: the arbor's backing collar, members C175, C100 and C050 (Ø1.75, Ø1.00, Ø.50), one per setup, the largest under each blank's root; never in a machine assembly or BOM |
| added | `dt-cone-gear-tl-arbor` | MHA-DT-03-TL-05 | Issue #2465: tooling assembly holding the keyed arbor, its key, the three collars and the nut, so they belong to a registered fixture kit; never in a machine assembly or BOM |
| added | `dt-cone-gear-tl-arbor-key` | MHA-DT-03-TL-06 | Issue #2465: 1/16 square undersized key stock cut to .15 and bonded in the arbor's keyseat; a made part because McMaster's only undersized 1/16 stock, 98830A511, is already MHA-DT-VN-71's SKU; never in a machine assembly or BOM |
| added | `dt-cone-gear-tl-vn-arbor-nut` | MHA-DT-03-TL-VN-50 | Issue #2465: McMaster 95462A505 grade 5 zinc-plated 1/4-28 hex nut clamping the arbor's collar and blank; never in a machine assembly or BOM |
| added | `dt-cone-gear-tl-round-arbor` | MHA-DT-03-TL-07 | 2026-11-20, [#2356](https://github.com/pedropaulovc/harmonic-analyzer/issues/2356): round tooth-cutting arbor for T024 (MHA-DT-03), cut on its finished Ø.250 bore, which the keyed arbor cannot carry (its 1/4-28 nut and smallest collar stand over T024's root). Owner ruling 2026-11-20 (Pedro), [#2356](https://github.com/pedropaulovc/harmonic-analyzer/issues/2356#issuecomment-7051703304): "Option 2. #8-32 end, Ø.38 collar, purchased #8-32 nut under the root, no tail centre; the overhung compliance (1.85-2.59x the 64T setup, estimated 0.65-1.3x its deflection at the lighter 48 DP cut) is accepted." Gripped in the BS-0 3-jaw, no centre holes; a standalone shop tool (no kit assembly), so its #8-32 nut (McMaster 90480A009) is bought with the kit and given no stem or Number (the fixture-hardware rule above; its fit is asserted in `dt_cone_gear_tl_round_arbor_spec`); never in a machine assembly or BOM |
| added | `dt-cone-gear-tl-round-arbor-collar` | MHA-DT-03-TL-08 | 2026-11-20, #2356 (the same ruling): the round arbor's one backing collar, Ø.38 × .30 from 3/8 bar left at stock, drilled through with a #1 (.228) drill (wall .069 at the printed worst case), under T024's root; never in a machine assembly or BOM |
| added | `ch-rocker-strap-tl-sub-plate` | MHA-CH-13-TL-01 | 2026-11-17 owner ask: 6061-T6511 sub-plate holding one MHA-CH-13 strap blank on tape for its NC programs; fence and end stop milled integral (Y0, X0 of the strap's G54), hub counterbore and four edge-clamp pockets; enrolled in `ch-rocker-strap-tl-fixture`; never in a machine assembly or BOM |
| added | `ch-rocker-strap-tl-hub-plug` | MHA-CH-13-TL-02 | 2026-11-17: stepped turned plug in TL-01's counterbore whose pilot locates the blank's reamed hub hole; never in a machine assembly or BOM |
| added | `ch-rocker-strap-tl-hub-washer` | MHA-CH-13-TL-03 | 2026-11-17: turned washer under the hub screw, sized inside the strap programs' hub keep-out; never in a machine assembly or BOM |
| added | `ch-rocker-strap-tl-vn-edge-clamp` | MHA-CH-13-TL-VN-50 | 2026-11-17: Mitee-Bite Pitbull 26000 edge clamp with its supplied 4-40 x 3/8 socket head cap screw, one installed form (x4); never in a machine assembly or BOM |
| added | `ch-rocker-strap-tl-vn-hub-screw` | MHA-CH-13-TL-VN-51 | 2026-11-17 (owner ruling: "Use a 1/4-20 hub screw"): McMaster 91255A539 1/4-20 x 5/8 button head socket cap screw clamping the blank's hub through TL-03 into TL-01; never in a machine assembly or BOM |
| added | `ch-rocker-strap-tl-fixture` | MHA-CH-13-TL-00 | 2026-11-17: tooling assembly holding TL-01, TL-02, TL-03, four TL-VN-50 and TL-VN-51, so they belong to a registered fixture kit; never in a machine assembly or BOM |
| changed | `dt-cone-gear-tl-phasing-comb` | MHA-DT-03-TL-02 | Owner ruling 2026-11-13 ("gear phasing comb is overengineered; should be cut to shape from single sheet of brass or other metal"): one .020 in shim sheet cut to shape, the stock's thickness the blades' thickness, every size at the title block (was a 3/32 in 1018 plate with blades milled thin from both faces at shop-row bands); owner, 2026-11-14 (#2734): the cone stands on its journal and the sheet is a flat U clipped over its tip, both arms on T036, a spring arm's second T030 blade holding it from leaning; .020 in half-hard C26000 brass (owner ruling 2026-11-14: ".020 half-hard brass"; OnlineMetals 1589) |
| added | `dt-cylinder-gear-tl-cam-fixture` | MHA-DT-12-TL-01 | 2026-11-12 (#2361): steel lathe fixture held in the 4-jaw; each MHA-DT-12 gear's bore slides on a stub at the cam throw and a clock pin in its notched tooth space sets the cam phase, so the integral cam is turned on it; never in a machine assembly or BOM |
| added | `dt-cylinder-gear-tl-vn-cam-stub` | MHA-DT-12-TL-VN-50 | McMaster 97175A344 pull-out dowel, 3/8 × 3/4, tapped 10-32, pressed in the cam fixture as its stub |
| added | `dt-cylinder-gear-tl-vn-cam-clock-pin` | MHA-DT-12-TL-VN-51 | McMaster 23065A503 class Z gauge pin, .0375, cut to length and pressed in the cam fixture as its clock pin |
| added | `dt-cylinder-gear-tl-vn-cam-clamp-screw` | MHA-DT-12-TL-VN-52 | McMaster 91251A337 10-32 × 5/16 socket head screw, the cam fixture's clamp into the stub's tap |
| added | `dt-cylinder-gear-tl-vn-cam-clamp-washer` | MHA-DT-12-TL-VN-53 | McMaster 92141A011 #10 18-8 washer under the cam fixture's clamp screw |
| added | `dt-cylinder-gear-tl-cam-turning` | MHA-DT-12-TL-00 | 2026-11-12 (#2361) tooling assembly holding the cam fixture and its bought stub, clock pin, clamp screw and washer; the gear is the workpiece and is not placed; never in a machine assembly or BOM |
| retired | `ch-rocker-arm-tl-vn-oblique-leadscrew-nut` | MHA-CH-06-TL-VN-55 | 2026-11-01 owner ruling (item 4): the shop-made TL-27 feed nut replaces the bought flange nut, so TL-32's lug needs no spigot recess; no registry, builder or drawing; Number never reissued |
| added | `ch-rocker-arm-tl-oblique-feed-nut` | MHA-CH-06-TL-27 | 2026-11-01 shop-made Tr8x2 RH nut from brass 360-H02 3/4 × 1-1/4 in bar, faced to .40, on two TL-VN-66 screws into TL-32's lug |
| added | `ch-rocker-arm-tl-vn-oblique-nut-dowel` | MHA-CH-06-TL-VN-81 | 2026-11-03 Main ruling on Codjiflo P1: McMaster 98381A438 3/32 x 1/2 alloy-steel dowel x1 (ASME B18.8.2, +.0001/+.0003), the TL-27 feed nut's positive anti-rotation key, slip in the nut and pressed into the TL-32 lug; bought fixture hardware modelled for the jig assembly |
| retired | `ch-rocker-arm-tl-oblique-feed-nut` | MHA-CH-06-TL-27 | 2026-11-04 owner ruling (feed nut option B): the ReliaBot leadscrew's included brass flange nut, spigot faced off, replaces the shop-made nut (TL-VN-82, below); no registry, builder or drawing; Number never reissued |
| retired | `ch-rocker-arm-tl-vn-oblique-nut-dowel` | MHA-CH-06-TL-VN-81 | 2026-11-04 owner ruling (feed nut option B): the bought flange nut is held by four TL-VN-67 flat-head screws whose clamp friction resists the feed torque, so no anti-rotation dowel; no registry, builder or drawing; Number never reissued |
| added | `ch-rocker-arm-tl-vn-oblique-feed-nut` | MHA-CH-06-TL-VN-82 | 2026-11-04 owner ruling (feed nut option B): the T8x2 brass flange nut supplied with the ReliaBot TL-VN-54 leadscrew (Amazon B085DDHJTW; flange Ø22 x 3.5, 4 x Ø3.5 on PCD 16, body Ø10.2 x 10), its Ø10.2 x 1.5 spigot faced off (13.5 overall as fitted) and its four holes countersunk 82° to Ø4.6, flange flat on the TL-32 lug's -X face on four TL-VN-67 #4-40 X 5/8 flat-head screws at 0.3 N·m, holes at 45°; bought fixture hardware modelled datasheet-built for the jig assembly (the next free TL-VN Number; retired TL-VN-55 is never reissued) (never released; superseded the same day by the TL-VN-84 leadscrew kit's `FeedNut`, below) |
| retired | `ch-rocker-arm-tl-vn-oblique-nut-screw` | MHA-CH-06-TL-VN-66 | 2026-11-04 owner ruling relayed by Main: the TL-VN-82 feed nut's four screws are the TL-VN-67 riser screw's SKU (McMaster 91771A112 #4-40 X 5/8 82° flat head), so no separate nut-screw identity; no registry, builder or drawing; Number never reissued |
| retired | `ch-rocker-arm-tl-vn-oblique-rail` | MHA-CH-06-TL-VN-50 | 2026-11-04 owner ruling (relayed by Main, answering Codjiflo P3 on #2187, comment 4473182209): each multi-form kit SKU is one native model with its members as configurations; the rail is now the `Rail` configuration of TL-VN-83; no registry, builder or drawing; Number never reissued |
| retired | `ch-rocker-arm-tl-vn-oblique-carriage` | MHA-CH-06-TL-VN-51 | 2026-11-04 owner ruling (#2187 comment 4473182209): the carriage is now the `Carriage` configuration of TL-VN-83; no registry, builder or drawing; Number never reissued |
| retired | `ch-rocker-arm-tl-vn-oblique-leadscrew` | MHA-CH-06-TL-VN-54 | 2026-11-04 owner ruling (#2187 comment 4473182209): the leadscrew is now the `LeadScrew` configuration of TL-VN-84; no registry, builder or drawing; Number never reissued |
| reserved | `ch-rocker-arm-tl-vn-oblique-feed-nut` | MHA-CH-06-TL-VN-82 | 2026-11-04 owner ruling (#2187 comment 4473182209): never released; the feed nut is the `FeedNut` configuration of TL-VN-84; the Number stays reserved and is never reissued |
| added | `ch-rocker-arm-tl-vn-oblique-rail-kit` | MHA-CH-06-TL-VN-83 | 2026-11-04 owner ruling (#2187 comment 4473182209; owner exception to the SH naming clause for a single-assembly multi-form kit): one native model of the NUIBBYED HGR15 kit (Amazon B0C4DJNL33, sold by XIQI, one kit bought at USD 48.99) with configurations `Rail` ×2 (generic HIWIN-style HGR15, 450 mm uncut, 8 holes at 60 pitch, E 15, flush with its 17.32 in TL-20 bar's near end and overhanging the far end by 10.07 mm) and `Carriage` ×2 (generic HIWIN-style HGH15CA, the two tightest of the kit's four); NUIBBYED-branded, not genuine HIWIN; owner P1-A (2026-11-07, PR #2236) supersedes the original .05 acceptance with ≤ 0.02 mm TIR at the shoulder-screw head while rocking the carrier sideways to the rail by hand. Z0 preload and C accuracy are not required for a passing carriage; if none passes, TL-00 calls for a preloaded (Z0/ZA) HGH15CA, without a new inventory purchase; bought fixture hardware for the jig assembly |
| added | `ch-rocker-arm-tl-vn-oblique-leadscrew-kit` | MHA-CH-06-TL-VN-84 | 2026-11-04 owner ruling (#2187 comment 4473182209; same exception): one native model of the ReliaBot 600 mm T8 Tr8x2 screw and brass nut (Amazon B085DDHJTW, sold by ReliaBot, USD 18.99) with configurations `LeadScrew` ×1 (SUS304, cut to 410, in two KP08 pillow blocks) and `FeedNut` ×1 (flange Ø22 x 3.5, 4 x Ø3.5 on PCD 16, body Ø10.2 x 10, Ø10.2 x 1.5 spigot faced off to 13.5 overall, four holes countersunk 82° to Ø4.6, flat on the TL-32 lug's -X face on four TL-VN-67 screws at 0.3 N·m, holes at 45°); bought fixture hardware for the jig assembly |
| changed | `ch-rocker-arm-tl-oblique-base-bar` | MHA-CH-06-TL-20 | 2026-11-06 oblique simplification PR2: one native model, one Number, with configurations `Bar1` (rail 1, the four #8 end-bracket holes, #12 drill Ø.189 counterbored from below) and `Bar2` (rail 2, plain; turned over in the jig) ×1 each, each drawn on its own sheet (BAR 1, BAR 2) of the one drawing; the jig BOM lists BASE BAR 1 and BASE BAR 2 as member rows |
| changed | `ch-rocker-arm-tl-oblique-end-bracket` | MHA-CH-06-TL-28 | Owner A″ 2026-11-07: two #29 THRU bores at the unchanged KP08 42 mm span; full #8-32 thread .370-.496 in from the bar face and .429-.555 in from the KP08 face. Owned hand taps, plug start then bottoming finish; unused middle thread may double-cut but neither screw enters the opposed-phase cut. TL-20 counterbores .200 ±.005; 1 in bracket stock and axis height unchanged. No extension-tap purchase required. |
| changed | `ch-rocker-arm-tl-vn-oblique-rail-screw` | MHA-CH-06-TL-VN-61 | Owner A″ and R4 cutover 2026-11-07: McMaster 91251A197 #8-32 X 3/4 SHCS ×19, one BOM row: 16 rail screws and the CL/CR/HUB clamps (instances 17/18/19) into TL-21's ordinary #8-32 THRU taps, the HUB tapped in situ and bearing on hub washer MHA-CH-06-TL-VN-85 (top-hat MHA-CH-06-TL-52 until 2026-11-13). The four lower TL-28 screws belong to TL-VN-62. |
| changed | `ch-rocker-arm-tl-vn-oblique-bracket-screw` | MHA-CH-06-TL-VN-62 | Owner A″: McMaster 91251A196 #8-32 X 5/8 SHCS ×8: four down through KP08 feet at 1.0 N·m, four up through TL-20's .200 counterbores at 2.8 N·m, no washers. Same Number/SKU, one BOM row; both thread-entry limits protect the complete screw reaches. |
| retired | `ch-rocker-arm-tl-vn-oblique-kp08-screw` | MHA-CH-06-TL-VN-65 | 2026-11-06 owner ruling (Main, option B): the KP08 screws are the #8-32 X 5/8 SHCS TL-VN-62; McMaster 91255A150 #6-32 button heads leave the jig; no registry, builder or drawing; Number never reissued |
| retired | `ch-rocker-arm-tl-vn-oblique-hub-pin` | MHA-CH-06-TL-VN-80 | 2026-11-06 R3 hold-down: the bonded gauge pin cannot take a clamp screw; the R4 cutover (2026-11-07) holds the HUB with the common screw and top-hat washer instead; no registry, builder or drawing; Number never reissued |
| retired | `ch-rocker-arm-tl-vn-oblique-cl-dowel` | MHA-CH-06-TL-VN-53 | 2026-11-07 owner ruling 4: the CL end clamp takes the common MHA-CH-06-TL-VN-61 screw; no registry, builder or drawing; Number never reissued |
| retired | `ch-rocker-arm-tl-vn-oblique-clamp-screw` | MHA-CH-06-TL-VN-68 | 2026-11-07 owner ruling 4: the CR end clamp takes the common MHA-CH-06-TL-VN-61 screw; no registry, builder or drawing; Number never reissued |
| added | `ch-rocker-arm-tl-oblique-hub-washer` | MHA-CH-06-TL-52 | 2026-11-06 turned C360 brass top-hat washer x1 (owner ruling 5, 2026-11-07: Ø11 flange, spigot Ø9.95 ±.05 x .35 long, 13/64 bore, flange edges broken .005 max), seated under the common MHA-CH-06-TL-VN-61 HUB clamp screw on the strap; TL-35 stays retired and is not reused |
| retired | `dt-crank-pin-eye` | MHA-DT-28 | 2026-11-08 owner ruling (#2144 item 9.2): the 3603T354 jack chain's end link is screwed flat to the MHA-DT-06 arm through its own eye, so the formed brass anchor eye is not needed; no registry, builder or drawing; Number never reissued |
| retired | `dt-vn-keeper-chain-link` | MHA-DT-VN-66 | 2026-11-08 owner ruling (#2144 item 9.2): the keeper is one open jack-chain strand, not a bead-chain loop, so the 3606T811 loop link is not needed; no registry, builder or drawing; Number never reissued |
| added | `dt-vn-keeper-chain-screw` | MHA-DT-VN-70 | 2026-11-08 owner ruling (#2144 item 9.2): brass #2-56 x 1/4 slotted binding-head screw, McMaster-Carr 92443A077, x1; clamps the MHA-DT-VN-65 chain's end link to the MHA-DT-06 arm's #2-56 tap through the link's eye, in place of the MHA-SH-VN-51 fillister screw that clamped the MHA-DT-28 eye |
| retired | `sm-gooseneck-spring-screw` | MHA-SM-04 | Owner ruling 2026-11-08 (Pedro), #2144 item 11.4: the shop-turned 1/4-28 cheese-head screw that clamped the counter spring's upper eye gives way to the purchased MHA-SM-VN-56 shoulder screw, the eye riding free on its shoulder (superseding #1951's clamped eye); no registry, builder or drawing; stem and Number never reissued |
| added | `sm-vn-gooseneck-shoulder-screw` | MHA-SM-VN-56 | Owner ruling 2026-11-08 (Pedro), #2144 item 11.4: McMaster-Carr 91829A566 slotted 18-8 stainless precision shoulder screw, 1/4 x 3/8 in shoulder, 10-24 thread (owner ruling 2026-11-08 (Pedro), #2144 item 11.4: bare slotted McMaster 91829A566, washer dropped); its shoulder seats on the gooseneck's end face in a plain blind tap (the MHA-SM-01 end piece's at the time; the MHA-SM-05 end plug's since owner rulings 2026-11-08 (Pedro), #2315), and the MHA-SM-VN-51 upper eye rides free on it |
| added | `sm-gooseneck-end-plug` | MHA-SM-05 | Owner rulings 2026-11-08 (Pedro), #2315: turned AISI 1018 end plug, its own part with its own drawing and MHA-SM-00 BOM row and step (not `component_of`): Ø.500 head x .60, flush with MHA-SM-01's tube, and a Ø.363 spigot x .42 turned to the measured tube bore (.0040-.0098 clearance), bonded into MHA-SM-01's faced arm end with LOCTITE 638 at MHA-SM-00 and cured 24 h before the screw goes in; tapped #10-24 UNC-2B blind before bonding for the MHA-SM-VN-56 shoulder screw (owner minor RV-01: ENGAGEMENT .220 MIN (1.16D)); bare, no plating. It replaces MHA-SM-01's brazed end piece; no sleeve and no MHA-SM-06 |
| added | `dt-vn-cone-shaft-key` | MHA-DT-VN-71 | Owner decision C1 keyed, 2026-11-09 ([PR #1992](https://github.com/pedropaulovc/harmonic-analyzer/pull/1992)): 1008-1045 carbon steel machine key stock, 1/16 x 1/16, undersized, McMaster-Carr 98830A511, cut to length, x1; sits in the MHA-DT-04 land-1 keyseat and drives the 64T (MHA-DT-07) and T030-T120 (MHA-DT-03) through their broached keyways, superseding the land-1 D-flat of the 2026-09-28 ruling |
| added | `dt-cone-tip-gear` | MHA-DT-37 | Owner decision C1 keyed, 2026-11-09 ([PR #1992](https://github.com/pedropaulovc/harmonic-analyzer/pull/1992)): T006 cut solid in C67500 with its six DT6-FORM1 leaves, an integral Ø.0625 spigot bonded in the MHA-DT-04 socket and through MHA-DT-03-T012/-T018, and an integral Ø.0625 pivot carrying MHA-DT-38 and running in MHA-DT-39; replaces the T006 configuration of MHA-DT-03, whose `MHA-DT-03-T006` qualifier retires |
| added | `dt-cone-tip-bushing` | MHA-DT-38 | Owner decision C1 keyed, 2026-11-09 ([PR #1992](https://github.com/pedropaulovc/harmonic-analyzer/pull/1992)): turned C36000 brass bushing pressed on the MHA-DT-37 pivot against the T006 leaves; its north face bears on the MHA-DT-39 end screw |
| added | `dt-cone-tip-end-screw` | MHA-DT-39 | Owner decision C1 keyed, 2026-11-09 ([PR #1992](https://github.com/pedropaulovc/harmonic-analyzer/pull/1992)): McMaster-Carr 91794A558 18-8 slotted fillister 1/4-28 x 5/8 with a drilled and reamed pivot hole in its threaded end; real machining, so it carries the subsystem prefix, not a vendor Number; threads into MHA-DT-21 and sets the cone shaft's end play |
| retired | `dt-vn-cone-tip-collar` | MHA-DT-VN-54 | Owner decision C1 keyed, 2026-11-09 ([PR #1992](https://github.com/pedropaulovc/harmonic-analyzer/pull/1992)): the bonded T024 and the end screw replace the set-screw collar on the terminal D-flat; no registry, builder or drawing; Number never reissued |
| retired | `dt-vn-cone-tip-adjuster` | MHA-DT-VN-55 | Owner decision C1 keyed, 2026-11-09 ([PR #1992](https://github.com/pedropaulovc/harmonic-analyzer/pull/1992)): the MHA-DT-39 end screw replaces the #10-32 cup-point adjuster (McMaster-Carr 94025A164); no registry, builder or drawing; Number never reissued |
| retired | `ch-anchor-jam-nut` | MHA-CH-14 | 2026-11-09 owner ruling (#2326): the real machine has no jam nuts on the spring hooks, since nothing torques them; the 20 MHA-CH-VN-51 anchors thread straight into the MHA-SM-03 plate; no registry, builder or drawing; Number never reissued |
| retired | `sm-vn-boss-hook-jam-nut` | MHA-SM-VN-55 | 2026-11-09 owner ruling (#2326): as MHA-CH-14, the MHA-SM-VN-50 counter anchor threads straight into the MHA-SM-03 boss with no 90760A140 jam nut; no registry, builder or drawing; Number never reissued |
| retired | `ch-rod-pivot-pin` | MHA-CH-10 | 2026-11-11 (#2339): the shop-made drill-rod pin is replaced by the purchased MHA-SH-VN-58 `RodPin` member; no registry, builder or drawing; Number never reissued |
| retired | `ch-bar-pivot-pin` | MHA-CH-11 | 2026-11-11 (#2339): the shop-made drill-rod pin is replaced by the purchased MHA-SH-VN-58 `BarPin` member; no registry, builder or drawing; Number never reissued |
| shared | `sh-vn-pivot-pin` | MHA-SH-VN-58 | 2026-11-11 (#2339): McMaster-Carr 90145A299 18-8 stainless 5/64 x 5/16 dowel (0/+.0002 in diameter), one SKU in two installed members, `RodPin` x20 (rod fork, .240 long installed) and `BarPin` x20 (bar notch, .250 long installed), each pressed through and dressed flush at MHA-CH-00; replaces MHA-CH-10 and MHA-CH-11 |
| added | `pd-vn-transgear-hub-key-pin` | MHA-PD-VN-69 | Main ruling 2026-11-11 ([#2409](https://github.com/pedropaulovc/harmonic-analyzer/issues/2409)): alloy-steel dowel pin, 1/16 x 5/16, Round x Chamfer ends, Rockwell C47 minimum, McMaster-Carr 98381A416, x1; the MHA-PD-17 disc hub's bore is plain round, and this pin, pressed along a chord of the hub body into a .0615 ream to its stop, lies with its side over the MHA-PD-10 feed sleeve's existing flat and keys the hub to the sleeve; the flat runs out at the nose, so the hub slides off with the pin in it |
| added | `pd-vn-transgear-collar-flat-pin` | MHA-PD-VN-70 | Main ruling 2026-11-11 ([#2409](https://github.com/pedropaulovc/harmonic-analyzer/issues/2409)): 18-8 stainless steel dowel pin, 1/16 x 3/16, chamfered ends, unhardened, McMaster-Carr 90145A414, x1; pressed to the floor of a blind .0615 ream parallel to the MHA-PD-22 drive collar's round bore, so its crest forms the drive flat on the MHA-PD-08 knob shaft's D-flat; the collar's rear-face facing to fit faces it flush (cut to length only) |
| retired | `ch-rocker-arm-tl-oblique-hub-washer` | MHA-CH-06-TL-52 | Owner ruling 2026-11-13 ([#2448](https://github.com/pedropaulovc/harmonic-analyzer/issues/2448)): the turned top-hat washer and its traveler give way to the bought MHA-CH-06-TL-VN-85 flat washer, the holding's cutter-gap floor becoming > 0; no registry, builder or drawing; stem and Number never reissued |
| added | `ch-rocker-arm-tl-vn-oblique-hub-washer` | MHA-CH-06-TL-VN-85 | Owner ruling 2026-11-13 ([#2448](https://github.com/pedropaulovc/harmonic-analyzer/issues/2448)): McMaster-Carr 90231A116 brass #8 SAE flat washer (ASME B18.21.1 Table 11 No. 8 Type A: ID .188 +.008/-.005, OD .438 +.015/-.005, thickness .036-.065), used as supplied, x1; seated flat on the strap over the reamed hub hole under the common MHA-CH-06-TL-VN-61 HUB clamp screw, which centres it |
| retired | `pd-platen-rack` | MHA-PD-05 | Owner rulings 2026-11-13 ([#2410](https://github.com/pedropaulovc/harmonic-analyzer/issues/2410)): no backer and no solder; the soldered rack and backer are replaced by the bare purchased strip MHA-PD-26 screwed to the MHA-PD-27 bottom guide rail; no registry, builder or drawing; stem and Number never reissued |
| added | `pd-feed-rack` | MHA-PD-26 | Owner rulings 2026-11-13 ([#2410](https://github.com/pedropaulovc/harmonic-analyzer/issues/2410)): the same purchased SDP/SI A 1B12-Y324 3/16 square brass rack strip (32 DP, PA20), cut to the platen width, with four #0-80 taps in its flat top on tooth centres 22 rack pitches apart; screwed by them to the MHA-PD-27 rail underside with four 91794A055 fillisters at stock length |
| added | `pd-platen-bottom-guide` | MHA-PD-27 | Owner rulings 2026-11-13 ([#2410](https://github.com/pedropaulovc/harmonic-analyzer/issues/2410)): the platen's bottom guide rail, MHA-PD-11's .40-deep section grown 8.27 mm downward to .616 so the MHA-PD-26 strip seats on its underside; its top and four lock taps stay where the bottom MHA-PD-11 rail's were, its five platen-screw taps are transferred from MHA-PD-02 at MHA-PD-00 with the crests set, and four stepped #48 holes take the rack screws; MHA-PD-11 is now the top rail only (x1) |
| retired | `pd-vn-transgear-disc-screw` | MHA-PD-VN-55 | 2026-11-14 ([#2410](https://github.com/pedropaulovc/harmonic-analyzer/issues/2410)): the rack screws use the same McMaster-Carr 91794A055 at stock length, so the cut disc screws became the `DiscScrew` member of the shared MHA-SH-VN-59; no registry, builder or drawing; stem and Number never reissued, no alias |
| shared | `sh-vn-fillister-screw-91794a055` | MHA-SH-VN-59 | 2026-11-14 ([#2410](https://github.com/pedropaulovc/harmonic-analyzer/issues/2410)): McMaster-Carr 91794A055 18-8 stainless #0-80 x 1/4 slotted fillister, one SKU in two modelled forms, `DiscScrew` x3 (MHA-PD-06 disc to the MHA-PD-17 hub flange, each tip cut to fit at MHA-PD-00; was MHA-PD-VN-55) and `RackScrew` x4 (MHA-PD-26 strip to the MHA-PD-27 rail, untrimmed); four more spare `RackScrew` stock, heads filed off and ends filed to a point, are MHA-PD-00's transfer screws (tools, not BOM quantity) |
| retired | `ch-rocker-arm-tl-oblique-jig` | MHA-CH-06-TL-00 | Owner ruling 2026-11-17 (#2885): the oblique trammel jig is deleted with every part only it used, including the TL-20 base bar, its CAM recipe and posted NC; no registry, builder or drawing; Numbers never reissued |
| retired | `ch-rocker-arm-tl-oblique-*` | MHA-CH-06-TL-20, TL-21, TL-22, TL-24, TL-26, TL-28, TL-32 | Owner ruling 2026-11-17 (#2885): the jig's made parts; no registry, builder or drawing; Numbers never reissued |
| retired | `ch-rocker-arm-tl-vn-oblique-*` | MHA-CH-06-TL-VN-56, VN-57, VN-61, VN-62, VN-64, VN-67, VN-69, VN-71, VN-77, VN-78, VN-79, VN-83, VN-84, VN-85 | Owner ruling 2026-11-17 (#2885): the jig's purchased parts; no registry, builder or drawing; Numbers never reissued |
| retired | `sh-vn-clamping-kit-hardware` | MHA-SH-VN-57 | Owner ruling 2026-11-17 (#2885): the Precision Matthews clamping kit served only the jig; no registry, builder or drawing; Number never reissued |
| retired | `dt-cone-gear-tl-indexing` | MHA-DT-03-TL-00 | Owner ruling 2026-11-17 (#2885): a shop tool may stand alone, so the one-sheet wrapper that existed only to give the index plate (and the phasing comb) a registered assembly is deleted; the index plate MHA-DT-03-TL-01 and comb MHA-DT-03-TL-02 stay as standalone shop tools; no registry, builder or drawing; Number never reissued |
| retired | `ch-vn-rocker-bank-spring` | MHA-CH-VN-54 | Owner ruling 2026-11-18 ([#3114](https://github.com/pedropaulovc/harmonic-analyzer/issues/3114)): each MHA-CH-06 rocker arm floats on the MHA-CH-05 pivot shaft and is located along the bank by its own MHA-CH-03 connecting rod, so the hub stack is no longer preloaded and the McMaster-Carr 9714K24 wave disc spring is not needed; no registry, builder or drawing; stem and Number never reissued |
| retired | `ch-vn-rocker-thrust-washer` | MHA-CH-VN-56 | Owner ruling 2026-11-18 ([#3114](https://github.com/pedropaulovc/harmonic-analyzer/issues/3114)): with the arms floating, no hub bears on an MHA-CH-08 ear, so both McMaster-Carr 3088A429 ring shims are not needed; no registry, builder or drawing; stem and Number never reissued |
| changed | `dt-cone-tip-end-screw` | MHA-DT-39 | Owner ruling 2026-11-20 ([#2726](https://github.com/pedropaulovc/harmonic-analyzer/issues/2726), "B"): McMaster-Carr 91794A559 18-8 slotted fillister 1/4-28 x 3/4 with the same reamed pivot hole, in the .44 MHA-DT-21, keeping 1.5D full thread at the printed limits (was McMaster-Carr 91794A558 1/4-28 x 5/8 at 1.39D in the .43 block until 2026-11-20) |
| changed | `dt-cone-tip-bushing` | MHA-DT-38 | Owner ruling 2026-11-20 ([#2469](https://github.com/pedropaulovc/harmonic-analyzer/issues/2469)): LOCTITE 638 bonded slip fit on the MHA-DT-37 pivot, its bore reamed .0625 with the stems' reamer (was pressed on the pivot until 2026-11-20) |
| added | `pd-transgear-knob-bush` | MHA-PD-28 | Owner ruling 2026-11-20 (Pedro), [#2425](https://github.com/pedropaulovc/harmonic-analyzer/issues/2425): "Variant of C ; I noticed there was a missing screw and an extra pin in current design; updated: C:\Users\pedro\Downloads\TransgearArmPlate.png". Turned AISI 1018 CF bush from the bought 5/8 round: Ø.52 hub whose face takes the MHA-PD-15 ring, Ø.4375 FN2 press from its shoulder through the flat .197 MHA-PD-19 plate, pressed from face A until the shoulder seats and its Ø.249 bore reamed through after pressing at MHA-PD-00, hub face to rear face 1.143 ±.002; it replaces MHA-PD-19's notch, hub and boss as the knob journal's bearing, and the MHA-PD-16 cup's O.D. matches its .44 rear stub |
| added | `pd-vn-transgear-knob-cup-screw` | MHA-PD-VN-71 | Owner ruling 2026-11-20 (Pedro), [#2425](https://github.com/pedropaulovc/harmonic-analyzer/issues/2425): McMaster-Carr 91794A079 18-8 stainless slotted fillister #2-56 x 3/8, x1; on the knob axis through the MHA-PD-16 cup's web into a blind #2-56 tap in the MHA-PD-08 journal's rear end, the cup's pilot bonded on the journal end with LOCTITE 641 at MHA-PD-00, the end float set at fit-up by facing the cup's front |
| retired | `pd-vn-transgear-knob-cup-pin` | MHA-PD-VN-62 | Owner ruling 2026-11-20 (Pedro), [#2425](https://github.com/pedropaulovc/harmonic-analyzer/issues/2425): "Variant of C ; I noticed there was a missing screw and an extra pin in current design; updated: C:\Users\pedro\Downloads\TransgearArmPlate.png". The MHA-PD-VN-71 screw and the LOCTITE 641 bond replace the McMaster-Carr 98296A031 spring pin and its match-drilled cross hole; no registry, builder or drawing; stem and Number never reissued, no alias |
| retired | `ch-rocker-strap-tl-hub-washer` | MHA-CH-13-TL-03 | Owner ruling 2026-11-23: "The washer is then a #10 SAE washer you already own (McMaster 96659A104, .219 x .500, pack of 100 from PO 1103PCAMPOS), used as supplied. The made washer, its drawing and its lathe traveler are deleted."; the bought MHA-CH-13-TL-VN-52 replaces it; no registry, builder, drawing or traveler; stem and Number never reissued, no alias |
| added | `ch-rocker-strap-tl-vn-hub-washer` | MHA-CH-13-TL-VN-52 | Owner rulings 2026-11-23 (as above, and "Pick one washer from the pack of 100 by measurement and keep it with the fixture: OD .505 or under and bore .220 or under"): McMaster-Carr 96659A104 18-8 #10 SAE flat washer (ASME B18.21.1 Table 11 No. 10), x1, one washer selected by measurement, marked and kept with the MHA-CH-13-TL-00 fixture, centred by eye under the MHA-CH-13-TL-VN-51 screw; never in a machine assembly or BOM. Its own tooling identity, not a shared one with the machine's MHA-SM-VN-54 (the same SKU, used as supplied): this one is a single washer selected to limits of its own and marked, so it is not interchangeable with the pack (coordinator ruling 2026-11-23) |
| changed | `ch-rocker-strap-tl-vn-hub-screw` | MHA-CH-13-TL-VN-51 | Owner ruling 2026-11-23 ("change the screw to #10-32. The sub-plate's tapped hole becomes #10-32 and the plug's bore .201 (#7 drill)."), reversing 2026-11-17's "Use a 1/4-20 hub screw": McMaster-Carr 91255A267 #10-32 UNF x 5/8 button head socket cap screw through TL-VN-52 into TL-01 (was McMaster-Carr 91255A539 1/4-20 x 5/8 through TL-03 until 2026-11-23) |
| changed | `ch-rocker-strap-tl-fixture` | MHA-CH-13-TL-00 | Owner ruling 2026-11-23: the kit is TL-01, TL-02, the bought TL-VN-52, four TL-VN-50 and TL-VN-51 (was with the made TL-03 until 2026-11-23); two parts made, not three |
| added | `pd-vn-feed-rack-screw` | MHA-PD-VN-72 | Owner ruling 2026-11-26 ([#3738](https://github.com/pedropaulovc/harmonic-analyzer/issues/3738)): McMaster-Carr 91794A060 18-8 stainless #0-80 x 1/2 slotted fillister, x4; screws the MHA-PD-26 feed rack to the MHA-PD-27 bottom guide rail on .219 deep Ø.125 counterbores, replacing the `RackScrew` member of MHA-SH-VN-59; four spare screws become MHA-PD-00's transfer screws |
| changed | `sh-vn-fillister-screw-91794a055` | MHA-SH-VN-59 | Owner ruling 2026-11-26 ([#3738](https://github.com/pedropaulovc/harmonic-analyzer/issues/3738)): narrowed to the three cut-to-fit MHA-PD-06 disc screws (`Default`, qty 3) after the four rack screws moved to MHA-PD-VN-72 |
| added | `pn-pen-hanger-pin` | MHA-PN-08 | Owner ruling 2026-11-29 (operation video 4/4 at 9:30): two Ø1/16 x .37 in alignment pins cut from on-hand 1/16 in O1 drill rod (McMaster 8893K115), vertically stacked between the two hanger screws; match-drilled 1/16 through MHA-PN-02 and .25 deep into MHA-MG-08 at assembly, MHA-PN-02 opened to #52 for slip fit, pins bonded to the MHA-MG-08 hole floors with LOCTITE 638 |
| retired | `pn-vn-hanger-screw` | MHA-PN-VN-50 | Owner ruling 2026-11-29 (operation video 4/4 at 9:30): replaced by two front-driven shared #4-40 x 3/8 fillister screws `sh-vn-fillister-screw-90280a108` (MHA-SH-VN-52) into tapped holes in MHA-MG-08; no registry, builder or drawing; stem and Number never reissued |
| retired | `pn-vn-pen-hanger-nut` | MHA-PN-VN-54 | Owner ruling 2026-11-29 (operation video 4/4 at 9:30): the two MHA-SH-VN-52 screws thread directly into MHA-MG-08, so no #8-32 nut remains on the pen hanger; no registry, builder or drawing; stem and Number never reissued |
| retired | `pn-vn-pen-hanger-jam-nut` | MHA-PN-VN-55 | Owner ruling 2026-11-29 (operation video 4/4 at 9:30): retired with MHA-PN-VN-50 and MHA-PN-VN-54; no registry, builder or drawing; stem and Number never reissued |
| retired | `ch-rocker-strap-tl-hub-plug` | MHA-CH-13-TL-02 | Owner ruling 2026-11-30 (Pedro, relayed by Main): "A, retire TL-02. Use a feeler gauge instead for the wrong-end check". The plug located nothing (the fence and end stop locate the blank) and needed 9/16 in 6061 round to order; the counterbore stays as the hub drill's and reamer's relief, empty. No registry, builder, drawing or traveler; stem and Number never reissued, no alias; its last sources are at `bfb90eb809` |
| changed | `ch-rocker-strap-tl-fixture` | MHA-CH-13-TL-00 | Owner ruling 2026-11-30: the kit is TL-01, the bought TL-VN-52, four TL-VN-50 and TL-VN-51 (was with the made TL-02 until 2026-11-30); one part made |
| changed | `ch-rocker-strap-tl-sub-plate` | MHA-CH-13-TL-01 | Owner ruling 2026-11-30 (#3730, option B: "wall 1.877 ±.002, tap 1.665 .XX ... use a shim if needed"): the clamp pockets' back wall at 1.877 ±.002 (was 1.875) and the clamp taps at 1.66 (was 1.650); the hub counterbore no longer names a plug |
| retired | `dt-cylinder-gear-tl-vn-cam-clock-pin` | MHA-DT-12-TL-VN-51 | Owner ruling 2026-11-30 (Pedro, tooling panel Q2): "B: a stepped clock pin turned from owned 1/16 O1, the shank pressed in a Ø.0615 ream"; the made MHA-DT-12-TL-02 replaces the bought .0375 gauge pin (McMaster 23065A503) with its .0365 reamer and #65 drill; no registry, builder or drawing; stem and Number never reissued, no alias |
| added | `dt-cylinder-gear-tl-cam-clock-pin` | MHA-DT-12-TL-02 | Owner ruling 2026-11-30 (as above; ruling A the same day bonds the shank instead of pressing it): stepped clock pin turned from 1/16 O1 drill rod, its .0375 tip in the gear's notched tooth space, its shank turned to a slip fit in MHA-DT-12-TL-01's .0615 ream and bonded with Loctite 638; never in a machine assembly or BOM |
| retired | `dt-cylinder-gear-tl-vn-cam-clamp-washer` | MHA-DT-12-TL-VN-53 | Owner ruling 2026-11-30 (Pedro, tooling panel Q3): check the owned Bonost assortment first, else a made washer with numbers; no assortment washer clears the cut and bears on the brass, and the bought 92141A011 dished under the clamp screw's head; replaced by the made MHA-DT-12-TL-03; no registry, builder or drawing; stem and Number never reissued, no alias |
| added | `dt-cylinder-gear-tl-cam-clamp-washer` | MHA-DT-12-TL-03 | Owner ruling 2026-11-30 (as above): .045 thick 4140 washer turned from owned 1/2 in bar under the cam fixture's clamp screw, its ring bearing on the gear's cam face clear of the turning tool; never in a machine assembly or BOM |
| changed | `dt-cylinder-gear-tl-cam-turning` | MHA-DT-12-TL-00 | Owner rulings 2026-11-30 (as above): the kit is TL-01, the made TL-02 and TL-03, and the bought TL-VN-50 and TL-VN-52 (was with the bought TL-VN-51 and TL-VN-53 until 2026-11-30) |
