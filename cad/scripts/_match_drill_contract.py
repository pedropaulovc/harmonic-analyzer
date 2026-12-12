"""Offline cross-part locating-dimension contract for match-drilled features.

Prevents the issue #3900 failure mode where both mating part sheets mark an
assembly-finished / match-drilled feature's locating dimensions ``REF`` while
neither sheet (nor the owning assembly) carries non-reference toleranced
locating dimensions.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import importlib
import re
from collections.abc import Mapping, Sequence
from typing import Any

import _config
import export_features as exporter
from _feature_requirements import Requirement, requirements_for

_MHA_NUMBER = re.compile(r"\bMHA-[A-Z]{2}(?:-[A-Z0-9]+)*\b")
_ASSEMBLY_MADE_AT = frozenset({"assembly", "pair_drill"})
_HOLE_LIKE_KINDS = frozenset(
    {"hole", "threaded_hole", "assembly_hole", "assembly_seats", "slot"}
)
_METADATA_SUFFIXES = ("_from", "_nominal", "_callout", "_note", "_datums", "_governs")
_NON_LOCATING_PREFIXES = (
    "dia",
    "depth",
    "length",
    "radius",
    "body_length",
    "overall",
    "width",
    "cbore_floor",
    "run_deg",
    "thread_depth",
    "diametral",
    "thickness",
    "wall",
    "stock",
    "plunge",
    "root_dia",
    "span",
    "chamfer",
    "blank_dia",
    "af",
    "size",
    "angle",
    "flat_height",
    "leg_length",
    "arm_straight",
    "cam_thickness",
    "thru_length",
    "form_",
    "junction_",
    "tip_width",
    "dome_",
    "flare_",
    "inflection_",
    "s_concave_",
    "s_convex_",
    "gusset_",
    "plan_width",
    "tongue",
    "end_radius",
    "height_in",
    "ten_station",
)
_LOCATING_EXACT = frozenset(
    {
        "station",
        "height",
        "drop",
        "lateral",
        "offset",
        "x",
        "y",
        "z",
        "x_basic",
        "y_basic",
        "station_basic",
        "offset_basic",
        "edge_x",
        "edge_y",
        "x_near",
        "x_far",
        "spacing",
        "pitch",
        "rise",
        "inset",
        "center_distance",
        "bolt_circle",
        "position_dia",
        "position_dia_max",
        "position_zone",
        "centring_zone",
        "front_station",
        "rear_station",
        "end_station",
        "root_station",
        "station_1",
        "station_2",
        "angle_deg",
        "off_centre",
    }
)
_LOCATING_PREFIXES = (
    "x_from_",
    "y_from_",
    "z_from_",
    "location_",
    "station_",
    "height_",
    "drop_",
    "offset_",
    "pitch_",
    "from_",
)


class ViolationKind(Enum):
    UNOWNED_REF_LOCATION = "unowned-ref-location"
    DOUBLE_REF_MATCH_DRILL = "double-ref-match-drill"
    MISSING_MATE_LOCATING_OWNER = "missing-mate-locating-owner"


class _MateOutcome(Enum):
    ASSEMBLY = "assembly"
    OWNER = "owner"
    DOUBLE_REF = "double_ref"
    UNRESOLVED = "unresolved"


@dataclass(frozen=True)
class FeatureSummary:
    stem: str
    number: str
    feature: str
    kind: str
    made_at: tuple[str, ...]
    ref_locating: tuple[str, ...]
    toleranced_locating: tuple[str, ...]
    mate_numbers: tuple[str, ...]


@dataclass(frozen=True)
class LocatingViolation:
    kind: ViolationKind
    stem: str
    feature: str
    mate_stem: str | None
    mate_feature: str | None
    detail: str


def _strip_ref_suffix(name: str) -> str | None:
    if name.endswith("_ref_deg"):
        return name[: -len("_ref_deg")] + "_deg"
    for suffix in ("_ref_mm", "_ref"):
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return None


def _is_locating_base(base: str) -> bool:
    if not base or any(base.endswith(suffix) for suffix in _METADATA_SUFFIXES):
        return False
    if base in _LOCATING_EXACT:
        return True
    if any(base == p or base.startswith(p + "_") or (p.endswith("_") and base.startswith(p)) for p in _NON_LOCATING_PREFIXES):
        return False
    return any(base.startswith(prefix) for prefix in _LOCATING_PREFIXES)


def classify_locating_fields(fields: Mapping[str, Any]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Split a requirement's locating fields into ``(ref_locating, toleranced_locating)``."""
    ref_locating: list[str] = []
    toleranced_locating: list[str] = []
    for key in sorted(fields):
        if any(key.endswith(suffix) for suffix in _METADATA_SUFFIXES):
            continue
        stripped = _strip_ref_suffix(key)
        if stripped is not None:
            if _is_locating_base(stripped):
                ref_locating.append(key)
            continue
        if _is_locating_base(key):
            toleranced_locating.append(key)
    return tuple(ref_locating), tuple(toleranced_locating)


def _extract_mate_numbers(
    fields: Mapping[str, tuple[Any, Any]], own_number: str
) -> tuple[str, ...]:
    """Return mating part numbers cited across string/text fields of a requirement."""
    parts: list[str] = []
    for key in sorted(fields):
        raw = fields[key][0] if isinstance(fields[key], tuple) else fields[key]
        if isinstance(raw, str):
            text = raw
        elif isinstance(raw, (list, tuple)) and any(isinstance(item, str) for item in raw):
            text = " ".join(item for item in raw if isinstance(item, str))
        else:
            continue
        for token in _MHA_NUMBER.findall(text):
            if token == own_number or "-VN-" in token or token.endswith("-00"):
                continue
            if token not in parts:
                parts.append(token)
    return tuple(parts)


def summarize_requirement(stem: str, number: str, req: Requirement) -> FeatureSummary:
    """Summarize one drawing requirement's assembly-finish and locating ownership."""
    made_at = tuple(
        sorted(
            {
                str(value)
                for key, (value, _sources) in req.fields.items()
                if (key == "made_at" or key.endswith("_made_at"))
                and str(value) in _ASSEMBLY_MADE_AT
            }
        )
    )
    ref_locating, toleranced_locating = classify_locating_fields(req.fields)
    mate_numbers = _extract_mate_numbers(req.fields, number)
    return FeatureSummary(
        stem=stem,
        number=number,
        feature=req.name,
        kind=req.kind,
        made_at=made_at,
        ref_locating=ref_locating,
        toleranced_locating=toleranced_locating,
        mate_numbers=mate_numbers,
    )


def part_number_map() -> tuple[dict[str, str], dict[str, str]]:
    """Return ``(stem_to_number, number_to_stem)`` from the part registry."""
    stem_to_number: dict[str, str] = {}
    number_to_stem: dict[str, str] = {}
    for slug, row in _config.parts().items():
        number = row.get("number")
        if not number:
            continue
        stem = slug.replace("-", "_")
        stem_to_number[stem] = str(number)
        number_to_stem[str(number)] = stem
    return stem_to_number, number_to_stem


def collect_declared_summaries(
    stems: Sequence[str] | None = None,
) -> dict[str, tuple[FeatureSummary, ...]]:
    """Collect feature summaries across declared part drawings (SolidWorks-free)."""
    stem_to_number, _ = part_number_map()
    target_stems = exporter.DECLARED_PARTS if stems is None else stems
    collected: dict[str, tuple[FeatureSummary, ...]] = {}
    for stem in target_stems:
        module = importlib.import_module(f"draw_{stem}")
        number = stem_to_number.get(stem, "")
        reqs = requirements_for(module)
        collected[stem] = tuple(
            summarize_requirement(stem, number, req) for req in reqs.values()
        )
    return collected


def _assembly_covers(
    assembly_located_pairs: frozenset[frozenset[tuple[str, str]]],
    a: tuple[str, str],
    b: tuple[str, str] | None,
) -> bool:
    if not assembly_located_pairs:
        return False
    if b is not None and frozenset((a, b)) in assembly_located_pairs:
        return True
    return frozenset((a,)) in assembly_located_pairs


def _is_ref_only_made_at(item: FeatureSummary) -> bool:
    return bool(item.made_at and item.ref_locating and not item.toleranced_locating)


def _evaluate_mate(
    summary: FeatureSummary,
    mate_stem: str,
    mate_features: Sequence[FeatureSummary],
    assembly_located_pairs: frozenset[frozenset[tuple[str, str]]],
) -> tuple[_MateOutcome, FeatureSummary | None]:
    """Evaluate whether ``mate_stem`` owns locating dims for ``summary`` or forms a double-REF pair."""
    exact = [item for item in mate_features if item.feature == summary.feature]
    if exact:
        if any(
            _assembly_covers(
                assembly_located_pairs, (summary.stem, summary.feature), (mate_stem, item.feature)
            )
            for item in exact
        ):
            return _MateOutcome.ASSEMBLY, None
        if any(item.toleranced_locating for item in exact):
            return _MateOutcome.OWNER, None
        exact_ref = [item for item in exact if _is_ref_only_made_at(item)]
        if exact_ref:
            return _MateOutcome.DOUBLE_REF, exact_ref[0]

    citing_self = [item for item in mate_features if summary.number in item.mate_numbers]
    mutual_ref = [item for item in citing_self if _is_ref_only_made_at(item)]
    citing_tol = [item for item in citing_self if item.toleranced_locating]

    if mutual_ref:
        if any(
            _assembly_covers(
                assembly_located_pairs, (summary.stem, summary.feature), (mate_stem, item.feature)
            )
            for item in mutual_ref
        ):
            return _MateOutcome.ASSEMBLY, None
        return _MateOutcome.DOUBLE_REF, mutual_ref[0]

    if any(
        _assembly_covers(
            assembly_located_pairs, (summary.stem, summary.feature), (mate_stem, item.feature)
        )
        for item in mate_features
    ):
        return _MateOutcome.ASSEMBLY, None

    unlinked_ref = [
        item for item in mate_features if _is_ref_only_made_at(item) and not item.mate_numbers
    ]
    toleranced_made_at = [
        item
        for item in mate_features
        if item.made_at
        and item.toleranced_locating
        and (not item.mate_numbers or summary.number in item.mate_numbers)
    ]
    if unlinked_ref and not toleranced_made_at:
        return _MateOutcome.DOUBLE_REF, unlinked_ref[0]

    if citing_tol or toleranced_made_at:
        return _MateOutcome.OWNER, None

    unclaimed_tol = [
        item for item in mate_features if item.toleranced_locating and not item.mate_numbers
    ]
    if unclaimed_tol:
        return _MateOutcome.OWNER, None

    return _MateOutcome.UNRESOLVED, None


def audit_match_drill_locating(
    summaries_by_stem: Mapping[str, Sequence[FeatureSummary]],
    *,
    number_to_stem: Mapping[str, str],
    assembly_located_pairs: frozenset[frozenset[tuple[str, str]]] = frozenset(),
) -> tuple[list[LocatingViolation], list[tuple[str, str, str]]]:
    """Audit all REF-only assembly-finished features for a toleranced locating owner.

    Returns ``(violations, verified_pairs)`` where ``verified_pairs`` lists
    ``(stem, feature, owner_stem)`` for every checked REF-only feature whose
    locating authority resolved cleanly (so tests can confirm non-vacuity).
    """
    violations: list[LocatingViolation] = []
    verified: list[tuple[str, str, str]] = []

    for stem in sorted(summaries_by_stem):
        for summary in summaries_by_stem[stem]:
            if not summary.made_at or not summary.ref_locating or summary.toleranced_locating:
                continue
            if summary.kind not in _HOLE_LIKE_KINDS:
                continue
            if _assembly_covers(assembly_located_pairs, (stem, summary.feature), None):
                verified.append((stem, summary.feature, "assembly"))
                continue
            if not summary.mate_numbers:
                violations.append(
                    LocatingViolation(
                        kind=ViolationKind.UNOWNED_REF_LOCATION,
                        stem=stem,
                        feature=summary.feature,
                        mate_stem=None,
                        mate_feature=None,
                        detail=(
                            f"{stem}.{summary.feature} ({summary.number}) is assembly-finished "
                            f"with REF-only locating fields {summary.ref_locating} and names no "
                            "mating pilot/template part sheet"
                        ),
                    )
                )
                continue

            resolved_owner: str | None = None
            double_ref_hit: FeatureSummary | None = None
            mate_stems: list[str] = []
            for mate_num in summary.mate_numbers:
                mate_stem = number_to_stem.get(mate_num)
                if mate_stem is None or mate_stem not in summaries_by_stem:
                    continue
                mate_stems.append(mate_stem)
                mate_features = [
                    item
                    for item in summaries_by_stem[mate_stem]
                    if item.kind in _HOLE_LIKE_KINDS
                ]
                outcome, hit = _evaluate_mate(
                    summary, mate_stem, mate_features, assembly_located_pairs
                )
                if outcome is _MateOutcome.DOUBLE_REF:
                    if double_ref_hit is None:
                        double_ref_hit = hit
                    continue
                if outcome is _MateOutcome.ASSEMBLY:
                    if resolved_owner is None:
                        resolved_owner = "assembly"
                    continue
                if outcome is _MateOutcome.OWNER:
                    if resolved_owner is None:
                        resolved_owner = mate_stem

            if double_ref_hit is not None:
                violations.append(
                    LocatingViolation(
                        kind=ViolationKind.DOUBLE_REF_MATCH_DRILL,
                        stem=stem,
                        feature=summary.feature,
                        mate_stem=double_ref_hit.stem,
                        mate_feature=double_ref_hit.feature,
                        detail=(
                            f"double-REF match-drilled pair: {stem}.{summary.feature} "
                            f"({summary.number}, refs={summary.ref_locating}) and "
                            f"{double_ref_hit.stem}.{double_ref_hit.feature} "
                            f"({double_ref_hit.number}, refs={double_ref_hit.ref_locating}) "
                            "both carry REF-only locating dimensions with no toleranced owner "
                            "on either part sheet or the owning assembly"
                        ),
                    )
                )
                continue
            if resolved_owner is not None:
                verified.append((stem, summary.feature, resolved_owner))
                continue
            mate_label = ", ".join(mate_stems) if mate_stems else ", ".join(summary.mate_numbers)
            violations.append(
                LocatingViolation(
                    kind=ViolationKind.MISSING_MATE_LOCATING_OWNER,
                    stem=stem,
                    feature=summary.feature,
                    mate_stem=mate_stems[0] if mate_stems else None,
                    mate_feature=None,
                    detail=(
                        f"{stem}.{summary.feature} ({summary.number}) carries REF-only locating "
                        f"fields {summary.ref_locating} pointing at {mate_label}, which declares "
                        "no toleranced hole/slot locating dimensions and no assembly locating owner"
                    ),
                )
            )
    return violations, verified
