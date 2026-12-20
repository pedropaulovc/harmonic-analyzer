"""Wrapper contracts for the prechips travelers, without SolidWorks, network or
a browser: every ``uv tool run`` and browser call is stubbed at ``subprocess.run``."""

from __future__ import annotations

import base64
import io
import json
import subprocess
import threading
import tomllib
from pathlib import Path

from filelock import FileLock, Timeout
import pytest
from pypdf import PdfReader, PdfWriter

import prechips_traveler as wrapper
import _process_plans as plans
import picture_clip

_UV = "uv-under-test"
_VERSION = "9.9.9"


@pytest.fixture
def process(tmp_path, monkeypatch):
    monkeypatch.setattr(plans, "PROCESS_ROOT", tmp_path / "process")
    monkeypatch.setenv("UV", _UV)
    printer = tmp_path / "browser-under-test.exe"
    printer.write_bytes(b"")
    monkeypatch.setenv(wrapper.BROWSER_ENV, str(printer))
    monkeypatch.setenv(wrapper.PRINT_LOCK_ENV, str(tmp_path / "locks" / "print.lock"))
    # The smoke plans name parts with no feature bundle: every bundle current.
    monkeypatch.setattr(wrapper._features_provenance, "features_current", lambda _stem, _out: [])
    # ... and with no geometry to read, no drill-entry hazard (test_drill_entry).
    monkeypatch.setattr(wrapper.drill_entry, "check", lambda _stem, _out: [])
    # ... and no over-fine gauge (test_gauge_choice; the probe is a uv call).
    monkeypatch.setattr(wrapper.gauge_choice, "check", lambda _stem, _uv, _version: [])

    def author(stem: str) -> None:
        plans.plan_path(stem).parent.mkdir(parents=True)
        plans.plan_path(stem).write_text('title = "Smoke plate"\n', encoding="utf-8")

    return tmp_path / "out", author


def _uv_stub(
    monkeypatch, *, probe=None, traveler=None, standing=None, printed=True, sheets=None, lines=None,
    availability=None,
):
    """Route stubbed ``uv tool run`` calls: the ``@latest`` version probe, then
    ``prechips availability`` (prints ``availability``, default no items, and
    is not recorded in the calls returned), each pinned ``prechips traveler`` run (writes its ``--out`` unless refused:
    ``sheets[profile]`` if given, else the profile's name) or ``prechips
    standing`` run. ``traveler(profile)`` and ``standing(cmd)`` return an exit
    code or ``(code, stderr)``. A browser call writes a PDF naming the sheet it
    printed, unless ``printed`` is False. The browser's layout probe
    (``work_lines``, not recorded in the calls) reports ``lines``: (op, count)
    pairs, one op of one line by default."""
    calls = []

    def run(cmd, **kwargs):
        if "--dump-dom" in cmd:
            result = json.dumps([["10", 1, 0]] if lines is None else lines)
            return subprocess.CompletedProcess(cmd, 0, f'<pre id="work-lines">{result}</pre>', "")
        if cmd[0] == _UV and "availability" in cmd:
            listed = availability if availability is not None else {"items": [], "unused": []}
            return subprocess.CompletedProcess(cmd, 0, json.dumps(listed), "")
        calls.append(cmd)
        if cmd[0] != _UV:
            if printed:
                pdf = next(arg for arg in cmd if arg.startswith("--print-to-pdf="))
                Path(pdf.split("=", 1)[1]).write_bytes(_pdf(cmd[-1]))
            return subprocess.CompletedProcess(cmd, 0, "", "")
        if f"{wrapper.PACKAGE}@latest" in cmd:
            return probe(cmd) if probe else subprocess.CompletedProcess(cmd, 0, f"{_VERSION}\n", "")
        if "--profile" in cmd:
            written = cmd[cmd.index("--profile") + 1]
            outcome = traveler(written) if traveler else 0
        else:
            written = "standing"
            outcome = standing(cmd) if standing else 0
        code, stderr = outcome if isinstance(outcome, tuple) else (outcome, "")
        if code == 0:
            Path(cmd[cmd.index("--out") + 1]).write_text(
                (sheets or {}).get(written, written), encoding="utf-8"
            )
        return subprocess.CompletedProcess(cmd, code, None, stderr)

    monkeypatch.setattr(wrapper.subprocess, "run", run)
    return calls


def _pdf(printed: str, sheets: int = 1) -> bytes:
    """A real PDF of ``sheets`` blank Letter pages whose subject names the page printed."""
    writer = PdfWriter()
    for _ in range(sheets):
        writer.add_blank_page(612, 792)
    writer.add_metadata({"/Subject": printed})
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def _printed(pdf: Path) -> str:
    """The page the stubbed browser printed into ``pdf``."""
    return PdfReader(pdf).metadata["/Subject"]


def test_latest_release_renders_pro_then_hobby_then_prints_hobby_pdf(process, monkeypatch):
    out, author = process
    author("smoke_part")
    calls = _uv_stub(monkeypatch)
    assert wrapper.main(["smoke_part", "--out", str(out)]) == 0
    probe, *runs, printing = calls
    assert probe[:5] == [_UV, "tool", "run", "--from", "prechips@latest"]
    pro, hobby = plans.traveler_paths("smoke_part", out)
    head = [_UV, "tool", "run", "--from", f"prechips=={_VERSION}", "prechips", "traveler",
            str(plans.plan_path("smoke_part"))]
    assert runs == [
        [*head, "--profile", "pro", "--out", str(pro)],
        [*head, "--profile", "hobby", "--out", str(hobby)],
    ]
    assert pro.read_text(encoding="utf-8") == "pro"
    assert hobby.read_text(encoding="utf-8") == "hobby"
    pdf = plans.traveler_pdf_path("smoke_part", out)
    assert pdf == hobby.parent / "smoke-part-traveler.pdf"
    assert printing[-1] == hobby.resolve().as_uri()
    assert _printed(pdf) == hobby.resolve().as_uri()


_WOOD_SHOP = '''[cutting_fluids.wood]
materials = ["white-oak"]
drill = "dry"
[cutting_fluids.cast_iron]
materials = ["gray-iron"]
drill = "dry"
'''


@pytest.mark.parametrize(
    ("material", "config"),
    [("white-oak", "wood"), ("gray-iron", "gray-iron"), ("lathe-c360", None), (None, None)],
)
def test_only_a_wood_or_gray_iron_plan_renders_with_its_turning_config(
    process, monkeypatch, material, config
):
    # Owner ruling 2026-12-02 (Q41 a): past 10 D in wood only, gated on the
    # plan's material as the shop's [cutting_fluids.wood] lists it; gray iron
    # likewise (delegated ruling (Main) 2026-12-09, Q78: gray iron drill_pecking max_ld 12 (short, breaking chips; pecked ≤1×D with full retract and reduced feed); precedent owner ruling Q41 a (wood max_ld 12); #2144).
    out, author = process
    author("smoke_part")
    if material is not None:
        plan = plans.plan_path("smoke_part")
        plan.write_text(f'title = "Smoke"\nmaterial_key = "{material}"\n', encoding="utf-8")
    shop = plans.PROCESS_ROOT / "shop"
    shop.mkdir()
    (shop / "fluids.toml").write_text(_WOOD_SHOP, encoding="utf-8")
    calls = _uv_stub(monkeypatch)
    assert wrapper.main(["smoke_part", "--out", str(out)]) == 0
    _probe, *runs, _printing = calls
    names = {"wood": plans.WOOD_TURNING_CONFIG.name, "gray-iron": plans.GRAY_IRON_TURNING_CONFIG.name}
    expected = [] if config is None else ["--turning-config", str(plans.PROCESS_ROOT / names[config])]
    assert [run[run.index("--out") + 2:] for run in runs] == [expected, expected]


def test_the_wood_turning_config_raises_only_the_drill_depth_limit():
    config = tomllib.loads(plans.WOOD_TURNING_CONFIG.read_text(encoding="utf-8"))
    assert config.keys() == {"pecking"} and config["pecking"].keys() == {"max_ld"}
    # Past prechips' packaged 10 D, deep enough for MHA-DT-08's hole.
    assert config["pecking"]["max_ld"] > 10.0
    assert plans.turning_config("dt_crank_handle") == plans.WOOD_TURNING_CONFIG
    assert plans.turning_config("dt_crank_handle_ferrule") is None


def _max_ld(stem: str) -> float:
    """The drill_pecking limit prechips renders ``stem`` with: its turning
    config's, else the packaged 10 D."""
    config = plans.turning_config(stem)
    if config is None:
        return 10.0
    return tomllib.loads(config.read_text(encoding="utf-8"))["pecking"]["max_ld"]


def test_gray_iron_drills_to_12_diameters_and_no_further(tmp_path):
    # delegated ruling (Main) 2026-12-09, Q78: gray iron drill_pecking max_ld 12 (short, breaking chips; pecked ≤1×D with full retract and reduced feed); precedent owner ruling Q41 a (wood max_ld 12); #2144.
    # MHA-DT-05's 2X Ø.295 holes, drilled right through from the counterbore
    # floors: 11.97 D passes in gray iron, not in steel, and 12.1 D does not
    # pass in gray iron either.
    plan = tomllib.loads(plans.plan_path("dt_cone_pivot_post").read_text(encoding="utf-8"))
    drill = next(
        op for setup in plan["setups"] for op in setup.get("operations", ())
        if op.get("tool") == "drill-m-taper-length"
    )
    hole_mm = plan["parameters"]["m_hole_mm"]
    assert drill["hole_depth_mm"] == "{{process.m_hole_mm}}"
    ld = hole_mm / 7.493
    assert ld == pytest.approx(11.97, abs=0.005)
    assert plans.turning_config("dt_cone_pivot_post") == plans.GRAY_IRON_TURNING_CONFIG
    assert 10.0 < ld <= _max_ld("dt_cone_pivot_post")
    assert 12.1 > _max_ld("dt_cone_pivot_post")
    config = tomllib.loads(plans.GRAY_IRON_TURNING_CONFIG.read_text(encoding="utf-8"))
    assert config.keys() == {"pecking"} and config["pecking"].keys() == {"max_ld"}
    # The same hole in a steel plan renders with prechips' packaged 10 D.
    root = tmp_path / "process"
    (root / "steel_part").mkdir(parents=True)
    (root / "steel_part" / "plan.toml").write_text('material_key = "4140-ht-28-32-hrc"\n', encoding="utf-8")
    (root / "shop").mkdir()
    (root / "shop" / "fluids.toml").write_text(_WOOD_SHOP, encoding="utf-8")
    assert plans.turning_config("steel_part", root) is None
    assert ld > 10.0


_FAMILY = '''title = "Smoke pair"
[[parts]]
id = "left"
file = "../../out/features/smoke_left/features.toml"
[[parts]]
id = "right"
file = "../../out/features/smoke_right/features.toml"
'''


def test_family_plan_adds_a_placeholder_pdf_per_part_pointing_to_the_shared_one(
    process, monkeypatch
):
    # Owner ruling 2026-11-24: a release ships "a placeholder pdf per part
    # that points to shared one".
    out, author = process
    author("smoke_pair")
    plans.plan_path("smoke_pair").write_text(_FAMILY, encoding="utf-8")
    assert plans.family_parts("smoke_pair") == {"left": "smoke_left", "right": "smoke_right"}
    assert plans.part_stems("smoke_pair") == ("smoke_left", "smoke_right")
    calls = _uv_stub(monkeypatch)
    assert wrapper.main(["smoke_pair", "--out", str(out)]) == 0
    _probe, pro, hobby, left, right, *printing = calls
    directory = plans.traveler_dir("smoke_pair", out)
    shared = "smoke-pair-traveler.pdf"
    for part_id, slug, cmd in (("left", "smoke-left", left), ("right", "smoke-right", right)):
        # The same plan and checks as the shipped sheet, then the pointer page.
        assert cmd[: len(hobby) - 1] == hobby[:-1]
        assert cmd[len(hobby) - 1 :] == [
            str(directory / f"{slug}-traveler.html"),
            "--placeholder", part_id, "--shared-file", shared,
        ]
    assert [Path(cmd[-1].removeprefix("file:///")).name for cmd in printing] == [
        "traveler-hobby.html", "smoke-left-traveler.html", "smoke-right-traveler.html",
    ]
    pdfs = plans.traveler_pdf_paths("smoke_pair", out)
    assert [pdf.name for pdf in pdfs] == [
        shared, "smoke-left-traveler.pdf", "smoke-right-traveler.pdf",
    ]
    assert [_printed(pdf) for pdf in pdfs] == [cmd[-1] for cmd in printing]
    assert set(plans.traveler_outputs("smoke_pair", out)) == {
        *plans.traveler_paths("smoke_pair", out), *pdfs,
        directory / "smoke-left-traveler.html", directory / "smoke-right-traveler.html",
    }
    # A print that fails on any of them leaves no sheet at all.
    _uv_stub(monkeypatch, printed=False)
    assert wrapper.main(["smoke_pair", "--out", str(out)]) == 1
    assert not any(path.exists() for path in plans.traveler_outputs("smoke_pair", out))


def test_a_render_first_removes_every_sheet_a_previous_one_left(process, monkeypatch):
    # A placeholder of a part the family plan no longer names.
    out, author = process
    author("smoke_pair")
    plans.plan_path("smoke_pair").write_text(_FAMILY, encoding="utf-8")
    directory = plans.traveler_dir("smoke_pair", out)
    directory.mkdir(parents=True)
    dropped = [directory / "smoke-gone-traveler.html", directory / "smoke-gone-traveler.pdf"]
    for path in dropped:
        path.write_text("previous success", encoding="utf-8")
    _uv_stub(monkeypatch)
    assert wrapper.main(["smoke_pair", "--out", str(out)]) == 0
    assert not any(path.exists() for path in dropped)


@pytest.mark.parametrize(
    "file",
    [
        "../../out/features/../features.toml",
        "../../out/features/smoke_pair/features.toml",
        "out/features/smoke_right/features.toml",
        # Read as one path on Windows only: the binding is spelled one way.
        "..\\\\..\\\\out\\\\features\\\\smoke_right\\\\features.toml",
    ],
)
def test_a_family_binding_the_wrapper_refuses_renders_nothing(process, monkeypatch, file):
    out, author = process
    author("smoke_pair")
    plans.plan_path("smoke_pair").write_text(
        _FAMILY.replace("../../out/features/smoke_right/features.toml", file), encoding="utf-8"
    )
    previous = (*plans.traveler_paths("smoke_pair", out), plans.traveler_pdf_path("smoke_pair", out))
    previous[0].parent.mkdir(parents=True)
    for path in previous:
        path.write_text("previous success", encoding="utf-8")
    with pytest.raises(ValueError):
        plans.family_parts("smoke_pair")
    calls = _uv_stub(monkeypatch)
    assert wrapper.main(["smoke_pair", "--out", str(out)]) == 2
    assert calls == []
    assert not any(path.exists() for path in previous)


def test_latest_version_reads_the_probe_output(monkeypatch):
    def run(cmd, **kwargs):
        assert cmd[:7] == [_UV, "tool", "run", "--from", "prechips@latest", "python", "-c"]
        return subprocess.CompletedProcess(cmd, 0, "0.9.0\r\n", "")

    monkeypatch.setattr(wrapper.subprocess, "run", run)
    assert wrapper.latest_version(_UV) == "0.9.0"


def test_refusal_propagates_and_removes_previous_travelers(process, monkeypatch):
    out, author = process
    author("refused_part")
    paths = plans.traveler_outputs("refused_part", out)
    paths[0].parent.mkdir(parents=True)
    for path in paths:
        path.write_text("previous success", encoding="utf-8")
    calls = _uv_stub(
        monkeypatch, traveler=lambda profile: (2, "prechips: stock_fit: blank too short\n"),
    )
    assert wrapper.main(["refused_part", "--out", str(out)]) == 2
    assert not any(path.exists() for path in paths)
    assert len(calls) == 2  # the probe, then the refused pro run only


def test_hobby_refusal_removes_the_pro_traveler(process, monkeypatch):
    out, author = process
    author("smoke_part")
    _uv_stub(monkeypatch, traveler=lambda profile: 0 if profile == "pro" else 2)
    assert wrapper.main(["smoke_part", "--out", str(out)]) == 2
    assert not any(path.exists() for path in plans.traveler_outputs("smoke_part", out))


def test_failed_print_removes_every_traveler(process, monkeypatch):
    out, author = process
    author("smoke_part")
    _uv_stub(monkeypatch, printed=False)
    assert wrapper.main(["smoke_part", "--out", str(out)]) == 1
    assert not any(path.exists() for path in plans.traveler_outputs("smoke_part", out))


def test_a_bundle_not_built_from_this_checkout_refuses_before_any_render(process, monkeypatch):
    out, author = process
    author("smoke_part")
    paths = plans.traveler_outputs("smoke_part", out)
    paths[0].parent.mkdir(parents=True)
    for path in paths:
        path.write_text("previous success", encoding="utf-8")
    monkeypatch.setattr(
        wrapper._features_provenance, "features_current",
        lambda stem, _out: [f"geometry input changed since the bundle was built: cad/scripts/build_{stem}.py"],
    )
    calls = _uv_stub(monkeypatch)
    assert wrapper.main(["smoke_part", "--out", str(out)]) == 2
    assert calls == []
    assert not any(path.exists() for path in paths)


def test_a_drill_entry_hazard_refuses_before_any_render(process, monkeypatch):
    out, author = process
    author("smoke_part")
    paths = plans.traveler_outputs("smoke_part", out)
    paths[0].parent.mkdir(parents=True)
    for path in paths:
        path.write_text("previous success", encoding="utf-8")
    monkeypatch.setattr(
        wrapper.drill_entry, "check",
        lambda stem, _out: [f"{stem}: flat_pin_hole open on one side to bore: undeclared"],
    )
    calls = _uv_stub(monkeypatch)
    assert wrapper.main(["smoke_part", "--out", str(out)]) == 2
    assert calls == []
    assert not any(path.exists() for path in paths)


def test_an_over_fine_micrometer_refuses_after_the_renders_and_prints_nothing(process, monkeypatch):
    out, author = process
    author("smoke_part")
    monkeypatch.setattr(
        wrapper.gauge_choice, "check",
        lambda stem, _uv, _version: [f"{stem} Op 30: micrometers on .4300–.4500 in"],
    )
    calls = _uv_stub(monkeypatch)
    assert wrapper.main(["smoke_part", "--out", str(out)]) == 2
    assert all(cmd[0] == _UV for cmd in calls)  # no browser print
    assert not any(path.exists() for path in plans.traveler_outputs("smoke_part", out))


@pytest.mark.parametrize(
    ("code", "stderr", "expected"),
    [
        (2, "error: Failed to fetch prechips==9.9.9\n", 1),  # uv's own failure
        (2, "prechips: plan refused\n", 2),
    ],
)
def test_a_failed_gauge_probe_exits_as_uv_or_prechips_failed(process, monkeypatch, code, stderr, expected):
    out, author = process
    author("smoke_part")

    def fail(_stem, _uv, _version):
        raise wrapper.gauge_choice.ProbeFailed("probe failed", code, stderr)

    monkeypatch.setattr(wrapper.gauge_choice, "check", fail)
    _uv_stub(monkeypatch)
    assert wrapper.main(["smoke_part", "--out", str(out)]) == expected
    assert not any(path.exists() for path in plans.traveler_outputs("smoke_part", out))


def test_the_browser_prints_inside_a_host_print_slot(process, monkeypatch, tmp_path):
    monkeypatch.setattr(wrapper, "PRINT_SLOTS", 1)
    held = []

    def run(cmd, **kwargs):
        with pytest.raises(Timeout):
            FileLock(f"{wrapper.print_lock_path()}.0").acquire(timeout=0)
        held.append(kwargs["timeout"])
        pdf = next(arg for arg in cmd if arg.startswith("--print-to-pdf="))
        Path(pdf.split("=", 1)[1]).write_bytes(_pdf(cmd[-1]))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(wrapper.subprocess, "run", run)
    html = tmp_path / "sheet.html"
    html.write_text("<p>sheet</p>", encoding="utf-8")
    wrapper.print_pdf(str(tmp_path / "browser.exe"), html, tmp_path / "sheet.pdf")
    assert held == [wrapper.PRINT_TIMEOUT_S]
    # The slot is free again once the print returns.
    FileLock(f"{wrapper.print_lock_path()}.0").acquire(timeout=0).lock.release()


def test_a_print_waits_while_every_host_slot_is_held(process, monkeypatch):
    # Concurrent prints on a loaded submitter ran past the limit (#3460).
    path = wrapper.print_lock_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    others = [FileLock(f"{path}.{index}") for index in range(wrapper.PRINT_SLOTS)]
    for lock in others:
        lock.acquire(timeout=0)
    refused = threading.Event()
    entered = threading.Event()
    free_slot = wrapper._free_slot

    def observed(lock_path):
        lock = free_slot(lock_path)
        if lock is None:
            refused.set()
        return lock

    monkeypatch.setattr(wrapper, "_free_slot", observed)

    def printer():
        with wrapper.print_slot(poll_s=0.01):
            entered.set()

    thread = threading.Thread(target=printer, daemon=True)
    thread.start()
    try:
        # Generous hang guards, not timing windows: the refusal is observed.
        assert refused.wait(60)
        assert not entered.is_set()
        others[-1].release()
        assert entered.wait(60)
    finally:
        for lock in others:
            lock.release(force=True)
        thread.join(60)


def test_a_picture_finding_not_in_the_baseline_refuses_before_printing(
    process, monkeypatch, tmp_path
):
    out, author = process
    author("smoke_part")
    # A leader drawn through its own label (dt_cone_tip_block's, cut down).
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300" font-size="13">'
        '<text x="20" y="196">on the vise bed</text>'
        '<line class="leader" x1="60" y1="196" x2="117.92" y2="224"/></svg>'
    )
    picture = base64.b64encode(svg.encode()).decode()
    hobby = f'<img src="data:image/svg+xml;base64,{picture}" alt="From the front">'
    baseline = tmp_path / "picture-clip-baseline.toml"
    baseline.write_text("[plans]\n", encoding="utf-8")
    monkeypatch.setattr(picture_clip, "BASELINE", baseline)
    errors = []
    monkeypatch.setattr(wrapper._telemetry, "error", lambda message, **_: errors.append(message))
    calls = _uv_stub(monkeypatch, sheets={"hobby": hobby})
    assert wrapper.main(["smoke_part", "--out", str(out)]) == 2
    assert not any(path.exists() for path in plans.traveler_outputs("smoke_part", out))
    assert all(cmd[0] == _UV for cmd in calls)  # nothing printed
    assert "new: LEADER | From the front | on the vise bed" in errors[0]
    # Listed in the baseline, the same sheet renders and prints.
    baseline.write_text(
        '[plans.smoke_part]\nfindings = ["LEADER | From the front | on the vise bed"]\n',
        encoding="utf-8",
    )
    assert wrapper.main(["smoke_part", "--out", str(out)]) == 0


def test_a_picture_gate_error_refuses_and_removes_every_output(process, monkeypatch, tmp_path):
    out, author = process
    author("smoke_part")
    # Malformed picture XML: the gate cannot measure it, so the render fails
    # like a refusal, every output removed, nothing printed.
    picture = base64.b64encode(b"<svg xmlns='http://www.w3.org/2000/svg'><text>").decode()
    hobby = f'<img src="data:image/svg+xml;base64,{picture}" alt="From the front">'
    monkeypatch.setattr(picture_clip, "BASELINE", tmp_path / "missing-baseline.toml")
    errors = []
    monkeypatch.setattr(wrapper._telemetry, "error", lambda message, **_: errors.append(message))
    calls = _uv_stub(monkeypatch, sheets={"hobby": hobby})
    assert wrapper.main(["smoke_part", "--out", str(out)]) == 2
    assert not any(path.exists() for path in plans.traveler_outputs("smoke_part", out))
    assert all(cmd[0] == _UV for cmd in calls)
    assert any("smoke_part: no element found" in message for message in errors)


def test_an_operation_over_its_printed_line_limits_refuses_before_printing(process, monkeypatch):
    out, author = process
    author("smoke_part")
    errors = []
    monkeypatch.setattr(wrapper._telemetry, "error", lambda message, **_: errors.append(message))
    calls = _uv_stub(monkeypatch, lines=[["10", 6, 4], ["20", 7, 0], ["30", 2, 5]])
    assert wrapper.main(["smoke_part", "--out", str(out)]) == 2
    assert not any(path.exists() for path in plans.traveler_outputs("smoke_part", out))
    assert all(cmd[0] == _UV for cmd in calls)  # nothing printed
    assert "Op 20: 7 printed lines in its Work cell" in errors[0]
    assert "Op 30: 5 printed lines in its Check paragraph" in errors[0]
    assert "Op 10" not in errors[0]


def test_printed_provenance_or_a_bare_hand_cell_refuses_before_printing(process, monkeypatch):
    out, author = process
    author("smoke_part")
    errors = []
    monkeypatch.setattr(wrapper._telemetry, "error", lambda message, **_: errors.append(message))
    sheet = (
        "<html><body><dl><dt>Bond:</dt><dd>strength accepted by the shop, not from a data sheet</dd></dl>"
        '<table><tr><td>10</td><td><div class="text">Tap it.</div></td>'
        '<td><div class="text setting-value">hand</div></td></tr></table></body></html>'
    )
    calls = _uv_stub(monkeypatch, sheets={"hobby": sheet})
    assert wrapper.main(["smoke_part", "--out", str(out)]) == 2
    assert not any(path.exists() for path in plans.traveler_outputs("smoke_part", out))
    assert all(cmd[0] == _UV for cmd in calls)  # nothing printed
    assert "not from a data sheet" in errors[0]
    assert "unqualified 'hand'" in errors[0]


def test_missing_browser_fails_before_any_sheet(process, monkeypatch, tmp_path):
    out, author = process
    author("smoke_part")
    monkeypatch.delenv(wrapper.BROWSER_ENV)
    monkeypatch.setattr(wrapper.shutil, "which", lambda _name: None)
    for variable in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        monkeypatch.setenv(variable, str(tmp_path / "no-browser"))
    calls = _uv_stub(monkeypatch)
    assert wrapper.main(["smoke_part", "--out", str(out)]) == 1
    assert calls == []
    with pytest.raises(RuntimeError, match="no Edge or Chrome found"):
        wrapper.browser()


# uv's own diagnostics, as uv 0.9.8 printed them when provoked on this host:
# an unreachable index exits 2 with ``error:``; an unresolvable pin exits 1 with ``×``.
@pytest.mark.parametrize(("code", "stderr"), [
    (2, "error: Failed to fetch: `https://pypi.org/simple/prechips/`\n"
        "  Caused by: Request failed after 3 retries\n"),
    (1, "  × No solution found when resolving tool dependencies:\n"
        "  ╰─▶ Because there is no version of prechips==9.9.9 and you require\n"),
])
def test_uv_failure_during_render_is_not_a_refusal(process, monkeypatch, code, stderr):
    out, author = process
    author("smoke_part")
    _uv_stub(monkeypatch, traveler=lambda profile: 0 if profile == "pro" else (code, stderr))
    assert wrapper.main(["smoke_part", "--out", str(out)]) == 1
    assert not any(path.exists() for path in plans.traveler_outputs("smoke_part", out))
    assert wrapper.uv_error(stderr) is not None
    assert wrapper.uv_error("usage: prechips ...\nprechips: error: bad plan\n") is None


def test_missing_plan_fails_without_running_uv(process, monkeypatch):
    out, _author = process
    monkeypatch.setattr(
        wrapper.subprocess, "run",
        lambda *args, **kwargs: pytest.fail("uv ran without a plan"),
    )
    assert wrapper.main(["unplanned_part", "--out", str(out)]) == 2
    assert not any(path.exists() for path in plans.traveler_outputs("unplanned_part", out))


def test_unreachable_pypi_fails_before_any_sheet(process, monkeypatch):
    out, author = process
    author("smoke_part")
    paths = plans.traveler_paths("smoke_part", out)
    paths[0].parent.mkdir(parents=True)
    paths[0].write_text("previous success", encoding="utf-8")
    calls = _uv_stub(
        monkeypatch,
        probe=lambda cmd: subprocess.CompletedProcess(cmd, 2, "", "error: Failed to fetch"),
    )
    assert wrapper.main(["smoke_part", "--out", str(out)]) == 1
    assert len(calls) == 1
    assert not any(path.exists() for path in paths)
    with pytest.raises(RuntimeError, match="network access to PyPI is required"):
        wrapper.latest_version(_UV)


def test_missing_uv_fails_clearly(process, monkeypatch):
    out, author = process
    author("smoke_part")
    monkeypatch.delenv("UV")
    monkeypatch.setattr(wrapper.shutil, "which", lambda _name: None)
    monkeypatch.setattr(
        wrapper.subprocess, "run",
        lambda *args, **kwargs: pytest.fail("ran without uv"),
    )
    assert wrapper.main(["smoke_part", "--out", str(out)]) == 1
    with pytest.raises(RuntimeError, match="uv was not found"):
        wrapper._uv()


@pytest.fixture
def shop(tmp_path, monkeypatch):
    directory = tmp_path / "process" / "shop"
    directory.mkdir(parents=True)
    (directory / "common.toml").write_text("[standing]\n", encoding="utf-8")
    monkeypatch.setattr(plans, "SHOP_DIR", directory)
    return directory


def test_standing_renders_the_shop_page_and_prints_it_beside(process, shop, monkeypatch):
    out, _author = process
    calls = _uv_stub(monkeypatch)
    monkeypatch.setattr(wrapper._config, "release_revision", lambda: "v99")
    assert wrapper.main(["--standing", "--out", str(out)]) == 0
    probe, render, printing = calls
    assert probe[:5] == [_UV, "tool", "run", "--from", "prechips@latest"]
    html, pdf = wrapper.standing_paths(out)
    directory = out / "travelers" / "shop-standing-instructions"
    assert (html, pdf) == (
        directory / "shop-standing-instructions.html", directory / "shop-standing-instructions.pdf",
    )
    # The header names the page and the release it ships in (release.yaml).
    assert render == [
        _UV, "tool", "run", "--from", f"prechips=={_VERSION}", "prechips", "standing",
        str(shop), "--out", str(html), "--identifier", "shop-standing-instructions",
        "--revision", "v99",
    ]
    assert html.read_text(encoding="utf-8") == "standing"
    assert printing[-1] == html.resolve().as_uri()
    assert _printed(pdf) == html.resolve().as_uri()


def test_standing_on_any_number_of_sheets_passes(process, shop, monkeypatch):
    # Owner 2026-12-09: the standing page has no sheet limit.
    out, _author = process
    _uv_stub(monkeypatch)
    monkeypatch.setattr(
        wrapper, "print_pdf",
        lambda _browser, html, pdf: pdf.write_bytes(_pdf(html.resolve().as_uri(), sheets=3)),
    )
    assert wrapper.main(["--standing", "--out", str(out)]) == 0
    assert all(path.exists() for path in wrapper.standing_paths(out))


def _previous_standing(out: Path) -> tuple[Path, Path]:
    paths = wrapper.standing_paths(out)
    paths[0].parent.mkdir(parents=True)
    for path in paths:
        path.write_text("previous success", encoding="utf-8")
    return paths


def test_standing_on_a_prechips_without_the_command_names_the_release_it_needs(
    process, shop, monkeypatch,
):
    out, _author = process
    paths = _previous_standing(out)
    errors = []
    monkeypatch.setattr(wrapper._telemetry, "error", lambda message, **_: errors.append(message))
    # argparse's refusal of an unknown subcommand, as an older prechips prints it.
    stderr = (
        "usage: prechips [-h] {traveler} ...\n"
        "prechips: error: argument command: invalid choice: 'standing' (choose from traveler)\n"
    )
    calls = _uv_stub(monkeypatch, standing=lambda _cmd: (2, stderr))
    assert wrapper.main(["--standing", "--out", str(out)]) == 1
    assert len(calls) == 2  # the probe, then the refused render; no print
    assert not any(path.exists() for path in paths)
    assert errors == [
        f"standing: prechips {_VERSION} has no `standing` command; the shop standing page "
        f"needs the first prechips release that adds `prechips standing` (newer than {_VERSION})"
    ]


def test_standing_on_a_prechips_without_the_header_flags_names_the_release_it_needs(
    process, shop, monkeypatch,
):
    out, _author = process
    paths = _previous_standing(out)
    errors = []
    monkeypatch.setattr(wrapper._telemetry, "error", lambda message, **_: errors.append(message))
    stderr = (
        "usage: prechips [-h] {traveler,standing} ...\n"
        "prechips: error: unrecognized arguments: --identifier shop-standing-instructions "
        "--revision v56\n"
    )
    calls = _uv_stub(monkeypatch, standing=lambda _cmd: (2, stderr))
    assert wrapper.main(["--standing", "--out", str(out)]) == 1
    assert len(calls) == 2
    assert not any(path.exists() for path in paths)
    assert errors == [
        f"standing: prechips {_VERSION}'s `standing` takes no --identifier or --revision; "
        "the page's header needs prechips 0.11.86 or newer"
    ]


@pytest.mark.parametrize(("outcome", "code"), [
    ((2, "prechips: shop: [notes.burrs] has no text\n"), 2),
    ((2, "error: Failed to fetch: `https://pypi.org/simple/prechips/`\n"), 1),
])
def test_standing_refusal_or_uv_failure_removes_the_page(process, shop, monkeypatch, outcome, code):
    out, _author = process
    paths = _previous_standing(out)
    _uv_stub(monkeypatch, standing=lambda _cmd: outcome)
    assert wrapper.main(["--standing", "--out", str(out)]) == code
    assert not any(path.exists() for path in paths)


def test_standing_failed_print_removes_the_page(process, shop, monkeypatch):
    out, _author = process
    _uv_stub(monkeypatch, printed=False)
    assert wrapper.main(["--standing", "--out", str(out)]) == 1
    assert not any(path.exists() for path in wrapper.standing_paths(out))


@pytest.mark.parametrize(("printed", "error"), [
    (lambda uri: _pdf(uri, sheets=0), "the page prints on 0 sheets"),
    (lambda uri: b"%PDF-1.4 " + uri.encode(), "shop-standing-instructions.pdf is not a readable PDF"),
])
def test_standing_print_without_a_sheet_fails_and_removes_the_page(
    process, shop, monkeypatch, printed, error,
):
    out, _author = process
    _uv_stub(monkeypatch)
    errors = []
    monkeypatch.setattr(wrapper._telemetry, "error", lambda message, **_: errors.append(message))
    monkeypatch.setattr(
        wrapper, "print_pdf",
        lambda _browser, html, pdf: pdf.write_bytes(printed(html.resolve().as_uri())),
    )
    assert wrapper.main(["--standing", "--out", str(out)]) == 1
    assert not any(path.exists() for path in wrapper.standing_paths(out))
    assert len(errors) == 1 and errors[0].startswith(f"standing: {error}")


def test_standing_without_shop_files_fails_without_running_uv(process, tmp_path, monkeypatch):
    out, _author = process
    monkeypatch.setattr(plans, "SHOP_DIR", tmp_path / "empty-shop")
    monkeypatch.setattr(
        wrapper.subprocess, "run",
        lambda *args, **kwargs: pytest.fail("uv ran without a shop"),
    )
    assert wrapper.main(["--standing", "--out", str(out)]) == 2


@pytest.mark.parametrize("argv", [[], ["smoke_part", "--standing"]])
def test_a_stem_or_standing_but_not_both(argv):
    with pytest.raises(SystemExit) as raised:
        wrapper.main(argv)
    assert raised.value.code == 2


def test_enrolment_requires_positive_cad_revision_marker(tmp_path):
    import _cam_programs

    for stem, content in (
        ("b_part", 'revision = "{{cad.revision}}"\n'),
        ("a_part", 'revision = "A"\n'),
        ("c_part", 'revision = "placeholder"\n'),
        ("d_part", 'revision = "placehlder"\n'),
        ("e_part", 'title = "No revision"\n'),
    ):
        (tmp_path / stem).mkdir()
        (tmp_path / stem / "plan.toml").write_text(content, encoding="utf-8")
    (tmp_path / "b_part" / "cam.py").write_text('PROGRAMS = (("b-part-01-face", ("face",)),)\n', encoding="utf-8")
    enrolled, errors = plans.scan_plans(tmp_path)
    assert enrolled == ("b_part",)
    assert errors == {}
    assert plans.enrolled_stems(tmp_path) == ("b_part",)
    assert _cam_programs.cam_stems(tmp_path) == ("b_part",)
    assert _cam_programs.cam_errors(tmp_path) == {}


def test_an_unreadable_plan_or_cam_recipe_is_reported_per_stem_without_raising(tmp_path):
    import _cam_programs

    (tmp_path / "good_part").mkdir()
    (tmp_path / "good_part" / "plan.toml").write_text(
        'revision = "{{cad.revision}}"\n', encoding="utf-8"
    )
    (tmp_path / "bad_part").mkdir()
    (tmp_path / "bad_part" / "plan.toml").write_text("revision = \n", encoding="utf-8")
    (tmp_path / "bad_part" / "cam.py").write_text('PROGRAMS = (("bad-01-x", ("x",)),)\n', encoding="utf-8")
    (tmp_path / "orphan_cam").mkdir()
    (tmp_path / "orphan_cam" / "plan.toml").write_text('revision = "placehlder"\n', encoding="utf-8")
    (tmp_path / "orphan_cam" / "cam.py").write_text('PROGRAMS = (("orphan-01-x", ("x",)),)\n', encoding="utf-8")
    (tmp_path / "bad_cam").mkdir()
    (tmp_path / "bad_cam" / "plan.toml").write_text('revision = "{{cad.revision}}"\n', encoding="utf-8")
    (tmp_path / "bad_cam" / "cam.py").write_text("def broken(:\n", encoding="utf-8")
    (tmp_path / "bad_cam_type").mkdir()
    (tmp_path / "bad_cam_type" / "plan.toml").write_text('revision = "{{cad.revision}}"\n', encoding="utf-8")
    (tmp_path / "bad_cam_type" / "cam.py").write_text("PROGRAMS = None\n", encoding="utf-8")
    (tmp_path / "bad_parts_type").mkdir()
    (tmp_path / "bad_parts_type" / "plan.toml").write_text(
        'revision = "{{cad.revision}}"\nparts = 123\n', encoding="utf-8"
    )

    enrolled, errors = plans.scan_plans(tmp_path)
    assert enrolled == ("bad_cam", "bad_cam_type", "good_part")
    assert set(errors) == {"bad_part", "bad_parts_type"}
    assert "unreadable process plan" in errors["bad_part"]
    assert "invalid process plan" in errors["bad_parts_type"]

    cam_errs = _cam_programs.cam_errors(tmp_path)
    assert set(cam_errs) == {"bad_part", "orphan_cam", "bad_cam", "bad_cam_type"}
    assert "unreadable process plan" in cam_errs["bad_part"]
    assert "no enrolled plan" in cam_errs["orphan_cam"]
    assert "unreadable CAM recipe" in cam_errs["bad_cam"]
    assert "unreadable CAM recipe" in cam_errs["bad_cam_type"]


def test_repo_has_no_plan_or_cam_enrolment_errors():
    import _cam_programs

    assert plans.PLAN_ERRORS == {}
    assert _cam_programs.CAM_ERRORS == {}


def test_shop_files_are_the_directory_tomls_prechips_reads(tmp_path):
    for name in ("pd.toml", "common.toml", ".draft.toml", "notes.txt"):
        (tmp_path / name).write_text("", encoding="utf-8")
    (tmp_path / "nested").mkdir()
    (tmp_path / "nested" / "x.toml").write_text("", encoding="utf-8")
    assert [path.name for path in plans.shop_files(tmp_path)] == [
        "common.toml",
        "pd.toml",
    ]


def test_standing_tool_changes_row_says_hands_clear():
    """The shop page carries the M6-stop safety sentence once, so a converted
    sheet need not (delegated ruling 2026-11-26, Main, no precedent, owner review #2144)."""
    page = tomllib.loads((plans.PROCESS_ROOT / "shop" / "standing.toml").read_text(encoding="utf-8"))
    rows = dict(page["notes"]["standing-mill"]["rows"])
    assert rows["Tool changes"].endswith("Press Cycle Start only with hands clear.")


def test_a_render_refuses_availability_the_stock_list_reads_otherwise(process, monkeypatch):
    # prechips availability and stock_bom.plan_availability read the same plan
    # and inventory: an item they disagree on refuses the render, every
    # output removed.
    out, author = process
    author("smoke_part")
    listed = {"items": [{"key": "jaws", "status": "to_order"}], "unused": []}
    _uv_stub(monkeypatch, availability=listed)
    errors = []
    monkeypatch.setattr(wrapper._telemetry, "error", lambda message, **_: errors.append(message))
    assert wrapper.main(["smoke_part", "--out", str(out)]) == 2
    assert "jaws: prechips to_order vs stock_bom not used" in errors[-1]
    assert not any(path.exists() for path in plans.traveler_paths("smoke_part", out))


def test_an_unreadable_availability_listing_refuses_the_render(process, monkeypatch):
    out, author = process
    author("smoke_part")
    _uv_stub(monkeypatch, availability={"unexpected": []})
    monkeypatch.setattr(wrapper._telemetry, "error", lambda message, **_: None)
    assert wrapper.main(["smoke_part", "--out", str(out)]) == 2
    assert not any(path.exists() for path in plans.traveler_paths("smoke_part", out))
