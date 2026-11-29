r"""Kinematic probe: verify the crank drives the paper feed (codex #189).

Turning the crank sprocket must propagate through every mated stage of the feed
train (paper-drive rework E8):

    selected crank wheel -> (Belt/Chain tooth ratio) -> selected knob wheel
      -> (mated) -> drive collar -> (Lock) -> knob shaft (integral 15T gear)
      -> (GEAR 15:150) -> 150T reducer disc -> (Lock) -> 12T feed pinion
      -> (rack-pinion, pi * 10.16 / rev) -> platen

Opens the saved default-`free` paper-drive assembly, adds a temporary angle mate
on the crank wheel's Right-plane dihedral, rebuilds, and checks each downstream
stage. All rotating parts spin about global Z, so every check compares signed Z
rotations (ratio and direction):

  * Belt/Chain (`EngageBelt`, `PulleyDiameters` set to `N * pitch / pi` rather
    than tip-face ODs) turns the knob wheel at the exact tooth ratio in the
    same direction as the crank (an external gear mate would reverse).
  * Drive collar and knob shaft (integral 15T) match the knob wheel's signed Z
    angle (codex #189 :592).
  * GEAR mate turns the 150T disc at 15:150 reversed (`GEAR_SENSE`).
  * Feed pinion turns with the disc (Lock mate, same axis).
  * Platen translates by ``pi * FEED_PD * (dTheta_feed / 360)``, checked signed
    against the measured pinion angle (`FEED_SIGN` encodes physical tooth
    contact; flip the mate, not the constant) and end-to-end against
    ``NET_RACK_TRAVEL_PER_CRANK_REV``.

SolidWorks chain-pattern instances cannot be mated to sprockets, so link travel
is best-effort: the probe drags the Dynamic pattern's seed link along the loop
and logs whether a downstream link moved. The document is discarded unsaved.

Run (SolidWorks already open)::

    uv run python cad\scripts\build_kinematic_probe.py
"""

from __future__ import annotations

import math
import sys
from typing import Any

from _chain import CRANK_PITCH_R, loop_point_tangent
from _check import check, log
from _component_references import bind_component_selectors
from _paths import OUT_SLDASM
from _session import run_build
from _assembly import (
    angle_driver,
    component_names,
    component_origin,
    component_transform,
    named_ref,
)

import _telemetry
import pd_transgear_removable_spec as removable
from _session import discard_open_documents as _discard_open_documents

# Coupled ratios read the mounted selection and gear parts' authorities;
# rack-pinion travel is pi*FEED_PD per feed-pinion revolution.
from build_pd_paper_drive_assembly import (
    CHAIN_CRANK_CENTRE,
    DISC_TEETH,
    FEED_PD,
    KNOB_SHAFT_XY,
    SPARE_GEAR_POS,
    THIRD_TEETH,
)
from paper_drive_geom import NET_RACK_TRAVEL_PER_CRANK_REV

DRIVE_DEG = 30.0    # crank test rotation
CRANK_TOL = 2.0     # deg: two-sided bound on the temporary driver
# Belt/Chain uses N * pitch / pi (not tip-face ODs); assert exact tooth ratio
# and same-sense rotation.
from paper_drive_geom import CHAIN_RATIO  # noqa: E402

GEAR_RATIO = THIRD_TEETH / DISC_TEETH  # 15:150 = 0.1 reduction gear mate
# Ratio error bound for d_knob / d_crank from one solve of the linear belt
# coupling. Live T12/T24 read +30.00 -> +15.00 deg within +/-0.005 deg
# (memory/belt-chain-feature-com-binding.md); budget 4x that per reading
# (READ_SLACK_DEG). Offline contracts check this band separates wrong ratios.
READ_SLACK_DEG = 0.02  # deg per sprocket angle reading (4x live 2-dp bound)
CHAIN_RATIO_TOL = READ_SLACK_DEG * (1.0 + CHAIN_RATIO) / (DRIVE_DEG - CRANK_TOL)
ANG_TOL = 1.2  # deg: collar and knob shaft tracking knob wheel
LIN_TOL = 0.05      # mm: 30-deg crank feeds ~0.133 mm (1:20 net); catches dropped or mis-ratioed rack mate
# Signed rotation senses (codex #189: magnitude-only checks miss reversed mates
# that feed backward). Kept here rather than in the build script (precedent:
# 29f1282) so flipping a calibration only reruns verify:kinematics.
GEAR_SENSE = -1.0  # sign of (disc Z) / (knob shaft Z): external 15:150 mesh
# Physical tooth-contact sense from live SW drag test (2026-07-07: old -1 value
# masked a backward-feeding platen-axis mate). Do not edit this constant to
# match a broken model; flip rack_pinion_mate(flip=...) in build_pd_paper_drive_assembly.
FEED_SIGN = +1.0    # sign of (platen dX) / (feed-pinion signed-Z deg)


def measured_chain_ratio(d_knob: float, d_crank: float) -> float:
    """Knob / crank ratio of two measured spins (0 for an unmoved crank)."""
    return d_knob / d_crank if d_crank else 0.0


def check_chain_ratio(d_knob: float, d_crank: float) -> None:
    """Raise unless ``d_knob / d_crank`` matches ``CHAIN_RATIO`` within ``CHAIN_RATIO_TOL``.

    Catches tip/OD coupling, #25 pitch-circle coupling, or a dropped belt mate
    (codex #189 round-5).
    """
    chain_ratio = measured_chain_ratio(d_knob, d_crank)
    if abs(chain_ratio - CHAIN_RATIO) > CHAIN_RATIO_TOL:
        raise RuntimeError(
            f"knob {removable.KNOB_CONFIG} turned {d_knob:.3f} deg for crank "
            f"{removable.CRANK_CONFIG} {d_crank:.3f} (ratio {chain_ratio:.4f}); "
            f"expected the {removable.CRANK_TEETH}:{removable.KNOB_TEETH} chain ratio "
            f"{CHAIN_RATIO:.4f} "
            f"+/-{CHAIN_RATIO_TOL:.4f} -- belt coupling wrong (tip/OD or pitch-"
            "circle diameters instead of N*p/pi, or a dropped belt mate?)"
        )


def _rot(adapter: Any, name: str) -> list[float]:
    """A component's rotation as a row-major 3x3 (the first 9 Transform2 entries)."""
    return component_transform(adapter, name)[:9]


def _rot_angle_deg(after: list[float], before: list[float]) -> float:
    """Magnitude (deg) of relative rotation ``after @ before^T`` via ``acos((trace - 1) / 2)`` (0..180 deg).

    Axis-agnostic so an off-axis or runaway solve still reports its full angle
    against DRIVE_DEG and the chain ratio."""
    bt = [before[0], before[3], before[6],
          before[1], before[4], before[7],
          before[2], before[5], before[8]]          # before^T
    m = [sum(after[r * 3 + k] * bt[k * 3 + c] for k in range(3))
         for r in range(3) for c in range(3)]        # after @ before^T
    trace = m[0] + m[4] + m[8]
    return math.degrees(math.acos(max(-1.0, min(1.0, (trace - 1.0) / 2.0))))


def _rel_z_angle_deg(after: list[float], before: list[float]) -> float:
    """Signed global-Z rotation (deg) between two ``Transform2`` matrices.

    ``Transform2.ArrayData`` stores part axes as rows (``R = M^T``), so global
    spin ``M_after @ M_before^T`` equals ``after^T @ before``. Using
    ``after @ before^T`` gives spin in the part's local frame, flipping sign on
    Ry180 parts such as the feed sleeve (run 20261001T051043622Z). Returning
    ``before^T @ after`` gives the global spin's transpose uniformly for every
    insertion frame, keeping the sign convention GEAR_SENSE and FEED_SIGN use.

    For a Z rotation by theta, ``m = [[c,-s,.],[s,c,.],...]``, so
    ``atan2(m[1][0] - m[0][1], m[0][0] + m[1][1]) = theta``."""
    bt = [before[0], before[3], before[6],
          before[1], before[4], before[7],
          before[2], before[5], before[8]]          # before^T
    m = [sum(bt[r * 3 + k] * after[k * 3 + c] for k in range(3))
         for r in range(3) for c in range(3)]        # before^T @ after
    return math.degrees(math.atan2(m[3] - m[1], m[0] + m[4]))


def _origin_xy(adapter: Any, name: str) -> tuple[float, float]:
    o = component_origin(adapter, name)
    return (o[0], o[1])


def _removables_by_role(adapter: Any) -> dict[str, str]:
    """Map crank/knob/spare roles to instances matched by their known centres.
    Configuration names are not roles: the mounted pair may be swapped or equal."""
    known = {
        # Machine-handed anchors (#151): the crank wheel rides at machine -X
        # (_chain's CHAIN_CRANK_CENTRE is its own pre-mirror +X anchor).
        "crank": (-CHAIN_CRANK_CENTRE[0], CHAIN_CRANK_CENTRE[1]),
        "knob": KNOB_SHAFT_XY,
        "spare": SPARE_GEAR_POS[:2],
    }
    insts = [n for n in component_names(adapter) if n.startswith("pd-transgear-removable")]
    out: dict[str, str] = {}
    for role, (kx, ky) in known.items():
        best, bestd = None, 1e9
        for n in insts:
            x, y = _origin_xy(adapter, n)
            d = math.hypot(x - kx, y - ky)
            if d < bestd:
                best, bestd = n, d
        if bestd > 8.0:
            raise RuntimeError(f"could not locate the {role} removable "
                               f"(nearest {best} at {bestd:.1f} mm)")
        out[role] = best
    if len(set(out.values())) != 3:
        raise RuntimeError(f"removable role match collided: {out}")
    return out


def _one(adapter: Any, stem: str) -> str:
    hits = [n for n in component_names(adapter) if n.startswith(stem)]
    if not hits:
        raise RuntimeError(f"no component named like {stem!r}")
    return hits[0]


def _drive_and_measure(adapter: Any) -> dict[str, str]:
    roles = _removables_by_role(adapter)
    crank_wheel, knob_wheel = roles["crank"], roles["knob"]
    collar = _one(adapter, "pd-transgear-drive-collar")
    knob_shaft = _one(adapter, "pd-transgear-knob-shaft")
    feed_pinion = _one(adapter, "pd-transgear-feed-pinion")
    disc = _one(adapter, "pd-rack-pinion")
    # Match the platen body (pd-platen-<n>), excluding pd-platen-guide/clip siblings.
    platen = next((n for n in component_names(adapter)
                   if n.rsplit("-", 1)[0] == "pd-platen"), "")
    if not platen:
        raise RuntimeError("no pd-platen-<n> body component found")
    log(
        f"parts: crank {removable.CRANK_CONFIG}={crank_wheel}, "
        f"knob {removable.KNOB_CONFIG}={knob_wheel}, collar={collar}, "
        f"shaft={knob_shaft}, disc={disc}, feed={feed_pinion}, platen={platen}"
    )

    # --- baseline -----------------------------------------------------------
    parts = (crank_wheel, knob_wheel, collar, knob_shaft, disc, feed_pinion)
    base_R = {n: _rot(adapter, n) for n in parts}
    base_platen_x = component_origin(adapter, platen)[0]

    # --- drive the crank ----------------------------------------------------
    # Temporary angle mate on crank Right-plane (crank_spin is free in the saved
    # assembly) propagates through the belt, gear, and rack-pinion mates.
    a = component_transform(adapter, crank_wheel)
    rest_dihedral = math.degrees(math.acos(max(-1.0, min(1.0, a[0]))))
    target = rest_dihedral + DRIVE_DEG
    # angle_driver returns a dict (raises on failure), not an AdapterResult, so do not wrap in check().
    angle_driver(adapter, named_ref(f"Right Plane@{crank_wheel}", "PLANE"),
                       named_ref("Right Plane", "PLANE"), target,
                       label=f"KINEMATIC drive crank +{DRIVE_DEG:.0f}",
                       verify=None)
    log(f"drove crank to {target:.1f} deg dihedral")
    adapter._attempt(lambda: adapter.currentModel.ForceRebuild3(False), default=None)

    # --- read the driven state ---------------------------------------------
    # Axis-agnostic magnitudes for driver gate and chain ratio; signed global-Z
    # angles for rotation senses across all spinning stages.
    d_crank = _rot_angle_deg(_rot(adapter, crank_wheel), base_R[crank_wheel])
    d_knob = _rot_angle_deg(_rot(adapter, knob_wheel), base_R[knob_wheel])
    z_crank = _rel_z_angle_deg(_rot(adapter, crank_wheel), base_R[crank_wheel])
    z_knob = _rel_z_angle_deg(_rot(adapter, knob_wheel), base_R[knob_wheel])
    z_collar = _rel_z_angle_deg(_rot(adapter, collar), base_R[collar])
    z_shaft = _rel_z_angle_deg(_rot(adapter, knob_shaft), base_R[knob_shaft])
    z_disc = _rel_z_angle_deg(_rot(adapter, disc), base_R[disc])
    z_feed = _rel_z_angle_deg(_rot(adapter, feed_pinion), base_R[feed_pinion])
    d_platen = component_origin(adapter, platen)[0] - base_platen_x
    chain_ratio = measured_chain_ratio(d_knob, d_crank)
    log(
        f"crank spun {d_crank:.2f} deg (Z {z_crank:+.2f}) -> knob {d_knob:.2f} "
        f"(Z {z_knob:+.2f}, ratio {chain_ratio:.4f}), "
        f"collar Z {z_collar:+.2f}, shaft Z {z_shaft:+.2f}, disc Z {z_disc:+.2f}, "
        f"feed Z {z_feed:+.2f} deg; platen {d_platen:+.3f} mm"
    )

    # --- assert the coupled motion ------------------------------------------
    # (0) Two-sided crank bound catches both under- and over-driven solves (codex #189 round-5).
    if abs(d_crank - DRIVE_DEG) > CRANK_TOL:
        raise RuntimeError(
            f"crank moved {d_crank:.2f} deg, expected {DRIVE_DEG:.0f} "
            f"(+/-{CRANK_TOL:.0f}) -- drive did not seat at the target angle")
    # (1) Belt/Chain tooth ratio.
    check_chain_ratio(d_knob, d_crank)
    # (1b) Same-sense chain coupling (catches external-gear or flipped-belt reversal; codex #189 round-5).
    if z_crank * z_knob <= 0.0:
        raise RuntimeError(
            f"coupling sense REVERSED: crank Z {z_crank:+.2f} deg vs knob Z "
            f"{z_knob:+.2f} deg -- a roller chain turns both sprockets the same "
            "way (gear-mate-style external mesh, or FlipSides on the belt?)")
    # (2) Drive collar and knob shaft track the knob wheel's signed Z angle (codex #189 :592).
    for nm, zv in (("drive collar", z_collar), ("knob shaft", z_shaft)):
        if abs(zv - z_knob) > ANG_TOL:
            raise RuntimeError(
                f"{nm} turned Z {zv:+.2f} deg, expected {z_knob:+.2f} (knob wheel) "
                "-- the knob stack did not follow the feed (codex #189 :592)"
            )
    # (3) 15:150 external gear mate into disc (small angle ~1.5 deg for 30-deg crank).
    exp_disc = GEAR_SENSE * GEAR_RATIO * z_shaft
    if abs(z_disc - exp_disc) > 0.25:
        raise RuntimeError(
            f"disc turned Z {z_disc:+.2f} deg, expected {exp_disc:+.2f} "
            f"(GEAR_SENSE {GEAR_SENSE:+.0f} x {THIRD_TEETH}:{DISC_TEETH} x knob "
            f"shaft Z {z_shaft:+.2f}) -- gear mate broken, mis-ratioed or flipped"
        )
    # (4) Feed pinion locked coaxially to disc.
    if abs(z_feed - z_disc) > 0.2:
        raise RuntimeError(
            f"feed pinion turned Z {z_feed:+.2f} deg, disc {z_disc:+.2f} "
            "-- the disc/feed-pinion Lock did not hold")
    # (5) Rack-pinion linear travel signed against measured feed-pinion rotation (codex #189).
    exp_platen = FEED_SIGN * math.pi * FEED_PD * z_feed / 360.0
    if abs(d_platen - exp_platen) > LIN_TOL:
        raise RuntimeError(
            f"platen fed {d_platen:+.3f} mm, expected {exp_platen:+.3f} "
            f"(FEED_SIGN {FEED_SIGN:+.0f} x pi*{FEED_PD:.2f} x feed Z "
            f"{z_feed:+.2f}/360) -- rack broken or feed direction REVERSED")
    # (6) End-to-end signed cross-check against NET_RACK_TRAVEL_PER_CRANK_REV
    # (2026-07-07 field report: catches any single sign flip in the train).
    exp_net = (FEED_SIGN * GEAR_SENSE
               * NET_RACK_TRAVEL_PER_CRANK_REV * z_crank / 360.0)
    if abs(d_platen - exp_net) > LIN_TOL:
        raise RuntimeError(
            f"net feed {d_platen:+.3f} mm != {exp_net:+.3f} "
            f"(FEED_SIGN {FEED_SIGN:+.0f} x GEAR_SENSE {GEAR_SENSE:+.0f} x NET "
            f"{NET_RACK_TRAVEL_PER_CRANK_REV:.3f}/crank-rev x crank Z {z_crank:+.1f}/360)")
    _telemetry.success(
        f"crank->feed coupling OK: crank {d_crank:.1f} deg -> knob/collar/shaft "
        f"{d_knob:.1f} deg (chain ratio {chain_ratio:.3f} = "
        f"{removable.CRANK_TEETH}:{removable.KNOB_TEETH}, same-sense) "
        f"-> disc/feed Z {z_disc:+.2f} deg ({THIRD_TEETH}:{DISC_TEETH}) "
        f"-> platen {d_platen:+.3f} mm")

    # --- chain-link travel (best-effort attempt; no native coupling) -------
    chain_moved = _attempt_chain_advance(adapter, d_crank)

    _telemetry.info(
        "KINEMATIC PROBE -- crank drives the paper feed:\n"
        f"  crank {removable.CRANK_CONFIG} {d_crank:6.2f} deg  (driver)\n"
        f"  knob  {removable.KNOB_CONFIG} {d_knob:6.2f} deg  (belt/chain, ratio "
        f"{chain_ratio:.3f} = {removable.CRANK_TEETH}:{removable.KNOB_TEETH}, same-sense)\n"
        f"  collar      {z_collar:+6.2f} deg  (mated to knob wheel, signed)\n"
        f"  knob shaft  {z_shaft:+6.2f} deg  (Lock to collar, integral {THIRD_TEETH}T, signed)\n"
        f"  {DISC_TEETH}T disc   {z_disc:+6.2f} deg  (gear mate {THIRD_TEETH}:{DISC_TEETH}, signed)\n"
        f"  feed pinion {z_feed:+6.2f} deg  (Lock to disc, signed)\n"
        f"  platen      {d_platen:+7.3f} mm  (rack-pinion, pi*{FEED_PD:.2f}/rev;"
        f" NET {NET_RACK_TRAVEL_PER_CRANK_REV:.3f}/crank-rev)\n"
        f"  roller chain {'links advanced (Dynamic seed drive)' if chain_moved else 'static visual -- SW has no sprocket->link coupling'}")
    return {"crank_deg": f"{d_crank:.2f}", "platen_mm": f"{d_platen:.3f}",
            "chain_moved": str(chain_moved)}


def build(adapter: Any) -> dict[str, str]:
    check("open paper-drive",
          adapter.open_model(str(OUT_SLDASM / "pd-paper-drive.SLDASM")))
    try:
        result = _drive_and_measure(adapter)
        # Standalone-only (verify:kinematics calls _drive_and_measure directly):
        # render the driven pose to PNG before discarding the unsaved model.
        from _paths import OUT_PNG
        png_dir = OUT_PNG / "pd-paper-drive"
        png_dir.mkdir(parents=True, exist_ok=True)
        for view in ("front", "isometric"):
            img = (png_dir / f"paper-drive_driven_{view}.png").resolve()
            check(f"export driven {view}", adapter.export_image({
                "file_path": str(img), "format_type": "png",
                "width": 1600, "height": 1000, "view_orientation": view}))
            result[f"driven_{view}"] = str(img)
        return result
    finally:
        # Discard without prompting so a failed assertion never leaves the
        # assembly dirty or hangs COM on a save modal (codex #189).
        _discard_open_documents(adapter)


def _attempt_chain_advance(adapter: Any, d_crank_deg: float) -> bool:
    """Best-effort: drag the Dynamic chain pattern's seed link by ``dTheta_rad * CRANK_PITCH_R``
    and report whether a downstream link moved.

    SolidWorks has no sprocket-to-chain coupling, so motion errors are logged
    and return False. Missing or invalid native member references still raise.
    """
    from solidworks_mcp.adapters.base import MoveComponentParameters
    # Resolve identities before the best-effort motion try block.
    names = bind_component_selectors(
        adapter.currentModel, ("@InnerLink:1", "@InnerLink:18")
    )
    seed = names["@InnerLink:1"]
    probe = names["@InnerLink:18"]
    try:
        before = component_origin(adapter, probe)
        # Chain arc travel on the selected crank pitch circle.
        arc = math.radians(abs(d_crank_deg)) * CRANK_PITCH_R
        # Delta along the loop tangent at the seed's station (0 -> arc).
        x0, y0, _ = loop_point_tangent(0.0, dx=KNOB_SHAFT_XY[0], dy=KNOB_SHAFT_XY[1],
                                       mirror_x=True)
        x1, y1, _ = loop_point_tangent(arc, dx=KNOB_SHAFT_XY[0], dy=KNOB_SHAFT_XY[1],
                                       mirror_x=True)
        adapter.move_component(MoveComponentParameters(
            name=seed, position=[x1 - x0, y1 - y0, 0.0], relative=True))
        adapter._attempt(lambda: adapter.currentModel.ForceRebuild3(False), default=None)
        after = component_origin(adapter, probe)
        moved = math.hypot(after[0] - before[0], after[1] - before[1])
        log(f"chain advance: dragged seed +{arc:.1f} mm arc -> a link {arc:.0f}mm away "
            f"moved {moved:.2f} mm")
        return moved > 0.5
    except Exception as exc:  # noqa: BLE001 (best-effort, never fail the probe)
        log(f"chain advance attempt failed (SW chain-coupling limitation): {exc}")
        return False


if __name__ == "__main__":
    sys.exit(run_build(build))
