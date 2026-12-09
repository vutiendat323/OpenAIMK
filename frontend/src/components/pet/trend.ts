import { compileCached, type CharacterSpec } from 'wobnimo'
import { trendSpec } from './trendSpec'
import { trendTextShader } from './trendText'

// A new object, so only the kiosk's compiled cache carries these shader changes; the plain spec
// stays loadable by `npx wobnimo check` and `preview`.
export const trend: CharacterSpec = { ...trendSpec }

// Where "Trend AI" sits on the chest, in the body bone's space (its pivot is the floor centre):
// the left x, the top y, the width and height (128 × 24 text: height = width × 24 / 128), and
// the depth in front of which the chest's front face starts.
const text = { left: -0.0725, top: 0.4636, width: 0.145, height: 0.0272, front: 0.07 }

// Robot Trend's own face set, in the style of the owner's picture (output/trend-robot/reference.png):
// cyan strokes with thin brows, thick rounded eyes and a filled half-disc mouth, in the screen's
// cell units (0.0185). Idle is the picture's face, measured on its front view; the other states
// vary its brows, eyes and mouth. None of the engine's faces (Volt's set) are drawn. The engine
// still drives blinks, lids, gaze and the talking mouth through its face uniforms.
const trendFaces = `
float sdArcUp(vec2 p, float aperture, float ra, float rb, float taper) {
  vec2 sc = vec2(sin(aperture), cos(aperture));
  p.x = abs(p.x);
  float w = rb * mix(taper, 1.0, clamp(p.y / max(length(p), 0.001), 0.0, 1.0));
  return ((sc.y * p.x > sc.x * p.y) ? length(p - sc * ra) : abs(length(p) - ra)) - w;
}
vec2 trendTurn(vec2 p, float a) {
  float s = sin(a), k = cos(a);
  return vec2(k * p.x - s * p.y, s * p.x + k * p.y);
}
/* thin brows: raise in cells, lift raises the screen-right one, tilt > 0 lifts the inner ends */
float trendBrows(vec2 c, float raise, float lift, float tilt, float soft) {
  float v = 0.0;
  for (int i = 0; i < 2; i++) {
    float side = i == 0 ? -1.0 : 1.0;
    vec2 p = trendTurn(c - vec2(5.1 * side, 3.07 + raise + lift * max(side, 0.0)), tilt * side);
    v = max(v, lit(sdArcUp(p + vec2(0.0, 2.0), 0.6, 2.0, 0.28, 1.0), soft) * 0.85);
  }
  return v;
}
/* the picture's closed happy eyes; flip turns them over into sleepy, content lines */
float trendHappyEyes(vec2 c, float flip, float thick, float soft) {
  float v = 0.0;
  for (int i = 0; i < 2; i++) {
    float side = i == 0 ? -1.0 : 1.0;
    vec2 p = c - vec2(4.7 * side, -0.93 + flip * 1.4);
    p.y *= 1.0 - 2.0 * flip;
    v = max(v, lit(sdArcUp(p, 1.5, 1.7, thick, 0.5), soft));
  }
  return v;
}
/* open eyes: rounded ovals the size of the happy eyes; the engine blinks, lids and moves them */
float trendOpenEyes(vec2 c, float size, float droop, float soft) {
  vec2 gaze = vec2(uFaceB.y * 2.2, uFaceB.z * 1.4);
  float v = 0.0;
  for (int i = 0; i < 2; i++) {
    float side = i == 0 ? -1.0 : 1.0;
    float top = clamp(uFaceA.y + uFaceD.w * side * 0.4, 0.0, 1.0);
    vec2 r = vec2(1.45, 2.0) * size;
    r.y *= max(1.0 - uFaceA.x, 0.16);
    vec2 p = c - vec2(4.7 * side, 0.35) - gaze;
    float d = (length(p / r) - 1.0) * min(r.x, r.y);
    d = max(d, p.y - r.y * (1.0 - 1.6 * top) + droop * (0.5 * r.y + 0.6 * p.x * side));
    d = max(d, -p.y - r.y * (1.0 - 1.6 * uFaceA.z));
    v = max(v, lit(d, soft));
  }
  return v;
}
/* the picture's mouth: a half disc, flat on top; down > 0 turns it over into a frown */
float trendMouth(vec2 c, vec2 at, vec2 r, float down, float soft) {
  vec2 m = c - at;
  float d = (length(m / r) - 1.0) * min(r.x, r.y);
  return lit(max(d, mix(m.y, -m.y, down)), soft);
}
/* "> <": squeezed eyes for trouble */
float trendSqueezedEyes(vec2 c, float soft) {
  float v = 0.0;
  for (int i = 0; i < 2; i++) {
    float side = i == 0 ? -1.0 : 1.0;
    vec2 p = c - vec2(4.7 * side, 0.3);
    p.x *= -side;
    float d = min(sdSegment(p, vec2(-1.1, 1.3), vec2(1.0, 0.0)), sdSegment(p, vec2(1.0, 0.0), vec2(-1.1, -1.3)));
    v = max(v, lit(d - 0.6, soft));
  }
  return v;
}
float faceFor(float state, vec2 c, float t, float soft) {
  float open = clamp(uFaceB.x, 0.0, 1.0);
  float v = 0.0;
  if (is(state, E_HAPPY) || is(state, E_IDLE)) {
    /* the picture */
    v = max(max(trendBrows(c, 0.0, 0.0, 0.0, soft), trendHappyEyes(c, 0.0, 0.8, soft)),
      trendMouth(c, vec2(0.0, -1.85), vec2(1.9), 0.0, soft));
  } else if (is(state, E_CELEBRATING)) {
    v = max(max(trendBrows(c, 0.45, 0.0, 0.0, soft), trendHappyEyes(c, 0.0, 0.8, soft)),
      trendMouth(c, vec2(0.0, -1.6), vec2(2.4, 2.7), 0.0, soft));
  } else if (is(state, E_SPEAKING)) {
    /* the picture's mouth opens and closes with the voice; round vowels narrow it */
    vec2 r = vec2(mix(2.0, 1.35, uFaceD.y * open), 0.9 + 2.1 * open);
    v = max(max(trendBrows(c, 0.25 * open, 0.0, 0.0, soft), trendOpenEyes(c, 1.0, 0.0, soft)),
      trendMouth(c, vec2(0.0, -1.95 + 0.25 * open), r, 0.0, soft));
  } else if (is(state, E_LISTENING)) {
    v = max(max(trendBrows(c, 0.5, 0.0, 0.0, soft), trendOpenEyes(c, 1.05, 0.0, soft)),
      trendMouth(c, vec2(0.0, -2.2), vec2(1.3, 0.95), 0.0, soft));
  } else if (is(state, E_THINKING)) {
    /* one brow up, a small smile to one side */
    v = max(max(trendBrows(c, 0.0, 0.8, 0.0, soft), trendOpenEyes(c, 0.95, 0.0, soft)),
      trendMouth(c, vec2(1.3, -2.3), vec2(1.2, 0.75), 0.0, soft));
  } else if (is(state, E_WORKING)) {
    /* focused: brows down at the middle, a small closed smile */
    v = max(max(trendBrows(c, -0.25, 0.0, -0.18, soft), trendOpenEyes(c, 0.95, 0.0, soft)),
      trendMouth(c, vec2(0.0, -2.3), vec2(1.2, 0.8), 0.0, soft));
  } else if (is(state, E_ERROR)) {
    /* worried brows, "> <" eyes and a small frown */
    v = max(max(trendBrows(c, 0.2, 0.0, 0.35, soft), trendSqueezedEyes(c, soft)),
      trendMouth(c, vec2(0.0, -3.6), vec2(1.4, 1.0), 1.0, soft));
  } else if (is(state, E_SURPRISED)) {
    v = max(max(trendBrows(c, 1.0, 0.0, 0.0, soft), trendOpenEyes(c, 1.2, 0.0, soft)),
      trendMouth(c, vec2(0.0, -2.9), vec2(0.95, 1.15), 0.5, soft));
  } else if (is(state, E_SAD)) {
    /* brows up at the middle, drooping lids and a small frown */
    v = max(max(trendBrows(c, 0.1, 0.0, 0.4, soft), trendOpenEyes(c, 0.9, 1.0, soft)),
      trendMouth(c, vec2(0.0, -3.5), vec2(1.4, 1.0), 1.0, soft));
  } else if (is(state, E_SLEEPING)) {
    /* the happy eyes turned over into thin closed lines, a small smile */
    v = max(trendHappyEyes(c, 1.0, 0.4, soft),
      trendMouth(c, vec2(0.0, -2.4), vec2(1.0, 0.6), 0.0, soft) * 0.8);
  } else {
    v = max(trendOpenEyes(c, 1.0, 0.0, soft), trendMouth(c, vec2(0.0, -1.85), vec2(1.9), 0.0, soft));
  }
  return v;
}
`

function patch(code: string, find: string, replace: string) {
  if (!code.includes(find)) throw new Error('Wobnimo shader changed: ' + find)
  return code.replace(find, replace)
}

// Wobnimo 0.2 has no image texture option and fixed screen faces: change this spec's cached
// shader, as volt.ts does for the METEK logo. The engine still owns animation, lighting and
// occlusion.
const compiled = compileCached(trend)
const body = compiled.bones.find((bone) => bone.name === 'body')!.index
const chest = compiled.materials.indexOf('chest') + 1
const materialEnd = '  return m;\n}'
let fragment = compiled.fragment
// Smooth lines: strokes antialiased over one pixel when drawn on the screen (gTrendSoft > 0).
fragment = patch(
  fragment,
  'float lit(float d, float soft) { return 1.0 - smoothstep(-0.35, soft, d); }',
  `float gTrendSoft = 0.0;
float lit(float d, float soft) {
  return gTrendSoft > 0.0 ? 1.0 - smoothstep(-gTrendSoft, gTrendSoft, d) : 1.0 - smoothstep(-0.35, soft, d);
}`,
)
// Robot Trend's own faces replace the engine's whole face set, and its screen does not glitch.
const faceStart = fragment.indexOf('float faceFor(float state, vec2 c, float t, float soft) {')
const faceEnd = fragment.indexOf('\n}\n', faceStart) + 3
if (faceStart < 0 || faceEnd < 3) throw new Error('Wobnimo shader changed: faceFor')
fragment = fragment.slice(0, faceStart) + trendFaces + fragment.slice(faceEnd)
fragment = patch(
  fragment,
  '  float glitch = max(uFaceC.w, is(uFaceC.x, E_ERROR) ? 0.6 * step(0.86, hash12(vec2(floor(uTime * 8.0), 7.7))) : 0.0);',
  '  float glitch = 0.0;',
)
// No LED matrix: sample the face where the pixel is, not at the centre of its LED.
fragment = patch(
  fragment,
  '  float led = face(cellCentre, 0.25);',
  '  gTrendSoft = max(footprint, 0.06);\n  float led = face(c, 0.25);\n  gTrendSoft = 0.0;',
)
fragment = patch(
  fragment,
  '  vec3 lit = color * (led * dotMask * 2.1 + glow * 0.2) + glare + vec3(0.012, 0.016, 0.03) * dotMask;',
  '  vec3 lit = color * (led * 1.2 + glow * 0.12) + glare;',
)
fragment = patch(fragment, 'Material getMaterial(', `${trendTextShader}\nMaterial getMaterial(`)
fragment = patch(
  fragment,
  materialEnd,
  `
  if (k == ${chest}) {
    vec3 local = (uBones[${body}] * vec4(p, 1.0)).xyz;
    vec2 uv = (local.xy - vec2(${text.left}, ${text.top})) / vec2(${text.width}, -${text.height});
    if (local.z > ${text.front} && all(greaterThanEqual(uv, vec2(0.0))) && all(lessThanEqual(uv, vec2(1.0)))) {
      vec4 ink = sampleTrendText(uv);
      m.albedo = mix(m.albedo, ink.rgb, ink.a);
    }
  }
${materialEnd}`,
)
compiled.fragment = fragment

// The owner's colours (spec 2026-12-02): green, white shell, dark green screen and hands, yellow.
export const trendPalette = {
  shell: '#f4f7f5',
  green: '#1e9e45',
  chest: '#1e9e45',
  hand: '#11713a',
  gold: '#f2c230',
  screen: '#0c3a2c',
}
