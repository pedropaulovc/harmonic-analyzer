"""picture_outlines: a drawn outline (the table's edge, a clamp, a part, a
centre or hidden line) through a setup picture's text, and the plans held to
none (Rule T13).

The plans in :data:`ENFORCED` are checked on their source pictures: their
pictures carry no ``{{…}}`` binding, so the source text is the printed text.
A plan joins the list once its pictures are clear."""

from __future__ import annotations

from pathlib import Path
import tomllib

import pytest

import _process_plans
import picture_outlines

_NS = 'xmlns="http://www.w3.org/2000/svg"'
_PROCESS = Path(__file__).resolve().parents[1] / "process"
ENFORCED = ("fr_harmonic_base", "fr_top_frame")


def _svg(*body: str) -> str:
    return f'<svg {_NS} viewBox="0 0 900 460" font-size="13">' + "".join(body) + "</svg>"


# MHA-FR-02's Setup 16 plan before r29: the table's right edge (x 735) through
# the label "E hole (pick-up)".
_TABLE = '<rect class="fixture-table" x="165.0" y="68.5" width="570.0" height="323.0"/>'


def test_a_table_edge_through_a_label_is_found() -> None:
    found = picture_outlines.svg_findings(_svg(_TABLE, '<text class="label" x="700.0" y="276.0">E hole (pick-up)</text>'), "p")
    assert [(f.kind, f.text) for f in found] == [("OUTLINE", "E hole (pick-up)")]


@pytest.mark.parametrize(
    "drawn",
    [
        # Wholly inside the table: no edge crosses it.
        f'{_TABLE}<text class="label" x="600.0" y="276.0">E hole</text>',
        # A hatch-only region prechips draws with no stroke.
        '<rect class="part-removed" x="690" y="260" width="100" height="10"/><text class="label" x="700.0" y="276.0">E hole</text>',
        '<rect x="690" y="270" width="100" height="10" stroke="none"/><text class="label" x="700.0" y="276.0">E hole</text>',
        # A leader through text is picture_clip's LEADER finding, not this one.
        '<line class="leader" x1="690" y1="272" x2="800" y2="272"/><text class="label" x="700.0" y="276.0">E hole</text>',
    ],
)
def test_no_finding_without_a_stroked_edge_through_the_text(drawn: str) -> None:
    assert picture_outlines.svg_findings(_svg(drawn), "p") == []


def test_a_centre_line_and_a_circle_through_labels_are_found() -> None:
    found = picture_outlines.svg_findings(
        _svg(
            '<line class="centre-line" x1="10" y1="240" x2="590" y2="240"/>',
            '<text class="label" x="327" y="248">jack</text>',
            '<circle class="fixture-support" cx="315" cy="265" r="8"/>',
            '<text class="label" x="307" y="275">X0 Y0</text>',
        ),
        "p",
    )
    assert sorted(f.text for f in found) == ["X0 Y0", "jack"]


ENFORCED_PICTURES = [svg for stem in ENFORCED for svg in sorted((_PROCESS / stem / "diagrams").glob("*.svg"))]


def test_the_enforced_plans_have_pictures() -> None:
    assert {svg.parent.parent.name for svg in ENFORCED_PICTURES} == set(ENFORCED)


@pytest.mark.parametrize("svg", ENFORCED_PICTURES, ids=[f"{p.parent.parent.name}/{p.name}" for p in ENFORCED_PICTURES])
def test_no_outline_crosses_a_label(svg: Path) -> None:
    plan_file = svg.parent.parent / "plan.toml"
    numbers = _process_plans.ref_numbers(tomllib.loads(plan_file.read_text(encoding="utf-8")), plan_file)
    bound = _process_plans.bind_ref_tokens(svg.read_text(encoding="utf-8"), numbers)
    assert "{{" not in bound
    assert [str(f) for f in picture_outlines.svg_findings(bound, str(svg))] == []
