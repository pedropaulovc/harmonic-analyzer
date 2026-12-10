"""Every traveler zeroes X, Y and Z on the work with the 3D probe.

Issue #3867 (owner 2026-11-29: the 3D touch probe on the FluidNC probe pin
sets the zeros, and nothing but the probe goes on the work; since 2026-12-07
the probe is a XUNKUANER WP-500 and the tool setter a Bobbercycle, owner's
probing manual cncjs-whb04b6-el400-integration PR #40): the mechanical edge
finder and the end mill dragged on a feeler leaf gave way to the probe. The
shop's standing page (row "Zeroing") sets every zero as the owner's probing
manual does (owner rulings 2026-12-08/09): on the trigger the controller
latched, never where the probe stopped, by the probe widget (X, Y on its
Zero tab, Z by Z zero + setter reference), a step's entry then typed from
the DRO; without the widget, the manual's own fallbacks (Appendix C's Z
macro, Appendix A's X/Y by hand), never a stop-based ``G38.2``. A side
entry carries the probe's effective radius, half the calibrated effective
tip in the inventory (``cnc.toml`` ``cnc.touch-probe``, the WP-500's at F30
mm/min, owner ruling 2026-12-08, #4213); a plan whose recipe needs it
carries it as ``process.probe_radius_mm``.

Across every printed string of an enrolled plan, its pictures' text and the
standing page:

- no edge finder, unless the plan keeps it for a named reason in
  :data:`KEEP_EDGE_FINDER` (the probe cannot reach there);
- no Z zero set by a hand touch (a tool dragged on a feeler leaf or a gauge
  block), unless kept for a named reason in :data:`KEEP_HAND_Z` (the probe
  cannot reach there), and no plate or puck on the work;
- no ``G38`` (a stop-based touch) and no two-touch midpoint read where the
  probe stopped (``half the DRO``, two readings ``equal and opposite``, a
  ``standing Z touch``): the standing page's Reading a size and Z zero +
  setter reference read on the latched trigger (#4253);
- the probe radius the standing page and the plans print is the inventory's,
  in inches to four places.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterator

import pytest

import _process_plans
import _shop_equipment
from test_traveler_inches import picture_text, printed

IN = 25.4

EDGE_FINDER = re.compile(r"\bedge[- ]?find(?:er|ing)?\b|\bedge[- ]?found\b|\bthe finder\b|\bfinder's\b", re.IGNORECASE)
# A Z zero set at a hand touch: a G10 L20 that is not a shift at the stopped
# tool, in a string that drags a tool on a leaf or a block.
HAND_TOUCH = re.compile(r"\bfeeler\b|\bleaf\b|\bdrag(?:s|ging)?\b", re.IGNORECASE)
Z_SET = re.compile(r"G10 L20 P1 Z(?!<the DRO Z)")
# A plate or puck on the work: a plan never zeroes on one (the 3D probe does).
PLATE_ON_WORK = re.compile(r"\b(?:Z|touch) plate\b|\bpuck\b|\bZ<T\b", re.IGNORECASE)
# A stop-based touch or a reading taken where the probe stopped (#4253).
G38 = re.compile(r"G38\.\d")
STOP_READ = re.compile(
    r"\bhalf (?:the|that|of the) (?:DRO|reading)|\bequal and opposite\b|\bstanding Z touch\b"
    r"|\baverage (?:the two |[XYZ] )?(?:DRO )?(?:[XYZ] )?readings?\b",
    re.IGNORECASE,
)
# A probe offset printed as a value: G10 L20 P1 X-.0571.
RADIUS_WORD = re.compile(r"G10 L20 P1 [XY]([−-]?\.\d{4})\b")

# Plans that keep the edge finder: {stem: {exact printed text: why the 3D
# probe cannot do it}}. The text must still print, or the entry goes.
_THIN_EDGE = "the stop plate is .040 thick: the probe's 3 mm ball would reach the block's side under its locating edge"
# The stop and fence (.074-.079 tall) keep their top edges' .008 air
# chamfer, so .066-.071 of flat face stands over the plate; a ball resting
# on the plate has its centre .0625 up, leaving .0035-.0085 for the touch.
# The probe's stylus and body are not the limit (#3906, owner 2026-12-01:
# the body's face 2.00 above the ball's centre).
_LOW = "the end stop and fence stand only .074-.079 over the plate: the 3 mm ball cannot get below their tops without riding on the plate"
# N, the foot's end, is .20 tall and .70 right of the strap, whose top
# stands 2.23-2.28 above the seat before Setup 6 faces it. The probe's body
# (Ø1.654, its face 1.358 above the ball's centre; the WP-500's nominal,
# gauges.touch-probe-3d) would come down below the strap's top while
# reaching .90 past N; the edge finder's slim shank does not.
_DEEP = "on N, .20 tall and .70 from the strap, the probe's body would come down on the strap's top: the edge finder's slim shank reaches it"
KEEP_EDGE_FINDER: dict[str, dict[str, str]] = {
    "ms_stop_plate": {
        "the edge finder, then the 3D probe.": _THIN_EDGE,
        "Edge finder (900 rpm) on the plate's locating edge from the left, its tip in the .040 plate only (too thin for the ball), `G10 L20 P1 X-.1000` (locating edge .0000 − edge finder radius .1000).": _THIN_EDGE,
    },
    "ch_rocker_strap": {
        "The .200 edge finder at 900 rpm (the stop and fence stand only .08 over the plate) on the end stop's face: `G10 L20 P1 X.1000`; then at X {{cad.hub_x_in:.3f}} (the hub station), on the fence face: `G10 L20 P1 Y-.1000` (its .100 radius each time). Edge finder out": _LOW,
    },
    "ch_rocker_strap_tl_sub_plate": {
        "(edge finder: they stand only .074 over the plate, too low for the probe's ball)": _LOW,
        "Spindle off: tap guide out, the edge finder in the collet (Z-free swap: no Measure tool). Tip on the plate top in front of the fence over a .002 leaf: note Z; lift, pull the leaf; Z to the noted Z + .035 (tip .037 over the plate, .037 under the .074 fence and stop tops). Spindle on at its switch, set 900 rpm by hand. Finder on the cut fence face from the front, at its middle, between the notches: `G10 L20 P1 Y-.1000` (fence face .0000 − edge finder radius .1000); on the cut stop face from the right: `G10 L20 P1 X.1000` (stop face .0000 + edge finder radius .1000).": _LOW,
        "Spindle off at its switch, stopped: edge finder out, 3D probe in": "the edge finder kept for the cut fence and stop faces comes out before the probe goes in: " + _LOW,
    },
    "dt_arbor_pedestal": {
        "Edge finder (900 rpm), not the probe (on N, .20 tall, its body would come down on the strap's top .70 away): its tip about .10 in above the seat, on the foot, on N from the right, `G10 L20 P1 X.1000` (N .0000 + edge finder radius .1000).": _DEEP,
        "the .200 edge finder, its tip on the foot above the parallels.": _DEEP,
    },
    "pd_feed_rack": {
        "edge finder (900 rpm), its tip .008 over the crests": "the rod's centre stands .008 over the crests: the probe's 3 mm ball would meet the crests before the rod's widest point",
        "the edge finder in": "the probe comes out before the edge finder goes in for the rod touches over the crests, which the probe's ball cannot reach",
        "Edge finder out.": "the edge finder kept for the rod touches over the crests comes out after them",
    },
}
# Plans that keep a hand Z touch: {stem: {exact printed text: why the 3D
# probe cannot set that zero}}.
# A saw's file loads no tool, so the saw is zeroed on its own tooth.
_SAW_TOOTH = "the slitting saw is the tool and its file loads none: its own tooth is zeroed on the face, which the probe cannot stand in for"
_SAW = "the Z0 is set at the slitting saw's own lower face, which the tool setter cannot measure, so the saw itself touches the work on the leaf"
# An involute gear cutter on its arbor is the tool and its file loads none:
# the Z0 is the cutter's own central plane, found from a tooth's flat side.
_GEAR_CUTTER = "the gear cutter is the tool and its file loads none: the Z0 is the cutter's own central plane, which neither the probe nor the tool setter can find, so a tooth's flat side touches the work on the leaf"
KEEP_HAND_Z: dict[str, dict[str, str]] = {
    "ch_amplitude_bar": {
        "until a .002 leaf just drags under the saw on that bar's top; `G10 L20 P1 Z<that bar's L-to-R reading + .0020>`": _SAW,
    },
    "ch_connecting_rod": {
        "until a .002 feeler leaf just drags under the saw on the fork's F face; `G10 L20 P1 Z{{process.fork_touch_z_mm:in.4dot}}`": _SAW,
    },
    "dt_alignment_pinion": {
        "until a {{process.leaf_in:.3dot}} leaf just drags between that tooth's flat side and the crest: `G10 L20 P1 Z<half of D + .0020 + half of w>`": _GEAR_CUTTER,
    },
    "dt_cone_gear": {
        "until a {{process.leaf_in:.3dot}} feeler blade just drags between that tooth's lower flat side and the block's top: `G10 L20 P1 Z<w/2 + {{process.leaf_in:.4dot}} − A>`": _GEAR_CUTTER,
    },
    "dt_cone_tip_block": {
        "until a .002 leaf just drags under that tooth on W (the file loads no tool: the saw itself is zeroed); `G10 L20 P1 Z<the E-to-W reading taken before clamping + .0020>`.": _SAW_TOOTH,
    },
    "dt_cone_tip_gear": {
        "until a {{process.leaf_in:.3dot}} feeler blade just drags between that end and the crest: `G10 L20 P1 Z<D/2 + {{process.leaf_in:.4dot}} + H − {{process.bit_radius_in:.4dot}}>`": "the Z0 is the fly cutter bit's axis, the form's centreline, inside the fly cutter bar's cross hole: the tool setter cannot measure a fly cutter's bit and its file loads no tool, so the fly cutter bar's own end is touched on the work and the bit's height over that end, read with calipers, is added",
    },
    "dt_crank_drive_gear": {
        "until a {{process.leaf_in:.3dot}} leaf just drags between that tooth's flat side and the block's top: `G10 L20 P1 Z<{{process.z_factor:.4dot}} × D − {{process.z_sub_in:.4dot}} + half of w − (R − K)>`": _GEAR_CUTTER,
    },
    "dt_crank_pinion": {
        "until a {{process.leaf_in:.3dot}} leaf just drags between that tooth's flat side and the crest: `G10 L20 P1 Z<half of D + .0020 + half of w>`": _GEAR_CUTTER,
    },
    "dt_cylinder_gear": {
        "until a {{process.leaf_in:.3dot}} leaf just drags between a tooth's lower flat side and the block's top: `G10 L20 P1 Z<Zb + {{process.leaf_in:.4dot}} + half of w>`": "the gear cutter is the tool and its file loads none: its own tooth's flat side is zeroed on the probed gauge block (the stub arbor's nut under it would meet the rims before a tooth met their crest)",
        "A {{process.leaf_in:.3dot}} leaf under the saw on the block: `G10 L20 P1 Z<Zb + {{process.leaf_in:.4dot}} + half of s>`": _SAW,
    },
    "pd_feed_rack": {
        "(the probe's ball would drop between them): `G10 L20 P1 Z.0020`": "the Z0 face is the 32 DP crests (.098 apart): the 3 mm ball drops between them unless it sits on a crest, and where the crests fall along X is not known in that setup; the end mill's end spans several",
    },
    "pd_rack_pinion": {
        "and the block's top: `G10 L20 P1 Z<.0020 + half of w − C>`": "the form cutter is the tool and its file loads none: its own central plane is zeroed, from a tooth's flat side on the 1-2-3 block whose height under the arbor's axis the lever indicator read; the tool setter would meet the stub arbor's nut, not the cutter",
    },
    "pd_transgear_feed_pinion": {
        "between that tooth's flat side and the block's top: `G10 L20 P1 Z<K + .0020 + half of w>`": "the form cutter is the tool and its file loads none: its own central plane is zeroed, from a tooth's flat side on the 1-2-3 block whose height the probe read; the tool setter would meet the stub arbor's nut, not the cutter",
    },
    "pd_transgear_knob_shaft": {
        "until a {{process.leaf_in:.3dot}} leaf just drags between that tooth's flat side and the crest: `G10 L20 P1 Z<half of D + .0020 + half of w>`": _GEAR_CUTTER,
        "until the {{process.leaf_in:.3dot}} leaf just drags under its flat side: `G10 L20 P1 Z<half of D + .0020 + half of w>`": _GEAR_CUTTER,
    },
}
# The standing page's shop-values row names the edge finder's radius for the
# plans above that keep it (#3993): it sets no zero itself.
_STANDING_FINDER = "names the radius the plans in KEEP_EDGE_FINDER print"
KEEP_STANDING_FINDER: dict[str, str] = {
    "Edge finder radius": _STANDING_FINDER,
    ".1000: half its .200 tip (tools.edge-finder).": _STANDING_FINDER,
}


def probe() -> dict:
    """The probe's calibration (inventory cnc.toml ``cnc.touch-probe``)."""
    return _shop_equipment.load()["cnc"]["touch-probe"]


def probe_radius_in() -> str:
    """The effective radius as a traveler prints it: inches, four places."""
    return f"{probe()['effective_tip_dia_mm'] / 2 / IN:.4f}".removeprefix("0")


def standing_texts() -> Iterator[tuple[str, str]]:
    path = _process_plans.SHOP_DIR / "standing.toml"
    yield from printed(tomllib.loads(path.read_text(encoding="utf-8")), "standing")


def plan_texts(stem: str) -> list[tuple[str, str]]:
    path = _process_plans.plan_path(stem)
    texts = list(printed(tomllib.loads(path.read_text(encoding="utf-8")), stem))
    for svg in sorted((path.parent / "diagrams").glob("*.svg")):
        texts += picture_text(svg)
    return texts


def _kept(text: str, kept: dict[str, str]) -> str:
    for phrase in kept:
        text = text.replace(phrase, "")
    return text


def findings(
    texts: list[tuple[str, str]], keep_finder: dict[str, str], keep_hand_z: dict[str, str], plan: bool = True
) -> list[str]:
    found = []
    radius = probe_radius_in()
    for where, text in texts:
        bare = _kept(text, keep_finder)
        found += [f"{where}: …{bare[max(0, m.start() - 30):m.end() + 30]}… (the 3D probe)" for m in EDGE_FINDER.finditer(bare)]
        bare = _kept(text, keep_hand_z)
        if HAND_TOUCH.search(bare) and Z_SET.search(bare):
            found.append(f"{where}: a Z zero set at a hand touch (the 3D probe): …{bare[:120]}…")
        if plan:
            found += [f"{where}: …{m[0]}… (only the 3D probe sets a zero on the work)" for m in PLATE_ON_WORK.finditer(text)]
            found += [f"{where}: …{m[0]}… (read on the latched trigger: Reading a size, Z zero + setter reference)" for m in G38.finditer(text)]
            found += [f"{where}: …{m[0]}… (read on the latched trigger: Reading a size)" for m in STOP_READ.finditer(text)]
        bare = _kept(text, keep_finder)
        # A probe offset within .003 of the radius that is not it (a
        # stale calibration), the bare ball's radius, or the .200 edge
        # finder's .1000 carried over. Sums such as radius + skim pass.
        for m in RADIUS_WORD.finditer(bare):
            value = m[1].lstrip("−-")
            near = abs(float(value) - float(radius)) <= 0.003
            if value != radius and (near or value in {".0625", ".0626", ".1000"}):
                found.append(f"{where}: {m[0]} is not the probe's radius {radius}")
    return found


# A side touch leaves the ball beside the work, below its top: a rapid
# across must come after a raise (Codjiflo #3879 r8). The touch may close
# the op before (the next op's first rapid is then the move away).
SIDE_TOUCH = re.compile(r"G10 L20 P1 [XY]|\btoward [+−-][XY]\b|\bfrom [+−-][XY]\b|\b[XY]0 (?:on|\()|\bX0 Y0\b|\b[XY]0 and [XY]0\b")
RAPID_XY = re.compile(r"MDI (?:`G0[^`]*[XY]|the table's `G0`)")
RAISE = re.compile(r"\braise\b|\bZ up\b|\bup clear\b|\bprobe out\b|\bclear of the (?:work|shank)\b|\bmachine top\b|\bback the probe off\b|\brun [a-z]+(?:-[a-z0-9]+)+", re.IGNORECASE)
# A Reading a size step (a midway zero, a face's place, a middle) ends with
# the ball beside the last face it touched, whatever raise it makes between
# its touches: its sentence counts as one side touch.
READING = re.compile(r"\bReading a size\b")
SENTENCE_END = re.compile(r"\.(?:\s|$)")


def unraised_rapids(stem: str) -> list[str]:
    plan = tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))
    found = []
    for si, setup in enumerate(plan.get("setups", []), 1):
        beside = False
        for oi, op in enumerate(setup.get("operations", [])):
            text = op.get("instruction_detailed") or op.get("instruction", "")
            pos = 0
            for m in RAPID_XY.finditer(text):
                beside = _beside(beside, text[pos:m.start()])
                pos = m.end()
                if beside:
                    found.append(f"{stem} Setup {si} op {oi}: {text[max(0, m.start() - 60):m.end()]}… (raise Z first)")
                beside = False
            beside = _beside(beside, text[pos:])
    return found


def _beside(beside: bool, segment: str) -> bool:
    """Whether the ball ends the segment beside the work: the later of the
    last side touch and the last raise decides."""
    touch = max((m.end() for m in SIDE_TOUCH.finditer(segment)), default=-1)
    for m in READING.finditer(segment):
        # A rapid inside the step's own sentence comes between its touches.
        end = SENTENCE_END.search(segment, m.end())
        touch = max(touch, end.start() if end else m.end())
    lift = max((m.end() for m in RAISE.finditer(segment)), default=-1)
    if touch == lift == -1:
        return beside
    return touch > lift


@pytest.mark.parametrize(
    "segment",
    [
        "Y0 midway between its sides as Reading a size says, from −Y first; between them raise, cross over and lower. ",
        "Repeat Setup 2's X0 Y0 (the blank was turned over), then ",
        "3D probe Y0 on the fixed jaw and X0 on T, then ",
    ],
)
def test_a_side_touch_after_a_raise_leaves_the_ball_beside(segment: str) -> None:
    assert _beside(False, segment)


def test_a_raise_after_a_reading_lifts_the_ball_clear() -> None:
    assert not _beside(False, "X0 midway between its walls as Reading a size says, from −X first. Raise Z clear; ")


def test_the_table_rapid_is_a_rapid() -> None:
    assert RAPID_XY.search("MDI the table's `G0` for this half")


@pytest.mark.parametrize("stem", _process_plans.TRAVELER_STEMS)
def test_no_rapid_from_a_side_touch_without_a_raise(stem: str) -> None:
    assert unraised_rapids(stem) == []


@pytest.mark.parametrize("stem", _process_plans.TRAVELER_STEMS)
def test_every_traveler_zeroes_with_the_probe(stem: str) -> None:
    found = findings(plan_texts(stem), KEEP_EDGE_FINDER.get(stem, {}), KEEP_HAND_Z.get(stem, {}))
    assert found == [], "\n".join(found)


@pytest.mark.parametrize("table", [KEEP_EDGE_FINDER, KEEP_HAND_Z], ids=["edge-finder", "hand-z"])
def test_every_kept_hand_method_still_prints_and_says_why(table: dict[str, dict[str, str]]) -> None:
    stale = []
    for stem, kept in table.items():
        texts = [text for _, text in plan_texts(stem)]
        for phrase, why in kept.items():
            if not why.strip():
                stale.append(f"{stem}: {phrase!r} keeps no reason")
            if not any(phrase in text for text in texts):
                stale.append(f"{stem}: {phrase!r} no longer prints")
    assert stale == [], "\n".join(stale)


def test_the_standing_page_zeroes_on_the_latched_trigger() -> None:
    texts = list(standing_texts())
    # No stop-based touch anywhere on the page (owner 2026-12-09): no zero
    # at the stop position, and no G38.2 fallback.
    assert not any(G38.search(text) for _, text in texts)
    zeroing = [text for _, text in texts if "the trigger the controller latched" in text]
    assert len(zeroing) == 1, "the standing page prints the zeroing once"
    text = zeroing[0]
    radius = probe_radius_in()
    assert "never from where the probe stopped" in text
    assert "Zero tab" in text and "Z zero + setter reference" in text
    assert f"the probe radius, {radius}" in text
    assert f"`G10 L20 P1 X<n − {radius}>` touching toward +X, `X<n + {radius}>` toward −X" in text
    assert "`G10 L20 P1 X<the DRO X + n>`" in text
    # The fallbacks are the manual's: Appendix C's Z macro, and for X and Y
    # (no macro) Appendix A's "3D probe out of service" line.
    assert "Appendix C): Z by the macro named `0 Z zero + setter reference`" in text
    assert "never sent as printed (it would zero where the probe stopped)" in text
    assert "Appendix A (3D probe out of service) says: no XY probing, zero X and Y by hand" in text
    assert findings(texts, KEEP_STANDING_FINDER, {}, plan=False) == []


def test_the_standing_page_pins_are_the_controllers() -> None:
    controller = _shop_equipment.load()["cnc"]["pm-30mv-controller"]
    pins = {key: controller[key].split()[0] for key in ("probe_pin", "toolsetter_pin")}
    text = next(text for _, text in standing_texts() if "Status shows" in text)
    assert f"`{pins['probe_pin']}` (probe), `{pins['toolsetter_pin']}` (setter)" in text


def test_plan_probe_radii_are_the_inventory_radius() -> None:
    # A plan's {{process.*}} values are its [parameters] (a family plan's
    # parts may carry their own).
    wrong, seen = [], 0
    for stem in _process_plans.TRAVELER_STEMS:
        plan = tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))
        parts = plan.get("parts", [])
        tables = [plan.get("parameters", {})] + [part.get("parameters", {}) for part in (parts.values() if isinstance(parts, dict) else parts)]
        for table in tables:
            for key, value in table.items():
                if key.startswith("probe_radius") and key.endswith("_mm"):
                    seen += 1
                    if abs(value - probe()["effective_tip_dia_mm"] / 2) > 1e-9:
                        wrong.append(f"{stem}: parameters.{key} = {value}")
    assert seen, "no plan carries probe_radius_mm: the check would pass on nothing"
    assert wrong == [], "\n".join(wrong)


@pytest.mark.parametrize(
    "text",
    [
        "Edge finder (900 rpm): on the fixed jaw's face, G10 L20 P1 Y-.1000.",
        "the DRO X less the finder's .100 radius is the wall",
        "Next piece: this setup again from its edge-find.",
        "Console M6 T1. Spindle stopped, its tip just dragging a .002 feeler leaf on the top: G10 L20 P1 Z.0020.",
        "T1, spindle off, just dragging on a .200 gauge block: G10 L20 P1 Z.2000.",
        "Z plate on the plate's top, clip on T1: `G10 L20 P1 Z<T>`.",
        "The puck on the table: `G10 L20 P1 Z.5000`.",
        "3D probe on the face: `G38.2 X.2000 F3.0`, `G10 L20 P1 X-.0571`.",
        "3D probe on the face: `G91 G38.2 X.2000 F1.18`, `G90`, `G10 L20 P1 X-.0571`.",
        "Touch: `G10 L20 P1 X0`; on the right side toward −X, `G10 L20 P1 X<half the DRO X reading>`.",
        "Touch both sides again at that Z: the two DRO X readings are equal and opposite within .0010.",
        "MDI `G0 X1.0000 Y0`. The standing Z touch: `G10 L20 P1 Z0`.",
        "Probe its −Y and +Y sides past the jaws and average the two DRO Y readings.",
        "3D probe on the face from the left: `G10 L20 P1 X-.0550`.",
        "3D probe on the face from the left: `G10 L20 P1 X-.0626`.",
        "3D probe on the face from the left: `G10 L20 P1 X-.1000`.",
    ],
)
def test_hand_zeroing_and_a_stray_touch_are_caught(text: str) -> None:
    assert findings([("plan", text)], {}, {}) != []


@pytest.mark.parametrize(
    "text",
    [
        "3D probe on the fixed jaw's face from −Y: `G10 L20 P1 Y-.0571`.",
        "3D probe, ball over the plate's top: `G10 L20 P1 Z0`.",
        "3D probe, ball over the table: `G10 L20 P1 Z.5000`.",
        "With the axes stopped, `G10 L20 P1 Z<the DRO Z + .0020>` lowers Z0 .0020; the .002 leaf then slides.",
        "3D probe: X0 midway between the walls as Reading a size says, toward −X first; `G0 X0`.",
    ],
)
def test_probe_zeroing_passes(text: str) -> None:
    assert findings([("plan", text)], {}, {}) == []


def test_a_kept_hand_method_needs_its_exact_text() -> None:
    text = "Edge finder (900 rpm) on the 1/16 in slot's wall: G10 L20 P1 X-.1000."
    assert findings([("plan", text)], {text: "the slot is narrower than the ball's over-travel"}, {}) == []
    assert findings([("plan", text)], {"Edge finder (900 rpm) on the slot": "why"}, {}) != []
