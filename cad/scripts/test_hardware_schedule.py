"""Every purchased part has a COTS tier, every tier-1 part has a schedule row
whose envelope resolves from its pure provider, and the release ships the
schedule (#2886)."""

from __future__ import annotations

from fractions import Fraction
import importlib
import importlib.util
from pathlib import Path
import re
from types import ModuleType

import pytest

import _config
import cut_release
import error_budget
import ha_harmonic_analyzer_assembly_steps as ha_steps
import hardware_schedule as schedule
import mg_magnifier_assembly_steps as mg_steps
import pd_transgear_removable_spec as sprocket_spec
from _assembly_contract import assembly_contract


MM_PER_IN = 25.4
_SCREW_RE = re.compile(
    r"^(?P<thread>(?:#\d+|\d+/\d+)-\d+)\s+UN[CF]-[123]A\s+x\s+(?P<length>\S+)\b"
)
_NUT_RE = re.compile(
    r"^(?P<thread>(?:#\d+|\d+/\d+)-\d+)\s+UN[CF]-[123]B\b.*\bnut\b"
)
_PIN_RE = re.compile(
    r"^Ø(?P<dia>\S+)\s+x\s+(?P<length>\S+)\s+.*(?:pin|dowel)\b"
)
_TAPPED_RE = re.compile(r",\s*(?P<thread>(?:#\d+|\d+/\d+)-\d+)\s+tapped\b")
_WASHER_RE = re.compile(r"^#(?P<size>\d+)\s+.*washer\b")
_SHIM_RE = re.compile(r"^(?P<id>\S+)\s+ID\s+x\s+(?P<od>\S+)\s+OD\b")
_WIRE_RE = re.compile(r"^Ø(?P<dia>\S+)\s+music wire\b")
_CHAIN_RE = re.compile(r"^No\.\s*(?P<ansi>\d+)\b(?:.*?(?P<pitch>\S+)\s+pitch\b)?")
_WASHER_CALLOUT_RE = re.compile(r"\bNo\.\s*(\d+)\s+SCREW\s+SIZE\b")


def _inch_mm(text: str) -> float:
    """Parse an inch length/diameter (``5/8``, ``1-1/2``, ``.008``, ``1``) to mm."""
    if "-" in text:
        whole, frac = text.split("-", 1)
        inches = float(int(whole) + Fraction(frac))
    elif "/" in text:
        inches = float(Fraction(text))
    else:
        inches = float(text)
    return inches * MM_PER_IN


def _normalize_thread(text: str) -> str:
    """Canonicalize ``8-32``, ``#8-32``, ``1/4"-20`` to ``#8-32`` / ``1/4-20``."""
    cleaned = text.strip().replace('"', "").splitlines()[0].strip()
    size, pitch = cleaned.split("-", 1)
    if "/" not in size and not size.startswith("#"):
        size = f"#{size}"
    return f"{size}-{pitch}"


def _thread_major_mm(thread: str) -> float:
    size, _pitch = _normalize_thread(thread).split("-", 1)
    if size.startswith("#"):
        return (0.060 + 0.013 * int(size[1:])) * MM_PER_IN
    return float(Fraction(size)) * MM_PER_IN


def _provider_modules(stem: str, row: dict) -> list[ModuleType]:
    """Pure dimension/spec modules for a tier-1 row, in priority order."""
    names: list[str] = []
    for source in row.get("envelope", {}).values():
        mod = source.split(" ")[0]
        if mod not in names:
            names.append(mod)
    for sku in _config.parts(stem).get("supplier_skus", ()):
        mod = f"_mcmaster_{str(sku).lower()}"
        if mod not in names and importlib.util.find_spec(mod) is not None:
            names.append(mod)
    spec_mod = f"{stem.replace('-', '_')}_spec"
    if spec_mod not in names and importlib.util.find_spec(spec_mod) is not None:
        names.append(spec_mod)
    return [importlib.import_module(name) for name in names]


def _supplier_ref_dim(mod: ModuleType, *names: str) -> float | None:
    for ref_name, value, *_ in getattr(mod, "SUPPLIER_REFERENCE_DIMENSIONS", ()):
        if ref_name in names:
            return abs(float(value))
    return None


def _provider_threads(modules: list[ModuleType]) -> list[str]:
    found: list[str] = []
    for mod in modules:
        for attr in ("THREAD", "THREAD_SIZE", "SET_SCREW_THREAD"):
            val = getattr(mod, attr, None)
            if isinstance(val, str):
                found.append(_normalize_thread(val))
        formats = getattr(mod, "SUPPLIER_REFERENCE_FORMATS", {})
        for key in ("SupplierThreadDiameter", "SupplierNominalThreadMajor"):
            entry = formats.get(key)
            if isinstance(entry, tuple) and len(entry) >= 4 and isinstance(entry[3], str):
                found.append(_normalize_thread(entry[3]))
    return found


def _provider_major_dias(modules: list[ModuleType]) -> list[float]:
    found: list[float] = []
    for mod in modules:
        for attr in ("MAJOR_DIA", "MAJOR_DIAMETER_MM", "SHANK_DIA", "THREAD_MAJOR", "BORE_DIA", "SUPPLIER_NOMINAL_MAJOR_MM"):
            val = getattr(mod, attr, None)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                found.append(float(val))
        dims = getattr(mod, "DIMS", None)
        if dims is not None and hasattr(dims, "major_dia"):
            found.append(float(dims.major_dia))
        for tuple_attr in ("FILLISTER_SIZE", "PAN_HEAD_SIZE", "BINDING_HEAD_SIZE", "HEX_SCREW_SIZE"):
            tup = getattr(mod, tuple_attr, None)
            if isinstance(tup, tuple) and len(tup) >= 2:
                found.append(float(tup[0]))
        if isinstance(getattr(mod, "SQ_MAJOR_R", None), (int, float)):
            found.append(2.0 * float(mod.SQ_MAJOR_R))
        ref_dia = _supplier_ref_dim(mod, "SupplierThreadDiameter", "SupplierNominalThreadMajor")
        if ref_dia is not None:
            found.append(ref_dia)
    return found


def _provider_screw_lengths(modules: list[ModuleType]) -> list[float]:
    # Cut-at-assembly screws expose STOCK_LENGTH / SupplierStockLength for the
    # bought blank beside a shorter installed LENGTH; check the stock length.
    stock: list[float] = []
    for mod in modules:
        val = getattr(mod, "STOCK_LENGTH", None)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            stock.append(float(val))
        ref_stock = _supplier_ref_dim(mod, "SupplierStockLength")
        if ref_stock is not None:
            stock.append(ref_stock)
    if stock:
        return stock
    found: list[float] = []
    for mod in modules:
        for attr in ("LENGTH", "LENGTH_MM", "SHANK_LEN", "SQ_LEN", "BF_LEN"):
            val = getattr(mod, attr, None)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                found.append(float(val))
        dims = getattr(mod, "DIMS", None)
        if dims is not None and hasattr(dims, "length"):
            found.append(float(dims.length))
        for tuple_attr in ("FILLISTER_SIZE", "PAN_HEAD_SIZE", "BINDING_HEAD_SIZE", "HEX_SCREW_SIZE"):
            tup = getattr(mod, tuple_attr, None)
            if isinstance(tup, tuple) and len(tup) >= 2:
                found.append(float(tup[1]))
        ref_len = _supplier_ref_dim(mod, "SupplierLength")
        if ref_len is not None:
            found.append(ref_len)
    return found


def _provider_pin_sizes(modules: list[ModuleType]) -> list[tuple[float, float]]:
    pairs: list[tuple[float, float]] = []
    for mod in modules:
        for attr in ("DOWEL_SIZE", "SPRING_PIN_SIZE"):
            val = getattr(mod, attr, None)
            if isinstance(val, tuple) and len(val) >= 2:
                pairs.append((float(val[0]), float(val[1])))
        for dia_attr, len_attr in (("DIA", "LENGTH"), ("PIN_DIA", "PIN_LENGTH"), ("PIN_DIA", "PIN_LEN")):
            dia = getattr(mod, dia_attr, None)
            length = getattr(mod, len_attr, None)
            if isinstance(dia, (int, float)) and isinstance(length, (int, float)):
                pairs.append((float(dia), float(length)))
        ref = getattr(mod, "SUPPLIER_REFERENCE", None)
        if ref is not None and hasattr(ref, "diameter_mm") and hasattr(ref, "length_mm"):
            pairs.append((float(ref.diameter_mm), float(ref.length_mm)))
    return pairs


def _check_designation_against_providers(
    stem: str, designation: str, modules: list[ModuleType]
) -> None:
    if m := _SCREW_RE.match(designation):
        thread = _normalize_thread(m.group("thread"))
        length_mm = _inch_mm(m.group("length"))
        threads = _provider_threads(modules)
        majors = _provider_major_dias(modules)
        lengths = _provider_screw_lengths(modules)
        assert threads or majors, f"{stem}: no provider thread or major diameter found"
        assert lengths, f"{stem}: no provider screw length found"
        for actual in threads:
            assert actual == thread, f"{stem}: designation thread {thread} != provider {actual}"
        expected_major = _thread_major_mm(thread)
        for actual in majors:
            assert actual == pytest.approx(expected_major, abs=0.02), (
                f"{stem}: designation {thread} major {expected_major:.4f} mm != provider {actual:.4f} mm"
            )
        for actual in lengths:
            assert actual == pytest.approx(length_mm, abs=0.02), (
                f"{stem}: designation length {m.group('length')} ({length_mm:.4f} mm) != provider {actual:.4f} mm"
            )
        return

    if m := _NUT_RE.match(designation):
        thread = _normalize_thread(m.group("thread"))
        threads = _provider_threads(modules)
        majors = _provider_major_dias(modules)
        assert threads, f"{stem}: no provider thread found for nut"
        for actual in threads:
            assert actual == thread, f"{stem}: designation nut thread {thread} != provider {actual}"
        expected_major = _thread_major_mm(thread)
        for actual in majors:
            assert actual == pytest.approx(expected_major, abs=0.02), (
                f"{stem}: designation nut {thread} major {expected_major:.4f} mm != provider {actual:.4f} mm"
            )
        return

    if m := _PIN_RE.match(designation):
        dia_mm = _inch_mm(m.group("dia"))
        length_mm = _inch_mm(m.group("length"))
        pairs = _provider_pin_sizes(modules)
        assert pairs, f"{stem}: no provider pin size found"
        for actual_dia, actual_len in pairs:
            assert actual_dia == pytest.approx(dia_mm, abs=0.02), (
                f"{stem}: designation pin dia {m.group('dia')} ({dia_mm:.4f} mm) != provider {actual_dia:.4f} mm"
            )
            assert actual_len == pytest.approx(length_mm, abs=0.02), (
                f"{stem}: designation pin length {m.group('length')} ({length_mm:.4f} mm) != provider {actual_len:.4f} mm"
            )
        if tap := _TAPPED_RE.search(designation):
            thread = _normalize_thread(tap.group("thread"))
            threads = _provider_threads(modules)
            assert threads, f"{stem}: no provider tapped thread found"
            for actual in threads:
                assert actual == thread, f"{stem}: designation tapped thread {thread} != provider {actual}"
        return

    if m := _WASHER_RE.match(designation):
        size = int(m.group("size"))
        ids: list[float] = []
        callouts: list[int] = []
        for mod in modules:
            dims = getattr(mod, "DIMS", None)
            if dims is not None and hasattr(dims, "id"):
                ids.append(float(dims.id))
            for attr in ("ID", "BORE_DIA"):
                val = getattr(mod, attr, None)
                if isinstance(val, (int, float)) and not isinstance(val, bool):
                    ids.append(float(val))
            callout = getattr(mod, "SUPPLIER_BORE_CALLOUT", None)
            if isinstance(callout, str) and (cm := _WASHER_CALLOUT_RE.search(callout)):
                callouts.append(int(cm.group(1)))
        assert ids, f"{stem}: no provider washer ID found"
        for actual_size in callouts:
            assert actual_size == size, f"{stem}: designation washer #{size} != provider No. {actual_size}"
        screw_major = (0.060 + 0.013 * size) * MM_PER_IN
        upper_bound = (0.060 + 0.013 * (size + 3)) * MM_PER_IN
        for actual_id in ids:
            assert screw_major < actual_id < upper_bound, (
                f"{stem}: designation washer #{size} (major {screw_major:.3f} mm) incompatible with provider ID {actual_id:.3f} mm"
            )
        return

    if m := _SHIM_RE.match(designation):
        id_mm = _inch_mm(m.group("id"))
        od_mm = _inch_mm(m.group("od"))
        ids = [float(mod.ID) for mod in modules if isinstance(getattr(mod, "ID", None), (int, float))]
        ods = [float(mod.OD) for mod in modules if isinstance(getattr(mod, "OD", None), (int, float))]
        assert ids and ods, f"{stem}: no provider shim ID/OD found"
        for actual in ids:
            assert actual == pytest.approx(id_mm, abs=0.02), f"{stem}: shim ID mismatch"
        for actual in ods:
            assert actual == pytest.approx(od_mm, abs=0.02), f"{stem}: shim OD mismatch"
        return

    if m := _WIRE_RE.match(designation):
        dia_mm = _inch_mm(m.group("dia"))
        dias = [float(mod.DIA) for mod in modules if isinstance(getattr(mod, "DIA", None), (int, float))]
        assert dias, f"{stem}: no provider wire diameter found"
        for actual in dias:
            assert actual == pytest.approx(dia_mm, abs=0.01), f"{stem}: wire diameter mismatch"
        return

    if m := _CHAIN_RE.match(designation):
        ansi = m.group("ansi")
        # Read sh_vn_chain_link_spec source without importing _chain's solver.
        chain_source = (Path(__file__).resolve().parent / "sh_vn_chain_link_spec.py").read_text(
            encoding="utf-8"
        )
        assert f"ANSI #{ansi} INNER LINK" in chain_source
        assert f"ANSI #{ansi} OUTER LINK" in chain_source
        # ASME B29.1 single-strand roller chain trade number N5 has pitch N/8 in.
        ansi_pitch_mm = (int(ansi) // 10) / 8.0 * MM_PER_IN
        assert sprocket_spec.CHAIN_PITCH == pytest.approx(ansi_pitch_mm, abs=0.02)
        if m.group("pitch"):
            assert sprocket_spec.CHAIN_PITCH == pytest.approx(_inch_mm(m.group("pitch")), abs=0.02)
        return

    pytest.fail(f"{stem}: unrecognized tier-1 designation pattern: {designation!r}")


def test_music_wire_row_cites_every_assembly_that_cuts_and_forms_it():
    # The wire is bought as coil and cut and formed in the assembly steps
    # (hardware.yaml beside the row), so its row names each assembly drawing
    # that does it: the two that use it, and MHA-HA-00, which ties the pen
    # wire to the wheel rim.
    assert {mg_steps.WIRE_HOOKED_KEY, mg_steps.WIRE_TIED_KEY} <= set(mg_steps.SEQUENCE)
    assert "pen-wire-tied" in ha_steps.SEQUENCE
    designation = schedule.SCHEDULE["sh-vn-music-wire"]["designation"]
    for assembly in schedule.used_in()["sh-vn-music-wire"]:
        assert assembly_contract(assembly).number in designation, assembly
    assert ha_steps.DRAWING_NUMBER in designation


def test_every_purchased_part_has_a_tier_and_every_tier_names_a_part():
    tiered = set(schedule.TIERS)
    assert schedule.purchased_parts() <= tiered
    assert tiered <= set(_config.parts())


def test_only_tier_one_rows_carry_a_designation():
    for stem, row in schedule.TIERS.items():
        assert row["tier"] in (1, 2, 3), stem
        assert row["why"], stem
        scheduled = {"designation", "standard"} <= set(row)
        assert scheduled == (row["tier"] == 1), stem


def test_release_ships_the_schedule(tmp_path, monkeypatch):
    monkeypatch.setattr(error_budget, "build_report", lambda: None)
    monkeypatch.setattr(error_budget, "readout_procedure", lambda _report: "")
    staged = cut_release.stage_readout_procedure(tmp_path, "v0")
    assert schedule.DOCUMENT_NAME in staged
    text = (tmp_path / schedule.DOCUMENT_NAME).read_text(encoding="utf-8")
    for stem, row in schedule.SCHEDULE.items():
        part = _config.parts(stem)
        assert part["number"] in text
        assert row["designation"] in text
        for sku in part["supplier_skus"]:
            assert str(sku) in text


@pytest.mark.parametrize("stem", sorted(schedule.SCHEDULE))
def test_tier_one_designation_matches_provider_size(stem: str) -> None:
    """Every tier-1 HARDWARE.md designation agrees with its spec/catalogue
    provider on thread, length, pin diameter/length, washer size, shim ID/OD,
    wire diameter, or chain pitch (#2999)."""
    row = schedule.SCHEDULE[stem]
    # Chain rows read pd_transgear_removable_spec / sh_vn_chain_link_spec source
    # directly so this test never imports _chain's discrete link solver.
    modules = [] if _CHAIN_RE.match(row["designation"]) else _provider_modules(stem, row)
    _check_designation_against_providers(stem, row["designation"], modules)


def test_drifted_tier_one_designations_are_caught() -> None:
    # The #2897 regression: MG-VN-53 designation said x 1/4 where the SKU is 5/16.
    screw_mods = _provider_modules(
        "mg-vn-magnifying-bracket-screw",
        schedule.SCHEDULE["mg-vn-magnifying-bracket-screw"],
    )
    with pytest.raises(AssertionError, match="designation length 1/4"):
        _check_designation_against_providers(
            "mg-vn-magnifying-bracket-screw",
            "#2-56 UNC-2A x 1/4 slotted fillister head machine screw, 18-8 stainless",
            screw_mods,
        )
    with pytest.raises(AssertionError, match="designation thread #4-40"):
        _check_designation_against_providers(
            "mg-vn-magnifying-bracket-screw",
            "#4-40 UNC-2A x 5/16 slotted fillister head machine screw, 18-8 stainless",
            screw_mods,
        )
    pin_mods = _provider_modules(
        "dt-vn-locating-pin",
        schedule.SCHEDULE["dt-vn-locating-pin"],
    )
    with pytest.raises(AssertionError, match="designation pin length 1/2"):
        _check_designation_against_providers(
            "dt-vn-locating-pin",
            "Ø1/16 x 1/2 hardened dowel pin, alloy steel",
            pin_mods,
        )
    with pytest.raises(pytest.fail.Exception, match="unrecognized tier-1 designation"):
        _check_designation_against_providers("synthetic", "mystery fastener", [])
