# Robot Trend Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add "Robot Trend", a new Wobnimo character drawn from the owner's green and white
"Trend AI" robot picture, as a third choice in Settings → Nhân vật. Volt stays the default.

**Architecture:** Robot Trend is a new `CharacterSpec`. It is rendered by the same `PetAssistant`
and Wobnimo `Mascot` as Volt. A small character module names the three choices and says which
are browser pets. `PetAssistant` gets the spec, palette and fallback images from a per-pet table.
The "Trend AI" chest text is packed into shader data, the way the METEK logo is on Volt.

**Tech Stack:**
- Wobnimo 0.2.0 (SDF ray marching, WebGL2);
- React 19 and TypeScript, Vitest;
- Python 3 with Pillow for the shader data, and Python Playwright for the fallback renders.

**Spec:** `docs/superpowers/specs/2026-12-02-kiosk-trend-robot-design.md`

## Global Constraints

- Volt (`frontend/src/components/pet/volt.ts`, `metekLogo.ts`, `public/pet/volt-*.webp`) is not
  changed. Robot Trend's spec copies nothing from Volt's spec.
- The stored default character stays `'pet'` (Volt). Any other stored value, `'santa'` included,
  falls back to `'pet'`.
- `npx wobnimo check` for the spec: `✓ No problems found.` or `0 errors, 0 warnings`.
- At most 48 parts. The face is a `kind: 'screen'` face.
- No runtime textures and no `blob:` URLs (kiosk CSP).
- Planned colours (tuned against the preview):

  | Part | Colour |
  |---|---|
  | green | `#1e9e45` |
  | white shell | `#f4f7f5` |
  | screen | `#0c3a2c` |
  | LEDs | `#7ff0e0` |
  | yellow | `#f2c230` |

- The chest text is exactly `Trend AI`, white, in Be Vietnam Pro Bold
  (`frontend/node_modules/@fontsource/be-vietnam-pro/files/be-vietnam-pro-latin-700-normal.woff`).
- The Settings label is exactly `Robot Trend`. The existing labels `Avatar 3D` and `Pet` stay.
- Shared working tree: `useKioskVoice.ts`, `translations.ts` and `App.tsx` carry other
  sessions' uncommitted hunks. Add only your own lines; never reformat, revert or commit their
  hunks.
- Commits: only when the owner has asked for them. Stage only this task's files; for a shared
  file, stage only your own hunk (`git diff <file>` → edit the patch → `git apply --cached`).
  `git add -p` is not available.
- Frontend checks run inside `frontend/`: `npm test`, `npm run typecheck`, `npm run lint`,
  `npm run format:check`. Prettier: single quotes, no semicolons, 100 columns.

## Review Focus

1. A kiosk browser that still stores `'santa'` (Robot Noel, removed) or another unknown value
   gets Volt, not a broken stage. This is pinned in Task 1.
2. Staff switch Pet → Robot Trend in Settings with the voice off, without a reload. The old
   WebGL mascot is disposed and the new one is mounted (`key={character}`). This is pinned in
   Task 5 (render test) and in the Task 6 browser check.
3. WebGL fails or is slow on the kiosk. Every `PetState` (`idle`, `thinking`, `listening`,
   `speaking`, `error`) must have a `trend-<state>.webp` fallback. This is pinned in Task 4.
4. Robot Trend speaks through the Pet speaker (`RtcSpeaker`), never through the avatar or PCM
   player. This is pinned in Task 1 (`isPetCharacter`), and Task 5 uses it in `useKioskVoice`.
5. The "Trend AI" text is readable at the kiosk's pet size and on the fallback images. This is
   pinned by the owner checkpoint after Task 4.

---

### Task 1: Character choices, stored preference and Settings option

**Files:**
- Create: `frontend/src/characters.ts`
- Create: `frontend/src/characters.test.ts`
- Modify: `frontend/src/usePreferences.ts:5`
- Modify: `frontend/src/preferences.tsx:31-35`
- Modify: `frontend/src/preferences.test.tsx`
- Modify: `frontend/src/components/SettingsDialog.tsx:202-210`

**Interfaces:**
- Produces:
  - `type Character = 'avatar3d' | 'pet' | 'trend'` (in `usePreferences.ts`).
  - `type PetCharacter = Exclude<Character, 'avatar3d'>`.
  - `characterChoices: readonly { value: Character; label: string }[]`. The order is Avatar 3D,
    Pet, Robot Trend.
  - `isPetCharacter(character: Character): character is PetCharacter`.
  - `parseCharacter(value: string | null): Character`. An unknown value gives `'pet'`.
  - All of these except `Character` are in `characters.ts`.

- [ ] **Step 1: Write the failing tests.** Put these in `characters.test.ts`:

```ts
it('offers Avatar 3D, Pet and Robot Trend in Settings', () => {
  expect(characterChoices).toEqual([
    { value: 'avatar3d', label: 'Avatar 3D' },
    { value: 'pet', label: 'Pet' },
    { value: 'trend', label: 'Robot Trend' },
  ])
})
it('runs Pet and Robot Trend in the browser, the 3D avatar on its video service', () => {
  expect(isPetCharacter('pet')).toBe(true)
  expect(isPetCharacter('trend')).toBe(true)
  expect(isPetCharacter('avatar3d')).toBe(false)
})
it('gives Volt to unknown or removed stored characters', () => {
  expect(parseCharacter('trend')).toBe('trend')
  expect(parseCharacter('santa')).toBe('pet')
  expect(parseCharacter(null)).toBe('pet')
})
```

  In `preferences.test.tsx`, add:
  - `it('restores Robot Trend when staff chose it')`: use
    `vi.stubGlobal('localStorage', { getItem: () => 'trend', setItem() {} })`, then expect the
    rendered `CharacterName` to contain `trend`;
  - the same test with `'santa'`, expecting `pet`;
  - `vi.unstubAllGlobals()` in `afterEach`.

- [ ] **Step 2: Run the tests and see them fail.**
  Run `npm test -- src/characters.test.ts src/preferences.test.tsx`.
  Expected: FAIL, because `characters` cannot be resolved.

- [ ] **Step 3: Implement `characters.ts`.** Widen `Character` in `usePreferences.ts`. Make the
  `stored('trendcoffee.character', …)` choices in `preferences.tsx` come from
  `characterChoices`. Keep the `'pet'` default and its 2026-11-14 comment. In
  `SettingsDialog.tsx`:
  - map the Nhân vật options from `characterChoices`;
  - make `onValueChange` call `setCharacter(parseCharacter(value))`.

- [ ] **Step 4: Run the tests and see them pass.**
  Run `npm test -- src/characters.test.ts src/preferences.test.tsx`, then `npm run typecheck`.
  Expected: PASS; no type errors.

  The type check may report `character === 'pet'` in `AvatarAssistant.tsx` and
  `useKioskVoice.ts`. That code compiles but still treats `trend` as the avatar. Task 5 fixes
  it.

- [ ] **Step 5: Commit** (see Global Constraints):
  `feat(kiosk): Robot Trend is a third character choice; Volt stays the default`.

### Task 2: "Trend AI" chest text as shader data

**Files:**
- Create: `frontend/scripts/shader_image.py`
- Create: `frontend/scripts/generate-trend-text.py`
- Create: `frontend/public/pet/TrendAIText.png` (generated)
- Create: `frontend/src/components/pet/trendText.ts` (generated)
- Create: `frontend/src/components/pet/trendText.test.ts`
- Modify: `frontend/scripts/generate-pet-logo.py` (use the shared packer; output unchanged)

**Interfaces:**
- Produces:
  - `pack_shader_image(image: PIL.Image.Image, function: str, constant: str, source: str) -> str`
    in `shader_image.py`. It returns the whole TypeScript module text.
  - `trendTextShader: string` in `trendText.ts`. It defines the GLSL function
    `vec4 sampleTrendText(vec2 uv)`: `uv` (0,0) is the top-left of the text, (1,1) the
    bottom-right, and the result is straight (not premultiplied) linear RGBA, as
    `sampleMetekLogo` returns.

- [ ] **Step 1: Write the failing test.** In `trendText.test.ts`, expect `trendTextShader` to
  contain `vec4 sampleTrendText(vec2 uv)` and `Generated from public/pet/TrendAIText.png`.
- [ ] **Step 2: Run the test and see it fail.**
  Run `npm test -- src/components/pet/trendText.test.ts`.
  Expected: FAIL, the module is missing.
- [ ] **Step 3: Move the packing into the shared packer.** Move the packing code (4-bit palette,
  linear colours, GLSL function) from `generate-pet-logo.py` into `pack_shader_image`.
  `generate-pet-logo.py` keeps its crop and thumbnail (128×40) and its output file.
  Run `python3 frontend/scripts/generate-pet-logo.py && git diff --stat frontend/src/components/pet/metekLogo.ts`.
  Expected: no diff.
- [ ] **Step 4: Write `generate-trend-text.py`.**
  - Render `Trend AI` in white with the Be Vietnam Pro Bold `.woff` from Global Constraints, on
    a transparent canvas.
  - Crop it to its bounding box and fit it within 128×32.
  - Save `public/pet/TrendAIText.png`.
  - Write `trendText.ts` with `pack_shader_image(..., 'sampleTrendText', 'trendTextShader', 'public/pet/TrendAIText.png')`.
  - Run it.
- [ ] **Step 5: Run the test and see it pass.** Also run `npm run format:check`.
  The generated file must pass Prettier; if it does not, the generator writes it in Prettier's
  form.
- [ ] **Step 6: Commit:** `feat(kiosk): Trend AI chest text packed for the Wobnimo shader`.

### Task 3: The Robot Trend character spec

**Files:**
- Create: `frontend/src/components/pet/trendSpec.ts` (the plain spec, imports only types, so
  `npx wobnimo check/preview` can load it)
- Create: `frontend/src/components/pet/trend.ts` (the kiosk's spec with the chest text)
- Create: `frontend/src/components/pet/trend.test.ts`
- Create: `output/trend-robot/reference.png` (git-ignored; copy of
  `/tmp/herdr-clipboard-images-1000/client-2-clipboard-1796196296904617557-0.png`)

**Interfaces:**
- Consumes: `trendTextShader` (Task 2).
- Produces:
  - `trendSpec: CharacterSpec` (`id: 'trend'`, `name: 'Robot Trend'`).
  - `trend: CharacterSpec`, a new object `{ ...trendSpec }`, so the text is injected only into
    the kiosk's compiled cache.
  - `trendPalette: Palette`, mapping each material name to its Global Constraints colour.

- [ ] **Step 1: Write the failing tests.** In `trend.test.ts`:
  - `trend.id === 'trend'` and `trend.name === 'Robot Trend'`;
  - `trend.parts.length <= 48`;
  - `trend.face?.kind === 'screen'`;
  - no part of `trend.parts` deep-equals a part of `volt` from `wobnimo/characters/volt`;
  - `compileCached(trend).fragment` contains `sampleTrendText`;
  - `compileCached(trendSpec).fragment` does not;
  - `trend.acting?.idle` moves the right shoulder bone (the pointing pose);
  - a leg bone exists for each side.
- [ ] **Step 2: Run the tests and see them fail.**
  Run `npm test -- src/components/pet/trend.test.ts`. Expected: FAIL, the module is missing.
- [ ] **Step 3: Create the starter spec.** Run `npx wobnimo new trend` in `frontend/`. Move
  `mascots/trend.ts` to `src/components/pet/trendSpec.ts`, rename its export to `trendSpec`,
  and delete the `mascots/` folder. Replace every part of the starter chick.
- [ ] **Step 4: Build the spec in the order of `node_modules/wobnimo/skill/SKILL.md`.** The
  order is: body, head, limbs, face, paints, details, bones and acting, frame and bound.
  - Read `skill/examples/volt.ts` and `microduck.ts` for techniques only (roundBox head, plate
    screen, screen face, ear cylinders, antenna `jiggle`); copy no part.
  - Match the four views of `reference.png`, part by part:
    - a white `roundBox` head, wider than the body;
    - a dark green `plate` screen in a green frame;
    - the screen face with `cell` 0.02 to 0.025 and cyan LEDs;
    - green ear discs (`cylinder`);
    - an antenna with a green ball on a yellow ring;
    - a yellow collar ring;
    - a green chest and a white waist;
    - white upper legs and green boots with a white stripe;
    - green arms with round green hands;
    - in `idle`, the right arm raised with a one-finger capsule hand (`acting.idle`);
    - a low `motion.squash` (robot).
  - Run `npx wobnimo check src/components/pet/trendSpec.ts` after each big feature and fix
    every error and warning by its `fix:` line.
- [ ] **Step 5: Write `trend.ts`.**
  - Set `trend = { ...trendSpec }`.
  - Inject `trendTextShader` into the chest material of `compileCached(trend)`, at the end of
    `getMaterial`. Map the chest's front area in body-bone space to `uv`. Use the
    `materialEnd` guard from `volt.ts` so a Wobnimo shader change throws.
  - Export `trendPalette`.
- [ ] **Step 6: Run the tests and the check, and see them pass.**
  Run `npm test -- src/components/pet/trend.test.ts`, then
  `npx wobnimo check src/components/pet/trendSpec.ts`.
  Expected: PASS, and `✓ No problems found.` (or 0 errors, 0 warnings).
- [ ] **Step 7: Preview and compare.**
  Run `npx wobnimo preview src/components/pet/trendSpec.ts --out ../output/trend-robot/preview.png`.
  Open it beside `reference.png`. Compare the silhouette, colours, ear discs, antenna, collar,
  legs, boots and the pointing arm. Fix and repeat Steps 6 and 7 until each Goal in the spec
  matches. The CLI preview has no chest text; Task 4 shows it.
- [ ] **Step 8: Commit:** `feat(kiosk): Robot Trend character spec`.

### Task 4: Fallback images and the owner's review renders

**Files:**
- Create: `frontend/scripts/pet-snapshots.html` and `frontend/scripts/pet-snapshots.ts`. Vite
  dev serves them; they are not part of the build input.
- Create: `frontend/scripts/render-pet-snapshots.py` (Python Playwright)
- Create: `frontend/public/pet/trend-{idle,thinking,listening,speaking,error}.webp`
- Create: `frontend/src/components/pet/trendFallbacks.test.ts`
- Modify: `frontend/public/pet/README.md` (a Robot Trend section)

**Interfaces:**
- Consumes: `trend` and `trendPalette` (Task 3).
- Produces: the `/pet/trend-<state>.webp` paths that Task 5 uses as the fallback prefix
  `/pet/trend`.

- [ ] **Step 1: Write the failing test.** In `trendFallbacks.test.ts`, for each of `idle`,
  `thinking`, `listening`, `speaking` and `error`, check with `node:fs` that
  `public/pet/trend-<state>.webp` exists and is not empty.
- [ ] **Step 2: Run the test and see it fail.**
  Run `npm test -- src/components/pet/trendFallbacks.test.ts`. Expected: FAIL.
- [ ] **Step 3: Write the snapshot page.**
  - `pet-snapshots.ts` imports `snapshot` from `wobnimo` and `trend` and `trendPalette` from
    the source. It must use the same module resolver, so the injected text is in the cache.
  - For each state it renders with `{ state, size: 384, pixelRatio: 1, framing: 1.05, floor: 0, seed: 0.5, palette: trendPalette }`.
  - It also renders idle at `turn` 0, π/4, π/2 and π, at size 512.
  - It sets `window.snapshots = { name: dataUrl }`, using `toDataURL('image/webp', 0.9)` for
    states and `'image/png'` for turns.
- [ ] **Step 4: Write `render-pet-snapshots.py`.**
  - Start `npx vite --port 5199 --strictPort` in `frontend/`, using a free port so no other
    session's dev server is touched.
  - Open `/scripts/pet-snapshots.html` in headless Chromium and wait for `window.snapshots`.
  - Write the states to `public/pet/trend-<state>.webp` and the turns to
    `output/trend-robot/turn-<deg>.png`.
  - Stop Vite.
  - Run it with `.venv/bin/python -I frontend/scripts/render-pet-snapshots.py` from the root.
- [ ] **Step 5: Run the test and see it pass.**
  Check one image with `python3 -c "from PIL import Image; print(Image.open('frontend/public/pet/trend-idle.webp').size)"`.
  Expected: PASS, `(384, 384)`.
- [ ] **Step 6: Document.** In `public/pet/README.md`, record the Robot Trend source, the
  snapshot options, and the regenerate commands (Task 2 script, then this script).
- [ ] **Step 7: OWNER CHECKPOINT.**
  - Show the owner `output/trend-robot/turn-*.png`, `trend-idle.webp` and `reference.png` side
    by side.
  - Stop until they accept the look. Their fixes go back to Task 3 Step 4, then this task
    again.
  - Check also that "Trend AI" is readable on `trend-idle.webp` (Review Focus 5).
- [ ] **Step 8: Commit:** `feat(kiosk): Robot Trend fallback images`.

### Task 5: Show Robot Trend on the kiosk

**Files:**
- Create: `frontend/src/components/pet/mascots.ts`
- Create: `frontend/src/components/pet/mascots.test.ts`
- Modify: `frontend/src/components/PetAssistant.tsx:2-4, 8, 19-25, 164-168` (read the spec from
  the table; the alt text is the pet's name)
- Modify: `frontend/src/components/AvatarAssistant.tsx:106, 125-128`
- Modify: `frontend/src/components/AvatarAssistant.test.tsx`
- Modify: `frontend/src/useKioskVoice.ts:519` (shared file: your hunk only)

**Interfaces:**
- Consumes: `PetCharacter` and `isPetCharacter` (Task 1); `volt` and `voltPalette`;
  `trend` and `trendPalette` (Task 3); the fallback images (Task 4).
- Produces: `petMascots: Record<PetCharacter, { spec: CharacterSpec; palette: Palette; fallback: string; name: string }>`.
  - `pet` maps to `{ volt, voltPalette, '/pet/volt', 'Volt' }`.
  - `trend` maps to `{ trend, trendPalette, '/pet/trend', 'Robot Trend' }`.
  - `PetAssistant` takes `{ state: PetState; character: PetCharacter }`.

- [ ] **Step 1: Write the failing tests.**
  - `mascots.test.ts`: `petMascots.pet.spec` is `volt`, and `petMascots.trend.spec` is `trend`,
    with the fallbacks and names above.
  - `AvatarAssistant.test.tsx`: with `localStorage` stubbed to `'trend'`, the HTML contains
    `data-engine="pet"` and `data-character="trend"`, and no `<video`.
  - With `'pet'`, the HTML is as before: `data-engine="pet"` and `data-character="pet"`.
- [ ] **Step 2: Run the tests and see them fail.**
  Run `npm test -- src/components/pet/mascots.test.ts src/components/AvatarAssistant.test.tsx`.
  Expected: FAIL.
- [ ] **Step 3: Implement `mascots.ts`.**
  - In `PetAssistant`, pass `petMascots[character].spec` and `.palette` to `new Mascot(...)`.
    The fallback `src` is `` `${fallback}-${state}.webp` `` and the `alt` is `name`.
  - In `AvatarAssistant`, use `isPetCharacter(character)` for `data-engine` and the stage.
    Render `<PetAssistant key={character} character={character} state={petState(phase)} />`;
    the `key` remounts the WebGL mascot on a switch (Review Focus 2).
  - In `useKioskVoice.ts:519`, replace `character === 'pet'` with `isPetCharacter(character)`.
- [ ] **Step 4: Run all the frontend checks and see them pass.**
  Run `npm test`, `npm run typecheck`, `npm run lint` and `npm run format:check`.
  Expected: all pass. Two counts must not drop:
  - the earlier 259 tests, plus the new ones;
  - the Volt test `volt.test.ts`, which stays unchanged.
- [ ] **Step 5: Commit:** `feat(kiosk): Settings can show Robot Trend in place of Volt`.

### Task 6: Build, check on the kiosk, record progress

**Files:**
- Modify: `trendcoffee/static/` (build output)
- Modify: `docs/PROGRESS.md` (append a dated entry; never edit other entries)

- [ ] **Step 1: Build without removing old assets.**
  In `frontend/`, run `npx tsc -b && npx vite build`. This skips `prebuild`, so open kiosk pages
  keep their old chunks. Expected: the build succeeds.
  Check with `grep -l sampleTrendText ../trendcoffee/static/kiosk-assets/PetAssistant-*.js`.
  Expected: the newest file is listed.
- [ ] **Step 2: Check in a browser.** Use Playwright MCP on `http://127.0.0.1:8080/`.
  1. With nothing stored, Volt shows.
  2. Set Settings → Nhân vật to Robot Trend, without a reload.
  3. `.assistant-pet[data-renderer="webgl"]` appears, with the green robot.
  4. Take a screenshot to `output/trend-robot/kiosk.png`.
  5. Set it back to Pet: Volt returns.
  6. Reload with `trendcoffee.character` set to `santa`: Volt shows.
  7. The console has no WebGL or CSP errors.
- [ ] **Step 3: Record progress.** Append to `docs/PROGRESS.md` a section
  `## Robot Trend: a new character from the Trend AI robot picture — 2026-12-02`. It holds:
  - what was built and the owner's choices (Wobnimo, Volt stays default);
  - the checks, with counts;
  - the build note (old assets kept);
  - what is open (owner acceptance on the kiosk).
- [ ] **Step 4: OWNER ACCEPTANCE.** Send the owner `output/trend-robot/kiosk.png` and ask them to
  select Robot Trend on the kiosk. Their acceptance closes the spec's last Verification item.
- [ ] **Step 5: Commit** (if allowed): `docs: Robot Trend progress`, staging only the new
  PROGRESS section's hunk.
