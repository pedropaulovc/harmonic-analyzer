"""Every setup picture marks each work zero its Zero table names.

Owner (Pedro) 2026-12-17, on sh_column_clamp Setup 7: its picture showed only
X0, though the Zero table sets Y0 on the fixed jaw's face and Z0 on the
parallels' top, which every other picture of that traveler marks. Rule
``[trv.pictures.zeros]`` (cad/docs/traveler-guidelines.md): for each axis of a
setup's ``zero`` table, the setup's picture carries a ``datum-label`` text
naming that axis (``X0``, ``Y0``, ``Z0``; one label may name two, ``X0 Y0``)
at the feature the table names.

A parse checks the label's presence and its palette role; that it sits at the
named feature is left to the review of the rendered page. Template pictures
(``data-cad-template``) are drawn by prechips, which marks the zeros of its
own layouts; they are skipped here.
"""

from __future__ import annotations

import re
import tomllib
import xml.etree.ElementTree as ET

import pytest

import _process_plans

NS = "{http://www.w3.org/2000/svg}"
AXES = ("x", "y", "z")


def _cases() -> list[tuple[str, int, str, tuple[str, ...]]]:
    cases = []
    for stem in _process_plans.TRAVELER_STEMS:
        path = _process_plans.plan_path(stem)
        plan = tomllib.loads(path.read_text(encoding="utf-8"))
        for number, setup in enumerate(plan.get("setups", []), 1):
            zero, diagram = setup.get("zero"), setup.get("diagram")
            if not zero or not diagram:
                continue
            axes = tuple(axis for axis in AXES if axis in zero)
            cases.append((stem, number, diagram["file"], axes))
    return cases


CASES = _cases()


def _datum_labels(root: ET.Element) -> str:
    """Text in the datum-label role, given on the text or an enclosing group
    (prechips' layouts class the group)."""
    labels = []

    def walk(element: ET.Element, inherited: bool) -> None:
        role = inherited or "datum-label" in element.get("class", "").split()
        if element.tag == f"{NS}text":
            if role:
                labels.append("".join(element.itertext()))
            return
        for child in element:
            walk(child, role)

    walk(root, False)
    return " | ".join(labels)


def test_the_scan_sees_the_plans():
    # Guards the scan itself: a moved plan root or renamed field would
    # otherwise pass every plan by finding nothing.
    assert len(CASES) > 300


@pytest.mark.parametrize(
    ("stem", "number", "picture", "axes"),
    CASES,
    ids=[f"{stem}-setup{number}" for stem, number, _, _ in CASES],
)
def test_setup_picture_marks_every_zero(stem, number, picture, axes):
    path = _process_plans.plan_path(stem).parent / picture
    root = ET.fromstring(path.read_text(encoding="utf-8"))
    if root.get("data-cad-template") is not None:
        pytest.skip("prechips draws template pictures")
    labels = _datum_labels(root)
    missing = [f"{axis.upper()}0" for axis in axes if not re.search(rf"\b{axis.upper()}0\b", labels)]
    assert not missing, (
        f"{stem} Setup {number}: {picture} has no datum-label for {', '.join(missing)} "
        f"(its datum labels: {labels or 'none'})"
    )
