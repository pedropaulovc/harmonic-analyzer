"""Positive control through headless FreeCAD: real G0 rapids, zigzag faces and
conventional edge passes from the CAM runtime and the ``grbl`` post, sections
joined into one file at an M0 speed stop and at M6 tool changes, and a
chamfered plate profiled along its walls (``wall_prism``), not its top face.

Not in any ``check:*`` gate (see ``dodo._UNGATED``): it
runs the local FreeCAD install, which no build dependency tracks, and the
build must not pay for a FreeCAD run. Run it by hand after changing
``cam_nc.py`` or ``_freecad_cam_runtime.py``, or after upgrading FreeCAD:
``uv run --frozen python -m pytest -q cad/scripts/test_cam_nc_freecad.py``.
It skips only when no FreeCAD 26.3+ is found.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import _gcode
import cam_nc

_PROGRAMS = (
    ("P1_face", ("face",)), ("P2_edges", ("edges",)), ("P3_two_speeds", (("front",), ("back",))),
    ("P4_three_tools", (("face",), ("probe",), ("front",))), ("P5_face_inset", ("face_inset",)),
    ("P6_walls", ("walls",)), ("P7_chamfered_top", ("chamfered_top",)),
)
_MINI_RECIPE = f'''
STEM = "mini"
PROGRAMS = {_PROGRAMS!r}
LOAD_FIRST_TOOL = ("P1_face", "P3_two_speeds")
''' + '''
import FreeCAD
import Part


def build(ctx, rt):
    doc = rt.document()
    face_job = rt.job(doc, "face", [rt.box(doc, "face_model", (-25, 125), (0, 50), (0, 9))], ((0, 100), (0, 50), (0, 10)))
    tc = rt.tool_controller(doc, "3/4 in endmill", 2, "endmill", 19.05, 850, 172.7, 86.35, flutes=4)
    face = rt.face(face_job, tc, "face", rt.top_face(rt.model(face_job), 9), 10, 9, 15.24)
    # P5: the box raised so its top line sits one 15.24 step inside the stock
    # (the base-bar recipe's _face_layout): four lines from the bottom, the
    # top one coinciding with the box's own edge line.
    inset_job = rt.job(doc, "face_inset", [rt.box(doc, "inset_model", (-25, 125), (50 - 4 * 15.24, 50 + 19.05 - 15.24), (0, 9))],
                       ((0, 100), (0, 50), (0, 10)))
    tc5 = rt.tool_controller(doc, "3/4 in endmill", 2, "endmill", 19.05, 850, 172.7, 86.35, flutes=4)
    face_inset = rt.face(inset_job, tc5, "face_inset", rt.top_face(rt.model(inset_job), 9), 10, 9, 15.24)
    edge_job = rt.job(doc, "edges", [rt.box(doc, "edge_model", (-10, 110), (0, 50), (-10, 0))], ((0, 100), (-3, 53), (-10, 0)))
    em = rt.tool_controller(doc, "1/2 in endmill", 1, "endmill", 12.7, 2250, 400, 63.5, flutes=2)
    edges = [
        rt.profile(edge_job, em, name, rt.straight_edge(rt.model(edge_job), y=y, z=0), "Outside", "CCW", 0, -5, 5, clearance=60)
        for name, y in (("front", 0), ("back", 50))
    ]
    # P3: the same tool at two spindle speeds, one job each, joined at an M0.
    sections = {}
    for name, y, rpm in (("front", 0, 2250), ("back", 50, 1250)):
        job = rt.job(doc, name, [rt.box(doc, f"{name}_model", (-10, 110), (0, 50), (-10, 0))], ((0, 100), (-3, 53), (-10, 0)))
        tc1 = rt.tool_controller(doc, "1/2 in endmill", 1, "endmill", 12.7, rpm, 400, 63.5, flutes=2)
        sections[name] = rt.profile(job, tc1, name, rt.straight_edge(rt.model(job), y=y, z=0), "Outside", "CCW", 0, -5, 5, clearance=60)
    # P6/P7: a 40 x 20 x 3 plate, its top edges chamfered 0.5 and a hole
    # through it, profiled outside with a 6 mm end mill along its walls (P6)
    # and, for contrast, along its chamfered top face (P7).
    plate = Part.makeBox(40, 20, 3)
    plate = plate.makeChamfer(0.5, [e for e in plate.Edges if e.BoundBox.ZMin > 3 - 1e-6])
    plate = plate.cut(Part.makeCylinder(3, 3, FreeCAD.Vector(20, 10, 0)))
    chamfered = doc.addObject("Part::Feature", "chamfered_plate")
    chamfered.Shape = plate
    plates = {}
    for name, model in (("walls", rt.wall_prism(doc, "plate_walls", chamfered)), ("chamfered_top", chamfered)):
        job = rt.job(doc, name, [model], ((-5, 45), (-5, 25), (0, 3)))
        tc6 = rt.tool_controller(doc, "6 mm endmill", 3, "endmill", 6.0, 2800, 300, 100, flutes=2)
        plates[name] = rt.profile(job, tc6, name, rt.top_face(rt.model(job), 3), "Outside", "CCW", 3, 0, 3, clearance=10)
    rt.generate(doc)
    # P4: a manual section (the recipe's own G-code, spindle off) between two tools.
    probe = {"tool": 8, "label": "probe", "setting": "SPINDLE OFF - PROBE IN", "gcode": ["G0 Z20.000", "G0 X0.000 Y-5.000"]}
    return {"ops": {"face": face, "edges": edges, **sections, "probe": probe, "face_inset": face_inset, **plates}}
'''


def test_freecad_posts_real_rapids_zigzag_faces_and_conventional_edges(tmp_path):
    """A 100 x 50 x 10 box faced with a 19.05 mm end mill, and two opposite
    edges profiled."""
    try:
        freecadcmd = cam_nc.resolve_freecadcmd()
    except cam_nc.FreeCadError as exc:
        pytest.skip(f"no usable FreeCAD: {exc}")
    recipe = tmp_path / "cam.py"
    recipe.write_text(_MINI_RECIPE, encoding="utf-8")
    result = cam_nc.run_freecad(recipe, {"comment": "positive control"}, _PROGRAMS, tmp_path, freecadcmd, tmp_path / "freecadcmd.log")
    assert sorted(Path(f).name for f in result["files"]) == [
        "P1_face.nc", "P2_edges.nc", "P3_two_speeds.nc", "P4_three_tools.nc", "P5_face_inset.nc",
        "P6_walls.nc", "P7_chamfered_top.nc"]
    assert Path(result["post"]).name == "generic_post.py"
    face = _gcode.read_program(tmp_path / "P1_face.nc")
    assert any(m.motion is _gcode.Motion.RAPID and m.length > 0 for m in face.moves)
    assert face.spindle_rpm == {850.0}
    # P1 (one Job) and P3 (two sections) load their first tool before any
    # move; P4 runs on the tool already loaded.
    assert _gcode.check_tool_changes(face, 10.0, [2], loads_first=True) == []
    # FreeCAD's MillFace cuts the box's edge line first: flush with the stock,
    # that pass takes the cutter's full 19.05 mm.
    kwargs = {"z": 9.0, "y": (0.0, 50.0), "max_engagement": 15.24, "radius": 9.525, "corner": 0.0, "span": 50.0}
    assert [f.detail for f in _gcode.check_face_passes(face, **kwargs)] == ["pass at Y 40.475 engages 19.050 > 15.240"]
    inset = _gcode.read_program(tmp_path / "P5_face_inset.nc")
    assert _gcode.check_face_passes(inset, **kwargs, overhang=0.5) == []
    assert len({round(m.end[1], 3) for m in inset.cutting if abs(m.end[0] - m.start[0]) > 50.0}) == 4
    assert _gcode.check_air_feed(face, 10.0) == []
    edges = _gcode.read_program(tmp_path / "P2_edges.nc")
    assert _gcode.check_air_feed(edges, 0.0) == []
    for final, raw, direction in ((-6.35, -9.35, 1.0), (56.35, 59.35, -1.0)):
        assert _gcode.check_side_passes(edges, "Y", final, raw, 3.0, direction, 50.0, 0.0) == [], final
    # Two sections joined at one commented M0 above the stock, no second
    # preamble or postamble.
    joined = _gcode.read_program(tmp_path / "P3_two_speeds.nc")
    assert _gcode.check_pauses(joined, 0.0, 1) == []
    assert _gcode.check_spindle(joined, [[2250, 1250]]) == []
    assert _gcode.check_tool_changes(joined, 0.0, [1], loads_first=True) == []
    text = (tmp_path / "P3_two_speeds.nc").read_text(encoding="utf-8")
    assert text.count("(Begin preamble)") == 1 and text.count("(Begin postamble)") == 1
    assert [line for line in text.splitlines() if line.strip() == "M2"] == ["M2"]
    # Three tools: T2 loaded before the file, then M6 T8 (manual, spindle off)
    # and M6 T1, each after an M5 and its operator comment; the comments name
    # the recipe's tool label, not FreeCAD's de-duplicated one ("...001").
    three = _gcode.read_program(tmp_path / "P4_three_tools.nc")
    assert _gcode.check_tool_changes(three, 10.0, [8, 1]) == []
    assert _gcode.check_spindle(three, [850, [], 2250]) == []
    text = (tmp_path / "P4_three_tools.nc").read_text(encoding="utf-8")
    assert "%msg TOOL CHANGE: T1 1/2 in endmill, SET SPINDLE TO 2250 RPM" in text
    assert "%msg TOOL CHANGE: T8 probe, SPINDLE OFF - PROBE IN" in text
    assert not any(line.startswith("%msg TOOL CHANGE:") and "001" in line for line in text.splitlines())
    # After each M6 the macros' millimetres are undone and the parked head
    # crosses to the section's first X Y before it lowers.
    lines = text.splitlines()
    t8 = lines.index("M6 T8")
    assert lines[t8 + 1:t8 + 4] == [_gcode.RESUME_LINE, "G0 X0.0000 Y-0.1969", "G0 Z0.7874"]
    assert lines[lines.index("M6 T1") + 1] == _gcode.RESUME_LINE
    # Every file is posted in inches (G20, no G21), the manual section's
    # millimetre line and the header's tool diameters too. Neither single- nor
    # multi-section files leak FreeCAD's suppressed tool-change block or
    # auto-suffixed tool controller labels (e.g. "endmill001").
    for name, _ops in _PROGRAMS:
        nc_path = tmp_path / f"{name}.nc"
        nc_text = nc_path.read_text(encoding="utf-8")
        nc = _gcode.read_program(nc_path)
        assert _gcode.check_inches(nc) == [], name
        assert _gcode.check_tool_identifiers(nc) == [], name
        assert "Tool change suppressed" not in nc_text, name
        assert "endmill001" not in nc_text, name
    assert "G0 Z0.7874" in text.splitlines()
    assert "(T2 D=0.7500 3/4 in endmill)" in text.splitlines()
    # The chamfer pulls the top face's perimeter 0.5 inside the walls: the
    # walls' prism profiles the cutter centre 3 out from the walls, the top
    # face 2.5; neither profiles the hole.
    for name, reach in (("P6_walls", 3.0), ("P7_chamfered_top", 2.5)):
        cut = [m.end for m in _gcode.read_program(tmp_path / f"{name}.nc").cutting if m.end[2] < 3 - 1e-3]
        extents = (min(p[0] for p in cut), max(p[0] for p in cut), min(p[1] for p in cut), max(p[1] for p in cut))
        assert extents == pytest.approx((-reach, 40 + reach, -reach, 20 + reach), abs=3e-3), name
        assert not any(14 < p[0] < 26 and 4 < p[1] < 16 for p in cut), name


def test_single_section_reused_tool_keeps_one_haas_sku(tmp_path):
    """Three single-section jobs reusing one Haas SKU tool in one FreeCAD
    document must not leak FreeCAD's auto-incremented tc.Label (03-0060 ->
    03-0061, 03-0062) into any posted file (#4536)."""
    try:
        freecadcmd = cam_nc.resolve_freecadcmd()
    except cam_nc.FreeCadError as exc:
        pytest.skip(f"no usable FreeCAD: {exc}")
    programs = (
        ("S1_first", ("first",)),
        ("S2_second", ("second",)),
        ("S3_third", ("third",)),
    )
    recipe = tmp_path / "cam.py"
    recipe.write_text(
        f"""
STEM = "reused_sku"
PROGRAMS = {programs!r}
LOAD_FIRST_TOOL = ("S1_first", "S3_third")


def build(ctx, rt):
    doc = rt.document()
    ops = {{}}
    for key in ("first", "second", "third"):
        model = rt.box(doc, f"{{key}}_model", (-10, 110), (0, 50), (-10, 0))
        target = rt.job(doc, key, [model], ((0, 100), (-3, 53), (-10, 0)))
        tc = rt.tool_controller(
            doc, "1/2 in carbide end mill, Haas 03-0060", 1, "endmill", 12.7, 2250, 400, 63.5, flutes=4
        )
        ops[key] = rt.profile(
            target, tc, key, rt.straight_edge(rt.model(target), y=0, z=0), "Outside", "CCW", 0, -5, 5, clearance=60
        )
    rt.generate(doc)
    return {{"ops": ops}}
""",
        encoding="utf-8",
    )
    cam_nc.run_freecad(recipe, {"comment": "reused SKU"}, programs, tmp_path, freecadcmd, tmp_path / "freecadcmd.log")
    expectations = []
    for name, _ops in programs:
        nc_path = tmp_path / f"{name}.nc"
        nc_text = nc_path.read_text(encoding="utf-8")
        assert "(T1 D=0.5000 1/2 in carbide end mill, Haas 03-0060)" in nc_text.splitlines(), name
        if name in ("S1_first", "S3_third"):
            assert "%msg TOOL CHANGE: T1 1/2 in carbide end mill, Haas 03-0060, SET SPINDLE TO 2250 RPM" in nc_text, name
        assert "03-0061" not in nc_text, name
        assert "03-0062" not in nc_text, name
        assert "Tool change suppressed" not in nc_text, name
        assert _gcode.check_tool_identifiers(_gcode.read_program(nc_path)) == [], name
        expectations.append((name, "depth", {"z_min": -5.0}))
    assert cam_nc.verify(expectations, tmp_path, known={}) == []


def test_a_speed_outside_the_machine_range_fails_the_post(tmp_path):
    """pm-30mv.fcm's spindle range (100-2800 rpm) is a gate: FreeCAD only
    reports a speed past it, the runtime fails on it."""
    try:
        freecadcmd = cam_nc.resolve_freecadcmd()
    except cam_nc.FreeCadError as exc:
        pytest.skip(f"no usable FreeCAD: {exc}")
    recipe = tmp_path / "cam.py"
    recipe.write_text(_MINI_RECIPE.replace('"endmill", 6.0, 2800,', '"endmill", 6.0, 3000,'), encoding="utf-8")
    with pytest.raises(cam_nc.FreeCadError, match="3000 rpm, above the machine maximum of 2800 rpm"):
        cam_nc.run_freecad(recipe, {"comment": "out of range"}, _PROGRAMS, tmp_path, freecadcmd, tmp_path / "freecadcmd.log")
