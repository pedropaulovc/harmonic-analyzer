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
    assert spec.MODEL_HEIGHT == spec.INSTALLED_HEIGHT == pytest.approx(0.7912)
    assert spec.WORKING_HEIGHT <= spec.MODEL_HEIGHT < spec.FREE_HEIGHT
    assert (spec.FREE_HEIGHT - spec.MODEL_HEIGHT) * spec.RATE_N_PER_MM == (
        pytest.approx(31.7, abs=0.05)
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
    assert not hasattr(spec, "SUPPLIER_REFERENCE_PRECISION")
    assert spec.SUPPLIER_DRAWING_PRECISION["ID"] == 3


def test_save_supplier_reference_part_reopens_before_stock_configuration(monkeypatch) -> None:
    """Derived configurations must be authored on the reopened saved part, never
    on the authoring document (_simplified_part.py rule)."""
    events: list[tuple[str, object]] = []
    adapter = SimpleNamespace(
        open_model=lambda path: events.append(("open_model", path)) or "ok"
    )

    monkeypatch.setattr(
        part,
        "_add_transformed_supplier_references",
        lambda _a: events.append(("add_refs", None)),
    )
    monkeypatch.setattr(
        part,
        "_assert_spring_z_span",
        lambda _a, h, *, label: events.append(("z_span", (h, label))),
    )
    monkeypatch.setattr(
        part,
        "save_part_and_images",
        lambda _a, name: events.append(("save_part_and_images", name)) or {"part": "saved.SLDPRT"},
    )
    monkeypatch.setattr(part, "_close_part", lambda _a: events.append(("close", None)))
    monkeypatch.setattr(part, "check", lambda label, res: events.append(("check", label)) or res)
    monkeypatch.setattr(
        part, "_add_stock_configuration", lambda _a: events.append(("add_stock_config", None))
    )
    monkeypatch.setattr(
        part,
        "persist_configurations_in_place",
        lambda _a, name: events.append(("persist", name)),
    )
    monkeypatch.setattr(
        part,
        "assert_saved_configurations_regenerate",
        lambda _a, name: events.append(("assert_regen", name)),
    )

    artefacts = part._save_supplier_reference_part(adapter, part.PART_NAME)
    assert artefacts == {"part": "saved.SLDPRT"}
    names = [name for name, _ in events]
    assert names == [
        "add_refs",
        "z_span",
        "save_part_and_images",
        "close",
        "open_model",
        "check",
        "add_stock_config",
        "persist",
        "close",
        "open_model",
        "check",
        "assert_regen",
    ]


def test_settled_reacquires_live_views_and_proves_source_identity(monkeypatch) -> None:
    """settled() must iterate live views via iter_views() and verify every
    dimension through _assert_dimension_source."""
    import draw_pd_vn_transgear_pivot_spring as drawing

    def _make_ann(name: str, expected_mm: float):
        tol = SimpleNamespace(Type=0)
        native = SimpleNamespace(
            Name=name,
            FullName=f"{name}@{drawing._DIMENSION_OWNER[name]}@part",
            Tolerance=tol,
            GetSystemValue3=lambda _opt, _cfg: (expected_mm / 1000.0,),
        )
        display = SimpleNamespace(
            LeaderVisibility=drawing._LEADER_LINE_NONE,
            GetDimension2=lambda _i: native,
            GetAnnotation=lambda: ann,
        )
        ann = SimpleNamespace(
            name=name,
            GetType=lambda: 4,
            GetSpecificAnnotation=lambda: display,
        )
        return ann, display, native

    class _FakeView:
        def __init__(self, view_name_str: str, orientation: str, anns: list):
            self.view_name_str = view_name_str
            self.orientation = orientation
            self.config = drawing.CONFIGURATION
            self.source = "part.SLDPRT"
            self.anns = list(anns)
            self.ScaleRatio = (4, 1)

        def GetOrientationName(self):
            return self.orientation

        def GetDisplayDimensionCount(self):
            return len(self.anns)

        def GetAnnotations(self):
            return tuple(self.anns)

    front_items = [
        _make_ann("SupplierID", spec.ID),
        _make_ann("SupplierOD", spec.OD),
    ]
    top_items = [
        _make_ann("SupplierFreeHeight", spec.FREE_HEIGHT),
        _make_ann("SupplierThickness", spec.THICKNESS),
    ]
    live_views = {
        "*Front": _FakeView("Drawing View1", "*Front", [a for a, _, _ in front_items]),
        "*Top": _FakeView("Drawing View2", "*Top", [a for a, _, _ in top_items]),
        "*Right": _FakeView("Drawing View3", "*Right", []),
        "*Isometric": _FakeView("Drawing View4", "*Isometric", []),
    }
    # Pre-rebuild dict uses distinct objects so settled() proves live reacquisition.
    initial_views = {
        k: _FakeView(v.view_name_str, v.orientation, v.anns)
        for k, v in live_views.items()
    }

    source_calls: list[tuple[str, str, object]] = []

    monkeypatch.setattr(drawing, "_early_bound", lambda obj, _iface: obj)
    monkeypatch.setattr(
        drawing,
        "_binding",
        lambda _a, v: (v.view_name_str, v.source, v.config),
    )
    monkeypatch.setattr(drawing, "iter_views", lambda _a: tuple(live_views.values()))
    monkeypatch.setattr(drawing, "view_name", lambda _a, v: v.view_name_str)
    monkeypatch.setattr(drawing, "model_point_in_view", lambda *_a, **_k: (0.1, 0.1))
    monkeypatch.setattr(
        drawing,
        "curate_view_dimensions",
        lambda _a, v, *, keep, **_k: [a for a in v.anns if a.name in keep],
    )
    monkeypatch.setattr(drawing, "dimension_name", lambda _a, a: a.name)
    monkeypatch.setattr(drawing, "supplier_reference_dimension", lambda _a, d, **_k: d)
    monkeypatch.setattr(drawing, "_place_front_diameter_texts", lambda *_a, **_k: None)
    monkeypatch.setattr(drawing, "_blacken_reference_segments", lambda *_a, **_k: None)
    monkeypatch.setattr(
        drawing, "assert_supplier_reference_dimension", lambda *_a, **_k: None
    )
    monkeypatch.setattr(
        drawing,
        "_assert_dimension_source",
        lambda _a, view, _disp, *, name, feature: source_calls.append(
            (name, feature, view)
        ),
    )

    settled = drawing.annotate_pivot_spring(object(), initial_views)
    settled()
    assert {(n, f) for n, f, _v in source_calls} == {
        ("SupplierID", "SupplierPlanRef"),
        ("SupplierOD", "SupplierPlanRef"),
        ("SupplierFreeHeight", "SupplierHeightRef"),
        ("SupplierThickness", "SupplierHeightRef"),
    }
    assert all(v in live_views.values() for _n, _f, v in source_calls)
    assert all(v not in initial_views.values() for _n, _f, v in source_calls)

    # Corrupting a live view's configuration must fail even when initial_views is untouched.
    live_views["*Front"].config = "Default"
    with pytest.raises(RuntimeError, match="settled view changed"):
        settled()
    live_views["*Front"].config = drawing.CONFIGURATION

    # Dropping a live view must fail.
    dropped = live_views.pop("*Right")
    with pytest.raises(RuntimeError, match="settled view 'Drawing View3' missing"):
        settled()
    live_views["*Right"] = dropped

    # Showing a diametral leader line on Front must fail.
    front_items[0][1].LeaderVisibility = 0
    with pytest.raises(RuntimeError, match="diametral leader line"):
        settled()
    front_items[0][1].LeaderVisibility = drawing._LEADER_LINE_NONE

    # Gaining a native tolerance must fail.
    top_items[0][2].Tolerance.Type = 2
    with pytest.raises(RuntimeError, match="gained a tolerance"):
        settled()
