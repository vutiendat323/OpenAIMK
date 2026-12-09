import type { BoneSpec, CharacterSpec, PartSpec } from 'wobnimo'

/*
  Robot Trend: the owner's green and white "Trend AI" robot (four views in
  output/trend-robot/reference.png). Sizes are measured on the picture's front
  view, with the robot's height (floor to antenna ball) as 1 unit:
  soles 0-0.04, boots to 0.225, white thighs to 0.29, white belly 0.29-0.40,
  green chest 0.36-0.50, yellow collar 0.50-0.52, white head 0.52-0.87 with a
  green visor (dark screen 0.35 × 0.22) and green ear discs, a green cap, a
  yellow ring and the antenna ball at about 0.96. The arms reach the hips: a
  green shoulder ball, a short white upper arm, a thick green forearm, a white
  wrist band and a dark green hand whose index finger points up in idle.

  Units: the floor is y = 0, +y up, +x screen right, +z toward the camera.
*/

/* Shoulder, elbow and index finger. `side` is -1 for the arm on screen left, 1 for screen right. */
function arm(side: -1 | 1): BoneSpec[] {
  const s = side < 0 ? 'L' : 'R'
  return [
    {
      name: `shoulder${s}`,
      parent: 'body',
      pivot: [0.148 * side, 0.468, 0],
      rest: { rz: 0.18 * side },
      drive: { rz: [['flap', 1.2 * side]] },
    },
    {
      name: `fore${s}`,
      parent: `shoulder${s}`,
      pivot: [0, -0.072, 0],
      rest: { rz: 0.08 * side, rx: -0.08 },
    },
    /* half curled with the other fingers; idle straightens the right one to point */
    {
      name: `index${s}`,
      parent: `fore${s}`,
      pivot: [0.012 * side, -0.2, 0.02],
      rest: { rx: -1.1 },
    },
  ]
}

function armParts(side: -1 | 1): PartSpec[] {
  const s = side < 0 ? 'L' : 'R'
  return [
    /* a green shoulder ball and a short white upper arm */
    { bone: `shoulder${s}`, shape: 'sphere', radius: 0.042, material: 'green' },
    {
      bone: `shoulder${s}`,
      shape: 'capsule',
      from: [0, -0.02, 0],
      to: [0, -0.06, 0],
      radius: 0.028,
      material: 'shell',
    },
    /* a thick green forearm that widens to the wrist, a white wrist band */
    {
      bone: `fore${s}`,
      shape: 'roundCone',
      from: [0, -0.03, 0],
      to: [0, -0.095, 0],
      r1: 0.04,
      r2: 0.05,
      material: 'green',
    },
    {
      bone: `fore${s}`,
      shape: 'cylinder',
      at: [0, -0.145, 0],
      radius: 0.044,
      half: 0.007,
      round: 0.005,
      material: 'shell',
    },
    /* a dark green hand: palm, thumb, curled fingers and the index finger on its own bone */
    { bone: `fore${s}`, shape: 'sphere', at: [0, -0.184, 0.004], radius: 0.041, material: 'hand' },
    {
      bone: `fore${s}`,
      shape: 'sphere',
      at: [-0.034 * side, -0.172, 0.026],
      radius: 0.016,
      blend: 0.01,
      material: 'hand',
    },
    {
      bone: `fore${s}`,
      shape: 'capsule',
      from: [0.016 * side, -0.214, 0.022],
      to: [-0.014 * side, -0.219, 0.024],
      radius: 0.016,
      blend: 0.01,
      material: 'hand',
    },
    {
      bone: `index${s}`,
      shape: 'capsule',
      from: [0, 0, 0],
      to: [0, -0.045, 0],
      radius: 0.013,
      material: 'hand',
    },
  ]
}

/* A white thigh in a tall green boot that widens into the foot, a white stripe above the sole. */
function leg(side: -1 | 1): BoneSpec {
  return { name: side < 0 ? 'legL' : 'legR', parent: 'body', pivot: [0.067 * side, 0.3, 0] }
}

function legParts(side: -1 | 1): PartSpec[] {
  const bone = side < 0 ? 'legL' : 'legR'
  /* the foot: floor at its bottom (y = 0); the stripe and the sole are its own shape, clipped */
  const foot = { at: [0.04 * side, -0.26, 0.018] as [number, number, number] }
  return [
    {
      bone,
      shape: 'capsule',
      from: [0, 0, 0],
      to: [0, -0.07, 0],
      radius: 0.038,
      material: 'shell',
    },
    {
      bone,
      shape: 'roundCone',
      from: [0.018 * side, -0.13, 0],
      to: [0.036 * side, -0.215, 0.012],
      r1: 0.06,
      r2: 0.074,
      material: 'green',
    },
    {
      bone,
      shape: 'roundBox',
      ...foot,
      half: [0.084, 0.04, 0.112],
      round: 0.04,
      blend: 0.03,
      material: 'green',
    },
    {
      bone,
      shape: 'roundBox',
      ...foot,
      half: [0.088, 0.04, 0.116],
      round: 0.04,
      clip: { normal: [0, 1, 0], offset: -0.005 },
      material: 'shell',
    },
    {
      bone,
      shape: 'roundBox',
      ...foot,
      half: [0.09, 0.04, 0.118],
      round: 0.04,
      clip: { normal: [0, 1, 0], offset: -0.015 },
      material: 'green',
    },
  ]
}

/* A big green ear disc on each side of the head with a raised inner disc. */
function earParts(side: -1 | 1): PartSpec[] {
  return [
    {
      bone: 'head',
      shape: 'cylinder',
      at: [0.238 * side, 0.145, -0.03],
      rot: [0, 0, 1.5708],
      radius: 0.1,
      half: 0.024,
      round: 0.018,
      material: 'green',
    },
    {
      bone: 'head',
      shape: 'cylinder',
      at: [0.262 * side, 0.145, -0.03],
      rot: [0, 0, 1.5708],
      radius: 0.086,
      half: 0.01,
      round: 0.008,
      material: 'green',
    },
  ]
}

export const trendSpec: CharacterSpec = {
  id: 'trend',
  name: 'Robot Trend',
  tagline: 'Trend AI: a green and white robot with a smiling screen face',
  accent: '#1e9e45',
  frame: { target: 0.5, radius: 0.6 },
  bound: { y: 0.5, radius: 0.66 },
  motion: { hop: 0.12, squash: 0.85, snap: 1, talkSquash: 0.6 },
  glowPool: 0.2,
  materials: {
    shell: { color: '#f4f7f5', f0: 0.06, spec: 1.4, shininess: 140, rim: 0.45, gloss: 0.8 },
    green: { color: '#1e9e45', f0: 0.06, spec: 1.5, shininess: 150, rim: 0.5, gloss: 0.8 },
    chest: {
      color: '#1e9e45',
      shadeOf: 'green',
      f0: 0.06,
      spec: 1.5,
      shininess: 150,
      rim: 0.5,
      gloss: 0.8,
    },
    hand: { color: '#11713a', f0: 0.06, spec: 1.2, shininess: 120, rim: 0.4, gloss: 0.7 },
    gold: { color: '#f2c230', f0: 0.07, spec: 1.5, shininess: 150, rim: 0.45, gloss: 0.8 },
    screen: { color: '#0c3a2c', f0: 0.05, spec: 1.6, shininess: 260, rim: 0.1, gloss: 1 },
  },
  bones: [
    { name: 'body', pivot: [0, 0, 0], drive: { ry: [['yaw', 0.2]], rz: [['roll', 0.25]] } },
    {
      name: 'head',
      parent: 'body',
      pivot: [0, 0.516, 0],
      drive: { rx: [['pitch', -0.9]], ry: [['yaw', 0.75]], rz: [['roll', 0.6]] },
    },
    {
      name: 'antenna',
      parent: 'head',
      pivot: [0, 0.395, -0.03],
      jiggle: { axis: [0, 1, 0], length: 0.1, freq: 2.6, damping: 0.14 },
    },
    leg(-1),
    leg(1),
    ...arm(-1),
    ...arm(1),
  ],
  parts: [
    /* torso: the green chest over a white belly, the yellow collar on top */
    {
      bone: 'body',
      shape: 'roundBox',
      at: [0, 0.445, 0],
      half: [0.128, 0.055, 0.1],
      round: 0.055,
      material: 'chest',
    },
    {
      bone: 'body',
      shape: 'ellipsoid',
      at: [0, 0.36, 0.005],
      radii: [0.112, 0.065, 0.09],
      blend: 0.02,
      material: 'shell',
    },
    {
      bone: 'body',
      shape: 'cylinder',
      at: [0, 0.503, 0],
      radius: 0.082,
      half: 0.012,
      round: 0.008,
      material: 'gold',
    },

    /* head: a round white shell set a little back; a green visor box stands out in front of it */
    {
      bone: 'head',
      shape: 'roundBox',
      at: [0, 0.175, -0.03],
      half: [0.228, 0.175, 0.17],
      round: 0.12,
      material: 'shell',
    },
    /* a broad flat white face, so the head wraps around the visor as in the picture */
    {
      bone: 'head',
      shape: 'roundBox',
      at: [0, 0.158, 0.08],
      half: [0.215, 0.152, 0.06],
      round: 0.06,
      blend: 0.04,
      material: 'shell',
    },
    {
      bone: 'head',
      shape: 'roundBox',
      at: [0, 0.158, 0.13],
      half: [0.192, 0.128, 0.04],
      round: 0.04,
      blend: 0.015,
      material: 'green',
    },
    /* the dark screen on the visor's front, with a raised green lip */
    {
      bone: 'head',
      shape: 'plate',
      at: [0, 0.158, 0.168],
      half: [0.175, 0.11],
      corner: 0.05,
      depth: 0.006,
      material: 'screen',
    },
    {
      bone: 'head',
      shape: 'frame',
      at: [0, 0.158, 0.173],
      half: [0.175, 0.11],
      corner: 0.05,
      width: 0.005,
      depth: 0.004,
      material: 'green',
    },
    ...earParts(-1),
    ...earParts(1),
    /* a green lid on top of the head, its rounded sides continuing the head's curve */
    {
      bone: 'head',
      shape: 'roundBox',
      at: [0, 0.175, -0.03],
      half: [0.175, 0.193, 0.135],
      round: 0.075,
      clip: { normal: [0, -1, 0], offset: -0.155 },
      material: 'green',
    },
    /* the antenna: a yellow ring on the lid, a short dark green stem and a green ball */
    {
      bone: 'head',
      shape: 'cylinder',
      at: [0, 0.386, -0.03],
      radius: 0.053,
      half: 0.013,
      round: 0.006,
      material: 'gold',
    },
    {
      bone: 'antenna',
      shape: 'capsule',
      from: [0, 0, 0],
      to: [0, 0.03, 0],
      radius: 0.014,
      material: 'hand',
    },
    { bone: 'antenna', shape: 'sphere', at: [0, 0.062, 0], radius: 0.04, material: 'green' },

    ...legParts(-1),
    ...legParts(1),
    ...armParts(-1),
    ...armParts(1),
  ],
  face: {
    kind: 'screen',
    bone: 'head',
    material: 'screen',
    center: [0, 0.158],
    half: [0.17, 0.105],
    corner: 0.046,
    cell: 0.0185,
    color: '#7ff0e0',
  },
  anchors: {
    top: { bone: 'head', at: [0.15, 0.42, 0.05] },
    mouth: { bone: 'head', at: [0, 0.12, 0.18] },
    ear: { bone: 'head', at: [-0.29, 0.145, -0.03] },
    feet: { bone: 'root', at: [0, 0.02, 0.1] },
    antenna: { bone: 'antenna', at: [0, 0.062, 0] },
  },
  acting: {
    /* the picture's pose: the screen-right upper arm out and down a little, the forearm up and
       forward, the index pointing up and out at chin height */
    idle: {
      shoulderR: { rz: [0.8, 0.04, 0.5, 0], rx: -0.5 },
      foreR: { rz: 1.1 },
      indexR: { rx: 1.1 },
      shoulderL: { rz: [-0.02, 0.03, 0.45, 1], rx: [0, 0.05, 0.35, 2] },
      head: { rz: [0, 0.02, 0.4, 0] },
    },
    thinking: {
      shoulderR: { rx: -1.35, ry: -0.7, rz: -0.05 },
      foreR: { rx: [-1, 0.08, 1.6, 0] },
      head: { rz: 0.14 },
      antenna: { rz: [0, 0.12, 1.4, 0] },
    },
    listening: {
      shoulderL: { rz: -2.6, rx: 0.1 },
      foreL: { rz: -0.5 },
      head: { rz: -0.1, rx: -0.05 },
    },
    speaking: {
      shoulderL: { rx: [-0.5, 0.28, 0.7, 0], rz: [-0.25, 0.1, 0.5, 0] },
      foreL: { rx: [-0.8, 0.32, 1.4, 0.5] },
      shoulderR: { rx: [-0.4, 0.28, 0.7, 2.1], rz: [0.25, 0.1, 0.5, 1] },
      foreR: { rx: [-0.9, 0.32, 1.4, 2.6] },
    },
    working: {
      shoulderL: { rx: -0.8, rz: -0.1 },
      shoulderR: { rx: -0.8, rz: 0.1 },
      foreL: { rx: [-0.9, 0.18, 6, 0] },
      foreR: { rx: [-0.9, 0.18, 6, Math.PI] },
    },
    error: {
      shoulderL: { rz: [-0.9, 0.08, 11, 0] },
      shoulderR: { rz: [0.9, 0.08, 11, 1] },
      foreL: { rx: -1 },
      foreR: { rx: -1 },
      antenna: { rz: [0, 0.25, 10, 0] },
    },
    surprised: {
      shoulderL: { rz: -1.5, rx: -0.25 },
      shoulderR: { rz: 1.5, rx: -0.25 },
    },
    celebrating: {
      shoulderL: { rz: [-2.5, 0.25, 4, 0] },
      shoulderR: { rz: [2.5, 0.25, 4, Math.PI] },
      antenna: { rz: [0, 0.3, 5, 0] },
    },
    happy: {
      shoulderL: { rz: [-2.4, 0.2, 2.2, 0] },
      shoulderR: { rz: [2.4, 0.2, 2.2, 1.5] },
      foreR: { rz: [0.1, 0.4, 4.2, 0] },
    },
    sad: {
      shoulderL: { rz: 0.1, rx: 0.2 },
      shoulderR: { rz: -0.1, rx: 0.2 },
      head: { rx: 0.2 },
    },
    sleeping: {
      shoulderL: { rz: 0.05, rx: -0.25 },
      shoulderR: { rz: -0.05, rx: -0.25 },
      head: { rx: 0.25, rz: 0.08 },
    },
  },
}

export default trendSpec
