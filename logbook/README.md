# Logbook: learning to machine

I am a software engineer. I designed this machine in CAD without ever having cut
metal. Before I can write a machining book, I have to become a machinist.

This directory is that process. Its goal is to learn hobby machining skills by
building the harmonic analyzer. It holds a beginner's lathe and milling
course, sized to exactly what this project needs, plus the log of actually
working through it.

The primary goal is my own competence. The book is downstream: every chapter in
[`book/`](../book/README.md) Part III gets written from the module here that
taught me the operation, and every part chapter in Part IV from the entry where
I actually cut the part. Nothing gets taught that hasn't been done.

Current Learning and Manufacture workstream status and sequencing live in the
[Harmonic Analyzer project](https://github.com/users/pedropaulovc/projects/1).
Module maturity and bench results remain in this directory.

Current part and assembly identities are listed in the
[subsystem identity guide](../cad/docs/subsystem-identities.md), including the
old-to-current lookup. Dated entries retain their original identifiers, links
and measurements; use the guide when comparing them with current CAD.

## Layout

| path | what |
|---|---|
| [`curriculum/`](curriculum/README.md) | The course. Twelve modules, M00 to M11, each motivated by and ending with a real part of the analyzer or of a jig used to build it. |
| [`entries/`](entries/README.md) | Dated practice log. One entry per session: what I set out to do, what happened, what it cost. |
| [`SKILLS.md`](SKILLS.md) | The matrix. Skill, module, parts it unlocks, book chapter it feeds. |
| [`progress.md`](progress.md) | Derived roll-ups of hours, parts made, scrap and current technical blockers. |

## How the course is built

Every module starts from a part the build needs and ends by making it. That
part is either in the analyzer or in the shop tooling, the jigs and fixtures,
made to build it. No practice pieces for their own sake. If a module can't be
closed by making something the build needs, it doesn't belong in the course.

Modules are ordered by what the build needs next rather than by textbook order.
Parting off to a length tolerance comes early because thirty-eight bushings
whose lengths set the channel pitch come early. The mill is CNC-converted and
milled parts run from G-code posted with FreeCAD's CAM (owner ruling
2026-11-17), so the mill track teaches workholding, zeroing, proving a program
in air and checking the part. The rocker strap is the first part routed for
the CNC mill. The lathe stays manual.

Every module also makes its common mistakes on purpose first: on scrap, with a
small cut, one change at a time, before doing the job right. You only recognize
a cut going wrong once you have seen one go wrong. The
[rules](curriculum/README.md#the-twist-break-it-on-purpose-first) are in the
curriculum.

Competency is measured, not felt. Each module has a check with a number in it,
like "hold ±0.02 mm across five consecutive parts", instead of "feel confident
turning".

The gear modules are the long pole and there is no point pretending otherwise.
Stock cutters cover every gear except the six-tooth cone, so M10 includes
making that one cutter, and it is scheduled with the most slack.

## References on hand

All in [`references/`](../references/), which is a git submodule:

- `machining-for-hobbyists-getting-started/`, the beginner spine, a chapter per topic
- `machinerys-handbook/`, the lookup, with a local search index
- `gears-and-gear-cutting/`, whose ch. 12 forms cutters with a button tool (the Eureka device there only relieves them)
- `jet-bd-920n-operators-manual.pdf`, historical reference for the former JET lathe only
- `magxact-mx100m-mill-dro-manual/`, the mill's DRO
- `pm-1127vf-lb-manual/`, the 2015 DC-motor edition of the PM-1127VF-LB manual (PDF plus page text). It is not confirmed for the installed VFD lathe, whose belt speed ranges (see [`cad/process/shop/`](../cad/process/shop/)) differ from the manual's 50-850/110-1800 rpm (see below)

The installed lathe is the Precision Matthews PM-1127VF-LB. Its manual is
unresolved: verify the machine's build year and nameplate, then obtain the
matching manufacturer manual. The [archived 2015 PM manual](https://archive.org/download/pm-1440-gs-v-3-2020-10/Precision%20Matthews/PM-1127VF-LB-Manual-2015.pdf)
covers an earlier DC-motor version, not the VFD configuration recorded from
catalogue data in the inventory. Do not use it as the installed lathe's manual
unless nameplate/build identification and Precision Matthews confirmation
establish that it applies.

## Machines

The shop's machines, workholding, gauges and traveler tooling are in
[`cad/process/shop/`](../cad/process/shop/); the few equipment and stock
facts CAD reads beyond that are in
[`cad/config/shop-equipment/`](../cad/config/shop-equipment/). The former
full inventory (bench tools, stock rack) is history, last at
`git show 45952b66bc:cad/process/shop/inventory.toml`.

## The honest note

This log records failures at full detail: scrapped parts, broken tools, wrong
speeds, misread micrometers. That is deliberate. A machining book written by
someone who has forgotten what it was like to be a beginner is a worse book, and
the mistakes are the part a reader can't get anywhere else.
