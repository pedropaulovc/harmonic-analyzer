"""Offline contracts for the purchased 9432K31 reference sheet."""

from __future__ import annotations

import math

import ch_vn_channel_spring_installed_notes as notes
import ch_vn_channel_spring_matched_set as matched_set
import ch_vn_channel_spring_installed_spec as spec
from _purchased_fastener_drawing import note_lines
from spring_mount_geom import channel_force_n


def test_installed_spring_stays_within_catalogue_load_envelope() -> None:
    assert spec.FREE_LENGTH_MM <= spec.INSTALLED_LENGTH_MM <= spec.MAX_LENGTH_MM
    assert channel_force_n(spec.INSTALLED_LENGTH_MM) < spec.MAXIMUM_LOAD_N


def test_two_point_qc_measures_the_catalogue_rate() -> None:
    measured = (channel_force_n(80.0) - channel_force_n(60.0)) / 20.0
    assert math.isclose(measured, spec.SPRING_RATE_N_PER_MM, rel_tol=1e-12)


def test_matched_set_loads_stretch_a_catalogue_spring_to_the_qc_lengths() -> None:
    """The ASSEMBLY.md dead loads land a catalogue spring within 1 mm of each
    QC length, on its linear branch and under the catalogue maximum load."""
    lb = 4.4482216152605
    for load_lb, length in zip(
        matched_set.QC_LOADS_LB, matched_set.QC_LENGTHS_MM, strict=True
    ):
        stretched = spec.FREE_LENGTH_MM + (
            load_lb * lb - spec.INITIAL_TENSION_N
        ) / spec.SPRING_RATE_N_PER_MM
        assert abs(stretched - length) < 1.0
        assert spec.FREE_LENGTH_MM < stretched < spec.MAX_LENGTH_MM
        assert load_lb * lb < spec.MAXIMUM_LOAD_N


def test_sheet_prints_requirement_and_names_the_assembly_md_section() -> None:
    """#3709 (owner ruling 2026-11-28): the sheet keeps the matched-set
    requirement in one line; the buy-and-measure procedure prints in the
    release's ASSEMBLY.md, with the same tolerance and loads, under a heading
    the sheet's second line cites by the registered drawing number; the tool
    list names its instruments on MHA-CH-VN-50."""
    import ha_assembly_package

    lines = note_lines(notes.DRAWING_NOTES, label="channel spring")
    assert len(lines) == 2 and all(len(line) <= 70 for line in lines), lines
    assert f"\u00b1{notes.MATCH_TOLERANCE_PERCENT:.2f}%" in lines[0]
    assert lines[1] == (
        "SELECT PER ASSEMBLY INSTRUCTIONS, SECTION MHA-CH-VN-50 MATCHED SET."
    )
    for word in ("HANG", "CALIPER", "ORDER", "LOT"):
        assert word not in notes.DRAWING_NOTES
    module = matched_set.__name__
    assert module in ha_assembly_package.SHEET_SECTIONS
    section = ha_assembly_package.sheet_section_lines(module)
    assert section[0].startswith(f"## {notes.SELECTION_SECTION}:")
    text = "\n".join(section)
    assert notes.REQUIREMENT in text
    for load in matched_set.QC_LOADS_LB:
        assert f"{load:.1f} LB WEIGHT" in text
    assert f"ORDER {matched_set.ORDER_QUANTITY} " in text
    assert matched_set.TITLE in ha_assembly_package.markdown()
    named = {
        use.tool.name
        for use in ha_assembly_package.tool_uses()
        if matched_set.DRAWING_NUMBER in use.drawings
    }
    assert {
        "Calipers, 6 in, with depth rod",
        "Dead weights for the spring rate check, made up in the step",
    } <= named


def test_assembly_md_procedure_stays_off_the_part_builder_closure() -> None:
    """A wording edit to the ASSEMBLY.md procedure re-keys no SolidWorks leaf:
    the part builder reaches the sheet's line, never the procedure module."""
    from pathlib import Path

    from _buildgraph import module_deps_of

    scripts = Path(notes.__file__).resolve().parent
    deps = {
        Path(dep).resolve()
        for dep in module_deps_of(scripts / "build_ch_vn_channel_spring_installed.py")
    }
    assert Path(notes.__file__).resolve() in deps
    assert Path(matched_set.__file__).resolve() not in deps


def test_source_gauges_preserve_exact_values_and_supplier_spelling() -> None:
    assert math.isclose(spec.FREE_LENGTH_MM, 1.948 * 25.4)
    assert math.isclose(spec.MAX_LENGTH_MM, 5.448 * 25.4)
    assert math.isclose(spec.SUPPLIER_COIL_OD_MM, 0.25 * 25.4)
    assert math.isclose(spec.SUPPLIER_WIRE_DIA_MM, 0.026 * 25.4)
    assert spec.SUPPLIER_PRECISION == {
        "SupplierFreeLength": 3,
        "SupplierMaximumLength": 3,
        "SupplierCoilOD": 2,
        "SupplierWireDiameter": 3,
    }


def _preset(name: str) -> list[float]:
    import _config

    return list(_config.machine("springs", "presets")[name]["amplitudes_mm"])


def test_neutral_preset_saves_one_default_configuration() -> None:
    """#1610: one installed length keeps the single native configuration."""
    import settled_spring_seats

    neutral = _preset("neutral")
    (only,) = spec.installed_lengths(neutral)
    assert only.configuration == "Default"
    assert only.length_mm == settled_spring_seats.channel_seat(0.0).pose.length_mm
    assert spec.channel_configurations(neutral) == ("Default",) * len(neutral)


def test_square_preset_is_one_part_with_a_configuration_per_installed_length() -> None:
    """#1610 route (a): the square preset's eleven measured lengths are
    configurations of the one MHA-CH-VN-50 part, first-occurrence order, and
    every station names its own length's configuration."""
    import settled_spring_seats

    square = _preset("square")
    installed = spec.installed_lengths(square)
    assert len(installed) == len(dict.fromkeys(square)) == 11
    assert [length.configuration for length in installed] == [
        "Default",
        *(f"Installed{index:02d}" for index in range(1, 11)),
    ]
    assert len({length.length_mm for length in installed}) == len(installed)
    by_name = {length.configuration: length.length_mm for length in installed}
    stations = spec.channel_configurations(square)
    assert len(stations) == len(square)
    for amplitude, configuration in zip(square, stations, strict=True):
        seat = settled_spring_seats.channel_seat(amplitude).pose.length_mm
        assert by_name[configuration] == seat
        assert spec.FREE_LENGTH_MM <= seat <= spec.MAX_LENGTH_MM
        assert channel_force_n(seat) <= spec.MAXIMUM_LOAD_N
    assert stations.count("Default") == square.count(0)


def test_channel_spring_spec_closure_excludes_counter_and_gooseneck_modules() -> None:
    """#3235: editing counter-spring or gooseneck modules must never re-key
    the channel spring part, its drawing or its machinist review."""
    from pathlib import Path

    from _buildgraph import SCRIPTS_DIR, config_files_of, module_deps_of

    spec_path = SCRIPTS_DIR / "ch_vn_channel_spring_installed_spec.py"
    deps = {Path(dep).stem for dep in module_deps_of(spec_path)}
    for excluded in (
        "settled_spring_seats",
        "spring_mount_geom",
        "sm_gooseneck_geom",
        "sm_vn_gooseneck_shoulder_screw_spec",
        "sm_gooseneck_spring_joint",
        "sm_vn_counter_spring_stock_geom",
        "sm_vn_boss_hook_spec",
    ):
        assert excluded not in deps, excluded
    assert "parts/sm-vn-counter-spring.yaml" not in config_files_of(spec_path)
    assert "_channel_spring_seats" in deps
