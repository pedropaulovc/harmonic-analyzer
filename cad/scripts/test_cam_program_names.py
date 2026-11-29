"""Every NC program is named for the part it cuts (owner ruling 2026-11-28).

``<part slug>-<NN>-<what it cuts>``, lower case with dashes, e.g.
``dt-pinion-pivot-block-02-top-holds``: the slug of the part the program cuts,
or for a family plan's program that several parts share (every blank before
it is one half, the bore through the bolted pair) the family's slug. NN runs
up in program order and is unique in the recipe's ``nc/<stem>/`` directory.
No plan, picture or test of an enrolled recipe still names a program the old
two-letter way (``PB02_top_holds``).
"""

from __future__ import annotations

import re

import pytest

import _cam_programs

_OLD_NAME = re.compile(r"\b[A-Z]{2}\d\d[a-z]?_\w")


def _slugs(stem: str) -> set[str]:
    return {name.replace("_", "-") for name in (stem, *_cam_programs.cam_parts(stem))}


@pytest.mark.parametrize("stem", _cam_programs.CAM_STEMS)
def test_every_program_is_named_for_its_part(stem: str) -> None:
    slugs = "|".join(map(re.escape, sorted(_slugs(stem), key=len, reverse=True)))
    pattern = re.compile(rf"(?:{slugs})-(\d\d)-[a-z0-9]+(?:-[a-z0-9]+)*")
    numbers = []
    for name in _cam_programs.program_names(stem):
        match = pattern.fullmatch(name)
        assert match, f"{name!r} is not <part slug>-NN-<what it cuts> for {stem}"
        numbers.append(int(match.group(1)))
    assert numbers == sorted(set(numbers)), f"{stem}: NN {numbers} must run up, each once"


@pytest.mark.parametrize("stem", _cam_programs.CAM_STEMS)
def test_no_file_of_the_recipe_names_a_program_the_old_way(stem: str) -> None:
    files = [
        *sorted(_cam_programs.recipe_path(stem).parent.rglob("*.*")),
        *(_cam_programs.SCRIPTS_DIR / f"test_{stem}{suffix}.py" for suffix in ("_process", "_cam_freecad")),
    ]
    old = [
        f"{path.name}:{number}: {match.group(0)}"
        for path in files
        if path.is_file() and path.suffix in (".py", ".toml", ".svg", ".md")
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        for match in _OLD_NAME.finditer(line)
    ]
    assert old == []
