"""Offline contracts for the MHA-PD-VN-63 transgear pivot spring (McMaster 9715K43)."""

from __future__ import annotations

import contextlib
import math
from pathlib import Path
from types import SimpleNamespace

import pytest

import _config
import build_pd_vn_transgear_pivot_spring as part
import pd_vn_transgear_pivot_spring_spec as spec
from _drawing_registry import DRAWINGS_BY_NAME
from _drawing_types import DRAWING_TEMPLATES
from _fastener_catalog import FASTENERS
from _test_stock_recipes import discovered_recipes
from diagnostics import diag_build_9715K43 as recipe

STEM = "pd-vn-transgear-pivot-spring"
IN = 25.4
LBF = 4.4482216


def test_catalogue_row_is_the_registered_mcmaster_disc_spring() -> None:
    row = _config.parts(STEM)
    stock = FASTENERS[STEM]
    assert part.SPEC is stock
    assert stock.skus == tuple(row["supplier_skus"]) == (spec.SKU,) == ("9715K43",)
    assert stock.supplier == row["supplier"] == "McMaster-Carr"
    assert stock.stock_name == row["stock_name"] == "Curved Disc Spring"
    assert stock.material == row["material"] == part.MATERIAL
    assert row["number"] == "MHA-PD-VN-63"
    assert int(row["quantity"]) == spec.COUNT == 1
    metadata = discovered_recipes()[spec.SKU]
    assert metadata.module == recipe.__name__
    assert getattr(recipe, metadata.callable_name) is recipe.build_9715K43
    assert metadata.threaded is False


def test_spec_carries_the_live_catalogue_facts() -> None:
    """mcmaster.com/9715K43, read live 2026-10-02."""
    assert spec.ID == pytest.approx(0.200 * IN)
    assert spec.OD == pytest.approx(0.423 * IN)
    assert spec.THICKNESS == pytest.approx(0.0113 * IN)
    assert spec.FREE_HEIGHT == pytest.approx(0.047 * IN)
    assert spec.WORKING_HEIGHT == pytest.approx(0.027 * IN)
    assert spec.WORKING_DEFLECTION == pytest.approx(0.020 * IN)
    assert spec.WORKING_LOAD_N == pytest.approx(9.0 * LBF)
    assert spec.RATE_N_PER_MM == pytest.approx(9.0 * LBF / (0.020 * IN))
    # Default models the installed spring at the nominal room under the head:
    # loaded, but never past the rated working deflection.
    assert spec.MODEL_HEIGHT == spec.INSTALLED_HEIGHT == pytest.approx(0.80)
    assert spec.WORKING_HEIGHT <= spec.MODEL_HEIGHT < spec.FREE_HEIGHT
    assert (spec.FREE_HEIGHT - spec.MODEL_HEIGHT) * spec.RATE_N_PER_MM == (
        pytest.approx(31.0, abs=0.05)
    )
    # "For 0.190" shaft": the bore clears the size it is sold for.
    assert spec.ID > 0.190 * IN


@pytest.mark.parametrize("height", [spec.MODEL_HEIGHT, spec.FREE_HEIGHT])
def test_curved_arch_hits_contact_points_and_crest(height: float) -> None:
    """The concentric cylindrical arch sits on y = 0 at +/-OD/2 and crests at y = height."""
    r_inner, r_outer, center_y = spec.arch_geometry(height)
    assert r_outer - r_inner == pytest.approx(spec.THICKNESS)
    # Crest at u = 0: outer arc reaches height, inner arc is THICKNESS below it.
    assert center_y + r_outer == pytest.approx(height)
    assert center_y + r_inner == pytest.approx(height - spec.THICKNESS)
    # Two outer-rim contact points at u = +/-OD/2 sit on the bearing plane y = 0.
    r_o = spec.OD / 2.0
    assert center_y + math.sqrt(r_inner**2 - r_o**2) == pytest.approx(0.0, abs=1e-12)
    # Blank margin stays well within the inner arc radius.
    assert r_o + spec.ARCH_BLANK_MARGIN < r_inner


def test_curved_disc_volume_exceeds_flat_washer_slightly_and_grows_with_bow() -> None:
    """The curved shell is slightly thicker axially (1/cos theta) than a flat washer."""
    flat = math.pi / 4.0 * (spec.OD**2 - spec.ID**2) * spec.THICKNESS
    installed = spec.spring_volume(spec.MODEL_HEIGHT)
    free = spec.spring_volume(spec.FREE_HEIGHT)
    assert flat < installed < free
    assert installed == pytest.approx(flat, rel=0.02)
    assert free == pytest.approx(flat, rel=0.04)
    assert spec.spring_volume() == pytest.approx(installed)


class _Recorder:
    """A fake SolidWorks that records every call a recipe makes."""

    def __init__(self) -> None:
        self.events: list[tuple] = []
        self._counter = 0

    def _next(self, prefix: str) -> SimpleNamespace:
        self._counter += 1
        return SimpleNamespace(data=f"{prefix}_{self._counter}")

    def log(self, name: str, args=(), kwargs=None) -> None:
        self.events.append((name, tuple(args), dict(kwargs or {})))

    def create_sketch(self, *args):
        self.log("create_sketch", args)
        return "ok"

    def exit_sketch(self, *args):
        self.log("exit_sketch", args)
        return "ok"

    def add_arc(self, *args):
        self.log("add_arc", args)
        return self._next("Arc")

    def add_line(self, *args):
        self.log("add_line", args)
        return self._next("Line")

    def add_sketch_constraint(self, *args):
        self.log("add_sketch_constraint", args)
        return "ok"

    def add_sketch_dimension(self, *args):
        self.log("add_sketch_dimension", args)
        return "ok"

    def create_extrusion(self, *args):
        self.log("create_extrusion", args)
        return "ok"

    def create_cut_extrude(self, *args):
        self.log("create_cut_extrude", args)
        return "ok"


def _record(monkeypatch) -> list[tuple]:
    adapter = _Recorder()

    class _Dims:
        def __init__(self) -> None:
            self.recorded: list[str | None] = []

        def record(self, name: str | None) -> None:
            self.recorded.append(name)

        def apply(self, _adapter, feature: str) -> None:
            adapter.log("dims.apply", (feature, tuple(self.recorded)))

    def add_line_chain(_adapter, points, **kwargs):
        adapter.log("add_line_chain", (tuple(points),), kwargs)
        return [f"ChainLine_{i}" for i in range(len(points))]

    def define_rectilinear_chain(_adapter, _lines, _points, **kwargs):
        adapter.log("define_rectilinear_chain", (), {"label": kwargs.get("label")})

    def define_circle(_adapter, cx, cy, r, label, **kwargs):
        adapter.log("define_circle", (cx, cy, r, label), {"names": kwargs.get("names")})

    def dimension_between(_adapter, e1, e2, kind, value, label):
        adapter.log("dimension_between", (e1, e2, kind, value, label))

    def volume_check(_adapter, label, expected, tol):
        adapter.log("volume_check", (label, expected, tol))
        return expected

    @contextlib.contextmanager
    def no_inference(_adapter):
        adapter.log("no_inference_enter")
        yield
        adapter.log("no_inference_exit")

    monkeypatch.setattr(
        recipe,
        "check",
        lambda _label, res: res.data if hasattr(res, "data") else res,
    )
    monkeypatch.setattr(recipe, "SketchDims", _Dims)
    monkeypatch.setattr(recipe, "ensure_fully_defined", lambda _a, name: adapter.log("fully_defined", (name,)))
    monkeypatch.setattr(
        recipe, "name_last_feature", lambda _a, name: adapter.log("name", (name,))
    )
    monkeypatch.setattr(recipe, "volume_check", volume_check)
    monkeypatch.setattr(recipe, "add_line_chain", add_line_chain)
    monkeypatch.setattr(recipe, "define_rectilinear_chain", define_rectilinear_chain)
    monkeypatch.setattr(recipe, "define_circle", define_circle)
    monkeypatch.setattr(recipe, "dimension_between", dimension_between)
    monkeypatch.setattr(recipe, "no_sketch_inference", no_inference)
    recipe.build_9715K43(adapter)
    return adapter.events


def test_recipe_builds_single_axis_curved_disc_spring(monkeypatch) -> None:
    calls = _record(monkeypatch)
    sketches = [c[1][0] for c in calls if c[0] == "create_sketch"]
    assert sketches == ["Right", "Top", "Top"]
    arcs = [c[1] for c in calls if c[0] == "add_arc"]
    assert len(arcs) == 2
    r_inner, r_outer, center_y, x_ext, y_inner, y_outer = recipe.arch_profile_points(
        spec.MODEL_HEIGHT
    )
    assert arcs[0] == pytest.approx((0.0, center_y, x_ext, y_inner, -x_ext, y_inner))
    assert arcs[1] == pytest.approx((0.0, center_y, x_ext, y_outer, -x_ext, y_outer))
    assert [c[1][0] for c in calls if c[0] == "name"] == [
        "SpringArchProfile",
        "SpringArchBlank",
        "SpringOuterTrimProfile",
        "SpringOuterTrim",
        "SpringBoreProfile",
        "SpringBody",
    ]
    arch_apply = next(c for c in calls if c[0] == "dims.apply" and c[1][0] == "SpringArchProfile")
    assert set(recipe.ARCH_DIMENSION_NAMES) <= set(arch_apply[1][1])
    (extrude,) = [c for c in calls if c[0] == "create_extrusion"]
    assert extrude[1][0].both_directions is True
    assert extrude[1][0].depth == pytest.approx(spec.OD + 2.0 * spec.ARCH_BLANK_MARGIN)
    cuts = [c[1][0] for c in calls if c[0] == "create_cut_extrude"]
    assert len(cuts) == 2
    assert all(cut.depth == pytest.approx(10.0) and cut.both_directions for cut in cuts)
    (volume,) = [c for c in calls if c[0] == "volume_check"]
    assert volume[1][1] == pytest.approx(spec.spring_volume(spec.MODEL_HEIGHT))


def test_standalone_recipe_run_is_catalog_only(monkeypatch, tmp_path) -> None:
    """No vendor model: the standalone run builds the recipe and saves it
    under the reference directory, never entering the replica path."""
    from diagnostics import diag_mcmaster_lib as lib

    assert not hasattr(recipe, "replica_main")
    saved: list[str] = []
    built: list = []

    class _Adapter:
        def create_part(self):
            return "ok"

        def save_file(self, path):
            saved.append(path)
            return "ok"

    def fake_recipe(adapter, truth=None):
        built.append(adapter)

    def no_views(_adapter, _stem):
        return {}

    def no_close(_adapter):
        return None

    monkeypatch.setattr(recipe, "check", lambda *a, **k: True)
    monkeypatch.setattr(recipe, "build_9715K43", fake_recipe)
    monkeypatch.setattr(lib, "OUT_DIR", tmp_path)
    monkeypatch.setattr(lib, "assert_seat_sketch_baseline", lambda *a: None)
    monkeypatch.setattr(lib, "mass_properties", lambda _a: {"volume_mm3": 20.3})
    monkeypatch.setattr(lib, "export_views", no_views)
    monkeypatch.setattr(lib, "close_all", no_close)
    adapter = _Adapter()
    artefacts = recipe.build_catalog(adapter)
    assert built == [adapter]
    assert saved == [str((tmp_path / f"{spec.SKU}-catalog.SLDPRT").resolve())]
    assert artefacts["sldprt"] == str(tmp_path / f"{spec.SKU}-catalog.SLDPRT")


def test_no_vendor_model_is_tracked() -> None:
    root = Path(__file__).resolve().parents[2]
    assert not list(root.glob(f"cad/references/**/{spec.SKU}*.SLDPRT"))


def test_purchased_sheet_documents_the_built_part() -> None:
    import draw_pd_vn_transgear_pivot_spring as drawing

    sheet = DRAWINGS_BY_NAME["pd_vn_transgear_pivot_spring"]
    assert drawing.SPEC is sheet
    assert sheet.script.is_file()
    assert sheet.source_kind == "part"
    assert sheet.source.stem == part.PART_NAME == sheet.artifact_stem
    assert sheet.layout in DRAWING_TEMPLATES


def test_installation_lives_in_the_assembly_steps_not_on_the_sheet() -> None:
    assert "installation_notes" not in _config.parts(STEM)


def test_the_sheet_dimensions_as_supplied_views_with_no_footer_sizes(monkeypatch) -> None:
    """All four catalogue sizes sit natively on Front/Top in AS SUPPLIED STOCK;
    no SUPPLIER OPERATING DATA lines appear in the footer."""
    import draw_pd_vn_transgear_pivot_spring as drawing

    assert not hasattr(drawing, "SUPPLIER_DATA")
    assert drawing.CONFIGURATION == spec.SUPPLIER_STOCK_CONFIGURATION
    assert drawing.VIEW_DIMENSIONS == {
        "*Front": ("SupplierID", "SupplierOD"),
        "*Top": ("SupplierFreeHeight", "SupplierThickness"),
    }
    assert set(drawing.SUPPLIER_MARGINS) == {"*Front", "*Top"}

    seen = {}

    def capture(*_args, **kwargs):
        seen.update(kwargs)
        return {}

    monkeypatch.setattr(drawing, "build_purchased_fastener_drawing", capture)
    drawing.build(None)
    assert seen["item"] == "CURVED DISC SPRING"
    assert seen["configuration"] == spec.SUPPLIER_STOCK_CONFIGURATION
    assert "supplier_data" not in seen
    assert callable(seen["supplier_dimensions"])
    assert seen["supplier_margins"] == drawing.SUPPLIER_MARGINS
    assert seen["settled_checks"] == []
