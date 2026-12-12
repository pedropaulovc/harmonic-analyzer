"""Every YAML document under cad/config parses.

Several config files, dimensions.yaml above all, are prose records that no
part reads, so a row that breaks the YAML moves no cache key and no part test
notices.  #814's caf03f2b7 left an unquoted ``r7: +1.4`` in a plain-scalar
row and the whole of dimensions.yaml stopped parsing; only check:config, run
two commits later, caught it.  This gate makes the parse itself an offline
contract for every file the pipeline loads.
An unquoted colon can also parse as a mapping inside a table cell, so the
dimensional record must render cleanly as well as parse.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from _buildgraph import all_config_files
from gen_dimensions import load_doc, render_markdown

CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"
CONFIG_YAMLS = sorted(
    path for pattern in ("*.yaml", "*.yml") for path in CONFIG_DIR.rglob(pattern)
)


def test_the_config_tree_is_not_empty() -> None:
    assert len(CONFIG_YAMLS) > 100


@pytest.mark.parametrize(
    "path", CONFIG_YAMLS, ids=lambda path: path.relative_to(CONFIG_DIR).as_posix()
)
def test_config_yaml_parses(path: Path) -> None:
    yaml.safe_load(path.read_text(encoding="utf-8"))


def test_every_config_yaml_is_a_declared_pipeline_input() -> None:
    """check:recipe's stamp keys on all_config_files(); a YAML outside that
    set could break without re-running this gate."""
    declared = {Path(path).resolve() for path in all_config_files()}
    assert set(CONFIG_YAMLS) <= declared


def test_dimension_table_cells_remain_renderable_prose() -> None:
    doc = load_doc()
    table_rows = 0
    for section in doc["sections"]:
        for element in section["elements"]:
            if "table" not in element:
                continue
            for row in element["table"]["rows"]:
                if isinstance(row, dict):
                    assert isinstance(row["raw"], str)
                    continue
                table_rows += 1
                assert all(isinstance(cell, str) for cell in row), (
                    f"{section['heading']}: non-prose table cell in {row!r}"
                )
    assert table_rows > 0
    assert any(line.startswith("| ") for line in render_markdown(doc).splitlines())


def test_tolerance_document_aggregation() -> None:
    import _config

    base = yaml.safe_load(
        (CONFIG_DIR / "tolerances" / "_base.yaml").read_text(encoding="utf-8")
    )
    groups = {
        key: value
        for path in (CONFIG_DIR / "tolerances").glob("*.yaml")
        if path.stem != "_base"
        for key, value in yaml.safe_load(path.read_text(encoding="utf-8")).items()
    }
    assert _config._doc("tolerances") == {**base, "fits": groups}
    assert _config.fit("gear_mesh") == groups["gear_mesh"]
    assert _config.fit("gear_mesh", "rack_backlash_mm") == 0.30
    assert _config.fit("crank_mesh") == groups["crank_mesh"]


@pytest.mark.parametrize(
    ("filename", "text", "message"),
    [
        (
            "gear_mesh.yaml",
            "gear_mesh: {}\ncrank_mesh: {c2c_slack_mm: 9.99}\n",
            "exactly the fit group",
        ),
        ("_base.yaml", "units: mm\nfits: {crank_mesh: {}}\n", "must not define fits"),
    ],
)
def test_tolerance_files_cannot_define_a_group_their_cache_key_omits(
    monkeypatch, tmp_path, filename, text, message
) -> None:
    """fit('<g>') is keyed on tolerances/<g>.yaml alone; a group shadowed from
    any other file would change the build without changing its key."""
    import _config

    tolerances = tmp_path / "tolerances"
    tolerances.mkdir()
    (tolerances / "_base.yaml").write_text("units: mm\n", encoding="utf-8")
    (tolerances / "crank_mesh.yaml").write_text(
        "crank_mesh: {c2c_slack_mm: 0.25}\n", encoding="utf-8"
    )
    (tolerances / filename).write_text(text, encoding="utf-8")
    monkeypatch.setattr(_config, "CONFIG_DIR", tmp_path)
    _config._doc.cache_clear()
    try:
        with pytest.raises(ValueError, match=message):
            _config._doc("tolerances")
    finally:
        _config._doc.cache_clear()


def test_part_document_aggregation_preserves_filename_owned_rows() -> None:
    import _config

    defaults = yaml.safe_load(
        (CONFIG_DIR / "parts" / "_defaults.yaml").read_text(encoding="utf-8")
    )
    rows = {
        key: value
        for path in (CONFIG_DIR / "parts").glob("*.yaml")
        if path.stem != "_defaults"
        for key, value in yaml.safe_load(path.read_text(encoding="utf-8")).items()
    }
    assert _config._doc("parts") == {**defaults, "parts": rows}
    assert set(_config.parts()) == set(rows)


@pytest.mark.parametrize("also_define_own_row", [False, True])
def test_part_files_cannot_override_a_row_their_cache_key_omits(
    monkeypatch, tmp_path, also_define_own_row
) -> None:
    """A later foreign file cannot change a consumed row outside its keyed file."""
    import _config

    stem = "sh-vn-chain-link"
    parts = tmp_path / "parts"
    parts.mkdir()
    (parts / "_defaults.yaml").write_text("defaults: {revision: A}\n", encoding="utf-8")
    original = (CONFIG_DIR / "parts" / f"{stem}.yaml").read_text(encoding="utf-8")
    (parts / f"{stem}.yaml").write_text(original, encoding="utf-8")
    override = yaml.safe_load(original)
    row = override[stem]
    original_quantities = dict(row["configuration_quantities"])
    row["configuration_quantities"][row["default_configuration"]] += 1
    row["quantity"] = sum(row["configuration_quantities"].values())
    if also_define_own_row:
        override["zz-override"] = {"quantity": 1}
    monkeypatch.setattr(_config, "CONFIG_DIR", tmp_path)
    _config._parts_registry.cache_clear()
    _config._doc.cache_clear()
    try:
        assert _config.parts(stem)["configuration_quantities"] == original_quantities
        (parts / "zz-override.yaml").write_text(
            yaml.safe_dump(override, sort_keys=False), encoding="utf-8"
        )
        _config._parts_registry.cache_clear()
        _config._doc.cache_clear()
        with pytest.raises(ValueError, match="must define exactly the part 'zz-override'"):
            _config.parts(stem)
    finally:
        _config._parts_registry.cache_clear()
        _config._doc.cache_clear()


def test_part_files_reject_inline_machinist_exceptions(monkeypatch, tmp_path) -> None:
    """Machinist exceptions live in cad/config/exceptions/, never in parts/*.yaml (#3663)."""
    import _config

    parts = tmp_path / "parts"
    parts.mkdir()
    (parts / "_defaults.yaml").write_text("defaults: {revision: A}\n", encoding="utf-8")
    (parts / "probe-part.yaml").write_text(
        yaml.safe_dump({"probe-part": {"number": "MHA-XX-01", "machinist_exceptions": []}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(_config, "CONFIG_DIR", tmp_path)
    _config._parts_registry.cache_clear()
    _config._doc.cache_clear()
    try:
        with pytest.raises(ValueError, match="cad/config/exceptions/probe-part.yaml"):
            _config._doc("parts")
    finally:
        _config._parts_registry.cache_clear()
        _config._doc.cache_clear()
