"""Refuse a traveler whose drill cuts beside an open side or enters a slope undeclared.

A twist drill centres on its own point and is steadied by its margins all
round the hole. Where part of the hole's wall is already gone on one side
(another hole, a bore, a slot or the part's edge runs beside it), the
margins there cut air: the lips' side forces no longer balance and the drill
runs toward the open side, cutting a partial hole that wanders (MHA-PD-22's
#53 flat-pin hole drilled beside the already-drilled #11 bore, owner
2026-11-29: "this should have been caught by machinist review"). A drill
whose point first meets a curved or inclined face (a cross hole in a round,
a hole across a hex's corners) skates before it bites.

:func:`hazards` finds both from the part's exported geometry alone, before any
traveler is rendered (``prechips_traveler.py`` runs :func:`check` first):

- the cylinders are the features of ``features.toml`` (holes, threaded holes,
  counterbores, half bores as voids; outside cylinders, diameters, journals
  and bosses as the outside), each sized, placed and given its axial extent
  by the cylindrical faces its manifest binds in the face inventory beside
  the STEP (``<slug>.faces.json``); the inventory's planar faces bound the
  outside too, each within its box and to a depth of one hole diameter;
- each hole a drill makes (kind ``hole`` or ``threaded_hole``, not drilled
  at assembly) is sampled round its wall at stations along its length: a
  point inside another void, outside an outside cylinder or past a planar
  face is open;
- **side**: the wall's open part is one-sided, unbalancing the closed wall's
  normals as much as a one-sided gap of :data:`SIDE_FRACTION` of the
  circumference would, along more than :data:`SIDE_LENGTH` of the hole's
  diameter: the drill cuts there with a side open;
- **entry**: otherwise, the wall is partly open past the outside along more
  than :data:`ENTRY_LENGTH` of its diameter, and at its outer end over at
  least half its circumference (a face crossing the hole, not a slit along
  it): the drill enters (or leaves) a curved or inclined face, not a face
  square to it.

The geometry says where a cut would be interrupted; only the plan says what
the shop does about it (which hole is drilled first, a spot, a flat). Every
hazard must be declared in ``cad/config/drill-entry.toml`` with a mitigation
this module checks against the plan's operations, by the ids of the tools
they load (prechips numbers operations by position, which edits move):

- ``drilled_first`` (side): the op loading ``drill`` comes before every op
  loading a tool in ``before``, the tools that make what the hole breaks
  into: the drill cuts in solid and a later, larger tool crosses it;
- ``plugged`` (side): the setup of the op loading ``drill`` uses ``plug``
  (a plan tool: a snug plug of a free-cutting material filling what the hole
  breaks into, cut through with it);
- ``milled`` (side or entry): the op loading ``drill`` is not a twist drill
  (an end mill or boring bar, which is not steered by its point);
- ``spotted`` (entry): an op loading ``spot`` comes before the op loading
  ``drill`` in the same setup;
- ``flat`` (side or entry): an op loading ``flat`` (the end mill that
  plunges a flat square to the hole where it enters a slope, the slope being
  what opens its wall) comes before it in the same setup;
- ``ruling``: an owner ruling, quoted with its date, accepts the hazard;
- ``open``: a known defect on main, tracked by ``issue``; these only go.

Every declaration states its ``reason``. A hazard with no declaration, a
declaration whose plan check fails, or one matching no hazard refuses the
render (exit 2). The machinist review's rule T21 asks the same question of the
printed sheet; this gate answers it from the geometry, so a reviewer who
misses it no longer ships it.

usage: uv run --frozen python cad/scripts/drill_entry.py [--out DIR] [stem ...]
       (no stem: every enrolled plan; prints each hazard and finding, exit 2
       on a finding)
"""

from __future__ import annotations

import argparse
import math
import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import numpy as np

import _process_plans
from _export_feature_faces import FeatureFaceError, read_inventory
from _gtol_face import SURFACE_CYLINDER, SURFACE_PLANE
from export_features import bundle_paths

DECLARATIONS = Path(__file__).resolve().parents[1] / "config" / "drill-entry.toml"
# A one-sided gap of this share of a wall's circumference leaves the drill's
# margins on that side cutting air. A larger drill crossing a small hole
# already made loses a few percent on one side (MHA-PD-22's #11 over its
# .0615 flat-pin hole: 7.5 %) and is steadied by the rest; the #53 beside
# the drilled bore lost 21 %.
SIDE_FRACTION = 0.10
# ... along more than this many of the hole's diameters: a cross hole meeting
# a bore through its axis is partly open only over a short exit (its depth
# r²/2R), where the drill is already guided by the hole behind it.
SIDE_LENGTH = 0.5
# A wall partly open past the outside along more than this many of the
# hole's diameters: the point meets a curved or inclined face (a #56 into a
# Ø.25 round: about .06 D; a hole entering a face square to it: 0).
ENTRY_LENGTH = 0.02
VOID_KINDS = frozenset({"hole", "threaded_hole", "counterbore", "half_bore", "assembly_hole"})
OUTSIDE_KINDS = frozenset({"outside_cylinder", "diameter", "journal", "boss"})
DRILLED_KINDS = frozenset({"hole", "threaded_hole"})
CONDITIONS = ("side", "entry")
MITIGATIONS = {
    "drilled_first": ("side",),
    "plugged": ("side",),
    "milled": ("side", "entry"),
    "spotted": ("entry",),
    "flat": ("side", "entry"),
    "ruling": ("side", "entry"),
    "open": ("side", "entry"),
}
# The fields each mitigation names beside plan, part, hole, condition,
# mitigation and reason.
_MITIGATION_FIELDS = {
    "drilled_first": {"drill", "before"},
    "plugged": {"drill", "plug"},
    "milled": {"drill"},
    "spotted": {"drill", "spot"},
    "flat": {"drill", "flat"},
    "ruling": {"ruling"},
    "open": {"issue"},
}
_COMMON_FIELDS = {"plan", "part", "hole", "condition", "mitigation", "reason"}
# Samples round each wall, and the station step along it: a hundredth of the
# hole's diameter, never under 5 µm, at most this many stations.
_ANGLES = 180
_STATION_STEP = 0.01
_MAX_STATIONS = 4000
# Points this close to a surface are on it, not past it (mm).
_EPS_MM = 1e-3
# A planar face bounds the outside within its box, grown by this (mm).
_BOX_GROW_MM = 0.01
_PARALLEL = 1e-6


@dataclass(frozen=True)
class Cylinder:
    name: str
    kind: str
    origin: tuple[float, float, float]
    axis: tuple[float, float, float]
    radius: float
    start: float
    end: float
    made_at: str | None = None


@dataclass(frozen=True)
class Plane:
    label: str
    normal: tuple[float, float, float]
    point: tuple[float, float, float]
    low: tuple[float, float, float]
    high: tuple[float, float, float]


@dataclass(frozen=True)
class Hazard:
    part: str
    hole: str
    condition: str
    dia_mm: float
    open_fraction: float
    length_mm: float
    into: tuple[str, ...]

    def describe(self) -> str:
        where = "open on one side to" if self.condition == "side" else "entering or leaving a curved or inclined face of"
        return (
            f"{self.part}: {self.hole} (Ø{self.dia_mm:.3f} mm) {where} "
            f"{', '.join(self.into)}: up to {self.open_fraction:.0%} of its wall open "
            f"over {self.length_mm:.2f} mm ({self.length_mm / self.dia_mm:.2f} D)"
        )


def _unit(vector: Sequence[float]) -> np.ndarray:
    v = np.asarray(vector, float)
    return v / np.linalg.norm(v)


def _nominal_dia(feature: Mapping[str, Any]) -> float | None:
    for key in ("nominal_dia", "dia_nominal", "dia_ref"):
        if isinstance(feature.get(key), (int, float)):
            return float(feature[key])
    dia = feature.get("dia")
    if isinstance(dia, list) and len(dia) == 2:
        return sum(dia) / 2
    return None


def geometry(
    features: Mapping[str, Mapping[str, Any]], faces: Mapping[str, tuple[int, Sequence[float], Sequence[float] | None, Sequence[float]]]
) -> tuple[list[Cylinder], list[Plane], dict[str, str]]:
    """The cylinders and planar faces of one part, in mm, and each face label's
    feature. ``faces``: label -> (identity, parameters, outward normal, box)
    as the face inventory records them (metres)."""
    cylinders: list[Cylinder] = []
    owner: dict[str, str] = {}
    for name, feature in features.items():
        labels = [ref.rsplit("/", 1)[-1] for ref in feature.get("faces", ())]
        for label in labels:
            owner.setdefault(label, name)
        kind = feature.get("kind")
        if kind not in VOID_KINDS | OUTSIDE_KINDS or "axis" not in feature:
            continue
        if feature.get("frame", "model") != "model":
            raise ValueError(f"{name}: frame {feature.get('frame')!r}, not the model frame")
        axis = _unit(feature["axis"])
        walls = []
        for label in labels:
            if label not in faces:  # a face of another configuration's STEP
                continue
            identity, params, _normal, box = faces[label]
            if identity != SURFACE_CYLINDER:
                continue
            if abs(abs(float(_unit(params[3:6]) @ axis)) - 1) > _PARALLEL:
                continue
            walls.append((1000 * params[6], 1000 * np.asarray(params[0:3], float), 1000 * np.asarray(box, float)))
        if not walls:
            continue
        nominal = _nominal_dia(feature)
        if kind in DRILLED_KINDS and nominal is not None:
            radius = min((r for r, _o, _b in walls), key=lambda r: abs(2 * r - nominal))
        else:
            radius = max(r for r, _o, _b in walls)
        same = [(o, b) for r, o, b in walls if math.isclose(r, radius, abs_tol=1e-6)]
        origin = same[0][0]
        stations = [
            float((np.array([box[3 * ((corner >> i) & 1) + i] for i in range(3)]) - origin) @ axis)
            for _o, box in same
            for corner in range(8)
        ]
        cylinders.append(
            Cylinder(
                name, kind, tuple(origin), tuple(axis), radius, min(stations), max(stations),
                feature.get("made_at"),
            )
        )
    planes = [
        Plane(
            label, tuple(_unit(normal)), tuple(1000 * np.asarray(params[3:6], float)),
            tuple(1000 * np.asarray(box[:3], float)), tuple(1000 * np.asarray(box[3:], float)),
        )
        for label, (identity, params, normal, box) in faces.items()
        if identity == SURFACE_PLANE and normal is not None
    ]
    return cylinders, planes, owner


def _open(points: np.ndarray, hole: Cylinder, cylinders: Iterable[Cylinder], planes: Iterable[Plane]):
    """Per point (stations x angles): whether it lies in another void, whether
    it lies past the outside (an outside cylinder or a planar face), and the
    names of what opens it, as (voids, outside cylinders, planar faces)."""
    void = np.zeros(points.shape[:2], bool)
    outside = np.zeros(points.shape[:2], bool)
    found: tuple[set[str], set[str], set[str]] = (set(), set(), set())
    for other in cylinders:
        if other is hole:
            continue
        axis = np.asarray(other.axis)
        rel = points - np.asarray(other.origin)
        along = rel @ axis
        radial = np.linalg.norm(rel - along[..., None] * axis, axis=-1)
        inside = (along > other.start + _EPS_MM) & (along < other.end - _EPS_MM)
        if other.kind in VOID_KINDS:
            hit = inside & (radial < other.radius - _EPS_MM)
            void |= hit
            bucket = found[0]
        else:
            hit = inside & (radial > other.radius + _EPS_MM)
            outside |= hit
            bucket = found[1]
        if hit.any():
            bucket.add(other.name)
    depth = 2 * hole.radius
    for plane in planes:
        normal = np.asarray(plane.normal)
        past = (points - np.asarray(plane.point)) @ normal
        foot = points - past[..., None] * normal
        within = np.all(
            (foot >= np.asarray(plane.low) - _BOX_GROW_MM) & (foot <= np.asarray(plane.high) + _BOX_GROW_MM),
            axis=-1,
        )
        hit = within & (past > _EPS_MM) & (past < depth)
        if hit.any():
            found[2].add(plane.label)
            outside |= hit
    return void, outside, found


def hazards(part: str, cylinders: Sequence[Cylinder], planes: Sequence[Plane], owner: Mapping[str, str] | None = None) -> list[Hazard]:
    """Every side and entry hazard of the part's drilled holes."""
    owner = owner or {}
    found: list[Hazard] = []
    angles = np.linspace(0, 2 * math.pi, _ANGLES, endpoint=False)
    radial = np.stack([np.cos(angles), np.sin(angles)], axis=1)
    # A one-sided open arc of SIDE_FRACTION of the circumference leaves the
    # closed wall's unit normals summing to this share of their count.
    unbalanced = math.sin(math.pi * SIDE_FRACTION) / math.pi
    for hole in cylinders:
        if hole.kind not in DRILLED_KINDS or hole.made_at == "assembly":
            continue
        axis = np.asarray(hole.axis)
        helper = np.array([1.0, 0, 0]) if abs(axis[0]) < 0.9 else np.array([0, 1.0, 0])
        u = np.cross(axis, helper)
        u /= np.linalg.norm(u)
        w = np.cross(axis, u)
        dia = 2 * hole.radius
        length = hole.end - hole.start
        count = min(_MAX_STATIONS, max(20, math.ceil(length / max(0.005, _STATION_STEP * dia))))
        step = length / count
        stations = hole.start + step * (np.arange(count) + 0.5)
        ring = hole.radius * (np.outer(np.cos(angles), u) + np.outer(np.sin(angles), w))
        points = np.asarray(hole.origin) + stations[:, None, None] * axis + ring[None, :, :]
        void, outside, _names_found = _open(points, hole, cylinders, planes)
        opened = void | outside
        fraction = opened.mean(axis=1)
        partial = (fraction > 0) & (fraction < 1)
        # The closed wall's resultant: zero when the open part is balanced
        # (a ridge crossed square, a round entered on its axis).
        imbalance = np.linalg.norm((~opened).astype(float) @ radial, axis=1) / _ANGLES
        side = partial & (imbalance > unbalanced)
        if side.sum() * step > SIDE_LENGTH * dia:
            names = _names(points[side], hole, cylinders, planes, owner)
            found.append(Hazard(part, hole.name, "side", dia, float(fraction[side].max()), float(side.sum() * step), names))
            continue
        entry = partial & ~side & (outside & ~void).any(axis=1)
        if entry.sum() * step > ENTRY_LENGTH * dia and fraction[entry].max() >= 0.5:
            names = _names(points[entry], hole, cylinders, planes, owner, outside_only=True)
            found.append(
                Hazard(part, hole.name, "entry", dia, float(fraction[entry].max()), float(entry.sum() * step), names)
            )
    return found


def _names(points: np.ndarray, hole: Cylinder, cylinders, planes, owner: Mapping[str, str], outside_only: bool = False) -> tuple[str, ...]:
    _void, _outside, (voids, outsides, faces) = _open(points, hole, cylinders, planes)
    named = set(outsides) | {owner.get(label, f"face {label}") for label in faces}
    if not outside_only:
        named |= set(voids)
    named.discard(hole.name)
    return tuple(sorted(named))


def part_hazards(part: str, out: Path = _process_plans.CAD_OUT) -> list[Hazard]:
    """The hazards of one exported part's bundle under ``out``: its STEP and,
    for a part exported in several configurations, each member STEP with the
    features of its configuration."""
    manifest, step = bundle_paths(part, out)
    document = tomllib.loads(manifest.read_text(encoding="utf-8"))
    steps = [(None, step)] + [
        (configuration, step.with_name(member["step"]))
        for configuration, member in document.get("member_steps", {}).items()
    ]
    found: dict[tuple[str, str], Hazard] = {}
    for configuration, path in steps:
        try:
            labels, geometries = read_inventory(path)
        except FeatureFaceError as exc:
            raise ValueError(f"{part}: {exc}") from exc
        faces = {
            label: (g.identity, g.parameters, g.outward_normal, g.box)
            for label, g in zip(labels, geometries, strict=True)
        }
        features = {
            name: feature
            for name, feature in document.get("features", {}).items()
            if feature.get("configuration") in (None, configuration)
        }
        for hazard in hazards(part, *geometry(features, faces)):
            found.setdefault((hazard.hole, hazard.condition), hazard)
    return list(found.values())


def load_declarations(path: Path = DECLARATIONS) -> list[dict[str, Any]]:
    return list(tomllib.loads(path.read_text(encoding="utf-8")).get("declared", ()))


def _operations(plan: Mapping[str, Any]) -> list[tuple[int, Mapping[str, Any], Mapping[str, Any]]]:
    return [
        (number, setup, op)
        for number, (setup, op) in enumerate(
            ((setup, op) for setup in plan.get("setups", ()) for op in setup.get("operations", ())),
            start=1,
        )
    ]


def _first(ops, tool: str, where: str, problems: list[str]):
    for number, setup, op in ops:
        if op.get("tool") == tool:
            return number, setup, op
    problems.append(f"{where}: no operation loads tool {tool!r}")
    return None


def verify(declaration: Mapping[str, Any], plan: Mapping[str, Any]) -> list[str]:
    """What is wrong with one declaration against its plan (empty: holds)."""
    where = f"{declaration.get('plan')}/{declaration.get('part', declaration.get('plan'))}:{declaration.get('hole')}"
    mitigation = declaration.get("mitigation")
    if mitigation not in MITIGATIONS:
        return [f"{where}: mitigation {mitigation!r} is not one of {', '.join(MITIGATIONS)}"]
    problems: list[str] = []
    allowed = _COMMON_FIELDS | _MITIGATION_FIELDS[mitigation]
    unknown = set(declaration) - allowed
    missing = (_COMMON_FIELDS - {"part"} | _MITIGATION_FIELDS[mitigation]) - set(declaration)
    if unknown:
        problems.append(f"{where}: fields {sorted(unknown)} do not belong to {mitigation!r}")
    if missing:
        problems.append(f"{where}: {mitigation!r} needs {sorted(missing)}")
    if declaration.get("condition") not in MITIGATIONS[mitigation]:
        problems.append(f"{where}: {mitigation!r} does not answer a {declaration.get('condition')!r} hazard")
    if not str(declaration.get("reason", "")).strip():
        problems.append(f"{where}: no reason")
    if problems:
        return problems
    ops = _operations(plan)
    if mitigation == "ruling":
        if not re.search(r"\bowner\b.*\b20\d\d-\d\d-\d\d\b|\b20\d\d-\d\d-\d\d\b.*\bowner\b", declaration["ruling"], re.I):
            problems.append(f"{where}: a ruling quotes the owner and its date")
        return problems
    if mitigation == "open":
        if not re.fullmatch(r"#\d+", str(declaration["issue"])):
            problems.append(f"{where}: issue {declaration['issue']!r} is not '#<number>'")
        return problems
    drill = _first(ops, declaration["drill"], where, problems)
    if drill is None:
        return problems
    number, setup, op = drill
    twist = op.get("drilling") == "twist_drill"
    if mitigation == "milled":
        if twist:
            problems.append(f"{where}: Op {10 * number} loads {declaration['drill']!r} as a twist drill")
        return problems
    if not twist:
        problems.append(f"{where}: Op {10 * number} ({declaration['drill']!r}) is not a twist drill")
    if mitigation == "drilled_first":
        for tool in declaration["before"]:
            later = _first(ops, tool, where, problems)
            if later is not None and later[0] < number:
                problems.append(
                    f"{where}: Op {10 * later[0]} ({tool!r}) comes before Op {10 * number} "
                    f"({declaration['drill']!r}): the hole is drilled beside what is already cut"
                )
    elif mitigation == "plugged":
        plug = declaration["plug"]
        if plug not in {tool.get("id") for tool in plan.get("tools", ())}:
            problems.append(f"{where}: plug {plug!r} is not a plan tool")
        elif plug not in setup.get("uses", ()) and not any(
            o.get("tool") == plug for n, s, o in ops if s is setup and n < number
        ):
            problems.append(f"{where}: Op {10 * number}'s setup does not use the plug {plug!r}")
    else:
        tool = declaration["spot" if mitigation == "spotted" else "flat"]
        if not any(o.get("tool") == tool for n, s, o in ops if s is setup and n < number):
            problems.append(
                f"{where}: no op before Op {10 * number} in its setup loads {tool!r}"
            )
    return problems


def check(
    stem: str,
    out: Path = _process_plans.CAD_OUT,
    declarations: Sequence[Mapping[str, Any]] | None = None,
    plan: Mapping[str, Any] | None = None,
    found: Sequence[Hazard] | None = None,
) -> list[str]:
    """Every refusal for one plan: an undeclared hazard, a declaration that
    fails against the plan, or one that matches no hazard. ``found``: the
    plan's hazards when already read (default: read from ``out``)."""
    declarations = load_declarations() if declarations is None else declarations
    plan = tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8")) if plan is None else plan
    mine = [d for d in declarations if d.get("plan") == stem]
    if found is None:
        found = [hazard for part in _process_plans.part_stems(stem) for hazard in part_hazards(part, out)]
    refusals: list[str] = []
    matched: set[int] = set()
    for hazard in found:
        hits = [
            i for i, d in enumerate(mine)
            if d.get("part", stem) == hazard.part and d.get("hole") == hazard.hole
            and d.get("condition") == hazard.condition
        ]
        if not hits:
            refusals.append(
                f"{hazard.describe()}: undeclared. Drill it before what it breaks into, plug it, "
                f"mill it, spot it or flat it, and declare that in {DECLARATIONS.name} "
                "(cad/scripts/drill_entry.py; traveler rule T21)"
            )
        matched.update(hits)
    for i, declaration in enumerate(mine):
        if i not in matched:
            refusals.append(
                f"{stem}/{declaration.get('part', stem)}:{declaration.get('hole')} "
                f"({declaration.get('condition')}): declared in {DECLARATIONS.name}, but the "
                "geometry has no such hazard: delete the entry"
            )
            continue
        refusals.extend(verify(declaration, plan))
    return refusals


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("stems", nargs="*")
    parser.add_argument("--out", type=Path, default=_process_plans.CAD_OUT)
    args = parser.parse_args(argv)
    stems = args.stems or list(_process_plans.TRAVELER_STEMS)
    declarations = load_declarations()
    refused = 0
    for stem in stems:
        try:
            found = [h for part in _process_plans.part_stems(stem) for h in part_hazards(part, args.out)]
        except (OSError, ValueError) as exc:
            refused += 1
            print(f"REFUSED {stem}: no readable feature bundle ({exc})")
            continue
        for hazard in found:
            print(f"hazard  {hazard.describe()}")
        for refusal in check(stem, args.out, declarations, found=found):
            refused += 1
            print(f"REFUSED {refusal}")
    print(f"drill_entry: {refused} refusal(s) on {len(stems)} plan(s)")
    return 2 if refused else 0


if __name__ == "__main__":
    sys.exit(main())
