import test from 'node:test'
import assert from 'node:assert/strict'
import { registerHooks } from 'node:module'

// src/ uses Vite's extensionless relative imports; resolve them to the .ts
// sources so Node's type stripping can load the solver unbundled.
registerHooks({
  resolve(specifier, context, nextResolve) {
    if (/^\.\.?\//.test(specifier) && !/\.[cm]?[jt]s$/.test(specifier) && context.parentURL?.endsWith('.ts')) {
      return nextResolve(`${specifier}.ts`, context)
    }
    return nextResolve(specifier, context)
  },
})

const { MECHANISM_DATA } = await import('../src/mechanics-data.ts')
const { createMagnifierPose, solveMagnifier } = await import('../src/magnifier.ts')
const { createMechanismInput, createMechanismPose, solveMechanism } = await import('../src/mechanics.ts')

const M = MECHANISM_DATA.magnifier
const C = M.wheelCentreMm.map(v => v / 1000)
const HOOK = M.hookMm.map(v => v / 1000)

/** z torques about the axle of unit lever-wire tension (toward the hook) and unit pen weight. */
function torques(pose) {
  const path = pose.leverWirePathM
  const tx = pose.hubContactM[0] - C[0], ty = pose.hubContactM[1] - C[1]
  const fx = path[0] - path[3], fy = path[1] - path[4]
  const f = Math.hypot(fx, fy)
  const lever = (tx * fy - ty * fx) / f
  const rx = pose.rimContactM[0] - C[0], ry = pose.rimContactM[1] - C[1]
  const pen = rx * -1 - ry * 0
  return { lever, pen }
}

function solveAt(hook) {
  const pose = createMagnifierPose()
  solveMagnifier({ magnifierHookM: hook, magnifierClampM: M.clampRestMm.map(v => v / 1000), summingAngleRad: 0 }, pose)
  return pose
}

test('the drawn lever wire meets the drum at the CAD contact', () => {
  const pose = createMagnifierPose()
  for (let i = 0; i < 3; i++) {
    assert.ok(Math.abs(pose.leverWirePathM[3 + i] - M.hubTangentMm[i] / 1000) < 1e-9, `drum end axis ${i}`)
    assert.ok(Math.abs(pose.leverWirePathM[i] - HOOK[i]) < 1e-12, `hook end axis ${i}`)
  }
  assert.ok(Math.abs(pose.wheelAngleRad) < 1e-12)
  assert.ok(Math.abs(pose.penTravelM) < 1e-12)
})

test('lever-wire tension opposes the pen weight about the axle', () => {
  for (const dy of [-0.005, 0, 0.005]) {
    const { lever, pen } = torques(solveAt([HOOK[0] + dy / 3, HOOK[1] + dy, HOOK[2]]))
    assert.ok(pen > 0 && lever < 0, `hook dy ${dy}: lever ${lever}, pen ${pen}`)
  }
})

test('pulling the hook along its free run lifts the pen by the wire ratio', () => {
  // The physical run starts at the pitch contact, not the drawn stand-off tangent.
  const contact = createMagnifierPose().hubContactM
  const ux = HOOK[0] - contact[0], uy = HOOK[1] - contact[1]
  const u = Math.hypot(ux, uy)
  const delta = 0.002
  // Along the tangent line the contact stays put: the drum winds off exactly delta.
  const pose = solveAt([HOOK[0] + delta * ux / u, HOOK[1] + delta * uy / u, HOOK[2]])
  const expected = delta * M.rimPitchRadiusMm / M.hubPitchRadiusMm
  assert.ok(Math.abs(pose.penTravelM - expected) < 1e-12, `pen ${pose.penTravelM}, expected ${expected}`)
  assert.ok(Math.abs(pose.wheelAngleRad + delta / (M.hubPitchRadiusMm / 1000)) < 1e-12)
})

test('the summing lever raising the magnifier hook raises the pen', () => {
  const input = createMechanismInput()
  // Harmonic 20 completes a summing cycle in a few crank turns.
  input.amplitudes[MECHANISM_DATA.harmonicNumbers.indexOf(20)] = 1
  const pose = createMechanismPose()
  let up = 0, down = 0, hookY = HOOK[1], pen = 0
  for (let step = 1; step <= 16; step++) {
    input.crankTurns = step / 4
    solveMechanism(input, pose)
    const rise = pose.magnifierHookM[1] - hookY
    const lift = pose.magnifier.penTravelM - pen
    hookY = pose.magnifierHookM[1]
    pen = pose.magnifier.penTravelM
    if (Math.abs(rise) < 1e-5) continue
    assert.equal(Math.sign(lift), Math.sign(rise), `crank ${input.crankTurns}: hook rise ${rise}, pen lift ${lift}`)
    if (rise > 0) up++; else down++
  }
  assert.ok(up > 0 && down > 0, 'the sweep must move the hook both ways')
})
