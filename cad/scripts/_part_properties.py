"""Part identity, title-block properties and tolerance stamping.

Separate module so edits affect only recipes that use this scope.
"""

from __future__ import annotations

from collections.abc import Mapping
import math
from typing import Any

import _telemetry
from _com import _early_bound, _read_member
from _package_units import DrawingUnit, drawing_unit
from _source_identity import BUILD_REVISION, _git_commit_year, _git_sha


def title_block_properties(*, unit: DrawingUnit = "mm") -> dict[str, str]:
    """Return the shared sheet-format specifications from title_block.yaml,
    as a ``unit`` sheet prints them.

    Parts, assemblies and template text measurement use the same linked values,
    independently of any model registry or release identity.
    """
    import _config
    import _title_block_units as tol

    return {
        "TOL_LIN_X": tol.linear_band_display(1, unit=unit),
        "TOL_LIN_XX": tol.linear_band_display(2, unit=unit),
        "TOL_LIN_XXX": tol.linear_band_display(3, unit=unit),
        "TOL_ANG": tol.angular_band_display(unit=unit),
        "TOL_SURFACE": str(_config.title_block("surface")["text"]),
        # Sheet-format notes link these values instead of hardcoding them.
        "TOL_EDGE_BREAK_R": tol.edge_break_radius_display(unit=unit),
        "TOL_CHAMFER_MAX": tol.edge_break_chamfer_display(unit=unit),
        "TOL_INSIDE_CORNER": tol.inside_corner_display(unit=unit),
        "THREAD_TYPE": str(_config.title_block("thread")["type"]),
        "THREAD_CLASS": str(_config.title_block("thread")["class"]),
        # The DRILLED HOLES row carries the general unilateral tolerance.
        "TOL_HOLE_MINUS": tol.drilled_hole_minus_display(unit=unit),
        "TOL_HOLE_PLUS": tol.drilled_hole_plus_display(unit=unit),
    }


def part_drawing_unit(part_name: str) -> DrawingUnit:
    """The unit ``part_name``'s sheet prints: its registry row's
    ``drawing_unit``, ``"mm"`` for an undeclared or unregistered part."""
    import _config

    try:
        row = _config.parts(part_name)
    except KeyError:
        row = None
    return drawing_unit(f"parts/{part_name}", row)


# Character budgets for the title block's MATERIAL cell (owner ruling
# 2026-11-20, #1080 option (i): short grade + standard form fitting on one row
# without wrapping across the MATERIAL/ASME divider). The template's MATERIAL
# note wraps at 56.4-58.2 mm (~155 pt), not the full ruled cell width: measured
# native widths are 55.7 mm for 39 mixed-case chars (test_layout_audit.py) and
# 53.15 mm for 29 all-caps chars (fixtures/fr_harmonic_base_r7.json; farm run
# 20261205T001122258Z-765b643e).
TITLE_MATERIAL_MAX_CHARS = 38
TITLE_MATERIAL_UPPER_MAX_CHARS = 30


def material_title_for_row(row: Mapping[str, Any]) -> str | None:
    """Short title-block MATERIAL text for a part registry row.

    Prefers explicit ``material_title`` when present; otherwise falls back to
    ``material_specification`` (already short enough for the title block).
    """
    raw = row.get("material_title")
    if raw is not None:
        return str(raw)
    raw = row.get("material_specification")
    if raw is not None:
        return str(raw)
    return None


def part_properties(part_name: str) -> dict[str, str]:
    """SolidWorks custom properties for ``part_name`` from the parts registry.

    ``Revision`` is the constant :data:`BUILD_REVISION` (``DEV``); the release
    number is stamped only onto the packaged copies (``package_native.py``), so
    a ``release.yaml`` bump re-keys no part.  Per-part registry revisions are
    retained only as historical source data and never override the stamped
    revision.  ``Title`` is always the part's slug: it is what the title
    block's PART cell prints, one convention on every sheet (user ruling
    2026-09-26), so a registry ``title:`` never reaches it
    (``test_buildgraph.test_part_cell_prints_the_slug``).
    """
    import _config

    props: dict[str, str] = {
        "Title": part_name,
        "Revision": BUILD_REVISION,
        "Generator": f"harmonic-analyzer @ {_git_sha()}",
        # The title block's "(c) <year> <holder>" line reads this via
        # $PRPSHEET:{COPYRIGHT_YEAR}; SolidWorks has no built-in year-only
        # property and its date built-ins change on every rebuild.
        "COPYRIGHT_YEAR": _git_commit_year(),
    }
    # Title-block general tolerances (title_block.yaml), read by the drawing
    # template's title block via $PRPSHEET, so EVERY part carries them,
    # registered in the parts registry or not.
    # Per-channel stretched springs (build_ch_channel_assembly) are length variants of
    # the registered base part; they inherit its material / tolerance / fit so
    # the tolerance audit stays clean without 10 redundant registry rows.
    registry_name = part_name
    if part_name.startswith("ch-vn-channel-spring-installed-stretch"):
        registry_name = "ch-vn-channel-spring-installed"
    props.update(title_block_properties(unit=part_drawing_unit(registry_name)))
    try:
        reg = _config.parts(registry_name)
    except KeyError:
        return props
    field_map = {
        "Number": "number",
        "Material": "material",
        # Full procurement specification stays stamped for notes/exports/BOM;
        # purchased fasteners also carry it from the registry (#1080).
        "Material Specification": "material_specification",
        "Tolerance Class": "tolerance_class",
        "Fit Class": "fit_class",
        "Process": "process",
        "Confidence": "confidence",
    }
    for prop, key in field_map.items():
        if key in reg and reg[key] is not None:
            props[prop] = str(reg[key])
    # The title block's MATERIAL cell prints this short form, never the generic
    # SolidWorks Material (_drawing_common.TITLE_MATERIAL_PROPERTY).
    material_title = material_title_for_row(reg)
    if material_title is not None:
        props["Material Title"] = material_title
    return props


# DimXpert block-tolerance document properties (Tools > Options > Document
# Properties > DimXpert), ids extracted from swconst.tlb R2026x. Values from
# title_block.yaml (the same numbers the TOL_* custom properties display in
# the drawing title block).
_PREF_DIMXPERT_METHOD = 637  # swPartDimXpertToleranceMethod -> 0 = BlockTolerance


_PREF_TOL1_DECIMALS = 405  # swPartDimXpertLengthUnitTol1Decimals (get-only, see below)


_PREF_TOL2_DECIMALS = 406  # swPartDimXpertLengthUnitTol2Decimals (get-only, see below)


_PREF_TOL1_VALUE = 123  # swPartDimXpertLengthUnitTol1Value (meters)


_PREF_TOL2_VALUE = 124  # swPartDimXpertLengthUnitTol2Value (meters)


_PREF_ANGULAR_VALUE = (
    126  # swPartDimXpertAngularUnitTolValue (radians; get-only, see below)
)


_PREF_OPT_NONE = 0  # swDetailingNoOptionSpecified


_METERS_PER_INCH = 0.0254


@_telemetry.traced("part.block_tolerances")
def apply_block_tolerances(adapter: Any, *, unit: DrawingUnit = "mm") -> None:
    """Stamp the title-block general tolerances as DimXpert block-tolerance doc
    properties on the active part, so the SLDPRT's MBD metadata matches what the
    drawing title block states.

    Probe-verified on this seat (3DEXPERIENCE R2026x, 2026-07-13): the method and
    the linear Tolerance 1/2 VALUES set fine, but the decimals prefs (405/406) and
    the angular value (126) reject every write (``SetUserPreference*`` returns
    False under both int encodings, options 0-3, before/after rebuild, on a saved
    doc) despite the API help documenting them settable, so they are get-only in practice.
    The get-only prefs therefore ride the seat's default part TEMPLATE, which
    makes the template a build prerequisite: it must carry the wanted decimals
    split (Tol1=2dp, Tol2=3dp, the stock default) and the title-block angular
    value (set by hand in the .prtdot). This stamps what it can and RAISES on any
    failure (a rejected settable write OR get-only drift). Drift must fail, not
    warn: the template is not a cache-key input, so a drifted seat would publish
    parts whose DimXpert metadata disagrees with title_block.yaml into the shared
    remote cache under the same key as a correct seat.

    ``unit`` is the part's sheet (``part_drawing_unit``), so an inch part's
    DimXpert block matches its ``±.01`` / ``±.005`` title block.
    """
    import _config

    model = adapter.currentModel
    ext = _read_member(model, "Extension")
    lin2 = (
        float(_config.title_block("linear_2pl", unit=unit)["value_in"])
        * _METERS_PER_INCH
    )
    lin3 = (
        float(_config.title_block("linear_3pl", unit=unit)["value_in"])
        * _METERS_PER_INCH
    )
    ang = math.radians(float(_config.title_block("angular", unit=unit)["value_deg"]))
    sets = [
        (
            "DimXpert method=block",
            ext.SetUserPreferenceInteger,
            _PREF_DIMXPERT_METHOD,
            0,
        ),
        (
            "DimXpert tol1 (.xx) value",
            ext.SetUserPreferenceDouble,
            _PREF_TOL1_VALUE,
            lin2,
        ),
        (
            "DimXpert tol2 (.xxx) value",
            ext.SetUserPreferenceDouble,
            _PREF_TOL2_VALUE,
            lin3,
        ),
    ]
    for label, setter, pref, value in sets:
        if not adapter._attempt(
            lambda: setter(pref, _PREF_OPT_NONE, value), default=False
        ):
            raise RuntimeError(f"{label} write rejected (pref {pref})")
    _telemetry.success("DimXpert block tolerances stamped")
    drift = []
    if ext.GetUserPreferenceInteger(_PREF_TOL1_DECIMALS, _PREF_OPT_NONE) != 2:
        drift.append("tol1 decimals != 2")
    if ext.GetUserPreferenceInteger(_PREF_TOL2_DECIMALS, _PREF_OPT_NONE) != 3:
        drift.append("tol2 decimals != 3")
    got_ang = ext.GetUserPreferenceDouble(_PREF_ANGULAR_VALUE, _PREF_OPT_NONE)
    if abs(got_ang - ang) > 1e-9:
        drift.append(f"angular {math.degrees(got_ang):g}° != {math.degrees(ang):g}°")
    if drift:
        raise RuntimeError(
            "DimXpert block-tolerance drift on get-only prefs -- the seat's default "
            "part template must carry these (open the default .prtdot, set Document "
            "Properties > DimXpert accordingly, save), else this seat would publish "
            f"metadata-drifted parts into the shared cache: {'; '.join(drift)}"
        )


# Document summary metadata (File > Properties > Summary, also what Windows
# Explorer shows). swSummInfoTitle=0, swSummInfoAuthor=2 (swSummInfoField_e).
_SUMMARY_TITLE = 0


_SUMMARY_AUTHOR = 2


PROJECT_AUTHOR = "Pedro Paulo Vezza Campos"


@_telemetry.traced("part.summary_info")
def apply_summary_info(adapter: Any, *, title: str, model: Any = None) -> None:
    """Write and read-verify the document summary Title + Author.

    Same early-bound split as the drawing summary stamper: SummaryInfo is a
    property, so early binding exposes the getter as ``SummaryInfo(field)`` and
    the setter as ``SetSummaryInfo(field, value)``.  ``model`` defaults to the
    active document, like ``apply_custom_properties``.
    """
    model = _early_bound(adapter.currentModel if model is None else model, "IModelDoc2")
    for summary_field, value in (
        (_SUMMARY_TITLE, title),
        (_SUMMARY_AUTHOR, PROJECT_AUTHOR),
    ):
        model.SetSummaryInfo(summary_field, value)
        if model.SummaryInfo(summary_field) != value:
            raise RuntimeError(
                f"summary field {summary_field} did not persist ({value!r})"
            )
    _telemetry.success(
        f"summary info stamped (Title={title!r}, Author={PROJECT_AUTHOR!r})"
    )
