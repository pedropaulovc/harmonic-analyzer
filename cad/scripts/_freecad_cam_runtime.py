"""FreeCAD-side CAM helpers and entry point. Runs INSIDE ``freecadcmd``, never on the host.

``cam_nc.py`` launches ``freecadcmd _freecad_cam_runtime.py`` with the path of
a JSON job spec in ``$HARMONIC_CAM_SPEC`` (``_cam_programs.SPEC_ENV``): the
recipe's path, its context, its programs, the output directory and the result
file. This file loads the recipe, calls its ``build(ctx, rt)`` with these
helpers as ``rt``, posts one file per program and writes the result file's
JSON: the files and FreeCAD version, or the traceback. Every length crossing
these helpers is in millimetres, every feed in mm/min; every program is
posted in inches (``G20``, in/min), the units the shop's controller runs in.

Each helper encodes a behaviour measured on FreeCAD 1.1.4 headless while
programming the oblique base bar (2026-11-16):

- ``freecadcmd`` opens every extra command-line argument as a document
  ("File format not supported"), so the spec travels in the environment; the
  script runs with ``__name__`` set to its file stem, never ``"__main__"``.
- a new Job carries a default tool controller, and creating an operation while
  a job holds two controllers and no earlier operation raises inside
  ``PathUtils.findToolController`` (it asks a GUI to choose). :func:`job`
  removes the default; :func:`_operation` adds each controller just before
  its first operation, after which a new operation inherits the previous one's.
- an operation's depths and heights are expressions bound to its ``Op*``
  values; a number assigned without clearing the expression is overwritten at
  the next recompute.
- a tool controller's feed given as a bare number is mm/s; it takes
  ``"N mm/min"``.
- MillFace (a pocket) generates nothing without a ``Base`` face.
- Profile on an open edge cuts along the edge from end to end at the side's
  offset, one pass per ``NumPasses`` station outermost first, depth level by
  depth level, retracting to the clearance height between passes;
  ``Direction`` "CCW" runs anticlockwise round the model, i.e. conventional
  outside the part with a clockwise spindle.
- FreeCAD's legacy ``grbl`` post left G85 (feed out) as a block the
  controller rejects, so a bore fed out is a Custom operation (:func:`bore`);
  pecks are full-retract G83.

FreeCAD 26.3 (moved to 2026-12-07; the NC it posts matched 1.1.4's on every
enrolled part, but for the differences below):

- the post is a class its factory executes outside ``sys.modules``:
  :func:`_post_file` finds its file. Under the machine-based post
  (``export2``) the machine definition decides everything the legacy post's
  arguments did (``Job.PostProcessorArgs`` is never read); it writes no
  ``(Begin operation ...)``/``(Path ...)``/``(Finish operation ...)``
  comments, and comments a tool change it does not make twice
  (``(Tool change suppressed: M6 T1)``).
- a spindle speed outside the machine's range is only a sanity-check
  warning, never raised by ``export2``, and no axis limit is checked.
- MillFace's ``ZigZagAngle`` is ``Angle``; its zigzag is entered at the end
  nearer ``StartPoint`` (unset, the bottom line; 1.1.4 cut the top line first).
- Drilling has no ``RetractHeight``: its R plane is ``PeckRetract`` when
  pecking, else ``SafeHeight``. ``chipBreakEnabled`` is ``ChipBreakEnabled``.
- a chamfer bit's ``Diameter`` is derived from its tip, edge angle and edge
  height, and an assigned one is ignored: :func:`tool_controller` sets the
  edge height.
- an op's repeated ``G0`` to the clearance height at its end is posted once,
  arcs carry no ``K0.0000`` word, and a closed profile's ``StartPoint`` picks
  the nearest vertex of a path whose arcs are merged differently.
- the CAM console logs ("SetupSheet has no support for ...") arrive in the
  middle of Python's printed lines: the result travels in a file.
"""

import importlib.util
import inspect
import json
import math
import os
import re
import sys
import traceback
import types

import FreeCAD
import Part
import Path
import Path.Main.Job as PathJob
import Path.Main.Stock as PathStock
import Path.Op.Custom as PathCustom
import Path.Op.Drilling as PathDrilling
import Path.Op.MillFace as PathMillFace
import Path.Op.Profile as PathProfile
import Path.Tool.Controller as PathToolController
from Machine.models.machine import MachineFactory
from Path.Post.Processor import PostProcessorFactory
from PathScripts import PathUtils
from Path.Tool.toolbit import ToolBit

# The host's G-code reader, beside this file, writes a recipe's own
# millimetre sections in inches as the post writes its toolpaths.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _gcode  # noqa: E402 -- after its directory joins the path

SPEC_ENV = "HARMONIC_CAM_SPEC"  # _cam_programs.SPEC_ENV
# The shop's machine definition (``cad/config/shop-equipment/pm-30mv.fcm``,
# the spec's ``machine``), loaded by :func:`main` before the recipe builds:
# every Job names it, and FreeCAD's machine-based post (``export2``) takes
# from it the post (``generic``), inch output to 4 places, no header, drill
# cycles expanded to G0/G1 (the controller runs no canned cycles), no G43 H,
# no tool change of its own (this file writes every M6), the words the
# controller accepts and the spindle range.
MACHINE = None
_TOL = 1e-3
# Commands that move the tool at feed: a toolpath without one cut nothing.
_MOTION = {"G1", "G01", "G2", "G02", "G3", "G03", "G81", "G82", "G83"}
_GCODE_COMMENT = re.compile(r"\(.*?\)|;.*")
# Path.Area fits arcs to its offset polygons within 0.01 mm by default: the
# base-bar slot's 0.381 mm cutter-centre end arcs came out as three arcs up to
# 0.023 mm off the true offset (and 0.002 mm at 0.001). The posted checks
# hold positions to 0.002 mm.
AREA_ACCURACY_MM = 0.0001

def document():
    Path.Area.setDefaultParams(Accuracy=AREA_ACCURACY_MM)
    return FreeCAD.newDocument("cam")


def _feature(doc, name, shape):
    obj = doc.addObject("Part::Feature", name)
    obj.Shape = shape
    return obj


def import_step(doc, name, path, origin, axes):
    """The STEP's single solid expressed in a setup frame: ``origin`` is the frame
    origin in model mm and ``axes`` the model-space unit vectors that become the
    frame's X, Y and Z, so a model point p maps to ``axes · (p - origin)``."""
    shape = Part.Shape()
    shape.read(path)
    if len(shape.Solids) != 1:
        raise RuntimeError(f"{path}: expected one solid, read {len(shape.Solids)}")
    rows = [list(axis) + [-sum(axis[i] * origin[i] for i in range(3))] for axis in axes]
    matrix = FreeCAD.Matrix(*rows[0], *rows[1], *rows[2], 0, 0, 0, 1)
    moved = shape.Solids[0].copy()
    moved.transformShape(matrix)
    return _feature(doc, name, moved)


def box(doc, name, x, y, z):
    """Box spanning the (min, max) mm ranges ``x``, ``y``, ``z``."""
    return _feature(doc, name, Part.makeBox(x[1] - x[0], y[1] - y[0], z[1] - z[0], FreeCAD.Vector(x[0], y[0], z[0])))


def wall_prism(doc, name, target):
    """``target``'s walls standing straight through its height: its horizontal
    section halfway up, extruded from its bottom to its top. A chamfer or round
    on a broad face's edge pulls that face's perimeter inside the wall, so a
    profile of the face itself would cut into the wall by the edge break; the
    prism's top face runs along the wall. Only for parts whose walls are
    vertical between their edge breaks."""
    bounds = target.Shape.BoundBox
    wires = target.Shape.slice(FreeCAD.Vector(0, 0, 1), (bounds.ZMin + bounds.ZMax) / 2)
    section = Part.makeFace(wires, "Part::FaceMakerBullseye")
    section.translate(FreeCAD.Vector(0, 0, bounds.ZMin - section.BoundBox.ZMin))
    return _feature(doc, name, section.extrude(FreeCAD.Vector(0, 0, bounds.ZLength)))


def job(doc, label, models, stock):
    """A Job over ``models`` whose stock is the box spanning ``stock``'s
    (min, max) ranges, with no tool controller yet. Its WCS is the model
    origin, i.e. the setup frame the models were built in."""
    result = PathJob.Create(label, models)
    (x0, x1), (y0, y1), (z0, z1) = stock
    default = result.Stock
    result.Stock = PathStock.CreateBox(
        result, extent=FreeCAD.Vector(x1 - x0, y1 - y0, z1 - z0),
        placement=FreeCAD.Placement(FreeCAD.Vector(x0, y0, z0), FreeCAD.Rotation()),
    )
    doc.removeObject(default.Name)
    for tc in list(result.Tools.Group):
        result.Tools.removeObject(tc)
        doc.removeObject(tc.Name)
    result.Machine = MACHINE.name
    return result


def model(target_job, index=0):
    """The job's copy of its ``index``-th model: operations select its sub-shapes."""
    return target_job.Model.Group[index]


# Each controller's tool label as the recipe gave it, by the controller's
# internal name: FreeCAD suffixes a repeated Label ("...001") when two jobs
# use the same tool, and the posted comments name the tool to the operator.
_LABELS = {}


def tool_controller(doc, label, number, shape, diameter, rpm, feed, plunge, flutes=None, tip_angle=None):
    """A controller for a ``shape`` bit (``endmill``, ``drill``, ...) of ``diameter``
    at ``rpm``, cutting at ``feed`` and plunging at ``plunge`` (mm/min)."""
    tool = ToolBit.from_shape_id(f"{shape}.fcstd").attach_to_doc(doc=doc)
    tool.Label = label
    if shape == "chamfer":
        # FreeCAD 26.3 derives a chamfer bit's Diameter (tip diameter plus
        # twice the cutting edge's height times the tangent of half its
        # angle) and ignores one assigned: the edge height makes it ``diameter``.
        tip = tool.TipDiameter.Value
        if diameter <= tip:
            raise RuntimeError(f"{label}: chamfer bit Ø{diameter} is not above its {tip} mm tip")
        half = math.radians(tool.CuttingEdgeAngle.Value / 2)
        tool.CuttingEdgeHeight = f"{(diameter - tip) / (2 * math.tan(half))} mm"
    else:
        tool.Diameter = f"{diameter} mm"
    if flutes is not None:
        tool.Flutes = flutes
    if tip_angle is not None:
        tool.TipAngle = f"{tip_angle} deg"
    tc = PathToolController.Create(f"T{number} {label}", tool, number, assignViewProvider=False)
    tc.SpindleSpeed = float(rpm)
    tc.HorizFeed = f"{feed} mm/min"
    tc.VertFeed = f"{plunge} mm/min"
    _LABELS[tc.Name] = label
    return tc


def _set(op, **values):
    """Assign lengths, clearing the expression that would otherwise overwrite them."""
    for key, value in values.items():
        op.setExpression(key, None)
        setattr(op, key, value)


def _operation(module, target_job, tc, label):
    if tc not in target_job.Tools.Group:
        target_job.Proxy.addToolController(tc)
    op = module.Create(label, parentJob=target_job)
    op.ToolController = tc
    return op


def _near(a, b):
    return abs(a - b) < _TOL


def _name(shape, kind, sub):
    items = shape.Edges if kind == "Edge" else shape.Faces
    for index, item in enumerate(items):
        if item.isSame(sub):
            return f"{kind}{index + 1}"
    raise RuntimeError(f"{kind} not found in its shape")


def straight_edge(target, **coords):
    """``(model, [name])`` of the single straight edge whose both ends lie at the
    given mm coordinates, e.g. ``straight_edge(m, y=0, z=0)``."""
    index = {"x": 0, "y": 1, "z": 2}
    found = [
        f"Edge{i + 1}" for i, edge in enumerate(target.Shape.Edges)
        if isinstance(edge.Curve, Part.Line)
        and all(_near(v.Point[index[k]], value) for v in edge.Vertexes for k, value in coords.items())
    ]
    if len(found) != 1:
        raise RuntimeError(f"{target.Label}: {len(found)} straight edges at {coords}")
    return (target, found)


def inner_loop(target, z, x, y):
    """``(model, edge names)`` of the inner loop of the horizontal planar face at
    height ``z`` that encloses (x, y)."""
    shape = target.Shape
    for face in shape.Faces:
        bb = face.BoundBox
        if not isinstance(face.Surface, Part.Plane) or not (_near(bb.ZMin, z) and _near(bb.ZMax, z)):
            continue
        for wire in face.Wires:
            if wire.isSame(face.OuterWire):
                continue
            wb = wire.BoundBox
            if wb.XMin <= x <= wb.XMax and wb.YMin <= y <= wb.YMax:
                return (target, [_name(shape, "Edge", e) for e in wire.Edges])
    raise RuntimeError(f"{target.Label}: no inner loop at z={z} around ({x}, {y})")


def top_face(target, z):
    """``(model, [name])`` of the single horizontal planar face at height ``z``."""
    found = [
        f"Face{i + 1}" for i, face in enumerate(target.Shape.Faces)
        if isinstance(face.Surface, Part.Plane) and _near(face.BoundBox.ZMin, z) and _near(face.BoundBox.ZMax, z)
    ]
    if len(found) != 1:
        raise RuntimeError(f"{target.Label}: {len(found)} horizontal faces at z={z}")
    return (target, found)


def holes(target, diameter, centres):
    """``(model, face names)``: one vertical cylinder face of ``diameter`` per
    (x, y) centre. A hole exported as several patches yields its first, so each
    centre is drilled once."""
    names = []
    for x, y in centres:
        match = [
            f"Face{i + 1}" for i, face in enumerate(target.Shape.Faces)
            if isinstance(face.Surface, Part.Cylinder)
            and abs(face.Surface.Radius * 2 - diameter) < _TOL
            and abs(abs(face.Surface.Axis.z) - 1) < 1e-9
            and abs(face.Surface.Center.x - x) < 1e-2 and abs(face.Surface.Center.y - y) < 1e-2
        ]
        if not match:
            raise RuntimeError(f"{target.Label}: no Ø{diameter} hole at ({x}, {y})")
        names.append(match[0])
    return (target, names)


def profile(target_job, tc, label, base, side, direction, start, final, step,
            clearance=None, safe=None, offset=0.0, passes=1, stepover=0.0, start_point=None):
    """Profile ``base`` (edges, or a face: its outer perimeter only, never its
    holes) on ``side`` running ``direction`` from ``start`` down to ``final``
    in levels of at most ``step``. ``offset`` moves the pass beyond the
    cutter-radius offset; ``passes`` stations ``stepover`` apart run outermost
    first. ``start_point`` (x, y) picks where a closed loop is entered."""
    op = _operation(PathProfile, target_job, tc, label)
    op.Base = [base]
    op.Side = side
    op.Direction = direction
    op.UseComp = True
    op.processPerimeter = True
    op.processHoles = False
    op.processCircles = False
    op.NumPasses = passes
    op.Stepover = stepover
    op.OffsetExtra = offset
    heights = {"ClearanceHeight": clearance} if clearance is not None else {}
    if safe is not None:
        heights["SafeHeight"] = safe
    _set(op, StartDepth=start, FinalDepth=final, StepDown=step, **heights)
    if start_point is not None:
        op.UseStartPoint = True
        op.StartPoint = FreeCAD.Vector(start_point[0], start_point[1], start)
    return op


def face(target_job, tc, label, base, start, final, stepover, safe=None):
    """Zigzag facing of ``base`` (a face) from ``start`` to ``final`` in one level:
    straight passes along X, alternate passes reversed, at most ``stepover``
    apart, the cutter kept inside the face's bounding box. ``safe`` is the
    height each plunge starts from."""
    op = _operation(PathMillFace, target_job, tc, label)
    op.Base = [base]
    op.BoundaryShape = "Boundbox"
    op.ClearEdges = False
    op.ClearingPattern = "ZigZag"
    op.Angle = 0.0
    # The zigzag is one path; FreeCAD 26.3 enters it at the end nearer the
    # start point (unset, the bottom line). A point a face length above the
    # face's middle is always nearer the top line's end: the top line is cut
    # first, as the layouts assume.
    bounds = base[0].Shape.getElement(base[1][0]).BoundBox
    op.UseStartPoint = True
    op.StartPoint = FreeCAD.Vector(bounds.Center.x, bounds.YMax + bounds.XLength, start)
    # StepOver is a whole percentage of the cutter diameter: round down, but
    # not below a whole percentage the float quotient only just misses.
    op.StepOver = int(100 * stepover / float(tc.Tool.Diameter) + 1e-6)
    _set(op, StartDepth=start, FinalDepth=final, StepDown=start - final, **({"SafeHeight": safe} if safe is not None else {}))
    return op


def drill(target_job, tc, label, base, top, final, retract, peck=None):
    """Drill every hole face in ``base`` from the stock top ``top`` to ``final``
    (the tool's tip, no tip allowance added), from the R plane ``retract``;
    ``peck`` gives full-retract pecks of that depth. FreeCAD's R plane is
    ``PeckRetract`` when pecking and ``SafeHeight`` otherwise."""
    op = _operation(PathDrilling, target_job, tc, label)
    op.Base = [base]
    op.ExtraOffset = "None"
    op.KeepToolDown = False
    op.DwellEnabled = False
    op.ChipBreakEnabled = False
    op.PeckEnabled = peck is not None
    if peck is not None:
        _set(op, PeckDepth=peck, PeckRetract=retract)
    else:
        _set(op, SafeHeight=retract)
    _set(op, StartDepth=top, FinalDepth=final)
    return op


def custom(target_job, tc, label, lines):
    """An operation posting ``lines`` of G-code as written, after formatting
    ``{feed}`` and ``{plunge}`` in them to the controller's feeds (mm/s,
    FreeCAD's internal feed unit, which the post converts). Arc centres
    (``I``/``J``) are relative to the arc's start, as FreeCAD and GRBL read
    them. For a path the recipe computes itself."""
    op = _operation(PathCustom, target_job, tc, label)
    op.Source = "Text"
    feeds = {"feed": tc.HorizFeed.Value, "plunge": tc.VertFeed.Value}
    op.Gcode = [line.format(**feeds) for line in lines]
    return op


def bore(target_job, tc, label, centres, final, retract, clearance):
    """Feed in and out of each hole at ``centres``: G0 to ``retract`` (the R
    plane), G1 down to ``final`` and back up to ``retract`` at the
    controller's plunge feed, G0 to ``clearance`` between holes. For a
    reamer, which a rapid retract can score; GRBL has no G85 and the grbl
    post leaves it unexpanded."""
    lines = []
    for x, y in centres:
        lines += [
            f"G0 Z{clearance}",
            f"G0 X{x} Y{y}",
            f"G0 Z{retract}",
            f"G1 Z{final} F{{plunge}}",
            f"G1 Z{retract} F{{plunge}}",
            f"G0 Z{clearance}",
        ]
    return custom(target_job, tc, label, lines)


def generate(doc):
    """Recompute every toolpath; fail when an operation is invalid or cut nothing."""
    doc.recompute()
    bad = []
    for target_job in [o for o in doc.Objects if isinstance(getattr(o, "Proxy", None), PathJob.ObjectJob)]:
        for op in target_job.Operations.Group:
            if "Invalid" in op.State or not any(c.Name in _MOTION for c in op.Path.Commands):
                bad.append(f"{target_job.Label} / {op.Label}: {list(op.State) or 'no feed move'}")
    if bad:
        raise RuntimeError("toolpaths not clean: " + "; ".join(bad))


def _flatten(items):
    for item in items:
        if isinstance(item, (list, tuple)):
            yield from _flatten(item)
        else:
            yield item


def _job_of(ops, name):
    jobs = {PathUtils.findParentJob(op).Name: PathUtils.findParentJob(op) for op in ops}
    if len(jobs) != 1:
        raise RuntimeError(f"{name}: operations from jobs {sorted(jobs)}; a program section is one job")
    (job,) = jobs.values()
    if [op.Name for op in job.Operations.Group] != [op.Name for op in ops]:
        raise RuntimeError(f"{name}: job {job.Label} holds operations the program does not list")
    return job


def _index(lines, marker, name, start=False):
    found = [i for i, line in enumerate(lines) if (line.startswith(marker) if start else line == marker)]
    if not found:
        raise RuntimeError(f"{name}: post output has no {marker!r} line")
    return found[0]


def _post_file(processor):
    """The file of the post the factory loaded: its class's module, which the
    factory executes outside ``sys.modules`` (``inspect.getfile`` then calls
    the class built-in), so the file of the code of a method the class
    itself defines."""
    return next(member.__code__.co_filename for member in vars(type(processor)).values() if inspect.isfunction(member))


def _load_machine(path):
    """The machine definition at ``path``, the only one FreeCAD looks up: its
    library is pointed at the file's directory, and the machine it finds by
    name must be this file (not a same-named addon machine)."""
    MachineFactory.set_config_directory(os.path.dirname(path))
    machine = MachineFactory.load_configuration(path)
    if MachineFactory.get_machine(machine.name).to_dict() != machine.to_dict():
        raise RuntimeError(f"FreeCAD's machine {machine.name!r} is not {path}")
    return machine


def _spindle_findings(tc):
    """The tool controller ``tc``'s speed outside the machine's spindle range
    (pm-30mv.fcm's one toolhead), which FreeCAD's post only warns about: here
    it fails the post."""
    (toolhead,) = MACHINE.toolheads
    speed = float(tc.SpindleSpeed)
    if speed < toolhead.min_rpm:
        return [f"'{tc.Label}' commands spindle speed {speed:g} rpm, below the machine minimum of {toolhead.min_rpm:g} rpm"]
    if speed > toolhead.max_rpm:
        return [f"'{tc.Label}' commands spindle speed {speed:g} rpm, above the machine maximum of {toolhead.max_rpm:g} rpm"]
    return []


def post(sections, path, name, comment, load_first=False):
    """Post ``sections`` to ``path`` as one program with a header naming it and
    its tools; returns the path and the file of the post the factory loaded
    (FreeCAD searches user post directories before its own, so the name alone
    does not say which file posted).

    A section is one Job's operations, all of them, in order, under one tool
    controller; or a manual section, a dict of its tool number and label, the
    G-code the recipe wrote for it (operator stops, probing), in millimetres
    like every length here and posted in inches (:func:`_gcode.to_inches`),
    and the ``setting`` its tool change asks for (the spindle stays off). Every
    posted Job section is sliced from its ``M3 `` word to ``(Begin postamble)``
    so FreeCAD's suppressed tool-change block (which prints FreeCAD's
    auto-mutated ``tc.Label`` when jobs share a tool) never leaks into single-
    or multi-section files; tool headers and ``%msg`` tool-change prompts come
    solely from ``_LABELS[tc.Name]``. The first posted Job supplies the preamble
    (up to ``G54``) and postamble. Several sections are one program from
    the first section's tool: each later tool starts at ``M5``, an operator
    comment (the speed to set by hand, or spindle off) and ``M6 T<n>``: CNCjs
    pauses there and the operator runs the tool-change macros, which leave
    millimetres and the head parked over the tool setter, so the section
    then restates its modal words (``_gcode.RESUME_LINE``, inches) and moves
    to its first X Y before it lowers. A section that keeps the tool but
    changes speed starts at an operator comment and ``M0`` (the PM-30MV's
    speed is set by hand); one after a manual section of its tool, or with
    the tool and speed running, carries on. Each posted section runs from its
    own ``M3 S`` word (the macros stop the spindle) and its feed moves carry
    their F words; earlier postambles and later preambles are dropped. Every
    ``M0`` and ``M6`` follows a CNCjs ``%wait``, so CNCjs pauses there only
    once the machine has run every move before it (it streams ahead and
    would pause when it queues the line, while the previous tool still cuts).

    With ``load_first`` the program loads its first tool the same way, right
    after the preamble's ``G54`` and before any move, so it never runs on the
    tool length a previous program left; without it the first tool is the
    one already in the spindle and touched off. Only a program that loads its
    first tool may open with a manual section (a check on that tool's
    length): the first posted Job still supplies the preamble and the speed."""
    tools, bodies, preamble, postamble, sources = [], [], None, None, set()
    for index, section in enumerate(sections):
        if isinstance(section, dict):
            tools.append((section["tool"], section["label"], None, None, section["setting"]))
            bodies.append([_gcode.to_inches(line) for line in section["gcode"]])
            continue
        job = _job_of(section, name)
        controllers = list(job.Tools.Group)
        if len(controllers) != 1:
            raise RuntimeError(f"{name}: section {index + 1} ({job.Label}) has {len(controllers)} tool controllers; a section is one tool")
        tc = controllers[0]
        processor = PostProcessorFactory.get_post_processor(job, MACHINE.postprocessor_file_name)
        sources.add(_post_file(processor))
        exported = processor.export2()
        if findings := _spindle_findings(tc):
            raise RuntimeError(f"{name}: {'; '.join(findings)}")
        if len(exported) != 1:
            raise RuntimeError(f"{name}: post returned {len(exported)} sections")
        lines = exported[0][1].splitlines()
        g54_end = _index(lines, "G54", name) + 1
        m3_start = _index(lines, "M3 ", name, start=True)
        postamble_start = _index(lines, "(Begin postamble)", name)
        if not (g54_end <= m3_start <= postamble_start):
            raise RuntimeError(
                f"{name}: unexpected post layout "
                f"(G54 at {g54_end}, M3 at {m3_start + 1}, postamble at {postamble_start + 1})"
            )
        # Skip FreeCAD's suppressed tool-change block between G54 and M3: it
        # prints ``tc.Label``, which FreeCAD auto-mutates across jobs sharing a
        # tool (e.g. "03-0060" -> "03-0062", or "...001"). Fail loud if a future
        # post ever emits real G-code there instead of comments.
        between = [line for line in lines[g54_end:m3_start] if _GCODE_COMMENT.sub("", line).strip()]
        if between:
            raise RuntimeError(f"{name}: unexpected G-code between G54 and M3: {between}")
        if preamble is None:
            preamble = lines[:g54_end]
            postamble = lines[postamble_start:]
        bodies.append(lines[m3_start:postamble_start])
        tools.append((tc.ToolNumber, _LABELS[tc.Name], float(tc.SpindleSpeed), float(tc.Tool.Diameter), None))
    manual_only = all(isinstance(section, dict) for section in sections)
    if manual_only:
        # A program of manual sections only (a hand-tap stop): no Job posted
        # it, so it takes the Grbl post's own preamble words and ends with its
        # section's own last line (M30, the controller Idle).
        if not load_first:
            raise RuntimeError(f"{name}: a program of manual sections must load its first tool")
        preamble, postamble = ["(Begin preamble)", "G17 G90", "G20", "G54"], []
    elif len(sources) != 1:
        raise RuntimeError(f"{name}: sections posted by several post files: {sorted(sources)}")
    elif isinstance(sections[0], dict) and not load_first:
        raise RuntimeError(f"{name}: the first section must be a posted Job (it sets the program's first tool and speed)")
    # One header line per tool in first-use order, with its diameter from a
    # posted section when it has one (a manual section carries none).
    listed = {}
    for number, label, _rpm, dia, _setting in tools:
        if dia or number not in listed:
            listed[number] = f"(T{number} D={dia / _gcode.MM_PER_INCH:.4f} {label})" if dia else f"(T{number} {label})"
    out = [f"({name})", f"({comment})", *listed.values()]
    out += preamble
    previous = None
    for index, ((number, label, rpm, _dia, manual), body) in enumerate(zip(tools, bodies)):
        if (previous is None and load_first) or (previous is not None and number != previous[0]):
            # The speed this tool runs at, from its first posted section, or
            # a manual section's own setting (spindle off).
            speed = next((t[2] for t in tools[index:] if t[0] == number and t[2] is not None), None)
            setting = f"SET SPINDLE TO {speed:g} RPM" if speed else manual
            # CNCjs strips comments before sending and shows the pending
            # %msg in its M6 pause banner (GrblController, "Ignore M6").
            out += ["M5", f"%msg TOOL CHANGE: T{number} {label}, {setting}", f"M6 T{number}"]
        elif previous is not None and rpm is not None and previous[1] is not None:
            if rpm != previous[1]:
                # CNCjs shows a %msg line when the M0 pauses it; it strips
                # comments before sending and never shows them.
                out += [f"%msg PAUSE: SET SPINDLE TO {rpm:g} RPM, THEN CYCLE START", "M0"]
            else:
                body = body[1:]  # the running tool and speed carry on: no second M3
        out += body
        previous = (number, rpm)
    out += postamble or []
    out = _gcode.prepare_for_sender(out)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(out) + "\n")
    return path, None if manual_only else os.path.abspath(sources.pop())


def _load_recipe(path):
    spec = importlib.util.spec_from_file_location("cam_recipe", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    global MACHINE
    with open(os.environ[SPEC_ENV], encoding="utf-8") as handle:
        spec = json.load(handle)
    try:
        MACHINE = _load_machine(spec["machine"])
        rt = types.ModuleType("_freecad_cam_runtime")
        rt.__dict__.update({k: v for k, v in globals().items() if not k.startswith("__")})
        recipe = _load_recipe(spec["recipe"])
        built = recipe.build(spec["ctx"], rt)
        # The programs that load their own first tool (``post``'s load_first).
        loads = set(recipe.LOAD_FIRST_TOOL)
        unknown = loads - {name for name, _keys in spec["programs"]}
        if unknown:
            raise RuntimeError(f"LOAD_FIRST_TOOL names no program: {sorted(unknown)}")
        posted = []
        for name, keys in spec["programs"]:
            # A program lists operation keys (one Job, posted as it is), or
            # groups of them (sections, one Job or manual section each, joined
            # at M6 tool changes and M0 stops).
            flat = all(isinstance(key, str) for key in keys)
            sections = []
            for section in [keys] if flat else keys:
                items = [built["ops"][key] for key in section]
                manual = [item for item in items if isinstance(item, dict)]
                if manual and len(items) != 1:
                    raise RuntimeError(f"{name}: a manual section stands alone: {section}")
                sections.append(manual[0] if manual else list(_flatten(items)))
            path = os.path.join(spec["out_dir"], f"{name}.nc")
            posted.append(post(sections, path, name, spec["ctx"]["comment"], load_first=name in loads))
        # A program of manual sections only names no post file.
        sources = sorted({source for _path, source in posted if source is not None})
        if len(sources) != 1:
            raise RuntimeError(f"programs posted by several post files: {sources}")
        result = {"freecad_version": ".".join(FreeCAD.Version()[:3]), "post": sources[0],
                  "processor": inspect.getfile(PostProcessorFactory), "files": [p for p, _s in posted]}
    except Exception:  # noqa: BLE001 -- the traceback is the host's error report
        result = {"error": traceback.format_exc()}
    with open(spec["result"], "w", encoding="utf-8") as handle:
        json.dump(result, handle)


main()
