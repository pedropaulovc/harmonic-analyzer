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
  the STEP (``<slug>.faces.json``), one per axis line (a 2X pattern feature
  is two); the inventory's planar faces bound the outside too, each within
  its box and to a depth of one hole diameter;
- each hole a drill makes here (kind ``hole`` or ``threaded_hole``, no
  ``made_at``: not drilled at assembly or with another part) is sampled
  round its wall at stations along its length: a point inside another void
  cut here, outside an outside cylinder the hole lies partly inside (and
  inside no other), or past a planar face is open;
- **entry**: from either end, past any stations open all round, a run of
  stations partly past the outside (voids aside) that starts with at least
  half the wall past it and closes before the hole's other end, longer than
  :data:`ENTRY_LENGTH` of the hole's diameter: the drill enters (or leaves) a
  curved, cornered or inclined face, not a face square to it;
- **side**: elsewhere along the hole, the wall's open part is one-sided,
  unbalancing the closed wall's normals as much as a one-sided gap of
  :data:`SIDE_FRACTION` of the circumference would, along more than
  :data:`SIDE_LENGTH` of the hole's diameter: the drill cuts there with a
  side open. A hole may have both.

The geometry says where a cut would be interrupted; only the plan says what
the shop does about it (which hole is drilled first, a spot, a flat). Every
hazard must be declared in ``cad/config/drill-entry.toml`` with a mitigation
this module checks against the plan's operations (a family plan's part's
own, ``_process_plans.part_view``), by the ids of the tools they load
(prechips numbers operations by position, which edits move). Every
twist-drill op loading ``drill`` (in Setup ``setup``, when the declaration
names one because the tool drills other holes too) must carry it out:

- ``drilled_first`` (side): it comes before every op loading a tool in
  ``before``, the tools that make what the hole breaks into: the drill cuts
  in solid and a later, larger tool crosses it;
- ``plugged`` (side): its setup uses ``plug`` (a plan tool: a snug plug of a
  free-cutting material filling what the hole breaks into, cut through);
- ``milled`` (side or entry): no op loading ``drill`` is a twist drill (an
  end mill or boring bar, which is not steered by its point);
- ``spotted`` (entry): an op loading ``spot`` comes before it in its setup;
- ``flat`` (entry): an op loading ``flat`` (the end mill that plunges a flat
  square to the hole) comes before it in its setup;
- ``ruling``: an owner ruling, quoted with its date here (never printed on
  the sheet, rule T15), accepts the hazard;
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
MITIGATIONS = {
    "drilled_first": ("side",),
    "plugged": ("side",),
    "milled": ("side", "entry"),
    "spotted": ("entry",),
    "flat": ("entry",),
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
# An entry tapers: across a slope or a curve about half its run is at least
# half open; a step's wall alongside the hole holds it open all the way.
_ENTRY_HELD = 0.75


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
    features: Mapping[str, Mapping[str, Any]],
    faces: Mapping[str, tuple[int, Sequence[float], Sequence[float] | None, Sequence[float]]],
    frames: Mapping[str, Mapping[str, Any]] | None = None,
) -> tuple[list[Cylinder], list[Plane], dict[str, str]]:
    """The cylinders and planar faces of one part, in mm, and each face label's
    feature. ``faces``: label -> (identity, parameters, outward normal, box)
    as the face inventory records them (metres). ``frames``: the bundle's
    ``[frames]``; a feature in a named frame has its axis carried to the
    model frame by that frame's x, y, z (the face inventory is model-frame
    already)."""
    cylinders: list[Cylinder] = []
    owner: dict[str, str] = {}
    for name, feature in features.items():
        labels = [ref.rsplit("/", 1)[-1] for ref in feature.get("faces", ())]
        for label in labels:
            owner.setdefault(label, name)
        kind = feature.get("kind")
        if kind not in VOID_KINDS | OUTSIDE_KINDS or "axis" not in feature:
            continue
        axis = _unit(feature["axis"])
        frame = feature.get("frame", "model")
        if frame != "model":
            basis = (frames or {}).get(frame)
            if basis is None:
                raise ValueError(f"{name}: frame {frame!r} is not in the bundle's [frames]")
            axis = _unit(np.column_stack([basis["x"], basis["y"], basis["z"]]) @ axis)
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
        # One cylinder per axis line: a hole split into periodic halves is one,
        # a pattern feature (2X screw holes) is several, named name[1], name[2].
        lines: list[list[tuple[np.ndarray, np.ndarray]]] = []
        for origin, box in same:
            for line in lines:
                offset = origin - line[0][0]
                if np.linalg.norm(offset - (offset @ axis) * axis) < _EPS_MM:
                    line.append((origin, box))
                    break
            else:
                lines.append([(origin, box)])
        for index, line in enumerate(lines, start=1):
            origin = line[0][0]
            stations = [
                float((np.array([box[3 * ((corner >> i) & 1) + i] for i in range(3)]) - origin) @ axis)
                for _o, box in line
                for corner in range(8)
            ]
            cylinders.append(
                Cylinder(
                    name if len(lines) == 1 else f"{name}[{index}]", kind, tuple(origin), tuple(axis),
                    radius, min(stations), max(stations), feature.get("made_at"),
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


def _within(points: np.ndarray, other: Cylinder) -> tuple[np.ndarray, np.ndarray]:
    """Per point: inside ``other``'s axial extent, and its distance from the axis."""
    axis = np.asarray(other.axis)
    rel = points - np.asarray(other.origin)
    along = rel @ axis
    radial = np.linalg.norm(rel - along[..., None] * axis, axis=-1)
    return (along > other.start + _EPS_MM) & (along < other.end - _EPS_MM), radial


def _open(
    points: np.ndarray,
    hole: Cylinder,
    voids: Iterable[Cylinder],
    holding: Iterable[Cylinder],
    solids: Iterable[Cylinder],
    planes: Iterable[Plane],
):
    """Per point (stations x angles): whether it lies in another void, whether
    it lies past the outside, and the names of what opens it, as (voids,
    outside cylinders, planar faces). Past the outside: outside a ``holding``
    cylinder (one the hole lies at least partly inside) and inside none of
    the part's ``solids``, or past a planar face."""
    void = np.zeros(points.shape[:2], bool)
    outside = np.zeros(points.shape[:2], bool)
    found: tuple[set[str], set[str], set[str]] = (set(), set(), set())
    for other in voids:
        if other is hole:
            continue
        within, radial = _within(points, other)
        hit = within & (radial < other.radius - _EPS_MM)
        if hit.any():
            found[0].add(other.name)
            void |= hit
    inside_solid = np.zeros(points.shape[:2], bool)
    for solid in solids:
        within, radial = _within(points, solid)
        inside_solid |= within & (radial < solid.radius - _EPS_MM)
    for other in holding:
        within, radial = _within(points, other)
        hit = within & (radial > other.radius + _EPS_MM) & ~inside_solid
        if hit.any():
            found[1].add(other.name)
            outside |= hit
    depth = 2 * hole.radius
    planes = list(planes)
    for plane in planes:
        normal = np.asarray(plane.normal)
        past = (points - np.asarray(plane.point)) @ normal
        hit = _covers(points, plane, past) & (past > _EPS_MM) & (past < depth)
        # Across a slot or slit narrower than the hole, the opposing wall's
        # face bounds the air: a point past it is back in solid metal.
        for wall in planes:
            gap = float((np.asarray(wall.point) - np.asarray(plane.point)) @ normal)
            if wall is plane or float(np.asarray(wall.normal) @ normal) > _PARALLEL - 1 or not 0 < gap < depth:
                continue
            beyond = (points - np.asarray(wall.point)) @ np.asarray(wall.normal)
            hit &= ~(_covers(points, wall, beyond) & (beyond < -_EPS_MM))
        if hit.any():
            found[2].add(plane.label)
            outside |= hit
    return void, outside, found


def _covers(points: np.ndarray, plane: Plane, past: np.ndarray) -> np.ndarray:
    """Per point: whether its foot on ``plane`` (``past`` along its normal)
    lies within the face's box."""
    foot = points - past[..., None] * np.asarray(plane.normal)
    return np.all(
        (foot >= np.asarray(plane.low) - _BOX_GROW_MM) & (foot <= np.asarray(plane.high) + _BOX_GROW_MM),
        axis=-1,
    )


def _entry_runs(fraction: np.ndarray, past: np.ndarray) -> np.ndarray:
    """The stations of each end's entry: from either end, past any stations
    open all round (``fraction``), the run partly open past the outside
    (``past``: the share of the wall past it, voids aside) that starts with at
    least half the wall past it, tapers (no more than :data:`_ENTRY_HELD` of
    it at half or more: a slope or a curve, not a step's wall alongside) and
    closes (nothing past it) before the hole's other end."""
    runs = np.zeros(fraction.shape, bool)
    for order in (range(len(fraction)), range(len(fraction) - 1, -1, -1)):
        stations = list(order)
        k = 0
        while k < len(stations) and fraction[stations[k]] >= 1:
            k += 1
        run = []
        while k < len(stations) and 0 < past[stations[k]] < 1:
            run.append(stations[k])
            k += 1
        if (
            run and past[run[0]] >= 0.5 and k < len(stations) and past[stations[k]] == 0
            and (past[run] >= 0.5).sum() <= _ENTRY_HELD * len(run)
        ):
            runs[run] = True
    return runs


def hazards(part: str, cylinders: Sequence[Cylinder], planes: Sequence[Plane], owner: Mapping[str, str] | None = None) -> list[Hazard]:
    """Every side and entry hazard of the part's drilled holes. A hole made
    elsewhere (``made_at``: at assembly, match-drilled with another part) is
    neither drilled here nor already cut when this part's holes are."""
    owner = owner or {}
    found: list[Hazard] = []
    angles = np.linspace(0, 2 * math.pi, _ANGLES, endpoint=False)
    radial = np.stack([np.cos(angles), np.sin(angles)], axis=1)
    # A one-sided open arc of SIDE_FRACTION of the circumference leaves the
    # closed wall's unit normals summing to this share of their count.
    unbalanced = math.sin(math.pi * SIDE_FRACTION) / math.pi
    voids = [c for c in cylinders if c.kind in VOID_KINDS and c.kind != "assembly_hole" and c.made_at is None]
    solids = [c for c in cylinders if c.kind in OUTSIDE_KINDS]
    for hole in cylinders:
        if hole.kind not in DRILLED_KINDS or hole.made_at is not None:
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
        holding = [c for c in solids if _held(points, c)]
        void, outside, _found = _open(points, hole, voids, holding, solids, planes)
        fraction = (void | outside).mean(axis=1)
        past = outside.mean(axis=1)
        entry = _entry_runs(fraction, past)
        if entry.sum() * step > ENTRY_LENGTH * dia:
            names = _names(points[entry], hole, voids, holding, solids, planes, owner, outside_only=True)
            found.append(
                Hazard(part, hole.name, "entry", dia, float(past[entry].max()), float(entry.sum() * step), names)
            )
        # Along the entry only a void opens the wall to the side. The closed
        # wall's resultant: zero when the open part is balanced (a ridge
        # crossed square, a slit along the axis).
        opened = void | (outside & ~entry[:, None])
        share = opened.mean(axis=1)
        imbalance = np.linalg.norm((~opened).astype(float) @ radial, axis=1) / _ANGLES
        side = (share > 0) & (share < 1) & (imbalance > unbalanced)
        if side.sum() * step > SIDE_LENGTH * dia:
            names = _names(points[side], hole, voids, holding, solids, planes, owner)
            found.append(Hazard(part, hole.name, "side", dia, float(share[side].max()), float(side.sum() * step), names))
    return found


def _held(points: np.ndarray, solid: Cylinder) -> bool:
    """Whether the hole lies at least partly inside ``solid``: only then does
    that cylinder bound its outside."""
    within, radial = _within(points, solid)
    return bool((within & (radial < solid.radius - _EPS_MM)).any())


def _names(points, hole, voids, holding, solids, planes, owner: Mapping[str, str], outside_only: bool = False) -> tuple[str, ...]:
    _void, _outside, (void_names, outsides, faces) = _open(points, hole, voids, holding, solids, planes)
    named = set(outsides) | {owner.get(label, f"face {label}") for label in faces}
    if not outside_only:
        named |= set(void_names)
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
        for hazard in hazards(part, *geometry(features, faces, document.get("frames", {}))):
            found.setdefault((hazard.hole, hazard.condition), hazard)
    return list(found.values())


def load_declarations(path: Path = DECLARATIONS) -> list[dict[str, Any]]:
    return list(tomllib.loads(path.read_text(encoding="utf-8")).get("declared", ()))


def _operations(plan: Mapping[str, Any], part: str | None = None) -> list[tuple[int, Mapping[str, Any], Mapping[str, Any]]]:
    """(printed op number / 10, setup, op) in plan order; for a family plan's
    ``part`` (a registry stem), only the operations that part goes through
    (``_process_plans.part_view``), numbered as the whole plan prints them."""
    ops = [
        (number, setup, op)
        for number, (setup, op) in enumerate(
            ((setup, op) for setup in plan.get("setups", ()) for op in setup.get("operations", ())),
            start=1,
        )
    ]
    ids = {
        entry["id"] for entry in plan.get("parts", ())
        if Path(entry["file"]).parent.name == part
    }
    if not ids:
        return ops
    view = _process_plans.part_view(dict(plan), ids.pop())
    kept = {id(op) for setup in view["setups"] for op in setup["operations"]}
    return [entry for entry in ops if id(entry[2]) in kept]


def verify(declaration: Mapping[str, Any], plan: Mapping[str, Any]) -> list[str]:
    """What is wrong with one declaration against its plan (empty: holds).
    Every twist-drill operation loading ``drill`` (in setup ``setup``, by its
    stable setup ``id``, when the declaration names one) must carry the
    mitigation out."""
    where = f"{declaration.get('plan')}/{declaration.get('part', declaration.get('plan'))}:{declaration.get('hole')}"
    mitigation = declaration.get("mitigation")
    if mitigation not in MITIGATIONS:
        return [f"{where}: mitigation {mitigation!r} is not one of {', '.join(MITIGATIONS)}"]
    problems: list[str] = []
    allowed = _COMMON_FIELDS | _MITIGATION_FIELDS[mitigation] | ({"setup"} if "drill" in _MITIGATION_FIELDS[mitigation] else set())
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
    before = declaration.get("before")
    if mitigation == "drilled_first" and "before" in declaration and not (
        isinstance(before, list) and before and all(isinstance(tool, str) for tool in before)
    ):
        problems.append(f"{where}: before is not a non-empty list of tool ids")
    if problems:
        return problems
    if mitigation == "ruling":
        if not re.search(r"\bowner\b.*\b20\d\d-\d\d-\d\d\b|\b20\d\d-\d\d-\d\d\b.*\bowner\b", declaration["ruling"], re.I):
            problems.append(f"{where}: a ruling quotes the owner and its date")
        return problems
    if mitigation == "open":
        if not re.fullmatch(r"#\d+", str(declaration["issue"])):
            problems.append(f"{where}: issue {declaration['issue']!r} is not '#<number>'")
        return problems
    ops = _operations(plan, declaration.get("part"))
    setups = [setup for setup in plan.get("setups", ())]
    named_setup = declaration.get("setup")
    target_setup = None
    if named_setup is not None:
        if not isinstance(named_setup, str) or not named_setup:
            return [f"{where}: setup {named_setup!r} is not a setup id string"]
        target_setup = next((s for s in setups if s.get("id") == named_setup), None)
        if target_setup is None:
            ids = [s.get("id") for s in setups if isinstance(s.get("id"), str)]
            return [f"{where}: setup {named_setup!r} is not one of the plan's setups {ids}"]
    drill = declaration["drill"]
    loading = [
        entry for entry in ops
        if entry[2].get("tool") == drill and (target_setup is None or entry[1] is target_setup)
    ]
    if not loading:
        return [f"{where}: no operation loads tool {drill!r}" + (f" in setup {named_setup!r}" if named_setup else "")]
    if mitigation == "milled":
        for number, _setup, op in loading:
            if op.get("drilling") == "twist_drill":
                problems.append(f"{where}: Op {10 * number} loads {drill!r} as a twist drill")
        return problems
    drilling = [entry for entry in loading if entry[2].get("drilling") == "twist_drill"]
    if not drilling:
        return [f"{where}: no operation loads {drill!r} as a twist drill"]
    for number, setup, _op in drilling:
        if mitigation == "drilled_first":
            for tool in declaration["before"]:
                first = next((n for n, _s, o in ops if o.get("tool") == tool), None)
                if first is None:
                    problems.append(f"{where}: no operation loads tool {tool!r}")
                elif first <= number:
                    problems.append(
                        f"{where}: Op {10 * first} ({tool!r}) comes before Op {10 * number} "
                        f"({drill!r}): the hole is drilled beside what is already cut"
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
                problems.append(f"{where}: no op before Op {10 * number} in its setup loads {tool!r}")
    return sorted(set(problems))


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
