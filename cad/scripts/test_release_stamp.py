"""Offline contracts for release-time stamping (``package_native.py``).

Ordinary builds write the constant ``Revision`` ``DEV`` and drawing ``BUILD_ID``
``DEV``/``DEV-dirty``; the release number enters a document only when
``package:stamp:*`` (or ``package_native.stamp_release``) stamps the Pack-and-Go
copies.  These tests drive stamping through a fake SolidWorks session whose
"disk" is a property store keyed by path, covering:

- per-tree stamping order (drawings with in-memory model Revision and
  TOP_ASSEMBLY drawing last -> parts -> assemblies bottom-up), containment,
  library residents, missing source model, rebuild failure, save errors,
  zero disk-model mutation during the drawing pass, and disk-rewrite
  verification;
- comtypes marshalling pins (SAFEARRAY of IDispatch, OpenDoc6 and Save3 return
  order);
- PDF export seat preferences (annotation ink black, shaded raster DPI 300 -> 96
  including on export failure);
- offline release print checks: REV/BUILD text verification per page, sheet
  orientation matching, and ``_drawing_diff.compare_drawings`` drift detection;
- per-tree split stages (``package_pack`` -> ``package_stamp_tree`` ->
  ``assemble_native_package``) with per-file readback verification and
  ``cut_release.load_native_package`` tag refusal.
"""

from __future__ import annotations

import ctypes
import json
import sys
import zipfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

import cut_release
import package_native
from _drawing_types import DrawingLayout


class _PropertyManager:
    def __init__(self, document: "_Document") -> None:
        self._document = document

    def Add3(self, name: str, _kind: int, value: str, _option: int) -> int:
        self._document.props[name] = value
        return 0


class _Dimension:
    def __init__(self, full_name: str) -> None:
        self.FullName = full_name


class _DisplayDimension:
    def __init__(
        self,
        full_name: str,
        *,
        text: dict[int, str] | None = None,
        show_parenthesis: bool = False,
    ) -> None:
        self._dim = _Dimension(full_name)
        self.text = dict(text or {})
        self.ShowParenthesis = show_parenthesis
        self._next: "_DisplayDimension | None" = None

    def GetDimension2(self, _index: int) -> _Dimension:
        return self._dim

    def GetText(self, which: int) -> str:
        return self.text.get(which, "")

    def GetNext5(self) -> "_DisplayDimension | None":
        return self._next


class _View:
    def __init__(
        self,
        name: str,
        *,
        orientation: str = "*Front",
        display_mode: int = 1,
        shaded_edges: bool = False,
        faceted: bool = False,
        cthread_hq: bool = True,
        cropped: bool = False,
        dimensions: Sequence[_DisplayDimension] = (),
        on_update: Any = None,
    ) -> None:
        self._name = name
        self._orientation = orientation
        self.display_mode = display_mode
        self.shaded_edges = shaded_edges
        self.faceted = faceted
        self.cthread_hq = cthread_hq
        self.cropped = cropped
        self.drop_cthread_on_mode_change = False
        self.refuse_hlr = False
        self.display_mode_calls: list[tuple[bool, int, bool, bool, bool]] = []
        self._dims = list(dimensions)
        for first, second in zip(self._dims, self._dims[1:]):
            first._next = second
        if self._dims:
            self._dims[-1]._next = None
        self._next: "_View | None" = None
        self._on_update = on_update

    def GetName2(self) -> str:
        return self._name

    def GetOrientationName(self) -> str:
        return self._orientation

    def GetDisplayMode2(self) -> int:
        return self.display_mode

    def GetDisplayEdgesInShadedMode(self) -> bool:
        return self.shaded_edges

    def GetFacettedHlrDisplay(self) -> bool:
        return self.faceted

    def GetCThreadQuality(self) -> bool:
        return self.cthread_hq

    def IsCropped(self) -> bool:
        return self.cropped

    def SetDisplayMode4(
        self,
        use_parent: bool,
        mode: int,
        faceted: bool,
        edges: bool,
        cthread_hq: bool,
    ) -> bool:
        self.display_mode_calls.append((use_parent, mode, faceted, edges, cthread_hq))
        if mode == package_native._SW_DISPLAY_HLR and self.refuse_hlr:
            return False
        self.display_mode = mode
        self.faceted = faceted
        self.shaded_edges = edges
        self.cthread_hq = False if self.drop_cthread_on_mode_change else cthread_hq
        return True

    def UpdateViewDisplayGeometry(self) -> None:
        if self._on_update is not None:
            self._on_update(self._name)

    def GetFirstDisplayDimension5(self) -> _DisplayDimension | None:
        return self._dims[0] if self._dims else None

    def IGetNextView(self) -> "_View | None":
        return self._next


class _Extension:
    def __init__(self, document: "_Document") -> None:
        self._document = document

    def CustomPropertyManager(self, _configuration: str) -> _PropertyManager:
        return _PropertyManager(self._document)

    def SaveAs3(
        self,
        name: str,
        _version: int,
        options: int,
        _export_data: Any,
        _adv_options: Any,
        _errors: int = 0,
        _warnings: int = 0,
    ) -> Any:
        doc = self._document
        assert doc.rebuilt, "a print must be exported after the REV cell refresh"
        assert doc.selection_cleared, "export_pdf must clear selection before SaveAs3"
        assert options == package_native.SW_SAVE_SILENT, (
            f"export_pdf must pass SW_SAVE_SILENT (1), got {options!r}"
        )
        doc.session.export_dpi_seen.append(
            doc.session.prefs[package_native._PREF_PDF_SHADED_DRAFT_DPI]
        )
        doc.session.export_options_seen.append(options)
        if doc.session.fail_export:
            raise RuntimeError("simulated SaveAs3 failure")
        if doc.session.pdf_writer is not None:
            doc.session.pdf_writer(doc.path, Path(name))
        else:
            Path(name).write_bytes(b"%PDF fake print")
        doc.session.exports.append((doc.path, Path(name)))
        return doc.session.export_result


class _Document:
    def __init__(self, session: "_Session", path: Path) -> None:
        self.session = session
        self.path = path
        self.props = dict(session.disk.get(path, {}))
        self.Extension = _Extension(self)
        self.rebuilt = False
        self.selection_cleared = False
        self._sheets: dict[str, list[_View]] = session.drawing_sheets.get(
            path,
            {
                "Sheet1": [
                    _View(
                        "Drawing View1",
                        orientation="*Front",
                        on_update=lambda v: session.flushed_views.append((path, "Sheet1", v)),
                    )
                ]
            },
        )
        self._active_sheet = next(iter(self._sheets))

    def GetPathName(self) -> str:
        return str(self.path)

    def GetTitle(self) -> str:
        return self.path.name

    def GetCustomInfoValue(self, _configuration: str, name: str) -> str:
        return self.props.get(name, "")

    def GetNext(self):
        resident = self.session.resident
        at = next(i for i, doc in enumerate(resident) if doc is self)
        return resident[at + 1] if at + 1 < len(resident) else None

    def GetSheetNames(self) -> tuple[str, ...]:
        return tuple(self._sheets)

    def ActivateSheet(self, name: str) -> bool:
        if name not in self._sheets:
            return False
        self._active_sheet = name
        self.session.activated_sheets.append((self.path, name))
        return True

    def IGetFirstView(self) -> _View:
        views = self._sheets[self._active_sheet]
        sheet_view = _View(self._active_sheet)
        chain = [sheet_view, *views]
        for first, second in zip(chain, chain[1:]):
            first._next = second
        chain[-1]._next = None
        return sheet_view

    def ClearSelection2(self, _all: bool) -> None:
        self.selection_cleared = True

    def Save3(self, _options: int) -> list:
        """comtypes' shape: the [in, out] Errors and Warnings, then the result."""
        if self.path in self.session.refuse_save:
            return [0, 0, True]  # reports success, leaves the file as it was
        if self.path not in self.session.drop_disk_props_on_save:
            self.session.disk[self.path] = dict(self.props)
        with self.path.open("ab") as handle:
            handle.write(b"+saved")
        for child in self.session.rewrite_children_on_save.get(self.path, ()):
            with child.open("ab") as handle:
                handle.write(b"+child-rewritten")
        if self.path in self.session.fail_save:
            return [0x4, 0, False]  # touched the file, then failed
        self.session.saves.append(self.path)
        return [0, 0, True]

    def EditRebuild3(self) -> bool:
        self.rebuilt = self.path not in self.session.refuse_rebuild
        hook = self.session.on_rebuild.get(self.path)
        if self.rebuilt and hook is not None:
            hook(self)
        return self.rebuilt


class _Session:
    """A SolidWorks session: opening a document loads its references too."""

    def __init__(self, references: dict[Path, list[Path]]) -> None:
        self.references = references
        self.disk: dict[Path, dict[str, str]] = {}
        self.resident: list[_Document] = []
        self.saves: list[Path] = []
        self.exports: list[tuple[Path, Path]] = []
        self.opened: list[Path] = []
        self.refuse_save: set[Path] = set()
        self.fail_save: set[Path] = set()
        self.drop_disk_props_on_save: set[Path] = set()
        self.refuse_rebuild: set[Path] = set()
        self.rewrite_children_on_save: dict[Path, list[Path]] = {}
        self.fail_export = False
        self.export_result: Any = [0, 0, True]
        self.pdf_writer = None
        self.drawing_sheets: dict[Path, dict[str, list[_View]]] = {}
        self.flushed_views: list[tuple[Path, str, str]] = []
        self.activated_sheets: list[tuple[Path, str]] = []
        self.on_rebuild: dict[Path, Any] = {}
        # (swFileLoadError_e, swFileLoadWarning_e) an open reports, by path.
        self.load_codes: dict[Path, tuple[int, int]] = {}
        self.prefs: dict[int, int] = {
            package_native._PREF_COLOR_NON_IMPORTED_ANNOTATION: 128,
            package_native._PREF_COLOR_IMPORTED_DRIVEN_ANNOTATION: 128,
            package_native._PREF_PDF_SHADED_DRAFT_DPI: package_native._PDF_SHADED_DRAFT_DPI_BASELINE,
        }
        self.export_dpi_seen: list[int] = []
        self.export_options_seen: list[int] = []

    @property
    def IActiveDoc2(self):
        return self.resident[0] if self.resident else None

    def OpenDoc6(self, name, _kind, _options, _config, _errors, _warnings):
        """comtypes' shape: the [in, out] Errors and Warnings, then the document."""
        path = Path(name).resolve()
        self.opened.append(path)
        self.resident = [_Document(self, path)] + [
            _Document(self, ref) for ref in self.references.get(path, [])
        ]
        errors, warnings = self.load_codes.get(path, (0, 0))
        return [errors, warnings, self.resident[0]]

    def GetFirstDocument(self):
        return self.resident[0] if self.resident else None

    def GetDocuments(self):
        # What comtypes does with this SAFEARRAY of IDispatch on a real seat.
        raise KeyError(9)

    def CloseDoc(self, _title: str) -> None:
        self.resident = []

    def CloseAllDocuments(self, _include_unsaved: bool) -> bool:
        self.resident = []
        return True

    def GetUserPreferenceIntegerValue(self, pref: int) -> int:
        return self.prefs.get(pref, 0)

    def SetUserPreferenceIntegerValue(self, pref: int, value: int) -> bool:
        self.prefs[pref] = value
        return True


class _NullPointer:
    """A NULL comtypes interface pointer: falsy, and unusable if dereferenced."""

    def __bool__(self) -> bool:
        return False

    def __getattr__(self, name: str):
        raise ValueError("NULL COM pointer access")


def test_resident_documents_walks_first_and_next_not_the_document_array(tmp_path):
    drawing, part = (tmp_path / "a.SLDDRW").resolve(), (tmp_path / "b.SLDPRT").resolve()
    session = _Session({drawing: [part]})
    session.OpenDoc6(str(drawing), 3, 1, "", 0, 0)
    last = session.resident[-1]
    last.GetNext = lambda: _NullPointer()

    residents = package_native.resident_documents(session)

    assert [path for path, _doc in residents] == [drawing, part]


def test_resident_documents_refuses_a_walk_that_never_ends(tmp_path, monkeypatch):
    monkeypatch.setattr(package_native, "_MAX_RESIDENTS", 3)
    session = _Session({})
    session.OpenDoc6(str((tmp_path / "a.SLDPRT").resolve()), 1, 1, "", 0, 0)
    looping = session.resident[0]
    looping.GetNext = lambda: looping

    with pytest.raises(RuntimeError, match="GetNext never ended"):
        package_native.resident_documents(session)


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 only: oleaut32 SAFEARRAYs")
def test_comtypes_cannot_unpack_a_safearray_of_idispatch():
    from comtypes.automation import VARIANT, VT_ARRAY, VT_BSTR, VT_DISPATCH

    create = ctypes.windll.oleaut32.SafeArrayCreateVector
    create.restype = ctypes.c_void_p
    create.argtypes = [ctypes.c_ushort, ctypes.c_long, ctypes.c_ulong]

    def array_of(vt: int) -> VARIANT:
        variant = VARIANT()
        variant.vt = VT_ARRAY | vt
        variant._.c_void_p = create(vt, 0, 2)
        return variant

    assert array_of(VT_BSTR).value == (None, None)
    with pytest.raises(KeyError) as err:
        array_of(VT_DISPATCH).value
    assert err.value.args == (VT_DISPATCH,)


def _solidworks_typelib():
    """The generated SolidWorks typelib module, or a skip where it is not installed."""
    if sys.platform != "win32":
        pytest.skip("Win32 only: the SolidWorks typelib")
    import comtypes.client

    try:
        return comtypes.client.GetModule(package_native.sldworks_type_library())
    except (OSError, RuntimeError) as error:
        pytest.skip(f"SolidWorks typelib unavailable: {error}")


def test_comtypes_returns_opendoc6_errors_and_warnings_before_the_document():
    from comtypes import COMObject

    typelib = _solidworks_typelib()

    class _Seat(COMObject):
        _com_interfaces_ = [typelib.ISldWorks]

        def OpenDoc6(self, this, _name, _kind, _options, _config, errors, warnings, _doc):
            del this
            errors[0] = 0x2
            warnings[0] = 0x100000
            return 0

    seat = _Seat().QueryInterface(typelib.ISldWorks)

    errors, warnings, document = seat.OpenDoc6("x.SLDASM", 2, 1, "", 0, 0)

    assert (errors, warnings, bool(document)) == (0x2, 0x100000, False)


def test_comtypes_returns_save3_errors_and_warnings_before_the_result():
    from comtypes import COMObject

    typelib = _solidworks_typelib()

    class _Model(COMObject):
        _com_interfaces_ = [typelib.IModelDoc2]

        def Save3(self, this, _options, errors, warnings, result):
            del this
            errors[0] = 0x4
            warnings[0] = 0x1
            result[0] = False
            return 0

    model = _Model().QueryInterface(typelib.IModelDoc2)

    assert model.Save3(package_native.SW_SAVE_SILENT) == [0x4, 0x1, False]


def test_comtypes_returns_extension_saveas3_errors_and_warnings_before_the_result():
    from comtypes import COMObject

    typelib = _solidworks_typelib()

    class _Ext(COMObject):
        _com_interfaces_ = [typelib.IModelDocExtension]

        def SaveAs3(
            self,
            this,
            _name,
            _version,
            _options,
            _export_data,
            _adv_options,
            errors,
            warnings,
            result,
        ):
            del this
            errors[0] = 0x2
            warnings[0] = 0x8
            result[0] = True
            return 0

    ext = _Ext().QueryInterface(typelib.IModelDocExtension)

    assert ext.SaveAs3("out.pdf", 0, package_native.SW_SAVE_SILENT, None, None, 0, 0) == [
        0x2,
        0x8,
        True,
    ]


def _opened(tmp_path: Path, errors: int, warnings: int) -> tuple[_Session, Path]:
    assembly = (tmp_path / "a.SLDASM").resolve()
    session = _Session({})
    session.load_codes[assembly] = (errors, warnings)
    return session, assembly


@pytest.mark.parametrize(
    ("warnings", "named"),
    [
        (0x100000, "MissingExternalReferences"),
        (0x40, "BasePartNotLoaded"),
        (0x400, "ViewMissingReferencedConfig"),
        (0x8000, "ComponentMissingReferencedConfig"),
    ],
)
def test_an_open_whose_references_did_not_resolve_fails(tmp_path, warnings, named):
    session, assembly = _opened(tmp_path, 0, warnings)

    with pytest.raises(RuntimeError, match=rf"references did not resolve \({named}"):
        package_native.open_silently(session, assembly, package_native.SW_DOC_ASSEMBLY)


def test_an_open_that_reports_a_load_error_fails(tmp_path):
    session, assembly = _opened(tmp_path, 0x2, 0)

    with pytest.raises(RuntimeError, match="swFileLoadError_e 0x2"):
        package_native.open_silently(session, assembly, package_native.SW_DOC_ASSEMBLY)


def test_an_open_with_other_warnings_only_warns_naming_the_references(tmp_path, capsys):
    session, assembly = _opened(tmp_path, 0, 0x21)  # IdMismatch | NeedsRegen
    session.references[assembly] = [(tmp_path / "b.SLDPRT").resolve()]

    package_native.open_silently(session, assembly, package_native.SW_DOC_ASSEMBLY)

    assert (
        "OpenDoc6 a.SLDASM: swFileLoadWarning_e 0x21 (IdMismatch, NeedsRegen); "
        "resident references: b.SLDPRT"
    ) in capsys.readouterr().err


def _tree(root: Path, names: list[str]) -> list[Path]:
    root.mkdir(parents=True, exist_ok=True)
    paths = []
    for name in names:
        path = (root / name).resolve()
        path.write_bytes(b"packaged copy")
        paths.append(path)
    return paths


@pytest.fixture
def packaged(tmp_path: Path, monkeypatch):
    """A prepared tree: both subtrees carry a part and a drawing of it;
    solidworks/ also has the top assembly."""
    out = tmp_path / "native"
    native_part, top, native_drawing = _tree(
        out / package_native.NATIVE_SUBDIR,
        ["pd-platen-guide.SLDPRT", "ha-harmonic-analyzer.SLDASM", "pd-platen-guide.SLDDRW"],
    )
    portable_part, portable_drawing = _tree(
        out / package_native.DRAWING_SUBDIR,
        ["pd-platen-guide.SLDPRT", "pd-platen-guide.SLDDRW"],
    )
    (out / package_native.PDF_SUBDIR).mkdir()
    build = tmp_path / "cad" / "out"
    monkeypatch.setattr(
        package_native,
        "DRAWING_OUTPUTS",
        {
            "pd_platen_guide": {
                "slddrw": build / "slddrw" / "pd-platen-guide.SLDDRW",
                "pdf": build / "pdf" / "pd-platen-guide.pdf",
                "png": build / "png" / "pd-platen-guide_drawing.png",
            }
        },
    )
    monkeypatch.setattr(
        package_native, "DRAWING_SOURCES", {"pd_platen_guide": "pd-platen-guide.SLDPRT"}
    )
    references = {
        top: [native_part],
        native_drawing: [native_part],
        portable_drawing: [portable_part],
    }
    session = _Session(references)
    return (
        out,
        session,
        {
            "native_part": native_part,
            "top": top,
            "native_drawing": native_drawing,
            "portable_part": portable_part,
            "portable_drawing": portable_drawing,
            "build": build,
        },
    )


def test_stamp_release_stamps_both_trees_records_readbacks_and_exports_prints(packaged):
    out, session, docs = packaged

    stamped = package_native.stamp_release(session, out, "v57")

    for model in ("native_part", "top", "portable_part"):
        assert session.disk[docs[model]]["Revision"] == "v57", model
    for drawing in ("native_drawing", "portable_drawing"):
        assert session.disk[docs[drawing]]["BUILD_ID"] == "v57", drawing
    # Drawings are stamped BEFORE models (with in-memory model Revision) so each
    # drawing opens against its build-time model save-IDs; models then stamp
    # parts-before-assemblies on disk.
    native_order = [path for path in session.saves if path.parent == docs["top"].parent]
    assert native_order == [docs["native_drawing"], docs["native_part"], docs["top"]]
    # Only the portable copy is printed, into <out>/pdf under the build's name.
    assert session.exports == [
        (docs["portable_drawing"], (out / "pdf" / "pd-platen-guide.pdf"))
    ]
    assert stamped["pdfs"] == {"pd_platen_guide": out / "pdf" / "pd-platen-guide.pdf"}
    assert stamped["trees"]["solidworks"]["models"] == 2
    assert stamped["trees"]["solidworks"]["drawings"] == 1
    assert stamped["trees"]["solidworks"]["files"]["pd-platen-guide.SLDPRT"]["value"] == "v57"
    assert stamped["trees"]["solidworks"]["files"]["pd-platen-guide.SLDDRW"]["property"] == "BUILD_ID"
    assert stamped["trees"]["slddrw"]["models"] == 1
    assert stamped["trees"]["slddrw"]["drawings"] == 1
    assert stamped["external_residents"] == []
    assert session.resident == []
    # PDF export raised shaded DPI to 300 during export, restored 96, and pinned ink black.
    assert session.export_dpi_seen == [300]
    assert session.prefs[package_native._PREF_PDF_SHADED_DRAFT_DPI] == 96
    assert session.prefs[package_native._PREF_COLOR_NON_IMPORTED_ANNOTATION] == 0
    assert session.prefs[package_native._PREF_COLOR_IMPORTED_DRIVEN_ANNOTATION] == 0


def test_export_pdf_restores_shaded_dpi_on_failure(packaged):
    out, session, docs = packaged
    session.fail_export = True
    doc = _Document(session, docs["portable_drawing"])
    doc.rebuilt = True

    with pytest.raises(RuntimeError, match="simulated SaveAs3 failure"):
        package_native.export_pdf(session, doc, out / "pdf" / "fail.pdf")

    assert session.export_dpi_seen == [300]
    assert session.prefs[package_native._PREF_PDF_SHADED_DRAFT_DPI] == 96


def test_stamp_release_fails_on_a_reference_resolved_outside_the_package(packaged):
    out, session, docs = packaged
    original = docs["build"] / "sldprt" / "pd-platen-guide.SLDPRT"
    session.references[docs["portable_drawing"]] = [original.resolve()]

    with pytest.raises(RuntimeError, match="outside the package"):
        package_native.stamp_release(session, out, "v57")


def test_stamp_release_fails_on_a_sibling_source_root_copy(packaged, tmp_path):
    out, session, docs = packaged
    sibling = (tmp_path / "other-root" / "pd-platen-guide.SLDPRT").resolve()
    session.references[docs["top"]] = [sibling]

    with pytest.raises(RuntimeError, match="1 reference"):
        package_native.stamp_release(session, out, "v57")


def test_stamp_release_records_library_residents(packaged, tmp_path):
    out, session, docs = packaged
    library = (tmp_path / "SOLIDWORKS Data" / "binding head screw_ai.sldprt").resolve()
    session.references[docs["native_drawing"]].append(library)

    stamped = package_native.stamp_release(session, out, "v57")

    assert stamped["external_residents"] == ["binding head screw_ai.sldprt"]


def test_stamp_release_fails_when_a_drawing_opens_without_its_model(packaged):
    out, session, docs = packaged
    session.references[docs["native_drawing"]] = []

    with pytest.raises(RuntimeError, match="opened without its model pd-platen-guide"):
        package_native.stamp_release(session, out, "v57")


def test_stamp_release_fails_when_a_drawing_rebuild_fails(packaged):
    out, session, docs = packaged
    session.refuse_rebuild.add(docs["native_drawing"])

    with pytest.raises(RuntimeError, match="EditRebuild3 failed on solidworks/pd-platen-guide"):
        package_native.stamp_release(session, out, "v57")
    assert docs["native_drawing"] not in session.saves


def test_stamp_release_fails_when_a_save_reports_failure_after_touching_the_file(packaged):
    out, session, docs = packaged
    session.fail_save.add(docs["native_part"])

    with pytest.raises(RuntimeError, match="Save3 failed on pd-platen-guide.SLDPRT: swFileSaveError_e 0x4"):
        package_native.stamp_release(session, out, "v57")


def test_stamp_release_fails_when_a_save_does_not_reach_disk(packaged):
    out, session, docs = packaged
    session.refuse_save.add(docs["portable_part"])

    with pytest.raises(RuntimeError, match="did not rewrite pd-platen-guide.SLDPRT"):
        package_native.stamp_release(session, out, "v57")


def test_drawing_refuses_a_model_that_kept_its_build_revision(packaged, monkeypatch):
    _out, session, docs = packaged
    tree = docs["native_part"].parent
    session.disk[docs["native_part"]] = {"Revision": "DEV"}
    # Simulate an in-memory stamp being bypassed/reverted so _stale_revisions catches it.
    monkeypatch.setattr(
        package_native, "_stamp_resident_models_in_memory", lambda _sw, _tree, _rev: []
    )

    with pytest.raises(RuntimeError, match="without Revision v57"):
        package_native.stamp_drawings(session, tree, "v57", None)


def test_stamp_drawings_refuses_disk_model_mutation_during_drawing_pass(
    packaged,
):
    _out, session, docs = packaged
    tree = docs["native_part"].parent
    session.rewrite_children_on_save[docs["native_drawing"]] = [docs["native_part"]]

    with pytest.raises(
        RuntimeError,
        match=r"saving solidworks/pd-platen-guide\.SLDDRW mutated packaged model\(s\) on disk",
    ):
        package_native.stamp_drawings(session, tree, "v57", None)


def test_stamp_drawings_primes_tree_search_path_before_opening_first_drawing(
    tmp_path: Path, monkeypatch
):
    """Codjiflo P1 94a48e80: stamp_drawings opens and closes one model from the
    tree (without saving) BEFORE the first .SLDDRW so SolidWorks's 'last opened
    from' search path points at this tree rather than a prior tree."""
    monkeypatch.setattr(package_native, "DRAWING_OUTPUTS", {})
    monkeypatch.setattr(package_native, "DRAWING_SOURCES", {})

    # 1. Tree with parts: primes with the first .SLDPRT without touching disk.
    tree_with_parts = tmp_path / "slddrw"
    part, drw = _tree(tree_with_parts, ["aa-part.SLDPRT", "aa-part.SLDDRW"])
    session = _Session({drw: [part]})
    package_native.stamp_drawings(session, tree_with_parts, "v57", pdf_dir=None)
    assert session.opened == [part, drw]
    assert session.saves == [drw]
    assert session.disk.get(part) is None

    # 2. Assembly-only tree: falls back to the lowest-order .SLDASM (not TOP_ASSEMBLY).
    tree_asm_only = tmp_path / "asm-only"
    top, leaf_asm, asm_drw = _tree(
        tree_asm_only,
        [
            "ha-harmonic-analyzer.SLDASM",
            "dt-drive-train.SLDASM",
            "dt-drive-train-assembly.SLDDRW",
        ],
    )
    asm_session = _Session({asm_drw: [leaf_asm], top: [leaf_asm]})
    package_native.stamp_drawings(asm_session, tree_asm_only, "v57", pdf_dir=None)
    assert asm_session.opened == [leaf_asm, asm_drw]
    assert asm_session.saves == [asm_drw]
    assert asm_session.disk.get(leaf_asm) is None


def test_stamp_models_reopens_from_disk_and_catches_unpersisted_revision(
    tmp_path: Path,
):
    """Codjiflo P2 21b4b78a: stamp_models reopens stamped models from disk in a
    clean session and fails if Revision did not survive the disk round-trip."""
    tree = tmp_path / "solidworks"
    part, top = _tree(tree, ["pd-platen-guide.SLDPRT", "ha-harmonic-analyzer.SLDASM"])
    session = _Session({top: [part]})
    session.disk[part] = {"Revision": "DEV"}
    session.disk[top] = {"Revision": "DEV"}
    session.drop_disk_props_on_save.add(part)

    with pytest.raises(
        RuntimeError,
        match=r"solidworks/pd-platen-guide\.SLDPRT did not persist Revision v57 on disk round-trip: pd-platen-guide\.SLDPRT='DEV'",
    ):
        package_native.stamp_models(session, tree, "v57")
    assert session.resident == []

    # Same check when the part persists cleanly but the top assembly does not.
    session2 = _Session({top: [part]})
    session2.disk[part] = {"Revision": "DEV"}
    session2.disk[top] = {"Revision": "DEV"}
    session2.drop_disk_props_on_save.add(top)
    with pytest.raises(
        RuntimeError,
        match=r"solidworks/ha-harmonic-analyzer\.SLDASM did not persist Revision v57 on disk round-trip: ha-harmonic-analyzer\.SLDASM='DEV'",
    ):
        package_native.stamp_models(session2, tree, "v57")
    assert session2.resident == []


def test_stale_revisions_resolves_relative_tree_path(tmp_path: Path, monkeypatch):
    """Codjiflo P2 21b4b78a: _stale_revisions resolves relative tree paths."""
    tree = tmp_path / "solidworks"
    (part,) = _tree(tree, ["pd-platen-guide.SLDPRT"])
    session = _Session({})
    session.disk[part] = {"Revision": "DEV"}
    session.OpenDoc6(str(part), package_native.SW_DOC_PART, 1, "", 0, 0)
    monkeypatch.chdir(tmp_path)

    assert package_native._stale_revisions(session, Path("solidworks"), "v57") == [
        "pd-platen-guide.SLDPRT='DEV'"
    ]


def test_stamp_drawings_detects_disk_model_mutation_case_insensitively(
    tmp_path: Path, monkeypatch
):
    """Codjiflo P3 1f3212c2: model_hashes_before lookups case-fold filenames."""
    tree = tmp_path / "slddrw"
    part, drw = _tree(tree, ["Pd-Platen-Guide.SLDPRT", "pd-platen-guide.SLDDRW"])
    monkeypatch.setattr(package_native, "DRAWING_OUTPUTS", {})
    monkeypatch.setattr(package_native, "DRAWING_SOURCES", {})

    # Resident path reports different casing than Path.iterdir() recorded.
    resident_alias = tree / "pd-platen-guide.sldprt"
    session = _Session({drw: [resident_alias]})
    session.rewrite_children_on_save[drw] = [part]

    with pytest.raises(RuntimeError, match=r"mutated packaged model\(s\) on disk"):
        package_native.stamp_drawings(session, tree, "v57", pdf_dir=None)


def test_stamp_drawings_orders_top_assembly_drawing_last(tmp_path: Path, monkeypatch):
    tree = tmp_path / "solidworks"
    part, ha_drw, mg_drw, zz_drw = _tree(
        tree,
        [
            "pd-platen-guide.SLDPRT",
            "ha-harmonic-analyzer-assembly.SLDDRW",
            "mg-magnifier-assembly.SLDDRW",
            "zz-last.SLDDRW",
        ],
    )
    monkeypatch.setattr(package_native, "DRAWING_OUTPUTS", {})
    monkeypatch.setattr(package_native, "DRAWING_SOURCES", {})
    session = _Session({ha_drw: [part], mg_drw: [part], zz_drw: [part]})

    package_native.stamp_drawings(session, tree, "v57", pdf_dir=None)

    assert [path.name for path in session.saves] == [
        "mg-magnifier-assembly.SLDDRW",
        "zz-last.SLDDRW",
        "ha-harmonic-analyzer-assembly.SLDDRW",
    ]
    # Disk model stays unstamped during stamp_drawings (Revision applied in memory only).
    assert session.disk.get(part) is None


def _text_cmd(text: str, x: float, y: float, size: float = 10) -> str:
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return f"0 g BT /F1 {size} Tf {x} {y} Td ({escaped}) Tj ET\n"


def _title_block_stream(revision: str, build_id: str, extra: str = "") -> str:
    """Title-block geometry matching the ASME B landscape template."""
    return (
        "0 g 200 400 80 40 re f\n"
        + _text_cmd("REV", 1080 - 3 * 8 * 0.6 / 2, 90, 8)
        + _text_cmd(revision, 1080 - len(revision) * 16 * 0.6 / 2, 70, 16)
        + _text_cmd(f"BUILD {build_id}", 650, 17, 7)
        + extra
    )


def _pdf_streams(
    path: Path,
    streams: list[str],
    *,
    size: tuple[float, float] = (1224, 792),
    title: str | None = None,
) -> Path:
    writer = PdfWriter()
    font = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Courier"),
            }
        )
    )
    for content in streams:
        page = writer.add_blank_page(width=size[0], height=size[1])
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        stream = DecodedStreamObject()
        stream.set_data(content.encode("ascii"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    if title is not None:
        writer.add_metadata({"/Title": title})
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        writer.write(handle)
    return path


def _pdf(path: Path, texts: list[str], *, size=(1224, 792)) -> Path:
    return _pdf_streams(path, [_text_cmd(t, 72, 72, 12) for t in texts], size=size)


def test_release_print_gate_reads_every_page(tmp_path: Path):
    good = _pdf(tmp_path / "good.pdf", ["REV v57 BUILD v57", "REV v57 BUILD v57"])
    package_native.assert_pdf_revision(good, "v57", pages=2)

    stale = _pdf(tmp_path / "stale.pdf", ["REV v57 BUILD v57", "REV DEV BUILD v57"])
    with pytest.raises(RuntimeError, match="page 2 still says DEV"):
        package_native.assert_pdf_revision(stale, "v57", pages=2)

    missing = _pdf(tmp_path / "missing.pdf", ["REV v56 BUILD v56"])
    with pytest.raises(RuntimeError, match="page 1 BUILD cell does not name v57"):
        package_native.assert_pdf_revision(missing, "v57", pages=1)

    # v570 is not v57: the match is a whole token.
    longer = _pdf(tmp_path / "longer.pdf", ["REV v570 BUILD v570"])
    with pytest.raises(RuntimeError, match="BUILD cell does not name v57"):
        package_native.assert_pdf_revision(longer, "v57", pages=1)

    # Each cell is checked on its own: a fresh BUILD cannot hide a stale/blank REV.
    stale_rev = _pdf(tmp_path / "stale-rev.pdf", ["REV v56 BUILD v57"])
    with pytest.raises(RuntimeError, match="page 1 REV cell does not name v57"):
        package_native.assert_pdf_revision(stale_rev, "v57", pages=1)
    blank_rev = _pdf(tmp_path / "blank-rev.pdf", ["REV BUILD v57"])
    with pytest.raises(RuntimeError, match="page 1 REV cell does not name v57"):
        package_native.assert_pdf_revision(blank_rev, "v57", pages=1)

    with pytest.raises(RuntimeError, match="has 1 pages, expected 2"):
        package_native.assert_pdf_revision(missing, "v56", pages=2)


def test_finish_release_prints_matches_mixed_orientation_build_pdf_layouts(
    tmp_path: Path, monkeypatch
):
    """Mixed-orientation drawings (e.g. ms_measuring_stick_assembly: landscape
    sheet 1, portrait sheet 2) must declare their allowed layouts in
    _drawing_registry.py; finish_release_print enforces DRAWING_LAYOUTS on both
    the build and release PDFs and rejects any per-page orientation flip."""
    assert package_native.DRAWING_LAYOUTS["ms_measuring_stick_assembly"] == (
        DrawingLayout.LANDSCAPE,
        DrawingLayout.PORTRAIT,
    )

    def _mixed_pdf(path: Path, rev: str, build_id: str, sizes: list[tuple[float, float]]) -> Path:
        writer = PdfWriter()
        font = writer._add_object(
            DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/Font"),
                    NameObject("/Subtype"): NameObject("/Type1"),
                    NameObject("/BaseFont"): NameObject("/Courier"),
                }
            )
        )
        for width, height in sizes:
            page = writer.add_blank_page(width=width, height=height)
            page[NameObject("/Resources")] = DictionaryObject(
                {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
            )
            stream = DecodedStreamObject()
            # Keep title block inside the page's lower-right 216 x 66 mm region.
            content = (
                "0 g 100 300 40 20 re f\n"
                + _text_cmd("REV", width - 144, 90, 8)
                + _text_cmd(rev, width - 144, 70, 16)
                + _text_cmd(f"BUILD {build_id}", width - 500, 17, 7)
            )
            stream.set_data(content.encode("ascii"))
            page[NameObject("/Contents")] = writer._add_object(stream)
        writer.add_metadata({"/Title": "Mixed Orientation Assembly"})
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as handle:
            writer.write(handle)
        return path

    build_pdf = _mixed_pdf(
        tmp_path / "cad" / "out" / "pdf" / "ms-mixed.pdf",
        "DEV",
        "DEV",
        [(1224, 792), (792, 1224)],
    )
    out = tmp_path / "native"
    release_pdf = _mixed_pdf(
        out / "pdf" / "ms-mixed.pdf",
        "v57",
        "v57",
        [(1224, 792), (792, 1224)],
    )
    monkeypatch.setattr(package_native, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(
        package_native,
        "DRAWING_OUTPUTS",
        {
            "ms_mixed": {
                "slddrw": tmp_path / "cad" / "out" / "slddrw" / "ms-mixed.SLDDRW",
                "pdf": build_pdf,
                "png": tmp_path / "cad" / "out" / "png" / "ms-mixed_drawing.png",
            }
        },
    )
    # An undeclared portrait sheet must be refused by DRAWING_LAYOUTS.
    monkeypatch.setattr(
        package_native,
        "DRAWING_LAYOUTS",
        {"ms_mixed": (DrawingLayout.LANDSCAPE,)},
    )
    with pytest.raises(RuntimeError, match="matches 0 of the allowed layouts"):
        package_native.finish_release_print(out, "v57", "ms_mixed", release_pdf)

    # Once the registry declares both orientations, matching sheets pass.
    monkeypatch.setattr(
        package_native,
        "DRAWING_LAYOUTS",
        {"ms_mixed": (DrawingLayout.LANDSCAPE, DrawingLayout.PORTRAIT)},
    )
    prints = package_native.finish_release_prints(out, "v57", {"ms_mixed": release_pdf})
    assert prints["ms_mixed"]["print_comparison"]["unchanged"] is True
    assert (out / "png" / "ms-mixed_drawing.png").stat().st_size > 0

    # A flipped orientation on page 2 must still be rejected even if the visual
    # diff helper is bypassed.
    flipped_pdf = _mixed_pdf(
        out / "pdf" / "ms-mixed-flipped.pdf",
        "v57",
        "v57",
        [(1224, 792), (1224, 792)],
    )
    monkeypatch.setattr(
        package_native,
        "verify_release_print_matches_build",
        lambda *_a, **_k: {"unchanged": True, "reason": None, "pages": []},
    )
    with pytest.raises(RuntimeError, match="page orientations .* != build PDF"):
        package_native.finish_release_print(out, "v57", "ms_mixed", flipped_pdf)


def test_release_print_pages_match_their_sheet_orientation(tmp_path: Path):
    landscape = _pdf(tmp_path / "landscape.pdf", ["REV v57"])
    portrait = _pdf(tmp_path / "portrait.pdf", ["REV v57"], size=(792, 1224))
    both = (DrawingLayout.LANDSCAPE, DrawingLayout.PORTRAIT)

    assert package_native.page_layouts(landscape, both) == (DrawingLayout.LANDSCAPE,)
    assert package_native.page_layouts(portrait, both) == (DrawingLayout.PORTRAIT,)
    with pytest.raises(RuntimeError, match="matches 0 of the allowed layouts"):
        package_native.page_layouts(portrait, (DrawingLayout.LANDSCAPE,))


def test_finish_release_prints_verifies_compare_drawings_and_renders(
    tmp_path: Path, monkeypatch
):
    """Offline gate: title from build print, REV/BUILD check, compare_drawings
    (masking DEV -> v57 only), and PNG render."""
    build_pdf = _pdf_streams(
        tmp_path / "cad" / "out" / "pdf" / "pd-platen-guide.pdf",
        [_title_block_stream("DEV", "DEV-dirty")],
        title="Platen Guide Manufacturing Drawing",
    )
    out = tmp_path / "native"
    release_pdf = _pdf_streams(
        out / "pdf" / "pd-platen-guide.pdf",
        [_title_block_stream("v57", "v57")],
    )
    monkeypatch.setattr(package_native, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(
        package_native,
        "DRAWING_OUTPUTS",
        {
            "pd_platen_guide": {
                "slddrw": tmp_path / "cad" / "out" / "slddrw" / "pd-platen-guide.SLDDRW",
                "pdf": build_pdf,
                "png": tmp_path / "cad" / "out" / "png" / "pd-platen-guide_drawing.png",
            }
        },
    )
    monkeypatch.setattr(
        package_native,
        "DRAWING_LAYOUTS",
        {"pd_platen_guide": (DrawingLayout.LANDSCAPE,)},
    )

    prints = package_native.finish_release_prints(
        out, "v57", {"pd_platen_guide": release_pdf}
    )

    assert prints["pd_platen_guide"]["pdf"] == "native/pdf/pd-platen-guide.pdf"
    assert prints["pd_platen_guide"]["png"] == "native/png/pd-platen-guide_drawing.png"
    assert prints["pd_platen_guide"]["print_comparison"]["unchanged"] is True
    assert PdfReader(release_pdf).metadata["/Title"] == (
        "Platen Guide Manufacturing Drawing"
    )
    assert (out / "png" / "pd-platen-guide_drawing.png").stat().st_size > 0


def test_finish_release_prints_fails_when_reexport_drifts_outside_build_rev(
    tmp_path: Path, monkeypatch
):
    """Re-export drift (e.g., a moved geometry line or edited dimension) must
    fail the compare_drawings gate even when REV and BUILD are stamped v57,
    include exact run/character deltas, and write forensic artefacts."""
    build_pdf = _pdf_streams(
        tmp_path / "cad" / "out" / "pdf" / "pd-platen-guide.pdf",
        [_title_block_stream("DEV", "DEV", extra=_text_cmd("12.50", 300, 500, 12))],
        title="Platen Guide Manufacturing Drawing",
    )
    out = tmp_path / "native"
    drifted_pdf = _pdf_streams(
        out / "pdf" / "pd-platen-guide.pdf",
        [_title_block_stream("v57", "v57", extra=_text_cmd("12.60", 300, 500, 12))],
    )
    failures_dir = tmp_path / "failures" / "package-stamp"
    monkeypatch.setattr(package_native, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(package_native, "FAILURES_DIR", failures_dir)
    monkeypatch.setattr(
        package_native,
        "DRAWING_OUTPUTS",
        {
            "pd_platen_guide": {
                "slddrw": tmp_path / "cad" / "out" / "slddrw" / "pd-platen-guide.SLDDRW",
                "pdf": build_pdf,
                "png": tmp_path / "cad" / "out" / "png" / "pd-platen-guide_drawing.png",
            }
        },
    )
    monkeypatch.setattr(
        package_native,
        "DRAWING_LAYOUTS",
        {"pd_platen_guide": (DrawingLayout.LANDSCAPE,)},
    )

    with pytest.raises(RuntimeError, match="drifted from build print") as exc_info:
        package_native.finish_release_prints(
            out, "v57", {"pd_platen_guide": drifted_pdf}
        )
    message = str(exc_info.value)
    assert "old_stamp=['DEV', 'DEV']" in message
    assert "new_stamp=['v57', 'v57']" in message
    assert "runs_removed=['12.50']" in message
    assert "runs_added=['12.60']" in message
    assert "chars_removed={'5': 1}" in message
    assert "chars_added={'6': 1}" in message

    bundles = list((failures_dir / "pd_platen_guide").iterdir())
    assert len(bundles) == 1
    bundle = bundles[0]
    assert (bundle / "comparison.json").is_file()
    assert (bundle / "release-pd-platen-guide.pdf").is_file()
    assert (bundle / "diff-page-1.png").is_file()
    comparison = json.loads((bundle / "comparison.json").read_text("utf-8"))
    assert comparison["drawing"] == "pd_platen_guide"
    assert comparison["comparison"]["pages"][0]["text_diff"]["runs_removed"] == ["12.50"]
    assert comparison["comparison"]["pages"][0]["text_diff"]["runs_added"] == ["12.60"]


def _stamp_two_drawings(tmp_path: Path, monkeypatch, exports):
    """Stamp a two-drawing slddrw tree whose PDF exports print, in turn, the
    page streams ``exports(drifted)`` yields (the build print of the first
    drawing carries "OLD" where ``drifted`` carries "NEW")."""
    cad_out = tmp_path / "cad" / "out"
    pack_dir = cad_out / "release" / "pack"
    native_dir = cad_out / "release" / "native"
    failures_dir = cad_out / "reports" / "failures" / "package-stamp"
    slddrw_pack = pack_dir / "slddrw"
    slddrw_pack.mkdir(parents=True)

    part_a = slddrw_pack / "aa-first.SLDPRT"
    part_b = slddrw_pack / "bb-second.SLDPRT"
    drw_a = slddrw_pack / "aa-first.SLDDRW"
    drw_b = slddrw_pack / "bb-second.SLDDRW"
    for path, content in (
        (part_a, b"prt-a"),
        (part_b, b"prt-b"),
        (drw_a, b"drw-a"),
        (drw_b, b"drw-b"),
    ):
        path.write_bytes(content)

    build_a = _pdf_streams(
        cad_out / "pdf" / "aa-first.pdf",
        [_title_block_stream("DEV", "DEV", extra=_text_cmd("OLD", 300, 500, 12))],
        title="First Drawing",
    )
    build_b = _pdf_streams(
        cad_out / "pdf" / "bb-second.pdf",
        [_title_block_stream("DEV", "DEV")],
        title="Second Drawing",
    )
    (pack_dir / package_native.PACK_MANIFEST_NAME).write_text(
        json.dumps(
            {
                "schema": package_native.PACK_MANIFEST_SCHEMA,
                "tree_sha256": {"slddrw": package_native._tree_sha256(slddrw_pack)},
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(package_native, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(package_native, "FAILURES_DIR", failures_dir)
    monkeypatch.setattr(package_native._config, "release_revision", lambda: "v57")
    monkeypatch.setattr(package_native._watchdog, "start", lambda: None)
    monkeypatch.setattr(package_native._watchdog, "stop", lambda: None)
    monkeypatch.setattr(
        package_native._seat_session, "release_seat_working_directory", lambda _sw: None
    )
    monkeypatch.setattr(
        package_native,
        "DRAWING_OUTPUTS",
        {
            "aa_first": {
                "slddrw": cad_out / "slddrw" / "aa-first.SLDDRW",
                "pdf": build_a,
                "png": cad_out / "png" / "aa-first_drawing.png",
            },
            "bb_second": {
                "slddrw": cad_out / "slddrw" / "bb-second.SLDDRW",
                "pdf": build_b,
                "png": cad_out / "png" / "bb-second_drawing.png",
            },
        },
    )
    monkeypatch.setattr(
        package_native,
        "DRAWING_SOURCES",
        {"aa_first": "aa-first.SLDPRT", "bb_second": "bb-second.SLDPRT"},
    )
    monkeypatch.setattr(
        package_native,
        "DRAWING_LAYOUTS",
        {
            "aa_first": (DrawingLayout.LANDSCAPE,),
            "bb_second": (DrawingLayout.LANDSCAPE,),
        },
    )

    native_part_a = (native_dir / "slddrw" / "aa-first.SLDPRT").resolve()
    native_part_b = (native_dir / "slddrw" / "bb-second.SLDPRT").resolve()
    native_drw_a = (native_dir / "slddrw" / "aa-first.SLDDRW").resolve()
    native_drw_b = (native_dir / "slddrw" / "bb-second.SLDDRW").resolve()
    session = _Session(
        {native_drw_a: [native_part_a], native_drw_b: [native_part_b]}
    )
    drifted = [_title_block_stream("v57", "v57", extra=_text_cmd("NEW", 300, 500, 12))]
    prints = iter(exports(drifted))
    session.pdf_writer = lambda _src, dest: _pdf_streams(dest, next(prints))
    monkeypatch.setattr(package_native, "attach_solidworks", lambda: (session, "35.0"))

    return session, pack_dir, native_dir, native_drw_a, native_drw_b


def test_stamp_slddrw_fails_after_a_drawing_drifts_twice_before_opening_second(
    tmp_path: Path, monkeypatch
):
    """Verification runs right after each PDF export, so a first drawing that
    still drifts after its one retry from an empty session aborts the pass
    instead of stamping the remaining sheets."""
    session, pack_dir, native_dir, native_drw_a, native_drw_b = _stamp_two_drawings(
        tmp_path, monkeypatch, lambda drifted: [drifted, drifted]
    )
    with pytest.raises(RuntimeError, match="runs_removed=\\['OLD'\\].*runs_added=\\['NEW'\\]"):
        package_native.package_stamp_tree(pack_dir, native_dir, "slddrw")

    assert session.opened.count(native_drw_a) == package_native.PRINT_DRIFT_ATTEMPTS
    assert native_drw_b not in session.opened
    assert session.resident == []


def test_stamp_slddrw_heals_a_drift_by_stamping_the_drawing_again(
    tmp_path: Path, monkeypatch
):
    """#4563: a print that drifts once is stamped again from an empty session;
    when that print matches its build print the pass goes on, and the retry is
    on the record with where the drifted ink was."""
    clean_a = [_title_block_stream("v57", "v57", extra=_text_cmd("OLD", 300, 500, 12))]
    clean_b = [_title_block_stream("v57", "v57")]
    session, pack_dir, native_dir, native_drw_a, native_drw_b = _stamp_two_drawings(
        tmp_path, monkeypatch, lambda drifted: [drifted, clean_a, clean_b]
    )
    events: list[tuple[str, dict]] = []
    monkeypatch.setattr(
        package_native._telemetry, "event", lambda name, **attrs: events.append((name, attrs))
    )
    opened_bytes: list[bytes] = []
    real_open = package_native._open_document

    def open_document(sw, path, doc_type):
        if path.resolve() == native_drw_a:
            opened_bytes.append(path.read_bytes())
        return real_open(sw, path, doc_type)

    monkeypatch.setattr(package_native, "_open_document", open_document)

    result = package_native.package_stamp_tree(pack_dir, native_dir, "slddrw")

    assert session.opened.count(native_drw_a) == 2
    # The retry reopens the unstamped Pack-and-Go drawing, not attempt 1's save.
    assert opened_bytes == [b"drw-a", b"drw-a"]
    assert native_drw_a.read_bytes() != b"drw-a"
    assert session.opened.count(native_drw_b) == 1
    assert set(result["prints"]) == {"aa_first", "bb_second"}
    retries = [attrs for name, attrs in events if name == "package.print_drift_retry"]
    assert [(r["drawing"], r["attempt"]) for r in retries] == [("aa_first", 1)]
    (page,) = json.loads(retries[0]["drift.ink"])
    assert page["page"] == 1 and page["removed_px"] > 0 and page["added_px"] > 0
    assert [attrs for name, attrs in events if name == "package.print_drift_healed"] == [
        {"drawing": "aa_first", "attempt": 2}
    ]


def test_build_print_is_never_a_release_print(tmp_path: Path):
    build_pdf = _pdf(tmp_path / "pd-platen-guide.pdf", ["REV DEV BUILD DEV"])
    with pytest.raises(RuntimeError, match="still says DEV"):
        package_native.assert_pdf_revision(build_pdf, "v57", pages=1)


def test_package_native_empties_the_seat_before_wiping_the_prepared_tree(
    tmp_path: Path, monkeypatch
):
    events: list[str] = []
    sldasm = tmp_path / "sldasm"
    sldasm.mkdir()
    (sldasm / f"{package_native.TOP_ASSEMBLY}.SLDASM").write_bytes(b"asm")
    monkeypatch.setattr(package_native, "OUT_SLDASM", sldasm)
    monkeypatch.setattr(package_native, "RELEASE_DIR", tmp_path / "release")
    monkeypatch.setattr(package_native._config, "release_revision", lambda: "v57")
    monkeypatch.setattr(package_native._watchdog, "start", lambda: events.append("arm"))
    monkeypatch.setattr(package_native._watchdog, "stop", lambda: events.append("disarm"))
    monkeypatch.setattr(
        package_native,
        "attach_solidworks",
        lambda: (events.append("attach"), (object(), "34.0"))[1],
    )
    monkeypatch.setattr(package_native, "prepare_out", lambda _out: events.append("wipe"))
    monkeypatch.setattr(
        package_native,
        "package_top_assembly",
        lambda _sw, _out: (events.append("top"), ())[1],
    )
    monkeypatch.setattr(package_native, "package_drawings", lambda *_a: {})
    monkeypatch.setattr(package_native, "stamp_release", lambda *_a: {"pdfs": {}})
    monkeypatch.setattr(
        package_native, "_release_seat", lambda _sw: events.append("release")
    )
    monkeypatch.setattr(package_native, "finish_release_prints", lambda *_a: {})
    monkeypatch.setattr(package_native, "write_sidecar", lambda *_a, **_k: {})

    package_native.package_native(tmp_path / "release" / "native")

    assert events == ["arm", "attach", "release", "wipe", "top", "release", "disarm"]


def test_split_pack_per_tree_stamp_assemble_and_cut_release_tag_gate(
    tmp_path: Path, monkeypatch
):
    """End-to-end offline proof of the per-tree split pipeline:
    package:pack -> package:stamp:solidworks + package:stamp:slddrw ->
    package:release (assemble) -> cut_release.load_native_package."""
    cad_out = tmp_path / "cad" / "out"
    top = cad_out / "sldasm" / f"{package_native.TOP_ASSEMBLY}.SLDASM"
    part = cad_out / "sldprt" / "pd-platen-guide.SLDPRT"
    drw = cad_out / "slddrw" / "pd-platen-guide.SLDDRW"
    for path, data in ((top, b"asm"), (part, b"prt"), (drw, b"drw")):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    build_pdf = _pdf_streams(
        cad_out / "pdf" / "pd-platen-guide.pdf",
        [_title_block_stream("DEV", "DEV")],
        title="Platen Guide Manufacturing Drawing",
    )
    build_png = cad_out / "png" / "pd-platen-guide_drawing.png"
    build_png.parent.mkdir(parents=True, exist_ok=True)
    build_png.write_bytes(b"dev png")

    pack_dir = cad_out / "release" / "pack"
    native_dir = cad_out / "release" / "native"

    monkeypatch.setattr(package_native, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(package_native, "OUT_SLDASM", cad_out / "sldasm")
    monkeypatch.setattr(package_native, "RELEASE_DIR", cad_out / "release")
    monkeypatch.setattr(package_native, "PACK_DIR", pack_dir)
    monkeypatch.setattr(package_native, "NATIVE_DIR", native_dir)
    monkeypatch.setattr(
        package_native,
        "DRAWING_OUTPUTS",
        {
            "pd_platen_guide": {
                "slddrw": drw,
                "pdf": build_pdf,
                "png": build_png,
            }
        },
    )
    monkeypatch.setattr(
        package_native, "DRAWING_SOURCES", {"pd_platen_guide": "pd-platen-guide.SLDPRT"}
    )
    monkeypatch.setattr(
        package_native,
        "DRAWING_LAYOUTS",
        {"pd_platen_guide": (DrawingLayout.LANDSCAPE,)},
    )
    monkeypatch.setattr(package_native._config, "release_revision", lambda: "v57")
    monkeypatch.setattr(package_native._watchdog, "start", lambda: None)
    monkeypatch.setattr(package_native._watchdog, "stop", lambda: None)
    monkeypatch.setattr(
        package_native._seat_session, "release_seat_working_directory", lambda _sw: None
    )

    def fake_pack(_sw, source, _doc_type, archive):
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr(source.name, source.read_bytes())
            zf.writestr(part.name, part.read_bytes())
        return (source, part)

    monkeypatch.setattr(package_native, "_pack_and_go_document", fake_pack)

    native_part = (native_dir / "solidworks" / part.name).resolve()
    native_top = (native_dir / "solidworks" / top.name).resolve()
    native_drw = (native_dir / "solidworks" / drw.name).resolve()
    portable_part = (native_dir / "slddrw" / part.name).resolve()
    portable_drw = (native_dir / "slddrw" / drw.name).resolve()

    session = _Session(
        {
            native_top: [native_part],
            native_drw: [native_part],
            portable_drw: [portable_part],
        }
    )
    session.pdf_writer = lambda _src, dest: _pdf_streams(
        dest, [_title_block_stream("v57", "v57")]
    )
    monkeypatch.setattr(package_native, "attach_solidworks", lambda: (session, "34.0"))

    # 1. Pack-and-Go (no release.yaml read)
    pack_manifest = package_native.package_pack(pack_dir)
    assert pack_manifest["schema"] == package_native.PACK_MANIFEST_SCHEMA
    assert (pack_dir / package_native.PACK_MANIFEST_NAME).is_file()

    # 2. Per-tree stamps (independent, parallelizable leaves)
    sw_receipt = package_native.package_stamp_tree(pack_dir, native_dir, "solidworks")
    drw_receipt = package_native.package_stamp_tree(pack_dir, native_dir, "slddrw")
    assert sw_receipt["cad_revision"] == drw_receipt["cad_revision"] == "v57"
    assert sw_receipt["files"][part.name]["value"] == "v57"
    assert drw_receipt["files"][drw.name]["value"] == "v57"
    assert drw_receipt["prints"]["pd_platen_guide"]["print_comparison"]["unchanged"] is True

    # 3. Seat-free assemble -> native-package.json (schema 2)
    monkeypatch.setattr(
        package_native,
        "attach_solidworks",
        lambda: pytest.fail("assemble must not attach to SolidWorks"),
    )
    sidecar = package_native.assemble_native_package(pack_dir, native_dir)
    assert sidecar["schema"] == 2
    assert sidecar["cad_revision"] == "v57"
    assert sidecar["stamped"]["trees"]["solidworks"]["files"][part.name]["value"] == "v57"
    assert sidecar["stamped"]["trees"]["slddrw"]["files"][drw.name]["value"] == "v57"
    assert sidecar["drawings"]["pd_platen_guide"]["pdf"] == "cad/out/release/native/pdf/pd-platen-guide.pdf"

    # 4. cut_release accepts v57 and refuses v58
    monkeypatch.setattr(cut_release, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(
        cut_release, "NATIVE_PACKAGE_FILE", native_dir / package_native.SIDECAR_NAME
    )
    assert cut_release.load_native_package("v57")["cad_revision"] == "v57"
    with pytest.raises(SystemExit, match="stamped CAD Revision 'v57', not v58"):
        cut_release.load_native_package("v58")

    # 5. Tampering or deleting a release print (or adding a stray file) is refused by assemble
    release_pdf = native_dir / "pdf" / "pd-platen-guide.pdf"
    release_png = native_dir / "png" / "pd-platen-guide_drawing.png"
    assert drw_receipt["prints"]["pd_platen_guide"]["pdf_sha256"] == package_native._sha256(
        release_pdf
    )
    assert drw_receipt["prints"]["pd_platen_guide"]["png_sha256"] == package_native._sha256(
        release_png
    )
    orig_pdf_bytes = release_pdf.read_bytes()
    release_pdf.write_bytes(orig_pdf_bytes + b"tampered")
    with pytest.raises(RuntimeError, match=r"stamped release pdf .* digest differs"):
        package_native.assemble_native_package(pack_dir, native_dir)
    release_pdf.write_bytes(orig_pdf_bytes)

    orig_png_bytes = release_png.read_bytes()
    release_png.unlink()
    with pytest.raises(RuntimeError, match=r"stamped release png missing"):
        package_native.assemble_native_package(pack_dir, native_dir)
    release_png.write_bytes(orig_png_bytes)

    stray_pdf = native_dir / "pdf" / "stray.pdf"
    stray_pdf.write_bytes(b"stray")
    with pytest.raises(RuntimeError, match=r"stamped print directory .* file set disagrees"):
        package_native.assemble_native_package(pack_dir, native_dir)
    stray_pdf.unlink()

    # 6. Tampering a stamped CAD file is refused by assemble
    native_part.write_bytes(b"tampered")
    with pytest.raises(RuntimeError, match="digest differs"):
        package_native.assemble_native_package(pack_dir, native_dir)

    # 7. A stamp receipt from a different revision is refused by assemble
    monkeypatch.setattr(package_native._config, "release_revision", lambda: "v58")
    with pytest.raises(RuntimeError, match="stamped CAD Revision 'v57', expected 'v58'"):
        package_native.assemble_native_package(pack_dir, native_dir)
    # Restore digest check sanity: manifest JSON still well-formed.
    assert json.loads((native_dir / "stamp-solidworks.json").read_text())["cad_revision"] == "v57"


def test_stamp_tree_orders_assemblies_bottom_up_and_rehashes_after_child_rewrites(
    tmp_path: Path, monkeypatch
):
    """Codjiflo P1 #4898431332: assemblies stamp in _buildgraph.ASSEMBLY_ORDER
    with unknown assemblies before TOP_ASSEMBLY (so ha-harmonic-analyzer.SLDASM
    is always last), and SHA-256 digests are computed after all model and
    drawing saves finish even when a later save rewrites a referenced child."""
    tree = tmp_path / "solidworks"
    part, top, magnifier, summing, drive, unknown_asm, drw = _tree(
        tree,
        [
            "pd-platen-guide.SLDPRT",
            "ha-harmonic-analyzer.SLDASM",
            "mg-magnifier.SLDASM",
            "sm-summing.SLDASM",
            "dt-drive-train.SLDASM",
            "zz-custom-sub.SLDASM",
            "pd-platen-guide.SLDDRW",
        ],
    )
    monkeypatch.setattr(package_native, "DRAWING_OUTPUTS", {})
    monkeypatch.setattr(package_native, "DRAWING_SOURCES", {})

    session = _Session(
        {
            top: [drive, summing, magnifier, unknown_asm],
            drw: [part],
        }
    )
    # Simulate SolidWorks rewriting a dirty child assembly on top-assembly save.
    session.rewrite_children_on_save[top] = [magnifier]

    result = package_native.stamp_tree(session, tree, "v57", pdf_dir=None)

    assert [path.name for path in session.saves] == [
        "pd-platen-guide.SLDDRW",
        "pd-platen-guide.SLDPRT",
        "dt-drive-train.SLDASM",
        "sm-summing.SLDASM",
        "mg-magnifier.SLDASM",
        "zz-custom-sub.SLDASM",
        "ha-harmonic-analyzer.SLDASM",
    ]
    actual = package_native._tree_sha256(tree)
    assert {name: meta["sha256"] for name, meta in result["files"].items()} == actual


def test_export_pdf_passes_silent_option_and_rejects_nonzero_save_error(tmp_path: Path):
    """Codjiflo P1 #4898431333: export_pdf passes SW_SAVE_SILENT and fails on
    nonzero swFileSaveError_e even if a partial/corrupt PDF lands on disk."""
    drw = (tmp_path / "pd-platen-guide.SLDDRW").resolve()
    drw.write_bytes(b"drw")
    pdf = tmp_path / "out" / "pd-platen-guide.pdf"

    session = _Session({})
    doc = _Document(session, drw)
    doc.rebuilt = True
    package_native.export_pdf(session, doc, pdf)
    assert session.export_options_seen == [package_native.SW_SAVE_SILENT]

    session.export_result = [0x10, 0, True]  # swFileLockError even with ok=True
    with pytest.raises(RuntimeError, match="swFileSaveError_e 0x10"):
        package_native.export_pdf(session, doc, pdf)

    session.export_result = [0, 0, False]  # ok=False must also fail closed
    with pytest.raises(RuntimeError, match="success=False"):
        package_native.export_pdf(session, doc, pdf)

    session.export_result = 0  # non-sequence status must fail closed
    with pytest.raises(RuntimeError, match="invalid status"):
        package_native.export_pdf(session, doc, pdf)


def test_stamp_drawings_cycles_only_cropped_shaded_views_and_probes_lazily(
    tmp_path: Path, monkeypatch
):
    tree = tmp_path / "slddrw"
    part, drw = _tree(tree, ["ch-amplitude-bar.SLDPRT", "ch-amplitude-bar.SLDDRW"])
    monkeypatch.setattr(package_native, "DRAWING_OUTPUTS", {})
    monkeypatch.setattr(package_native, "DRAWING_SOURCES", {})

    probe_calls: list[Path] = []
    real_probe = package_native._probe_drawing_state

    def _spy_probe(document: Any) -> dict[str, Any]:
        probe_calls.append(document.path)
        return real_probe(document)

    monkeypatch.setattr(package_native, "_probe_drawing_state", _spy_probe)

    dim = _DisplayDimension("BarSection@Sketch1", text={1: "(", 2: ")", 3: "1/4 SQ STOCK"})
    iso_cropped = _View(
        "Drawing View5",
        orientation="*Isometric",
        display_mode=3,
        shaded_edges=True,
        cropped=True,
        cthread_hq=True,
        on_update=lambda v: session.flushed_views.append((drw, "Sheet1", v)),
    )
    iso_uncropped = _View(
        "Drawing View7",
        orientation="*Isometric",
        display_mode=3,
        shaded_edges=True,
        cropped=False,
        cthread_hq=True,
        on_update=lambda v: session.flushed_views.append((drw, "Sheet1", v)),
    )
    front = _View(
        "Drawing View1",
        orientation="*Front",
        display_mode=1,
        shaded_edges=False,
        dimensions=[dim],
        on_update=lambda v: session.flushed_views.append((drw, "Sheet1", v)),
    )
    sheet2_view = _View(
        "Drawing View6",
        orientation="*Top",
        display_mode=1,
        shaded_edges=False,
        on_update=lambda v: session.flushed_views.append((drw, "Sheet2", v)),
    )
    session = _Session({drw: [part]})
    session.disk[part] = {"Revision": "v57"}
    session.drawing_sheets[drw] = {
        "Sheet1": [front, iso_cropped, iso_uncropped],
        "Sheet2": [sheet2_view],
    }

    # solidworks/ (pdf_dir=None) skips _flush_drawing_views completely.
    package_native.stamp_drawings(session, tree, "v57", pdf_dir=None)
    assert session.flushed_views == []
    assert iso_cropped.display_mode_calls == []
    assert iso_uncropped.display_mode_calls == []
    assert probe_calls == []

    # slddrw/ (pdf_dir set) cycles and flushes ONLY cropped Shaded-With-Edges
    # views; uncropped shaded views (e.g. draw_pd_feed_rack cosmetic threads)
    # and HLR views are never flushed.
    pdf_dir = tmp_path / "pdf"
    package_native.stamp_drawings(session, tree, "v57", pdf_dir=pdf_dir)

    assert session.flushed_views == [
        (drw, "Sheet1", "Drawing View5"),
    ]
    assert iso_cropped.display_mode_calls == [
        (False, package_native._SW_DISPLAY_HLR, False, False, True),
        (False, package_native._SW_DISPLAY_SHADED, False, True, True),
    ]
    assert iso_uncropped.display_mode_calls == []
    assert front.display_mode_calls == []
    assert sheet2_view.display_mode_calls == []
    # Healthy stamps do NOT pay for COM drawing-state probing.
    assert probe_calls == []
    # Multi-sheet walk always restores Sheet1 after flushing.
    assert session.activated_sheets[-1] == (drw, "Sheet1")


def test_flush_drawing_views_verifies_hlr_transition_and_cthread_quality(tmp_path: Path):
    drw = (tmp_path / "a.SLDDRW").resolve()
    drw.write_bytes(b"drw")
    session = _Session({})

    bad_hlr = _View(
        "Iso1", orientation="*Isometric", display_mode=3, shaded_edges=True, cropped=True
    )
    bad_hlr.refuse_hlr = True
    session.drawing_sheets[drw] = {"Sheet1": [bad_hlr]}
    with pytest.raises(RuntimeError, match="HLR transition.*did not take"):
        package_native._flush_drawing_views(_Document(session, drw), "slddrw/a.SLDDRW")

    bad_cthread = _View(
        "Iso2",
        orientation="*Isometric",
        display_mode=3,
        shaded_edges=True,
        cropped=True,
        cthread_hq=True,
    )
    bad_cthread.drop_cthread_on_mode_change = True
    session.drawing_sheets[drw] = {"Sheet1": [bad_cthread]}
    with pytest.raises(RuntimeError, match="dropped cosmetic thread quality to draft"):
        package_native._flush_drawing_views(_Document(session, drw), "slddrw/a.SLDDRW")


def test_iter_drawing_views_warns_instead_of_masking_primary_exception_on_sheet_restore(
    tmp_path: Path, capsys
):
    drw = (tmp_path / "multi.SLDDRW").resolve()
    drw.write_bytes(b"drw")
    session = _Session({})
    v1 = _View("View1")
    v2 = _View("View2")
    session.drawing_sheets[drw] = {"Sheet1": [v1], "Sheet2": [v2]}
    doc = _Document(session, drw)

    # First activation of Sheet1/Sheet2 succeeds; restore of Sheet1 on unwind fails.
    activations = 0
    real_activate = doc.ActivateSheet

    def _fail_restore(name: str) -> bool:
        nonlocal activations
        activations += 1
        if activations >= 3:
            return False
        return real_activate(name)

    doc.ActivateSheet = _fail_restore  # type: ignore[method-assign]

    with pytest.raises(RuntimeError, match="primary failure"):
        for sheet_name, _view in package_native._iter_drawing_views(doc):
            if sheet_name == "Sheet2":
                raise RuntimeError("primary failure")

    assert "failed to restore first sheet 'Sheet1'" in capsys.readouterr().err


def test_verify_release_print_evaluates_lazy_probe_only_on_drift(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setattr(package_native, "FAILURES_DIR", tmp_path / "failures")
    build_pdf = _pdf_streams(
        tmp_path / "build.pdf",
        [_title_block_stream("DEV", "DEV", extra=_text_cmd("OLD", 300, 500, 12))],
    )
    same_pdf = _pdf_streams(
        tmp_path / "same.pdf",
        [_title_block_stream("v57", "v57", extra=_text_cmd("OLD", 300, 500, 12))],
    )
    drifted_pdf = _pdf_streams(
        tmp_path / "drifted.pdf",
        [_title_block_stream("v57", "v57", extra=_text_cmd("NEW", 300, 500, 12))],
    )
    probe_calls = 0

    def _probe_factory() -> dict[str, Any]:
        nonlocal probe_calls
        probe_calls += 1
        return {
            "views": [
                {
                    "sheet": "Sheet1",
                    "view": "Iso1",
                    "orientation": "*Isometric",
                    "display_mode": 3,
                    "shaded_edges": True,
                    "faceted": False,
                    "cthread_hq": True,
                }
            ],
            "dimension_count": 3,
            "decorated_dimensions": [],
        }

    # Unchanged print must never invoke probe_factory.
    ok = package_native.verify_release_print_matches_build(
        build_pdf, same_pdf, name="ch_test", probe_factory=_probe_factory
    )
    assert ok["unchanged"] is True
    assert probe_calls == 0

    # Drifted print invokes probe_factory once and writes probe into comparison.json.
    with pytest.raises(RuntimeError, match=r"probe=\[dims=3\(decorated=0\)"):
        package_native.verify_release_print_matches_build(
            build_pdf, drifted_pdf, name="ch_test", probe_factory=_probe_factory
        )
    assert probe_calls == 1
    bundles = list((tmp_path / "failures" / "ch_test").iterdir())
    assert len(bundles) == 1
    saved = json.loads((bundles[0] / "comparison.json").read_text(encoding="utf-8"))
    assert saved["probe"]["dimension_count"] == 3


def test_cli_validates_stamp_out_overlap_and_pack_dir_flag_name(
    tmp_path: Path, monkeypatch
):
    """Codjiflo P2 #4898431334: --stage stamp rejects --out overlapping
    --pack-dir or equal to RELEASE_DIR; --stage pack reports --pack-dir."""
    release = tmp_path / "release"
    pack = release / "pack"
    native = release / "native"
    release.mkdir()
    monkeypatch.setattr(package_native, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(package_native, "RELEASE_DIR", release)
    monkeypatch.setattr(package_native, "PACK_DIR", pack)
    monkeypatch.setattr(package_native, "NATIVE_DIR", native)

    outside = tmp_path / "outside"
    with pytest.raises(SystemExit, match="--pack-dir must be"):
        package_native.main(["--stage", "pack", "--pack-dir", str(outside)])

    with pytest.raises(SystemExit, match="--pack-dir must be"):
        package_native.main(["--stage", "pack", "--pack-dir", str(release)])

    # Equal to --pack-dir
    with pytest.raises(SystemExit, match="must not equal or overlap --pack-dir"):
        package_native.main(
            [
                "--stage",
                "stamp",
                "--tree",
                "solidworks",
                "--pack-dir",
                str(pack),
                "--out",
                str(pack),
            ]
        )

    # Inside --pack-dir
    with pytest.raises(SystemExit, match="must not equal or overlap --pack-dir"):
        package_native.main(
            [
                "--stage",
                "stamp",
                "--tree",
                "solidworks",
                "--pack-dir",
                str(pack),
                "--out",
                str(pack / "nested"),
            ]
        )

    # Equal to RELEASE_DIR (both overlapping default pack_dir and with external pack_dir)
    with pytest.raises(SystemExit, match="must not equal or overlap --pack-dir"):
        package_native.main(
            [
                "--stage",
                "stamp",
                "--tree",
                "solidworks",
                "--pack-dir",
                str(pack),
                "--out",
                str(release),
            ]
        )
    with pytest.raises(SystemExit, match="subdirectory under"):
        package_native.main(
            [
                "--stage",
                "stamp",
                "--tree",
                "solidworks",
                "--pack-dir",
                str(outside),
                "--out",
                str(release),
            ]
        )
