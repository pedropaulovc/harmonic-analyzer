"""Guard: no model build selects through the graphics view (no SolidWorks).

``IModelDocExtension::SelectByID2`` with an empty name selects an entity by
casting the point through the graphics view, so the entity it returns depends
on the seat's window size, zoom and orientation.  #916's collar seat picked
0.33 mm outside the shaft collar: one farm seat selected the post's boss face,
another the collar's O.D., and the drive train failed there.  Every assembly
mate now names its entities (a named plane or axis in the part), and a part's
unnamed edge, face or vertex is selected by its geometry
(``features._select_by_point``: the body entity nearest the point, read back
from the selection manager, #1059).  This guard keeps a view pick from coming
back anywhere in the part, assembly, adapter and diagnostic code; drawing-sheet
picks (2D sheet space) are #2722's and stay out of its scope.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent


def _drawing_sheet_code(path: Path) -> bool:
    """Drawing scripts and helpers pick in sheet space (#2722's census)."""
    return path.name.startswith("draw_") or "drawing" in path.name


def _scanned() -> list[Path]:
    return sorted(
        path
        for path in SCRIPTS.rglob("*.py")
        if "_generated" not in path.parts
        and not path.name.startswith("test_")
        and not _drawing_sheet_code(path)
    )


SCANNED = _scanned()


def _point_picks(tree: ast.AST) -> list[str]:
    """Calls that select by point: ``bore_axis_ref(...)``, a ``MateEntityRef``
    given ``point=``, and ``SelectByID2`` with an empty name."""
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
        if name == "bore_axis_ref":
            found.append(f"line {node.lineno}: bore_axis_ref")
        elif name == "MateEntityRef" and any(k.arg == "point" for k in node.keywords):
            found.append(f"line {node.lineno}: MateEntityRef(point=...)")
        elif (
            name == "SelectByID2"
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and node.args[0].value == ""
        ):
            found.append(f"line {node.lineno}: SelectByID2('', ...)")
    return found


def test_the_guard_sees_every_point_pick_form() -> None:
    tree = ast.parse(
        "bore_axis_ref([1.0, 2.0, 3.0])\n"
        "MateEntityRef(entity_type='FACE', point=[0, 0, 0])\n"
        "model.Extension.SelectByID2('', 'FACE', 0.1, 0.2, 0.3, False, 0, None, 0)\n"
        "named_ref('CollarFace@shaft-1', 'PLANE')\n"
        "model.Extension.SelectByID2('Top Plane', 'PLANE', 0, 0, 0, False, 0, None, 0)\n"
    )
    assert [p.split(": ")[1] for p in _point_picks(tree)] == [
        "bore_axis_ref",
        "MateEntityRef(point=...)",
        "SelectByID2('', ...)",
    ]


def test_the_scan_covers_parts_assemblies_the_adapter_and_diagnostics() -> None:
    """A glob that silently matched nothing would pass forever."""
    names = {path.relative_to(SCRIPTS).as_posix() for path in SCANNED}
    assert "build_dt_cone_gear.py" in names
    assert "build_dt_drive_train_assembly.py" in names
    assert "_assembly_postbuild.py" in names
    assert "solidworks_mcp/adapters/solidworks/features.py" in names
    assert "solidworks_mcp/adapters/solidworks/assembly.py" in names
    assert any(name.startswith("diagnostics/") for name in names)
    assert not any(name.startswith("draw_") for name in names)


@pytest.mark.parametrize(
    "script", SCANNED, ids=lambda p: p.relative_to(SCRIPTS).as_posix()
)
def test_model_code_selects_by_name_or_geometry(script: Path) -> None:
    tree = ast.parse(script.read_text(encoding="utf-8"), filename=str(script))
    assert _point_picks(tree) == []
