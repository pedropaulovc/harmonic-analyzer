"""Offline contracts for the title-block MATERIAL cell (#1080).

Owner ruling 2026-11-20 (option (i)): every drawing's MATERIAL cell prints a
short ``Material Title`` custom property (grade + standard, <= 38 chars so it
fits on one line inside the title-block cell without wrapping/overflow), while
the full ``Material Specification`` stays untouched for notes/exports/BOM.
``finalize_drawing`` is the single owner that pins each sheet's property view,
retargets ``$PRPSHEET:"Material"`` -> ``$PRPSHEET:"Material Title"``, rebuilds
with ``EditRebuild3``, and reads back every sheet's resolved text (failing on
blank or unresolved links).

The fakes model the behaviour the binding rests on: ``$PRPSHEET`` resolves, on
rebuild, through the sheet's property view -- its ``CustomPropertyView``, or
for a sheet pasted in "same as Document Properties" mode, the FIRST sheet's
view -- and a configuration property wins over the file property.
``finalize_drawing`` and the 19-sheet ``draw_dt_cone_gear`` recipe run for real
on them; only their COM-heavy tails are stubbed.
"""

from __future__ import annotations

import ast
import contextlib
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

import _assembly
import _config
import _drawing_common
import _part_properties
import _telemetry
import dt_cone_gear_spec
import draw_dt_cone_gear
from _drawing_registry import DRAWINGS

SCRIPTS = Path(__file__).resolve().parent
TEMPLATE_TEXT = 'MATERIAL\n$PRPSHEET:"Material"'
_LINK = re.compile(r'\$PRPSHEET:"([^"]+)"')
_TITLE_PROP = _drawing_common.TITLE_MATERIAL_PROPERTY
_TITLE_LINK = f'$PRPSHEET:"{_TITLE_PROP}"'


class FakeModel:
    """A source model: file properties plus per-configuration overrides."""

    def __init__(
        self,
        file: dict[str, str],
        configurations: dict[str, dict[str, str]] | None = None,
    ) -> None:
        self.file = file
        self.configurations = configurations or {}

    def GetCustomInfoValue(self, configuration: str, name: str) -> str:
        if configuration:
            return self.configurations.get(configuration, {}).get(name, "")
        return self.file.get(name, "")

    def resolve(self, configuration: str, name: str) -> str:
        return self.GetCustomInfoValue(configuration, name) or self.GetCustomInfoValue(
            "", name
        )


class FakeView:
    def __init__(self, name: str, model: FakeModel, configuration: str) -> None:
        self.name = name
        self.ReferencedDocument = model
        self.ReferencedConfiguration = configuration

    def GetName2(self) -> str:
        return self.name

    def GetOrientationName(self) -> str:
        return "*Front"

    def UpdateViewDisplayGeometry(self) -> None:
        pass


class FakeNote:
    def __init__(self, linked: str, *, persist: bool = True) -> None:
        self._linked = linked
        self._persist = persist
        self.text = ""

    @property
    def PropertyLinkedText(self) -> str:
        return self._linked

    @PropertyLinkedText.setter
    def PropertyLinkedText(self, value: str) -> None:
        if self._persist:
            self._linked = value

    def GetText(self) -> str:
        return self.text


class FakeAnnotation:
    def __init__(self, note: FakeNote) -> None:
        self.note = note

    def GetType(self) -> int:
        return 6  # swAnnotationType_e.swNote

    def GetSpecificAnnotation(self) -> FakeNote:
        return self.note


class FakeSheetView:
    def __init__(self, notes: list[FakeNote]) -> None:
        self.notes = notes

    def GetAnnotations(self) -> list[FakeAnnotation]:
        return [FakeAnnotation(note) for note in self.notes]


class FakeSheet:
    def __init__(
        self,
        name: str,
        *,
        same_as_document: bool,
        text: str,
        persist_link: bool = True,
    ) -> None:
        self.name = name
        self.same_as_document = same_as_document
        self.notes = [FakeNote(text, persist=persist_link)]
        self.views: list[FakeView] = []
        self.CustomPropertyView = ""

    def GetName(self) -> str:
        return self.name

    def GetProperties2(self) -> list[object]:
        return [0, 0, 1.0, 1.0, False, 0.4318, 0.2794, self.same_as_document]

    def SetProperties2(self, *properties: object) -> bool:
        self.same_as_document = bool(properties[7])
        return True

    def SetScale(self, *args: object) -> bool:
        return True

    def GetViews(self) -> list[FakeView]:
        return self.views


class FakeDrawing:
    """Both IModelDoc2 and IDrawingDoc; $PRPSHEET text resolves on rebuild."""

    def __init__(self) -> None:
        self.sheets: dict[str, FakeSheet] = {}
        self.active = ""
        self.activations: list[str] = []

    def add_sheet(
        self,
        name: str,
        *,
        same_as_document: bool = False,
        text: str = TEMPLATE_TEXT,
        persist_link: bool = True,
    ) -> FakeSheet:
        sheet = FakeSheet(
            name,
            same_as_document=same_as_document,
            text=text,
            persist_link=persist_link,
        )
        self.sheets[name] = sheet
        self.active = self.active or name
        return sheet

    def GetSheetNames(self) -> tuple[str, ...]:
        return tuple(self.sheets)

    def GetFirstView(self) -> FakeSheetView:
        return FakeSheetView(self.sheets[self.active].notes)

    def GetCurrentSheet(self) -> FakeSheet:
        return self.sheets[self.active]

    def ActivateSheet(self, name: str) -> bool:
        if name not in self.sheets:
            return False
        self.active = name
        self.activations.append(name)
        return True

    def Sheet(self, name: str) -> FakeSheet:
        return self.sheets[name]

    def ClearSelection2(self, _all: bool) -> None:
        pass

    def GetTitle(self) -> str:
        return "fake.SLDDRW"

    def _property_view(self, sheet: FakeSheet) -> FakeView:
        if sheet.same_as_document:
            sheet = next(iter(self.sheets.values()))
        named = [view for view in sheet.views if view.name == sheet.CustomPropertyView]
        return (named or sheet.views)[0]

    def EditRebuild3(self) -> bool:
        for sheet in self.sheets.values():
            if not sheet.views:
                continue
            view = self._property_view(sheet)
            for note in sheet.notes:
                resolved = _LINK.sub(
                    lambda m: view.ReferencedDocument.resolve(
                        view.ReferencedConfiguration, m.group(1)
                    ),
                    note.PropertyLinkedText,
                )
                note.text = resolved.replace("\r\n", "\n").replace(
                    "\n", "\r\n"
                )  # INote reads back CRLF
        return True


class FakeAdapter:
    def __init__(self, drawing: FakeDrawing) -> None:
        self.currentModel = drawing
        self.swApp = SimpleNamespace(CloseDoc=lambda _title: True)

    def _get_attr_or_call(self, obj: object, name: str) -> object:
        value = getattr(obj, name)
        return value() if callable(value) else value

    def open_model(self, _path: str) -> bool:
        return True


@pytest.fixture
def finalize_tail(monkeypatch, tmp_path):
    """Stub finalize_drawing's export tail and the view walk; keep its sheet loop."""
    monkeypatch.setattr(
        _drawing_common,
        "iter_views",
        lambda adapter: iter(adapter.currentModel.GetCurrentSheet().views),
    )
    monkeypatch.setattr(_drawing_common, "_early_bound", lambda obj, _iface: obj)
    monkeypatch.setattr(
        _drawing_common._sw_type_info,
        "early_bound_or_flag",
        lambda obj, *_args: obj,
    )
    for name, value in {
        "apply_custom_properties": lambda *args, **kwargs: None,
        "assert_asme_b_sheet": lambda *args, **kwargs: None,
        "set_high_quality_shaded_with_edges": lambda *args, **kwargs: None,
        "read_required_properties": lambda *args, **kwargs: {"TOL_LIN_XX": "±0.51"},
        "save_drawing": lambda *args, **kwargs: {"drawing": "d", "pdf": "p"},
        "assert_precise_isometric_views": lambda *args: None,
        "sanitize_pdf_metadata": lambda *args, **kwargs: None,
        "render_pdf_png": lambda *args, **kwargs: None,
        "run_layout_audit": lambda *args, **kwargs: None,
        "layout_report_path": lambda stem: tmp_path / f"{stem}.json",
        "_visible_document_paths": lambda adapter: [],
        "_build_id": lambda: "test",
    }.items():
        monkeypatch.setattr(_drawing_common, name, value)
    return _drawing_common.DrawingOutputs(
        slddrw=tmp_path / "t.SLDDRW", pdf=tmp_path / "t.pdf", png=tmp_path / "t.png"
    )


def _finalize(adapter: FakeAdapter, outputs, **kwargs) -> dict[str, str]:
    return _drawing_common.finalize_drawing(
        adapter,
        outputs,
        layout=next(iter(_drawing_common.DRAWING_TEMPLATES)),
        pdf_title="t",
        **kwargs,
    )


PART = FakeModel(
    {
        "Material": "Plain Carbon Steel",
        "Material Specification": "AISI 4140/4142 HT, pre-hardened, as supplied",
        "Material Title": "AISI 4140/4142 HT, pre-hardened",
    }
)


def test_finalize_prints_material_title_not_generic_material(finalize_tail) -> None:
    drawing = FakeDrawing()
    drawing.add_sheet("Sheet1").views.append(FakeView("Drawing View1", PART, "Default"))
    _finalize(FakeAdapter(drawing), finalize_tail)
    note = drawing.sheets["Sheet1"].notes[0]
    assert note.PropertyLinkedText == f"MATERIAL\n{_TITLE_LINK}"
    assert note.GetText() == "MATERIAL\r\nAISI 4140/4142 HT, pre-hardened"


def test_verify_title_materials_normalizes_crlf_in_property_linked_text(
    finalize_tail,
) -> None:
    """Multi-line SolidWorks PropertyLinkedText uses CRLF; readback matches
    after symmetric CRLF normalization."""
    drawing = FakeDrawing()
    drawing.add_sheet(
        "Sheet1", text='MATERIAL\r\n$PRPSHEET:"Material"'
    ).views.append(FakeView("Drawing View1", PART, "Default"))
    _finalize(FakeAdapter(drawing), finalize_tail)
    note = drawing.sheets["Sheet1"].notes[0]
    assert note.PropertyLinkedText == f"MATERIAL\r\n{_TITLE_LINK}"
    assert note.GetText() == "MATERIAL\r\nAISI 4140/4142 HT, pre-hardened"


def test_finalize_is_traced_as_drawing_finalize(finalize_tail, monkeypatch) -> None:
    # Ensure extracting pin_sheet_property_view does not alter drawing.finalize tracing.
    opened: list[str] = []
    real_span = _telemetry.span

    @contextlib.contextmanager
    def span(name, **attrs):
        opened.append(name)
        with real_span(name, **attrs) as current:
            yield current

    monkeypatch.setattr(_telemetry, "span", span)
    drawing = FakeDrawing()
    drawing.add_sheet("Sheet1").views.append(FakeView("Drawing View1", PART, "Default"))
    _finalize(FakeAdapter(drawing), finalize_tail)
    assert opened[0] == "drawing.finalize"
    assert opened.count("drawing.finalize") == 1
    assert "drawing.pin_sheet_property_view" in opened
    assert "drawing.title_material_bind" in opened
    assert "drawing.title_material_verify" in opened


def test_finalize_fails_blank_material_title_rather_than_falling_back_to_material(
    finalize_tail,
) -> None:
    drawing = FakeDrawing()
    blank = FakeModel({"Material": "Brass", "Material Title": "   "})
    drawing.add_sheet("Sheet1").views.append(FakeView("Drawing View1", blank, "Default"))
    with pytest.raises(RuntimeError, match=f"no {_TITLE_PROP!r}"):
        _finalize(FakeAdapter(drawing), finalize_tail)


def test_finalize_fails_missing_material_title_even_when_spec_present(
    finalize_tail,
) -> None:
    drawing = FakeDrawing()
    missing = FakeModel(
        {"Material": "Brass", "Material Specification": "C67500 manganese bronze"}
    )
    drawing.add_sheet("Sheet1").views.append(
        FakeView("Drawing View1", missing, "Default")
    )
    with pytest.raises(RuntimeError, match=f"no {_TITLE_PROP!r}"):
        _finalize(FakeAdapter(drawing), finalize_tail)


def test_finalize_fails_an_unresolved_link_after_edit_rebuild(
    finalize_tail, monkeypatch
) -> None:
    drawing = FakeDrawing()
    drawing.add_sheet("Sheet1").views.append(FakeView("Drawing View1", PART, "Default"))
    monkeypatch.setattr(drawing, "EditRebuild3", lambda: True)  # text never resolves
    with pytest.raises(RuntimeError) as failure:
        _finalize(FakeAdapter(drawing), finalize_tail)
    message = str(failure.value)
    assert "sheet 'Sheet1' MATERIAL did not resolve" in message
    assert "expected 'MATERIAL\\nAISI 4140/4142 HT, pre-hardened', got ''" in message
    assert "property view 'Drawing View1'" in message


@pytest.mark.parametrize(
    ("text", "count"),
    [
        ("MATERIAL: (none)", 0),
        (f'$PRPSHEET:"Material" {_TITLE_LINK}', 2),
    ],
)
def test_bind_needs_exactly_one_material_cell(
    monkeypatch, text: str, count: int
) -> None:
    monkeypatch.setattr(_drawing_common, "_early_bound", lambda obj, _iface: obj)
    drawing = FakeDrawing()
    drawing.add_sheet("Sheet1", text=text)
    with pytest.raises(
        RuntimeError, match=f"exactly one MATERIAL property link, found {count}"
    ):
        _drawing_common.bind_title_material(drawing, sheet_name="Sheet1", material="x")


def test_bind_accepts_a_sheet_that_arrives_already_bound(monkeypatch) -> None:
    monkeypatch.setattr(_drawing_common, "_early_bound", lambda obj, _iface: obj)
    drawing = FakeDrawing()
    drawing.add_sheet("Sheet1", text=f"MATERIAL\n{_TITLE_LINK}")
    binding = _drawing_common.bind_title_material(
        drawing, sheet_name="Sheet1", material="x"
    )
    assert binding.linked_text == f"MATERIAL\n{_TITLE_LINK}"


def test_bind_fails_when_property_linked_text_does_not_persist(monkeypatch) -> None:
    monkeypatch.setattr(_drawing_common, "_early_bound", lambda obj, _iface: obj)
    drawing = FakeDrawing()
    drawing.add_sheet("Sheet1", persist_link=False)
    with pytest.raises(RuntimeError, match="MATERIAL link did not persist"):
        _drawing_common.bind_title_material(drawing, sheet_name="Sheet1", material="x")


def test_configuration_property_wins_over_file_property() -> None:
    model = FakeModel(
        {_TITLE_PROP: "C36000 free-machining brass"},
        {"T012": {_TITLE_PROP: "C67500 manganese bronze"}},
    )
    read = _drawing_common.linked_title_material
    assert read(model, "T012", label="t") == "C67500 manganese bronze"
    assert read(model, "T030", label="t") == "C36000 free-machining brass"


def _cone_gear_model() -> FakeModel:
    return FakeModel(
        {
            "Material": "Brass",
            "Material Specification": dt_cone_gear_spec.BODY_MATERIAL_SPEC,
            _TITLE_PROP: dt_cone_gear_spec.BODY_MATERIAL_TITLE,
        },
        {
            f"T{teeth:03d}": {
                "Material Specification": dt_cone_gear_spec.material_specification(teeth),
                _TITLE_PROP: dt_cone_gear_spec.material_title(teeth),
            }
            for teeth in dt_cone_gear_spec.CONFIGURATION_TEETH
        },
    )


def test_pasted_sheets_pin_and_read_their_own_configuration(finalize_tail) -> None:
    """Unpinned, a pasted sheet resolves through sheet 1's view: T030 would
    print T012's bronze until pin_sheet_property_view clears same_as_document."""
    model = _cone_gear_model()
    drawing = FakeDrawing()
    for name, pasted in (("T012", False), ("T030", True)):
        drawing.add_sheet(name, same_as_document=pasted).views.append(
            FakeView(f"{name} front", model, name)
        )
    # Positive control: before pinning, T030 leaks Sheet 1 (T012 bronze).
    drawing.sheets["T030"].notes[0].PropertyLinkedText = f"MATERIAL\n{_TITLE_LINK}"
    drawing.EditRebuild3()
    assert drawing.sheets["T030"].notes[0].GetText().endswith("C67500 manganese bronze")

    _finalize(
        FakeAdapter(drawing),
        finalize_tail,
        expected_sheet_names=("T012", "T030"),
        expected_materials={
            "T012": "C67500 manganese bronze",
            "T030": "C36000 free-machining brass",
        },
    )
    assert drawing.sheets["T012"].notes[0].GetText().endswith("C67500 manganese bronze")
    assert drawing.sheets["T030"].notes[0].GetText().endswith(
        "C36000 free-machining brass"
    )
    assert drawing.active == "T012"  # export starts from the first sheet


def test_expected_materials_hold_source_to_recipe(finalize_tail) -> None:
    drawing = FakeDrawing()
    drawing.add_sheet("T012").views.append(
        FakeView("T012 front", _cone_gear_model(), "T012")
    )
    with pytest.raises(
        RuntimeError,
        match=f"source {_TITLE_PROP} 'C67500 manganese bronze' != 'Brass'",
    ):
        _finalize(
            FakeAdapter(drawing), finalize_tail, expected_materials={"T012": "Brass"}
        )


def test_expected_materials_must_cover_every_sheet_exactly(finalize_tail) -> None:
    drawing = FakeDrawing()
    drawing.add_sheet("T012").views.append(
        FakeView("T012 front", _cone_gear_model(), "T012")
    )
    with pytest.raises(ValueError, match="expected materials must cover every sheet"):
        _finalize(
            FakeAdapter(drawing),
            finalize_tail,
            expected_materials={"T012": "C67500 manganese bronze", "T030": "extra"},
        )


def test_cone_gear_recipe_prints_each_sheets_configured_alloy(
    monkeypatch, tmp_path, finalize_tail
) -> None:
    """All 19 sheets through draw_dt_cone_gear.build and the REAL finalize_drawing:
    T012-T024 resolve C67500 manganese bronze and T030-T120 resolve C36000
    free-machining brass, with no Sheet-1 leak."""
    model = _cone_gear_model()
    drawing = FakeDrawing()
    adapter = FakeAdapter(drawing)
    source = tmp_path / "dt-cone-gear.SLDPRT"
    source.write_bytes(b"")

    def blank_sheets(_adapter, names, *, label):
        for index, name in enumerate(names):
            drawing.add_sheet(name, same_as_document=index > 0)

    def place(_adapter, _path, orientation, _x, _y, *, scale):
        view = FakeView(f"{drawing.active} {orientation}", model, "Default")
        drawing.GetCurrentSheet().views.append(view)
        return view

    def configure(_adapter, configuration, views):
        for view in views:
            view.ReferencedConfiguration = configuration

    def fake_dim(name: str) -> SimpleNamespace:
        return SimpleNamespace(name=name)

    def fake_curate(_adapter, _view, *, keep, **_kwargs):
        return [fake_dim(name) for name in keep]

    stubs = {
        "SOURCE": source,
        "OUTPUTS": finalize_tail,
        "_early_bound": lambda obj, _iface: obj,
        "check": lambda *args, **kwargs: None,
        "assert_saved_configuration_topology": lambda *args, **kwargs: None,
        "read_required_properties": lambda *args, **kwargs: {},
        "new_project_drawing": lambda *args, **kwargs: (drawing, None),
        "create_blank_drawing_sheets": blank_sheets,
        "stamp_drawing_summary": lambda *args: None,
        "place_view": place,
        "_configure_views": configure,
        "set_hidden_lines_removed": lambda *args: None,
        "_hide_tangent_edges": lambda *args: None,
        "_assert_tooth_geometry": lambda *args: None,
        "_center_bore_view": lambda *args: None,
        "_crop_bore_view": lambda *args: None,
        "set_reference_dimension": lambda *args, **kwargs: None,
        "set_near_side_diameter": lambda *args: None,
        "dimension_name": lambda _adapter, item: item.name,
        "_curate_repeated_dimensions": fake_curate,
        "_assert_sheet_bands": lambda *args: None,
        "set_dimension_callouts": lambda *args, **kwargs: None,
        "assert_imported_precision": lambda *args: None,
        "_center_mark_bore": lambda *args, **kwargs: None,
        "_mark_front_details": lambda *args, **kwargs: None,
        "_add_keyway_clock_note": lambda *args, **kwargs: None,
        "_label_bore_view": lambda *args, **kwargs: None,
        "add_property_linked_note": lambda *args, **kwargs: None,
        "add_note": lambda *args, **kwargs: object(),
        "rebuild_drawing": lambda *args, **kwargs: None,
        "_rewrite_callouts": lambda *args: None,
        "_assert_settled_callouts": lambda *args: None,
        "_check_exported_pdf": lambda *args: None,
    }
    for name, value in stubs.items():
        monkeypatch.setattr(draw_dt_cone_gear, name, value)
    monkeypatch.setattr(
        draw_dt_cone_gear.cone_sheet,
        "assert_dimension_arrow_length",
        lambda *args: None,
    )
    monkeypatch.setattr(
        draw_dt_cone_gear.cone_sheet, "shelve_tooth_thickness", lambda *args, **kwargs: None
    )
    monkeypatch.setattr(
        draw_dt_cone_gear.cone_sheet, "activate_view", lambda *args, **kwargs: None
    )
    monkeypatch.setattr(
        draw_dt_cone_gear.cone_sheet, "set_note_height", lambda *args, **kwargs: None
    )
    monkeypatch.setattr(
        draw_dt_cone_gear.hidden_sketches, "curate_view_dimensions", fake_curate
    )

    draw_dt_cone_gear.build(adapter)

    printed = {
        name: sheet.notes[0].GetText().replace("\r\n", "\n")
        for name, sheet in drawing.sheets.items()
    }
    assert printed == {
        f"T{teeth:03d}": f"MATERIAL\n{dt_cone_gear_spec.material_title(teeth)}"
        for teeth in dt_cone_gear_spec.CONFIGURATION_TEETH
    }
    for bronze_teeth in (12, 18, 24):
        assert printed[f"T{bronze_teeth:03d}"].endswith("C67500 manganese bronze")
    for brass_teeth in range(30, 126, 6):
        assert printed[f"T{brass_teeth:03d}"].endswith("C36000 free-machining brass")
    assert drawing.active == "T012"


@pytest.mark.parametrize("teeth", dt_cone_gear_spec.CONFIGURATION_TEETH)
def test_cone_gear_alloy_by_configuration(teeth: int) -> None:
    expected = (
        "C67500 manganese bronze" if teeth <= 24 else "C36000 free-machining brass"
    )
    assert dt_cone_gear_spec.material_specification(teeth) == expected
    assert dt_cone_gear_spec.material_title(teeth) == expected
    assert len(dt_cone_gear_spec.material_title(teeth)) <= _part_properties.TITLE_MATERIAL_MAX_CHARS


# --- Offline fleet audit: every drawing & registered part --------------------


@pytest.fixture
def no_git(monkeypatch) -> None:
    # part_properties / assembly_title_properties shell out to git for
    # Generator / COPYRIGHT_YEAR, which these checks never read.
    monkeypatch.setattr(_part_properties, "_git_sha", lambda: "test")
    monkeypatch.setattr(_part_properties, "_git_commit_year", lambda: "2026")
    monkeypatch.setattr(_assembly, "_git_sha", lambda: "test")
    monkeypatch.setattr(_assembly, "_git_commit_year", lambda: "2026")


def _expected_title_materials(drawing) -> list[str]:
    if drawing.source_kind == "assembly":
        stem = drawing.part.replace("_", "-")
        return [str(_assembly.assembly_title_properties(stem).get(_TITLE_PROP, ""))]
    if drawing.part == "dt_cone_gear":
        return [
            dt_cone_gear_spec.material_title(teeth)
            for teeth in dt_cone_gear_spec.CONFIGURATION_TEETH
        ]
    stem = drawing.part.replace("_", "-")
    return [str(_part_properties.part_properties(stem).get(_TITLE_PROP, ""))]


def _assert_title_material_budget(value: str, *, context: str) -> None:
    assert value.strip(), f"{context}: blank {_TITLE_PROP}: {value!r}"
    limit = (
        _part_properties.TITLE_MATERIAL_UPPER_MAX_CHARS
        if value == value.upper()
        else _part_properties.TITLE_MATERIAL_MAX_CHARS
    )
    assert len(value) <= limit, (
        f"{context}: {_TITLE_PROP} {value!r} is {len(value)} chars > {limit}"
    )


def test_uppercase_material_title_budget_guards_30_chars() -> None:
    assert _part_properties.TITLE_MATERIAL_UPPER_MAX_CHARS == 30
    _assert_title_material_budget("LOW-CARBON STEEL, E.G. 1018 CF", context="ok-30")
    with pytest.raises(AssertionError, match="> 30"):
        _assert_title_material_budget(
            "LOW-CARBON STEEL OR GRAY IRON X", context="too-wide-upper"
        )


@pytest.mark.parametrize("drawing", DRAWINGS, ids=lambda drawing: drawing.name)
def test_every_drawing_resolves_a_short_nonblank_material_title(drawing, no_git) -> None:
    """Every registered drawing resolves a non-blank Material Title within the
    single-row MATERIAL wrap budget (<= 38 mixed-case, <= 30 all-caps)."""
    expected = _expected_title_materials(drawing)
    assert expected, f"{drawing.name}: no {_TITLE_PROP} source"
    for value in expected:
        _assert_title_material_budget(value, context=drawing.name)


def test_every_registered_part_with_material_spec_fits_title_budget(no_git) -> None:
    parts = _config.parts()
    assert len(parts) >= 150
    for stem, row in sorted(parts.items()):
        if not row.get("material_specification"):
            continue
        props = _part_properties.part_properties(stem)
        assert props["Material Specification"] == str(row["material_specification"])
        _assert_title_material_budget(props[_TITLE_PROP], context=stem)


def test_key_parts_preserve_full_spec_and_emit_short_material_title(no_git) -> None:
    expected = {
        "dt-cone-tip-gear": "C67500 manganese bronze",
        "sm-knife-mount": "AISI 4140/4142 HT, pre-hardened",
        "dt-pinion-spring": "C26000 H02 brass, .032 in, ASTM B36",
        "dt-alignment-pinion": "C36000 free-machining brass",
        "sm-summing-lever": "Gray iron A48-40C; 4140 HT inserts",
    }
    for stem, want_title in expected.items():
        row = _config.parts(stem)
        props = _part_properties.part_properties(stem)
        assert props[_TITLE_PROP] == want_title
        assert props["Material Specification"] == str(row["material_specification"])
        assert len(want_title) <= _part_properties.TITLE_MATERIAL_MAX_CHARS


def test_no_drawing_recipe_links_generic_material() -> None:
    """finalize_drawing owns the MATERIAL retarget; no drawing recipe or sheet
    builder may reference generic $PRPSHEET:"Material" or property_link("Material")."""
    offenders: list[str] = []
    targets = sorted(
        {
            *SCRIPTS.glob("draw_*.py"),
            *SCRIPTS.glob("_purchased_*.py"),
            *SCRIPTS.glob("_supplier_spring_drawing.py"),
            *SCRIPTS.glob("_assembly_drawing.py"),
        }
    )
    assert targets
    for path in targets:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            generic_call = (
                isinstance(node, ast.Call)
                and getattr(node.func, "id", "") == "property_link"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and node.args[0].value == "Material"
            )
            generic_literal = (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and 'PRPSHEET:"Material"' in node.value
            )
            if generic_call or generic_literal:
                offenders.append(path.name)
                break
    assert offenders == []
