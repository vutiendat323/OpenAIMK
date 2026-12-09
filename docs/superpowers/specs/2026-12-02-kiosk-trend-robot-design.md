# Robot Trend: a new kiosk character from the "Trend AI" robot picture — design

Date: 2026-12-02. Status: approved by the owner on 2026-12-02; the Wobnimo approach below was
rejected the same day, then **Revision: the picture itself** was rejected too, and the owner chose
**Revision 2: an AI 3D model from the picture** (end of this document), at the spike stage.

## Intent

The owner wants a kiosk character that looks like their green and white "Trend AI" robot
picture (four views: front, three-quarter, side, back). It must have the same quality as the Pet
Volt: smooth, polished, breathing, blinking, and all its animated states. The earlier Robot Noel
(an AI image-to-3D mesh) was removed on 12-02 because it looked deformed. This is a new
character, not a change to Volt and not a rebuild of Robot Noel.

## Decisions by the owner

- Approach: a new Wobnimo character (the engine that draws Volt), so the quality is the same.
  Nothing is copied from Volt's spec.
- Volt stays the default character. Robot Trend is one more choice in Settings → Nhân vật.

## Approaches considered

1. **New Wobnimo character (chosen).** Same renderer, rig and ten states as Volt, so the quality
   is guaranteed. Limits: the face is an LED dot screen, not smooth glowing lines; no image
   textures, so the chest text is drawn by a shader (as the METEK logo on Volt).
2. **Hand-built three.js robot.** Full freedom (smooth face lines, any gesture), but the lighting,
   motion and states would be rebuilt from nothing: Volt's quality is not guaranteed.
3. Rejected: 2D animation of the picture (front view only); an artist (cost, days); an AI 3D
   mesh (fused arms and garbled text, as with Robot Noel).

## Goals

- At a glance, at kiosk size, a guest sees the robot of the picture:
  - white, rounded, box-shaped head;
  - a dark green screen face in a green frame, with cyan happy eyes and a smile;
  - green ear discs;
  - an antenna with a ball on a yellow ring;
  - a yellow collar ring;
  - a green chest with the white text "Trend AI";
  - a white waist and white upper legs;
  - green arms with green round hands;
  - green boots with a white stripe.
- All Wobnimo states work as on Volt: idle, thinking, listening, speaking and error from the
  kiosk; celebrating on double-tap; poke on tap; drag as with Volt.
- `npx wobnimo check` reports no errors and no warnings.

## Non-goals

- No change to Volt, to its look or to the Avatar 3D path.
- No audio-synced lip movement: the speaking mouth is Wobnimo's own, as on Volt.
- No new states or gestures outside Wobnimo's `acting` per state.

## Anti-goals (a failure even if it works)

- Deformed, melted or garbled parts, as on Robot Noel: the text must be readable and the hands
  must be clearly separate from the body.
- A robot that reads as Volt in a different colour.

## Constraints

- Wobnimo 0.2.0 (`frontend/node_modules/wobnimo/skill/SKILL.md`): about 20 to 40 parts (more
  than 48 slows rendering); no image textures; Node ≥ 22.6 for `.ts` specs (the host has 22.23).
- The kiosk CSP blocks `blob:` images: no runtime textures.
- Shared working tree: `useKioskVoice.ts`, `App.tsx` and `translations.ts` hold other
  sessions' uncommitted hunks. Add small hunks only; never reformat or revert theirs.
- Build per `CLAUDE.md` (the prebuild step removes old assets; protect open kiosk pages).

## Design

- **Character spec** `frontend/src/components/pet/trend.ts`. Start it from `npx wobnimo new trend`,
  then follow the skill's order: body, head, limbs, face, paints, details, bones and acting.
  The spec has these bones:
  - body;
  - head;
  - antenna (`jiggle`);
  - two shoulders with forearms (`flap`);
  - two legs (the picture has visible legs; Volt has none).

  Planned colours (to tune against the preview):

  | Part | Colour |
  |---|---|
  | green | `#1e9e45` |
  | white shell | `#f4f7f5` |
  | screen | `#0c3a2c` |
  | LEDs | `#7ff0e0` |
  | yellow rings | `#f2c230` |

  The face is a `kind: 'screen'` face with a fine cell (about 0.02 to 0.025), so the eyes and
  mouth look as smooth as the LED face allows.
- **Pose.** In `idle` the right arm is raised with a pointing hand, as in the picture.
  The pointing hand is a round hand with one finger capsule. The other states use the engine's
  own arm motion. This is the builder's call; the owner can reject it on the preview.
- **"Trend AI" text.** A script, like `frontend/scripts/generate-pet-logo.py`, renders the text in
  Be Vietnam Pro Bold (white, transparent background) and packs it into shader data in
  `frontend/src/components/pet/trendText.ts`. `trend.ts` injects it into the chest material of
  its own compiled shader, as `volt.ts` does with the METEK logo.
- **Fallback images** `frontend/public/pet/trend-<state>.webp` for the five kiosk states, made
  with Wobnimo's `snapshot` as for Volt. They are shown while WebGL loads or if it fails.
- **Wiring.**
  - `Character` becomes `'avatar3d' | 'pet' | 'trend'`. The stored default stays `'pet'`.
  - In Settings → Nhân vật the options are: Avatar 3D, Pet, Robot Trend.
  - `AvatarAssistant` renders `PetAssistant` for both `pet` and `trend` (`data-engine='pet'`,
    so the existing CSS applies), and passes the spec, the palette and the fallback image
    prefix.
  - `useKioskVoice` uses the Pet speaker (`RtcSpeaker`) for both.

## Verification

1. `npx wobnimo check` passes clean.
2. The `npx wobnimo preview` image (front, three-quarter, side, back, all states) is compared
   with the picture, fixed until it matches the goals, then **shown to the owner before the
   wiring**.
3. Tests written first for each change:
   - a stored `'trend'` is restored;
   - Settings offers Robot Trend;
   - `AvatarAssistant` shows the Pet stage for `trend`;
   - the voice uses the Pet speaker for `trend`.
4. Run `npm test`, typecheck, oxlint and Prettier. Build, then check the kiosk in a browser with
   Robot Trend selected.
5. The owner accepts the look on the kiosk.

## Left to the builder

The exact sizes, the positions and the final colour values are tuned against the preview. The
builder also picks the number of parts within the 48-part limit, the cell size of the screen
and the `motion` temperament (a robot: low `squash`).

## Revision: the picture itself (2026-12-02) — rejected by the owner

**Why.** The owner rejected three rounds of the Wobnimo build ("tao can 100% [reference]"): a
character assembled from the engine's spheres, boxes and capsules under the engine's lighting
cannot look like the picture, and the engine's screen faces read as Volt. Asked to choose, the
owner picked the picture itself as the mascot over a closer 3D build (2026-12-02). There is no
higher-resolution original: `output/trend-robot/reference.png` (510 × 531, four views, about
255 px per figure) is the only source.

**Goal.** On the kiosk, Robot Trend is the picture's front view, pixel for pixel, with a living
screen face and light body motion. Volt stays the default and keeps its own engine, poses and
faces; Robot Trend is chosen in Settings → Nhân vật (Task 1, done).

**Asset (built once, offline, on this machine; nothing is uploaded).**
- `frontend/scripts/build-trend-picture.py`, run with the perception venv (it has torch, CUDA and
  onnxruntime): crops the front view (without the mouse pointer and the next view's antenna),
  upscales it ×4 with Real-ESRGAN x4 (`ai-forever/Real-ESRGAN`), cuts it out with BiRefNet
  (`onnx-community/BiRefNet-ONNX`, MIT), and repaints the chest text, which the upscaler turns
  into "Trond AI", as "Trend AI" in Be Vietnam Pro Bold at the original's size and place.
- It also removes the face from the screen (inpainting over the cyan strokes) and keeps those
  strokes as a separate layer, so the kiosk can show the picture's exact face or draw others.
- Outputs in `frontend/public/pet/`: `trend-robot.webp` (cut-out, blank screen),
  `trend-face.webp` (the picture's face strokes with their glow), and the screen's rectangle and
  corner radius as fractions of the image, written to `src/components/pet/trendPicture.ts`.
- The owner's picture is kept in the repository as the build's source.

**Kiosk.** For character `trend`, the pet panel shows the cut-out instead of Wobnimo's canvas;
the drag, tap and double-tap behaviour and the banner stay as they are for Volt.
- Screen face: a Canvas 2D layer exactly over the screen. Idle shows the picture's own face
  layer. Every other state is drawn in the same style (cyan strokes with a soft glow, thin
  brows, rounded eyes, half-disc mouth): listening (raised brows, open eyes, small smile),
  thinking (one brow up, eyes to the side), speaking (open eyes; the mouth opens and closes in
  syllables while the kiosk plays speech), error ("> <" eyes, small frown), and the happy face
  on a tap and while celebrating. Open eyes blink every few seconds. States cross-fade.
- Body: CSS motion on the whole picture: slow breathing and a slight bob in idle, a livelier
  bob while speaking, a small hop on a tap. `prefers-reduced-motion` stops it.
- No WebGL, so no fallback pictures are needed.

**Removed after the owner accepts the picture version (they are no longer used):** the Wobnimo
build of Robot Trend: `trendSpec.ts`, `trend.ts`, `trendText.ts`, `TrendAIText.png`,
`generate-trend-text.py`, `pet-snapshots.*`, `render-pet-snapshots.py`, `trend-*.webp` and their
tests. `shader_image.py` stays: Volt's `generate-pet-logo.py` uses it.

**Why it was rejected.** One fixed body pose (the pointing pose of the picture), with arms that do
not change per state. The owner: "no no … phai cu dong nhu volt" (it must move like Volt).

**Verification.** Component tests for the face per state, the blink and the speaking mouth, the
character switch, and reduced motion; the owner's look at the kiosk in the browser.

## Revision 2: an AI 3D model from the picture (2026-12-02)

**Decision.** Asked to choose between cutting the picture into 2D jointed pieces (looks exactly like
the picture, moves like Volt, but cannot turn sideways) and an AI-built 3D model from the picture
(moves fully like Volt, turns, but may not reach 100% likeness and the picture goes to an outside
service), the owner chose the AI 3D model.

**Gate.** Robot Noel (2026-12-01) failed on its static look: a deformed glove, a sliver stretched
when waving, garbled chest text and a matte, muddy texture. So the first step is a spike of the
static model only, rendered at the picture's four angles beside the picture, for the owner to
accept before any rig or kiosk work. This revision becomes a full design after that.

**How the spike avoids Noel's failures.**
- Input: the picture's own front, side and back views (upscaled ×4 and cut out on this machine),
  to a multi-view image-to-3D model. No AI-redrawn A-pose image.
- Chest text: never the AI's; "Trend AI" is repainted as in the 2D spike.
- No skinning stretch: the robot is split into rigid parts at its ball joints, one bone each.
- Look: flat part colours with a glossy clearcoat material and environment light, compared with
  the AI's own texture.
- Face: the screen becomes its own surface with the picture-style face set.
- Only the robot crops are uploaded, and only if the model cannot run on this machine.

