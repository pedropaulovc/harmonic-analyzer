"""Unified drawing layout audit: parses a sheet's COM/PDF dump into findings.

Called from ``_drawing_common.finalize_drawing`` on every sheet. SolidWorks-free:
``_drawing_layout_audit.collect_sheet_dumps`` serializes each sheet to JSON so
farm builds and offline replay tests run the same audit path.

Text boxes come from PDF glyph ink matched to ``IDisplayData`` runs (falling
back to ``IDisplayData`` lower-left positions, calibrated per-sheet advance for
trailing items, or shoulder-centred callout spans). Threshold constants note
their calibration basis.
"""

from __future__ import annotations

import functools
import math
import os
import re
import tempfile
from dataclasses import dataclass, replace
from enum import Enum
from heapq import heappop, heappush
from itertools import combinations, product
from pathlib import Path
from statistics import median
from types import MappingProxyType
from typing import Any, Iterable, Iterator, Mapping, Sequence

from _layout_geometry import (
    ARROW_TEXT_CLEARANCE_M,
    DEFAULT_ADVANCE_RATIO,
    DEFAULT_CROSSING_INSET_M,
    DEFAULT_TEXT_TOUCH_TOL_M,
    MM,
    VIEW_OVERLAP_TOL_M,
    AnnotationGeometry,
    Box,
    DrawableRegion,
    Finding,
    LeaderInkAmbiguity,
    LeaderSegment,
    Segment,
    SegmentGrid,
    SheetGeometry,
    ViewGeometry,
    find_border_breaches,
    find_leader_crossings,
    find_text_on_line,
    point_segment_distance,
    proper_crossing,
    segment_box_distance,
    segment_circle_distance,
    text_overlap,
    union_boxes,
)

DUMP_SCHEMA = 1


class LayoutAuditMode(Enum):
    """What finalize_drawing does with findings.

    REPORT logs every finding and fails the leaf only on ``ENFORCED_KINDS``:
    it exists so one fleet run can size the blast radius and hand each owner a
    finding list before the audit gates everything. GATE raises on any gating
    finding.
    """

    REPORT = "report"
    GATE = "gate"


LAYOUT_AUDIT_MODE = LayoutAuditMode.REPORT


class FindingSeverity(Enum):
    """GATING findings fail the drawing under GATE; ADVISORY ones never do."""

    GATING = "gating"
    ADVISORY = "advisory"


# Near-contact clearance between distinct annotations' text as a fraction of the
# smaller text height (rule 14). Provisional: set to a word space (~0.51 h on
# MHA-DT-21's 3.5 mm text) so runs 0.64 mm apart do not merge visually.
TEXT_CLEARANCE_HEIGHTS = 0.5

# Advisory block separation between distinct annotations as a fraction of the
# smaller text height (provisional until fleet calibration).
TEXT_SEPARATION_HEIGHTS = 1.0

# Minimum vertical gap between callout blocks stacked in one column (ratio of
# SolidWorks' 5.556 mm row pitch at 3.5 mm text; Main's hb-render-4 ruling).
ROW_PITCH_HEIGHTS = 0.005556 / 0.0035

# Maximum rows in a callout or leadered note (Main's hb-render-4 ruling).
TEXT_ROW_LIMIT = 4

# Inset on an annotation's own rows so a leader leaving the shoulder corner is
# not flagged as crossing its own text.
OWN_ROW_INSET_M = 0.0002

# Y-distance threshold (fraction of text height) for grouping items on one row.
ROW_Y_FRACTION = 0.3

# Horizontal annotation line within this distance of a row baseline is a shoulder.
SHOULDER_Y_TOL_M = 0.0003

# Window for matching COM display text to printed PDF text objects (_pdf_ink):
# PDF ink gives true printed geometry while COM identifies each item (COM
# anchors sit ~0.9 mm below glyphs; 208/208 matched in layoutcal-d09c2b9eb).
INK_MATCH_WINDOW_M = 0.003
# The selected templates print visible edges at 0.35 mm and annotations at
# 0.13 mm. Retained calibration dumps print 0.25 mm edges / 0.18 mm annotations.
# Keep separate primary edge bands: widening one band would accept intermediate
# inks, and lowering its floor would turn legacy annotation strokes into model
# edges. Views with no primary/hidden edges fall back to unclaimed 0.18 mm
# normal-weight strokes (NORMAL_EDGE_WIDTH_BAND_M) or unclaimed grey model
# sketch strokes inside the drawable region (#1124).
MODEL_EDGE_WIDTH_BANDS_M = ((0.00022, 0.00030), (0.00033, 0.00037))
NORMAL_EDGE_WIDTH_BAND_M = (0.00016, 0.000215)
ANNOTATION_STROKE_MAX_M = 0.00022
HIDDEN_EDGE_MAX_WIDTH_M = 0.00030
# Border/keep-out inset (0.1 mm) for grey model-sketch stroke recovery so PDF
# coordinate rounding on inner borders or portrait title-block rules cannot leak.
SKETCH_BORDER_INSET_M = 0.0001
# Tolerance (0.1 mm) for title-block text straddling a template cell divider (#852).
TITLE_BLOCK_RULE_TOL_M = 0.0001
# Measured inner box and cell divider rules for the embedded ASME B templates
# (sheet metres, lower-left origin). Each horizontal rule is (label, y, x0, x1);
# each vertical rule is (label, x, y0, y1).
_TITLE_BLOCK_LAYOUTS: Mapping[str, Mapping[str, Any]] = MappingProxyType(
    {
        "landscape": MappingProxyType(
            {
                "box": Box(0.21590, 0.01270, 0.41910, 0.06513),
                "h_rules": (
                    ("title-block bottom border", 0.01270, 0.21590, 0.41910),
                    ("ASME/DO-NOT-SCALE divider", 0.01926, 0.21590, 0.27586),
                    ("DWG.NO./copyright divider", 0.01997, 0.30835, 0.41910),
                    ("MATERIAL/ASME divider", 0.02606, 0.21590, 0.30835),
                    ("SCALE/UNIT divider", 0.02779, 0.39214, 0.41910),
                    ("FINISH/MATERIAL divider", 0.03359, 0.21590, 0.30835),
                    ("PART/DWG.NO. divider", 0.03591, 0.30835, 0.41910),
                    ("notes/FINISH divider", 0.04449, 0.21590, 0.30835),
                    ("title/PART divider", 0.04752, 0.30835, 0.41910),
                    ("title-block top border", 0.06513, 0.21590, 0.41910),
                ),
                "v_rules": (
                    ("title-block left border", 0.21590, 0.01270, 0.06513),
                    ("ASME/projection divider", 0.27586, 0.01270, 0.02606),
                    ("title-block center divider", 0.30835, 0.01270, 0.06513),
                    ("DWG.NO./REV divider", 0.37231, 0.01997, 0.03591),
                    ("REV/SCALE divider", 0.39214, 0.01270, 0.03591),
                    ("title-block right border", 0.41910, 0.01270, 0.06513),
                ),
            }
        ),
        "portrait": MappingProxyType(
            {
                "box": Box(0.05835, 0.01270, 0.26670, 0.06540),
                "h_rules": (
                    ("title-block bottom border", 0.01270, 0.05835, 0.26670),
                    ("ASME/DO-NOT-SCALE divider", 0.01926, 0.05835, 0.12389),
                    ("DWG.NO./copyright divider", 0.02075, 0.15772, 0.26670),
                    ("MATERIAL/ASME divider", 0.02606, 0.05835, 0.15772),
                    ("SCALE/UNIT divider", 0.02803, 0.23651, 0.26670),
                    ("FINISH/MATERIAL divider", 0.03359, 0.05835, 0.15772),
                    ("PART/DWG.NO. divider", 0.03555, 0.15772, 0.26670),
                    ("notes/FINISH divider", 0.04449, 0.05835, 0.15772),
                    ("title/PART divider", 0.04769, 0.15772, 0.26670),
                    ("title-block top border", 0.06540, 0.05835, 0.26670),
                ),
                "v_rules": (
                    ("title-block left border", 0.05835, 0.01270, 0.06540),
                    ("ASME/projection divider", 0.12389, 0.01270, 0.02606),
                    ("title-block center divider", 0.15772, 0.01270, 0.06540),
                    ("DWG.NO./REV divider", 0.21639, 0.02075, 0.03555),
                    ("REV/SCALE divider", 0.23651, 0.01270, 0.03555),
                    ("title-block right border", 0.26670, 0.01270, 0.06540),
                ),
            }
        ),
    }
)
# Geometric tolerances do not grow when the template's printed edges get heavier.
LEADER_CROSSING_MERGE_M = 0.00030
# Endpoint proximity alone is insufficient for solid strokes: flattened curves
# can be shorter than this tolerance. Require section ink to align as well.
EDGE_ON_ANNOTATION_M = 0.0001
# About 1.15 degrees, independent of stroke length.
SECTION_INK_PARALLEL_SIN_MAX = 0.02

# Symbol tokens IDisplayData returns unresolved; each renders as one glyph.
_TOKEN = re.compile(r"<[^<>]+>")

# swAnnotationType_e (enums/swAnnotationType_e.md).
ANNOTATION_KINDS = {
    1: "cosmetic-thread",
    2: "datum",
    3: "datum-target",
    4: "dim",
    5: "gtol",
    6: "note",
    7: "surface-finish",
    8: "weld",
    9: "custom-symbol",
    10: "dowel",
    11: "leader",
    12: "block",
    13: "center-mark",
    14: "table",
    15: "centerline",
    16: "datum-origin",
    17: "weld-bead",
    18: "revision-cloud",
    19: "pmi-only",
}
# Annotations whose ink is a construction mark on the geometry, not a callout:
# their lines are obstacles for text, but they carry no text of their own.
_MARK_KINDS = frozenset({"center-mark", "centerline", "cosmetic-thread"})
# swTextPosition_e: where a text run's reference point sits on its box, as
# (x, y) fractions of the box. Unknown references read as lower-left.
_TEXT_ANCHORS = {0: (0.0, 1.0), 1: (0.0, 0.0), 2: (0.5, 0.5), 3: (1.0, 1.0), 4: (1.0, 0.0), 5: (0.5, 1.0)}
# Lines closer than this, over more than this, print as one stroke
# (crankhub's _drawing_leaders COLLINEAR_TOLERANCE, Main's ruling).
COLLINEAR_TOL_M = 1e-4
# Two leaders landing on one corner may converge within their last 5 mm
# (Main's ruling on cone-gear-shaft's Ra 1.6 and Sec4Dia): advisory there.
LANDING_CONVERGE_M = 0.005
# A dimension line crossing a foreign extension line gates only this close
# to a dimension's text, in text heights (Main's ruling b, ASME).
DIM_CROSSING_TEXT_HEIGHTS = 0.5
# Under this share of a sheet's COM strings matched to printed text, the page
# is not where the sheet is (origin, scale or page mapping): fail.
MIN_MATCH_SHARE = 0.5
# Line roles a leader must not cross.
# How far an outside arrow's tail runs from its tip, arrowhead included: the
# stand-alone tail of every outside arrow on the six d09c2b9eb calibration
# sheets is 6.35 mm (a 3.56 mm head plus 2.79 mm of line). A longer run from
# the tip is a run-out to parked text; only its first 6.35 mm is tail.
ARROW_TAIL_M = 0.00635

LINE_ROLES = frozenset({"line", "dim-line", "ext-line"})
# Annotation ink a leader may cross (see ``find_leader_across_lines``).
_NOT_CROSSING_TARGETS = frozenset({"geometry", "detail-circle"})
# swAnnotationVisibilityState_e: 2 = half hidden, 3 = hidden.
# Two annotations of one type anchored within this of each other print on top
# of each other. Every coincident pair on the run-2 calibration sheets
# (95a9e97ca: 30 centre-mark pairs over 5 drawings, #913) was exact, 0.0 um
# apart with identical display data; 0.01 mm leaves room for float noise only.
DUPLICATE_POSITION_TOL_M = 1e-5

_HIDDEN_STATES = (2, 3)
_OWNER_DRAWING_SHEET = 1

# Provisional max detour (run over part minus shortest approach from view edge
# box; Main's ruling 2026-09-26). Calibrated from swing RD2 (22.2 mm -> 3.8 mm
# fix), cone-tip-block RD1 (25.9 mm), and knife-mount position frame (9.8 mm).
LEADER_DETOUR_PROVISIONAL_M = 0.010
# Advisory limit on total leader run over the part even with no detour (25 mm).
LEADER_OVER_PART_M = 0.025
# Kinds excluded from leader-over-part checks (dimensions and view/mark ink).
_UNLEADERED_KINDS = frozenset({"dim", "geometry", "section-line", "detail-circle", "table", *_MARK_KINDS})
# Thread designation parser for unified ("#8-32", "1/4-20 UNC", "1-1/2-6") and
# metric ("M3", "M6x1.0-6H") callouts so thread_designations keys by thread
# identity instead of formatting.
_THREAD = re.compile(
    r"""(?<![\w/.#])
    (?:
        (?P<size>\d+[ -]\d+/\d+|\#?\d+(?:/\d+)?|\d*\.\d+)"?\s*-\s*(?P<tpi>\d+(?:\.5)?)(?=\s|[,;]|UN|$)
      | M(?P<major>\d+(?:\.\d+)?)(?:\s*[X×]\s*(?P<pitch>\d+(?:\.\d+)?))?(?=\s|[,;-]|$)
    )""",
    re.IGNORECASE | re.VERBOSE,
)
# ISO 261:1998 Table 1 coarse metric pitches (M1..M64 plus M9, M11); unlisted
# sizes key by major diameter alone.
_METRIC_COARSE_PITCH = {
    1.0: 0.25, 1.1: 0.25, 1.2: 0.25, 1.4: 0.3, 1.6: 0.35, 1.8: 0.35, 2.0: 0.4, 2.2: 0.45,
    2.5: 0.45, 3.0: 0.5, 3.5: 0.6, 4.0: 0.7, 4.5: 0.75, 5.0: 0.8, 6.0: 1.0, 7.0: 1.0,
    8.0: 1.25, 9.0: 1.25, 10.0: 1.5, 11.0: 1.5, 12.0: 1.75, 14.0: 2.0, 16.0: 2.0, 18.0: 2.5,
    20.0: 2.5, 22.0: 2.5, 24.0: 3.0, 27.0: 3.0, 30.0: 3.5, 33.0: 3.5, 36.0: 4.0, 39.0: 4.0,
    42.0: 4.5, 45.0: 4.5, 48.0: 5.0, 52.0: 5.0, 56.0: 5.5, 60.0: 5.5, 64.0: 6.0,
}  # fmt: skip
# ASME B1.1-2019 Table 2A numbered sizes (#0..#12, major dia 0.060 + 0.013*N in).
# Disambiguates bare "N-TPI": matching series pitches (or sizes 7..12, above the
# 6 in whole-inch max) parse as numbered; otherwise whole-inch.
_NUMBERED_TPI = {
    0: (80.0,), 1: (64.0, 72.0), 2: (56.0, 64.0), 3: (48.0, 56.0), 4: (40.0, 48.0), 5: (40.0, 44.0),
    6: (32.0, 40.0), 8: (32.0, 36.0), 10: (24.0, 32.0), 12: (24.0, 28.0, 32.0),
}  # fmt: skip
_NUMBERED_SIZES = 12
_WHOLE_INCH_MAX = 6
# B1.1 series run 4 (4-UN) to 80 (#0-80) threads per inch; a "size-count"
# outside that is not a thread (a tolerance "0.005 - 0.025" can read as one).
_TPI_RANGE = (4.0, 80.0)


def _unified_diameter(size: str, tpi: float) -> float | None:
    """A unified size's major diameter in inches: "#8" / "8" (numbered, by
    ``_NUMBERED_TPI``), "1" (whole inch), "1/4", "1-1/2" or "1 1/2", ".250"
    or "1.000". None for what no unified size prints as."""
    mixed = re.fullmatch(r"(\d+)[ -](\d+)/(\d+)", size)
    if mixed is not None:
        whole, numerator, denominator = (int(part) for part in mixed.groups())
        return whole + numerator / denominator if denominator else None
    if "/" in size:
        numerator, denominator = size.split("/")
        return int(numerator) / int(denominator) if int(denominator) else None
    if "." in size:
        return float(size) if 0.06 <= float(size) <= _WHOLE_INCH_MAX else None
    number = int(size.lstrip("#"))
    numbered = 0.060 + 0.013 * number
    if size.startswith("#"):
        return numbered if number <= _NUMBERED_SIZES else None
    if tpi in _NUMBERED_TPI.get(number, ()):
        return numbered
    if 1 <= number <= _WHOLE_INCH_MAX:
        return float(number)
    return numbered if number <= _NUMBERED_SIZES else None


def thread_designations(text: str) -> dict[tuple[Any, ...], str]:
    """Each thread ``text`` names, keyed by the thread itself, with the first
    printed form of it. Only forms that name the same thread share a key:
    "#8-32" and "8-32 UNC"; "1/4-20", '1/4"-20' and ".250-20"; "1-8" and
    "1.000-8" (whole inch) but not "#1-64"; "M18" and "M18x2.5"; "M3",
    "M3x0.5" and "m3 x 0.5". "M3x0.35" (fine) keys apart from "M3" (coarse).
    A metric "x" count over half the major diameter is a length ("M3 x 6"),
    not a pitch, and the thread is the coarse one."""
    found: dict[tuple[Any, ...], str] = {}
    for match in _THREAD.finditer(text):
        if match.group("size") is not None:
            tpi = float(match.group("tpi"))
            diameter = _unified_diameter(match.group("size"), tpi)
            if diameter is None or not _TPI_RANGE[0] <= tpi <= _TPI_RANGE[1]:
                continue
            key: tuple[Any, ...] = ("unified", round(diameter, 4), tpi)
        else:
            major = float(match.group("major"))
            pitch = float(match.group("pitch")) if match.group("pitch") is not None else None
            if pitch is None or pitch > major / 2.0:
                pitch = _METRIC_COARSE_PITCH.get(major)
            key = ("metric", major, pitch)
        found.setdefault(key, " ".join(match.group(0).upper().split()))
    return found
# A hole callout's leading instance count: "2X " of RD2's first row.
_INSTANCES = re.compile(r"^\s*(\d+)\s*X(?![A-Za-z])")
# Printed edge pieces meeting here are one stroke chain. A PDF path's pieces
# share their end points exactly (_pdf_ink flattens each curve in place);
# this only absorbs float noise where two paths meet.
RING_JOIN_M = 1e-6
# HOLE_*: PROVISIONAL, from the printed rings of 24cbab237's
# cone-swing-platform View2 (the restored PDF, swing-24cb-raw). One hole's
# concentric rings fit centres this close: the two countersinks' rings fit
# 6 and 9 um apart.
HOLE_CENTER_TOL_M = 0.00005
# Two holes are one size when every ring's radius agrees this closely: the
# countersinks' outer rings fit 1.639 and 1.634 mm, the dowels 0.796 and
# 0.792 mm.
HOLE_RADIUS_TOL_M = 0.00002
# A leader lands on a ring within the retained 0.30 mm geometric tolerance:
# RD2's arrow tip sits 0.009 mm off hole A's inner ring and DetailItem357's
# leader end 0.004 mm off hole B's outer one, while a countersink's two rings
# print 0.36 mm apart. Heavier template strokes must not widen this tolerance.
HOLE_LANDING_TOL_M = 0.00030


def is_hidden(annotation: Mapping[str, Any]) -> bool:
    """A dumped annotation the sheet does not draw (swAnnotationHidden or
    half-hidden), which the audit leaves out."""
    return int(annotation.get("visible", 1) or 1) in _HIDDEN_STATES


def _prints(annotation: Mapping[str, Any], layers: Mapping[str, Mapping[str, bool]]) -> bool:
    state = layers.get(str(annotation.get("layer") or ""))
    return state is None or (bool(state.get("visible", True)) and bool(state.get("printable", True)))


def printed_dump(dump: Mapping[str, Any]) -> Mapping[str, Any]:
    """The dump without the annotations and tables on a layer that does not
    print (``layered_items``).

    COM reads such an annotation ``Visible`` 1, but it leaves no ink: the
    audit judges what prints (Main's ruling on cone-swing-platform's profile
    thread callout on COSMETIC-THREADS-HIDDEN, 24cbab237). A layer the dump
    has no state for prints. ``hidden_layer_count`` keeps the drop visible.
    """
    layers = dump.get("layers") or {}
    if not layers:
        return dump
    return {
        **dump,
        "views": [
            {**view, "annotations": [a for a in view.get("annotations") or () if _prints(a, layers)]}
            for view in dump.get("views", ())
        ],
        "sheet_annotations": [a for a in dump.get("sheet_annotations") or () if _prints(a, layers)],
        "tables": [t for t in dump.get("tables") or () if _prints(t, layers)],
    }


def sheet_owned(annotation: Mapping[str, Any]) -> bool:
    """Whether a ``sheet_annotations`` entry belongs to the sheet itself. The
    sheet view's GetAnnotations also returns annotations a drawing view owns
    (already in that view's list) and the template's (the title block's), so
    every reader of the sheet's own annotations filters on this."""
    return int(annotation.get("owner_type", _OWNER_DRAWING_SHEET)) == _OWNER_DRAWING_SHEET


def layered_items(dump: Mapping[str, Any]) -> Iterator[Mapping[str, Any]]:
    """Every dumped item that sits on a layer, once: each view's
    annotations, the sheet's own (``sheet_owned``; a view-owned one would
    count twice, Codex P2 on 89a28675e), and the tables, which
    ``GetTableAnnotations`` collects apart (Codex P2 on b2b4f8e66). The
    collector reads the layers of these, and ``hidden_layer_count`` counts
    them."""
    for view in dump.get("views", ()):
        yield from view.get("annotations") or ()
    yield from (a for a in dump.get("sheet_annotations") or () if sheet_owned(a))
    yield from dump.get("tables") or ()


def hidden_layer_count(dump: Mapping[str, Any]) -> int:
    """How many of the sheet's annotations and tables sit on a non-printing
    layer."""
    layers = dump.get("layers") or {}
    return sum(not _prints(item, layers) for item in layered_items(dump))


def _view_visible(view: Mapping[str, Any]) -> bool:
    """Whether a dumped drawing view prints (``IView::GetVisible``)."""
    return bool(view.get("visible", True))


def audited_annotations(dump: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """Every annotation the audit draws and matches to ink: each visible view's
    visible annotations, then the sheet's own visible ones (a sheet
    annotation owned by a view is already in that view's list). A hidden or
    template duplicate must not claim a visible annotation's printed text."""
    return [
        annotation
        for view in dump.get("views", ())
        if _view_visible(view)
        for annotation in view.get("annotations", ())
        if not is_hidden(annotation)
    ] + [
        annotation
        for annotation in dump.get("sheet_annotations", ())
        if not is_hidden(annotation) and sheet_owned(annotation)
    ]


# --------------------------------------------------------------------------
# display-data primitives -> segments
# --------------------------------------------------------------------------


def _floats(values: Any) -> list[float]:
    return [float(value) for value in (values or ())]


def line_segment(raw: Sequence[float], role: str = "line") -> Segment | None:
    """``GetLineAtIndex3`` ([4 scalars, start3, end3]) or ``GetLineAtIndex2``.

    The start index is read from the array LENGTH: both overloads end with the
    two points, and they differ only in how many scalars lead. A record whose
    ends coincide on the sheet draws no ink: None, wherever it lies
    (``degenerate_line_count`` keeps the drop visible).
    """
    values = _floats(raw)
    if len(values) < 8:
        return None
    start = len(values) - 6
    segment = Segment(
        values[start], values[start + 1], values[start + 3], values[start + 4], role
    )
    return segment if segment.length > 0.0 else None


def degenerate_line_count(dump: Mapping[str, Any]) -> int:
    """How many display line records on the sheet's printed annotations have
    coinciding ends. Since #906 every linear dimension on cone_pivot_post
    reads back 15, ``[0, swLF_VISIBLE, swLineHIDDEN, swLW_THIN, (0,0,0),
    (0,0,0)]``, between its extension and dimension lines
    (diag/cone-pivot-origin-probe fc2212cd6, leaf run 20260926T205141966Z);
    taken as ink, each dimension's box ran from the sheet origin."""
    count = 0
    for annotation in audited_annotations(printed_dump(dump)):
        for raw in (annotation.get("display") or {}).get("lines") or ():
            values = _floats(raw)
            if len(values) >= 8 and line_segment(values) is None:
                count += 1
    return count


def _arc_points(
    center: tuple[float, float],
    start: tuple[float, float],
    end: tuple[float, float],
    *,
    ccw: bool,
    per_turn: int = 32,
) -> list[tuple[float, float]]:
    radius = math.hypot(start[0] - center[0], start[1] - center[1])
    a0 = math.atan2(start[1] - center[1], start[0] - center[0])
    a1 = math.atan2(end[1] - center[1], end[0] - center[0])
    if math.hypot(end[0] - start[0], end[1] - start[1]) < 1e-9:
        sweep = 2.0 * math.pi
    else:
        sweep = (a1 - a0) % (2.0 * math.pi)
        if not ccw:
            sweep -= 2.0 * math.pi
    steps = max(2, int(math.ceil(abs(sweep) / (2.0 * math.pi) * per_turn)))
    return [
        (
            center[0] + radius * math.cos(a0 + sweep * i / steps),
            center[1] + radius * math.sin(a0 + sweep * i / steps),
        )
        for i in range(steps + 1)
    ]


def arc_segments(raw: Sequence[float], role: str = "line") -> list[Segment]:
    """``GetArcAtIndex2``: [color, type, _, _, start3, end3, center3, normal3, dir].

    A closed arc (start == end) is a full circle (a balloon, a detail circle).
    ``rotationDir`` is a boolean as a double, CCW = true (any non-zero, as a
    COM VARIANT_BOOL true may read -1) and CW = 0; a -Z normal flips it.
    """
    values = _floats(raw)
    if len(values) < 17:
        return []
    start = (values[4], values[5])
    end = (values[7], values[8])
    center = (values[10], values[11])
    normal_z = values[15]
    direction = values[16]
    ccw = (direction != 0) == (normal_z >= 0)
    points = _arc_points(center, start, end, ccw=ccw)
    return [
        Segment(a[0], a[1], b[0], b[1], role) for a, b in zip(points, points[1:])
    ]


def polyline_segments(raw: Sequence[float], role: str = "line") -> list[Segment]:
    """``IDisplayData::GetPolylineAtIndex2``: [type, size, color, font, _, _, n, xyz]."""
    values = _floats(raw)
    if len(values) < 7:
        return []
    count = int(values[6])
    points = values[7 : 7 + 3 * count]
    if len(points) != 3 * count:
        size = int(values[1])
        points = values[7 + size : 7 + size + 3 * count]
    xy = [(points[i], points[i + 1]) for i in range(0, len(points) - 2, 3)]
    return [Segment(a[0], a[1], b[0], b[1], role) for a, b in zip(xy, xy[1:])]


def polygon_segments(raw: Sequence[float], role: str = "line") -> list[Segment]:
    """``GetPolygonAtIndex``: [color, type, _, _, n, xyz...], closed."""
    values = _floats(raw)
    if len(values) < 5:
        return []
    count = int(values[4])
    points = values[5 : 5 + 3 * count]
    xy = [(points[i], points[i + 1]) for i in range(0, len(points) - 2, 3)]
    if len(xy) < 2:
        return []
    return [
        Segment(a[0], a[1], b[0], b[1], role) for a, b in zip(xy, [*xy[1:], xy[0]])
    ]


def triangle_segments(raw: Sequence[float], role: str = "arrow") -> list[Segment]:
    """``GetTriangleAtIndex``: [v1[3], v2[3], v3[3], isFilled, lineType]."""
    values = _floats(raw)
    if len(values) < 9:
        return []
    xy = [(values[0], values[1]), (values[3], values[4]), (values[6], values[7])]
    return [
        Segment(a[0], a[1], b[0], b[1], role) for a, b in zip(xy, [*xy[1:], xy[0]])
    ]


def arrowhead_segments(raw: Sequence[float], role: str = "arrow") -> list[Segment]:
    """``GetArrowHeadAtIndex2``: [tip3, dir3, width, height, style, normal3].

    Width runs along the arrow direction, height across it. ``dir`` points
    from the tip back along the shaft, toward the arrowhead's base: every
    unambiguous arrowhead on the six calibration PDFs (125 of 125, d09c2b9eb)
    printed its base there, none on the far side of the tip.
    """
    values = _floats(raw)
    if len(values) < 8:
        return []
    tip = (values[0], values[1])
    dx, dy = values[3], values[4]
    length = math.hypot(dx, dy)
    if length == 0.0:
        return []
    ux, uy = dx / length, dy / length
    width, height = values[6], values[7]
    base = (tip[0] + ux * width, tip[1] + uy * width)
    left = (base[0] - uy * height / 2.0, base[1] + ux * height / 2.0)
    right = (base[0] + uy * height / 2.0, base[1] - ux * height / 2.0)
    xy = [tip, left, right]
    return [
        Segment(a[0], a[1], b[0], b[1], role) for a, b in zip(xy, [*xy[1:], xy[0]])
    ]


# --------------------------------------------------------------------------
# text rows
# --------------------------------------------------------------------------


def ink_key(text: str) -> str:
    """A string as the PDF prints it: symbol tokens are paths, blanks no ink."""
    return re.sub(r"\s+", "", _TOKEN.sub("", text)).upper()


@dataclass(frozen=True)
class InkSpan:
    """One PDF text object: what it says and its tight glyph box."""

    key: str
    box: Box


def ink_spans(dump: Mapping[str, Any]) -> list[InkSpan]:
    spans = []
    for raw in (dump.get("ink") or {}).get("spans", ()):
        text, *box = raw
        spans.append(InkSpan(ink_key(str(text)), Box(*_floats(box)[:4])))
    return spans


def ink_annotation_strokes(dump: Mapping[str, Any]) -> list[Segment]:
    """Solid annotation ink, including current 0.13 and legacy 0.18 mm strokes."""
    return [
        Segment(*_floats(raw)[:4], "line")
        for raw in (dump.get("ink") or {}).get("strokes", ())
        if float(raw[4]) < ANNOTATION_STROKE_MAX_M and not raw[5]
    ]


# A balloon's GetDisplayData circle sits up to 0.57 mm off the ring the PDF
# prints (layoutcal2-c, drive-train-assembly: 28 balloons), so the printed
# ring wins when the page's strokes trace one within this band of the COM
# circle.
BALLOON_RING_SEARCH_M = 0.001
# The printed ring is a polyline; every vertex lies this close to its fit.
BALLOON_RING_FIT_TOL_M = 0.0001
# COM balloon leader starts drift with viewport size (up to 0.78 mm observed),
# so printed starts are located from PDF strokes sharing the COM arrowtip
# (within BALLOON_LEADER_TIP_M) whose other end lies on/inside the printed ring
# (within BALLOON_LEADER_RING_M; measured 0.00-0.05 mm across 68 balloons).
BALLOON_LEADER_RING_M = 0.0001
# Tolerance for matching a printed stroke's far end to the COM arrowtip.
BALLOON_LEADER_TIP_M = 0.0001
# Arrowhead barb matching constants to distinguish the two arrowhead strokes
# from a short leader at the tip: equal-length pair (<= 5 mm, within 0.1 mm of
# each other) flanking a leader stroke within 15 deg, picking the pair closest
# to GetArrowHeadAtIndex2's 3.556 x 0.762 mm head (barbs 3.576 mm at 6.1 deg).
BALLOON_BARB_MAX_M = 0.005
BALLOON_BARB_PAIR_M = 0.0001
BALLOON_BARB_ANGLE_RAD = math.radians(15.0)
BALLOON_BARB_LENGTH_M = math.hypot(0.003556, 0.000381)
BALLOON_BARB_HALF_ANGLE_RAD = math.atan2(0.000381, 0.003556)


def _fit_circle(points: Sequence[tuple[float, float]]) -> tuple[float, float, float] | None:
    """Least-squares (Kasa) circle through ``points``; None when degenerate."""
    n = len(points)
    mx = sum(x for x, _y in points) / n
    my = sum(y for _x, y in points) / n
    # Centred coordinates keep the normal equations well conditioned.
    suu = svv = suv = suuu = svvv = suvv = svuu = 0.0
    for x, y in points:
        u, v = x - mx, y - my
        suu += u * u
        svv += v * v
        suv += u * v
        suuu += u * u * u
        svvv += v * v * v
        suvv += u * v * v
        svuu += v * u * u
    determinant = suu * svv - suv * suv
    if abs(determinant) < 1e-30:
        return None
    bu = 0.5 * (suuu + suvv)
    bv = 0.5 * (svvv + svuu)
    uc = (bu * svv - bv * suv) / determinant
    vc = (bv * suu - bu * suv) / determinant
    radius = math.sqrt(uc * uc + vc * vc + (suu + svv) / n)
    return (mx + uc, my + vc, radius)


def printed_circle(
    circle: tuple[float, float, float], strokes: Sequence[Segment]
) -> tuple[float, float, float] | None:
    """The ring a balloon PRINTED near its COM ``circle``; None when the page
    traces none.

    Fits a circle to the stroke vertices within ``BALLOON_RING_SEARCH_M`` of
    the COM ring, dropping the worst-fitting vertex (a leader start or an
    arrowhead in the band) until every vertex lies within
    ``BALLOON_RING_FIT_TOL_M`` of the fit. The fit is kept only when it still
    traces a closed ring: at least 12 vertices, on every side.
    """
    cx, cy, radius = circle
    points = sorted(
        {
            point
            for segment in strokes
            for point in ((segment.x0, segment.y0), (segment.x1, segment.y1))
            if abs(math.hypot(point[0] - cx, point[1] - cy) - radius) <= BALLOON_RING_SEARCH_M
        }
    )
    while len(points) >= 12:
        fit = _fit_circle(points)
        if fit is None:
            return None
        fx, fy, fr = fit
        residuals = [abs(math.hypot(x - fx, y - fy) - fr) for x, y in points]
        worst = max(range(len(points)), key=residuals.__getitem__)
        if residuals[worst] > BALLOON_RING_FIT_TOL_M:
            del points[worst]
            continue
        if len({(x >= fx, y >= fy) for x, y in points}) < 4:
            return None
        return fit
    return None


def _move_ring(
    segments: Sequence[Segment], com: tuple[float, float, float], printed: tuple[float, float, float]
) -> list[Segment]:
    """``segments`` with the balloon's own body moved onto the ``printed`` ring.

    The body is every plain ``line`` segment lying within the COM circle: the
    circumference and, for a split-circle balloon, its rim-to-rim separator.
    Each is mapped by the similarity that takes the COM circle onto the
    printed one, so the balloon as an obstacle reads where it printed. A
    leader, shoulder or arrowhead keeps its (exact) registered geometry, even
    when a short leader puts an arrowhead's base inside the circle.
    """
    if printed == com:
        return list(segments)
    cx, cy, radius = com
    px, py, pr = printed
    scale = pr / radius

    def inside(x: float, y: float) -> bool:
        return math.hypot(x - cx, y - cy) <= radius + 1e-7

    def moved(x: float, y: float) -> tuple[float, float]:
        return (px + (x - cx) * scale, py + (y - cy) * scale)

    out = []
    for segment in segments:
        if segment.role != "line" or not (inside(segment.x0, segment.y0) and inside(segment.x1, segment.y1)):
            out.append(segment)
            continue
        out.append(Segment(*moved(segment.x0, segment.y0), *moved(segment.x1, segment.y1), segment.role))
    return out


def _arrowhead_barbs(tip: tuple[float, float], ends: Sequence[tuple[float, float]]) -> set[tuple[float, float]]:
    """Of the strokes from ``tip`` (given by their other ``ends``), the two
    printing its arrowhead: of the pairs of one length
    (``BALLOON_BARB_PAIR_M``), no longer than ``BALLOON_BARB_MAX_M``, either
    side of a third stroke from the tip (the leader) and within
    ``BALLOON_BARB_ANGLE_RAD`` of it, the one nearest GetArrowHeadAtIndex2's
    barb (``BALLOON_BARB_LENGTH_M`` at ``BALLOON_BARB_HALF_ANGLE_RAD``).
    Never more than one pair: any other is leader strokes."""

    def turn(end: tuple[float, float], other: tuple[float, float]) -> float:
        u = (end[0] - tip[0], end[1] - tip[1])
        v = (other[0] - tip[0], other[1] - tip[1])
        return math.atan2(u[0] * v[1] - u[1] * v[0], u[0] * v[0] + u[1] * v[1])

    def mismatch(end: tuple[float, float], half: float) -> float:
        return (
            abs(math.dist(end, tip) - BALLOON_BARB_LENGTH_M) / BALLOON_BARB_LENGTH_M
            + abs(half - BALLOON_BARB_HALF_ANGLE_RAD) / BALLOON_BARB_ANGLE_RAD
        )

    pairs = []
    for index, a in enumerate(ends):
        for b in ends[index + 1 :]:
            la, lb = math.dist(a, tip), math.dist(b, tip)
            if max(la, lb) > BALLOON_BARB_MAX_M or abs(la - lb) > BALLOON_BARB_PAIR_M:
                continue
            for c in ends:
                if c in (a, b):
                    continue
                for left, right in ((a, b), (b, a)):
                    ta, tb = turn(c, left), turn(right, c)
                    if 0.0 < ta <= BALLOON_BARB_ANGLE_RAD and 0.0 < tb <= BALLOON_BARB_ANGLE_RAD:
                        pairs.append((mismatch(left, ta) + mismatch(right, tb), a, b))
    if not pairs:
        return set()
    _, a, b = min(pairs)
    return {a, b}


def _printed_leader_starts(
    segments: Sequence[Segment],
    annotation: Mapping[str, Any],
    strokes: Sequence[Segment],
    ring: tuple[float, float, float],
) -> tuple[list[Segment], list[LeaderInkAmbiguity]]:
    """``segments`` with each balloon leader starting where the PDF printed it.

    ``ring`` is the balloon's printed ring (``printed_circle``), else its COM
    circle. A registered leader's first segment keeps its far end; its start
    becomes the other end of the one printed stroke that shares that far end
    (within :data:`BALLOON_LEADER_TIP_M`), is not an arrowhead stroke
    (``_arrowhead_barbs``) and ends on or inside ``ring`` (within
    :data:`BALLOON_LEADER_RING_M`), so a leader printed from inside its ring
    reads there. No such stroke leaves the COM start. Several distinct ones
    leave it too, and come back as a :class:`LeaderInkAmbiguity` each.
    """
    cx, cy, radius = ring
    starts = {span[0] for span in _leader_spans(annotation)}
    out = []
    ambiguities = []
    for segment in segments:
        if segment.role != "leader" or (segment.x0, segment.y0) not in starts:
            out.append(segment)
            continue
        far = (segment.x1, segment.y1)
        ends = sorted(
            {
                near
                for stroke in strokes
                for near, other in (
                    ((stroke.x0, stroke.y0), (stroke.x1, stroke.y1)),
                    ((stroke.x1, stroke.y1), (stroke.x0, stroke.y0)),
                )
                if math.dist(other, far) <= BALLOON_LEADER_TIP_M
            }
        )
        barbs = _arrowhead_barbs(far, ends)
        printed = [
            near
            for near in ends
            if near not in barbs and math.hypot(near[0] - cx, near[1] - cy) <= radius + BALLOON_LEADER_RING_M
        ]
        if len(printed) == 1:
            [near] = printed
            segment = Segment(near[0], near[1], segment.x1, segment.y1, segment.role)
        elif printed:
            ambiguities.append(LeaderInkAmbiguity(tip=far, starts=tuple(printed)))
        out.append(segment)
    return out, ambiguities


def ink_edges(dump: Mapping[str, Any], *, sections: Sequence[AnnotationGeometry] = ()) -> list[Segment]:
    """Solid model edges, attributing only ambiguous heavy ink to sections."""
    if not sections:
        return [
            Segment(*_floats(raw)[:4], "geometry")
            for raw in (dump.get("ink") or {}).get("strokes", ())
            if not raw[5] and any(low <= float(raw[4]) <= high for low, high in MODEL_EDGE_WIDTH_BANDS_M)
        ]
    legacy: list[Segment] = []
    heavy: list[Segment] = []
    legacy_band, heavy_band = MODEL_EDGE_WIDTH_BANDS_M
    for raw in (dump.get("ink") or {}).get("strokes", ()):
        if raw[5]:
            continue
        width = float(raw[4])
        if legacy_band[0] <= width <= legacy_band[1]:
            legacy.append(Segment(*_floats(raw)[:4], "geometry"))
        elif heavy_band[0] <= width <= heavy_band[1]:
            heavy.append(Segment(*_floats(raw)[:4], "geometry"))
    return legacy + _unclaimed_model_edges(heavy, sections)


def ink_dashed_strokes(dump: Mapping[str, Any]) -> list[Segment]:
    """Dashed candidate hidden edges (current 0.13 mm, retained 0.18 mm),
    among centre marks, cosmetic threads and other annotations' dashes,
    which ``_unclaimed_model_edges`` separates."""
    return [
        Segment(*_floats(raw)[:4], "hidden")
        for raw in (dump.get("ink") or {}).get("strokes", ())
        if float(raw[4]) <= HIDDEN_EDGE_MAX_WIDTH_M and raw[5]
    ]


def ink_normal_edges(dump: Mapping[str, Any]) -> list[Segment]:
    """Solid black Normal-weight (0.18 mm) candidate model edges for views
    without Thick/legacy edges (#1124); ``_unclaimed_model_edges`` strips
    annotation ink before view attribution."""
    low, high = NORMAL_EDGE_WIDTH_BAND_M
    return [
        Segment(*_floats(raw)[:4], "geometry")
        for raw in (dump.get("ink") or {}).get("strokes", ())
        if not raw[5] and low <= float(raw[4]) <= high
    ]


def ink_sketch_strokes(
    dump: Mapping[str, Any],
    *,
    region: DrawableRegion,
    keep_outs: Sequence[tuple[str, Box]] = (),
    inset: float = SKETCH_BORDER_INSET_M,
) -> list[Segment]:
    """Solid mid-grey ``(128, 128, 128)`` model-sketch strokes strictly inside
    ``region`` (inset by ``inset``) and outside ``keep_outs`` unioned with the
    sheet layout's measured title-block box (e.g. zero-body supplier diagram
    views whose sketches print grey while the border/title block sit outside
    the drawable region)."""
    excluded = [box for _name, box in keep_outs]
    layout_spec = _TITLE_BLOCK_LAYOUTS.get(str(dump.get("layout") or ""))
    if layout_spec is not None:
        excluded.append(layout_spec["box"])
    out: list[Segment] = []
    for raw in (dump.get("ink") or {}).get("sketch_strokes", ()):
        if raw[5]:
            continue
        segment = Segment(*_floats(raw)[:4], "geometry")
        if segment.length <= 0.0:
            continue
        mx, my = (segment.x0 + segment.x1) / 2.0, (segment.y0 + segment.y1) / 2.0
        if not (
            region.xmin + inset < mx < region.xmax - inset
            and region.ymin + inset < my < region.ymax - inset
        ):
            continue
        if any(
            box.xmin - inset <= mx <= box.xmax + inset
            and box.ymin - inset <= my <= box.ymax + inset
            for box in excluded
        ):
            continue
        out.append(segment)
    return out


def _unclaimed_model_edges(
    strokes: Sequence[Segment],
    annotations: Sequence[AnnotationGeometry],
    tol: float = EDGE_ON_ANNOTATION_M,
    *,
    require_parallel: bool = True,
) -> list[Segment]:
    """Strokes not claimed by the supplied native annotations.

    Solid callers supply only heavy section annotations and require nearly
    parallel directions as well as endpoint proximity. Proximity alone swallows
    short flattened arc pieces crossed by an annotation at arbitrary angles.
    Dashed callers retain the existing endpoint-only attribution policy.
    """
    own = [
        segment
        for annotation in annotations
        if annotation.kind != "geometry"
        for segment in annotation.segments
    ]
    grid = SegmentGrid(list(enumerate(own)))

    def aligned(stroke: Segment, segment: Segment) -> bool:
        scale = stroke.length * segment.length
        return scale > 0.0 and abs(
            (stroke.x1 - stroke.x0) * (segment.y1 - segment.y0)
            - (stroke.y1 - stroke.y0) * (segment.x1 - segment.x0)
        ) <= SECTION_INK_PARALLEL_SIN_MAX * scale

    def on_annotation(stroke: Segment) -> bool:
        reach = Box(
            min(stroke.x0, stroke.x1) - tol,
            min(stroke.y0, stroke.y1) - tol,
            max(stroke.x0, stroke.x1) + tol,
            max(stroke.y0, stroke.y1) + tol,
        )
        return any(
            (not require_parallel or aligned(stroke, segment))
            and point_segment_distance((stroke.x0, stroke.y0), segment) <= tol
            and point_segment_distance((stroke.x1, stroke.y1), segment) <= tol
            for _index, segment in grid.near(reach)
        )

    return [stroke for stroke in strokes if not on_annotation(stroke)]


def _anchor(box: Box, reference: int) -> tuple[float, float]:
    fx, fy = _TEXT_ANCHORS.get(reference, (0.0, 0.0))
    return box.xmin + fx * box.width, box.ymin + fy * box.height


def match_ink_indices(
    items: Sequence[tuple[Any, TextItem]],
    spans: Sequence[InkSpan],
    *,
    taken: Iterable[int] = (),
) -> dict[Any, tuple[int, ...]]:
    """Match each keyed COM text item one-to-one to its printed PDF text span(s).

    Candidates match ink strings within ``INK_MATCH_WINDOW_M + height`` of the
    item's reference point (``GetTextRefPositionAtIndex``). Solves globally via
    ``_assign_all`` to maximize matched count then minimize total distance,
    handling runs split across inline symbols (which print as paths) jointly
    with whole runs so plain runs cannot steal pieces needed by split runs.
    """
    used = set(taken)
    by_key = _spans_by_key(spans)
    options = {key: ink_options(item, spans, by_key, used) for key, item in items}
    return _assign_all({key: found for key, found in options.items() if found})


def _spans_by_key(spans: Sequence[InkSpan]) -> dict[str, list[int]]:
    by_key: dict[str, list[int]] = {}
    for index, span in enumerate(spans):
        by_key.setdefault(span.key, []).append(index)
    return by_key


def ink_options(
    item: TextItem,
    spans: Sequence[InkSpan],
    by_key: Mapping[str, Sequence[int]],
    used: Iterable[int] = (),
) -> list[tuple[tuple[int, ...], float]]:
    """Every way ``item`` can have printed, as ``(span indices, cost)`` for
    ``_assign_all``: a whole span of its ink string within the match window of
    its reference point, or its pieces either side of an inline symbol."""
    used = set(used)
    wanted = ink_key(item.text)
    if not wanted:
        return []
    window = INK_MATCH_WINDOW_M + item.height
    options: list[tuple[tuple[int, ...], float]] = []
    for index in by_key.get(wanted, ()):
        if index in used:
            continue
        ax, ay = _anchor(spans[index].box, item.reference)
        dx, dy = abs(ax - item.x), abs(ay - item.y)
        if dx < window and dy < window:
            options.append(((index,), dx + dy))
    options.extend(_split_chains(item, spans, by_key, used))
    return options


def _split_chains(
    item: TextItem,
    spans: Sequence[InkSpan],
    by_key: Mapping[str, Sequence[int]],
    used: set[int],
) -> list[tuple[tuple[int, ...], float]]:
    """Every way a run split by an inline symbol can print: one free span per
    piece, in reading order along its baseline, each starting where the last
    one ended. Cost: the first piece's offset from the run's start, plus each
    gap and each baseline offset. Measured in the run's own frame
    (``_baseline_extent``), so a rotated run reads its pieces up the page."""
    parts = [ink_key(part) for part in _TOKEN.split(item.text) if ink_key(part)]
    if len(parts) < 2:
        return []
    window = INK_MATCH_WINDOW_M + item.height
    right = (glyph_count(item.text) + 1) * item.height
    chains: list[tuple[tuple[int, ...], float]] = []

    def extend(chain: tuple[int, ...], left: float, anchor: float, cost: float) -> None:
        if len(chain) == len(parts):
            chains.append((chain, cost))
            return
        for index in by_key.get(parts[len(chain)], ()):
            if index in used or index in chain:
                continue
            start, end, low, _high = _baseline_extent(item, spans[index].box)
            if not left <= start <= right or abs(low) >= window:
                continue
            step = abs(start - anchor) + abs(low)
            extend((*chain, index), end - INK_MATCH_WINDOW_M, end, cost + step)

    extend((), -window, 0.0, 0.0)
    return chains


def _baseline_extent(item: TextItem, box: Box) -> tuple[float, float, float, float]:
    """``box`` in the run's frame, from its start: ``(start, end)`` along the
    baseline and ``(low, high)`` across it. At angle 0 this is the box less
    the run's position."""
    cos_a, sin_a = math.cos(item.angle), math.sin(item.angle)
    corners = [(x - item.x, y - item.y) for x in (box.xmin, box.xmax) for y in (box.ymin, box.ymax)]
    along = [x * cos_a + y * sin_a for x, y in corners]
    across = [y * cos_a - x * sin_a for x, y in corners]
    return min(along), max(along), min(across), max(across)


def _from_baseline(item: TextItem, start: float, end: float, low: float, high: float) -> Box:
    """The page box around a rectangle given in the run's frame."""
    cos_a, sin_a = math.cos(item.angle), math.sin(item.angle)
    return Box.from_points(
        [
            (item.x + u * cos_a - v * sin_a, item.y + u * sin_a + v * cos_a)
            for u in (start, end)
            for v in (low, high)
        ]
    )


def _assign_all(
    options: Mapping[Any, Sequence[tuple[tuple[int, ...], float]]],
) -> dict[Any, tuple[int, ...]]:
    """The most items matched with no span shared, then the least total cost,
    over every item's options: a whole match is one span, a split run's is a
    set of spans (``_split_chains``). Items compete only within a group that
    shares candidate spans. A group with no split option is bipartite
    (``_assign``); one with split options is searched exactly over its split
    choices, the rest of it assigned bipartitely for each (``_pack_group``).
    """
    keys = list(options)
    parent = {key: key for key in keys}

    def find(key: Any) -> Any:
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    owner: dict[int, Any] = {}
    for key in keys:
        for indices, _cost in options[key]:
            for index in indices:
                if index not in owner:
                    owner[index] = key
                    continue
                parent[find(key)] = find(owner[index])
    groups: dict[Any, list[Any]] = {}
    for key in keys:
        groups.setdefault(find(key), []).append(key)
    matched: dict[Any, tuple[int, ...]] = {}
    for group in groups.values():
        matched.update(_pack_group(group, options))
    return matched


def _pack_group(
    group: Sequence[Any],
    options: Mapping[Any, Sequence[tuple[tuple[int, ...], float]]],
) -> dict[Any, tuple[int, ...]]:
    """One group's best assignment: each split-capable item takes one of its
    split options or none, exhaustively, and every other item then takes a
    whole match from what is left, bipartitely."""
    split_keys = [key for key in group if any(len(indices) > 1 for indices, _ in options[key])]
    # A split item left without a split option still competes in ``whole``
    # when it has a one-span option, so the bound keeps counting it (Codex).
    whole_capable = {key for key in split_keys if any(len(indices) == 1 for indices, _ in options[key])}
    others = len(group) - len(split_keys)

    def whole(taken: frozenset[int], skip: Mapping[Any, Any]) -> tuple[list[tuple[Any, int]], float]:
        costs = {
            (key, indices[0]): cost
            for key in group
            if key not in skip
            for indices, cost in options[key]
            if len(indices) == 1 and indices[0] not in taken
        }
        pairs = _assign(costs) if costs else []
        return pairs, sum(costs[pair] for pair in pairs)

    best: dict[str, Any] = {"count": -1, "cost": 0.0, "pick": {}}
    pick: dict[Any, tuple[int, ...]] = {}

    def search(position: int, taken: frozenset[int], cost: float, skipped: int) -> None:
        # Most items this branch can still match: those picked, the split
        # items not yet decided, the whole-only items, and each skipped split
        # item that can still match whole.
        if len(pick) + len(split_keys) - position + others + skipped < best["count"]:
            return
        if position == len(split_keys):
            pairs, whole_cost = whole(taken, pick)
            count, total = len(pick) + len(pairs), cost + whole_cost
            if count > best["count"] or (count == best["count"] and total < best["cost"]):
                best.update(count=count, cost=total, pick={**pick, **{key: (index,) for key, index in pairs}})
            return
        key = split_keys[position]
        for indices, step in sorted(options[key], key=lambda option: option[1]):
            if len(indices) < 2 or not taken.isdisjoint(indices):
                continue
            pick[key] = indices
            search(position + 1, taken | frozenset(indices), cost + step, skipped)
            del pick[key]
        search(position + 1, taken, cost, skipped + (key in whole_capable))

    search(0, frozenset(), 0.0, 0)
    return best["pick"]


def _assign(costs: Mapping[tuple[Any, int], float]) -> list[tuple[Any, int]]:
    """The most (row, column) pairs of ``costs`` sharing no row or column, at
    the least total cost among those: the Hungarian method on a square
    matrix where a missing pair costs more than any complete assignment."""
    rows = sorted({row for row, _ in costs}, key=repr)
    cols = sorted({col for _, col in costs})
    size = max(len(rows), len(cols))
    forbidden = 1.0 + sum(costs.values())
    grid = [
        [costs.get((rows[i], cols[j]), forbidden) if i < len(rows) and j < len(cols) else forbidden
         for j in range(size)]
        for i in range(size)
    ]
    # e-maxx formulation, 1-based: u/v potentials, owner[j] = row on column j.
    u, v, owner, way = [0.0] * (size + 1), [0.0] * (size + 1), [0] * (size + 1), [0] * (size + 1)
    for i in range(1, size + 1):
        owner[0], j0 = i, 0
        low, done = [math.inf] * (size + 1), [False] * (size + 1)
        while owner[j0]:
            done[j0] = True
            i0, delta, j1 = owner[j0], math.inf, 0
            for j in range(1, size + 1):
                if done[j]:
                    continue
                reduced = grid[i0 - 1][j - 1] - u[i0] - v[j]
                if reduced < low[j]:
                    low[j], way[j] = reduced, j0
                if low[j] < delta:
                    delta, j1 = low[j], j
            for j in range(size + 1):
                if done[j]:
                    u[owner[j]] += delta
                    v[j] -= delta
                else:
                    low[j] -= delta
            j0 = j1
        while j0:
            j1 = way[j0]
            owner[j0] = owner[j1]
            j0 = j1
    return [
        (rows[owner[j] - 1], cols[j - 1])
        for j in range(1, size + 1)
        if owner[j] - 1 < len(rows) and j - 1 < len(cols) and (rows[owner[j] - 1], cols[j - 1]) in costs
    ]


def _union(boxes: Iterable[Box]) -> Box:
    boxes = list(boxes)
    box = boxes[0]
    for other in boxes[1:]:
        box = box.union(other)
    return box


def match_ink(
    items: Sequence[tuple[Any, TextItem]], spans: Sequence[InkSpan]
) -> dict[Any, Box]:
    """``match_ink_indices`` as glyph boxes: one box per matched item.

    Standalone solver for unit tests; full sheets use ``assign_sheet_text`` so
    section and detail labels compete for the same spans.
    """
    return {key: span_box(spans, indices) for key, indices in match_ink_indices(items, spans).items()}


def span_box(spans: Sequence[InkSpan], indices: Iterable[int]) -> Box:
    """The printed box of the spans one text item matched."""
    return _union(spans[index].box for index in indices)


def assign_sheet_text(
    dump: Mapping[str, Any], annotations: Sequence[Mapping[str, Any]], spans: Sequence[InkSpan]
) -> dict[Any, tuple[int, ...]]:
    """Compute the sheet's joint text-to-ink assignment as span indices per key.

    Annotation runs, section-line labels, and detail-circle labels compete in
    one assignment so none steals a span needed by another (Codex #902). Shared
    by ``sheet_model`` and layout calibration.
    """
    if not spans:
        return {}
    by_key = _spans_by_key(spans)
    options: dict[Any, list[tuple[tuple[int, ...], float]]] = {
        (id(annotation), index): ink_options(item, spans, by_key)
        for annotation in annotations
        for index, item in enumerate(text_items(annotation.get("display") or {}))
    }
    for v, view in enumerate(dump.get("views", ())):
        if not _view_visible(view):
            continue
        for s, section in enumerate(view.get("sections", ())):
            for t, item in enumerate(_section_label_items(section)):
                options[("section", v, s, t)] = ink_options(item, spans, by_key)
        for number, (*_arc, text_pt, (height, _)) in enumerate(_detail_circles(view.get("detail_circles_info") or ())):
            if _labelled(text_pt, height, _sheet_box(dump)):
                options[("detail", v, number)] = _detail_label_options(text_pt, height, spans)
    return _assign_all({key: found for key, found in options.items() if found})


def glyph_count(text: str) -> int:
    """Rendered glyphs in a display-data string: each ``<TOKEN>`` is one glyph."""
    return len(_TOKEN.sub("#", text))


@dataclass(frozen=True)
class TextItem:
    """One ``IDisplayData`` text run: string, lower-left corner, cap height."""

    text: str
    x: float
    y: float
    height: float
    angle: float = 0.0
    reference: int = -1


def text_items(display: Mapping[str, Any]) -> list[TextItem]:
    items = []
    for raw in display.get("texts", ()):
        text = str(raw.get("t", ""))
        position = _floats(raw.get("pos"))
        height = float(raw.get("h") or 0.0)
        if not text.strip() or height <= 0.0 or len(position) < 2:
            continue
        items.append(
            TextItem(
                text=text,
                x=position[0],
                y=position[1],
                height=height,
                angle=float(raw.get("ang") or 0.0),
                reference=int(raw.get("ref", -1)),
            )
        )
    return items


def group_rows(items: Sequence[TextItem]) -> list[list[TextItem]]:
    """Items on one printed row, top row first, each row left to right."""
    rows: list[list[TextItem]] = []
    for item in sorted(items, key=lambda it: (-it.y, it.x)):
        if rows and abs(rows[-1][0].y - item.y) < ROW_Y_FRACTION * item.height:
            rows[-1].append(item)
            continue
        rows.append([item])
    return [sorted(row, key=lambda it: it.x) for row in rows]


def exact_advances(items: Sequence[TextItem]) -> list[float]:
    """Glyph advance / height ratios measured from consecutive items in a row.

    An item's width is exact when another item follows it on the same
    horizontal row. Token-bearing items are skipped: a symbol glyph's advance
    is not the font's letter advance.
    """
    ratios = []
    for row in group_rows(items):
        for item, following in zip(row, row[1:]):
            if item.angle or _TOKEN.search(item.text):
                continue
            count = glyph_count(item.text)
            width = following.x - item.x
            if count and width > 0.0:
                ratios.append(width / (count * item.height))
    return ratios


def calibrate_sheet_advance(
    annotations: Iterable[Mapping[str, Any]], default: float = DEFAULT_ADVANCE_RATIO
) -> float:
    """One sheet's glyph advance ratio, from every exact item width on it."""
    ratios: list[float] = []
    for annotation in annotations:
        ratios.extend(exact_advances(text_items(annotation.get("display") or {})))
    if not ratios:
        return default
    ratio = median(ratios)
    return ratio if 0.35 <= ratio <= 1.2 else default


def _rotated_hull(item: TextItem, width: float) -> Box:
    cos_a, sin_a = math.cos(item.angle), math.sin(item.angle)
    corners = [(0.0, 0.0), (width, 0.0), (0.0, item.height), (width, item.height)]
    return Box.from_points(
        [(item.x + x * cos_a - y * sin_a, item.y + x * sin_a + y * cos_a) for x, y in corners]
    )


def _with_symbols(item: TextItem, box: Box, advance: float) -> Box:
    """A matched run's glyph box plus the symbols it prints as paths.

    ``"<MOD-DIAM>12.00"`` prints its text as a PDF text object and its "Ø" as
    a path the text object does not cover: a leading symbol reaches back to
    the run's COM start, a trailing one one glyph advance per token past it.
    Both reach along the run's baseline, so a rotated run grows up the page.
    """
    text = item.text.strip()
    lead = re.match(r"(?:<[^<>]+>\s*)*", text).group(0)
    trail = re.search(r"(?:\s*<[^<>]+>)*$", text[len(lead):]).group(0)
    start, end, low, high = _baseline_extent(item, box)
    if lead and item.reference in (-1, 0, 1):
        start = min(start, 0.0)
    end += len(_TOKEN.findall(trail)) * advance * item.height
    return box.union(_from_baseline(item, start, end, low, high))


def ink_row_boxes(
    items: Sequence[TextItem], ink: Mapping[int, Box], *, advance: float
) -> list[tuple[str, Box]]:
    """``(row text, box)`` per printed row, from the items' PDF glyph boxes.

    An item with no PDF text object (a symbol token, drawn as a path) is boxed
    from its COM position (up to the next item on its row, else one advance),
    shifted by the offset its row's printed items show against their COM
    positions, so it lands where the glyphs did.
    """
    boxes: list[tuple[str, Box]] = []
    index_of = {id(item): index for index, item in enumerate(items)}
    for row in group_rows(items):
        text = "".join(item.text for item in row).strip()
        printed = [(item, ink[index_of[id(item)]]) for item in row if index_of[id(item)] in ink]
        shift = (
            median(box.ymin - item.y for item, box in printed),
            median(box.height for _item, box in printed),
        ) if printed else (0.0, 0.0)
        parts = [_with_symbols(item, box, advance) for item, box in printed]
        for position, item in enumerate(row):
            if index_of[id(item)] in ink:
                continue
            nxt = row[position + 1].x if position + 1 < len(row) else item.x + advance * item.height * glyph_count(item.text.strip())
            height = shift[1] or item.height
            parts.append(Box(item.x, item.y + shift[0], max(nxt, item.x), item.y + shift[0] + height))
        box = parts[0]
        for part in parts[1:]:
            box = box.union(part)
        boxes.append((text, box))
    return boxes


def _text_runs(display: Mapping[str, Any]) -> list[tuple[TextItem, float]]:
    """Each drawn text run with the width SolidWorks reports for it (``w``,
    ``GetTextInBoxWidthAtIndex``), 0.0 where it reported none."""
    runs = []
    for raw in display.get("texts", ()):
        for item in text_items({"texts": [raw]}):
            runs.append((item, max(float(raw.get("w") or 0.0), 0.0)))
    return runs


def estimated_text_runs(display: Mapping[str, Any]) -> int:
    """How many of ``display_box``'s text runs had no reported width."""
    return sum(1 for _item, width in _text_runs(display) if not width)


def display_box(display: Mapping[str, Any], *, advance: float = DEFAULT_ADVANCE_RATIO) -> Box | None:
    """Return one sheet-space bounding box for all primitives and text in ``display``.

    Uses SolidWorks-reported text width ``w`` when present, falling back to
    ``advance`` per glyph (counted by ``estimated_text_runs``). Returns ``None``
    if ``display`` draws nothing.
    """
    boxes = [
        Box(min(s.x0, s.x1), min(s.y0, s.y1), max(s.x0, s.x1), max(s.y0, s.y1))
        for s in _display_segments(display)
    ]
    for item, width in _text_runs(display):
        width = width or advance * item.height * glyph_count(item.text.rstrip())
        boxes.append(_rotated_hull(item, width))
    return _union(boxes) if boxes else None


def row_boxes(
    items: Sequence[TextItem],
    *,
    advance: float,
    shoulders: Sequence[Segment] = (),
) -> list[tuple[str, Box]]:
    """``(row text, box)`` for each printed row of one annotation.

    Width: exact for every item but a row's last; the last uses ``advance``
    (trailing blanks carry no ink). With a SHOULDER under the block, supports'
    calibrated rule applies instead: rows are centred on the shoulder, which
    spans the widest row, so a row spans ``left .. 2*centre - left``.
    """
    boxes: list[tuple[str, Box]] = []
    shoulder_span = None
    if shoulders:
        xs = [x for s in shoulders for x in (s.x0, s.x1)]
        shoulder_span = (min(xs), max(xs))
    for row in group_rows(items):
        text = "".join(item.text for item in row).strip()
        rotated = [item for item in row if abs(item.angle) > 1e-6]
        if rotated:
            for item in rotated:
                width = advance * item.height * glyph_count(item.text.rstrip())
                boxes.append((item.text.strip(), _rotated_hull(item, width)))
            row = [item for item in row if item not in rotated]
            if not row:
                continue
        last = row[-1]
        right = last.x + advance * last.height * glyph_count(last.text.rstrip())
        first = row[0]
        # A run's position is where its first CHARACTER starts; leading blanks
        # (" 20.8 ") carry no ink.
        blanks = len(first.text) - len(first.text.lstrip())
        left = first.x + advance * first.height * blanks
        if shoulder_span is not None:
            centre = (shoulder_span[0] + shoulder_span[1]) / 2.0
            right = max(right, 2.0 * centre - left) if left < centre else right
        bottom = min(item.y for item in row)
        top = max(item.y + item.height for item in row)
        boxes.append((text, Box(left, bottom, max(right, left), top)))
    return boxes


# --------------------------------------------------------------------------
# dump -> AnnotationGeometry
# --------------------------------------------------------------------------


def _display_segments(display: Mapping[str, Any], *, arc_role: str = "line") -> list[Segment]:
    segments: list[Segment] = []
    for raw in display.get("lines", ()):
        segment = line_segment(raw)
        if segment is not None:
            segments.append(segment)
    for raw in display.get("arcs", ()):
        segments.extend(arc_segments(raw, role=arc_role))
    for raw in display.get("polylines", ()):
        segments.extend(polyline_segments(raw))
    for raw in display.get("polygons", ()):
        segments.extend(polygon_segments(raw))
    for raw in display.get("triangles", ()):
        segments.extend(triangle_segments(raw))
    for raw in display.get("arrows", ()):
        segments.extend(arrowhead_segments(raw))
    return segments


def _split_dimension_lines(segments: Sequence[Segment], arrows: Sequence[Any]) -> list[Segment]:
    """A dimension's straight lines as ``dim-line`` or ``ext-line``.

    The dimension line carries the arrowheads: a line parallel to an arrow's
    direction that runs through its tip is dimension line (including the run
    out to text parked beyond the arrows, and a diameter's leader-like line).
    Every other straight line of the dimension is an extension line. Arc
    pieces (angular dimensions) arrive already marked ``dim-line``. A
    dimension without arrowheads keeps plain ``line``.
    """
    tips = []
    for raw in arrows:
        values = _floats(raw)
        if len(values) < 8:
            continue
        length = math.hypot(values[3], values[4])
        if length:
            tips.append(((values[0], values[1]), (values[3] / length, values[4] / length)))
    if not tips:
        return list(segments)
    out = []
    for segment in segments:
        if segment.role != "line" or not segment.length:
            out.append(segment)
            continue
        ux, uy = (segment.x1 - segment.x0) / segment.length, (segment.y1 - segment.y0) / segment.length
        along = any(
            abs(ux * dy - uy * dx) < 0.02
            and abs((tip[0] - segment.x0) * uy - (tip[1] - segment.y0) * ux) < COLLINEAR_TOL_M
            for tip, (dx, dy) in tips
        )
        out.append(replace(segment, role="dim-line" if along else "ext-line"))
    return out


def _arrow_tails(segments: Sequence[Segment], arrows: Sequence[Any]) -> list[Segment]:
    """Each outside arrow's tail, as ``arrow-tail`` segments from its tip.

    An outside arrow's dimension line leaves its tip one way (``-dir``, toward
    the other extension line) and its tail the other (``dir``, on past the
    arrowhead's base). An inside arrow has no tail: the only line from its
    tip runs ``dir``, as dimension line. A run ``dir`` that ends on another
    arrow's tip is dimension line, not tail.
    """
    tips = []
    for raw in arrows:
        values = _floats(raw)
        if len(values) < 8:
            continue
        length = math.hypot(values[3], values[4])
        if length:
            tips.append(((values[0], values[1]), (values[3] / length, values[4] / length)))

    def at_tip(x: float, y: float) -> bool:
        return any(math.hypot(x - tx, y - ty) <= COLLINEAR_TOL_M for (tx, ty), _u in tips)

    tails = []
    for (tx, ty), (ux, uy) in tips:
        leaving = []
        for segment in segments:
            if segment.role != "dim-line" or not segment.length:
                continue
            ends = ((segment.x0, segment.y0), (segment.x1, segment.y1))
            for (sx, sy), (fx, fy) in (ends, ends[::-1]):
                if math.hypot(sx - tx, sy - ty) <= COLLINEAR_TOL_M:
                    dot = ((fx - sx) * ux + (fy - sy) * uy) / segment.length
                    leaving.append((dot, segment.length, (fx, fy)))
        if not any(dot < -0.98 for dot, _length, _far in leaving):
            continue
        for dot, length, far in leaving:
            if dot <= 0.98 or at_tip(*far):
                continue
            run = min(length, ARROW_TAIL_M)
            tails.append(Segment(tx, ty, tx + ux * run, ty + uy * run, "arrow-tail"))
    return tails


def _dimension_shoulders(segments: Sequence[Segment], items: Sequence[TextItem]) -> list[Segment]:
    """A dimension's text shoulder as ``shoulder``, not ``ext-line``.

    A diameter or radius dimension with its text parked off the feature
    draws a horizontal run on the baseline of its lowest text row, on from
    the free end of its dimension line, the way a callout does (knife-mount's
    Ø12.00 / THRU). It carries no arrow, so ``_split_dimension_lines`` calls
    it extension line. An extension line that merely passes the text's
    baseline (pinion-bracket's 7.000 witness at y 136) does not start where
    a dimension line ends, and stays ``ext-line``.
    """
    if not items:
        return list(segments)
    baseline = min(item.y for item in items)
    left = min(item.x for item in items)
    right = max(item.x + item.height for item in items)
    ends = [
        point
        for segment in segments
        if segment.role == "dim-line"
        for point in ((segment.x0, segment.y0), (segment.x1, segment.y1))
    ]

    def continues(segment: Segment) -> bool:
        return any(
            math.hypot(x - ex, y - ey) <= COLLINEAR_TOL_M
            for x, y in ((segment.x0, segment.y0), (segment.x1, segment.y1))
            for ex, ey in ends
        )

    return [
        replace(segment, role="shoulder")
        if segment.role == "ext-line"
        and _is_horizontal(segment)
        and abs(segment.y0 - baseline) < SHOULDER_Y_TOL_M
        and min(segment.x0, segment.x1) < right
        and max(segment.x0, segment.x1) > left
        and continues(segment)
        else segment
        for segment in segments
    ]


def _is_horizontal(segment: Segment) -> bool:
    return abs(segment.y1 - segment.y0) < 1e-7 and segment.length > 0.0


def _shoulders(segments: Sequence[Segment], items: Sequence[TextItem]) -> list[Segment]:
    """Horizontal lines on the baseline of an annotation's LOWEST text row."""
    if not items:
        return []
    baseline = min(item.y for item in items)
    return [
        segment
        for segment in segments
        if _is_horizontal(segment) and abs(segment.y0 - baseline) < SHOULDER_Y_TOL_M
    ]


def balloon_circle(display: Mapping[str, Any]) -> tuple[float, float, float] | None:
    """Centre and radius of the one full circle a balloon's display data draws."""
    circles = []
    for raw in display.get("arcs", ()):
        values = _floats(raw)
        if len(values) < 17:
            continue
        if math.hypot(values[4] - values[7], values[5] - values[8]) > 1e-9:
            continue
        radius = math.hypot(values[4] - values[10], values[5] - values[11])
        if radius > 0.0:
            circles.append((values[10], values[11], radius))
    return circles[0] if len(circles) == 1 else None


def _same_run(segment: Segment, leader: Segment, *, degrees: float = 2.0) -> bool:
    """A display-data run that is the registered ``leader``: it shares an end
    with it and runs the same way. The two can start apart: cone-swing-
    platform's C'BORE note draws its display run from 0.5 mm off the attach
    point the registered leader (and the printed PDF stroke) starts at."""
    if not segment.length or not leader.length:
        return False
    ends = ((segment.x0, segment.y0), (segment.x1, segment.y1))
    shared = [
        (end, other)
        for end in ends
        for other in ((leader.x0, leader.y0), (leader.x1, leader.y1))
        if math.hypot(end[0] - other[0], end[1] - other[1]) <= COLLINEAR_TOL_M
    ]
    if not shared:
        return False
    a = math.atan2(segment.y1 - segment.y0, segment.x1 - segment.x0)
    b = math.atan2(leader.y1 - leader.y0, leader.x1 - leader.x0)
    turn = abs((a - b + math.pi) % (2.0 * math.pi) - math.pi)
    if min(turn, math.pi - turn) > math.radians(degrees):
        return False
    # Meeting end to end is a continuation (a shoulder running on from the
    # landing), not a copy: the two must overlap along the leader.
    ux, uy = (leader.x1 - leader.x0) / leader.length, (leader.y1 - leader.y0) / leader.length
    along = sorted((x - leader.x0) * ux + (y - leader.y0) * uy for x, y in ends)
    return min(along[1], leader.length) - max(along[0], 0.0) > COLLINEAR_TOL_M


def _registered_leaders(annotation: Mapping[str, Any]) -> list[Segment]:
    segments = []
    for raw in annotation.get("leaders", ()):
        values = _floats(raw)
        points = [(values[i], values[i + 1]) for i in range(0, len(values) - 2, 3)]
        segments.extend(
            Segment(a[0], a[1], b[0], b[1], "leader")
            for a, b in zip(points, points[1:])
        )
    return segments


def _leader_spans(annotation: Mapping[str, Any]) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Each registered leader's ``(attachment, landing)``: its first and last
    points. COM lists a leader's points from its attachment out
    (layoutcal2-a DetailItem349)."""
    spans = []
    for raw in annotation.get("leaders", ()):
        values = _floats(raw)
        if len(values) >= 3:
            spans.append(((values[0], values[1]), (values[-3], values[-2])))
    return spans


def _leader_ends(annotation: Mapping[str, Any]) -> list[tuple[float, float]]:
    """The last point of each registered leader: where it lands."""
    return [end for _start, end in _leader_spans(annotation)]


def _arrowless_ends(
    ends: Sequence[tuple[float, float]], arrows: Sequence[tuple[tuple[float, float], float]]
) -> list[tuple[float, float]]:
    """The registered leader ``ends`` no arrowhead lands on. Arrow style is
    per leader (IAnnotation::SetArrowHeadStyleAtIndex, swNO_ARROWHEAD), so
    one annotation can mix arrowed and arrowless leaders; each arrowless one
    lands where its registered points end.

    One arrowhead ends one leader: each ``(tip, head length)`` of ``arrows``
    claims at most one end within its head's length, so an arrowless sibling
    ending near an arrow tip stays a leader of its own (Codex P2 on
    27173c6ee). The claims are the most arrows matched, then the least total
    distance: a nearest-first pass can take the one end a second arrow could
    reach (Codex P2 on 3b7ef9d3b: ends at 0 and 3 mm, heads at 1 and -2 mm).
    An annotation carries a handful of leaders, so the search is exact."""
    reach = [
        [(d, e) for e, end in enumerate(ends) if (d := math.hypot(end[0] - tip[0], end[1] - tip[1])) <= head]
        for tip, head in arrows
    ]

    @functools.cache
    def best(a: int, used: frozenset[int]) -> tuple[int, float, frozenset[int]]:
        """The most matches, then least distance, for arrows ``a`` onward."""
        if a == len(reach):
            return 0, 0.0, frozenset()
        choice = best(a + 1, used)
        for distance, e in reach[a]:
            if e in used:
                continue
            count, total, matched = best(a + 1, used | {e})
            if (count + 1, -(total + distance)) > (choice[0], -choice[1]):
                choice = (count + 1, total + distance, matched | {e})
        return choice

    _count, _total, claimed = best(0, frozenset())
    return [end for e, end in enumerate(ends) if e not in claimed]


def classify_segments(
    kind: str,
    annotation: Mapping[str, Any],
    segments: list[Segment],
    shoulders: Sequence[Segment],
) -> list[Segment]:
    """Assign each display-data segment its role: shoulder, leader, or line.

    Marks shoulder segments first; promotes remaining lines to ``leader`` for
    hole callouts and for non-dimension lines meeting an annotation's own
    arrowhead/triangle (catching datum-tag leaders that COM does not register,
    Codex P2 on #901). Registered leaders are merged separately without
    duplicating display runs.
    """
    shoulder_ids = {id(s) for s in shoulders}
    hole_callout = bool((annotation.get("dim") or {}).get("hole_callout"))
    arrows = [s for s in segments if s.role == "arrow"] if kind != "dim" else []

    def meets_arrow(segment: Segment) -> bool:
        return any(
            point_segment_distance(end, arrow) <= COLLINEAR_TOL_M
            for end in ((segment.x0, segment.y0), (segment.x1, segment.y1))
            for arrow in arrows
        )

    roles = []
    for segment in segments:
        if id(segment) in shoulder_ids:
            role = "shoulder"
        elif segment.role == "line" and (hole_callout or meets_arrow(segment)):
            role = "leader"
        else:
            role = segment.role
        roles.append(replace(segment, role=role))
    return roles


@dataclass(frozen=True)
class AuditAnnotation(AnnotationGeometry):
    """An annotation plus its cap text height.

    Multi-row notes and balloon circles have box heights larger than a single
    line of text, so text-height-scaled thresholds read ``text_height`` instead.
    """

    text_height: float = 0.0
    arrow_tails: tuple[Segment, ...] = ()
    # Each registered leader's (attachment, landing) (``_leader_spans``): the
    # landing of a leader that draws no arrowhead, and where a leader with no
    # text box to walk to starts.
    leader_spans: tuple[tuple[tuple[float, float], tuple[float, float]], ...] = ()


def _cap_height(item: TextItem, box: Box) -> float:
    """One printed run's cap height. A level (or upside-down) run's glyph box
    is its cap height tall; a rotated run's axis-aligned box spans the
    string's length instead, so it keeps the COM height (a vertical
    dimension's text)."""
    if abs(math.sin(item.angle)) < 1e-6:
        return box.height
    return item.height


def text_height(annotation: AnnotationGeometry) -> float:
    height = getattr(annotation, "text_height", 0.0)
    if height > 0.0:
        return height
    return min((box.height for box in annotation.text_boxes), default=0.0)


def annotation_geometry(
    annotation: Mapping[str, Any],
    *,
    owner: str,
    advance: float,
    ink: Mapping[int, Box] | None = None,
    strokes: Sequence[Segment] = (),
) -> AnnotationGeometry | None:
    """One dumped annotation as the audit sees it: text rows plus its own ink.

    ``ink`` maps an item's index in ``text_items(display)`` to its printed PDF
    glyph box (``match_ink``); a sheet dumped with its PDF always passes it.
    ``strokes`` is the page's annotation ink (``ink_annotation_strokes``); a
    balloon's circle snaps to the ring it traces (``printed_circle``).
    """
    kind = ANNOTATION_KINDS.get(int(annotation.get("type", 0)), "other")
    if int(annotation.get("visible", 1) or 1) in _HIDDEN_STATES:
        return None
    label = str(annotation.get("name") or kind)
    display = annotation.get("display") or {}
    items = text_items(display)
    hole_callout = bool((annotation.get("dim") or {}).get("hole_callout"))
    segments = _display_segments(display, arc_role="dim-line" if kind == "dim" and not hole_callout else "line")
    if kind == "dim" and hole_callout:
        kind = "hole-callout"
    if kind == "note" and (annotation.get("note") or {}).get("balloon"):
        # A BOM balloon is a note with a leader, but a circle, not a callout.
        kind = "balloon"
    # Plain dimension text sits on its dimension line; only callouts have a shoulder.
    shoulders = _shoulders(segments, items) if kind in ("hole-callout", "note") else []
    segments = classify_segments(kind, annotation, segments, shoulders)
    tails: list[Segment] = []
    if kind == "dim":
        segments = _split_dimension_lines(segments, display.get("arrows", ()))
        segments = _dimension_shoulders(segments, items)
        tails = _arrow_tails(segments, display.get("arrows", ()))
    registered = _registered_leaders(annotation)
    segments = [s for s in segments if not any(_same_run(s, leader) for leader in registered)]
    segments.extend(registered)

    note = annotation.get("note") or {}
    exact = False
    rows: list[tuple[str, Box]]
    ambiguities: list[LeaderInkAmbiguity] = []
    circle = balloon_circle(display) if note.get("balloon") else None
    if circle is not None and strokes:
        # A ring the page does not trace (a split or stacked balloon, a
        # partial print) leaves the COM circle, up to 0.57 mm off the print,
        # to judge the printed leader start by: never no judgement.
        ring = printed_circle(circle, strokes) or circle
        segments = _move_ring(segments, circle, ring)
        segments, ambiguities = _printed_leader_starts(segments, annotation, strokes, ring)
        circle = ring
    if circle is not None:
        # A BOM balloon's GetExtent includes its leader; its rendered
        # full-circle arc is the balloon (``rendered_balloon_circle``).
        cx, cy, radius = circle
        rows = [(str(note.get("text", "")), Box(cx - radius, cy - radius, cx + radius, cy + radius))]
        exact = True
    elif ink:
        rows = ink_row_boxes(items, ink, advance=advance)
        exact = True
    elif kind == "note" and len(_floats(note.get("extent"))) >= 6 and not annotation.get("leaders"):
        # A free note's GetExtent is exact; a leadered one's includes its
        # leader, so leadered notes keep the row model.
        e = _floats(note["extent"])
        rows = [(str(note.get("text", "")), Box(min(e[0], e[3]), min(e[1], e[4]), max(e[0], e[3]), max(e[1], e[4])))]
        exact = True
    else:
        rows = row_boxes(items, advance=advance, shoulders=shoulders)
    if kind == "datum-origin":
        # A datum origin prints one label at each end of each axis arrow: "0"
        # at the origin, "X"/"Y" at the tip. The X axis's two labels share a
        # baseline, so one row box spanned "0 .. X" across the arrow and the
        # axis read as a leader 12.5 mm through its own text (platen-guide
        # twice, rocker-arm-support, harmonic-base on af13c8ff8). Each label
        # is its own box.
        rows = [
            row
            for index, item in enumerate(items)
            for row in (
                ink_row_boxes([item], {0: ink[index]} if index in ink else {}, advance=advance)
                if ink
                else row_boxes([item], advance=advance)
            )
        ]
    if kind in _MARK_KINDS:
        rows = []
    if not rows and not segments:
        return None
    heights = [item.height for item in items]
    if ink:
        height = median(_cap_height(items[index], box) for index, box in ink.items())
    elif heights:
        height = max(heights)
    elif circle is not None:
        # No text items: a balloon circle is ~2.7 text heights across
        # (4.72 mm radius at 3.5 mm text, pen-assembly).
        height = 2.0 * circle[2] / 2.7
    elif exact and rows:
        # n rows of a free note span one text height plus n-1 row pitches.
        lines = max(1, len([t for t in str(note.get("text", "")).splitlines() if t.strip()]))
        height = rows[0][1].height / (1.0 + (lines - 1) * ROW_PITCH_HEIGHTS)
    else:
        height = 0.0
    position = _floats(annotation.get("pos"))
    # Tables are also dumped under ``tables`` as ``table <name>``; keep the same
    # label on grid lines so they do not read as foreign lines through table text.
    suffix = f" {rows[0][0]!r}" if rows and rows[0][0] and kind != "table" else ""
    return AuditAnnotation(
        label=f"{kind} {label}{suffix}",
        kind=kind,
        owner=owner,
        text_boxes=tuple(box for _text, box in rows),
        segments=tuple(segments),
        position=(position[0], position[1]) if len(position) >= 2 else None,
        exact=exact,
        circle=circle,
        leader_ink_ambiguities=tuple(ambiguities),
        text_height=height,
        arrow_tails=tuple(tails),
        leader_spans=tuple(_leader_spans(annotation)),
    )


def _section_label_items(section: Mapping[str, Any]) -> list[TextItem]:
    """A section line's labels as text items: its letter at each
    ``GetTextInfo`` upper-left origin, ``CharHeight`` tall."""
    label = str(section.get("label") or "")
    height = float(section.get("text_height") or 0.0)
    if not label or height <= 0.0:
        return []
    texts = _floats(section.get("texts"))
    return [TextItem(label, texts[i], texts[i + 1] - height, height) for i in range(0, len(texts) - 2, 3)]


def _section_geometry(
    section: Mapping[str, Any],
    *,
    owner: str,
    advance: float,
    spans: Sequence[InkSpan] = (),
    unmatched: list[tuple[str, str]] | None = None,
    printed: Mapping[int, tuple[int, ...]] | None = None,
) -> AnnotationGeometry | None:
    """Build section-line ink (cutting line + arrows) and label boxes.

    ``IDrSection::GetLineInfo`` is in view model space, so the cutting line is
    drawn between the sheet-space arrow tails from ``GetArrowInfo``. Labels use
    ``GetTextInfo`` upper-left origins matched to ``printed`` PDF spans (or
    estimated and recorded in ``unmatched``).
    """
    segments = []
    arrows = _floats(section.get("arrows"))
    tails = []
    for i in range(0, len(arrows) - 5, 6):
        segments.append(Segment(arrows[i], arrows[i + 1], arrows[i + 3], arrows[i + 4], "arrow"))
        tails.append((arrows[i], arrows[i + 1]))
    if len(tails) == 2:
        segments.append(Segment(*tails[0], *tails[1], "line"))
    label = str(section.get("label") or "")
    rows = []
    for i, item in enumerate(_section_label_items(section)):
        chosen = (printed or {}).get(i)
        if spans and chosen is None and unmatched is not None:
            unmatched.append((f"section-line {label}", label))
        if chosen is not None:
            rows.append(_union(spans[index].box for index in chosen))
            continue
        width = advance * item.height * max(1, glyph_count(label))
        rows.append(Box(item.x, item.y, item.x + width, item.y + item.height))
    if not segments and not rows:
        return None
    return AnnotationGeometry(
        label=f"section-line {label}",
        kind="section-line",
        owner=owner,
        text_boxes=tuple(rows),
        segments=tuple(segments),
    )


def _detail_label_options(
    text_pt: tuple[float, float], height: float, spans: Sequence[InkSpan]
) -> list[tuple[tuple[int, ...], float]]:
    """The PDF text objects that may print a detail circle's label at
    ``text_pt``, as ``_assign_all`` options costed by distance.

    ``GetDetailCircleInfo2`` gives the label's position but not its letter, so
    the candidates are the short all-letter runs a label prints as, within
    the match window.
    """
    x, y = text_pt[0], text_pt[1] - height
    window = INK_MATCH_WINDOW_M + height
    return [
        ((index,), abs(span.box.xmin - x) + abs(span.box.ymin - y))
        for index, span in enumerate(spans)
        if 0 < len(span.key) <= 2 and span.key.isalpha()
        and abs(span.box.xmin - x) < window and abs(span.box.ymin - y) < window
    ]


def _sheet_box(dump: Mapping[str, Any]) -> Box | None:
    if "width" not in dump or "height" not in dump:
        return None
    return Box(0.0, 0.0, float(dump["width"]), float(dump["height"]))


def _labelled(text_pt: tuple[float, float], height: float, sheet: Box | None) -> bool:
    """Whether a detail circle's label prints: a text height, at a text point
    on the sheet. ``GetDetailCircleInfo2`` on a view cropped by a circle
    answers the crop profile with its label at the sheet origin (-0.57, 0.24
    mm, height 6.35), where nothing prints: amplitude-bar's DETAIL A and B
    (r743-8), pinion-arbor's (cascade), rocker-arm-support's (r743-8). Boxed
    there, the label crossed the bottom border and the title block."""
    if height <= 0.0:
        return False
    if sheet is None:
        return True
    return sheet.xmin <= text_pt[0] <= sheet.xmax and sheet.ymin <= text_pt[1] <= sheet.ymax


# A detail circle's COM arc piece is printed ink when the page strokes a line
# this close to the arc at each of the piece's quarter points (the 32-piece
# COM polygon's chords run up to 0.15 mm inside a 32 mm ring; the ring
# amplitude-bar's DETAIL A prints lies within 0.04 mm of the COM circle,
# r743-8). Three points along the arc, not one: a line that merely crosses
# the circle is near it at one point only.
DETAIL_ARC_INK_M = 0.0002
_ARC_SAMPLES = (0.25, 0.5, 0.75)


def _printed_arc(
    center: tuple[float, float], radius: float, segments: Sequence[Segment], grid: SegmentGrid
) -> tuple[Segment, ...]:
    """The pieces of a detail circle the page prints. A view cropped by a
    circle prints only the part of its crop profile inside the view
    (amplitude-bar's DETAIL A: its upper arc) or none of it
    (rocker-arm-support's Drawing View5), yet GetDetailCircleInfo2 returns
    the whole circle."""
    tol = DETAIL_ARC_INK_M

    def inked(t: float, segment: Segment) -> bool:
        x = segment.x0 + (segment.x1 - segment.x0) * t
        y = segment.y0 + (segment.y1 - segment.y0) * t
        reach = math.hypot(x - center[0], y - center[1])
        if reach == 0.0:
            return False
        point = (center[0] + (x - center[0]) * radius / reach, center[1] + (y - center[1]) * radius / reach)
        near = Box(point[0] - tol, point[1] - tol, point[0] + tol, point[1] + tol)
        return any(point_segment_distance(point, stroke) <= tol for _index, stroke in grid.near(near))

    return tuple(segment for segment in segments if all(inked(t, segment) for t in _ARC_SAMPLES))


def _detail_circles(info: Sequence[float]) -> list[tuple[tuple[float, float], ...]]:
    """``(center, start, end, text_pt, (height, 0))`` per circle of
    ``IView::GetDetailCircleInfo2``."""
    values = _floats(info)
    if not values:
        return []
    count = int(values[0])
    index = 1
    circles = []
    for _number in range(count):
        if index + 15 > len(values):
            break
        circles.append(
            (
                (values[index + 1], values[index + 2]),
                (values[index + 4], values[index + 5]),
                (values[index + 7], values[index + 8]),
                (values[index + 11], values[index + 12]),
                (values[index + 14], 0.0),
            )
        )
        index += 16 + int(values[index + 15]) * 9
    return circles


def _detail_circle_geometries(
    info: Sequence[float],
    *,
    owner: str,
    advance: float,
    spans: Sequence[InkSpan] = (),
    unmatched: list[tuple[str, str]] | None = None,
    printed: Mapping[int, tuple[int, ...]] | None = None,
    sheet: Box | None = None,
    strokes: Sequence[Segment] | None = None,
) -> list[AnnotationGeometry]:
    """Parse ``IView::GetDetailCircleInfo2`` entries into audited geometries.

    Boxes labels from ``printed`` PDF text spans (falling back to estimates in
    ``unmatched`` when the circle's label lies on ``sheet``) and filters circle
    arcs to actually printed ``strokes`` via ``_printed_arc``. Entries with
    neither printed arc nor printed label are dropped as unprinted view crop
    profiles (#1584).
    """
    grid = SegmentGrid(list(enumerate(strokes))) if strokes else None
    geometries = []
    for number, (center, start, end, text_pt, (height, _)) in enumerate(_detail_circles(info)):
        points = _arc_points(center, start, end, ccw=True)
        segments = tuple(
            Segment(a[0], a[1], b[0], b[1], "line") for a, b in zip(points, points[1:])
        )
        if grid is not None:
            segments = _printed_arc(center, math.hypot(start[0] - center[0], start[1] - center[1]), segments, grid)
        rows = ()
        label = f"detail-circle {owner} #{number + 1}"
        labelled = _labelled(text_pt, height, sheet)
        chosen = (printed or {}).get(number) if labelled else None
        if grid is not None and spans and not segments and chosen is None:
            continue
        if labelled:
            if spans and chosen is None and unmatched is not None:
                unmatched.append((label, "label"))
            rows = (
                spans[chosen[0]].box
                if chosen is not None
                else Box(text_pt[0], text_pt[1] - height, text_pt[0] + advance * height, text_pt[1]),
            )
        if not segments and not rows:
            continue
        geometries.append(
            AnnotationGeometry(
                label=label,
                kind="detail-circle",
                owner=owner,
                text_boxes=rows,
                segments=segments,
            )
        )
    return geometries


# --------------------------------------------------------------------------
# dump -> SheetGeometry
# --------------------------------------------------------------------------


def view_edges(
    edges: Sequence[Segment], outlines: Sequence[tuple[str, Box]], *, pad: float = 0.001
) -> dict[str, list[Segment]]:
    """Each printed model edge to the view whose outline holds it (the
    smallest one, when a detail or section outline sits inside another)."""
    owned: dict[str, list[Segment]] = {}
    ranked = sorted(outlines, key=lambda view: view[1].width * view[1].height)
    for edge in edges:
        x, y = (edge.x0 + edge.x1) / 2.0, (edge.y0 + edge.y1) / 2.0
        for name, box in ranked:
            if box.xmin - pad <= x <= box.xmax + pad and box.ymin - pad <= y <= box.ymax + pad:
                owned.setdefault(name, []).append(edge)
                break
    return owned


@dataclass(frozen=True)
class SheetModel:
    geometry: SheetGeometry
    advance: float
    unmatched: tuple[tuple[str, str], ...] = ()  # (annotation label, item text)
    unclaimed: tuple[tuple[str, Box], ...] = ()  # printed text no COM item claims
    edgeless: tuple[tuple[str, bool], ...] = ()  # (view, pictorial) with no model edge


def sheet_model(dump: Mapping[str, Any]) -> SheetModel:
    """Parse one sheet dump into the geometry every finder reads."""
    dump = printed_dump(dump)
    width, height = float(dump["width"]), float(dump["height"])
    zone = dump.get("zone") or {}
    if any(float(zone.get(side, 0.0) or 0.0) for side in ("left", "right", "bottom", "top")):
        region = DrawableRegion.from_margins(
            width,
            height,
            left=float(zone["left"]),
            right=float(zone["right"]),
            bottom=float(zone["bottom"]),
            top=float(zone["top"]),
        )
    else:
        region = DrawableRegion.whole_sheet(width, height)
    title = _floats(dump.get("title_block"))
    keep_outs = (("title-block", Box(*title[:4])),) if len(title) >= 4 else ()

    views = list(dump.get("views", ()))
    # Template annotations (the title block's) are excluded: the collector
    # does not read their ink (``_drawing_layout_audit._dump_annotation``).
    every_annotation = [
        annotation
        for view in views
        if _view_visible(view)
        for annotation in view.get("annotations", ())
    ] + [annotation for annotation in dump.get("sheet_annotations", ()) if sheet_owned(annotation)]
    advance = calibrate_sheet_advance(every_annotation)
    audited = audited_annotations(dump)

    spans = ink_spans(dump)
    printed_page = "ink" in dump
    keyed = [
        ((id(annotation), index), item)
        for annotation in audited
        for index, item in enumerate(text_items(annotation.get("display") or {}))
    ]
    matchable = [(key, item) for key, item in keyed if ink_key(item.text)]
    if printed_page and matchable and not spans:
        raise ValueError(
            f"layout audit: sheet {dump.get('sheet')!r} has {len(matchable)} COM text item(s) "
            "but its PDF page has no text"
        )
    chosen_all = assign_sheet_text(dump, audited, spans)
    indices = {key: chosen for key, chosen in chosen_all.items() if not isinstance(key[0], str)}
    if spans and len(matchable) >= 5 and len(indices) < MIN_MATCH_SHARE * len(matchable):
        raise ValueError(
            f"layout audit: sheet {dump.get('sheet')!r}: only {len(indices)} of {len(matchable)} COM "
            "strings found their printed text; the PDF page does not line up with the sheet"
        )
    claimed = {index for chosen in chosen_all.values() for index in chosen}
    printed = {key: span_box(spans, chosen) for key, chosen in indices.items()}

    def ink_of(annotation: Mapping[str, Any]) -> dict[int, Box] | None:
        if not spans:
            return None
        return {index: box for (owner_id, index), box in printed.items() if owner_id == id(annotation)}

    unmatched = [
        (str(annotation.get("name", "")), item.text)
        for annotation in audited
        if spans
        for index, item in enumerate(text_items(annotation.get("display") or {}))
        if ink_key(item.text) and (id(annotation), index) not in printed
    ]
    outlines = [
        (str(view.get("name", "")), Box(*_floats(view.get("outline"))[:4]))
        for view in views
        if _view_visible(view) and len(_floats(view.get("outline"))) >= 4
    ]
    annotation_strokes = ink_annotation_strokes(dump)

    view_geometry = []
    annotations: list[AnnotationGeometry] = []
    for v, view in enumerate(views):
        name = str(view.get("name", ""))
        outline = _floats(view.get("outline"))
        visible = _view_visible(view)
        view_geometry.append(
            ViewGeometry(
                name=name,
                outline=Box(*outline[:4]) if len(outline) >= 4 else None,
                pictorial=bool(view.get("pictorial")),
                visible=visible,
            )
        )
        if not visible:
            continue
        for annotation in view.get("annotations", ()):
            item = annotation_geometry(
                annotation, owner=name, advance=advance, ink=ink_of(annotation), strokes=annotation_strokes
            )
            if item is not None:
                annotations.append(item)
        for s, section in enumerate(view.get("sections", ())):
            item = _section_geometry(
                section,
                owner=name,
                advance=advance,
                spans=spans,
                unmatched=unmatched,
                printed={key[3]: chosen for key, chosen in chosen_all.items() if key[:3] == ("section", v, s)},
            )
            if item is not None:
                annotations.append(item)
        annotations.extend(
            _detail_circle_geometries(
                view.get("detail_circles_info") or (),
                owner=name,
                advance=advance,
                spans=spans,
                unmatched=unmatched,
                printed={key[2]: chosen for key, chosen in chosen_all.items() if key[:2] == ("detail", v)},
                sheet=Box(0.0, 0.0, width, height),
                strokes=annotation_strokes,
            )
        )
    for annotation in dump.get("sheet_annotations", ()):
        if not sheet_owned(annotation):
            continue
        item = annotation_geometry(
            annotation, owner="sheet", advance=advance, ink=ink_of(annotation), strokes=annotation_strokes
        )
        if item is not None:
            annotations.append(item)
    for table in dump.get("tables", ()):
        box = _floats(table.get("box"))
        if len(box) >= 4:
            annotations.append(
                AnnotationGeometry(
                    label=f"table {table.get('name', '')}",
                    kind="table",
                    owner="sheet",
                    text_boxes=(Box(*box[:4]),),
                    exact=True,
                )
            )
    # Only the current heavy edge family shares section-line weight. Preserve
    # legacy 0.25 mm edges even when they lie on or near section annotations.
    sections = [annotation for annotation in annotations if annotation.kind == "section-line"]
    edges = view_edges(ink_edges(dump, sections=sections), outlines)
    for name, solid in edges.items():
        annotations.append(
            AnnotationGeometry(label=f"view {name} geometry", kind="geometry", owner=name, segments=tuple(solid))
        )
    # Hidden Lines Visible edges print dashed: they are view geometry too, so
    # text over one is text on a line. Attributed like the solid edges, once
    # every annotation's own dashes are known.
    hidden = view_edges(_unclaimed_model_edges(ink_dashed_strokes(dump), annotations, require_parallel=False), outlines)
    for name, dashes in hidden.items():
        index = next(
            (i for i, a in enumerate(annotations) if a.kind == "geometry" and a.owner == name), None
        )
        if index is None:
            annotations.append(
                AnnotationGeometry(label=f"view {name} geometry", kind="geometry", owner=name, segments=tuple(dashes))
            )
            continue
        annotations[index] = replace(annotations[index], segments=(*annotations[index].segments, *dashes))
    # Fallback for visible views without Thick/legacy or dashed model edges:
    # 1) unclaimed Normal-weight (0.18 mm) solid black strokes (#1124 templates),
    # 2) unclaimed solid grey model-sketch strokes (zero-body diagram views).
    # Always pass all visible outlines to ``view_edges`` so an overlapping
    # missing view cannot steal strokes owned by a smaller visible view.
    missing_names = {
        name
        for name, _box in outlines
        if not edges.get(name) and not hidden.get(name)
    }
    if missing_names:
        normal_candidates = _unclaimed_model_edges(
            ink_normal_edges(dump), annotations, require_parallel=True
        )
        for name, recovered in view_edges(normal_candidates, outlines).items():
            if name not in missing_names:
                continue
            edges[name] = recovered
            annotations.append(
                AnnotationGeometry(label=f"view {name} geometry", kind="geometry", owner=name, segments=tuple(recovered))
            )
        still_missing_names = {name for name in missing_names if not edges.get(name)}
        if still_missing_names:
            sketch_candidates = _unclaimed_model_edges(
                ink_sketch_strokes(dump, region=region, keep_outs=keep_outs),
                annotations,
                require_parallel=True,
            )
            for name, recovered in view_edges(sketch_candidates, outlines).items():
                if name not in still_missing_names:
                    continue
                edges[name] = recovered
                annotations.append(
                    AnnotationGeometry(label=f"view {name} geometry", kind="geometry", owner=name, segments=tuple(recovered))
                )
    geometry = SheetGeometry(
        name=str(dump.get("sheet", "")),
        width=width,
        height=height,
        region=region,
        keep_outs=keep_outs,
        views=tuple(view_geometry),
        annotations=tuple(annotations),
        advance_ratio=advance,
    )
    tables = [a.text_boxes[0] for a in annotations if a.kind == "table"]
    unclaimed = tuple(
        (span.key, span.box)
        for index, span in enumerate(spans)
        if index not in claimed and span.key and _stray_text(span.box, region, keep_outs, tables)
    )
    edgeless = tuple(
        (view.name, view.pictorial)
        for view in view_geometry
        if printed_page
        and view.visible
        and view.outline is not None
        and not edges.get(view.name)
        and not hidden.get(view.name)
    )
    return SheetModel(geometry, advance, tuple(unmatched), unclaimed, edgeless)


def _stray_text(box: Box, region: DrawableRegion, keep_outs: Sequence[tuple[str, Box]], tables: Sequence[Box]) -> bool:
    """Printed text the audit should have a COM owner for: inside the drawable
    region (the zone labels print in the border band), and not in the title
    block or a table, whose text COM reports as a whole."""
    x, y = box.center()
    if not (region.xmin <= x <= region.xmax and region.ymin <= y <= region.ymax):
        return False
    for _name, keep_out in keep_outs:
        if keep_out.xmin <= x <= keep_out.xmax and keep_out.ymin <= y <= keep_out.ymax:
            return False
    return not any(t.xmin <= x <= t.xmax and t.ymin <= y <= t.ymax for t in tables)


# --------------------------------------------------------------------------
# finders the older audits lacked
# --------------------------------------------------------------------------


def _text_items(sheet: SheetGeometry) -> list[tuple[AnnotationGeometry, Box]]:
    return [
        (annotation, box)
        for annotation in sheet.annotations
        if annotation.kind != "geometry"
        for box in annotation.text_boxes
    ]


def _move_mm(box: Box, other: Box) -> tuple[float, float]:
    depth_x, depth_y = box.penetration(other)
    moves = {
        (-(depth_x + 0.002), 0.0): depth_x,
        (depth_x + 0.002, 0.0): depth_x,
        (0.0, -(depth_y + 0.002)): depth_y,
        (0.0, depth_y + 0.002): depth_y,
    }
    dx, dy = min(moves, key=lambda move: moves[move])
    x, y = box.center()
    return ((x + dx) * MM, (y + dy) * MM)


def _shape_gap(first: AnnotationGeometry, a: Box, second: AnnotationGeometry, b: Box) -> float:
    """``_box_gap`` between two text blocks, measured to a balloon's circle.

    A balloon's block is its circle's bounding square; two balloons set
    diagonally have square corners 2 mm apart and circles 7 mm apart.
    """
    if first.circle is None and second.circle is None:
        return _box_gap(a, b)
    if first.circle is not None and second.circle is not None:
        (x0, y0, r0), (x1, y1, r1) = first.circle, second.circle
        return math.hypot(x1 - x0, y1 - y0) - r0 - r1
    circle, box = (first.circle, b) if first.circle is not None else (second.circle, a)
    cx, cy, radius = circle
    return math.hypot(max(box.xmin - cx, 0.0, cx - box.xmax), max(box.ymin - cy, 0.0, cy - box.ymax)) - radius


def _box_gap(a: Box, b: Box) -> float:
    """Signed clearance: the largest separating gap, negative when overlapping."""
    return max(a.xmin - b.xmax, b.xmin - a.xmax, a.ymin - b.ymax, b.ymin - a.ymax)


def find_text_clearance(
    sheet: SheetGeometry, *, heights: float = TEXT_CLEARANCE_HEIGHTS
) -> list[Finding]:
    """Text of two DISTINCT annotations closer than a word space, or overlapping.

    The clearance is ``heights`` x the smaller row height. Two tables are
    exempt from each other only because a split table's pieces abut by design;
    a table's box is its whole grid, so its height is not a text height and the
    other row's height sets the clearance.
    """
    findings = []
    for (first, box_a), (second, box_b) in combinations(_text_items(sheet), 2):
        if first.label == second.label:
            continue
        if first.kind == second.kind == "table":
            continue
        rows = [text_height(item) for item in (first, second) if item.kind != "table"]
        clearance = heights * min(rows)
        gap = _shape_gap(first, box_a, second, box_b)
        if gap >= clearance:
            continue
        overlap = Box(
            max(box_a.xmin, box_b.xmin),
            max(box_a.ymin, box_b.ymin),
            min(box_a.xmax, box_b.xmax),
            min(box_a.ymax, box_b.ymax),
        ).center()
        findings.append(
            Finding(
                kind="text-clearance",
                sheet=sheet.name,
                a=first.label,
                b=second.label,
                detail=(
                    f"text of {first.label!r} {box_a.format_mm()} and "
                    f"{second.label!r} {box_b.format_mm()} are "
                    + (
                        f"{-gap * MM:.2f}mm overlapped"
                        if gap < 0
                        else f"only {gap * MM:.2f}mm apart"
                    )
                    + f" (needs {clearance * MM:.2f}mm of air)"
                ),
                at_mm=(overlap[0] * MM, overlap[1] * MM),
                move_target_mm=_move_mm(box_a, box_b),
                extra={"gap_mm": gap * MM},
            )
        )
    return findings


def find_text_separation(
    sheet: SheetGeometry, *, heights: float = TEXT_SEPARATION_HEIGHTS
) -> list[Finding]:
    """Find clear text blocks of distinct annotations close enough to read as one.

    Advisory: flags gaps between near-contact clearance and ``heights`` times
    the smaller text height, measured across full multi-row blocks.
    """
    blocks = []
    for annotation in sheet.annotations:
        if annotation.kind in ("geometry", "table") or not annotation.text_boxes:
            continue
        block = annotation.text_boxes[0]
        for box in annotation.text_boxes[1:]:
            block = block.union(box)
        row_height = text_height(annotation)
        blocks.append((annotation, block, row_height))
    findings = []
    for (first, a, ha), (second, b, hb) in combinations(blocks, 2):
        gap = _shape_gap(first, a, second, b)
        limit = heights * min(ha, hb)
        if gap < TEXT_CLEARANCE_HEIGHTS * min(ha, hb) or gap >= limit:
            continue
        findings.append(
            Finding(
                kind="text-separation",
                sheet=sheet.name,
                a=first.label,
                b=second.label,
                detail=(
                    f"{first.label!r} {a.format_mm()} and {second.label!r} "
                    f"{b.format_mm()} are {gap * MM:.2f}mm apart, under "
                    f"{limit * MM:.2f}mm: they read as one callout"
                ),
                at_mm=tuple(value * MM for value in a.center()),
                extra={"gap_mm": gap * MM, "limit_mm": limit * MM},
            )
        )
    return findings


def _callout_blocks(sheet: SheetGeometry) -> list[tuple[AnnotationGeometry, Box, float]]:
    """Return each callout's full text block and text height.

    Includes hole callouts and leadered notes; skips free notes, balloons, and
    plain dimensions.
    """
    blocks = []
    for annotation in sheet.annotations:
        if not annotation.text_boxes:
            continue
        leadered_note = annotation.kind == "note" and annotation.leader_segments()
        if annotation.kind != "hole-callout" and not leadered_note:
            continue
        block = annotation.text_boxes[0]
        for box in annotation.text_boxes[1:]:
            block = block.union(box)
        blocks.append((annotation, block, text_height(annotation)))
    return blocks


def find_merged_blocks(
    sheet: SheetGeometry, *, pitch_heights: float = ROW_PITCH_HEIGHTS
) -> list[Finding]:
    """Two callout blocks in one column, closer than a row pitch: they read as one."""
    findings = []
    for (first, a, ha), (second, b, hb) in combinations(_callout_blocks(sheet), 2):
        if first.label == second.label:
            continue
        if min(a.xmax, b.xmax) <= max(a.xmin, b.xmin):
            continue  # side by side, not stacked
        gap = max(a.ymin - b.ymax, b.ymin - a.ymax)
        limit = pitch_heights * min(ha, hb)
        if gap >= limit:
            continue
        findings.append(
            Finding(
                kind="merged-blocks",
                sheet=sheet.name,
                a=first.label,
                b=second.label,
                detail=(
                    f"{first.label!r} {a.format_mm()} and {second.label!r} "
                    f"{b.format_mm()} are stacked {gap * MM:.2f}mm apart, under "
                    f"the {limit * MM:.2f}mm row pitch: they read as one block"
                ),
                at_mm=tuple(value * MM for value in a.center()),
                extra={"gap_mm": gap * MM, "limit_mm": limit * MM},
            )
        )
    return findings


def find_tall_blocks(dump: Mapping[str, Any], *, limit: int = TEXT_ROW_LIMIT) -> list[Finding]:
    """Find callouts (hole callouts or leadered notes) exceeding ``limit`` rows.

    Excludes free general notes (process paragraphs).
    """
    owned = [
        (str(view.get("name", "")), annotation)
        for view in dump.get("views", ())
        if _view_visible(view)
        for annotation in view.get("annotations", ())
    ] + [
        ("sheet", annotation)
        for annotation in dump.get("sheet_annotations", ())
        if sheet_owned(annotation)
    ]
    findings = []
    for owner, annotation in owned:
        kind = ANNOTATION_KINDS.get(int(annotation.get("type", 0)), "other")
        note = annotation.get("note") or {}
        hole_callout = bool((annotation.get("dim") or {}).get("hole_callout"))
        leadered_note = kind == "note" and not note.get("balloon") and bool(annotation.get("leaders"))
        if not leadered_note and not hole_callout:
            continue
        if int(annotation.get("visible", 1) or 1) in _HIDDEN_STATES:
            continue
        items = text_items(annotation.get("display") or {})
        if items:
            rows = [" ".join(item.text.strip() for item in row) for row in group_rows(items)]
        else:
            rows = [line for line in str(note.get("text", "")).splitlines() if line.strip()]
        if len(rows) <= limit:
            continue
        label = f"{'hole-callout' if hole_callout else kind} {annotation.get('name') or kind}"
        position = _floats(annotation.get("pos"))
        findings.append(
            Finding(
                kind="tall-block",
                sheet=str(dump.get("sheet", "")),
                a=label,
                b=owner,
                detail=f"{label!r} runs {len(rows)} rows, over the {limit}-row limit: {rows[0]!r} ...",
                at_mm=(position[0] * MM, position[1] * MM) if len(position) >= 2 else None,
                extra={"rows": len(rows)},
            )
        )
    return findings


def find_leader_through_text(
    sheet: SheetGeometry,
    *,
    tol: float = DEFAULT_TEXT_TOUCH_TOL_M,
    own_inset: float = OWN_ROW_INSET_M,
) -> list[Finding]:
    """A leader running through another annotation's text, or its own rows.

    Its own rows are shrunk by ``own_inset`` so the joint where the leader
    leaves the shoulder's end (touching the row's corner) is not reported.
    """
    findings = []
    items = _text_items(sheet)
    for source in sheet.annotations:
        leaders = [s for s in source.segments if s.role == "leader"]
        if not leaders:
            continue
        for target, box in items:
            own = target.label == source.label
            for segment in leaders:
                length, span = text_overlap(segment, target, box, inset=own_inset if own else 0.0)
                if length <= tol:
                    continue
                mid = segment.point_at(sum(span) / 2.0) if span else box.center()
                findings.append(
                    Finding(
                        kind="leader-through-own-text" if own else "leader-through-text",
                        sheet=sheet.name,
                        a=source.label,
                        b=target.label,
                        detail=(
                            f"leader of {source.label!r} {segment.format_mm()} runs "
                            f"{length * MM:.2f}mm through "
                            + ("its own text " if own else f"the text of {target.label!r} ")
                            + box.format_mm()
                        ),
                        at_mm=(mid[0] * MM, mid[1] * MM),
                        extra={"overlap_mm": length * MM},
                    )
                )
                break
    return findings


def find_lines_through_own_text(
    sheet: SheetGeometry, *, tol: float = DEFAULT_TEXT_TOUCH_TOL_M, inset: float = OWN_ROW_INSET_M
) -> list[Finding]:
    """Find dimensions whose own extension, dimension, or unsplit lines strike their text.

    Complements ``text-on-line`` (which skips an annotation's own ink; #916).
    Shrinks rows by ``inset`` to ignore baseline touches; checks unsplit
    ``line`` segments for arrowless/ordinate dimensions (Codex P2 on fa1c58be4)
    but skips non-dimension frame lines.
    """
    findings = []
    for annotation in sheet.annotations:
        roles = _DIM_OWN_LINE_KINDS if annotation.kind == "dim" else _OWN_LINE_KINDS
        for role, (kind, what) in roles.items():
            lines = [s for s in annotation.segments if s.role == role]
            for box in annotation.text_boxes if lines else ():
                for segment in lines:
                    length, span = text_overlap(segment, annotation, box, inset=inset)
                    if length <= tol:
                        continue
                    mid = segment.point_at(sum(span) / 2.0) if span else box.center()
                    findings.append(
                        Finding(
                            kind=kind,
                            sheet=sheet.name,
                            a=annotation.label,
                            b=annotation.label,
                            detail=(
                                f"{what} of {annotation.label!r} {segment.format_mm()} runs "
                                f"{length * MM:.2f}mm through its own text {box.format_mm()}"
                            ),
                            at_mm=(mid[0] * MM, mid[1] * MM),
                            extra={"overlap_mm": length * MM},
                        )
                    )
                    break
    return findings


# A dimension's own lines, by role, that must not strike its own text.
_OWN_LINE_KINDS = {
    "ext-line": ("extension-through-own-text", "extension line"),
    "dim-line": ("dim-line-through-own-text", "dimension line"),
}
# Plus an arrowless dimension's lines, which the split leaves unsplit.
_DIM_OWN_LINE_KINDS = {**_OWN_LINE_KINDS, "line": ("line-through-own-text", "line")}


def _past_arrow_zones(annotation: AnnotationGeometry) -> list[tuple[tuple[float, float], float]]:
    """``(end, radius)`` for each leader run that continues past its arrowhead.

    A hole callout's leader can run on from the arrow tip on the hole's edge
    to the hole's centre (cone-swing-platform's 6.76 and 5.11 callouts). A
    line crossing that stretch (the hole's own centre or extension line)
    crosses inside the feature the arrow points at, not across the sheet. The
    arrow end of a run is the free end nearer its arrowhead than its text;
    the zone is that end's distance to the nearest arrowhead vertex (the tip).
    """
    leaders = [s for s in annotation.segments if s.role == "leader"]
    arrows = [(s.x0, s.y0) for s in annotation.segments if s.role == "arrow"]
    if not leaders or not arrows:
        return []
    ends: dict[tuple[float, float], int] = {}
    for segment in leaders:
        for point in ((segment.x0, segment.y0), (segment.x1, segment.y1)):
            key = (round(point[0], 5), round(point[1], 5))
            ends[key] = ends.get(key, 0) + 1
    zones = []
    for end, degree in ends.items():
        if degree != 1:
            continue
        to_arrow = min(math.hypot(x - end[0], y - end[1]) for x, y in arrows)
        to_text = min(
            (math.hypot(max(b.xmin - end[0], 0.0, end[0] - b.xmax), max(b.ymin - end[1], 0.0, end[1] - b.ymax))
             for b in annotation.text_boxes),
            default=math.inf,
        )
        if to_arrow < to_text:
            zones.append((end, to_arrow + 1e-4))
    return zones


def _converging(point: tuple[float, float], landings: Sequence[tuple[float, float]], line: Segment) -> bool:
    """The crossing lies within ``LANDING_CONVERGE_M`` of both the leader's
    landing and an end of the line it crosses: two leaders closing on one
    corner, not a leader cutting across a dimension."""
    near_landing = any(math.hypot(point[0] - x, point[1] - y) <= LANDING_CONVERGE_M for x, y in landings)
    near_end = min(
        math.hypot(point[0] - line.x0, point[1] - line.y0), math.hypot(point[0] - line.x1, point[1] - line.y1)
    ) <= LANDING_CONVERGE_M
    return near_landing and near_end


def find_leader_across_lines(sheet: SheetGeometry) -> list[Finding]:
    """Find leaders or callout shoulders transversally crossing another annotation's lines.

    Enforces drawing-guidelines.md rule 14 against dimension, extension, frame,
    and section cutting lines (``leader-crosses-section-line``). Ignores touches
    (``_layout_geometry.proper_crossing``), detail circles, and runs past arrow
    tips (``_past_arrow_zones``). Crossings within ``LANDING_CONVERGE_M`` of
    both endpoints report advisory ``leader-converges-at-landing``.
    """
    findings = []
    zones = {annotation.label: _past_arrow_zones(annotation) for annotation in sheet.annotations}
    landings = {label: [end for end, _radius in found] for label, found in zones.items()}
    leaders = [
        (annotation, segment)
        for annotation in sheet.annotations
        for segment in annotation.segments
        if segment.role in ("leader", "shoulder")
    ]
    lines = [
        (annotation, segment)
        for annotation in sheet.annotations
        if annotation.kind not in _NOT_CROSSING_TARGETS and annotation.kind not in _MARK_KINDS
        for segment in annotation.segments
        if segment.role in LINE_ROLES
    ]
    seen = set()
    for source, leader in leaders:
        for target, line in lines:
            # One crossing per line of the pair (audit_dump keeps one per
            # pair and kind): the dedupe against text-on-line needs to see
            # each line that crosses.
            key = (source.label, target.label, (line.x0, line.y0, line.x1, line.y1))
            if target.label == source.label or key in seen:
                continue
            point = proper_crossing(
                LeaderSegment(source.label, source.kind, leader.x0, leader.y0, leader.x1, leader.y1),
                LeaderSegment(target.label, target.kind, line.x0, line.y0, line.x1, line.y1),
                tol=1e-4,
            )
            if point is None:
                continue
            if any(math.hypot(point[0] - end[0], point[1] - end[1]) <= radius for end, radius in zones[source.label]):
                continue
            kind = "shoulder-crosses-line" if leader.role == "shoulder" else "leader-crosses-line"
            if target.kind == "section-line":
                kind = "leader-crosses-section-line"
            elif _converging(point, landings[source.label], line):
                kind = "leader-converges-at-landing"
            if kind != "leader-converges-at-landing":
                seen.add(key)
            findings.append(
                Finding(
                    kind=kind,
                    sheet=sheet.name,
                    a=source.label,
                    b=target.label,
                    detail=(
                        f"{leader.role} of {source.label!r} {leader.format_mm()} crosses "
                        f"{target.label!r}'s line {line.format_mm()}"
                    ),
                    at_mm=(point[0] * MM, point[1] * MM),
                    extra={"line": (line.x0, line.y0, line.x1, line.y1)},
                )
            )
    return findings


def _arrow_heads(annotation: AnnotationGeometry) -> list[tuple[tuple[float, float], ...]]:
    """The vertices of each arrowhead or triangle an annotation drew: its
    ``arrow`` segments come three to a head (``arrowhead_segments``,
    ``triangle_segments``)."""
    arrows = [s for s in annotation.segments if s.role == "arrow"]
    return [
        tuple((s.x0, s.y0) for s in arrows[i : i + 3])
        for i in range(0, len(arrows) - 2, 3)
    ]


def _segment_crossing(a: Segment, b: Segment) -> tuple[float, float] | None:
    """Where ``a`` meets ``b``, ends included; None when they miss or run
    parallel. A model edge is a chain of short pieces (an arc flattens to
    ~0.35 mm ones), so a leader through a joint meets both pieces and the
    caller merges the two points."""
    rx, ry = a.x1 - a.x0, a.y1 - a.y0
    sx, sy = b.x1 - b.x0, b.y1 - b.y0
    denom = rx * sy - ry * sx
    if denom == 0.0:
        return None
    qx, qy = b.x0 - a.x0, b.y0 - a.y0
    t = (qx * sy - qy * sx) / denom
    u = (qx * ry - qy * rx) / denom
    if not (0.0 <= t <= 1.0 and 0.0 <= u <= 1.0):
        return None
    return a.point_at(t)


def _leader_paths(annotation: AnnotationGeometry) -> list[tuple[list[tuple[float, float]], float]]:
    """Trace each leader from its text attachment to its arrow tip as ``(points, head_len)``.

    Walks the leader/shoulder graph from arrowhead vertices (and registered
    arrowless ends for annotations without display arrows, Codex P2 on b294b7f5f)
    back to the node nearest the annotation's text, skipping runs past the tip.
    """
    runs = [s for s in annotation.segments if s.role in ("leader", "shoulder") and s.length > 0.0]
    heads = _arrow_heads(annotation)
    spans = annotation.leader_spans if isinstance(annotation, AuditAnnotation) else ()
    ends = [end for _start, end in spans]
    if not runs or not (heads or ends):
        return []
    nodes: list[tuple[float, float]] = []

    def node(point: tuple[float, float]) -> int:
        for index, (x, y) in enumerate(nodes):
            if math.hypot(point[0] - x, point[1] - y) <= COLLINEAR_TOL_M:
                return index
        nodes.append(point)
        return len(nodes) - 1

    edges: dict[int, list[tuple[int, Segment]]] = {}
    for segment in runs:
        a, b = node((segment.x0, segment.y0)), node((segment.x1, segment.y1))
        edges.setdefault(a, []).append((b, segment))
        edges.setdefault(b, []).append((a, segment))

    def node_at(point: tuple[float, float]) -> int | None:
        return next(
            (i for i, (x, y) in enumerate(nodes) if math.hypot(point[0] - x, point[1] - y) <= COLLINEAR_TOL_M),
            None,
        )

    tips = []
    for vertices in heads:
        for k, vertex in enumerate(vertices):
            hit = node_at(vertex)
            if hit is None:
                continue
            others = [v for j, v in enumerate(vertices) if j != k]
            base = (sum(v[0] for v in others) / len(others), sum(v[1] for v in others) / len(others))
            tips.append((hit, math.hypot(base[0] - nodes[hit][0], base[1] - nodes[hit][1])))
            break
    for end in _arrowless_ends(ends, [(nodes[tip], head) for tip, head in tips]):
        hit = node_at(end)
        if hit is None or any(hit == tip for tip, _head in tips):
            continue
        tips.append((hit, 0.0))
    paths = []
    tip_nodes = {hit for hit, _length in tips}
    for tip, head in tips:
        distance = {tip: 0.0}
        back: dict[int, tuple[int, Segment]] = {}
        queue = [(0.0, tip)]
        while queue:
            here, at = heappop(queue)
            if here > distance[at]:
                continue
            for to, segment in edges.get(at, ()):
                there = here + segment.length
                if there < distance.get(to, math.inf):
                    distance[to] = there
                    back[to] = (at, segment)
                    heappush(queue, (there, to))
        starts = [i for i in distance if i not in tip_nodes]
        if not starts:
            continue
        # Stop at this leader's own attachment (nearest text box, else nearest
        # registered leader start within head length or annotation position,
        # else farthest node) so walks do not wander into sibling leaders
        # (Codex P2 on b49e13940 / 89a28675e).
        reach = max(head, COLLINEAR_TOL_M)
        anchors = [start for start, end in spans if math.dist(end, nodes[tip]) <= reach]
        if not anchors and annotation.position is not None:
            anchors = [annotation.position]
        if annotation.text_boxes:
            gap = {i: min(_point_box_distance(nodes[i], box) for box in annotation.text_boxes) for i in starts}
        elif anchors:
            gap = {i: min(math.dist(nodes[i], anchor) for anchor in anchors) for i in starts}
        else:
            gap = {i: -distance[i] for i in starts}
        at = min(starts, key=lambda i: (round(gap[i], 6), distance[i]))
        points = [nodes[at]]
        while at != tip:
            at, _segment = back[at]
            points.append(nodes[at])
        paths.append((points, head))
    return paths


def find_leaders_over_part(
    sheet: SheetGeometry,
    *,
    detour_limit: float = LEADER_DETOUR_PROVISIONAL_M,
    limit: float = LEADER_OVER_PART_M,
) -> list[Finding]:
    """Find leaders running excessively far over part geometry.

    ``leader-over-part`` (gating) fires when the run from the first model-edge
    crossing to the arrow tip exceeds the tip's shortest approach to the view's
    printed-edge box by more than ``detour_limit``; ``leader-over-part-direct``
    (advisory) fires when the run exceeds ``limit`` without detour. Ignores
    crossings under the arrowhead, balloons, and pictorial views.
    """
    pictorial = {view.name for view in sheet.views if view.pictorial}
    edges_of: dict[str, list[Segment]] = {}
    for annotation in sheet.annotations:
        if annotation.kind == "geometry" and annotation.owner not in pictorial:
            edges_of.setdefault(annotation.owner, []).extend(s for s in annotation.segments if s.role == "geometry")
    grids = {owner: SegmentGrid(list(enumerate(edges))) for owner, edges in edges_of.items()}
    boxes = {
        owner: Box.from_points([p for s in edges for p in ((s.x0, s.y0), (s.x1, s.y1))])
        for owner, edges in edges_of.items()
    }
    every = SegmentGrid(list(enumerate(edge for edges in edges_of.values() for edge in edges)))

    def approach(tip: tuple[float, float], owner: str) -> float:
        """The tip's distance to the nearest side of its view's edge box: a
        sheet annotation's view is the smallest box holding the tip."""
        holding = [boxes[owner]] if owner in boxes else sorted(
            (b for b in boxes.values() if b.xmin <= tip[0] <= b.xmax and b.ymin <= tip[1] <= b.ymax),
            key=lambda b: b.width * b.height,
        )[:1]
        if not holding:
            return 0.0
        [box] = holding
        return max(0.0, min(tip[0] - box.xmin, box.xmax - tip[0], tip[1] - box.ymin, box.ymax - tip[1]))

    findings = []
    for annotation in sheet.annotations:
        if annotation.kind in _UNLEADERED_KINDS or annotation.kind == "balloon":
            continue
        grid = every if annotation.owner == "sheet" else grids.get(annotation.owner)
        if grid is None:
            continue
        # The most severe branch: a gating detour first, then a long direct run.
        worst: tuple[tuple[int, float], float, float, int, tuple[float, float]] | None = None
        for points, head in _leader_paths(annotation):
            pieces = [Segment(*a, *b, "leader") for a, b in zip(points, points[1:])]
            remaining = sum(piece.length for piece in pieces)
            crossings: list[tuple[float, tuple[float, float]]] = []
            for piece in pieces:
                # Each piece runs from the text end toward the tip.
                for _index, edge in grid.near(piece.box()):
                    point = _segment_crossing(piece, edge)
                    if point is None:
                        continue
                    to_tip = remaining - math.hypot(point[0] - piece.x0, point[1] - piece.y0)
                    if to_tip > head:
                        crossings.append((to_tip, point))
                remaining -= piece.length
            crossings.sort(reverse=True)
            merged = [c for i, c in enumerate(crossings) if i == 0 or crossings[i - 1][0] - c[0] > LEADER_CROSSING_MERGE_M]
            if not merged:
                continue
            over = merged[0][0]
            detour = over - approach(points[-1], annotation.owner)
            rank = (2 if detour > detour_limit else 1 if over > limit else 0, detour)
            if worst is None or rank > worst[0]:
                worst = (rank, over, detour, len(merged), merged[0][1])
        if worst is None or worst[0][0] == 0:
            continue
        (level, _detour), over, detour, count, point = worst
        kind = "leader-over-part" if level == 2 else "leader-over-part-direct"
        findings.append(
            Finding(
                kind=kind,
                sheet=sheet.name,
                a=annotation.label,
                b=f"view {annotation.owner}",
                detail=(
                    f"leader of {annotation.label!r} crosses a model edge at "
                    f"({point[0] * MM:.1f},{point[1] * MM:.1f})mm and runs {over * MM:.1f}mm over the part "
                    f"to its arrow, {detour * MM:.1f}mm further than its feature's shortest approach "
                    f"(detour limit {detour_limit * MM:.0f}mm), crossing {count} model edge(s)"
                ),
                at_mm=(point[0] * MM, point[1] * MM),
                extra={"over_part_mm": over * MM, "detour_mm": detour * MM, "edge_crossings": count},
            )
        )
    return findings


def _callout_text(annotation: Mapping[str, Any]) -> str:
    """What a callout prints: its display-data rows, else its note text (a
    cosmetic-thread callout dumps no display data)."""
    items = [str(item.get("t", "")) for item in (annotation.get("display") or {}).get("texts", ())]
    text = "\n".join(items) if any(t.strip() for t in items) else str((annotation.get("note") or {}).get("text", ""))
    return _TOKEN.sub(" ", text)


@dataclass(frozen=True)
class PrintedHole:
    """A circle printed in a view: its centre and its concentric rings' radii
    (a countersink prints two), smallest first."""

    center: tuple[float, float]
    radii: tuple[float, ...]

    def same_size(self, other: PrintedHole) -> bool:
        return len(self.radii) == len(other.radii) and all(
            abs(a - b) <= HOLE_RADIUS_TOL_M for a, b in zip(self.radii, other.radii)
        )


def printed_holes(edges: Sequence[Segment]) -> list[PrintedHole]:
    """The circles a view's printed model ``edges`` draw, concentric rings
    grouped into one hole.

    Pieces sharing an end point form a chain; a chain whose vertices all lie
    within ``BALLOON_RING_FIT_TOL_M`` of one circle is an arc of it. Arcs of
    one circle (a circle printed as two paths) pool; a circle is kept once
    its arcs reach every side of the centre. A slot or a filleted corner
    chains its arcs to straight edges, fits no circle and is not a hole.
    """
    parent = list(range(len(edges)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    first: dict[tuple[int, int], int] = {}
    for index, edge in enumerate(edges):
        for x, y in ((edge.x0, edge.y0), (edge.x1, edge.y1)):
            other = first.setdefault((round(x / RING_JOIN_M), round(y / RING_JOIN_M)), index)
            parent[find(index)] = find(other)
    chains: dict[int, set[tuple[float, float]]] = {}
    for index, edge in enumerate(edges):
        chains.setdefault(find(index), set()).update(((edge.x0, edge.y0), (edge.x1, edge.y1)))
    arcs: list[tuple[float, float, float, set[tuple[bool, bool]]]] = []
    for points in chains.values():
        if len(points) < 6:
            continue
        fit = _fit_circle(list(points))
        if fit is None:
            continue
        fx, fy, fr = fit
        if max(abs(math.hypot(x - fx, y - fy) - fr) for x, y in points) > BALLOON_RING_FIT_TOL_M:
            continue
        sides = {(x >= fx, y >= fy) for x, y in points}
        same = next(
            (
                arc
                for arc in arcs
                if math.hypot(arc[0] - fx, arc[1] - fy) <= HOLE_CENTER_TOL_M and abs(arc[2] - fr) <= HOLE_RADIUS_TOL_M
            ),
            None,
        )
        if same is None:
            arcs.append((fx, fy, fr, sides))
            continue
        same[3].update(sides)
    holes: list[tuple[tuple[float, float], list[float]]] = []
    for cx, cy, radius, sides in arcs:
        if len(sides) < 4:
            continue
        hole = next((h for h in holes if math.hypot(h[0][0] - cx, h[0][1] - cy) <= HOLE_CENTER_TOL_M), None)
        if hole is None:
            holes.append(((cx, cy), [radius]))
            continue
        hole[1].append(radius)
    return [PrintedHole(center, tuple(sorted(radii))) for center, radii in holes]


def _landings(annotation: Mapping[str, Any]) -> list[tuple[float, float]]:
    """Where an annotation's leaders end: its arrow tips, plus the last
    point of each COM leader no arrowhead lands on (``_arrowless_ends``; a
    cosmetic-thread callout dumps no display data, DetailItem357). A
    GetArrowHeadAtIndex2 record's width (index 6) is its head's length along
    the shaft (``arrowhead_segments``)."""
    arrows = [
        ((float(arrow[0]), float(arrow[1])), float(arrow[6]) if len(arrow) > 6 else 0.0)
        for arrow in (annotation.get("display") or {}).get("arrows") or ()
        if len(arrow) >= 2
    ]
    return [tip for tip, _head in arrows] + _arrowless_ends(_leader_ends(annotation), arrows)


def _landed_hole(point: tuple[float, float], holes: Sequence[PrintedHole]) -> int | None:
    """The hole whose ring ``point`` lies on, the nearest ring's; None off
    every ring."""
    best = min(
        (
            (abs(math.hypot(point[0] - hole.center[0], point[1] - hole.center[1]) - radius), index)
            for index, hole in enumerate(holes)
            for radius in hole.radii
        ),
        default=None,
    )
    if best is None or best[0] > HOLE_LANDING_TOL_M:
        return None
    return best[1]


def find_duplicate_thread_callouts(dump: Mapping[str, Any], sheet: SheetGeometry) -> list[Finding]:
    """Find leadered notes duplicating the thread of a hole callout's hole group.

    Ignores leaderless notes and separate hole callouts (which may represent
    distinct hole groups of the same thread, Codex P2 on b49e13940). Associates
    a note and hole callout by their leader landings on ``printed_holes`` (same
    hole, or matching the callout's ``NX`` count at that hole size), including
    cross-checking sheet annotations against view annotations (Codex P2 on
    b294b7f5f).
    """
    owners = [
        (str(view.get("name", "")), view.get("annotations") or ())
        for view in dump.get("views", ())
        if _view_visible(view)
    ]
    owners.append(
        (
            "sheet",
            [annotation for annotation in dump.get("sheet_annotations") or () if sheet_owned(annotation)],
        )
    )
    edges_of: dict[str, list[Segment]] = {}
    for annotation in sheet.annotations:
        if annotation.kind == "geometry":
            edges_of.setdefault(annotation.owner, []).extend(s for s in annotation.segments if s.role == "geometry")
    holes_of: dict[str, list[PrintedHole]] = {}

    def holes(view: str) -> list[PrintedHole]:
        if view not in holes_of:
            holes_of[view] = printed_holes(edges_of.get(view, ()))
        return holes_of[view]

    def landed(annotation: Mapping[str, Any], owner: str) -> set[tuple[str, int]]:
        """The (view, hole) pairs an annotation's leaders land on; a sheet
        annotation's may be in any view."""
        views = sorted(edges_of) if owner == "sheet" else [owner]
        return {
            (view, index)
            for point in _landings(annotation)
            for view in views
            if (index := _landed_hole(point, holes(view))) is not None
        }

    def one_group(
        note: Mapping[str, Any], note_owner: str, callout: Mapping[str, Any], callout_owner: str
    ) -> tuple[str, str] | None:
        """How the two call out one hole group, and the view they meet in."""
        ours, theirs = landed(note, note_owner), landed(callout, callout_owner)
        same = min(ours & theirs, default=None)
        if same is not None:
            return "same hole", same[0]
        count = _INSTANCES.match(_callout_text(callout))
        if count is None:
            return None
        instances = int(count.group(1))
        for (view, mine), (their_view, other) in sorted(product(ours, theirs)):
            printed = holes(view)
            if view != their_view or not printed[mine].same_size(printed[other]):
                continue
            if sum(hole.same_size(printed[other]) for hole in printed) == instances:
                return f"same {instances}X group", view
        return None

    def threads(annotation: Mapping[str, Any]) -> dict[tuple[Any, ...], str]:
        return thread_designations(_callout_text(annotation))

    shown = [(owner, a) for owner, members in owners for a in members if not is_hidden(a)]
    callouts = [(owner, a) for owner, a in shown if (a.get("dim") or {}).get("hole_callout")]
    notes = [
        (owner, a)
        for owner, a in shown
        if ANNOTATION_KINDS.get(int(a.get("type", 0))) == "note"
        and a.get("leaders")
        and not (a.get("note") or {}).get("balloon")
    ]
    findings = []
    for (note_owner, note), (callout_owner, callout) in product(notes, callouts):
        if "sheet" not in (note_owner, callout_owner) and note_owner != callout_owner:
            continue
        theirs = threads(callout)
        shared = [printed for key, printed in threads(note).items() if key in theirs]
        met = one_group(note, note_owner, callout, callout_owner) if shared else None
        if met is None:
            continue
        group, view = met
        findings.extend(
            Finding(
                kind="duplicate-thread-callout",
                sheet=str(dump.get("sheet", "")),
                a=f"hole-callout {callout.get('name', '')}",
                b=f"note {note.get('name', '')}",
                detail=(
                    f"note {note.get('name', '')!r} ({note_owner!r}) calls out thread {thread} on the "
                    f"{group} hole callout {callout.get('name', '')!r} ({callout_owner!r}) already calls "
                    f"out in {view!r}: one feature, called out twice"
                ),
                extra={"owner": view, "thread": thread, "association": group},
            )
            for thread in shared
        )
    return findings


def _point_box_distance(point: tuple[float, float], box: Box) -> float:
    dx = max(box.xmin - point[0], 0.0, point[0] - box.xmax)
    dy = max(box.ymin - point[1], 0.0, point[1] - box.ymax)
    return math.hypot(dx, dy)


def find_dimension_line_crossings(
    sheet: SheetGeometry, *, heights: float = DIM_CROSSING_TEXT_HEIGHTS
) -> list[Finding]:
    """A dimension line crossing ANOTHER dimension's extension line.

    Main's ruling b: ASME allows it when unavoidable, so it is advisory
    (``dim-line-crosses-extension``), and gating only where the crossing is
    through, or within ``heights`` text heights of, either dimension's text
    (``dim-line-crosses-extension-at-text``). One finding per pair, the worse,
    whichever dimension's line crosses the other's extension line.
    """
    def runs(role: str) -> list[tuple[AnnotationGeometry, list[Segment], Box]]:
        found = []
        for annotation in sheet.annotations:
            chosen = [s for s in annotation.segments if s.role == role]
            if chosen:
                found.append((annotation, chosen, union_boxes([s.box() for s in chosen])))
        return found

    worst_of: dict[tuple[str, str], tuple[bool, tuple[float, float], Segment, Segment, str, str]] = {}
    extended = runs("ext-line")
    for source, lines, line_box in runs("dim-line"):
        for target, extensions, extension_box in extended:
            if source.label == target.label or line_box.gap(extension_box) > COLLINEAR_TOL_M:
                continue
            worst = None
            for line in lines:
                for extension in extensions:
                    point = proper_crossing(
                        LeaderSegment(source.label, source.kind, line.x0, line.y0, line.x1, line.y1),
                        LeaderSegment(target.label, target.kind, extension.x0, extension.y0, extension.x1, extension.y1),
                        tol=1e-4,
                    )
                    if point is None:
                        continue
                    near = any(
                        _point_box_distance(point, box) <= heights * text_height(owner)
                        for owner in (source, target)
                        for box in owner.text_boxes
                    )
                    if worst is None or (near and not worst[0]):
                        worst = (near, point, line, extension)
            if worst is None:
                continue
            pair = tuple(sorted((source.label, target.label)))
            kept = worst_of.get(pair)
            if kept is not None and (kept[0] or not worst[0]):
                continue
            worst_of[pair] = (*worst, source.label, target.label)
    return [
        Finding(
            kind="dim-line-crosses-extension-at-text" if near else "dim-line-crosses-extension",
            sheet=sheet.name,
            a=a,
            b=b,
            detail=(
                f"dimension line of {a!r} {line.format_mm()} crosses "
                f"{b!r}'s extension line {extension.format_mm()}"
                + (" at its text" if near else "")
            ),
            at_mm=(point[0] * MM, point[1] * MM),
        )
        for near, point, line, extension, a, b in worst_of.values()
    ]


def _near_foreign_text(
    sheet: SheetGeometry,
    sources: Sequence[tuple[int, Segment]],
    *,
    kind: str,
    what: str,
    clearance: float,
) -> list[Finding]:
    """Each (source, text owner) pair where a source segment stands nearer
    than ``clearance`` to ANOTHER annotation's text box, at its nearest. A
    balloon is measured to its printed ring, not the ring's bounding square."""
    grid = SegmentGrid(sources)
    nearest: dict[tuple[int, int], tuple[float, Segment, Box]] = {}
    for target_index, target in enumerate(sheet.annotations):
        if target.kind == "geometry":
            continue
        for box in target.text_boxes:
            reach = Box(box.xmin - clearance, box.ymin - clearance, box.xmax + clearance, box.ymax + clearance)
            for owner, segment in grid.near(reach):
                if sheet.annotations[owner].label == target.label:
                    continue
                gap = (
                    segment_circle_distance(segment, target.circle)
                    if target.circle is not None
                    else segment_box_distance(segment, box)
                )
                key = (owner, target_index)
                if gap < clearance and (key not in nearest or gap < nearest[key][0]):
                    nearest[key] = (gap, segment, box)
    findings = []
    for (owner, target_index), (gap, segment, box) in nearest.items():
        source, target = sheet.annotations[owner], sheet.annotations[target_index]
        findings.append(
            Finding(
                kind=kind,
                sheet=sheet.name,
                a=source.label,
                b=target.label,
                detail=(
                    f"{what} of {source.label!r} {segment.format_mm()} stands {gap * MM:.2f}mm from "
                    f"{target.label!r}'s text {box.format_mm()} (clearance {clearance * MM:.1f}mm)"
                ),
                at_mm=tuple(value * MM for value in box.center()),
                extra={"gap_mm": gap * MM},
            )
        )
    return findings


def find_arrows_near_text(sheet: SheetGeometry, *, clearance: float = ARROW_TEXT_CLEARANCE_M) -> list[Finding]:
    """An arrowhead, or an outside arrow's tail, nearer than ``clearance`` to
    another annotation's text: gating, the fleet's arrow-to-text rule. That
    close the arrow reads as part of the text (MHA-DT-21 round 2: the 15.2's
    tail 0.2 mm over ADJUSTER ENTRY, the 10.7's arrow inside the 3.97's
    tolerance stack)."""
    sources = [
        (owner, segment)
        for owner, annotation in enumerate(sheet.annotations)
        for segment in (
            *(s for s in annotation.segments if s.role == "arrow"),
            *getattr(annotation, "arrow_tails", ()),
        )
    ]
    findings = _near_foreign_text(sheet, sources, kind="arrow-near-text", what="arrow", clearance=clearance)
    by_label = {annotation.label: annotation for annotation in sheet.annotations}
    return [
        finding
        for finding in findings
        if not _datum_seated_on_frame(by_label[finding.a], by_label[finding.b])
    ]


def _datum_seated_on_frame(source: AnnotationGeometry, target: AnnotationGeometry) -> bool:
    """A datum tag whose triangle stands on a feature-control frame's own
    border: the tag is attached to that frame (ASME Y14.5-2018 names a
    pattern datum by the symbol on the frame under its nX callout), so the
    frame's text is the triangle's feature, not a neighbour it crowds.  The
    knife mount's datum B on its dowel-pair frame (MHA-SM-02,
    _drawing_gdt.add_frame_datum_feature) seats its triangle's base on the
    frame's bottom border, 1.66 mm under the frame's 0.13.

    The whole triangle must stay outside the frame's box: seated on a border
    from outside, every one of its edges comes nearest the frame's text
    through that border (its slanted edges share the base's corners), while
    a triangle reaching into the frame does crowd the text and still gates."""
    if source.kind != "datum" or target.kind != "gtol":
        return False
    borders = [s for s in target.segments if s.role == "line"]
    arrows = [s for s in source.segments if s.role == "arrow"]
    if not borders or not arrows:
        return False
    xmin = min(min(s.x0, s.x1) for s in borders) + COLLINEAR_TOL_M
    xmax = max(max(s.x0, s.x1) for s in borders) - COLLINEAR_TOL_M
    ymin = min(min(s.y0, s.y1) for s in borders) + COLLINEAR_TOL_M
    ymax = max(max(s.y0, s.y1) for s in borders) - COLLINEAR_TOL_M
    interior = Box(xmin, ymin, xmax, ymax)
    if any(_segment_enters_box(arrow, interior) for arrow in arrows):
        return False
    return any(
        all(
            point_segment_distance(end, border) <= COLLINEAR_TOL_M
            for end in ((arrow.x0, arrow.y0), (arrow.x1, arrow.y1))
        )
        for arrow in arrows
        for border in borders
    )


def _segment_enters_box(segment: Segment, box: Box) -> bool:
    """Return True if a positive-length part of ``segment`` lies inside open ``box``.

    Uses Liang-Barsky clipping; border touches and collinear boundary runs do
    not count.
    """
    if box.xmin >= box.xmax or box.ymin >= box.ymax:
        return False
    dx, dy = segment.x1 - segment.x0, segment.y1 - segment.y0
    low, high = 0.0, 1.0
    for p, q in (
        (-dx, segment.x0 - box.xmin),
        (dx, box.xmax - segment.x0),
        (-dy, segment.y0 - box.ymin),
        (dy, box.ymax - segment.y0),
    ):
        if p == 0:
            if q <= 0:
                return False
            continue
        t = q / p
        if p < 0:
            low = max(low, t)
            continue
        high = min(high, t)
    return low < high


def find_extensions_near_text(sheet: SheetGeometry, *, clearance: float = ARROW_TEXT_CLEARANCE_M) -> list[Finding]:
    """An extension line within ``clearance`` of another annotation's text
    without running through it: advisory, since witnesses routinely pass
    close to neighbouring text (Main's ruling). Through it is
    ``text-on-line``, which gates."""
    sources = [
        (owner, segment)
        for owner, annotation in enumerate(sheet.annotations)
        for segment in annotation.segments
        if segment.role == "ext-line"
    ]
    return _near_foreign_text(sheet, sources, kind="extension-near-text", what="extension line", clearance=clearance)


def _collinear_overlap(segment: Segment, line: Segment, tol: float = COLLINEAR_TOL_M) -> tuple[tuple[float, float], float] | None:
    """Midpoint and length of the stretch where ``segment`` lies on ``line``."""
    if not line.length or not segment.length:
        return None
    ux, uy = (line.x1 - line.x0) / line.length, (line.y1 - line.y0) / line.length
    offsets = [((x - line.x0) * uy - (y - line.y0) * ux) for x, y in ((segment.x0, segment.y0), (segment.x1, segment.y1))]
    if max(abs(o) for o in offsets) > tol:
        return None
    t0 = (segment.x0 - line.x0) * ux + (segment.y0 - line.y0) * uy
    t1 = (segment.x1 - line.x0) * ux + (segment.y1 - line.y0) * uy
    low, high = max(min(t0, t1), 0.0), min(max(t0, t1), line.length)
    if high - low <= tol:
        return None
    middle = (low + high) / 2.0
    return (line.x0 + ux * middle, line.y0 + uy * middle), high - low


def find_lines_on_dimension_lines(sheet: SheetGeometry) -> list[Finding]:
    """Find leaders or section arrows collinear with another annotation's dimension line.

    Gating within ``COLLINEAR_TOL_M`` (Main's ruling); shared extension lines
    are exempt.
    """
    sources = [
        (annotation, segment)
        for annotation in sheet.annotations
        for segment in annotation.segments
        if segment.role in ("leader", "shoulder")
        or (annotation.kind == "section-line" and segment.role in ("arrow", "line"))
    ]
    targets = [
        (annotation, segment)
        for annotation in sheet.annotations
        for segment in annotation.segments
        if segment.role == "dim-line"
    ]
    findings = []
    seen = set()
    for source, segment in sources:
        for target, line in targets:
            if source.label == target.label or (source.label, target.label) in seen:
                continue
            overlap = _collinear_overlap(segment, line)
            if overlap is None:
                continue
            seen.add((source.label, target.label))
            point, length = overlap
            findings.append(
                Finding(
                    kind="line-on-dimension-line",
                    sheet=sheet.name,
                    a=source.label,
                    b=target.label,
                    detail=(
                        f"{segment.role} of {source.label!r} {segment.format_mm()} lies along "
                        f"{target.label!r}'s dimension line {line.format_mm()} for {length * MM:.2f}mm"
                    ),
                    at_mm=(point[0] * MM, point[1] * MM),
                    extra={"overlap_mm": length * MM},
                )
            )
    return findings


def _view_footprints(sheet: SheetGeometry, *, inset: float) -> list[tuple[str, Box]]:
    """Each orthographic view's printed extent: its model edges read from the
    PDF, or ``GetOutline``'s padded box inset by ``inset`` when none printed.
    Pictorial views are skipped: their box is mostly empty diagonal space.

    ``GetOutline`` pads the part by a few millimetres, so a symbol parked
    beside a view read as over it (knife-mount's Ra 0.8, 2 mm into the
    outline, 1.5 mm clear of the first edge); the printed edges do not.
    """
    printed = {
        annotation.owner: list(annotation.segments)
        for annotation in sheet.annotations
        if annotation.kind == "geometry"
    }
    views = []
    for view in sheet.views:
        if view.outline is None or not view.visible or view.pictorial:
            continue
        edges = printed.get(view.name)
        if edges:
            box = Box.from_points([p for s in edges for p in ((s.x0, s.y0), (s.x1, s.y1))])
        else:
            box = Box(
                view.outline.xmin + inset,
                view.outline.ymin + inset,
                view.outline.xmax - inset,
                view.outline.ymax - inset,
            )
        if box.xmin < box.xmax and box.ymin < box.ymax:
            views.append((view.name, box))
    return views


def find_view_overlaps(
    sheet: SheetGeometry, *, inset: float = DEFAULT_CROSSING_INSET_M
) -> list[Finding]:
    """Two views whose printed extents interpenetrate past VIEW_OVERLAP_TOL_M on
    both axes: one view dropped onto another. Ported from the retired element
    audit, the one class no other finder sees: text-on-view and text-on-line
    judge text, not bare geometry."""
    findings = []
    for (name_a, a), (name_b, b) in combinations(_view_footprints(sheet, inset=inset), 2):
        depth = a.overlaps(b, tol=VIEW_OVERLAP_TOL_M)
        if depth is None:
            continue
        findings.append(
            Finding(
                kind="view-overlap",
                sheet=sheet.name,
                a=f"view {name_a}",
                b=f"view {name_b}",
                detail=(
                    f"view {name_a!r} {a.format_mm()} overlaps view {name_b!r} "
                    f"{b.format_mm()} by {depth[0] * MM:.2f}x{depth[1] * MM:.2f}mm"
                ),
                at_mm=tuple(value * MM for value in a.center()),
                move_target_mm=_move_mm(a, b),
                extra={"depth_x_mm": depth[0] * MM, "depth_y_mm": depth[1] * MM},
            )
        )
    return findings


def find_text_on_view(
    sheet: SheetGeometry, *, inset: float = DEFAULT_CROSSING_INSET_M
) -> list[Finding]:
    """Find text printed over a foreign view's printed footprint (rule 14).

    Complements ``text-on-line`` by catching text sitting inside a foreign view
    between its edges (``_view_footprints``).
    """
    views = _view_footprints(sheet, inset=inset)
    findings = []
    for annotation in sheet.annotations:
        if annotation.kind == "geometry":
            continue
        for name, inner in views:
            if name == annotation.owner:
                continue
            for box in annotation.text_boxes:
                depth = box.overlaps(inner, tol=0.0)
                if depth is None:
                    continue
                findings.append(
                    Finding(
                        kind="text-on-view",
                        sheet=sheet.name,
                        a=annotation.label,
                        b=f"view {name}",
                        detail=(
                            f"text of {annotation.label!r} {box.format_mm()} prints over "
                            f"view {name!r} by {depth[0] * MM:.2f}x{depth[1] * MM:.2f}mm"
                        ),
                        at_mm=tuple(value * MM for value in box.center()),
                        move_target_mm=_move_mm(box, inner),
                        extra={"depth_x_mm": depth[0] * MM, "depth_y_mm": depth[1] * MM},
                    )
                )
    return findings


def find_unclaimed_text(model: SheetModel) -> list[Finding]:
    """Printed text no COM item claims: an annotation whose COM read failed
    (``_Reader`` counts it, but it prints) is invisible to every other check."""
    return [
        Finding(
            kind="pdf-text-unclaimed",
            sheet=model.geometry.name,
            a=f"pdf {text!r}",
            b="",
            detail=f"printed text {text!r} {box.format_mm()} has no COM annotation claiming it",
            at_mm=tuple(value * MM for value in box.center()),
        )
        for text, box in model.unclaimed
    ]


def find_edgeless_views(model: SheetModel) -> list[Finding]:
    """A view that printed no model edge: text over it cannot be checked.

    Shaded and draft views print images or other weights, and a template with
    another edge weight would blank every view. A pictorial view is advisory
    (its text-on-view check is skipped anyway)."""
    return [
        Finding(
            kind="view-edges-missing-pictorial" if pictorial else "view-edges-missing",
            sheet=model.geometry.name,
            a=f"view {name}",
            b="",
            detail=f"view {name!r} has an outline but no unclaimed printed model edge at a supported weight",
        )
        for name, pictorial in model.edgeless
    ]


def find_read_errors(dump: Mapping[str, Any]) -> list[Finding]:
    """COM reads the collector was refused on this sheet: each can hide ink."""
    errors = dump.get("read_errors") or {}
    if not errors:
        return []
    return [
        Finding(
            kind="com-read-errors",
            sheet=str(dump.get("sheet", "")),
            a="collector",
            b=", ".join(sorted(errors)),
            detail=f"{sum(errors.values())} refused COM read(s): {dict(sorted(errors.items()))}",
            extra={"read_errors": dict(errors)},
        )
    ]


def find_duplicate_annotations(
    dump: Mapping[str, Any], *, tol: float = DUPLICATE_POSITION_TOL_M
) -> list[Finding]:
    """Two visible annotations of the same type, owned by the same view (or
    the sheet), anchored at the same position: the second prints over the
    first. Every cone-gear sheet carried its centre mark twice (#913), and
    the overdraw thickens the ink a reader sees."""
    owners = [
        (str(view.get("name", "")), view.get("annotations") or ())
        for view in dump.get("views", ())
        if _view_visible(view)
    ]
    # Template annotations are the title block's, not the drawing's.
    owners.append(
        (
            "sheet",
            [annotation for annotation in dump.get("sheet_annotations") or () if sheet_owned(annotation)],
        )
    )
    findings = []
    for owner, members in owners:
        placed = [
            (annotation, _floats(annotation.get("pos")))
            for annotation in members
            if int(annotation.get("visible", 1) or 1) not in _HIDDEN_STATES
        ]
        placed = [(annotation, pos) for annotation, pos in placed if len(pos) >= 2]
        for (first, a), (second, b) in combinations(placed, 2):
            if int(first.get("type", 0)) != int(second.get("type", 0)):
                continue
            if math.hypot(a[0] - b[0], a[1] - b[1]) > tol:
                continue
            kind = ANNOTATION_KINDS.get(int(first.get("type", 0)), "other")
            findings.append(
                Finding(
                    kind="duplicate-annotation",
                    sheet=str(dump.get("sheet", "")),
                    a=f"{kind} {first.get('name', '')}",
                    b=f"{kind} {second.get('name', '')}",
                    detail=(
                        f"{kind} {first.get('name', '')!r} and {second.get('name', '')!r} in {owner!r} are "
                        f"anchored at the same point ({a[0] * MM:.2f},{a[1] * MM:.2f})mm: one prints over the other"
                        + ("" if first.get("display") != second.get("display") else ", identically")
                    ),
                    at_mm=(a[0] * MM, a[1] * MM),
                    extra={"owner": owner, "identical": first.get("display") == second.get("display")},
                )
            )
    return findings


def find_unmatched_text(model: SheetModel) -> list[Finding]:
    """COM text the printed PDF has no text object for: the audit is blind there.

    Symbol tokens print as paths and are exempt; anything else unmatched means
    the sheet printed something other than what COM reports, or not at all.
    """
    return [
        Finding(
            kind="text-unmatched",
            sheet=model.geometry.name,
            a=label,
            b=text,
            detail=f"{label!r}'s text {text!r} has no printed PDF text object near its position",
        )
        for label, text in model.unmatched
    ]


def find_ambiguous_leader_ink(sheet: SheetGeometry) -> list[Finding]:
    """A balloon leader the PDF printed more than one start for: the audit
    kept its COM start, so its own-text check reads the window, not the
    page (``_printed_leader_starts``)."""
    return [
        Finding(
            kind="leader-ink-ambiguous",
            sheet=sheet.name,
            a=annotation.label,
            b="",
            detail=(
                f"{annotation.label}: {len(ambiguity.starts)} printed strokes from its leader tip "
                f"({ambiguity.tip[0] * MM:.2f}, {ambiguity.tip[1] * MM:.2f}) mm start on or inside "
                "its ring: "
                + ", ".join(f"({x * MM:.2f}, {y * MM:.2f})" for x, y in ambiguity.starts)
            ),
            at_mm=(ambiguity.tip[0] * MM, ambiguity.tip[1] * MM),
            extra={"strokes": float(len(ambiguity.starts))},
        )
        for annotation in sheet.annotations
        for ambiguity in annotation.leader_ink_ambiguities
    ]


def _title_block_spans(dump: Mapping[str, Any]) -> list[tuple[str, Box]]:
    """Non-empty printed PDF text spans inside the title block's inner box."""
    layout = str(dump.get("layout") or "")
    spec = _TITLE_BLOCK_LAYOUTS.get(layout)
    if spec is not None:
        inner = spec["box"]
    else:
        title = _floats(dump.get("title_block"))
        if len(title) < 4:
            return []
        zone = dump.get("zone") or {}
        bottom = float(zone.get("bottom", 0.0) or 0.0)
        right = float(dump.get("width", title[2])) - float(zone.get("right", 0.0) or 0.0)
        inner = Box(title[0], max(title[1], bottom), min(title[2], right), title[3])
    found: list[tuple[str, Box]] = []
    for raw in (dump.get("ink") or {}).get("spans", ()):
        text = str(raw[0]).strip()
        if not text:
            continue
        box = Box(*_floats(raw[1:])[:4])
        cx, cy = box.center()
        if inner.xmin - 0.001 <= cx <= inner.xmax and inner.ymin <= cy <= inner.ymax + 0.001:
            found.append((text, box))
    return found


def find_title_block_text_overlaps(dump: Mapping[str, Any]) -> list[Finding]:
    """Two distinct printed PDF text spans inside the title block overlapping
    each other (e.g., a wrapped MATERIAL note printing over DRAWN PER ASME, #852)."""
    sheet_name = str(dump.get("sheet", ""))
    spans = _title_block_spans(dump)
    findings: list[Finding] = []
    for (text_a, box_a), (text_b, box_b) in combinations(spans, 2):
        depth = box_a.overlaps(box_b, tol=0.0)
        if depth is None:
            continue
        center = Box(
            max(box_a.xmin, box_b.xmin),
            max(box_a.ymin, box_b.ymin),
            min(box_a.xmax, box_b.xmax),
            min(box_a.ymax, box_b.ymax),
        ).center()
        findings.append(
            Finding(
                kind="title-block-text-overlap",
                sheet=sheet_name,
                a=f"title-block {text_a!r}",
                b=f"title-block {text_b!r}",
                detail=(
                    f"title-block text {text_a!r} {box_a.format_mm()} overlaps "
                    f"{text_b!r} {box_b.format_mm()} by "
                    f"{depth[0] * MM:.2f}x{depth[1] * MM:.2f}mm"
                ),
                at_mm=(center[0] * MM, center[1] * MM),
                extra={"depth_x_mm": depth[0] * MM, "depth_y_mm": depth[1] * MM},
            )
        )
    return findings


def find_title_block_cell_overflow(
    dump: Mapping[str, Any], *, tol: float = TITLE_BLOCK_RULE_TOL_M
) -> list[Finding]:
    """Printed PDF text inside the title block straddling a template cell
    divider rule (e.g., a wrapped MATERIAL line crossing into the ASME row or
    a long DWG. NO. overrunning the REV divider, #852)."""
    spec = _TITLE_BLOCK_LAYOUTS.get(str(dump.get("layout") or ""))
    if spec is None:
        return []
    sheet_name = str(dump.get("sheet", ""))
    findings: list[Finding] = []
    for text, box in _title_block_spans(dump):
        for rule_name, ry, rx0, rx1 in spec["h_rules"]:
            if box.ymin < ry - tol and box.ymax > ry + tol and box.xmax > rx0 + tol and box.xmin < rx1 - tol:
                findings.append(
                    Finding(
                        kind="title-block-cell-overflow",
                        sheet=sheet_name,
                        a=f"title-block {text!r}",
                        b=rule_name,
                        detail=(
                            f"title-block text {text!r} {box.format_mm()} crosses "
                            f"{rule_name} at y={ry * MM:.2f}mm"
                        ),
                        at_mm=(box.center()[0] * MM, ry * MM),
                        extra={"rule_mm": ry * MM},
                    )
                )
        for rule_name, rx, ry0, ry1 in spec["v_rules"]:
            if box.xmin < rx - tol and box.xmax > rx + tol and box.ymax > ry0 + tol and box.ymin < ry1 - tol:
                findings.append(
                    Finding(
                        kind="title-block-cell-overflow",
                        sheet=sheet_name,
                        a=f"title-block {text!r}",
                        b=rule_name,
                        detail=(
                            f"title-block text {text!r} {box.format_mm()} crosses "
                            f"{rule_name} at x={rx * MM:.2f}mm"
                        ),
                        at_mm=(rx * MM, box.center()[1] * MM),
                        extra={"rule_mm": rx * MM},
                    )
                )
    return findings


# Which finding kinds gate once LAYOUT_AUDIT_MODE is GATE.
GATING_KINDS = frozenset(
    {
        "text-clearance",
        "text-on-line",
        "leader-through-text",
        "leader-through-own-text",
        "leader-ink-ambiguous",
        "extension-through-own-text",
        "dim-line-through-own-text",
        "line-through-own-text",
        "leader-crosses-line",
        "shoulder-crosses-line",
        "leader-crosses-view",
        "leader-crosses-leader",
        "outside-border",
        "keep-out",
        "text-unmatched",
        "pdf-text-unclaimed",
        "view-edges-missing",
        "com-read-errors",
        "duplicate-annotation",
        "duplicate-thread-callout",
        "leader-over-part",
        "leader-crosses-section-line",
        "dim-line-crosses-extension-at-text",
        "line-on-dimension-line",
        "arrow-near-text",
        "merged-blocks",
        "tall-block",
        "text-on-view",
        "view-overlap",
        "title-block-text-overlap",
        "title-block-cell-overflow",
    }
)


# Gating kinds enforced fleet-wide even in REPORT mode (promoted once fleet
# count reaches zero; #901, #1105, #1124, #852). Held out pending clean fleet
# baselines: outside-border, keep-out, leader-through-own-text, and
# title-block-cell-overflow.
ENFORCED_KINDS: frozenset[str] = frozenset(
    {
        "com-read-errors",
        "duplicate-thread-callout",
        "leader-crosses-leader",
        "leader-crosses-section-line",
        "leader-ink-ambiguous",
        "leader-through-text",
        "line-on-dimension-line",
        "line-through-own-text",
        "merged-blocks",
        "shoulder-crosses-line",
        "title-block-text-overlap",
        "view-edges-missing",
    }
)
# Per-drawing kinds enforced under REPORT before fleet promotion:
# - fr-frame-assembly: short-leader balloon starts (draw_frame_assembly).
# - sm-knife-mount: all gating kinds (#1124 removed view-edges-missing exemption).
# - remaining stems: carry forward zero-finding checks from #2889's retired
#   element/local audits (text-clearance omitted on ch-rocker-arm and
#   dt-drive-train-assembly where one finding currently exists).
_RETIRED_ELEMENT_AUDIT = frozenset(
    {"outside-border", "keep-out", "text-on-view", "leader-crosses-view", "view-overlap"}
)
STEM_ENFORCED_KINDS: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        "fr-frame-assembly": frozenset({"leader-through-own-text"}),
        "sm-knife-mount": GATING_KINDS,
        **dict.fromkeys(
            ("ch-rocker-arm", "dt-drive-train-assembly"),
            _RETIRED_ELEMENT_AUDIT | {"text-on-line"},
        ),
        **dict.fromkeys(
            (
                "dt-cone-gear",
                "dt-cone-swing-platform",
                "dt-cone-tip-bushing",
                "dt-cone-tip-end-screw",
                "dt-cone-tip-gear",
                "dt-crank-handle-butt-cup",
                "dt-crank-handle-ferrule",
                "dt-crank-pinion",
                "dt-pinion-bracket",
                "pd-transgear-feed-pinion",
            ),
            _RETIRED_ELEMENT_AUDIT | {"text-clearance", "text-on-line"},
        ),
        "dt-cone-pivot-post": frozenset(
            {"text-on-line", "text-clearance", "outside-border", "keep-out", "leader-crosses-view"}
        ),
        "dt-pinion-arbor": frozenset({"text-on-line", "text-clearance"}),
        "dt-pinion-arbor-collar": frozenset({"text-on-line", "text-clearance", "duplicate-annotation"}),
        "pd-transgear-pivot-spacer": frozenset({"text-on-line", "text-clearance"}),
        **dict.fromkeys(
            (
                "pd-transgear-front-nut",
                "pd-transgear-thrust-washer",
                "pd-transgear-rear-bushing",
            ),
            frozenset(
                {"text-on-line", "text-clearance", "extension-through-own-text", "duplicate-annotation"}
            ),
        ),
        "fr-harmonic-base": _RETIRED_ELEMENT_AUDIT
        | {"text-clearance", "tall-block", "leader-through-own-text", "text-on-line"},
    }
)


def severity(finding: Finding) -> FindingSeverity:
    if finding.kind in GATING_KINDS:
        return FindingSeverity.GATING
    return FindingSeverity.ADVISORY


def enforced(mode: LayoutAuditMode, gating: Sequence[Finding], *, stem: str) -> list[Finding]:
    """The gating findings that fail drawing ``stem``'s leaf under ``mode``."""
    if mode is LayoutAuditMode.GATE:
        return list(gating)
    kinds = ENFORCED_KINDS | STEM_ENFORCED_KINDS.get(stem, frozenset())
    return [finding for finding in gating if finding.kind in kinds]


def audit_dump(dump: Mapping[str, Any]) -> list[Finding]:
    """Every layout finding on one dumped sheet, gating and advisory."""
    dump = printed_dump(dump)
    model = sheet_model(dump)
    sheet = model.geometry
    # Leaders through text have their own finder (which knows own vs foreign
    # rows); strip them here so one defect is not reported twice.
    unled = replace(
        sheet,
        annotations=tuple(
            replace(a, segments=tuple(s for s in a.segments if s.role != "leader"))
            for a in sheet.annotations
        ),
    )
    clearance = find_text_clearance(sheet)
    touching = {frozenset((f.a, f.b)) for f in clearance}
    merged = [f for f in find_merged_blocks(sheet) if frozenset((f.a, f.b)) not in touching]
    reported = touching | {frozenset((f.a, f.b)) for f in merged}
    on_line = find_text_on_line(unled)
    through = {frozenset((f.a, f.b)) for f in on_line}
    through_lines = {(frozenset((f.a, f.b)), tuple(f.extra["segment"])) for f in on_line}
    return _one_per_pair([
        *clearance,
        *merged,
        *find_tall_blocks(dump),
        *on_line,
        *find_text_on_view(sheet),
        *find_view_overlaps(sheet),
        *find_leader_through_text(sheet),
        *find_ambiguous_leader_ink(sheet),
        *find_lines_through_own_text(sheet),
        # A line through callout text also crosses its shoulder; deduplicate
        # only that exact line (another line crossing the shoulder still reports).
        *(
            f
            for f in find_leader_across_lines(sheet)
            if f.kind != "shoulder-crosses-line"
            or (frozenset((f.a, f.b)), tuple(f.extra["line"])) not in through_lines
        ),
        *find_leaders_over_part(sheet),
        *find_dimension_line_crossings(sheet),
        *find_lines_on_dimension_lines(sheet),
        *(f for f in find_arrows_near_text(sheet) if frozenset((f.a, f.b)) not in through),
        *(f for f in find_extensions_near_text(sheet) if frozenset((f.a, f.b)) not in through),
        *find_leader_crossings(sheet),
        *find_border_breaches(sheet),
        *find_title_block_text_overlaps(dump),
        *find_title_block_cell_overflow(dump),
        *find_unmatched_text(model),
        *find_unclaimed_text(model),
        *find_edgeless_views(model),
        *find_read_errors(dump),
        *find_duplicate_annotations(dump),
        *find_duplicate_thread_callouts(dump, sheet),
        *(f for f in find_text_separation(sheet) if frozenset((f.a, f.b)) not in reported),
    ])


def _one_per_pair(findings: Sequence[Finding]) -> list[Finding]:
    """The first finding of each kind per pair: moving one annotation clears
    them all, so a two-row callout crossed by one line is one defect, not two
    (knife-mount's Ø12.00 / THRU)."""
    kept: dict[tuple[str, str, str], Finding] = {}
    for finding in findings:
        kept.setdefault((finding.kind, finding.a, finding.b), finding)
    return list(kept.values())


def finding_record(stem: str, finding: Finding) -> dict[str, Any]:
    return {"stem": stem, "severity": severity(finding).value, **finding.to_dict()}


REPORT_SCHEMA = 1


def replace_text(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` whole or not at all: into a temporary file
    beside it, then renamed over it. A crash mid-write leaves no torn file
    at ``path`` and no temporary behind. The caller removes the previous
    file before the work that produces ``text`` (``run_layout_audit``), so
    a failed run leaves nothing to be read as its output (Codex, #902)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def report_sheet(dump: Mapping[str, Any]) -> dict[str, Any]:
    """A dump as the report keeps it: the page's strokes become a count.

    Thousands of strokes per sheet would dominate the cached report; the PDF
    they came from is itself a cached drawing output, and a replay re-reads
    it (``diagnostics/layout_calibration.py --pdf-dir``). Findings carry their
    offending segments in their detail.
    """
    sheet = dict(dump)
    ink = dict(dump.get("ink") or {})
    if "strokes" in ink:
        ink["stroke_count"] = len(ink.pop("strokes"))
        sheet["ink"] = ink
    if "sketch_strokes" in ink:
        ink["sketch_stroke_count"] = len(ink.pop("sketch_strokes"))
        sheet["ink"] = ink
    return sheet


def audit_report(
    stem: str, mode: LayoutAuditMode, dumps: Sequence[Mapping[str, Any]]
) -> tuple[dict[str, Any], list[Finding]]:
    """One drawing's layout report and its gating findings.

    The report is the drawing task's cached ``layout-audit/<stem>.json``: the
    summary, every finding, and every sheet dump, so a leaf restored from the
    remote cache replays exactly what the building seat saw.
    """
    records = []
    gating = []
    counts: dict[str, int] = {}
    for dump in dumps:
        for finding in audit_dump(dump):
            records.append(finding_record(stem, finding))
            counts[finding.kind] = counts.get(finding.kind, 0) + 1
            if severity(finding) is FindingSeverity.GATING:
                gating.append(finding)
    report = {
        "schema": REPORT_SCHEMA,
        "stem": stem,
        "mode": mode.value,
        "summary": {
            "sheets": len(dumps),
            "findings": dict(sorted(counts.items())),
            "gating": len(gating),
            "hidden_layer": {
                str(dump.get("sheet", "")): hidden
                for dump in dumps
                if (hidden := hidden_layer_count(dump))
            },
            "degenerate_lines": {
                str(dump.get("sheet", "")): degenerate
                for dump in dumps
                if (degenerate := degenerate_line_count(dump))
            },
        },
        "findings": records,
        "sheets": [report_sheet(dump) for dump in dumps],
    }
    return report, gating
