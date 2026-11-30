"""Probe: can this seat author DimXpert geometric tolerances on a part?

Checks the five mechanics needed to move feature control frames from per-sheet
drawing scripts (``_drawing_gdt.add_feature_control_frame``, 125
``tolerance="..."`` literals across 55 drawing scripts) into model PMI:

Q1  ``IModelDocExtension::DimXpertManager(config, True).DimXpertPart`` via late
    binding (``IDimXpertPart`` lives in ``swdimxpert.tlb``, outside the vendored
    ``_generated/sldworks_2026.py`` makepy wrapper).
Q2  ``InsertDatum`` on a face selected in part space (existing repo helpers
    select inside drawing views).
Q3  ``InsertGtol(<type>)`` returns an ``IDimXpertAnnotation``.
Q4  Filling the empty Gtol (default 0.02 for Tolerance 1) via two paths, both
    verified by read-back:
      * ``IGtolFrame::SetSymbolXml`` (the current-format path used in
        ``_drawing_gdt.add_feature_control_frame``);
      * ``IGtol::SetFrameSymbols2`` / ``SetFrameValues2`` + ``ConvertFormat``
        (prescribed in ``InsertGtol`` Remarks for pre-2022 old-format frames;
        ``add_feature_control_frame`` seeds old-format frames this way before
        converting).
Q5  Part PMI reaches a sheet via ``IDrawingDoc::InsertModelAnnotations3`` with
    the DimXpert filter.

``swDimXpertGtolType_e`` is absent from the offline API-doc bundle, so
``_gtol_type_map`` reads it directly from the installed ``swdimxpert.tlb`` and
asserts the members used (same approach as ``_drawing_common`` for undocumented
detailing preferences).

Opens a scratch copy of a built part and closes only that copy so the build
artifact stays untouched.

Results (2026-07-28, second session, fresh SolidWorks R2026x SP3.0 Makers)
==========================================================================

All five questions pass through Q5 save (drawing-side import remains untested).
The earlier morning session's ``InsertDatum`` hang did not reproduce on a fresh
SolidWorks launch, even in its original form without ``DatumLength`` (see
``probe_dimxpert_authoring.py datum-nolength``), pointing to degraded session
state rather than the call shape:

* Positive control (``probe_dimxpert_authoring.py auto``):
  ``AutoDimensionScheme`` with default options authors 3 features and 3
  annotations on this Makers seat (``False`` return means partial scheme, not
  failure). DimXpert authoring is not license-gated.
* Q2: ``InsertDatum`` returns ``True`` in ~0.5 s and creates
  ``Datum19@Plane1(A)``, with or without ``DatumLength = 0.06``.
* Q3: ``InsertGtol`` creates cylindricity and circular-runout annotations,
  including without a preceding datum (form-control path).
* Q4: The earlier morning ``GetFrameCount()=0`` / ``GetFormat()=None`` reads
  were a probe bug: ``IDimXpertAnnotation.GetDisplayEntity`` returns the
  display-side ``IAnnotation``, and ``IGtol`` is one hop further via
  ``IAnnotation::GetSpecificAnnotation`` (``None`` indicates PMI-only). Behind
  that hop the Gtol is already current-format (``GetFormat()=2``,
  ``GetFrameCount()=1``) and ``IGtolFrame.SetSymbolXml`` applies the same XML
  payload drawings use (read-back verified: ``GTOL-CYL``/0.01,
  ``GTOL-SRUN``/0.03). No old-format migration is needed.
* Q5: The part saves with the DimXpert annotations intact.
  ``GetAppliedAnnotationCount`` stays 0 for XML-filled gtols because the fill
  lives on the display annotation, outside DimXpert's feature-association model.

Binding notes (codified in ``sw_type_info``): DimXpert dispatches expose no
type info, so ``Dispatch()`` and ``CastTo()`` fall back to late binding and
refuse property puts. Wrapping the raw ``_oleobj_`` in the makepy class
generated from ``swdimxpert.tlb`` works; ``sw_type_info.early_bound`` now
serves DimXpert interfaces through its auxiliary-typelib registry (lazy
``EnsureModule``, version read from the installed tlb), so
``_early_bound(obj, "IDimXpertPart")`` suffices at call sites.
``swDimXpertGtolType_e`` is still absent from the offline doc bundle (v3.11.0)
and is read from the tlb here (``CircularRunout = 12`` confirmed).

Still untested: ``IDrawingDoc::InsertModelAnnotations3`` with the DimXpert
filter, and whether the morning hang recurs in long-running sessions (if it
does, recover with ``_sw_lifecycle.force_recover``). For drawing purity, spec
relocation already closes the unit and drift hazards; model PMI is authorable
but remains an optional follow-up blocked on sheet import.

.. warning::

   The 2026-07-28 morning session hung at Q2 twice (not reproduced since). Do
   not run this probe during a build; if it hangs, recover with
   ``_sw_lifecycle.force_recover()``.

    uv run python cad/scripts/diagnostics/probe_dimxpert_gtol.py
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import _telemetry  # noqa: E402
import _watchdog  # noqa: E402
if __package__:
    from . import _script_paths  # noqa: F401
else:
    import _script_paths  # noqa: F401
from _com import _early_bound, _read_member  # noqa: E402
from _paths import CAD_ROOT  # noqa: E402
from _gtol_frame import gtol_frame_xml as _gtol_frame_xml  # noqa: E402
from _gtol_symbols import GTOL_SYMBOLS as _GTOL_SYMBOLS  # noqa: E402
from solidworks_mcp.adapters.pywin32_adapter import (  # noqa: E402
    PyWin32Adapter,
    null_callout,
)

# Source part: MHA-PD-23, the transgear pin (R9-68 retired the original target,
# the MHA-082 stub).  A plain revolve: planar head seat and groove walls, the
# Ø3.900 ground journal as the cylinder the controls land on.
SOURCE_PART = CAD_ROOT / "out" / "sldprt" / "pd-transgear-pin.SLDPRT"

# swDimXpertFeatureSelectorOption_e (read from swdimxpert.tlb, see _gtol_type_map).
SELECTOR_PLANE = 0

# swDimXpertAnnotationType_e.swDimXpertDatum
ANNOTATION_DATUM = 150

# Probe payloads: the frame shapes the drawings type as literals (a form
# control and a datum-referenced runout); MHA-PD-23's sheet carries neither.
PROBE_CONTROLS = (
    ("cylindricity", "Cylindricity", "0.01", ()),
    ("circular_runout", "CircularRunout", "0.03", ("A",)),
)


def _swdimxpert_tlb() -> Path:
    """Locate the installed swdimxpert type library."""
    roots = sorted(
        Path(r"C:\Program Files\Dassault Systemes").glob(
            "SOLIDWORKS*/SOLIDWORKS/swdimxpert.tlb"
        )
    ) + sorted(
        Path(r"C:\Program Files\SOLIDWORKS Corp").glob(
            "SOLIDWORKS/swdimxpert.tlb"
        )
    )
    if not roots:
        raise FileNotFoundError("swdimxpert.tlb not found in any SOLIDWORKS install")
    return roots[-1]


def _gtol_type_map() -> dict[str, int]:
    """Read ``swDimXpertGtolType_e`` from the installed type library.

    The offline API bundle omits this enum and the published help lists no
    integer values. Loading it with comtypes keeps the mapping exact across
    SolidWorks versions instead of hardcoding magic numbers.
    """
    import comtypes.client

    module = comtypes.client.GetModule(str(_swdimxpert_tlb()))
    prefix = "swDimXpertGtolType_"
    return {
        name[len(prefix) :]: int(getattr(module, name))
        for name in dir(module)
        if name.startswith(prefix) and not name.endswith("_e")
    }


def _close_if_open(adapter: object, title: str) -> None:
    """Close a document by title if this SolidWorks session has it open."""
    app = adapter.swApp
    for document in app.GetDocuments() or ():
        if str(_read_member(document, "GetTitle")) == title:
            app.CloseDoc(title)
            _telemetry.info(f"closed stale scratch document {title!r}")


def _long_array(values: list[int]):
    """Wrap ints as a ``VT_ARRAY | VT_I4`` VARIANT.

    ``FeatureSelectorOptions`` expects an array of longs. A plain Python list
    marshals as ``VT_ARRAY | VT_VARIANT``, which hung SolidWorks ("Not
    Responding", requiring a force-restart) on the 2026-07-28 run.
    """
    import pythoncom
    from win32com.client import VARIANT

    return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_I4, [int(v) for v in values])


_FAILED_CHECKS: list[str] = []


def _report(label: str, ok: bool, detail: str = "") -> bool:
    """Log one probe outcome and return ``ok``.

    Failures are recorded in ``_FAILED_CHECKS`` so ``main`` exits nonzero if
    any check fails.
    """
    emit = _telemetry.success if ok else _telemetry.warn
    emit(f"{label}: {ok}" + (f" -- {detail}" if detail else ""))
    if not ok:
        _FAILED_CHECKS.append(label)
    return ok


def _faces_of_type(adapter: object, model: object, surface_kind: int) -> list:
    """Return every part face whose surface matches ``surface_kind``.

    ``swSurfaceTypes_e``: 4001 = plane, 4002 = cylinder. Walks bodies directly
    because DimXpert selects part faces, while existing repo helpers select
    inside drawing views.
    """
    # GetBodies2 belongs to IPartDoc, not IModelDoc2; early_bound rejects
    # off-interface calls.
    part = _early_bound(model, "IPartDoc")
    bodies = part.GetBodies2(0, False)  # swBodyType_e.swAllBodies, no visible-only
    faces = []
    for body in bodies or ():
        face = _read_member(body, "GetFirstFace")
        while face:
            surface = _read_member(face, "GetSurface")
            if surface is not None and int(_read_member(surface, "Identity")) == surface_kind:
                faces.append(face)
            face = _read_member(face, "GetNextFace")
    return faces


def main() -> int:
    _telemetry.set_service("diagnostics")
    with _telemetry.span("probe.dimxpert_gtol"):
        return _probe()


def _probe() -> int:
    gtol_types = _gtol_type_map()
    _telemetry.info(
        f"swDimXpertGtolType_e recovered from {_swdimxpert_tlb().name}: "
        + ", ".join(f"{k}={v}" for k, v in sorted(gtol_types.items(), key=lambda kv: kv[1]))
    )
    for _characteristic, member, _tolerance, _datums in PROBE_CONTROLS:
        if member not in gtol_types:
            raise RuntimeError(
                f"swDimXpertGtolType_e has no member {member!r} on this seat: "
                f"{sorted(gtol_types)}"
            )

    if not SOURCE_PART.is_file():
        raise FileNotFoundError(
            f"build a part first -- {SOURCE_PART} is missing "
            "(uv run python -m doit part:pd_transgear_pin)"
        )
    scratch = Path(tempfile.gettempdir()) / "probe_dimxpert_gtol.SLDPRT"

    adapter = PyWin32Adapter({})
    # Arm the same watchdog run_build uses: a COM hang blocks the finally block.
    _watchdog.start()
    try:
        adapter.connect()
        # Close any scratch part left open by an earlier aborted run so the
        # copy below does not hit WinError 32.
        _close_if_open(adapter, scratch.name)
        shutil.copy2(SOURCE_PART, scratch)
        opened = adapter.open_model(str(scratch))
        if not opened.is_success:
            raise RuntimeError(f"open failed: {opened.error}")
        model = adapter.currentModel
        ext = _read_member(model, "Extension")
        config = _read_member(_read_member(model, "GetActiveConfiguration"), "Name")

        # --- Q1: does the swdimxpert typelib reach us through late binding? ---
        manager = ext.DimXpertManager(str(config), True)
        if not _report("Q1 DimXpertManager", manager is not None):
            return 1
        dim_part = _read_member(manager, "DimXpertPart")
        if not _report(
            "Q1 DimXpertPart (late-bound, no makepy pass)", dim_part is not None
        ):
            return 1
        # DimXpert dispatches expose no type info (GetTypeInfo -> "Invalid
        # index"), so Dispatch()/CastTo() fall back to late-bound CDispatch and
        # refuse property puts. sw_type_info's auxiliary-typelib support
        # generates swdimxpert.tlb on first use and wraps the raw _oleobj_.
        dim_part = _early_bound(dim_part, "IDimXpertPart")
        _report(
            "Q1 IDimXpertPart early-bound via aux typelib",
            type(dim_part).__name__.startswith("IDimXpertPart"),
            type(dim_part).__name__,
        )
        _telemetry.info(
            f"schema name={_read_member(manager, 'SchemaName')!r} "
            f"features={dim_part.GetFeatureCount()} "
            f"annotations={dim_part.GetAnnotationCount()}"
        )

        # --- Q2: InsertDatum on a face selected in part space ---
        planes = _faces_of_type(adapter, model, 4001)
        cylinders = _faces_of_type(adapter, model, 4002)
        _telemetry.info(f"part faces: {len(planes)} planar, {len(cylinders)} cylindrical")
        if not planes or not cylinders:
            raise RuntimeError("probe part lacks the planar/cylindrical faces it needs")

        model.ClearSelection2(True)
        datum_ok = False
        # Select4 belongs to IEntity, not IFace2, and its ISelectData parameter
        # requires a null VARIANT (plain None raises a type mismatch).
        if _early_bound(planes[0], "IEntity").Select4(False, null_callout()):
            option = _early_bound(dim_part.GetDimOption(), "IDimXpertDimensionOption")
            option.FeatureSelectorOptions = _long_array([SELECTOR_PLANE])
            datum_ok = bool(dim_part.InsertDatum(option))
        _report("Q2 InsertDatum on a part-space planar face", datum_ok)
        if datum_ok:
            for annotation in dim_part.GetAnnotations() or ():
                if int(_read_member(annotation, "Type")) == ANNOTATION_DATUM:
                    _telemetry.info(
                        f"  datum annotation: name={_read_member(annotation, 'Name')!r}"
                    )

        # --- Q3/Q4: InsertGtol, then fill the empty frame ---
        for characteristic, member, tolerance, datums in PROBE_CONTROLS:
            model.ClearSelection2(True)
            if not _early_bound(cylinders[0], "IEntity").Select4(
                False, null_callout()
            ):
                _report(f"Q3 select cylinder for {characteristic}", False)
                continue
            annotation = dim_part.InsertGtol(gtol_types[member])
            if not _report(
                f"Q3 InsertGtol({member}={gtol_types[member]})", annotation is not None
            ):
                continue
            # GetDisplayEntity returns the display-side IAnnotation (as in the
            # C# Get_and_Set_Datum example). The IGtol is one hop further via
            # IAnnotation::GetSpecificAnnotation, which returns None for
            # PMI-only annotations.
            display = _read_member(annotation, "GetDisplayEntity")
            if display is None:
                _report(f"Q4 reach display IAnnotation behind {characteristic}", False)
                continue
            display = _early_bound(display, "IAnnotation")
            _telemetry.info(
                f"  {characteristic}: display annotation name="
                f"{display.GetName()!r} type={display.GetType()}"
            )
            gtol = display.GetSpecificAnnotation()
            if gtol is None:
                _report(
                    f"Q4 GetSpecificAnnotation behind {characteristic}",
                    False,
                    "None — PMI-only annotation (see IAnnotation::GetSpecificAnnotation Remarks)",
                )
                continue
            gtol = _early_bound(gtol, "IGtol")
            fmt = _read_member(gtol, "GetFormat")
            _telemetry.info(
                f"  {characteristic}: GetFormat()={fmt} "
                "(2 = swGtolFormatType_e.GTOL_SW2022, the only format "
                "_drawing_gdt accepts)"
            )
            # Mirror _drawing_gdt.add_feature_control_frame: ensure a frame
            # exists, call GetFrame(1), migrate old-format gtols via
            # SetFrameSymbols2/SetFrameValues2 + ConvertFormat if None, then
            # write the XML payload to IGtolFrame.
            frame_count = int(_read_member(gtol, "GetFrameCount") or 0)
            if frame_count == 0 and bool(gtol.AddFrame()):
                frame_count = int(_read_member(gtol, "GetFrameCount") or 0)
            _telemetry.info(f"  {characteristic}: GetFrameCount()={frame_count}")
            frame = gtol.GetFrame(1) if frame_count else None
            migrated = frame is None
            if migrated:
                datum_values = [*datums[:3], "", "", ""][:3]
                gtol.SetFrameSymbols2(
                    1, f"<{_GTOL_SYMBOLS[characteristic]}>", "", "", False,
                    "", "", "", "",
                )
                seeded = bool(gtol.SetFrameValues2(1, tolerance, "", *datum_values))
                converted = seeded and gtol.CanConvertFormat() and int(gtol.ConvertFormat()) == 0
                _report(
                    f"Q4b old-format seed + ConvertFormat ({characteristic})",
                    bool(converted),
                    f"seeded={seeded}",
                )
                frame = gtol.GetFrame(1) if converted else None

            xml_ok = False
            if frame is not None:
                frame = _early_bound(frame, "IGtolFrame")
                if not migrated:
                    xml = _gtol_frame_xml(characteristic, tolerance, datums=datums)
                    frame.SetSymbolXml(xml)
                applied = str(frame.GetSymbolXml() or "")
                xml_ok = tolerance in applied
                _report(
                    f"Q4a current-format frame carries the tolerance ({characteristic})",
                    xml_ok,
                    f"migrated={migrated}, read back {applied[:120]!r}",
                )
            else:
                _report(
                    f"Q4 no usable IGtolFrame ({characteristic})",
                    False,
                    "GetFrame(1) is None on both the direct and migrated paths",
                )

            # Check whether the value reads back through DimXpert.
            tolerance_obj = _read_member(annotation, "GetAppliedAnnotations")
            _telemetry.info(
                f"  {characteristic}: DimXpert applied-annotation count="
                f"{_read_member(annotation, 'GetAppliedAnnotationCount')} "
                f"applied={tolerance_obj is not None}"
            )

        _telemetry.info(
            f"final DimXpert annotation count: {dim_part.GetAnnotationCount()}"
        )

        # --- Q5: does part PMI reach a sheet? ---
        saved = adapter.save_file(str(scratch))
        _report("Q5 save part carrying DimXpert annotations", saved.is_success)
        _telemetry.warn(
            "Q5 drawing-side import is NOT exercised here: it needs a drawing "
            "document and a view of this part. Run it from a draw_* recipe with "
            "IDrawingDoc::InsertModelAnnotations3(..., swInsertAnnotation_DimXpert) "
            "once Q3/Q4 pass -- there is no point automating the import of "
            "annotations that cannot be authored."
        )

        title = _read_member(model, "GetTitle")
        adapter.swApp.QuitDoc(title)
        _telemetry.success(f"scratch part closed: {title}")
        if _FAILED_CHECKS:
            _telemetry.error(
                f"probe finished with {len(_FAILED_CHECKS)} failed check(s): "
                + "; ".join(_FAILED_CHECKS)
            )
            return 1
        return 0
    finally:
        adapter.disconnect()
        _watchdog.stop()


if __name__ == "__main__":
    raise SystemExit(main())
