"""Every beam.hold = "solid" declaration and kind = "drill" cut must match physics.

Issue #4269:
- Declaring ``beam.hold = "solid"`` suppresses prechips' ``milling_deflection``
  beam-bending screen. Setups over parallel gaps, spoked windows, or
  cantilevered flanges must model their real bending span instead
  (``between`` or ``cantilever``). Only setups audited as seated on continuous
  solid metal directly beneath every cut remain in ``AUDITED_SOLID_BEAMS``.
- Declaring ``kind = "drill"`` applies the twist-drill thrust model. Only
  drills (twist, centre, or spot drills) and chucking reamers (prechips has no
  ``"ream"`` kind) may use ``kind = "drill"``; end mills, chamfer mills, and
  countersinks taking pure axial Z plunges must use ``kind = "plunge"``.
"""

from __future__ import annotations

import re
import tomllib

import pytest

import _process_plans

ALL_PLANS = sorted(
    path.parent.name for path in _process_plans.PROCESS_ROOT.glob("*/plan.toml")
)
SHOP_TOOLS = _process_plans.load_shop()["tools"]

_CENTRE_OR_SPOT_DRILL_RE = re.compile(
    r"\b(?:cent(?:re|er)|spot(?:ting)?)\s+drills?\b"
    r"|\bcombined\s+drill\s+and\s+countersink\b",
    re.I,
)
_DRILL_OR_REAMER_RE = re.compile(r"\b(?:drills?|reamers?)\b", re.I)
_NON_DRILL_TOOL_RE = re.compile(
    r"\b(?:end\s*mills?|chamfer(?:ing)?|countersinks?"
    r"|drill\s+(?:chuck|rod|cover|america)|dies?|taps?|boring|broach|saws?)\b",
    re.I,
)

# (stem, 1-based setup index, 1-based operation index inside setup or None)
# Audited in #4281 as sitting directly on solid steel/cast iron under the cut:
# - dt_cone_swing_platform S4 op#5/#7: blind drills over the 5th 1-2-3 block
#   directly supporting the spoil plate's pivot end.
# - fr_rocker_arm_support S2: uncut 3 x 8 x 8 in block seated flat on the
#   cast-iron mill table with all four foot holes clear of the middle T-slot.
AUDITED_SOLID_BEAMS: frozenset[tuple[str, int, int | None]] = frozenset(
    {
        ("dt_cone_swing_platform", 4, 5),
        ("dt_cone_swing_platform", 4, 7),
        ("fr_rocker_arm_support", 2, None),
    }
)


def solid_beam_locations(document: dict, stem: str) -> set[tuple[str, int, int | None]]:
    """Return every setup- or op-level location in ``document`` with ``beam.hold == 'solid'``."""
    found: set[tuple[str, int, int | None]] = set()
    for setup_idx, setup in enumerate(document.get("setups", ()), 1):
        beam = setup.get("beam")
        if isinstance(beam, dict) and beam.get("hold") == "solid":
            found.add((stem, setup_idx, None))
        for op_idx, op in enumerate(setup.get("operations", ()), 1):
            op_beam = op.get("beam")
            if isinstance(op_beam, dict) and op_beam.get("hold") == "solid":
                found.add((stem, setup_idx, op_idx))
    return found


def unaudited_solid_beams(
    document: dict,
    stem: str,
    audited: frozenset[tuple[str, int, int | None]] = AUDITED_SOLID_BEAMS,
) -> list[str]:
    """Return human-readable findings for every unaudited ``beam.hold == 'solid'``."""
    return [
        f"{stem} Setup {setup_idx}"
        f"{f' op#{op_idx}' if op_idx is not None else ''}: "
        'unaudited beam.hold = "solid"'
        for _stem, setup_idx, op_idx in sorted(
            solid_beam_locations(document, stem) - audited,
            key=lambda loc: (loc[0], loc[1], loc[2] or 0),
        )
    ]


@pytest.mark.parametrize("stem", ALL_PLANS)
def test_no_plan_has_an_unaudited_solid_beam(stem: str) -> None:
    document = tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))
    found = unaudited_solid_beams(document, stem)
    assert found == [], "\n".join(found)


def test_every_audited_solid_beam_entry_still_exists() -> None:
    observed: set[tuple[str, int, int | None]] = set()
    for stem in ALL_PLANS:
        document = tomllib.loads(
            _process_plans.plan_path(stem).read_text(encoding="utf-8")
        )
        observed |= solid_beam_locations(document, stem)
    assert observed == AUDITED_SOLID_BEAMS


def test_cam_fixture_s4_and_front_nut_s2_model_their_parallel_gaps() -> None:
    cam_fixture = tomllib.loads(
        _process_plans.plan_path("dt_cylinder_gear_tl_cam_fixture").read_text(
            encoding="utf-8"
        )
    )
    s4 = cam_fixture["setups"][3]
    assert s4["beam"]["axis"] == "y"
    assert s4["beam"]["hold"] == "between"
    assert s4["beam"]["supports_mm"] == [
        "{{process.parallel_thickness_mm}}",
        pytest.approx(82.55 - 3.175),
    ]
    cuts = {
        cut["name"]: cut
        for op in s4["operations"]
        for cut in op.get("milling_cuts", ())
    }
    for name in ("stub spot", "stub drill", "stub ream"):
        assert cuts[name]["stations_mm"] == ["{{cad.stub_hole_y_from_min_mm}}"]
    for name in ("pin spot", "pin drill", "pin ream"):
        assert cuts[name]["stations_mm"] == ["{{cad.clock_pin_hole_y_from_min_mm}}"]

    front_nut = tomllib.loads(
        _process_plans.plan_path("pd_transgear_front_nut").read_text(encoding="utf-8")
    )
    s2 = front_nut["setups"][1]
    assert s2["beam"]["axis"] == "y"
    assert s2["beam"]["hold"] == "between"
    assert s2["beam"]["supports_mm"] == [pytest.approx(3.175), pytest.approx(9.525)]
    nut_cuts = {
        cut["name"]: cut
        for op in s2["operations"]
        for cut in op.get("milling_cuts", ())
    }
    assert nut_cuts["spanner spot"]["stations_mm"] == [pytest.approx(6.35)]
    assert nut_cuts["spanner drill"]["stations_mm"] == [pytest.approx(6.35)]
    assert nut_cuts["spanner drill"]["phase"] == "finish"


def test_unaudited_setup_and_op_solid_beams_are_refused() -> None:
    document = {
        "setups": [
            {
                "beam": {"axis": "x", "hold": "solid"},
                "operations": [
                    {"beam": {"axis": "y", "hold": "solid"}},
                    {"beam": {"axis": "y", "hold": "between"}},
                ],
            }
        ]
    }
    assert unaudited_solid_beams(document, "synthetic") == [
        'synthetic Setup 1: unaudited beam.hold = "solid"',
        'synthetic Setup 1 op#1: unaudited beam.hold = "solid"',
    ]


def test_audited_solid_and_non_solid_beams_pass() -> None:
    document = {
        "setups": [
            {
                "beam": {"axis": "y", "hold": "between"},
                "operations": [{"beam": {"axis": "x", "hold": "solid"}}],
            },
            {"beam": "other", "operations": []},
        ]
    }
    assert (
        unaudited_solid_beams(
            document, "synthetic", audited=frozenset({("synthetic", 1, 1)})
        )
        == []
    )


def is_drill_or_reamer_tool(tool_entry: dict, shop_tools: dict[str, dict]) -> bool:
    """Return True iff ``tool_entry`` names a twist/centre/spot drill or reamer."""
    ref = tool_entry.get("ref", "")
    description = shop_tools.get(ref, {}).get("description") or tool_entry.get(
        "name", ""
    )
    if _CENTRE_OR_SPOT_DRILL_RE.search(description):
        return True
    if _NON_DRILL_TOOL_RE.search(description):
        return False
    return bool(_DRILL_OR_REAMER_RE.search(description))


def non_drill_kind_drill_cuts(
    document: dict,
    stem: str,
    shop_tools: dict[str, dict] = SHOP_TOOLS,
) -> list[str]:
    """Return findings for ``kind == 'drill'`` cuts paired with non-drill tools."""
    tools = {
        tool["id"]: tool
        for tool in document.get("tools", ())
        if isinstance(tool, dict) and "id" in tool
    }
    findings: list[str] = []
    for setup_idx, setup in enumerate(document.get("setups", ()), 1):
        for op_idx, op in enumerate(setup.get("operations", ()), 1):
            cuts = op.get("milling_cuts", ())
            if not isinstance(cuts, list):
                continue
            tool_id = op.get("tool")
            tool_entry = tools.get(tool_id, {})
            for cut in cuts:
                if not isinstance(cut, dict) or cut.get("kind") != "drill":
                    continue
                if is_drill_or_reamer_tool(tool_entry, shop_tools):
                    continue
                ref = tool_entry.get("ref", "<missing>")
                findings.append(
                    f"{stem} Setup {setup_idx} op#{op_idx} ({cut.get('name', '?')}): "
                    f'kind = "drill" used with non-drill tool {tool_id!r} (ref {ref!r})'
                )
    return findings


@pytest.mark.parametrize("stem", ALL_PLANS)
def test_no_plan_uses_kind_drill_with_a_non_drill_tool(stem: str) -> None:
    document = tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))
    found = non_drill_kind_drill_cuts(document, stem)
    assert found == [], "\n".join(found)


def test_non_drill_tools_with_kind_drill_are_refused() -> None:
    document = {
        "tools": [
            {"id": "chamfer", "name": "1/4 in 90° chamfer mill", "ref": "chamfer-mill-carbide-1-4-90"},
            {"id": "sink", "name": "3/8 in 82° countersink", "ref": "countersink-82-3-8"},
            {"id": "em", "name": "1/2 in end mill", "ref": "endmill-carbide-3fl-1-2"},
            {"id": "spot", "name": "#2 centre drill", "ref": "jig-spot"},
            {"id": "drill-9", "name": "#9 drill", "ref": "riser-drill-9"},
            {"id": "reamer", "name": ".4385 reamer", "ref": "reamer-4385"},
            {"id": "combined", "name": "#2 combined drill and countersink"},
        ],
        "setups": [
            {
                "operations": [
                    {"tool": "chamfer", "milling_cuts": [{"name": "csk", "kind": "drill"}]},
                    {"tool": "sink", "milling_cuts": [{"name": "sink", "kind": "drill"}]},
                    {"tool": "em", "milling_cuts": [{"name": "cbore", "kind": "drill"}]},
                    {"milling_cuts": [{"name": "mystery", "kind": "drill"}]},
                    {"tool": "chamfer", "milling_cuts": [{"name": "csk ok", "kind": "plunge"}]},
                    {"tool": "spot", "milling_cuts": [{"name": "spot", "kind": "drill"}]},
                    {"tool": "drill-9", "milling_cuts": [{"name": "drill", "kind": "drill"}]},
                    {"tool": "reamer", "milling_cuts": [{"name": "ream", "kind": "drill"}]},
                    {"tool": "combined", "milling_cuts": [{"name": "comb", "kind": "drill"}]},
                ]
            }
        ],
    }
    assert non_drill_kind_drill_cuts(document, "synthetic") == [
        "synthetic Setup 1 op#1 (csk): kind = \"drill\" used with non-drill tool 'chamfer' (ref 'chamfer-mill-carbide-1-4-90')",
        "synthetic Setup 1 op#2 (sink): kind = \"drill\" used with non-drill tool 'sink' (ref 'countersink-82-3-8')",
        "synthetic Setup 1 op#3 (cbore): kind = \"drill\" used with non-drill tool 'em' (ref 'endmill-carbide-3fl-1-2')",
        "synthetic Setup 1 op#4 (mystery): kind = \"drill\" used with non-drill tool None (ref '<missing>')",
    ]
