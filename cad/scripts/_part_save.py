"""Part saving, STL/image export and view housekeeping.

Separate module so edits affect only recipes that use this scope.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import _telemetry
from _check import check, log
from _com import _early_bound
from _custom_properties import apply_custom_properties
from _part_properties import (
    apply_block_tolerances,
    apply_summary_info,
    part_drawing_unit,
    part_properties,
)
from _paths import DEFAULT_VIEWS, OUT_PNG, OUT_SLDPRT, OUT_STL
from _preferences import STL_EXPORT_PREFERENCES, enforce_preferences
from _rebuild import rebuild_stale_configurations

_ROUTINE_PART_VIEWS = frozenset(
    (
        "front",
        "back",
        "left",
        "right",
        "top",
        "bottom",
        "isometric",
        "trimetric",
        "dimetric",
    )
)


@_telemetry.traced("export.stl")
def export_part_stl(adapter: Any, out_path: Path) -> None:
    """Write the active part's fine binary STL (mm, model origin) to ``out_path``.

    Emitted during part builds so assembly builds can read ``stl_bbox_mm``
    without needing a pre-existing assembly manifest. Export preferences are
    enforced via :func:`enforce_preferences` (not saved and restored) so
    watchdog ``os._exit`` aborts cannot strand mutated STL settings.
    """
    enforce_preferences(adapter, STL_EXPORT_PREFERENCES)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    # Delete any prior STL first so a failed SaveAs3 (locked target, export
    # error) cannot leave a stale file that the existence check below would
    # accept as a fresh export (codex review #10). SaveAs3's return is not a
    # reliable success flag here (it yields 0 on a successful write), so the
    # post-delete "file exists" check is the real gate.
    if out_path.exists():
        out_path.unlink()
    rc = adapter._attempt(lambda: adapter.currentModel.SaveAs3(str(out_path), 0, 0))
    if not out_path.exists():
        raise RuntimeError(
            f"STL export produced no file (SaveAs3 rc={rc!r}): {out_path}"
        )
    _telemetry.success(
        f"export STL -> {out_path.name} ({out_path.stat().st_size / 1e6:.1f} MB)"
    )


_SW_DISPLAY_ANNOTATIONS = 31  # swUserPreferenceToggle_e.swDisplayAnnotations
_SW_DETAILING_NO_OPTION = 0  # swUserPreferenceOption_e.swDetailingNoOptionSpecified


@contextmanager
def _model_annotations_hidden(adapter: Any, part_name: str) -> Iterator[None]:
    """Hide part-owned PMI annotations during image export, then restore (#1047).

    Must run only after the final ``.SLDPRT`` save so drawings still import all
    part-owned PMI cleanly.
    """
    model = _early_bound(adapter.currentModel, "IModelDoc2")
    extension = _early_bound(model.Extension, "IModelDocExtension")
    toggle = (_SW_DISPLAY_ANNOTATIONS, _SW_DETAILING_NO_OPTION)
    previous = bool(extension.GetUserPreferenceToggle(*toggle))
    extension.SetUserPreferenceToggle(*toggle, False)
    if bool(extension.GetUserPreferenceToggle(*toggle)):
        raise RuntimeError(
            f"{part_name} render: model annotations are still displayed"
        )
    primary: BaseException | None = None
    try:
        yield
    except BaseException as exc:
        primary = exc
        raise
    finally:
        try:
            extension.SetUserPreferenceToggle(*toggle, previous)
            if primary is None and bool(extension.GetUserPreferenceToggle(*toggle)) != previous:
                raise RuntimeError(
                    f"{part_name} render: model annotations did not restore to "
                    f"displayed={previous}"
                )
        except BaseException as cleanup_exc:
            if primary is None:
                raise
            primary.add_note(
                f"failed to restore model annotations to displayed={previous}: {cleanup_exc!r}"
            )


@_telemetry.traced("export.part_images", label_param="part_name")
def save_part_and_images(
    adapter: Any,
    part_name: str,
    views: Iterable[str] = DEFAULT_VIEWS,
    *,
    allowed_shown: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Save the part to ``cad/out/sldprt``, its STL to ``cad/out/stl`` (the
    assembly build reads it for mirror placement), and PNG views to
    ``cad/out/png``.

    The creating helpers hide the planes, axes, points and curves they make;
    the save fails if anything still shows, including any sketch not listed in
    ``allowed_shown`` (``reference_visibility_allowances``)."""
    from _visibility import assert_reference_geometry_hidden
    assert_reference_geometry_hidden(adapter, part_name, allowed_shown)
    OUT_SLDPRT.mkdir(parents=True, exist_ok=True)
    part_path = (OUT_SLDPRT / f"{part_name}.SLDPRT").resolve()
    set_isometric_view(adapter)  # save on isometric so the .SLDPRT opens isometric
    check(f"save_file -> {part_path}", adapter.save_file(str(part_path)))

    png_dir = OUT_PNG / part_name
    png_dir.mkdir(parents=True, exist_ok=True)
    views = list(views)
    _prune_stale_part_views(png_dir, part_name, views)
    apply_block_tolerances(adapter, unit=part_drawing_unit(part_name))
    properties = part_properties(part_name)
    apply_custom_properties(adapter, properties)
    # The drawing template's PART cell resolves the linked model's document
    # summary Title, not its same-named custom property. Keep both identities
    # sourced from part_properties (the slug) so the two cannot split.
    apply_summary_info(adapter, title=properties["Title"])
    rebuild_stale_configurations(adapter, part_name)
    check(
        f"re-save with properties -> {part_path}",
        adapter.save_file(str(part_path)),
    )

    stl_path = (OUT_STL / f"{part_name}.STL").resolve()
    export_part_stl(adapter, stl_path)

    artefacts = {"part": str(part_path), "stl": str(stl_path)}
    if views:
        with _model_annotations_hidden(adapter, part_name):
            for view in views:
                img_path = (png_dir / f"{part_name}_{view}.png").resolve()
                check(
                    f"export_image {view}",
                    adapter.export_image(
                        {
                            "file_path": str(img_path),
                            "format_type": "png",
                            "width": 1600,
                            "height": 1000,
                            "view_orientation": view,
                        }
                    ),
                )
                artefacts[view] = str(img_path)
    return artefacts


def _prune_stale_part_views(
    png_dir: Path, part_name: str, views: Iterable[str]
) -> None:
    """Remove obsolete routine views without deleting configuration renders."""
    requested = {f"{part_name}_{view}.png" for view in views}
    for view in _ROUTINE_PART_VIEWS:
        stale = png_dir / f"{part_name}_{view}.png"
        if stale.name not in requested:
            stale.unlink(missing_ok=True)


def set_isometric_view(adapter: Any) -> None:
    """Orient the active document to standard Isometric (``swIsometricView`` = 7) and zoom to fit.

    Called after document creation and before saving so ``.SLDPRT``/``.SLDASM``
    files open isometric; runs after :func:`remap_front_to_machine_front` on the
    top assembly. Best-effort on empty documents.
    """
    SW_ISOMETRIC = 7  # swStandardViews_e.swIsometricView
    model = _early_bound(adapter.currentModel, "IModelDoc2")
    if model is None:
        return
    adapter._attempt(lambda: model.ShowNamedView2("", SW_ISOMETRIC), default=None)
    adapter._zoom_to_fit(model)
    log("view set to isometric")
