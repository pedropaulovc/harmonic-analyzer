"""THROWAWAY probe (branch ansi-template-probe, never merged), issue #4206.

PHASE "convert": run maintain_templates(operations=("ansi",)), dump every
document property of the source, converted and stock templates, render empty
sheets from source and converted templates, and insert native one-sided ANSI
weld symbols on a new_project_drawing born from the CONVERTED landscape
template. PHASE "verify": the same weld symbols and property dump from the
checked-in (installed) templates. Everything lands in one zip; the probe
records errors instead of raising so the zip always returns.
"""

from __future__ import annotations

import dataclasses
import json
import shutil
import sys
import traceback
import zipfile
from pathlib import Path
from typing import Any, Callable

import _telemetry
from _com import _early_bound, _read_member
from _drawing_common import new_project_drawing, rebuild_drawing
from _drawing_types import DRAWING_TEMPLATES, DrawingLayout
from _session import run_build
from solidworks_mcp.adapters.solidworks.drawing import add_note, new_drawing, save_drawing
from solidworks_mcp.adapters.sw_type_info import constant

PHASE = "convert"
RUN_SALT = "convert-2"
OUT = Path(__file__).resolve().parents[1] / "out" / "reports" / "ansi-template-probe"
WORK = OUT / "work"

_COLUMNS = (0.060, 0.150, 0.240)
_ROW_Y = 0.185
_LABEL_DY = 0.040
CONTOUR_NONE = 1
CONTOUR_FLAT = 2
_PREF_KINDS = ("Integer", "Toggle", "Double", "String", "TextFormat")
_TEXT_FORMAT_FIELDS = (
    "TypeFaceName", "CharHeight", "CharHeightInPts", "IsHeightSpecifiedInPts", "Bold",
    "Italic", "Underline", "Strikeout", "WidthFactor", "CharSpacingFactor",
    "LineSpacing", "ObliqueAngle", "Escapement", "Vertical", "BackWards", "UpsideDown",
)


def _c(name: str) -> int:
    return int(constant(name))


def _safe(fn: Callable[[], Any]) -> Any:
    try:
        value = fn()
    except Exception as exc:  # noqa: BLE001 - probe records, never stops
        return f"error: {exc}"
    if isinstance(value, tuple):
        return [list(v) if isinstance(v, tuple) else v for v in value]
    return value


def _close(adapter: Any, draw: Any) -> None:
    title = str(draw.GetTitle() or "")
    if title:
        adapter.swApp.CloseDoc(title)
    adapter.currentModel = None


def _standards(draw: Any) -> dict[str, Any]:
    ext = _early_bound(draw.Extension, "IModelDocExtension")
    std = _c("swDetailingDimensionStandard")
    return {
        "overall": int(ext.GetUserPreferenceInteger(std, _c("swDetailingNoOptionSpecified"))),
        "weld_base": int(ext.GetUserPreferenceInteger(std, _c("swDetailingWeldSymbol"))),
        "name": str(
            ext.GetUserPreferenceString(
                _c("swDetailingDimensionStandardName"), _c("swDetailingNoOptionSpecified")
            )
        ),
    }


# ---------------------------------------------------------------- properties


def _enum_members() -> dict[str, list[str]]:
    import pythoncom

    from solidworks_mcp.adapters.sw_type_info import _find_aux_tlb

    lib = pythoncom.LoadTypeLib(str(_find_aux_tlb("swconst.tlb")))
    members: dict[str, list[str]] = {}
    for index in range(lib.GetTypeInfoCount()):
        if lib.GetTypeInfoType(index) != pythoncom.TKIND_ENUM:
            continue
        info = lib.GetTypeInfo(index)
        name = info.GetDocumentation(-1)[0]
        for kind in _PREF_KINDS:
            enum = "swUserPreferenceTextFormat_e" if kind == "TextFormat" else (
                f"swUserPreference{'Toggle' if kind == 'Toggle' else kind + 'Value'}_e"
            )
            if name == enum:
                members[kind] = [
                    info.GetNames(info.GetVarDesc(i)[0])[0]
                    for i in range(info.GetTypeAttr().cVars)
                ]
    return members


def _pref(ext: Any, kind: str, value: int, option: int) -> Any:
    if kind == "Integer":
        return int(ext.GetUserPreferenceInteger(value, option))
    if kind == "Toggle":
        return bool(ext.GetUserPreferenceToggle(value, option))
    if kind == "Double":
        return round(float(ext.GetUserPreferenceDouble(value, option)), 9)
    if kind == "String":
        return str(ext.GetUserPreferenceString(value, option))
    raw = ext.GetUserPreferenceTextFormat(value, option)
    if raw is None:
        return None
    tf = _early_bound(raw, "ITextFormat")
    return {field: _safe(lambda field=field: _read_member(tf, field)) for field in _TEXT_FORMAT_FIELDS}


def _pref_dump(draw: Any, pairs: list[list[str]], members: dict[str, list[str]]) -> dict[str, Any]:
    ext = _early_bound(draw.Extension, "IModelDocExtension")
    out: dict[str, Any] = {}
    seen = set()
    for kind, member, option, page in pairs:
        key = f"{kind}:{member}:{option}"
        seen.add((kind, member, option))
        try:
            out[key] = {"page": page, "value": _pref(ext, kind, _c(member), _c(option))}
        except Exception as exc:  # noqa: BLE001
            out[key] = {"page": page, "error": str(exc)[:200]}
    for kind, names in members.items():
        for member in names:
            if (kind, member, "swDetailingNoOptionSpecified") in seen:
                continue
            key = f"{kind}:{member}:swDetailingNoOptionSpecified"
            try:
                out[key] = {"page": "(sweep)", "value": _pref(ext, kind, _c(member), 0)}
            except Exception as exc:  # noqa: BLE001
                out[key] = {"page": "(sweep)", "error": str(exc)[:200]}
    return out


def _stock_template() -> Path:
    import glob

    stock = sorted(glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Drawing.drwdot"))
    if not stock:
        raise RuntimeError("no stock Drawing.DRWDOT on this seat")
    return Path(stock[-1])


def _properties(adapter: Any, templates: dict[str, Path]) -> dict[str, Any]:
    pairs = json.loads(Path(__file__).with_name("_ansi_probe_dp_pairs.json").read_text(encoding="utf-8"))
    members = _enum_members()
    result: dict[str, Any] = {}
    for label, path in templates.items():
        draw = new_drawing(adapter, template=str(path))
        try:
            result[label] = {"template": str(path), "props": _pref_dump(draw, pairs, members)}
        except Exception:  # noqa: BLE001
            result[label] = {"template": str(path), "error": traceback.format_exc()}
        finally:
            _close(adapter, draw)
    return result


# ---------------------------------------------------------------- sheets


def _empty_sheet(adapter: Any, label: str, path: Path, layout: DrawingLayout) -> dict[str, Any]:
    spec = DRAWING_TEMPLATES[layout]
    draw = new_drawing(adapter, template=str(path), width=spec.width_m, height=spec.height_m)
    try:
        _early_bound(draw, "IDrawingDoc").EditSheet()
        draw.ForceRebuild3(False)
        draw.ViewZoomtofit2()
        pdf = WORK / f"empty_{label}.pdf"
        save_drawing(adapter, "", pdf_path=str(pdf))
        return {"pdf": pdf.name, "standards": _standards(draw)}
    finally:
        _close(adapter, draw)


# ---------------------------------------------------------------- weld symbols


def _target_line(draw: Any, x: float, y: float) -> Any:
    seg = draw.SketchManager.CreateLine(x - 0.012, y - 0.030, 0.0, x + 0.008, y - 0.030, 0.0)
    return _early_bound(seg, "ISketchSegment") if seg is not None else None


def _select(draw: Any, seg: Any) -> bool:
    draw.ClearSelection2(True)
    if seg is None:
        return False
    manager = _early_bound(draw.SelectionManager, "ISelectionMgr")
    data = manager.CreateSelectData()
    return bool(seg.Select4(False, data)) and int(manager.GetSelectedObjectCount2(-1)) == 1


def _readback(symbol: Any) -> dict[str, Any]:
    sym = _early_bound(symbol, "IWeldSymbol")
    ann = _early_bound(sym.GetAnnotation(), "IAnnotation")
    lines = []
    for i in range(int(sym.GetLineCount())):
        raw = _safe(lambda i=i: sym.GetLineAtIndex(i))
        lines.append(
            [round(v, 6) if isinstance(v, float) else v for v in raw] if isinstance(raw, list) else raw
        )
    return {
        "named_text": {k: _safe(lambda k=k: sym.GetText(k)) for k in range(1, 10)},
        "symmetric": _safe(sym.GetSymmetric),
        "contour_top": _safe(lambda: sym.GetContour(True)),
        "contour_bottom": _safe(lambda: sym.GetContour(False)),
        "line_count": len(lines),
        "lines": lines,
        "line_types": [line[0] if isinstance(line, list) and line else None for line in lines],
        "texts": [
            {"text": _safe(lambda i=i: sym.GetTextAtIndex(i)), "pos": _safe(lambda i=i: sym.GetTextPositionAtIndex(i))}
            for i in range(int(sym.GetTextCount()))
        ],
        "arcs": _safe(sym.GetArcCount),
        "triangles": _safe(sym.GetTriangleCount),
        "position": _safe(ann.GetPosition),
    }


def _api_symbol(adapter: Any, draw: Any, col: int, label: str, *, sides: dict[bool, tuple[str, str, int]]) -> dict[str, Any]:
    """InsertWeldSymbol3 + SetText per side (Top=True is the other side)."""
    x = _COLUMNS[col]
    add_note(adapter, label, x - 0.03, _ROW_Y + _LABEL_DY)
    seg = _target_line(draw, x, _ROW_Y)
    selected = _select(draw, seg)
    raw = draw.InsertWeldSymbol3()
    draw.ClearSelection2(True)
    record: dict[str, Any] = {"label": label, "selected_segment": selected, "anchor_m": [x, _ROW_Y]}
    if raw is None:
        record["error"] = "InsertWeldSymbol3 returned None"
        return record
    sym = _early_bound(raw, "IWeldSymbol")
    record["symmetric_at_insert"] = _safe(sym.GetSymmetric)
    record["set_text"] = {
        str(top): bool(sym.SetText(top, left, glyph, "", "", contour))
        for top, (left, glyph, contour) in sides.items()
    }
    ann = _early_bound(sym.GetAnnotation(), "IAnnotation")
    record["set_position"] = bool(ann.SetPosition2(x, _ROW_Y, 0.0))
    record["symbol"] = sym
    return record


def _weld_sheet(adapter: Any, label: str, layout: DrawingLayout, template: Path | None) -> dict[str, Any]:
    """A new_project_drawing (every code pin) with the three native symbols."""
    original = DRAWING_TEMPLATES[layout]
    if template is not None:
        DRAWING_TEMPLATES[layout] = dataclasses.replace(original, path=template)
    report: dict[str, Any] = {"template": str(DRAWING_TEMPLATES[layout].path), "symbols": []}
    try:
        draw, _sheet = new_project_drawing(adapter, layout=layout, unit="in", decimals=2)
    finally:
        DRAWING_TEMPLATES[layout] = original
    try:
        report["standards_before"] = _standards(draw)
        symbols = [
            _api_symbol(adapter, draw, 0, "a: arrow-side bevel (Top=False)",
                        sides={False: ("3/16", "<AWLD-GBVL>", CONTOUR_NONE)}),
            _api_symbol(adapter, draw, 1, "b: other-side fillet (Top=True)",
                        sides={True: ("1/4", "<AWLD-FILL>", CONTOUR_NONE)}),
            _api_symbol(adapter, draw, 2, "c: both-sides bevel, flush",
                        sides={False: ("3/16", "<AWLD-GBVL>", CONTOUR_FLAT),
                               True: ("3/16", "<AWLD-GBVL>", CONTOUR_FLAT)}),
        ]
        add_note(adapter, f"#4206 {label}: native ANSI weld symbols", 0.030, 0.240)
        rebuild_drawing(adapter, label=f"{label} final")
        report["standards_after"] = _standards(draw)
        for record in symbols:
            symbol = record.pop("symbol", None)
            if symbol is not None:
                record["readback"] = _safe(lambda symbol=symbol: _readback(symbol))
            report["symbols"].append(record)
        pdf = WORK / f"weld_{label}.pdf"
        save_drawing(adapter, "", pdf_path=str(pdf))
        report["pdf"] = pdf.name
    finally:
        _close(adapter, draw)
    return report


# ---------------------------------------------------------------- build


def _step(report: dict[str, Any], name: str, fn: Callable[[], Any]) -> Any:
    try:
        value = fn()
        report[name] = value
        return value
    except Exception:  # noqa: BLE001 - one step never hides the rest
        report[name] = {"error": traceback.format_exc()}
        _telemetry.info(f"ansi template probe {name} failed", error=traceback.format_exc()[-4000:])
        return None


def build(adapter: Any) -> dict[str, str]:
    from maintain_drawing_templates import OUTPUT_DIR, maintain_templates

    if OUT.exists():
        shutil.rmtree(OUT)
    WORK.mkdir(parents=True)
    report: dict[str, Any] = {
        "phase": PHASE,
        "salt": RUN_SALT,
        "revision": str(_safe(lambda: adapter.swApp.RevisionNumber()) or ""),
    }
    sources = {layout.value: spec.path.resolve() for layout, spec in DRAWING_TEMPLATES.items()}
    stock = _safe(_stock_template)
    report["stock_template"] = str(stock)
    if PHASE == "convert":
        _step(report, "maintain", lambda: maintain_templates(adapter, operations=("ansi",)))
        for path in OUTPUT_DIR.glob("*"):
            shutil.copy2(path, WORK / path.name)
        converted = {name: OUTPUT_DIR / path.name for name, path in sources.items()}
        templates = {f"source-{n}": p for n, p in sources.items()}
        templates |= {f"converted-{n}": p for n, p in converted.items() if p.is_file()}
    else:
        converted = {}
        templates = {f"installed-{n}": p for n, p in sources.items()}
    if isinstance(stock, Path):
        templates["stock"] = stock
    for label, path in templates.items():
        if label == "stock":
            continue
        layout = DrawingLayout(label.split("-", 1)[1])
        _step(report, f"empty_{label}", lambda label=label, path=path, layout=layout: _empty_sheet(adapter, label, path, layout))
    for layout in DrawingLayout:
        template = converted.get(layout.value)
        if PHASE == "convert" and (template is None or not template.is_file()):
            continue
        name = f"{'converted' if PHASE == 'convert' else 'installed'}-{layout.value}"
        _step(report, f"weld_{name}", lambda layout=layout, template=template, name=name: _weld_sheet(adapter, name, layout, template))
    def _write_props() -> str:
        dump = _properties(adapter, templates)
        (WORK / "props.json").write_text(json.dumps(dump, indent=1, default=str), encoding="utf-8")
        return "props.json"

    _step(report, "properties", _write_props)
    (OUT / "readback.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    shutil.copy2(OUT / "readback.json", WORK / "readback.json")
    with zipfile.ZipFile(OUT / "ansi-template-probe.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(WORK.rglob("*")):
            archive.write(path, path.relative_to(WORK))
    _telemetry.info("ansi template probe", result=json.dumps(report, default=str)[:8000])
    return {"readback": str(OUT / "readback.json")}


if __name__ == "__main__":
    _telemetry.set_service("drawing-export")
    sys.exit(run_build(build))
