"""Offline drawing requirements, exact datum domains and raw STEP binding."""

from __future__ import annotations

import ast
import builtins
from collections import Counter
from dataclasses import replace
import hashlib
import importlib
import importlib.util
import math
import sys
import tomllib
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
import yaml

import export_features as exporter
import ch_pivot_shaft_spec as shaft
import ch_rocker_arm_notes as rocker_notes
import ch_rocker_arm_spec as rocker
import _rocker_interface as rocker_interface
import dt_cone_pivot_post_spec as cone
import rocker_bank_layout as bank
from _export_feature_faces import FeatureFaceError
from _test_feature_bundles import IdSelector, bind_manifest, rewrite_step, write_bundle
from _feature_requirements import discover_parts, metadata_for, requirements_for, source_tree
from _gtol_face import FaceGeometry
from _hole_spec import drill_process
from _printed_tolerance import drilled_oversize_mm, edge_break_radius_mm, printed_band_mm


def _fresh_draw(monkeypatch, stem: str):
    import _session
    from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter

    def refuse(*_args, **_kwargs):
        pytest.fail("drawing import attempted a SolidWorks session or output write")

    monkeypatch.setattr(_session, "run_build", refuse)
    monkeypatch.setattr(PyWin32Adapter, "__init__", refuse)
    monkeypatch.setattr(PyWin32Adapter, "connect", refuse)
    monkeypatch.setattr(Path, "write_bytes", refuse)
    monkeypatch.setattr(Path, "write_text", refuse)
    name = f"draw_{stem}"
    path = exporter.REPO / "cad" / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    return module


def _step(tmp_path: Path, stem: str, **shape) -> tuple[Path, dict]:
    """The bundle STEP, each member's STEP beside it, their inventories, and
    the selectors that claim the real declarations' features in them."""
    path = tmp_path / stem / f"{stem.replace('_', '-')}.STEP"
    return path, write_bundle(stem, path, **shape)


def _load(path: Path) -> dict:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _plane(
    normal: tuple[float, float, float], point_mm: tuple[float, float, float]
) -> FaceGeometry:
    return FaceGeometry(None, 4001, (*normal, *(v / 1000 for v in point_mm)), normal, ())


def _owners(stem: str, geometry: FaceGeometry) -> list[str]:
    return [
        feature for feature, selectors in exporter.feature_selectors(stem).items()
        if any(selector.matches(geometry) for selector in selectors)
    ]


def test_adding_a_draw_declaration_is_discovered_without_importing(tmp_path: Path) -> None:
    path = tmp_path / "draw_synthetic_part.py"
    original = (
        "from _feature_requirements import requirement\n"
        "from _gtol_cylinder import CylinderFace\n"
        "raise RuntimeError('discovery must not import this drawing')\n"
        "TEXT = \"requirement('not_a_declaration')\"\n"
        "def drawing_helper():\n"
        "    requirement('not_module_level', kind='hole', faces=(CylinderFace(5.0),),\n"
        "                requirements=('dia',), fields={'dia': ([4.9, 5.1], ('BORE_DIA',))})\n"
    )
    path.write_text(original, encoding="utf-8")
    assert discover_parts(tmp_path) == ()
    path.write_text(
        original
        + "BORE = requirement('bore', kind='hole', faces=(CylinderFace(5.0),),\n"
        + "                   requirements=('dia',), fields={'dia': ([4.9, 5.1], ('BORE_DIA',))})\n",
        encoding="utf-8",
    )
    assert discover_parts(tmp_path) == ("synthetic_part",)
    assert "draw_synthetic_part" not in sys.modules


@pytest.mark.parametrize("source", [
    "requirement('unbound')",
    "import unrelated\nunrelated.requirement('wrong_module')",
    "from unrelated import requirement\nrequirement('wrong_import')",
    "from _feature_requirements import part_metadata as requirement\nrequirement('wrong_api')",
    "from _feature_requirements import requirement\nrequirement = lambda *args: None\nrequirement('rebound')",
    "from _feature_requirements import requirement\nif condition:\n    requirement = None\nrequirement('possibly_rebound')",
    "while condition:\n    from _feature_requirements import requirement\nrequirement('unbound_after_loop')",
    "try:\n    from _feature_requirements import requirement\nexcept ImportError:\n    requirement('unbound_in_handler')",
    "match candidate:\n    case 1:\n        from _feature_requirements import requirement\n    case 2:\n        requirement('unbound_in_other_case')",
    "from _feature_requirements import requirement\nmatch candidate:\n    case {'key': requirement}:\n        requirement('shadowed_by_pattern')",
])
def test_wrong_or_unbound_api_does_not_discover_a_part(tmp_path: Path, source: str) -> None:
    (tmp_path / "draw_not_enrolled.py").write_text(source, encoding="utf-8")
    assert discover_parts(tmp_path) == ()


@pytest.mark.parametrize("source", [
    "from _feature_requirements import requirement as declare\nfor item in things:\n    declare(item)",
    "import _feature_requirements as features\nwith context:\n    features.requirement('bound')",
    "if condition:\n    from _feature_requirements import requirement\n    requirement('bound_in_branch')",
])
def test_import_bound_api_in_module_control_flow_discovers_a_part(tmp_path: Path, source: str) -> None:
    (tmp_path / "draw_enrolled.py").write_text(source, encoding="utf-8")
    assert discover_parts(tmp_path) == ("enrolled",)


def test_source_paths_never_import_draw_spec_or_citation_modules(monkeypatch) -> None:
    importlib.import_module("_buildgraph")

    original_import = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        if name.startswith("draw_") or name.endswith(("_spec", "_notes")):
            pytest.fail(f"source_paths imported a declaration input: {name}")
        return original_import(name, *args, **kwargs)

    def refuse_import_module(name, *_args, **_kwargs):
        pytest.fail(f"source_paths dynamically imported {name}")

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    monkeypatch.setattr(importlib, "import_module", refuse_import_module)
    for stem in exporter.SUPPORTED_PARTS:
        paths = exporter.source_paths(stem)
        assert paths and all(path.is_file() for path in paths), stem
        drawings = {path.name for path in paths if path.name.startswith(("draw_", "_drawing"))}
        if stem in exporter.DECLARED_PARTS:
            assert f"draw_{stem}.py" in drawings, stem
        else:
            # An undeclared bundle reads no drawing, so no drawing edit re-keys it.
            assert not drawings, (stem, drawings)
            assert any(path.name == f"build_{stem}.py" for path in paths), stem


def test_source_paths_cover_unimported_runtime_tuple_sources_and_their_closure(tmp_path: Path, monkeypatch) -> None:
    import _buildgraph

    scripts = tmp_path / "cad" / "scripts"
    scripts.mkdir(parents=True)
    spec_name = "synthetic_spec"
    files = {
        "export_features.py": "",
        "draw_synthetic.py": (
            "from _feature_requirements import requirement, part_metadata\n"
            "raise RuntimeError('source discovery must not execute this')\n"
            "_AUTHORITY = ('unimported_authority', 'PRINTED_NOTE')\n"
            "def _fields():\n"
            "    return {'note': ('printed', (_AUTHORITY,))}\n"
            "requirement('synthetic', fields=_fields())\n"
            "part_metadata(precision_sources=(('unimported_precision', 'PLACES'),))\n"
        ),
        f"{spec_name}.py": "import authority_dependency\nraise RuntimeError('must not import the spec')\n",
        "synthetic_notes.py": "raise RuntimeError('must not import the notes')\n",
        "unimported_authority.py": "import authority_dependency\nPRINTED_NOTE = 'printed'\n",
        "unimported_precision.py": "PLACES = 2\n",
        "authority_dependency.py": "raise RuntimeError('must not import the cited closure')\n",
    }
    for name, content in files.items():
        (scripts / name).write_text(content, encoding="utf-8")
    monkeypatch.setattr(exporter, "__file__", str(scripts / "export_features.py"))
    monkeypatch.setattr(exporter, "CONFIG_DIR", tmp_path / "cad" / "config")
    monkeypatch.setattr(exporter, "SUPPORTED_PARTS", ("synthetic",))
    monkeypatch.setattr(exporter, "DECLARED_PARTS", ("synthetic",))
    with monkeypatch.context() as graph:
        graph.setattr(_buildgraph, "SCRIPTS_DIR", scripts)
        _buildgraph.clear_import_caches()
        try:
            paths = set(exporter.source_paths("synthetic"))
            assert {scripts / name for name in files} <= paths
            for name in ("draw_synthetic", spec_name, "synthetic_notes", "unimported_authority", "unimported_precision", "authority_dependency"):
                assert name not in sys.modules
            (scripts / "unimported_precision.py").unlink()
            with pytest.raises(ValueError, match="missing citation source module: unimported_precision"):
                exporter.source_paths("synthetic")
        finally:
            _buildgraph.clear_import_caches()


def test_source_tree_cache_reads_current_contents_even_at_the_same_path(tmp_path: Path) -> None:
    path = tmp_path / "source.py"
    path.write_text("FIRST = 1\n", encoding="utf-8", newline="\n")
    first = source_tree(path)
    assert source_tree(path) is first
    path.write_text("OTHER = 2\n", encoding="utf-8", newline="\n")
    second = source_tree(path)
    assert second is not first
    assert second.body[0].targets[0].id == "OTHER"
    path.write_bytes(b"OTHER = 2\r\n")
    assert source_tree(path) is not second


def test_assignment_subscript_and_attribute_targets_cannot_hijack_symbol_citations(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "authority.py"
    path.write_text(
        "KEY = 'printed authority'\nTABLE = {}\nTABLE[KEY] = 'not the authority'\n"
        "TABLE.KEY = 'not a declaration'\nFIRST, [SECOND, THIRD] = values\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(exporter, "REPO", tmp_path)
    module = ModuleType("authority")
    module.__file__ = str(path)
    assert exporter._cite(module, "KEY") == ["harmonic-analyzer/authority.py#KEY"]
    assert {"FIRST", "SECOND", "THIRD"} <= exporter._declarations(module).keys()
    path.write_text("\n" + path.read_text(encoding="utf-8"), encoding="utf-8")
    assert exporter._cite(module, "KEY") == ["harmonic-analyzer/authority.py#KEY"]


@pytest.mark.parametrize("stem", exporter.DECLARED_PARTS)
def test_draw_declarations_cite_current_calls_and_declared_sources(stem: str) -> None:
    draw = importlib.import_module(f"draw_{stem}")
    declarations = requirements_for(draw)
    features = exporter.requirement_manifest(stem)["features"]
    path = Path(draw.__file__).resolve()
    relative = path.relative_to(exporter.REPO).as_posix()
    spec = exporter._spec_module(stem)
    for name, declared in declarations.items():
        feature = features[name]
        assert declared.path == path
        call_citation = f"harmonic-analyzer/{relative}#requirement:{name}"
        for field, (value, sources) in declared.fields.items():
            assert feature[field] == (list(value) if isinstance(value, tuple) else value), (stem, name, field)
            citations = set(feature["cite"][field])
            assert call_citation in citations, (stem, name, field, citations)
            for source in sources:
                module, symbol = (
                    (importlib.import_module(source[0]), source[1])
                    if isinstance(source, tuple) else (spec, source)
                )
                assert set(exporter._cite(module, symbol)) <= citations, (stem, name, field, source)
        if declared.precision:
            precision_sources = [
                source for metadata in metadata_for(draw)
                for source in metadata.precision_sources
            ]
            assert precision_sources, (stem, name, "no printed precision authority")
            for source in precision_sources:
                module, symbol = (
                    (importlib.import_module(source[0]), source[1])
                    if isinstance(source, tuple) else (spec, source)
                )
                assert symbol != "__frame__", (stem, name, source)
                assert set(exporter._cite(module, symbol)) <= set(feature["cite"]["precision"]), (stem, name, source)


@pytest.mark.parametrize(
    ("feature_name", "field", "tip_sign"),
    [
        ("top_edge", "radius", None),
        ("top_edge", "radius_nominal", None),
        ("profile_outer", "radial_tip_end", 1),
        ("tip_land_pos_x", "radial_tip_end", 1),
        ("tip_land_neg_x", "radial_tip_end", -1),
    ],
)
def test_rocker_shared_profile_radius_exports_interface_authority(
    feature_name: str, field: str, tip_sign: int | None,
) -> None:
    """Resolve real metadata, not declarations echoed back by a test fake."""
    feature = exporter.requirement_manifest("ch_rocker_arm")["features"][feature_name]
    citations = set(feature["cite"][field])
    assert set(exporter._cite(rocker_interface, "CURVE_RADIUS")) <= citations
    assert citations.isdisjoint(exporter._cite(rocker, "R_TOP"))
    if tip_sign is None:
        assert feature[field] == rocker_interface.CURVE_RADIUS
    else:
        alpha = rocker.TOP_ARC_LEN / (2.0 * rocker_interface.CURVE_RADIUS)
        expected = [
            tip_sign * (rocker_interface.CURVE_RADIUS + rocker.TIP_FACE) * math.sin(alpha),
            rocker_interface.CENTER_Y - (rocker_interface.CURVE_RADIUS + rocker.TIP_FACE) * math.cos(alpha),
        ]
        assert feature[field] == pytest.approx(expected)


@pytest.mark.parametrize("source", ["MISSING_TEST_DIMENSION", ("ch_rocker_arm_spec", "MISSING_TEST_DIMENSION")])
def test_missing_citation_symbol_fails_instead_of_exporting_unsourced_requirements(monkeypatch, source) -> None:
    draw = importlib.import_module("draw_ch_rocker_arm")
    declared = requirements_for(draw)["rod_hole"]
    value, sources = declared.fields["dia"]
    monkeypatch.setitem(declared.fields, "dia", (value, (*sources, source)))
    with pytest.raises(ValueError, match="MISSING_TEST_DIMENSION"):
        exporter.requirement_manifest("ch_rocker_arm")


@pytest.mark.parametrize("sources", [(), ("__frame__",)])
def test_feature_precision_without_explicit_printed_sources_fails(monkeypatch, sources) -> None:
    draw = importlib.import_module("draw_ch_rocker_arm")
    monkeypatch.setattr(
        draw, "_FEATURE_METADATA",
        [replace(metadata, precision_sources=sources) for metadata in metadata_for(draw)],
    )
    with pytest.raises(ValueError, match="precision_sources"):
        exporter.requirement_manifest("ch_rocker_arm")


def _assert_rocker_print_authority() -> None:
    features = exporter.requirement_manifest("ch_rocker_arm")["features"]
    pivot = features["pivot_bore"]
    draw = importlib.import_module("draw_ch_rocker_arm")
    tree = source_tree(Path(draw.__file__))
    dressing = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "_dress_detail_dimensions")
    assignments = {
        target.id: node.value
        for node in ast.walk(dressing) if isinstance(node, ast.Assign)
        for target in node.targets if isinstance(target, ast.Name)
    }
    # Size, then process, then depth (rule 26): F DRILL THRU follows the size
    # (owner ruling 2026-11-24, fit audit question 1).
    suffix = eval(
        compile(ast.Expression(assignments["drill_suffix"]), draw.__file__, "eval"),
        {"drill_process": drill_process, "rocker": rocker},
        {"suffix": ""},
    ).strip()
    assert suffix.removesuffix(" THRU") == pivot["process"].upper(), "pivot process drifted from its native dimension text"
    assert pivot["thru"] and suffix.endswith(" THRU"), "hole end drifted from its native dimension text"
    # Both ends are dimensioned on the views (J and K LAND rows, both tapers,
    # 2X 5.59): the symmetry is cited to those natives, not a mirror note.
    assert features["profile_outer"]["mirror_symmetric"] and "MIRROR" not in rocker_notes.DRAWING_NOTES
    native_text = set(exporter._cite(draw, "_dress_detail_dimensions"))
    for field in ("process", "thru"):
        assert native_text <= set(pivot["cite"][field])
    for source in ("_add_rocker_outline_dimensions", "_dress_detail_dimensions"):
        assert set(exporter._cite(draw, source)) <= set(features["profile_outer"]["cite"]["mirror_symmetric"])


def test_rocker_requirements_match_their_current_printed_authorities() -> None:
    _assert_rocker_print_authority()


def test_changed_process_is_detected_instead_of_accepting_stale_native_text(monkeypatch) -> None:
    draw = importlib.import_module("draw_ch_rocker_arm")
    declared = requirements_for(draw)["pivot_bore"]
    _value, sources = declared.fields["process"]
    monkeypatch.setitem(declared.fields, "process", ("hone", sources))
    with pytest.raises(AssertionError, match="pivot process drifted"):
        _assert_rocker_print_authority()


@pytest.mark.parametrize("stem", exporter.DECLARED_PARTS)
def test_draw_import_registers_declarations_without_starting_solidworks(monkeypatch, stem: str) -> None:
    module = _fresh_draw(monkeypatch, stem)
    assert requirements_for(module), f"{module.__name__}: import did not register declarations"
    assert callable(module.build)


def test_rocker_land_clock_is_the_printed_two_place_basic_nominal(monkeypatch) -> None:
    nominal = 10.516
    monkeypatch.setattr(math, "degrees", lambda _value: nominal)
    _fresh_draw(monkeypatch, "ch_rocker_arm")
    features = exporter.requirement_manifest("ch_rocker_arm")["features"]
    for name in ("tip_land_pos_x", "tip_land_neg_x"):
        assert features[name]["land_angle_nominal_deg"] == nominal
        assert features[name]["precision"]["land_angle_deg"] == 2
        assert features[name]["land_angle_deg"] == round(nominal, 2)
        assert features[name]["dimension_type"] == "basic"


def test_rocker_bands_respect_native_nominals_and_displayed_general_rows() -> None:
    manifest = exporter.requirement_manifest("ch-rocker-arm")
    features = manifest["features"]
    assert manifest["general_tolerances"]["linear_1pl"] == pytest.approx(2.54)
    assert manifest["general_tolerances"]["linear_2pl"] == pytest.approx(0.254)
    assert manifest["general_tolerances"]["linear_3pl"] == pytest.approx(0.127)
    assert features["hub_od"]["dia"] == [9.906, 10.414]
    # #3114: the floating hub, .278 +/-.002.
    assert features["hub_faces"]["length"] == [7.0104, 7.112]
    assert features["hub_faces"]["length_nominal"] == 7.0612
    for name in ("tip_land_pos_x", "tip_land_neg_x"):
        # BASIC: the J↔K profile zone is its band.
        assert features[name]["tip_land"] == rocker.TIP_FACE
        assert features[name]["land_angle_deg"] == round(math.degrees(rocker._ALPHA_TOP), 2)
        assert features[name]["precision"]["land_angle_deg"] == 2
        assert features[name]["dimension_type"] == "basic"
        citations = features[name]["cite"]["land_angle_deg"]
        assert "harmonic-analyzer/cad/config/title_block.yaml:angular.value_deg" not in citations
        assert not any("linear_" in citation for citation in citations)
        assert set(exporter._cite(rocker, "_ALPHA_TOP")) <= set(citations)
        native = set(exporter._cite(importlib.import_module("draw_ch_rocker_arm"), "_dress_detail_dimensions"))
        assert native <= set(citations)
        assert native <= set(features[name]["cite"]["dimension_type"])
        assert native <= set(features[name]["cite"]["top_edge_feature"])
        # Each land's own BASIC LAND row from A (the J row, main-r1 Opus).
        assert features[name]["station"] == rocker.ROD_TIP_X
        assert set(exporter._cite(importlib.import_module("draw_ch_rocker_arm"), "_add_rocker_outline_dimensions")) <= set(features[name]["cite"]["station"])
    assert manifest["material"]["thickness"] == 2.4892
    assert exporter._cite(rocker, "ARM_THICKNESS")[0] in manifest["material"]["cite"]
    # The strap's native .098 +/-.001.
    for name in ("strap_datum_b", "strap_faces"):
        assert features[name]["thickness"] == [2.4638, 2.5146]
        assert features[name]["precision"]["thickness"] == 3
    assert features["rod_hole"]["dia"] == [1.994, 2.0956]
    assert features["rod_hole"]["nominal_dia"] == 1.994
    assert features["rod_hole"]["precision"]["dia"] == 4
    # F-drilled (fit audit question 1): the DRILLED HOLES row, +.004/0.
    assert features["pivot_bore"]["dia"] == [6.528, 6.6296]
    assert features["rod_hole"]["at"] == pytest.approx([133.06740213488345, 16.456064115939025, 0.0])


def test_unknown_requirements_and_references_do_not_acquire_acceptance_bands() -> None:
    features = exporter.requirement_manifest("ch_rocker_arm")["features"]
    for name in ("tip_land_pos_x", "tip_land_neg_x"):
        # The land length is BASIC with no band of its own: a field, not a requirement.
        assert features[name]["requirements"] == ["land_angle_deg", "station", "surface_profile"]
    assert features["profile_outer"]["requirements"] == ["bottom_radius", "mirror_symmetric", "surface_profile"]
    assert features["top_edge"]["requirements"] == ["height_above_pivot", "radius", "surface_profile"]
    assert not any("unknown" in fields.get("requirements", ()) for fields in features.values())
    assert "bottom_arc_len" not in features["profile_outer"]["requirements"]
    assert "arc_len" not in features["top_edge"]["requirements"]
    assert features["top_edge"]["radius"] == rocker.R_TOP
    assert features["top_edge"]["height_above_pivot"] == rocker.TOP_EDGE_ABOVE_PIVOT
    assert features["profile_outer"]["bottom_radius"] == rocker_interface.R_BOTTOM
    assert features["top_edge"]["arc_len"] == rocker.TOP_ARC_LEN
    assert features["profile_outer"]["bottom_arc_len"] == rocker.BOT_ARC_LEN
    for name in ("top_edge", "profile_outer"):
        assert features[name]["dimension_type"] == "basic"
        # Equal-bilateral frames (#2144 item 10.3): no U, prechips reads t / 2.
        assert "surface_profile_u" not in features[name]
        assert features[name]["note"].startswith(
            f"SURFACE PROFILE {rocker.GEOMETRIC_TOLERANCES_IN['top edge surface profile']} TO A|B|C"
        )
        assert set(exporter._cite(rocker, "TOP_EDGE_BAND")) <= set(features[name]["cite"]["note"])
    assert "depth_ref" not in features["profile_outer"]["requirements"]
    assert "centre_from_pivot_ref" not in features["top_edge"]["requirements"]
    shaft = exporter.requirement_manifest("ch_pivot_shaft")
    assert "length" not in shaft["features"]["outer"]["requirements"]
    assert shaft["datums"] == {}
    assert set(shaft["features"]) == {"outer", "flat_north", "flat_south", "datum_end", "far_end"}
    # The bought rod prints as its stock (drawing-guidelines.md rule 4).
    assert shaft["features"]["outer"]["requirements"] == ["stock"]


def test_rocker_profile_zones_export_the_printed_frames_and_govern_their_own_basics() -> None:
    draw = importlib.import_module("draw_ch_rocker_arm")
    features = exporter.requirement_manifest("ch_rocker_arm")["features"]
    zone_fields = ("surface_profile", "surface_profile_datums")
    for name in ("top_edge", "profile_outer", "tip_land_pos_x", "tip_land_neg_x"):
        fields = features[name]
        assert fields["surface_profile"] == float(draw.ARC_PROFILE_ZONE_MM) == rocker.TOP_EDGE_BAND[0] - rocker.TOP_EDGE_BAND[1]
        assert "surface_profile_u" not in fields
        assert fields["surface_profile_datums"] == list(draw.ARC_PROFILE_DATUMS)
        # Each governed key is one of the feature's own BASIC requirements.
        assert set(fields["surface_profile_governs"]) <= set(fields["requirements"]) - {"surface_profile"}
        assert set(exporter._cite(rocker, "TOP_EDGE_BAND")) <= set(fields["cite"]["surface_profile"])
    # The J-to-K zone covers both lands: each declares profile_outer's identical frame.
    lower = {field: features["profile_outer"][field] for field in zone_fields}
    for name in ("tip_land_pos_x", "tip_land_neg_x"):
        assert {field: features[name][field] for field in zone_fields} == lower
        assert features[name]["surface_profile_governs"]["land_angle_deg"] == {"tilt_across": draw.TIP_LAND_LEAST_MM}
        assert features[name]["surface_profile_governs"]["station"] == {"sense": "increases", "obliquity_deg": math.degrees(rocker._ALPHA_TOP)}
    assert features["top_edge"]["surface_profile_governs"] == {"radius": "decreases", "height_above_pivot": "increases"}
    assert features["profile_outer"]["surface_profile_governs"] == {"bottom_radius": "increases"}


def test_shaft_flats_are_coplanar_faces_named_by_their_stations() -> None:
    features = exporter.requirement_manifest("ch_pivot_shaft")["features"]
    selectors = exporter.feature_selectors("ch_pivot_shaft")
    flat_y = shaft.FLAT_AF - shaft.SHAFT_DIA / 2
    half_chord = shaft.flat_chord(shaft.FLAT_DEPTH) / 2
    for side, station in zip(("south", "north"), bank.PIVOT_SHAFT_FLAT_STATIONS):
        name = f"flat_{side}"
        assert features[name]["kind"] == "flat"
        # Printed from its own end's tip (BOTH ENDS) to its centre; the face
        # sits at the layout's station from the north cylinder end.
        assert features[name]["station_nominal"] == shaft.FLAT_TIP_STATION
        assert features[name]["station_from"] == ("far_end" if side == "south" else "datum_end")
        assert features[name]["station_to"] == "centre"
        assert sum(features[name]["span"]) / 2 == pytest.approx(-station)
        assert features[name]["note"] == shaft.FLAT_STATION_CALLOUT
        assert features[name]["across_nominal"] == shaft.FLAT_AF
        assert selectors[name][0].contains_z_mm == -station
        box = (
            -half_chord / 1000, flat_y / 1000, (-station - shaft.FLAT_LENGTH / 2) / 1000,
            half_chord / 1000, flat_y / 1000, (-station + shaft.FLAT_LENGTH / 2) / 1000,
        )
        face = FaceGeometry(None, 4001, (0, 1, 0, 0, flat_y / 1000, -station / 1000), (0, 1, 0), box)
        assert _owners("ch_pivot_shaft", face) == [name]


def test_rocker_datum_domains_are_only_the_drawing_bore_broad_face_and_rod_pin_hole() -> None:
    manifest = exporter.requirement_manifest("ch_rocker_arm")
    assert manifest["datums"]["A"]["feature"] == "pivot_bore"
    assert manifest["datums"]["B"]["feature"] == "strap_datum_b"
    # Option 4: C is the rod-pin hole; the lands sit in the J↔K profile zone.
    assert manifest["datums"]["C"]["feature"] == "rod_hole"
    assert manifest["features"]["rod_hole"]["datum"] == "C"
    assert manifest["features"]["rod_hole"]["position_datums"] == ["A", "B"]
    assert manifest["features"]["profile_outer"]["note"].endswith(", BETWEEN J AND K")
    assert _owners("ch_rocker_arm", _plane((0, 0, 1), (0, 0, rocker.ARM_THICKNESS / 2))) == ["strap_datum_b"]
    assert _owners("ch_rocker_arm", _plane((0, 0, -1), (0, 0, -rocker.ARM_THICKNESS / 2))) == ["strap_faces"]
    # The authored land is radial from the top arc's endpoint. Its surface
    # normal is perpendicular to that radius, independently of selector code.
    radial_x = rocker.TOP_END_X / rocker.R_TOP
    radial_y = (rocker.TOP_END_Y - rocker_interface.CENTER_Y) / rocker.R_TOP
    tip = (rocker.ROD_TIP_X, rocker.TOP_END_Y + rocker.TIP_FACE * radial_y, 0.0)
    assert _owners("ch_rocker_arm", _plane((-radial_y, radial_x, 0), tip)) == ["tip_land_pos_x"]
    assert _owners("ch_rocker_arm", _plane((radial_y, radial_x, 0), (-tip[0], tip[1], 0))) == ["tip_land_neg_x"]
    bottom = (rocker.BOT_END_X, rocker_interface.CENTER_Y - math.sqrt(rocker_interface.R_BOTTOM**2 - rocker.BOT_END_X**2))
    dx, dy = bottom[0] - tip[0], bottom[1] - tip[1]
    length = math.hypot(dx, dy)
    assert _owners("ch_rocker_arm", _plane((-dy / length, dx / length, 0), tip)) == ["profile_outer"]
    assert "datum" not in manifest["features"]["profile_outer"]
    assert "datum" not in manifest["features"]["strap_faces"]
    assert "datum" not in manifest["features"]["tip_land_neg_x"]
    assert "datum" not in manifest["features"]["tip_land_pos_x"]


def _torus(centre_mm: tuple[float, float, float], major_mm: float, minor_mm: float) -> FaceGeometry:
    return FaceGeometry(None, 4005, (*(v / 1000 for v in centre_mm), 0, 0, 1, major_mm / 1000, minor_mm / 1000), None, ())


def test_rocker_hub_root_names_both_root_fillets_with_the_printed_max_limit() -> None:
    features = exporter.requirement_manifest("ch_rocker_arm")["features"]
    root = features["hub_root"]
    radius = rocker.HUB_ROOT_RADIUS_MAX
    # View F's "2X R.008 MAX": sharp up to the modelled radius, at its one place.
    assert root["requirements"] == ["radius"]
    assert root["radius"] == [0.0, radius] == [radius + rocker_notes.HUB_ROOT_R_BAND[1], radius + rocker_notes.HUB_ROOT_R_BAND[0]]
    assert root["radius_nominal"] == root["corner_radius_max_design"] == radius
    assert root["precision"] == {"radius": rocker_notes.DRAWING_PRECISION["HubRoot"]["HubRootRadius"]}
    assert root["note"] == rocker_notes.HUB_ROOT_NOTE
    assert set(exporter._cite(rocker_notes, "HUB_ROOT_R_BAND")) <= set(root["cite"]["radius"])
    assert set(exporter._cite(rocker, "HUB_ROOT_RADIUS_MAX")) <= set(root["cite"]["corner_radius_max_design"])
    assert set(exporter._cite(rocker_notes, "DRAWING_PRECISION")) <= set(root["cite"]["precision.radius"])
    # Each fillet's tube centre stands one radius off the hub wall and the strap face.
    major = rocker.HUB_DIA / 2 + radius
    for sign in (-1, 1):
        centre = (0.0, rocker_interface.PIVOT_MID_Y, sign * (rocker.ARM_THICKNESS / 2 + radius))
        assert _owners("ch_rocker_arm", _torus(centre, major, radius)) == ["hub_root"]
        assert _owners("ch_rocker_arm", _torus((0.0, rocker_interface.PIVOT_MID_Y, sign * rocker.ARM_THICKNESS / 2), major, radius)) == []
    assert _owners("ch_rocker_arm", _torus((0.0, rocker_interface.PIVOT_MID_Y, rocker.ARM_THICKNESS / 2 + radius), major, 2 * radius)) == []


def test_cone_native_tolerances_angularity_and_exact_datums() -> None:
    manifest = exporter.requirement_manifest("dt_cone_pivot_post")
    features = manifest["features"]
    crank = features["crank_bore"]
    for feature, nominal, (bore_upper, bore_lower) in (
        (crank, cone.CRANK_BORE_DIA, cone.RUNNING_BORE_BAND),
        (features["journal_bore"], cone.BORE_DIA, cone.JOURNAL_BORE_BAND),
    ):
        assert feature["dia"] == pytest.approx(
            [nominal + bore_lower, nominal + bore_upper], rel=0.0, abs=1e-12
        )
    height_band = cone.JOURNAL_AXIS_HEIGHT_TOLERANCE_MM
    assert features["journal_bore"]["height"] == pytest.approx(
        [cone.BORE_HEIGHT - height_band, cone.BORE_HEIGHT + height_band],
        rel=0.0,
        abs=1e-12,
    )
    assert features["journal_bore"]["at"] == pytest.approx([0.0, cone.BORE_HEIGHT, 0.0])
    assert features["journal_bore"]["precision"]["height"] == (
        cone.DRAWING_PRECISION_BY_NAME["JournalAxisY"]
    )
    assert cone.CRANK_ABOVE_CONE_BAND == (0.3556, 0.0)
    upper, lower = cone.CRANK_ABOVE_CONE_BAND
    assert crank["separation"] == pytest.approx(
        [cone.CRANK_ABOVE_CONE + lower, cone.CRANK_ABOVE_CONE + upper],
        rel=0.0,
        abs=1e-12,
    )
    # The crank axis is located from the cone bore along the post (model y);
    # its height over the foot is the REF the sheet prints.
    assert crank["separation_from"] == "journal_bore"
    assert crank["separation_axis"] == "y"
    assert crank["height_from"] == "foot_seat"
    assert crank["process"] == features["journal_bore"]["process"] == "ream"
    assert crank["height_nominal"] == pytest.approx(cone.CRANK_BORE_HEIGHT)
    assert crank["at"] == pytest.approx([0.0, cone.CRANK_BORE_HEIGHT, 0.0])
    angularity = cone.GEOMETRIC_CONTROLS[0]
    # The FCF prints inch (#2096); the manifest carries the mm zone.
    assert crank["angularity_dia"] == cone.CRANK_BORE_ANGULARITY_MM
    assert crank["angularity_dia"] == pytest.approx(float(angularity.tolerance) * 25.4)
    assert crank["angularity_datums"] == list(angularity.datums)
    assert "angularity_dia" in crank["requirements"]
    assert "angle_tol_deg" not in crank["requirements"]
    assert "position_dia" not in crank
    assert "height" not in crank["requirements"]
    assert "unknown" not in features["journal_bore"]["requirements"]
    assert "rim_break" in features["journal_bore"]["requirements"]
    assert features["journal_bore"]["rim_break"] == pytest.approx(
        [cone.JOURNAL_RIM_BREAK_MIN, cone.JOURNAL_RIM_BREAK_MAX], rel=0.0, abs=1e-12
    )
    assert features["body"]["corner_radius_max_design"] == pytest.approx(
        0.040 * 25.4, rel=0.0, abs=1e-12
    )
    assert features["foot_seat"]["height"] == features["body"]["height"]
    assert features["cone_boss_south_face"]["length"] == (
        features["cone_boss_north_face"]["length"]
    )
    # The inch sheet's DRILLED HOLES row: +.004/0 about the exact drill size.
    assert features["mount_west"]["dia"] == pytest.approx(
        [cone.ATTACHMENT_THRU_DIA, cone.ATTACHMENT_THRU_DIA + 0.004 * 25.4],
        rel=0.0,
        abs=1e-12,
    )
    assert features["mount_west"]["nominal_dia"] == cone.ATTACHMENT_THRU_DIA
    # The Hole Wizard callout prints the diameters at three places (RV-02).
    assert features["mount_west"]["precision"]["dia"] == cone.MOUNT_HOLE_CALLOUT_PLACES == 3
    assert features["mount_west_counterbore"]["precision"] == {"dia": 3, "depth": 2}
    selectors = exporter.feature_selectors("dt_cone_pivot_post")
    for datum in cone.PART_DATUMS:
        assert selectors[manifest["datums"][datum.letter]["feature"]] == (datum.face,)
    # A same-diameter face away from the drawing journal must not become A.
    diameter = cone.BORE_DIA / 1000
    remote = FaceGeometry(
        None,
        4002,
        (0, 0, 0, 0, 0, 1, diameter / 2),
        None,
        (-diameter, 0, -0.1, diameter, 0.005, 0.1),
    )
    assert not selectors["journal_bore"][0].matches(remote)


def test_mount_stations_lie_in_their_own_signed_bands_and_mirror() -> None:
    features = exporter.requirement_manifest("dt_cone_pivot_post")["features"]
    west, east = features["mount_west"], features["mount_east"]
    for hole in (west, east):
        low, high = hole["station"]
        assert low < hole["station_nominal"] < high
        assert hole["station_nominal"] == hole["at"][0]
    assert west["station_nominal"] < 0 < east["station_nominal"]
    assert west["station"] == [-value for value in reversed(east["station"])]


def test_cone_general_limits_are_the_inch_sheets_printed_limits() -> None:
    manifest = exporter.requirement_manifest("dt_cone_pivot_post")
    head = manifest["features"]["head"]
    # HEAD_DIA 42.672 prints 1.68 at .XX on the inch sheet: ±.01 in about it.
    assert head["nominal_dia"] == cone.HEAD_DIA == 42.672
    assert head["dia"] == pytest.approx([1.67 * 25.4, 1.69 * 25.4], rel=0.0, abs=1e-9)
    # A 43.0 mm head fails the printed 1.68 ±.01, so the contract refuses it too.
    assert not head["dia"][0] <= 43.0 <= head["dia"][1]
    general = manifest["general_tolerances"]
    assert general["linear_2pl"] == printed_band_mm(2, unit="in") == pytest.approx(0.254)
    assert general["drilled_hole_plus"] == drilled_oversize_mm(unit="in") == pytest.approx(0.1016)
    assert general["edge_break_r"] == edge_break_radius_mm(unit="in") == pytest.approx(0.254)
    assert "harmonic-analyzer/cad/config/title_block.yaml:in.linear_2pl.band_in" in general["cite"]["linear_2pl"]
    assert "harmonic-analyzer/cad/config/title_block.yaml:in.linear_2pl.band_in" in head["cite"]["dia"]
    assert manifest["notes"]["edge_break"] == "REMOVE BURRS AND BREAK SHARP EDGES R.010 OR CHAMFER .010 MAX"


def test_rocker_arm_general_rows_follow_its_inch_sheet() -> None:
    # The rocker arm was the last supported package on the millimetre sheet;
    # it now prints decimal inch (#290), so its general rows are the inch ones.
    manifest = exporter.requirement_manifest("ch_rocker_arm")
    general = manifest["general_tolerances"]
    assert [general[key] for key in ("linear_1pl", "linear_2pl", "linear_3pl", "drilled_hole_plus", "edge_break_r", "chamfer_max")] == pytest.approx(
        [2.54, 0.254, 0.127, 0.1016, 0.254, 0.254]
    )
    assert "harmonic-analyzer/cad/config/title_block.yaml:in.linear_2pl.band_in" in general["cite"]["linear_2pl"]
    assert manifest["notes"]["edge_break"] == "REMOVE BURRS AND BREAK SHARP EDGES R.010 OR CHAMFER .010 MAX"


def test_shaft_axial_extents_tile_the_turned_axis() -> None:
    features = exporter.requirement_manifest("ch_pivot_shaft")["features"]
    selectors = exporter.feature_selectors("ch_pivot_shaft")
    # The O.D. runs the whole cylinder; its named patch lies inside it.
    low, high = features["outer"]["span"]
    assert [low, high] == pytest.approx([-bank.PIVOT_SHAFT_LENGTH, 0.0])
    assert low < selectors["outer"][0].contains_z_mm < high
    # Each dome runs from the O.D.'s end circle to its apex, the end's plane.
    radius_od = features["outer"]["dia_ref"] / 2
    for name, root in (("datum_end", high), ("far_end", low)):
        sphere = selectors[name][0]
        radius, centre = sphere.diameter_mm / 2, sphere.center_mm[2]
        apex = features[name]["plane"]["value"]
        assert abs(apex - centre) == pytest.approx(radius)
        assert abs(apex - root) == pytest.approx(features[name]["height_nominal"])
        assert radius_od**2 + (root - centre) ** 2 == pytest.approx(radius**2)
        assert features[name]["radius_ref"] == pytest.approx(radius)
    # Tip to tip is the printed overall length.
    span = features["datum_end"]["plane"]["value"] - features["far_end"]["plane"]["value"]
    assert span == pytest.approx(features["far_end"]["length_nominal"])


def _on_axis(point: list[float], at: list[float], axis: list[float]) -> bool:
    offset = [p - a for p, a in zip(point, at)]
    along = sum(o * v for o, v in zip(offset, axis))
    return all(abs(o - along * v) < 1e-9 for o, v in zip(offset, axis))


def _on_plane(point: list[float], face) -> bool:
    return abs(sum(p * n for p, n in zip(point, face.normal)) - face.offset_mm) < 1e-9


def _model_point(point: list[float], frame: dict) -> list[float]:
    return [
        o + sum(p * axis[i] for p, axis in zip(point, (frame["x"], frame["y"], frame["z"])))
        for i, o in enumerate(frame["origin"])
    ]


def test_cone_axial_extents_map_through_source_frames_onto_authored_faces() -> None:
    manifest = exporter.requirement_manifest("dt_cone_pivot_post")
    features, frames = manifest["features"], manifest["frames"]
    selectors = exporter.feature_selectors("dt_cone_pivot_post")
    assert frames["setup"] == "unknown"

    def ends(name: str) -> list[list[float]]:
        frame = frames[features[name]["frame"]]
        feature = features[name]
        assert feature["kind"] == "outside_cylinder" and feature["axis"] == [0.0, 0.0, 1.0]
        low = feature["at"][2]
        return [
            _model_point([0.0, 0.0, z], frame)
            for z in (low, low + feature["length_nominal"])
        ]

    foot, body_top = ends("body")
    head_base, head_top = ends("head")
    assert head_base == pytest.approx([0.0, cone.HEAD_BASE_Y, 0.0])
    assert head_top == pytest.approx([0.0, cone.BLOCK_HEIGHT, 0.0])
    assert foot == pytest.approx([0.0, 0.0, 0.0]) and _on_plane(foot, selectors["foot_seat"][0])
    assert body_top == pytest.approx(head_base)
    assert _on_plane(head_top, selectors["head"][1])
    crank = features["crank_bore"]
    for point, face in zip(ends("crank_boss"), selectors["crank_boss_faces"]):
        assert _on_axis(point, crank["at"], crank["axis"]) and _on_plane(point, face)
    journal = features["journal_bore"]
    north, south = ends("cone_boss")
    for point, face in ((north, selectors["cone_boss_north_face"][0]), (south, selectors["cone_boss_south_face"][0])):
        assert _on_axis(point, journal["at"], journal["axis"]) and _on_plane(point, face)


@pytest.mark.parametrize("stem", exporter.SUPPORTED_PARTS)
def test_bundle_paths_use_canonical_stems_and_existing_filenames(tmp_path: Path, stem: str) -> None:
    expected = (
        tmp_path / "features" / stem / "features.toml",
        tmp_path / "features" / stem / f"{stem.replace('_', '-')}.STEP",
    )
    assert exporter.bundle_paths(stem, out=tmp_path) == expected
    assert exporter.bundle_paths(stem.replace("_", "-"), out=tmp_path) == expected
    manifest, step = exporter.bundle_paths(stem)
    assert manifest.parent == exporter.OUT / "features" / stem
    assert manifest.name == "features.toml"
    assert step.name == exporter.requirement_manifest(stem)["step"]


def test_bundle_paths_reject_unsupported_parts(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unsupported"):
        exporter.bundle_paths("unrelated_part", out=tmp_path)


@pytest.mark.parametrize("stem", exporter.SUPPORTED_PARTS)
def test_raw_step_face_sets_and_values_are_bound_into_the_manifest(tmp_path: Path, stem: str) -> None:
    step, selectors = _step(tmp_path, stem)
    content = step.read_bytes()
    path = bind_manifest(stem.replace("_", "-"), step, selectors, revision="v40")
    assert path == step.with_name("features.toml")
    manifest = _load(path)
    assert set(manifest["features"]) == {
        name
        for configuration in (None, *exporter.member_step_paths(stem))
        for name in exporter.feature_selectors(stem, configuration)
    }
    for name, feature in manifest["features"].items():
        labels = {face.rsplit("/", 1)[1] for face in feature["faces"]}
        assert len(labels) == 1, name
        assert len(feature["faces"]) == exporter.STEP_FACE_COUNTS.get(stem, {}).get(name, 1), name
    if stem == "ch_rocker_arm":
        for datum in ("B", "C"):
            assert len(manifest["features"][manifest["datums"][datum]["feature"]]["faces"]) == 1
    assert manifest["step"] == step.name
    assert manifest["step_sha256"] == hashlib.sha256(content).hexdigest()
    assert manifest["drawing"]["revision"] == "v40"
    assert manifest["cite"]["step_sha256"] == [f"harmonic-analyzer/cad/out/features/{stem}/{step.name}"]
    members = {name: path.with_name(member.name) for name, member in exporter.member_step_paths(stem).items()}
    steps = [step, *members.values()]
    assert {file.name for file in path.parent.iterdir()} == {
        "features.toml", *(s.name for s in steps), *(f"{s.stem}.faces.json" for s in steps),
    }
    for name, member in members.items():
        assert manifest["member_steps"][name]["step"] == member.name
        assert manifest["member_steps"][name]["step_sha256"] == hashlib.sha256(member.read_bytes()).hexdigest()
        assert {feature for feature, entry in manifest["features"].items() if entry.get("configuration") == name} == set(
            exporter.feature_selectors(stem, name)
        )
    assert step.read_bytes() == content


UNDECLARED_PARTS = tuple(
    stem for stem in exporter.SUPPORTED_PARTS if stem not in exporter.DECLARED_PARTS
)


@pytest.mark.parametrize("stem", UNDECLARED_PARTS)
def test_an_undeclared_part_binds_its_step_with_an_empty_features_table_and_no_drawing(
    tmp_path: Path, monkeypatch, stem: str,
) -> None:
    original = importlib.import_module

    def no_drawing(name, *args, **kwargs):
        if name.startswith("draw_"):
            pytest.fail(f"an undeclared manifest imported {name}")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(importlib, "import_module", no_drawing)
    step, _selectors = _step(tmp_path, stem)
    # The real (empty) selectors: no stub stands between the undeclared part and its drawing.
    manifest = _load(exporter.write_manifest(stem, step, revision="v40"))
    assert manifest["features"] == {} and manifest["datums"] == {}
    assert manifest["part"] == stem.replace("_", "-")
    assert manifest["step"] == step.name
    assert manifest["step_sha256"] == hashlib.sha256(step.read_bytes()).hexdigest()
    assert manifest["drawing"] == {**manifest["drawing"], "revision": "v40"}
    assert manifest["frames"]["model"]["cite"] == [f"harmonic-analyzer/cad/scripts/build_{stem}.py#__doc__"]
    notes = exporter._undeclared_notes_module(stem)
    if notes is None:
        assert manifest["construction"] == manifest["notes"]["manufacturing"] == "unknown"
    else:
        assert manifest["construction"] in {"one_piece", "built_up_permitted"}
        assert manifest["notes"]["manufacturing"] == notes.DRAWING_NOTES.splitlines()


def test_a_notes_file_without_drawing_notes_falls_through_to_the_spec(tmp_path: Path, monkeypatch) -> None:
    # Synthetic stem: every real part with such a notes file is declared now.
    # The static reader only serves repository files, so it is stood in for.
    monkeypatch.setattr(exporter, "__file__", str(tmp_path / "export_features.py"))
    monkeypatch.setattr(exporter, "source_tree", lambda path: path.read_text(encoding="utf-8"))
    monkeypatch.setattr(exporter, "_source_declarations", lambda path, text: dict.fromkeys(text.split()[:1], path))
    (tmp_path / "zz_part_notes.py").write_text("OTHER_NOTES = 'x'\n", encoding="utf-8")
    assert exporter._undeclared_notes_path("zz_part") is None
    (tmp_path / "zz_part_spec.py").write_text("DRAWING_NOTES = 'NOTE 1'\n", encoding="utf-8")
    assert exporter._undeclared_notes_path("zz_part") == (tmp_path / "zz_part_spec.py").resolve()


def test_rocker_hub_root_carries_both_native_fillets_each_split_in_two(tmp_path: Path) -> None:
    # One native face per strap side; STEP splits each periodic torus into two
    # ADVANCED_FACEs, so the manifest lists both labels twice.
    step, selectors = _step(tmp_path, "ch_rocker_arm", patches={"hub_root": 2}, split={"hub_root": 2})
    faces = _load(bind_manifest("ch_rocker_arm", step, selectors, revision="v40"))["features"]["hub_root"]["faces"]
    counts = Counter(face.rsplit("/", 1)[1] for face in faces)
    assert len(counts) == 2 and set(counts.values()) == {2}


def test_a_counted_feature_the_drawing_no_longer_declares_fails(tmp_path: Path, monkeypatch) -> None:
    step, selectors = _step(tmp_path, "ch_rocker_arm")
    monkeypatch.setitem(exporter.STEP_FACE_COUNTS, "ch_rocker_arm", {"retired_bore": 2})
    with pytest.raises(FeatureFaceError, match="'retired_bore', which the drawing no longer declares"):
        bind_manifest("ch_rocker_arm", step, selectors, revision="v40")


def test_a_configuration_that_is_also_a_registry_member_is_refused(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(exporter, "configuration_step_paths", lambda _stem, _out=None: {"Installed": tmp_path / "a.STEP"})
    monkeypatch.setattr(exporter, "member_step_paths", lambda _stem, _out=None: {"Installed": tmp_path / "b.STEP"})
    with pytest.raises(ValueError, match=r"\['Installed'\] are both FEATURE_STEP_CONFIGURATIONS and registry members"):
        exporter.exported_steps("ch_pivot_shaft", tmp_path)


def test_raw_step_ansi_metadata_and_line_endings_are_never_rewritten(tmp_path: Path) -> None:
    step, selectors = _step(tmp_path, "ch_rocker_arm")
    content = step.read_bytes().replace(b"HEADER;\n", b"HEADER;\nFILE_DESCRIPTION(('M\xe9tal \x80 metadata'),'2;1');\n").replace(b"\n", b"\r\n")
    rewrite_step(step, content)
    path = bind_manifest("ch_rocker_arm", step, selectors, revision="v40")
    assert _load(path)["step_sha256"] == hashlib.sha256(content).hexdigest()
    assert step.read_bytes() == content


def test_writer_uses_supplied_revision_and_replaces_adjacent_manifest(tmp_path: Path, monkeypatch) -> None:
    step, selectors = _step(tmp_path, "ch_rocker_arm")
    monkeypatch.setattr(exporter._config, "release_revision", lambda: "v999")
    path = bind_manifest("ch_rocker_arm", step, selectors, revision="v40")
    old_digest = _load(path)["step_sha256"]
    rewrite_step(step, step.read_bytes() + b"\r\n/* raw export header changed */\r\n")
    assert bind_manifest("ch_rocker_arm", step, selectors, revision="v41") == path
    manifest = _load(path)
    assert manifest["drawing"]["revision"] == "v41"
    assert manifest["step_sha256"] == hashlib.sha256(step.read_bytes()).hexdigest() != old_digest
    assert "harmonic-analyzer/cad/config/release.yaml:next_revision" in manifest["drawing"]["cite"]


def test_a_declaration_matching_no_face_fails_before_writing_the_manifest(tmp_path: Path) -> None:
    step, selectors = _step(tmp_path, "ch_pivot_shaft")
    selectors[None]["datum_end"] = (IdSelector(999),)
    with pytest.raises(FeatureFaceError, match="datum_end: selector IdSelector.999. matched no face"):
        bind_manifest("ch_pivot_shaft", step, selectors, revision="v40")
    assert not step.with_name("features.toml").exists()


def test_failed_rebind_unlinks_previous_features_toml(tmp_path: Path) -> None:
    """#3261: a failed rebind must not leave an earlier features.toml behind."""
    step, selectors = _step(tmp_path, "ch_pivot_shaft")
    manifest = bind_manifest("ch_pivot_shaft", step, selectors, revision="v40")
    assert manifest.is_file()
    selectors[None]["datum_end"] = (IdSelector(999),)
    with pytest.raises(FeatureFaceError, match="matched no face"):
        bind_manifest("ch_pivot_shaft", step, selectors, revision="v41")
    assert not manifest.exists()


def test_a_step_its_inventory_does_not_bind_fails_before_writing_the_manifest(tmp_path: Path) -> None:
    step, selectors = _step(tmp_path, "ch_pivot_shaft")
    step.write_bytes(step.read_bytes() + b"\n")
    with pytest.raises(FeatureFaceError, match="its STEP is"):
        bind_manifest("ch_pivot_shaft", step, selectors, revision="v40")
    assert not step.with_name("features.toml").exists()


def test_unsupported_part_is_rejected_without_a_bundle(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unsupported"):
        exporter.write_manifest("unrelated_part", tmp_path / "missing.STEP", revision="v40")


@pytest.mark.parametrize("stem,module", [("ch_pivot_shaft", shaft)])
def test_construction_uses_the_actual_drawing_notes_and_explicit_permission(monkeypatch, stem, module) -> None:
    original = exporter.requirement_manifest(stem)
    assert original["construction"] == "one_piece"
    assert original["notes"]["manufacturing"] == module.DRAWING_NOTES.splitlines()
    citation = original["cite"]["construction"]
    assert set(exporter._cite(module, "DRAWING_NOTES")) <= set(citation)
    permission = "BUILT-UP CONSTRUCTION IS PERMITTED."
    monkeypatch.setattr(module, "BUILT_UP_PERMISSION_NOTE", permission, raising=False)
    with pytest.raises(ValueError, match="explicit text in DRAWING_NOTES"):
        exporter.requirement_manifest(stem)
    monkeypatch.setattr(module, "DRAWING_NOTES", module.DRAWING_NOTES + "\n" + permission)
    manifest = exporter.requirement_manifest(stem)
    assert manifest["construction"] == "built_up_permitted"
    assert manifest["notes"]["manufacturing"][-1] == permission
    assert manifest["cite"]["construction"] == citation


def test_rocker_permits_its_hub_and_strap_construction_from_its_actual_notes() -> None:
    manifest = exporter.requirement_manifest("ch_rocker_arm")
    assert manifest["construction"] == "built_up_permitted"
    # The permission runs over two rows (#4725: the #47 holes are the strap's).
    permission = rocker_notes.BUILT_UP_PERMISSION_NOTE.splitlines()
    assert manifest["notes"]["manufacturing"][-len(permission):] == permission
    assert set(exporter._cite(rocker_notes, "DRAWING_NOTES")) <= set(manifest["cite"]["construction"])


def test_cone_pivot_post_is_built_up_from_its_sheet_2_notes_and_pieces() -> None:
    """Owner ruling 2026-12-02 (Q32 C): MHA-DT-05 is a body with a bonded
    crank sleeve and two bonded pad plugs; its notes module states it, and
    each piece and the hole it fills bind as features."""
    import dt_cone_pivot_post_notes as post_notes
    import dt_cone_pivot_post_pieces as post_pieces

    manifest = exporter.requirement_manifest("dt_cone_pivot_post")
    assert manifest["construction"] == "built_up_permitted"
    assert manifest["notes"]["manufacturing"] == post_notes.DRAWING_NOTES.splitlines()
    assert set(exporter._cite(post_notes, "DRAWING_NOTES")) <= set(manifest["cite"]["construction"])
    features = manifest["features"]
    sleeve, plug = features["crank_boss"], features["cone_boss"]
    assert (sleeve["piece"], sleeve["piece_item"]) == ("crank_sleeve", 2)
    assert (plug["piece"], plug["piece_item"], plug["plug_count"]) == ("pad_plug", 3, 2)
    for boss in (sleeve, plug):
        assert boss["kind"] == "outside_cylinder"
        assert boss["bond_clearance"] == pytest.approx(list(post_pieces.BOND_CLEARANCE))
        assert "bond_clearance" in boss["requirements"]
    low, high = sleeve["sleeve_length"]
    assert low < post_pieces.SLEEVE_LENGTH < high
    low, high = plug["socket_floor"]
    assert low < post_pieces.SOCKET_FLOOR < high
    # No feature owns a face of another: the pieces add none of their own.
    assert not {"crank_sleeve", "pad_plug", "cross_bore", "pad_socket"} & set(features)


@pytest.mark.parametrize("stem", exporter.SUPPORTED_PARTS)
def test_all_emitted_citations_resolve_current_python_ast_and_yaml_scalar_sources(stem: str) -> None:
    def strings(value):
        if isinstance(value, str):
            yield value
        elif isinstance(value, dict):
            for child in value.values():
                yield from strings(child)
        elif isinstance(value, list):
            for child in value:
                yield from strings(child)

    citations = {
        citation for citation in strings(exporter.requirement_manifest(stem))
        if citation.startswith("harmonic-analyzer/")
    }
    assert citations, f"{stem}: no citations emitted"
    dashed = stem.replace("_", "-")
    assert f"harmonic-analyzer/cad/config/parts/{dashed}.yaml:{dashed}.number" in citations
    assert any(".py#" in citation for citation in citations), f"{stem}: no Python sources cited"
    source_text = {}
    python_symbols = {}
    yaml_documents = {}
    for reference in citations:
        reference = reference.removeprefix("harmonic-analyzer/")
        filename, separator, location = reference.partition("#") if "#" in reference else reference.partition(":")
        assert separator and location, reference
        path = exporter.REPO / filename
        assert path.is_file(), f"{reference}: missing source file"
        if path not in source_text:
            source_text[path] = path.read_text(encoding="utf-8")
        if path.suffix == ".yaml":
            if path not in yaml_documents:
                yaml_documents[path] = yaml.safe_load(source_text[path])
            value = yaml_documents[path]
            for key in location.split("."):
                assert isinstance(value, dict) and key in value, f"{reference}: missing key {key!r}"
                value = value[key]
            assert value is not None and not isinstance(value, (dict, list)), f"{reference}: not a scalar value"
        elif path.suffix == ".py":
            if path not in python_symbols:
                python_symbols[path] = {
                    "__doc__" if name == "__frame__" else name
                    for name in exporter._source_declarations(path, source_tree(path))
                }
            api, colon, name = location.partition(":")
            if colon:
                draw = importlib.import_module(path.stem)
                declared = requirements_for(draw) if api == "requirement" else range(1, len(metadata_for(draw)) + 1)
                key = name if api == "requirement" else int(name)
                assert api in {"requirement", "part_metadata"} and key in declared, f"{reference}: unresolved call citation"
            else:
                assert location in python_symbols[path], f"{reference}: not a current top-level declaration"
        else:
            pytest.fail(f"{reference}: unsupported citation source")


class _GearProfileAdapter:
    """Record authored equations and paths without COM or a geometric substitute."""

    def __init__(self) -> None:
        self.curves = []
        self.planes = []
        self.active_plane = None
        self.constraints = []
        self.path_length = None
        self.path_name = None
        self.sweep = None

    @staticmethod
    def _result(data=None):
        return SimpleNamespace(is_success=True, data=data, error=None)

    def create_sketch(self, plane):
        assert self.active_plane is None
        assert plane in ("Front", "Top")
        self.planes.append(plane)
        self.active_plane = plane
        return self._result()

    def create_equation_driven_curve(self, params):
        assert self.active_plane == "Front"
        assert (params.range_start, params.range_end) == ("0", "1")
        assert not params.z_expression
        self.curves.append(params)
        return self._result(f"Curve{len(self.curves)}")

    def check_sketch_fully_defined(self):
        assert self.active_plane is not None
        return self._result({"definition_state": "fully_defined"})

    def exit_sketch(self):
        assert self.active_plane is not None
        self.active_plane = None
        return self._result()

    def add_line(self, x1, y1, x2, y2):
        assert self.active_plane == "Top"
        assert (x1, y1, x2) == (0.0, 0.0, 0.0)
        assert y2 < 0.0
        self.path_length = -y2
        return self._result("Line1")

    def add_sketch_constraint(self, entity, other, kind):
        assert self.active_plane == "Top"
        assert (entity, other, kind) in (
            ("Line1", None, "vertical"),
            ("Line1.start", "origin", "coincident"),
        )
        self.constraints.append((entity, other, kind))
        return self._result()

    def add_sketch_dimension(self, first, second, kind, value):
        assert (first, second, kind) == (
            "Line1.start",
            "Line1.end",
            "vertical_distance",
        )
        assert value == self.path_length
        return self._result("D1@ToothPath")

    def name_last_feature(self, name):
        assert self.active_plane is None
        assert self.planes == ["Front", "Top"]
        assert name == "ToothPath"
        self.path_name = name
        return name

    def create_sweep(self, params):
        assert self.active_plane is None
        assert len(self.curves) == 6
        assert len(self.constraints) == 2
        assert params.path == self.path_name == "ToothPath"
        assert params.twist_along_path and params.merge_result
        self.sweep = params
        return self._result(SimpleNamespace(name="ToothSweep"))

    def create_cut_extrude(self, params):
        assert self.active_plane is None
        assert self.planes == ["Front"]
        assert params.depth > 0.0
        return self._result(SimpleNamespace(name="ToothGap"))


@pytest.fixture
def gear_profile_adapter(monkeypatch):
    import _gear

    adapter = _GearProfileAdapter()
    monkeypatch.setattr(
        _gear,
        "name_last_feature",
        lambda seat, name: seat.name_last_feature(name),
    )
    return adapter


def _curve_point(curve, t):
    # Evaluate the actual numeric radian expressions handed to the adapter
    # instead of inspecting source strings or rebuilding a second profile.
    scope = {"__builtins__": {}, "cos": math.cos, "sin": math.sin, "t": t}
    return (
        eval(curve.x_expression, scope),
        eval(curve.y_expression, scope),
    )


def _profile_points(curves, walk, *, samples=64, radial_clip=None):
    points = []
    for index, reverse in walk:
        segment = [
            _curve_point(curves[index], (samples - i if reverse else i) / samples)
            for i in range(samples + 1)
        ]
        if points:
            assert segment[0] == pytest.approx(points[-1], rel=0.0, abs=3e-11)
        points.extend(segment if not points else segment[1:])
    assert points[-1] == pytest.approx(points[0], rel=0.0, abs=3e-11)
    points[-1] = points[0]
    if radial_clip is not None:
        lo, hi = radial_clip
        points = [
            (
                x * min(hi, max(lo, math.hypot(x, y))) / math.hypot(x, y),
                y * min(hi, max(lo, math.hypot(x, y))) / math.hypot(x, y),
            )
            for x, y in points
        ]
    return points


def _polygon_area(points):
    return (
        abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(points, points[1:])))
        / 2.0
    )


def _assert_simple_profile(points):
    def cross(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    edges = list(zip(points, points[1:]))
    for i, (a, b) in enumerate(edges):
        assert math.dist(a, b) > 1e-12
        for j in range(i + 2, len(edges)):
            if i == 0 and j == len(edges) - 1:
                continue
            c, d = edges[j]
            if (
                max(a[0], b[0]) < min(c[0], d[0])
                or max(c[0], d[0]) < min(a[0], b[0])
                or max(a[1], b[1]) < min(c[1], d[1])
                or max(c[1], d[1]) < min(a[1], b[1])
            ):
                continue
            assert not (
                cross(a, b, c) * cross(a, b, d) <= 0.0
                and cross(c, d, a) * cross(c, d, b) <= 0.0
            ), f"non-adjacent profile edges {i}, {j} intersect"


_TOOTH_WALK = ((0, False), (1, False), (2, True), (3, False), (4, False), (5, False))


def _above_base_helical_regression_profile():
    """Independent sample for the retained ideal-involute helper algorithms.

    This is not the physical 64T stock-form crank gear: that uses the finite
    cutter's translated root envelope, printed tangent span and corner set,
    qualified in the native crank/core tests. Keep these endpoint/area controls
    independent of its specification so they cannot claim native qualification.
    """
    from involute_gear import gear_facts

    teeth, normal_dp, normal_pa = 64, 24.0, 20.0
    helix = math.radians(13.0)
    face = 7.0
    dp = normal_dp * math.cos(helix)
    pa = math.degrees(math.atan(math.tan(math.radians(normal_pa)) / math.cos(helix)))
    extra = 1.0 / normal_dp - 1.0 / dp
    facts = gear_facts(teeth, dp, pa, addendum_extra_in=extra)
    pitch_r = teeth / (2.0 * dp)
    root = pitch_r - 1.25 / normal_dp
    eps = 0.001  # algorithmic flank rotation, not an assembled backlash claim
    twist = face * math.tan(helix) / (pitch_r * 25.4)
    return facts, root, eps, twist, face, extra, dp, pa


def test_above_base_helical_regression_starts_at_root_and_never_crosses(
    gear_profile_adapter,
):
    import _gear
    from involute_gear import involute_point

    facts, root, eps, twist, face, extra, dp, pa = _above_base_helical_regression_profile()
    assert root > facts["Rb"]
    assert root - _gear._TOOTH_EMBED_MM / 25.4 > facts["Rb"]
    rho = -twist / 2.0
    name = _gear.boss_tooth_swept(
            gear_profile_adapter,
            facts,
            face,
            twist_deg=math.degrees(twist),
            rotate_rad=rho,
            widen_rad=eps,
            root_r_in=root,
        )
    assert name == "ToothSweep"
    assert gear_profile_adapter.sweep.twist_angle == pytest.approx(math.degrees(twist))
    curves = gear_profile_adapter.curves
    points = _profile_points(curves, _TOOTH_WALK)
    _assert_simple_profile(points)

    u0 = math.sqrt((root / facts["Rb"]) ** 2 - 1.0)
    assert _gear._root_start_parameter(facts["Rb"], root) == pytest.approx(u0)
    inv0 = u0 - math.atan(u0)
    foot_angles = (
        facts["Gamma"] - facts["Delta"] + eps + rho + inv0,
        facts["Gamma"] + facts["Delta"] - eps + rho - inv0,
    )
    # Reparameterising the same involute must not alter geometry outside
    # the root, including the diagnostic mesh domain.
    for i in range(17):
        t = i / 16.0
        u = u0 + (facts["Tmax"] - u0) * t
        for index, upper, rotation in (
            (0, True, eps + rho),
            (2, False, facts["Gamma"] - eps + rho),
        ):
            x, y = involute_point(facts, u, upper=upper)
            reference = (
                x * math.cos(rotation) - y * math.sin(rotation),
                x * math.sin(rotation) + y * math.cos(rotation),
            )
            assert _curve_point(curves[index], t) == pytest.approx(
                reference, rel=0.0, abs=3e-11
            )
    for index, angle in zip((0, 2), foot_angles):
        assert _curve_point(curves[index], 0.0) == pytest.approx(
            (root * math.cos(angle), root * math.sin(angle)), rel=0.0, abs=3e-11
        )
        radii = [math.hypot(*_curve_point(curves[index], i / 64.0)) for i in range(65)]
        assert all(a < b for a, b in zip(radii, radii[1:]))
        assert radii[-1] == pytest.approx(facts["Ra"], rel=0.0, abs=3e-11)
    embed = root - _gear._TOOTH_EMBED_MM / 25.4
    for index, reverse in ((3, False), (5, True)):
        radii = [
            math.hypot(*_curve_point(curves[index], (64 - i if reverse else i) / 64.0))
            for i in range(65)
        ]
        assert radii[0] == pytest.approx(root, rel=0.0, abs=3e-11)
        assert radii[-1] == pytest.approx(embed, rel=0.0, abs=3e-11)
        assert all(a > b for a, b in zip(radii, radii[1:]))

    # The embedded sliver adds no material to the root-cylinder union.
    physical = _profile_points(
        curves, _TOOTH_WALK, samples=2000, radial_clip=(root, facts["Ra"])
    )
    gap = _gear.gap_area_in_disc_ext(64, dp, pa, eps, root, addendum_extra_in=extra)
    tooth = math.pi * (facts["Ra"] ** 2 - root**2) / 64.0 - gap
    assert _polygon_area(physical) == pytest.approx(tooth, rel=0.0, abs=2e-9)


def test_above_base_helical_regression_gap_matches_root_and_volume_oracle(
    gear_profile_adapter,
):
    import _gear

    facts, root, eps, twist, face, extra, dp, pa = _above_base_helical_regression_profile()
    _gear.cut_tooth_gap(
            gear_profile_adapter,
            facts,
            face + 1.0,
            rotate_rad=-twist / 2.0,
            widen_rad=eps,
            root_r_in=root,
        )
    curves = gear_profile_adapter.curves
    assert len(curves) == 6  # no zero-length or outward base-to-root extensions
    walk = ((0, False), (2, False), (3, False), (4, False), (1, True), (5, False))
    _assert_simple_profile(_profile_points(curves, walk))
    for index in (0, 1):
        assert math.hypot(*_curve_point(curves[index], 0.0)) == pytest.approx(
            root, rel=0.0, abs=3e-11
        )
    clipped = _profile_points(
        curves, walk, samples=2000, radial_clip=(root, facts["Ra"])
    )
    expected = _gear.gap_area_in_disc_ext(
        64, dp, pa, eps, root, addendum_extra_in=extra
    )
    assert _polygon_area(clipped) == pytest.approx(expected, rel=0.0, abs=2e-10)
    u0 = math.sqrt((root / facts["Rb"]) ** 2 - 1.0)
    inv0 = u0 - math.atan(u0)
    root_span = facts["Gamma"] - 2.0 * facts["Delta"] + 2.0 * eps + 2.0 * inv0
    tip_span = facts["ThetaU"] - facts["ThetaL"] + 2.0 * eps
    exact = (
        facts["Ra"] ** 2 * tip_span
        - root**2 * root_span
        - 2.0 * facts["Rb"] ** 2 * (facts["Tmax"] ** 3 - u0**3) / 3.0
    ) / 2.0
    assert expected == pytest.approx(exact, rel=0.0, abs=2e-9)


# Independent algorithm regression samples, not production gear selections.
# These retain the below-base sweep branch alongside the above-base control.
@pytest.mark.parametrize(
    "teeth,dp,pa", ((16, 24.0, 20.0), (64, 24.74, 14.5), (12, 12.7, 14.5))
)
def test_below_base_sweep_keeps_original_profile(gear_profile_adapter, teeth, dp, pa):
    import _gear
    from involute_gear import gear_facts

    facts = gear_facts(teeth, dp, pa)
    root = teeth / (2.0 * dp) - 1.157 / dp
    assert 0.0 < root < facts["Rb"]
    assert _gear._root_start_parameter(facts["Rb"], root) == 0.0
    eps, rho = 0.001, -0.012
    _gear.boss_tooth_swept(
            gear_profile_adapter,
            facts,
            7.2244,
            twist_deg=2.0,
            rotate_rad=rho,
            widen_rad=eps,
            root_r_in=root,
        )
    rb, ra = facts["Rb"], facts["Ra"]
    embed = root - _gear._TOOTH_EMBED_MM / 25.4
    a_lo = facts["Gamma"] - facts["Delta"] + eps + rho
    a_hi = facts["Gamma"] + facts["Delta"] - eps + rho
    for i in range(17):
        t = i / 16.0
        u = facts["Tmax"] * t
        ph_a, ph_b = u + a_lo, u - a_hi
        tip = (
            facts["ThetaU"]
            + eps
            + rho
            + t * (facts["Gamma"] + facts["ThetaL"] - facts["ThetaU"] - 2.0 * eps)
        )
        arc = a_hi + t * (a_lo - a_hi)
        reference = (
            (
                rb * (math.cos(ph_a) + u * math.sin(ph_a)),
                rb * (math.sin(ph_a) - u * math.cos(ph_a)),
            ),
            (ra * math.cos(tip), ra * math.sin(tip)),
            (
                rb * (math.cos(ph_b) + u * math.sin(ph_b)),
                rb * (u * math.cos(ph_b) - math.sin(ph_b)),
            ),
            (
                (rb + t * (embed - rb)) * math.cos(a_hi),
                (rb + t * (embed - rb)) * math.sin(a_hi),
            ),
            (embed * math.cos(arc), embed * math.sin(arc)),
            (
                (embed + t * (rb - embed)) * math.cos(a_lo),
                (embed + t * (rb - embed)) * math.sin(a_lo),
            ),
        )
        for curve, point in zip(gear_profile_adapter.curves, reference, strict=True):
            assert _curve_point(curve, t) == pytest.approx(point, rel=0.0, abs=3e-11)


@pytest.mark.parametrize("root_kind", ("chord", "below", "base"))
def test_below_base_gap_keeps_floor_and_involute_endpoints(
    gear_profile_adapter, root_kind
):
    import _gear
    from involute_gear import gap_area_in_disc, gear_facts, involute_point

    facts = gear_facts(16, 24.0, 20.0)
    root = {"chord": None, "below": 7.14375 / 25.4, "base": facts["Rb"]}[root_kind]
    assert _gear._root_start_parameter(facts["Rb"], root) == 0.0
    _gear.cut_tooth_gap(gear_profile_adapter, facts, 8.0, root_r_in=root)
    curves = gear_profile_adapter.curves
    assert len(curves) == (8 if root_kind == "below" else 6)
    for i in range(17):
        t = i / 16.0
        for index, upper in ((0, False), (1, True)):
            assert _curve_point(curves[index], t) == pytest.approx(
                involute_point(facts, facts["Tmax"] * t, upper=upper),
                rel=0.0,
                abs=3e-11,
            )
    floor_walk = (
        ((5, False), (6, False), (7, False)) if root_kind == "below" else ((5, False),)
    )
    walk = ((0, False), (2, False), (3, False), (4, False), (1, True), *floor_walk)
    _assert_simple_profile(_profile_points(curves, walk))
    area = _gear.gap_area_in_disc_ext(16, 24.0, 20.0, root_r_in=root)
    if root_kind == "chord":
        assert area == pytest.approx(
            gap_area_in_disc(16, dp=24.0, pa_deg=20.0), abs=1e-12
        )
    clipped = _profile_points(
        curves, walk, samples=2000, radial_clip=(0.0, facts["Ra"])
    )
    assert _polygon_area(clipped) == pytest.approx(area, rel=0.0, abs=2e-10)


@pytest.mark.parametrize(
    "root_kind", ("negative", "zero", "tip", "above_tip", "embed_zero")
)
def test_invalid_root_is_refused_before_sweep_profile(gear_profile_adapter, root_kind):
    import _gear

    facts, _, eps, twist, face, extra, dp, pa = _above_base_helical_regression_profile()
    root = {
        "negative": -1.0,
        "zero": 0.0,
        "tip": facts["Ra"],
        "above_tip": facts["Ra"] + 0.01,
        "embed_zero": _gear._TOOTH_EMBED_MM / 25.4,
    }[root_kind]
    with pytest.raises(ValueError, match="root"):
        _gear.boss_tooth_swept(
                gear_profile_adapter,
                facts,
                face,
                twist_deg=math.degrees(twist),
                rotate_rad=0.0,
                widen_rad=eps,
                root_r_in=root,
            )
    assert not gear_profile_adapter.curves
    assert not gear_profile_adapter.planes
    if root_kind != "embed_zero":
        with pytest.raises(ValueError, match="root"):
            _gear.cut_tooth_gap(
                    gear_profile_adapter,
                    facts,
                    face,
                    root_r_in=root,
                )
        with pytest.raises(ValueError, match="root"):
            _gear.gap_area_in_disc_ext(
                64,
                dp,
                pa,
                eps,
                root,
                addendum_extra_in=extra,
            )


@pytest.mark.parametrize(
    "root,expected",
    ((None, 0.0), (0.2, 0.0), (0.25, 0.0), (0.3125, 0.75)),
    ids=("chord", "below_base", "on_base", "above_base"),
)
def test_canonical_root_start_selects_physical_involute_domain(root, expected):
    import _gear

    assert _gear._root_start_parameter(0.25, root) == pytest.approx(expected)


@pytest.mark.parametrize(
    "root", (-1.0, 0.0, math.inf, math.nan), ids=("negative", "zero", "infinite", "nan")
)
def test_canonical_root_start_rejects_nonphysical_radii(root):
    import _gear

    with pytest.raises(ValueError, match="positive and finite"):
        _gear._root_start_parameter(0.25, root)


_WINDOWS_ONLY_MODULES = frozenset(
    {"comtypes", "msvcrt", "pythoncom", "pywintypes", "win32api", "win32com", "win32con", "win32file", "win32gui", "winreg"}
)


def test_drawing_modules_have_no_top_level_windows_imports() -> None:
    """`package:manifest:<stem>` imports `draw_<stem>.py` on seatless Linux CI
    runners (`Offline CAM`), where Windows COM bindings are absent."""
    scripts_dir = Path(exporter.__file__).resolve().parent
    offenders: list[str] = []
    for path in sorted(scripts_dir.glob("draw_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in tree.body:
            if isinstance(node, ast.Import):
                names = [alias.name.split(".", 1)[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module.split(".", 1)[0]]
            else:
                continue
            for root_name in names:
                if root_name in _WINDOWS_ONLY_MODULES:
                    offenders.append(f"{path.name}:{node.lineno}: {root_name}")
    assert not offenders, "top-level Windows-only imports break Linux manifest binding:\n" + "\n".join(offenders)
