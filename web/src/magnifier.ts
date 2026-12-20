import { MECHANISM_DATA } from './mechanics-data'

/**
 * Taut, inextensible, non-slipping output wires, on the installed branch.
 *
 * Evidence: Michelson & Stratton, A New Harmonic Analyzer (1898), pp. 3–4,
 * figure 1, connects the summing extension to the recorder by a fine wire.
 * The surviving twenty-channel machine adds the coaxial pulley: Synthesis
 * https://www.youtube.com/watch?v=8KmVDxkia_w&t=243 and Operation
 * https://www.youtube.com/watch?v=jfH-NbsmvD4&t=330 show the separate hub and
 * rim wires.
 *
 * Geometry comes from cad/scripts/sh_vn_music_wire_lever_geom.py (the lever
 * wire's drum tangent), mg_wheel_drum_geom.py (the brass drum) and
 * sh_vn_music_wire_pen_geom.py, via web/scripts/export-mechanism.py. The
 * wire-centre pitch radii (drum 9.85 mm, rim groove 49.2 mm: the wheel's
 * 4.995 WIRE_RATIO) set the gain; the 0.25 mm interference-check stand-off is
 * visual only and adds no gain. The source CAD's point/plane yokes are
 * rest-linearized motion-study aids, not the physical winding law. Neither a
 * Fourier output nor a yoke sine enters this solver.
 *
 * Branch: of the two XY tangents from the hook to the drum, the CAD takes
 * +acos (sh_vn_music_wire_lever_geom.tangent_theta: the drum's upper right in
 * the front view, machine -X). BRANCH (+1 for +acos, -1 for -acos) is read from the
 * exported drum contact relative to the hook bearing, so runtime and data
 * cannot pick different tangents.
 *
 * At a hook H, the tangent has azimuth a and free length L. The wrap runs from
 * its tie to the tangent point in the sense the free run leaves the drum, so
 * an unknown initial number of turns cancels in the inextensible constraint:
 *   L + BRANCH * r * (wheelAngle - a) = L0 - BRANCH * r * a0.
 * The drum's wire lane fixes contact Z; any fleet-angle depth offset is
 * included in L and the circumferential wrap stays in that lane. This is the
 * quasistatic installed/guided-wrap branch, not a simulation of slack, slip,
 * unravelling, axial wrap migration, elastic wire or contact-force dynamics.
 *
 * On the +acos branch the free run leaves the drum against the wheel's +Z
 * circumferential velocity, so positive global +Z spin winds the lever run
 * in. The pen wire hangs from the rim on the same -X side (3 o'clock in the
 * front view) and leaves along that velocity (global -Y), so the
 * same spin pays it out: the pen descends, penTravel = -rimPitchRadius *
 * wheelAngle. The lever pull and the pen weight therefore turn the wheel in
 * opposite senses, and the wire holds the pen: raising the hook lifts it.
 * Changing clamp position does not reset the wire's installed length.
 */

const M = MECHANISM_DATA.magnifier
const CX = M.wheelCentreMm[0] / 1000
const CY = M.wheelCentreMm[1] / 1000
const CZ = M.wheelCentreMm[2] / 1000
const CONTACT_Z = M.hubTangentMm[2] / 1000

// Exported pitch radii already include the source wire radius.
// Keep physical pitch and the CAD's artificial visual separation distinct.
const HUB_RADIUS = M.hubPitchRadiusMm / 1000
const RIM_RADIUS = M.rimPitchRadiusMm / 1000
const VISUAL_CLEARANCE = M.visualClearanceMm / 1000
const VISUAL_HUB_RADIUS = HUB_RADIUS + VISUAL_CLEARANCE
const REST_HOOK_X = M.hookMm[0] / 1000
const REST_HOOK_Y = M.hookMm[1] / 1000
const REST_HOOK_Z = M.hookMm[2] / 1000
const REST_DX = REST_HOOK_X - CX
const REST_DY = REST_HOOK_Y - CY
const REST_D2 = REST_DX ** 2 + REST_DY ** 2
// Sign of (hook - centre) x (CAD contact - centre): + when the exported
// contact lies counter-clockwise of the hook bearing (+acos).
const BRANCH = Math.sign(REST_DX * (M.hubTangentMm[1] / 1000 - CY) - REST_DY * (M.hubTangentMm[0] / 1000 - CX))
const REST_AZIMUTH = Math.atan2(REST_DY, REST_DX) + BRANCH * Math.acos(HUB_RADIUS / Math.sqrt(REST_D2))
const REST_LENGTH = Math.sqrt(REST_D2 - HUB_RADIUS ** 2 + (REST_HOOK_Z - CONTACT_Z) ** 2)
const REST_PEN_WIRE_Y = M.penWireBottomMm[1] / 1000

// The marker's local origin is the nib, not the rod's wire anchor.
const PEN_X = M.penRestMm[0] / 1000
const PEN_Y = M.penRestMm[1] / 1000
const PEN_Z = M.penRestMm[2] / 1000

export interface MagnifierInput {
  /** Actual moving hook, not the clamp centre or a normalized Fourier sum. */
  magnifierHookM: ArrayLike<number>
  /** The upstream rigid group supplies these for a common pose contract. */
  magnifierClampM: ArrayLike<number>
  summingAngleRad: number
}

export interface MagnifierPose {
  /** Rotation about global +Z through the source wheel centre, radians. */
  wheelAngleRad: number
  /** Signed global +Y translation of every moving pen-carriage component. */
  penTravelM: number
  /** Marker nib in the original CAD frame, metres. */
  penM: Float64Array
  /** Physical wire-centreline contacts, without the CAD display stand-off. */
  hubContactM: Float64Array
  rimContactM: Float64Array
  /** Visible authentic straight runs: hook -> hub; rim -> rod. XYZ pairs. */
  leverWirePathM: Float64Array
  penWirePathM: Float64Array
  /** Change in drum wrap angle (+ = more wire on the drum); initial wrap count is not invented. */
  wrapAngleDeltaRad: number
  /** Wire the drum's rotation pays off (+) or winds in (-), before the migrating tangent's share. */
  cablePayoutM: number
  /** Free hook-to-hub span (not constant: the wheel pays wire in/out). */
  leverWireLengthM: number
}

export function createMagnifierPose(): MagnifierPose {
  const pose: MagnifierPose = {
    wheelAngleRad: 0,
    penTravelM: 0,
    penM: new Float64Array(3),
    hubContactM: new Float64Array(3),
    rimContactM: new Float64Array(3),
    leverWirePathM: new Float64Array(6),
    penWirePathM: new Float64Array(6),
    wrapAngleDeltaRad: 0,
    cablePayoutM: 0,
    leverWireLengthM: REST_LENGTH,
  }
  solveMagnifier({
    magnifierHookM: [REST_HOOK_X, REST_HOOK_Y, REST_HOOK_Z],
    magnifierClampM: [0.150, 0.9797, -0.1283],
    summingAngleRad: 0,
  }, pose)
  return pose
}

/** Mutate stable buffers. No per-frame objects, arrays, or geometry are made. */
export function solveMagnifier(input: MagnifierInput, pose: MagnifierPose): void {
  const hx = input.magnifierHookM[0]!
  const hy = input.magnifierHookM[1]!
  const hz = input.magnifierHookM[2]!
  if (!Number.isFinite(hx) || !Number.isFinite(hy) || !Number.isFinite(hz)) {
    throw new RangeError('Magnifier hook must contain three finite CAD metre coordinates')
  }
  const dx = hx - CX
  const dy = hy - CY
  const d2 = dx * dx + dy * dy
  // Above the axle the hook bearing stays clear of atan2's +/-pi cut, so the
  // tangent azimuth is continuous on the installed branch.
  if (d2 <= VISUAL_HUB_RADIUS * VISUAL_HUB_RADIUS || dy <= 0) {
    throw new RangeError('Magnifier hook has left the installed drum-tangent branch above the wheel axle')
  }
  const d = Math.sqrt(d2)
  const bearing = Math.atan2(dy, dx)
  const azimuth = bearing + BRANCH * Math.acos(HUB_RADIUS / d)
  const length = Math.sqrt(d2 - HUB_RADIUS * HUB_RADIUS + (hz - CONTACT_Z) ** 2)
  const wheelAngle = azimuth - REST_AZIMUTH - BRANCH * (length - REST_LENGTH) / HUB_RADIUS
  const penTravel = -RIM_RADIUS * wheelAngle
  const penWireY = REST_PEN_WIRE_Y + penTravel
  if (penWireY >= CY) {
    throw new RangeError('Pen wire has exhausted its hanging run; reset the physical output fixture before using this clamp setting')
  }

  pose.wheelAngleRad = wheelAngle
  pose.penTravelM = penTravel
  pose.penM[0] = PEN_X
  pose.penM[1] = PEN_Y + penTravel
  pose.penM[2] = PEN_Z
  pose.hubContactM[0] = CX + HUB_RADIUS * Math.cos(azimuth)
  pose.hubContactM[1] = CY + HUB_RADIUS * Math.sin(azimuth)
  pose.hubContactM[2] = CONTACT_Z
  pose.rimContactM[0] = CX - RIM_RADIUS
  pose.rimContactM[1] = CY
  pose.rimContactM[2] = CZ
  pose.wrapAngleDeltaRad = BRANCH * (wheelAngle - azimuth + REST_AZIMUTH)
  pose.cablePayoutM = -BRANCH * HUB_RADIUS * wheelAngle
  pose.leverWireLengthM = length

  // Source model includes a visual stand-off; recompute its nominal tangent
  // separately from the physical pitch contact. The saved GLB's drum endpoint
  // differs from lever_wire_geom.WIRE_END by an assembly-solver residual of a
  // few micrometres; retain the source lane instead of baking that residual
  // into the winding law.
  const visualAzimuth = bearing + BRANCH * Math.acos(VISUAL_HUB_RADIUS / d)
  const lever = pose.leverWirePathM
  lever[0] = hx; lever[1] = hy; lever[2] = hz
  lever[3] = CX + VISUAL_HUB_RADIUS * Math.cos(visualAzimuth)
  lever[4] = CY + VISUAL_HUB_RADIUS * Math.sin(visualAzimuth)
  lever[5] = CONTACT_Z
  const pen = pose.penWirePathM
  pen[0] = M.penWireBottomMm[0] / 1000; pen[1] = CY; pen[2] = CZ
  pen[3] = pen[0]; pen[4] = penWireY; pen[5] = CZ
}
