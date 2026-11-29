# Known limitations

## Simulation fidelity

- The 21-spring static force balance is computed analytically, not simulated (see
  [motion-policy.md](./motion-policy.md)). No force/torque, friction, or stress results.
- No dynamics are simulated: kinematics are mate-driven (`verify:kinematics`), with no Motion study.
- Gear meshing uses gear mates and simplified pitch geometry in the top assembly, not full
  tooth-contact (full-tooth contact across 20 channels is unstable/slow and not relied upon).

## Mechanism states not yet fully resolved

- **Pinion / cone-pin engage-disengage** is modeled as rest-state geometry; the live
  engaged-mesh kinematics (a rigid arm can't reach the engaged center distance) is an open
  riddle captured as a rest state only.
- The **roller chain** is placed explicitly link-by-link (the SolidWorks Connected-Linkage
  chain feature has no usable API); it has no live per-link DOF. Chain-internal link contact is
  allowed (reported, not faulted); any link touching a non-link part is still a hard fault.

## Cosmetic / photo-fidelity deferrals

These are tracked against the book photos and are fidelity-only, not mechanism-blocking:

- lever-fan rest pose (photos show it drooped; CAD holds neutral);
- pen-marker plumb vs the book's ~12° tilt;
- white render background vs the plates' black studio background (pipeline-inherent; the gallery
  blend layer compensates).

The cone-pivot-post is no longer a cosmetic deferral: its height was manually rederived at
86 mm from ch30 Eight Views station 2 (`ch30_images/page003_img01.png`), and its
bossed-casting proportions from ch11 `page002_img05.jpeg` and `page002_img06.jpeg`. The
inch gear standard raised it to 94.732 mm to clear the larger 24DP crank pair
([`gear-standard.md`](./gear-standard.md#what-changes-visibly)).

## Omitted hardware (documented)

Drive-train tapered pin, output-fixture clamp screw, clevis hardware, nameplate screws, and
fillister slots are below render resolution and currently omitted.

- Measuring-stick stop (`ms-stop-block`, 2026-10-09): on the original stop's thumbscrew
  face, beside the thread, sit a small round pin and a small square stub (ch16
  `page001_img04.png`). Function unknown: possibly a pressure-pad guide or an
  anti-rotation key. Not modelled; the block carries the bare #4-40 tapped hole.

## Manufacturing outputs

No 2D drawings, DXF, or CAM outputs yet. The build path is manual milling/turning, and the
model is currently a digital/visual artifact.
