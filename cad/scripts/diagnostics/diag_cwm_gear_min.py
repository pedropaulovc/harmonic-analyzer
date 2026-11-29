r"""Minimal repro: a ``CopyWithMates2`` copy carrying a gear mate parks spun off the seed.

Reproduces the 9.1229 deg stored-phase offset measured in ``diag_cwm_cylinder.py``
on the drive-train cylinder ladder. Because a gear mate couples rotation
increments without fixing absolute phase, ``CopyWithMates2`` parks the copy's
spin at a constant solver offset rather than the seed's phase.

Observed on SW 2026 SP2:
* Constant 9.1229 deg offset (identical to the 122-component drive-train probe
  across 120:6 and 1:2 ratios; analogous to the 8.5-9.5 mm translation park in
  ``diag_cwm_min.py``).
* ``GetConstrainedStatus`` reads fully defined when geared to a fixed partner,
  yet the copy still parks 9.1229 deg off because no mate fixes absolute phase.
* The offset survives ``EditRebuild3``; a raw ``Transform2`` put holds through
  a plain rebuild here, but leaves the copied mate's stored phase offset intact
  so any later drag, driver, or kinematics sweep cranks the coupled gear train.

Remedy (used in ``build_dt_drive_train_assembly.py``): delete the copied gear
mate, put the copy at its target phase, and add a fresh gear mate so SolidWorks
records the current pose as its phase:

    seed after mates             org=(0, 0, -20)  spin-off-seed= 0.0000 deg
    copy post-CopyWithMates2     org=(0, 0, -45)  spin-off-seed= 9.1229 deg
    copy post-rebuild            org=(0, 0, -45)  spin-off-seed= 9.1229 deg
    copy post-put+rebuild        org=(0, 0, -45)  spin-off-seed= 0.0000 deg
    copy delete+put+fresh-mesh   org=(0, 0, -45)  spin-off-seed= 0.0000 deg

Minimal setup: one empty part with a single reference axis (Top x Right),
inserted three times:
    A  fixed at origin         arbor and seed mesh partner
    C  fixed one step over     copy's mesh partner
    B  seed                    coaxial to A, Front-plane distance (leaving only
                               spin free), and a 1:2 gear mate to A

Copies B with ``Repeat=false`` and ``NewEntityToMateTo`` stepping the distance
mate and repointing the gear mate to C.

pywin32 only (no repo imports, so it runs standalone on any seat; stdout is the
machine-readable trace). Requires SolidWorks open; creates throwaway docs,
closes only those, and saves only the temp part in ``%TEMP%``.

Run:  uv run python cad\scripts\diagnostics\diag_cwm_gear_min.py [--visible]

--visible  Add a cylinder (R5 x 10 mm) and +X marker boss so phase is visible.

Manual UI reproduction (SW 2024-2026, using ``--visible`` geometry):

1. Create a part: extrude an R 5 mm circle 10 mm from Front Plane, then extrude
   an R 1 mm marker circle at (x=+3 mm, y=0) 2 mm on the front face. Save to
   ``%TEMP%\cwm_gear_min.SLDPRT``.
2. Create an assembly and insert three copies: A at origin (auto-fixed), C at
   ~40 mm to the side (right-click > Fix), and B anywhere.
3. Mate B:
     a. Coincident: B's axis <-> A's axis.
     b. Distance: B's Front plane <-> assembly Front plane, 20 mm.
     c. Gear mate (1:2): B's axis <-> A's axis. B now reads fully defined with
        its marker pointing +X.
4. Run Insert > Component > Copy with Mates on B: keep coaxial on A, set
   distance to 45 mm (re-select assembly Front plane), and re-select C's axis
   for the gear mate. Place one copy.
5. The copy's marker sits rotated ~9.1 deg off +X and stays rotated after
   Ctrl-Q. Dragging is blocked by fixed C (and would turn a free train);
   editing the gear mate does not reset stored phase.
6. Remedy: delete the copy's gear mate, rotate the copy back to match the seed,
   and add a fresh gear mate to C's axis. Ctrl-Q preserves the phase.

Late-bound probe note: uses ``dynamic.Dispatch`` so ``[out]`` parameters land
in ``VT_BYREF`` VARIANTs (opposite of ``_com._early_bound`` in the build path,
where outs return in tuples). See memory/sw-assembly-mate-diagnostics-api.md.
"""

from __future__ import annotations

import math
import os
import sys
import tempfile

import pythoncom
from win32com.client import VARIANT, dynamic

COIN, DIST, GEAR = 0, 5, 10  # swMateType_e
CLOSEST = 2                  # swMateAlign_e
Z0, STEP = 0.020, 0.025      # seed axial dim / ladder step (m)
X_C = 0.040                  # partner C station (m)
RATIO = (1.0, 2.0)           # gear ratio numerator:denominator
NULL = VARIANT(pythoncom.VT_DISPATCH, None)  # bare None marshals VT_NULL

_CS = {1: "unknown-constraint", 2: "under-defined", 3: "fully-defined",
       4: "OVER-DEFINED", 5: "NO-SOLUTION", 6: "INVALID-SOLUTION",
       7: "autosolve-off"}


def flag(obj, *names):
    obj._FlagAsMethod(*names)
    return obj


def new_part(sw, path: str, visible: bool) -> str:
    """Create a throwaway part in %TEMP% with one reference axis (Top x Right).

    When ``visible`` is True, also extrudes a cylinder and off-center phase marker.
    """
    part = flag(sw.NewPart(), "SaveAs3", "GetTitle", "ClearSelection2",
                "InsertAxis2")
    ext = flag(part.Extension, "SelectByID2")
    ext.SelectByID2("Top Plane", "PLANE", 0, 0, 0, False, 0, NULL, 0)
    ext.SelectByID2("Right Plane", "PLANE", 0, 0, 0, True, 0, NULL, 0)
    if not part.InsertAxis2(True):
        raise RuntimeError("InsertAxis2 failed (Top x Right)")
    part.ClearSelection2(True)
    if visible:
        skm = flag(part.SketchManager, "InsertSketch", "CreateCircleByRadius")
        fm = flag(part.FeatureManager, "FeatureExtrusion2")
        ext.SelectByID2("Front Plane", "PLANE", 0, 0, 0, False, 0, NULL, 0)
        skm.InsertSketch(True)
        skm.CreateCircleByRadius(0, 0, 0, 0.005)
        skm.InsertSketch(True)
        fm.FeatureExtrusion2(
            True, False, False, 0, 0, 0.010, 0, False, False, False, False,
            0, 0, False, False, False, False, True, True, True, 0, 0, False)
        part.ClearSelection2(True)
        ext.SelectByID2("Front Plane", "PLANE", 0, 0, 0, False, 0, NULL, 0)
        skm.InsertSketch(True)
        skm.CreateCircleByRadius(0.003, 0, 0, 0.001)  # phase marker at +X
        skm.InsertSketch(True)
        fm.FeatureExtrusion2(
            True, False, True, 0, 0, 0.012, 0, False, False, False, False,
            0, 0, False, False, False, False, True, True, True, 0, 0, False)
        part.ClearSelection2(True)
    if os.path.exists(path):  # a prior run's doc may hold the file lock
        sw.CloseDoc(os.path.splitext(os.path.basename(path))[0])
        sw.CloseDoc(os.path.basename(path))
        os.remove(path)
    part.SaveAs3(path, 0, 1)  # returns 0 on success (not a bool)
    if not os.path.exists(path):
        raise RuntimeError(f"SaveAs3 produced no file: {path}")
    return part.GetTitle()


def select(asm, name: str, typ: str, append: bool):
    if not asm.Extension.SelectByID2(name, typ, 0, 0, 0, append, 1, NULL, 0):
        raise RuntimeError(f"select failed: {typ} {name}")


def mate(asm, refs, mtype, d=0.0, ratio=(0.0, 0.0)):
    """refs = [(name, type), ...]; gear ratio only read for GEAR mates."""
    asm.ClearSelection2(True)
    for name, typ in refs:
        select(asm, name, typ, True)
    err = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    if asm.AddMate5(mtype, CLOSEST, False, d, d, d, ratio[0], ratio[1],
                    0, 0, 0, False, False, 0, err) is None:
        raise RuntimeError(f"AddMate5 failed ({err.value}): {refs}")
    asm.ClearSelection2(True)


def entity(asm, name: str, typ: str):
    """A live entity for a NewEntityToMateTo slot."""
    asm.ClearSelection2(True)
    if not asm.Extension.SelectByID2(name, typ, 0, 0, 0, False, 0, NULL, 0):
        raise RuntimeError(f"select failed: {typ} {name}")
    ent = flag(asm.SelectionManager, "GetSelectedObject6").GetSelectedObject6(1, -1)
    asm.ClearSelection2(True)
    if ent is None:
        raise RuntimeError(f"no entity for {name}")
    return ent


def spin_deg(a, b) -> float:
    """Rotation angle (deg) between two array16 rotation blocks."""
    tr = sum(a[r * 3 + c] * b[r * 3 + c] for r in range(3) for c in range(3))
    return math.degrees(math.acos(max(-1.0, min(1.0, (tr - 1.0) / 2.0))))


def report(tag, comp, want_org, seed_rot) -> tuple[bool, float]:
    a = comp.Transform2.ArrayData
    p = [a[9] * 1000, a[10] * 1000, a[11] * 1000]
    dorg = max(abs(p[k] - want_org[k]) for k in range(3))
    dspin = spin_deg(seed_rot, a)
    print(f"  {tag:30s} org=({p[0]:8.3f},{p[1]:8.3f},{p[2]:8.3f})"
          f" org-err={dorg:7.3f}mm  spin-off-seed={dspin:8.4f}deg")
    return dorg < 0.05, dspin


def fix_component(asm, comp):
    flag(comp, "Select2").Select2(False, 0)
    asm.FixComponent()
    asm.ClearSelection2(True)


def delete_mate(asm, name: str):
    asm.ClearSelection2(True)
    if not asm.Extension.SelectByID2(name, "MATE", 0, 0, 0, False, 0, NULL, 0):
        raise RuntimeError(f"select failed: MATE {name}")
    if not flag(asm.Extension, "DeleteSelection2").DeleteSelection2(0):
        flag(asm, "EditDelete").EditDelete()
    asm.ClearSelection2(True)


def main() -> int:
    visible = "--visible" in sys.argv
    sw = flag(dynamic.Dispatch("SldWorks.Application"),
              "NewPart", "NewAssembly", "CloseDoc", "GetMathUtility")
    path = os.path.join(tempfile.gettempdir(), "cwm_gear_min.SLDPRT")
    titles = [new_part(sw, path, visible)]
    try:
        asm = flag(sw.NewAssembly(), "AddComponent5", "AddMate5",
                   "EditRebuild3", "ClearSelection2", "GetComponents",
                   "GetTitle", "CopyWithMates2", "FixComponent")
        title = asm.GetTitle()
        titles.insert(0, title)  # assembly closes first

        def insert(x, z):
            return flag(asm.AddComponent5(path, 0, "", False, "", x, 0.0, z),
                        "IsFixed", "GetConstrainedStatus", "Select2")

        a = insert(0.0, 0.0)          # auto-fixed: arbor + seed mesh partner
        c = insert(X_C, 0.0)          # copy's mesh partner
        fix_component(asm, c)
        b = insert(0.0, -Z0)          # seed
        na, nc, nb = a.Name2, c.Name2, b.Name2
        print(f"  A={na} fixed={a.IsFixed()}  C={nc} fixed={c.IsFixed()}"
              f"  B={nb} (seed)")
        # Seed mates (tree order matches CopyWithMates2 slot order): coaxial on
        # A, Front-plane axial distance (leaving only spin free), and 1:2 gear
        # mate to A.
        mate(asm, [(f"Axis1@{nb}@{title}", "AXIS"),
                   (f"Axis1@{na}@{title}", "AXIS")], COIN)
        mate(asm, [(f"Front Plane@{nb}@{title}", "PLANE"),
                   ("Front Plane", "PLANE")], DIST, Z0)
        mate(asm, [(f"Axis1@{nb}@{title}", "AXIS"),
                   (f"Axis1@{na}@{title}", "AXIS")], GEAR, ratio=RATIO)
        seed = list(b.Transform2.ArrayData)
        seed_rot = seed[0:9]
        seed_org = [seed[9] * 1000, seed[10] * 1000, seed[11] * 1000]
        print(f"  seed status: {_CS.get(b.GetConstrainedStatus(), '?')}"
              " (geared to a FIXED partner it reads fully-defined --"
              " yet no mate defines its phase)")
        report("seed after mates", b, seed_org, seed_rot)

        before = {x.Name2 for x in asm.GetComponents(True)}
        # Copy B: step the distance slot and repoint the gear slot to C's axis
        # via Repeat=false + NewEntityToMateTo.
        ents = [entity(asm, f"Axis1@{na}@{title}", "AXIS")._oleobj_,
                entity(asm, "Front Plane", "PLANE")._oleobj_,
                entity(asm, f"Axis1@{nc}@{title}", "AXIS")._oleobj_]
        ok = asm.CopyWithMates2(
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, [b._oleobj_]),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BOOL, [False] * 3),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, ents),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [0.0, Z0 + STEP, 0.0]),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BOOL, [False] * 3),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BOOL, [False] * 3),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BOOL, [False] * 3),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_I4, [0] * 3),
        )
        print(f"  CopyWithMates2 returned {ok} (unreliable -- judge the model)")
        comps = {x.Name2: x for x in asm.GetComponents(True)}
        copy = flag(comps[(set(comps) - before).pop()],
                    "IsFixed", "GetConstrainedStatus")
        # The copy stays coaxial with A and marches one STEP along the axis.
        want = [seed_org[0], seed_org[1], seed_org[2] - STEP * 1000]
        on1, spin1 = report("copy post-CopyWithMates2", copy, want, seed_rot)
        if abs(copy.Transform2.ArrayData[11] * 1000 - want[2]) > 0.05:
            want[2] = copy.Transform2.ArrayData[11] * 1000  # side flip: keep
            print(f"  NB copied dim solved z={want[2]:.3f} -- other side than"
                  " seed-derived; phase is the subject here, not the side")
        if not asm.EditRebuild3():
            print("  !! EditRebuild3 returned False")
        _, spin2 = report("copy post-rebuild", copy, want, seed_rot)

        # Raw Transform2 put while keeping the copied gear mate: holds through
        # EditRebuild3 here, but leaves the copied mate's stored phase offset
        # intact so drag/drivers/kinematics turn the partner train.
        mu = flag(sw.GetMathUtility(), "CreateTransform")
        target = list(seed_rot) + [want[0] / 1000, want[1] / 1000,
                                   want[2] / 1000] + list(seed[12:16])
        copy.Transform2 = mu.CreateTransform(
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, target))
        _, spin_put = report("copy post-phase-put", copy, want, seed_rot)
        asm.EditRebuild3()
        _, spin3 = report("copy post-put+rebuild", copy, want, seed_rot)

        # Remedy: delete the copied gear mate (GearMate2), set the target phase,
        # and author a fresh gear mate to C so SolidWorks records the current pose.
        delete_mate(asm, "GearMate2")
        copy.Transform2 = mu.CreateTransform(
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, target))
        mate(asm, [(f"Axis1@{copy.Name2}@{title}", "AXIS"),
                   (f"Axis1@{nc}@{title}", "AXIS")], GEAR, ratio=RATIO)
        asm.EditRebuild3()
        on4, spin4 = report("copy delete+put+fresh-mesh", copy, want, seed_rot)

        wandered = spin1 > 0.01
        stable = abs(spin2 - spin1) < 0.01
        healed = on4 and spin4 < 0.01
        print(f"VERDICT: copy {'PARKS OFF-PHASE by %.4f deg' % spin1 if wandered else 'lands on phase'},"
              f" {'REBUILD-STABLE' if stable else 'unstable'};"
              f" phase put {'holds' if spin3 < 0.01 else 'REVERTED'}"
              f" (spin {spin3:.4f}) but cannot rewrite the recorded mesh;"
              f" delete+put+fresh-mesh {'HEALS and HOLDS' if healed else 'FAILED'}")
        return 0
    finally:
        for t in titles:
            sw.CloseDoc(t)


if __name__ == "__main__":
    sys.exit(main())
