r"""Diagnostic: CopyWithMates2 does not preserve an unconstrained DOF pose.

This is expected SolidWorks behavior, kept here as a documented gotcha and
control experiment.

Findings (2026-07-09/10, SW 2024 SP3 and SW 2026 SP2, tested in raw pywin32
and early-bound C# Interop): when a copied component is under-constrained, its
free DOF has no mate-defined position, so CopyWithMates2 re-solves it to a
deterministic station of the solver's choice rather than the seed's value.
Fully constraining the copy lands it on pose. For the build pipeline, any
component copied with a free DOF must either be fully mated or placed
explicitly with a Transform2 put.

Minimal repro: one empty part (default planes only), two mates to the assembly
root planes (Top coincident + Front distance, leaving 5 of 6 DOF fixed and one
in-plane slide free along the planes' intersection line; all rotations are
constrained, as confirmed by ``--pin``), and one CopyWithMates2 call with the
distance slot stepped over. The floating copy lands at the right distance but
~8.5-9.5 mm off along the free direction. A raw Transform2 put to the target
pose then survives EditRebuild3:

    seed after mates           org=(   0.000,   0.000, -20.000)  ON-POSE
    copy post-CopyWithMates2   org=(   9.488,  -0.000, -45.000)  free DOF re-placed
    copy post-put+rebuild      org=(   0.000,   0.000, -45.000)  ON-POSE (explicit put)

The copy's distance mate is re-valued the documented way (Repeat=false,
NewEntityToMateTo set to the assembly root planes) and produces valid mates
(err=0). Passing ``--pin`` adds a Right-plane coincident mate as a negative
control; with no free slide left, the same CopyWithMates2 call lands the copy
on pose.

Ignore the bool return value: CopyWithMates2 returns False here, on the
``--pin`` control that lands on pose, and on SolidWorks' documented
Copy_Component_With_Profile_Center_Mate example on SW 2026 SP2. Check the
resulting Transform2 and DOF status instead.

Auto-fixed first component confound: SolidWorks fixes the first inserted
component automatically, which makes a distance mate conflict with the fix and
trigger spurious "mates over-defined / corrupted" errors. This script floats
the seed by default (UnfixComponent). Pass ``--fixed-seed`` to keep the
auto-fix and observe the artifact (seed reads fully defined because it is
pinned, its Distance mate errors, and the seed stays ``closest`` while the copy
becomes ``aligned``, flipping the copy to z -45 vs -50).

Open question not reproduced here: the original symptom was a Transform2 put
reverting after rebuild on a large multi-loop assembly. In this minimal case
the put holds, so any further investigation belongs at scale.

pywin32 only (no repo imports). Requires an open SolidWorks session; creates
throwaway documents, closes only those, and writes only the temp part in
``%TEMP%``.

Run:  uv run python cad\scripts\diagnostics\diag_cwm_min.py [--visible] [--pin] [--fixed-seed]

--visible     Use a one-extrude cylinder so the copy is visible in the viewport.
--pin         Add a Right-plane mate (negative control: no free DOF).
--fixed-seed  Keep the first component auto-fixed (shows the over-defined confound).

Manual UI reproduction (SW 2024-2026 menu paths):

1. Create a new part. For a visible copy, sketch an R 5 mm circle on the Front
   plane and extrude ~10 mm (an empty part with default planes only reproduces
   the same pose). Save to ``%TEMP%\cwm_min.SLDPRT``.
2. Create a new assembly and insert the part once via Insert > Component.
3. Right-click the component in the tree and choose Float. Skipping this leaves
   the part fixed and triggers the spurious over-defined distance mate error.
4. Add two mates to the assembly's reference planes, leaving the in-plane slide
   free (tree shows a "(-)" prefix):
     a. Coincident: part Top plane <-> assembly Top plane.
     b. Distance:   part Front plane <-> assembly Front plane, 20 mm.
5. Select the component and run Insert > Component > Copy with Mates. For the
   distance mate, re-select the assembly Front plane (editing the value alone is
   not enough) and set the new value to 45 mm. Leave the coincident reference as
   is, place one copy, and close the PropertyManager.
6. The copy lands at the right distance but ~8-9 mm off to the side along the
   unconstrained slide. In a Front view the two cylinders appear offset.
7. Negative control: add a third Coincident mate (part Right plane <-> assembly
   Right plane) before copying; the copy then lands concentric with the seed.
   For the under-defined case, dragging or moving the copy onto the axis holds
   through Ctrl-Q rebuild.

Late-bound probe note: this script uses ``dynamic.Dispatch`` rather than a
makepy wrapper, so ``[out]`` parameters return in ``VT_BYREF`` VARIANTs. The
build path uses ``_com._early_bound``, where outs come back in the return tuple.
Mixing the two conventions silently returns empty data. See
memory/sw-assembly-mate-diagnostics-api.md.
"""

from __future__ import annotations

import os
import sys
import tempfile

import pythoncom
from win32com.client import VARIANT, dynamic

COIN, DIST = 0, 5        # swMateType_e
CLOSEST = 2              # swMateAlign_e
Z0, STEP = 0.020, 0.025  # seed dim value / ladder step (m)
NULL = VARIANT(pythoncom.VT_DISPATCH, None)  # bare None marshals VT_NULL

# swConstrainedStatus_e -> label
_CS = {1: "unknown-constraint", 2: "under-defined", 3: "fully-defined",
       4: "OVER-DEFINED", 5: "NO-SOLUTION", 6: "INVALID-SOLUTION",
       7: "autosolve-off"}


def flag(obj, *names):
    obj._FlagAsMethod(*names)
    return obj


def new_part(sw, path: str, visible: bool) -> str:
    """A throwaway part in %TEMP%: 0 features, or one extruded circle."""
    part = flag(sw.NewPart(), "SaveAs3", "GetTitle", "ClearSelection2")
    if visible:
        flag(part.Extension, "SelectByID2").SelectByID2(
            "Front Plane", "PLANE", 0, 0, 0, False, 0, NULL, 0)
        skm = flag(part.SketchManager, "InsertSketch", "CreateCircleByRadius")
        skm.InsertSketch(True)
        skm.CreateCircleByRadius(0, 0, 0, 0.005)
        skm.InsertSketch(True)
        flag(part.FeatureManager, "FeatureExtrusion2").FeatureExtrusion2(
            True, False, False, 0, 0, 0.010, 0, False, False, False, False,
            0, 0, False, False, False, False, True, True, True, 0, 0, False)
        part.ClearSelection2(True)
    # SaveAs3 returns 0 on success (not a bool); delete-then-check-exists is the
    # reliable check. Close any open doc from a prior run first to release the lock.
    if os.path.exists(path):
        sw.CloseDoc(os.path.splitext(os.path.basename(path))[0])
        sw.CloseDoc(os.path.basename(path))
        os.remove(path)
    part.SaveAs3(path, 0, 1)
    if not os.path.exists(path):
        raise RuntimeError(f"SaveAs3 produced no file: {path}")
    return part.GetTitle()


def mate(asm, refs, mtype, d=0.0):
    asm.ClearSelection2(True)
    for name in refs:
        if not asm.Extension.SelectByID2(name, "PLANE", 0, 0, 0, True, 1,
                                         NULL, 0):
            raise RuntimeError(f"select failed: {name}")
    err = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    if asm.AddMate5(mtype, CLOSEST, False, d, d, d, 0, 0, 0, 0, 0,
                    False, False, 0, err) is None:
        raise RuntimeError(f"AddMate5 failed ({err.value}): {refs}")
    asm.ClearSelection2(True)


def plane_entity(asm, name):
    """The assembly's own root plane, as an entity for NewEntityToMateTo."""
    if not asm.Extension.SelectByID2(name, "PLANE", 0, 0, 0, False, 0, NULL, 0):
        raise RuntimeError(f"select failed: {name}")
    ent = flag(asm.SelectionManager, "GetSelectedObject6").GetSelectedObject6(1, -1)
    asm.ClearSelection2(True)
    if ent is None:
        raise RuntimeError(f"no entity for {name}")
    return ent


def report(tag, comp, want) -> bool:
    a = comp.Transform2.ArrayData
    p = [a[9] * 1000, a[10] * 1000, a[11] * 1000]
    ok = (max(abs(p[k] - want[k]) for k in range(3)) < 0.05
          and abs(a[0] - 1.0) < 1e-3 and abs(a[1]) < 1e-3)
    print(f"  {tag:26s} org=({p[0]:8.3f},{p[1]:8.3f},{p[2]:8.3f})"
          f" xrow=({a[0]:+.3f},{a[1]:+.3f})  {'ON-POSE' if ok else 'WANDER'}")
    return ok


def whats_wrong(ext) -> list[str]:
    """Best-effort list of 'name(type) err=code warn=bool' for problem mates."""
    feats = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_VARIANT, None)
    codes = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_VARIANT, None)
    warns = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_VARIANT, None)
    try:
        ext.GetWhatsWrong(feats, codes, warns)
    except Exception as exc:  # noqa: BLE001 (diagnostic only)
        return [f"<GetWhatsWrong n/a: {exc}>"]
    fs = feats.value or []
    cs = codes.value or []
    ws = warns.value or []
    out = []
    for i, f in enumerate(fs):
        try:
            name = f.Name
            typ = flag(f, "GetTypeName2").GetTypeName2()
        except Exception:  # noqa: BLE001
            name, typ = "?", "?"
        code = cs[i] if i < len(cs) else "?"
        warn = ws[i] if i < len(ws) else "?"
        out.append(f"{name}({typ}) err={code} warn={warn}")
    return out


def status(ext, when, seed, copy=None):
    print(f"  --- status: {when} ---")
    for label, c in (("seed", seed), ("copy", copy)):
        if c is None:
            continue
        print(f"    {label} component : {_CS.get(c.GetConstrainedStatus(), '?'):18s}"
              f" fixed={c.IsFixed()}")
    ww = whats_wrong(ext)
    print(f"    WhatsWrong     : {', '.join(ww) if ww else '(none)'}")


def main() -> int:
    visible = "--visible" in sys.argv
    fixed_seed = "--fixed-seed" in sys.argv
    pin = "--pin" in sys.argv
    sw = flag(dynamic.Dispatch("SldWorks.Application"),
              "NewPart", "NewAssembly", "CloseDoc", "GetMathUtility")
    path = os.path.join(tempfile.gettempdir(), "cwm_min.SLDPRT")
    titles = [new_part(sw, path, visible)]
    try:
        asm = flag(sw.NewAssembly(), "AddComponent5", "AddMate5",
                   "EditRebuild3", "ClearSelection2", "GetComponents",
                   "GetTitle", "CopyWithMates2", "UnfixComponent")
        ext = flag(asm.Extension, "SelectByID2", "GetWhatsWrong")
        title = asm.GetTitle()
        titles.insert(0, title)  # assembly closes first
        comp = flag(asm.AddComponent5(path, 0, "", False, "", 0.0, 0.0, -Z0),
                    "IsFixed", "GetConstrainedStatus", "Select2")
        # Float the auto-fixed first component by default so its distance mate
        # does not conflict with the fix (see module docstring).
        if not fixed_seed:
            comp.Select2(False, 0)
            asm.UnfixComponent()
            asm.ClearSelection2(True)
        print(f"  seed: fixed={comp.IsFixed()} "
              f"({'auto-fix kept (--fixed-seed)' if fixed_seed else 'floated'})")
        name = comp.Name2
        # mates on the component: Top-coincident, Front-distance (+ Right-coincident
        # with --pin, which removes the free slide => the negative control).
        mate(asm, [f"Top Plane@{name}@{title}", "Top Plane"], COIN)
        mate(asm, [f"Front Plane@{name}@{title}", "Front Plane"], DIST, Z0)
        if pin:
            mate(asm, [f"Right Plane@{name}@{title}", "Right Plane"], COIN)
        seed = comp.Transform2.ArrayData  # the reference: solved seed pose
        report("seed after mates", comp, [seed[9] * 1000, seed[10] * 1000,
                                          seed[11] * 1000])
        status(ext, "seed only, before CopyWithMates2", comp)
        before = {c.Name2 for c in asm.GetComponents(True)}
        # Documented usage: Repeat=false + NewEntityToMateTo set to the assembly's
        # own root planes (the same planes the seed mates to), so a re-valued
        # distance mate is authored correctly on the copy.
        plane_names = ["Top Plane", "Front Plane"] + (["Right Plane"] if pin else [])
        values = [0.0, Z0 + STEP] + ([0.0] if pin else [])
        n = len(plane_names)
        ents = [plane_entity(asm, nm)._oleobj_ for nm in plane_names]
        ok = asm.CopyWithMates2(
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH,
                    [comp._oleobj_]),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BOOL, [False] * n),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, ents),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, values),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BOOL, [False] * n),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BOOL, [False] * n),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BOOL, [False] * n),
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_I4, [0] * n),
        )
        # CopyWithMates2 returns False even on the --pin control that lands on pose.
        print(f"  CopyWithMates2 returned {ok}"
              " (unreliable -- False even on a successful --pin copy)")
        comps = {c.Name2: c for c in asm.GetComponents(True)}
        copy = flag(comps[(set(comps) - before).pop()],
                    "IsFixed", "GetConstrainedStatus")
        # expected: the seed's solved pose, one STEP further on its side
        want = [seed[9] * 1000, seed[10] * 1000, (seed[11] - STEP) * 1000]
        on_pose = report("copy post-CopyWithMates2", copy, want)
        status(ext, "after CopyWithMates2", comp, copy)
        z_parked = copy.Transform2.ArrayData[11] * 1000
        if abs(z_parked - want[2]) > 0.05:
            # With --fixed-seed, the copied distance mate can solve on the opposite
            # plane side from the seed's authored mate, shifting the constrained axis.
            print(f"  NB copied dim solved z={z_parked:.3f} vs seed-derived"
                  f" {want[2]:.3f} -- the copy's distance resolves on a"
                  " different side than the seed's")
            want[2] = z_parked  # the Transform2 put only adjusts the free axes
        target = list(seed)
        target[11] = want[2] / 1000
        copy.Transform2 = flag(sw.GetMathUtility(),
                               "CreateTransform").CreateTransform(
            VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, target))
        if not asm.EditRebuild3():
            print("  !! EditRebuild3 returned False")
        held = report("copy post-put+rebuild", copy, want)
        status(ext, "after put + rebuild", comp, copy)
        print(f"VERDICT: {'no wander (copy on pose)' if on_pose else 'copy PARKS OFF-POSE'},"
              f" {'put holds' if held else 'put REVERTED'}"
              f"{' [--pin control]' if pin else ''}")
        return 0
    finally:
        for t in titles:
            sw.CloseDoc(t)


if __name__ == "__main__":
    sys.exit(main())
