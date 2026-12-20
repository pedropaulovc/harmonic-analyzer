"""Every traveler zeroes X, Y and Z on the work with the 3D probe.

Issue #3867 (owner 2026-11-29: the 3D touch probe on the FluidNC probe pin
sets the zeros, and nothing but the probe goes on the work; since 2026-12-07
the probe is a XUNKUANER WP-500 and the tool setter a Bobbercycle, owner's
probing manual cncjs-whb04b6-el400-integration PR #40): the mechanical edge
finder and the end mill dragged on a feeler leaf gave way to the probe. The
shop's standing page (row "Zeroing") sets every zero as the owner's probing
manual does (owner rulings 2026-12-08/09): on the trigger the controller
latched, never where the probe stopped, by the probe widget (X, Y on its
Zero tab and the corner the step names, Z by Z zero + setter reference);
without the widget, the manual's own fallbacks (Appendix C's Z macro,
Appendix A's X/Y by hand), never a stop-based ``G38.2``. A step prints the
widget's action, never a touch entry, and puts a face not at 0 at its value
n by one offset from that zero, ``G10 L20 P1 X<the DRO X + n>`` (the
convention the owner approved on #4476, 2026-12-12). The widget's X, Y zero
holds the probe's effective radius, half the calibrated effective tip in the
inventory (``cnc.toml`` ``cnc.touch-probe``, the WP-500's at F30 mm/min,
owner ruling 2026-12-08, #4213); a plan whose recipe needs it carries it as
``process.probe_radius_mm``.

Across every printed string of an enrolled plan, its pictures' text and the
standing page:

- no edge finder, anywhere (owner ruling 2026-12-11: every traveler
  assumes the WP-500 probe and the Bobbercycle setter; the earlier
  low-, thin- and deep-face edge-finder exceptions are revoked);
- no Z zero set by a hand touch (a tool dragged on a feeler leaf or a gauge
  block), unless kept for a named reason in :data:`KEEP_HAND_Z` (the probe
  cannot reach there), and no plate or puck on the work;
- no touch entry: no ``G10 L20 P1`` on X or Y but an offset from the DRO
  (``G10 L20 P1 X-.0571``, a bound value and ``Y<the mean depth − .0571>``
  all set the zero where the ball stands, typed at the stop), unless kept
  for a named reason in :data:`KEEP_SET_XY` (no probe touches there: a
  cutter's own tip on a leaf, a DTI-centred spindle, a zero carried by a
  ``G0``), and none on Z but an offset or a kept hand touch (``G10 L20 P1
  Z0`` at a probe touch is the widget's Z zero + setter reference);
- no ``G38`` (a stop-based touch) and no two-touch midpoint read where the
  probe stopped (``half the DRO``, two readings ``equal and opposite``, a
  ``standing Z touch``): the standing page's Reading a size and Z zero +
  setter reference read on the latched trigger (#4253);
- every Z0 shift a plan prints, ``G10 L20 P1 Z<the DRO Z …>``, is followed
  by Setter reference with current tool before its sentence ends and before
  the file runs again: the next file's ``M6`` Measure tool refuses a ``G54``
  Z moved since the last reference (probing manual section 4, "Any new Z0
  needs a new reference"). Not where the tool in is one the setter cannot
  measure: a :data:`KEEP_HAND_Z` text, or a shift kept for a named reason
  in :data:`KEEP_NO_SETTER`;
- the probe radius the standing page prints and the plans' parameters hold
  is the inventory's, in inches to four places.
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
Z_SET = re.compile(r"G10 L20 P[1-6] Z(?!<the DRO Z)")
# A plate or puck on the work: a plan never zeroes on one (the 3D probe does).
PLATE_ON_WORK = re.compile(r"\b(?:Z|touch) plate\b|\bpuck\b|\bZ<T\b", re.IGNORECASE)
# A stop-based touch or a reading taken where the probe stopped (#4253).
G38 = re.compile(r"G38\.\d")
STOP_READ = re.compile(
    r"\bhalf (?:the|that|of the) (?:DRO|reading)|\bequal and opposite\b|\bstanding Z touch\b"
    r"|\baverage (?:the two |[XYZ] )?(?:DRO )?(?:[XYZ] )?readings?\b",
    re.IGNORECASE,
)
# A touch entry: a G10 L20 P1 (or P2-P6, a G55-G59 setup) that sets the zero
# where the ball stands instead of offsetting the widget's zero from the DRO
# (#4476).
TOUCH_ENTRY = re.compile(r"G10 L20 P[1-6] ([XYZ])(?!<the DRO \1\b)")
# A Z0 shift and its setter reference. The reference must come before the
# shift's sentence ends and before the file runs again (a run on the old
# reference is what the reference guards); alternatives ("-37 …, -38 …,
# then Setter reference with current tool") share one.
# A G55-G59 setup's shift (P2-P6) is left out: those setups take their
# setter reference back on `G54` before a file's `M6` measures there.
Z_SHIFT = re.compile(r"G10 L20 P1 Z<the DRO Z[^<>]*>")
SETTER_REFERENCE = re.compile(r"\bsetter reference with current tool\b", re.IGNORECASE)
SHIFT_END = re.compile(r"\b(?:re-?)?run\b|\.(?:\s|$)", re.IGNORECASE)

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
    "ch_rocker_strap": {
        "until a .002 leaf just drags under that insert on the bare plate: `G10 L20 P1 Z.0020`": "the Z0 is set at the 2 in Tri Fly's own insert: the tool setter searches under the spindle's axis, where it would touch the cutter's body, not its inserts on the 1 in rim (their drop below the body is unmeasured), so the insert itself touches the plate on the leaf, no setter reference is taken with it in, and the probe's Z zero + setter reference is restored before the next measured tool (owner ruling 2026-12-11)",
    },
    "dt_alignment_pinion": {
        "until a {{process.leaf_in:.3dot}} leaf just drags between that tooth's flat side and the crest: `G10 L20 P1 Z<half of D + .0020 + half of w>`": _GEAR_CUTTER,
    },
    "dt_cone_gear": {
        "until a {{process.leaf_in:.3dot}} feeler blade just drags between that tooth's lower flat side and the block's top: `G10 L20 P2 Z<w/2 + {{process.leaf_in:.4dot}} − A>`": _GEAR_CUTTER,
    },
    "dt_cone_tip_block": {
        "until a .002 leaf just drags under that tooth on W (the file loads no tool: the saw itself is zeroed); `G10 L20 P1 Z<the E-to-W reading taken before clamping + .0020>`.": _SAW_TOOTH,
    },
    "dt_cone_tip_gear": {
        "until a {{process.leaf_in:.3dot}} feeler blade just drags between that end and the crest: `G10 L20 P2 Z<D/2 + {{process.leaf_in:.4dot}} + H − {{process.bit_radius_in:.4dot}}>`": "the Z0 is the fly cutter bit's axis, the form's centreline, inside the fly cutter bar's cross hole: the tool setter cannot measure a fly cutter's bit and its file loads no tool, so the fly cutter bar's own end is touched on the work and the bit's height over that end, read with calipers, is added; this brings the form near the axis for the pinch",
        "until the form pinches it from below: `G10 L20 P2 Z<(the DRO Z − Zt) ÷ 2>`": "the Z0 is the form's own centre, which neither the probe nor the tool setter can find: the form pinches a feeler blade on the leaves' top and from below, and Z0 is set midway between the two hand touches (#3944)",
    },
    "dt_crank_drive_gear": {
        "until a {{process.leaf_in:.3dot}} leaf just drags between that tooth's flat side and the block's top: `G10 L20 P2 Z<{{process.z_factor:.4dot}} × D − {{process.z_sub_in:.4dot}} + half of w − (R − K)>`": _GEAR_CUTTER,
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
        "between that tooth's flat side and the block's top: `G10 L20 P2 Z<K + .0020 + half of w>`": "the form cutter is the tool and its file loads none: its own central plane is zeroed, from a tooth's flat side on the 1-2-3 block whose height the probe read; the tool setter would meet the stub arbor's nut, not the cutter",
    },
    "pd_transgear_knob_shaft": {
        "until a {{process.leaf_in:.3dot}} leaf just drags between that tooth's flat side and the crest: `G10 L20 P1 Z<half of D + .0020 + half of w>`": _GEAR_CUTTER,
        "until the {{process.leaf_in:.3dot}} leaf just drags under its flat side: `G10 L20 P1 Z<half of D + .0020 + half of w>`": _GEAR_CUTTER,
    },
}

# X or Y zeros set to a value where no probe touches: {stem: {exact printed
# text: why}}. A gear or form cutter, a fly cutter's bit or a saw is the
# tool and its file loads none: its own tip is set off the work's outside
# on a leaf, which neither the probe nor the setter can stand in for.
_CUTTER_TIP = "the cutter is the tool and its file loads none: its own tooth's tip is set off the work's outside on the leaf, which the probe cannot stand in for"
# A socket's zero carried by a `G0` to its transferred X and Y: the spindle
# stands on that place and the offset is set there; no probe touches.
_G0_CARRIED = "a zero carried by a `G0`: the spindle is moved to the socket's transferred X and Y and the socket's offset is set where it stands; no probe touches there"
KEEP_SET_XY: dict[str, dict[str, str]] = {
    "dt_alignment_pinion": {
        "until the {{process.leaf_in:.3dot}} leaf just drags: `G10 L20 P1 Y<{{process.first_run_shallow_in:.4dot}} − {{process.leaf_in:.4dot}}>`": _CUTTER_TIP,
    },
    "dt_cone_gear": {
        "until the {{process.leaf_in:.3dot}} feeler blade just drags between the tooth's tip and the outside: `G10 L20 P2 Y<{{process.first_run_shallow_in:.4dot}} − {{process.leaf_in:.4dot}}>`": _CUTTER_TIP,
    },
    "dt_cone_tip_gear": {
        "until the {{process.leaf_in:.3dot}} feeler blade just drags between the bit's tip and the leaves' outside: `G10 L20 P2 Y<{{process.first_run_shallow_in:.4dot}} − {{process.leaf_in:.4dot}}>`": "the fly cutter bar's bit is the tool and its file loads none: the bit's own tip is set off the work's outside on the leaf, which the probe cannot stand in for",
    },
    "dt_crank_drive_gear": {
        "until the {{process.leaf_in:.3dot}} leaf just drags between the tooth's tip and the blank's outside: `G10 L20 P2 Y<{{process.first_run_shallow_in:.4dot}} − {{process.leaf_in:.4dot}}>`": _CUTTER_TIP,
    },
    "dt_crank_pinion": {
        "until the {{process.leaf_in:.3dot}} leaf just drags between the tooth's tip and the tips' outside: `G10 L20 P1 Y<−.0020 − half of (D − {{process.od_nominal_in:.4dot}})>`": _CUTTER_TIP,
    },
    "dt_cylinder_gear": {
        "until the {{process.leaf_in:.3dot}} leaf just drags between the tooth's tip and blank 5's tips: `G10 L20 P1 Y<{{process.first_run_shallow_in:.4dot}} − {{process.leaf_in:.4dot}}>`": _CUTTER_TIP,
        "until the {{process.leaf_in:.3dot}} leaf just drags between the saw's rim and that tip (it stands {{process.saw_tip_drop_in:.4dot}} inside the tips' circle at the space): `G10 L20 P1 Y<{{process.saw_tip_drop_in:.4dot}} − {{process.leaf_in:.4dot}}>`": "the slitting saw is the tool and its file loads none: its own rim is set off a tooth tip on the leaf, which the probe cannot stand in for",
    },
    "fr_harmonic_base": {
        "`G10 L20 P3 X0 Y0` (`G56`)": _G0_CARRIED,
        "`G10 L20 P5 X0 Y0` (`G58`)": _G0_CARRIED,
    },
    "pd_feed_rack": {
        "Then `G10 L20 P1 X0`: X0 is on the tooth": "no touch: the spindle stands where `G0` put it from the probed X0, so the line carries that zero over to the tooth exactly",
        "then `G10 L20 P1 X<the hole's E + t>`: X0 is on the LEFT end again": "no touch: the spindle stands at the tooth's X0 by `G0`, so the line carries the zero back to the probed LEFT end exactly",
    },
    "pd_rack_pinion": {
        "until the {{process.leaf_in:.3dot}} leaf just drags between the tooth's tip and the blank's outside: `G10 L20 P1 Y<half of {{process.od_nominal_in:.4dot}} − R − .0020>`": _CUTTER_TIP,
    },
    "pd_transgear_disc_hub": {
        "until all four read within .001. Then `G10 L20 P1 X0 Y0`": "no touch: the spindle's axis is indicated onto the pilot's with the DTI, a centre the probe widget's Zero tab has no corner for",
    },
    "pd_transgear_feed_pinion": {
        "until the {{process.leaf_in:.3dot}} leaf just drags between the tooth's tip and the tips' outside: `G10 L20 P2 Y<half of ({{process.od_nominal_in:.4dot}} − D) − .0020>`": _CUTTER_TIP,
    },
    "pd_transgear_knob_shaft": {
        "until the {{process.leaf_in:.3dot}} leaf just drags between the tooth's tip and the tips: `G10 L20 P1 Y<half of ({{process.od_nominal_in:.4dot}} − D) − .0020>`": _CUTTER_TIP,
        "until the tooth drags on both flanks at once: it sits at the last depth cut. `G10 L20 P1 Y<the depth written last>`": "the form cutter is the tool and its file loads none: its own tooth, seated in the last cut, sets the depth, which the probe cannot stand in for",
        "At Y{{process.y_index_in:.4dot}}: `G10 L20 P1 Y<{{process.y_index_in:.4dot}} − (new − {{process.first_pass_in:.4dot}})>`": "no touch: the form cutter stands at the index Y by `G0`, so the line deepens the cut from that known place by the written amount",
    },
}

# Z0 shifts printed without a setter reference: {stem: {exact printed text:
# why the tool in when it is shifted is one the setter cannot measure}}
# (a slitting saw, a gear or form cutter, a fly cutter, a face mill: the
# setter would touch its body or arbor, not its edge; #4476).
_SAW_SHIFT = "the slitting saw is in: the setter cannot measure it (its file loads no tool and takes no Measure tool), so the shift moves the saw's own Z0 and no reference is taken"
KEEP_NO_SETTER: dict[str, dict[str, str]] = {
    "ch_amplitude_bar": {
        "Tight with ledges in band: `G10 L20 P1 Z<the DRO Z − s>`": _SAW_SHIFT,
    },
    "ch_connecting_rod": {
        "Width tight, near tine in band: `G10 L20 P1 Z<the DRO Z − s>`": _SAW_SHIFT,
    },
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
    texts: list[tuple[str, str]],
    keep_hand_z: dict[str, str],
    plan: bool = True,
    keep_set_xy: dict[str, str] | None = None,
    keep_no_setter: dict[str, str] | None = None,
) -> list[str]:
    found = []
    for where, text in texts:
        found += [f"{where}: …{text[max(0, m.start() - 30):m.end() + 30]}… (the 3D probe)" for m in EDGE_FINDER.finditer(text)]
        bare = _kept(text, keep_hand_z)
        hand = bool(HAND_TOUCH.search(bare) and Z_SET.search(bare))
        if hand:
            found.append(f"{where}: a Z zero set at a hand touch (the 3D probe): …{bare[:120]}…")
        unset = _kept(bare, keep_set_xy or {})
        found += [
            f"{where}: …{unset[max(0, m.start() - 40):m.end() + 20]}… is a touch entry: print the widget's action (Zero tab and corner, Z zero + setter reference), then any offset as `G10 L20 P1 {m[1]}<the DRO {m[1]} + n>`"
            for m in TOUCH_ENTRY.finditer(unset)
            if not (hand and m[1] == "Z")
        ]
        if plan:
            found += [f"{where}: …{m[0]}… (only the 3D probe sets a zero on the work)" for m in PLATE_ON_WORK.finditer(text)]
            found += [f"{where}: …{m[0]}… (read on the latched trigger: Reading a size, Z zero + setter reference)" for m in G38.finditer(text)]
            found += [f"{where}: …{m[0]}… (read on the latched trigger: Reading a size)" for m in STOP_READ.finditer(text)]
            found += [f"{where}: {shift} needs 'then Setter reference with current tool' after it, in its sentence" for shift in unreferenced_shifts(_kept(bare, keep_no_setter or {}))]
    return found


def plan_findings(stem: str) -> list[str]:
    return findings(
        plan_texts(stem),
        KEEP_HAND_Z.get(stem, {}),
        keep_set_xy=KEEP_SET_XY.get(stem, {}),
        keep_no_setter=KEEP_NO_SETTER.get(stem, {}),
    )


def unreferenced_shifts(text: str) -> list[str]:
    """Each Z0 shift not followed by Setter reference with current tool
    before its sentence ends or the file runs again."""
    found = []
    for m in Z_SHIFT.finditer(text):
        end = SHIFT_END.search(text, m.end())
        if not SETTER_REFERENCE.search(text, m.end(), end.start() if end else len(text)):
            found.append(f"…{text[max(0, m.start() - 40):m.end()]}…")
    return found


# A side touch leaves the ball beside the work, below its top: a rapid
# across must come after a raise (Codjiflo #3879 r8). The touch may close
# the op before (the next op's first rapid is then the move away).
SIDE_TOUCH = re.compile(r"G10 L20 P1 [XY]|\bZero tab (?:XY|[XY])\b|\btoward [+−-][XY]\b|\bfrom [+−-][XY]\b|\b[XY]0 (?:on|\()|\bX0 Y0\b|\b[XY]0 and [XY]0\b")
RAPID_XY = re.compile(r"MDI (?:`G0[^`]*[XY]|the table's `G0`)")
RAISE = re.compile(r"\braise\b|\bZ up\b|\bup clear\b|\bprobe out\b|\bclear of the (?:work|shank)\b|\bmachine top\b|\bback the probe off\b|\brun [a-z]+(?:-[a-z0-9]+)+", re.IGNORECASE)
# A Reading a size step (a midway zero, a face's place, a middle) ends with
# the ball beside the last face it touched, whatever raise it makes between
# its touches: its sentence counts as one side touch.
READING = re.compile(r"\bReading a size\b")
SENTENCE_END = re.compile(r"\.(?:\s|$)")


def unraised_rapids(stem: str) -> list[str]:
    plan = tomllib.loads(_process_plans.plan_path(stem).read_text(encoding="utf-8"))
    return plan_unraised_rapids(plan, stem)


def _step_texts(op: dict, key: str) -> list[str]:
    return [step["text"] for step in op.get(key, [])]


# Each sheet's text of an op: the pro sheet prints `instruction` and `steps`,
# the hobby sheet its `instruction_detailed` and `steps_detailed`, each in
# place of the pro field when present.
_PROFILES = {
    "pro": lambda op: [op.get("instruction", ""), *_step_texts(op, "steps")],
    "hobby": lambda op: [
        op.get("instruction_detailed") or op.get("instruction", ""),
        *(_step_texts(op, "steps_detailed") or _step_texts(op, "steps")),
    ],
}


def plan_unraised_rapids(plan: dict, stem: str) -> list[str]:
    """Each XY rapid that a sheet prints while the ball is still beside the
    work, each sheet read on its own (its ops run in order)."""
    found = []
    for profile, texts in _PROFILES.items():
        for si, setup in enumerate(plan.get("setups", []), 1):
            beside = False
            for oi, op in enumerate(setup.get("operations", [])):
                for text in texts(op):
                    pos = 0
                    for m in RAPID_XY.finditer(text):
                        beside = _beside(beside, text[pos:m.start()])
                        pos = m.end()
                        # A rapid moves the ball at the height it stood: beside
                        # (inside a bore it touched, say) it stays beside.
                        if beside:
                            found.append(f"{stem} {profile} Setup {si} op {oi}: {text[max(0, m.start() - 60):m.end()]}… (raise Z first)")
                    beside = _beside(beside, text[pos:])
    return found


def _rapids_plan(*operations: dict) -> dict:
    return {"setups": [{"operations": list(operations)}]}


def test_the_pro_instruction_is_read_beside_a_detailed_one() -> None:
    op = {
        "instruction": "`G10 L20 P1 X-.0571`, then MDI `G0 X1.0000`.",
        "instruction_detailed": "`G10 L20 P1 X-.0571`; raise Z clear, then MDI `G0 X1.0000`.",
    }
    found = plan_unraised_rapids(_rapids_plan(op), "s")
    assert len(found) == 1 and " pro " in found[0]


def test_steps_are_read_and_carry_the_ball_across_ops() -> None:
    touch = {"steps": [{"kind": "action", "text": "`G10 L20 P1 Y-.0571`."}]}
    rapid = {"steps": [{"kind": "action", "text": "MDI `G0 Y.5000`."}]}
    found = plan_unraised_rapids(_rapids_plan(touch, rapid), "s")
    assert [f.split()[1] for f in found] == ["pro", "hobby"]


def test_a_rapid_out_of_a_bore_after_a_rapid_to_its_centre_is_caught() -> None:
    op = {"instruction": "`G10 L20 P1 X-.0571`, MDI `G0 X<half that reading>`, then MDI `G0 X2.0000`."}
    found = plan_unraised_rapids(_rapids_plan(op), "s")
    # The rapid to the centre and the one out of the bore, on both sheets.
    assert sum(f.endswith("then MDI `G0 X… (raise Z first)") for f in found) == 2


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
    found = plan_findings(stem)
    assert found == [], "\n".join(found)


def test_every_kept_text_still_prints_and_says_why() -> None:
    stale = []
    for table in (KEEP_HAND_Z, KEEP_SET_XY, KEEP_NO_SETTER):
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
    # A step prints the widget's action; a face not at 0 takes one offset
    # from that zero, and a Z one its setter reference (#4476).
    assert "BL probes toward +X and +Y, BR toward −X and +Y, TL toward +X and −Y, TR toward −X and −Y" in text
    assert "A step names the widget's action, never a line that sets the zero itself" in text
    assert "`G10 L20 P1 X<the DRO X + n>` puts the face just zeroed at n (Y, Z alike); after a Z one, Setter reference with current tool" in text
    # The fallbacks are the manual's: Appendix C's Z macro, and for X and Y
    # (no macro) Appendix A's "3D probe out of service" line.
    assert "Appendix C): Z by the macro named `0 Z zero + setter reference`" in text
    assert "Appendix A (3D probe out of service) says: no XY probing, zero X and Y by hand" in text
    assert findings(texts, {}, plan=False) == []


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
        # A touch entry (#4476): the widget sets the zero, an offset moves it.
        "3D probe on the fixed jaw's face from −Y: `G10 L20 P1 Y-.0571`.",
        "In `G55`, 3D probe on the marked end from the right: `G10 L20 P2 X.0571`.",
        "on the part's RIGHT end (N) toward −X, `G10 L20 P1 X.0571` (right end .0000 + probe radius .0571).",
        "Zero tab Y, corner BL, on the fixed jaw; `G10 L20 P1 Y<the mean of the two pre-face depths − .0571>`.",
        "3D probe on the LEFT end: `G10 L20 P1 X{{process.x_set_mm:in.4dot}}`.",
        "3D probe, ball over the plate's top: `G10 L20 P1 Z0`.",
        "3D probe, ball over the sawn top's highest corner: `G10 L20 P1 Z.0200` (the skim).",
        # A Z0 shift with no setter reference before the file runs again.
        "Cold-finished patch left: `G10 L20 P1 Z<the DRO Z + .0100>`, re-run, then `G10 L20 P1 Z<the DRO Z − .0100>`, then Setter reference with current tool.",
        "A sawn patch left: `G10 L20 P1 Z<the DRO Z + .0100>`. Then Setter reference with current tool and run it again.",
        "Ball over the pad: Z zero + setter reference. SHORT back: `G10 L20 P1 Z<the DRO Z − .0300>` (takes .0300).",
    ],
)
def test_hand_zeroing_and_a_stray_touch_are_caught(text: str) -> None:
    assert findings([("plan", text)], {}) != []


@pytest.mark.parametrize(
    "text",
    [
        "3D probe. Zero tab Y, corner BL: ball .10 below jaw top, on the fixed jaw. Zero tab X, corner BL: on the blank's LEFT end. Raise Z clear; ball over parallel: Z zero + setter reference. Probe out.",
        "Zero tab X, corner BL, on the N ends; Zero tab Y, corner BL, on the fixed jaw; then `G10 L20 P1 Y<the DRO Y + the mean of this back's two recorded pre-face depths>`.",
        "Zero tab X, corner BL: on the left end. `G10 L20 P1 X<the DRO X − .5000>` (left end at −.5000).",
        "Cold-finished patch left: `G10 L20 P1 Z<the DRO Z + .0100>`, then Setter reference with current tool; re-run, then `G10 L20 P1 Z<the DRO Z − .0100>`, then Setter reference with current tool, for next blank.",
        "Over size: lower `G54` Z by the excess, then Setter reference with current tool; run it again.",
        "Ball over each corner: Z zero + setter reference at each. Then `G10 L20 P1 Z<the DRO Z + d>`, d = .0200 − (the highest written − the last written) ÷ 25.4, and Setter reference with current tool. Probe out.",
        "-37 `G10 L20 P1 Z<the DRO Z + .8355>` (.8335 + skim .0020), -38 `G10 L20 P1 Z<the DRO Z + 1.2715 − s>`, then Setter reference with current tool; that file again.",
        "3D probe: X0 midway between the walls as Reading a size says, toward −X first; `G0 X0`.",
    ],
)
def test_probe_zeroing_passes(text: str) -> None:
    assert findings([("plan", text)], {}) == []


def test_a_kept_hand_z_needs_its_exact_text() -> None:
    text = "until a .002 leaf just drags under the saw on the bar's top: `G10 L20 P1 Z.0020`"
    assert findings([("plan", text)], {text: "the saw is the tool and its file loads none"}) == []
    assert findings([("plan", text)], {"under the saw on the bar's top": "why"}) != []


def test_a_kept_cutter_set_needs_its_exact_text() -> None:
    text = "until the .002 leaf just drags between the tooth's tip and the tips: `G10 L20 P1 Y<half of (1.0000 − D) − .0020>`"
    assert findings([("plan", text)], {}, keep_set_xy={text: "the cutter's own tip"}) == []
    assert findings([("plan", text)], {}, keep_set_xy={"between the tooth's tip and the tips": "why"}) != []


def test_a_shift_with_the_saw_in_needs_its_exact_text() -> None:
    text = "Tight: `G10 L20 P1 Z<the DRO Z − s>`, s = .105 − largest entering pin + .001; rerun and recheck."
    shift = "Tight: `G10 L20 P1 Z<the DRO Z − s>`"
    assert findings([("plan", text)], {}) != []
    assert findings([("plan", text)], {}, keep_no_setter={shift: "the saw is in"}) == []


def test_an_edge_finder_is_never_kept() -> None:
    text = "Edge finder (900 rpm) on the 1/16 in slot's wall: G10 L20 P1 X-.1000."
    assert findings([("plan", text)], {text: "the slot is narrower than the ball"}) != []
    assert findings([("plan", text)], {}, keep_set_xy={text: "the slot is narrower than the ball"}) != []
